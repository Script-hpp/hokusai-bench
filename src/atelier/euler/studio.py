"""Euler as a running process for the app: JSON commands on stdin, JSON events on stdout.

Commands: hello · make {text, model, level, start: auto | free | <template>, trust} · take {draft} · enough · change {text, model, part} · paint {part, color}
          set {field, value} · detail {part, model} · level {level} · undo · save · open {id} · stop
Events:   hello · status · part · step · draft · object · saved · stopped · error · done (ends every command)

Every version is on disk before the app hears of it: <data_dir>/euler/<id>/object.json and v<n>.glb.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import shutil
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import platformdirs

from atelier.client import ChatClient, ChatTimeout
from atelier.config import data_dir
from atelier import memstore
from atelier.euler import edit, figure, free, parts as P
from atelier.euler.blender import Blender, BlenderError, can_lock, find_blender
from atelier.euler.start import find, templates
from atelier.hub import tr

CTX = 12288  # an order needs about 4000 tokens, a change to a large object more
SIZES = (16384, 32768, 65536, 131072, 262144)  # contexts to choose from in Volta
OVERHEAD = 1024  # MB besides the model file at this CTX, until measured. 9B: 600 measured
MAX_TEXT = 500
# Best first, by blind recognition of freely built objects (docs/blender-experiment.md). Others may be chosen as well.
RANKED = ("qwen4-35b", "qwen3.6-35b", "gemma4-26b", "qwen3.5-9b", "qwen3-vl-8b", "lfm2.5-8b", "qwen3-4b")
SMALL = 3  # from this rank on, building without a template is rough (measured: 3 of 30 recognised, large models 15)
FREE = ("qwen4-35b",)  # free building beat the parts list with these (docs/euler-frei.md)
FINISH = r'''
import base64, json
D = json.loads(base64.b64decode("{data}").decode())
out = []
for o in sorted((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: D["order"].index(o.get("part") or o.name)):
    name = o.get("part") or o.name
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True); bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if o.get("atelier_kind") == "cube" and D["level"] > 2:  # soft edges catch the light
        b = o.modifiers.new("edge", "BEVEL")
        b.width, b.segments, b.limit_method = min(0.05, 0.12 * min(o.dimensions)), 1 if D["level"] == 3 else 3, "ANGLE"
        bpy.ops.object.modifier_apply(modifier=b.name)
    if o.get("atelier_kind") != "cube" or D["level"] > 3: bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))
    m = o.data; m.calc_loop_triangles()
    seen, vert, tri = {{}}, [], []
    for t in m.loop_triangles:
        for loop, v in zip(t.loops, t.vertices):
            n = tuple(round(x, 2) for x in m.corner_normals[loop].vector)
            if (v, n) not in seen:
                seen[v, n] = len(seen)
                vert += [round(x, 4) for x in o.matrix_world @ m.vertices[v].co] + list(n)
            tri.append(seen[v, n])
    edges = {{}}
    for f in m.polygons:
        for e in f.edge_keys: edges[e] = edges.get(e, 0) + 1
    out.append({{"name": name, "vert": vert, "tri": tri, "closed": all(n == 2 for n in edges.values())}})
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.export_scene.gltf(filepath=D["glb"], export_format="GLB", export_yup=True)
open(D["mesh"], "w", encoding="utf-8").write(json.dumps(out))
'''


class Stopped(Exception):
    pass


class Refused(Exception):
    """Something the user can act on; the text goes to the chat."""


TALK = threading.Lock()


def emit(event: str, **data: Any) -> None:
    with TALK:  # the tide speaks from its own thread
        sys.stdout.write(json.dumps({"event": event, **data}, ensure_ascii=False) + "\n")
        sys.stdout.flush()


@contextmanager
def tide():
    """Free memory twice a second while a model loads or leaves, and once more at the end."""
    from atelier.detect import system
    over, total = threading.Event(), system.mem_total_mb()

    def tell(last: bool = False) -> None:
        emit("tide", free_mb=system.mem_available_mb(), total_mb=total, last=last)

    def watch() -> None:
        while not over.wait(0.5):
            tell()
    tell()
    t = threading.Thread(target=watch, daemon=True)
    t.start()
    try:
        yield
    finally:
        over.set()
        t.join()
        tell(True)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-") or "object"


def title_of(text: str) -> str:
    from atelier.euler.start import ASKS
    t = re.sub(r"^(a|an|the|eine?n?|der|die|das)\s+", "", ASKS.sub("", text.strip(" .!?\n"), count=1) if text[:1].islower()
               else ASKS.sub("", text.strip(" .!?\n")[:1].lower() + text.strip(" .!?\n")[1:], count=1))
    return (t[:1].upper() + t[1:])[:60] or "Object"


def change_text(parts: list[dict], text: str) -> str:
    return f"{edit.CHANGE}\n{P.COMMON_EN}\n\nObject:\n{json.dumps({'parts': parts}, ensure_ascii=False)}\n\nThe user says: {text}"


def adapt_text(text: str, base: str) -> str:
    return (f"{text}\n\n{P.COMMON_EN}\n\n{P.GUIDE}\n{edit.EDIT.format(name=base)}"
            f"{json.dumps({'parts': templates()[base]['parts']}, ensure_ascii=False)}\n\n{text}")


class Studio:
    ctx = CTX
    space = "euler"  # folder below the data folder

    eyes = False  # the next load needs the part that sees pictures. It costs memory, so it stays away until then
    sees = False  # the running model has it
    size = 0  # context of the running model

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.root = data_dir() / self.space
        self.stop, self.enough = threading.Event(), threading.Event()
        self.trust = False  # the user agreed to code of a model without a lock
        self.server = self.client = self.blender = self.model = self.loading = None
        self.object: dict | None = None  # {id, title, versions: [{wish, parts or fields, level, start, model, at}]}
        self.level = 2
        self.problems: list[str] = []
        self.rig: dict | None = None  # joints and motions of the object shown now
        self._models: list[dict] | None = None
        self._files: set | None = None  # the model files the list was made from

    # -- what is there ----------------------------------------------------------------------
    def models(self) -> list[dict]:
        if self._models is None:
            from atelier.detect import gguf, model_dirs
            extra = self.cfg["paths"].get("ollama_dirs") or []
            found, _ = gguf.find_models(model_dirs(self.cfg), gguf.ollama_dirs(extra), ollama_cli=False)
            from atelier.llamacpp import blocked
            rows = [m if isinstance(m, dict) else m.to_dict() for m in found]
            self._models = [{**m, "blocked": blocked(m.get("foreign_type"), self.cfg)} for m in rows]
        return self._models

    def look_again(self) -> None:
        """Forget the list when model files came or went, for example after a download in the app. Reading
        every file takes seconds, looking at names and sizes does not."""
        from atelier.detect import gguf, model_dirs
        now = set()
        for base in [*model_dirs(self.cfg), *(d / "manifests" for d in gguf.ollama_dirs(self.cfg["paths"].get("ollama_dirs") or []))]:
            for folder, _, names in os.walk(base, followlinks=True):  # skips what may not be read
                for f in (Path(folder, n) for n in names if n.endswith(".gguf") or "manifests" in Path(folder).parts):
                    try:
                        now.add((str(f), f.stat().st_size))
                    except OSError:  # gone in between
                        continue
        if self._files is not None and now != self._files:
            self._models = None
        self._files = now

    def need_mb(self, m: dict, ctx: int) -> float:
        """What the model needs with this context, without the reserve for the desktop."""
        from atelier.runner import ram_need_mb
        need = ram_need_mb(m, False, self.cfg, ctx) - float(self.cfg["tuning"].get("ram_reserve_mb", 1536))
        if not m.get("cpu_tensor_bytes") and memstore.measured_mb(m, max(ctx, self.cfg["server"]["ctx_size"])) is None:  # the guess holds for the usual context
            need -= max(0.0, float(self.cfg["server"].get("overhead_mb", 2048)) - OVERHEAD)
            need += memstore.context_mb(m, max(0, ctx - self.cfg["server"]["ctx_size"]))
        return need

    def rooms(self, m: dict, free: float) -> list[dict]:
        """Sizes of the context this model can have at all, and which of them fit into the memory now."""
        most = m.get("context_length") or self.ctx
        return [{"size": s, "need_mb": round(n := self.need_mb(m, s)), "fits": n <= free} for s in sorted({x for x in SIZES if x <= most} or {most})]

    @staticmethod
    def free_mb() -> float:
        """Free memory for a model: RAM, and with a graphics card of its own also the memory there, because llama.cpp divides the model."""
        from atelier.detect import system
        from atelier.models import dedicated_vram_mb
        return (system.mem_available_mb() or 0) + max(0, dedicated_vram_mb(fresh=True) - 1024)

    def usable(self) -> list[dict]:
        from atelier.runner import ram_need_mb
        free, out, reserve = self.free_mb(), [], float(self.cfg["tuning"].get("ram_reserve_mb", 1536))
        if current := next((m for m in self.models() if m["name"] == self.model), None):  # leaves before another one loads
            free += ram_need_mb(current, False, self.cfg, self.size or self.ctx) - reserve
        for m in self.models():
            if not m.get("chat_template") or "embed" in m["name"].lower():
                continue
            rank = next((i for i, r in enumerate(RANKED) if m["name"].lower().startswith(r)), len(RANKED))
            loaded = self.model == m["name"]
            need = self.need_mb(m, self.ctx)
            # The reserve for the desktop decides between comfortable and tight, only the model itself decides whether it runs.
            out.append({"name": m["name"], "need_mb": round(need), "blocked": m.get("blocked"), "fits": not m.get("blocked") and (loaded or need <= free), "tight": not loaded and need <= free < need + reserve, "rank": rank, "tested": rank < len(RANKED), "free": m["name"].lower().startswith(FREE), "thinks": m.get("thinks", "no"), "sees": bool(m.get("mmproj")), "rooms": self.rooms(m, free)})
        return sorted(out, key=lambda m: (m["rank"], m["need_mb"], m["name"]))

    def hello(self) -> None:
        from atelier.detect import llama_cpp
        models = self.usable()
        from atelier.detect import system
        emit("hello", loaded=self.model, free_mb=system.mem_available_mb(), blender=bool(find_blender(self.cfg)), locked=can_lock(), engine=bool((llama_cpp(self.cfg) or {}).get("server")), models=models,
             best=next((m["name"] for m in sorted(models, key=lambda m: m["tight"]) if m["fits"] and m["tested"]), None), starts=sorted(templates()), objects=self.saved())

    def saved(self) -> list[dict]:
        out = []
        for f in sorted(self.root.glob("*/object.json"), reverse=True)[:60]:
            try:
                o = json.loads(f.read_text(encoding="utf-8"))
                out.append({"id": o["id"], "title": o["title"], "versions": len(o["versions"])})
            except (OSError, ValueError, KeyError):
                continue
        return out

    def tuned(self, model: dict) -> dict | None:
        """Measured start options. Euler uses the defaults."""
        return None

    # -- model and Blender ------------------------------------------------------------------
    def load(self, name: str) -> None:
        if self.model == name and self.server and self.server.proc and self.server.proc.poll() is None and (self.sees or not self.eyes) and self.size in (0, self.ctx):
            return
        self.unload()  # never two models at the same time
        from atelier.detect import llama_cpp
        from atelier.server import LlamaServer, guess_ahead, server_args
        model = next((m for m in self.models() if m["name"] == name), None)
        if model is None:
            raise Refused(tr(f"Modell {name} gibt es nicht.", f"There is no model called {name}."))
        if model.get("blocked"):
            raise Refused(model["blocked"])
        fit = next((m for m in self.usable() if m["name"] == name), None)
        if fit and not fit["fits"]:
            raise Refused(tr(f"{name} braucht etwa {fit['need_mb'] / 1024:.0f} GB freien Speicher, frei sind {self.free_mb() / 1024:.0f} GB. "
                             "Schließe andere Programme oder nimm ein kleineres Modell.",
                             f"{name} needs about {fit['need_mb'] / 1024:.0f} GB of free memory, {self.free_mb() / 1024:.0f} GB are free. "
                             "Close other programs or choose a smaller model."))
        binary = (llama_cpp(self.cfg) or {}).get("server")
        if not binary:
            raise Refused(tr("llama.cpp fehlt: bench llama install", "The AI engine is not installed yet. Install it under My PC."))
        times = self.root / "loads.json"  # seconds each model took last time, for the display
        try:
            took = dict(json.loads(times.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            took = {}
        emit("status", phase="load", model=name, **({"last": round(took[name])} if isinstance(took.get(name), int | float) else {}))
        server = self.started(name, lambda careful=False: LlamaServer(binary, server_args(model, self.cfg, self.tuned(model), self.ctx, self.eyes, careful) + guess_ahead(binary), self.root / "server.log",
                                                        env=(self.tuned(model) or {}).get("env")))
        self.size = self.ctx
        self.server, self.model, self.sees = server, name, bool(self.eyes and model.get("mmproj"))
        if getattr(server, "load_seconds", None):
            times.write_text(json.dumps({**took, name: round(server.load_seconds, 1)}), encoding="utf-8")
        if not self.sees:  # the measured value counts for the model alone
            memstore.record(model, self.ctx, server.memory_report())
        self.client = ChatClient(server.base_url, server.api_key, timeout_s=600)

    def started(self, name: str, new: Callable[..., Any]) -> Any:
        """A running server. When the load gets stuck: make room and try once more (loading.py).
        When the graphics card is full: once more with less of the model on it."""
        from atelier import loading
        from atelier.models import dedicated_vram_mb
        from atelier.server import CardFull, ServerError
        full = False
        for again in (False, True):
            if again:
                emit("status", phase="load", model=name, again=True)
                if not full:
                    loading.make_room(self.stop.is_set)
                if self.stop.is_set():
                    raise Stopped
            self.loading = server = new(True) if full else new()  # Volta stops it when the user does not want to wait
            watch, t0, ready = loading.Watch(server, may_stop=not again), time.monotonic(), False
            try:
                with watch, tide():
                    server.start()
                ready = True
            except ServerError as exc:
                full = isinstance(exc, CardFull) and dedicated_vram_mb() > 0
                if again or not (watch.stuck or full) or self.stop.is_set():
                    raise
            finally:
                self.loading = None
                watch.record(self.root / "loads.jsonl", name, time.monotonic() - t0, ready)
            if ready and server.proc.poll() is None:
                return server
        raise ServerError("llama-server ended right after its start")

    def unload(self) -> None:
        if self.client:
            self.client.close()
        if self.server:
            self.server.stop()
        self.server = self.client = self.model = None
        self.sees, self.size = False, 0

    def close(self) -> None:
        self.unload()
        if self.blender:
            self.blender.stop()

    def ask(self, msgs: list[dict], schema: dict, temperature: float, seed: int) -> dict:
        """One JSON answer. Part names go to the app while the model still writes them."""
        shown = 0

        def on_text(text: str) -> None:
            nonlocal shown
            if self.stop.is_set():
                raise Stopped
            names = re.findall(r'"name":\s*"((?:[^"\\]|\\.)*)"', text)
            for n in names[shown:]:
                emit("part", name=n)
            shown = len(names)
        if self.stop.is_set():
            raise Stopped
        emit("status", phase="think")
        comp = self.client.chat(msgs, max_tokens=4096, temperature=temperature, seed=seed, reasoning="off", on_text=on_text,
                                deadline=time.perf_counter() + 600,
                                response_format={"type": "json_schema", "json_schema": {"name": "parts", "strict": True, "schema": schema}})
        return {"json": json.loads(comp.content), "text": comp.content}

    def build(self, parts: list[dict] | dict, glb: Path) -> tuple[list[str], list[dict]]:
        """parts: a parts list, or the fields of an animal."""
        if self.stop.is_set():
            raise Stopped
        if not (self.blender and self.blender.alive()):
            self.blender = Blender(self.binary()).start()
        emit("status", phase="build")
        animal = isinstance(parts, dict)
        self.problems = problems = [] if animal else P.build(self.blender, parts, self.level)
        glb.parent.mkdir(parents=True, exist_ok=True)
        # The sandbox home is where Blender may write; the file moves to its place only when it is complete.
        tmp, mesh = self.blender.tmp / "out.glb", self.blender.tmp / "mesh.json"
        tmp.unlink(missing_ok=True)
        data = {"glb": str(tmp), "mesh": str(mesh), "level": self.level}
        self.rig = None
        if animal:
            self.blender.call({"op": "reset"})
            thing = figure.make(parts)
            self.rig = {"joints": thing.joints, "motions": thing.motions}
            data |= {**self.rig, "parts": thing.parts}
        else:
            data["order"] = [p["name"] for p in parts]
        coded = base64.b64encode(json.dumps(data).encode()).decode()
        code = figure.CODE.replace("__DATA__", coded) if animal else FINISH.format(data=coded)
        r = self.blender.call({"op": "exec", "code": code}, timeout=120)
        if "error" in r or not tmp.is_file():
            raise BlenderError(r.get("error") or "GLB")
        meshes = json.loads(mesh.read_text(encoding="utf-8"))
        if not animal:
            colors = {p["name"]: p["color"] for p in parts}
            meshes = [{**m, "color": colors[m["name"]]} for m in meshes]
        if not meshes:
            raise Refused(tr("Daraus wurde kein Objekt. Versuch es mit anderen Worten.", "That did not become an object. Try other words."))
        shutil.move(str(tmp), glb)
        return problems, meshes

    def binary(self) -> str:
        if found := find_blender(self.cfg):
            return found
        raise Refused(tr("Blender fehlt. Kostenlos auf blender.org.", "Euler builds with Blender, and Blender is not installed. It is free at blender.org."))

    # -- free building: the model writes the code (free.py) ----------------------------------
    def locked_blender(self, scene: Path | None = None, runs_code: bool = True) -> None:
        """A new Blender for code of the model, with this scene open. Never the one that ran before: code may have left something there."""
        lock = can_lock()
        if runs_code and not lock and not self.trust:
            raise Refused(tr("Freies Bauen führt Code des Modells aus, und auf diesem System lässt er sich nicht einsperren. Stimme zuerst zu.",
                             "Free building runs code that the model writes, and on this system it cannot be locked in. Agree to that first."))
        if self.blender:
            self.blender.stop()
        self.blender = Blender(self.binary(), locked=lock).start()
        self.blender.call({"op": "reset"})
        if scene:
            shutil.copyfile(scene, self.blender.tmp / "open.blend")
            r = self.blender.call({"op": "exec", "code": f"bpy.ops.wm.open_mainfile(filepath={str(self.blender.tmp / 'open.blend')!r}, use_scripts=False)"}, timeout=90)
            if "error" in r:
                raise BlenderError(r["error"])

    def bold(self, model: str) -> bool:
        """Free building without being asked for it: only with models that do well at it, and only where the code is locked in."""
        return model.lower().startswith(FREE) and can_lock()

    def create(self, text: str, model: str, folder: Path, change: bool = False) -> dict:
        """Let the model work, and return the version that holds the best draft."""
        n = len(self.object["versions"]) + 1 if change else 1
        job = free.Free(self, folder / f"drafts{n}", emit, Stopped)
        self.enough.clear()
        shutil.rmtree(job.folder, ignore_errors=True)  # of an order that was stopped
        done = False
        try:
            if change:
                job.start = folder / f"v{len(self.object['versions'])}.blend"
            self.locked_blender(job.start)
            check = "look" if self.sees else "the measurement that run_bpy returns"
            if change:
                order = free.CHANGE.format(title=self.object["title"], wish=text, scene=free.listing(free.measure(self.blender)), check=check)
                job.work(order, free.CHANGE_STEPS, free.CHANGE_LIMIT)
            else:
                job.work(free.MAKE.format(wish=text, check=check), free.STEPS, free.LIMIT)
                if not job.drafts and (m := free.measure(self.blender)) and m["parts"]:  # no run ended without an error: what stands there is better than nothing
                    job.draft([*free.faults(m), "unfinished"])
            if not job.drafts:
                raise Refused(tr("Daraus wurde kein Objekt. Versuch es mit anderen Worten.", "That did not become an object. Try other words."))
            # After a change the newest draft counts: the model repairs one thing there, it does not try something else.
            best = job.drafts[-1]["n"] if change else job.best(text)
            done = True
        finally:
            if self.blender:  # model code never stays around for the next order
                self.blender.stop()
            if not done:
                shutil.rmtree(job.folder if change else folder, ignore_errors=True)
        return {"wish": text, "free": True, "draft": best, "drafts": [{"n": d["n"], "faults": len(d["faults"])} for d in job.drafts], "level": self.level, "start": "free", "model": model}

    def put(self, folder: Path, n: int, version: dict) -> list[dict]:
        """Copy the files of the chosen draft to version n."""
        for kind in ("glb", "blend", "json"):
            shutil.copyfile(folder / f"drafts{n}" / f"d{version['draft']}.{kind}", folder / f"v{n}.{kind}")
        return self.meshes(folder, n)

    @staticmethod
    def meshes(folder: Path, n: int) -> list[dict]:
        return json.loads((folder / f"v{n}.json").read_text(encoding="utf-8"))

    def add_free(self, version: dict) -> None:
        meshes = self.put(self.folder, len(self.object["versions"]) + 1, version)
        self.object["versions"].append({**version, "at": datetime.now().isoformat(timespec="seconds")})
        self.write()
        self.show_free(meshes)

    def show_free(self, meshes: list[dict]) -> None:
        last = self.object["versions"][-1]
        self.rig, self.problems = None, ["loose"] * next((d["faults"] for d in last["drafts"] if d["n"] == last["draft"]), 0)
        self.show(meshes)

    def take(self, draft: int) -> None:
        """The user likes another draft better. It takes the place of the newest version."""
        last = self.object["versions"][-1] if self.object else {}
        if draft not in [d["n"] for d in last.get("drafts", [])] or last["draft"] == draft:
            return
        n = len(self.object["versions"])
        meshes = self.put(self.folder, n, {**last, "draft": draft})
        last["draft"] = draft
        self.write()
        self.show_free(meshes)

    def paint_free(self, part: str, color: str) -> None:
        n = len(self.object["versions"])
        if part not in {m["name"] for m in self.meshes(self.folder, n)}:
            return
        emit("status", phase="build")
        job = free.Free(self, self.folder / f"drafts{n + 1}", lambda *a, **k: None, Stopped)
        try:
            self.locked_blender(self.folder / f"v{n}.blend", runs_code=False)
            r = self.blender.call({"op": "exec", "code": free.coded(free.PAINT, {"part": part, "color": color})})
            if "error" in r:
                raise BlenderError(r["error"])
            bad = free.faults(free.measure(self.blender))
            job.finish(1)
        finally:
            if self.blender:
                self.blender.stop()
        self.add_free({"wish": tr(f"Farbe von {part}", f"Color of {part.replace('_', ' ')}"), "free": True, "draft": 1, "drafts": [{"n": 1, "faults": len(bad)}], "level": self.level, "start": "free", "model": None})

    @property
    def is_free(self) -> bool:
        return bool(self.object and self.object["versions"][-1].get("free"))

    def ready(self, model: str) -> None:
        """Load the model with room for code, and with its eyes if it has some."""
        self.ctx, self.eyes = max(self.ctx, free.CTX), bool((next((m for m in self.models() if m["name"] == model), None) or {}).get("mmproj"))
        self.load(model)

    # -- commands ---------------------------------------------------------------------------
    def make(self, text: str, model: str, start: str = "auto") -> None:
        animal = None
        if start == "auto" and self.bold(model):
            self.ready(model)
            animal = self.ask([{"role": "user", "content": figure.kind_prompt(text)}], figure.KIND, 0, 42)["json"]["answer"] == "yes"  # by rules it can walk
            start = "auto" if animal else "free"
        if start == "free":
            if not can_lock() and not self.trust:
                self.locked_blender()  # says what is missing, before a model loads
            self.binary()
            self.ready(model)
            emit("start", template=None, chosen=True, free=True)
            obj = {"id": f"{datetime.now():%Y%m%d-%H%M%S}-{slug(title_of(text))}", "title": title_of(text), "versions": []}
            version = self.create(text, model, self.root / obj["id"])
            self.object = obj
            return self.add_free(version)
        if self.model != model:
            self.ctx, self.eyes = CTX, False
        self.load(model)
        base = find(text) if start == "auto" else start if start in templates() else None
        if animal is None:
            animal = start == "auto" and self.ask([{"role": "user", "content": figure.kind_prompt(text)}], figure.KIND, 0, 42)["json"]["answer"] == "yes"
        base = None if animal else base
        emit("start", template="animal rules" if animal else base, chosen=start != "auto")
        now = datetime.now()
        obj = {"id": f"{now:%Y%m%d-%H%M%S}-{slug(title_of(text))}", "title": title_of(text), "versions": []}
        glb = self.root / obj["id"] / "v1.glb"
        if animal:
            answer = self.ask([{"role": "user", "content": figure.make_prompt(text)}], figure.SCHEMA, 0.3, 42)
            fields = figure.tidy(answer["json"])
            _, meshes = self.build(fields, glb)
            self.object = obj
            return self.keep(text, fields, meshes, model, "animal")
        parts, meshes = self.invent(text, base, glb)
        self.object = obj
        self.keep(text, parts, meshes, model, base)

    def invent(self, text: str, base: str | None, glb: Path) -> tuple[list[dict], list[dict]]:
        """A new object from the sentence, starting from a template if there is one."""
        if base:
            template = templates()[base]["parts"]
            msgs = [{"role": "user", "content": adapt_text(text, base)}]
            make: Callable[[dict], list[dict]] = lambda a: edit.apply_edit(template, a)
            schema = edit.edit_schema(template)
        else:
            msgs = [{"role": "user", "content": P.order_text(text)}]
            make, schema = (lambda a: a["parts"]), P.SCHEMA
        seed = int(time.time()) % 1_000_000  # the same sentence twice may give two different objects
        parts, problems, meshes = [], [], []
        for turn in (1, 2):  # problems while building go back to the model once
            try:
                answer = self.ask(msgs, schema, 0.6, seed + turn)
            except json.JSONDecodeError:
                if parts or turn == 2:
                    break
                continue
            parts = make(answer["json"])
            problems, meshes = self.build(parts, glb)
            if not problems or turn == 2:
                break
            emit("status", phase="repair")
            msgs += [{"role": "assistant", "content": answer["text"]}, {"role": "user", "content":
                     "There were problems while building:\n- " + "\n- ".join(problems) + "\nGive the whole corrected list."}]
        if not meshes:
            raise Refused(tr("Die Antwort des Modells war nicht vollständig. Versuch es noch einmal.", "The model did not finish its answer. Please try again."))
        return parts, meshes

    def again(self, complaint: str, model: str) -> None:
        """The object as a whole was wrong: a new try from the first sentence, as a new version, so undo brings the old one back."""
        first = self.object["versions"][0]
        text = first["wish"]
        used = [v["start"] for v in self.object["versions"] if v.get("start")]
        base = find(text)
        rank = next((m["rank"] for m in self.usable() if m["name"] == model), len(RANKED))
        if base in used and rank < SMALL:  # the start was tried already; only large models do better without one
            base = None
        emit("start", template=base, chosen=False)
        order = text if base else f"{text}\n\nA first try was not good. The user said about it: {complaint}"
        parts, meshes = self.invent(order, base, self.folder / f"v{len(self.object['versions']) + 1}.glb")
        self.keep(complaint, parts, meshes, model, base)

    def change(self, text: str, model: str, part: str = "") -> None:
        if not self.object:
            raise Refused(tr("Noch kein Objekt da.", "There is no object to change yet."))
        if self.is_free:
            self.ready(model)
            wish = f"{text}\nThe user points at the part {part}." if part else text
            return self.add_free({**self.create(wish, model, self.folder, True), "wish": text})
        self.load(model)
        before = self.content(self.object["versions"][-1])
        if isinstance(before, dict):
            answer = self.ask([{"role": "user", "content": figure.change_prompt(before, text)}], figure.CHANGE_SCHEMA, 0.2, 42)
            after = {**before, **figure.tidy(answer["json"])}
            if after == before:
                raise Refused(tr("Das Modell hat nichts geändert. Sag es genauer.", "The model changed nothing. Try the sliders on the right, or other words."))
            return self.next(text, after, model)
        prompt = change_text(before, text)
        if part in {p["name"] for p in before}:
            prompt += f"\nThe user points at the part {part}."
        try:
            answer = self.ask([{"role": "user", "content": prompt}], edit.change_schema(before), 0.3, 42 + len(self.object["versions"]))
        except json.JSONDecodeError:
            raise Refused(tr("Die Antwort des Modells war nicht vollständig.", "The model did not finish its answer. Please try again.")) from None
        if answer["json"].get("rebuild"):
            return self.again(text, model)
        after = edit.revise(before, answer["json"])
        if after == before:
            raise Refused(tr("Das Modell hat nichts geändert. Sag es genauer.", "The model changed nothing. Try naming the part, for example “the roof”."))
        self.next(text, after, model)

    def detail(self, part: str, model: str) -> None:
        """One part gets smaller parts of its own. Works the same for every object and as deep as the user likes."""
        if self.is_free:
            return self.change(f"Add finer detail to {part}", model, part)
        before = self.content(self.object["versions"][-1]) if self.object else None
        if not isinstance(before, list) or part not in {p["name"] for p in before}:
            raise Refused(tr("Wähle zuerst ein Teil aus.", "Pick a part first."))
        self.load(model)
        try:
            answer = self.ask([{"role": "user", "content": edit.detail_prompt(before, self.object["title"], part)}], edit.detail_schema(part), 0.4,
                              42 + len(self.object["versions"]))
        except json.JSONDecodeError:
            raise Refused(tr("Die Antwort des Modells war nicht vollständig.", "The model did not finish its answer. Please try again.")) from None
        after = edit.detail(before, part, answer["json"]["add"])
        if len(after) == len(before):
            raise Refused(tr("Dem Modell fiel dazu nichts ein.", "The model found nothing to add here. Try another part."))
        self.next(tr(f"Mehr Details: {part}", f"More detail: {part.replace('_', ' ')}"), after, model)

    @staticmethod
    def content(version: dict) -> list[dict] | dict:
        return version.get("fields") or version["parts"]

    def set_field(self, field: str, value: Any) -> None:
        """One slider of an animal. No model needed."""
        if not self.object or self.is_free or not isinstance(before := self.content(self.object["versions"][-1]), dict):
            return
        after = {**before, **figure.tidy({field: value})}
        if after != before:
            self.next(field.replace("_", " ").capitalize(), after, None)

    def next(self, wish: str, parts: list[dict] | dict, model: str | None) -> None:
        _, meshes = self.build(parts, self.folder / f"v{len(self.object['versions']) + 1}.glb")
        self.keep(wish, parts, meshes, model, None)

    def paint(self, part: str, color: str) -> None:
        """A new colour without asking a model."""
        if self.is_free and re.fullmatch(r"#[0-9a-f]{6}", color):
            return self.paint_free(part, color)
        if not self.object or not re.fullmatch(r"#[0-9a-f]{6}", color) or "parts" not in self.object["versions"][-1]:
            return
        parts = [{**p, "color": color} if p["name"] == part else p for p in self.object["versions"][-1]["parts"]]
        self.next(tr(f"Farbe von {part}", f"Color of {part.replace('_', ' ')}"), parts, None)

    def set_level(self, level: int) -> None:
        """The same object, rounder or simpler: replaces the newest version, no model needed."""
        self.level = level
        if self.object and not self.is_free:  # a free object has the detail its model gave it
            last = self.object["versions"][-1]
            _, meshes = self.build(self.content(last), self.folder / f"v{len(self.object['versions'])}.glb")
            last["level"] = level
            self.write()
            self.show(meshes)

    @property
    def folder(self) -> Path:
        return self.root / self.object["id"]

    def keep(self, wish: str, parts: list[dict] | dict, meshes: list[dict], model: str | None, start: str | None) -> None:
        self.object["versions"].append({"wish": wish, "fields" if isinstance(parts, dict) else "parts": parts, "level": self.level, "start": start, "model": model, "at": datetime.now().isoformat(timespec="seconds")})
        self.write()
        self.show(meshes)

    def write(self) -> None:
        tmp = self.folder / "object.json.tmp"
        tmp.write_text(json.dumps(self.object, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.folder / "object.json")

    def show(self, meshes: list[dict]) -> None:
        last = self.object["versions"][-1]
        emit("object", id=self.object["id"], title=self.object["title"], version=len(self.object["versions"]), start=last["start"], free=bool(last.get("free")), draft=last.get("draft"), drafts=last.get("drafts"),
             controls=figure.controls(last["fields"]) if "fields" in last else None, rig=self.rig, level=self.level, attached=not self.problems, closed=all(m.get("closed") for m in meshes), parts=meshes, triangles=sum(len(m["tri"]) // 3 for m in meshes), wishes=[v["wish"] for v in self.object["versions"]])

    def undo(self) -> None:
        if not self.object or len(self.object["versions"]) < 2:
            raise Refused(tr("Nichts zum Zurücknehmen.", "There is nothing to undo."))
        n = len(self.object["versions"]) - 1
        self.level = self.object["versions"][n - 1].get("level", self.level)
        if self.object["versions"][n - 1].get("free"):
            self.object["versions"].pop()
            self.write()
            return self.show_free(self.meshes(self.folder, n))
        _, meshes = self.build(self.content(self.object["versions"][n - 1]), self.folder / f"v{n}.glb")
        self.object["versions"].pop()
        self.write()
        self.show(meshes)

    def open(self, id: str) -> None:
        file = self.root / id / "object.json"
        if file.resolve().parent.parent != self.root.resolve() or not file.is_file():
            raise Refused(tr("Dieses Objekt gibt es nicht mehr.", "This object is no longer there."))
        obj = json.loads(file.read_text(encoding="utf-8"))
        self.level = obj["versions"][-1].get("level", self.level)
        if obj["versions"][-1].get("free"):
            meshes = self.meshes(file.parent, len(obj["versions"]))
            self.object = obj
            return self.show_free(meshes)
        _, meshes = self.build(self.content(obj["versions"][-1]), file.parent / f"v{len(obj['versions'])}.glb")
        self.object = obj
        self.show(meshes)

    def save(self) -> None:
        """Copy the newest GLB to the user's downloads, never over an existing file."""
        if not self.object:
            raise Refused(tr("Noch kein Objekt da.", "There is no object to save yet."))
        target = Path(platformdirs.user_downloads_dir())
        target.mkdir(parents=True, exist_ok=True)
        name, n = slug(self.object["title"]), 1
        while (file := target / (f"{name}.glb" if n == 1 else f"{name}-{n}.glb")).exists():
            n += 1
        shutil.copy2(self.folder / f"v{len(self.object['versions'])}.glb", file)
        emit("saved", file=file.name, folder=target.name)

    def run(self, cmd: dict) -> None:
        op, text = cmd.get("op"), str(cmd.get("text") or "").strip()[:MAX_TEXT]
        self.trust = self.trust or cmd.get("trust") is True
        if op in ("make", "change") and not text:
            return
        if op in ("make", "level") and cmd.get("level") in P.SEGMENTS:
            self.level = cmd["level"]
        if op == "hello":
            self.look_again()
            self.hello()
        elif op == "make":
            self.make(text, str(cmd.get("model")), str(cmd.get("start") or "auto"))
        elif op == "change":
            self.change(text, str(cmd.get("model")), str(cmd.get("part") or ""))
        elif op == "take":
            self.take(cmd.get("draft"))
        elif op == "paint":
            self.paint(str(cmd.get("part")), str(cmd.get("color")))
        elif op == "detail":
            self.detail(str(cmd.get("part")), str(cmd.get("model")))
        elif op == "set":
            self.set_field(str(cmd.get("field")), cmd.get("value"))
        elif op == "level":
            self.set_level(self.level)
        elif op in ("undo", "save"):
            getattr(self, op)()
        elif op == "unload":
            with tide():
                self.unload()
        elif op == "open":
            self.open(str(cmd.get("id") or "-"))


def serve(cfg: dict) -> int:
    studio, todo = Studio(cfg), queue.Queue()
    studio.root.mkdir(parents=True, exist_ok=True)

    def read() -> None:
        for line in sys.stdin:
            try:
                cmd = json.loads(line)
            except ValueError:
                continue
            if cmd.get("op") == "stop":
                studio.stop.set()  # takes effect at once, not after the running order
            elif cmd.get("op") == "enough":
                studio.enough.set()
            else:
                todo.put(cmd)
        studio.stop.set()
        todo.put(None)  # the app is gone
    threading.Thread(target=read, daemon=True).start()
    from atelier.keeper import Keeper
    keeper = Keeper(studio, todo, emit, cfg).start()
    try:
        while (cmd := todo.get()) is not None:
            if keeper.skip(cmd):
                continue
            studio.stop.clear()
            try:
                with keeper.order(cmd.get("op")):
                    studio.run(cmd)
            except Stopped:
                emit("stopped")
            except Refused as exc:
                emit("error", message=str(exc))
            except ChatTimeout:
                emit("error", message=tr("Das hat zu lange gedauert.", "That took too long. Try a shorter order or a faster model."))
            except Exception as exc:  # noqa: BLE001 - one failed order must not end the studio
                emit("error", message=f"{type(exc).__name__}: {str(exc)[:200]}")
            emit("done", op=cmd.get("op"), **({"why": cmd["why"]} if cmd.get("why") else {}))
    finally:
        keeper.stop()
        studio.close()
    return 0
