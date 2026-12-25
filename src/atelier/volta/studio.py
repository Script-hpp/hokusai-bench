"""Volta as a running process for the app (JSON lines), and in the terminal.

Commands: hello · attach (at once, also during an order: the page was loaded again) · browse {path} · open {project, new, chat} · create {name, path} · task {text, model, plan: {parts, skip} goes on with the plan of the chat, mode: ask | edit | auto | plan, think: off | short | long | max} · answer {id, value: yes | always | no} · undo {id} · unload · context {size} (at once, 0: as much as fits) · mcp_list (at once) · hooks {do: add | switch | remove, when, command, here, id, on} (at once) · mcp {do: add | switch | remove | check, name, text, keys, on} · stop
          At once, also during an order (start.py): start {name} · type {text} · end · reveal · hurry (stop thinking, answer) · note {text} (a message for the running order)
Events:   hello · folder {path, parent, folders} · project {path, name, boxed, empty, chat, chats, working} · error · done (ends every command) · and those of agent.py

A conversation lies in <data_dir>/volta/<project>/<time>/: events.jsonl, messages.json and one file per change for undo.
"""

from __future__ import annotations

import hashlib
import json
import queue
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from atelier import plugins
from atelier.client import ChatClient
from atelier.euler.studio import SIZES, Refused, Studio, emit
from atelier.hub import tr
from atelier.euler.studio import Stopped
from atelier.server import ServerError
from atelier.volta import tools as T
from atelier.volta.agent import THINK, Agent
from atelier.volta.hooks import MOMENTS, Hooks
from atelier.volta.mcp import Servers, found
from atelier.volta.tools import ToolError
from atelier.volta.pictures import clipboard
from atelier.volta.start import Starter, show_folder, starts


def HOME() -> Path:  # noqa: N802 - new projects start here
    return Path.home() / "Hokusai"


class Volta(Studio):
    """Finds, checks and loads models like Euler; at any time one model."""
    ctx = 32768
    space = "volta"

    def __init__(self, cfg: dict, say: Callable[..., None] = emit):
        super().__init__(cfg)
        self.root.mkdir(parents=True, exist_ok=True)
        self.say, self.agent, self.answers = say, None, queue.Queue()
        self.working, self.asked, self.wished = False, None, -1
        self.link: Any = None  # to a model on another PC
        self.shared: Any = None  # a model of this PC that another one uses (serve.Share)
        self.starter = Starter(say)
        self.hooks = Hooks(self.root / "hooks.json")
        self.others = Servers(self.root / "mcp.json", lambda t: self.say("notice", message=t))

    # -- models on other PCs (atelier.plugins) ----------------------------------------------
    def usable(self) -> list[dict]:
        """The models of this PC, then those of plugins. They need no memory here."""
        return super().usable() + [{"name": m["name"], "need_mb": m.get("need_mb", 0), "fits": m.get("fits", True), "tight": False, "rank": 99, "tested": False, "thinks": m["thinks"], "sees": False,
                                    "rooms": [{"size": m["ctx"], "need_mb": 0, "fits": True}], "away": m["title"]} for m in plugins.models()]

    def info(self, name: str) -> dict:
        return next((m for m in [*self.models(), *plugins.models()] if m["name"] == name), {})

    @property
    def away(self) -> bool:
        return isinstance(self.model, str) and self.link is not None

    def load(self, name: str) -> None:
        model = next((m for m in plugins.models() if m["name"] == name), None)
        if model is None:
            if self.sharing():
                raise Refused(tr("Dieser PC teilt gerade ein Modell. Beende das zuerst unter „Tools“, „Plugins“.", "This PC shares a model now. Stop that first under “Tools”, “Plugins”."))
            return super().load(name)
        if self.model == name and self.link and self.link.alive():
            return
        self.unload()  # never two models at the same time
        self.say("status", phase="load", model=name)
        try:
            link, now = plugins.connect(model, lambda link: setattr(self, "loading", link))  # so that the user can stop it
        except plugins.PluginError as exc:
            if self.stop.is_set():
                raise Stopped from None
            raise Refused(str(exc)) from None
        finally:
            self.loading = None
        self.link, self.model, self.size, self.ctx = link, name, now["ctx"], now["ctx"]
        self.client = ChatClient(link.base_url, link.key, model["id"], timeout_s=600)

    def unload(self) -> None:
        super().unload()
        if self.link:
            self.link.stop()
            self.link = None

    def sharing(self) -> dict[str, str] | None:
        if self.shared and not self.shared.alive():
            self.unshare()
        return {"plugin": self.shared.plugin, "model": self.shared.model, "code": self.shared.code} if self.shared else None

    def unshare(self) -> None:
        if self.shared:
            self.shared.stop()
            self.shared = None

    def share(self, name: str, model: str, fresh: bool) -> None:
        from atelier.serve import Share
        self.unshare()
        self.unload()  # never two models at the same time
        self.shared = Share(self.cfg, name, model, fresh, self.stop.is_set)

    def look_there(self, name: str) -> None:
        """How the other PC is doing, for the display."""
        now, problem = None, ""
        try:
            now = plugins.look(name)
        except Exception as exc:  # noqa: BLE001 - this is only a display
            problem = str(exc)[:300]
        self.say("plugin_pc", name=name, now=now, problem=problem)

    def plugin(self, cmd: dict[str, Any]) -> None:
        """Add, remove or switch a plugin. Problems go to the form and not into the chat."""
        problem, offers, name, does = "", None, str(cmd.get("name") or ""), str(cmd.get("do") or "")
        try:
            if does == "find":
                offers = plugins.offered()
            elif self.away and self.model.endswith("@" + name):
                self.unload()
            if does in ("add", "remove", "unshare") and self.shared and self.shared.plugin == name:
                self.unshare()
            if does in ("share", "newcode"):
                self.share(name, str(cmd.get("model") or ""), does == "newcode")
            elif does == "add":
                plugins.add(name)
            elif does == "remove":
                plugins.remove(name)
            elif does == "on":
                plugins.switch_on(name, cmd["settings"] if isinstance(cmd.get("settings"), dict) else {})
            elif does == "off":
                plugins.switch_off(name)
        except (plugins.PluginError, Refused, ServerError, OSError) as exc:
            problem = str(exc)
        self.say("plugins", plugins=plugins.shown(), offers=offers, shared=self.sharing(), does=does, name=name, problem=problem)

    def wish(self) -> int:
        """The context the user chose, for the app and the terminal. 0: as much as fits."""
        try:
            n = json.loads((self.root / "settings.json").read_text(encoding="utf-8"))["context"]
            return n if n in (0, *SIZES) else Volta.ctx
        except (OSError, ValueError, KeyError, TypeError):
            return Volta.ctx

    def choose(self, size: int) -> None:
        """Counts from the next order on."""
        if size not in (0, *SIZES):
            raise Refused(tr("Diese Größe gibt es nicht.", "There is no such size."))
        (self.root / "settings.json").write_text(json.dumps({"context": size}), encoding="utf-8")
        self.say("context", size=size)

    def fit(self, name: str) -> None:
        """The context for the next load: what the user chose, or the largest size below it that fits."""
        if any(m["name"] == name for m in plugins.models()):
            return  # the other PC decides
        want = self.wish()
        if self.model == name and self.size and want == self.wished:
            return  # it runs already. Free memory changes all the time, that must not load it again
        rooms = next((m["rooms"] for m in self.usable() if m["name"] == name), [])
        some = [r["size"] for r in rooms if r["fits"] and (not want or r["size"] <= want)]
        self.ctx, self.wished = max(some, default=min((r["size"] for r in rooms), default=Volta.ctx)), want
        if want and self.ctx < want:
            self.say("notice", message=tr(f"Kontext: {self.ctx:,} statt {want:,} Token, mehr geht mit diesem Modell gerade nicht.", f"Context: {self.ctx:,} instead of {want:,} tokens, this model cannot have more right now."))

    def tuned(self, model: dict) -> dict | None:
        """The newest settings measured for this file with this llama.cpp."""
        from atelier.detect import llama_cpp
        from atelier.tuning import TuningStore
        commit = (llama_cpp(self.cfg) or {}).get("commit")
        fits = [v for k, v in TuningStore().data.items() if f"|{model['name']}|{model['file_size']}|" in k and f"|{commit}|" in k and v.get("server_args") is not None]
        return max(fits, key=lambda v: v.get("created") or "", default=None)

    def best(self) -> str | None:
        from atelier import darwin
        ok = [m for m in self.usable() if m["fits"] and not m.get("away")]  # only the user sends work to another PC
        if (mine := darwin.chosen()) in [m["name"] for m in ok]:
            return mine
        return next((m["name"] for m in sorted(ok, key=lambda m: m["tight"]) if m["tested"]), ok[0]["name"] if ok else None)

    def folder(self, root: Path) -> Path:
        name = re.sub(r"[^\w-]+", "-", root.name)[:40] or "project"
        return self.root / f"{name}-{hashlib.sha256(str(root).encode()).hexdigest()[:8]}"

    def create(self, name: str, path: str = "") -> None:
        """A new folder, by default below ~/Hokusai, and open it."""
        name = name.strip()
        if not re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]{1,60}", name) or name.strip(". ") != name:
            raise Refused(tr("Dieser Name geht nicht als Ordnername.", "This name does not work as a folder name."))
        root = (Path(path).expanduser() if path else HOME()) / name
        if root.exists():
            raise Refused(tr(f"{root} gibt es schon. Öffne den Ordner oder nimm einen anderen Namen.", f"{root} is already there. Open it, or choose another name."))
        try:
            root.mkdir(parents=True)
        except OSError as exc:
            raise Refused(tr(f"Der Ordner ließ sich nicht anlegen: {exc.strerror}", f"The folder could not be created: {exc.strerror}")) from None
        self.open_project(str(root), new=True)

    def chats(self, root: Path) -> list[dict[str, Any]]:
        """Conversations in this project, newest first, named after their first order."""
        out = []
        for f in sorted(self.folder(root).glob("*/events.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:30]:
            with f.open(encoding="utf-8", errors="replace") as lines:
                for line in lines:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get("event") == "task":
                        out.append({"id": f.parent.name, "title": e["text"], "at": f.stat().st_mtime})
                        break
        return out

    def open_project(self, path: str, new: bool = False, chat: str = "") -> None:
        root = Path(path).expanduser().resolve()
        if not root.is_dir():
            raise Refused(tr(f"Den Ordner {path} gibt es nicht.", f"There is no folder {path}."))
        if root == Path.home() or root == Path(root.anchor):
            raise Refused(tr("Bitte einen Projektordner wählen, nicht den ganzen Rechner.", "Choose a project folder, not your whole PC."))
        chats = self.chats(root)
        old = next((c["id"] for c in chats if c["id"] == chat or not chat), None) if not new else None
        home = self.folder(root) / old if old else self.folder(root) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        (self.folder(root) / "project.json").parent.mkdir(parents=True, exist_ok=True)
        (self.folder(root) / "project.json").write_text(json.dumps({"path": str(root), "name": root.name, "at": time.time()}), encoding="utf-8")
        if self.agent and self.agent.root != root:
            self.starter.close()
        self.agent = Agent(root, home, self.say, self.ask, self.stop.is_set)
        self.show()

    def show(self) -> None:
        """The whole conversation again, for a page that knows nothing yet."""
        root, chats = self.agent.root, self.chats(self.agent.root)
        old = self.agent.home.name
        self.say("project", path=str(root), name=root.name, boxed=T.boxed(), empty=not T.files(root),
                 chat=old if any(c["id"] == old for c in chats) else "", chats=chats, working=self.working, notes=True)
        self.say("starts", items=starts(root))
        self.names()
        self.starter.again()
        events = self.agent.events()
        cut = bool(events) and events[-1]["event"] != "idle" and not self.working
        for e in events:
            self.say(e.pop("event"), **{k: v for k, v in e.items() if k != "at"})
        if cut:
            self.say("error", message="This order was cut off when the app closed. Write “go on” and Volta continues.")
        for n in list(self.agent.notes):
            self.say("note", state="wait", **n)
        if not self.working:
            self.say("idle")  # also when the last order ended with a crash
        elif self.loading:
            self.say("status", phase="load", model=Path(self.loading.args[1]).parent.name)
        elif self.asked:
            self.say("ask", **self.asked)

    def names(self) -> None:
        """Files to choose from after an @ in the message."""
        self.say("skills", items=[{k: v for k, v in s.items() if k != "folder"} for s in self.agent.skills.all()], place=str(self.root / "skills"))
        self.say("files", items=[T.rel(self.agent.root, f) for f in T.files(self.agent.root)[:4000]])

    def where(self) -> dict[str, Any] | None:
        """The open project and chat, for the sidebar."""
        return {"path": str(self.agent.root), "chat": self.agent.home.name, "chats": self.chats(self.agent.root)} if self.agent else None

    def recent(self) -> list[dict[str, Any]]:
        out = []
        for f in self.root.glob("*/project.json"):
            try:
                p = json.loads(f.read_text(encoding="utf-8"))
                if Path(p["path"]).is_dir():
                    out.append({**p, "last": ""})
            except (OSError, ValueError, KeyError):
                continue
        out = sorted(out, key=lambda p: -p["at"])[:100]
        for p in out[:8]:  # the title of the last chat means reading files: only where it is seen at once
            p["last"] = next((c["title"] for c in self.chats(Path(p["path"]))), "")
        return out

    def browse(self, path: str) -> None:
        """Folders to choose from. The app has no file dialog of the system."""
        here = Path(path).expanduser().resolve() if path else Path.home()
        try:
            names = sorted((p for p in here.iterdir() if p.is_dir() and not p.name.startswith((".", "$"))), key=lambda p: p.name.lower())
        except OSError:
            raise Refused(tr(f"{here} lässt sich nicht lesen.", f"{here} cannot be read.")) from None
        drives = [Path(f"{c}:/") for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{c}:/").exists()] if sys.platform == "win32" and here == Path(here.anchor) else []
        self.say("folder", path=str(here), parent="" if here == Path(here.anchor) else str(here.parent),
                 folders=[{"name": str(p), "path": str(p)} for p in drives if p != here] + [{"name": p.name, "path": str(p)} for p in names[:400]])

    def ask(self, id: str, text: str, diff: str = "", once: bool = False, choices: list[str] | None = None, open: bool = False,
            wait: bool = False, until: Callable[[], bool] = lambda: False) -> str:
        """open: a question with free answers, else a permission. wait: whether to go on waiting. until: the question is settled without the user."""
        while not self.answers.empty():
            self.answers.get()
        self.asked = {"id": id, "text": text, "diff": diff, "once": once, "choices": choices or [], "open": open, "wait": wait}
        self.say("ask", **self.asked)
        threading.Thread(target=self.call_user, args=(text,), daemon=True).start()
        while not self.stop.is_set():
            if until():
                self.asked = None
                self.say("settled", id=id)
                return ""
            try:
                a = self.answers.get(timeout=0.2)
            except queue.Empty:
                continue
            if a.get("id") == id:
                self.asked = None
                return str(a.get("value"))
        self.asked = None
        return "" if open else "no"

    def call_user(self, text: str) -> None:
        """Hooks for a question, for example a sound. Nothing waits for them."""
        root = self.agent.root if self.agent else Path.home()
        try:
            for h in self.hooks.due("Notification", root):
                self.hooks.run(h, "Notification", root, {"message": text})
        except ToolError as exc:
            self.say("notice", message=str(exc))

    def task(self, text: str, model: str | None, mode: str, think: str = "short", pictures: list[dict[str, Any]] | None = None, plan: dict[str, Any] | None = None) -> None:
        """plan: go on with the plan of this chat. {parts: the user's version of the open ones, skip: leave the next one out}"""
        if not self.agent:
            raise Refused(tr("Zuerst einen Projektordner öffnen.", "Open a project folder first."))
        if plan is not None:
            if not self.agent.plan or self.agent.plan.next() is None:
                raise Refused(tr("Hier gibt es keinen offenen Plan.", "There is no open plan here."))
            text, mode = self.agent.plan.data["goal"], mode if mode != "plan" else "ask"
            if plan.get("parts") is not None:
                try:
                    self.agent.plan.change(plan["parts"])
                except ToolError as exc:
                    raise Refused(str(exc)) from None
        name = model or self.model or self.best()
        if not name:
            raise Refused(tr("Kein Modell passt in den freien Speicher.", "No model fits into the free memory."))
        can = bool(self.info(name).get("mmproj"))
        if pictures and not can:
            raise Refused(tr("Dieses Modell sieht keine Bilder. Wähle eines mit dem Hinweis „sees pictures“.", "This model cannot see pictures. Choose one marked “sees pictures”."))
        self.eyes = can and bool(pictures or any(m.get("images") for m in self.agent.msgs) or any(s.lower() in text.lower() for s in self.showing()))
        self.agent.free["change"] = mode in ("edit", "auto") or self.agent.free["change"] and self.agent.mode == "ask"  # an "always" stays, the mode of the last order does not
        self.agent.mode = mode if mode in ("ask", "edit", "auto", "plan") else "ask"
        self.agent.think = think if think in THINK else "short"
        self.agent.thinks = self.info(name).get("thinks", "no")
        self.working = True
        try:
            if plan is None:
                self.agent.begin(text, pictures)
            self.fit(name)
            if not self.ready(name):
                self.agent.emit("say", text="Stopped before the model was ready.")
                return self.agent.emit("idle")
            self.others.start()
            self.agent.hooks = self.hooks
            self.agent.others, self.agent.eyes = self.others, self.sees
            self.agent.open_eyes = lambda server: can and self.look(name, server)
            chat = lambda *a, **k: self.client.chat(*a, **k)  # noqa: E731
            self.agent.work(None, chat, self.ctx) if plan is None else self.agent.follow(chat, self.ctx, bool(plan.get("skip")))  # the client changes when the model is loaded again
        except Exception:
            self.agent.emit("idle")
            raise
        finally:
            self.working = False
            self.agent.give_back()

    def showing(self) -> list[str]:
        """MCP servers that returned pictures before. An order that names one of them loads the model with its eyes from the start."""
        try:
            return [str(s) for s in json.loads((self.root / "showing.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def look(self, name: str, server: str) -> bool:
        """The first picture of a tool: load the model again, with the part that sees. Without that part it goes on blind."""
        if server not in (known := self.showing()):
            (self.root / "showing.json").write_text(json.dumps([*known, server][-20:]), encoding="utf-8")
        self.eyes = True
        self.say("notice", message=tr("Das Modell wird einmal neu geladen, damit es das Bild sehen kann.", "The model loads once more, so that it can see the picture."))
        try:
            self.ready(name)
        except (ServerError, Refused):
            self.eyes = False
            self.ready(name)
        return self.sees

    def ready(self, name: str) -> bool:
        """Load the model. False when the user stops it, which works at once and not after the load."""
        over = threading.Event()

        def watch() -> None:
            while not over.wait(0.2):
                if self.stop.is_set() and (server := self.loading):
                    return server.stop()
        threading.Thread(target=watch, daemon=True).start()
        try:
            self.load(name)
        except (ServerError, Stopped):
            if not self.stop.is_set():
                raise
        finally:
            over.set()
        return not self.stop.is_set()

    def do(self, cmd: dict[str, Any]) -> None:
        op = cmd.get("op")
        if op == "hello":
            self.look_again()
            models = self.usable()
            from atelier import darwin
            from atelier.detect import system
            self.say("hello", darwin=darwin.chosen(), loaded=self.model, free_mb=system.mem_available_mb(), models=models, context=self.wish(), best=self.best(), recent=self.recent(), home=str(HOME()), now=self.where())
        elif op == "create":
            self.create(str(cmd.get("name") or ""), str(cmd.get("path") or ""))
        elif op == "browse":
            self.browse(str(cmd.get("path") or ""))
        elif op == "open":
            self.open_project(str(cmd.get("project") or "."), bool(cmd.get("new")), str(cmd.get("chat") or ""))
        elif op == "task" and (str(cmd.get("text") or "").strip() or isinstance(cmd.get("plan"), dict)):
            self.task(str(cmd.get("text") or "").strip(), cmd.get("model"), str(cmd.get("mode") or "ask"), str(cmd.get("think") or "short"),
                      [p for p in cmd.get("pictures") or [] if isinstance(p, dict)], cmd.get("plan") if isinstance(cmd.get("plan"), dict) else None)
        elif op == "undo" and self.agent:
            if problem := self.agent.undo(str(cmd.get("id"))):
                raise Refused(problem)
        elif op == "undo_order" and self.agent:
            if problem := self.agent.undo_order(str(cmd.get("id"))):
                raise Refused(problem)
        elif op == "unload":
            self.unload()
            from atelier.detect import system
            self.say("tide", free_mb=system.mem_available_mb(), total_mb=system.mem_total_mb(), last=True)
        elif op == "mcp":
            self.mcp(cmd)
        elif op == "plugin":
            self.plugin(cmd)
        if op in ("task", "undo", "undo_order") and self.agent:
            self.say("starts", items=starts(self.agent.root))
            self.names()

    def mcp(self, cmd: dict[str, Any]) -> None:
        """Add, switch or remove a server, then start what is on. Problems go to the form and not into the chat."""
        problem, does, name = "", cmd.get("do"), str(cmd.get("name") or "")
        try:
            if does == "add":
                self.others.add(str(cmd.get("text") or ""), name, str(cmd.get("keys") or ""))
            elif does == "switch":
                self.others.switch(name, bool(cmd.get("on")))
            elif does == "remove":
                self.others.remove(name)
            elif does == "check":
                self.others.seen = None
            self.others.start()
        except ToolError as exc:
            problem = str(exc)
        self.servers(does or "", problem)

    def servers(self, does: str = "", problem: str = "") -> None:
        try:
            shown = self.others.shown()
            self.say("mcp", servers=shown, found=found({s["name"]: s for s in shown}), does=does, problem=problem)
        except ToolError as exc:
            self.say("mcp", servers=[], found=[], does=does, problem=str(exc))

    def hook(self, cmd: dict[str, Any]) -> None:
        """Show, add, switch or remove a hook. Counts from the next step on, also during an order."""
        problem, does, id = "", str(cmd.get("do") or ""), str(cmd.get("id") or "")
        shown: list[dict[str, Any]] = []
        try:
            if does == "add":
                self.hooks.add(str(cmd.get("when") or ""), str(cmd.get("command") or ""), str(self.agent.root) if cmd.get("here") and self.agent else "")
            elif does == "switch":
                self.hooks.switch(id, bool(cmd.get("on")))
            elif does == "remove":
                self.hooks.remove(id)
        except ToolError as exc:
            problem = str(exc)
        try:
            shown = self.hooks.shown()
        except ToolError as exc:
            problem = problem or str(exc)
        self.say("hooks", hooks=shown, moments=[[k, w] for k, (_, _, w) in MOMENTS.items()], does=does, problem=problem)

    def at_once(self, cmd: dict[str, Any]) -> None:
        """What has nothing to do with the model and does not wait for it."""
        op = cmd["op"]
        if op == "mcp_list":
            self.servers()
        elif op == "plugins":
            self.say("plugins", plugins=plugins.shown(), offers=None, shared=self.sharing(), does="", name="", problem="")
        elif op == "plugin_look":
            threading.Thread(target=self.look_there, args=(str(cmd.get("name") or ""),), daemon=True).start()
        elif op == "hooks":
            self.hook(cmd)
        elif op == "context":
            self.choose(int(cmd.get("size") or 0))
        elif op == "clipboard":
            self.say("pasted", data=clipboard())
        elif op == "type":
            self.starter.type(str(cmd.get("text") or ""))
        elif op == "end":
            with self.starter.lock:
                self.starter.end()
        elif self.agent and op == "hurry":
            self.agent.hurry = True
        elif self.agent and op == "note" and (text := str(cmd.get("text") or "").strip()):
            self.agent.note(text)
            if not self.working:  # the order ended in this moment
                self.agent.give_back()
        elif self.agent and op == "start":
            self.starter.start(self.agent.root, str(cmd.get("name")), self.agent.home.parent / "box")
        elif self.agent and op == "reveal":
            show_folder(self.agent.root)

    def close(self) -> None:
        self.unshare()
        self.starter.close()
        self.others.close()
        super().close()


def serve(cfg: dict) -> int:
    volta, todo = Volta(cfg), queue.Queue()

    def read() -> None:
        for line in sys.stdin:
            try:
                cmd = json.loads(line)
            except ValueError:
                continue
            if cmd.get("op") == "stop":
                volta.stop.set()
            elif cmd.get("op") == "answer":
                volta.answers.put(cmd)
            elif cmd.get("op") == "attach":
                try:
                    volta.do({"op": "hello"})
                    if volta.agent:
                        volta.show()
                except Exception as exc:  # noqa: BLE001 - this thread must go on reading
                    emit("error", message=f"{type(exc).__name__}: {str(exc)[:200]}")
            elif cmd.get("op") in ("start", "type", "end", "reveal", "hurry", "note", "mcp_list", "plugins", "plugin_look", "hooks", "clipboard", "context"):
                try:
                    volta.at_once(cmd)
                except Exception as exc:  # noqa: BLE001 - this thread must go on reading
                    emit("notice", message=str(exc)[:300])
            else:
                todo.put(cmd)
        volta.stop.set()
        todo.put(None)
    threading.Thread(target=read, daemon=True).start()
    from atelier.keeper import Keeper
    keeper = Keeper(volta, todo, emit, cfg).start()
    try:
        while (cmd := todo.get()) is not None:
            if keeper.skip(cmd):
                continue
            volta.stop.clear()
            try:
                with keeper.order(cmd.get("op")):
                    volta.do(cmd)
            except Refused as exc:
                emit("error", message=str(exc))
            except Exception as exc:  # noqa: BLE001 - one failed order must not end Volta
                emit("error", message=str(exc)[:600] if isinstance(exc, ServerError) else f"{type(exc).__name__}: {str(exc)[:300]}")
            emit("done", op=cmd.get("op"), **({"why": cmd["why"]} if cmd.get("why") else {}))
    finally:
        keeper.stop()
        volta.close()
    return 0


def terminal(cfg: dict, project: str, text: str | None, model: str | None, mode: str, think: str = "short") -> int:
    from rich.console import Console
    from rich.text import Text
    out = Console(highlight=False)
    word = {"look": "Gelesen", "change": "Geändert", "check": "Ausgeführt", "commit": "Commit", "tool": "Werkzeug", "web": "Im Web"}
    volta: Volta

    def colored(diff: str) -> None:
        for line in diff.split("\n"):
            out.print(Text("  " + line, style={"+": "green", "-": "red"}.get(line[:1], "dim")))

    last = [""]

    def say(event: str, **e: Any) -> None:
        if event == "say":
            last[0] = e["text"]
        elif last[0]:  # the finished text, not every piece of it
            out.print(Text(last[0] + "\n"))
            last[0] = ""
        if event == "step" and e["state"] != "run":
            out.print(Text(f"{'×' if e['state'] == 'bad' else '•'} {word[e['kind']]} {e['title']}", style="red" if e["state"] == "bad" else "bold"), Text(e.get("sub", ""), style="dim"))
        elif event == "status" and e["phase"] == "load":
            out.print(Text(f"Lade {e['model']} …", style="dim"))
        elif event == "notice":
            out.print(Text(e["message"], style="yellow"))
        elif event == "plan":
            out.print("\n".join(f"{'✓' if i < e['done'] else '·'} {p}" for i, p in enumerate(e["parts"])), style="dim")
        elif event == "ask":
            out.print(Text(e["text"], style="bold"))
            colored(e["diff"])
            if e.get("open"):
                for i, c in enumerate(e["choices"], 1):
                    out.print(Text(f"  {i} {c}"))
                try:
                    a = input("Nummer oder eigene Antwort: ").strip()
                except EOFError:
                    a = ""
                volta.answers.put({"id": e["id"], "value": e["choices"][int(a) - 1] if a.isdigit() and 0 < int(a) <= len(e["choices"]) else a})
                return
            try:
                a = input("[j]a, [n]ein: " if e.get("once") else "[j]a, [i]mmer in dieser Sitzung, [n]ein: ").strip().lower()[:1]
            except EOFError:
                a = "n"
            volta.answers.put({"id": e["id"], "value": {"j": "yes", "y": "yes", "i": "always"}.get(a, "no")})

    from atelier.euler import studio as base
    base.emit = say  # loading reports through the same function as in the app
    volta = Volta(cfg, say)
    try:
        volta.open_project(project, new=True)
        out.print(Text(f"Volta in {volta.agent.root}. Ende mit Strg+D.", style="dim"))
        while True:
            order = text or input("\n> ").strip()
            if order in ("/undo", "/zurück"):
                c = next((s["id"] for s in reversed(volta.agent.steps.values()) if s["kind"] == "change" and s["state"] == "ok"), "")
                out.print(volta.agent.undo(c) or "Letzte Änderung zurückgenommen.")
            elif order in ("/undo all", "/alles zurück"):
                out.print(volta.agent.undo_order(volta.agent.order) or "Letzter Auftrag ganz zurückgenommen.")
            elif order:
                volta.task(order, model, mode, think)
            if text:
                return 0
    except Refused as exc:
        out.print(Text(str(exc), style="red"))
        return 1
    except (EOFError, KeyboardInterrupt):
        return 0
    finally:
        volta.close()
