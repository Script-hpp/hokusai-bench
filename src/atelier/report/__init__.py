"""The Vernissage: a self-contained HTML gallery of one or more runs (no internet needed)."""

from __future__ import annotations

import base64
import json
from html import escape
from pathlib import Path
from typing import Any

from atelier import summary
from atelier.quant import PPL_PLAUSIBLE_MAX
from atelier.report.notes import collect as collect_notes, known, motion
from atelier.report.i18n import lang, set_lang, t, task_title
from atelier.report.style import CSS
from atelier.tasks import SUITES
from atelier.tuning import alternatives, describe as describe_tuning

DEVICE_KEYS = ("device_model", "cpu", "ram_gb")


def fmt(v: Any, nd: int = 1, unit: str = "") -> str:
    if v is None:
        return "–"
    if isinstance(v, (int, float)):
        s = f"{v:,.{nd}f}".replace(",", " ")
        if lang() == "de":
            s = s.replace(".", ",")
        return s + (f" {unit}" if unit else "")
    return escape(str(v))


def quant_cell(quant: Any) -> str:
    """The quantisation of a model; says so honestly when the run does not know it."""
    return escape(known(quant))


def pm(mean: Any, sd: Any, nd: int = 1) -> str:
    if mean is None:
        return "–"
    return fmt(mean, nd) + (f' <span class="sd">± {fmt(sd, nd)}</span>' if sd is not None else "")


def memory_line(mem: dict[str, Any] | None) -> str:
    """Where the model sat while it worked: layers on the GPU, model and KV cache per side."""
    if not mem:
        return ""
    gb = lambda mb: fmt((mb or 0) / 1024, 1) + " GB"
    parts = []
    if mem.get("layers_total"):
        parts.append(t("{g}/{n} Schichten auf der GPU", g=mem.get("layers_gpu", "?"), n=mem["layers_total"]))
    for side, label in (("gpu", "GPU"), ("cpu", "RAM")):
        items = [t(name) + " " + gb(mem[f"{key}_{side}_mb"]) for key, name in (("model", "Modell"), ("kv", "KV-Cache"))
                 if (mem.get(f"{key}_{side}_mb") or 0) >= 50]
        if items:
            parts.append(f"{label}: " + " + ".join(items))
    return " · ".join(parts)


def split_warning(mem: dict[str, Any] | None) -> str:
    if not (mem and mem.get("split")):
        return ""
    return t("Passt nicht ganz in den GPU-Speicher: {g} von {n} Schichten auf der GPU, der Rest läuft aus dem RAM. "
             "Darum laufen die Aufträge langsamer, als wenn alles auf der GPU läge.",
             g=mem.get("layers_gpu", "?"), n=mem.get("layers_total", "?"))


def load_run(run_dir: Path) -> dict[str, Any]:
    profile = json.loads((run_dir / "profile.json").read_text(encoding="utf-8"))
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8")) if (run_dir / "plan.json").exists() else {}
    artists = json.loads((run_dir / "artists.json").read_text(encoding="utf-8")) if (run_dir / "artists.json").exists() else {}
    rows = summary.load_rows(run_dir / "runs.jsonl") if (run_dir / "runs.jsonl").exists() else []
    rows, hidden = summary.latest_versions(rows)
    from atelier.jury import load_verdicts
    verdicts = load_verdicts(run_dir)
    for r in rows:
        if r.get("attempt_key") in verdicts:
            r["jury"] = verdicts[r["attempt_key"]]
    hw = profile.get("hardware", {})
    label = f"{hw.get('device_model') or 'Gerät'} · {profile.get('device_profile_hash', '')[:6]}"
    for r in rows:
        r["device_label"] = label
    return {"dir": run_dir, "profile": profile, "plan": plan, "artists": artists, "rows": rows, "label": label,
            "hidden_old_versions": hidden}


def _quant_section(rows: list[dict[str, Any]], models: list[dict[str, Any]]) -> str:
    """Quantization comparison: one table per model, versions from most precise to smallest."""
    q = [r for r in rows if r.get("task_id") == "quant.kld"]
    if not q:
        return ""
    quality = {e["model"]: e.get("suite_scores", {}).get("B") for e in models}
    speed = {e["model"]: e.get("decode_tps") for e in models}
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in q:
        groups.setdefault(r.get("quant_group") or r["model"], []).append(r)
    out = ['<section><h2>' + t("Quantisierung") + "</h2><p class='muted small'>"
           + t("Gleiches Modell, verschiedene Versionen. KLD misst, wie stark die Wahrscheinlichkeiten für das "
               "nächste Wort von der genauesten Version abweichen (0 = gleich, kleiner ist besser). Gemessen mit "
               "llama-perplexity auf einem festen Text (Kafka, „Die Verwandlung“, {n} Tokens).",
               n=q[0].get("tokens") or "?") + "</p>"]
    for key, grp in groups.items():
        grp.sort(key=lambda r: (not r.get("quant_is_reference"), r.get("kld") if r.get("kld") is not None else 9e9))
        title = key.split("|")[-1] if "|" in key else key
        out.append(f"<h3>{escape(title)}</h3><div class='tablewrap'><table><thead><tr>"
                   + "".join(f"<th>{t(h)}</th>" for h in ("Künstler", "Quantisierung", "Größe GB", "KLD",
                                                        "gleiches Top-Token", "PPL", "Qualität", "Antwort t/s"))
                   + "</tr></thead><tbody>")
        for r in grp:
            if r["status"] != "ok":
                out.append(f"<tr><td>{escape(r['model'])}</td><td>{quant_cell(r.get('quant'))}</td>"
                           f"<td colspan='6' class='det'>{escape(str(r.get('grader_details') or ''))[:160]}</td></tr>")
                continue
            ref = " " + t("(Referenz)") if r.get("quant_is_reference") else ""
            size = (r.get("file_size") or 0) / 1e9
            ppl = r.get("ppl")  # judged here too: older runs have no ppl_reliable field
            ppl_cell = (t("nicht verlässlich ({ppl})", ppl=fmt(ppl, 0))
                        if ppl is not None and ppl > PPL_PLAUSIBLE_MAX else fmt(ppl, 2))
            out.append(f"<tr><td>{escape(r['model'])}{ref}</td><td>{quant_cell(r.get('quant'))}</td>"
                       f"<td>{fmt(size)}</td><td>{fmt(r.get('kld'), 4) if r.get('kld') is not None else '–'}</td>"
                       f"<td>{fmt(r.get('same_top'))} %</td><td>{ppl_cell}</td>"
                       f"<td>{fmt(quality.get(r['model']), 0) if quality.get(r['model']) is not None else '–'}</td>"
                       f"<td>{fmt(speed.get(r['model'])) if speed.get(r['model']) else '–'}</td></tr>")
        out.append("</tbody></table></div>")
    out.append("</section>")
    return "".join(out)


def _work(run_dir: Path, row: dict[str, Any]) -> str | None:
    """Picture of a work: the animated GIF for animations (Suite D), else the PNG."""
    gif = (row.get("artifacts") or {}).get("gif")
    if gif and (run_dir / gif).exists():
        return "data:image/gif;base64," + base64.b64encode((run_dir / gif).read_bytes()).decode()
    return _img(run_dir, row.get("artifact"))


def _img(run_dir: Path, rel: str | None) -> str | None:
    if not rel:
        return None
    path = run_dir / rel
    if path.suffix != ".png":  # older runs stored the SVG source here; its PNG sits next to it
        path = path.with_suffix(".png")
    if not path.exists():
        return None
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def bar_chart(title: str, items: list[tuple[str, float | None, str]], unit: str) -> str:
    """Horizontal single-series bars with a hover title per bar."""
    vals = [v for _, v, _ in items if v]
    if not vals:
        return ""
    vmax = max(vals)
    row_h, label_w, bar_w = 26, 260, 420
    h = row_h * len(items) + 10
    parts = [f'<figure class="chart"><figcaption>{escape(title)}</figcaption>'
             f'<svg viewBox="0 0 {label_w + bar_w + 90} {h}" role="img" aria-label="{escape(title)}">']
    for i, (name, v, note) in enumerate(items):
        y = 6 + i * row_h
        parts.append(f'<text x="{label_w - 8}" y="{y + 14}" class="lbl" text-anchor="end">{escape(name)}</text>')
        if v:
            w = max(3, bar_w * v / vmax)
            parts.append(f'<g class="bar"><title>{escape(name)}: {fmt(v)} {unit}{" · " + escape(note) if note else ""}</title>'
                         f'<rect x="{label_w}" y="{y + 2}" width="{w:.1f}" height="16" rx="3"/>'
                         f'<rect x="{label_w}" y="{y - 3}" width="{bar_w + 80}" height="{row_h}" class="hit"/></g>'
                         f'<text x="{label_w + w + 6}" y="{y + 14}" class="val">{fmt(v)}</text>')
        else:
            parts.append(f'<text x="{label_w + 4}" y="{y + 14}" class="val muted">{t("nicht gemessen")}</text>')
    parts.append("</svg></figure>")
    return "".join(parts)


def _plate(entry: dict[str, Any]) -> str:
    """The 'Werkschild' below each artist's frame."""
    sc = entry["suite_scores"]
    lines = [
        f'<div><span>Prompt</span><b>{fmt(entry["prefill_tps"], 0, "t/s")}</b></div>',
        f'<div><span>{t("Antwort")}</span><b>{fmt(entry["decode_tps"], 1, "t/s")}</b></div>',
    ]
    for s in "BCDEF":
        if s in sc:
            val = t("nicht unterstützt") if sc[s] is None else fmt(sc[s], 0)
            lines.append(f'<div><span>{s} · {t(SUITES[s])}</span><b>{val}</b></div>')
    if entry.get("project_score") and entry["project_score"].get("score") is not None:
        lines.append(f'<div><span>{t("Projekt-Score")}</span><b>{fmt(entry["project_score"]["score"], 0)}</b></div>')
    return '<div class="plate">' + "".join(lines) + "</div>"


def _work_name(row: dict[str, Any]) -> str:
    """The creature's name from the submit note ("Ignis, Feuer-Typ. …" -> "Ignis")."""
    note = (row.get("submitted_note") or "").strip()
    for sep in (",", " – ", " - ", ".", ":", "("):
        note = note.split(sep)[0]
    return note.strip()[:24]


def _works_table(runs: list[dict[str, Any]], rows: list[dict[str, Any]], models: list[dict[str, Any]],
                 multi_device: bool) -> str:
    cols = [(e["device"], e["model"], e["reasoning"]) for e in models]
    cols = list(dict.fromkeys(cols))
    task_ids = sorted({r["task_id"] for r in rows if r.get("artifact") or r.get("kind") == "mcp"
                       or r["task_id"].startswith("canvas.")})
    status_text = {"timeout": t("Zeitlimit"), "error": t("Fehler"), "unsupported": t("nicht unterstützt")}
    head = "".join(f"<th>{escape(m)}" + (f"<br><span class='sd'>{escape(d)}</span>" if multi_device else "")
                   + "</th>" for d, m, _ in cols)
    out = ['<section><h2>' + t("Werke") + '</h2><div class="tablewrap"><table class="works' + (" single" if len(cols) == 1 else "") + '"><thead><tr>'
           f"<th>{t('Auftrag')}</th>{head}</tr></thead><tbody>"]
    for tid in task_ids:
        title = task_title(tid, next((r["task_title"] for r in rows if r["task_id"] == tid), tid))
        cells = []
        for dev, model, reasoning in cols:
            cand = [r for r in rows if r["task_id"] == tid and r["model"] == model and r["device_label"] == dev
                    and (r.get("reasoning") or "-") == reasoning]
            if not cand:
                cells.append("<td class='muted'>–</td>")
                continue
            r = max(cand, key=lambda r: r.get("score") or -1)
            run = next((x for x in runs if x["label"] == dev), runs[0])
            src = _work(run["dir"], r)
            img = (f'<img src="{src}" alt="{escape(tid)}" width="128" height="128">' if src
                   else f"<div class='noimg'>{t('kein Bild')}</div>")
            if r.get("status") != "ok":
                line = f"<span class='bad'>{status_text.get(r.get('status'), r.get('status'))}</span>"
            else:
                mark = (f"<span class='good'>{t('bestanden')}</span>" if r.get("passed")
                        else f"<span class='bad'>{t('nicht bestanden')}</span>")
                line = f"<b>{fmt(r.get('score'), 0)} {t('P.')}</b> · {mark}"
            j = r.get("jury") or {}
            jury = (f"<div class='jury' title='{escape(j.get('begruendung', ''))}'>Jury {j['punkte']}/10"
                    f"{' · ' + t('eigenes Werk') if j.get('self_judged') else ''}"
                    f"<br><span class='sd'>{escape(j.get('jury_model', ''))}{' · Cloud' if j.get('cloud') else ''}</span></div>"
                    if j.get("status") == "ok" else "")
            name = _work_name(r)
            cells.append(f"<td title='{escape(str(r.get('grader_details') or ''))}'>{img}"
                         + (f"<div class='wname'>{escape(name)}</div>" if name else "")
                         + f"<div>{line}</div>{jury}</td>")
        out.append(f"<tr><th class='task'>{escape(title)}</th>{''.join(cells)}</tr>")
    out.append("</tbody></table></div><p class='hint'>" + t(
        "Punkte: automatischer Prüfer (Regeln und Motiv). "
        "Jury: Schätzung eines Bildmodells (lokal oder Cloud, steht dabei), zählt nicht zu den Punkten. "
        "Maus über ein Bild zeigt die Einzelwertung.") + "</p></section>")
    return "".join(out)


def _ranking(models: list[dict[str, Any]], multi_device: bool) -> str:
    def suite(s: str):
        def cell(e: dict[str, Any]) -> str | None:
            sc = e["suite_scores"]
            if s not in sc:
                return None
            if sc[s] is None:
                return f"<span class='muted'>{t('nicht unterstützt')}</span>"
            extra = ""
            if e["unsupported"].get(s):
                why = t("nicht unterstützt: {x}", x=", ".join(e["unsupported"][s]))
                extra = f' <span class="sd" title="{escape(why)}">*</span>'
            return f"{fmt(sc[s], 0)}{extra}"
        return cell

    def num(key: str, nd: int = 1):
        return lambda e: fmt(e.get(key), nd) if e.get(key) is not None else None

    columns = [
        ("Prompt t/s", num("prefill_tps", 0)), (t("Antwort t/s"), num("decode_tps")),
        ("Prompt t/s @8K", num("prefill_tps_8k", 0)), (t("Antwort t/s @8K"), num("decode_tps_8k")),
        ("TTFT s", num("ttft_s", 2)), (t("B · Qualität"), suite("B")), (t("C · Tool-Use"), suite("C")),
        (t("D · Pixel-Art"), suite("D")), (t("E · 3D-Szenen"), suite("E")), (t("F · Vektor-Design"), suite("F")),
        (t("Punkte/min"), num("points_per_minute")),
        (t("Projekt"), lambda e: fmt((e.get("project_score") or {}).get("score"), 0)
         if (e.get("project_score") or {}).get("score") is not None else None),
    ]
    columns = [(h, f) for h, f in columns if any(f(e) is not None for e in models)]
    order = sorted(models, key=lambda e: -sum(v or 0 for v in e["suite_scores"].values()))
    out = ['<section><h2>' + t("Rangliste") + '</h2><div class="tablewrap"><table><thead><tr>'
           + (f"<th>{t('Gerät')}</th>" if multi_device else "") + f"<th>{t('Künstler')}</th><th>{t('Denken')}</th>"
           + "".join(f"<th>{h}</th>" for h, _ in columns) + "</tr></thead><tbody>"]
    for e in order:
        out.append("<tr>" + (f"<td>{escape(e['device'])}</td>" if multi_device else "")
                   + f"<td><b>{escape(e['model'])}</b>{' <span class=warn>⚠</span>' if e['not_comparable'] else ''}</td>"
                   f"<td>{escape(t(e['reasoning']))}</td>"
                   + "".join(f"<td>{f(e) if f(e) is not None else '–'}</td>" for _, f in columns) + "</tr>")
    out.append("</tbody></table></div><p class='hint'>" + t(
        "Leere Spalten sind ausgeblendet. * = einzelne Aufträge "
        "nicht unterstützt, nicht als 0 gewertet. Punkte/min: alle Punkte geteilt durch die gebrauchte Zeit.")
        + "</p></section>")
    return "".join(out)


AREA_HELP = {
    "A": "Wie schnell der Künstler liest und antwortet (feste Skala: 2→64 Tokens/s Antwort, 50→3200 Tokens/s Prompt).",
    "B": "Logik, JSON, Code mit versteckten Tests, langer Kontext, Bilder verstehen.",
    "C": "Werkzeuge richtig aufrufen: einzeln, in Ketten, parallel, nach Fehlern, und nur wenn nötig.",
    "D": "Zeichnen auf der Leinwand über MCP: Regeln und erkennbares Motiv.",
    "E": "3D-Szenen aus Grundformen über MCP: verlangte Objekte, Beziehungen (gestapelt, darauf), nichts schwebt.",
    "F": "Icons und Logos als SVG: gültig, sicher, wenige Farben, Auftrag erfüllt, lesbar bei 32 px.",
}


def _cell_style(score: float | None) -> str:
    """Accent color, stronger for higher scores. Built from theme tokens, so it works light and dark."""
    if score is None:
        return ""
    pct = round(8 + 0.72 * max(0.0, min(100.0, score)))
    ink = "var(--accent-ink)" if pct >= 55 else "var(--ink)"
    return f"background:color-mix(in srgb,var(--accent) {pct}%,var(--surface));color:{ink}"


def _best_work(rows: list[dict[str, Any]], e: dict[str, Any]) -> dict[str, Any] | None:
    works = [r for r in rows if r["model"] == e["model"] and r["device_label"] == e["device"]
             and r.get("artifact") and (r.get("reasoning") or "-") == e["reasoning"]]
    return max(works, key=lambda r: ((r.get("jury") or {}).get("punkte", -1), r.get("score") or 0), default=None)


TIE_POINTS = 5  # closer than this counts as level: a few points are within the spread of repeated runs


def _headline(models: list[dict[str, Any]], multi_device: bool) -> str:
    """The answer first. Falls back to a neutral title when the scores do not support one."""
    neutral = t("Gemeinsame Galerie") if multi_device else t("Vernissage")
    ranked = sorted((e for e in models if e["atelier"]["score"] is not None), key=lambda e: -e["atelier"]["score"])
    if not ranked or len({e["model"] for e in ranked}) != len(ranked):  # same model twice: a name is no answer
        return neutral
    first = ranked[0]
    if len(ranked) == 1:
        return t("{a} erreicht {s} von 100 Punkten", a=first["model"], s=f"{first['atelier']['score']:.0f}")
    if len({tuple(e["atelier"]["tested"]) for e in ranked}) > 1 or any(e.get("not_comparable") for e in ranked):
        return neutral
    level = [e["model"] for e in ranked if first["atelier"]["score"] - e["atelier"]["score"] < TIE_POINTS]
    if len(level) > 3:
        return t("{n} Künstler liegen fast gleichauf", n=len(level))
    if len(level) > 1:
        return t("{a} und {b} liegen fast gleichauf", a=", ".join(level[:-1]), b=level[-1])
    return t("{a} liegt vorn", a=first["model"])


def _score_cards(runs: list[dict[str, Any]], rows: list[dict[str, Any]], models: list[dict[str, Any]],
                 multi_device: bool) -> str:
    order = sorted(models, key=lambda e: -(e["atelier"]["score"] or -1))
    tested_sets = {tuple(e["atelier"]["tested"]) for e in order}
    out = ['<section><h2>' + t("Gesamtwertung") + '</h2><p class="lead">'
           + t("Ein Wert pro Künstler von 0 bis 100, gemittelt aus den getesteten Bereichen. "
               "Ein Klick auf die Zeile zeigt, woraus er besteht.")
           + f' <a href="#score-erklaert">{t("Wie entsteht der Score?")}</a></p>']
    if len(tested_sets) > 1:
        out.append('<p class="caution">' + t("Nicht alle Künstler wurden in denselben Bereichen getestet. "
                   "Die Gesamtwerte sind dann nur bedingt vergleichbar; achte auf die Balken.") + '</p>')
    out.append('<div class="cards">')
    for rank, e in enumerate(order, 1):
        a = e["atelier"]
        bars = []
        for key, name in summary.AREAS:
            name = t(name)
            v = a["areas"].get(key)
            if v is None:
                bars.append(f'<div class="abar"><span class="bl">{name}</span><span class="bt muted">{t("nicht getestet")}</span></div>')
            else:
                bars.append(f'<div class="abar" title="{escape(t(AREA_HELP[key]))}"><span class="bl">{name}</span>'
                            f'<span class="track"><span class="fill" style="width:{v:.0f}%"></span></span>'
                            f'<span class="bv">{v:.0f}</span></div>')
        facts = []
        if e.get("decode_tps"):
            facts.append(t("Antwort {v} t/s", v=fmt(e['decode_tps'])))
        if e.get("tasks_total"):
            facts.append(t("{p}/{n} Aufträge bestanden", p=e['tasks_passed'], n=e['tasks_total']))
        if e.get("errors"):
            facts.append(t("{n} Fehler", n=e['errors']))
        if e.get("timeouts"):
            facts.append(t("{n} Zeitlimit", n=e['timeouts']))
        if len(a["tested"]) < len(summary.AREAS):
            facts.append(t("Basis: {n} von {m} Bereichen", n=len(a['tested']), m=len(summary.AREAS)))
        best = _best_work(rows, e)
        thumb = '<span class="cardimg none"></span>'
        if best:
            run = next((x for x in runs if x["label"] == e["device"]), runs[0])
            src = _work(run["dir"], best)
            if src:
                best = t("bestes Werk")
                thumb = f'<img class="cardimg" src="{src}" alt="{best}" width="72" height="72">'
        score_txt = "–" if a["score"] is None else f"{a['score']:.0f}"
        if a["score"] is not None and len(a["tested"]) < 2:  # one area is not enough for an overall tier
            tier_html = (f'<span class="tier prelim" title="{escape(t("Stufe beruht nur auf einem Bereich"))}">'
                         f'{escape(t(a["tier"]))} · {t("vorläufig")}</span>')
        else:
            tier_html = f'<span class="tier">{escape(t(a["tier"]))}</span>'
        dev = f'<div class="sd">{escape(e["device"])}</div>' if multi_device else ""
        think = f' · {t("Denken")} {escape(t(e["reasoning"]))}' if e["reasoning"] not in ("-",) else ""
        warn = f'<div class="caution small">{t("teils im Akkubetrieb gemessen")}</div>' if e.get("not_comparable") else ""
        e_run = next((x for x in runs if x["label"] == e["device"]), runs[0])
        mem = (e_run["artists"].get(e["model"]) or {}).get("memory")
        if split_warning(mem):
            warn += f'<div class="caution small" title="{escape(memory_line(mem))}">{escape(split_warning(mem))}</div>'
        out.append(
            f'<details class="card"{" open" if rank == 1 else ""}><summary>{thumb}'
            f'<span class="who"><b>{escape(e["model"])}</b><span class="sd">{quant_cell(e.get("quant"))}{think}</span>{dev}</span>'
            f'<span class="track"><span class="fill" style="width:{a["score"] or 0:.0f}%"></span></span>'
            f'<span class="scoreline"><span class="big">{score_txt}</span>{tier_html}</span></summary>'
            f'<div class="parts"><div class="bars">{"".join(bars)}</div>'
            f'<div class="facts">{" · ".join(facts)}</div></div>{warn}</details>')
    out.append("</div></section>")
    return "".join(out)


def _task_matrix(rows: list[dict[str, Any]], models: list[dict[str, Any]], multi_device: bool) -> str:
    cols = list(dict.fromkeys((e["device"], e["model"], e["reasoning"]) for e in models))
    graded = [r for r in rows if r["suite"] in "BCDEF"]
    if not graded:
        return ""
    head = "".join(f"<th>{escape(m)}" + (f"<br><span class='sd'>{escape(d)}</span>" if multi_device else "")
                   + "</th>" for d, m, _ in cols)
    out = ['<section><h2>' + t("Alle Aufträge im Überblick") + '</h2><p class="lead">'
           + t("Punkte pro Auftrag (0–100). Kräftigere Farbe heißt mehr Punkte. ✓ bestanden. "
               "Maus über eine Zelle zeigt die Einzelwertung.") + '</p>'
           f'<div class="tablewrap"><table class="matrix"><thead><tr><th>{t("Auftrag")}</th>{head}</tr></thead><tbody>']
    names = dict(summary.AREAS)
    for key in "BCDEF":
        tids = sorted({r["task_id"] for r in graded if r["suite"] == key})
        if not tids:
            continue
        out.append(f"<tr class='area'><th colspan='{len(cols) + 1}'>{t(names[key])} "
                   f"<span class='sd'>{escape(t(AREA_HELP[key]))}</span></th></tr>")
        for tid in tids:
            title = task_title(tid, next((r["task_title"] for r in graded if r["task_id"] == tid), tid))
            cells = []
            for dev, model, reasoning in cols:
                rs = [r for r in graded if r["task_id"] == tid and r["model"] == model and r["device_label"] == dev
                      and (r.get("reasoning") or "-") == reasoning]
                if not rs:
                    cells.append("<td class='muted'>–</td>")
                    continue
                st = {r["status"] for r in rs}
                if st == {"unsupported"}:
                    cells.append(f"<td class='muted' title='{t('Fähigkeit fehlt, zählt nicht als 0')}'>{t('n. u.')}</td>")
                    continue
                if st == {"error"}:
                    cells.append(f"<td class='muted'>{t('Fehler')}</td>")
                    continue
                scores = [r["score"] for r in rs if r.get("score") is not None]
                sc = sum(scores) / len(scores) if scores else None
                ok = any(r.get("passed") for r in rs)
                tip = escape(str(rs[-1].get("grader_details") or ""))
                to = " ⏱" if "timeout" in st else ""
                cells.append(f"<td style='{_cell_style(sc)}' title='{tip}'>{fmt(sc, 0)}{' ✓' if ok else ''}{to}</td>")
            out.append(f"<tr><td class='tname'>{escape(title)} <span class='sd'>{escape(tid)}</span></td>{''.join(cells)}</tr>")
    out.append("</tbody></table></div><p class='hint'>" + t("n. u. = nicht unterstützt (zählt nicht als 0) · "
               "⏱ = Zeitlimit erreicht (zählt als nicht gelöst).") + "</p></section>")
    return "".join(out)


def _score_explainer(cfg: dict[str, Any]) -> str:
    w = {**summary.DEFAULT_AREA_WEIGHTS, **((cfg.get("score") or {}).get("weights") or {})}
    items = "".join(f"<li><b>{t(name)}</b> ({w.get(k, 0)} %): {escape(t(AREA_HELP[k]))}</li>"
                    for k, name in summary.AREAS)
    tiers = " · ".join(f"{t('ab {n}', n=lim)}: {t(name)}" for lim, name in summary.TIERS)
    return ('<section id="score-erklaert" class="explain"><h2>' + t("So entsteht der Score") + '</h2>'
            f'<ul>{items}</ul><p>'
            + t('Der Gesamtwert ist der gewichtete Mittelwert der Bereiche, die getestet wurden. Nicht getestete '
                'Bereiche zählen nicht als 0, sondern fallen heraus (die Karte zeigt sie als „nicht getestet“). '
                'Fehlt einem Künstler eine Fähigkeit (z. B. Bilder sehen), fällt dieser Auftrag heraus. '
                'Zeitlimit zählt als nicht gelöst. Die Jury-Schätzung zählt nicht mit.')
            + f'</p><p>{t("Stufen")}: {tiers}. '
            + t('Gewichte änderbar in <code>bench.toml</code> unter <code>[score.weights]</code>.') + '</p><p>'
            + t('Vergleich mit Freunden: <code>bench report ordner1 ordner2 …</code> legt mehrere Läufe in eine Galerie. '
                'Am fairsten ist der Vergleich bei gleicher Suite (z. B. alle <code>--suite quick</code>).')
            + '</p></section>')


def _reasoning_head(plan: dict[str, Any], models: list[dict[str, Any]]) -> str:
    """Requested thinking mode, plus every artist that ran with a different one (e.g. cannot be turned off)."""
    asked = str(plan.get("reasoning", "?"))
    other = sorted({f'{e["model"]}: {t(e["reasoning"])}' for e in models
                    if e.get("reasoning") not in (asked, "-", None)})
    return asked if not other else f'{asked} ({t("gewünscht")}; {", ".join(other)})'


def render(runs: list[dict[str, Any]], cfg: dict[str, Any], alt_href: str | None = None) -> str:
    rows = [r for run in runs for r in run["rows"]]
    multi_device = len({run["label"] for run in runs}) > 1
    models = summary.model_summary(rows, cfg.get("weights") or {}, (cfg.get("score") or {}).get("weights"))
    tasks = summary.task_table(rows)
    first = runs[0]
    prof = first["profile"]
    hw = prof.get("hardware", {})
    plan = first["plan"]
    title = _headline(models, multi_device)

    out: list[str] = [f"<!DOCTYPE html><html lang='{lang()}'><head><meta charset='utf-8'>",
                      "<meta name='viewport' content='width=device-width,initial-scale=1'>",
                      f"<title>Hokusai Lab – {'Vernissage' if not multi_device else t('Galerie')}</title>",
                      f"<style>{CSS}</style></head><body>"]
    if alt_href:
        other = "English" if lang() == "de" else "Deutsch"
        out.append(f'<nav class="langswitch" aria-label="{t("Sprache")}"><b>{"Deutsch" if lang() == "de" else "English"}</b>'
                   f' · <a href="{escape(alt_href)}" hreflang="{"en" if lang() == "de" else "de"}">{other}</a></nav>')
    out.append('<header class="hero">' + f'<div class="kind">{t("Gemeinsame Galerie") if multi_device else t("Vernissage")}</div><h1>{escape(title)}</h1>')
    if multi_device:
        out.append(f'<p class="sub">{t("{n} Läufe · {d} Geräte", n=len(runs), d=len({r["device_label"] for r in rows}))}</p>')
    else:
        out.append(f'<p class="sub">{escape(hw.get("device_model") or t("Unbekanntes Gerät"))} · '
                   f'{escape(plan.get("started", prof.get("created", "")))} · Suite '
                   f'{escape(str(plan.get("suite", "?")))} · {t("Denken")} {escape(_reasoning_head(plan, models))}</p>')
    badges = []
    if any(run["plan"].get("offline") for run in runs):
        blocked = sum(len((run["plan"].get("offline_proof") or {}).get("blocked_attempts", [])) for run in runs)
        badges.append(f'<span class="badge ok">{t("Offline-Modus · {n} blockierte Verbindungen", n=blocked)}</span>')
    if any(r.get("comparable") is False for r in rows):
        badges.append(f'<span class="badge warn">{t("Teile im Akkubetrieb gemessen: nicht vergleichbar")}</span>')
    if not all(run["plan"].get("finished") for run in runs):
        badges.append(f'<span class="badge warn">{t("Lauf unvollständig (fortsetzbar mit --resume)")}</span>')
    out.append('<div class="badges">' + "".join(badges) + "</div></header>")

    # Warnings
    notes = []
    for run in runs:
        for name, meta in run["artists"].items():
            for w in (meta.get("state_before") or {}).get("warnings", []):
                notes.append(f"{escape(name)}: {escape(w)}")
            if meta.get("error"):
                notes.append(f"{escape(name)}: {escape(meta['error'])}")
        if run.get("hidden_old_versions"):
            notes.append(t("{n} Versuche mit älterer Auftragsversion ausgeblendet "
                           "(fortgesetzter Lauf; Rohdaten bleiben in runs.jsonl)", n=run['hidden_old_versions']))
        notes += [escape(x) for x in collect_notes(run, cfg)]
    if notes:
        out.append('<section class="notes"><h2>' + t("Hinweise") + '</h2><ul>' + "".join(f"<li>{n}</li>" for n in notes) + "</ul></section>")

    # Overall score cards: the one number to compare, with its parts right below.
    out.append(_score_cards(runs, rows, models, multi_device))

    # Works: one row per task, one column per artist, so the pictures can be compared side by side.
    works_rows = [r for r in rows if r.get("artifact")]
    if works_rows:
        out.append(_works_table(runs, rows, models, multi_device))

    # Every task at a glance: one row per task, one colored score cell per artist.
    out.append(_task_matrix(rows, models, multi_device))

    # Gallery wall (only without sprites: then it shows the artists' plates)
    if not works_rows:
        out.append('<section><h2>' + t("Galeriewand") + '</h2><div class="wall">')
        for entry in models:
            run = next(r for r in runs if r["label"] == entry["device"])
            works = [r for r in rows if r["model"] == entry["model"] and r["device_label"] == entry["device"]
                     and r.get("artifact") and (r.get("reasoning") or "-") == entry["reasoning"]]
            works.sort(key=lambda r: -(r.get("score") or 0))
            frames = []
            for w in works[:3]:
                src = _work(run["dir"], w)
                if src:
                    frames.append(f'<figure class="frame"><img src="{src}" alt="{t("Werk {id}", id=escape(w["task_id"]))}">'
                                  f'<figcaption>{escape(task_title(w["task_id"], w["task_title"]))} · {fmt(w.get("score"), 0)} {t("P.")}'
                                  + (f' · Jury {w["jury"]["punkte"]}/10' if (w.get("jury") or {}).get("status") == "ok" else "")
                                  + '</figcaption></figure>')
            if not frames:
                frames.append(f'<figure class="frame empty"><div>{t("kein Bild")}</div><figcaption>{t("noch kein Werk")}</figcaption></figure>')
            rs = f' · {t("Denken")} {escape(t(entry["reasoning"]))}' if entry["reasoning"] not in ("-",) else ""
            dev = f'<div class="dev">{escape(entry["device"])}</div>' if multi_device else ""
            out.append(f'<article class="artist"><h3>{escape(entry["model"])}</h3>'
                       f'<div class="meta">{escape(entry.get("provider") or "")} · {quant_cell(entry.get("quant"))}{rs}</div>{dev}'
                       f'<div class="frames">{"".join(frames)}</div>{_plate(entry)}</article>')
        out.append("</div></section>")


    # Charts (one measure per chart, never two axes)
    seen = {}
    for e in models:
        seen.setdefault((e["device"], e["model"]), e)
    uniq = list(seen.values())
    lab = (lambda e: f"{e['model']} ({e['device'].split(' · ')[0]})") if multi_device else (lambda e: e["model"])
    tg = sorted(uniq, key=lambda e: -(e["decode_tps"] or 0))
    pp = sorted(uniq, key=lambda e: -(e["prefill_tps"] or 0))
    has_speed = any(e.get("decode_tps") or e.get("prefill_tps") for e in uniq)
    out.append('<section class="charts"><h2>' + t("Tempo") + "</h2>" if has_speed else "<section hidden>")
    out.append(bar_chart(t("Antwort-Tempo (Tokens pro Sekunde, mehr ist besser)"),
                         [(lab(e), e["decode_tps"], e.get("source") or "") for e in tg], "t/s"))
    out.append(bar_chart(t("Prompt-Einlesen (Tokens pro Sekunde, mehr ist besser)"),
                         [(lab(e), e["prefill_tps"], e.get("source") or "") for e in pp], "t/s"))
    sus = [e for e in uniq if e.get("sustained")]
    if sus:
        out.append(f"<h3>{t('Dauerlast')}</h3><ul class='plain'>")
        for e in sus:
            s = e["sustained"]
            out.append(f"<li><b>{escape(lab(e))}</b>: {fmt(s.get('first_tps'))} → {fmt(s.get('last_tps'))} t/s "
                       + t("über {s} s ({d} % Abfall)", s=fmt(s.get('seconds'), 0), d=fmt(s.get('drop_percent'))) + "</li>")
        out.append("</ul>")
    off = [e for e in uniq if e.get("offload")]
    if off:
        out.append(f"<h3>{t('Teil-Offload (Tempo je Anzahl GPU-Schichten)')}</h3>"
                   f"<p class='sd'>{t('Antwort / Prompt in t/s. Prompt ohne Op-Offload gemessen: 0 Schichten = nur CPU.')}</p>"
                   "<ul class='plain'>")
        for e in off:
            parts = []
            for lvl, v in e["offload"].items():
                name = t("alle") if lvl == "alle" else (f"0 ({t('nur CPU')})" if lvl == "0" else lvl)
                val = (f"{fmt(v.get('tg'))} / {fmt(v.get('pp'), 0)} t/s" if v.get("pp")
                       else f"{fmt(v.get('tg'))} t/s") if v.get("tg") else t("nicht messbar")
                parts.append(f"{escape(name)}: {val}")
            out.append(f"<li><b>{escape(lab(e))}</b>: " + " · ".join(parts) + "</li>")
        out.append("</ul>")
    ctxc = [e for e in uniq if e.get("context_curve")]
    if ctxc:
        out.append(f"<h3>{t('Kontext-Kurve (Zeit bis zum ersten Token)')}</h3><ul class='plain'>")
        for e in ctxc:
            parts = [f"{c[3:].upper()}: {fmt(v.get('ttft_s'))} s ({fmt(v.get('prefill_tps'), 0)} t/s)"
                     for c, v in e["context_curve"].items()]
            out.append(f"<li><b>{escape(lab(e))}</b>: " + " · ".join(parts) + "</li>")
        out.append("</ul>")
    out.append("</section>")
    out.append(_quant_section(rows, models))

    out.append(_score_explainer(cfg))

    # Details: collapsed, so the page starts with pictures and the ranking
    out.append('<details class="more"><summary>' + t("Details und Rohdaten: Messwerte, alle Aufträge, Jury-Begründungen, "
               "Antworten, Messprotokoll") + '</summary>')
    out.append(_ranking(models, multi_device))
    # Task details
    out.append('<section><h2>' + t("Aufträge") + '</h2><div class="tablewrap"><table><thead><tr>'
               + (f"<th>{t('Gerät')}</th>" if multi_device else "")
               + "".join(f"<th>{t(h)}</th>" for h in ("Künstler", "Auftrag", "Denken", "n", "Status", "Punkte",
                                                    "bestanden", "Prompt t/s", "Antwort t/s", "Zeit s", "Prüfer"))
               + "</tr></thead><tbody>")
    for tk in tasks:
        label = tk["task_id"] + (f" · {tk['case']}" if tk["case"] else "") + f" <span class='sd'>v{tk['task_version']}</span>"
        status = {"ok": "ok", "unsupported": t("nicht unterstützt"), "timeout": t("Zeitlimit"), "error": t("Fehler")}
        st = "/".join(status.get(s, s) for s in tk["status"].split("/"))
        out.append("<tr>" + (f"<td>{escape(tk['device'])}</td>" if multi_device else "")
                   + f"<td>{escape(tk['model'])}</td><td>{label}</td><td>{escape(t(tk['reasoning']))}</td><td>{tk['n']}</td>"
                   f"<td>{st}</td><td>{pm(tk['score_mean'], tk['score_sd'], 0)}</td>"
                   f"<td>{tk['passed'] if tk['score_mean'] is not None else '–'}</td>"
                   f"<td>{pm(tk['prefill_tps'], tk['prefill_sd'], 0)}</td><td>{pm(tk['decode_tps'], tk['decode_sd'])}</td>"
                   f"<td>{fmt(tk['total_s'])}</td><td class='det'>{escape(str(tk['details'] or ''))[:160]}</td></tr>")
    out.append("</tbody></table></div></section>")

    # Jury (estimate by a local vision model, kept apart from the measured points)
    judged = [r for r in rows if (r.get("jury") or {}).get("status") == "ok"]
    if judged:
        out.append('<section><h2>' + t("Jury") + '</h2><p class="hint">'
                   + t("Schätzung eines Bildmodells (lokal oder Cloud): "
                       "Wie gut zeigt das Bild das verlangte Motiv? 0–10, getrennt von den gemessenen Punkten und "
                       "nicht in der Rangliste. „eigenes Werk“: Das Jury-Modell bewertet sein eigenes Bild.")
                   + '</p><div class="tablewrap"><table><thead><tr>'
                   + "".join(f"<th>{t(h)}</th>" for h in ("Künstler", "Auftrag", "Bild", "Jury", "erkennbar",
                                                        "Was die Jury sieht", "Begründung"))
                   + '</tr></thead><tbody>')
        for r in sorted(judged, key=lambda r: (r["task_id"], -r["jury"]["punkte"])):
            j = r["jury"]
            run = next((x for x in runs if x["label"] == r["device_label"]), runs[0])
            src = _work(run["dir"], r)
            img = f'<img class="thumb" src="{src}" alt="" width="64" height="64">' if src else ""
            own = f" <span class='sd'>{t('eigenes Werk')}</span>" if j.get("self_judged") else ""
            out.append(f"<tr><td>{escape(r['model'])}</td><td>{escape(r['task_id'])}</td><td>{img}</td>"
                       f"<td>{j['punkte']}/10{own}<br><span class='sd'>{escape(j['jury_model'])}</span>"
                       + (f"<br><span class='sd'>{escape(motion(r))}</span>" if motion(r) else "") + "</td>"
                       f"<td>{t('ja') if j.get('erkennbar') else t('nein')}</td>"
                       f"<td class='det'>{escape(j.get('beschreibung', ''))[:300]}</td>"
                       f"<td class='det'>{escape(j.get('begruendung', ''))[:300]}</td></tr>")
        out.append("</tbody></table></div></section>")

    # Answers
    out.append('<section><h2>' + t("Antworten") + '</h2><p class="hint">' + t("Jede Zahl oben lässt sich hier bis zur "
               "vollständigen Antwort zurückverfolgen (Rohdaten: runs.jsonl).") + "</p>")
    for r in rows:
        if r["suite"] == "A" or r["status"] == "unsupported":
            continue
        head = (f"{escape(r['model'])} · {escape(r['task_id'])} · {t('Denken')} {escape(t(str(r.get('reasoning'))))} · "
                f"{t('Versuch')} {escape(str(r.get('attempt')))} · {fmt(r.get('score'), 0)} {t('Punkte')}")
        body = f"<p class='det'>{escape(str(r.get('grader_details') or ''))}</p>"
        if r.get("tool_trace"):
            body += "<ol class='trace'>" + "".join(
                f"<li><code>{escape(c['name'])}({escape(c['raw_args'] or '')})</code> → "
                f"<code>{escape(json.dumps(c['result'], ensure_ascii=False))[:200]}</code></li>"
                for c in r["tool_trace"]) + "</ol>"
        if r.get("reasoning_content"):
            body += f"<details class='think'><summary>{t('Denken ({n} Zeichen)', n=len(r['reasoning_content']))}</summary><pre>{escape(r['reasoning_content'][:8000])}</pre></details>"
        body += f"<pre>{escape(r.get('response') or '')}</pre>"
        out.append(f"<details class='answer'><summary>{head}</summary>{body}</details>")
    out.append("</section>")

    # Protocol
    out.append('<section class="protocol"><h2>' + t("Protokoll") + "</h2>")
    for run in runs:
        p, pl = run["profile"], run["plan"]
        llama = p.get("llama_cpp") or {}
        dev = (llama.get("devices") or [{}])[0]
        out.append(f"<h3>{escape(run['label'])}</h3><dl>"
                   f"<dt>{t('Gerät')}</dt><dd>{escape(str(p['hardware'].get('device_model')))}, {escape(str(p['hardware'].get('cpu')))}, "
                   f"{fmt(p['hardware'].get('ram_gb'))} GB RAM</dd>"
                   f"<dt>GPU</dt><dd>{escape(str(dev.get('name', '–')))} ({escape(str(llama.get('backend', '–')))}, "
                   f"{fmt(dev.get('memory_total_mb'), 0)} MB)</dd>"
                   f"<dt>llama.cpp</dt><dd>{escape(str(llama.get('version')))} · Commit {escape(str(llama.get('commit')))}</dd>"
                   f"<dt>{t('Strom')}</dt><dd>{t('Netzteil') if p['power'].get('on_ac_power') else t('Akku') if p['power'].get('on_ac_power') is False else '?'}"
                   f", {t('Energieprofil')} {escape(known(p['power'].get('power_profile')))}</dd>"
                   f"<dt>{t('Protokoll')}</dt><dd>{escape(json.dumps(pl.get('protocol', {}), ensure_ascii=False))}</dd>"
                   f"<dt>Offline</dt><dd>{t('ja') + ' – ' + escape(json.dumps(pl.get('offline_proof'), ensure_ascii=False)) if pl.get('offline') else t('nein')}</dd>"
                   "</dl>")
        out.append("<table><thead><tr>" + "".join(f"<th>{t(h)}</th>" for h in ("Künstler", "Startoptionen", "Tuning", "Fähigkeiten"))
                   + "</tr></thead><tbody>")
        for name, meta in run["artists"].items():
            caps = meta.get("capabilities") or {}
            cap_s = ", ".join(f"{k}: {t('ja') if v else t('nein')}" for k, v in caps.items()
                              if k in ("tools", "parallel_tools", "json_schema", "vision", "reasoning", "reasoning_switchable"))
            tun = meta.get("tuning") or {}
            tun_s = escape(describe_tuning(tun)) + (f" <span class='sd'>({escape(tun.get('objective', ''))})</span>"
                                                    if tun.get("chosen") else "")
            words = {"slower": "{x}: {p} % langsamer", "faster": "{x}: {p} % schneller", "same": "{x}: gleich schnell", "failed": "{x}: lief nicht"}
            if other := [t(words[how], x=x, p=p) for x, how, p in alternatives(tun)]:
                tun_s += f"<br><span class='sd'>{escape(t('Auch gemessen: ') + ' · '.join(other))}</span>"
            for note in tun.get("notes") or []:
                tun_s += f"<br><span class='sd'>{escape(note)}</span>"
            mem_s = memory_line(meta.get("memory"))
            mem_s = f"<br><span class='sd'>{escape(mem_s)}</span>" if mem_s else ""
            faults = meta.get("major_faults_work")
            if faults is not None:  # pages read from disk while working (n-gram table rows)
                mem_s += ("<br><span class='sd' title=\"" + escape(t("Seiten, die während der Aufträge von der SSD "
                          "nachgeladen wurden (Linux, /proc). Bei Modellen mit N-Gramm-Tabelle: Zeilen, die nicht "
                          "im Seiten-Cache lagen.")) + "\">" + escape(t("Seitenfehler bei der Arbeit: {n}", n=fmt(faults, 0)))
                          + "</span>")
            out.append(f"<tr><td>{escape(name)}</td><td><code>{escape(' '.join(meta.get('server_flags') or []))}</code> "
                       f"{t('Kontext')} {fmt(meta.get('ctx_size'), 0)}{mem_s}</td><td>{tun_s}</td><td>{escape(cap_s)}</td></tr>")
        out.append("</tbody></table>")
        tv = sorted({(r["task_id"], r["task_version"], r["task_hash"]) for r in run["rows"]})
        out.append("<p class='hint'>" + t("Aufträge: ") + ", ".join(f"{escape(tid)} v{v} <code>{h}</code>" for tid, v, h in tv) + "</p>")
    out.append("</section></details><footer>" + t("Hokusai Lab · erzeugt ohne Internet · Rohdaten in runs.jsonl")
               + "</footer></body></html>")
    return "".join(out)


def default_lang(cfg: dict[str, Any]) -> str:
    """Report language: the app (ATELIER_LANG=en) opens report.html, so that one is English there;
    the CLI follows [report] lang in bench.toml."""
    import os

    env = os.environ.get("ATELIER_LANG", "").lower()[:2]
    lg = env if env in ("de", "en") else (cfg.get("report") or {}).get("lang", "de")
    return lg if lg in ("de", "en") else "de"


def write_report(run_dirs: list[Path], cfg: dict[str, Any], out_path: Path, language: str | None = None) -> Path:
    """Write the report in the main language to out_path and in the other language next to it
    (report.html + report.en.html, or report.html + report.de.html). Both link to each other."""
    main = language or default_lang(cfg)
    other = "en" if main == "de" else "de"
    other_path = out_path.with_name(f"{out_path.stem}.{other}{out_path.suffix}")
    for lg, path, alt in ((main, out_path, other_path), (other, other_path, out_path)):
        set_lang(lg)
        try:
            runs = [load_run(d) for d in run_dirs]
            path.write_text(render(runs, cfg, alt_href=alt.name), encoding="utf-8")
        finally:
            set_lang("de")
    return out_path
