"""Command line: bench detect | tune | run | report | canvas | tasks | export | merge."""

from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.table import Table

from atelier import __version__
from atelier.config import data_dir, expand, load_config
from atelier.pixelfont import terminal_lines

console = Console()

# Logo: a breaking wave (half blocks, 9 columns): foam, light water, deep water.
_F, _L, _D = "#f4f4f4", "#41a6f6", "#29366f"
LOGO = [
    f"   [{_F}]▄▄▄▄[/]    ",
    f"  [{_F}]█[/][{_L}]▀▀[/][{_F}]▀▀█▄[/]  ",
    f"  [{_L}]▀[/] [{_F}]▄▄[/] [{_L}]▀█[/][{_D}]▄[/] ",
    f" [{_L}]▄▄▄▀▀[/][{_L}]▄██[/][{_D}]█[/] ",
    f" [{_D}]▀▀▀▀▀▀▀▀▀[/] ",
]


def banner() -> None:
    lines = terminal_lines("HOKUSAI")
    for i, line in enumerate(lines):
        console.print(f"{LOGO[i]} [bold #3b5dc9]{line}[/]", highlight=False)
    console.print(f"{LOGO[-1]} [bold #b13e53]BENCH[/] [dim]· Lokale KI im Test · v{__version__}[/]", highlight=False)
    console.print()


def results_dir(cfg: dict) -> Path:
    return expand(cfg["paths"]["results_dir"]).resolve()


# -- detect -------------------------------------------------------------------------------
def show_profile(profile: dict[str, Any]) -> None:
    hw, pw, llama = profile["hardware"], profile["power"], profile.get("llama_cpp")
    dev = (llama or {}).get("devices") or []
    gpu = f"{dev[0]['name']}, {dev[0]['memory_total_mb'] / 1024:.1f} GB ({dev[0]['memory_free_mb'] / 1024:.1f} GB frei)" if dev else "–"
    power = "Netzteil" if pw["on_ac_power"] else "Akku" if pw["on_ac_power"] is False else "unbekannt"
    t = Table(show_header=False, box=None, pad_edge=False)
    t.add_row("Gerät", f"{hw.get('device_model') or '–'} · {hw.get('cpu') or '–'} · {hw.get('ram_gb') or '?'} GB RAM")
    t.add_row("GPU", gpu)
    if profile.get("memory"):
        t.add_row("Speicher", memory_line(profile["memory"]))
    t.add_row("Strom", f"{power}, Profil {pw.get('power_profile') or '–'}")
    t.add_row("Last", f"CPU {profile['load']['cpu_busy_percent']} %, Download {profile['load']['net_rx_mbit']} Mbit/s")
    if llama:
        t.add_row("llama.cpp", f"{llama['backend']} · Commit {llama['commit']} · "
                  f"{'llama-server ✓' if llama['server'] else 'llama-server ✗'} {'llama-bench ✓' if llama['bench'] else 'llama-bench ✗'}")
    else:
        t.add_row("llama.cpp", "[yellow]nicht gefunden[/] (Pfad in bench.toml: [paths] llama_cpp_dirs)")
    other = ", ".join(f"{k} ({(v.get('version') or '').strip()})" for k, v in profile["runtimes"].items()) or "–"
    t.add_row("Weitere Laufzeiten", other)
    srv = ", ".join(f"{s['kind']}:{s['port']} ({len(s['models'])} Modelle)" for s in profile["servers"]) or "keine"
    t.add_row("Laufende Server", srv)
    ag = profile["agents"]
    t.add_row("Agenten (BYOA)", ag.get("skipped") or (", ".join(f"{k} {v['version'] or ''}" for k, v in ag.items()) or "keine"))
    t.add_row("Werkzeuge", ", ".join(f"{k}" + (f" ({v['version']})" if v.get("version") != "builtin" else " (eingebaut)")
                                     for k, v in profile["tools"].items()))
    console.print(t)
    console.print()
    mt = Table(title=f"{len(profile['models'])} GGUF-Modelle", title_justify="left")
    for col in ("Name", "Architektur", "Größe", "aktiv", "Quant", "Kontext", "Datei", "Vision"):
        mt.add_column(col)
    for m in profile["models"]:
        mt.add_row(m["name"], m.get("architecture") or "–", f"{(m.get('params') or 0) / 1e9:.1f} B",
                   f"{(m.get('active_params') or 0) / 1e9:.1f} B" if m.get("active_params") else "–",
                   m.get("quant") or "–", f"{(m.get('context_length') or 0) // 1024} K",
                   f"{m['file_size'] / 2**30:.1f} GB", "mmproj" if m.get("mmproj") else "–")
    console.print(mt)
    for m in profile["models"]:
        if m.get("blocked"):
            console.print(f"[yellow]Nicht unterstützt:[/] {m['name']}. {m['blocked']}")
    for p in profile.get("model_problems", []):
        console.print(f"[yellow]Nicht lesbar:[/] {p['path']} ({p['error']})")
    for name, kind in profile.get("failed_parts", {}).items():
        console.print(f"[yellow]Nicht erkannt:[/] {name} ({kind})")
    console.print(f"[dim]Erkennung in {profile['detect_seconds']} s · Geräte-Hash {profile['device_profile_hash']}[/]")


def cmd_detect(args, cfg) -> int:
    from atelier.detect import detect
    from atelier.capabilities import CapabilityCache

    profile = detect(cfg, offline=args.offline)
    if args.json == "-":  # machine output for the app: profile, fit levels and RAM, nothing else
        from atelier.capabilities import CapabilityCache as _C
        known = {k.split("|")[1]: v for k, v in _C().data.items() if k.startswith("gguf|")}
        for m in profile["models"]:
            m["capabilities"] = known.get(m["path"])
        _jsonl({"event": "profile", "profile": profile})
        return 0
    show_profile(profile)
    cache = CapabilityCache()
    known = {k.split("|")[1]: v for k, v in cache.data.items() if k.startswith("gguf|")}
    if known:
        console.print()
        ct = Table(title="Bekannte Fähigkeiten (aus früheren Läufen)", title_justify="left")
        for col in ("Modell", "Tools", "parallel", "JSON-Schema", "Vision", "Denken", "abschaltbar"):
            ct.add_column(col)
        yes = lambda v: "✓" if v else "–"  # noqa: E731
        for m in profile["models"]:
            c = known.get(m["path"])
            if c:
                ct.add_row(m["name"], yes(c.get("tools")), yes(c.get("parallel_tools")), yes(c.get("json_schema")),
                           yes(c.get("vision")), yes(c.get("reasoning")), yes(c.get("reasoning_switchable")))
        console.print(ct)
    console.print("[dim]Fähigkeiten weiterer Modelle werden beim ersten `bench run` geprüft (je < 2000 Tokens).[/]")
    if args.json:
        Path(args.json).write_text(json.dumps(profile, indent=1, ensure_ascii=False), encoding="utf-8")
        console.print(f"Profil gespeichert: {args.json}")
    return 0


# -- run ------------------------------------------------------------------------------------
def ask_autostart() -> bool:
    path = data_dir() / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    if "autostart_gguf" in settings:
        return settings["autostart_gguf"]
    answer = True
    if sys.stdin.isatty():
        reply = console.input("Lokale GGUF-Modelle selbst mit llama-server starten (eins nach dem anderen)? [J/n] ")
        answer = reply.strip().lower() not in ("n", "nein", "no")
    settings["autostart_gguf"] = answer
    path.write_text(json.dumps(settings, indent=1), encoding="utf-8")
    return answer


def cmd_run(args, cfg) -> int:
    from atelier import offline as offline_mod
    from atelier.detect import detect
    from atelier.runner import (RunSettings, Session, artists_from_profile, filter_artists,
                                latest_unfinished, new_run_dir)
    from atelier.tasks import load_tasks, select

    if args.agent:
        console.print("[yellow]Mitgebrachte Agenten (--agent) folgen in Meilenstein 4.[/]")
        return 2
    rdir = results_dir(cfg)
    all_tasks = load_tasks(cfg["tasks"].get("extra_dirs"))

    if args.resume:
        out = Path(args.resume) if isinstance(args.resume, str) else latest_unfinished(rdir)
        if not out or not (out / "plan.json").exists():
            console.print("[red]Kein unvollständiger Lauf gefunden.[/]")
            return 1
        plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
        if plan.get("offline"):
            offline_mod.enable()
        profile = json.loads((out / "profile.json").read_text(encoding="utf-8"))
        tasks = [t for t in all_tasks if t.id in plan["tasks"]]
        artists = [a for a in artists_from_profile(profile) if a.name in plan["models"]]
        settings = RunSettings(mode=plan["mode"], reasoning=plan["reasoning"], repetitions=plan["repetitions"],
                               offline=plan.get("offline", False), force=plan.get("force", False),
                               tune=plan.get("tune", "auto"), ignore_ram=plan.get("ignore_ram", False))
        console.print(f"Setze fort: {out}")
    else:
        if args.offline:
            offline_mod.enable()
        tasks, mode = select(all_tasks, args.suite)
        profile = detect(cfg, offline=args.offline)
        artists = filter_artists(artists_from_profile(profile), args.models)
        if args.models and not artists:
            console.print(f"[red]Kein Modell passt zu '{args.models}'.[/] `bench detect` zeigt die Namen.")
            return 1
        if any(a.kind == "gguf" for a in artists) and not (args.yes or ask_autostart()):
            artists = [a for a in artists if a.kind != "gguf"]
        if not artists:
            console.print("[red]Keine Künstler gefunden.[/] Modelle in ~/llm-bench/models ablegen oder einen Server starten.")
            return 1
        proto = cfg["protocol"]
        reps = args.repetitions or (proto["repetitions_full"] if mode == "full"
                                    else proto.get(f"repetitions_{mode}", proto["repetitions_quick"]))
        reasoning = args.reasoning or ("both" if mode == "full" else "off")
        settings = RunSettings(mode=mode, reasoning=reasoning, repetitions=reps, offline=args.offline,
                               force=args.force, ignore_ram=args.ignore_ram,
                               tune="off" if args.no_tune else ("force" if args.retune else cfg["tuning"]["mode"]))
        out = new_run_dir(rdir)
        (out / "profile.json").write_text(json.dumps(profile, indent=1, ensure_ascii=False), encoding="utf-8")
        plan = {"started": time.strftime("%Y-%m-%d %H:%M"), "suite": args.suite, "mode": mode,
                "reasoning": reasoning, "repetitions": reps, "offline": args.offline, "force": args.force,
                "ignore_ram": args.ignore_ram,
                "tune": settings.tune, "models": [a.name for a in artists], "tasks": [t.id for t in tasks],
                "protocol": {k: v for k, v in cfg["protocol"].items() if k != "system_prompt"},
                "system_prompt": cfg["protocol"]["system_prompt"], "finished": False, "atelier": __version__}
        (out / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
        console.print(f"Sitzung: {len(artists)} Künstler × {len(tasks)} Aufträge · Suite {args.suite} · "
                      f"{reps} Wdh. · Denken {reasoning}{' · OFFLINE' if args.offline else ''}")
        console.print(f"[dim]Ordner: {out}[/]")

    session = Session(cfg, profile, tasks, artists, settings, out, console)
    try:
        session.run()
    except KeyboardInterrupt:
        console.print("\n[yellow]Abgebrochen.[/] Fertige Versuche sind gespeichert. Weiter mit: bench run --resume")
        plan["offline_proof"] = offline_mod.report() if settings.offline else None
        (out / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
        return 130
    if any(t.grader_args.get("jury") for t in tasks) and not args.no_jury:
        from atelier.jury import run_jury

        session.progress(phase="jury", done=session._total, total=session._total)
        run_jury(out, cfg, profile, {t.id: t for t in tasks}, console, ignore_ram=settings.ignore_ram)
    plan["finished"] = True
    plan["finished_at"] = time.strftime("%Y-%m-%d %H:%M")
    if settings.offline:
        plan["offline_proof"] = offline_mod.report()
    (out / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    return finish_report([out], cfg, out / "report.html", open_browser=not args.no_open)


def finish_report(dirs: list[Path], cfg: dict, target: Path, open_browser: bool, lang: str | None = None) -> int:
    from atelier.report import write_report
    from atelier.summary import load_rows, write_csv

    from atelier.summary import latest_versions

    for d in dirs:
        if (d / "runs.jsonl").exists():
            write_csv(latest_versions(load_rows(d / "runs.jsonl"))[0], d / "summary.csv")
    write_report(dirs, cfg, target, lang)
    from atelier.report import default_lang

    other = "en" if (lang or default_lang(cfg)) == "de" else "de"
    console.print(f"[bold]Vernissage:[/] {target}  [dim](+ {target.stem}.{other}{target.suffix})[/]")
    if open_browser:
        webbrowser.open(target.resolve().as_uri())
    return 0


def cmd_report(args, cfg) -> int:
    rdir = results_dir(cfg)
    dirs = [Path(d) for d in args.runs] if args.runs else []
    if not dirs:
        cands = sorted((p for p in rdir.iterdir() if (p / "runs.jsonl").exists()), reverse=True) if rdir.is_dir() else []
        if not cands:
            console.print("[red]Keine Läufe gefunden.[/]")
            return 1
        dirs = [cands[0]]
    target = Path(args.output) if args.output else (dirs[0] / "report.html" if len(dirs) == 1 else rdir / "galerie.html")
    return finish_report(dirs, cfg, target, open_browser=not args.no_open, lang=args.lang)


def cmd_runs(args, cfg) -> int:
    from atelier import gallery

    runs = gallery.list_runs(results_dir(cfg), cfg, thumbs=args.thumbs)
    if args.json:
        print(json.dumps({"event": "runs", "runs": runs}, ensure_ascii=False))
        return 0
    table = Table(title="Sitzungen")
    for col in ("Ordner", "Tiefe", "Künstler", "Versuche", "Bericht"):
        table.add_column(col)
    for r in runs:
        arts = ", ".join(f"{e['model']}@{e['mode']} {e['score']:.0f}" if e["score"] is not None else e["model"]
                         for e in r["entries"]) or ("PC-Score" if r["kind"] == "score" else "–")
        table.add_row(r["name"], r["mode"] or "–", arts, str(r["attempts"]), "✓" if r["report"] else "")
    console.print(table)
    return 0


def cmd_duel(args, cfg) -> int:
    from atelier import duel
    from atelier.report import load_run

    rdir = results_dir(cfg)
    dirs = [Path(d) for d in args.runs]
    if not dirs:
        cands = sorted((p for p in rdir.iterdir() if (p / "runs.jsonl").exists()), reverse=True) if rdir.is_dir() else []
        dirs = cands[:1]
    if not dirs:
        console.print("[red]Keine Läufe gefunden.[/]")
        return 1
    runs = [load_run(d) for d in dirs]
    by_task = duel.candidates(runs)
    if not args.task:
        if args.json:
            print(json.dumps({t: sorted({f"{c['model']}@{c['mode']}" for c in cs}) for t, cs in by_task.items()},
                             ensure_ascii=False))
            return 0
        if not by_task:
            console.print("Kein Auftrag mit mindestens zwei Künstlern. Duelle brauchen Bild-Aufträge "
                          "(Suiten D, E, F) von zwei Modellen oder Denken an und aus.")
            return 1
        table = Table(title="Mögliche Duelle")
        table.add_column("Auftrag")
        table.add_column("Künstler (Modell@Denken)")
        for t, cs in sorted(by_task.items()):
            table.add_row(t, ", ".join(sorted({f"{c['model']}@{c['mode']}" for c in cs})))
        console.print(table)
        console.print("[dim]Beispiel: bench duel --task canvas.monster_feuer --models gptoss@on,gptoss@off[/]")
        return 0
    cs = by_task.get(args.task)
    if not cs:
        console.print(f"[red]Für '{args.task}' gibt es keine zwei Künstler.[/] `bench duel` zeigt, was geht.")
        return 1
    specs = [s.strip() for s in (args.models or "").split(",") if s.strip()]
    if not specs:
        specs = [f"{c['run']}:{c['model']}@{c['mode']}" for c in cs[:2]]
    try:
        sides = duel.pick(cs, specs)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        return 1
    lang = args.lang or duel.lang_default()
    from atelier.report.i18n import TASK_TITLES_EN
    title = sides[0]["row"].get("task_title") or args.task
    task = {"id": args.task, "title": TASK_TITLES_EN.get(args.task, title) if lang == "en" else title}
    target = Path(args.output) if args.output else dirs[0] / f"duel-{args.task}.html"
    target.write_text(duel.render_page(task, sides, blind=not args.names, lang=lang), encoding="utf-8")
    if args.json:
        print(json.dumps({"path": str(target.resolve())}))
    else:
        console.print(f"Duell: {target}")
    if not args.no_open:
        webbrowser.open(target.resolve().as_uri())
    return 0


def cmd_jury(args, cfg) -> int:
    from atelier.jury import run_jury
    from atelier.tasks import load_tasks

    rdir = results_dir(cfg)
    if args.run:
        out = Path(args.run)
    else:
        cands = sorted((p for p in rdir.iterdir() if (p / "runs.jsonl").exists()), reverse=True) if rdir.is_dir() else []
        if not cands:
            console.print("[red]Keine Läufe gefunden.[/]")
            return 1
        out = cands[0]
    profile = json.loads((out / "profile.json").read_text(encoding="utf-8"))
    tasks = {t.id: t for t in load_tasks(cfg["tasks"].get("extra_dirs"))}
    if args.provider == "codex":
        from atelier.jury import judge_with_codex, pending

        if json.loads((out / "plan.json").read_text(encoding="utf-8")).get("offline"):
            console.print("[red]Cloud-Jury ist für Offline-Läufe nicht erlaubt.[/]")
            return 1
        model = args.model or "gpt-6.2-sol"
        console.print(f"[yellow]Hinweis: Bilder und Auftragstexte gehen an Codex ({model}), also in die Cloud.[/]")
        n = judge_with_codex(out, pending(out, tasks, f"codex:{model}"), tasks, model, console)
    else:
        n = run_jury(out, cfg, profile, tasks, console, model_name=args.model, ignore_ram=args.ignore_ram)
    console.print(f"Jury: {n} Bilder bewertet")
    return finish_report([out], cfg, out / "report.html", open_browser=not args.no_open)


# -- tune -----------------------------------------------------------------------------------
def cmd_tune(args, cfg) -> int:
    from atelier.detect import detect
    from atelier.runner import artists_from_profile, filter_artists
    from atelier import tuning

    profile = detect(cfg)
    llama = profile["llama_cpp"]
    if not llama or not llama.get("bench"):
        console.print("[red]llama-bench nicht gefunden.[/]")
        return 1
    artists = [a for a in filter_artists(artists_from_profile(profile), args.model) if a.kind == "gguf"]
    if not artists:
        console.print(f"[red]Kein lokales GGUF-Modell passt zu '{args.model}'.[/]")
        return 1
    store = tuning.TuningStore()
    logs = data_dir() / "logs"
    total = (llama.get("devices") or [{}])[0].get("memory_total_mb")
    for a in artists:
        console.rule(a.name)
        res = tuning.tune(a.gguf, cfg, llama, logs, total, progress=lambda m: console.print(f"[dim]{m}[/]"))
        store.put(tuning.model_key(a.gguf, llama, profile["device_profile_hash"]), res)
        t = Table()
        for col in ("-lm", "-ncmoe", "KV", "GPU-Grenze", "Prompt t/s", "Antwort t/s", "Zug s", ""):
            t.add_column(col)
        keys = ("load_mode", "ncmoe", "kv", "heap_percent")
        for tr in res["trials"]:
            best = all(tr.get(k) == res["chosen"].get(k) for k in keys)
            t.add_row(tr["load_mode"], str(tr["ncmoe"]), tr.get("kv", "f16"),
                      f"{tr['heap_percent']} %" if tr.get("heap_percent") else "Standard",
                      f"{tr.get('pp_tps') or 0:.0f}" if tr.get("ok") else "–",
                      f"{tr.get('tg_tps') or 0:.1f}" if tr.get("ok") else "–",
                      f"{tr.get('turn_s'):.1f}" if tr.get("turn_s") else (tr.get("error") or "")[:40],
                      "[green]gewählt[/]" if best else "")
        console.print(t)
        for note in res.get("notes") or []:
            console.print(f"[yellow]{note}[/]")
        console.print(f"Gewählt: [bold]{tuning.describe(res)}[/]")
        console.print(f"[dim]Ziel: {res['objective']} · {res['seconds']} s[/]")
    return 0


# -- tasks / canvas / export ---------------------------------------------------------------
def cmd_tasks(args, cfg) -> int:
    from atelier.tasks import SUITES, load_tasks

    if args.new:
        target = Path(args.new)
        if target.exists():
            console.print(f"[red]{target} existiert schon.[/]")
            return 1
        target.write_text(TASK_TEMPLATE.replace("{id}", target.stem), encoding="utf-8")
        console.print(f"Vorlage angelegt: {target}\nOrdner in bench.toml eintragen: [tasks] extra_dirs = [\"{target.parent}\"]")
        return 0
    t = Table()
    for col in ("Suite", "Auftrag", "v", "Stufe", "quick", "braucht", "Prüfer", "Hash"):
        t.add_column(col)
    for task in load_tasks(cfg["tasks"].get("extra_dirs")):
        t.add_row(f"{task.suite} · {SUITES[task.suite]}", f"{task.id}\n[dim]{task.title}[/]", str(task.version),
                  {"easy": "leicht", "medium": "mittel", "hard": "schwer"}[task.level], "✓" if task.quick else "", ", ".join(task.needs) or "–", task.grader or task.kind, task.hash)
    console.print(t)
    return 0


TASK_TEMPLATE = '''id = "custom.{id}"
version = 1
suite = "B"
title = "Mein Auftrag"
quick = false
max_tokens = 1024
grader = "keywords"            # oder "file:mein_pruefer.py" mit grade(task, outcome) -> Grade
grader_args = { groups = [["beispiel"]] }
prompt = """
Hier steht der Auftrag an das Modell.
"""
'''


def cmd_canvas(args, cfg) -> int:
    from atelier.canvas.easel import serve_easel, state_file

    if args.where:  # for the app: where the live canvas state is written
        print(json.dumps({"event": "easel", "path": str(state_file())}))
        return 0
    return serve_easel(port=args.port, open_browser=not args.no_open)


def cmd_mcp(args, cfg) -> int:
    from atelier.canvas.mcp_server import main as mcp_main

    mcp_main(args.workdir)
    return 0


# -- models ---------------------------------------------------------------------------------
def memory_line(mem: dict) -> str:
    def g(mb):
        return f"{mb / 1024:.1f} GB" if mb else "?"
    line = f"Arbeitsspeicher: {g(mem['ram_total_mb'])} ({g(mem['ram_available_mb'])} frei)"
    if mem["unified"]:
        return line + " · Grafik nutzt den Arbeitsspeicher mit"
    return line + " · " + ", ".join(
        f"{x['name']}: {g(x['vram_total_mb'])} VRAM" + (f" ({g(x['vram_free_mb'])} frei)" if x.get("vram_free_mb") else "")
        for x in mem["gpus"])



STATUS_TEXT = {"ok": "[green]✓ Referenz[/]", "unverified": "[yellow]vorhanden, Hash ungeprüft[/]",
               "different": "[red]andere Datei[/]", "missing": "[dim]fehlt[/]"}
FIT_STYLE = {"ok": "green", "tight": "yellow", "too_big": "red", "unknown": "dim"}


def _gb(n: int) -> str:
    return f"{n / 2**30:.1f} GB" if n >= 2**30 else f"{n / 2**20:.0f} MB"


def _fit_cell(size: int, cfg: dict, table: int = 0) -> str:
    from atelier.models import FIT_TEXT, fit
    f = fit(size, cfg, cpu_tensor_bytes=table)
    return f"[{FIT_STYLE[f['level']]}]{FIT_TEXT[f['level']]}[/]"


def _jsonl(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def cmd_models(args, cfg) -> int:
    from atelier import hub, models

    action = args.models_cmd or "list"
    try:
        if action in ("list", "verify"):
            ref = models.reference_set()
            emit = _jsonl if args.json else (lambda e: console.print(f"[dim]Prüfe Hash: {e['file']} …[/]")
                                             if e["event"] == "hash" else None)
            rows = models.reference_status(cfg, verify=action == "verify", emit=emit,
                                           force=getattr(args, "all", False))
            if args.json:
                for r in rows:
                    r["fit"] = models.fit(r["size"], cfg, cpu_tensor_bytes=r["table"])
                _jsonl({"event": "reference", "version": ref["version"], "hash": ref["hash"], "models": rows,
                        "download_dir": str(models.download_dir(cfg)), "token": hub.token_status(),
                        "memory": models.pc_memory()})
                return 0
            t = Table(title=f"Referenz-Modelle (Liste v{ref['version']} · {ref['hash']})", title_justify="left")
            for col in ("ID", "Stufe", "Art", "Größe", "Passt", "Status", "Schnell"):
                t.add_column(col)
            for r in rows:
                t.add_row(r["id"], r["tier"], r["kind"], _gb(r["size"]), _fit_cell(r["size"], cfg, r["table"]),
                          STATUS_TEXT[r["status"]], "✓" if r["quick"] else "")
            console.print(t)
            console.print(memory_line(models.pc_memory()))
            if any(r["status"] == "unverified" for r in rows):
                console.print("[dim]`bench models verify` prüft vorhandene Dateien per SHA-256 (einmalig, dauert).[/]")
            console.print(f"[dim]Laden: bench models pull <ID> · Ziel: {models.download_dir(cfg)}[/]")
            return 0

        if action == "search":
            hits = hub.search(" ".join(args.query), limit=args.limit)
            if args.json:
                _jsonl({"event": "search", "results": hits})
                return 0
            t = Table(title=f"GGUF auf Hugging Face: {' '.join(args.query) or 'beliebteste'}", title_justify="left")
            for col in ("Repo", "Herkunft", "Downloads", "Likes", "Lizenz", "Stand", ""):
                t.add_column(col)
            for h in hits:
                t.add_row(h["repo"], {"official": "[green]Hersteller[/]", "verified": "[green]geprüft[/]"}.get((h["trust"] or {}).get("level"), "–"), f"{h['downloads']:,}".replace(",", "."), str(h["likes"]), h["license"] or "–",
                          h["updated"], "[red]gesperrt[/]" if h["gated"] else "")
            console.print(t)
            console.print("[dim]Dateien ansehen: bench models files <repo>[/]")
            return 0

        if action == "files":
            info = hub.repo_info(args.repo, args.revision)
            if args.json:
                d = info.to_dict()
                for f in d["files"]:
                    f["fit"] = models.fit(f["size"], cfg)
                _jsonl({"event": "files", **d})
                return 0
            t = Table(title=f"{info.repo} @ {info.revision[:10]} · Lizenz {info.license or '–'}"
                      + (" · [red]gesperrt[/]" if info.gated else ""), title_justify="left")
            for col in ("Datei", "Quant", "Teile", "Größe", "Passt", "Art"):
                t.add_column(col)
            for f in info.files:
                t.add_row(Path(f.name).name, f.quant or "–", str(len(f.parts)), _gb(f.size),
                          _fit_cell(f.size, cfg) if f.kind == "model" else "", f.kind)
            console.print(t)
            console.print(f"[dim]Laden: bench models pull {info.repo} --file <Quant oder Dateiname>[/]")
            return 0

        if action == "pull":
            return _models_pull(args, cfg)

        if action == "starter":
            found = models.starters(cfg)
            if args.json:
                _jsonl({"event": "starter", "models": found})
                return 0
            for m in found:
                console.print(f"{m['name']} · {_gb(m['size'])} · [dim]bench models pull {' '.join(m['args'])}[/]")
            if not found:
                console.print("Kein Modell aus unserer Liste passt auf diesen PC (Speicher oder Platz auf der Platte).")
            return 0

        if action == "logos":
            from atelier import logos
            got = logos.fetch() if args.fetch and not args.offline else logos.cached()
            if args.json:
                _jsonl({"event": "logos", "logos": got})
            else:
                console.print(f"{len(got)} von {len(logos.ORGS)} Firmenbildern auf diesem PC: {', '.join(got) or 'keine'}")
            return 0

        if action == "token":
            return _models_token(args)
    except hub.HubError as exc:
        if args.json:
            _jsonl({"event": "error", "message": str(exc)})
        else:
            console.print(f"[red]{exc}[/]")
        return 1
    except Exception as exc:  # network errors etc.
        import httpx
        if not isinstance(exc, httpx.HTTPError):
            raise
        msg = hub.tr("Netzwerkfehler", "Network error") + f": {exc}"
        _jsonl({"event": "error", "message": msg}) if args.json else console.print(f"[red]{msg}[/]")
        return 1
    return 2


def _models_token(args) -> int:
    """Optional Hugging Face token: set (prompt or stdin, never as argument), remove, show status."""
    import getpass

    from atelier import hub

    if args.remove:
        hub.delete_token()
    elif args.set:
        if sys.stdin.isatty() and not args.json:
            console.print("Token erstellen: huggingface.co/settings/tokens (Typ „Read“ reicht).")
            token = getpass.getpass("Token (Eingabe bleibt unsichtbar): ")
        else:
            token = sys.stdin.readline()
        hub.save_token(token)
    st = hub.token_status()
    if args.json:
        _jsonl({"event": "token", **st})
    elif st["set"]:
        where = "Umgebungsvariable HF_TOKEN" if st["source"] == "env" else str(hub.token_path())
        console.print(f"[green]Token aktiv[/] ({where}). Schnellere Downloads, gesperrte Repos nach Lizenz-Zustimmung.")
    else:
        console.print("Kein Token. Alles geht auch ohne; mit Token lädt Hugging Face schneller.\n"
                      "[dim]Setzen: bench models token --set[/]")
    if args.remove and st["source"] == "env" and not args.json:
        console.print("[yellow]HF_TOKEN ist noch als Umgebungsvariable gesetzt.[/]")
    return 0


def _models_pull(args, cfg) -> int:
    """Download one or more models one after the other, in this one process.

    The app hands over the whole queue at once: a queue driven by the window stalled on Windows
    as soon as the window lost focus (WebView2 throttles background pages).
    """
    import httpx

    from atelier import hub

    sources = args.source
    if args.file and len(sources) > 1:
        raise hub.HubError(hub.tr("--file geht nur mit einer Quelle", "--file works with one source only"))
    failed = 0
    for i, source in enumerate(sources):
        if args.json:
            _jsonl({"event": "item", "source": source, "index": i, "count": len(sources)})
        try:
            code = _models_pull_one(args, cfg, source)
        except (hub.HubError, httpx.HTTPError) as exc:
            if len(sources) == 1:
                raise
            msg = str(exc) if isinstance(exc, hub.HubError) else hub.tr("Netzwerkfehler", "Network error") + f": {exc}"
            _jsonl({"event": "error", "source": source, "message": msg}) if args.json \
                else console.print(f"[red]{source}: {msg}[/]")
            failed += 1
            continue
        if code == 130:
            return code
    return 1 if failed else 0


def _models_pull_one(args, cfg, source: str) -> int:
    from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn

    from atelier import models

    if args.json:
        try:
            rec = models.pull(cfg, source, args.file, args.revision, not args.no_mmproj,
                              emit=_jsonl, offline=args.offline)
        except models.Cancelled as exc:
            _jsonl({"event": "cancelled", "message": str(exc)})
            return 130
        _jsonl({"event": "result", "source": source, **rec})
        return 0

    with Progress(TextColumn("{task.description}"), BarColumn(), DownloadColumn(), TransferSpeedColumn(),
                  TimeRemainingColumn(), console=console) as bar:
        task = bar.add_task("Lade …", total=None)

        def emit(e: dict) -> None:
            if e["event"] == "start":
                bar.console.print(f"{e['repo']} @ {e['revision'][:10]} → {e['folder']}/ ({_gb(e['size'])})")
                bar.update(task, total=e["size"])
            elif e["event"] == "progress" and e.get("phase") == "download":
                bar.update(task, completed=e["done"], description=e["file"][:40])
            elif e["event"] == "progress" and e.get("phase") == "hash":
                bar.update(task, description=f"Prüfe {e['file'][:34]}")
            elif e["event"] == "done":
                bar.update(task, completed=bar.tasks[0].total)

        try:
            rec = models.pull(cfg, source, args.file, args.revision, not args.no_mmproj,
                              emit=emit, offline=args.offline)
        except (models.Cancelled, KeyboardInterrupt):
            console.print("[yellow]Abgebrochen. Erneut `bench models pull` setzt den Download fort.[/]")
            return 130
    for f in rec["files"]:
        console.print(f"[green]✓[/] {f['file']} · SHA-256 {f['sha256'][:12]}… geprüft")
    console.print(f"Gespeichert in {rec['folder']}" + (" · zählt zum PC-Score" if rec["reference"] else ""))
    console.print("[dim]Jetzt sichtbar in `bench detect`; schnellste Startoptionen: `bench tune <name>`.[/]")
    return 0


# -- other apps -----------------------------------------------------------------------------
def cmd_apps(args, cfg) -> int:
    from atelier import apps

    if args.close:
        res = apps.close_apps(args.close)
        if args.json:
            _jsonl({"event": "closed", "results": res})
        for r in [] if args.json else res:
            console.print(f"{'[green]✓[/]' if r['ok'] else '[red]✗[/]'} {r['name']}"
                          + (f" · {r['reason']}" if not r["ok"] else " · zum Schließen aufgefordert"))
        return 0
    found = apps.list_apps()
    if args.json:
        _jsonl({"event": "apps", "apps": found, "memory": __import__("atelier.models", fromlist=["x"]).pc_memory()})
        return 0
    if not found:
        console.print("Keine anderen großen Programme offen.")
        return 0
    t = Table(title="Andere Programme (vor einer Messung am besten schließen)", title_justify="left")
    for col in ("Programm", "Speicher", "Prozesse"):
        t.add_column(col)
    for a in found:
        t.add_row(a["name"], f"{a['rss_mb'] / 1024:.1f} GB" if a["rss_mb"] >= 1024 else f"{a['rss_mb']} MB",
                  str(len(a["pids"])))
    console.print(t)
    console.print("[dim]Schließen (sanft, Programme dürfen nach dem Speichern fragen): bench apps --close NAME …[/]")
    return 0


# -- llama.cpp ------------------------------------------------------------------------------
def cmd_llama(args, cfg) -> int:
    from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn

    from atelier import hub, llamacpp
    from atelier.detect import llama_cpp

    action = args.llama_cmd or "status"
    if action == "status":
        st = llamacpp.status()
        found = llama_cpp(cfg)
        st["active"] = {k: found.get(k) for k in ("server", "backend", "commit", "version", "managed", "devices")} \
            if found else None
        if args.json:
            _jsonl({"event": "llama", **st})
            return 0
        console.print(f"Fester Build: [bold]{st['tag']}[/] · empfohlen für {st['os']} {st['arch']}: "
                      f"[bold]{st['recommended'] or '–'}[/] (verfügbar: {', '.join(st['available']) or '–'})")
        for r in st["installed"]:
            console.print(f"  [green]✓[/] {r['tag']} {r['backend']} · {r['bin']}")
        a = st["active"]
        if a:
            gpu = ", ".join(f"{d['backend']}: {d['name']}" for d in a["devices"]) or "nur CPU"
            console.print(f"Aktiv: {'heruntergeladener Build' if a['managed'] else 'eigener Build'} "
                          f"{a['version'] or ''} · {gpu}")
        else:
            console.print("[yellow]Kein llama.cpp gefunden. Laden mit: bench llama install[/]")
        return 0
    if action == "remove":
        ok = llamacpp.remove(args.backend)
        console.print("Entfernt." if ok else "Nichts zu entfernen.")
        return 0

    # install
    if args.json:
        try:
            rec = llamacpp.install(args.backend, emit=_jsonl, offline=args.offline)
        except (hub.HubError, RuntimeError, OSError) as exc:
            _jsonl({"event": "error", "message": str(exc)})
            return 1
        _jsonl({"event": "result", **rec})
        return 0
    with Progress(TextColumn("{task.description}"), BarColumn(), DownloadColumn(), TransferSpeedColumn(),
                  TimeRemainingColumn(), console=console) as bar:
        task = bar.add_task("llama.cpp …", total=None)

        def emit(e: dict) -> None:
            if e["event"] == "start":
                bar.console.print(f"llama.cpp {e['tag']} ({e['backend']}) · {_gb(e['size'])}")
                bar.update(task, total=e["size"], description=e["file"][:40])
            elif e["event"] == "progress":
                bar.update(task, completed=e["done"])
            elif e["event"] == "unpack":
                bar.update(task, description="Entpacke …")

        try:
            rec = llamacpp.install(args.backend, emit=emit, offline=args.offline)
        except KeyboardInterrupt:
            console.print("[yellow]Abgebrochen. Erneut `bench llama install` setzt den Download fort.[/]")
            return 130
        except (hub.HubError, RuntimeError, OSError) as exc:
            console.print(f"[red]{exc}[/]")
            return 1
    console.print(f"[green]✓[/] llama.cpp {rec['tag']} ({rec['backend']}) · SHA-256 geprüft · {rec['bin']}")
    found = llama_cpp(cfg)
    if found and found.get("devices"):
        console.print("GPU: " + ", ".join(f"{d['backend']}: {d['name']}" for d in found["devices"]))
    elif found:
        console.print("[yellow]Keine GPU erkannt, llama.cpp rechnet auf der CPU. "
                      "Grafiktreiber mit Vulkan-Unterstützung installieren.[/]")
    return 0


# -- score ----------------------------------------------------------------------------------
TIER_STATUS = {"too_big": "passt nicht in den Speicher", "not_measured": "nicht gemessen (Modell fehlt)",
               "incomplete": "Messung unvollständig"}


def show_score(s: dict) -> None:
    t = Table(title="PC-Score (Punkte, höher = schneller)", title_justify="left")
    for col in ("Stufe", "Punkte", "Modelle (Punkte · Antwort t/s)"):
        t.add_column(col)
    for tier, v in s["tiers"].items():
        t.add_row(tier, f"[bold]{v['score']:.0f}[/]" if v["score"] else f"[dim]{TIER_STATUS.get(v['status'], '–')}[/]",
                  ", ".join(f"{mid} {m['score']:.0f} · {m['answer_tps']:.0f} t/s" if m["score"] else f"{mid} –"
                            for mid, m in s["models"].items() if m["tier"] == tier))
    console.print(t)
    own = {mid: m for mid, m in s["models"].items() if m["tier"] == "own"}
    if own:
        console.print("[bold]Eigene Modelle[/] [dim](gleiche Formel, zählen nicht zum Gesamt: andere PCs haben andere Dateien)[/]")
        for mid, m in own.items():
            console.print(f"  {mid}: " + (f"[bold]{m['score']:.0f}[/] · {m['answer_tps']:.0f} t/s" if m["score"] else "–"))
    if s["overall"]:
        extra = "" if s["complete"] else f" (unvollständig, fehlt: {', '.join(s['missing_tiers'])})"
        console.print(f"Gesamt: [bold]{s['overall']:.0f}[/]{extra}")
    else:
        console.print("[yellow]Noch kein Gesamt-Score (keine Stufe gemessen).[/]")
    if not s.get("comparable", True):
        console.print("[yellow]Nicht gewertet:[/] " + "; ".join(s.get("warnings") or []))
    for mid, why in (s.get("skipped") or {}).items():
        console.print(f"[dim]{mid}: {dict(missing='nicht geladen (bench models pull ' + mid + ')', too_big='passt nicht', error='Fehler, siehe logs/').get(why, why)}[/]")


def cmd_score(args, cfg) -> int:
    from atelier import score

    if args.last:
        s = score.latest(cfg)
        if args.json:
            _jsonl({"event": "score", **(s or {}), "empty": s is None})
        elif s:
            show_score(s)
        else:
            console.print("Noch kein PC-Score gemessen: bench score")
        return 0
    ids = [x.strip() for x in args.models.split(",")] if args.models else None

    def emit(e: dict) -> None:
        if args.json:
            _jsonl(e)
            return
        ev = e["event"]
        if ev == "model":
            console.print(f"[bold]{e['id']}[/] ({e['index'] + 1}/{e['count']}) · llama-bench …")
            for w in e["warnings"]:
                console.print(f"  [yellow]{w}[/]")
        elif ev == "result":
            console.print(f"  [cyan]⏱[/] {e['case']}: {e['tps']:.1f} t/s")
        elif ev == "model_error":
            console.print(f"  [red]✗ {e['message']}[/]")
        elif ev == "cooldown":
            console.print(f"[dim]Pause {e['seconds']} s[/]")
        elif ev == "hash":
            console.print(f"[dim]Prüfe {e['file']} …[/]")

    try:
        s = score.run(cfg, ids, quick=args.quick, emit=emit, cooldown_s=args.cooldown, own=args.own)
    except RuntimeError as exc:
        _jsonl({"event": "error", "message": str(exc)}) if args.json else console.print(f"[red]{exc}[/]")
        return 1
    if not args.json:
        show_score(s)
    return 0


def cmd_euler(args, cfg) -> int:
    from atelier.euler import studio

    return studio.serve(cfg)


def cmd_darwin(args, cfg) -> int:
    import httpx

    if args.use or not args.model:
        from atelier import darwin

        def emit(event: str, **data) -> None:
            if args.json:
                print(json.dumps({"event": event, **data}, ensure_ascii=False), flush=True)
            else:
                console.print(f"[bold]{event}[/] " + " · ".join(f"{k} {v}" for k, v in data.items() if v is not None and not isinstance(v, (list, dict))))
        if args.use:
            darwin.use(args.use)
            emit("used", name=args.use)
            return 0
        return darwin.compete(cfg, args.wish, emit)

    from atelier import darwin, hub, models, tuning
    from atelier.detect import detect
    from atelier.detect.gguf import GGUFError

    profile = detect(cfg)
    repo = args.model
    if "/" not in repo:
        local = next((g for g in profile.get("models") or [] if g.get("path") and g["name"].lower() == repo.lower()), None)
        ref = models.find_reference(repo)
        repo = (darwin.repo_of(local) if local else None) or (ref.repo if ref else None)
    try:
        if not repo:
            raise hub.HubError(hub.tr(f"Herkunft von '{args.model}' unbekannt. Bitte das Repo angeben: besitzer/name",
                                      f"Unknown origin of '{args.model}'. Give the repo: owner/name"))
        found = darwin.versions(repo, cfg=cfg)
    except (hub.HubError, httpx.HTTPError, GGUFError) as exc:
        if args.json and isinstance(exc, darwin.NoneReadable):  # an answer, not a failure: the app shows it instead of a download
            print(json.dumps({"event": "versions", "repo": repo, "versions": [], "blocked": str(exc)}, ensure_ascii=False))
            return 0
        if args.json:
            print(json.dumps({"event": "error", "message": str(exc)}, ensure_ascii=False))
        else:
            console.print(f"[red]{exc}[/]")
        return 1
    store, memory = tuning.TuningStore(), models.memory()
    known = darwin.measured_here(repo, profile, store) if profile.get("llama_cpp") else {}
    level, others = darwin.pace(profile, store, memory, any(v["moe"] for v in found)) if profile.get("llama_cpp") else (None, 0)
    rows = darwin.rank(found, cfg, memory, args.wish, known, level)
    best = rows[0] if rows and rows[0]["fits"] else None
    why = darwin.reason(best, rows) if best else hub.tr("Keine Version passt bequem auf diesen PC.", "No version fits this PC comfortably.")
    if args.json:
        print(json.dumps({"event": "versions", "repo": repo, "wish": args.wish, "best": best, "why": why, "versions": rows,
                          "total_mb": int(memory.get("ram_total_mb") or 0) + (0 if memory.get("unified") else sum(int(g.get("vram_total_mb") or 0) for g in memory.get("gpus") or [])),
                          "pace_from": others}, ensure_ascii=False))
        return 0
    words = {"none": "kaum", "small": "wenig", "clear": "deutlich", "heavy": "stark"}
    t = Table(title=f"{repo} · Wunsch: {args.wish}")
    for col in ("Version", "Größe", "Karte", "RAM", "Verlust", "Antwort t/s", ""):
        t.add_column(col)
    for r in rows:
        tps = "–" if not r["tps"] else f"{r['tps']:.1f}" + ("" if r["tps_source"] == "measured" else " (geschätzt)")
        t.add_row(r["quant"], f"{r['size'] / 1e9:.1f} GB", f"{r['card_mb'] / 1024:.1f}", f"{r['ram_mb'] / 1024:.1f}",
                  f"{words[r['grade']]} ({r['loss']:.2f})", tps, "[green]Wahl[/]" if r is best else "" if r["fits"] else "[dim]zu groß[/]")
    console.print(t)
    console.print(why)
    console.print("[dim]Verlust und Aufteilung sind aus den Dateiköpfen berechnet, nicht gemessen.[/]")
    return 0


def cmd_volta(args, cfg) -> int:
    from atelier.volta import studio

    if args.docs or args.read or args.link or args.git or args.commit:
        from atelier.volta import docs
        return docs.answer(args.project, args)
    if args.json:
        return studio.serve(cfg)
    if not args.text and sys.stdin.isatty() and sys.stdout.isatty():
        from atelier.volta import terminal
        return terminal.run(cfg, args.project, args.model, args.mode, args.think, args.resume)
    return studio.terminal(cfg, args.project, args.text, args.model, args.mode, args.think)


def cmd_shortcut(args, cfg) -> int:
    from atelier import shortcut

    _jsonl({"event": "shortcut", **shortcut.make()})
    return 0


def cmd_update(args, cfg) -> int:
    from atelier import update

    try:
        if args.check:
            e = update.latest(cfg, now=not args.json)
            _jsonl({"event": "update", **e}) if args.json else console.print(
                f"Neu: {e['version']} (hier: {e['now']}). Installieren: hokusai update" if e["new"] else f"{e['now']} · neueste Version: {e['version']}")
            return 0
        say = update.install()
    except update.UpdateError as exc:
        _jsonl({"event": "error", "message": str(exc)}) if args.json else console.print(f"[red]{exc}[/]")
        return 1
    _jsonl({"event": "updated", "message": say}) if args.json else console.print(say, markup=False)
    return 0


def cmd_serve(args, cfg) -> int:
    from atelier import serve
    from atelier.euler import studio as base

    base.emit = lambda *a, **k: None  # no JSON lines in the terminal
    if args.list:
        return serve.offer(cfg)
    if args.attached:
        return serve.attached(cfg, args.model or "", args.port, args.ctx, args.attached)
    return serve.run(cfg, args.model, args.port, args.ctx, lambda t: console.print(t, markup=False, highlight=False, soft_wrap=True))


def share_model(args, cfg) -> int:
    import time

    from atelier.euler import studio as base
    from atelier.serve import Server, Share
    from atelier.server import ServerError

    base.emit = lambda *a, **k: None  # no JSON lines in the terminal
    s, shared = Server(cfg, 0, once=True), None
    try:
        if not (model := args.model or s.best()):
            console.print("Kein Modell passt in den freien Speicher.")
            return 1
        console.print(f"Lade {model} …", markup=False)
        shared = Share(cfg, args.name, model, args.new_code)
        console.print(f"\n{model} ist geteilt. Code für den anderen PC:\n", markup=False)
        print(shared.code, flush=True)  # one line, also in a narrow window
        console.print("\nWer den Code hat, kann das Modell nutzen. Ende mit Strg+C.", markup=False)
        while shared.alive():
            time.sleep(0.5)
        console.print("Die Freigabe ist abgebrochen.")
        return 1
    except (base.Refused, ServerError) as exc:
        console.print(str(exc), markup=False)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        if shared:
            shared.stop()
        s.close()


def cmd_plugins(args, cfg) -> int:
    from atelier import plugins

    try:
        if args.do == "find":
            for p in plugins.offered():
                state = f"geladen ({p['here']})" if p["here"] else "" if p["works"] else "braucht ein anderes Hokusai"
                console.print(f"{p['name']} {p['version']} {state}\n  {p['about']}\n  {p['rights']}", markup=False, highlight=False)
        elif args.do in ("add", "remove") or args.do in ("on", "off", "share") and not args.name:
            if not args.name:
                console.print("Welches Plugin? Alle zeigt: bench plugins find", markup=False)
                return 1
            getattr(plugins, args.do)(args.name)
            console.print(f"Geladen. Einschalten mit: bench plugins on {args.name}" if args.do == "add" else "Entfernt, mit allen Angaben.", markup=False)
        elif args.do == "on":
            from getpass import getpass
            given = {}
            for f in next((p["fields"] for p in plugins.shown() if p["name"] == args.name), []):
                keep = " (leer: wie bisher)" if f["set"] else " (leer lassen geht)" if f["optional"] else ""
                given[f["key"]] = getpass(f"{f['label']}{keep}: ") if f["secret"] else input(f"{f['label']}{keep}, {f['hint']}: ") or f["value"]
            found = plugins.switch_on(args.name, given)
            console.print(f"Eingeschaltet. Modelle: {', '.join(m['id'] for m in found) or 'keine'}", markup=False)
        elif args.do == "share":
            return share_model(args, cfg)
        elif args.do == "off":
            plugins.switch_off(args.name)
            console.print("Ausgeschaltet.")
        elif not plugins.shown():
            console.print("Keine Plugins geladen. Alle zeigt: bench plugins find", markup=False)
        else:
            for p in plugins.shown():
                console.print(f"{'●' if p['on'] else '○'} {p['name']}: {p['about']}\n  {p['rights']}", markup=False, highlight=False)
        return 0
    except (plugins.PluginError, EOFError) as exc:
        console.print(str(exc) or "Abgebrochen.", markup=False)
        return 1


def cmd_later(name: str, milestone: str):
    def run(args, cfg) -> int:
        console.print(f"[yellow]`bench {name}` folgt in Meilenstein {milestone}.[/]")
        return 2
    return run


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bench", description="Hokusai Lab: lokale KI-Modelle und PC-Leistung im Test")
    p.add_argument("--config", help="Pfad zu bench.toml")
    p.add_argument("--version", action="version", version=f"Hokusai Lab {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("detect", help="Hardware, Server, Modelle, Agenten erkennen")
    d.add_argument("--offline", action="store_true")
    d.add_argument("--json", help="Profil als JSON speichern ('-' = nur JSON auf stdout)")
    d.set_defaults(fn=cmd_detect)

    t = sub.add_parser("tune", help="Schnellste Startoptionen für ein GGUF-Modell suchen")
    t.add_argument("model")
    t.set_defaults(fn=cmd_tune)

    r = sub.add_parser("run", help="Suiten ausführen")
    r.add_argument("--suite", default="quick", help="quick | standard | full | A,B,C | quick:A,E | standard:A,E")
    r.add_argument("--models", help="Komma-Liste, Teilstring reicht")
    r.add_argument("--reasoning", choices=["on", "off", "both"])
    r.add_argument("--repetitions", type=int)
    r.add_argument("--offline", action="store_true", help="nur localhost-Verbindungen")
    r.add_argument("--force", action="store_true", help="auch Aufträge mit fehlender Fähigkeit ausführen")
    r.add_argument("--resume", nargs="?", const=True, help="letzten (oder angegebenen) Lauf fortsetzen")
    r.add_argument("--agent", help="mitgebrachten Agenten testen (M4)")
    r.add_argument("--no-tune", action="store_true", help="kein Auto-Tuning, llama.cpp-Standard")
    r.add_argument("--no-jury", action="store_true", help="keine Jury-Bewertung der Bilder am Ende")
    r.add_argument("--ignore-ram", action="store_true",
                   help="Modell auch laden, wenn der freie RAM laut Prüfung nicht reicht (Risiko: Kernel beendet Programme)")
    r.add_argument("--retune", action="store_true", help="Tuning neu ausführen")
    r.add_argument("--yes", "-y", action="store_true", help="keine Rückfragen")
    r.add_argument("--no-open", action="store_true", help="Bericht nicht im Browser öffnen")
    r.set_defaults(fn=cmd_run)

    rp = sub.add_parser("report", help="Vernissage aus einem oder mehreren Läufen erzeugen")
    rp.add_argument("runs", nargs="*")
    rp.add_argument("--output", "-o")
    rp.add_argument("--no-open", action="store_true")
    rp.add_argument("--lang", choices=["de", "en"], help="Hauptsprache des Berichts (die andere liegt daneben)")
    rp.set_defaults(fn=cmd_report)

    ru = sub.add_parser("runs", help="Alle Sitzungen mit Künstlern, Punkten und besten Werken")
    ru.add_argument("--json", action="store_true", help="Maschinen-Ausgabe für die App")
    ru.add_argument("--thumbs", type=int, default=8, help="Bilder pro Sitzung (Standard 8)")
    ru.set_defaults(fn=cmd_runs)

    du = sub.add_parser("duel", help="Duell: zwei Künstler, gleicher Auftrag, nebeneinander abgespielt")
    du.add_argument("runs", nargs="*", help="Ergebnisordner (Standard: neuester Lauf); mehrere = PCs vergleichen")
    du.add_argument("--task", help="Auftrag; ohne: mögliche Duelle auflisten")
    du.add_argument("--models", help="zwei Künstler: modell[@on|@off], bei mehreren Ordnern N:modell")
    du.add_argument("--names", action="store_true", help="Namen gleich zeigen (Standard: blind bis zur Wahl)")
    du.add_argument("--output", "-o")
    du.add_argument("--no-open", action="store_true")
    du.add_argument("--lang", choices=["de", "en"])
    du.add_argument("--json", action="store_true", help="Maschinen-Ausgabe für die App")
    du.set_defaults(fn=cmd_duel)

    j = sub.add_parser("jury", help="Bilder eines Laufs von einem lokalen Bildmodell bewerten lassen")
    j.add_argument("run", nargs="?", help="Ergebnisordner (Standard: neuester Lauf)")
    j.add_argument("--provider", choices=["local", "codex"], default="local",
                   help="local: lokales Bildmodell (Standard) · codex: Codex CLI, Cloud")
    j.add_argument("--model", help="Jury-Modell (lokal: jury.model in bench.toml, sonst jury-qwen3-vl-8b; codex: gpt-6.2-sol)")
    j.add_argument("--ignore-ram", action="store_true")
    j.add_argument("--no-open", action="store_true")
    j.set_defaults(fn=cmd_jury)

    c = sub.add_parser("canvas", help="Live-Staffelei im Browser öffnen")
    c.add_argument("--port", type=int, default=7777)
    c.add_argument("--no-open", action="store_true")
    c.add_argument("--where", action="store_true", help="Pfad des Leinwand-Zustands ausgeben (JSON, für die App)")
    c.set_defaults(fn=cmd_canvas)

    m = sub.add_parser("mcp", help="Hokusai-MCP-Server (stdio) für Agenten starten")
    m.add_argument("--workdir", help="Ordner für Exporte")
    m.set_defaults(fn=cmd_mcp)

    tk = sub.add_parser("tasks", help="Aufträge auflisten oder Vorlage anlegen")
    tk.add_argument("--new", help="neue Auftragsdatei aus Vorlage, z. B. meine_aufgabe.toml")
    tk.set_defaults(fn=cmd_tasks)

    mo = sub.add_parser("models", help="Modelle: Referenz-Liste, Hugging-Face-Suche, Download")
    mo.add_argument("--json", action="store_true", help="Ausgabe als JSON-Zeilen (für die App)")
    msub = mo.add_subparsers(dest="models_cmd")
    msub.add_parser("list", help="Referenz-Modelle und ihr Stand auf diesem PC")
    mv = msub.add_parser("verify", help="Vorhandene Referenz-Dateien per SHA-256 prüfen")
    mv.add_argument("--all", action="store_true", help="alle Dateien neu prüfen, auch schon geprüfte")
    ms = msub.add_parser("search", help="GGUF-Repos auf Hugging Face suchen")
    ms.add_argument("query", nargs="*", help="leer = beliebteste GGUF-Modelle")
    ms.add_argument("--limit", type=int, default=20)
    mf = msub.add_parser("files", help="GGUF-Dateien eines Repos mit Größe und Ampel")
    mf.add_argument("repo")
    mf.add_argument("--revision", default="main")
    mp = msub.add_parser("pull", help="Referenz-Modell (ID) oder Repo herunterladen")
    mp.add_argument("source", nargs="+", help="Referenz-ID(s) (bench models list) oder besitzer/repo; mehrere nacheinander")
    mp.add_argument("--file", help="Quantisierung (z. B. Q4_K_M) oder Dateiname")
    mp.add_argument("--revision", default="main")
    mp.add_argument("--no-mmproj", action="store_true", help="Bild-Encoder (mmproj) nicht mitladen")
    mp.add_argument("--offline", action="store_true")
    msub.add_parser("starter", help="Das passende erste Modell für diesen PC")
    ml = msub.add_parser("logos", help="Firmenbilder für die Modell-Kacheln (von Hugging Face, einmal geladen)")
    ml.add_argument("--fetch", action="store_true", help="fehlende Bilder laden")
    ml.add_argument("--offline", action="store_true")
    mt = msub.add_parser("token", help="Optionalen Hugging-Face-Token setzen, entfernen oder anzeigen")
    mt_g = mt.add_mutually_exclusive_group()
    mt_g.add_argument("--set", action="store_true", help="Token eingeben (Abfrage oder stdin, nie als Argument)")
    mt_g.add_argument("--remove", action="store_true", help="gespeicherten Token löschen")
    mo.set_defaults(fn=cmd_models)

    ap = sub.add_parser("apps", help="Andere Programme anzeigen und auf Wunsch schließen (vor einer Messung)")
    ap.add_argument("--json", action="store_true", help="Ausgabe als JSON-Zeilen (für die App)")
    ap.add_argument("--close", nargs="+", metavar="NAME", help="diese Programme sanft schließen")
    ap.set_defaults(fn=cmd_apps)

    ll = sub.add_parser("llama", help="llama.cpp: festen Build herunterladen (Vulkan / Metal / CPU)")
    ll.add_argument("--json", action="store_true", help="Ausgabe als JSON-Zeilen (für die App)")
    lsub = ll.add_subparsers(dest="llama_cmd")
    lsub.add_parser("status", help="Welcher llama.cpp-Build ist da und aktiv")
    li = lsub.add_parser("install", help="Passenden Build laden und SHA-256 prüfen")
    li.add_argument("--backend", choices=["vulkan", "metal", "cpu"], help="Standard: GPU-Build für diesen PC")
    li.add_argument("--offline", action="store_true")
    lr = lsub.add_parser("remove", help="Heruntergeladenen Build löschen")
    lr.add_argument("--backend", choices=["vulkan", "metal", "cpu"], required=True)
    ll.set_defaults(fn=cmd_llama)

    sc = sub.add_parser("score", help="PC-Score mit den Referenz-Modellen messen")
    sc.add_argument("--quick", action="store_true", help="nur das Schnell-Set (ein Modell je Stufe)")
    sc.add_argument("--models", help="Referenz-IDs oder Namen eigener Modelle, Komma-Liste")
    sc.add_argument("--own", action="store_true", help="auch alle eigenen Modelle messen (getrennt ausgewiesen)")
    sc.add_argument("--last", action="store_true", help="letzten Score zeigen, nichts messen")
    sc.add_argument("--json", action="store_true", help="Ausgabe als JSON-Zeilen (für die App)")
    sc.add_argument("--cooldown", type=float, help=argparse.SUPPRESS)
    sc.set_defaults(fn=cmd_score)

    eu = sub.add_parser("euler", help="3D-Studio für die App: Befehle als JSON-Zeilen auf stdin, Ereignisse auf stdout")
    eu.set_defaults(fn=cmd_euler, json=True)

    da = sub.add_parser("darwin", help="Welche Quantisierung eines Modells passt am besten zu diesem PC (ohne Download)")
    da.add_argument("model", nargs="?", help="Hugging-Face-Repo (besitzer/name) oder Name eines lokalen Modells; ohne Angabe treten alle Modelle auf diesem PC an")
    da.add_argument("--use", metavar="NAME", help="dieses Modell in Volta vorauswählen")
    da.add_argument("--wish", choices=["fast", "balanced", "strong"], default="balanced", help="schnell, ausgewogen oder möglichst genau")
    da.add_argument("--json", action="store_true", help="Maschinen-Ausgabe für die App")
    da.set_defaults(fn=cmd_darwin)

    vo = sub.add_parser("volta", help="Agent: arbeitet in einem Projektordner mit einem lokalen Modell")
    vo.add_argument("project", nargs="?", default=".", help="Projektordner (Standard: dieser Ordner)")
    vo.add_argument("text", nargs="?", help="Auftrag; ohne Angabe fragt Volta danach")
    vo.add_argument("--model", help="Name des Modells (Standard: das beste, das in den Speicher passt)")
    vo.add_argument("--mode", choices=["ask", "edit", "auto", "plan"], default="ask", help="ask: vor jeder Änderung fragen · edit: Dateien ohne Nachfrage ändern · auto: auch Befehle, Rückfrage nur bei gefährlichen · plan: erst ein Plan, dann Teil für Teil")
    vo.add_argument("--think", choices=["off", "short", "long", "max"], default="short", help="Denken vor jedem Schritt: aus, kurz, lang oder max (lang und max sind deutlich langsamer)")
    vo.add_argument("--continue", dest="resume", action="store_true", help="das letzte Gespräch in diesem Ordner fortsetzen")
    vo.add_argument("--json", action="store_true", help="für die App: Befehle als JSON-Zeilen auf stdin, Ereignisse auf stdout")
    vo.add_argument("--docs", action="store_true", help="für die App: Markdown-Dateien des Projekts als JSON")
    vo.add_argument("--read", metavar="DATEI", help="für die App: eine Markdown-Datei mit ihren Bildern als JSON")
    vo.add_argument("--link", metavar="URL", help="für die App: Weblink im Browser öffnen")
    vo.add_argument("--git", choices=["state", "init"], help="für die App: Stand des Git-Verzeichnisses als JSON, init legt eines an")
    vo.add_argument("--commit", metavar="TEXT", help="für die App: die mit --file genannten Dateien committen")
    vo.add_argument("--file", action="append", metavar="DATEI", help="Datei für --commit, mehrfach möglich")
    vo.set_defaults(fn=cmd_volta)

    sc = sub.add_parser("shortcut", help="für die App: den Befehl hokusai einrichten")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(fn=cmd_shortcut)

    up = sub.add_parser("update", help="Neueste Version von GitHub installieren")
    up.add_argument("--check", action="store_true", help="nur nachsehen")
    up.add_argument("--json", action="store_true", help="für die App")
    up.set_defaults(fn=cmd_update)

    se = sub.add_parser("serve", help="Ein lokales Modell für Editoren und eigene Programme bereitstellen (OpenAI-kompatibel)")
    se.add_argument("model", nargs="?", help="Name des Modells (Standard: Darwins Wahl oder das beste, das passt)")
    se.add_argument("--port", type=int, default=11500)
    se.add_argument("--ctx", type=int, help="Kontext in Tokens (Standard: 32768)")
    se.add_argument("--list", action="store_true", help="für Volta auf einem anderen PC: die Modelle als JSON")
    se.add_argument("--attached", metavar="SPRACHE", choices=["de", "en"], help="für Volta auf einem anderen PC: endet mit der Verbindung")
    se.set_defaults(fn=cmd_serve)

    pl = sub.add_parser("plugins", help="Zusätze laden und einschalten, zum Beispiel ein Modell auf einem anderen PC")
    pl.add_argument("do", nargs="?", choices=["list", "find", "add", "on", "off", "share", "remove"], default="list")
    pl.add_argument("name", nargs="?")
    pl.add_argument("--model", help="bei share: welches Modell (Standard: das beste, das passt)")
    pl.add_argument("--new-code", action="store_true", help="bei share: neuer Code, der alte gilt dann nicht mehr")
    pl.set_defaults(fn=cmd_plugins)

    sub.add_parser("export", help="Lauf als .benchpack teilen (M3)").set_defaults(fn=cmd_later("export", "3"))
    sub.add_parser("merge", help="Ergebnisse zusammenführen (M3)").set_defaults(fn=cmd_later("merge", "3"))
    return p


def _on_sigterm(signum, frame) -> None:
    # Stop from the app (macOS/Linux) or `kill`: end like Ctrl+C, so finished attempts stay saved
    # and llama-server is stopped.
    raise KeyboardInterrupt


def hokusai(argv: list[str] | None = None) -> None:
    """The command `hokusai`: Volta in this folder. `hokusai darwin` and the other commands work as well."""
    argv = sys.argv[1:] if argv is None else argv
    known = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
    main(argv if argv and (argv[0] in known or argv[0] in ("-h", "--help", "--version", "--config")) else ["volta", *argv])


def main(argv: list[str] | None = None) -> None:
    import atexit
    import signal

    # Pipes on Windows default to cp1252: the banner and model answers would crash the CLI.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["hokusai"]:  # from the installed app, whose core has only one program
        return hokusai(argv[1:])

    from atelier.server import stop_all

    atexit.register(stop_all)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _on_sigterm)
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if args.cmd != "mcp":
        from atelier.power import stay_awake
        stay_awake()
    if args.cmd not in ("mcp",) and getattr(args, "json", None) not in (True, "-") and args.cmd != "volta" and not (args.cmd == "serve" and (args.list or args.attached)):
        banner()
    sys.exit(args.fn(args, cfg))
