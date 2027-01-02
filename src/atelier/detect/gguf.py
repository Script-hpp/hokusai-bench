"""Read GGUF metadata and tensor shapes without loading the model."""

from __future__ import annotations

import os
import re
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Iterable

_SCALARS = {
    0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i",
    6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d",
}
STRING, ARRAY = 8, 9

# general.file_type (llama_ftype) -> name, fallback when the file name says nothing.
FILE_TYPES = {
    0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1",
    10: "Q2_K", 11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M",
    16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS", 23: "IQ3_XXS",
    21: "Q2_K_S", 22: "IQ3_XS", 24: "IQ1_S", 25: "IQ4_NL", 26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S",
    29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16", 36: "TQ1_0", 37: "TQ2_0", 38: "MXFP4",
    39: "NVFP4", 40: "Q1_0", 41: "Q2_0",
}

QUANT_RE = re.compile(
    r"(UD-)?(TQ\d_[A-Z0-9]+|IQ\d_[A-Z0-9]+(?:_[A-Z0-9]+)?|Q\d_K(?:_[SMLX]{1,2})?|Q\d_\d|NVFP4|MXFP4|BF16|F16|F32)",
    re.IGNORECASE,
)
SPLIT_RE = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$")
# Tensors that llama-server keeps in CPU RAM (mmap, file-backed) instead of the GPU: the
# per-layer n-gram embedding table (Qwen4, Gemma 3n) is huge but only a few rows are read per token.
CPU_TENSORS = ("per_layer_token_embd",)
# Tensor types (ggml_type) that our fixed llama.cpp build reads. Check this together with `tag` in llama_builds.toml.
# The gaps were removed from llama.cpp.
TENSOR_TYPES = frozenset(range(44)) - {4, 5, 31, 32, 33, 36, 37, 38}
MAGNITUDE_TYPES = range(10101, 10109)   # EQ1 to EQ8, only Magnitude's own engine reads them
# Files that are not standalone chat models.
AUX_WORDS = ("mmproj", "eagle", "draft", "mtp-", "dflash", "imatrix", "vocab")


class GGUFError(ValueError):
    pass


def foreign_type(types: Iterable[int]) -> int | None:
    """A tensor type our llama.cpp build cannot read, or None. One such tensor is enough to stop the whole model."""
    return min((t for t in types if t not in TENSOR_TYPES), default=None)


@dataclass
class GGUFInfo:
    path: str
    name: str
    architecture: str | None = None
    size_label: str | None = None
    quant: str | None = None
    context_length: int | None = None
    params: int | None = None
    active_params: int | None = None
    expert_count: int | None = None
    expert_used: int | None = None
    block_count: int | None = None
    base_name: str | None = None   # model name from the GGUF metadata, same for every quant of it
    file_size: int = 0
    split_files: list[str] = field(default_factory=list)
    mmproj: str | None = None
    chat_template: bool = False
    template_fix: str | None = None   # file in atelier/templates that replaces a template unable to show tools
    thinks: str = "no"   # no | switch (can be turned off) | effort (only less or more) | always
    context_bytes: int = 0   # memory for one token of context, 0 when the header does not tell (context_bytes())
    expert_bytes: int = 0   # bytes of the experts, the part that may stay in RAM at the lowest price
    foreign_type: int | None = None   # tensor type our engine cannot read (llamacpp.blocked says what that means)
    cpu_tensor_bytes: int = 0   # bytes of CPU_TENSORS, they stay off the GPU (server_args: -ot)

    @property
    def is_moe(self) -> bool:
        return bool(self.expert_count and self.expert_count > 1)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["is_moe"] = self.is_moe
        return d


def _read(fh: BinaryIO, fmt: str):
    size = struct.calcsize(fmt)
    data = fh.read(size)
    if len(data) != size:
        raise GGUFError("unexpected end of file")
    return struct.unpack(fmt, data)[0]


def _read_str(fh: BinaryIO) -> str:
    n = _read(fh, "<Q")
    if n > 1 << 30:
        raise GGUFError("string too long")
    return fh.read(n).decode("utf-8", errors="replace")


def _read_value(fh: BinaryIO, vtype: int, keep_arrays: bool):
    if vtype in _SCALARS:
        return _read(fh, _SCALARS[vtype])
    if vtype == STRING:
        return _read_str(fh)
    if vtype == ARRAY:
        itype = _read(fh, "<I")
        count = _read(fh, "<Q")
        if itype in _SCALARS and not keep_arrays:
            fh.seek(struct.calcsize(_SCALARS[itype]) * count, 1)
            return count
        items = [_read_value(fh, itype, keep_arrays) for _ in range(count)]
        return items if keep_arrays else count
    raise GGUFError(f"unknown value type {vtype}")


def read_header(path: Path, sizes: dict[str, int] | None = None, types: set[int] | None = None
                ) -> tuple[dict[str, Any], list[tuple[str, list[int]]]]:
    """Return (metadata, [(tensor_name, shape)]). Large arrays are reduced to their length.

    sizes: if given, filled with the byte size of every tensor in this file (from the offsets).
    types: if given, filled with the tensor types of this file.
    """
    with open(path, "rb") as raw:
        import io

        fh = io.BufferedReader(raw, buffer_size=1 << 20)
        if fh.read(4) != b"GGUF":
            raise GGUFError("not a GGUF file")
        version = _read(fh, "<I")
        if version < 2:
            raise GGUFError(f"GGUF version {version} not supported")
        n_tensors = _read(fh, "<Q")
        n_kv = _read(fh, "<Q")
        meta: dict[str, Any] = {}
        for _ in range(n_kv):
            key = _read_str(fh)
            vtype = _read(fh, "<I")
            meta[key] = _read_value(fh, vtype, keep_arrays=False)
        tensors = []
        offsets: list[tuple[int, str]] = []
        for _ in range(n_tensors):
            name = _read_str(fh)
            n_dims = _read(fh, "<I")
            dims = [_read(fh, "<Q") for _ in range(n_dims)]
            ggml_type = _read(fh, "<I")
            if types is not None:
                types.add(ggml_type)
            offsets.append((_read(fh, "<Q"), name))
            tensors.append((name, dims))
        if sizes is not None and offsets:
            align = meta.get("general.alignment")
            align = align if isinstance(align, int) and align > 0 else 32
            data_start = -(-fh.tell() // align) * align
            data_len = Path(path).stat().st_size - data_start
            offsets.sort()
            for i, (off, name) in enumerate(offsets):
                end = offsets[i + 1][0] if i + 1 < len(offsets) else data_len
                sizes[name] = max(0, end - off)
    return meta, tensors


def quant_from_name(filename: str) -> str | None:
    m = QUANT_RE.search(filename)
    if not m:
        return None
    return ((m.group(1) or "") + m.group(2)).upper()


def is_aux_file(path: Path) -> bool:
    low = path.name.lower()
    return any(w in low for w in AUX_WORDS)


def model_name_for(path: Path) -> str:
    """Folder name if the file sits in its own model folder, else the file stem."""
    stem = SPLIT_RE.sub("", path.name).removesuffix(".gguf")
    for part in path.parts:
        if part.startswith("models--"):  # Hugging Face cache: models--org--repo
            return stem
    parent = path.parent.name
    if parent and parent not in ("models", "snapshots", "hub") and not re.fullmatch(r"[0-9a-f]{40}", parent):
        return parent
    return stem


def _base_name(meta: dict[str, Any]) -> str | None:
    base = meta.get("general.basename")
    if isinstance(base, str) and base:
        ft = meta.get("general.finetune")
        return f"{base}-{ft}" if isinstance(ft, str) and ft and ft.lower() not in base.lower() else base
    name = meta.get("general.name")
    return name if isinstance(name, str) and name else None


def template_fix(template: str | None) -> str | None:
    """Phi-4-mini's template reads tools only from the system message. llama.cpp passes them separately, so the model
    never sees them. Recognised by the template itself, so other quants and fine-tunes with it are covered too."""
    if template and "message['tools']" in template and "<|tool|>" in template and "if tools" not in template:
        return "phi-4-mini.jinja"
    return None


def thinks(template: str | None) -> str:
    """How the thinking of a model can be set, read from its chat template."""
    t = template or ""
    return "switch" if "enable_thinking" in t else "effort" if "reasoning_effort" in t else "always" if "<think>" in t else "no"


PLAIN = {"llama", "qwen2", "qwen2vl", "qwen3", "qwen3vl", "qwen3moe", "qwen3vlmoe", "phi3", "granite", "mistral3"}  # every layer remembers every token


def context_bytes(meta: dict[str, Any]) -> int:
    """What one token of context costs. For models where every layer remembers every token, and for Qwen4, where only every
    fourth does. Others with shortcuts, such as a sliding window, need much less than their header suggests: 0."""
    arch = meta.get("general.architecture")
    get = lambda k: meta.get(f"{arch}.{k}")  # noqa: E731
    heads, blocks, width = get("attention.head_count"), get("block_count"), get("embedding_length")
    kv = get("attention.head_count_kv") or heads
    if not all(isinstance(x, int) and x > 0 for x in (heads, blocks, width, kv)):
        return 0
    size = width // heads
    one = kv * ((get("attention.key_length") or size) + (get("attention.value_length") or size)) * 2  # two bytes each
    if arch in PLAIN:
        return blocks * one
    every = get("full_attention_interval")
    if arch == "qwen4exp" and isinstance(every, int) and every > 0:  # the other layers have a state of fixed size. Same as in llama.cpp's log
        return (blocks - (get("nextn_predict_layers") or 0)) // every * (one + kv * (get("attention.indexer.key_length") or 0) * 2)
    return 0


def inspect(path: Path) -> GGUFInfo:
    path = Path(path)
    sizes: dict[str, int] = {}
    types: set[int] = set()
    meta, tensors = read_header(path, sizes, types)
    parts = [path]
    m = SPLIT_RE.search(path.name)
    if m and int(m.group(2)) > 1:
        total = int(m.group(2))
        parts = [path.with_name(SPLIT_RE.sub(f"-{i:05d}-of-{total:05d}.gguf", path.name))
                 for i in range(1, total + 1)]
        for part in parts[1:]:
            if part.exists():
                tensors += read_header(part, sizes, types)[1]

    arch = meta.get("general.architecture")
    expert_count = meta.get(f"{arch}.expert_count")
    expert_used = meta.get(f"{arch}.expert_used_count")
    params = 0
    expert_params = 0
    for name, dims in tensors:
        n = 1
        for d in dims:
            n *= d
        params += n
        if "_exps" in name:
            expert_params += n
    active = None
    if expert_count and expert_used and expert_params:
        active = params - expert_params + expert_params * expert_used // expert_count

    quant = quant_from_name(path.name)
    if quant is None and isinstance(meta.get("general.file_type"), int):
        quant = FILE_TYPES.get(meta["general.file_type"])
    size = sum(p.stat().st_size for p in parts if p.exists())
    if quant is None and params and size:
        quant = f"~{size * 8 / params:.1f} bpw"  # file size over parameter count, honest when the type is unknown

    mmproj = None
    for cand in sorted(path.parent.glob("*.gguf")):
        if "mmproj" in cand.name.lower():
            mmproj = str(cand)
            break

    return GGUFInfo(
        path=str(path),
        name=model_name_for(path),
        architecture=arch,
        size_label=meta.get("general.size_label"),
        quant=quant,
        context_length=meta.get(f"{arch}.context_length"),
        params=params or None,
        active_params=active,
        expert_count=expert_count,
        expert_used=expert_used,
        block_count=meta.get(f"{arch}.block_count"),
        base_name=_base_name(meta),
        file_size=size,
        split_files=[str(p) for p in parts] if len(parts) > 1 else [],
        mmproj=mmproj,
        chat_template="tokenizer.chat_template" in meta,
        template_fix=template_fix(meta.get("tokenizer.chat_template")),
        thinks=thinks(meta.get("tokenizer.chat_template")),
        context_bytes=context_bytes(meta),
        foreign_type=foreign_type(types),
        expert_bytes=sum(n for name, n in sizes.items() if "_exps" in name),
        cpu_tensor_bytes=sum(n for name, n in sizes.items()
                             if any(name.startswith(c + ".") for c in CPU_TENSORS)),
    )


OLLAMA_MODEL = "application/vnd.ollama.image.model"
OLLAMA_PROJECTOR = "application/vnd.ollama.image.projector"


def ollama_dirs(extra: list[Path] | None = None) -> list[Path]:
    """Where Ollama keeps its models: $OLLAMA_MODELS, the user folder, the Linux service folders."""
    dirs = list(extra or [])
    if os.environ.get("OLLAMA_MODELS"):
        dirs.append(Path(os.environ["OLLAMA_MODELS"]).expanduser())
    dirs += [Path.home() / ".ollama" / "models",
             Path("/usr/share/ollama/.ollama/models"), Path("/var/lib/ollama/.ollama/models")]
    out: list[Path] = []
    for d in dirs:
        if d not in out:
            out.append(d)
    return out


def _blob(base: Path, digest: str) -> Path:
    return base / "blobs" / digest.replace(":", "-")


def find_ollama_models(dirs: list[Path], seen: set[Path]) -> tuple[list[GGUFInfo], list[dict[str, str]]]:
    """Models pulled with Ollama. The files are GGUF, but stored as blobs/sha256-<hash> without
    extension; manifests/<host>/<namespace>/<model>/<tag> (JSON) name them. Each model becomes
    `<model>-<tag>` (`<namespace>-<model>-<tag>` outside the official library)."""
    import json
    found: list[GGUFInfo] = []
    problems: list[dict[str, str]] = []
    for base in dirs:
        root = base / "manifests"
        try:
            if not root.is_dir():
                continue
            manifests = sorted(p for p in root.rglob("*") if p.is_file())
        except OSError:
            continue
        for man in manifests:
            rel = man.relative_to(root).parts  # host, namespace, model, tag
            if len(rel) < 3:
                continue
            ns, model, tag = (rel[-3], rel[-2], rel[-1]) if len(rel) >= 4 else ("library", rel[-2], rel[-1])
            try:
                layers = json.loads(man.read_text(encoding="utf-8")).get("layers") or []
            except (OSError, ValueError) as exc:
                problems.append({"path": str(man), "error": f"Ollama-Manifest unlesbar: {exc}"})
                continue
            digest = next((l.get("digest") for l in layers if l.get("mediaType") == OLLAMA_MODEL), None)
            if not digest:
                continue
            blob = _blob(base, digest)
            real = blob.resolve()
            if real in seen:
                continue
            seen.add(real)
            try:
                info = inspect(blob)
            except (GGUFError, OSError) as exc:
                problems.append({"path": str(blob), "error": f"Ollama-Modell {model}:{tag}: {exc}"})
                continue
            name = f"{model}-{tag}" if ns == "library" else f"{ns}-{model}-{tag}"
            info.name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).lower()
            proj = next((l.get("digest") for l in layers if l.get("mediaType") == OLLAMA_PROJECTOR), None)
            info.mmproj = str(_blob(base, proj)) if proj and _blob(base, proj).exists() else None
            found.append(info)
    return found, problems


def ollama_cli_blobs(binary: str | None = None, timeout_s: float = 5) -> dict[str, Path]:
    """Fallback when Ollama's store is somewhere else (e.g. OLLAMA_MODELS only set for the service):
    ask the running Ollama. `ollama list` names the models, `ollama show --modelfile` gives the
    blob path in its FROM line. Empty if Ollama is not installed or not running."""
    import shutil
    import subprocess
    exe = binary or shutil.which("ollama")
    if not exe:
        return {}

    def run(*args: str) -> str:
        try:
            p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout_s,
                               encoding="utf-8", errors="replace")
        except (OSError, subprocess.SubprocessError):
            return ""
        return p.stdout if p.returncode == 0 else ""

    out: dict[str, Path] = {}
    for line in run("list").splitlines()[1:]:  # header: NAME ID SIZE MODIFIED
        name = line.split()[0] if line.strip() else ""
        if not name:
            continue
        for mf in run("show", "--modelfile", name).splitlines():
            if mf.startswith("FROM "):
                path = Path(mf[5:].strip())
                if path.is_file():
                    out[name] = path
                break
    return out


def find_models(dirs: list[Path], ollama: list[Path] | None = None,
                ollama_cli: bool = False) -> tuple[list[GGUFInfo], list[dict[str, str]]]:
    """Scan folders for chat-model GGUF files, plus Ollama's model store. Returns (models, problems)."""
    found: list[GGUFInfo] = []
    problems: list[dict[str, str]] = []
    seen: set[Path] = set()
    for base in dirs:
        if not os.path.isdir(base):
            continue
        for path in sorted(base.rglob("*.gguf")):
            real = path.resolve()
            if real in seen or is_aux_file(path):
                continue
            m = SPLIT_RE.search(path.name)
            if m and int(m.group(1)) != 1:
                continue
            seen.add(real)
            try:
                found.append(inspect(path))
            except (GGUFError, OSError) as exc:
                problems.append({"path": str(path), "error": str(exc)})
    if ollama:
        more, bad = find_ollama_models(ollama, seen)
        found += more
        problems += bad
    if ollama_cli:
        for name, blob in ollama_cli_blobs().items():
            if blob.resolve() in seen:
                continue  # already found through the store
            seen.add(blob.resolve())
            try:
                info = inspect(blob)
            except (GGUFError, OSError) as exc:
                problems.append({"path": str(blob), "error": f"Ollama-Modell {name}: {exc}"})
                continue
            model, _, tag = name.rpartition("/")[2].partition(":")
            info.name = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{model}-{tag or 'latest'}").lower()
            found.append(info)
    # Unique names: two files in one folder get the quant as suffix.
    counts: dict[str, int] = {}
    for info in found:
        counts[info.name] = counts.get(info.name, 0) + 1
    for info in found:
        if counts[info.name] > 1:
            info.name = f"{info.name}-{(info.quant or Path(info.path).stem).lower()}"
    return found, problems
