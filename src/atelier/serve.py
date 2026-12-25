"""`bench serve`: one local model behind an OpenAI-compatible address, with the settings Darwin measured. For editors and own programs."""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from atelier.euler.studio import Refused
from atelier.volta.studio import Volta

PORT = 11500


def key(folder: Path, new: bool = False) -> str:
    """A random key that stays the same between starts, so a program needs it only once."""
    f = folder / "serve.key"
    if not new and f.is_file() and len(old := f.read_text(encoding="utf-8").strip()) >= 24:
        return old
    folder.mkdir(parents=True, exist_ok=True)
    f.unlink(missing_ok=True)
    k = secrets.token_urlsafe(24)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        fh.write(k)
    return k


def is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != 0


def another() -> bool:
    """Whether a llama-server already runs, for example that of the app. Never two models at the same time."""
    cmd = ["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/NH"] if sys.platform == "win32" else ["pgrep", "-x", "llama-server"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=10).stdout
        return "llama-server" in out if sys.platform == "win32" else bool(out.strip())
    except (OSError, subprocess.SubprocessError):
        return False


class Server(Volta):
    def __init__(self, cfg: dict, port: int, ctx: int | None = None):
        super().__init__(cfg, say=lambda *a, **k: None)
        self.port, self.ctx = port, ctx or self.ctx
        self.key = key(self.root)

    def started(self, name: str, new: Callable[[], Any]) -> Any:
        def at_port() -> Any:
            s = new()
            s.port, s.api_key = self.port, self.key
            s.args = [*s.args, "--alias", name]
            return s
        return super().started(name, at_port)


def run(cfg: dict, model: str | None, port: int, ctx: int | None, out: Callable[[str], None]) -> int:
    if not is_free(port):
        out(f"Port {port} ist belegt. Wähle einen anderen mit --port.")
        return 1
    if another():
        out("Es ist schon ein Modell geladen, zum Beispiel in der App. Entlade es zuerst („Unload“ in Volta).")
        return 1
    s = Server(cfg, port, ctx)
    try:
        name = model or s.best()
        if not name:
            out("Kein Modell passt in den freien Speicher.")
            return 1
        if s.info(name).get("plugin"):
            out("Dieses Modell läuft auf einem anderen PC. Starte bench serve dort.")
            return 1
        out(f"Lade {name} …")
        s.load(name)
        out(f"\n{name} ist bereit.\n\n  Adresse    http://127.0.0.1:{port}/v1\n  Schlüssel  {s.key}\n  Modell     {name}\n\nNur dieser PC erreicht die Adresse. Ende mit Strg+C.")
        while s.server.proc.poll() is None:
            time.sleep(0.5)
        out("Der Server hat sich beendet. Protokoll: " + str(s.root / "server.log"))
        return 1
    except Refused as exc:
        out(str(exc))
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        s.close()
