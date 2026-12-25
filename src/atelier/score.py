"""PC score: how fast this PC runs the reference models, on an absolute scale (no reference device).

Protocol (version below): every reference model that is present with the right SHA-256 runs
llama-bench with the same fixed settings on every PC (no tuning, so the numbers stay comparable):
prompt 512 tokens and answer 128 tokens, each with an empty context and with 4096 tokens already in
the context, 3 repetitions, llama-bench's own warm-up run, 20 s pause between models.

Points per model = 10 × geometric mean of four speeds: answer t/s (empty and full context) and
reading t/s ÷ 10 (empty and full context). Reading is about ten times faster than answering, the
division keeps both equally important. Example: 30 t/s answer and 300 t/s reading → 300 points.
Points per size class = geometric mean of its models. Overall = geometric mean of the classes XS–L;
it is only "complete" when all four were measured. Missing classes are reported as missing
(or "does not fit"), never as 0.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable

from atelier import models as models_mod
from atelier import speed
from atelier.config import expand
from atelier.detect import detect, state_snapshot

PROTOCOL = {"version": 2, "prompt_tokens": 512, "gen_tokens": 128, "depths": [0, 4096], "reps": 3,
            "ngl": 99, "flash_attn": True}
CASES = ["pp512@d0", "tg128@d0", "pp512@d4096", "tg128@d4096"]
SCORED_TIERS = ("XS", "S", "M", "L")  # XL needs 64 GB, most PCs cannot run it
PP_FACTOR = 10.0

Emit = Callable[[dict[str, Any]], None]


def _geomean(values: list[float]) -> float | None:
    values = [v for v in values if v and v > 0]
    return math.exp(sum(math.log(v) for v in values) / len(values)) if values else None


def model_points(cases: dict[str, float]) -> float | None:
    vals = [cases[c] / (PP_FACTOR if c.startswith("pp") else 1.0) for c in CASES if cases.get(c)]
    if len(vals) < len(CASES):
        return None
    g = _geomean(vals)
    return round(10 * g) if g else None


def compute(results: dict[str, dict[str, float]], skipped: dict[str, str]) -> dict[str, Any]:
    """Points from measured t/s per model and case.

    results: {model_id: {case: tps}} · skipped: {model_id: reason}
    Models outside the reference set (own downloads) get points with the same formula, tier "own".
    They are shown, but never enter the class or overall score: other PCs use different files.
    """
    ref = {m.id: m for m in models_mod.reference_set()["models"]}
    per_model: dict[str, Any] = {}
    for mid, cases in results.items():
        pts = model_points(cases)
        per_model[mid] = {"tier": ref[mid].tier if mid in ref else "own", "reference": mid in ref,
                          "tps": cases, "score": pts,
                          "answer_tps": cases.get("tg128@d0"), "read_tps": cases.get("pp512@d0"),
                          "note": None if pts else "incomplete measurement"}
    tiers: dict[str, Any] = {}
    for tier in models_mod.TIERS:
        ids = [m.id for m in ref.values() if m.tier == tier]
        scores = [per_model[i]["score"] for i in ids if i in per_model and per_model[i]["score"]]
        if scores:
            tiers[tier] = {"score": round(_geomean(scores)), "models": len(scores), "status": "measured"}
        elif any(i in per_model for i in ids):
            tiers[tier] = {"score": None, "status": "incomplete"}
        elif any(skipped.get(i) == "too_big" for i in ids):
            tiers[tier] = {"score": None, "status": "too_big"}
        else:
            tiers[tier] = {"score": None, "status": "not_measured"}
    scored = [tiers[t]["score"] for t in SCORED_TIERS if tiers[t]["score"]]
    missing = [t for t in SCORED_TIERS if not tiers[t]["score"]]
    return {
        "protocol": PROTOCOL["version"],
        "overall": round(_geomean(scored)) if scored else None,
        "complete": not missing,
        "missing_tiers": missing,
        "tiers": tiers,
        "models": per_model,
        "skipped": skipped,
    }


def run(cfg: dict, ids: list[str] | None = None, quick: bool = False, emit: Emit = lambda e: None,
        out_dir: Path | None = None, cooldown_s: float | None = None, own: bool = False) -> dict[str, Any]:
    """own: also measure every other local GGUF model (e.g. from Hugging Face), shown apart."""
    """Measure, write runs.jsonl and score.json into out_dir, return the summary."""
    from atelier.runner import RunLog, new_run_dir

    profile = detect(cfg)
    llama = profile.get("llama_cpp") or {}
    if not llama.get("bench"):
        raise RuntimeError("llama-bench not found (llama.cpp)")
    emit({"event": "verify"})
    status = {r["id"]: r for r in models_mod.reference_status(cfg, verify=True, emit=emit)}
    todo, skipped = [], {}
    for m in models_mod.reference_set()["models"]:
        if ids and m.id not in ids or (quick and not m.quick and not ids):
            continue
        row = status[m.id]
        if row["status"] != "ok":
            skipped[m.id] = "missing"
        elif models_mod.fit(m.size, cfg)["level"] == "too_big":
            skipped[m.id] = "too_big"
        else:
            todo.append((m, row["path"]))

    # Own models: named in ids but not in the reference set, or all of them with own=True.
    # A file with a reference name but other content ("different") counts as an own model.
    # So does the working model of the starter set: it is not part of the PC score.
    work = {m.id for m in models_mod.reference_set()["work"]}
    ref_paths = {str(Path(r["path"]).resolve()) for i, r in status.items()
                 if i not in work and r.get("path") and r["status"] in ("ok", "unverified")}
    ref_ids = {m.id for m in models_mod.all_references()} - work
    for g in profile.get("models") or []:
        if str(Path(g["path"]).resolve()) in ref_paths or g["name"] in ref_ids:
            continue
        if not (own or (ids and g["name"] in ids)):
            continue
        if models_mod.fit(int(g.get("file_size") or 0), cfg,
                          cpu_tensor_bytes=int(g.get("cpu_tensor_bytes") or 0))["level"] == "too_big":
            skipped[g["name"]] = "too_big"
            continue
        todo.append((models_mod.RefModel(id=g["name"], tier="own", kind="own", repo="", revision="",
                                         file=Path(g["path"]).name, sha256="", size=int(g.get("file_size") or 0),
                                         license=""), g["path"]))

    out = out_dir or new_run_dir(expand(cfg["paths"]["results_dir"]).resolve())
    (out / "logs").mkdir(parents=True, exist_ok=True)
    (out / "profile.json").write_text(json.dumps(profile, indent=1, ensure_ascii=False), encoding="utf-8")
    log = RunLog(out / "runs.jsonl")
    cooldown = cfg["protocol"]["cooldown_s"] if cooldown_s is None else cooldown_s
    emit({"event": "plan", "models": [m.id for m, _ in todo], "skipped": skipped, "folder": out.name})

    results: dict[str, dict[str, float]] = {}
    states = []
    for i, (m, path) in enumerate(todo):
        if i and cooldown:
            emit({"event": "cooldown", "seconds": cooldown})
            time.sleep(cooldown)
        state = state_snapshot(cfg)
        states.append(state)
        emit({"event": "model", "id": m.id, "index": i, "count": len(todo), "warnings": state["warnings"]})
        base_row = {
            "run_id": out.name, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "task_id": "score.llama_bench", "task_version": PROTOCOL["version"], "suite": "PC",
            "task_title": "PC score (llama-bench, fixed settings)",
            "model": m.id, "provider": "llama.cpp", "quant": None,
            "reference": m.id if m.tier != "own" else None, "sha256": m.sha256 or None,
            "server_flags": f"-ngl {PROTOCOL['ngl']} -fa 1", "device_profile_hash": profile["device_profile_hash"],
            "on_ac_power": state.get("on_ac_power"), "comparable": state["comparable"] and not any(
                "Download" in w for w in state["warnings"]),
            "measured_by": "llama-bench", "llama_build": llama.get("commit"),
        }
        try:
            res = speed.llama_bench(llama["bench"], {"path": path}, {**cfg, "server": {**cfg["server"], "ngl": PROTOCOL["ngl"], "flash_attn": "on"}},
                                    [], PROTOCOL["prompt_tokens"], PROTOCOL["gen_tokens"], PROTOCOL["depths"],
                                    PROTOCOL["reps"], out / "logs" / f"score-{m.id}.log")
        except Exception as exc:  # noqa: BLE001 - reported, the next model still runs
            log.write({**base_row, "attempt_key": f"{m.id}|score|all", "case": "all", "status": "error",
                       "grader_details": str(exc)[:300]})
            skipped[m.id] = "error"
            emit({"event": "model_error", "id": m.id, "message": str(exc)[:300]})
            continue
        results[m.id] = {}
        for r in res:
            log.write({**base_row, "attempt_key": f"{m.id}|score|{r['case']}", "case": r["case"], "status": "ok",
                       "prefill_tps" if r["kind"] == "pp" else "decode_tps": r["tps"], "tps_stddev": r["tps_stddev"],
                       "attempt": f"{r['reps']} reps"})
            results[m.id][r["case"]] = r["tps"]
            emit({"event": "result", "id": m.id, "case": r["case"], "tps": r["tps"]})

    summary = compute(results, skipped)
    summary.update(
        created=time.strftime("%Y-%m-%dT%H:%M:%S"),
        comparable=all(s["comparable"] for s in states) and not any(
            "Download" in w for s in states for w in s["warnings"]),
        warnings=sorted({w for s in states for w in s["warnings"]}),
        device={"model": profile["hardware"].get("device_model"), "cpu": profile["hardware"].get("cpu"),
                "ram_gb": profile["hardware"].get("ram_gb"),
                "gpu": (llama.get("devices") or [{}])[0].get("name"), "backend": llama.get("backend")},
        reference_list=models_mod.reference_set()["version"],
    )
    (out / "score.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    emit({"event": "score", **summary, "folder": out.name})
    return summary


def latest(cfg: dict) -> dict[str, Any] | None:
    """Newest PC score with reference results, plus the newest points of each own model.

    A run that measured only own models must not hide the last real PC score.
    """
    root = expand(cfg["paths"]["results_dir"]).resolve()
    main: dict[str, Any] | None = None
    own: dict[str, Any] = {}
    for d in sorted(root.glob("*/score.json"), reverse=True):
        try:
            data = json.loads(d.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("protocol") != PROTOCOL["version"]:
            continue
        for mid, m in data["models"].items():
            if m.get("tier") == "own" and mid not in own:
                own[mid] = {**m, "folder": d.parent.name}
        if main is None and any(m.get("tier") != "own" for m in data["models"].values()):
            main = {**data, "folder": d.parent.name}
    if main is None and not own:
        return None
    if main is None:
        main = {**compute({}, {}), "folder": None}
    main["models"] = {**{k: v for k, v in main["models"].items() if v.get("tier") != "own"}, **own}
    return main
