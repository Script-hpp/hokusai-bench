# Volta: Agent für lokale Modelle

Stand: 24. Dezember 2026. Läuft im Terminal und in der App unter Volta, „Workspace“. Veröffentlicht seit 1.0.0.

```bash
hokusai <Projektordner>                     # Terminal-App, /help zeigt die Befehle
bench volta <Projektordner> "Auftrag"       # ein Auftrag
bench volta --json                          # für die App: JSON-Zeilen auf stdin und stdout
.venv/bin/python docs/design/volta/build.py # Entwurf neu bauen: docs/design/volta/volta.html
```

## Bausteine

- `volta/tools.py`: Dateien auflisten, suchen, lesen, ändern, schreiben, Befehl ausführen. Alles bleibt im Projektordner.
- `volta/git.py`: Stand, Commit, neues Repository.
- `volta/agent.py`: Ablauf, Freigaben, Rückgängig, Kürzen des Verlaufs, Verbindungen der Karte. Die Ereignisse stehen oben in der Datei.
- `volta/studio.py`: Modell laden (gleicher Weg wie Euler, mit gemessenen Einstellungen, falls vorhanden), App und Terminal.
- `app/ui/volta-app.js`: Startseite (neues Projekt, letzte Projekte, Ordner wählen), frühere Chats, Vorschläge, Verbindung zum Kern. Neue Projekte liegen in `~/Hokusai`.
- `app/ui/volta.js`, `volta.css`: zeichnet die Ereignisse. Der Entwurf nutzt genau diese Dateien mit einem festen Beispiel.

## Karte

- Von oben nach unten: Ursache oben, Wirkung darunter. Keine Linie läuft zurück. Vier feste Spalten waren der erste Versuch und wirkten durcheinander.
- Eine direkte Linie entfällt, wenn ein längerer Weg dasselbe sagt. Was zu nichts führte, steht in einer zugeklappten Karte.
- Verbindungen sind Tatsachen, keine Vermutung über die Gedanken des Modells. Regeln: oben in `agent.py`.

## Erklärung und Geschichten an der Karte

Zuerst steht in einfachen Worten, wozu die Karte da ist und wie man sie liest. Darunter als Beispiel kurze wahre Geschichten, in denen jemand von der Wirkung zur Ursache kam. Sie wechseln alle 40 Sekunden. Eigene Sinnsprüche klangen nach Werbung und sind wieder draußen. Nur Belegtes aufnehmen:

- 1846 Neptun: https://www.nasa.gov/history/175-years-ago-astronomers-discover-neptune-the-eighth-planet
- 1854 Cholera: https://www.londonmuseum.org.uk/collections/london-stories/john-snow-cholera-broad-street-pump/
- 1947 Motte: https://www.si.edu/object/log-book-computer-bug:nmah_334663
- 1964 Antenne: https://www.aps.org/funding-recognition/historic-sites/holmdel-horn-antenna
- 1994 Pentium: https://www.righto.com/2024/12/this-die-photo-of-pentium-shows.html
- 1996 Ariane 5: https://www-users.cse.umn.edu/%7Earnold/disasters/ariane5rep.html
- 1999 Mars-Sonde: https://sma.nasa.gov/docs/default-source/safety-messages/safetymessage-2009-08-01-themarsclimateorbitermishap.pdf

## Freigaben

- Jede Änderung und jeder Befehl fragt nach, „für diese Sitzung“ ist möglich.
- Linux mit `bwrap`: Befehle ohne Netz, schreibbar ist nur der Projektordner (ohne `.git`), der übrige Heimordner ist unsichtbar. Sonst fragt Volta bei jedem Befehl und sagt, dass er nicht abgeschottet ist.
- Befehle dürfen bis zu 20 Minuten laufen (Standard 2), die neueste Zeile der Ausgabe steht live am Schritt.
- Pakete (cargo, npm, uv): Das Modell fragt mit `network: true` nach Internet für genau einen Befehl. Diese Frage kommt jedes Mal. Ein solcher Befehl kann auch Dateien des Projekts verschicken und Dienste auf diesem PC erreichen, die Frage nennt das Verschicken.
- Jedes Projekt hat in der Sandbox einen eigenen Heimordner, der bleibt (`box` neben den Chats im Datenordner). Dort liegen geladene Pakete. Er wird noch nicht aufgeräumt.
- Befehle laufen mit `pipefail`: Bei `cargo test | tail` zählt der Fehler von cargo.
- Rückgängig für eine einzelne Karte gilt nur für Änderungen von Volta selbst.
- „Undo this order“ setzt alle Dateien eines Auftrags zurück, auch die eines Befehls (`volta/shadow.py`). Dafür merkt sich Volta vor und nach jedem Auftrag den Stand in einem eigenen versteckten Git-Ordner neben den Gesprächen. Das Git des Projekts bleibt unberührt, ein Commit bleibt also bestehen. Hat sich eine der Dateien später noch einmal geändert, lehnt Volta ab. Nicht enthalten: Dateien aus `.gitignore`, Build-Ordner, Projekte über 300 MB oder 15.000 Dateien.

## Git (`git.py`)

- „Git“ rechts oben zeigt geänderte Dateien mit Unterschied, legt ein Repository an und committet die angekreuzten Dateien. Volta selbst committet nur auf Wunsch (`git_commit`) und fragt jedes Mal. Volta schiebt nie etwas ins Netz.
- Ein Commit enthält genau die gewählten Dateien, egal was sonst vorgemerkt ist. Dateien wie `.env` oder `*.pem` sind nicht angekreuzt und werden nicht angezeigt.
- Mit Sandbox laufen alle Git-Aufrufe darin. Befehle des Modells können `.git` nur lesen. Beim Commit sind `config` und `hooks` nur lesbar, sonst könnte dort später ein Programm außerhalb der Sandbox starten. Legt ein Befehl selbst ein Repository an (`cargo init`), beginnen beide leer.
- Geht nicht: signierte Commits, verknüpfte Worktrees, Submodule, Unterordner eines größeren Repositorys. Volta sagt das jeweils.

## Starten (`start.py`)

- „Run“ startet das Programm des Projekts mit Ausgabe und Eingabezeile in der App. Unter Linux läuft es in derselben Sandbox wie Voltas Befehle: ohne Netz, Schreiben nur im Projekt. Programme mit eigenem Fenster (tkinter, pygame und ähnliche) bekommen zusätzlich Zugang zum Bildschirm. Neue Windows-Versionen haben eine eigene Sandbox: [windows-sandbox.md](windows-sandbox.md). Ohne Sandbox (älteres Windows, macOS) laufen sie mit den Rechten des Nutzers.
- Webseiten öffnen im Browser des Nutzers, nicht im App-Fenster: Code eines Modells soll nicht in die Nähe der App-Befehle kommen. Der kleine Server lauscht nur auf 127.0.0.1 und verlangt einen zufälligen Schlüssel.
- „Let Volta fix it“ schickt nach einem Fehler das Ende der Ausgabe als Auftrag.
- Programme mit eigenem Webserver (Flask, FastAPI und ähnliche) startet Volta noch nicht.

## Dokumente (`docs.py`, `app/ui/markdown.js`)

- Markdown-Dateien erscheinen lesbar neben dem Chat, mit Umschalter auf den Quelltext. Schreibt Volta eine, öffnet sie sich von selbst und wird bei jeder Änderung aktualisiert. „Docs“ zeigt alle Dokumente des Projekts.
- Eigener kleiner Umsetzer ohne Bibliothek. Text wird nur als Text eingesetzt, HTML aus Dokumenten wird verworfen. Bilder nur aus dem Projekt, aus dem Internet wird nichts geladen. Weblinks öffnen im Browser.
- Gelesen wird über einen eigenen kurzen Aufruf (`bench volta <projekt> --docs | --read | --link`), darum geht es auch während eines Auftrags.

## Nachrichten während eines Auftrags

Während Volta arbeitet, bleibt das Textfeld offen. Eine Nachricht geht in den laufenden Auftrag: Denkt das Modell gerade nur nach, beginnt es mit der Nachricht neu zu denken. Sonst liest es sie nach dem aktuellen Schritt. Bis dahin ist die Blase nur umrandet. Endet der Auftrag vorher, kommt der Text zurück ins Feld. Mit leerem Feld ist der Knopf „Stop“.

## Vorschläge für den nächsten Auftrag

Am Ende einer Antwort schreibt das Modell eine Zeile `NEXT: … | … | …` mit zwei oder drei kurzen Nachrichten, die der Nutzer als Nächstes schicken könnte. Bei einer Rückfrage sind es mögliche Antworten. Volta nimmt die Zeile aus der Antwort und die App zeigt sie als Knöpfe. Es gibt dafür keinen zweiten Aufruf des Modells. Fehlt die Zeile, fehlen die Knöpfe.

## Denken

Vier Stufen pro Schritt, gewählt mit dem Wellen-Schieber aus Euler: Still (aus), Ripple (1000 Token, Standard), Wave (2500), The Great Wave (6000, mit Warnung vor zu langem Denken). Beim Arbeiten bewegt sich die Welle und zeigt Token und Token pro Sekunde, laufend gezählt. Die Zeile am Ende eines Auftrags nutzt die Messung des Servers. llama.cpp beendet das Denken beim Limit (`thinking_budget_tokens`). Vorher gab es kein Limit. gpt-oss kann nur weniger oder mehr denken, Modelle ohne Denken zeigen keine Auswahl (`thinks` aus der Chat-Vorlage). „Answer now“ beendet das Denken für den Rest des Auftrags. Wiederholt ein Modell dieselbe Stelle viermal, macht Volta das selbst.

Dauert ein Auftrag länger als eine Minute, schlägt Volta über dem Textfeld eine Pause vor, auch bei geschlossener Welle (strecken, nach 3 Minuten Tee oder Katze, nach 8 Minuten ein Spaziergang), höchstens alle 2 Minuten eine neue. Wartet Volta auf eine Antwort des Nutzers, kommt kein Vorschlag.

## Eingabe: „/“ und „@“

„/“ am Anfang der Nachricht bietet fertige Aufträge an (`/review`, `/commit`, `/test`, `/explain`, `/init`). Der Text erscheint im Feld und lässt sich vor dem Senden ändern. „@“ bietet Dateien des Projekts an. Volta liest bis zu fünf genannte Dateien sofort, jede steht als Karte in der Landkarte. `/init` schreibt `AGENTS.md`. Diese Datei (oder `CLAUDE.md`) liest Volta am Anfang jedes Gesprächs.

## Ein Modell für andere Programme: `bench serve`

`bench serve [Modell] --port 11500` stellt ein Modell unter `http://127.0.0.1:11500/v1` bereit, passend für Programme, die OpenAI-Adressen kennen. Es gelten die von Darwin gemessenen Einstellungen. Der Schlüssel ist zufällig, bleibt zwischen Starts gleich und liegt nur für den Nutzer lesbar im Datenordner. Läuft schon ein llama-server, startet der Befehl nicht. Volta auf einem anderen PC kann dieses Modell nutzen: [plugins.md](plugins.md).

## Werkzeuge anderer Programme: MCP (`mcp.py`)

Volta nutzt Werkzeuge von MCP-Servern: Programme auf diesem PC und Server mit Webadresse. In der App stehen sie in der Fläche „Tools“. „Connect a tool“ nimmt einen Befehl, eine Webadresse oder das JSON aus einer README. Dort lassen sie sich auch ausschalten und entfernen, und man sieht ihre Werkzeuge oder den Grund, warum ein Server nicht startet.

Unter „found on this PC“ bietet Volta Server an, die Claude Code, Claude Desktop, Cursor, LM Studio oder VS Code schon nutzen. Schlüssel übernimmt es nie, nur deren Namen: Man trägt sie selbst neu ein. Server mit einem möglichen Schlüssel im Befehl oder in der Adresse zeigt es nicht an. Von allein startet nichts davon.

Gespeichert wird in `<Datenordner>/volta/mcp.json`, nur für den Nutzer lesbar, in der üblichen Form:

```json
{"mcpServers": {"name": {"command": "npx", "args": ["-y", "paket"], "env": {"KEY": "…"}}, "web": {"url": "https://…/mcp", "headers": {"Authorization": "Bearer …"}}}}
```

- Webadressen brauchen https. Einfaches http geht nur im eigenen Netz. Eine Anmeldung über den Browser (OAuth) geht noch nicht, nur feste Schlüssel.
- Nur diese Datei zählt. Ein Projekt kann keine Server mitbringen, denn sie laufen außerhalb der Sandbox mit allen Rechten des Nutzers.
- Volta fragt vor der ersten Nutzung jedes Servers und zeigt, was es ihm schickt. „Allow for this session“ gilt nur für diesen einen Server.
- Jeder Aufruf ist eine Karte in der Landkarte. Dateien, die er im Projekt ändert, gehen mit „Undo this order“ zurück.
- Antwortet ein Server nicht, steht nach 15 Sekunden die Wartezeit da. Nach einer Minute fragt Volta, ob es weiter warten soll. Kommt die Antwort inzwischen, verschwindet die Frage. Nach 10 Minuten ist Schluss.
- Höchstens 24 Werkzeuge, weil jede Beschreibung Kontext kostet.

## Im Web nachsehen (`web.py`)

Volta hat zwei Werkzeuge dafür. Der System-Prompt sagt dem Modell, wann es sie nutzen soll: wenn es bei einer Bibliothek unsicher ist, die neueste Version braucht oder derselbe Fehler zweimal kommt.

- `web_search` fragt offene Schnittstellen ohne Konto: Stack Overflow, MDN und Wikipedia, für Pakete PyPI, npm und crates.io. Das ist keine Suche im ganzen Web. DuckDuckGo weist Programme mit einer Bot-Prüfung ab, die umgehen wir nicht. Wer das ganze Web will, trägt einen eigenen SearXNG-Server in `<Datenordner>/volta/web.json` ein: `{"searxng": "https://…"}` (noch nicht mit einem echten Server geprüft).
- `web_fetch` liest eine Seite als Text, in Teilen zu 8.000 Zeichen. Seiten, die erst im Browser entstehen, bleiben leer.
- Volta fragt vor der ersten Suche und zeigt die Wörter, die den PC verlassen. „Allow for this session“ gilt für die Suche und ihre Treffer. Jede andere Adresse braucht ein eigenes Ja je Webseite, denn in einer Adresse könnte Text aus dem Projekt stecken.
- Adressen im eigenen Netz sind gesperrt, auch nach einer Weiterleitung.

## Werkzeuge sichtbar machen

Jeder Aufruf steht im Gespräch, wo er passiert: „Calling web_search …“, solange er läuft, danach „Called web_search …“ und darunter das Ergebnis. Schon während das Modell den Aufruf schreibt, steht unten „Preparing …“. Ein Klick zeigt die Karte in der Landkarte.

Rechts oben gibt es „Tools“: alle Werkzeuge, wie oft das Modell sie in diesem Gespräch benutzt hat, womit und mit welchem Ergebnis (Worked, Failed, You said no). Alles kommt aus den Ereignissen `call` und `used`, die der Kern bei jedem Aufruf schreibt, nicht aus dem Text des Modells.

## Bilder und Screenshots (`pictures.py`)

Mit Strg+V, Ziehen oder dem Bild-Knopf kommen bis zu vier Bilder in eine Nachricht. Die App verkleinert sie auf höchstens 1536 Pixel. Sie liegen im Ordner des Chats und verlassen den PC nicht.

- Nur Modelle mit Bild-Teil (`mmproj`) sehen Bilder. Im Modellmenü steht dort „sees pictures“. Bei anderen sagt Volta das, bevor etwas geladen wird.
- Der Bild-Teil kostet rund 1 GB Speicher. Darum lädt Volta ihn erst beim ersten Bild und startet das Modell dafür einmal neu.
- Wird der Kontext voll, vergisst Volta alte Bilder zuerst.
- Unter Linux gibt die Oberfläche ein Bild aus der Zwischenablage nicht immer weiter. Dann liest der Kern es mit `wl-paste` oder `xclip`, nur nach Strg+V.

## Befehle mit `/`

`/mcp`, `/stats`, `/model`, `/think`, `/clear`, `/unload`, `/diff`, `/tools`, `/map`, `/docs` und `/help` wirken sofort und brauchen kein Modell, sie gehen auch während einer Arbeit. Bekannte Namen anderer Programme führen zum selben Befehl, etwa `/cost`, `/context` und `/new`. `/review`, `/commit`, `/test`, `/explain` und `/init` sind dagegen fertige Aufträge ans Modell. `/stats` zeigt nur Gemessenes: Tokens, Tempo, Arbeitszeit, Werkzeuge und wie voll der Kontext ist.

## Formeln

Antworten und Dokumente zeigen LaTeX: `$…$`, `$$…$$`, `\(…\)`, `\[…\]` und Blöcke mit `latex`. `app/ui/math.js` übersetzt es in MathML, das jeder Browser-Kern selbst zeichnet, ohne Bibliothek. Kennt es einen Befehl nicht, zeigt es den Quelltext und rät nicht. Geldbeträge und Shell-Variablen wie `$HOME` bleiben Text.

## Laden: Voltas Säule

Während das Modell lädt, stapeln sich im Gespräch Scheiben aus Kupfer, Zink und nassem Tuch wie in Voltas Batterie von 1800. Am Ende springt ein Funke. Wie schnell der Stapel wächst, richtet sich nach der letzten Ladezeit dieses Modells (`loads.json` im Datenordner). Das ist eine Schätzung, darum steht dort keine Prozentzahl. Wer im System weniger Bewegung eingestellt hat, sieht den Stapel ohne Animation. Bei „Unload“ geht der Stapel Scheibe für Scheibe wieder ab.

## Kleine Hilfen für das Modell

- `run` mit `server`: startet einen oder mehrere Server, wartet, bis sie lauschen, führt den Befehl aus und beendet sie. Nötig, weil jeder Befehl sein eigenes Netz hat. Unter Windows noch nicht.
- `ask_user`: eine Frage mit zwei bis vier Antworten oder freiem Text.
- `remember`: eine Notiz für spätere Gespräche in `AGENTS.md`. Fragt immer, weil sie in jedem Gespräch gilt.
- `outline`: nur Funktionen, Klassen und Überschriften mit Zeilennummern, für eine Datei oder einen Ordner. Spart Kontext vor dem Lesen großer Dateien.
- Prüfung nach Änderungen (`auto_check`, kein Werkzeug des Modells): `cargo check`, `tsc` oder `go vet` läuft von selbst, höchstens 30 Sekunden. Nur in der Sandbox und erst, wenn der Nutzer Befehle für die Sitzung erlaubt hat, denn ein Build kann Code des Projekts ausführen. Fehler bekommt das Modell sofort, sie stehen auch in der Landkarte. In Python sucht Volta ohne Befehl nach Syntaxfehlern und Namen, die nirgends definiert sind.
- `edit_file` mit `all`: alle Stellen auf einmal, zum Beispiel zum Umbenennen.

## Arbeitsspeicher

`keeper.py` schaut alle 2 Sekunden nach, für Volta und Euler:

- Ein Modell ohne Auftrag wird nach 10 Minuten entladen, bei unter 1,5 GB freiem Speicher schon nach 30 Sekunden. Einstellbar in `bench.toml` unter `[memory]` (`idle_minutes`, `low_mb`).
- Während eines Auftrags entlädt es nie. Wird der Speicher knapp, warnt es und nennt die größten Programme, schließt aber keines.
- Ein wartender Auftrag geht vor.

Laden (`loading.py`, nur Linux mit neuem Kernel): Am 24.12.2026 dauerte das Laden von Qwen4 35B-A3B zweimal 78 bis 90 statt 12 bis 17 Sekunden. Ein weiterer Hänger wurde aufgezeichnet: Dateicache und Grafikspeicher füllen zusammen den ganzen Arbeitsspeicher, dann lagert Linux das halb geladene Modell wieder aus (Grafikspeicher von 13 auf 4 GB), obwohl 13 GB Dateicache frei werden könnten. Warum das nur manchmal passiert, ist offen. Volta und Euler brechen einen solchen Ladevorgang nach frühestens 12 Sekunden ab, schaffen Platz und laden einmal neu. Im aufgezeichneten Fall dauerte das zusammen 46 Sekunden, noch mit späterem Abbruch. Messwerte jedes Ladevorgangs: `loads.jsonl` neben `server.log`.

## Geprüft

Ein echter Lauf an `experiments/lens/demo/kasse_kaputt`: richtige Zeile gefunden, geändert, Programm neu gestartet, 109 Sekunden mit Laden, Modell Qwen4 35B-A3B (IQ2_S). Ein zweiter Lauf mit Qwen3.6 35B-A3B (Q3_K_XL) über die App-Schnittstelle brauchte 152 Sekunden mit Laden. Das Modell änderte zuerst die Ausgabedatei statt des Programms, seitdem steht dazu eine Regel im System-Prompt. Freigabe, Rückgängig, Stopp und Entladen gingen. Ein leichtes Beispiel, kein Beleg für große Projekte. Windows ist ungetestet.

## Offen

Anmeldung bei MCP-Servern über den Browser (OAuth), `bench serve` als Knopf in der App, Test auf Windows, Sandbox für macOS.

## Terminal-App, Bilder von Werkzeugen, Kontext (1.1)

- **`hokusai`** (`terminal.py`) öffnet Volta im aktuellen Ordner, `hokusai --continue` das letzte Gespräch. Eigene Tasten- und Zeilenlogik, nur `rich`, keine neue Abhängigkeit. Oberfläche auf Englisch wie die App. Das Wasser über der Eingabe zeigt, wie viel Volta gerade tut. Mit einem Auftrag auf der Kommandozeile oder ohne echtes Terminal antwortet weiter die schlichte Ausgabe (`studio.terminal`). Der Befehl heißt nicht `volta`, weil es ein bekanntes JavaScript-Werkzeug mit diesem Namen gibt.
- **Auswahl im Terminal**: `/` öffnet die Befehle, `/model`, `/think`, `/context`, `/chats` und `/mcp` öffnen Listen (Pfeile, Enter, Tippen sucht, Esc schließt). Shift+Tab wechselt zwischen Fragen und Ändern. `/clear` leert auch den Bildschirm.
- **Befehl nach der Installation** (`shortcut.py`): `.deb` und `.rpm` bringen `/usr/bin/hokusai` mit. Unter Windows (`WindowsApps\hokusai.cmd`), macOS und beim AppImage schreibt die App beim Start einen kleinen Starter. Fremde Dateien ersetzt sie nie.
- **Bilder von MCP-Werkzeugen** gehen verkleinert (1024 Pixel) nach den Ergebnissen als Nachricht an das Modell. Hat das laufende Modell seinen Seh-Teil nicht geladen, wird es beim ersten Bild einmal neu geladen. Server, die Bilder liefern, stehen in `showing.json`; nennt ein Auftrag einen davon, lädt der Seh-Teil gleich mit. Ein Modell ohne Seh-Teil erfährt, dass es das Bild nicht beurteilen kann.
- **Kontext** ist wählbar, 16k bis 256k oder „Maximum“ (so viel wie passt), Standard 32k. Neben dem Modell in der App, `/context` im Terminal, gespeichert in `settings.json` für beide. Bei Modellen mit n-Gramm-Tabelle (Qwen4) merkt sich `memstore` den Bedarf pro Token beim ersten Laden, vorher gilt eine vorsichtige Schätzung.
- **Updates** (`update.py`): fragt einmal am Tag die GitHub-Releases, installiert nur auf Klick oder mit `/update` und nur mit passender SHA-256. AppImage wird ersetzt, `.deb`/`.rpm` über `pkexec`, Windows und macOS öffnen das geprüfte Installationsprogramm, `uv` und `pipx` installieren den Tag neu. Entwürfe und Vorabversionen zählen nicht.
- Der **Live-Link** ist entfernt. Es gibt keinen Weg mehr, auf dem Hokusai Ergebnisse versendet.

## 1.2: Hooks

`hooks.py`. Eigene Befehle des Nutzers, die an festen Stellen von selbst laufen. Sie stehen in `<data_dir>/volta/hooks.json` in der Form von Claude Code, vorhandene Hooks lassen sich also übernehmen. Bedienung: in der App unter Tools, im Terminal mit `/hooks`.

| Moment | Wann | Exit-Code 2 bewirkt |
|---|---|---|
| `PreToolUse` | vor einem Werkzeug | der Aufruf findet nicht statt, das Modell liest den Grund |
| `PostToolUse` | nach einem Werkzeug | das Modell liest die Ausgabe |
| `UserPromptSubmit` | bei einem neuen Auftrag | der Auftrag endet; sonst liest das Modell die Ausgabe mit |
| `Stop` | wenn Volta fertig ist | Volta arbeitet weiter, höchstens dreimal |
| `Notification` | wenn Volta etwas fragt | nichts, niemand wartet darauf |

- Ein Hook bekommt JSON auf der Standardeingabe, mit den Werkzeugnamen und Feldern von Claude Code (`Edit`, `Bash`, `file_path`, `command`). Zeitlimit 60 s, mit `timeout` bis 600 s.
- Ändert ein Hook die Datei nach Volta noch einmal (Formatierer), steht der endgültige Text in der Karte und „Rückgängig“ geht weiter.
- Ein Hook, der abstürzt oder zu lange braucht, hält die Arbeit nicht auf. Er wird rot angezeigt. Als Schutz taugt darum nur ein Hook, der funktioniert.
- Hooks laufen mit allen Rechten des Nutzers außerhalb der Sandbox und ohne Rückfrage. Darum zählt nur die Datei des Nutzers. Ein Projekt kann keine eigenen Hooks mitbringen, auch `.claude/settings.json` wird nicht gelesen.

### Modus „Auto“

`danger.py`. Dateien ändert Volta direkt, Befehle prüft es vorher mit festen Regeln. Harmloses läuft sofort, sonst fragt Volta und nennt den Grund. Gefragt wird bei Löschen (außer Build-Ordnern), Überschreiben mit `>`, Git-Befehlen, die Arbeit verwerfen können, `push` und `publish`, Administratorrechten, Systembefehlen, Schlüsseldateien, eingebettetem Code, den man nicht lesen kann, und immer bei Internet. Skripte des Projekts (`.sh`, `.py`, `.js`) liest die Prüfung mit.

- Regeln statt Modell: keine Wartezeit, und eine Webseite kann sie nicht überreden.
- Die Prüfung ist ein Filter und keine Mauer. Unter Linux und neuem Windows ist die Sandbox die Mauer. Unter älterem Windows und macOS gibt es keine, dort laufen nur bekannte Programme von selbst (lesen, bauen, testen). Bauen und Testen führt Code des Projekts aus, auch solchen, den Volta gerade geschrieben hat.
- Ein früheres „immer“ gilt im Modus Auto nicht für Gefährliches.

## 1.3: Pläne für lange Aufträge

`plans.py`, `Agent.follow`. Modus „Plans first“ oder `/plan`.

- **Planen:** Das Modell bekommt nur lesende Werkzeuge und `submit_plan`. Jeder Teil hat Titel, Aufgabe und einen Prüfbefehl. Der Nutzer kann alles ändern, bevor es losgeht.
- **Arbeiten:** Jeder Teil ist ein eigener Auftrag mit frischem Gespräch: Ziel, Plan, Ergebnisse der fertigen Teile, dieser Teil. „Rückgängig“ gilt dadurch pro Teil. Hinweise des Nutzers während der Arbeit gehen auch an die späteren Teile.
- **Prüfen:** Volta führt den Prüfbefehl selbst aus, mit denselben Rückfragen wie jeder Befehl. Schlägt er fehl, repariert das Modell bis zu dreimal, danach hält Volta an. Lehnt der Nutzer den Prüfbefehl ab oder fehlt er, zählt das Wort des Modells.
- **Fortsetzen:** Der Stand liegt in `plan.json` im Ordner des Chats. Nach Stopp oder Absturz geht es beim ersten offenen Teil weiter.
- Grenze: Den Prüfbefehl schreibt das Modell. Ein schwacher Prüfbefehl beweist wenig, darum steht er sichtbar im Plan.

## 1.3: Skills

`skills.py`. Ordner mit `SKILL.md` im Format von Claude Code. Im System-Text stehen nur Namen und Beschreibungen (höchstens 24), den Text lädt das Werkzeug `skill`. Der Nutzer startet einen mit `/name`, `/learn` schreibt einen aus dem laufenden Chat.

- Reihenfolge bei gleichem Namen: eigener Ordner, `~/.claude/skills`, dann das Projekt. Ein Projekt kann einen Skill des Nutzers also nicht ersetzen.
- Ein Skill gibt keine Rechte. Weitere Dateien eines Skills kann das Modell lesen, aber nicht ausführen.

### Was der erste echte Einsatz gezeigt hat (24.12.2026)

Volta hat drei kleine Fehler in sich selbst behoben, mit Plan und einem Skill für die Tests. Je ein Lauf, also Beobachtungen und keine Messung.

- Qwen3.5 9B übersah die Liste der Skills im System-Text. Darum steht sie jetzt auch direkt am Auftrag, und nach dem zweiten fehlgeschlagenen Befehl erinnert Volta noch einmal daran.
- Befehle aus Skills übernimmt der Plan wörtlich.
- Schlagen sechs von acht Befehlen fehl, soll das Modell nachfragen oder aufhören.
- Der letzte Teil probiert das ganze Ziel wie ein Nutzer aus. Vorher endete ein Plan mit 27 grünen Tests und einem Programm ohne Befehle.
- Befehle, die außerhalb des Projekts schreiben, lehnt Volta mit Sandbox sofort ab und nennt den Projektordner. Ein Ja des Nutzers hätte dort nichts bewirkt.

## 1.3: Lange Aufträge mit viel Lesen

Anlass: Die Analyse von 14 Issues endete nach 100 Schritten ohne eine Zeile Ergebnis. Rund zwei Drittel der Zeit gingen in Wiederholungen und in die Suche nach einem fehlenden Paket.

- **Warnung vor dem Vergessen:** Ab der Hälfte des Kontexts erfährt das Modell, dass alte Ergebnisse bald wegfallen (`FULL`). 15 und 5 Schritte vor dem Ende soll es das Ergebnis schreiben (`LATE`).
- **Notizen:** Das Werkzeug `note` hält Funde des laufenden Auftrags fest. Sie bleiben beim Kürzen stehen und gehen bei Plänen an alle folgenden Teile, auch aus der Planung. `remember` ist etwas anderes: Regeln für spätere Chats in AGENTS.md.
- **Nichts doppelt lesen:** Steht derselbe unveränderte Text noch im Gespräch, kommt nur ein Verweis. Fragt das Modell danach noch einmal, bekommt es ihn.
- **Fehlende Pakete:** Volta nennt jedes einmal, mit dem einzigen Weg (Download mit Erlaubnis). Nach einem Nein fragt es im selben Auftrag nicht noch einmal, außer der Nutzer schreibt dazwischen.

## 1.3: Eigene Seiten öffnen (`browser.py`)

- Werkzeug `open_page(path, steps, phone)`: öffnet eine HTML-Datei des Projekts in einem echten Browser ohne Fenster, führt Schritte aus (`click`, `type`, `press`, `hold`, `wait`, `scroll`) und meldet Fehler, fehlende Dateien, Konsole, sichtbaren Text und Bedienelemente. Modelle mit Bild-Teil bekommen dazu das Bild, dafür lädt das Modell beim ersten Mal neu.
- **Ohne neue Abhängigkeit.** Chrome, Edge, Brave, Chromium und Firefox können selbst ein Bild speichern, sobald eine Seite geladen ist. Unser Server setzt ein Skript in die Seite, das das Laden mit einem spät beantworteten Bild anhält. In dieser Zeit laufen die Schritte. Ohne Browser gibt es das Werkzeug nicht.
- **Sicherheit:** leeres Profil, also keine Anmeldungen. Alle Adressen außer unserem Server werden über die Proxy-Einstellung abgelehnt, auch andere Programme auf demselben PC. Darum fragt Volta nicht nach.
- Tasten und Klicks sind nachgemacht (`isTrusted` ist falsch). Vollbild, Zwischenablage und Ton lassen sich so nicht prüfen. Seiten mit eigenem Server (Flask, Vite) gehen noch nicht.
- Höchstens 12 Schritte und 40 Sekunden. Eine Endlosschleife wird als solche gemeldet.
- Geprüft unter Linux mit Firefox und Chrome 159. Edge unter Windows und macOS noch nicht.

## 1.3: Bessere Reparaturen mit kurzem Auftrag

Ziel: „Fix das“ reicht als Auftrag. Drei Dinge gibt das Gerüst vor, statt auf das Modell zu hoffen:

- **Vorgehen bei Fehlern** (`REPAIR`): Klingt der Auftrag nach einem Fehler, bekommt das Modell die Schritte dazu. Zuerst den
  Fehler nachstellen, dann der falschen Angabe bis zur Ursache folgen, nach demselben Fehler an anderen Stellen suchen und einen Test dalassen.
- **Linter nach jeder Änderung**: Nutzt das Projekt selbst ruff, läuft es nach Änderungen an Python-Dateien von allein mit.
- **Blick auf die eigene Arbeit** (`REVIEW`): Ab acht geänderten Zeilen Code legt Volta dem Modell vor dem Ende den ganzen
  Unterschied vor, mit Fragen wie „Ursache oder nur Sichtbares repariert?“. Einmal pro Auftrag, beim Plan einmal pro Teil.

- **Anstoß**: Nach 14 Blicken ohne einen Versuch soll das Modell bei einer Reparatur testen oder ändern.
- **Keine Ersatzbauten**: Fehlt ein Paket und der Nutzer lehnt den Download ab, sagt Volta am Ende, was es nicht prüfen konnte.

Beobachtet am 2026-12-24 mit Qwen4 35B an unseren eigenen Issues, Auftrag jeweils „Fix issue N“, je ein Versuch: Issue 4 war zuerst
nur im Test gelöst, weil der Test den gelesenen Wert erfunden hatte. Mit der Frage „Welche Zeile schreibt diesen Wert?“ war es beim zweiten Versuch richtig. Issue 5
wurde übernommen, 3 und 9 haben wir nachgebessert. Etwa zehn Minuten pro Issue. Das ist kein Beweis, nur ein Eindruck.

## Nach 1.6: Voller Kontext

Fehler: Volta kürzte nur alte Werkzeug-Ergebnisse. Lange Gespräche, große neue Ergebnisse und ein neuer Auftrag in einem fast vollen Chat endeten darum mit „exceeds the available context size“.

- **Prüfung vor jeder Anfrage**, nicht nur nach Werkzeugen. Grundlage ist die letzte Zählung des Servers plus eine Schätzung für alles danach.
- **Verdichten in Stufen** (`shorten`, `compact`) ab 70 %: alte Werkzeug-Ergebnisse, dann frühere Aufträge als Zusammenfassung, dann die ersten Schritte des laufenden Auftrags, zuletzt die Mitte der längsten Texte. Der laufende Auftrag, Notizen und Zwischenrufe bleiben.
- **Aufschreiben vor dem Vergessen** (`sum_up`): Bevor gelesene Ergebnisse wegfallen, notiert das Modell in einer eigenen Anfrage ohne Werkzeuge, was es für den Auftrag daraus braucht. Ohne diesen Schritt erfand ein 9B-Modell Werte aus Dateien, die es nicht mehr sah. Eine Warnung allein half nicht, und im laufenden Gespräch arbeitete es einfach weiter, statt zu notieren.
- **Frühere Aufträge** fasst Volta aus dem Protokoll zusammen (Auftrag, letzte Antwort, geänderte Dateien). Einzelheiten aus langen Antworten gehen dabei verloren.
- **Neue Ergebnisse, die das Modell noch nicht gesehen hat,** werden zuletzt gekürzt und nur so weit wie nötig. Buchstaben pro Token misst Volta an den Zahlen des Servers.
- Lehnt der Server trotzdem ab, übernimmt Volta seine Zahlen (`n_prompt_tokens`, `n_ctx`) und kürzt noch einmal. Passt es nach drei Versuchen nicht, sagt die Meldung, was zu tun ist.
