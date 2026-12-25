"""Git for the open project: what changed, commit, start a repository. Volta never pushes and never rewrites history.

With the sandbox every call runs inside it, because a repository can start programs (hooks, filters). Only a commit may
write to .git, and even then its settings and hooks stay read-only, so nothing there can later run outside the sandbox.
On Windows Git runs outside the sandbox, as in a terminal. Commands of the model cannot write to .git there either.
"""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from atelier.volta import tools as T

MANY = 300
SECRET = re.compile(r"(^|/)(\.env(\..+)?|id_(rsa|ed25519|ecdsa)|.+\.(pem|key|p12|pfx|keystore)|credentials(\.json)?)$", re.I)
SAMPLE = re.compile(r"\.(example|sample|template)$", re.I)
CONFIG = "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n\tbare = false\n\tlogallrefupdates = true\n"


def call(root: Path, *args: str, write: bool = False, who: dict[str, str] | None = None) -> tuple[int, str]:
    cmd = ["git", "-c", "core.quotePath=false", "-c", "color.ui=false", *args]
    env = {**T.clean_env(), "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8", **(who or {}), **({} if write else {"GIT_OPTIONAL_LOCKS": "0"})}
    how: dict[str, Any] = {"creationflags": 0x0800_0000} if sys.platform == "win32" else {}
    if T.boxed() and sys.platform != "win32":
        cmd = T.box(root, shlex.join(["env", *(f"{k}={env[k]}" for k in ("GIT_TERMINAL_PROMPT", "LC_ALL", "GIT_OPTIONAL_LOCKS", *(who or {})) if k in env), *cmd]), git=write)
    try:
        p = subprocess.run(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, **how)
    except subprocess.TimeoutExpired:
        raise T.ToolError("Git did not finish in two minutes") from None
    except OSError as exc:
        raise T.ToolError(f"Git could not start: {exc.strerror}") from None
    out = p.stdout.decode("utf-8", "replace")
    return p.returncode, out if p.returncode == 0 else (p.stderr.decode("utf-8", "replace").strip() or out.strip())


def setting(root: Path, name: str) -> str:
    """From the settings of the user, which the sandbox does not see. Reading a setting starts no program."""
    try:
        return subprocess.run(["git", "config", "--get", name], cwd=root, capture_output=True, timeout=10, stdin=subprocess.DEVNULL,
                              **({"creationflags": 0x0800_0000} if sys.platform == "win32" else {})).stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def problem(root: Path) -> str:
    """Why Git does not work here, or nothing. "none": there is no repository yet."""
    if not shutil.which("git", path=T.search_path()):
        return "Git is not installed on this PC."
    if (root / ".git").is_file():
        return "This folder is a linked worktree or a submodule. Volta cannot use Git here yet."
    if (root / ".git").is_dir():
        return ""
    above = next((p for p in root.parents if (p / ".git").exists()), None)
    return f"This folder belongs to the repository {above.name}. Open that folder to use Git." if above else "none"


def ready(root: Path) -> None:
    if why := problem(root):
        inner = [T.rel(root, g.parent) for g in T.repos(root)]
        raise T.ToolError(why if why != "none" else f"the repository is in the subfolder {inner[0]}, not in the project folder. Tell the user to open that folder" if inner
                          else "this project has no Git repository yet. If the user asked for a commit, run git init first")


def changed(root: Path) -> tuple[str, list[dict[str, str]]]:
    """(branch, files that differ from the last commit)."""
    code, out = call(root, "status", "--porcelain=v1", "-z", "-b", "-uall", "--no-renames")
    if code:
        raise T.ToolError(out[:300])
    head, *rows = [x for x in out.split("\0") if x]
    branch = re.sub(r"^## (No commits yet on )?", "", head).split("...")[0]
    word = lambda s: "new" if s in ("??", "A ", "AM") else "clash" if "U" in s or s in ("AA", "DD") else "gone" if "D" in s else "changed"  # noqa: E731
    return branch, [{"path": r[3:], "state": word(r[:2]), "secret": bool(SECRET.search(r[3:])) and not SAMPLE.search(r[3:])} for r in rows]


def diffs(root: Path, files: list[dict[str, str]]) -> None:
    """Adds the difference to each file."""
    code, out = call(root, "diff", "HEAD", "--no-renames", "--no-ext-diff", "--no-textconv", "-U2")
    parts: dict[str, str] = {}
    for block in re.split(r"(?m)^(?=diff --git )", out if code == 0 else "")[1:]:
        head, _, body = block.partition("\n@@")
        if m := re.match(r"diff --git a/(.+) b/\1$", head.split("\n", 1)[0]):
            parts[m[1]] = "\n".join("…" if x.startswith("@@") else x for x in ("@@" + body).splitlines()[1:]) if body else ""
    for f in files:
        d = parts.get(f["path"])
        if d is None and not f["secret"]:
            p = root / f["path"]
            text = T.text_of(p) if p.is_file() and not p.is_symlink() else None
            d = T.diff(None, text) if text is not None else ""
        f["diff"] = ("" if f["secret"] else d or "")[:20_000]


def state(root: Path) -> dict[str, Any]:
    why = problem(root)
    if why:
        return {"repo": False, "why": "" if why == "none" else why}
    branch, files = changed(root)
    more = max(0, len(files) - MANY)
    files = files[:MANY]
    diffs(root, files)
    code, out = call(root, "log", "-8", "--format=%h%x1f%s%x1f%ct")
    log = [dict(zip(("id", "text", "at"), x.split("\x1f"))) for x in out.splitlines()] if code == 0 else []
    return {"repo": True, "branch": branch, "files": files, "more": more, "log": log}


def commit(root: Path, message: str, files: list[str]) -> str:
    """Commit exactly these files, whatever else is staged. Returns the short id."""
    ready(root)
    message = message.strip()
    if not message or not files:
        raise T.ToolError("a commit needs a message and at least one file")
    dirty = {f["path"] for f in changed(root)[1]}
    if wrong := [f for f in files if f not in dirty]:
        raise T.ToolError(f"nothing to commit in {', '.join(wrong[:5])}")
    name, mail = setting(root, "user.name"), setting(root, "user.email")
    if not name or not mail:
        raise T.ToolError('Git does not know who you are. Set it once in a terminal: git config --global user.name "Your name", and the same with user.email')
    if T.boxed() and sys.platform != "win32" and setting(root, "commit.gpgsign").lower() in ("true", "yes", "on", "1"):
        raise T.ToolError("your commits are signed, and the sandbox cannot reach your key. Commit in a terminal")
    who = {f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", name), ("EMAIL", mail))}
    paths = [f":(literal){f}" for f in files]
    for args in (("add", "-A", "--", *paths), ("commit", "-q", "-m", message, "--", *paths)):
        code, out = call(root, *args, write=True, who=who)
        if code:
            raise T.ToolError(f"Git refused: {out[-600:]}")
    return call(root, "rev-parse", "--short", "HEAD")[1].strip()


def begin(root: Path) -> None:
    why = problem(root)
    if why != "none":
        raise T.ToolError(why or "there is a repository already")
    code, out = call(root, "init", "-q", "-b", "main")
    if code:
        raise T.ToolError(out[:300])


def tame(g: Path) -> None:
    """A command just made .git itself, for example cargo new. Its settings and hooks could start programs outside the sandbox later, so they start clean."""
    if g.is_symlink() or not g.is_dir():
        g.unlink(missing_ok=True)
        return
    hooks = g / "hooks"
    if hooks.is_symlink() or hooks.is_file():
        hooks.unlink()
    else:
        shutil.rmtree(hooks, ignore_errors=True)
    hooks.mkdir(exist_ok=True)
    for name in ("config", "config.worktree", "commondir"):
        (g / name).unlink(missing_ok=True)
    (g / "config").write_text(CONFIG, encoding="utf-8")


def answer(root: Path, args: Any) -> dict[str, Any]:
    done = ""
    if args.commit:
        done = commit(root, args.commit, args.file or [])
    elif args.git == "init":
        begin(root)
    return {**state(root), "done": done}
