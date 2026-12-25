"""Watches the memory while Volta or Euler is open, in a thread of its own.

- A model that nobody uses leaves the memory after a while, sooner when other programs need the space.
- While a model works and the memory runs out, it says so and names the largest programs. It never closes them.

It never unloads by itself: it puts an order into the queue of the process, so a running order always ends first,
and an order that is already waiting keeps its model. Settings: [memory] in bench.toml.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable

EVERY = 2.0  # seconds between two looks
LONG = 10.0  # low memory counts only when it lasts
REST = 30.0  # after an order, the user may want to go on
AGAIN = 300.0  # seconds between two warnings


def decide(busy: bool, idle_s: float, low_s: float, idle_minutes: float) -> str | None:
    """idle_s: since the last order. low_s: for how long the memory has been low. Answer: idle, low, warn or nothing."""
    if busy:
        return "warn" if low_s >= LONG else None
    if low_s >= LONG and idle_s >= REST:
        return "low"
    return "idle" if idle_minutes > 0 and idle_s >= idle_minutes * 60 else None


class Keeper:
    """`owner` has .model and .loading (euler.studio.Studio). Wrap each order in `with keeper.order(op):`."""

    def __init__(self, owner: Any, todo: queue.Queue, emit: Callable[..., None], cfg: dict):
        self.owner, self.todo, self.emit = owner, todo, emit
        self.minutes = float(cfg["memory"]["idle_minutes"])
        self.low_mb = float(cfg["memory"]["low_mb"])
        self.busy, self.asked = False, False
        self.used = time.monotonic()
        self.low: float | None = None
        self.warned = -AGAIN
        self.shown = 0.0
        self._end = threading.Event()

    def start(self) -> "Keeper":
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def stop(self) -> None:
        self._end.set()

    def _run(self) -> None:
        while not self._end.wait(EVERY):
            try:
                self.look(time.monotonic())
            except Exception:  # noqa: BLE001 - one failed look must not end the watch
                continue

    def look(self, now: float) -> None:
        from atelier.detect import system
        free = system.mem_available_mb()
        if free is None or not (self.owner.model or self.owner.loading):
            self.low = None
            return
        if abs(free - self.shown) > 200:
            self.shown = free
            self.emit("memory", free_mb=round(free))
        self.low = (self.low if self.low is not None else now) if free < self.low_mb and not getattr(self.owner, "away", False) else None  # a model on another PC needs no memory here
        what = decide(self.busy, now - self.used, now - self.low if self.low is not None else 0, self.minutes)
        if what == "warn" and now - self.warned >= AGAIN:
            self.warned = now
            self.emit("memory", free_mb=round(free), low=True, apps=largest())
        elif what in ("idle", "low") and not self.asked:
            self.asked = True
            self.todo.put({"op": "unload", "why": what})

    def skip(self, cmd: dict) -> bool:
        """An unload by the keeper that came too late: the user has already ordered something."""
        if not cmd.get("why"):
            return False
        self.asked = False
        return not self.todo.empty()

    def order(self, op: str | None) -> "Keeper":
        self._op = op
        return self

    def __enter__(self) -> None:
        self.busy = self._op not in ("hello", "browse", "open", "unload")

    def __exit__(self, *exc: Any) -> None:
        if self.busy:
            self.used = time.monotonic()
        self.busy = False


def largest(n: int = 3) -> list[dict[str, Any]]:
    from atelier.apps import list_apps
    try:
        return [{"name": a["name"], "mb": round(a["rss_mb"])} for a in list_apps()[:n]]
    except Exception:  # noqa: BLE001 - only a hint
        return []
