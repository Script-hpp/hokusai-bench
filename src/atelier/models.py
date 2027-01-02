"""Model catalog: reference set, local GGUF files, fit check and downloads.

Shared by the CLI (`bench models …`) and the app. Every long step reports through `emit(event)`,
a plain dict, so the CLI can draw a progress bar and the app gets JSON lines.
"""

from __future__ import annotations

import math
import hashlib
import time
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Callable

from atelier import hub
from atelier import offline as offline_mod
from atelier.config import data_dir, expand
from atelier.detect import memory, model_dirs
from atelier.detect.gguf import SPLIT_RE, is_aux_file

Emit = Callable[[dict[str, Any]], None]
TIERS = ("XS", "S", "M", "L", "XL")


def _noop(_: dict[str, Any]) -> None:
    pass


# -- reference set --------------------------------------------------------------------------
@dataclass
class RefModel:
    id: str
    tier: str
    kind: str
    repo: str
    revision: str
    file: str
    sha256: str
    size: int
    license: str
    quick: bool = False
    mmproj: str | None = None
    mmproj_sha256: str | None = None
    parts: list[dict[str, Any]] = field(default_factory=list)  # further files of a split model
    table: int = 0  # bytes that are only read on demand (n-gram table)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)

    def pieces(self) -> list[tuple[str, str, int]]:
        """(file name, SHA-256, size) of every file. `size` is the size of all together."""
        rest = [(Path(p["file"]).name, p["sha256"], p["size"]) for p in self.parts]
        return [(Path(self.file).name, self.sha256, self.size - sum(r[2] for r in rest)), *rest]


def reference_set() -> dict[str, Any]:
    """The reference list with its version and a hash over its content (reproducibility)."""
    raw = resources.files("atelier").joinpath("reference_models.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    models = [RefModel(**m) for m in data["model"]]
    jury = [RefModel(**m) for m in data.get("jury", [])]
    work = [RefModel(**m) for m in data.get("work", [])]
    for m in models:
        if m.tier not in TIERS:
            raise ValueError(f"Referenz {m.id}: unbekannte Stufe {m.tier}")
    return {"version": data["version"], "hash": hashlib.sha256(raw).hexdigest()[:12], "models": models,
            "jury": jury, "work": work}


def all_references() -> list[RefModel]:
    """Performance models, the working model and the jury (the last two do not count toward the PC score)."""
    ref = reference_set()
    return [*ref["models"], *ref["work"], *ref["jury"]]


def find_reference(key: str) -> RefModel | None:
    key = key.lower()
    for m in all_references():
        if m.id == key:
            return m
    return None


# -- local files ----------------------------------------------------------------------------
def download_dir(cfg: dict) -> Path:
    return expand(cfg["paths"].get("download_dir") or cfg["paths"]["model_dirs"][0])


def hash_cache() -> hub.HashCache:
    return hub.HashCache(data_dir() / "hashes.json")


def local_files(cfg: dict) -> list[Path]:
    """Chat-model GGUF files in all model folders (first part only for split files)."""
    out: list[Path] = []
    seen: set[Path] = set()
    for base in model_dirs(cfg):
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.gguf")):
            real = path.resolve()
            if real in seen or is_aux_file(path):
                continue
            m = SPLIT_RE.search(path.name)
            if m and int(m.group(1)) != 1:
                continue
            seen.add(real)
            out.append(path)
    return out


def _pieces_at(ref: RefModel, first: Path) -> list[tuple[Path, str, int]] | None:
    """The files of a reference model beside `first`. None if one is missing or has another size."""
    out = [(first.parent / name, sha, size) for name, sha, size in ref.pieces()]
    return out if all(f.is_file() and f.stat().st_size == size for f, _, size in out) else None


def _known_hash(cache: hub.HashCache, f: Path, size: int) -> str | None:
    hit = cache.data.get(str(f.resolve()))
    return hit["sha256"] if hit and hit["size"] == size and hit["mtime"] == f.stat().st_mtime else None


def reference_status(cfg: dict, verify: bool = False, emit: Emit = _noop,
                     force: bool = False) -> list[dict[str, Any]]:
    """Each reference model: present?, and does its hash match?

    Without verify only cached hashes are used (fast). With verify, files with the right name and
    size are hashed once; the result is cached by path, size and mtime.
    """
    files = local_files(cfg)
    by_name: dict[str, list[Path]] = {}
    for f in files:
        by_name.setdefault(f.name, []).append(f)
    cache = hash_cache()
    if force:  # check every file again, ignore remembered hashes
        cache.data = {}
    if verify:  # announce the work, so a progress bar can show the whole amount
        todo = []
        for ref in all_references():
            for cand in by_name.get(Path(ref.file).name, []):
                files_ = _pieces_at(ref, cand)
                todo += [size for f, _, size in files_ or [] if not _known_hash(cache, f, size)]
        emit({"event": "verify_plan", "files": len(todo), "bytes": sum(todo)})
    out = []
    for ref in all_references():
        row: dict[str, Any] = {**ref.to_dict(), "path": None, "status": "missing"}
        for cand in by_name.get(Path(ref.file).name, []):
            files_ = _pieces_at(ref, cand)
            if files_ is None:
                row.update(path=str(cand), status="different")
                continue
            state = "ok"
            for f, sha, size in files_:
                digest = _known_hash(cache, f, size)
                if not digest and verify:
                    emit({"event": "hash", "id": ref.id, "file": f.name})
                    digest = cache.get(f, lambda d, t, i=ref.id: emit(
                        {"event": "progress", "id": i, "phase": "hash", "done": d, "total": t}))
                if digest and digest != sha:
                    state = "different"
                    break
                if not digest:
                    state = "unverified"
            row.update(path=str(cand), status=state)
            if state == "unverified":
                break
            if row["status"] == "ok":
                break
        out.append(row)
    return out


# -- fit check ------------------------------------------------------------------------------
_MEM_CACHE: dict[str, Any] = {}


def pc_memory() -> dict[str, Any]:
    """RAM and VRAM, read once per process (the fit check runs for many files)."""
    if "mem" not in _MEM_CACHE:
        _MEM_CACHE["mem"] = memory()
    return _MEM_CACHE["mem"]


def dedicated_vram_mb(fresh: bool = False) -> int:
    """VRAM of graphics cards with their own memory (0 with unified memory)."""
    mem = memory() if fresh else pc_memory()
    if mem.get("unified"):
        return 0
    return sum(int(g.get("vram_free_mb") or g.get("vram_total_mb") or 0) for g in mem.get("gpus") or [])


def has_cpu_tensors(model: dict) -> bool:
    """True for models with an n-gram table (CPU_TENSORS, e.g. Qwen4 / Gemma 3n)."""
    return int(model.get("cpu_tensor_bytes") or 0) > 0


def cpu_tensor_args(model: dict) -> list[str]:
    """llama.cpp flags that keep CPU_TENSORS (n-gram table of Qwen4 / Gemma 3n) in RAM.

    On the GPU this table alone needs 10+ GB and with unified memory it cannot be paged out, so
    the model is killed for lack of memory. In RAM it must stay file-backed: mmap plus lazy mode
    reads only the rows in use, and the kernel may drop them from the page cache when memory runs
    short. `-lm none` (or mlock) would read the whole table into memory that cannot be freed.
    """
    from atelier.detect.gguf import CPU_TENSORS
    if not has_cpu_tensors(model):
        return []
    return ["-ot", "|".join(CPU_TENSORS) + "=CPU", "-lm", "mmap", "-lzm", "on"]


# Flags that would pin the n-gram table in memory, with the number of values they take.
_PINNING_FLAGS = {"-lm": 1, "--load-mode": 1, "-lzm": 1, "--lazy-mode": 1, "--no-mmap": 0, "--mlock": 0}


def lazy_safe(model: dict, args: list[str]) -> list[str]:
    """Remove load-mode flags from tuned or user args for models with an n-gram table.

    cpu_tensor_args() sets `-lm mmap -lzm on`; llama.cpp takes the last value of a flag, so a later
    `-lm none` from an old tuning entry or a config override would switch lazy mode off again.
    Models without a table: args unchanged (`-lm none` stays allowed, it can double prompt speed).
    """
    if not has_cpu_tensors(model):
        return list(args)
    out: list[str] = []
    skip = 0
    for a in args:
        if skip:
            skip -= 1
            continue
        flag = a.split("=", 1)[0]
        if flag in _PINNING_FLAGS:
            skip = 0 if "=" in a else _PINNING_FLAGS[flag]
            continue
        out.append(a)
    return out


def gpu_bytes(model: dict) -> int:
    """Bytes of the model that go to the GPU (file size without CPU_TENSORS)."""
    return max(0, int(model.get("file_size") or 0) - int(model.get("cpu_tensor_bytes") or 0))


def page_cache_reserve_mb(cpu_tensor_bytes: int, cfg: dict, unified: bool) -> float:
    """RAM to leave free for the page cache that holds the hot rows of an n-gram table.

    Only with unified memory, where the GPU part of the model takes RAM the page cache would need.
    Without it a model "fits" but reads the table from the SSD all the time. The value
    (tuning.page_cache_reserve_mb) is a first guess; the major page faults per attempt
    (runs.jsonl `major_faults`) show whether it is enough and are meant to calibrate it.
    """
    if cpu_tensor_bytes <= 0 or not unified:
        return 0.0
    return float(cfg["tuning"].get("page_cache_reserve_mb", 3072))


def needs_split(size_bytes: int, extra_mb: float = 1536) -> bool:
    """True when a model does not fit completely into a dedicated GPU (layers must go to RAM).

    extra_mb: context and compute buffers on the GPU. With unified memory there is nothing to split.
    """
    vram = dedicated_vram_mb()
    return bool(vram) and size_bytes / 2**20 * 1.05 + extra_mb > vram


def crowded(model: dict, ctx: int, fresh: bool = False) -> bool:
    """True when the model together with this context does not fit completely onto the graphics card.

    A 14B model of 8.6 GB needs 5 GB more for 32k tokens of context: too much for a card with 12 GB, although the file fits.
    fresh: ask for the free memory now. Another program, such as Ollama, may hold a model there.
    """
    from atelier import memstore
    vram = dedicated_vram_mb(fresh)
    return bool(vram) and gpu_bytes(model) / 2**20 * 1.05 + memstore.context_mb(model, ctx) + 1024 > vram


def split_by_hand(model: dict, ctx: int, careful: bool = False) -> list[str]:
    """How a model with an n-gram table is divided between card and RAM.

    llama.cpp's own --fit gives up as soon as a tensor is placed by hand (cpu_tensor_args does that with the table) and then puts
    everything on the card. So the experts of as many layers as needed stay in RAM. careful: the card was full, keep all of them there.
    """
    from atelier import memstore
    blocks = int(model.get("block_count") or 0)
    if not blocks:
        return ["-ngl", "0"] if careful else ["-ngl", "999"]
    over = gpu_bytes(model) / 2**20 * 1.05 + memstore.context_mb(model, ctx) + 1536 - dedicated_vram_mb(fresh=True)
    experts = int(model.get("expert_bytes") or 0) / 2**20
    if experts >= over and experts:
        n = blocks if careful else min(blocks, max(0, math.ceil(over / (experts / blocks))))
        return ["-ngl", "999", "--n-cpu-moe", str(n)]
    rest = max(0.0, over - experts)  # not even that is enough: whole layers leave the card as well
    core = max(1.0, gpu_bytes(model) / 2**20 - experts)
    keep = 0 if careful else max(0, math.floor(blocks * (1 - rest / core)))
    return ["-ngl", str(keep), *(["--n-cpu-moe", str(blocks)] if experts else [])]


def fit(size_bytes: int, cfg: dict, total_mb: int | None = None,
        unified: bool | None = None, cpu_tensor_bytes: int = 0) -> dict[str, Any]:
    """Does a model of this size fit into this PC? Estimate like the check before loading.

    Capacity = RAM plus the VRAM of dedicated GPUs (llama.cpp splits layers between both). With
    unified memory (integrated GPU, Apple Silicon) it is the RAM alone.
    ok: fits · tight: only with swapping/mmap, slow · too_big: does not fit · unknown: RAM unknown.
    With unified memory there is no "tight": all layers sit in GPU buffers, which cannot be paged
    out, so a model larger than the RAM is killed for lack of memory instead of running slowly
    (seen with Qwen4-35B-A3B Q2_K_XL, 27.7 GB, on 30.7 GB RAM).
    cpu_tensor_bytes: size of an n-gram table inside size_bytes. It is not loaded, only read on
    demand through the page cache; instead of the table a page-cache reserve is counted.
    """
    cpu = max(0, min(int(cpu_tensor_bytes or 0), int(size_bytes)))
    need = (size_bytes - cpu) / 2**20 * 1.05
    need += float(cfg["server"].get("overhead_mb", 2048)) + float(cfg["tuning"].get("ram_reserve_mb", 1536))
    if total_mb is not None:
        total = total_mb
    else:
        mem = pc_memory()
        total = mem["ram_total_mb"]
        if unified is None:
            unified = bool(mem.get("unified"))
        if total:
            total += sum(g["vram_total_mb"] or 0 for g in mem["gpus"])
    cache = page_cache_reserve_mb(cpu, cfg, bool(unified))
    need += cache
    if unified:
        need += float(cfg["tuning"].get("unified_reserve_mb", 2048))
    if not total:
        level = "unknown"
    elif need <= total:
        level = "ok"
    elif need <= total * 1.3 and not unified:
        level = "tight"
    else:
        level = "too_big"
    return {"level": level, "need_mb": round(need), "ram_mb": total,
            "page_cache_mb": round(cache)}


FIT_TEXT = {"ok": "passt", "tight": "knapp", "too_big": "zu groß", "unknown": "unbekannt"}


# The first model for somebody who has none yet, strongest first. The order comes from our own tests (darwin.ORDER).
STARTERS = (
    {"name": "Qwen4 35B A3B", "id": "qwen4-35b-a3b-ud-iq2_s", "repo": "qwen4-35b-a3b-ud-iq2_s", "file": None, "size": 25_540_333_856, "table": 11_520_258_048, "eyes": 900_000_000},
    {"name": "Qwen3.5 9B", "id": "qwen3.5-9b-q4_k_m", "repo": "unsloth/Qwen3.5-9B-GGUF", "file": "Qwen3.5-9B-Q4_K_M.gguf", "size": 5_680_522_464, "table": 0, "eyes": 920_000_000},
    {"name": "Qwen3 4B", "id": "qwen3-4b", "repo": "qwen3-4b", "file": None, "size": 2_497_280_256, "table": 0, "eyes": 0},
    {"name": "Qwen3 1.7B", "id": "qwen3-1.7b", "repo": "qwen3-1.7b", "file": None, "size": 1_107_409_472, "table": 0, "eyes": 0},
)


def starters(cfg: dict, free_disk: int | None = None, **pc: Any) -> list[dict[str, Any]]:
    """The strongest model that fits this PC, and the next smaller one for a quick start. pc: total_mb and unified, for tests."""
    disk = hub.free_space(download_dir(cfg)) if free_disk is None else free_disk
    out = []
    for m in STARTERS:
        load = m["size"] + m["eyes"]
        if load + 2 * 2**30 < disk and fit(load, cfg, cpu_tensor_bytes=m["table"], **pc)["level"] == "ok":
            out.append({"name": m["name"], "id": m["id"], "size": load, "args": [m["repo"], *(["--file", m["file"]] if m["file"] else [])]})
    return out[:2]


# -- download -------------------------------------------------------------------------------
class Cancelled(Exception):
    pass


def _unreadable(cfg: dict, info: hub.RepoInfo, file: hub.RepoFile, c: Any) -> str | None:
    """Look into the header before gigabytes are loaded: can our engine read this file? None when it can, or when the header
    could not be read. The first two parts of a split model are enough, the first one may hold no tensors."""
    from dataclasses import replace

    import httpx

    from atelier import llamacpp, quantpeek
    try:
        head = quantpeek.peek(info.repo, [replace(file, parts=file.parts[:2], part_sizes=file.part_sizes[:2])], info.revision, c)
    except (httpx.HTTPError, hub.HubError, ValueError):
        return None
    return llamacpp.blocked((head.get(file.name) or {}).get("foreign_type"), cfg)


def pull(cfg: dict, source: str, wanted: str | None = None, revision: str = "main",
         mmproj: bool = True, emit: Emit = _noop, cancel: Callable[[], bool] | None = None,
         offline: bool = False) -> dict[str, Any]:
    """Download a reference model (by id) or a GGUF file from a HF repo.

    Returns a record with folder, files and hashes. Reference models are checked against their
    fixed SHA-256; other files against the hash HF reports for them.
    """
    if offline or offline_mod.report()["active"]:
        raise hub.HubError(hub.tr("Offline-Modus: Download gesperrt", "Offline mode: downloads are blocked"))
    ref = find_reference(source)
    c = hub.client()
    if ref:
        info = hub.repo_info(ref.repo, ref.revision, c)
        file = hub.pick_file(info, ref.file)
        if file.sha256 != [sha for _, sha, _ in ref.pieces()]:
            raise hub.HubError(hub.tr(
                f"{ref.id}: Hash auf Hugging Face weicht von der Referenz ab, Download abgebrochen",
                f"{ref.id}: the file on Hugging Face changed, download stopped"))
        folder = download_dir(cfg) / ref.id
    else:
        info = hub.repo_info(source, revision, c)
        if info.gated and not hub.get_token()[0]:
            raise hub.HubError(hub.tr(f"{source} ist gesperrt: Lizenz auf Hugging Face akzeptieren und einen "
                                      "Token hinterlegen (bench models token).",
                                      f"{source} is gated: accept its license on Hugging Face and add a token."))
        file = hub.pick_file(info, wanted, fits=lambda size: fit(size, cfg)["level"] == "ok")
        folder = download_dir(cfg) / hub.folder_name(source, file.quant)

    if not ref and file.kind == "model" and (why := _unreadable(cfg, info, file, c)):
        raise hub.HubError(why)

    extra = []
    if mmproj and file.kind == "model":
        projs = [f for f in info.files if f.kind == "mmproj"]
        if ref and ref.mmproj:
            projs = [f for f in projs if f.name == ref.mmproj]
            if not projs or projs[0].sha256 != [ref.mmproj_sha256]:
                raise hub.HubError(hub.tr(f"{ref.id}: Bild-Encoder auf Hugging Face weicht ab, Download abgebrochen",
                                          f"{ref.id}: the image encoder on Hugging Face changed, download stopped"))
        # Prefer F16/BF16 image encoders, they are small and exact enough.
        projs.sort(key=lambda f: (not any(q in f.name.upper() for q in ("F16", "BF16")), f.size))
        if projs:
            extra.append(projs[0])

    todo = [file, *extra]
    need = sum(f.size for f in todo)
    folder.mkdir(parents=True, exist_ok=True)
    have = sum((folder / Path(p).name).stat().st_size for f in todo for p in f.parts
               if (folder / Path(p).name).exists())
    have += sum((folder / (Path(p).name + ".part")).stat().st_size for f in todo for p in f.parts
                if (folder / (Path(p).name + ".part")).exists())
    free = hub.free_space(folder)
    if need - have > free - 512 * 2**20:
        raise hub.HubError(hub.tr(f"Zu wenig Platz: {need / 2**30:.1f} GB nötig, {free / 2**30:.1f} GB frei",
                                  f"Not enough disk space: needs {need / 2**30:.1f} GB, {free / 2**30:.1f} GB free"))

    emit({"event": "start", "repo": info.repo, "revision": info.revision, "file": file.name,
          "size": need, "folder": folder.name, "reference": ref.id if ref else None})
    cache = hash_cache()
    done_bytes = 0
    files_out = []
    window: list[tuple[float, int]] = []
    for f in todo:
        for part, sha, size in zip(f.parts, f.sha256, f.part_sizes or [None] * len(f.parts)):
            dest = folder / Path(part).name
            if dest.exists() and (not size or dest.stat().st_size == size):
                emit({"event": "verify", "file": dest.name})
                digest = cache.get(dest, lambda d, t, n=dest.name: emit(
                    {"event": "progress", "phase": "hash", "file": n, "done": d, "total": t}))
                if not sha or digest == sha:
                    files_out.append({"file": dest.name, "sha256": digest, "size": dest.stat().st_size})
                    done_bytes += dest.stat().st_size
                    continue
                dest.unlink()
            base = done_bytes
            window.clear()

            def prog(d: int, t: int, n: str = dest.name, base: int = base) -> None:
                # Speed over the last ~5 s: bytes from earlier sessions (resume) do not count.
                now = time.monotonic()
                window.append((now, base + d))
                while len(window) > 2 and now - window[0][0] > 5:
                    window.pop(0)
                (t_a, b_a), (t_b, b_b) = window[0], window[-1]
                emit({"event": "progress", "phase": "download", "file": n, "done": base + d,
                      "total": need, "file_done": d, "file_total": t,
                      "rate": (b_b - b_a) / (t_b - t_a) if t_b > t_a else 0.0})

            try:
                digest = hub.download_file(
                    c, info.repo, info.revision, part, dest, sha or None, size, prog, cancel,
                    hash_progress=lambda d, t, n=dest.name: emit(
                        {"event": "progress", "phase": "hash", "file": n, "done": d, "total": t}))
            except KeyboardInterrupt as exc:
                raise Cancelled(hub.tr("Download abgebrochen, wird beim nächsten Mal fortgesetzt",
                                       "Download stopped, it resumes next time")) from exc
            cache.put(dest, digest)
            done_bytes += dest.stat().st_size
            files_out.append({"file": dest.name, "sha256": digest, "size": dest.stat().st_size})

    record = {
        "repo": info.repo, "revision": info.revision, "license": info.license,
        "reference": ref.id if ref else None, "reference_version": reference_set()["version"] if ref else None,
        "files": files_out, "downloaded": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    hub.write_source(folder, record)
    emit({"event": "done", "folder": folder.name, "files": files_out})
    return {**record, "folder": str(folder)}
