"""A full context: Volta shortens the talk and goes on, instead of ending with an error of the server."""

import itertools
import json

import pytest
from test_volta import project, turn  # noqa: F401

from atelier.client import ChatError
from atelier.volta.agent import SUM_UP, Agent


IDS = itertools.count()


def call(name, **a):
    return {"id": f"id{next(IDS)}", "type": "function", "function": {"name": name, "arguments": json.dumps(a)}}


class Server:
    """Counts like llama-server and refuses what does not fit."""

    def __init__(self, ctx, turns):
        self.ctx, self.turns, self.refused, self.sums, self.seen = ctx, iter(turns), 0, 0, []

    def __call__(self, msgs, tools=None, **k):
        n = (len(json.dumps(msgs, ensure_ascii=False)) + len(json.dumps(tools))) // 3
        if n >= self.ctx:
            self.refused += 1
            raise ChatError('HTTP 400: ' + json.dumps({"error": {"code": 400, "message": f"request ({n} tokens) exceeds the available context size ({self.ctx} tokens), try increasing it",
                                                                 "type": "exceed_context_size_error", "n_prompt_tokens": n, "n_ctx": self.ctx}}))
        well_formed(msgs)
        if msgs[0]["content"] == SUM_UP:
            self.sums += 1
            return turn(text="chapter 1 has the code K1")
        self.seen.append(json.loads(json.dumps(msgs)))
        c = next(self.turns)
        c.prompt_tokens = n
        return c


def well_formed(msgs):
    open_calls = set()
    assert [m["role"] for m in msgs[:2]] == ["system", "user"]
    for m in msgs:
        if m["role"] == "tool":
            assert m["tool_call_id"] in open_calls
            open_calls.discard(m["tool_call_id"])
        else:
            assert not open_calls
            open_calls = {t["id"] for t in m.get("tool_calls") or []}


@pytest.fixture
def make(project, tmp_path):  # noqa: F811
    events = []
    a = Agent(project, tmp_path / "h", lambda event, **d: events.append({"event": event, **d}), lambda **q: "yes")
    return a, events


def test_a_long_talk_becomes_a_summary(make):
    a, events = make
    s = Server(16384, [turn(text=f"Answer {i}. " + "word " * 1500) for i in range(20)])
    for i in range(20):
        assert a.work(f"question {i}", s, 16384)
    assert s.refused == 0 and any(e["event"] == "notice" and "shortened" in e["message"] for e in events)
    last = s.seen[-1]
    assert last[-1]["content"].endswith("question 19") or "question 19" in last[-1]["content"]
    assert "question 15" in json.dumps(last) and len(last) < 20


def test_large_new_results_fit(make, project):  # noqa: F811
    a, _ = make
    for i in range(6):
        (project / f"big{i}.txt").write_text(f"file {i}\n" + "some text here\n" * 1500)
    s = Server(16384, [turn(*(call("read_file", path=f"big{i}.txt") for i in range(6))), turn(text="Read.")])
    assert a.work("read all", s, 16384) and s.refused == 0
    assert "read all" in s.seen[-1][1]["content"]


def test_many_steps_keep_order_and_notes(make, project):  # noqa: F811
    a, _ = make
    steps = [turn(call("note", text="the key is 42"))]
    steps += [turn(call("write_file", path=f"n{i}.md", content="line\n" * 900), text="Thoughts " * 150) for i in range(40)]
    s = Server(16384, [*steps, turn(text="Done.")])
    assert a.work("write many files", s, 16384) and s.refused == 0
    assert "write many files" in s.seen[-1][1]["content"] and "the key is 42" in json.dumps(s.seen[-1])


def test_the_server_has_less_than_expected(make):
    a, _ = make
    a.work("first", Server(65536, [turn(text="long " * 12000)]), 65536)
    s = Server(16384, [turn(text="Fine.")])  # another model, and Volta believes that it has more
    assert a.work("second", s, 65536) and s.refused == 1


def test_what_never_fits_says_so(make):
    a, _ = make

    def full(msgs, **k):
        raise ChatError("Context size has been exceeded.")
    with pytest.raises(ChatError, match="Choose more context"):
        a.work("x", full, 16384)


def test_new_results_that_fit_stay_whole(make, project):  # noqa: F811
    a, _ = make
    for i in range(2):
        (project / f"c{i}.txt").write_text("a longer line of plain text for this file\n" * 100 + f"the code is K{i}\n" + "a longer line of plain text for this file\n" * 100)
    s = Server(24576, [turn(*(call("read_file", path=f"c{i}.txt") for i in range(2))), turn(text="Read.")])
    a.work("read both", s, 24576)
    assert all(f"the code is K{i}" in json.dumps(s.seen[-1]) for i in range(2))


def test_a_warning_comes_before_much_is_forgotten(make, project):  # noqa: F811
    a, _ = make
    for i in range(3):
        (project / f"d{i}.txt").write_text("a longer line of plain text for this file\n" * 240)
    s = Server(16384, [turn(*(call("read_file", path=f"d{i}.txt") for i in range(3))), turn(text="Read.")])
    a.work("read them", s, 16384)
    assert "nearly used up" in s.seen[-1][-1]["content"]


def test_the_model_writes_down_what_goes(make, project):  # noqa: F811
    a, _ = make
    for i in range(4):
        (project / f"e{i}.txt").write_text("a longer line of plain text for this file\n" * 200)
    s = Server(16384, [turn(*(call("read_file", path=f"e{i}.txt") for i in (0, 1))), turn(*(call("read_file", path=f"e{i}.txt") for i in (2, 3))), turn(text="Read.")])
    assert a.work("read them", s, 16384) and s.sums and s.refused == 0
    assert "chapter 1 has the code K1" in s.seen[-1][1]["content"] and "read them" in s.seen[-1][1]["content"]
