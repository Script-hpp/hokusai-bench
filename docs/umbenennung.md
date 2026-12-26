# Umbenennung: Hokusai Bench wird Hokusai Lab

Entscheidung vom 2026-12-26: Das Produkt heißt **Hokusai Lab**, im Fließtext kurz „Hokusai“. „Bench“ passt nicht mehr, weil Volta, Euler, Darwin und Kepler zusammen mehr sind als ein Benchmark. Das ersetzt die Entscheidung vom 2026-12-04 für „Hokusai Bench“.

## Repository

Kein neues Repository: Das bestehende wird von `Script-hpp/hokusai-bench` in `Script-hpp/hokusai-lab` umbenannt. Sterne, Forks, Issues, Pull Requests und Releases bleiben dabei erhalten, alte Links und `git`-Adressen leitet GitHub weiter. Unter dem alten Namen darf danach kein anderes Repository entstehen, sonst endet die Weiterleitung.

Der Updater prüft die Adresse der Dateien selbst. Versionen bis 1.5.0 kennen nur den alten Namen und lehnen Dateien unter dem neuen ab; wer sie dann noch hat, lädt einmal von Hand. Darum kommt zuerst eine Version heraus, die beide Namen kennt.

## Reihenfolge

1. **Texte (erledigt im Code):** Fenstertitel, Bericht, `--version`, README und Release-Titel.
2. **Veröffentlichen** und ein paar Tage Zeit zum Aktualisieren lassen.
3. **Repository umbenennen**, danach `REPO` in `update.py`, Links in README und Doku anpassen.
4. **Name im Installer** (`productName`): betrifft Installationsordner, Startmenü und Paketnamen. Vorher prüfen, dass die neue App die alte ersetzt und nicht daneben liegt. Der feste Pfad `/usr/lib/Hokusai Bench` in `lib.rs` und `packaging/hokusai` ändert sich mit.

Vor Schritt 4: DPMA und EUIPO von Hand prüfen (Klassen 9 und 42). „Hokusai“ allein nutzen schon andere: Hokusai Audio Editor (iPhone, iPad, Mac), hokusai.ai (Tests für MCP-Server), artsy/hokusai (Docker, PyPI). Der Zusatz „Lab“ allein schützt nicht vor einer Marke „Hokusai“ für Software.

## Was bleibt

Datenordner und Paket `atelier`, Kennung `dev.hokusai.bench`, Befehle `bench`, `atelier` und `hokusai-bench`. So gehen keine Modelle, Chats und Skripte verloren.
