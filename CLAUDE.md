# CLAUDE.md

**Atelier** (Arbeitstitel): CLI-Werkzeug, das lokale LLMs und mitgebrachte Agenten (BYOA) mit denselben Aufträgen testet – Tempo, Qualität, Tool-Use, Kosten – und die Ergebnisse als HTML-Galerie („Vernissage“) zeigt.
Vollständige Anforderungen: [docs/PRD.md](docs/PRD.md). Bei Unklarheiten zuerst dort nachlesen.

## Stand

- M1 und M2 umgesetzt (Linux, Fedora, Intel Arc / Vulkan). Details und Prüfpunkte: [docs/meilensteine.md](docs/meilensteine.md).
- Neue Ausrichtung (PC-Leistung, Desktop-App, mehr Aufträge): [docs/plan-app-baukasten.md](docs/plan-app-baukasten.md). Umgesetzt: `bench models` (Referenz-Set, HF-Suche, Download, optionaler HF-Token), `bench score` (PC-Score, absolute Punkte), Suiten E (3D-Szenen) und F (Vektor-Design/SVG), lokale Bild-Jury als Standard, `bench llama install` (fester llama.cpp-Build b12977, Vulkan/Metal/CPU, SHA-256 geprüft), Jury `jury-qwen3-vl-8b` als feste Referenz, Tauri-App „Hokusai Bench“ in `app/` (ruft nur `bench … --json` auf, Fortschritt über `ATELIER_PROGRESS=1`). Installer: GitHub Actions (`.github/workflows/release.yml`, öffentliches Repo Script-hpp/hokusai-bench) baut bei Tag `v*` Windows/macOS/Linux; Kern als PyInstaller-Ordner (`packaging/`), in der App Ressource `core/`. Seit v0.2.3/0.2.4 (2026-12-04): Offload- und Kontext-Kurve, Quantisierungs-Vergleich (`quant.kld`), Anweisungs-Prüfer, Prompt-Injection, Sprite-Animation, paralleler Download, UTF-8-Fixes für Windows (erster Windows-Lauf erfolgreich). Der Live-Link (Fortschritt an einen Server senden) ist seit 2026-12-24 entfernt. Seit v0.2.11/0.2.12 (2026-12-18): Thread-Tuning für Läufe auf der CPU, Qwen4 immer mit mmap und Lazy Mode, Seitenfehler pro Versuch, Ollama-Modelle werden gefunden (Manifeste, Notlösung `ollama list`). NPU-Experiment getrennt: [docs/npu-experiment.md](docs/npu-experiment.md). Offen: Code-Signierung, Baukasten 2, öffentliche Online-Rangliste.
- **Neue Ausrichtung (2026-12-21):** Hokusai wird Plattform aus Run (lokaler Harness, Alternative zu Ollama/LM Studio) und Bench, für Leute an der Uni auf eigenen Laptops, dauerhaft Open Source, Design wird erneuert, Blender-Suite wichtig. Experimente ruhen. Plan: [docs/plan-plattform.md](docs/plan-plattform.md).
- `benchmark/` enthält die alten Prototypen (`initialize.sh`, `download.py`); nur Referenz, nicht der Kern.
- Name: **Hokusai Lab**, im Fließtext kurz „Hokusai“ (seit 2026-12-26, vorher „Hokusai Bench“). Repo wird nach der nächsten Version in `hokusai-lab` umbenannt (kein neues Repo); Installer und Paket heißen noch anders: [docs/umbenennung.md](docs/umbenennung.md). CLI `hokusai`, `bench`/`atelier`, Paket `atelier`.
- Online-Rangliste (geplant) läuft auf dem eigenen Coolify-Server des Projekt-Owners.

## Befehle

```bash
uv venv && uv pip install -e ".[dev]"     # einmalig
.venv/bin/python -m pytest -q             # Unit-Tests (ohne Modell, < 5 s)
.venv/bin/ruff check src tests                # Linter, nur Fehlersuche, kein Stil
.venv/bin/bench detect                    # Erkennung
.venv/bin/bench run --suite quick --models gptoss -y --no-open   # echter Lauf, dauert Minuten
.venv/bin/bench models list               # Referenz-Set und Stand auf diesem PC
.venv/bin/hokusai ~/projekt               # Volta im Terminal (Oberfläche auf Englisch wie die App)
.venv/bin/bench llama install             # festen llama.cpp-Build laden (bench llama: Status)
cd app && npm install && npx tauri dev    # App (Entwicklung; nutzt die .venv des Repos)
git tag v0.x.y && git push origin v0.x.y   # Installer bauen lassen (Entwurfs-Release auf GitHub)
```

Modelle liegen in `~/llm-bench/models/<name>/`. llama.cpp: heruntergeladener Build in `<data_dir>/llama.cpp/<tag>-<backend>/` hat Vorrang, sonst eigener Build in `~/llm-bench/llama.cpp/build/bin` (`paths.prefer_own_llama_cpp`). Port 8080 ist auf diesem Rechner von einem anderen Dienst belegt: llama-server immer auf freiem Port starten (macht `server.py`).

## Code-Karte

`src/atelier/`: `detect/` (Erkennung, GGUF-Header, OS-Module) · `capabilities.py` (Fähigkeits-Prüfung) · `runner.py` (Sitzung, runs.jsonl) · `server.py` (llama-server) · `client.py` (OpenAI-Stream) · `speed.py` (Suite A) · `tasks/A–F/*.toml` (Aufträge) · `graders/` (Prüfer) · `agent_loop.py`, `mocktools.py` (Suite C) · `canvas/` (Leinwand, MCP-Server, Live-Staffelei) · `scene3d.py` (3D-Bühne, Suite E) · `vector.py` (SVG, Suite F) · `hub.py`, `models.py` (Download) · `score.py` (PC-Score) · `llamacpp.py` (llama.cpp-Download) · `mcp_bridge.py` (lokale Modelle über MCP) · `tuning.py` · `summary.py`, `report/` (Vernissage) · `offline.py`, `sandbox.py` · `duel.py` (Duell-Wiedergabe, [docs/duell.md](docs/duell.md)), `gallery.py` (`bench runs`: Galerie und Rangliste der App), `power.py` (Windows: nicht drosseln/schlafen) · `darwin.py`, `quantpeek.py` (passendes Modell, Quantisierung aus Dateiköpfen, [docs/darwin.md](docs/darwin.md)) · `serve.py` (`bench serve`, OpenAI-kompatible Adresse) · `plugins.py` (Zusätze laden, prüfen, entfernen; sie liegen im Repo `hokusai-plugins`, die App liefert keine mit, [docs/plugins.md](docs/plugins.md)) · `volta/` (Agent im Projektordner mit Landkarte, `git.py` Commits, `shadow.py` Auftrag zurücknehmen, `mcp.py` fremde Werkzeuge, `web.py` Suche und Seiten, `terminal.py` Terminal-App `hokusai`, `../update.py` Updates von GitHub, [docs/volta.md](docs/volta.md)).

## Tech-Stack

- Python 3.11+, ein Paket. Abhängigkeiten nur: httpx, rich, jsonschema, Pillow, mcp, platformdirs. Neue Abhängigkeiten nur nach Rückfrage.
- Installation über `uv tool install` / `pipx`.
- Geplant: Desktop-App mit Tauri (Rust) in `app/`, startet den Python-Kern als Hintergrundprozess. Rust/Node nur dort, der Python-Kern bleibt ohne neue Abhängigkeit.
- Lokale Modelle über OpenAI-kompatible Server (llama.cpp, Ollama, LM Studio, vLLM). Kein eigener Inferenz-Server.

## Architektur

- Bausteine strikt getrennt: **Erkennung → Ausführung (Runner) → Prüfung (Grader) → Bericht**. Kommunikation nur über Dateien und schmale Schnittstellen.
- **Atelier-MCP-Server** = gemeinsame Werkbank: Pixel-Leinwand, Schein-Tools (Suite C), `submit_work`. Lokale Modelle (eigener Agent-Loop) und BYOA-Agenten nutzen exakt denselben Server.
- Erweiterung ohne Kernänderung: eine Aufgabe = kleine Datei (Prompt, Einstellungen, Prüfername) + Python-Prüffunktion. Ein Agent = eine Adapter-Datei.
- Hardware-Erkennung: je ein Modul pro OS (`detect/linux.py`, `windows.py`, `macos.py`), nur Standardbibliothek. RAM und VRAM über `detect.memory()`.
- Ausgabe pro Lauf in `results/<datum-uhrzeit>/`: `profile.json`, `runs.jsonl`, `summary.csv`, `report.html`. Das Feldschema von `runs.jsonl` steht im PRD.

## Harte Regeln

- **Plattformunabhängig:** keine Shell-Skripte im Kern; Pfade über `platformdirs`, Prozesse über `subprocess`.
- **Nie zwei Modelle gleichzeitig laden.** Der Runner startet und stoppt `llama-server` selbst.
- **Ehrliche Kennzeichnung:** Fehlende Fähigkeit = „nicht unterstützt“, nie 0 Punkte. Schätzwerte, Abbrüche und übersprungene Suiten werden als solche markiert. Jede Zahl muss bis zum Rohprotokoll rückverfolgbar sein.
- **Abbruchfest:** Jeder fertige Versuch wird sofort gespeichert (`--resume`).
- **Reproduzierbar:** Aufgaben tragen Version und Hash. Ergebnisse verschiedener Aufgaben-Versionen nie mischen.
- **Messprotokoll** (Details im PRD): 3 Wiederholungen (quick: 1), Temperatur 0,6, fester Seed, gleicher System-Prompt, 1 Aufwärmlauf, 20 s Pause zwischen Modellen, Zeitlimit pro Aufgabe. Gerätezustand (Netzteil/Akku, freier GPU-Speicher, Hintergrundlast) mitschreiben.
- **Automatische Prüfer:** keine Handbewertung. Tests, die ein Modell selbst schreibt, zählen nie.

## Sicherheit & Datenschutz

- Keine Telemetrie. `--offline` erlaubt nur Verbindungen zu localhost.
- Modell-Code läuft nur in einer Sandbox: eigener Prozess, temporärer Ordner, Zeit- und Speicherlimit, unter Linux ohne Netzwerk.
- Zugangsdaten der Agenten nie lesen oder speichern. Logs, Berichte und `.benchpack`-Exporte enthalten keine Keys, Benutzernamen, Hostnamen, IP-Adressen oder Pfade.
- Sicherheitsabfragen von BYOA-Agenten nie ohne ausdrückliche Zustimmung abschalten.
- Lokale Server binden an `127.0.0.1` und bekommen einen zufälligen API-Key.

## Konventionen

- Nutzertexte, CLI-Ausgaben und Doku auf Deutsch. Code-Bezeichner auf Englisch.
- **Ausnahme App (`app/`): Oberfläche komplett auf Englisch.** Die App setzt `ATELIER_LANG=en`; Meldungen des Kerns, die in der App erscheinen, gibt es darum zweisprachig (`hub.tr(de, en)`).
- Atelier-Begriffe einheitlich nutzen: Künstler (Modell), Auftrag (Aufgabe), Sitzung (Lauf), Vernissage (Bericht), Staffelei (Live-Ansicht).
- Doku liegt in `docs/`. Neue Entscheidungen und Designnotizen dort ablegen, nicht in dieser Datei.
