"""Volta as an app in the terminal: what is finished scrolls up, below stay the status and one line to type in.

Keys (reads the keyboard) → Line (the text being typed) → App (what happens) → Volta (studio.py, in a thread of its own).
In English like the desktop app. Without a real terminal, or with an order on the command line, studio.terminal() answers instead.
"""

from __future__ import annotations

import math
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from rich.console import Console, Group
from rich.live import Live
from rich.markdown import Markdown
from rich.padding import Padding
from rich.text import Text

from atelier import __version__, update
from atelier.euler.studio import Refused
from atelier.volta.skills import LEARN

BLUE, FOAM, GOOD, BAD = "#4f9fd6", "#a9cfe6", "#5fc08b", "#e5806f"
COLORS = {"b": "#3d8fce", "f": "#e8f4fb", "l": "#96c7e6", "d": "#2668a0"}
# The Great Wave, two pixels per character. b: water, l: light water, f: foam, d: shadow
CLAW = """
.............ff...fff...ff........
..........ff.fffl.fff..lfffl.f....
.........ffffbbbllbbbbllffbbfff...
.........lfffbbbbbbbbbbbbbbbbfff..
......ff.lbbbbbbbbbbbbbbbbbbbbfff.
......fffbbbbbblbbbbbbbbbbbbbbbff.
.......lbbbbbblbbbbbbbbbbbflbbblf.
.......bbbbbblbbbbbbbbbbfffffbblff
......bbbbbblbbblbbbbbbffffffflff.
.....bbbbbblbbblbbbbbbflff.lff.ff.
....bbbbbblbbblbbbbbb..f.f..f...f.
...bbbbbblbbblbbblbbd....f........
..bbbbbblbbblbbblbbd........f.....
.lbbbbblbbblbbblbbbd..............
fbbbbblbbblbbblbbbbd.........f....
bbbbblbbblbbblbbblbdd.......flf..f
bbbblbbblbbbbbbblbbbdd.....lbblf.l
bbblbbblbbblbbblbbbbbdd..flbbbblfb
bbbbbblbbblbbbbbbbbbbbddlbbbbbbbbb
bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb""".strip().split("\n")


def pixels(rows: list[str]) -> list[Text]:
    """Pixel rows as text, two rows in one line."""
    out = []
    for up, low in zip(rows[::2], rows[1::2], strict=True):
        line = Text(no_wrap=True)
        for a, b in zip(up, low, strict=True):
            if a in COLORS and b in COLORS:
                line.append("▀", f"{COLORS[a]} on {COLORS[b]}")
            else:
                line.append("▀" if a in COLORS else "▄" if b in COLORS else " ", COLORS.get(a) or COLORS.get(b) or "")
        out.append(line)
    return out


def welcome(wide: int, lines: list[Text]) -> list[Text]:
    """The wave on the right, its water below, and the words in the sky on the left. A narrow terminal gets only the words."""
    words = max(x.cell_len for x in lines) + 5
    if wide < words + len(CLAW[0]):
        return lines
    wide = min(wide, 110)
    high, left = len(CLAW), wide - len(CLAW[0])
    rows = []
    for y in range(high):
        row = ""
        for x in range(left):
            swell = 1.6 + 3.6 * (1 - abs(math.sin(x * 0.19 + 0.6))) * (0.7 + 0.3 * math.sin(x * 0.31)) + 2.4 * max(0, x - left + 9) / 9
            under = y - (high - 1 - swell)
            row += "." if under < 0 else "f" if under < 1 else "l" if (x + 2 * y) % 11 == 0 else "b" if under < 3 else "d"
        rows.append(row + CLAW[y])
    out = pixels(rows)
    for i, words_ in enumerate(lines[:len(out) - 3], 1):
        out[i] = words_ + Text(" " * (left - words_.cell_len)) + out[i][left:]
    return out


def sea(wide: int, t: float, high: float) -> Text:
    """The line above the message as moving water. high: 0 to 1, how rough it is."""
    out = Text(no_wrap=True)
    for x in range(wide):
        y = 0.5 + 0.28 * math.sin(x * 0.21 - t * 2.6) + 0.22 * math.sin(x * 0.083 + t * 1.3)
        level = max(0, min(5, round(5 * high * y)))
        out.append("▁▂▃▄▅▆"[level], "#e8f4fb" if level >= 5 else "#96c7e6" if level == 4 else "#4f9fd6" if level >= 2 else "#2f78ad")
    return out


LEVELS = {"still": "off", "ripple": "short", "wave": "long", "great wave": "max"}
COMMANDS = {
    "/help": "List all commands", "/model": "Choose the model", "/think": "Choose how long it thinks",
    "/ask": "Ask before each change", "/edit": "Change files without asking", "/auto": "Also run commands, and ask only when one looks dangerous", "/plan": "For long orders: first a plan, then part by part", "/mcp": "Connect tools of other programs", "/hooks": "Commands that run by themselves, for example after every change",
    "/context": "Choose how much it can keep in mind", "/stats": "Tokens, speed and working time", "/diff": "What changed since the last commit", "/undo": "Take back the last change, /undo all the whole order",
    "/chats": "Open an earlier chat of this project", "/clear": "Start a new chat with an empty screen", "/unload": "Take the model out of the memory",
    "/review": "Look for mistakes in what changed", "/test": "Run the tests and repair what fails", "/learn": "Write down how this was done, as a skill for next time", "/update": "Install the latest version", "/quit": "Leave, also Ctrl+D"}
SAME = {"/new": "/clear", "/reset": "/clear", "/exit": "/quit", "/models": "/model", "/effort": "/think", "/cost": "/stats", "/usage": "/stats", "/tokens": "/context", "/max": "/context", "/resume": "/chats", "/git": "/diff"}
ORDERS = {"/learn": LEARN,
          "/review": "Review the changes that are not committed yet. Look for mistakes, missing tests and leftovers. Do not change anything, list what you find with file and line.",
          "/test": "Run the tests of this project. If something fails, find the cause and repair it."}
CODES = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "1~": "home", "4~": "end", "3~": "delete", "7~": "home", "8~": "end", "1;5C": "word right", "1;5D": "word left", "Z": "mode"}
PLAIN = {"\r": "enter", "\n": "newline", "\t": "tab", "\x7f": "back", "\x08": "back", "\x01": "home", "\x05": "end", "\x03": "stop", "\x04": "leave", "\x15": "wipe", "\x17": "word back", "\x0b": "cut"}


LOOKING = "looking for models"


def readable(model: str) -> tuple[str, str]:
    """"qwen4-35b-a3b-ud-iq2_s" as ("Qwen4 35B A3B", "IQ2_S"), the same names as in the app (makers.js)."""
    model = re.sub(r"(?i)^gptoss(?=$|-)", "gpt-oss-20b", model)  # the old folder name
    build = re.search(r"(?i)[-_](?:ud[-_])?(i?q\d\w*|bf16|f16)$", model)
    words = [w for w in (model[:build.start()] if build else model).split("-") if w]
    big = re.compile(r"(?i)(\w?\d+(\.\d+)?b|gpt|glm|oss|lfm\d+(\.\d+)?|vl|\d+gb)")
    return " ".join(w.upper() if big.fullmatch(w) else w if i else w[:1].upper() + w[1:] for i, w in enumerate(words)), build[1].upper() if build else ""


def keys(text: str) -> Iterator[tuple[str, str]]:
    """What came from the keyboard as (name, text). A paste is one piece, so its line breaks do not send anything."""
    i = 0
    while i < len(text):
        if text.startswith("\x1b[200~", i):
            end = text.find("\x1b[201~", i)
            yield "text", text[i + 6:end if end >= 0 else None].replace("\r\n", "\n").replace("\r", "\n")
            i = end + 6 if end >= 0 else len(text)
        elif m := re.compile(r"\x1b(?:\[|O)([0-9;]*[A-Za-z~])").match(text, i):
            if name := CODES.get(m[1]):
                yield name, ""
            i = m.end()
        elif text.startswith("\x1b\r", i):
            yield "newline", ""
            i += 2
        elif text[i] == "\x1b":
            yield "escape", ""
            i += 1
        elif text[i] in PLAIN:
            yield PLAIN[text[i]], ""
            i += 1
        elif text[i] < " ":
            i += 1
        else:
            m = re.compile(r"[^\x00-\x1f\x7f]+").match(text, i)
            yield "text", m[0]
            i = m.end()


class Line:
    """The text being typed, with cursor and history."""

    def __init__(self) -> None:
        self.text, self.at, self.old, self.back = "", 0, [], 0

    def set(self, text: str) -> None:
        self.text, self.at = text, len(text)

    def take(self) -> str:
        text = self.text.strip()
        if text and (not self.old or self.old[-1] != text):
            self.old.append(text)
        self.back = 0
        self.set("")
        return text

    def key(self, name: str, text: str = "") -> None:
        t, a = self.text, self.at
        if name in ("text", "newline"):
            new = text if name == "text" else "\n"
            self.text, self.at = t[:a] + new + t[a:], a + len(new)
        elif name == "back" and a:
            self.text, self.at = t[:a - 1] + t[a:], a - 1
        elif name == "delete":
            self.text = t[:a] + t[a + 1:]
        elif name in ("left", "right"):
            self.at = max(0, min(len(t), a + (1 if name == "right" else -1)))
        elif name == "word left":
            self.at = len(re.sub(r"\S*\s*\Z", "", t[:a]))
        elif name == "word right":
            self.at = a + re.compile(r"\s*\S*").match(t[a:]).end()
        elif name == "word back":
            new = re.sub(r"\S*\s*\Z", "", t[:a])
            self.text, self.at = new + t[a:], len(new)
        elif name == "home":
            self.at = 0
        elif name == "end":
            self.at = len(t)
        elif name == "wipe":
            self.set("")
        elif name == "cut":
            self.text = t[:a]
        elif name in ("up", "down") and self.old:
            self.back = max(0, min(len(self.old), self.back + (1 if name == "up" else -1)))
            self.set(self.old[-self.back] if self.back else "")


class Keys:
    """Reads single keys. The terminal goes back to normal at the end, also after an error."""

    def __enter__(self) -> "Keys":
        if sys.platform != "win32":
            import codecs
            import termios
            self.fd, self.decode = sys.stdin.fileno(), codecs.getincrementaldecoder("utf-8")("replace").decode
            self.before = termios.tcgetattr(self.fd)
            now = termios.tcgetattr(self.fd)
            now[0] &= ~(termios.ICRNL | termios.IXON)
            now[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG | termios.IEXTEN)
            termios.tcsetattr(self.fd, termios.TCSADRAIN, now)
            sys.stdout.write("\x1b[?2004h")
            sys.stdout.flush()
        return self

    def __exit__(self, *a: Any) -> None:
        if sys.platform != "win32":
            import termios
            sys.stdout.write("\x1b[?2004l")
            sys.stdout.flush()
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.before)

    def read(self, wait: float) -> list[tuple[str, str]]:
        """The keys pressed within `wait` seconds. Raises EOFError when the terminal is gone."""
        return list(keys(self._windows(wait) if sys.platform == "win32" else self._unix(wait)))

    def _unix(self, wait: float) -> str:
        import select
        text = ""
        while select.select([self.fd], [], [], wait)[0]:
            raw = os.read(self.fd, 65536)
            if not raw:
                raise EOFError
            text += self.decode(raw)
            pasting = "\x1b[200~" in text and "\x1b[201~" not in text
            wait = 1.0 if pasting else 0.02 if text.endswith("\x1b") else 0.0
        return text

    def _windows(self, wait: float) -> str:
        import msvcrt
        end, text = time.monotonic() + wait, ""
        while time.monotonic() < end and not msvcrt.kbhit():
            time.sleep(0.01)
        special = {"H": "\x1b[A", "P": "\x1b[B", "M": "\x1b[C", "K": "\x1b[D", "G": "\x1b[H", "O": "\x1b[F", "S": "\x1b[3~", "s": "\x1b[1;5D", "t": "\x1b[1;5C", "\x0f": "\x1b[Z"}
        while msvcrt.kbhit():
            c = msvcrt.getwch()
            text += special.get(msvcrt.getwch(), "") if c in "\x00\xe0" else c
            if not msvcrt.kbhit():
                time.sleep(0.002)  # a paste comes key by key
        if text.count("\r") and len(text) > 2 and text.strip("\r"):  # line breaks inside a paste do not send
            return "\x1b[200~" + text.rstrip("\r") + "\x1b[201~" if "\r" in text.rstrip("\r") else text
        return text


class App:
    def __init__(self, cfg: dict, console: Console, model: str | None, mode: str, think: str, make: Callable[..., Any] | None = None):
        from atelier.volta.studio import Volta
        self.out, self.line, self.todo = console, Line(), queue.Queue()
        self.volta = (make or Volta)(cfg, self.say)
        self.model, self.mode, self.think = model, mode, think
        self.busy, self.phase, self.since = "", "", 0.0  # busy: the running command. phase: what it does now
        self.words, self.rate, self.tail = "", 0.0, ""
        self.asked: dict[str, Any] | None = None
        self.pick, self.files, self.ideas, self.over, self.again = 0, [], [], False, 0.0
        self.total = {"orders": 0, "tokens": 0, "seconds": 0, "full": None}
        self.best, self.later = LOOKING, ""  # later: a command that waits for the models
        self.shown: set[str] = set()  # changes whose lines were printed
        self.menu: dict[str, Any] | None = None  # a list to choose from: title, items (label, more, what to do), pick, find
        self.hit, self.typing = 0, True  # the marked suggestion. typing: the text comes from the keyboard and not from the history
        self.skills: dict[str, str] = {}  # /name: what for
        self.later_menu: tuple | None = None  # opens when the order has ended
        self.route: tuple[int, int] | None = None  # parts of a long order: finished, all
        self.wipe: dict[str, Any] | None = None  # empty the screen, then do this

    # -- what Volta says --------------------------------------------------------------------
    def put(self, what: Any) -> None:
        one = isinstance(what, Text) and what.no_wrap  # print() forgets this wish of the text
        self.out.print(what, no_wrap=one or None, overflow="ellipsis" if one else None)

    def flush(self) -> None:
        """The finished text moves up. Until then it grows above the line."""
        if words := self.words.strip():
            self.words = ""
            self.put(Padding(Markdown(words, code_theme="ansi_dark"), (0, 2, 1, 2)))

    def now(self, phase: str) -> None:
        if phase != self.phase:
            self.phase, self.since = phase, time.monotonic()

    def say(self, event: str, **e: Any) -> None:
        if event == "say":
            self.words = e["text"]
            return
        if event == "pace":
            self.rate = e.get("rate") or 0.0
            return self.now({"think": "Thinking", "write": "Writing"}.get(e["phase"], f"Preparing {e.get('name', '').replace('__', ': ')}"))
        if event in ("call", "used", "step", "ideas", "spent", "idle", "ask", "error", "plan", "task", "status"):
            self.flush()
        if handler := getattr(self, f"on_{event}", None):
            handler(e)

    def on_project(self, e: dict) -> None:
        self.shown.clear()
        self.ideas, self.words = [], ""
        self.total = {"orders": 0, "tokens": 0, "seconds": 0, "full": None}  # an earlier chat brings its own numbers

    def on_skills(self, e: dict) -> None:
        self.skills = {f"/{s['name']}": s["about"] for s in e["items"] if f"/{s['name']}" not in COMMANDS}

    def on_files(self, e: dict) -> None:
        self.files = e["items"]

    def on_task(self, e: dict) -> None:
        self.ideas = []
        if e.get("part"):
            return self.put(Text.assemble((f"≈ Part {e['part'][0]} of {e['part'][1]}  ", f"bold {FOAM}"), (e["text"], "bold"), "\n"))
        self.put(Text.assemble(("› ", f"bold {BLUE}"), (e["text"], "bold"), "\n"))

    def on_status(self, e: dict) -> None:
        self.now(f"Loading {readable(e['model'])[0]}" if e["phase"] == "load" else "Thinking")

    def on_tail(self, e: dict) -> None:
        self.tail = str(e.get("text") or "").strip().splitlines()[-1:] and str(e["text"]).strip().splitlines()[-1]

    def on_call(self, e: dict) -> None:
        self.tail = ""
        self.now(f"{e['name'].replace('__', ': ')} {e.get('about') or ''}".strip())

    def on_used(self, e: dict) -> None:
        self.tail = ""
        color = {"ok": GOOD, "bad": BAD}.get(e["result"], "dim")
        about = Text(f" {e['about']}" if e.get("about") else "", style=FOAM)
        self.put(Text.assemble(("● ", color), (e["name"].replace("__", ": "), "bold"), about, no_wrap=True, overflow="ellipsis"))
        said = e.get("say") or {"ok": "Done", "bad": "Failed", "no": "You said no", "stop": "Stopped"}.get(e["result"], "")
        self.put(Text(f"  └ {said}" + (f" · {len(e['pictures'])} picture{'s' * (len(e['pictures']) != 1)}" if e.get("pictures") else ""), style=BAD if e["result"] == "bad" else "dim", no_wrap=True, overflow="ellipsis"))
        step = self.volta.agent.steps.get(e.get("step") or "", {}) if self.volta.agent else {}
        if step.get("diff") and e["result"] != "no" and step["id"] not in self.shown:
            self.shown.add(step["id"])
            self.diff(step["diff"], 14)
        self.put(Text(""))
        self.now("Thinking")

    def diff(self, diff: str, most: int) -> None:
        lines = [x for x in diff.split("\n") if x and not x.startswith(("---", "+++"))]
        for x in lines[:most]:
            self.put(Text(f"    {x}", style={"+": GOOD, "-": BAD, "@": BLUE}.get(x[0], "dim"), no_wrap=True, overflow="ellipsis"))
        if len(lines) > most:
            self.put(Text(f"    … {len(lines) - most} more lines, /diff shows all", style="dim"))

    def on_plan(self, e: dict) -> None:
        for i, p in enumerate(e["parts"]):
            self.put(Text(f"  {'✓' if i < e['done'] else '▸' if i == e['done'] else '·'} {p}", style="dim" if i < e["done"] else "bold" if i == e["done"] else ""))
        self.put(Text(""))

    def on_proposal(self, e: dict) -> None:
        done = sum(p["state"] in ("done", "skipped") for p in e["parts"])
        self.route = (done, len(e["parts"])) if e["state"] == "run" else None
        if e["state"] == "run":
            return
        for i, p in enumerate(e["parts"], 1):
            mark, style = {"done": ("●", BLUE), "skipped": ("–", "dim")}.get(p["state"], ("○", ""))
            self.put(Text.assemble((f"  {mark} {i}  ", style), (p["title"], "bold" if p["state"] == "open" else "dim")))
            if p["state"] == "open" and e["state"] == "wait":
                for line in (p["todo"], f"checked with {p['check']}" if p["check"] else "without a check"):
                    self.put(Padding(Text(line, style="dim"), (0, 2, 0, 7)))
        self.put(Text("" if e["state"] != "done" else "  Every part is finished.\n", style=GOOD))
        if e["state"] == "done":
            return

        def go(mode: str, **more: Any) -> Callable[[], None]:
            def start() -> None:
                self.turn(mode)
                self.send({"op": "task", "text": "", "plan": more, "model": self.model, "mode": mode, "think": self.think})
            return start
        again = e["state"] == "stopped"
        self.later_menu = ("Go on with the plan?" if again else "Start this plan?", [
            ("Go on" if again else "Start", "changes files and runs commands, asks when one looks dangerous", go("auto")), ("Ask me first", "shows every change and command", go("ask")),
            *([("Leave out the next part", "", go("auto", skip=True))] if again else []),
            ("Change the plan", "write what should be different", lambda: self.turn("plan")), ("Not now", "/plan opens it again", lambda: None)])
        if not self.busy:
            self.choose(*self.later_menu)
            self.later_menu = None

    def on_notice(self, e: dict) -> None:
        self.put(Text(f"  {e['message']}\n", style="yellow"))

    def on_error(self, e: dict) -> None:
        self.put(Text(f"  {e['message']}\n", style=BAD))

    def on_changed(self, e: dict) -> None:
        self.put(Text(f"  {e['count']} file{'s' * (e['count'] != 1)} changed: {', '.join(e['files'][:6])} · /undo all takes the order back", style="dim"))

    def on_spent(self, e: dict) -> None:
        self.total["orders"] += 1
        self.total["tokens"] += e["tokens"]
        self.total["seconds"] += e.get("seconds") or 0
        self.total["full"] = e.get("full") or self.total["full"]
        self.put(Text("  " + (f"{e['rate']:.1f} tok/s · " if e.get("rate") else "") + f"{e['tokens']:,} tokens · {e.get('seconds') or 0} s\n", style="dim"))

    def on_ideas(self, e: dict) -> None:
        self.ideas = e["items"]

    def on_ask(self, e: dict) -> None:
        self.pick = 0
        if e.get("diff"):
            self.diff(e["diff"], 40)
        self.asked = e

    def on_settled(self, e: dict) -> None:
        self.asked = None

    def on_mcp(self, e: dict) -> None:
        if e.get("problem"):
            self.on_error({"message": e["problem"]})
        states = {"ok": "running", "bad": "does not run", "off": "off", "idle": "starts with the next order"}
        about = {s["name"]: states.get(s["state"], s["state"]) + (f" · {len(s['tools'])} tools" if s["tools"] else "") + (f" · {s['say']}" if s["say"] else "") for s in e["servers"]}
        if e.get("does"):  # the answer to a choice
            for name, more in about.items():
                self.put(Text.assemble((f"  {name}", "bold"), (f"  {more}", "dim")))
            return self.put(Text(""))

        def switch(s: dict) -> Callable[[], None]:
            return lambda: self.send({"op": "mcp", "do": "switch", "name": s["name"], "on": s["state"] == "off"})

        def connect(f: dict) -> Callable[[], None]:
            if f.get("needs"):
                return lambda: self.on_notice({"message": f"{f['name']} needs {', '.join(f['needs'])}. Connect it in the app, or with /mcp add and its JSON."})
            return lambda: self.send({"op": "mcp", "do": "add", "name": f["name"], "text": f["text"]})
        self.choose("Tools of other programs. Enter switches on or off", [
            *((s["name"], about[s["name"]], switch(s)) for s in e["servers"]),
            *((f"Connect {f['name']}", f"found in {f.get('from', 'another program')}", connect(f)) for f in e.get("found") or []),
            ("Add another", "a command, an address or JSON", lambda: self.line.set("/mcp add "))])

    def on_hooks(self, e: dict) -> None:
        if e.get("problem"):
            return self.on_error({"message": e["problem"]})
        if e.get("does"):
            return self.put(Text({"add": "  The hook is on.\n", "switch": "  Switched.\n", "remove": "  Removed.\n"}[e["does"]], style="dim"))

        def one(h: dict) -> Callable[[], None]:
            def act(does: str, **more: Any) -> Callable[[], None]:
                return lambda: self.volta.hook({"do": does, "id": h["id"], **more})
            return lambda: self.choose(h["command"], [("Switch off" if h["on"] else "Switch on", "", act("switch", on=not h["on"])), ("Remove", "", act("remove"))])

        def when(key: str) -> Callable[[], None]:
            return lambda: self.line.set(f"/hooks {key} ")
        self.choose("Hooks. Your own commands, they run with your rights and without asking", [
            *((h["command"], h["when"] + (f" · only {h['project']}" if h["project"] else "") + ("" if h["on"] else " · off") + ("" if h["works"] else " · Volta does not know this one"), one(h), not h["on"] or not h["works"]) for h in e["hooks"]),
            *((f"New: {words[0].lower()}{words[1:]}", f"/hooks {key} COMMAND", when(key)) for key, words in e["moments"])])

    # -- what the user does -----------------------------------------------------------------
    def options(self) -> list[tuple[str, str]]:
        """(label, answer) of the open question."""
        if not (q := self.asked):
            return []
        if q.get("open"):
            return [(c, c) for c in q["choices"]]
        if q.get("wait"):
            return [("Keep waiting", "yes"), ("Stop it", "no")]
        return [("Yes", "yes"), *([] if q.get("once") else [("Yes, and do not ask again in this session", "always")]), ("No", "no")]

    def answer(self, value: str) -> None:
        q, self.asked = self.asked, None
        self.put(Text.assemble(("? ", f"bold {BLUE}"), (q["text"], ""), (f"  {value}\n", f"bold {BLUE}")))
        self.volta.answers.put({"id": q["id"], "value": value})

    def choose(self, title: str, items: list[tuple[Any, ...]], pick: int = 0) -> None:
        self.menu = {"title": title, "items": items, "pick": pick, "find": ""}

    def found(self) -> list[tuple[Any, ...]]:
        """The lines of the open list that fit what was typed."""
        return [x for x in self.menu["items"] if self.menu["find"].lower() in x[0].lower()] if self.menu else []

    def in_menu(self, name: str, text: str) -> None:
        m, some = self.menu, self.found()
        if name in ("up", "down") and some:
            m["pick"] = (m["pick"] + (1 if name == "down" else -1)) % len(some)
        elif name in ("escape", "stop"):
            self.menu = None
        elif name == "enter" or name == "text" and not m["find"] and text.isdigit() and 0 < int(text) <= min(9, len(some)):
            if some:
                self.menu = None
                some[int(text) - 1 if name == "text" else m["pick"]][2]()
        elif name in ("text", "back"):
            m["find"], m["pick"] = m["find"] + text if name == "text" else m["find"][:-1], 0

    def turn(self, mode: str) -> None:
        """Ask before changes or not. Counts at once, also during an order."""
        self.mode = mode
        if self.volta.agent:
            self.volta.agent.free["change"] = mode in ("edit", "auto")
            if self.busy != "task" or "plan" not in (mode, self.volta.agent.mode):  # planning and working do not turn into each other halfway
                self.volta.agent.mode = mode

    def matches(self) -> list[tuple[str, str]]:
        """What fits the text so far: commands, or files after an @."""
        t = self.line.text
        if not self.typing or self.asked:
            return []
        if t.startswith("/") and " " not in t:
            return [(c, s) for c, s in (COMMANDS | self.skills).items() if c.startswith(t)]
        if m := re.search(r"(?:^|\s)@([^\s]*)\Z", t[:self.line.at]):
            want = m[1].lower()
            hits = [f for f in self.files if want in f.lower()]
            return [("@" + f, "") for f in sorted(hits, key=lambda f: (not f.rsplit("/", 1)[-1].lower().startswith(want), len(f)))[:6]]
        return []

    def press(self, name: str, text: str = "") -> None:
        if name == "mode":
            return self.turn({"ask": "edit", "edit": "auto", "auto": "plan"}.get(self.mode, "ask"))
        if self.menu and not self.asked and name != "leave":
            return self.in_menu(name, text)
        hits = self.matches()
        self.hit = min(self.hit, max(0, len(hits) - 1))
        if hits and name in ("up", "down"):
            self.hit = (self.hit + (1 if name == "down" else -1)) % len(hits)
            return
        if hits and name == "escape" and not self.busy:
            self.typing = False  # closes the suggestions, the text stays
            return
        if hits and name == "enter":
            if not hits[self.hit][0].startswith("/"):
                name = "tab"
            else:
                self.line.set(hits[self.hit][0])
        elif name not in ("tab", "enter"):
            self.hit, self.typing = 0, name not in ("up", "down")
        if name == "stop" or name == "escape" and self.busy:
            if self.busy:
                self.volta.stop.set()
                self.now("Stopping")
            elif self.line.text:
                self.line.set("")
            elif time.monotonic() - self.again < 2:
                self.over = True
            else:
                self.again = time.monotonic()
            return
        if name == "leave":
            self.over = not self.line.text
            return
        if self.asked and not self.line.text:
            some = self.options()
            if name in ("up", "down") and some:
                self.pick = (self.pick + (1 if name == "down" else -1)) % len(some)
                return
            if name == "enter" and some:
                return self.answer(some[self.pick][1])
            for c in text if name == "text" and (not self.asked.get("open") or text.isdigit()) else "":
                if c.isdigit() and 0 < int(c) <= len(some):
                    return self.answer(some[int(c) - 1][1])
                if (value := {"y": "yes", "j": "yes", "n": "no"}.get(c.lower())) and not self.asked.get("open"):
                    return self.answer(value)
            if name == "text" and not self.asked.get("open"):
                return
        if name == "tab":
            if hits:
                word = hits[self.hit][0]
                self.hit = 0
                head = "" if word.startswith("/") else re.sub(r"@\S*\Z", "", self.line.text[:self.line.at])
                rest = self.line.text[self.line.at:]
                self.line.text, self.line.at = head + word + " " + rest, len(head + word) + 1
            elif self.ideas and self.line.text in ("", *self.ideas):  # again: the next one
                self.line.set(self.ideas[(self.ideas.index(self.line.text) + 1) % len(self.ideas) if self.line.text else 0])
            return
        if name != "enter":
            return self.line.key(name, text)
        if self.line.text.endswith("\\"):  # a backslash before Enter: a new line
            self.line.key("back")
            return self.line.key("newline")
        if text := self.line.take():
            self.enter(text)

    def enter(self, text: str) -> None:
        if self.asked and self.asked.get("open"):
            return self.answer(text)
        word, _, rest = text.partition(" ")
        word = word if word in self.skills else SAME.get(word, word)
        if word in ORDERS:
            text = ORDERS[word] + (f"\n{rest}" if rest else "")
        elif word in COMMANDS:
            return self.command(word, rest.strip())
        elif re.fullmatch(r"/[a-z]+", word) and word not in self.skills:
            return self.on_error({"message": f"There is no command {word}. /help lists them all."})
        if self.busy == "task":
            self.put(Text.assemble(("› ", f"bold {BLUE}"), (text, "bold"), ("  Volta reads it before the next step\n", "dim")))
            return self.volta.at_once({"op": "note", "text": text})
        if text.isdigit() and 0 < int(text) <= len(self.ideas):
            text = self.ideas[int(text) - 1]
        self.send({"op": "task", "text": text, "model": self.model, "mode": self.mode, "think": self.think})

    def send(self, cmd: dict[str, Any]) -> None:
        self.todo.put(cmd)

    def command(self, word: str, rest: str) -> None:
        if self.busy and word not in ("/help", "/stats", "/quit", "/diff"):
            return self.on_notice({"message": f"{word} works when Volta is done. Esc stops it."})
        if self.best == LOOKING and word in ("/model", "/context"):
            self.later = f"{word} {rest}".strip()
            return None
        if word == "/quit":
            self.over = True
        elif word == "/help":
            for c, s in COMMANDS.items():
                self.put(Text.assemble((f"  {c:<9}", f"bold {BLUE}"), (s, "")))
            self.put(Text("  @ names a file · Tab completes · Esc stops · Shift+Tab: ask first, change files, auto, or plan first\n  \\ and Enter starts a new line\n  Write while Volta works, and it reads that before its next step.\n", style="dim"))
        elif word == "/model":
            some = [m for m in self.volta.usable()]
            if rest:
                hit = some[int(rest) - 1] if rest.isdigit() and 0 < int(rest) <= len(some) else next((m for m in some if rest == m["name"]), None) or next((m for m in some if rest.lower() in m["name"].lower()), None)
                if not hit:
                    return self.on_error({"message": f"There is no model {rest}."})
                if hit.get("blocked"):
                    return self.on_error({"message": hit["blocked"]})
                if not hit["fits"]:
                    return self.on_error({"message": f"{readable(hit['name'])[0]} needs about {hit['need_mb'] / 1024:.0f} GB of free memory. Close other programs, or take /unload if a model is loaded."})
                self.model = hit["name"]
                return self.put(Text(f"  {' '.join(readable(self.model)).strip()} works from the next order on.\n", style="dim"))
            from atelier import darwin
            now, best, tuned = self.model or self.volta.model or self.best, self.volta.best(), darwin.chosen()
            some.sort(key=lambda m: not m["fits"])  # what runs now comes first
            twins = [readable(m["name"])[0] for m in some]

            def line(m: dict) -> tuple[str, str, Callable[[], None], bool]:
                name, build = readable(m["name"])
                size = "another PC" if m.get("away") else "format not supported" if m.get("blocked") else f"{m['need_mb'] / 1024:>3.0f} GB" if m["fits"] else f"needs {m['need_mb'] / 1024:.0f} GB free"
                notes = ("in the memory" if m["name"] == self.volta.model else "", "Darwin's choice" if m["name"] == tuned else "recommended" if m["name"] == best else "",
                         "sees pictures" if m["sees"] else "", "memory gets tight" if m["fits"] and m.get("tight") else "")
                return f"{name} {build}" if build and twins.count(name) > 1 else name, " · ".join(x for x in (size, *notes) if x), lambda: self.command("/model", m["name"]), not m["fits"]
            self.choose("Which model should work?", [line(m) for m in some], next((i for i, m in enumerate(some) if m["name"] == now), 0))
        elif word == "/think":
            if rest:
                level = next((v for n, v in LEVELS.items() if rest.lower() in (n, v)), None)
                if not level:
                    return self.on_error({"message": "Choose still, ripple, wave or great wave."})
                self.think = level
            else:
                about = {"still": "answers at once", "ripple": "a short thought before each step", "wave": "takes its time", "great wave": "only for hard problems, each step can take minutes"}
                return self.choose("How long should it think?", [(n.title(), about[n], lambda n=n: self.command("/think", n)) for n in LEVELS], list(LEVELS.values()).index(self.think))
            self.put(Text(f"  Thinks: {self.level()}" + ("  Only for hard problems, each step can take minutes." if self.think == "max" else "") + "\n", style="dim"))
        elif word in ("/ask", "/edit", "/auto", "/plan"):
            if word == "/plan" and rest:
                self.turn("plan")
                return self.send({"op": "task", "text": rest, "model": self.model, "mode": "plan", "think": self.think})
            if word == "/plan" and self.volta.agent.plan and self.volta.agent.plan.next() is not None:
                return self.on_proposal(self.volta.agent.plan.data)
            self.turn(word[1:])
            self.put(Text(f"  {COMMANDS[word]}.\n", style="dim"))
        elif word == "/mcp":
            does, _, what = rest.partition(" ")
            if does in ("on", "off"):
                self.send({"op": "mcp", "do": "switch", "name": what, "on": does == "on"})
            elif does in ("add", "remove"):
                self.send({"op": "mcp", "do": does, "text": what, "name": what if does == "remove" else ""})
            else:
                self.volta.servers()
        elif word == "/hooks":
            key, _, what = rest.partition(" ")
            self.volta.hook({"do": "add", "when": "" if rest.startswith("{") else key, "command": rest if rest.startswith("{") else what, "here": True} if rest else {})
        elif word == "/context":
            name = self.model or self.volta.model or self.best
            rooms = next((m["rooms"] for m in self.volta.usable() if m["name"] == name), [])
            if rest:
                n = 0 if rest == "max" else next((r["size"] for r in rooms if rest.lower().rstrip("k") in (str(r["size"]), str(r["size"] // 1024))), None)
                if n is None:
                    return self.on_error({"message": "Choose one of the sizes that /context shows, or max."})
                self.volta.choose(n)
                return self.put(Text(f"  {'As much context as fits' if not n else f'{n:,} tokens of context'}, from the next order on.\n", style="dim"))
            want, best = self.volta.wish(), max((r["size"] for r in rooms if r["fits"]), default=0)
            sizes = [0, *(r["size"] for r in rooms)]
            self.choose(f"How much should {readable(name)[0]} keep in mind?", [("As much as fits", f"{best:,} tokens right now", lambda: self.command("/context", "max")),
                        *((f"{r['size'] // 1024}k", f"{r['size']:,} tokens · about {r['need_mb'] / 1024:.1f} GB" + ("" if r["fits"] else " · too big now"), lambda n=r["size"]: self.command("/context", str(n))) for r in rooms)],
                        sizes.index(want) if want in sizes else 0)
        elif word == "/stats":
            t = self.total
            full = f" · context {t['full'][0]:,} of {t['full'][1]:,}" if t["full"] else ""
            self.put(Text(f"  {t['orders']} orders · {t['tokens']:,} tokens · {t['seconds']} s{full}\n", style="dim"))
        elif word == "/diff":
            r = subprocess.run(["git", "-C", str(self.volta.agent.root), "--no-pager", "diff", "HEAD", "--no-ext-diff", "--no-textconv"], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
            self.diff(r.stdout, 400) if r.stdout.strip() else self.put(Text("  Nothing changed since the last commit." if r.returncode == 0 else "  This folder has no commits yet.", style="dim"))
            self.put(Text(""))
        elif word == "/undo":
            a = self.volta.agent
            last = next((s["id"] for s in reversed(a.steps.values()) if s["kind"] == "change" and s["state"] == "ok"), "")
            if not last and rest != "all":
                return self.on_notice({"message": "There is no change to take back."})
            problem = a.undo_order(a.order) if rest == "all" else a.undo(last)
            self.on_error({"message": problem}) if problem else self.put(Text("  Taken back.\n", style="dim"))
        elif word == "/chats":
            some, root = self.volta.chats(self.volta.agent.root), str(self.volta.agent.root)
            if rest.isdigit() and 0 < int(rest) <= len(some):
                self.wipe = {"op": "open", "project": root, "chat": some[int(rest) - 1]["id"]}
            elif some:
                self.choose("Which chat?", [(" ".join(c["title"].split())[:90], time.strftime("%d %b %H:%M", time.localtime(c["at"])), lambda i=i: self.command("/chats", str(i))) for i, c in enumerate(some, 1)])
            else:
                self.put(Text("  No earlier chats here.\n", style="dim"))
        elif word == "/clear":
            self.wipe = {"op": "open", "project": str(self.volta.agent.root), "new": True}
        elif word == "/update":
            self.send({"op": "update"})
        elif word == "/unload":
            self.send({"op": "unload"})
            self.put(Text("  The model leaves the memory.\n", style="dim"))

    # -- the part that stays below ----------------------------------------------------------
    def level(self) -> str:
        return next(n for n, v in LEVELS.items() if v == self.think).title().replace("Great", "The Great")

    def shown_model(self) -> str:
        name = self.model or self.volta.model or self.best
        return name if " " in name else f"{readable(name)[0]} (/model)"

    def __rich__(self) -> Group:
        wide, rows = self.out.width, []
        if words := self.words.strip():
            rows = [Padding(x, (0, 2)) for x in list(Text(words).wrap(self.out, max(20, wide - 4)))[-max(4, self.out.height // 3):]] + [Text("")]
        if self.asked:
            rows.append(Text(self.asked["text"], style="bold"))
            rows += [Text(f"{'›' if i == self.pick and not self.line.text else ' '} {i + 1}  {label}", style=f"bold {BLUE}" if i == self.pick and not self.line.text else "") for i, (label, _) in enumerate(self.options())]
            if self.asked.get("open"):
                rows.append(Text("  or write your own answer", style="dim"))
        elif self.busy:
            spent = int(time.monotonic() - self.since)
            rate = f" · {self.rate:.0f} tok/s" if self.rate and self.phase.startswith(("Thinking", "Writing", "Preparing")) else ""
            rows.append(Text.assemble(("● ", BLUE if int(time.monotonic() * 2) % 2 else FOAM), (self.phase or "Working", "bold"), (f"  {spent} s{rate}" + (f" · part {min(self.route[0] + 1, self.route[1])} of {self.route[1]}" if self.route else "") + " · Esc stops", "dim"), no_wrap=True, overflow="ellipsis"))
            if self.tail:
                rows.append(Text(f"  └ {self.tail}", style="dim", no_wrap=True, overflow="ellipsis"))
        elif self.ideas and not self.line.text:
            rows += [Text(f"  {i}  {x}", style=FOAM, no_wrap=True, overflow="ellipsis") for i, x in enumerate(self.ideas, 1)]
        rough = 0.35 if self.phase.startswith("Loading") else 0.7 if self.phase.startswith(("Thinking", "Writing")) else 1.0
        rows.append(sea(wide, time.monotonic(), rough) if self.busy and not self.asked else Text("─" * wide, style=BLUE))
        t, a = self.line.text, self.line.at
        if t:
            here = a < len(t) and t[a] != "\n"
            typed = Text.assemble(t[:a], (t[a] if here else " ", "reverse"), t[a + here:])
        else:
            hint = "Press Ctrl+C again to leave" if time.monotonic() - self.again < 2 else "Your answer" if self.asked else "Add something while Volta works" if self.busy else "What should change?"
            typed = Text.assemble((" ", "reverse"), (hint, "dim"))
        lines = typed.wrap(self.out, max(10, wide - 3))
        rows += [Text.assemble(("› " if i == 0 else "  ", f"bold {BLUE}"), x) for i, x in enumerate(list(lines)[-8:])]
        rows.append(Text("─" * wide, style=BLUE))
        if self.later and self.best == LOOKING:
            rows.append(Text("  Looking for the models on this PC", style=f"bold {FOAM}"))
        elif self.menu and not self.asked:
            m, some = self.menu, self.found()
            high = max(4, min(10, self.out.height - 12))
            top = max(0, min(m["pick"] - high // 2, len(some) - high))
            side = min(max(20, wide - 40), max((len(x[0]) for x in some), default=0))
            rows.append(Text.assemble((f"  {m['title']}", "bold"), (f"  {m['find']}", BLUE), no_wrap=True, overflow="ellipsis"))
            for i, (label, more, _, *off) in list(enumerate(some))[top:top + high]:
                here = i == m["pick"]
                rows.append(Text.assemble(("› " if here else "  ", f"bold {BLUE}"), (f"{i + 1:>2}  ", "dim"), (f"{label if len(label) <= side else label[:side - 1] + '…':<{side}}", f"bold {BLUE}" if here else "dim" if any(off) else ""), (f"  {more}", "dim"), no_wrap=True, overflow="ellipsis"))
            rows.append(Text(f"  {'Nothing fits' if not some else f'{len(some)} in all' if len(some) > high else ''}{' · ' if not some or len(some) > high else ''}↑↓ choose · Enter takes it · type to search · Esc closes", style="dim", no_wrap=True, overflow="ellipsis"))
        elif hits := self.matches():
            at = min(self.hit, len(hits) - 1)
            top = max(0, min(at - 4, len(hits) - 8))
            rows += [Text.assemble(("› " if i == at else "  ", f"bold {BLUE}"), (f"{w:<10}", f"bold {BLUE}" if i == at else BLUE), (f" {s}", "" if i == at else "dim"), no_wrap=True, overflow="ellipsis") for i, (w, s) in list(enumerate(hits))[top:top + 8]]
        else:
            full = self.total["full"]
            rows.append(Text("  " + " · ".join(x for x in (self.shown_model(), self.level(), {"edit": "changes files", "auto": "auto", "plan": "plans first"}.get(self.mode, "asks first") + " (shift+tab)",
                                                         f"{(self.volta.size or self.volta.wish()) // 1024 or 'max'}k context".replace("maxk", "max") + (f", {100 * full[0] // full[1]} % used" if full else ""), "/help") if x), style="dim", no_wrap=True, overflow="ellipsis"))
        return Group(*rows)

    def greet(self, project: str) -> None:
        root = str(Path(project).expanduser().resolve()).replace(str(Path.home()), "~")
        lines = [Text.assemble((" Volta ", f"bold #0a1728 on {FOAM}"), (f"  Hokusai {__version__}", "dim")), Text(""),
                 Text(root if len(root) < 44 else "…" + root[-42:], style="bold"),
                 Text(""),
                 Text.assemble(("/", BLUE), (" opens the commands", "dim")), Text.assemble(("@", BLUE), (" names a file", "dim"))]
        self.put(Text(""))
        for x in welcome(self.out.width, lines):
            self.put(Text(" ") + x if self.out.width > 112 else x)
        self.put(Text(""))

    def news(self) -> None:
        try:
            new = update.latest(self.volta.cfg)
        except (update.UpdateError, OSError):
            return
        if new["new"]:
            self.put(Text(f"  Hokusai {new['version']} is out. /update installs it.\n", style=FOAM))

    # -- running ----------------------------------------------------------------------------
    def work(self, keeper: Any) -> None:
        self.best = self.volta.best() or "no model fits, see /model"
        if self.later:
            self.enter(self.later)
        while (cmd := self.todo.get()) is not None:
            if keeper.skip(cmd):
                continue
            self.volta.stop.clear()
            self.busy = cmd["op"]
            self.now({"mcp": "Connecting", "unload": "Unloading"}.get(cmd["op"], "Working"))
            try:
                if cmd["op"] == "update":
                    self.now("Updating")
                    self.put(Text(f"  {update.install(lambda done, all: self.now(f'Downloading {100 * done // all} %'))}\n", style=GOOD))
                else:
                    with keeper.order(cmd["op"]):
                        self.volta.do(cmd)
            except (Refused, update.UpdateError) as exc:
                self.say("error", message=str(exc))
            except Exception as exc:  # noqa: BLE001 - one failed order must not end Volta
                self.say("error", message=f"{type(exc).__name__}: {str(exc)[:300]}")
            self.flush()
            self.busy, self.phase, self.asked, self.rate, self.tail = "", "", None, 0.0, ""
            if self.later_menu:
                self.choose(*self.later_menu)
                self.later_menu = None

    def run(self, project: str, resume: bool) -> int:
        from atelier.euler import studio as base
        base.emit = self.say  # loading reports through the same function as in the app
        with Keys() as board:  # from the start, so that early keys do not stand in the picture
            return self.talk(project, resume, board)

    def talk(self, project: str, resume: bool, board: Keys) -> int:
        from atelier.keeper import Keeper
        self.greet(project)
        try:
            self.volta.open_project(project, new=not resume)
        except Refused as exc:
            self.put(Text(f"{exc}\nFor example: hokusai ~/my-project", style=BAD))
            return 1
        keeper = Keeper(self.volta, self.todo, self.say, self.volta.cfg).start()
        worker = threading.Thread(target=self.work, args=(keeper,), daemon=True)
        worker.start()
        threading.Thread(target=self.news, daemon=True).start()
        try:
            while not self.over:
                if self.wipe:
                    if self.out.is_terminal and not self.out.legacy_windows:
                        self.out.file.write("\x1b[3J")  # also what has scrolled up
                    self.out.clear()
                    self.greet(project)
                    self.send(self.wipe)
                    self.wipe = None
                with Live(self, console=self.out, auto_refresh=False, transient=True) as live:  # a new one, the old one would erase its lines again
                    while not self.over and not self.wipe:
                        for name, text in board.read(0.1):
                            self.press(name, text)
                        live.refresh()  # here and not in a thread of rich, where an error would only stop the picture
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            self.volta.stop.set()
            self.todo.put(None)
            worker.join(15)
            keeper.stop()
            self.volta.close()
        return 0


def run(cfg: dict, project: str, model: str | None, mode: str, think: str, resume: bool = False) -> int:
    os.environ.setdefault("ATELIER_LANG", "en")
    return App(cfg, Console(highlight=False), model, mode, think).run(project, resume)
