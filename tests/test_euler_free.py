"""Free building: a scripted model, and the real Blender where there is one."""

import json
import os
from pathlib import Path

import httpx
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


@real
def test_helpers_colours_and_the_line_of_an_error(st):
    code = "bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))\nbpy.context.object.name = 'box'\nm = bpy.data.materials.new('m'); m.diffuse_color = (1, 0, 0, 1)\nbpy.context.object.data.materials.append(m)\nbpy.ops.object.convert(type='MESH')\n"
    st.client = Script(call("run_bpy", code=code), call("run_bpy", code="tube('handle', [(0.5, 0, 0.2), (0.8, 0, 0.5), (0.5, 0, 0.8)], 0.05, '#00ff00')"), Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a mug", "model": "m", "start": "free"})
    told = st.client.asked[1][-1]["content"]
    assert "line 5: bpy.ops.object.convert(type='MESH')" in told and "- box: middle" in told
    assert {m["name"]: m["color"] for m in st.meshes(st.folder, 1)} == {"box": "#ff0000", "handle": "#00ff00"}
    assert st.object["versions"][0]["drafts"] == [{"n": 1, "faults": 0}]


@real
def test_half_an_object_is_better_than_nothing(st, monkeypatch):
    monkeypatch.setattr(free, "STEPS", 1)
    st.client = Script(call("run_bpy", code=BODY + "1/0"))
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert st.object["versions"][0]["drafts"] == [{"n": 1, "faults": 1}]


@real
def test_linked_twice_is_no_error_and_names_stay(st):
    st.client = Script(call("run_bpy", code=BODY + "ball = bpy.context.object\nbpy.context.collection.objects.link(ball)\nbpy.data.collections.new('x').objects.link(ball)"),
                       call("run_bpy", code="ball.scale.x = 1.2\nme = bpy.data.objects.new('copy', ball.data.copy())\nbpy.context.scene.collection.objects.link(me)\nme.location.z = 0.6"), Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert "error" not in str(st.client.asked[-1]) and {m["name"] for m in st.meshes(st.folder, 1)} == {"body", "copy"}


def test_own_helpers_go_and_the_lines_stay():
    code = "import bpy\ndef paint(obj, c):\n    broken = (*[1] + [2])\n\n    return 1\n\n# Cup\npaint(o, '#fff000')\ndef tubes(): pass"
    out = free.ready(code).split("\n")
    assert out == ["import bpy", "", "", "", "", "", "# Cup", "paint(o, '#fff000')", "def tubes(): pass"]


@real
def test_leftovers_do_not_take_the_name(st):
    st.client = Script(call("run_bpy", code=BODY + "s = bpy.data.objects.new('straw', bpy.context.object.data.copy())\n1/0"),
                       call("run_bpy", code="n = bpy.data.objects.new('straw', s.data); n.location.z = 0.5\nbpy.context.collection.objects.link(n)\ntube('hose', [(0, 0, 0), (0, 0, 1)], 0.1)\ntube('hose', [(0, 0, 0), (0, 0, 1)], 0.1)"), Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert {m["name"] for m in st.meshes(st.folder, 1)} == {"body", "straw", "hose"}


@real
@pytest.mark.parametrize("answers", [1, 3])
def test_a_model_that_dies_takes_no_draft_with_it(st, answers):
    class Dies(Script):
        def chat(self, msgs, **k):
            if not self.answers:
                raise httpx.RemoteProtocolError("gone")
            return super().chat(msgs, **k)
    st.sees = True
    st.client = Dies(*[call("run_bpy", code=BODY), call("run_bpy", code="bpy.data.objects['body'].scale.x = 2"), Completion(content="DONE")][:answers])
    st.run({"op": "make", "text": "Build a ball", "model": "m", "start": "free"})
    assert st.object["versions"][0]["draft"] == min(answers, 2)


@real
def test_round_is_smooth_and_edges_stay_sharp(st):
    st.client = Script(call("run_bpy", code="bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=1, depth=2, location=(0, 0, 1)); bpy.context.object.name = 'can'"), Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a can", "model": "m", "start": "free"})
    vert = st.meshes(st.folder, 1)[0]["vert"]
    assert len(vert) // 6 == 24 * 4  # each corner has one normal for the round side and one for the lid


@real
def test_a_bend_is_a_bend(st):
    points = "[(0, 0, 0), (0, 0, 1), (0.5, 0, 1)]"
    st.client = Script(call("run_bpy", code=f"tube('round', {points}, 0.02, '#ff0000')\ntube('straw', {points}, 0.02, '#ff0000', bend=True)"), Completion(content="DONE"))
    st.run({"op": "make", "text": "Build a straw", "model": "m", "start": "free"})
    out = {m["name"]: m["vert"] for m in st.meshes(st.folder, 1)}
    left = {n: min(v[i] for i in range(0, len(v), 6)) for n, v in out.items()}
    assert left["straw"] > -0.021 and left["round"] < -0.03  # the round one swings out before the corner
