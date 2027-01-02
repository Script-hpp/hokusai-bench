"""Download a fixed llama.cpp build (GitHub releases of ggml-org), so nobody has to compile it.

The list of builds (version, file, SHA-256) lives in llama_builds.toml. Every PC measures with the
same build, so numbers stay comparable. Builds go to <data dir>/llama.cpp/<tag>-<backend>/.
Vulkan runs on NVIDIA, AMD and Intel GPUs (also integrated ones) on Windows and Linux; macOS
uses Metal. A CPU build is the fallback.
"""

from __future__ import annotations

import json
import platform
import shutil
import stat
import sys
import tarfile
import tomllib
import zipfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any, Callable

import httpx

from atelier import hub
from atelier.config import data_dir

Emit = Callable[[dict[str, Any]], None]
EXE = ".exe" if sys.platform == "win32" else ""


@dataclass
class Build:
    os: str
    arch: str
    backend: str
    file: str
    size: int
    sha256: str


def builds() -> dict[str, Any]:
    data = tomllib.loads(resources.files("atelier").joinpath("llama_builds.toml").read_text("utf-8"))
    return {"version": data["version"], "tag": data["tag"], "base_url": data["base_url"],
            "builds": [Build(**b) for b in data["build"]]}


def blocked(foreign_type: int | None, cfg: dict[str, Any] | None = None) -> str | None:
    """Why the engine cannot run a model with this tensor type (gguf.foreign_type), or None.

    An own llama.cpp may know more types than our fixed build, so there only Magnitude's formats are refused.
    """
    from atelier.detect.gguf import MAGNITUDE_TYPES
    if foreign_type is None:
        return None
    if foreign_type in MAGNITUDE_TYPES:
        return hub.tr("Diese Datei hat ein eigenes Format, das nur Magnitude lesen kann. Lade eine normale GGUF-Version dieses Modells.",
                      "This file has a special format that only Magnitude can read. Download a regular GGUF version of this model.")
    if cfg and (cfg["paths"].get("prefer_own_llama_cpp") or not managed_bin_dirs()):
        return None
    return hub.tr(f"Diese Datei hat ein Format, das unsere KI-Engine nicht lesen kann (Tensor-Typ {foreign_type}). Lade eine andere GGUF-Version dieses Modells.",
                  f"This file has a format that our AI engine cannot read (tensor type {foreign_type}). Download another GGUF version of this model.")


def this_os() -> str:
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def this_arch() -> str:
    m = platform.machine().lower()
    return "arm64" if m in ("arm64", "aarch64") else "x64"


def choose(backend: str | None = None) -> Build | None:
    """Build for this PC: the wanted backend, else the GPU one (Vulkan / Metal), else CPU."""
    mine = [b for b in builds()["builds"] if b.os == this_os() and b.arch == this_arch()]
    if backend:
        return next((b for b in mine if b.backend == backend), None)
    return next((b for b in mine if b.backend != "cpu"), None) or next(iter(mine), None)


def root() -> Path:
    return data_dir() / "llama.cpp"


def install_dir(b: Build) -> Path:
    return root() / f"{builds()['tag']}-{b.backend}"


def bin_dir(folder: Path) -> Path | None:
    """Folder that holds llama-server (archives differ: flat zip on Windows, subfolder elsewhere)."""
    for cand in [folder, *sorted(p for p in folder.rglob("*") if p.is_dir())]:
        if (cand / f"llama-server{EXE}").exists():
            return cand
    return None


def installed() -> list[dict[str, Any]]:
    out = []
    if not root().exists():
        return out
    for d in sorted(root().iterdir()):
        info = d / "build.json"
        if d.is_dir() and info.exists():
            try:
                data = json.loads(info.read_text(encoding="utf-8"))
            except ValueError:
                continue
            bd = bin_dir(d)
            if bd:
                out.append({**data, "bin": str(bd)})
    return out


def managed_bin_dirs() -> list[str]:
    """Installed builds, the current tag first and GPU before CPU (for detection)."""
    tag = builds()["tag"]
    rows = installed()
    rows.sort(key=lambda r: (r.get("tag") != tag, r.get("backend") == "cpu"))
    return [r["bin"] for r in rows]


# The Linux builds link OpenSSL 3. Newer distributions may ship only a later OpenSSL, so the
# installer carries both libraries (packaging/build_core.py) and they are copied next to the
# binaries, which look in their own folder first (RUNPATH $ORIGIN).
COMPAT_LIBS = ("libssl.so.3", "libcrypto.so.3")


def compat_dir() -> Path | None:
    base = getattr(sys, "_MEIPASS", None)
    d = Path(base) / "compat" if base else None
    return d if d and d.is_dir() else None


def _system_has(lib: str) -> bool:
    import ctypes
    try:
        ctypes.CDLL(lib)
        return True
    except OSError:
        return False


def repair_libs(bin_folder: Path) -> list[str]:
    """Copy bundled OpenSSL 3 next to the llama.cpp binaries if the system lacks it (Linux only)."""
    src = compat_dir()
    if not sys.platform.startswith("linux") or not src:
        return []
    copied = []
    for lib in COMPAT_LIBS:
        if (src / lib).is_file() and not (bin_folder / lib).exists() and not _system_has(lib):
            shutil.copy2(src / lib, bin_folder / lib)
            copied.append(lib)
    return copied


def status() -> dict[str, Any]:
    b = choose()
    return {"tag": builds()["tag"], "recommended": b.backend if b else None,
            "os": this_os(), "arch": this_arch(), "installed": installed(),
            "available": [x.backend for x in builds()["builds"] if x.os == this_os() and x.arch == this_arch()]}


def _extract(archive: Path, dest: Path) -> None:
    """Unpack without letting any entry escape dest (no absolute paths, no '..', no links out)."""
    dest.mkdir(parents=True, exist_ok=True)
    base = dest.resolve()
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                target = (dest / info.filename).resolve()
                if not target.is_relative_to(base):
                    raise RuntimeError(f"unsafe path in archive: {info.filename}")
            z.extractall(dest)
    else:
        with tarfile.open(archive, "r:gz") as t:
            t.extractall(dest, filter="data")  # refuses absolute paths, '..' and links leaving dest
    if sys.platform != "win32":
        for p in dest.rglob("*"):
            if p.is_file() and not p.is_symlink() and (p.name.startswith("llama") or p.name.startswith("ggml")) \
                    and "." not in p.name:
                p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def install(backend: str | None = None, emit: Emit = lambda e: None,
            cancel: Callable[[], bool] | None = None, offline: bool = False) -> dict[str, Any]:
    if offline:
        raise hub.HubError(hub.tr("Offline-Modus: Download gesperrt", "Offline mode: downloads are blocked"))
    b = choose(backend)
    if not b:
        raise hub.HubError(hub.tr(f"Kein llama.cpp-Build für {this_os()} {this_arch()} {backend or ''}",
                                  f"No llama.cpp build for {this_os()} {this_arch()} {backend or ''}"))
    meta = builds()
    folder = install_dir(b)
    if (folder / "build.json").exists() and bin_dir(folder):
        emit({"event": "done", "backend": b.backend, "tag": meta["tag"], "bin": str(bin_dir(folder)),
              "already": True})
        return {"bin": str(bin_dir(folder)), "backend": b.backend, "tag": meta["tag"]}
    root().mkdir(parents=True, exist_ok=True)
    archive = root() / b.file
    emit({"event": "start", "file": b.file, "size": b.size, "backend": b.backend, "tag": meta["tag"]})

    def prog(done: int, total: int) -> None:
        emit({"event": "progress", "file": b.file, "done": done, "total": total})

    # Plain client: the Hugging Face token must never go to GitHub.
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, read=120)) as c:
        hub.download_file(c, "", "", b.file, archive, b.sha256, b.size, prog, cancel,
                          url=meta["base_url"] + b.file)
    emit({"event": "unpack", "file": b.file})
    tmp = folder.with_name(folder.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    _extract(archive, tmp)
    if not bin_dir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError("llama-server missing in the archive")
    shutil.rmtree(folder, ignore_errors=True)
    tmp.rename(folder)
    (folder / "build.json").write_text(json.dumps(
        {"tag": meta["tag"], "backend": b.backend, "os": b.os, "arch": b.arch, "file": b.file,
         "sha256": b.sha256, "list_version": meta["version"]}, indent=1), encoding="utf-8")
    archive.unlink(missing_ok=True)
    bd = bin_dir(folder)
    repair_libs(bd)
    emit({"event": "done", "backend": b.backend, "tag": meta["tag"], "bin": str(bd)})
    return {"bin": str(bd), "backend": b.backend, "tag": meta["tag"]}


def remove(backend: str) -> bool:
    b = choose(backend)
    if not b or not install_dir(b).exists():
        return False
    shutil.rmtree(install_dir(b))
    return True
