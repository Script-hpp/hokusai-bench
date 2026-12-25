"""Report languages: both files are written, link to each other, and English has no German UI text left."""

import json

from atelier.report import i18n, write_report


def _fake_run(d):
    (d / "profile.json").write_text(json.dumps({
        "hardware": {"device_model": "Testgerät", "cpu": "x", "ram_gb": 32}, "device_profile_hash": "abcdef12",
        "power": {"on_ac_power": True, "power_profile": "balanced"}, "llama_cpp": {"devices": [{}]}}), encoding="utf-8")
    (d / "plan.json").write_text(json.dumps({"suite": "quick", "reasoning": "off", "finished": True}), encoding="utf-8")
    base = {"model": "m1", "provider": "llama.cpp", "quant": "Q4", "reasoning": "off", "attempt": 1,
            "task_version": 1, "task_hash": "h", "kind": "chat"}
    rows = [
        dict(base, suite="A", task_id="speed.stream", task_title="Tempo: x", case="antwort600", status="ok",
             decode_tps=20.0, attempt_key="a1"),
        dict(base, suite="B", task_id="logic.type_damage", task_title="Logik: Typ-Schaden", status="ok",
             score=100.0, passed=True, total_s=3.0, attempt_key="a2", grader_details="ok"),
        dict(base, suite="C", task_id="tools.single", task_title="Tool-Use: Einzelaufruf", status="unsupported",
             attempt_key="a3"),
    ]
    (d / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_both_languages_written(tmp_path):
    _fake_run(tmp_path)
    i18n.MISSING.clear()
    write_report([tmp_path], {}, tmp_path / "report.html")
    de = (tmp_path / "report.html").read_text(encoding="utf-8")
    en = (tmp_path / "report.en.html").read_text(encoding="utf-8")
    assert "lang='de'" in de and 'href="report.en.html"' in de
    assert "lang='en'" in en and 'href="report.html"' in en
    assert "Type damage" in en and "tasks passed" in en and "Masterpiece" in en
    assert not i18n.MISSING, sorted(i18n.MISSING)
    assert i18n.lang() == "de"


def test_report_language_follows_app(monkeypatch):
    from atelier.report import default_lang

    monkeypatch.delenv("ATELIER_LANG", raising=False)
    assert default_lang({"report": {"lang": "de"}}) == "de"
    monkeypatch.setenv("ATELIER_LANG", "en")
    assert default_lang({"report": {"lang": "de"}}) == "en"


def test_every_task_has_an_english_title():
    import tomllib
    from pathlib import Path

    from atelier.report.i18n import TASK_TITLES_EN

    root = Path(__file__).parents[1] / "src/atelier/tasks"
    ids = {tomllib.loads(p.read_text(encoding="utf-8"))["id"] for p in root.glob("*/*.toml")}
    assert ids - TASK_TITLES_EN.keys() == set()


def test_unknown_power_profile_is_named_in_both_languages(tmp_path):
    _fake_run(tmp_path)
    profile = tmp_path / "profile.json"
    data = json.loads(profile.read_text(encoding="utf-8"))
    data["power"]["power_profile"] = None
    profile.write_text(json.dumps(data), encoding="utf-8")
    write_report([tmp_path], {}, tmp_path / "report.html")
    de = (tmp_path / "report.html").read_text(encoding="utf-8")
    en = (tmp_path / "report.en.html").read_text(encoding="utf-8")
    assert "Energieprofil unbekannt" in de
    assert "power profile unknown" in en
