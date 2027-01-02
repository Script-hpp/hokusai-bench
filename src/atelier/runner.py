"""`bench run`: send every task to every artist, grade, and store each attempt immediately."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.console import Console

from atelier import capabilities as capmod
from atelier import offline as offline_mod
from atelier import memstore, models, speed, tuning
from atelier.agent_loop import run_loop
from atelier.client import ChatClient, ChatError
from atelier.detect import state_snapshot, system
from atelier.graders import Outcome, get_grader
from atelier.mocktools import MockShop
from atelier.server import ServerError, start_with_ctx_fallback
from atelier.tasks import Task
from atelier.tasks.builders import build_messages
from atelier.tasks.variants import variant


@dataclass
class Artist:
    """A model under test: a local GGUF file (started by us) or a model on a running server."""
    name: str
    kind: str                      # gguf | server
    provider: str
    quant: str | None = None
    gguf: dict[str, Any] | None = None
    base_url: str | None = None
    model_id: str | None = None

    @property
    def cache_key(self) -> str:
        if self.gguf:
            key = f"gguf|{self.gguf['path']}|{self.gguf['file_size']}"
            if fix := self.gguf.get("template_fix"):  # another template can give the model other skills
                key += f"|{hashlib.sha256((Path(__file__).parent / 'templates' / fix).read_bytes()).hexdigest()[:12]}"
            return key
        return f"server|{self.base_url}|{self.model_id}"


def artists_from_profile(profile: dict[str, Any]) -> list[Artist]:
    out = [Artist(name=m["name"], kind="gguf", provider="llama.cpp", quant=m.get("quant"), gguf=m)
           for m in profile["models"]]
    for srv in profile.get("servers", []):
        for mid in srv["models"]:
            out.append(Artist(name=f"{mid}@{srv['kind']}", kind="server", provider=srv["kind"],
                              base_url=srv["base_url"], model_id=mid))
    return out


def filter_artists(artists: list[Artist], spec: str | None) -> list[Artist]:
    if not spec:
        return artists
    wanted = [w.strip().lower() for w in spec.split(",") if w.strip()]
    picked = []
    for w in wanted:
        exact = [a for a in artists if a.name.lower() == w]
        hits = exact or [a for a in artists if w in a.name.lower()]
        for a in hits:
            if a not in picked:
                picked.append(a)
    return picked


def _shown_title(task_id: str | None, german: str | None) -> str:
    """The app is in English, the command line in German."""
    from atelier.gallery import _title
    from atelier.hub import tr
    return tr(german or task_id or "", _title(task_id or "", german))


class RunLog:
    """runs.jsonl: one line per attempt, flushed and synced right away."""

    def __init__(self, path: Path):
        self.path = path
        self.done: set[str] = set()
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # torn last line after a crash
                self.done.add(row.get("attempt_key", ""))

    def write(self, row: dict[str, Any]) -> None:
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self.done.add(row["attempt_key"])


def attempt_key(model: str, task: Task, reasoning: str, attempt: int, case: str = "") -> str:
    return f"{model}|{task.key}|{reasoning}|{attempt}|{case}"


# Typical seconds of a task, measured on a desktop graphics card. Only the ratio counts: the speed tasks at the
# start of a model take minutes, most others seconds, so a plain average per task is far off for a long time.
TYPICAL_S = {"speed.sustained": 300, "speed.offload": 95, "speed.llama_bench": 35, "quant.kld": 55, "speed.context": 35,
             "speed.stream": 15, "A": 30, "B": 9, "C": 3, "D": 22, "E": 22, "F": 8}
LEFT_FROM = 0.04  # share of the work after which the time left is more than a guess


def typical_s(task_id: str | None, suite: str | None) -> float:
    return TYPICAL_S.get(task_id or "") or TYPICAL_S.get(suite or "", 10)


@dataclass
class RunSettings:
    mode: str                      # quick | standard | full
    reasoning: str                 # on | off | both
    repetitions: int
    offline: bool = False
    force: bool = False
    tune: str = "auto"             # auto | off | force
    ignore_ram: bool = False       # start a model even if the RAM check says it does not fit
    notes: list[str] = field(default_factory=list)


class Session:
    def __init__(self, cfg: dict, profile: dict, tasks: list[Task], artists: list[Artist],
                 settings: RunSettings, out_dir: Path, console: Console):
        self.cfg = cfg
        self.profile = profile
        self.tasks = tasks
        self.artists = artists
        self.s = settings
        modes = 2 if settings.reasoning == "both" else 1
        self._total = len(tasks) * len(artists) * settings.repetitions * modes
        self._done_keys: set[tuple] = set()
        self._index = 0       # model at work
        self._work_done = 0.0  # typical seconds of the finished tasks of this model
        self._begun: tuple[float, float] | None = None  # time and share of the work at the first task: tuning and resumed tasks tell nothing about the pace
        self.out = out_dir
        self.console = console
        self.log = RunLog(out_dir / "runs.jsonl")
        self.run_id = out_dir.name
        self.caps_cache = capmod.CapabilityCache()
        self.tune_store = tuning.TuningStore()
        self.proto = cfg["protocol"]
        (out_dir / "works").mkdir(parents=True, exist_ok=True)
        (out_dir / "logs").mkdir(exist_ok=True)
        self.quant_groups: dict[str, list[str]] = {}
        if any(t.kind == "quant" for t in tasks):
            self._order_for_quant()
        # Major page faults of the running llama-server (Linux): counter at the start of the attempt.
        self._srv: Any = None
        self._fault_mark: int | None = None
        self.meta_path = out_dir / "artists.json"
        try:
            self.meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.meta = {}

    def _order_for_quant(self) -> None:
        """Versions of one model run back to back, the most precise first (it is the reference)."""
        from atelier import quant

        local = [a for a in self.artists if a.kind == "gguf" and a.gguf]
        groups = quant.groups([a.gguf for a in local])
        keys = [(quant.group_key(a.gguf) if a.gguf else None) or f"#{i}" for i, a in enumerate(self.artists)]
        first: dict[str, int] = {}
        for i, k in enumerate(keys):
            first.setdefault(k, i)
        rank = {id(g): r for members in groups.values() for r, g in enumerate(members)}
        order = sorted(range(len(self.artists)),
                       key=lambda i: (first[keys[i]], rank.get(id(self.artists[i].gguf), 0)))
        self.artists[:] = [self.artists[i] for i in order]
        self.quant_groups = {k: [next(a.name for a in local if a.gguf is g) for g in members]
                             for k, members in groups.items()}

    # -- helpers -------------------------------------------------------------------------
    def save_meta(self) -> None:
        self.meta_path.write_text(json.dumps(self.meta, indent=1, ensure_ascii=False), encoding="utf-8")

    def base_row(self, artist: Artist, task: Task, state: dict, flags: list[str]) -> dict[str, Any]:
        if self._srv is not None:  # a new attempt starts: faults count from here
            self._fault_mark = self._srv.major_faults()
        return {
            "run_id": self.run_id,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "task_id": task.id, "task_version": task.version, "task_hash": task.hash,
            "suite": task.suite, "task_title": task.title, "level": task.level,
            "model": artist.name, "provider": artist.provider, "quant": artist.quant,
            "server_flags": " ".join(flags),
            "temperature": self.proto["temperature"], "seed": self.proto["seed"],
            "device_profile_hash": self.profile["device_profile_hash"],
            "on_ac_power": state.get("on_ac_power"),
            "comparable": state.get("comparable", True),
            "offline": self.s.offline,
            "cost_usd": 0.0 if artist.kind == "gguf" else None,
        }

    def progress(self, **event: Any) -> None:
        """Machine-readable progress for the app (ATELIER_PROGRESS=1): one JSON line on stdout."""
        if os.environ.get("ATELIER_PROGRESS") == "1":
            print(json.dumps({"event": "run_progress", **event}, ensure_ascii=False), flush=True)

    def _where(self, begin: bool = True) -> dict[str, Any]:
        """Which model, how far it is, and the seconds left (None as long as that would be a guess)."""
        models = max(1, len(self.artists))
        per_model = self._total // models
        name = self.artists[self._index].name if self.artists else None
        done = sum(1 for k in self._done_keys if k[0] == name)
        work = sum(typical_s(t.id, t.suite) for t in self.tasks) * (per_model / max(1, len(self.tasks)))
        share = (self._index + min(1.0, self._work_done / work if work else 0.0)) / models
        if self._begun is None and begin:
            self._begun = (time.monotonic(), share)
        t0, first = self._begun or (0.0, share)
        ran = share - first
        left = (time.monotonic() - t0) / ran * (1 - share) if ran >= LEFT_FROM else None
        return {"index": self._index, "count": models, "model_done": done, "model_total": max(per_model, done),
                "left_s": round(left) if left is not None else None}

    def measuring(self, artist: Artist, task: Task) -> None:
        """A speed task begins. They take minutes and report nothing before their end."""
        self.progress(phase="measure", model=artist.name, task=_shown_title(task.id, task.title), id=task.id, suite=task.suite,
                      done=len(self._done_keys), total=max(self._total, len(self._done_keys)), **self._where())

    def _picture(self, row: dict[str, Any]) -> str | None:
        """The finished work for the app, small enough for one line."""
        if os.environ.get("ATELIER_PROGRESS") != "1" or not str(row.get("artifact") or "").endswith(".png"):
            return None
        try:
            data = (self.out / row["artifact"]).read_bytes()
        except OSError:
            return None
        return "data:image/png;base64," + base64.b64encode(data).decode() if len(data) < 300_000 else None

    def emit(self, row: dict[str, Any]) -> None:
        if self._srv is not None and self._fault_mark is not None and row.get("status") != "unsupported":
            now = self._srv.major_faults()
            if now is not None:  # pages read from disk during this attempt (n-gram table rows)
                row["major_faults"] = now - self._fault_mark
        self.log.write(row)
        key = (row.get("model"), row.get("task_id"), row.get("reasoning"), row.get("attempt"))
        if key not in self._done_keys:
            self._done_keys.add(key)
            self._work_done += typical_s(row.get("task_id"), row.get("suite"))
            total = max(self._total, len(self._done_keys))
            self.progress(done=len(self._done_keys), total=total, model=row.get("model"),
                          task=_shown_title(row.get("task_id"), row.get("task_title")), status=row["status"],
                          score=row.get("score"), passed=row.get("passed"), suite=row.get("suite"), level=row.get("level"),
                          reason=row.get("grader_details") if row["status"] == "unsupported" else None,
                          flag=row["status"] if row["status"] in ("timeout", "error") else next((k for k in ("made_up", "cut_off") if row.get(k)), None),
                          picture=self._picture(row), **self._where())
        status = row["status"]
        label = f"{row['model']} · {row['task_id']}"
        if row.get("case"):
            label += f" · {row['case']}"
        if row.get("reasoning"):
            label += f" · Denken {row['reasoning']}"
        if status == "ok" and row.get("score") is not None:
            mark = "[green]✓[/]" if row.get("passed") else "[yellow]~[/]"
            self.console.print(f"  {mark} {label}: {row['score']:.0f} Punkte  [dim]{row.get('grader_details', '')[:90]}[/]")
        elif status == "ok":
            tps = row.get("decode_tps") or row.get("prefill_tps")
            self.console.print(f"  [cyan]⏱[/] {label}: {tps:.1f} t/s" if tps else f"  [cyan]⏱[/] {label}")
        elif status == "unsupported":
            self.console.print(f"  [dim]– {label}: nicht unterstützt ({row.get('grader_details')})[/]")
        else:
            self.console.print(f"  [red]✗ {label}: {status} – {row.get('grader_details', '')[:120]}[/]")

    def reasoning_modes(self, caps: dict[str, Any]) -> list[tuple[str, str]]:
        """(requested, effective) pairs for this model."""
        wanted = ["on", "off"] if self.s.reasoning == "both" else [self.s.reasoning]
        if not caps.get("reasoning"):
            return [("off", "off")]
        if not caps.get("reasoning_switchable"):
            return [(w, "on" if w == "on" else "nicht abschaltbar") for w in wanted]
        return [(w, w) for w in wanted]

    # -- main loop -----------------------------------------------------------------------
    def run(self) -> None:
        for i, artist in enumerate(self.artists):
            self._index, self._work_done = i, 0.0
            if i > 0 and self.proto["cooldown_s"] and self._has_work(artist):
                self.console.print(f"[dim]Abkühlen: {self.proto['cooldown_s']} s[/]")
                time.sleep(self.proto["cooldown_s"])
            if not self._has_work(artist):
                self.console.print(f"[dim]{artist.name}: schon fertig (fortgesetzt)[/]")
                continue
            self.console.rule(f"[bold]{artist.name}[/]")
            self.progress(phase="model", model=artist.name, done=len(self._done_keys), total=self._total, **self._where(begin=False))
            try:
                if artist.kind == "gguf":
                    self.run_gguf(artist)
                else:
                    self.run_server(artist)
            except ServerError as exc:
                self.console.print(f"[red]{artist.name}: Server-Start fehlgeschlagen[/]\n{exc}")
                self.meta.setdefault(artist.name, {})["error"] = str(exc).splitlines()[0]
                self.save_meta()

    def _has_work(self, artist: Artist) -> bool:
        return not self.meta.get(artist.name, {}).get("finished")

    def _tuned(self, artist: Artist) -> dict[str, Any]:
        llama = self.profile["llama_cpp"]
        key = tuning.model_key(artist.gguf, llama, self.profile["device_profile_hash"])
        if self.s.tune == "off":
            return tuning.default_flags(artist.gguf)
        found = self.tune_store.get(key)
        if found and self.s.tune != "force" and not tuning.stale(found, llama, artist.gguf):
            return found
        if not llama.get("bench"):
            return tuning.default_flags(artist.gguf)
        total = (llama.get("devices") or [{}])[0].get("memory_total_mb")
        self.console.print("[bold]Auto-Tuning[/] (einmalig pro Modell und llama.cpp-Version)")
        try:
            result = tuning.tune(artist.gguf, self.cfg, llama, self.out / "logs", total,
                                 progress=lambda m: self.console.print(f"  [dim]{m}[/]"))
        except RuntimeError as exc:  # llama-bench failed for every option: run with llama.cpp defaults
            self.console.print(f"  [red]{exc}[/]\n  [dim]Weiter mit llama.cpp-Standard "
                               f"(nicht getunt, nicht gespeichert). Protokoll: logs/tune-{artist.name}-*.log[/]")
            out = tuning.default_flags(artist.gguf)
            out["notes"] = [f"Tuning fehlgeschlagen: {str(exc)[:300]}"]
            return out
        self.tune_store.put(key, result)
        c = result["chosen"]
        self.console.print(f"  gewählt: {tuning.describe(result)} "
                           f"({c['pp_tps']:.0f} t/s Prompt, {c['tg_tps']:.1f} t/s Antwort)")
        return result

    def run_gguf(self, artist: Artist) -> None:
        llama = self.profile["llama_cpp"]
        if not llama or not llama.get("server"):
            raise ServerError("llama-server nicht gefunden")
        if llama.get("missing_lib"):
            lib = llama["missing_lib"]
            hint = (f" Unter Fedora: sudo dnf install '{lib}()(64bit)'" if sys.platform.startswith("linux") else "")
            raise ServerError(f"llama.cpp startet nicht: Bibliothek {lib} fehlt auf diesem System.{hint}")
        meta = self.meta.setdefault(artist.name, {})
        if why := artist.gguf.get("blocked"):
            meta["skipped"] = f"nicht unterstützt: {why}"
            meta["finished"] = True
            self.save_meta()
            self.console.print(f"[yellow]{artist.name}: nicht unterstützt. {why}[/]")
            return
        tuned = self._tuned(artist)
        meta["tuning"] = {k: tuned.get(k) for k in ("chosen", "objective", "server_args", "env", "notes", "seconds")}
        # What else was measured, for the report. Without the error texts: they can hold paths of this PC.
        meta["tuning"]["trials"] = [{k: v for k, v in x.items() if k != "error"} for x in tuned.get("trials") or []]
        state = state_snapshot(self.cfg)
        chat_tasks = [t for t in self.tasks if not is_bench_task(t)]
        # The image encoder (mmproj) is loaded only when a task in this session needs vision.
        vision = bool(artist.gguf.get("mmproj")) and any("vision" in t.needs for t in chat_tasks)
        ctx_needed = max((int(n[4:]) + 2048 for t in chat_tasks for n in t.needs if n.startswith("ctx:")),
                         default=0)
        need_mb = ram_need_mb(artist.gguf, vision, self.cfg, ctx_needed)
        avail = state.get("ram_available_mb")
        if avail:  # a graphics card with its own memory holds part of the model
            from atelier.models import dedicated_vram_mb
            avail += dedicated_vram_mb()
        if avail and need_mb > avail:
            msg = (f"Zu wenig freier Speicher: {avail / 1024:.1f} GB frei (RAM + VRAM), {artist.name} braucht etwa "
                   f"{need_mb / 1024:.1f} GB (Modell, Puffer und Reserve)")
            if not self.s.ignore_ram:
                state["warnings"].append(msg + " · übersprungen")
                meta["state_before"] = state
                meta["skipped"] = msg
                meta["finished"] = True
                self.save_meta()
                self.console.print(f"[red]{msg}. Übersprungen, damit der Kernel keine Programme beendet.[/]\n"
                                   "[dim]Andere Programme schließen oder mit --ignore-ram trotzdem starten.[/]")
                return
            state["warnings"].append(msg + " · trotzdem gestartet (--ignore-ram)")
        meta["state_before"] = state
        for w in state["warnings"]:
            self.console.print(f"[yellow]Warnung: {w}[/]")
        self.save_meta()

        # Suite A with llama-bench runs before the server: never two models at once.
        for task in self.tasks:
            if is_bench_task(task):
                self.measuring(artist, task)
            if task.kind == "speed" and task.id == "speed.llama_bench":
                self.speed_llama_bench(artist, task, tuned, state)
            elif task.kind == "speed" and task.id == "speed.offload":
                self.speed_offload(artist, task, tuned, state)
            elif task.kind == "quant":
                self.quant_compare(artist, task, tuned, state)

        if not chat_tasks:
            meta["finished"] = True
            self.save_meta()
            return
        self.console.print("[dim]Starte llama-server …[/]")
        srv, ctx = start_with_ctx_fallback(llama["server"], artist.gguf, self.cfg, tuned, vision,
                                           self.out / "logs" / f"server-{artist.name}.log", ctx_needed)
        try:
            meta["server_flags"] = srv.public_args
            meta["ctx_size"] = ctx
            meta["load_seconds"] = round(srv.load_seconds or 0, 1)
            meta["memory"] = srv.memory_report()
            memstore.record(artist.gguf, ctx, meta["memory"])
            meta["major_faults_load"] = srv.major_faults()
            self._srv = srv
            self.save_meta()
            self.console.print(f"[dim]geladen in {srv.load_seconds:.0f} s, Kontext {ctx}[/]")
            mem = meta["memory"] or {}
            if mem.get("split"):
                self.console.print(f"[yellow]Passt nicht ganz in den GPU-Speicher: {mem.get('layers_gpu', '?')}/"
                                   f"{mem.get('layers_total', '?')} Schichten auf der GPU, Rest im RAM (langsamer).[/]")
            client = ChatClient(srv.base_url, srv.api_key, timeout_s=self.proto["task_timeout_s"])
            self.run_tasks(artist, client, chat_tasks, srv.public_args, ctx, state, vision)
            faults = srv.major_faults()
            if faults is not None and meta.get("major_faults_load") is not None:
                meta["major_faults_work"] = faults - meta["major_faults_load"]
                self.save_meta()
        finally:
            self._srv = self._fault_mark = None
            srv.stop()

    def run_server(self, artist: Artist) -> None:
        state = state_snapshot(self.cfg)
        meta = self.meta.setdefault(artist.name, {})
        meta["state_before"] = state
        client = ChatClient(artist.base_url, model=artist.model_id, timeout_s=self.proto["task_timeout_s"])
        props = client.props() or {}
        ctx = (props.get("default_generation_settings") or {}).get("n_ctx")
        tasks = [t for t in self.tasks if not is_bench_task(t)]
        self.run_tasks(artist, client, tasks, [], ctx, state, vision=True)

    def run_tasks(self, artist: Artist, client: ChatClient, tasks: list[Task], flags: list[str],
                  ctx: int | None, state: dict, vision: bool) -> None:
        meta = self.meta.setdefault(artist.name, {})
        caps = self.caps_cache.get(artist.cache_key)
        if caps is None or (vision and caps.get("vision") is False and artist.kind == "server"):
            self.console.print("[dim]Prüfe Fähigkeiten …[/]")
            caps = capmod.probe(client, vision_possible=vision, seed=self.proto["seed"])
            self.caps_cache.put(artist.cache_key, caps)
        caps = capmod.apply_overrides(caps, self.cfg, artist.name)
        meta["capabilities"] = caps
        if artist.gguf:
            meta["image_part"] = bool(artist.gguf.get("mmproj"))
        self.save_meta()
        if caps.get("error"):
            self.console.print(f"[red]{caps['error']}[/]")
            return
        shown = ", ".join(k for k in ("tools", "parallel_tools", "json_schema", "vision", "reasoning")
                          if caps.get(k))
        self.console.print(f"[dim]Fähigkeiten: {shown or 'keine'}"
                           f"{' · Denken abschaltbar' if caps.get('reasoning_switchable') else ''}[/]")

        modes = self.reasoning_modes(caps)
        warm_mode = "off" if caps.get("reasoning_switchable") else "default"
        for _ in range(int(self.proto["warmup"])):
            try:
                client.chat([{"role": "user", "content": "Sag OK."}], max_tokens=16, reasoning=warm_mode)
            except (ChatError, TimeoutError):
                pass

        energy0 = system.battery_energy_wh() if state.get("on_ac_power") is False else None
        for task in tasks:
            ok, why = capmod.needs_met(task.needs, caps, ctx)
            if task.kind == "speed":
                self.measuring(artist, task)
                self.speed_server(artist, client, task, flags, state, caps, ok, why)
                continue
            for requested, effective in modes:
                for attempt in range(1, self.s.repetitions + 1):
                    key = attempt_key(artist.name, task, requested, attempt)
                    if key in self.log.done:
                        continue
                    row = self.base_row(artist, task, state, flags)
                    row.update(attempt=f"{attempt}/{self.s.repetitions}", attempt_key=key,
                               reasoning=effective, reasoning_requested=requested)
                    if not ok and not self.s.force:
                        row.update(status="unsupported", score=None, passed=None, grader_details=why)
                    else:
                        self.progress(phase="task", model=artist.name, task=_shown_title(task.id, task.title), suite=task.suite,
                                      done=len(self._done_keys), total=max(self._total, len(self._done_keys)), **self._where())
                        shown = variant(task, attempt)
                        if shown is not task:
                            row["variant"] = attempt
                        self.execute(artist, client, shown, effective, caps, row)
                    self.emit(row)
        if energy0 is not None:
            e1 = system.battery_energy_wh()
            if e1 is not None:
                meta["energy_wh_est"] = round(energy0 - e1, 2)
        meta["finished"] = True
        self.save_meta()

    # -- task execution ------------------------------------------------------------------
    def _save_timeline(self, workdir: Path, wall0: float, artist: Artist, task: Task, row: dict[str, Any]) -> None:
        from atelier import duel
        try:
            tl = duel.collect_timeline(workdir, wall0)
            if not tl:
                return
            rel = Path("works") / (f"{_safe(artist.name)}__{task.id}__{row['reasoning']}__"
                                   f"{row['attempt'].split('/')[0]}.timeline.json")
            (self.out / rel).write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
            row["timeline"] = str(rel)
        except (OSError, ValueError):  # the replay is extra; it must never cost the attempt
            pass

    def execute(self, artist: Artist, client: ChatClient, task: Task, reasoning: str,
                caps: dict, row: dict[str, Any]) -> None:
        timeout = task.timeout_s or self.proto["task_timeout_s"]
        deadline = time.perf_counter() + timeout
        max_tokens = task.max_tokens_reasoning if reasoning != "off" else task.max_tokens
        # Models that cannot switch reasoning off still get the request (gpt-oss: lowest effort).
        req_reasoning = row.get("reasoning_requested") or reasoning
        messages = build_messages(task, self.proto["system_prompt"])
        t0 = time.perf_counter()
        try:
            if task.kind == "tools":
                shop = MockShop()
                loop = run_loop(client, messages, shop.schemas(task.tools), shop.execute,
                                max_steps=task.max_steps, max_tokens=max_tokens,
                                temperature=self.proto["temperature"], seed=self.proto["seed"],
                                reasoning=req_reasoning, deadline=deadline)
                final = loop.final
                outcome = Outcome(content=final.content if final else "", reasoning=loop.reasoning_text,
                                  tool_trace=[c.__dict__ for c in shop.calls],
                                  final_turn_calls=loop.turn_calls,
                                  mock_state={"orders": shop.orders, "stopped": loop.stopped})
                row.update(prompt_tokens=loop.prompt_tokens, output_tokens=loop.output_tokens,
                           ttft_s=loop.ttft_s, steps=loop.turns, finish_reason=final.finish_reason if final else None,
                           decode_tps=_mean(loop.decode_tps), prefill_tps=_mean(loop.prefill_tps),
                           tool_trace=[{k: v for k, v in c.__dict__.items()} for c in shop.calls])
            elif task.kind == "mcp":
                import tempfile

                from atelier.mcp_bridge import run_mcp_task

                with tempfile.TemporaryDirectory(prefix="atelier-werk-") as wd:
                    wall0 = time.time()
                    try:
                        loop, trace, grid = run_mcp_task(
                            client, messages, task.tools, Path(wd), f"{artist.name} · {task.id}",
                            palette=task.grader_args.get("palette", "water"),
                            size=int(task.grader_args.get("width", 16)), max_steps=task.max_steps, max_tokens=max_tokens, temperature=self.proto["temperature"],
                            seed=self.proto["seed"], reasoning=req_reasoning, deadline=deadline)
                    finally:
                        # Also after a timeout: the duel replay shows how far the model got.
                        self._save_timeline(Path(wd), wall0, artist, task, row)
                    submitted = (Path(wd) / "submitted.json").exists()
                    try:
                        scene_state = json.loads((Path(wd) / "scene.json").read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        scene_state = []
                    try:
                        frames = json.loads((Path(wd) / "frames.json").read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        frames = None
                    if submitted:
                        try:
                            note = json.loads((Path(wd) / "submitted.json").read_text(encoding="utf-8")).get("note", "")
                            row["submitted_note"] = str(note)[:500]
                        except (OSError, ValueError):
                            pass
                final = loop.final
                outcome = Outcome(content=final.content if final else "", reasoning=loop.reasoning_text,
                                  tool_trace=trace, final_turn_calls=loop.turn_calls,
                                  mock_state={"grid": grid, "submitted": submitted, "stopped": loop.stopped,
                                              "nudges": loop.nudges, "scene": scene_state,
                                              "frames": frames})
                calls = [t for t in trace if t["name"] != "(Erinnerung)"]
                row.update(prompt_tokens=loop.prompt_tokens, output_tokens=loop.output_tokens,
                           ttft_s=loop.ttft_s, steps=loop.turns,
                           finish_reason=final.finish_reason if final else None, decode_tps=_mean(loop.decode_tps),
                           prefill_tps=_mean(loop.prefill_tps), tool_trace=trace,
                           tool_calls_total=len(calls), tool_calls_valid=sum(1 for t in calls if t.get("valid")),
                           tool_errors=sum(1 for t in calls if not t.get("args_ok")),
                           aborted=loop.stopped is not None, nudges=loop.nudges,
                           canvas_grid=grid if not scene_state else None, scene=scene_state or None,
                           canvas_frames=frames if frames and len(frames) > 1 else None)
            else:
                fmt = None
                if task.response_schema and caps.get("json_schema"):
                    fmt = {"type": "json_schema",
                           "json_schema": {"name": "antwort", "schema": task.response_schema, "strict": True}}
                comp = client.chat(messages, max_tokens=max_tokens, temperature=self.proto["temperature"],
                                   seed=self.proto["seed"], reasoning=req_reasoning, response_format=fmt,
                                   deadline=deadline)
                outcome = Outcome(content=comp.content, reasoning=comp.reasoning)
                row.update(prompt_tokens=comp.prompt_tokens, output_tokens=comp.output_tokens,
                           reasoning_tokens=comp.reasoning_tokens, ttft_s=comp.ttft_s,
                           prefill_tps=comp.prefill_tps, decode_tps=comp.decode_tps,
                           finish_reason=comp.finish_reason, used_response_format=bool(fmt))
            row["total_s"] = round(time.perf_counter() - t0, 2)
            row["timeout_s"] = timeout  # the limit that actually applied (own limits per task, issue 4)
            grade = get_grader(task)(task, outcome)
            row.update(status="ok", score=grade.score, passed=grade.passed, grader_details=grade.details,
                       response=outcome.content, reasoning_content=outcome.reasoning[:20000],
                       reasoning_chars=len(outcome.reasoning), errors=[])
            row.update(grade.extra)
            if row.get("finish_reason") == "length" and not grade.passed:  # unfinished is not the same as wrong
                row["cut_off"] = True
                row["grader_details"] = f"{grade.details} · Antwort am Längenlimit abgebrochen"
            if row.get("reasoning_tokens") is None and outcome.reasoning:
                row["reasoning_tokens_est"] = round(len(outcome.reasoning) / 3.6)
            for name, data in grade.artifacts.items():
                rel = Path("works") / f"{_safe(artist.name)}__{task.id}__{row['reasoning']}__{row['attempt'].split('/')[0]}.{name}"
                (self.out / rel).write_bytes(data)
                if name == "png" or not row.get("artifact"):  # picture shown in the report
                    row["artifact"] = str(rel)
                if name != "png":
                    row.setdefault("artifacts", {})[name] = str(rel)
        except TimeoutError as exc:
            row.update(status="timeout", score=0.0, passed=False, total_s=round(time.perf_counter() - t0, 2),
                       timeout_s=timeout,
                       grader_details=f"Zeitlimit {timeout:.0f} s überschritten: gilt als nicht gelöst",
                       errors=["timeout"])
            partial = getattr(exc, "partial", None)
            if partial is not None:
                row.update(response=partial.content, reasoning_content=partial.reasoning[:20000],
                           reasoning_chars=len(partial.reasoning), ttft_s=partial.ttft_s)
        except (ChatError, OSError, ValueError) as exc:
            row.update(status="error", score=None, passed=None, total_s=round(time.perf_counter() - t0, 2),
                       grader_details=str(exc)[:300], errors=[str(exc)[:300]])

    def speed_llama_bench(self, artist: Artist, task: Task, tuned: dict, state: dict) -> None:
        llama = self.profile["llama_cpp"]
        if any(k.startswith(f"{artist.name}|{task.key}|") for k in self.log.done):
            return
        a = task.builder_args
        reps = self.s.repetitions
        flags = [*(f"{k}={v}" for k, v in (tuned.get("env") or {}).items()),
                 "-ngl", str(self.cfg["server"]["ngl"]), *models.cpu_tensor_args(artist.gguf),
                 "-fa", self.cfg["server"]["flash_attn"],
                 *models.lazy_safe(artist.gguf, tuned.get("bench_args", []))]
        self.console.print("[dim]llama-bench läuft …[/]")
        try:
            results = speed.llama_bench(llama["bench"], artist.gguf, self.cfg, tuned.get("bench_args", []),
                                        a["prompt_tokens"], a["gen_tokens"], a["depths"], reps,
                                        self.out / "logs" / f"bench-{artist.name}.log", env=tuned.get("env"))
        except Exception as exc:  # noqa: BLE001 - reported in the row
            row = self.base_row(artist, task, state, flags)
            row.update(attempt_key=attempt_key(artist.name, task, "-", 1, "all"), status="error",
                       score=None, passed=None, grader_details=str(exc)[:300], case="all")
            self.emit(row)
            return
        for r in results:
            row = self.base_row(artist, task, state, flags)
            row.update(attempt_key=attempt_key(artist.name, task, "-", 1, r["case"]), case=r["case"],
                       attempt=f"{r['reps']} Wdh.", status="ok", score=None, passed=None,
                       tps_stddev=r["tps_stddev"], measured_by="llama-bench")
            row["prefill_tps" if r["kind"] == "pp" else "decode_tps"] = r["tps"]
            self.emit(row)

    def speed_offload(self, artist: Artist, task: Task, tuned: dict, state: dict) -> None:
        """Offload curve: llama-bench once per GPU layer count. A level that does not fit is marked, not 0."""
        llama = self.profile["llama_cpp"]
        a = task.builder_args
        levels = speed.offload_levels(artist.gguf.get("block_count"), a["fractions"])
        # v2: without op offload, pp at a layer count is measured where those layers live (#11).
        op_offload = bool(a.get("op_offload", True))
        if not llama.get("bench") or not levels:
            key = attempt_key(artist.name, task, "-", 1, "all")
            if key not in self.log.done:
                row = self.base_row(artist, task, state, [])
                row.update(attempt_key=key, case="all", status="unsupported", score=None, passed=None,
                           grader_details="llama-bench fehlt" if not llama.get("bench")
                           else "Schichtzahl des Modells unbekannt")
                self.emit(row)
            return
        for lvl in levels:
            label = "alle" if lvl == 999 else str(lvl)
            if any(k.startswith(f"{artist.name}|{task.key}|") and k.endswith(f"@ngl{label}")
                   for k in self.log.done):
                continue
            flags = [*(f"{k}={v}" for k, v in (tuned.get("env") or {}).items()), "-ngl", str(lvl),
                     *models.cpu_tensor_args(artist.gguf), "-fa", self.cfg["server"]["flash_attn"],
                     *([] if op_offload else ["-nopo", "1"])]
            self.console.print(f"[dim]llama-bench mit {label} GPU-Schichten …[/]")
            try:
                results = speed.llama_bench(llama["bench"], artist.gguf, self.cfg, [],
                                            a["prompt_tokens"], a["gen_tokens"], [0], self.s.repetitions,
                                            self.out / "logs" / f"offload-{artist.name}-{label}.log",
                                            timeout_s=float(a.get("timeout_s", 900)), env=tuned.get("env"),
                                            ngl=lvl, op_offload=op_offload)
            except Exception as exc:  # noqa: BLE001 - e.g. not enough graphics memory for this level
                row = self.base_row(artist, task, state, flags)
                row.update(attempt_key=attempt_key(artist.name, task, "-", 1, f"tg@ngl{label}"),
                           case=f"tg@ngl{label}", status="error", score=None, passed=None,
                           grader_details=f"{label} Schichten nicht messbar (Speicher?): {str(exc)[:240]}",
                           measured_by="llama-bench", ngl=lvl)
                self.emit(row)
                continue
            for r in results:
                case = f"{r['kind']}@ngl{label}"
                row = self.base_row(artist, task, state, flags)
                row.update(attempt_key=attempt_key(artist.name, task, "-", 1, case), case=case,
                           attempt=f"{r['reps']} Wdh.", status="ok", score=None, passed=None,
                           tps_stddev=r["tps_stddev"], measured_by="llama-bench", ngl=lvl,
                           layers_total=artist.gguf.get("block_count"))
                row["prefill_tps" if r["kind"] == "pp" else "decode_tps"] = r["tps"]
                self.emit(row)

    def quant_compare(self, artist: Artist, task: Task, tuned: dict, state: dict) -> None:
        """llama-perplexity: PPL for every version, KL divergence against the most precise version
        of the same model in this session. The reference's probabilities live in quant/ only as long
        as versions of the group still wait."""
        from atelier import quant
        from atelier.models import needs_split

        key = attempt_key(artist.name, task, "-", 1, "kld")
        if key in self.log.done:
            return
        llama = self.profile["llama_cpp"]
        binary = quant.perplexity_binary(llama)
        row = self.base_row(artist, task, state, [])
        row.update(attempt_key=key, case="kld", score=None, passed=None, measured_by="llama-perplexity",
                   file_size=artist.gguf.get("file_size"), text_hash=quant.text_hash())
        if not binary:
            row.update(status="unsupported", grader_details="llama-perplexity fehlt im llama.cpp-Build")
            self.emit(row)
            return
        gkey = quant.group_key(artist.gguf) or artist.name
        members = self.quant_groups.get(gkey, [artist.name])
        ref_name = members[0]
        ref = next(a for a in self.artists if a.name == ref_name)
        from atelier.models import cpu_tensor_args, gpu_bytes
        gpu = ["-fit", "on", "-fitt", "1024"] if needs_split(gpu_bytes(ref.gguf)) else ["-ngl", str(self.cfg["server"]["ngl"])]
        gpu += cpu_tensor_args(ref.gguf)
        base = self.out / "quant" / (hashlib.sha256(gkey.encode()).hexdigest()[:12] + ".kld")
        logs = self.out / "logs"
        row.update(quant_group=gkey, quant_reference=f"{ref.name} ({ref.quant})", server_flags=" ".join(gpu))
        self.console.print("[dim]llama-perplexity läuft …[/]")
        try:
            if len(members) == 1:
                res = quant.measure(binary, artist.gguf["path"], gpu, logs / f"ppl-{artist.name}.log",
                                    env=tuned.get("env"))
                row.update(grader_details="keine andere Version dieses Modells zum Vergleich")
            elif artist.name == ref_name:
                base.parent.mkdir(exist_ok=True)
                res = quant.measure(binary, artist.gguf["path"], gpu, logs / f"ppl-{artist.name}.log",
                                    base_file=base, env=tuned.get("env"))
                row.update(quant_is_reference=True, kld=0.0, same_top=100.0,
                           grader_details="Referenz (genaueste Version auf diesem PC)")
            else:
                if not base.exists():  # resumed session: the reference's probabilities are gone, rebuild
                    base.parent.mkdir(exist_ok=True)
                    quant.measure(binary, ref.gguf["path"], gpu, logs / f"ppl-{ref.name}-base.log",
                                  base_file=base, env=tuned.get("env"))
                res = quant.measure(binary, artist.gguf["path"], gpu, logs / f"kld-{artist.name}.log",
                                    base_file=base, compare=True, env=tuned.get("env"))
                row.update(grader_details=f"KLD {res.get('kld', 0):.4f} · gleiches Top-Token "
                                          f"{res.get('same_top', 0):.1f} % · gegen {ref.name} ({ref.quant})")
            row.update(status="ok", **{k: res.get(k) for k in ("ppl", "ppl_err", "ppl_reliable", "kld", "kld_err", "kld_99",
                                                              "same_top", "tokens") if k in res})
        except Exception as exc:  # noqa: BLE001 - e.g. too big for the memory
            row.update(status="error", grader_details=f"nicht messbar: {str(exc)[:240]}")
        self.emit(row)
        if artist.name == members[-1]:
            base.unlink(missing_ok=True)

    def speed_server(self, artist: Artist, client: ChatClient, task: Task, flags: list[str],
                     state: dict, caps: dict, ok: bool, why: str) -> None:
        mode = "off" if caps.get("reasoning_switchable") else "default"
        if "cases" in task.builder_args:
            cases = task.builder_args["cases"]
            for case in cases:
                for attempt in range(1, self.s.repetitions + 1):
                    key = attempt_key(artist.name, task, "-", attempt, case)
                    if key in self.log.done:
                        continue
                    row = self.base_row(artist, task, state, flags)
                    row.update(attempt_key=key, case=case, attempt=f"{attempt}/{self.s.repetitions}",
                               reasoning="off" if mode == "off" else "default", measured_by="stream")
                    if not ok and not self.s.force:
                        row.update(status="unsupported", score=None, passed=None, grader_details=why)
                        self.emit(row)
                        continue
                    try:
                        comp = speed.stream_case(client, case, self.cfg, mode)["completion"]
                        row.update(status="ok", score=None, passed=None, ttft_s=comp.ttft_s,
                                   prefill_tps=comp.prefill_tps,
                                   decode_tps=comp.decode_tps, total_s=round(comp.total_s, 2),
                                   prompt_tokens=comp.prompt_tokens, output_tokens=comp.output_tokens,
                                   timings_source=comp.timings_source)
                    except (ChatError, TimeoutError, OSError) as exc:
                        row.update(status="error", score=None, passed=None, grader_details=str(exc)[:300])
                    self.emit(row)
        elif task.id == "speed.sustained":
            key = attempt_key(artist.name, task, "-", 1, "sustained")
            if key in self.log.done:
                return
            row = self.base_row(artist, task, state, flags)
            row.update(attempt_key=key, case="sustained", attempt="1/1", measured_by="stream")
            try:
                a = task.builder_args
                res = speed.sustained(client, a["seconds"], a["window_s"])
                row.update(status="ok", score=None, passed=None, decode_tps=res["last_tps"],
                           sustained=res, grader_details=f"{res['first_tps']} → {res['last_tps']} t/s "
                                                         f"({res['drop_percent']} % Abfall)")
            except Exception as exc:  # noqa: BLE001
                row.update(status="error", score=None, passed=None, grader_details=str(exc)[:300])
            self.emit(row)


def is_bench_task(task: Task) -> bool:
    """Speed tasks that run llama-bench on the GGUF file before the server starts."""
    return task.kind == "quant" or (task.kind == "speed" and task.id in ("speed.llama_bench", "speed.offload"))


def ram_need_mb(model: dict, vision: bool, cfg: dict, ctx: int = 0) -> float:
    """RAM a local model needs: file, image encoder if used, buffers, and the reserve for the desktop.

    Uses the buffers measured at an earlier load of the same file (memstore), else a rule of thumb.
    An n-gram table is not loaded (mmap, lazy mode); instead RAM for its page cache is counted.
    """
    from atelier.models import gpu_bytes, page_cache_reserve_mb, pc_memory
    measured = memstore.measured_mb(model, max(ctx, cfg["server"]["ctx_size"]))
    need = measured if measured is not None else gpu_bytes(model) / 2**20 * 1.05
    cpu = int(model.get("cpu_tensor_bytes") or 0)
    if cpu:
        need += page_cache_reserve_mb(cpu, cfg, bool(pc_memory().get("unified")))
    if vision and model.get("mmproj"):
        mm = Path(model["mmproj"])
        need += mm.stat().st_size / 2**20 if mm.exists() else 1024
    if measured is None:
        need += float(cfg["server"].get("overhead_mb", 2048))
    need += float(cfg["tuning"].get("ram_reserve_mb", 1536))
    return need


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)


def new_run_dir(results_dir: Path) -> Path:
    d = results_dir / time.strftime("%Y-%m-%d_%H-%M-%S")
    d.mkdir(parents=True, exist_ok=False)
    return d


def latest_unfinished(results_dir: Path) -> Path | None:
    if not results_dir.is_dir():
        return None
    for d in sorted((p for p in results_dir.iterdir() if p.is_dir()), reverse=True):
        plan = d / "plan.json"
        if plan.exists() and not json.loads(plan.read_text(encoding="utf-8")).get("finished"):
            return d
    return None


def offline_proof() -> dict[str, Any]:
    return offline_mod.report()
