"""Volta without a model: tools, links of the map, permissions, undo, calls without marker."""

import json

import sys

import pytest

from atelier.client import Completion
from atelier.volta import tools as T
from atelier.volta.agent import Agent, ideas, loose_calls


def call(name, **a):
    return {"id": f"c{id(a)}", "type": "function", "function": {"name": name, "arguments": json.dumps(a)}}


def turn(*calls, text=""):
    return Completion(content=text, tool_calls=list(calls), finish_reason="stop", prompt_tokens=100, output_tokens=10)


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "project"
    p.mkdir()
    (p / "money.py").write_text("def cents(t):\n    return int(t[:1])\n")
    (p / "app.py").write_text("from money import cents\nassert cents('50') == 50, 'money.py is wrong'\nprint('ok')\n")
    return p


def agent(project, tmp_path, turns, answer="yes"):
    events, asked = [], []
    a = Agent(project, tmp_path / "home", lambda event, **d: events.append({"event": event, **d}), lambda **q: asked.append(q) or answer)
    it = iter(turns)
    a.work("repair it", lambda msgs, **k: next(it), 8192)
    return a, events, asked


def test_repair_links_and_undo(project, tmp_path):
    before = (project / "money.py").read_text()
    a, events, asked = agent(project, tmp_path, [
        turn(call("run", command="python3 app.py")), turn(call("read_file", path="money.py")),
        turn(call("edit_file", path="money.py", old="    return int(t[:1])", new="    return int(t[:2])")),
        turn(text="Done."), turn(call("run", command="python3 app.py")), turn(text="Checked.")])
    task, bad, look, change, good = a.steps.values()
    assert bad["state"] == "bad" and good["state"] == "ok"
    assert look["from"] == [bad["id"]] and change["from"] == [look["id"], bad["id"]] and good["from"] == [change["id"]]
    assert len(asked) == 3 and events[-1]["event"] == "idle"
    again = Agent(project, tmp_path / "home", lambda *x, **k: None, lambda **q: "no")  # the app was closed
    assert again.undo(change["id"]) == "" and (project / "money.py").read_text() == before
    assert again.undo(change["id"])


def test_no_means_no(project, tmp_path):
    before = (project / "money.py").read_text()
    a, _, _ = agent(project, tmp_path, [turn(call("write_file", path="new.py", content="x = 1\n")), turn(call("edit_file", path="money.py", old="[:1]", new="[:2]")), turn(text="Fine.")], "no")
    assert not (project / "new.py").exists() and (project / "money.py").read_text() == before


@pytest.mark.parametrize("path", ["../secret", "/etc/passwd", "link/secret"])
def test_stays_inside(project, tmp_path, path):
    (tmp_path / "secret").write_text("x")
    (project / "link").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(T.ToolError):
        T.read_file(project, path)
    with pytest.raises(T.ToolError):
        T.written(project, path, "x")


def test_edit_is_kind_to_small_models(project):
    assert "[:2]" in T.edited(project, "money.py", "2:     return int(t[:1])", "2:     return int(t[:2])")[2]
    with pytest.raises(T.ToolError, match="closest"):
        T.edited(project, "money.py", "return int(t[:9])", "x")
    (project / "win.txt").write_bytes(b"a\r\nb\r\n")
    assert T.edited(project, "win.txt", "a\nb", "a\nc")[2] == "a\r\nc\r\n"


def test_calls_without_marker():
    assert loose_calls('I look.\n```json\n{"name": "read_file", "arguments": {"path": "a.py"}}\n```')[0]["function"]["name"] == "read_file"
    assert loose_calls('[{"name": "run", "parameters": {"command": "ls"}}]')
    assert not loose_calls('{"name": "read_file", "arguments": {"path": "a"}} is how a call looks.') and not loose_calls('{"name": "rm", "arguments": {}}')


@pytest.mark.skipif(sys.platform == "win32" or not T.boxed(), reason="needs bubblewrap")
def test_box(project, tmp_path):
    (tmp_path / "outside").write_text("x")
    assert T.run(project, "touch /usr/x")[0] != 0
    assert T.run(project, "ls ~/.ssh")[0] != 0
    assert T.run(project, "python3 -c \"import socket; socket.create_connection(('1.1.1.1', 53), 2)\"")[0] != 0
    assert T.run(project, "echo hi > made && cat made") == (0, "hi") and (project / "made").exists()
    assert T.run(project, "sleep 9", timeout=0.3)[0] is None


def test_shortens_before_the_context_is_full(project, tmp_path):
    a = Agent(project, tmp_path / "h", lambda *x, **k: None, lambda **q: "yes")
    a.msgs = [{"role": "system", "content": "s"}] + [{"role": "tool", "tool_call_id": str(i), "content": "x" * 3000} for i in range(20)]
    a.shorten(7000, 8192)
    assert a.msgs[1]["content"] != a.msgs[-1]["content"] and len(a.msgs) == 21


def test_new_project_and_chats(project, tmp_path, monkeypatch):
    from atelier.config import DEFAULTS
    from atelier.euler.studio import Refused
    from atelier.volta import studio
    monkeypatch.setattr("atelier.euler.studio.data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(studio, "HOME", lambda: tmp_path / "Hokusai")
    said = []
    v = studio.Volta(DEFAULTS, lambda event, **d: said.append({"event": event, **d}))
    v.create("quiz game")
    p = next(e for e in said if e["event"] == "project")
    assert (tmp_path / "Hokusai" / "quiz game").is_dir() and p["empty"] and p["chats"] == []
    for bad in ("quiz game", "../x", "a/b", "", ".."):
        with pytest.raises(Refused):
            v.create(bad)
    for order in ("first", "second"):
        v.open_project(str(project), new=True)
        v.agent.work(order, lambda msgs, **k: turn(text="ok"), 8192)
    chats = v.chats(project.resolve())
    assert [c["title"] for c in chats] == ["second", "first"]
    v.open_project(str(project), chat=chats[1]["id"])
    assert v.agent.steps["t1"]["title"] == "first" and len(v.agent.msgs) == 3
    assert v.recent()[0]["last"] == "second"
    said.clear()
    v.working, v.asked = True, {"id": "q9", "text": "?", "diff": ""}
    v.show()  # the page was loaded again while Volta waits for an answer
    assert said[0]["working"] and said[0]["chat"] == chats[1]["id"] and said[-1]["event"] == "ask"


def test_stop_while_loading(project, tmp_path, monkeypatch):
    import threading
    from atelier.config import DEFAULTS
    from atelier.server import ServerError
    from atelier.volta import studio
    monkeypatch.setattr("atelier.euler.studio.data_dir", lambda: tmp_path / "data")
    said, ended = [], threading.Event()
    v = studio.Volta(DEFAULTS, lambda event, **d: said.append(event))
    v.open_project(str(project))
    said.clear()

    class Slow:
        def stop(self):
            ended.set()

    def load(name):
        assert said == ["task"]  # the order is visible before the model is there
        v.loading = Slow()
        v.stop.set()
        assert ended.wait(3)
        raise ServerError("gone")
    monkeypatch.setattr(v, "load", load)
    v.task("hello", "m", "ask")
    assert said == ["task", "say", "idle"] and not v.working and not v.agent.msgs


def test_what_can_be_started(project):
    from atelier.volta.start import starts
    for name, text in {"test_app.py": "if __name__ == '__main__': pass", "game.py": "import pygame\n", "web.py": "import flask\nif __name__ == '__main__': 1", "index.html": "x", "site/other.html": "x", "main.js": "1"}.items():
        (project / name).parent.mkdir(exist_ok=True)
        (project / name).write_text(text)
    assert [(s["name"], s["kind"]) for s in starts(project)] == [("app.py", "program"), ("game.py", "window"), ("index.html", "page"), ("web.py", "serves"), ("site/other.html", "page")]


def test_program_talks(project):
    import time
    from atelier.volta.start import Starter
    said = []
    s = Starter(lambda event, **d: said.append((event, d)))

    def until(ok):
        end = time.monotonic() + 10
        while not ok() and time.monotonic() < end:
            time.sleep(0.02)
        assert ok(), said
    text = lambda: "".join(d["text"] for e, d in said if e == "out")  # noqa: E731
    (project / "app.py").write_text("n = input('Name? ')\nprint('Hallo', n, 'ü')\nraise SystemExit(3)\n", encoding="utf-8")
    s.start(project, "app.py")
    until(lambda: "Name? " in text())
    s.type("Ada")
    until(lambda: said[-1] == ("ended", {"code": 3}))
    assert "Hallo Ada ü" in text()
    (project / "app.py").write_text("while True: print('x' * 50)\n")
    s.start(project, "app.py")
    until(lambda: "xxx" in text())
    s.close()
    assert said[-1] == ("ended", {"code": None}) and s.proc is None


def test_page_needs_the_key(project, monkeypatch):
    import httpx
    from atelier.volta import start
    opened = []
    monkeypatch.setattr(start.webbrowser, "open", opened.append)
    (project / "index.html").write_text("<h1>hi</h1>")
    (project / ".env").write_text("secret")
    (project.parent / "outside.txt").write_text("secret")
    (project / "link.txt").symlink_to(project.parent / "outside.txt")
    s = start.Starter(lambda *a, **k: None)
    s.start(project, "index.html")
    base = opened[0].split("/index.html")[0]
    try:
        assert httpx.get(base + "/index.html").status_code == 403 and httpx.get(base + "/index.html?volta-key=x").status_code == 403
        with httpx.Client(follow_redirects=True) as c:
            assert c.get(opened[0]).text == "<h1>hi</h1>"
            assert [c.get(base + p).status_code for p in ("/.env", "/%2eenv", "/link.txt", "/../outside.txt", "/")] == [404, 404, 404, 404, 200]
    finally:
        s.close()


def test_thinking(project, tmp_path):
    from atelier.volta.agent import circles, thinking
    assert thinking("off", "switch") == {"reasoning": "off"} and thinking("long", "no") == {}
    assert thinking("short", "switch")["extra"]["thinking_budget_tokens"] == 1000 and thinking("off", "effort")["extra"] == {"reasoning_effort": "low"}
    assert circles("start " * 300) and not circles("".join(f"{i} different " for i in range(400)))
    a = Agent(project, tmp_path / "home", lambda *x, **k: None, lambda **q: "no")
    a.think, asked = "long", []

    def chat(msgs, on_piece, reasoning, **k):
        asked.append(reasoning)
        if reasoning == "on":
            a.hurry = True  # the user presses "Answer now" while it thinks
            on_piece(Completion(reasoning="hm"))
        return turn(text="done")
    a.work("x", chat, 8192)
    assert a.spent[0] > 0 and asked == ["on", "off"] and a.msgs[-1]["content"] == "done"
    a.begin("y")
    assert not a.hurry and a.spent[0] == 0


def test_says_when_an_order_was_cut_off(project, tmp_path, monkeypatch):
    from atelier.config import DEFAULTS
    from atelier.volta import studio
    monkeypatch.setattr("atelier.euler.studio.data_dir", lambda: tmp_path / "data")
    said = []
    v = studio.Volta(DEFAULTS, lambda event, **d: said.append(event))
    v.open_project(str(project))
    v.agent.begin("first")  # the app closes here
    said.clear()
    v.open_project(str(project))
    assert said[-2:] == ["error", "idle"]
    v.agent.emit("idle")
    said.clear()
    v.open_project(str(project))
    assert "error" not in said


def test_ideas_for_the_next_order(project, tmp_path):
    text = "Fertig.\n\nNEXT: Füge Tests hinzu | **Mach es bunt** | Füge Tests hinzu"
    a, events, _ = agent(project, tmp_path, [turn(text=text)])
    assert [e["text"] for e in events if e["event"] == "say"] == ["Fertig."]
    assert [e["event"] for e in events][-2:] == ["spent", "idle"]
    assert [e["items"] for e in events if e["event"] == "ideas"] == [["Füge Tests hinzu", "Mach es bunt"]]
    assert a.msgs[-1]["content"] == text and "NEXT:" in a.msgs[0]["content"]
    assert ideas("Gut.\n**NEXT:**\n1. Eins machen\n2. Zwei machen") == ("Gut.", ["Eins machen", "Zwei machen"])
    assert ideas("Gut.\nNEX") == ("Gut.", []) and ideas("What is NEXT: a word") == ("What is NEXT: a word", [])


def test_messages_during_an_order(project, tmp_path):
    events, sent = [], []
    a = Agent(project, tmp_path / "home", lambda event, **d: events.append({"event": event, **d}), lambda **q: "yes")

    def chat(msgs, on_piece, **k):
        sent.append([dict(m) for m in msgs])
        if len(sent) == 1:
            a.note("use tabs")
            on_piece(Completion(content="", reasoning="hmm"))  # only thoughts: starts again at once
            raise AssertionError("must have been interrupted")
        if len(sent) == 2:
            a.note("and be quick")
            return turn(call("read_file", path="money.py"))
        if len(sent) == 3:
            a.note("one more thing")
            return turn(text="Done.\nNEXT: a thing | b thing")
        return turn(text="Really done.")
    a.work("repair it", chat, 8192)
    assert "use tabs" in sent[1][-1]["content"] and sent[1][-1]["content"].startswith("repair it")
    assert [m["role"] for m in sent[2][-2:]] == ["tool", "user"] and "and be quick" in sent[2][-1]["content"]
    assert "one more thing" in sent[3][-1]["content"] and events[-1]["event"] == "idle"
    assert [e["state"] for e in events if e["event"] == "note"] == ["wait", "read"] * 3
    assert not any(e["event"] == "ideas" for e in events)
    a.note("too late")
    a.give_back()
    assert events[-1]["state"] == "left" and not a.notes
    assert [e["state"] for e in a.events() if e["event"] == "note"] == ["read"] * 3


def test_finds_tool_chains_of_the_home_folder(project, tmp_path, monkeypatch):
    tool = tmp_path / "home" / ".elan" / "bin" / "lean-test"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\necho found\n")
    tool.chmod(0o755)
    monkeypatch.setattr(T.Path, "home", lambda: tmp_path / "home")
    assert str(tool.parent) in T.clean_env()["PATH"]
    if T.sys.platform != "win32":
        assert T.run(project, "lean-test") == (0, "found")


def test_gist_shows_errors():
    from atelier.volta.agent import gist
    assert gist("10 passed, 2 errors") == "10 passed, 0 failed, 2 errors"
    assert gist("1 passed, 1 error") == "1 passed, 0 failed, 1 error"
    assert gist("10 passed, 0 failed") == "10 passed, 0 failed"


def test_read_file_part_and_bad_range(project):
    (project / "one.txt").write_text("x\n")
    assert T.read_file(project, "money.py")[1] == "All 2 lines"
    assert T.read_file(project, "one.txt")[1] == "All 1 line"
    with pytest.raises(T.ToolError, match="before first"):
        T.read_file(project, "money.py", first=2, last=1)


def test_a_downloaded_model_appears_without_a_restart(tmp_path, monkeypatch):
    from atelier.detect import gguf
    from atelier.volta.studio import Volta
    v = Volta.__new__(Volta)
    v._models = v._files = None
    v.cfg = {"paths": {"model_dirs": [str(tmp_path)]}}
    reads = []
    monkeypatch.setattr("atelier.detect.model_dirs", lambda cfg: [tmp_path])
    monkeypatch.setattr(gguf, "ollama_dirs", lambda extra: [])
    monkeypatch.setattr(gguf, "find_models", lambda dirs, *a, **k: (reads.append(1), ([{"name": f.stem} for f in sorted(tmp_path.glob("*.gguf"))], []))[1])
    (tmp_path / "a.gguf").write_bytes(b"1")
    for _ in range(2):
        v.look_again()
        assert [m["name"] for m in v.models()] == ["a"]
    assert len(reads) == 1   # nothing new: the files are not read again
    (tmp_path / "b.gguf.part").write_bytes(b"1")
    v.look_again()
    assert len(v.models()) == 1 and len(reads) == 1
    (tmp_path / "b.gguf").write_bytes(b"1")
    v.look_again()
    assert [m["name"] for m in v.models()] == ["a", "b"]
