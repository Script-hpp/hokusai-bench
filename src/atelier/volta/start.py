"""Start what lies in the project: a program with its output and input in the app, or a page in the browser.

Works beside an order and needs no model. A program runs in the same box as Volta's commands (tools.py) where there is
one. A page goes to the user's own browser, not into the app window: code written by a model must not get near the
commands of the app. Its server listens on 127.0.0.1 only and wants a random key.

Events: starts {items} · began {name, boxed} · out {text} · ended {code, stopped} (code None: stopped)
"""

from __future__ import annotations

import codecs
import functools
import hmac
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from atelier import winbox
from atelier.volta import tools as T

WINDOW = re.compile(r"^\s*(?:import|from)\s+(tkinter|turtle|pygame|arcade|pyglet|kivy|PyQt\d|PySide\d|customtkinter)\b", re.M)
SERVES = re.compile(r"^\s*(?:import|from)\s+(flask|fastapi|django|streamlit|gradio|bottle|aiohttp\.web)\b", re.M)
MAIN = re.compile(r"^if __name__\s*==", re.M)
BUILT = (("Cargo.toml", "cargo run", "tool"), ("go.mod", "go run .", "tool"))  # built and started by their own tool
FIRST = ("main", "app", "game", "run", "start")


def starts(root: Path) -> list[dict[str, Any]]:
    """What can be started, best guess first."""
    found = []
    for f in T.files(root):
        name = T.rel(root, f)
        if name.count("/") > 1 or f.suffix.lower() not in (".html", ".htm", ".py", ".js", ".mjs") or not f.resolve().is_relative_to(root):
            continue
        stem, deep = f.stem.lower(), name.count("/")
        if f.suffix.lower() in (".html", ".htm"):
            found.append((deep, stem != "index", name, "page"))
        elif stem.startswith(("test_", "conftest", "setup", "__")) or stem.endswith(("_test", ".test", ".config")) or "test" in name.split("/")[0].lower():
            continue
        elif f.suffix == ".py":
            text = T.text_of(f) or ""
            if MAIN.search(text) or stem in FIRST:
                found.append((deep, stem not in FIRST, name, "serves" if SERVES.search(text) else "window" if WINDOW.search(text) else "program"))
        elif stem in (*FIRST, "index"):
            found.append((deep, stem not in FIRST, name, "node"))
    if any(k == "page" for *_, k in found):
        found = [x for x in found if x[3] != "node"]  # scripts of the page
    if not found:  # a single script without the usual ending
        single = [f for f in root.glob("*.py") if f.is_file() and not f.stem.startswith(("test_", "conftest", "setup", "__"))]
        if len(single) == 1:
            text = T.text_of(single[0]) or ""
            found = [(0, False, single[0].name, "serves" if SERVES.search(text) else "window" if WINDOW.search(text) else "program")]
    made = [(0, False, name, kind) for file, name, kind in BUILT if (root / file).is_file()]
    return [{"name": n, "kind": k} for _, _, n, k in made + sorted(found)[:12]]


def argv(root: Path, item: dict[str, Any]) -> list[str]:
    if item["kind"] == "tool":
        tool, *rest = item["name"].split()
        return [shutil.which(tool, path=T.search_path()) or tool, *rest]
    name = item["name"] if not item["name"].startswith("-") else "./" + item["name"]
    if item["kind"] == "node":
        tool = shutil.which("node")
        if not tool:
            raise T.ToolError("Node.js is not installed on this PC, this program needs it")
        return [tool, name]
    own = next((p for p in (root / ".venv/bin/python", root / "venv/bin/python", root / ".venv/Scripts/python.exe", root / "venv/Scripts/python.exe") if p.exists()), None)
    tool = str(own) if own else shutil.which("python3") or shutil.which("python") or shutil.which("py")
    if not tool:
        raise T.ToolError("Python is not installed on this PC, this program needs it")
    return [tool, "-u", name]


class _Pages(SimpleHTTPRequestHandler):
    key = ""
    # On Windows another program may have changed what .js means, and then browsers refuse modules.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".wasm": "application/wasm", ".svg": "image/svg+xml"}

    def do_GET(self) -> None:  # noqa: N802
        url, jar = urlsplit(self.path), f"volta{self.server.server_address[1]}"
        given = parse_qs(url.query).get("volta-key", [""])[0]
        if given and hmac.compare_digest(given.encode(), self.key.encode()):
            self.send_response(303)
            self.send_header("Set-Cookie", f"{jar}={self.key}; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("Location", "/" + url.path.lstrip("/"))
            self.end_headers()
            return
        have = SimpleCookie(self.headers.get("Cookie", "")).get(jar)
        parts = [p for p in unquote(url.path).split("/") if p]
        real = Path(self.translate_path(self.path)).resolve()
        if not have or not hmac.compare_digest(have.value.encode(), self.key.encode()):
            self.send_error(403)
        elif any(p.startswith(".") for p in parts) or not real.is_relative_to(Path(self.directory).resolve()):
            self.send_error(404)
        else:
            super().do_GET()

    do_HEAD = do_GET

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")  # a changed file shows after a reload
        super().end_headers()

    def list_directory(self, path: Any) -> None:
        self.send_error(404)

    def log_message(self, *a: Any) -> None:
        pass


class Starter:
    """At most one program and one page server, both for the open project."""

    def __init__(self, say: Callable[..., None]):
        self.say = say
        self.proc: subprocess.Popen | None = None
        self.now: dict[str, Any] = {}
        self.web: ThreadingHTTPServer | None = None
        self.lock = threading.Lock()

    def start(self, root: Path, name: str, home_dir: Path | None = None) -> None:
        item = next((s for s in starts(root) if s["name"] == name), None)
        if not item:
            raise T.ToolError(f"{name} is not there any more")
        if item["kind"] == "serves":
            raise T.ToolError(f"{name} is a web server of its own. Volta cannot start those yet, start it in a terminal")
        if item["kind"] == "page":
            return self.page(root, name)
        with self.lock:
            self.end()
            args = argv(root, item)
            env = {**T.clean_env(), "TERM": "xterm", "PYTHONUNBUFFERED": "1"}
            how: dict[str, Any] = {"start_new_session": True} if sys.platform != "win32" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | 0x0800_0000}
            locked = T.boxed()
            p: Any
            if locked and sys.platform == "win32":
                p = self._windows(root, args, home_dir, lambda t: self.say("notice", message=t))
            else:
                p = subprocess.Popen(T.box(root, shlex.join(args), window=item["kind"] == "window", home_dir=home_dir) if locked else args, cwd=root, env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **how)
            self.proc = p
            self.now = {"name": name, "boxed": locked, "window": item["kind"] == "window"}
            self.say("began", **self.now)
            threading.Thread(target=self._read, args=(p,), daemon=True).start()

    @staticmethod
    def _windows(root: Path, args: list[str], home_dir: Path | None, heard: Callable[[str], None]) -> winbox.Boxed:
        """In the container, with pipes like those of Popen. The sandbox brings its own Python and Node, so those go by name."""
        if not Path(args[0]).is_relative_to(root):
            args = [{"py": "python", "python3": "python"}.get(n := Path(args[0]).stem.lower(), n), *args[1:]]
        (in_read, in_write), (out_read, out_write) = os.pipe(), os.pipe()
        try:
            p = T.win_box(root, winbox.shell(subprocess.list2cmdline(args)), in_read, out_write, home_dir, extra={"PYTHONUNBUFFERED": "1"}, heard=heard)
        except BaseException:
            os.close(in_write)
            os.close(out_read)
            raise
        finally:
            os.close(in_read)
            os.close(out_write)
        p.stdin, p.stdout = os.fdopen(in_write, "wb"), os.fdopen(out_read, "rb", buffering=0)
        return p

    def again(self) -> None:
        """For a page that was loaded again: a program is still running. Its output so far is gone."""
        if self.proc:
            self.say("began", **self.now)

    def _read(self, p: subprocess.Popen) -> None:
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        while data := os.read(p.stdout.fileno(), 16_384):
            if text := dec.decode(data):
                if self.proc is p:
                    self.say("out", text=text)
            time.sleep(0.03)  # an endless loop of prints must not drown the app
        p.stdout.close()
        code = p.wait()
        if self.proc is p:
            self.proc = None
            self.say("ended", code=code)

    def type(self, text: str) -> None:
        p = self.proc
        if p and p.poll() is None:
            try:
                p.stdin.write((text + "\n").encode("utf-8"))
                p.stdin.flush()
            except (OSError, ValueError):
                pass  # it ended just now

    def end(self) -> None:
        p, self.proc = self.proc, None
        if not p:
            return
        if p.poll() is None:
            try:
                if isinstance(p, winbox.Boxed):
                    p.kill()
                elif sys.platform == "win32":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                else:
                    os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait(timeout=10)
        self.say("ended", code=None)

    def page(self, root: Path, name: str) -> None:
        from urllib.parse import quote
        if not self.web or self.web.root != root:
            self.close_page()
            handler = type("Pages", (_Pages,), {"key": secrets.token_urlsafe(24)})
            self.web = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(root)))
            self.web.daemon_threads, self.web.root, self.web.key = True, root, handler.key
            threading.Thread(target=self.web.serve_forever, daemon=True).start()
        webbrowser.open(f"http://127.0.0.1:{self.web.server_address[1]}/{quote(name)}?volta-key={self.web.key}")

    def close_page(self) -> None:
        if self.web:
            self.web.shutdown()
            self.web.server_close()
            self.web = None

    def close(self) -> None:
        with self.lock:
            self.end()
        self.close_page()


def show_folder(root: Path) -> None:
    if sys.platform == "win32":
        os.startfile(root)  # noqa: S606 - a folder
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(root)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
