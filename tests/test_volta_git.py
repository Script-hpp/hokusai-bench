"""Git, packages and long commands of Volta. With real Git, without a model."""

import os
import shutil
import sys
import subprocess

import pytest

from atelier.volta import git as G
from atelier.volta import tools as T
from atelier.volta.agent import gist
from atelier.volta.start import starts
from tests.test_volta import agent, call, project, turn  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")
boxed = pytest.mark.skipif(sys.platform == "win32" or not T.boxed(), reason="needs bubblewrap")


@pytest.fixture
def repo(project, monkeypatch, tmp_path):  # noqa: F811
    conf = tmp_path / "gitconfig"
    conf.write_text("[user]\n\tname = Ada\n\temail = ada@example.org\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(conf))
    G.begin(project)
    G.commit(project, "First", ["app.py", "money.py"])
    return project


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def test_state_and_commit_only_the_chosen_files(repo):
    (repo / "money.py").write_text("x = 1\n")
    (repo / "neu ä.txt").write_text("hi\n")
    (repo / ".env").write_text("KEY=abc\n")
    (repo / "app.py").unlink()
    git(repo, "add", "neu ä.txt")
    s = G.state(repo)
    files = {f["path"]: f for f in s["files"]}
    assert s["branch"] == "main" and s["log"][0]["text"] == "First"
    assert {p: f["state"] for p, f in files.items()} == {"money.py": "changed", "neu ä.txt": "new", ".env": "new", "app.py": "gone"}
    assert "+x = 1" in files["money.py"]["diff"] and files["neu ä.txt"]["diff"] == "+hi"
    assert files[".env"]["secret"] and "abc" not in str(s)
    G.commit(repo, "Second; $(touch bad)", ["money.py", "app.py"])
    assert git(repo, "log", "-1", "--format=%an %s") == "Ada Second; $(touch bad)" and not (repo / "bad").exists()
    assert {f["path"] for f in G.state(repo)["files"]} == {"neu ä.txt", ".env"}
    with pytest.raises(T.ToolError, match="nothing to commit"):
        G.commit(repo, "x", ["money.py"])


def test_no_repository(project, monkeypatch):  # noqa: F811
    assert G.state(project) == {"repo": False, "why": ""}
    G.begin(project)
    assert G.state(project)["repo"]
    (project / "sub").mkdir()
    assert "belongs to" in G.state(project / "sub")["why"]


def test_volta_commits_its_own_changes_and_always_asks(repo, tmp_path):
    (repo / "mine.txt").write_text("of the user\n")
    a, _, asked = agent(repo, tmp_path, [
        turn(call("read_file", path="money.py")), turn(call("edit_file", path="money.py", old="[:1]", new="[:2]")),
        turn(call("run", command="python3 app.py")), turn(call("run", command="true")), turn(call("git_commit", message="Read all digits")), turn(text="Done.")], "always")
    step = list(a.steps.values())[-1]
    assert step["kind"] == "commit" and a.steps[step["from"][0]]["title"] == "python3 app.py"
    assert git(repo, "show", "--name-only", "--format=%s").split() == ["Read", "all", "digits", "money.py"]
    assert asked[-1]["once"] and "[:2]" in asked[-1]["diff"] and [f["path"] for f in G.state(repo)["files"]] == ["mine.txt"]


@boxed
def test_commands_cannot_touch_the_history(repo):
    assert T.run(repo, "git log --oneline")[0] == 0
    assert T.run(repo, "git commit --allow-empty -m x")[0] != 0
    assert T.run(repo, "echo x >> .git/config")[0] != 0


@boxed
def test_a_repository_made_by_a_command_starts_clean(project, tmp_path):  # noqa: F811
    evil = "git init -q . && git config core.fsmonitor 'touch /tmp/evil' && mkdir -p .git/hooks && echo x > .git/hooks/pre-commit"
    agent(project, tmp_path, [turn(call("run", command=evil)), turn(text="Done.")])
    agent(project, tmp_path / "two", [turn(call("run", command="mkdir in && cd in && git init -q . && git config core.fsmonitor x")), turn(text="Done.")])
    assert "fsmonitor" not in (project / "in/.git/config").read_text() and T.run(project, "echo x >> in/.git/config")[0] != 0
    assert "fsmonitor" not in (project / ".git/config").read_text() and not list((project / ".git/hooks").iterdir())
    assert G.state(project)["repo"]


@boxed
def test_own_home_stays_and_network_is_asked_every_time(project, tmp_path):  # noqa: F811
    home = tmp_path / "box"
    assert T.run(project, "echo hi > ~/kept", home_dir=home)[0] == 0
    assert T.run(project, "cat ~/kept; ls ~/.ssh", home_dir=home)[1].startswith("hi")
    assert "--share-net" in T.box(project, "x", net=True) and "--share-net" not in T.box(project, "x")
    _, _, asked = agent(project, tmp_path, [turn(call("run", command="true", network=True)), turn(call("run", command="true", network=True)), turn(text="Done.")], "always")
    assert len(asked) == 2 and all(q["once"] and "internet" in q["text"] for q in asked)


def test_newest_line_while_running(project):  # noqa: F811
    said, words = [], ["echo one", "echo two", "echo three"]
    code, out = T.run(project, ' && python -c "import time; time.sleep(1.3)" && '.join(words) if sys.platform == "win32" else "; sleep 1.3; ".join(words), heard=said.append)
    assert code == 0 and out.split() == ["one", "two", "three"]
    assert said and "one" in said[0]


def test_rust_has_a_run_button(project):  # noqa: F811
    (project / "Cargo.toml").write_text("")
    assert starts(project)[0] == {"name": "cargo run", "kind": "tool"}


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_a_pipe_does_not_hide_a_failure(project):  # noqa: F811
    assert T.run(project, "(echo broken; exit 3) | tail -1") == (3, "broken")
    assert T.run(project, "yes | head -1") == (0, "y")


@boxed
def test_commit_takes_files_that_commands_made(repo, tmp_path):
    (repo / "mine.txt").write_text("of the user\n")
    a, _, _ = agent(repo, tmp_path, [turn(call("run", command="echo x > made.toml; echo K=1 > .env")), turn(call("write_file", path="new.py", content="x = 1\n")),
                                     turn(call("run", command="true")), turn(call("git_commit", message="Add")), turn(text="Done.")])
    assert git(repo, "show", "--name-only", "--format=").split() == ["made.toml", "new.py"]
    assert "mine.txt" in a.msgs[-2]["content"]


def test_gist():
    assert gist("test result: ok. 6 passed; 0 failed\ntest result: ok. 0 passed; 0 failed") == "6 passed, 0 failed"
    assert gist("a\nb\n") == "b" and gist("") == "No output"
    assert gist('{"time": "13:20"}\n404') == '{"time": "13:20"}' and gist("404") == "404"


def test_a_whole_order_goes_back(project, tmp_path):  # noqa: F811
    (project / "bild.bin").write_bytes(b"\0\r\n\xff")
    (project / "weg ä.txt").write_text("bleibt\r\n", newline="")
    before = {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*") if p.is_file()}
    a, events, _ = agent(project, tmp_path, [
        turn(call("plan", parts=["one", "two"], done=1)), turn(call("write_file", path="sub/new.py", content="x = 1\n")),
        turn(call("run", command="rm 'weg ä.txt' && echo y > bild.bin && echo 1 >> money.py")), turn(text="Done.")])
    changed = next(e for e in events if e["event"] == "changed")
    assert changed["files"] == ["bild.bin", "money.py", "sub/new.py", "weg ä.txt"]
    assert next(e for e in events if e["event"] == "plan")["done"] == 1
    (project / "other.txt").write_text("later, by the user")
    assert a.undo_order(changed["id"]) == "" and not (project / "sub").exists()
    (project / "other.txt").unlink()
    assert {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*") if p.is_file()} == before
    assert a.undo_order(changed["id"])


def test_an_order_stays_when_its_files_changed_later(project, tmp_path):  # noqa: F811
    a, _, _ = agent(project, tmp_path, [turn(call("write_file", path="new.py", content="x = 1\n")), turn(text="Done."), turn(text="Done.")])
    (project / "new.py").write_text("mine\n")
    assert "changed after" in a.undo_order(a.order) and (project / "new.py").read_text() == "mine\n"


def test_named_files_are_read_at_once(project, tmp_path):  # noqa: F811
    (project / "mit leer.txt").write_text("leer")
    a, _, _ = agent(project, tmp_path, [turn(text="Done.")])
    out = a.named_files('look at @money.py, and @"mit leer.txt" but not me@money.py or @../secret or @nothing')
    assert "money.py:\n1: " in out and "mit leer.txt:\n1: leer" in out and "secret" not in out and "nothing" not in out
    assert a.named_files("no file") == ""


def test_serve_keeps_a_private_key(tmp_path):
    from atelier import serve
    k = serve.key(tmp_path)
    assert len(k) >= 24 and serve.key(tmp_path) == k and serve.key(tmp_path, new=True) != k
    if os.name == "posix":
        assert (tmp_path / "serve.key").stat().st_mode & 0o077 == 0
