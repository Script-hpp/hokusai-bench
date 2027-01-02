"""Darwin: which version (quantization) of a model fits this PC best, also when nobody has measured it here.

quantpeek reads from the file headers what every version contains. From that Darwin works out
- where the parts live: on the graphics card first what every token needs (attention, dense layers), then
  as many experts as fit, the rest in RAM. With unified memory there is one pool.
- the time per token: bytes read on the card and in RAM, each divided by the speed of that memory, plus a
  fixed part. One real measurement of any version of the model on this PC corrects the level.
- the expected loss of quality (`loss`, in units of the KL divergence quant.kld measures).
All of it is an estimate and is marked as one. The chosen version is measured by tuning.tune afterwards.
"""

from __future__ import annotations

import json
import math
import statistics
import threading
import time
from pathlib import Path
from typing import Any, Callable

from atelier import hub, llamacpp, models, quantpeek
from atelier.config import data_dir
from atelier.detect.gguf import GGUFError

# KL divergence per unit of noise. Measured 2026-12-24 with quant.kld's text, Qwen3.6 35B A3B against its
# Q4_K_XL: Q4_K_S 37, IQ4_XS 39, Q3_K_XL 30.
KLD_PER_NOISE = 35.0
# How many times slower may a version be to avoid a KL divergence of 1? As exponent: time * e^(weight * loss).
WISHES = {"fast": 1.5, "balanced": 4.0, "strong": 12.0}
# Rough speeds, only used for the ratio between two versions. Card and RAM: fitted to gpt-oss-20b on a GTX 1660 Super
# with DDR4 (2026-12-24, three splits, 46 to 54 ms per token, all within 1.5 ms).
UNIFIED_GBS, CARD_GBS, RAM_GBS, FIXED_MS = 100.0, 200.0, 28.0, 8.0
COMFORT = 0.9          # share of the memory a model may plan with, the rest is for other programs
CARD_EXTRA_MB = 2048   # context and working buffers on the card, llama.cpp's own margin included


def grade(loss: float) -> str:
    return "none" if loss < 0.02 else "small" if loss < 0.1 else "clear" if loss < 0.35 else "heavy"


def place(v: dict[str, Any], vram_mb: int) -> dict[str, float]:
    """Bytes on the card and in RAM, and how many of them are read per token."""
    core, experts = v["core_bytes"], v["expert_bytes"]
    if not vram_mb:
        return {"card": 0, "ram": core + experts + v["embed_bytes"], "card_read": 0, "ram_read": v["active_bytes"]}
    room = max(0.0, (vram_mb - CARD_EXTRA_MB) * 2**20)
    core_card = min(core, room)
    experts_card = min(experts, room - core_card)
    read = core_card + experts_card * v["expert_read"]
    return {"card": core_card + experts_card, "ram": core + experts - core_card - experts_card + v["embed_bytes"],
            "card_read": read, "ram_read": max(0.0, v["active_bytes"] - read)}


def token_ms(v: dict[str, Any], vram_mb: int) -> float:
    p = place(v, vram_mb)
    if not vram_mb:
        return FIXED_MS + p["ram_read"] / 1e6 / UNIFIED_GBS
    return FIXED_MS + p["card_read"] / 1e6 / CARD_GBS + p["ram_read"] / 1e6 / RAM_GBS


def rank(versions: list[dict[str, Any]], cfg: dict, memory: dict[str, Any], wish: str = "balanced",
         measured: dict[str, float] | None = None, pace_: float | None = None) -> list[dict[str, Any]]:
    """versions: quantpeek summaries with `quant` and `name`. measured: quant -> tokens per second on this PC.
    pace_: how this PC did with other models (see `pace`), used when no version of this one was measured.

    Best version first, then the others that fit, then those that do not."""
    vram = 0 if memory.get("unified") else sum(int(g.get("vram_free_mb") or g.get("vram_total_mb") or 0) for g in memory.get("gpus") or [])
    total = int(memory.get("ram_total_mb") or 0) + vram
    measured = measured or {}
    known = [measured[v["quant"]] * token_ms(v, vram) / 1000 for v in versions if measured.get(v["quant"])]
    level = sum(known) / len(known) if known else pace_
    out = []
    for v in versions:
        ms, loss = token_ms(v, vram), v["noise"] * KLD_PER_NOISE
        fit = models.fit(v["bytes"], cfg, total_mb=total, unified=not vram, cpu_tensor_bytes=v["cpu_bytes"])
        p = place(v, vram)
        out.append({"quant": v["quant"], "name": v["name"], "size": v["bytes"], "bits": round(v["bits"], 2),
                    "fits": bool(total) and fit["need_mb"] <= total * COMFORT, "need_mb": fit["need_mb"],
                    "card_mb": round(p["card"] / 2**20), "ram_mb": round(p["ram"] / 2**20),
                    "loss": round(loss, 4), "grade": grade(loss),
                    "tps": measured.get(v["quant"]) or (round(1000 / ms * level, 1) if level else None),
                    "tps_source": "measured" if measured.get(v["quant"]) else "estimate" if known else "similar" if level else None,
                    "cost": ms * math.exp(WISHES[wish] * loss)})
    # NVFP4 is made for NVIDIA cards. Elsewhere it runs, but we have no measurement of it, so the usual versions go first.
    nvidia = any(w in str(g.get("name") or "").lower() for g in memory.get("gpus") or [] for w in ("nvidia", "geforce", "rtx", "gtx", "quadro", "tesla"))
    odd = lambda r: "NVFP4" in str(r["quant"]).upper() and not nvidia and r["tps_source"] != "measured"  # noqa: E731
    return sorted(out, key=lambda r: (not r["fits"], odd(r), r["cost"]))


def short(r: dict[str, Any]) -> str:
    return str(r["quant"]).removeprefix("UD-")


def reason(best: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    """Why this one: compared with the next more precise version."""
    tr = hub.tr
    finer = [r for r in rows if r["loss"] < best["loss"]]
    if not finer:
        return tr("Genaueste Version, und sie passt.", "The most precise version, and it fits.")
    nxt = max(finer, key=lambda r: r["loss"])
    if not nxt["fits"]:
        return tr(f"Genaueste Version, die bequem passt. {short(nxt)} wäre zu groß.",
                  f"The most precise version that fits comfortably. {short(nxt)} would be too large.")
    return tr(f"{short(nxt)} wäre genauer, der Unterschied ist aber kleiner als der Verlust an Tempo.",
              f"{short(nxt)} would be more precise, but the gain is smaller than the speed it costs.")


def repo_of(model: dict[str, Any]) -> str | None:
    """Hugging Face repo a local model came from."""
    record = hub.read_source(Path(model["path"]).parent) or {}
    if record.get("repo"):
        return record["repo"]
    ref = next((m for m in models.all_references() if m.id == model.get("name") or m.file == Path(model["path"]).name), None)
    return ref.repo if ref else None


def measured_here(repo: str, profile: dict[str, Any], store: Any) -> dict[str, float]:
    """quant -> answer speed, from tunings of local versions of the same repo."""
    from atelier import tuning
    out = {}
    for g in profile.get("models") or []:
        if not g.get("path") or repo_of(g) != repo:
            continue
        t = store.get(tuning.model_key(g, profile["llama_cpp"], profile["device_profile_hash"]))
        tps = ((t or {}).get("chosen") or {}).get("tg_tps")
        if tps and g.get("quant"):
            out[g["quant"]] = round(tps, 1)
    return out


def pace(profile: dict[str, Any], store: Any, memory: dict[str, Any], moe: bool) -> tuple[float | None, int]:
    """Measured speed of the models on this PC compared with the formula, and how many models that comes from.
    Middle value of models of the same kind. On the laptop this was made on (2026-12-25, nine models) they lie
    between 1.12 and 1.37 (dense) and between 0.80 and 1.11 (experts), so about 20 percent around the middle."""
    from atelier import tuning
    vram = 0 if memory.get("unified") else sum(int(g.get("vram_free_mb") or g.get("vram_total_mb") or 0) for g in memory.get("gpus") or [])
    found: list[tuple[bool, float]] = []
    for g in profile.get("models") or []:
        if not g.get("path"):
            continue
        t = store.get(tuning.model_key(g, profile["llama_cpp"], profile["device_profile_hash"]))
        tps = ((t or {}).get("chosen") or {}).get("tg_tps")
        if not tps:
            continue
        try:
            v = quantpeek.peek_local([Path(p) for p in g.get("split_files") or [g["path"]]])
        except (OSError, GGUFError):
            continue
        found.append((v["moe"], tps * token_ms(v, vram) / 1000))
    levels = sorted([x for kind, x in found if kind == moe] or [x for _, x in found])
    return (statistics.median(levels) if levels else None), len(levels)


class NoneReadable(hub.HubError):
    """Every version of the repo has a format our engine cannot read."""


def versions(repo: str, c: Any = None, cfg: dict | None = None) -> list[dict[str, Any]]:
    """The versions our engine can read."""
    info = hub.repo_info(repo, c=c)
    files = [f for f in info.files if f.kind == "model" and (f.quant or "").upper() not in ("F32", "F16", "BF16")]
    # A revision never changes, so what was read once stays valid.
    store = data_dir() / "quantpeek" / f"{repo.replace('/', '--')}-{info.revision[:12]}-v2.json"
    try:
        peeked = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        peeked = {}
    missing = [f for f in files if f.name not in peeked]
    if missing:
        peeked.update(quantpeek.peek(repo, missing, info.revision, c))
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(peeked), encoding="utf-8")
    out = [{**peeked[f.name], "quant": f.quant or Path(f.name).stem, "name": f.name} for f in files if f.name in peeked]
    good = [v for v in out if not llamacpp.blocked(v.get("foreign_type"), cfg)]
    if out and not good:
        raise NoneReadable(llamacpp.blocked(out[0]["foreign_type"], cfg))
    return good


# -- the competition, played by the app (darwin.js) ------------------------------------------
# Events: probe · models {list} · measure {name} · measured {name, tps, on | error} · winner {name, reasons}
#         memory {used_mb, total_mb, cpu: busy share per core, one value for all, or empty} (every second)
#         versions {best, why, have, list | error} · tuning {name} · trial {done, ...} · result {...}
FLOOR = {"fast": 30.0, "balanced": 15.0, "strong": 5.0}   # tokens per second a model must reach
MOST = 6
Emit = Callable[..., None]


def choice_path() -> Path:
    return data_dir() / "darwin.json"


def chosen() -> str | None:
    """The model the user took over from Darwin."""
    try:
        return json.loads(choice_path().read_text(encoding="utf-8")).get("model")
    except (OSError, ValueError, AttributeError):
        return None


def use(name: str) -> None:
    choice_path().write_text(json.dumps({"model": name, "at": time.strftime("%Y-%m-%d")}), encoding="utf-8")


# Best first. The 3D building test (euler.studio.RANKED) gives the order, models it did not cover are placed by
# the tasks they share with a neighbour (data/model_tests.json): gpt-oss, phi-4 and Qwen3 1.7B.
ORDER = ("qwen4-35b", "qwen3.6-35b", "gemma4-26b", "qwen3.5-9b", "gptoss", "gpt-oss-20b", "qwen3-vl-8b", "lfm2.5-8b", "qwen3-4b", "phi-4-mini", "qwen3-1.7b")


def strength(name: str) -> int:
    """Place in our own tests, 0 is the best. Models we never tested come last."""
    return next((i for i, r in enumerate(ORDER) if name.lower().startswith(r)), len(ORDER))


def quality(names: list[str]) -> dict[str, dict[str, Any]]:
    """What our own tests say about these models: the tasks each one solved, and its place in the 3D building test."""
    from importlib import resources

    from atelier.euler.studio import RANKED
    known = json.loads(resources.files("atelier").joinpath("data", "model_tests.json").read_text(encoding="utf-8"))["models"]
    place = {n: next((i for i, r in enumerate(RANKED, 1) if n.lower().startswith(r)), None) for n in names}
    return {n: {"tasks": known.get(n) or {}, "place": place[n], "of": len(RANKED)} for n in names}


def contenders(found: list[dict[str, Any]], cfg: dict, memory: dict[str, Any], wish: str) -> list[dict[str, Any]]:
    """One version per model: the best one on this PC. Strongest models first."""
    from atelier import quant
    out = []
    usable = [g for g in found if g.get("path") and not g.get("blocked") and g.get("chat_template") and "embed" not in g["name"].lower() and not g["name"].startswith("jury-")]
    for members in quant.groups(usable).values():
        rows = []
        for g in members:
            try:
                rows.append({**quantpeek.peek_local([Path(p) for p in g.get("split_files") or [g["path"]]]), "quant": g.get("quant") or g["name"], "name": g["name"]})
            except (OSError, ValueError):
                continue
        ranked = [r for r in rank(rows, cfg, memory, wish) if r["fits"]]
        if ranked:
            out.append({**next(g for g in members if g["name"] == ranked[0]["name"]), "row": ranked[0]})
    return sorted(out, key=lambda g: (strength(g["name"]), -(g.get("params") or 0)))[:MOST]


def pick(speeds: dict[str, float], models_: list[dict[str, Any]], wish: str) -> tuple[str | None, dict[str, str]]:
    """The strongest model that is fast enough, and a reason for every model."""
    tr, ran = hub.tr, [g for g in models_ if speeds.get(g["name"])]
    if not ran:
        return None, {}
    quick = [g for g in ran if speeds[g["name"]] >= FLOOR[wish]]
    win = quick[0] if quick else max(ran, key=lambda g: speeds[g["name"]])
    why = {}
    for g in ran:
        n, tested = g["name"], strength(g["name"]) < strength("")
        if g is win:
            why[n] = tr("Der Stärkste, der schnell genug ist", "The strongest one that is fast enough") if quick else tr("Der Schnellste", "The fastest one")
        elif speeds[n] < FLOOR[wish]:
            why[n] = tr("Zu langsam für diesen Wunsch", "Too slow for what you want")
        elif not tested:
            why[n] = tr("Von uns noch nicht geprüft", "Not tested by us yet")
        elif speeds[n] < speeds[win["name"]]:
            why[n] = tr("Schwächer in unseren Tests, und langsamer", "Weaker in our tests, and slower")
        else:
            why[n] = tr("Schneller, aber schwächer in unseren Tests", "Faster, but weaker in our tests")
    return win["name"], why


def card_share(size: int, trial: dict[str, Any], vram_mb: int) -> int:
    """Estimated bytes on the card for a trial of the split search."""
    margin, block = trial.get("split") or (1024, 512)
    return int(max(0, min(size, (vram_mb - margin - (1500 if block > 512 else 700)) * 2**20)))


def compete(cfg: dict, wish: str, emit: Emit, offline: bool = False) -> int:
    """The whole competition. Meanwhile a second thread reports how full the memory is."""
    from atelier.tuning import system
    total, over, lock = models.memory().get("ram_total_mb") or 0, threading.Event(), threading.Lock()

    def say(event: str, **data: Any) -> None:
        with lock:   # one line at a time
            emit(event, **data)

    def watch() -> None:
        before = system.core_times()
        while not over.wait(1.0):
            free, now = system.mem_available_mb(), system.core_times()
            cpu = [round(max(0.0, min(1.0, 1 - (i - i0) / max(1, t - t0))), 2) for (t0, i0), (t, i) in zip(before, now)]
            before = now
            if free is not None and total:
                say("memory", used_mb=max(0, total - free), total_mb=total, cpu=cpu)
    threading.Thread(target=watch, daemon=True).start()
    try:
        return _compete(cfg, wish, say, offline)
    finally:
        over.set()


def memory_plan(model: dict[str, Any], cfg: dict, total_mb: int, others_mb: int) -> dict[str, Any]:
    """What lies in the memory while the model works. measured: taken from an earlier start of this file."""
    from atelier import memstore
    size = models.gpu_bytes(model) / 2**20
    known = memstore.measured_mb(model, cfg["server"]["ctx_size"])
    chat = max(0.0, known - size) if known else float(cfg["server"].get("overhead_mb", 2048))
    return {"total_mb": total_mb, "others_mb": others_mb, "model_mb": round(size), "chat_mb": round(chat),
            "disk_mb": round(int(model.get("cpu_tensor_bytes") or 0) / 2**20), "measured": bool(known)}


def _compete(cfg: dict, wish: str, emit: Emit, offline: bool) -> int:
    import httpx

    from atelier import tuning
    from atelier.detect import detect
    from atelier.detect.gguf import GGUFError
    from atelier.runner import ram_need_mb
    from atelier.speed import llama_bench
    from atelier.tuning import system

    tr = hub.tr
    profile, memory, cores = detect(cfg), models.memory(), system.cpu_cores()
    total = int(memory.get("ram_total_mb") or 0)
    others = max(0, total - (system.mem_available_mb() or total))   # before any model is loaded
    llama = profile.get("llama_cpp") or {}
    vram = 0 if memory.get("unified") else sum(int(g.get("vram_free_mb") or g.get("vram_total_mb") or 0) for g in memory.get("gpus") or [])
    vram_total = 0 if memory.get("unified") else sum(int(g.get("vram_total_mb") or 0) for g in memory.get("gpus") or [])
    device = (llama.get("devices") or [{}])[0]
    emit("probe", laptop=bool((profile.get("power") or {}).get("battery")), ram_mb=memory.get("ram_total_mb"), vram_mb=vram_total,
         gpu=device.get("name"), cpu=(profile.get("hardware") or {}).get("cpu"), cores=cores.get("logical"), fast_cores=cores.get("performance"))
    if not llama.get("bench"):
        emit("error", message=tr("llama.cpp fehlt. Bitte zuerst installieren (Seite My PC).", "llama.cpp is missing. Install it first on the My PC page."))
        return 1
    field = contenders(profile.get("models") or [], cfg, memory, wish)
    if not field:
        bad = [g for g in profile.get("models") or [] if g.get("blocked")]
        if bad and len(bad) == len(profile["models"]):
            emit("error", message=bad[0]["blocked"])
            return 1
        emit("error", message=tr("Kein Modell auf diesem PC passt in den Speicher.", "No model on this PC fits into its memory. Get a smaller one on the Models page."))
        return 1
    store, logs = tuning.TuningStore(), data_dir() / "logs"
    key = {g["name"]: tuning.model_key(g, llama, profile["device_profile_hash"]) for g in field}
    emit("models", list=[{"name": g["name"], "size": g["file_size"], "quant": g.get("quant")} for g in field])
    speeds: dict[str, float] = {}
    for g in field:
        name = g["name"]
        old = store.get(key[name])
        old = None if old and tuning.stale(old, llama, g) else old
        emit("measure", name=name)
        if old and (old.get("chosen") or {}).get("tg_tps"):
            speeds[name] = old["chosen"]["tg_tps"]
            emit("measured", name=name, tps=round(speeds[name], 1), on=str(old.get("created") or "")[:10])
            continue
        need = ram_need_mb(g, False, cfg) - float(cfg["tuning"].get("ram_reserve_mb", 1536))
        free = (system.mem_available_mb() or 0) + vram
        if need > free:
            emit("measured", name=name, tps=None, error=tr(f"Braucht {need / 1024:.0f} GB, frei sind {free / 1024:.0f}", f"Needs {need / 1024:.0f} GB, {free / 1024:.0f} GB are free now"))
            continue
        try:
            res = llama_bench(llama["bench"], g, cfg, [], prompt_tokens=512, gen_tokens=64, depths=[0], reps=1, log_path=logs / f"darwin-{name}.log", timeout_s=240)
            speeds[name] = next(r["tps"] for r in res if r["kind"] == "tg")
            emit("measured", name=name, tps=round(speeds[name], 1), on=None)
        except Exception as exc:  # noqa: BLE001 - one model that does not run must not end the competition
            emit("measured", name=name, tps=None, error=tr("Lief nicht", "Did not run"), detail=str(exc)[:200])
    win, why = pick(speeds, field, wish)
    if not win:
        emit("error", message=tr("Kein Modell lief. Schließe andere Programme und versuche es noch einmal.", "No model could run. Close other programs and try again."))
        return 1
    emit("winner", name=win, reasons=why)
    best = next(g for g in field if g["name"] == win)

    # Other versions of the winner, also those that are not on this PC.
    repo, better = repo_of(best), None
    try:
        if offline or not repo:
            raise hub.HubError(tr("Ohne Internet oder ohne bekannte Herkunft sind andere Versionen nicht zu sehen.", "Other versions are only visible with internet and a known source."))
        known = {**measured_here(repo, profile, store), str(best.get("quant")): round(speeds[win], 1)}
        rows = rank(versions(repo, cfg=cfg), cfg, memory, wish, known)
        top = next((r for r in rows if r["fits"]), None)
        have = next((r for r in rows if r["quant"] == best.get("quant")), None)
        here = {g.get("quant") for g in profile.get("models") or [] if g.get("path") and repo_of(g) == repo}
        # Another download must be worth it: one that is only a hair better is not.
        if top and (not have or top["cost"] < have["cost"] * 0.9):
            better = top
        emit("versions", repo=repo, have=best.get("quant"), better=better and better["quant"], why=reason(better or have or top, rows) if rows else "",
             list=[{**r, "here": r["quant"] in here} for r in rows])
    except (hub.HubError, httpx.HTTPError, GGUFError) as exc:
        emit("versions", error=str(exc), list=[])

    done = store.get(key[win])
    done = None if done and tuning.stale(done, llama, best) else done
    size = models.gpu_bytes(best)

    def trial(t: dict[str, Any], over: bool) -> None:
        extra = {"card": card_share(size, t, vram), "rest": size - card_share(size, t, vram)} if t.get("split") else {}
        emit("trial", done=over, **extra, **{k: t.get(k) for k in ("load_mode", "ncmoe", "kv", "heap_percent", "threads", "split", "ok", "pp_tps", "tg_tps", "turn_s")})
    emit("tuning", name=win, size=size, on=str((done or {}).get("created") or "")[:10] or None, memory=memory_plan(best, cfg, total, others))
    if done:
        for t in done.get("trials") or []:
            trial(t, True)
    else:
        try:
            done = tuning.tune(best, cfg, llama, logs, device.get("memory_total_mb"), on_trial=trial)
            store.put(key[win], done)
        except RuntimeError:
            done = tuning.default_flags(best)
    plan = memory_plan(best, cfg, total, others)
    c, trials = done.get("chosen") or {}, [t for t in done.get("trials") or [] if t.get("turn_s")]
    emit("result", uses_mb=plan["model_mb"] + plan["chat_mb"], name=win, size=best["file_size"], quant=best.get("quant"), tps=round(c.get("tg_tps") or speeds[win], 1), pp=round(c.get("pp_tps") or 0) or None,
         chosen=c or None, first_turn=trials[0]["turn_s"] if trials else None, turn=min((t["turn_s"] for t in trials), default=None),
         card=card_share(size, c, vram) if c.get("split") else None, better=better, repo=repo, quality=quality(list(speeds)),
         other=next(({"name": g["name"], "size": g["file_size"], "tps": round(speeds[g["name"]], 1)} for g in sorted(field, key=lambda g: g["file_size"]) if g["name"] in speeds and g["file_size"] < best["file_size"] / 2), None))
    return 0
