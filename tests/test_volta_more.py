"""Server beside a command, questions, notes for later chats, replace all."""

import sys

import pytest

from atelier.volta import tools as T
from tests.test_volta import agent, call, project, turn  # noqa: F401

unix = pytest.mark.skipif(sys.platform == "win32", reason="needs a shell")
GET = "python3 -c \"import urllib.request as u; print(u.urlopen('http://127.0.0.1:8765/app.py').read()[:10])\""


@unix
def test_a_server_runs_beside_the_command(project, tmp_path):  # noqa: F811
    a, _, asked = agent(project, tmp_path, [
        turn(call("run", command=GET, server="python3 -m http.server 8765 --bind 127.0.0.1")),
        turn(call("run", command="echo never", server="echo broken; exit 3")), turn(call("run", command="exit 4", server="python3 -m http.server 8766 --bind 127.0.0.1")), turn(text="Done.")])
    out = [m["content"] for m in a.msgs if m["role"] == "tool"]
    assert out[0].startswith("exit code 0") and "from money" in out[0] and "GET /app.py" in out[0]
    assert out[1].startswith("exit code 1") and "broken" in out[1] and "never" not in out[1]
    assert out[2].startswith("exit code 4")
    assert "http.server" in asked[0]["diff"]  # the user sees both commands
    assert T.run(project, GET)[0] != 0  # nothing is left


def test_question_and_notes(project, tmp_path):  # noqa: F811
    a, events, asked = agent(project, tmp_path, [turn(call("ask_user", question="Which?", choices=["A", "B"])), turn(call("remember", note="Use tabs.")),
                                                 turn(call("remember", note="No comments.")), turn(call("remember", note="Use tabs.")), turn(text="Done.")], "yes")
    assert asked[0]["choices"] == ["A", "B"] and asked[0]["open"] and next(e for e in events if e["event"] == "chose")["text"] == "yes"
    assert (project / "AGENTS.md").read_text() == "## Notes from Volta\n\n- Use tabs.\n- No comments.\n"
    assert all(q["once"] for q in asked) and len(asked) == 3 and "No comments." in a.system()


def test_replace_every_place(project, tmp_path):  # noqa: F811
    (project / "x.py").write_bytes(b"a = 1\nb = a\n")
    with pytest.raises(T.ToolError, match="set all"):
        T.edited(project, "x.py", "a", "c")
    assert T.edited(project, "x.py", "a", "c", True)[2] == "c = 1\nb = c\n"


@unix
def test_two_servers_at_once_and_pkill(project, tmp_path):  # noqa: F811
    both = GET + " && " + GET.replace("8765", "8767")
    a, _, _ = agent(project, tmp_path, [
        turn(call("run", command=both, server=[f"python3 -m http.server {p} --bind 127.0.0.1" for p in (8765, 8767)])),
        turn(call("run", command="echo 5 fine; kill -TERM $$ # pkill")), turn(text="Done.")])
    out = [m["content"] for m in a.msgs if m["role"] == "tool"]
    assert out[0].startswith("exit code 0") and out[0].count("GET /app.py") == 2 and "server 2 ---" in out[0]
    assert "itself" not in out[0] and T.run(project, GET)[0] != 0
    if T.boxed():
        assert "results above still count" in out[1] and list(a.steps.values())[-1]["sub"] == "Ended early: it stopped itself with pkill"


@unix
def test_a_server_started_by_hand_gets_a_hint(project, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(T, "TIMEOUT", 1)
    a, _, _ = agent(project, tmp_path, [turn(call("run", command="sleep 30 & echo hi; wait")), turn(call("run", command="echo a 2>&1 && sleep 30")), turn(text="Done.")])
    out = [m["content"] for m in a.msgs if m["role"] == "tool"]
    assert "in the field server" in out[0] and "in the field server" not in out[1]


def test_outline(project):  # noqa: F811
    (project / "a.py").write_text("class A:\n    def f(self):\n        pass\n\nasync def g(): ...\n")
    (project / "b.rs").write_text("pub struct S;\nimpl S {\n    pub(crate) async fn go(&self) {}\n}\n")
    (project / "c.js").write_text("export const add = (a, b) => a + b;\nconst x = 3;\nfunction* gen() {}\n")
    assert T.outline(project, "a.py") == "1: class A:\n2:     def f(self):\n5: async def g(): ..."
    assert T.outline(project, "b.rs").count("\n") == 2 and "x = 3" not in T.outline(project, "c.js") and "gen" in T.outline(project, "c.js")
    assert "b.rs, 4 lines" in T.outline(project, "")


def test_unknown_names_in_python():
    assert T.undefined("import os\ndef f(a):\n    return os.path.join(a, nme)\n") == ["nme (line 3)"]
    fine = "from x import *\nfoo()", "try:\n    pass\nexcept OSError as e:\n    print(e)", "match 1:\n    case {'a': b, **r}:\n        print(b, r)", "[i for i in range(3)]\nlambda q: q", "class A:\n    x = 1\n    y = x\nprint(__file__, __name__)"
    assert not any(T.undefined(t) for t in fine)


@pytest.mark.skipif(sys.platform == "win32" or not T.boxed(), reason="needs the sandbox")
def test_the_compiler_looks_after_changes(project, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(T, "checker", lambda root, changed: "grep -q good new.txt || { echo 'new.txt:1: error: not good'; exit 1; }" if "new.txt" in changed else "")
    write = lambda text: turn(call("write_file", path="new.txt", content=text))  # noqa: E731
    a, events, _ = agent(project, tmp_path, [write("early"), turn(call("run", command="true")), write("bad"), write("good"), turn(text="Done.")], "always")
    out = [m["content"] for m in a.msgs if m["role"] == "tool"]
    assert "Checked by itself" not in out[0]  # commands were not allowed yet
    assert "not good" in out[2] and "no mistakes found" in out[3]
    assert [e["result"] for e in events if e["event"] == "used" and e["name"] == "auto_check"] == ["bad", "ok"]
    ids = [e["id"] for e in events if e["event"] == "call"]
    assert len(ids) == len(set(ids)) == 6 and ids == [e["id"] for e in events if e["event"] == "used"]
    steps = list(a.steps.values())
    assert steps[-1]["kind"] == "change" and steps[-2]["id"] in steps[-1]["from"]


def test_an_old_chat_gets_the_new_rules(project, tmp_path):  # noqa: F811
    from atelier.volta.agent import SYSTEM
    a, _, _ = agent(project, tmp_path, [turn(text="Done.")])
    a.msgs[0]["content"] = "You are Volta. Old rules. NEXT: a"
    a.work("again", lambda msgs, **k: turn(text="Done."), 8192)
    assert a.msgs[0]["content"].startswith(SYSTEM)


@pytest.mark.skipif(sys.platform == "win32" or not T.boxed(), reason="needs the sandbox")
def test_pkill_is_answered_with_the_right_way(project, tmp_path):  # noqa: F811
    a, events, asked = agent(project, tmp_path, [turn(call("run", command="(python3 app.py &) && sleep 1; pkill -9 -f app.py; true")),
                                                 turn(call("run", command="grep -c pkill app.py || true")), turn(text="Done.")])
    out = [m["content"] for m in a.msgs if m["role"] == "tool"]
    assert out[0].startswith("error: not run") and "field server" in out[0] and out[1].startswith("exit code 0")
    assert len(asked) == 1  # the first one was never put to the user


def test_the_model_knows_that_it_is_on_windows(project, tmp_path, monkeypatch):  # noqa: F811
    from atelier.volta import agent as A
    a = A.Agent(project, tmp_path / "home", lambda *x, **k: None, lambda **q: "no")
    monkeypatch.setattr(T, "installed", lambda: [])  # looks for programs, which needs the real system
    monkeypatch.setattr(A.sys, "platform", "linux")
    assert "cmd.exe" not in a.system()
    monkeypatch.setattr(A.sys, "platform", "win32")
    assert "cmd.exe" in a.system() and a.system().startswith(A.SYSTEM)


def _order(project, tmp_path, text, turns, mode="auto"):
    from atelier.volta.agent import Agent
    heard, it = [], iter(turns)
    a = Agent(project, tmp_path / "home", lambda *x, **k: None, lambda **q: "yes")
    a.mode = mode

    def chat(msgs, **k):
        heard.append([m["content"] for m in msgs if m["role"] == "user"])
        return next(it)
    a.work(text, chat, 8192)
    return a, heard


def test_larger_changes_are_read_once_more(project, tmp_path):
    big = "".join(f"line_{i} = {i}\n" for i in range(12))
    turns = [turn(call("write_file", path="new.py", content=big)), turn(call("run", command="python3 new.py")), turn(text="Done."),
             turn(call("edit_file", path="new.py", old="line_3 = 3\n", new="")), turn(call("run", command="python3 new.py")), turn(text="Really done.")]
    a, heard = _order(project, tmp_path, "add a file", turns)
    asked = [x for x in heard[-1] if "everything you changed" in x]
    assert len(asked) == 1 and "new.py:\n" in asked[0] and "+line_3 = 3" in asked[0] and a.said == "Really done."
    assert "line_3" not in a.own_work()  # the state on the disk counts, not the first try


def test_small_changes_end_at_once(project, tmp_path):
    turns = [turn(call("write_file", path="new.py", content="x = 1\n")), turn(call("run", command="python3 new.py")), turn(text="Done.")]
    _, heard = _order(project, tmp_path, "add a file", turns)
    assert len(heard) == 3


@pytest.mark.parametrize("text, wanted", [
    ("fix issue 4", True), ("Behebe den Fehler in der Kasse", True), ("die App ist abgestürzt", True), ("it doesn't work", True),
    ("add a dark mode", False), ("baue ein Spiel mit festen Preisen", False), ("add a prefix to the names", False)])
def test_a_repair_comes_with_the_method(project, tmp_path, text, wanted):
    _, heard = _order(project, tmp_path, text, [turn(text="Ok.")])
    assert ("See it fail first" in heard[0][0]) is wanted


def test_ruff_only_where_the_project_uses_it(tmp_path, monkeypatch):
    from atelier.volta import tools as T
    (tmp_path / "a b.py").write_text("x = 1\n")
    monkeypatch.setattr(T.shutil, "which", lambda name, path=None: f"/usr/bin/{name}")
    assert T.checker(tmp_path, ["a b.py"]) == ""
    (tmp_path / "pyproject.toml").write_text("[tool.ruff.lint]\nselect = ['F']\n")
    assert T.checker(tmp_path, ["a b.py", "gone.py"]).endswith("concise 'a b.py'")
    assert T.checker(tmp_path, ["gone.py"]) == ""


def test_a_repair_does_not_only_look(project, tmp_path):
    from atelier.volta.agent import LOOKS
    look = [turn(call("search", pattern=f"cents{i}")) for i in range(LOOKS)]
    a, _ = _order(project, tmp_path, "fix the bug", [*look, turn(text="Ok.")])
    told = [m for m in a.msgs if m["role"] == "tool" and "without trying anything" in m["content"]]
    assert len(told) == 1 and told[0] is [m for m in a.msgs if m["role"] == "tool"][-1]
    b, _ = _order(project, tmp_path / "b", "explain the project", [*look, turn(text="Ok.")])
    assert not any("without trying anything" in str(m["content"]) for m in b.msgs)


def test_a_piece_does_not_replace_the_whole_file(project, tmp_path):
    whole = "".join(f"line_{i} = {i}\n" for i in range(80))
    (project / "big.py").write_text(whole)
    piece = call("write_file", path="big.py", content="line_1 = 2\n")
    a, _ = _order(project, tmp_path, "add a power-up", [turn(call("read_file", path="big.py")), turn(piece), turn(text="Ok?"), turn(text="Ok?")])
    assert (project / "big.py").read_text() == whole and any("the rest would be lost" in str(m["content"]) for m in a.msgs)
    _order(project, tmp_path / "b", "make it short", [turn(call("read_file", path="big.py")), turn(piece), turn(piece), turn(text="Ok?"), turn(text="Ok?")])
    assert (project / "big.py").read_text() == "line_1 = 2\n"  # the user was asked and said yes


def test_a_changed_file_can_be_read_again(project, tmp_path):
    read = call("read_file", path="money.py")
    turns = [turn(read), turn(read), turn(read), turn(call("write_file", path="money.py", content="x = 1\n")), turn(read), turn(text="Ok?"), turn(text="Ok?")]
    a, _ = _order(project, tmp_path, "make it short", turns)
    assert not any("three times already" in str(m["content"]) for m in a.msgs)


def test_it_does_not_end_without_a_word(project, tmp_path):
    a, heard = _order(project, tmp_path, "explain it", [turn(), turn(text="It counts money.")])
    assert a.said == "It counts money." and "without a word" in heard[-1][-1]
    b, heard = _order(project, tmp_path / "b", "explain it", [turn(), turn()])
    assert len(heard) == 2  # asked only once
