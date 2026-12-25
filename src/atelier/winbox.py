"""Lock a command in on Windows: an AppContainer without network that sees only the project and its own home folder.

Needs no administrator. Windows checks two things for such a process: what the user may do, and what the container may
do. The container gets rights on the project (all except .git) and on its home, nothing else in the folders of the user.
A job object ends all children together with the command. Standard library only.
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from ctypes import wintypes as w
from pathlib import Path
from typing import Any

NO_WINDOW, SUSPENDED, EXTENDED, UNICODE = 0x0800_0000, 0x4, 0x0008_0000, 0x400
HANDLES, SECURITY, JOBS = 0x0002_0002, 0x0002_0009, 0x0002_000D
INTERNET = "S-1-15-3-1"
KEEP = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PROGRAMDATA",
        "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)")
# Tool chains in the folder of the user that commands may read. Not all of .cargo: it can hold a key.
CHAINS = (".cargo/bin", ".rustup", ".local/bin", ".bun/bin", ".deno/bin", "go/bin")
BUILDS = re.compile(r"\b(?:cargo|rustc|maturin|cl|link|cmake|ninja|nmake|msbuild|pip|uv|npm)\b", re.I)  # may need the compiler of Visual Studio
# Python 3.13 gives a new temporary folder to the user alone, and Node looks at every folder above a file. Both fail in a container.
PY_SHIM = """import os, sys
_mkdir = os.mkdir
def mkdir(path, mode=0o777, *, dir_fd=None):
    return _mkdir(path, 0o777 if mode == 0o700 else mode)
os.mkdir = mkdir
if "venv" in sys.orig_argv[1:4]:  # it starts pip without PYTHONPATH
    import subprocess
    _init = subprocess.Popen.__init__
    def init(self, *a, **k):
        if k.get("env") is not None:
            k["env"] = {**k["env"], "PYTHONPATH": os.path.dirname(__file__)}
        _init(self, *a, **k)
    subprocess.Popen.__init__ = init
"""
JS_SHIM = """const fs = require('fs');
const one = fs.realpathSync, two = fs.realpath, bad = e => e && (e.code === 'EPERM' || e.code === 'EACCES');
fs.realpathSync = Object.assign((p, o) => { try { return one(p, o); } catch (e) { if (bad(e)) return one.native(p, o && o.encoding ? o.encoding : typeof o === 'string' ? o : undefined); throw e; } }, { native: one.native });
fs.realpath = Object.assign((p, o, done) => { if (typeof o === 'function') { done = o; o = undefined; } two(p, o, (e, r) => bad(e) ? two.native(p, o, done) : done(e, r)); }, { native: two.native });
require('module').syncBuiltinESMExports();
"""


class Startup(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("a", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR), *((n, w.DWORD) for n in ("x", "y", "xs", "ys", "xc", "yc", "fill", "flags")),
                ("show", w.WORD), ("b", w.WORD), ("c", ctypes.c_void_p), ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE), ("attributes", ctypes.c_void_p)]


class Process(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class SidAttr(ctypes.Structure):
    _fields_ = [("sid", ctypes.c_void_p), ("attributes", w.DWORD)]


class Capabilities(ctypes.Structure):
    _fields_ = [("container", ctypes.c_void_p), ("list", ctypes.POINTER(SidAttr)), ("count", w.DWORD), ("reserved", w.DWORD)]


class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("flags", w.DWORD), ("min", ctypes.c_size_t), ("max", ctypes.c_size_t), ("active", w.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD), ("io", ctypes.c_uint64 * 6), ("mem", ctypes.c_size_t * 4)]


_dlls: Any = None


def _dll() -> Any:
    global _dlls
    if _dlls is None:
        k, a, u = (ctypes.WinDLL(n, use_last_error=True) for n in ("kernel32", "advapi32", "userenv"))
        p, pp = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
        for f, res, args in (
                (k.CreateJobObjectW, w.HANDLE, (p, w.LPCWSTR)), (k.SetInformationJobObject, w.BOOL, (w.HANDLE, ctypes.c_int, p, w.DWORD)),
                (k.TerminateJobObject, w.BOOL, (w.HANDLE, w.UINT)), (k.CloseHandle, w.BOOL, (w.HANDLE,)),
                (k.InitializeProcThreadAttributeList, w.BOOL, (p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t))),
                (k.UpdateProcThreadAttribute, w.BOOL, (p, w.DWORD, ctypes.c_size_t, p, ctypes.c_size_t, p, p)), (k.DeleteProcThreadAttributeList, None, (p,)),
                (k.CreateProcessW, w.BOOL, (w.LPCWSTR, w.LPWSTR, p, p, w.BOOL, w.DWORD, p, w.LPCWSTR, p, p)),
                (k.WaitForSingleObject, w.DWORD, (w.HANDLE, w.DWORD)), (k.GetExitCodeProcess, w.BOOL, (w.HANDLE, ctypes.POINTER(w.DWORD))), (k.LocalFree, p, (p,)),
                (a.ConvertStringSidToSidW, w.BOOL, (w.LPCWSTR, pp)), (a.ConvertSidToStringSidW, w.BOOL, (p, ctypes.POINTER(p))), (a.FreeSid, p, (p,)),
                (a.GetNamedSecurityInfoW, w.DWORD, (w.LPCWSTR, ctypes.c_int, w.DWORD, p, p, p, p, pp)),
                (a.ConvertSecurityDescriptorToStringSecurityDescriptorW, w.BOOL, (p, w.DWORD, w.DWORD, pp, p)),
                (u.CreateAppContainerProfile, ctypes.c_long, (w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, p, w.DWORD, pp)),
                (u.DeriveAppContainerSidFromAppContainerName, ctypes.c_long, (w.LPCWSTR, pp)), (u.DeleteAppContainerProfile, ctypes.c_long, (w.LPCWSTR,))):
            f.restype, f.argtypes = res, args
        _dlls = k, a, u
    return _dlls


def _ok(done: Any) -> Any:
    if not done:
        raise ctypes.WinError(ctypes.get_last_error())
    return done


def container(root: Path) -> str:
    """One per project, so that one project cannot reach another."""
    return "hokusai.volta." + hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:24]


def sid_of(name: str) -> str:
    """Makes the container for this user, or finds it."""
    k, a, u = _dll()
    sid, text = ctypes.c_void_p(), ctypes.c_void_p()
    if u.CreateAppContainerProfile(name, name, "Commands of Volta", None, 0, ctypes.byref(sid)) and u.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid)):
        raise OSError("Windows made no container")
    _ok(a.ConvertSidToStringSidW(sid, ctypes.byref(text)))
    out = ctypes.wstring_at(text)
    k.LocalFree(text)
    a.FreeSid(sid)
    return out


def forget(name: str) -> None:
    _dll()[2].DeleteAppContainerProfile(name)


def acl(path: Path, *args: str) -> str:
    p = subprocess.run([os.path.join(os.environ["SYSTEMROOT"], "System32", "icacls.exe"), str(path), *args], capture_output=True, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    if p.returncode:
        raise OSError(f"Windows did not change the rights of {path}")
    return p.stdout.decode("utf-8", "replace")


class Boxed:
    """Like subprocess.Popen, as far as Volta needs it."""

    stdin: Any = None
    stdout: Any = None

    def __init__(self, line: str, cwd: Path, env: dict[str, str], sid: str, stdin: int, stdout: int, more: tuple[str, ...] = ()):
        """stdin and stdout are file descriptors. stderr goes to stdout."""
        import msvcrt
        k, a, _ = _dll()
        self.returncode: int | None = None
        self.job = _ok(k.CreateJobObjectW(None, None))
        self.handle = None
        limits = Limits(flags=0x2000)  # kill on close
        sids: list[ctypes.c_void_p] = []
        attributes = None
        try:
            _ok(k.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
            for s in (sid, *more):
                sids.append(ctypes.c_void_p())
                _ok(a.ConvertStringSidToSidW(s, ctypes.byref(sids[-1])))
            extra = (SidAttr * max(1, len(more)))(*(SidAttr(x, 4) for x in sids[1:]))
            security = Capabilities(sids[0], extra if more else None, len(more), 0)
            ends = [msvcrt.get_osfhandle(stdin), msvcrt.get_osfhandle(stdout)]
            for h in ends:
                os.set_handle_inheritable(h, True)
            handles, jobs, size = (w.HANDLE * 2)(*ends), (w.HANDLE * 1)(self.job), ctypes.c_size_t()
            k.InitializeProcThreadAttributeList(None, 3, 0, ctypes.byref(size))
            room = ctypes.create_string_buffer(size.value)
            _ok(k.InitializeProcThreadAttributeList(room, 3, 0, ctypes.byref(size)))
            attributes = room
            for key, value in ((SECURITY, security), (HANDLES, handles), (JOBS, jobs)):
                _ok(k.UpdateProcThreadAttribute(room, 0, key, ctypes.byref(value), ctypes.sizeof(value), None, None))
            start = Startup(cb=ctypes.sizeof(Startup), flags=0x100, stdin=ends[0], stdout=ends[1], stderr=ends[1], attributes=ctypes.cast(room, ctypes.c_void_p))
            block = ctypes.create_unicode_buffer("".join(f"{n}={v}\0" for n, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
            info = Process()
            _ok(k.CreateProcessW(None, ctypes.create_unicode_buffer(line), None, None, True, EXTENDED | UNICODE | NO_WINDOW, block, str(cwd), ctypes.byref(start), ctypes.byref(info)))
            k.CloseHandle(info.thread)
            self.handle, self.pid = info.process, info.pid
        except BaseException:
            self.close()
            raise
        finally:
            if attributes is not None:
                k.DeleteProcThreadAttributeList(attributes)
            for s in sids:
                k.LocalFree(s)

    def poll(self) -> int | None:
        return self._look(0)

    def _look(self, ms: int) -> int | None:
        if self.returncode is None and _dll()[0].WaitForSingleObject(self.handle, ms) == 0:
            code = w.DWORD()
            _ok(_dll()[0].GetExitCodeProcess(self.handle, ctypes.byref(code)))
            self.returncode = code.value
            self.close()  # what the command left running ends with it
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self._look(0xFFFF_FFFF if timeout is None else int(timeout * 1000)) is None:
            raise subprocess.TimeoutExpired("command", timeout or 0)
        return self.returncode  # type: ignore[return-value]

    def kill(self) -> None:
        if self.job:
            _dll()[0].TerminateJobObject(self.job, 1)

    def close(self) -> None:
        for h in (self.job, self.handle):
            if h:
                _dll()[0].CloseHandle(h)
        self.job = self.handle = None


def tools_sid() -> str:
    """A right that all containers of Volta carry. The tool chains get one entry for it, not one for each project."""
    d = hashlib.sha256("HOKUSAI.VOLTA.TOOLS".encode("utf-16-le")).digest()
    return "S-1-15-3-1024-" + "-".join(str(int.from_bytes(d[i:i + 4], "little")) for i in range(0, 32, 4))


def rights(path: Path, sid: str) -> list[str]:
    """What this container may do here, in the words of icacls."""
    return re.findall(re.escape(sid) + r":(\S+)", acl(path))


def grant(path: Path, sid: str, what: str) -> None:
    """Once. On a large folder the first time takes a while, because Windows writes it to every file."""
    if not any(r.endswith(f"({what})") for r in rights(path, sid)):
        acl(path, "/grant", f"*{sid}:{'(OI)(CI)' if path.is_dir() else ''}({what})")


def read_only(path: Path, sid: str) -> None:
    """Windows ignores a denial for a container. So this folder stops inheriting and gets only the right to read."""
    now = rights(path, sid)
    if now and all(r.endswith("(RX)") and "(I)" not in r for r in now):
        return
    acl(path, "/inheritance:d")
    acl(path, "/remove:g", f"*{sid}")
    grant(path, sid, "RX")


def too_wide(root: Path) -> bool:
    """A drive or the folder of the user, or one above it: there everything would be open."""
    here, home = Path(os.path.realpath(root)), Path(os.path.realpath(Path.home()))
    system = [Path(os.environ[k]) for k in ("SYSTEMROOT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA") if os.environ.get(k)]
    return here == Path(here.anchor) or here == home or here in home.parents or any(here == x or x in here.parents for x in system)


def _public(p: Path) -> bool:
    """Windows lets every container read these."""
    return any(os.environ.get(k) and p.is_relative_to(os.environ[k]) for k in ("SYSTEMROOT", "PROGRAMFILES", "PROGRAMFILES(X86)"))


@functools.lru_cache(8)
def python_home(path: str) -> Path | None:
    """The real folder of the Python on this PC. python.exe on the PATH is often only a starter."""
    for name in ("python", "python3", "py"):
        if exe := shutil.which(name, path=path):
            try:
                p = subprocess.run([exe, "-I", "-c", "import sys; print(sys.base_prefix)"], capture_output=True, timeout=20, cwd=os.environ["SYSTEMROOT"], stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            except (OSError, subprocess.SubprocessError):
                continue
            if p.returncode == 0 and (out := p.stdout.decode("utf-8", "replace").strip()) and Path(out, "python.exe").is_file():
                return Path(os.path.realpath(out))
    return None


@functools.lru_cache(1)
def compiler() -> dict[str, str]:
    """Where Microsoft's compiler and linker are. Rust and CMake ask Visual Studio for it, which does not answer in a container. Takes seconds, so once."""
    seek = Path(os.environ.get("PROGRAMFILES(X86)", ""), "Microsoft Visual Studio", "Installer", "vswhere.exe")
    how: dict[str, Any] = {"capture_output": True, "timeout": 60, "stdin": subprocess.DEVNULL, "creationflags": NO_WINDOW, "cwd": os.environ["SYSTEMROOT"]}
    try:
        found = subprocess.run([str(seek), "-latest", "-prerelease", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath", "-utf8"], **how)
        bat = Path(found.stdout.decode("utf-8", "replace").strip(), "VC", "Auxiliary", "Build", "vcvars64.bat")
        if not bat.is_absolute() or not bat.is_file():
            return {}
        out = subprocess.run(shell(f'chcp 65001 >nul & call "{bat}" >nul && set'), **how).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return {}
    got = {k.upper(): v for k, _, v in (x.partition("=") for x in out.splitlines()) if v}
    had = {x.lower() for x in os.environ.get("PATH", "").split(os.pathsep)}
    want = {k: got[k] for k in ("INCLUDE", "LIB", "LIBPATH", "VCINSTALLDIR", "VCTOOLSINSTALLDIR", "VSINSTALLDIR", "WINDOWSSDKDIR", "WINDOWSSDKVERSION", "UCRTVERSION", "UNIVERSALCRTSDKDIR", "VSCMD_ARG_TGT_ARCH") if k in got}
    return {**want, "PATH": os.pathsep.join(x for x in got.get("PATH", "").split(os.pathsep) if x and x.lower() not in had)} if want else {}


def _open_to_all(path: Path) -> bool:
    """Is there an entry for all containers (AC in the short form of Windows)? icacls would print its name in the language of the PC."""
    k, a, _ = _dll()
    sd, text = ctypes.c_void_p(), ctypes.c_void_p()
    if a.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(sd)):
        return False
    try:
        _ok(a.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 4, ctypes.byref(text), None))
        return ";;;AC)" in ctypes.wstring_at(text)
    finally:
        k.LocalFree(text)
        k.LocalFree(sd)


def _copy(tools: Path, exe: Path, parts: list[Path], sid: str) -> Path:
    """A copy of a program that containers may read. A new version of the program gets a new copy, the old one goes."""
    kind, s = exe.stem.lower(), exe.stat()
    copy = tools / f"{kind}-{hashlib.sha256(f'{exe}|{s.st_mtime_ns}|{s.st_size}'.encode()).hexdigest()[:12]}"
    if not copy.is_dir():
        half = Path(tempfile.mkdtemp(prefix="half-", dir=tools))
        try:
            inner = half / "it"
            inner.mkdir()
            for x in parts:
                (shutil.copytree if x.is_dir() else shutil.copyfile)(x, inner / x.name)
            os.replace(inner, copy)
        finally:
            shutil.rmtree(half, ignore_errors=True)
        for old in tools.glob(f"{kind}-*"):
            if old != copy:
                shutil.rmtree(old, ignore_errors=True)
        acl(copy, "/reset", "/T", "/C", "/Q")  # mkdtemp gave it to this user alone
    grant(copy, sid, "RX")
    return copy


def _node(tools: Path, path: str, sid: str) -> Path | None:
    """Node's installer lets no container read its folder, and only an administrator could change that. Then a copy serves."""
    exe = shutil.which("node", path=path)
    if not exe:
        return None
    exe = Path(os.path.realpath(exe))
    if not _public(exe) or _open_to_all(exe):
        if not _public(exe) and not too_wide(exe.parent):
            grant(exe.parent, sid, "RX")
        return exe.parent
    names = ("node", "npm", "npx", "corepack", "node_modules")
    return _copy(tools, exe, [x for x in exe.parent.iterdir() if x.name.lower().split(".")[0] in names], sid)


def prepare(root: Path, home: Path, tools: Path, path: str, repos: list[Path]) -> tuple[str, dict[str, str]]:
    """Rights and environment for commands in this project. home: their own home folder. tools: for all projects."""
    if too_wide(root):
        raise OSError(f"{root} is too large a folder to lock commands in. Open a folder of its own for the project")
    name, common = container(root), tools_sid()
    sid = sid_of(name)
    temp = home / "Packages" / name / "AC" / "Temp"  # Windows sets TEMP to this place by itself
    for d in (temp, tools):
        d.mkdir(parents=True, exist_ok=True)
    grant(root, sid, "M")
    grant(home, sid, "M")
    for r in repos:
        if r.exists() and not r.is_symlink() and Path(os.path.realpath(r)).is_relative_to(os.path.realpath(root)):
            read_only(r, sid)
    shim = tools / "shim"
    shim.mkdir(exist_ok=True)
    for file, text in (("sitecustomize.py", PY_SHIM), ("real.js", JS_SHIM), ("python3.cmd", "@python %*\n"), ("py.cmd", "@python %*\n")):  # the starters of Windows do not work in a container
        if not (shim / file).is_file() or (shim / file).read_text(encoding="utf-8") != text:
            (shim / file).write_text(text, encoding="utf-8")
    grant(shim, common, "RX")
    first = []
    py = python_home(path)
    if py and "windowsapps" in (x.lower() for x in py.parts):  # from the Microsoft Store: it starts only outside a container
        py = _copy(tools, py / "python.exe", list(py.iterdir()), common)
    if py:
        first += [str(py), str(py / "Scripts")]
    if py and not _public(py) and not too_wide(py):
        grant(py, common, "RX")
    if node := _node(tools, path, common):
        first.append(str(node))
    for c in CHAINS:
        if (d := Path.home() / c).is_dir():
            grant(d, common, "RX")
    env = {k: os.environ[k] for k in KEEP if k in os.environ}
    js = str(shim / "real.js").replace("\\", "\\\\")
    env |= {"PATH": os.pathsep.join([*first, str(shim), path]), "USERPROFILE": str(home), "HOME": str(home), "APPDATA": str(home / "AppData"), "LOCALAPPDATA": str(home), "TEMP": str(temp), "TMP": str(temp),
            "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(shim), "NODE_OPTIONS": f'--preserve-symlinks --preserve-symlinks-main --require "{js}"', "RUSTUP_HOME": str(Path.home() / ".rustup"),
            "CARGO_HOME": str(home / ".cargo"), "GIT_TERMINAL_PROMPT": "0", "GIT_CEILING_DIRECTORIES": str(root.parent)}
    return sid, env


def start(line: str, root: Path, home: Path, tools: Path, path: str, repos: list[Path], stdin: int, stdout: int, net: bool = False, extra: dict[str, str] | None = None) -> Boxed:
    sid, env = prepare(root, home, tools, path, repos)
    if BUILDS.search(line) and (vc := compiler()):
        env = {**env, **vc, "PATH": env["PATH"] + os.pathsep + vc["PATH"]}
    return Boxed(line, root, {**env, **(extra or {})}, sid, stdin, stdout, (tools_sid(), *([INTERNET] if net else [])))


def shell(command: str) -> str:
    return f'"{os.environ["COMSPEC"]}" /d /s /c "{command}"'


def available() -> bool:
    """Does it hold on this PC, and is it of use? A small command has to run, and must not read a file next to its folder.
    Windows 11 24H2 and older lets no container open NUL, only an administrator could change that. Git and Cargo then fail."""
    if sys.platform != "win32":
        return False
    name = "hokusai.volta.check"
    try:
        with tempfile.TemporaryDirectory(prefix="volta-", ignore_cleanup_errors=True) as tmp, open(os.devnull, "rb") as nul, tempfile.TemporaryFile() as out:
            inner = Path(tmp, "in")
            inner.mkdir()
            Path(inner, "yes.txt").write_text("INSIDE")
            Path(tmp, "no.txt").write_text("OUTSIDE")
            sid = sid_of(name)
            grant(inner, sid, "RX")
            p = Boxed(shell(f'type yes.txt & type "{Path(tmp, "no.txt")}" & echo x> nul && echo NULL'), inner, {**{k: os.environ[k] for k in KEEP if k in os.environ}, "LOCALAPPDATA": str(inner)}, sid, nul.fileno(), out.fileno())
            try:
                p.wait(10)
            finally:
                p.kill()
            out.seek(0)
            text = out.read()
            return b"INSIDE" in text and b"OUTSIDE" not in text and b"NULL" in text
    except (OSError, AttributeError, subprocess.SubprocessError):
        return False
