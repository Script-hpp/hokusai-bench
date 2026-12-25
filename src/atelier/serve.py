"""`bench serve`: one local model behind an OpenAI-compatible address, with the settings Darwin measured. For editors and own programs."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from atelier.euler.studio import Refused
from atelier.hub import tr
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


def this_pc() -> list[str]:
    """What a user wants to know about the PC that does the work. No name of the PC or of the user."""
    from atelier import detect
    m = detect.memory()
    cards = [re.sub(r"^(NVIDIA|AMD|Intel)(\(R\))? (GeForce )?", "", str(g.get("name") or "")).replace(",", " ").strip() for g in m["gpus"]]
    return [*(c for c in cards if c), *([f"{round(m['ram_total_mb'] / 1024)} GB RAM"] if m.get("ram_total_mb") else [])]


class Server(Volta):
    def __init__(self, cfg: dict, port: int, ctx: int | None = None, once: bool = False):
        """once: a key for this run only, which is not saved."""
        super().__init__(cfg, say=lambda *a, **k: None)
        self.port, self.ctx = port, ctx or self.ctx
        self.key = secrets.token_urlsafe(24) if once else key(self.root)

    def started(self, name: str, new: Callable[[], Any]) -> Any:
        def at_port() -> Any:
            s = new()
            s.port, s.api_key = self.port, self.key
            s.args = [*s.args, "--alias", name, "--tags", ",".join(this_pc())]  # only who has the key can read them
            return s
        return super().started(name, at_port)


class Share:
    """A model of this PC for another one, through a plugin that gives out a code. The server itself stays closed to
    the network and wants the key that is in the code."""

    def __init__(self, cfg: dict, plugin: str, model: str, fresh: bool = False, stopped: Callable[[], bool] = lambda: False):
        from atelier import plugins
        keys = plugins.share_keys(plugin, fresh)
        if another():
            raise Refused(tr("Es ist schon ein Modell geladen. Entlade es zuerst.", "A model is loaded already. Unload it first."))
        self.plugin, self.model, self.link = plugin, model, None
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.server, over = Server(cfg, port, once=True), threading.Event()
        self.server.key = keys["key"]
        if not any(m["name"] == model for m in self.server.models()):
            raise Refused(tr("Dieses Modell liegt nicht auf diesem PC.", "This model is not on this PC."))

        def watch() -> None:
            while not over.wait(0.2):
                if stopped():
                    self.server.stop.set()
                    if self.server.loading:
                        self.server.loading.stop()
        threading.Thread(target=watch, daemon=True).start()
        try:
            self.server.fit(model)
            self.server.load(model)
            self.link = plugins.share(plugin, port, keys)
        except BaseException as exc:
            self.stop()
            if stopped():
                raise Refused(tr("Abgebrochen.", "Stopped.")) from None
            if isinstance(exc, plugins.PluginError):
                raise Refused(str(exc)) from None
            raise
        finally:
            over.set()

    @property
    def code(self) -> str:
        return self.link.code

    def alive(self) -> bool:
        return bool(self.link and self.link.alive() and self.server.server and self.server.server.proc.poll() is None)

    def stop(self) -> None:
        if self.link:
            self.link.stop()
        self.server.close()


def tell(event: str, **data: Any) -> None:
    print(json.dumps({"event": event, **data}), flush=True)


def offer(cfg: dict) -> int:
    """`--list`: the models of this PC, for Volta on another one."""
    from atelier import darwin
    s = Volta(cfg, say=lambda *a, **k: None)
    here = [m for m in s.usable() if not m.get("away")]
    tell("models", pc=this_pc(), models=[{"id": m["name"], "ctx": max((r["size"] for r in m["rooms"] if r["fits"] and r["size"] <= s.wish()), default=0) or s.ctx, "thinks": m["thinks"],
                            "fits": m["fits"], "need_mb": m["need_mb"], "chosen": m["name"] == darwin.chosen()} for m in here])
    return 0


def attached(cfg: dict, model: str, port: int, ctx: int | None, lang: str, stdin: Any = None) -> int:
    """`--attached`: Volta on another PC started this over SSH. It ends, and the model leaves the memory, when that
    connection ends, however it ends: then stdin is closed."""
    os.environ["ATELIER_LANG"] = lang
    if not is_free(port):
        tell("error", message=f"Port {port} is in use.", again=True)
        return 1
    if another():
        tell("error", message=tr("Dort ist schon ein Modell geladen, zum Beispiel in der App. Entlade es zuerst.", "A model is already loaded there, for example in the app. Unload it first."))
        return 1
    s, over = Server(cfg, port, ctx, once=True), threading.Event()

    def watch() -> None:
        while (stdin or sys.stdin).readline():
            pass
        over.set()
        s.stop.set()
        if s.loading:
            s.loading.stop()
    threading.Thread(target=watch, daemon=True).start()
    try:
        if not ctx:
            s.fit(model)
        s.load(model)
        tell("ready", key=s.key)
        while s.server.proc.poll() is None and not over.wait(0.3):
            pass
        return 0
    except Exception as exc:  # noqa: BLE001 - the other PC shows the reason
        tell("error", message=str(exc)[:400])
        return 1
    finally:
        s.close()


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
