"""Hugging Face: search GGUF repos, list files, download with resume and SHA-256 check.

Only httpx against the public HF API, no huggingface_hub. No login: gated repos are reported as
such and not downloaded (see docs/plan-app-baukasten.md, Teil 2).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx

from atelier.detect.gguf import SPLIT_RE, is_aux_file, quant_from_name

HF = "https://huggingface.co"
CHUNK = 1 << 20
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")
# Written next to every downloaded model: where the file came from (traceability).
SOURCE_FILE = "source.json"

Progress = Callable[[int, int], None]


class HubError(RuntimeError):
    pass


def tr(de: str, en: str) -> str:
    """Message in the language of the caller: the app sets ATELIER_LANG=en, the CLI stays German."""
    return en if os.environ.get("ATELIER_LANG", "").lower().startswith("en") else de


@dataclass
class RepoFile:
    """One downloadable model: a single GGUF or all parts of a split GGUF."""
    name: str                      # first file (or the only one)
    parts: list[str]
    size: int                      # all parts together
    sha256: list[str]              # per part, from the LFS pointer
    quant: str | None = None
    kind: str = "model"            # model | mmproj | aux
    part_sizes: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepoInfo:
    repo: str
    revision: str                  # commit hash
    gated: bool | str = False
    license: str | None = None
    files: list[RepoFile] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["files"] = [f.to_dict() for f in self.files]
        return d


# -- optional access token ------------------------------------------------------------------
# Optional. Without it everything works anonymously; with it HF allows more requests and faster,
# and repos whose licence was accepted on the HF website become downloadable. The token comes from
# HF_TOKEN or from our own file (owner-only); it is never printed, logged or exported. httpx drops
# the Authorization header when a download is redirected to the CDN on another host.
TOKEN_RE = re.compile(r"^hf_[A-Za-z0-9]{20,}$")


def token_path() -> Path:
    import platformdirs
    return Path(platformdirs.user_config_dir("atelier")) / "hf_token"


def get_token() -> tuple[str | None, str | None]:
    """(token, source): source is "env" or "file", or (None, None)."""
    env = os.environ.get("HF_TOKEN", "").strip()
    if env:
        return env, "env"
    try:
        tok = token_path().read_text(encoding="utf-8").strip()
    except OSError:
        return None, None
    return (tok, "file") if tok else (None, None)


def check_token(token: str, c: httpx.Client | None = None) -> dict[str, Any]:
    """Ask HF whether the token is valid. Returns {"valid", "role"}; the account name is not kept."""
    if not TOKEN_RE.match(token):
        raise HubError(tr("Das sieht nicht wie ein Hugging-Face-Token aus (beginnt mit hf_)",
                          "This doesn't look like a Hugging Face token (starts with hf_)"))
    c = c or httpx.Client(timeout=20, headers={"User-Agent": "atelier-bench"})
    r = c.get(f"{HF}/api/whoami-v2", headers={"Authorization": f"Bearer {token}"})
    if r.status_code == 401:
        raise HubError(tr("Token ungültig oder abgelaufen", "Token is invalid or expired"))
    r.raise_for_status()
    role = ((r.json().get("auth") or {}).get("accessToken") or {}).get("role")
    return {"valid": True, "role": role}


def save_token(token: str, c: httpx.Client | None = None) -> dict[str, Any]:
    token = token.strip()
    info = check_token(token, c)
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(token)
    return info


def delete_token() -> bool:
    path = token_path()
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


def token_status() -> dict[str, Any]:
    tok, source = get_token()
    return {"set": bool(tok), "source": source}


def client(timeout: float = 30) -> httpx.Client:
    headers = {"User-Agent": "atelier-bench"}
    tok, _ = get_token()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return httpx.Client(timeout=httpx.Timeout(timeout, read=60), follow_redirects=True, headers=headers)


def check_repo(repo: str) -> None:
    if not REPO_RE.match(repo) or ".." in repo:
        raise HubError(tr(f"Ungültiger Repo-Name: {repo!r} (erwartet: besitzer/name)",
                          f"Invalid repo name: {repo!r} (expected: owner/name)"))


def _denied(what: str) -> str:
    if get_token()[0]:
        return tr(f"Zugriff verweigert: {what} gesperrt. Lizenz auf der Hugging-Face-Seite des Modells "
                  "akzeptieren, dann erneut laden.",
                  "Access denied: this model is gated. Accept its license on the Hugging Face model page, "
                  "then try again.")
    return tr(f"Zugriff verweigert: {what} braucht einen Hugging-Face-Token (bench models token)",
              "Access denied: this model needs a Hugging Face token")


def _get_json(c: httpx.Client, url: str, **params: Any) -> Any:
    r = c.get(url, params=params or None)
    if r.status_code == 404:
        raise HubError(tr("Nicht gefunden auf Hugging Face (Repo privat oder Name falsch)",
                          "Not found on Hugging Face (private repo or wrong name)"))
    if r.status_code in (401, 403):
        raise HubError(_denied("Repo"))
    r.raise_for_status()
    return r.json()


CHAT_PIPELINES = {None, "text-generation", "image-text-to-text", "text2text-generation", "conversational"}


# Accounts we looked up on Hugging Face on 2026-12-25. Its own check mark is no help here: Qwen, Z.ai and
# others do not have it. Whatever a maker publishes later counts at once, only new makers have to be added. Names are compared exactly, so a look-alike gets nothing.
MAKERS = frozenset(("google", "Qwen", "openai", "meta-llama", "facebook", "microsoft", "mistralai", "deepseek-ai", "nvidia", "zai-org",
                    "ibm-granite", "LiquidAI", "moonshotai", "MiniMaxAI", "allenai", "HuggingFaceTB", "CohereLabs", "tencent", "baidu",
                    "ByteDance-Seed", "apple", "tiiuae", "stepfun-ai", "XiaomiMiMo", "LGAI-EXAONE", "internlm",
                    "meta-models", "thinkingmachines", "openbmb", "NousResearch", "OpenGVLab", "EleutherAI", "bigscience", "TinyLlama",
                    "openai-community", "ornith-ai", "prism-ml"))
PACKERS = frozenset(("unsloth", "ggml-org", "lmstudio-community", "bartowski", "RedHatAI"))  # known for converting models of others


def trust(repo: str, base: str | list[str] | None = None) -> dict[str, str] | None:
    """Where a repo comes from: "official" (the maker's own account) or "verified" (a known converter, and
    the model it names as its source belongs to a maker). None: we do not know the account, or the model
    was changed by somebody else. This says who published it, not that every file was checked."""
    owner = repo.split("/")[0]
    if owner in MAKERS:
        return {"level": "official", "maker": owner}
    bases = [base] if isinstance(base, str) else [b for b in base or [] if isinstance(b, str)]
    makers = {b.split("/")[0] for b in bases}
    if owner in PACKERS and makers and makers <= MAKERS:
        return {"level": "verified", "maker": sorted(makers)[0]}
    return None


def search(query: str, limit: int = 20, c: httpx.Client | None = None) -> list[dict[str, Any]]:
    """GGUF repos on HF matching query: known sources first, then by downloads."""
    c = c or client()
    params = [("filter", "gguf"), ("sort", "downloads"), ("limit", str(limit * 2))]
    if query.strip():
        params.insert(0, ("search", query.strip()))
    for key in ("downloads", "likes", "gated", "cardData", "lastModified"):
        params.append(("expand[]", key))
    r = c.get(f"{HF}/api/models", params=params)
    r.raise_for_status()
    out = []
    for m in r.json():
        card = m.get("cardData") or {}
        if card.get("pipeline_tag") not in CHAT_PIPELINES:
            continue  # speech, embeddings, image generation: no chat model for llama-server
        out.append({
            "repo": m["id"],
            "downloads": m.get("downloads", 0),
            "likes": m.get("likes", 0),
            "gated": m.get("gated") or False,
            "license": card.get("license"),
            "pipeline": card.get("pipeline_tag"),
            "updated": (m.get("lastModified") or "")[:10],
            "trust": trust(m["id"], card.get("base_model")),
        })
    return sorted(out[:limit], key=lambda m: not m["trust"])  # known sources first, each group by downloads


def _classify(name: str) -> str:
    low = name.lower()
    if "mmproj" in low:
        return "mmproj"
    if is_aux_file(Path(name)) or any(w in low for w in ("eagle", "draft", "imatrix", "vocab", "mtp-")):
        return "aux"
    return "model"


def group_files(entries: list[dict[str, Any]]) -> list[RepoFile]:
    """Tree entries (path, size, lfs.oid) to downloadable models; split parts become one entry."""
    singles: list[RepoFile] = []
    splits: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        path = e.get("path", "")
        if e.get("type", "file") != "file" or not path.endswith(".gguf"):
            continue
        if SPLIT_RE.search(path):
            splits.setdefault(SPLIT_RE.sub("", path), []).append(e)
            continue
        singles.append(RepoFile(name=path, parts=[path], size=int(e.get("size") or 0),
                                sha256=[(e.get("lfs") or {}).get("oid") or ""],
                                quant=quant_from_name(Path(path).name), kind=_classify(path),
                                part_sizes=[int(e.get("size") or 0)]))
    for stem, parts in splits.items():
        parts.sort(key=lambda e: e["path"])
        total = int(SPLIT_RE.search(parts[0]["path"]).group(2))  # type: ignore[union-attr]
        if len(parts) != total:
            continue  # incomplete upload, not downloadable as a model
        first = parts[0]["path"]
        singles.append(RepoFile(name=first, parts=[p["path"] for p in parts],
                                size=sum(int(p.get("size") or 0) for p in parts),
                                sha256=[(p.get("lfs") or {}).get("oid") or "" for p in parts],
                                quant=quant_from_name(Path(first).name), kind=_classify(stem),
                                part_sizes=[int(p.get("size") or 0) for p in parts]))
    singles.sort(key=lambda f: (f.kind != "model", f.size))
    return singles


def repo_info(repo: str, revision: str = "main", c: httpx.Client | None = None) -> RepoInfo:
    check_repo(repo)
    c = c or client()
    meta = _get_json(c, f"{HF}/api/models/{repo}/revision/{revision}")
    sha = meta.get("sha") or revision
    tree = _get_json(c, f"{HF}/api/models/{repo}/tree/{sha}", recursive="true")
    card = meta.get("cardData") or {}
    return RepoInfo(repo=repo, revision=sha, gated=meta.get("gated") or False,
                    license=card.get("license"), files=group_files(tree))


def pick_file(info: RepoInfo, wanted: str | None,
              fits: Callable[[int], bool] | None = None) -> RepoFile:
    """File by name or quant (case-insensitive).

    Without a wish: Q4_K_M if it fits, else the largest file that fits (best quality), else the
    smallest one. `fits(size)` says whether a size fits this PC; without it every size fits.
    """
    models = [f for f in info.files if f.kind == "model"]
    if not models:
        raise HubError(tr(f"Keine GGUF-Modelldatei in {info.repo}", f"No GGUF model file in {info.repo}"))
    if wanted:
        low = wanted.lower()
        for f in info.files:
            if f.name.lower() == low or Path(f.name).name.lower() == low:
                return f
        hits = [f for f in models if (f.quant or "").lower() == low]
        if not hits:
            hits = [f for f in models if low in Path(f.name).name.lower()]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise HubError(tr(f"Keine Datei passt zu {wanted!r}. Vorhanden: ", f"No file matches {wanted!r}. Available: ")
                           + ", ".join(f.quant or Path(f.name).name for f in models))
        raise HubError(tr(f"{wanted!r} ist mehrdeutig: ", f"{wanted!r} is ambiguous: ") + ", ".join(Path(f.name).name for f in hits))
    fits = fits or (lambda _: True)
    # Helper files with a name nobody knows yet: no quantisation is twenty times smaller than another one.
    models = [f for f in models if f.size * 20 >= max(m.size for m in models)]
    for f in models:
        if (f.quant or "").upper() == "Q4_K_M" and fits(f.size):
            return f
    # Very large files (F16/BF16) are rarely what people want, unless nothing else exists.
    sensible = [f for f in models if (f.quant or "").upper() not in ("F32", "F16", "BF16")] or models
    ok = [f for f in sensible if fits(f.size)]
    return ok[-1] if ok else sensible[0]


# -- local files ----------------------------------------------------------------------------
def sha256_file(path: Path, progress: Progress | None = None) -> str:
    h = hashlib.sha256()
    total = path.stat().st_size
    done = 0
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK * 8):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


class HashCache:
    """SHA-256 of local files, keyed by path, size and mtime (hashing 20 GB takes a while)."""

    def __init__(self, path: Path):
        self.path = path
        try:
            self.data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, file: Path, progress: Progress | None = None) -> str:
        st = file.stat()
        key = str(file.resolve())
        hit = self.data.get(key)
        if hit and hit["size"] == st.st_size and hit["mtime"] == st.st_mtime:
            return hit["sha256"]
        digest = sha256_file(file, progress)
        self.data[key] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": digest}
        self.save()
        return digest

    def put(self, file: Path, digest: str) -> None:
        st = file.stat()
        self.data[str(file.resolve())] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": digest}
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=0), encoding="utf-8")
        os.replace(tmp, self.path)


def folder_name(repo: str, quant: str | None) -> str:
    base = repo.split("/")[-1]
    base = re.sub(r"[-_.]?gguf$", "", base, flags=re.I).lower()
    if quant:
        base += "-" + quant.lower()
    return re.sub(r"[^a-z0-9._-]+", "-", base).strip("-.") or "model"


def free_space(path: Path) -> int:
    p = path
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free


# -- download -------------------------------------------------------------------------------
# Parallel download: the Hugging Face CDN limits the speed per connection (measured at home:
# 1.6 MB/s per connection from HF while the same line gave 22 MB/s elsewhere). Big files are
# fetched in pieces over several connections at once.
CONNECTIONS = 8
PIECE = 64 << 20
PARALLEL_MIN = 2 * PIECE
PIECE_RETRIES = 4


class _NoRange(Exception):
    """The server ignores Range requests: fall back to one connection."""


def download_file(c: httpx.Client, repo: str, revision: str, name: str, dest: Path,
                  expected_sha: str | None, expected_size: int | None,
                  progress: Progress | None = None, cancel: Callable[[], bool] | None = None,
                  url: str | None = None, connections: int = CONNECTIONS,
                  hash_progress: Progress | None = None) -> str:
    """Download one file to dest. Resumes from dest.part, checks size and SHA-256, returns the hash.

    The .part file stays on errors and interrupts, so the next call continues where it stopped.
    Files of known size from PARALLEL_MIN on load in pieces over several connections; which pieces
    are done is kept in dest.part.json. A .part without that file (older, single-connection
    download) is continued over one connection.
    """
    part = dest.with_name(dest.name + ".part")
    state = dest.with_name(dest.name + ".part.json")
    url = url or f"{HF}/{repo}/resolve/{revision}/{name}"
    legacy = part.exists() and not state.exists()
    if connections > 1 and expected_size and expected_size >= PARALLEL_MIN and not legacy:
        try:
            _download_pieces(c, url, part, state, expected_size, connections, progress, cancel)
        except _NoRange:
            part.unlink(missing_ok=True)
            state.unlink(missing_ok=True)
        else:
            size = part.stat().st_size
            if size != expected_size:
                state.unlink(missing_ok=True)
                raise HubError(tr(f"{name}: Größe {size} statt {expected_size} Bytes, Download erneut starten",
                                  f"{name}: size {size} instead of {expected_size} bytes, please download again"))
            digest = sha256_file(part, hash_progress)
            state.unlink(missing_ok=True)
            if expected_sha and digest != expected_sha:
                part.unlink(missing_ok=True)
                raise HubError(tr(f"{name}: SHA-256 stimmt nicht (erwartet {expected_sha[:12]}…, erhalten "
                                  f"{digest[:12]}…). Datei verworfen.",
                                  f"{name}: checksum mismatch, file discarded. Please download again."))
            os.replace(part, dest)
            return digest
    h = hashlib.sha256()
    have = part.stat().st_size if part.exists() else 0
    if expected_size and have > expected_size:
        part.unlink()
        have = 0
    if have:  # hash what is already there, then continue
        with open(part, "rb") as fh:
            while chunk := fh.read(CHUNK * 8):
                h.update(chunk)
    total = expected_size or 0
    if not (expected_size and have == expected_size):
        headers = {"Range": f"bytes={have}-"} if have else {}
        with c.stream("GET", url, headers=headers) as r:
            if r.status_code in (401, 403):
                raise HubError(_denied("Datei"))
            if r.status_code == 416:  # nothing left to fetch
                pass
            else:
                r.raise_for_status()
                if have and r.status_code == 200:  # server ignored Range: start over
                    have, h = 0, hashlib.sha256()
                    part.unlink(missing_ok=True)
                if not total:
                    length = int(r.headers.get("content-length") or 0)
                    total = have + length if length else 0
                mode = "ab" if have else "wb"
                done = have
                last = 0.0
                with open(part, mode) as fh:
                    for chunk in r.iter_bytes(CHUNK):
                        if cancel and cancel():
                            raise KeyboardInterrupt
                        fh.write(chunk)
                        h.update(chunk)
                        done += len(chunk)
                        now = time.monotonic()
                        if progress and now - last > 0.25:
                            progress(done, total)
                            last = now
                if progress:
                    progress(done, total)
    size = part.stat().st_size
    if expected_size and size != expected_size:
        raise HubError(tr(f"{name}: Größe {size} statt {expected_size} Bytes, Download erneut starten",
                          f"{name}: size {size} instead of {expected_size} bytes, please download again"))
    digest = h.hexdigest()
    if expected_sha and digest != expected_sha:
        part.unlink(missing_ok=True)
        raise HubError(tr(f"{name}: SHA-256 stimmt nicht (erwartet {expected_sha[:12]}…, erhalten {digest[:12]}…). "
                          "Datei verworfen.",
                          f"{name}: checksum mismatch, file discarded. Please download again."))
    os.replace(part, dest)
    return digest


def _download_pieces(c: httpx.Client, url: str, part: Path, state_path: Path, size: int, connections: int,
                     progress: Progress | None, cancel: Callable[[], bool] | None) -> None:
    """Fetch [0, size) in PIECE-sized ranges over `connections` threads into part (written in place)."""
    n_pieces = (size + PIECE - 1) // PIECE
    done: dict[int, int] = {}
    try:
        saved = json.loads(state_path.read_text(encoding="utf-8"))
        if saved.get("size") == size and saved.get("piece") == PIECE and part.exists():
            done = {int(k): int(v) for k, v in saved.get("done", {}).items()}
    except (OSError, ValueError):
        pass
    if not done:
        part.unlink(missing_ok=True)
    part.touch()
    have = part.stat().st_size
    # Bytes of a piece beyond the end of the file never reached the disk: count only what is there.
    done = {i: min(v, max(0, have - i * PIECE)) for i, v in done.items()}

    def length(i: int) -> int:
        return min(PIECE, size - i * PIECE)

    todo = [i for i in range(n_pieces) if done.get(i, 0) < length(i)]
    lock = threading.Lock()
    stop = threading.Event()
    errors: list[BaseException] = []

    def save_state() -> None:
        with lock:
            data = {"size": size, "piece": PIECE, "done": {str(k): v for k, v in done.items() if v}}
        tmp = state_path.with_name(state_path.name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, state_path)

    def fetch(i: int, fh: Any) -> None:
        start = i * PIECE + done.get(i, 0)
        end = i * PIECE + length(i) - 1
        with c.stream("GET", url, headers={"Range": f"bytes={start}-{end}"}) as r:
            if r.status_code in (401, 403):
                raise HubError(_denied("Datei"))
            if r.status_code == 200:
                raise _NoRange
            r.raise_for_status()
            fh.seek(start)
            unsaved = 0
            for chunk in r.iter_bytes(CHUNK):
                if stop.is_set():
                    break
                chunk = chunk[: end + 1 - fh.tell()]
                fh.write(chunk)
                unsaved += len(chunk)
                if unsaved >= 4 * CHUNK:
                    fh.flush()
                    with lock:
                        done[i] = done.get(i, 0) + unsaved
                    unsaved = 0
                if fh.tell() > end:
                    break
            fh.flush()
            with lock:
                done[i] = done.get(i, 0) + unsaved

    def worker() -> None:
        with open(part, "r+b") as fh:
            while not stop.is_set():
                with lock:
                    if not todo:
                        return
                    i = todo.pop(0)
                for attempt in range(PIECE_RETRIES):
                    try:
                        fetch(i, fh)
                        if done.get(i, 0) >= length(i) or stop.is_set():
                            break
                    except (_NoRange, HubError) as exc:
                        errors.append(exc)
                        stop.set()
                        return
                    except (httpx.HTTPError, OSError) as exc:
                        if attempt == PIECE_RETRIES - 1:
                            errors.append(exc)
                            stop.set()
                            return
                        time.sleep(1 + 2 * attempt)
                else:
                    if done.get(i, 0) < length(i):
                        errors.append(HubError(f"Teil {i} unvollständig"))
                        stop.set()
                        return

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(connections, len(todo)))]
    for t in threads:
        t.start()
    cancelled = False
    try:
        while any(t.is_alive() for t in threads):
            if cancel and cancel():
                cancelled = True
                stop.set()
            for t in threads:
                t.join(0.25)
            if progress:
                with lock:
                    got = sum(done.values())
                progress(got, size)
            save_state()
    except KeyboardInterrupt:
        cancelled = True
        stop.set()
        for t in threads:
            t.join(5)
    save_state()
    if cancelled:
        raise KeyboardInterrupt
    if errors:
        exc = errors[0]
        if isinstance(exc, (_NoRange, HubError)):
            raise exc
        raise HubError(tr(f"Download unterbrochen ({type(exc).__name__}), wird beim nächsten Mal fortgesetzt",
                          f"Download interrupted ({type(exc).__name__}), it resumes next time")) from exc


def write_source(folder: Path, record: dict[str, Any]) -> None:
    (folder / SOURCE_FILE).write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")


def read_source(folder: Path) -> dict[str, Any] | None:
    try:
        return json.loads((folder / SOURCE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
