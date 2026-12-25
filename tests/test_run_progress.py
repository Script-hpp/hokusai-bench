"""What the app is told during a run: which model, how far, how long still, and the picture (issue 17)."""

import base64
import json
from types import SimpleNamespace

import pytest
from rich.console import Console

from atelier import runner
from atelier.canvas import mcp_server


def _session(tmp_path, models=2):
    tasks = [SimpleNamespace(id=i, suite=s, title=i, kind=k) for i, s, k in
             [("speed.sustained", "A", "speed"), ("logic.shop", "B", "chat"), ("logic.smithy", "B", "chat"), ("svg.clock", "F", "chat")]]
    artists = [runner.Artist(name=f"m{i}", kind="gguf", provider="llama.cpp") for i in range(models)]
    return runner.Session({"protocol": {}}, {}, tasks, artists, runner.RunSettings("standard", "off", 1), tmp_path, Console(quiet=True))


def _row(model, task, suite, **more):
    return {"model": model, "task_id": task, "suite": suite, "attempt": "1/1", "attempt_key": f"{model}|{task}", "status": "ok", "score": 100, "passed": True, **more}


@pytest.fixture
def heard(monkeypatch, capsys):
    monkeypatch.setenv("ATELIER_PROGRESS", "1")
    return lambda: [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]


def test_time_left_follows_the_work_not_the_number_of_tasks(tmp_path, monkeypatch, heard):
    now = [1000.0]
    monkeypatch.setattr(runner.time, "monotonic", lambda: now[0])
    s = _session(tmp_path)
    assert s._where(begin=False)["left_s"] is None
    s.measuring(s.artists[0], s.tasks[0])
    now[0] += 300  # the long task: 1 of 8 tasks, but nearly half of the work
    s.emit(_row("m0", "speed.sustained", "A"))
    first, done = heard()
    assert first["phase"] == "measure" and first["left_s"] is None and first["id"] == "speed.sustained"
    assert 300 < done["left_s"] < 420  # a plain average would say 2100
    assert (done["index"], done["count"], done["model_done"], done["model_total"]) == (0, 2, 1, 4)


def test_counting_starts_again_with_the_next_model(tmp_path, heard):
    s = _session(tmp_path)
    s.emit(_row("m0", "logic.shop", "B"))
    s._index, s._work_done = 1, 0.0
    s.emit(_row("m1", "logic.shop", "B"))
    last = heard()[-1]
    assert (last["index"], last["model_done"], last["done"]) == (1, 1, 2)


def test_a_finished_work_comes_with_its_picture(tmp_path, heard):
    s = _session(tmp_path)
    (tmp_path / "works").mkdir(exist_ok=True)
    (tmp_path / "works/a.png").write_bytes(b"png")
    s.emit(_row("m0", "svg.clock", "F", artifact="works/a.png"))
    s.emit(_row("m0", "logic.shop", "B"))
    with_picture, without = heard()
    assert base64.b64decode(with_picture["picture"].split(",")[1]) == b"png"
    assert without["picture"] is None


def test_easel_shows_the_3d_scene(tmp_path, monkeypatch):
    easel = tmp_path / "state.json"
    monkeypatch.setattr(mcp_server, "state_file", lambda: easel)
    kept = []
    monkeypatch.setattr(mcp_server.scene3d, "Scene", lambda cls=mcp_server.scene3d.Scene: kept.append(cls()) or kept[-1])
    mcp_server.build_server(tmp_path / "work")
    assert "grid" in json.loads(easel.read_text(encoding="utf-8"))
    kept[0].add_shape("box", name="Haus", color="red")
    state = json.loads(easel.read_text(encoding="utf-8"))
    assert state["image"].startswith("data:image/png;base64,") and state["last"] == "Haus" and state["steps"] == 1
