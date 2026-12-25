"""What Volta can do in a project folder: list, search, read, change files and run commands.

Nothing here asks the user; agent.py does that before it calls a changing tool. Every path stays inside the project.
"""

from __future__ import annotations

import ast
import builtins
import difflib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from atelier import winbox

SKIP = {".git", ".lens", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build", "target", ".idea"}
MAX_FILE = 2_000_000
LINES = 250
TIMEOUT = 120
LONGEST = 20  # minutes, for one command
KNOWN = ("python3", "uv", "node", "npm", "cargo", "go", "java", "gcc", "cmake", "make", "git")
OFFLINE = re.compile(r"could not resolve host|name resolution|network is unreachable|ENOTFOUND|EAI_AGAIN|failed to (download|fetch)|dns error|no such host|spurious network error|getaddrinfo failed|WinError 10013", re.I)
# Tool chains in the home folder. The rest of it (keys, mail, browser) stays invisible to commands.
CHAINS = (".local/bin", ".local/share/uv", ".cargo/bin", ".rustup", ".nvm", ".pyenv", ".bun/bin", ".deno/bin", "go/bin", ".elan")
BINS = (".local/bin", ".cargo/bin", ".elan/bin", ".bun/bin", ".deno/bin", "go/bin")


class ToolError(Exception):
    """A mistake in the call. The text goes back to the model."""


def _tool(name: str, about: str, need: tuple[str, ...] = (), **props: Any) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": about, "parameters": {
        "type": "object", "properties": {k: {"type": t, "description": d, **({"items": {"type": "string"}} if t == "array" else {})} for k, (t, d) in props.items()}, "required": list(need)}}}


TOOLS = [
    _tool("list_files", "List the files of a folder and its subfolders.", path=("string", "Folder inside the project, empty for all")),
    _tool("search", "Search all text files with a regular expression. Returns file:line: text, and for up to six places also the lines around them.", ("pattern",),
          pattern=("string", "Regular expression"), path=("string", "Only this file or folder")),
    _tool("read_file", f"Read a file, at most {LINES} lines at once. The number before each line is not part of the file.", ("path",),
          path=("string", "File"), first=("integer", "First line, default 1"), last=("integer", "Last line")),
    _tool("outline", "Show only the functions, classes and headings of a file or folder, with line numbers. Use it before reading a large file.", ("path",), path=("string", "File or folder")),
    _tool("edit_file", "Replace a text that occurs exactly once in a file, or with all every place, for example to rename.", ("path", "old", "new"),
          path=("string", "File"), old=("string", "Exact text to replace, with its indentation"), new=("string", "New text"), all=("boolean", "Replace every place. Default false")),
    _tool("write_file", "Create a new file, or replace a whole file.", ("path", "content"),
          path=("string", "File"), content=("string", "Whole content")),
    _tool("run", "Run a command in the project folder, for example a build, the tests or the program. It must end by itself.", ("command",),
          command=("string", "Command line"), minutes=("integer", f"Time limit, default 2, at most {LONGEST}. More for large builds"),
          server=("array", "Commands of the servers that this command needs, for example python3 app.py. All start first, run meanwhile and are stopped afterwards, their output comes back too"),
          network=("boolean", "Only true to download packages, for example cargo fetch or npm install. The user is asked. Default false")),
    _tool("open_page", "Open an HTML page of the project in a real browser, use it and see it: errors, visible text, controls, and a picture if you can see. For web pages and browser games.", ("path",),
          path=("string", "HTML file"), steps=("array", "What to do before the picture, in order: click Start, click #id, click 200,300, type some text, press Enter, hold ArrowRight 800, wait 1000, scroll bottom"),
          phone=("boolean", "In a narrow window like on a phone. Default false")),
    _tool("web_search", "Look something up on the web: an error message, how a library is used, facts you are not sure of, or the newest version of a package. Returns titles and addresses, then read one with web_fetch.", ("query",),
          query=("string", "Few English search words, no text or secrets from the project"), where=("string", "docs (default) for questions and documentation, packages for names and newest versions of packages")),
    _tool("web_fetch", "Read a web page as text.", ("url",),
          url=("string", "Full address, from web_search or from the user"), part=("integer", "Long pages come in parts, default 1")),
    _tool("plan", "Show the user the parts of a long order. Call it first with all parts, and again whenever a part is finished. Not for small orders.", ("parts",),
          parts=("array", "All parts in order, each a few words"), done=("integer", "How many of them are finished, counted from the first")),
    _tool("ask_user", "Ask the user one question when only they can decide. Not for permission, that is asked by itself.", ("question",),
          question=("string", "One short question"), choices=("array", "Two to four short possible answers, the best one first")),
    _tool("note", "Keep a finding of this order, for example what a file does or why something fails. Old tool results are removed when the talk gets long, notes stay. Use it in orders where you read a lot.", ("text",),
          text=("string", "One or two sentences with file and line")),
    _tool("remember", "Note a rule or fact for later chats in this project, in its AGENTS.md. Only when the user asks for it or corrects you on something that stays true.", ("note",),
          note=("string", "One sentence")),
    _tool("git_commit", "Save the state of files as a Git commit. Only when the user asked for a commit. It is never pushed.", ("message",),
          message=("string", "Commit message, first line at most 70 characters"),
          files=("array", "Files to commit. Leave it out for all files you changed")),
]
NAMES = {t["function"]["name"] for t in TOOLS}


def inside(root: Path, path: str) -> Path:
    p = (root / (path or ".")).resolve()
    if not p.is_relative_to(root):
        raise ToolError(f"{path} is outside the project folder")
    return p


def files(root: Path, below: Path | None = None) -> list[Path]:
    below = below or root
    if below.is_file():
        return [below]
    out = []
    for d, sub, names in os.walk(below):
        sub[:] = sorted(s for s in sub if s not in SKIP)
        out += [Path(d, n) for n in sorted(names)]
        if len(out) > 20_000:
            break
    return out


def rel(root: Path, p: Path) -> str:
    return p.relative_to(root).as_posix()


def text_of(p: Path) -> str | None:
    """Text with its own line ends, or None for binary, large and unreadable files."""
    try:
        if p.stat().st_size > MAX_FILE:
            return None
        data = p.read_bytes()
        return None if b"\0" in data else data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def list_files(root: Path, path: str = "", limit: int = 200) -> str:
    base = inside(root, path)
    if not base.exists():
        raise ToolError(f"there is no folder {path}")
    all_files = [rel(root, f) for f in files(root, base)]
    return "\n".join(all_files[:limit]) + (f"\n… {len(all_files) - limit} more" if len(all_files) > limit else "") or "empty"


def search(root: Path, pattern: str, path: str = "") -> str:
    try:
        rx = re.compile(pattern, re.I)
    except re.error as exc:
        raise ToolError(f"bad pattern: {exc}") from None
    hits, more, base = [], 0, inside(root, path)
    if not base.exists():
        raise ToolError(f"there is no file or folder {path}")
    for f in files(root, base):
        if f.is_symlink() and not f.resolve().is_relative_to(root):
            continue
        for i, line in enumerate((text_of(f) or "").splitlines(), 1):
            if rx.search(line[:2000]):
                if len(hits) < 60:
                    hits.append(f"{rel(root, f)}:{i}: {line.strip()[:200]}")
                else:
                    more += 1
    return "\n".join(hits) + (f"\n… {more} more, use a narrower pattern" if more else "") or "nothing found"


def around(root: Path, hits: str) -> str:
    """Few places: show the lines around each one too, so that nobody has to open the file for them."""
    rows = [m for x in hits.split("\n") if (m := re.match(r"(.+?):(\d+): ", x))]
    if not rows or len(rows) > 6 or len(rows) != len(hits.split("\n")):
        return hits
    want: dict[str, set[int]] = {}
    for m in rows:
        n = int(m[2])
        want.setdefault(m[1], set()).update(range(max(1, n - 4), n + 9))
    out = []
    for path, lines in want.items():
        text, last = (text_of(root / path) or "").splitlines(), 0
        out.append(f"{path}")
        for i in sorted(x for x in lines if x <= len(text)):
            if last and i > last + 1:
                out.append("…")
            out.append(f"{i}: {text[i - 1][:300]}")
            last = i
    return hits + "\n\nThe lines around them:\n" + "\n".join(out)


def existing(root: Path, path: str) -> tuple[Path, str]:
    p = inside(root, path)
    if not p.is_file():
        near = difflib.get_close_matches(p.name, [f.name for f in files(root)], 1)
        found = next((rel(root, f) for f in files(root) if near and f.name == near[0]), None)
        raise ToolError(f"there is no file {path}" + (f". Did you mean {found}?" if found else ""))
    text = text_of(p)
    if text is None:
        raise ToolError(f"{path} is not a text file, or too large")
    return p, text


def read_file(root: Path, path: str, first: int = 1, last: int | None = None) -> tuple[str, str]:
    """Numbered lines for the model, and which part it was."""
    lines = existing(root, path)[1].splitlines()
    first = max(1, int(first or 1))
    if last is not None and int(last) < first:
        raise ToolError(f"last ({last}) is before first ({first})")
    end = min(len(lines), int(last or first + LINES - 1), first + LINES - 1)
    if not lines:
        return "(empty file)", "Empty file"
    if first > len(lines):
        raise ToolError(f"{path} has only {len(lines)} lines")
    body = "\n".join(f"{i}: {lines[i - 1][:500]}" for i in range(first, end + 1))
    part = f"Lines {first} to {end} of {len(lines)}" if (first, end) != (1, len(lines)) else f"All {end} line" + ("" if end == 1 else "s")
    return body + (f"\n… {len(lines) - end} more lines" if end < len(lines) else ""), part


def edited(root: Path, path: str, old: str, new: str, every: bool = False) -> tuple[Path, str, str]:
    """(file, text before, text after). Nothing is written yet."""
    p, before = existing(root, path)
    if not old:
        raise ToolError("old is empty")
    if "\r\n" in before:
        old, new = (x.replace("\r\n", "\n").replace("\n", "\r\n") for x in (old, new))
    if before.count(old) == 0 and all(re.match(r"\s*\d+: ?", x) for x in old.splitlines() if x):
        # The model copied the line numbers of read_file.
        old, new = (re.sub(r"(?m)^\s*\d+: ?", "", x) for x in (old, new))
    n = before.count(old) if old else 0
    if n != 1 and not (every and n):
        hint = ""
        if n == 0:
            head = next((x.strip() for x in old.splitlines() if x.strip()), "")
            lines = before.splitlines()
            near = difflib.get_close_matches(head, [x.strip() for x in lines], 1, 0.5)
            i = next((i for i, x in enumerate(lines) if near and x.strip() == near[0]), None)
            if i is not None:
                hint = ". The closest place is:\n" + "\n".join(f"{k + 1}: {lines[k]}" for k in range(max(0, i - 2), min(len(lines), i + 5)))
        else:
            hint = ". Add more lines around it, or set all to change every place"
        raise ToolError(f"old occurs {n} times in {path}, it must occur exactly once{hint}")
    if old == new:
        raise ToolError("old and new are the same")
    return p, before, before.replace(old, new)


def written(root: Path, path: str, content: str) -> tuple[Path, str | None, str]:
    p = inside(root, path)
    if p.is_dir() or p == root:
        raise ToolError(f"{path} is a folder")
    before = existing(root, path)[1] if p.exists() else None
    if before == content:
        raise ToolError("the file already has this content")
    return p, before, content


def protected(root: Path, p: Path) -> bool:
    return any(part in (".git", ".venv", "node_modules") for part in p.relative_to(root).parts)


def diff(before: str | None, after: str | None) -> str:
    lines = list(difflib.unified_diff((before or "").splitlines(), (after or "").splitlines(), lineterm="", n=2))[2:]
    return "\n".join("…" if x.startswith("@@") else x for x in lines if x).removeprefix("…\n")


def count(d: str) -> str:
    plus, minus = (sum(x.startswith(c) for x in d.split("\n")) for c in "+-")
    return f"{plus} line{'s' * (plus != 1)} added, {minus} removed"


def undefined(text: str) -> list[str]:
    """Names in a Python file that nothing in it defines, with their line. Careful: a name bound anywhere in the file counts as defined."""
    known, used = {*dir(builtins), "__file__", "__path__", "__class__", "__annotations__", "WindowsError"}, []
    for n in ast.walk(ast.parse(text)):
        if isinstance(n, ast.ImportFrom | ast.Import):
            if any(a.name == "*" for a in n.names):
                return []
            known |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, ast.Name):
            if n.id in ("exec", "globals", "vars", "locals"):
                return []
            if isinstance(n.ctx, ast.Load):
                used.append((n.lineno, n.id))
            else:
                known.add(n.id)
        elif isinstance(n, ast.arg):
            known.add(n.arg)
        else:  # functions, classes, except … as, match, type parameters
            known |= {v for f in ("name", "rest") if isinstance(v := getattr(n, f, None), str)}
            if isinstance(n, ast.Global | ast.Nonlocal):
                known |= set(n.names)
    return list(dict.fromkeys(f"{name} (line {line})" for line, name in sorted(used) if name not in known))


MARKS = re.compile(r"""^\s*(?:(?:export|default|declare|pub(?:\([^)]*\))?|async|static|public|private|protected|internal|abstract|final|unsafe|const|extern(?:\s+"\w+")?)\s+)*
    (?:(?:fn|function\*?|class|struct|enum|trait|impl|interface|func|def|module|namespace|mod|type|union|macro_rules!)[\s<(]
    |(?:const|let|var)\s+\w+\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|\w+\s*=>))""", re.X)
CLIKE = re.compile(r"^(?!\s|#|//|/\*|\*|(?:return|else|if|for|while|switch|typedef)\b)[\w:<>,*&~\s\[\]]+\([^;]*$")


def marks(p: Path, text: str) -> list[str]:
    """The lines of a file that define something."""
    lines = text.splitlines()
    if p.suffix == ".py":
        try:
            found = sorted(n.lineno for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef))
            return [f"{i}: {lines[i - 1].rstrip()[:160]}" for i in found]
        except (SyntaxError, ValueError):
            pass
    if p.suffix in (".md", ".markdown"):
        return [f"{i}: {x[:160]}" for i, x in enumerate(lines, 1) if re.match(r"#{1,4} ", x)]
    c = p.suffix in (".c", ".h", ".cc", ".cpp", ".hpp", ".cxx")
    return [f"{i}: {x.rstrip()[:160]}" for i, x in enumerate(lines, 1) if len(x) < 400 and (MARKS.match(x) or c and CLIKE.match(x))]


def outline(root: Path, path: str) -> str:
    p = inside(root, path)
    if not p.is_dir():
        text = existing(root, path)[1]
        return "\n".join(marks(p, text)[:200]) or f"no functions or headings found, {len(text.splitlines())} lines"
    out: list[str] = []
    for f in files(root, p):
        if (text := text_of(f)) and (found := marks(f, text)):
            out += [f"{rel(root, f)}, {len(text.splitlines())} lines", *("  " + x for x in found[:25]), *([f"  … {len(found) - 25} more"] if len(found) > 25 else [])]
            if len(out) > 200:
                return "\n".join(out) + "\n… more files, name a smaller folder"
    return "\n".join(out) or "no functions or headings found"


def checker(root: Path, changed: list[str]) -> str:
    """A command that finds mistakes in these files without running the program, or nothing. Builds may still run code of the project."""
    kinds = {Path(c).suffix for c in changed}
    if kinds & {".rs", ".toml"} and (root / "Cargo.toml").is_file() and shutil.which("cargo", path=search_path()):
        return "cargo check --offline --quiet --message-format short"
    if kinds & {".ts", ".tsx"} and (root / "tsconfig.json").is_file() and (root / "node_modules/.bin/tsc").exists():
        return "node_modules/.bin/tsc --noEmit --pretty false"
    if ".go" in kinds and (root / "go.mod").is_file() and shutil.which("go", path=search_path()):
        return "go vet ./..."
    if ".py" in kinds and wants_ruff(root):
        local = next((p for p in (".venv/bin/ruff", "venv/bin/ruff") if (root / p).exists()), "")
        if local or shutil.which("ruff", path=search_path()):
            there = [c for c in dict.fromkeys(changed) if c.endswith(".py") and (root / c).is_file()]
            return " ".join([local or "ruff", "check", "--no-cache", "--quiet", "--output-format", "concise", *map(shlex.quote, there)]) if there else ""
    return ""


def wants_ruff(root: Path) -> bool:
    """Only for a project that uses this linter itself: elsewhere its remarks would be news to the user."""
    if (root / "ruff.toml").is_file() or (root / ".ruff.toml").is_file():
        return True
    return "[tool.ruff" in (text_of(root / "pyproject.toml") or "") if (root / "pyproject.toml").is_file() else False


def syntax(p: Path, text: str) -> str:
    """A mistake that makes the file unusable, found without running it."""
    try:
        if p.suffix == ".py":
            compile(text, p.name, "exec", dont_inherit=True)
            if names := undefined(text):
                return "nothing defines " + ", ".join(names[:5])
        elif p.suffix == ".json":
            json.loads(text)
    except (SyntaxError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return ""


def save(p: Path, text: str | None) -> None:
    """Whole file or nothing. None removes the file (undo of a new one)."""
    if text is None:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".volta-", dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
        if p.exists():
            shutil.copymode(p, tmp)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


_boxed: bool | None = None


def boxed() -> bool:
    """Can commands be locked in: no network, only the project folder writable? Linux with bubblewrap, Windows with a container of its own."""
    global _boxed
    if _boxed is None and sys.platform == "win32":
        _boxed = winbox.available()
    if _boxed is None:
        try:
            _boxed = sys.platform.startswith("linux") and bool(shutil.which("bwrap")) and subprocess.run(
                ["bwrap", "--ro-bind", "/", "/", "--unshare-all", "true"], capture_output=True, timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError):
            _boxed = False
    return _boxed


def search_path() -> str:
    """PATH with the tool chains of the home folder. An app started from the menu often gets a PATH without them."""
    path = os.environ.get("PATH") or os.defpath
    known = path.split(os.pathsep)
    return os.pathsep.join([path, *(str(d) for b in BINS if (d := Path.home() / b).is_dir() and str(d) not in known)])


def clean_env() -> dict[str, str]:
    """Keys in the environment are nothing a project command needs."""
    return {**{k: v for k, v in os.environ.items() if not re.search("TOKEN|SECRET|PASSWORD|API_?KEY", k, re.I)}, "PATH": search_path(), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def repos(root: Path) -> list[Path]:
    """Every .git of the project, also in subfolders (three levels)."""
    out = []
    for d, sub, names in os.walk(root):
        if ".git" in sub or ".git" in names:
            out.append(Path(d, ".git"))
        sub[:] = [s for s in sub if s not in SKIP] if len(Path(d).relative_to(root).parts) < 3 else []
    return out


def installed() -> list[str]:
    path = search_path()
    return [t for t in KNOWN if shutil.which(t, path=path)]


def chains(home: Path) -> list[Path]:
    """Tool chains to show inside the box. Node has no fixed place, so it is looked up."""
    out = [home / c for c in CHAINS if (home / c).exists()]
    node = shutil.which("node", path=search_path())
    if node:
        base = Path(node).resolve().parent.parent
        if base.is_relative_to(home) and len(base.relative_to(home).parts) >= 3 and not any(base.is_relative_to(c) for c in out):
            out.append(base)
    return out


def shell(command: str) -> list[str]:
    """With pipefail: in "cargo test | tail" the failure of cargo counts, not the success of tail."""
    bash = shutil.which("bash")
    return [bash, "-o", "pipefail", "-c", command] if bash else ["/bin/sh", "-c", command]


def with_server(servers: list[str], command: str) -> str:
    """One script for all, because every command has a network of its own. Waits until each server listens (Linux), else three seconds."""
    start = "\n".join(f"""( {{ {x}
}} ) >"$log.{i}" 2>&1 & srv="$srv $!" """ for i, x in enumerate(servers))
    show = "\n".join(f"""echo; echo "--- output of the server{f' {i + 1}' if len(servers) > 1 else ''} ---"; tail -n {40 // len(servers)} "$log.{i}" """ for i in range(len(servers)))
    return f"""log=$(mktemp); srv=; ports() {{ cat /proc/net/tcp /proc/net/tcp6 2>/dev/null | awk '$4 == "0A"' | wc -l; }}
alive() {{ for s in $srv; do kill -0 $s 2>/dev/null || return 1; done; }}
want=$(( $(ports) + {len(servers)} ))
{start}
if [ -r /proc/net/tcp ]; then for i in $(seq 100); do [ "$(ports)" -ge "$want" ] && break; alive || break; sleep 0.2; done; else sleep 3; fi
if alive; then ( {command}
); code=$?; else echo "A server ended before the command ran."; code=1; fi
kids() {{ for k in $(pgrep -P "$1" 2>/dev/null); do kids "$k"; done; kill "$1" 2>/dev/null; }}
for s in $srv; do kids $s; wait $s 2>/dev/null; done
{show}
rm -f "$log" "$log".*; exit $code"""


def box(root: Path, command: str, window: bool = False, home_dir: Path | None = None, net: bool = False, git: bool = False) -> list[str]:
    """window: the program may open a window. It then reaches the screen, still no network and no other files.
    home_dir: an own home folder that stays, for downloaded packages. net: with internet. git: may write commits."""
    home, more = Path.home(), ["--setenv", "TERM", "xterm"]
    cmd = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run"]
    if home_dir:
        home_dir.mkdir(parents=True, exist_ok=True)
        cmd += ["--bind", str(home_dir), str(home)]
    else:
        cmd += ["--tmpfs", str(home)]
    for c in chains(home):
        cmd += ["--ro-bind", str(c), str(c)]
    if net:
        names = Path("/etc/resolv.conf").resolve()  # often a link into /run
        if names.is_relative_to("/run") and names.exists():
            cmd += ["--ro-bind", str(names), str(names)]
    cmd += ["--bind", str(root), str(root)]
    for own in repos(root):
        if own.is_symlink() or not own.exists():
            continue
        if git and own.parent == root:
            (own / "hooks").mkdir(exist_ok=True)
        for p in (own / "config", own / "hooks") if git and own.parent == root else (own,):  # history, settings and hooks stay as they are
            cmd += ["--ro-bind", str(p), str(p)]
    if window:
        display, wayland, auth, run_dir = (os.environ.get(k, "") for k in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR"))
        for path in ("/dev/dri", "/tmp/.X11-unix", auth, os.path.join(run_dir, wayland) if run_dir and wayland else ""):
            if path and os.path.exists(path):
                cmd += ["--dev-bind" if path == "/dev/dri" else "--ro-bind", path, path]
        for k, v in (("DISPLAY", display), ("WAYLAND_DISPLAY", wayland), ("XAUTHORITY", auth), ("XDG_RUNTIME_DIR", run_dir)):
            if v:
                more += ["--setenv", k, v]
    return cmd + ["--unshare-all", *(["--share-net"] if net else []), "--die-with-parent", "--new-session", "--clearenv", "--setenv", "HOME", str(home), "--setenv", "PATH", search_path(),
                  "--setenv", "LANG", "C.UTF-8", "--setenv", "PYTHONDONTWRITEBYTECODE", "1", *more, "--chdir", str(root), *shell(command)]


FIRST_BOX = "Setting up the sandbox. This happens once and can take half a minute."


def win_box(root: Path, line: str, stdin: int, stdout: int, home_dir: Path | None, net: bool = False, extra: dict[str, str] | None = None,
            heard: Callable[[str], None] = lambda t: None) -> winbox.Boxed:
    """The same promise as box() on Windows. If the folder cannot be locked in, nothing runs. heard: told once per PC that the first time is slow."""
    from atelier.config import data_dir
    tools = data_dir() / "volta" / "sandbox"
    done = tools / "ready"
    if not done.exists():
        heard(FIRST_BOX)
    try:
        p = winbox.start(line, root, home_dir or tools / "home", tools / "tools", search_path(), repos(root), stdin, stdout, net, extra)
        done.touch()
        return p
    except (OSError, UnicodeError) as exc:
        raise ToolError(f"not run, because the sandbox could not start: {exc}") from None


def _end_of(path: Path, size: int) -> str:
    """The last output so far. Opened anew, because the running command writes at the position of the other handle."""
    try:
        with path.open("rb") as f:
            f.seek(max(0, size - 4000))
            return f.read(4000).decode("utf-8", "replace")
    except OSError:
        return ""


def run(root: Path, command: str, stopped: Callable[[], bool] = lambda: False, timeout: float = TIMEOUT,
        home_dir: Path | None = None, net: bool = False, heard: Callable[[str], None] = lambda t: None) -> tuple[int | None, str]:
    """(exit code or None, output). None: stopped or out of time. heard gets the newest output about once a second."""
    env = clean_env()
    how: dict[str, Any] = {"start_new_session": True} if sys.platform != "win32" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | 0x0800_0000}  # no console window
    # ignore_cleanup_errors: on Windows a program that still runs keeps the file open
    with tempfile.TemporaryDirectory(prefix="volta-", ignore_cleanup_errors=True) as tmp, (heard_from := Path(tmp, "out")).open("w+b") as out:
        p: Any
        if boxed() and sys.platform == "win32":
            with open(os.devnull, "rb") as nothing:
                p = win_box(root, winbox.shell(command), nothing.fileno(), out.fileno(), home_dir, net, heard=heard)
        else:
            args: Any = box(root, command, home_dir=home_dir, net=net) if boxed() else command if sys.platform == "win32" else shell(command)
            p = subprocess.Popen(args, shell=sys.platform == "win32", cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **how)
        t0, why, told, size = time.monotonic(), "", time.monotonic(), 0
        while p.poll() is None:
            if stopped():
                why = "stopped by the user"
            elif time.monotonic() - t0 > timeout:
                why = f"not finished after {timeout:.0f} s, stopped. If it only needs more time, set minutes"
            elif (now := os.fstat(out.fileno()).st_size) > 50_000_000:
                why = "too much output, stopped"
            elif now != size and time.monotonic() - told > 1:
                told, size = time.monotonic(), now
                heard(_end_of(heard_from, now))
            if why:
                if isinstance(p, winbox.Boxed):
                    p.kill()
                elif sys.platform == "win32":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                else:
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait()
                break
            time.sleep(0.05)
        size = out.seek(0, 2)
        out.seek(0)
        if size > 8000:
            text = out.read(3000).decode("utf-8", "replace")
            out.seek(size - 5000)
            text += "\n… (middle left out)\n" + out.read().decode("utf-8", "replace")
        else:
            text = out.read().decode("utf-8", "replace")
    code = 0 if p.returncode == 141 else p.returncode  # "… | head" closed the pipe early, that is no failure
    return (None if why else code), text.strip() + (f"\n({why})" if why else "")


def stamps(root: Path) -> dict[str, tuple[int, int]]:
    """To see which files a command changed."""
    out = {}
    for f in files(root):
        try:
            s = f.stat()
            out[rel(root, f)] = (s.st_mtime_ns, s.st_size)
        except OSError:
            continue
    return out
