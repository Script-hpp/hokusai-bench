"""Free building: the model writes Blender code itself, sees the result and repairs it. For large models; small ones do better with templates.

The model has two tools, run_bpy and look. Every state that shows something becomes a draft, because a later one is not always better
(docs/euler-frei.md). At the end the model names the best draft, and the user may take another one.

What code can judge better than a model is measured here after every run: parts that touch nothing, the ground, the size.
Model code runs only in a locked Blender (blender.py). Where that is not possible, the user has to agree first.
"""

from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from atelier.client import ChatError, ChatTimeout
from atelier.euler.blender import BlenderError, fetch

CTX = 24576
STEPS, LIMIT = 24, 420  # answers of the model, seconds: the time is the real limit, a repaired line costs little of it
CHANGE_STEPS, CHANGE_LIMIT = 12, 240
MOST = 200_000  # triangles, more is too much for a game asset and for the view in the app
RULES = ("You write Python code with bpy (Blender 5, background mode). Units are metres, the ground is z = 0, the front faces -y, up is +z.\n"
         "- Every part is an object of its own with a short English name, for example body, left_ear, door. Never keep names like Cube.001.\n"
         "- Two helpers exist already. Call them, never define them yourself: paint(obj, '#rrggbb') gives an object its colour, "
         "tube(name, [(x, y, z), ...], radius, '#rrggbb') makes round curves such as handles, stems and cables. "
         "With bend=True the pieces stay straight and the corners are clear, for straws and pipes.\n"
         "- Every part gets a colour. No image files, no texture nodes.\n"
         "- Nothing is transparent. A glass or a window is a solid light colour, so what is inside must reach above the rim or show in an opening.\n"
         "- No camera, no lights, no ground plane: they are added for you.\n"
         "- Every part touches another one or the ground. Nothing floats.\n"
         "- Use what fits: primitives, bmesh, tube, modifiers (bevel, subdivision, solidify, boolean, array, mirror).\n"
         "- Put a short comment before each part that says what it is.\n")
MAKE = "{wish}\n\nBuild it in Blender as a clean, stylised 3D game asset that everybody recognises at once. The scene starts empty.\n" + RULES + "Build with run_bpy, check with {check}, repair what is wrong, and answer DONE when it is good."
CHANGE = ("A 3D object is open in Blender: {title}. The user wants a change: {wish}\n\nThe object now:\n{scene}\n\n" + RULES +
          "The scene stays as it is, so change only what the user asked for and leave everything else alone. Do not build the object again and do not clear the scene. "
          "Work with run_bpy, check with {check}, and answer DONE when the change is done.")
RUN = {"type": "function", "function": {"name": "run_bpy", "description": "Run Python code in Blender. The scene and your variables stay between calls. Returns prints, errors and a measurement of the scene.",
       "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}}
LOOK = {"type": "function", "function": {"name": "look", "description": "Two pictures of the scene: from the side above, and from the front.",
        "parameters": {"type": "object", "properties": {}}}}
SEEN = ("This is your work now, from the side above and from the front. Does it show what was asked for, so that somebody who does not know the order recognises it? "
        "Repair the worst fault, or answer DONE.")
BEST = "These are drafts of the same order: {wish}\nWhich one shows it best: shape, proportions, colours, every part in its place? A later draft is not always better."

# Runs in Blender. Objects that touch each other form a group; a group without contact to the ground floats, unless it is the only one.
MEASURE = r'''
import json
from mathutils.bvhtree import BVHTree
for mat in bpy.data.materials:  # a colour that was set only for the viewport counts for the export too
    n = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if mat.node_tree else None
    plain = lambda c: all(abs(x - .8) < .001 for x in c[:3])
    if n and not n.inputs["Base Color"].links and plain(n.inputs["Base Color"].default_value) and not plain(mat.diffuse_color):
        n.inputs["Base Color"].default_value = mat.diffuse_color
for o in bpy.context.scene.objects:  # round things look round and edges stay sharp, unless the model already chose the shading itself
    if o.type == "MESH" and len(o.data.polygons) > 6 and not any(f.use_smooth for f in o.data.polygons):
        o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        o.data.set_sharp_from_angle(angle=0.6)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
found, tris = [], 0
for o in bpy.context.scene.objects:
    if o.type not in ("MESH", "CURVE", "SURFACE", "FONT", "META") or o.hide_render or not o.visible_get(): continue
    e = o.evaluated_get(dg)
    try: m = e.to_mesh()
    except RuntimeError: continue
    if m and len(m.polygons):
        m.calc_loop_triangles(); tris += len(m.loop_triangles)
        v = [o.matrix_world @ x.co for x in m.vertices]
        found.append((o, v, [tuple(t.vertices) for t in m.loop_triangles] if len(m.loop_triangles) <= 60000 else None))
    e.to_mesh_clear()
if not found:
    print("@M " + json.dumps({"parts": [], "tris": 0}))
else:
    box = [([min(p[i] for p in v) for i in range(3)], [max(p[i] for p in v) for i in range(3)]) for _, v, _ in found]
    lo, hi = [min(b[0][i] for b in box) for i in range(3)], [max(b[1][i] for b in box) for i in range(3)]
    near = 0.01 * max(hi[i] - lo[i] for i in range(3))
    tree = [BVHTree.FromPolygons(v, t) if t else None for _, v, t in found]
    group = list(range(len(found)))
    def top(i):
        while group[i] != i: i = group[i]
        return i
    def inside(p, k):  # a small part may sit completely inside a large one
        at, normal, _, _ = tree[k].find_nearest(p)
        return at is not None and (p - at).dot(normal) < 0
    for i in range(len(found)):
        for j in range(i):
            if top(i) == top(j) or any(box[i][0][k] > box[j][1][k] + near or box[j][0][k] > box[i][1][k] + near for k in range(3)): continue
            a, b = tree[i], tree[j]
            if a is None or b is None or a.overlap(b): touch = True
            else:
                few = lambda v: v[::max(1, len(v) // 400)]
                touch = any(b.find_nearest(p, near)[0] is not None for p in few(found[i][1])) or any(a.find_nearest(p, near)[0] is not None for p in few(found[j][1])) or inside(found[i][1][0], j) or inside(found[j][1][0], i)
            if touch: group[top(i)] = top(j)
    ground = {top(i) for i in range(len(found)) if box[i][0][2] <= lo[2] + near}
    def colour(o):
        s = next((s.material for s in o.material_slots if s.material), None)
        return s.name if s else None
    print("@M " + json.dumps({"tris": tris, "lo": [round(x, 3) for x in lo], "hi": [round(x, 3) for x in hi],
        "parts": [{"name": o.name, "size": [round(b[1][i] - b[0][i], 3) for i in range(3)], "mid": [round((b[1][i] + b[0][i]) / 2, 3) for i in range(3)], "material": colour(o), "floats": top(i) not in ground} for i, ((o, _, _), b) in enumerate(zip(found, box))]}))
'''

# Runs in Blender: what the app shows, the GLB, and the scene itself so that a later change can go on from here.
FINISH = r'''
import base64, json
D = json.loads(base64.b64decode("{data}").decode())
dg, out = bpy.context.evaluated_depsgraph_get(), []
def srgb(c): return round(255 * min(1, max(0, 12.92 * c if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055)))
def colour(m):
    if not m: return "#b8b8b8"
    n = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
    c = n.inputs["Base Color"].default_value if n else m.diffuse_color
    return "#" + "".join("%02x" % srgb(x) for x in c[:3])
for o in bpy.context.scene.objects:
    if o.type not in ("MESH", "CURVE", "SURFACE", "FONT", "META") or o.hide_render or not o.visible_get(): continue
    e = o.evaluated_get(dg)
    try: m = e.to_mesh()
    except RuntimeError: continue
    if not m or not len(m.polygons):
        e.to_mesh_clear(); continue
    m.calc_loop_triangles()
    turn = o.matrix_world.to_3x3().inverted_safe().transposed()
    edges = {{}}
    for f in m.polygons:
        for k in f.edge_keys: edges[k] = edges.get(k, 0) + 1
    closed, some = all(n == 2 for n in edges.values()), {{}}
    for t in m.loop_triangles:
        lists = some.setdefault(t.material_index, [])
        if not lists or len(lists[-1][1]) > 180000 or len(lists[-1][0]) > 60000: lists.append([{{}}, [], []])  # the view counts corners with 16 bits
        seen, tri, vert = lists[-1]
        for loop, v in zip(t.loops, t.vertices):
            n = tuple(round(x, 2) for x in (turn @ m.corner_normals[loop].vector).normalized())
            if (v, n) not in seen:
                seen[v, n] = len(seen)
                vert += [round(x, 4) for x in o.matrix_world @ m.vertices[v].co] + list(n)
            tri.append(seen[v, n])
    slots = [s.material for s in o.material_slots]
    for i, lists in some.items():
        for _, tri, vert in lists: out.append({{"name": o.name, "vert": vert, "tri": tri, "closed": closed, "color": colour(slots[i] if i < len(slots) else None)}})
    e.to_mesh_clear()
open(D["mesh"], "w", encoding="utf-8").write(json.dumps(out))
bpy.ops.wm.save_as_mainfile(filepath=D["blend"], copy=True, compress=True)
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.export_scene.gltf(filepath=D["glb"], export_format="GLB", export_yup=True, export_apply=True)
'''
PAINT = r'''
import base64, json
D = json.loads(base64.b64decode("{data}").decode())
o = bpy.data.objects[D["part"]]
line = lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
m = bpy.data.materials.new(D["part"] + "_paint"); m.use_nodes = True
n = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
n.inputs["Base Color"].default_value = [*(line(int(D["color"][i:i + 2], 16) / 255) for i in (1, 3, 5)), 1]
if o.material_slots: o.material_slots[0].link = "OBJECT"; o.material_slots[0].material = m
else: o.data.materials.append(m)
'''


LINK = re.compile(r"([\w.]+(?:\[[^\]\n]*\])?\.objects)\.link\(")
OWN = re.compile(r"^def (?:paint|tube)\(.*(?:\n(?:[ \t].*|[ \t]*(?=\n)))*", re.M)


def ready(code: str) -> str:
    """Code of a model as it runs. Its own versions of our helpers go (they were wrong most of the time), the line numbers stay."""
    return LINK.sub(r"link_once(\1, ", OWN.sub(lambda m: "\n" * m[0].count("\n"), code))


def coded(code: str, data: dict) -> str:
    return code.format(data=base64.b64encode(json.dumps(data).encode()).decode())


def measure(blender: Any) -> dict | None:
    """What stands in the scene. None when it cannot be measured."""
    r = blender.call({"op": "exec", "code": MEASURE, "all": True}, timeout=60)
    line = next((x for x in str(r.get("stdout", "")).splitlines() if x.startswith("@M ")), None)
    return json.loads(line[3:]) if line else None


def faults(m: dict | None) -> list[str]:
    if m is None:
        return []
    if not m["parts"]:
        return ["The scene shows nothing yet."]
    out = []
    if loose := [p["name"] for p in m["parts"] if p["floats"]]:
        out.append("These parts touch nothing and float: " + ", ".join(loose[:12]) + ". Move them until they touch what they belong to.")
    size = max(h - low for h, low in zip(m["hi"], m["lo"]))
    if abs(m["lo"][2]) > 0.03 * size:
        out.append(f"The lowest point is at z = {m['lo'][2]}, it should be 0.")
    if m["tris"] > MOST:
        out.append(f"{m['tris']:,} triangles are too many. Stay below {MOST:,}: fewer segments and subdivision levels.")
    return out


def listing(m: dict | None) -> str:
    if not m or not m["parts"]:
        return "empty"
    lines = [f"- {p['name']}: middle {p['mid']}, size {p['size']}, material {p['material']}" for p in m["parts"][:60]]
    return "\n".join(lines) + (f"\n- and {len(m['parts']) - 60} more" if len(m["parts"]) > 60 else "")


def notes(arguments: str) -> list[str]:
    """The comments of the code while it is written: what the model is working on at this moment, in its own words."""
    out = []
    for line in arguments.split("\\n")[:-1]:  # the last line is not complete yet
        c = re.match(r"\s*#+[\s=\-]*([A-Za-z][^\\]{2,60}?)[\s=\-:]*$", line)
        if c and not re.search(r"[=(){}\[\]]", c[1]):
            out.append(c[1])
    return out


def shorten(msgs: list[dict]) -> None:
    """Older code and pictures leave the talk when it gets long: the scene in Blender still has what they built."""
    calls = [c for m in msgs for c in m.get("tool_calls") or [] if c["function"]["name"] == "run_bpy"]
    for c in calls[:-1]:
        c["function"]["arguments"] = json.dumps({"code": "# older code, it ran already"})


class Free:
    """One order. `owner` is the studio: it has .client, .blender, .sees, .stop, .enough and .level."""

    def __init__(self, owner: Any, folder: Path, tell: Callable[..., None], stopped: type[Exception]):
        self.o, self.folder, self.tell, self.Stopped = owner, folder, tell, stopped
        self.drafts: list[dict] = []  # {n, faults, pictures}
        self.start: Path | None = None  # the scene a change begins with

    def pictures(self) -> list[str]:
        out = []
        for view in ("iso", "front"):
            f = self.o.blender.tmp / f"{view}.png"
            f.unlink(missing_ok=True)
            r = self.o.blender.call({"op": "render", "path": str(f), "size": 448, "view": view}, timeout=120)
            if "error" in r or not f.is_file():
                raise RuntimeError(r.get("error") or "no picture")
            out.append(base64.b64encode(fetch(f)).decode())
        return out

    def finish(self, n: int) -> list[dict]:
        """The scene as it stands now becomes draft n: d<n>.glb, .blend and .json."""
        tmp = self.o.blender.tmp
        files = {"glb": tmp / "d.glb", "blend": tmp / "d.blend", "mesh": tmp / "d.json"}
        for f in files.values():
            f.unlink(missing_ok=True)
        r = self.o.blender.call({"op": "exec", "code": coded(FINISH, {k: str(f) for k, f in files.items()})}, timeout=150)
        if "error" in r or not all(f.is_file() for f in files.values()):
            raise RuntimeError(r.get("error") or "GLB")
        self.folder.mkdir(parents=True, exist_ok=True)
        meshes = json.loads(fetch(files["mesh"]))
        for kind, f in files.items():
            (self.folder / f"d{n}{'.json' if kind == 'mesh' else f.suffix}").write_bytes(fetch(f))
        return meshes

    def draft(self, bad: list[str]) -> None:
        n = len(self.drafts) + 1
        meshes = self.finish(n)
        if not meshes:
            return
        self.drafts.append({"n": n, "faults": bad, "pictures": self.pictures() if self.o.sees else []})
        self.tell("draft", n=n, parts=meshes, faults=len(bad))

    def run(self, arguments: str) -> str:
        try:
            code = json.loads(arguments or "{}")["code"]
        except (ValueError, KeyError, TypeError):
            return "The call was not complete. Write shorter code."
        self.tell("status", phase="run")
        try:
            r = self.o.blender.call({"op": "exec", "code": ready(code), "keep": True}, timeout=90)
        except BlenderError:  # too much work, or Blender crashed: go on from the newest draft
            self.o.locked_blender(self.folder / f"d{self.drafts[-1]['n']}.blend" if self.drafts else self.start)
            return "error: Blender stopped, the code was too heavy or crashed it. The scene is back at the state before. Use simpler geometry."
        if "error" in r:
            text = code.splitlines()
            where = [f"line {n}: {text[n - 1].strip()[:160]}" for n in r.get("lines") or [] if n <= len(text)]
            return "\n".join([f"error: {r['error']}", *where, "Everything before that line ran, and its objects are in the scene now:", listing(measure(self.o.blender)),
                              "Go on from there: send only the corrected line and what comes after it."])
        m = measure(self.o.blender)
        bad = faults(m)
        if m and m["parts"] and m["tris"] <= MOST:
            self.draft(bad)
        said = str(r.get("stdout") or "").strip()[-600:]
        return "\n".join(x for x in (said, *(bad or [f"The code ran. {len(m['parts'])} parts, every part has contact." if m else "The code ran."])) if x)

    def work(self, text: str, steps: int, limit: float) -> None:
        """Until the model is done, the time is over, or the user says that it is good enough."""
        o, end = self.o, time.perf_counter() + limit
        msgs: list[dict] = [{"role": "user", "content": text}]
        tools = [RUN, LOOK] if o.sees else [RUN]
        reminded = False
        for turn in range(steps):
            if time.perf_counter() > end or o.enough.is_set():
                return
            self.tell("status", phase="write" if turn == 0 else "improve")
            shown = 0

            def on_piece(c: Any) -> None:
                nonlocal shown
                if o.stop.is_set():
                    raise self.Stopped
                if o.enough.is_set() and self.drafts:
                    raise Enough
                said = [x for t in c.tool_calls or [] if t["function"]["name"] == "run_bpy" for x in notes(t["function"]["arguments"])]
                for x in said[shown:]:
                    self.tell("step", text=x)
                shown = len(said)
            try:
                c = o.client.chat(msgs, tools=tools, max_tokens=7000, temperature=0.6, seed=int(time.time()) % 1_000_000, reasoning="off", deadline=end + 60, on_piece=on_piece)
            except Enough:
                return
            except (ChatTimeout, httpx.HTTPError):  # too slow, or the model is gone: the drafts stay
                if self.drafts:
                    return
                raise
            except ChatError as exc:
                if turn == steps - 1 and not self.drafts:
                    raise
                shorten(msgs)
                msgs.append({"role": "user", "content": f"Your last call could not be read ({str(exc)[:80]}). Write shorter code."})
                continue
            msgs.append(c.message())
            if not c.tool_calls:
                loose = self.drafts and self.drafts[-1]["faults"]
                if self.drafts and (not loose or reminded):
                    return
                reminded = True  # once: a measured fault, or an answer without any code
                msgs.append({"role": "user", "content": "Not done yet: " + " ".join(loose) if loose else "Nothing is built yet. Use run_bpy."})
                continue
            images: list[str] = []
            for call in c.tool_calls:
                if o.stop.is_set():
                    raise self.Stopped
                if call["function"]["name"] == "look" and o.sees:
                    self.tell("status", phase="look")
                    try:
                        images, answer = self.pictures(), "The pictures follow."
                    except RuntimeError as exc:
                        answer = f"error: {exc}"
                elif call["function"]["name"] == "run_bpy":
                    answer = self.run(call["function"]["arguments"])
                else:
                    answer = "There is no such tool."
                msgs.append({"role": "tool", "tool_call_id": call["id"], "content": answer})
            if images:
                for m in msgs:  # only the newest pictures stay
                    if isinstance(m["content"], list):
                        m["content"] = "(older pictures)"
                msgs.append({"role": "user", "content": [*map(image, images), {"type": "text", "text": SEEN}]})
            if (c.prompt_tokens or 0) + (c.output_tokens or 0) > CTX - 9000:
                shorten(msgs)

    def best(self, wish: str) -> int:
        """The draft to show: the model chooses if it can see, else the newest counts. A floating part is told but does not decide,
        because an early draft without faults may simply be unfinished."""
        good = self.drafts[-4:]
        if len(good) == 1 or not self.o.sees or self.o.enough.is_set():
            return good[-1]["n"]
        self.tell("status", phase="choose")
        content: list[dict] = [{"type": "text", "text": BEST.format(wish=wish)}]
        for d in good:
            content += [{"type": "text", "text": f"Draft {d['n']}{' (a part floats)' if d['faults'] else ''}:"}, *map(image, d["pictures"])]
        schema = {"type": "object", "additionalProperties": False, "required": ["reason", "best"], "properties": {
            "reason": {"type": "string", "maxLength": 200}, "best": {"type": "integer", "enum": [d["n"] for d in good]}}}
        try:
            c = self.o.client.chat([{"role": "user", "content": content}], max_tokens=200, temperature=0, seed=42, reasoning="off", deadline=time.perf_counter() + 90,
                                   response_format={"type": "json_schema", "json_schema": {"name": "best", "strict": True, "schema": schema}})
            return int(json.loads(c.content)["best"])
        except (ChatError, TimeoutError, httpx.HTTPError, ValueError, KeyError):
            return good[-1]["n"]


class Enough(Exception):
    """The user is happy with what is there."""


def image(data: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}
