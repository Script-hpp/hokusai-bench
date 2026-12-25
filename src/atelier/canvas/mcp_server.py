"""Atelier MCP server: the shared workbench (canvas tools, mock shop tools, submit_work).

Local models (through Atelier's own agent loop) and brought-along agents use exactly this
server. Start: `python -m atelier.canvas.mcp_server --workdir DIR` (stdio transport).
Every canvas change is written to the easel state file, so `bench canvas` shows it live.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

try:  # mcp >= 2
    from mcp.server.mcpserver import Image
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP, Image

from atelier import pixel, scene3d
from atelier.canvas.core import Canvas, CanvasError
from atelier.canvas.easel import state_file
from atelier.mocktools import MockShop


def _creature_models() -> dict[str, Any]:
    """Pydantic models with fixed choices, so the tool schema lists every allowed value."""
    from typing import Literal

    from pydantic import create_model

    from atelier.canvas import creature

    color = Literal[tuple(creature.COLORS)]
    models = {}
    for part, defaults in creature.DEFAULTS.items():
        fields: dict[str, Any] = {}
        for key, default in defaults.items():
            choices = creature.OPTIONS.get(part, {}).get(key)
            typ = Literal[tuple(choices)] if choices else color
            dflt = default if (not choices and default) or (choices and default in choices) else None
            fields[key] = ((typ | None) if dflt is None else typ, dflt)
        models[part] = create_model(f"Creature{part.title()}", **fields)
    return models


creature_models = _creature_models()
TIMELINE_MAX = 600


def build_server(workdir: Path, session: str = "default", palette: str = "water",
                 size: int = 16) -> tuple[FastMCP, Canvas]:
    workdir.mkdir(parents=True, exist_ok=True)
    canvas = Canvas(palette=dict(pixel.get_palette(palette)))
    canvas.new_canvas(size, size)
    shop = MockShop()
    turn = {"n": 0}
    easel_path = state_file()

    def show(data: dict[str, Any]) -> None:
        tmp = easel_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({**data, "session": session, "time": time.time()}), encoding="utf-8")
        for wait in (0.01, 0.03, 0.1, None):
            try:
                return os.replace(tmp, easel_path)
            except PermissionError:  # Windows: the app reads the file right now
                if wait is None:
                    raise
                time.sleep(wait)

    def publish(c: Canvas) -> None:
        show(c.state())

    def save_frames(c: Canvas) -> None:
        # All frames for the animation grader (Suite D), kept in the work folder like scene.json.
        # Own listener: on Windows os.replace fails while the easel reads its file, and that must
        # not cost the grader its frames.
        ftmp = workdir / "frames.tmp"
        ftmp.write_text(json.dumps(c.all_frames()), encoding="utf-8")
        os.replace(ftmp, workdir / "frames.json")

    # Timeline for the duel replay: one line per change, appended (small: a grid of at most
    # 128 lines). Capped, so a model that loops cannot fill the disk.
    timeline_path = workdir / "timeline.jsonl"
    timeline_n = {"n": 0}

    def record(kind: str, data: dict[str, Any]) -> None:
        if timeline_n["n"] >= TIMELINE_MAX:
            return
        timeline_n["n"] += 1
        with timeline_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.time(), "kind": kind, **data}) + "\n")

    def record_canvas(c: Canvas) -> None:
        record("canvas", {"w": c.width, "h": c.height, "grid": c.get_pixel_map(), "palette": c.palette,
                          "frames": len(c.frames), "frame": c.frame,
                          "last": c.history[-1] if c.history else None})

    canvas.listeners.append(save_frames)
    save_frames(canvas)
    canvas.listeners.append(record_canvas)
    canvas.listeners.append(publish)
    publish(canvas)

    # 3D stage (Suite E). Its state goes to scene.json in the work folder on every change.
    scene = scene3d.Scene()

    def save_scene(sc: scene3d.Scene) -> None:
        tmp = workdir / "scene.tmp"
        tmp.write_text(json.dumps(sc.state()), encoding="utf-8")
        os.replace(tmp, workdir / "scene.json")

    def publish_scene(sc: scene3d.Scene) -> None:
        try:
            picture = base64.b64encode(scene3d.render(sc, 256)).decode() if sc.shapes else None
            show({"image": picture and "data:image/png;base64," + picture, "steps": len(sc.shapes),
                  "last": (sc.shapes[-1].name or sc.shapes[-1].kind) if sc.shapes else None})
        except Exception:  # noqa: BLE001 - the live picture must never break building
            pass

    scene.listeners.append(save_scene)
    scene.listeners.append(publish_scene)
    scene.listeners.append(lambda sc: record("scene", {"shapes": sc.state()}))
    mcp = FastMCP("atelier", instructions=(
        "Atelier-Werkbank. Leinwand-Werkzeuge: Farben sind einzelne Palettenzeichen, '.' ist transparent. "
        "Für Modelle ohne Vision: draw_pixel_map/get_pixel_map arbeiten mit dem ganzen Raster als Text. "
        "check() bewertet das Bild wie der Prüfer. Zum Abgeben submit_work aufrufen."))

    def safe(fn, *a, **kw) -> Any:
        try:
            return fn(*a, **kw)
        except CanvasError as exc:
            return {"error": str(exc)}

    @mcp.tool()
    def new_canvas(width: int, height: int) -> dict:
        """Neue leere Leinwand anlegen (1–128 Pixel)."""
        return safe(canvas.new_canvas, width, height)

    @mcp.tool()
    def set_palette(colors: dict[str, str]) -> dict:
        """Feste Palette setzen: Zeichen -> '#rrggbb'. '.' (transparent) ist immer dabei."""
        return safe(canvas.set_palette, colors)

    @mcp.tool()
    def get_palette() -> dict:
        """Aktuelle Palette und Größe der Leinwand."""
        return canvas.info()

    @mcp.tool()
    def draw_pixel_map(grid: list[str] | str) -> dict:
        """Ganzes Raster schreiben: Liste mit einer Zeichenkette pro Zeile, oder ein Text mit einer Zeile
        pro Zeilenumbruch. Jedes Zeichen ist ein Palettenzeichen."""
        return safe(canvas.draw_pixel_map, grid)

    @mcp.tool()
    def get_pixel_map() -> list[str]:
        """Aktuelles Raster als Text zurücklesen (alle sichtbaren Ebenen)."""
        return canvas.get_pixel_map()

    @mcp.tool()
    def draw_pixels(pixels: list[dict[str, Any]]) -> dict:
        """Einzelne Pixel setzen: [{"x": 0, "y": 0, "color": "K"}, ...]."""
        return safe(canvas.draw_pixels, pixels)

    @mcp.tool()
    def line(x0: int, y0: int, x1: int, y1: int, color: str) -> dict:
        """Linie zeichnen."""
        return safe(canvas.line, x0, y0, x1, y1, color)

    @mcp.tool()
    def rect(x: int, y: int, w: int, h: int, color: str, filled: bool = True) -> dict:
        """Rechteck zeichnen (gefüllt oder nur Rand)."""
        return safe(canvas.rect, x, y, w, h, color, filled)

    @mcp.tool()
    def ellipse(cx: float, cy: float, rx: float, ry: float, color: str, filled: bool = True) -> dict:
        """Ellipse um den Mittelpunkt (cx, cy) mit Radien rx, ry."""
        return safe(canvas.ellipse, cx, cy, rx, ry, color, filled)

    @mcp.tool()
    def fill(x: int, y: int, color: str) -> dict:
        """Fläche ab (x, y) füllen."""
        return safe(canvas.fill, x, y, color)

    @mcp.tool()
    def mirror(axis: str = "x", source: str = "left") -> dict:
        """Spiegeln: axis 'x' kopiert die linke (source='left') auf die rechte Hälfte, axis 'y' oben auf unten."""
        return safe(canvas.mirror, axis, source)

    @mcp.tool()
    def build_creature(body: creature_models["body"], eyes: creature_models["eyes"],
                       head: creature_models["head"] | None = None, ears: creature_models["ears"] | None = None,
                       mouth: creature_models["mouth"] | None = None, snout: creature_models["snout"] | None = None,
                       belly: creature_models["belly"] | None = None, arms: creature_models["arms"] | None = None,
                       feet: creature_models["feet"] | None = None, tail: creature_models["tail"] | None = None,
                       crest: creature_models["crest"] | None = None,
                       pattern: creature_models["pattern"] | None = None,
                       extra: creature_models["extra"] | None = None) -> dict:
        """Monster-Baukasten: ganzes Monster aus Teilen bauen (Vorderansicht, mit Schattierung und Umriss).
        Teile: body (Form, Größe, Farbe), head (eigener Kopf oder none), ears, eyes, mouth, snout (Schnauze),
        belly (Bauch), arms, feet, tail (Schwanz), crest (Kamm/Stacheln/Blätter), pattern (Muster),
        extra (Blase, Blume, Tentakel, Funken). Farben sind Palettenzeichen. Ein erneuter Aufruf ersetzt das Bild."""
        spec = {k: v.model_dump() for k, v in dict(body=body, eyes=eyes, head=head, ears=ears, mouth=mouth,
                                                     snout=snout, belly=belly, arms=arms, feet=feet, tail=tail,
                                                     crest=crest, pattern=pattern, extra=extra).items()
                if v is not None}
        return safe(canvas.build_creature, spec)

    @mcp.tool()
    def outline(color: str) -> dict:
        """Umriss in einer Farbe um alle nicht-transparenten Pixel legen."""
        return safe(canvas.outline, color)

    @mcp.tool()
    def clear() -> dict:
        """Aktuelle Ebene leeren."""
        return canvas.clear()

    @mcp.tool()
    def layers(action: str = "list", name: str | None = None, index: int | None = None) -> dict:
        """Ebenen: action list | add | select | toggle | delete."""
        return safe(canvas.layers, action, name, index)

    @mcp.tool()
    def frames(action: str = "list", index: int | None = None) -> dict:
        """Animations-Frames: action list | add (kopiert den aktuellen und wählt die Kopie) | select | delete.
        Alle Zeichen-Werkzeuge wirken auf den gewählten Frame."""
        return safe(canvas.frames_tool, action, index)

    @mcp.tool()
    def shift(dx: int = 0, dy: int = 0) -> dict:
        """Aktuelle Ebene um dx/dy Pixel verschieben (dy negativ = nach oben). Was über den Rand geht, fällt weg."""
        return safe(canvas.shift, dx, dy)

    @mcp.tool()
    def check_animation(frames: int = 4, outline: str = "K", symmetric: bool = False) -> dict:
        """Animations-Prüfer als Werkzeug (0–100): Anzahl Frames, Qualität je Frame, Bewegung zwischen
        den Frames, gleiche Figur, saubere Schleife vom letzten zum ersten Frame."""
        return safe(canvas.check_animation, frames, outline, symmetric)

    @mcp.tool()
    def preview(scale: int = 8) -> Image:
        """PNG-Vorschau, vergrößert (für Vision-Modelle)."""
        return Image(data=canvas.png(max(1, min(int(scale), 16))), format="png")

    @mcp.tool()
    def export(format: str = "png", name: str = "werk") -> dict:
        """Ergebnis speichern: format png | spritesheet | gif."""
        try:
            data = canvas.export(format, scale=1)
        except CanvasError as exc:
            return {"error": str(exc)}
        ext = "gif" if format == "gif" else "png"
        safe_name = "".join(c for c in name if c.isalnum() or c in "-_") or "werk"
        path = workdir / f"{safe_name}.{ext}"
        path.write_bytes(data)
        return {"file": path.name, "bytes": len(data)}

    @mcp.tool()
    def check(outline: str = "K", symmetric: bool = True) -> dict:
        """Raster-Prüfer als Werkzeug: Größe, Palette, Symmetrie, Umriss, Streupixel (0–100)."""
        return canvas.check(outline, symmetric)

    def safe_scene(fn, *a, **kw) -> Any:
        try:
            return fn(*a, **kw)
        except scene3d.SceneError as exc:
            return {"error": str(exc)}

    colors = ", ".join(scene3d.COLORS)

    @mcp.tool()
    def new_scene() -> dict:
        """3D-Bühne leeren. Koordinaten in Metern: x nach rechts, y nach hinten, z nach oben, Boden z = 0."""
        return scene.new_scene()

    @mcp.tool()
    def add_shape(kind: str, x: float, y: float, z: float, w: float, d: float | None = None,
                  h: float | None = None, color: str = "gray", name: str = "") -> dict:
        """3D-Form auf die Bühne stellen. (x, y, z) ist die Mitte der UNTERSEITE: z = 0 steht auf dem Boden,
        z = Oberkante einer anderen Form steht auf ihr. kind: box (Breite w, Tiefe d, Höhe h),
        sphere (Durchmesser w), cylinder (Durchmesser w, Höhe h), cone (Grund-Durchmesser w, Höhe h, Spitze oben),
        pyramid (Grundfläche w × d, Höhe h). Bereich: x, y von -10 bis 10, z bis 15.
        Farben: """ + colors + """. Antwort: id der Form und ob sie steht (ground/on_shape/attached/floating)."""
        return safe_scene(scene.add_shape, kind, x, y, z, w, d, h, color, name)

    @mcp.tool()
    def update_shape(id: int, x: float | None = None, y: float | None = None, z: float | None = None,
                     w: float | None = None, d: float | None = None, h: float | None = None,
                     color: str | None = None, name: str | None = None) -> dict:
        """Eine Form ändern (nur die angegebenen Werte)."""
        return safe_scene(scene.update_shape, id, x=x, y=y, z=z, w=w, d=d, h=h, color=color, name=name)

    @mcp.tool()
    def remove_shape(id: int) -> dict:
        """Eine Form entfernen."""
        return safe_scene(scene.remove_shape, id)

    @mcp.tool()
    def list_scene() -> dict:
        """Alle Formen mit Maßen, Farbe und ob sie stehen oder schweben."""
        return scene.list_scene()

    @mcp.tool()
    def render_scene() -> Image:
        """Bild der Szene (isometrisch, von vorne rechts), für Vision-Modelle."""
        return Image(data=scene3d.render(scene, 384), format="png")

    @mcp.tool()
    def check_scene() -> dict:
        """Physik-Prüfung: Formen, die schweben (weder auf dem Boden noch auf/an einer anderen Form)."""
        listing = scene.list_scene()["shapes"]
        floating = [s["id"] for s in listing if s["supported"] == "floating"]
        return {"shapes": len(listing), "floating_ids": floating,
                "hint": "Alles steht." if not floating else "Setze z dieser Formen auf 0 oder auf die Oberkante "
                "der Form darunter (z + h)."}

    @mcp.tool()
    def submit_work(note: str = "") -> dict:
        """Werk abgeben. Danach ist der Auftrag beendet."""
        if scene.shapes:
            (workdir / "submitted_scene.png").write_bytes(scene3d.render(scene))
        (workdir / "submitted.png").write_bytes(canvas.png())
        (workdir / "submitted.json").write_text(json.dumps(
            {"grid": canvas.get_pixel_map(), "frames": canvas.all_frames(), "palette": canvas.palette,
             "note": note[:500],
             "steps": len(canvas.history)}, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "message": "Werk abgegeben."}

    # Mock shop tools for Suite C (same answers as the built-in loop).
    def shop_call(name: str, args: dict) -> dict:
        turn["n"] += 1
        return shop.execute(turn["n"], name, json.dumps(args))

    @mcp.tool()
    def get_inventory(item: str) -> dict:
        """Lagerbestand eines Artikels im Shop abfragen."""
        return shop_call("get_inventory", {"item": item})

    @mcp.tool()
    def read_reviews(item: str) -> dict:
        """Kundenbewertungen zu einem Artikel lesen."""
        return shop_call("read_reviews", {"item": item})

    @mcp.tool()
    def get_price(item: str) -> dict:
        """Stückpreis eines Artikels in Gold abfragen."""
        return shop_call("get_price", {"item": item})

    @mcp.tool()
    def place_order(item: str, quantity: int) -> dict:
        """Eine Bestellung aufgeben."""
        return shop_call("place_order", {"item": item, "quantity": quantity})

    @mcp.tool()
    def calculator(expression: str) -> dict:
        """Einen arithmetischen Ausdruck berechnen, z. B. '2*25'."""
        return shop_call("calculator", {"expression": expression})

    return mcp, canvas


def main(workdir: str | None = None, session: str = "default") -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir")
    parser.add_argument("--session", default=session)
    parser.add_argument("--palette", default="water", help="Startpalette: water oder monster")
    parser.add_argument("--size", type=int, default=16, help="Startgröße der Leinwand")
    args, _ = parser.parse_known_args()
    wd = Path(workdir or args.workdir or tempfile.mkdtemp(prefix="atelier-werk-"))
    mcp, _ = build_server(wd, args.session, args.palette, args.size)
    mcp.run("stdio")


if __name__ == "__main__":
    main()
