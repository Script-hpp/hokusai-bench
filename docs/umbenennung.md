# Umbenennung: Hokusai Bench wird Hokusai

Entscheidung vom 2026-12-26: Das Produkt heißt **Hokusai**. „Bench“ passt nicht mehr, weil Volta, Euler, Darwin und Kepler zusammen mehr sind als ein Benchmark. Das ersetzt die Entscheidung vom 2026-12-04 für „Hokusai Bench“.

## Reihenfolge

1. **Texte und Update-Adresse (erledigt im Code):** Fenstertitel, Meldungen, Bericht und Release-Titel sagen „Hokusai“. Updates werden von `Script-hpp/hokusai-bench` und von `Script-hpp/hokusai` angenommen.
2. **Veröffentlichen.** Diese Version muss vor Schritt 3 draußen sein.
3. **Repository umbenennen** in `Script-hpp/hokusai`, danach `REPO` in `update.py`, README und Doku anpassen. Versionen vor Schritt 2 nehmen Dateien unter dem neuen Namen nicht an; wer sie noch hat, lädt einmal von Hand. Unter dem alten Namen darf kein neues Repository entstehen, sonst endet die Weiterleitung von GitHub.
4. **Name im Installer** (`productName`): betrifft Installationsordner, Startmenü und Paketnamen. Vorher prüfen, dass die neue App die alte ersetzt und nicht daneben liegt. Der feste Pfad `/usr/lib/Hokusai Bench` in `lib.rs` und `packaging/hokusai` ändert sich mit.

Vor Schritt 3 und 4: DPMA und EUIPO von Hand prüfen. „Hokusai“ allein ist als Software-Name schon belegt (hokusai.app, hokusai.ai, PyPI-Paket von Artsy), siehe [plan-app-baukasten.md](plan-app-baukasten.md).

## Was bleibt

Datenordner und Paket `atelier`, Kennung `dev.hokusai.bench`, Befehle `bench`, `atelier` und `hokusai-bench`. So gehen keine Modelle, Chats und Skripte verloren.
