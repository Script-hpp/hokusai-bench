"""New versions from the GitHub releases of this project, for the app and for the command `hokusai`.

Once a day it asks GitHub for the latest release. That sends nothing but the request itself; [updates] check = false in bench.toml turns it off.
It installs only when the user says so, and only a file whose SHA-256 is the one GitHub lists.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from atelier import __version__
from atelier.config import data_dir
from atelier.hub import tr

REPO = "Script-hpp/hokusai-bench"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = tuple(f"https://github.com/{r}/releases/download/" for r in (REPO, "Script-hpp/hokusai-lab"))  # the second is for the day this repository is renamed
DAY = 86400


class UpdateError(RuntimeError):
    pass


def number(version: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(map(int, m.groups())) if m else ()


def kind() -> str:
    """How this Hokusai came to the PC, which decides how a new one does."""
    if not getattr(sys, "frozen", False):
        where = Path(sys.prefix).as_posix()
        return "uv" if "/uv/tools/" in where else "pipx" if "/pipx/venvs/" in where else "source"
    if sys.platform == "win32":
        return "msi" if any(p and sys.executable.lower().startswith(p.lower()) for p in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))) else "exe"
    if sys.platform == "darwin":
        return "dmg"
    if os.environ.get("APPIMAGE"):
        return "AppImage"
    return "deb" if shutil.which("dpkg") and not shutil.which("rpm") else "rpm"


def ending(how: str) -> str:
    return {"exe": "-setup.exe"}.get(how, f".{how}")


def ask() -> dict[str, Any]:
    import httpx
    try:
        r = httpx.get(API, timeout=10, headers={"User-Agent": "hokusai", "Accept": "application/vnd.github+json"}, follow_redirects=True)
        r.raise_for_status()
        d = r.json()
        return {"version": d["tag_name"].lstrip("v"), "url": d["html_url"], "files": [{"name": a["name"], "url": a["browser_download_url"], "size": a["size"], "sha256": (a.get("digest") or "").removeprefix("sha256:")} for a in d["assets"]]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise UpdateError(tr("GitHub antwortet nicht, später noch einmal versuchen.", "GitHub does not answer, try again later.")) from exc


def latest(cfg: dict[str, Any], now: bool = False) -> dict[str, Any]:
    """{version, new, how, url}. Asks GitHub at most once a day, unless the user wants to know now."""
    keep, last = data_dir() / "update.json", {}
    try:
        last = json.loads(keep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if now or cfg.get("updates", {}).get("check", True) and not 0 <= time.time() - last.get("at", 0) < DAY:
        last = {**ask(), "at": time.time()}
        keep.write_text(json.dumps(last), encoding="utf-8")
    how = kind()
    return {"version": last.get("version") or __version__, "new": bool(number(last.get("version", ""))) and number(last["version"]) > number(__version__) and how != "source",
            "how": how, "url": last.get("url", ""), "now": __version__}


def fetch(file: dict[str, Any], folder: Path, progress: Callable[[int, int], None]) -> Path:
    import httpx
    if not file["url"].startswith(FILES) or not re.fullmatch(r"[\w.-]+", file["name"]) or not re.fullmatch(r"[0-9a-f]{64}", file["sha256"]):
        raise UpdateError(tr("GitHub nennt keine Prüfsumme für diese Datei. Lade sie von Hand.", "GitHub lists no checksum for this file. Download it by hand."))
    folder.mkdir(parents=True, exist_ok=True)
    path, part, digest, done = folder / file["name"], folder / (file["name"] + ".part"), hashlib.sha256(), 0
    try:
        with httpx.stream("GET", file["url"], timeout=30, follow_redirects=True, headers={"User-Agent": "hokusai"}) as r, part.open("wb") as out:
            r.raise_for_status()
            for block in r.iter_bytes(1 << 20):
                done += len(block)
                if done > file["size"]:
                    break
                out.write(block)
                digest.update(block)
                progress(done, file["size"])
        if done != file["size"] or digest.hexdigest() != file["sha256"]:
            raise UpdateError(tr("Der Download ist beschädigt und wurde gelöscht.", "The download is damaged and was deleted."))
        part.replace(path)
    except (httpx.HTTPError, OSError) as exc:
        raise UpdateError(tr(f"Der Download ist fehlgeschlagen: {exc}", f"The download failed: {exc}")) from exc
    finally:
        part.unlink(missing_ok=True)
    return path


def command(how: str, version: str) -> list[str]:
    source = f"git+https://github.com/{REPO}@v{version}"
    return ["uv", "tool", "install", "--force", source] if how == "uv" else ["pipx", "install", "--force", source]


def install(progress: Callable[[int, int], None] = lambda done, total: None) -> str:
    """Install the latest release. Returns what the user should do now."""
    new, how = ask(), kind()
    if not number(new["version"]):
        raise UpdateError(tr("Diese Version ist nicht lesbar.", "This version cannot be read."))
    if number(new["version"]) <= number(__version__):
        return tr(f"{__version__} ist die neueste Version.", f"{__version__} is the latest version.")
    if how == "source":
        return tr("Diese Version läuft aus dem Quellcode: git pull", "This version runs from its source code: git pull")
    if how in ("uv", "pipx"):
        cmd = command(how, new["version"])
        if sys.platform == "win32" or not shutil.which(cmd[0]):  # Windows cannot replace a program that runs
            return tr("Beende Hokusai und führe aus: ", "Quit Hokusai and run: ") + " ".join(cmd)
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=900)
        if r.returncode:
            raise UpdateError((r.stderr.strip().splitlines() or ["?"])[-1][:300])
        return tr(f"{new['version']} ist installiert und gilt ab dem nächsten Start.", f"{new['version']} is installed and counts from the next start.")
    file = next((f for f in new["files"] if f["name"].endswith(ending(how))), None)
    if not file:
        raise UpdateError(tr("Für dieses System gibt es noch keine Datei.", "There is no file for this system yet."))
    path = fetch(file, data_dir() / "updates", progress)
    again = tr("Danach Hokusai neu starten.", "Then start Hokusai again.")
    if how == "AppImage":
        old = Path(os.environ["APPIMAGE"])
        part = old.with_name(old.name + ".new")
        try:
            shutil.copyfile(path, part)
            part.chmod(0o755)
            part.replace(old)  # the running one keeps its file until it ends
        except OSError as exc:
            part.unlink(missing_ok=True)
            raise UpdateError(tr(f"{old} lässt sich nicht ersetzen: {exc.strerror}", f"{old} cannot be replaced: {exc.strerror}")) from exc
        path.unlink(missing_ok=True)
        return tr(f"{new['version']} ist installiert und gilt ab dem nächsten Start.", f"{new['version']} is installed and counts from the next start.")
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - the installer we checked
        return tr("Das Installationsprogramm ist offen. ", "The installer is open. ") + again
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
        return tr("Ziehe Hokusai in den Ordner Programme. ", "Drag Hokusai into the folder Applications. ") + again
    tool = next((t for t in (("dnf", "zypper") if how == "rpm" else ("apt-get",)) if shutil.which(t)), None)
    if tool and shutil.which("pkexec"):  # the system asks for the password
        r = subprocess.run(["pkexec", tool, "install", "-y", str(path)], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            return tr(f"{new['version']} ist installiert und gilt ab dem nächsten Start.", f"{new['version']} is installed and counts from the next start.")
        if r.returncode in (126, 127):
            raise UpdateError(tr(f"Nicht erlaubt. Die Datei liegt hier: {path}", f"Not allowed. The file is here: {path}"))
        raise UpdateError((r.stderr.strip().splitlines() or ["?"])[-1][:300])
    subprocess.Popen(["xdg-open", str(path)])
    return tr("Die Paketverwaltung ist offen. ", "The package manager is open. ") + again
