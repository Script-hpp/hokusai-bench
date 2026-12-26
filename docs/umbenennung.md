# Umbenennung: Hokusai Bench wird Hokusai Lab

Entscheidung vom 2026-12-26: Das Produkt heißt **Hokusai Lab**, im Fließtext kurz „Hokusai“. „Bench“ passt nicht mehr, weil Volta, Euler, Darwin und Kepler zusammen mehr sind als ein Benchmark. Das ersetzt die Entscheidung vom 2026-12-04 für „Hokusai Bench“.

## Repository

Es gibt **kein neues Repository**. Das Projekt bleibt in `Script-hpp/hokusai-bench`.

Falls dieses Repository später selbst einen neuen Namen bekommt, nimmt der Updater auch Dateien von `Script-hpp/hokusai-lab` an. Eine Version mit dieser Änderung muss vorher veröffentlicht sein: Ältere Versionen lehnen Dateien unter dem neuen Namen ab und müssen einmal von Hand geladen werden. Unter dem alten Namen darf dann kein anderes Repository entstehen, sonst endet die Weiterleitung von GitHub.

## Reihenfolge

1. **Texte (erledigt im Code):** Fenstertitel, Bericht, `--version`, README und Release-Titel.
2. **Veröffentlichen.**
3. **Name im Installer** (`productName`): betrifft Installationsordner, Startmenü und Paketnamen. Vorher prüfen, dass die neue App die alte ersetzt und nicht daneben liegt. Der feste Pfad `/usr/lib/Hokusai Bench` in `lib.rs` und `packaging/hokusai` ändert sich mit.

Vor Schritt 3: DPMA und EUIPO von Hand prüfen (Klassen 9 und 42). „Hokusai“ allein nutzen schon andere: Hokusai Audio Editor (iPhone, iPad, Mac), hokusai.ai (Tests für MCP-Server), artsy/hokusai (Docker, PyPI). Der Zusatz „Lab“ allein schützt nicht vor einer Marke „Hokusai“ für Software.

## Was bleibt

Datenordner und Paket `atelier`, Kennung `dev.hokusai.bench`, Befehle `bench`, `atelier` und `hokusai-bench`. So gehen keine Modelle, Chats und Skripte verloren.
