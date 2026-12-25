"""The sandbox on Windows. The real tests run only there."""

import subprocess
import sys

import pytest

from atelier import winbox as W
from atelier.volta import git as G
from atelier.volta import start as S
from atelier.volta import tools as T

windows = pytest.mark.skipif(sys.platform != "win32" or not W.available(), reason="needs Windows")


@pytest.fixture
def room(tmp_path, tmp_path_factory, monkeypatch):
    monkeypatch.setattr("atelier.config.data_dir", lambda: tmp_path_factory.getbasetemp() / "data")  # one copy of Node for all tests
    root = tmp_path / "my project"
    root.mkdir()
    (root / "a.txt").write_text("inside")
    (tmp_path / "secret.txt").write_text("OUTSIDE")
    yield root
    if sys.platform == "win32":
        W.forget(W.container(root))


def test_the_sid_of_the_tools_is_always_the_same():
    assert W.tools_sid() == W.tools_sid() and W.tools_sid().startswith("S-1-15-3-1024-") and W.tools_sid().count("-") == 12


def test_a_folder_that_is_too_wide_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(W.Path, "home", lambda: tmp_path / "me")
    (tmp_path / "me" / "game").mkdir(parents=True)
    assert W.too_wide(tmp_path) and W.too_wide(tmp_path / "me") and not W.too_wide(tmp_path / "me" / "game")


@windows
def test_only_the_project(room, tmp_path):
    assert T.run(room, "echo hi> made& type made a.txt")[0] == 0 and (room / "made").exists()
    assert "OUTSIDE" not in T.run(room, f'type "{tmp_path / "secret.txt"}"')[1]
    assert T.run(room, f'echo x> "{tmp_path / "new.txt"}"')[0] and not (tmp_path / "new.txt").exists()
    assert T.run(room, "mklink /J out ..")[0]


@windows
def test_git_stays_as_it_is(room):
    G.begin(room)
    for bad in ("echo x>> .git\\config", "echo x> .git\\hooks\\pre-commit", "ren .git other", "rmdir /s /q .git", "del .git\\HEAD"):
        T.run(room, bad)
    assert (room / ".git/HEAD").exists() and "x" not in (room / ".git/config").read_text().split() and not (room / ".git/hooks/pre-commit").exists()
    assert T.run(room, "git status --short")[1] == "?? a.txt"
    subprocess.run(["git", "add", "a.txt"], cwd=room, check=True)  # the user still can


@windows
def test_no_network_not_even_this_pc(room):
    code = "import socket,sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 3)"
    (room / "net.py").write_text(code)
    import socket
    with socket.create_server(("127.0.0.1", 0)) as s:
        assert T.run(room, f"python net.py 127.0.0.1 {s.getsockname()[1]}")[0]
    code, out = T.run(room, "python net.py example.com 443")
    assert code and T.OFFLINE.search(out)


@windows
def test_a_stopped_command_takes_its_children_with_it(room):
    (room / "loop.py").write_text("import subprocess, sys, time\nif len(sys.argv) < 2: subprocess.Popen([sys.executable, __file__, 'x'], creationflags=8)\nwhile 1:\n    open('beat' + str(len(sys.argv)), 'a').write('x')\n    time.sleep(.05)\n")
    assert T.run(room, "python loop.py", timeout=3)[0] is None
    size = (room / "beat2").stat().st_size
    import time
    time.sleep(.5)
    assert size and (room / "beat2").stat().st_size == size


@windows
def test_temporary_folders_and_venv(room):
    (room / "t.py").write_text("import tempfile, os\nd = tempfile.mkdtemp()\nopen(d + '/x', 'w').write('1')\nprint(os.listdir(d))")
    assert T.run(room, "python t.py") == (0, "['x']")
    assert T.run(room, "python -m venv v && v\\Scripts\\python -m pip --version")[0] == 0


@windows
def test_a_program_with_input(room):
    import time
    (room / "ask.py").write_text("print('hello ' + input('name? '))")
    said = []
    s = S.Starter(lambda event, **d: said.append((event, d)))
    s.start(room, "ask.py")
    s.type("Ada")
    end = time.monotonic() + 20
    while time.monotonic() < end and not any(e == "ended" for e, _ in said):
        time.sleep(.05)
    assert said[0][1]["boxed"] and "hello Ada" in "".join(d["text"] for e, d in said if e == "out") and said[-1] == ("ended", {"code": 0})


def test_the_slow_first_time_is_announced_once(tmp_path, monkeypatch):
    monkeypatch.setattr("atelier.config.data_dir", lambda: tmp_path)
    (tmp_path / "volta/sandbox").mkdir(parents=True)
    said, answers = [], [OSError("no"), "box", "box"]

    def start(*a):
        if isinstance(x := answers.pop(0), OSError):
            raise x
        return x
    monkeypatch.setattr(W, "start", start)
    with pytest.raises(T.ToolError):
        T.win_box(tmp_path, "x", 0, 1, None, heard=said.append)
    assert T.win_box(tmp_path, "x", 0, 1, None, heard=said.append) == "box" and said == [T.FIRST_BOX] * 2  # it did not work the first time
    assert T.win_box(tmp_path, "x", 0, 1, None, heard=said.append) == "box" and len(said) == 2
