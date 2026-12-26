"""Free building: a scripted model, and the real Blender where there is one."""

import json
import os
from pathlib import Path

import pytest

from atelier.client import Completion
from atelier.config import load_config
from atelier.euler import free, studio
from atelier.euler.blender import Blender, can_lock, fetch, find_blender

real = pytest.mark.skipif(not find_blender(load_config()) or not can_lock(), reason="needs Blender and bubblewrap")
PART = """
def part(name, z, color, r=0.5):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=(0, 0, z))
    o = bpy.context.object; o.name = name
    m = bpy.data.materials.new(name); m.use_nodes = True
    next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (*color, 1)
    o.data.materials.append(m)
"""
BODY = "# Round body\n" + PART + "part('body', 0.5, (1, 0, 0))\n"


def call(name, **a):
    return Completion(tool_calls=[{"id": "c", "type": "function", "function": {"name": name, "arguments": json.dumps(a)}}])


class Script:
    """Answers one after the other, and keeps what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def chat(self, msgs, on_piece=None, **k):
        self.asked.append(json.loads(json.dumps(msgs)))
        a = self.answers.pop(0)
        if on_piece:
            on_piece(a)
        return a


@pytest.fixture
def st(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "data_dir", lambda: tmp_path)
    s = studio.Studio(load_config())
    monkeypatch.setattr(s, "load", lambda name: None)
    monkeypatch.setattr(s, "models", lambda: [])
    yield s
    if s.blender:
        s.blender.stop()


def test_notes_are_the_comments_of_finished_lines():
    written = json.dumps({"code": "import bpy\n# --- Cup body ---\nx = 1  # radius\n# x = (1, 2)\n# Straw"})[:-2]
    assert free.notes(written[written.index('"code": "') + 9:]) == ["Cup body"]


def test_faults():
    part = {"name": "cherry", "floats": True}
    assert "cherry" in free.faults({"parts": [part], "lo": [0, 0, 0], "hi": [1, 1, 1], "tris": 9})[0]
    assert "z = 0.4" in free.faults({"parts": [{**part, "floats": False}], "lo": [0, 0, 0.4], "hi": [1, 1, 1], "tris": 9})[0]
    assert "too many" in free.faults({"parts": [{**part, "floats": False}], "lo": [0, 0, 0], "hi": [1, 1, 1], "tris": 10**6})[0]
    assert free.faults(None) == [] and free.faults({"parts": [], "tris": 0})


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="no protection against links on this system")
def test_fetch_follows_no_link(tmp_path):
    (tmp_path / "secret").write_text("x")
    (tmp_path / "d.glb").symlink_to(tmp_path / "secret")
    assert fetch(tmp_path / "secret") == b"x"
    with pytest.raises(OSError):
        fetch(tmp_path / "d.glb")


def test_without_a_lock_the_user_has_to_agree(st, monkeypatch):
    monkeypatch.setattr(studio, "can_lock", lambda: False)
    with pytest.raises(studio.Refused):
        st.run({"op": "make", "text": "Build a cup", "model": "qwen4-35b-a3b", "start": "free"})
    assert not st.bold("qwen4-35b-a3b") and not list(st.root.glob("*"))


@real
def test_locked_blender_reaches_nothing(tmp_path):
    secret = Path.home() / ".atelier-lock-test"
    secret.write_text("x")
    try:
        with Blender(find_blender(load_config()), locked=True) as b:
            code = f"import os, socket\nprint(os.path.exists({str(secret)!r}), os.path.exists({str(tmp_path)!r}))\ntry: socket.create_connection(('1.1.1.1', 53), 2); print('net')\nexcept OSError: print('no net')\ntry: open('/etc/atelier', 'w'); print('wrote')\nexcept OSError: print('read-only')"
            assert b.call({"op": "exec", "code": code})["stdout"].split("\n")[:3] == ["False False", "no net", "read-only"]
            assert "SystemExit" in b.call({"op": "exec", "code": "raise SystemExit"})["error"] and b.alive()
    finally:
        secret.unlink()


@real
def test_make_change_paint_undo_take_open(st, capsys):
    st.client = Script(
        call("run_bpy", code="1/0"),
        call("run_bpy", code=BODY + "part('cherry', 3, (0, 1, 0), 0.1)\n"),  # floats
        Completion(content="DONE"),
        call("run_bpy", code="bpy.data.objects['cherry'].location.z = 1.05"),
        Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a cup", "model": "m", "start": "free"})
    asked = st.client.asked
    assert "ZeroDivisionError" in asked[1][-1]["content"] and "cherry" in asked[2][-1]["content"] and "Not done yet" in asked[3][-1]["content"]
    v = st.object["versions"][0]
    assert v["draft"] == 2 and [d["faults"] for d in v["drafts"]] == [1, 0]
    assert {m["name"]: m["color"] for m in st.meshes(st.folder, 1)} == {"body": "#ff0000", "cherry": "#00ff00"}
    assert (st.folder / "v1.glb").read_bytes()[:4] == b"glTF"

    # a change goes on from the scene, and a curve keeps its colour
    st.client = Script(call("run_bpy", code="c = bpy.data.curves.new('straw', 'CURVE'); c.dimensions = '3D'; c.bevel_depth = 0.03\ns = c.splines.new('POLY'); s.points.add(1); s.points[0].co = (0, 0, 0.9, 1); s.points[1].co = (0.2, 0, 1.6, 1)\n"
                            "o = bpy.data.objects.new('straw', c); bpy.context.collection.objects.link(o)\nm = bpy.data.materials.new('blue'); m.diffuse_color = (0, 0, 1, 1); m.use_nodes = True\nm.node_tree.nodes['Principled BSDF'].inputs[0].default_value = (0, 0, 1, 1); c.materials.append(m)"),
                       Completion(content="DONE"))
    st.run({"op": "change", "text": "add a straw", "model": "m"})
    assert "- cherry: middle" in st.client.asked[0][0]["content"]
    colors = {m["name"]: m["color"] for m in st.meshes(st.folder, 2)}
    assert colors == {"body": "#ff0000", "cherry": "#00ff00", "straw": "#0000ff"}

    st.run({"op": "paint", "part": "body", "color": "#123456"})
    assert next(m for m in st.meshes(st.folder, 3) if m["name"] == "body")["color"] == "#123456"
    st.run({"op": "set", "field": "tail", "value": 1}), st.run({"op": "level", "level": 4})
    st.run({"op": "undo"}), st.run({"op": "undo"})
    assert len(st.object["versions"]) == 1
    st.run({"op": "take", "draft": 1}), st.run({"op": "take", "draft": 9})
    assert st.object["versions"][0]["draft"] == 1
    id, st.object = st.object["id"], None
    st.run({"op": "open", "id": id})
    events = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    shown = [e for e in events if e["event"] == "object"]
    assert [(e["version"], e["attached"], e["free"]) for e in shown][-2:] == [(1, False, True)] * 2 and len(shown[-1]["drafts"]) == 2
    assert [e["n"] for e in events if e["event"] == "draft"][:2] == [1, 2]
    assert not st.blender.alive()  # code of a model does not stay


@real
def test_crash_goes_back_to_the_newest_draft(st):
    st.client = Script(call("run_bpy", code=BODY), call("run_bpy", code="import os; os._exit(1)"), call("run_bpy", code="bpy.data.objects['body'].scale.x = 2"), Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert "Blender stopped" in st.client.asked[2][-1]["content"] and len(st.object["versions"][0]["drafts"]) == 2


@real
def test_stop_leaves_nothing_and_enough_keeps_the_draft(st):
    class Late(Script):
        def chat(self, msgs, on_piece=None, **k):
            if len(self.answers) == 1:
                flag.set()
            return super().chat(msgs, on_piece, **k)
    flag = st.stop
    st.client = Late(call("run_bpy", code=BODY), call("run_bpy", code=BODY))
    with pytest.raises(studio.Stopped):
        st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert not list(st.root.glob("*")) and st.object is None
    st.stop.clear()
    flag = st.enough
    st.client = Late(call("run_bpy", code=BODY), call("run_bpy", code=BODY))
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert len(st.object["versions"][0]["drafts"]) == 1


@real
def test_the_model_chooses_among_the_drafts_it_sees(st):
    st.sees = True
    st.client = Script(call("run_bpy", code=BODY), call("look"), call("run_bpy", code="bpy.data.objects['body'].scale.x = 9"), Completion(content="DONE"), Completion(content='{"reason": "rounder", "best": 1}'))
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert st.object["versions"][0]["draft"] == 1
    assert [c["type"] for c in st.client.asked[2][-1]["content"]] == ["image_url", "image_url", "text"]
    assert sum(c["type"] == "image_url" for c in st.client.asked[4][0]["content"]) == 4
