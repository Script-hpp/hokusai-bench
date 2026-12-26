# PRD – Atelier: KI-Modelle als Künstler im Test (Arbeitstitel)

Stand: 2026-12-05 · @Onuralp

## Überblick

Atelier (Arbeitstitel) ist eine Werkstatt mit Galerie für KI-Modelle: Lokale Modelle und mitgebrachte Agenten bekommen dieselben Aufträge – Pixel-Art zeichnen, 3D-Modelle bauen, Code schreiben, Werkzeuge bedienen – und die App misst, wie schnell und wie gut sie das tun. Die Ergebnisse hängen wie in einer Ausstellung nebeneinander, vergleichbar zwischen Personen und Geräten. Die App erkennt selbst, welche Modelle, Agenten und Fähigkeiten vorhanden sind, und fragt nur nach, was sie nicht herausfinden kann.

**Gestaltung:** Alles folgt dem Bild eines Ateliers. Modelle sind Künstler, Aufgaben sind Aufträge, ein Lauf ist eine Sitzung, der Bericht ist eine Vernissage: gerahmte Sprites und Renders an einer Galeriewand, Werkschilder mit Tempo und Punkten, eine Pixel-Schrift für Überschriften und eine feste Palette als Farbschema. In der Kommandozeile begrüßt ein kleines Pixel-Art-Banner, und eine Live-Staffelei im Browser zeigt, wie ein Modell gerade zeichnet.

**Problem:** Heute misst jeder anders. Werte wie „30 t/s“ hängen von Einstellungen ab (mmap, ausgelagerte Schichten, Kontextlänge, Netzteil), Qualitätstests werden von Hand bewertet, und Ergebnisse von verschiedenen Laptops lassen sich nicht nebeneinanderlegen. Unsere eigenen Tests haben gezeigt: Allein `-lm none` statt mmap hat das Prompt-Einlesen von 376 auf 812 t/s verdoppelt.

## Zweck und Rahmen (Stand 2026-12-05)

- **Wozu:** Hokusai misst, wie gut lokale Modelle (und später mitgebrachte Agenten) auf einem PC laufen und Aufträge lösen. Langfristig soll es helfen, **Assets für eigene Spiele** zu erzeugen. Wie diese Asset-Erzeugung aussehen wird, ist noch offen.
- **Uni:** Das Projekt läuft parallel zum ersten Semester. Dort geht es um Projektmanagement und Projektplanung, nicht um dieses Werkzeug. Es gibt keine Abgabe, keinen Termin und keine Vorgabe, die von Atelier abhängt. Atelier entsteht aus Spaß und Interesse.
- **Assets im Uni-Projekt (2026-12-05, noch unsicher):** Ob eigene Assets zum Semesterprojekt gehören, ist offen; die Vorbereitung lohnt sich trotzdem. Falls ja, gilt: Assets dürfen nur von **lokalen** Modellen stammen, keine Cloud-KI, und es muss **nachweisbar** sein, dass sie aus unseren eigenen Aufträgen (Prompts) kommen. Daraus folgt ein Herkunftsnachweis pro Asset (offene Frage unten).
- **Kein festes Spiel:** Es steht nicht fest, welches Spiel entsteht. Die Monster-Aufträge und das Bestiarium im Stil von Monster-Sammelspielen sind ein Experiment, keine Entscheidung für ein solches Spiel.
- **Folge für die Planung:** Prioritäten setzt der Projekt-Owner nach Interesse. Benchmark-Qualität (vergleichbar, ehrlich, reproduzierbar) und Wege zu brauchbaren Spiel-Assets gehen vor Termindruck.

## Ziele

> **Neuausrichtung 2026-12-03:** Atelier wird primär ein Benchmark für die PC-Leistung beim Ausführen lokaler Modelle, als Desktop-App (Tauri) mit Modell-Download von Hugging Face und freiwilliger Online-Rangliste. Die Aufträge (Pixel-Art, Tool-Use, Qualität) bleiben als zweiter Teil. Details, Referenz-Modelle und Reihenfolge: [plan-app-baukasten.md](plan-app-baukasten.md).

- **PC-Score:** Feste Referenz-Modelle in fünf Stufen (XS–XL), per Hash geprüft, messen die Leistung des Geräts; absolute Punkte ohne Bezugsgerät (100 Punkte ≈ 10 t/s Antwort, Details im Plan).
- **Weitere Aufträge:** Neben Pixel-Art (D) auch 3D-Szenen (E) und Vektor-Design als SVG (F), automatisch geprüft; das Motiv schätzt zusätzlich eine lokale Bild-Jury.
- **Desktop-App mit Modell-Katalog:** Modelle und llama.cpp-Builds direkt aus der App laden, mit Anzeige, ob ein Modell auf den PC passt.
- **Online-Rangliste:** Ergebnisse freiwillig hochladen und mit anderen Geräten vergleichen.
- Ein Lauf liefert Tempo, Qualität, Tool-Zuverlässigkeit und Kosten pro Modell – automatisch bewertet, ohne Handarbeit.
- Lokale Modelle und mitgebrachte Agenten (Bring Your Own Agent: z. B. Claude Code, Codex CLI, Gemini CLI, opencode) lösen dieselben Aufträge mit denselben Werkzeugen.
- Kein Fremdprogramm nötig: eine eigene Pixel-Leinwand ersetzt Aseprite.
- Läuft auf Linux (zuerst), Windows (danach) und macOS (zum Schluss).
- Ergebnisse verschiedener Personen lassen sich zu einer gemeinsamen Galerie zusammenführen.
- Ein Offline-Modus garantiert, dass nichts das Gerät verlässt.

## Nicht-Ziele (vorerst)

- Keine eigenen Cloud-API-Anbindungen: Cloud-Modelle kommen nur über den Agenten, den jemand mitbringt (spätere Phase).
- Kein eigener Inferenz-Server: Lokale Modelle laufen über vorhandene Server (llama.cpp, Ollama, LM Studio, vLLM).
- Kein Training oder Fine-Tuning. (Die Online-Rangliste ist seit 2026-12-03 Ziel, nicht mehr Nicht-Ziel; bis sie steht, wird per Datei geteilt.)
- Kein vollwertiges Zeichenprogramm: Die Leinwand ist für Modelle gebaut, Menschen schauen nur zu.

## Zielgruppe & Nutzungsszenarien

Hauptnutzer sind Studierende mit eigenen Laptops, die ohne Vorwissen über llama.cpp-Optionen vergleichbare Zahlen liefern sollen.

| Person | Gerät (Beispiel) | Was sie will |
|---|---|---|
| Projekt-Owner | Galaxy Book6 Pro, Arc B390, 32 GB, Fedora | Bestes lokales Modell für eigene Spiel-Assets finden, PC-Leistung vergleichen |
| Kommiliton:innen | Mac mit Apple Silicon, Windows mit NVIDIA, Linux mit AMD | Eigenes Gerät einordnen, ohne Optionen zu kennen |
| Projektpartner | zweiter Laptop (ähnliches Modell) | Zwei-Laptop-Setup (RPC oder Arbeitsteilung) messen |
| Betreuer:in | keins | Nachvollziehbaren Bericht lesen, Offline-Nachweis sehen |

### Kernszenarien

1. **Schnellcheck (≤ 15 min):** Installieren, `bench detect`, `bench run --suite quick` – am Ende ein Bericht mit Tempo und Grundqualität aller gefundenen Modelle.
2. **Volle Messung (Abend am Netzteil):** Alle Suiten, 3 Wiederholungen, mit und ohne Reasoning.
3. **Vergleich in der Gruppe:** Jede Person schickt ihre Ergebnisdatei, eine Person führt sie mit `bench merge` zu einer Tabelle zusammen.
4. **Lokal gegen Cloud:** Dieselben Aufträge an einen mitgebrachten Agenten (z. B. Claude Code) übergeben und mit den lokalen Modellen vergleichen, inklusive Kosten, soweit der Agent sie meldet.
5. **Projekt-Doku:** Offline-Lauf mit Nachweis, dass kein Netzwerkzugriff stattfand.

## Auto-Erkennung

`bench detect` findet in unter 30 Sekunden Hardware, Server, Modelle und Cloud-Zugänge und prüft danach mit kurzen Testanfragen, was jedes Modell wirklich kann. Das Ergebnis ist ein Geräteprofil plus eine Fähigkeits-Matrix, auf die alle Suiten zugreifen.

### 1. Was erkannt wird

| Bereich | Was | Wie |
|---|---|---|
| Hardware | OS, CPU, RAM, GPU, GPU-Speicher (gesamt/frei), Unified Memory ja/nein | Linux: `/proc`, `/sys`; Windows: WMI/DXGI; macOS: `sysctl`; dazu `nvidia-smi`, `rocm-smi`, `llama-cli --list-devices` |
| Stromzustand | Netzteil oder Akku, Energieprofil | Linux: `/sys/class/power_supply`, `tuned-adm`/`powerprofilesctl`; Windows: `powercfg`; macOS: `pmset` |
| Laufzeiten | llama.cpp (Pfad, Commit, Backend: Vulkan/CUDA/Metal/ROCm/SYCL), Ollama, LM Studio, vLLM | PATH, bekannte Ordner, `--version` |
| Laufende Server | OpenAI-kompatible Endpunkte | Ports prüfen: 8080 (llama-server), 11434 (Ollama), 1234 (LM Studio), 8000 (vLLM), 1337 (Jan); weitere per Konfig |
| Modelldateien | GGUF-Dateien mit Architektur, Parametern, aktiven Parametern (MoE), Quantisierung, Kontextlänge, mmproj vorhanden | Ordner wie `~/llm-bench/models`, `~/.cache/llama.cpp`, `~/.cache/huggingface`, `~/.lmstudio/models`; GGUF-Header lesen, ohne das Modell zu laden |
| Mitgebrachte Agenten (BYOA) | Claude Code, Codex CLI, Gemini CLI, opencode, Goose u. a.: Version, Headless-Modus, MCP-Unterstützung | Programme im PATH, `--version`, bekannte Konfig-Ordner; im Offline-Modus übersprungen |
| Zeichen- und 3D-Werkzeuge | Eigene Leinwand (immer da), Blender (optional) | Blender im PATH bzw. Standard-Installationsorten |

### 2. Fähigkeits-Prüfung pro Modell

Jede Fähigkeit wird mit einer winzigen Testanfrage geprüft, statt der Modellkarte zu glauben. Alle Prüfungen zusammen kosten pro Modell unter 2.000 Tokens.

| Fähigkeit | Testanfrage | Bestanden, wenn |
|---|---|---|
| Tool-Calling | Ein Dummy-Tool `get_weather(city)` plus passende Frage | Strukturierter `tool_calls`-Eintrag mit gültigem JSON und richtigem Argument |
| Parallele Tool-Calls | Zwei Tools, die beide nötig sind | Beide Aufrufe in einer Antwort |
| JSON-Schema | `response_format` mit kleinem Schema | Antwort parst und erfüllt das Schema |
| Vision | 32×32-PNG mit rotem Quadrat, Frage nach der Farbe | Antwort nennt Rot |
| Reasoning | Normale Frage | Antwort enthält ein Reasoning-Feld; Abschalten per `enable_thinking`/`reasoning_budget` wird ebenfalls getestet |
| Kontextlänge | – | Aus `/props` bzw. GGUF-Metadaten gelesen |
| Messwerte | Gestreamte Antwort | Server liefert Token-Zählung und Zeiten (bei llama.cpp das `timings`-Feld) |

Bei mitgebrachten Agenten prüft die App stattdessen mit einem Mini-Auftrag: Lässt sich der Agent ohne Rückfragen starten (Headless-Modus), kann er den Atelier-MCP-Server einbinden, und meldet er Tokens und Kosten in einer maschinenlesbaren Ausgabe?

**Regeln**

- Eine Suite, die eine fehlende Fähigkeit braucht, wird für dieses Modell übersprungen und im Bericht als „nicht unterstützt“ markiert – nicht als 0 Punkte. Mit `--force` läuft sie trotzdem.
- Erkannte Werte werden angezeigt und lassen sich in `bench.toml` überschreiben, falls die Erkennung irrt.

### 3. Auto-Tuning für lokale GGUF-Modelle (ab Meilenstein 2)

Die App sucht für jedes lokale Modell selbst die schnellsten Startoptionen, statt sie dem Nutzer zu überlassen. Sie vergleicht Modellgröße mit freiem GPU-Speicher und probiert kurz die Kombinationen aus Ladeart (`-lm none` vs. mmap), ausgelagerten MoE-Schichten (`-ncmoe 0,1,2,4`) und Kontextgröße. Die beste Kombination wird gespeichert und für alle weiteren Läufe genutzt – im Bericht steht, welche gewählt wurde.

## Benchmark-Suiten

Vier Suiten bauen aufeinander auf; jede Aufgabe hat einen automatischen Prüfer, damit kein Ergebnis von Hand bewertet werden muss (Ausnahme: optionale Schulnote bei Bildern und 3D).

| Suite | Misst | Braucht | Dauer pro Modell (quick / full) |
|---|---|---|---|
| A · Tempo | Prompt-Einlesen, Antwort-Tempo, Zeit bis zum ersten Token | nichts | 2 / 8 min |
| B · Qualität | Richtigkeit bei Logik, JSON, Code, Pixel-Raster, Vision, langem Kontext | JSON-Schema; Vision nur für Vision-Modelle | 5 / 30 min |
| C · Tool-Use | Gültige Tool-Calls, richtige Argumente, Aufgabe gelöst, Schritte | Tool-Calling | 3 / 15 min |
| D · Aufträge | Echte Werke: Sprites auf der eigenen Leinwand, 3D-Modelle in Blender | Tool-Calling; Blender nur für 3D | – / 45 min |

### A · Tempo

- **Lokale GGUF-Dateien:** `llama-bench` mit festen Werten: Prompt 4096 Tokens, Antwort 128 Tokens, Kontext leer und mit 8192 Tokens, Startoptionen aus dem Auto-Tuning.
- **Laufende Server und Cloud:** Gestreamte Standardanfragen (kurz, 4K-Prompt, 600-Wörter-Antwort). Gemessen werden Zeit bis zum ersten Token, Prompt-t/s, Antwort-t/s und Gesamtzeit; bei llama.cpp aus dem `timings`-Feld, sonst aus Zeitstempeln und Token-Zählung.
- **Dauerlast (full):** 5 Minuten durchgehend generieren und den Abfall der t/s über die Zeit messen (im Test fiel Qwen von 30 auf 24 t/s).

### B · Qualität

| Aufgabe | Beispiel | Prüfer |
|---|---|---|
| Logik | Typ-Schaden: Feuer gegen Wasser mit 40, Wasser gegen Feuer mit 30 | Zahlen aus der Antwort mit der Lösung (20/60) vergleichen |
| JSON | 3 Monster nach Schema | Parsen + Schema-Validierung |
| Code | LRU-Cache mit TTL und Threads | Eigene, versteckte Tests gegen den Code des Modells; Bestehensquote 0–100 %. Die Tests des Modells zählen nicht (im Test waren sie selbst falsch) |
| Pixel-Raster | 16×16-Wassermonster mit vorgegebener Palette | Raster-Prüfer: Größe, Palette, Symmetrie, geschlossener Umriss, Streupixel → 0–100 Punkte |
| Vision | Sprite mit eingebautem Fehler zeigen | Antwort nennt den Fehler (Schlüsselwörter) |
| Langer Kontext | Fakt in 8K bzw. 16K Tokens Text versteckt | Fakt richtig wiedergegeben |

### C · Tool-Use

Scheintools mit festen Antworten (Inventar, Preise, Bestellung, Taschenrechner) laufen komplett lokal, damit jeder Lauf gleich ist.

- **Einzelaufruf:** ein Tool, richtige Argumente.
- **Kette:** drei Tools nacheinander, das Ergebnis des einen ist Eingabe des nächsten.
- **Parallel:** zwei unabhängige Aufrufe in einer Antwort.
- **Fehlerbehandlung:** Tool meldet einen Fehler, das Modell muss die Argumente korrigieren und neu aufrufen.
- **Zurückhaltung:** Frage, für die kein Tool nötig ist – jeder Aufruf ist ein Fehler.

Kennzahlen: Anteil gültiger Aufrufe, Anteil richtiger Argumente, Aufgabe gelöst ja/nein, Schritte gegenüber dem Optimum, überflüssige Aufrufe.

### D · Aufträge mit Werkzeugen (Meilenstein 3)

Alle Künstler arbeiten mit denselben Werkzeugen, die der Atelier-MCP-Server bereitstellt. Lokale Modelle steuert ein fester, eigener Agent-Loop; mitgebrachte Agenten (BYOA) binden denselben MCP-Server ein und bekommen denselben Auftragstext.

- **Pixel-Art:** 3 Sprites zeichnen (Monster 32×32, Item 16×16, Tile 16×16) mit fester Palette auf der eigenen Leinwand. Das exportierte PNG geht durch denselben Raster-Prüfer wie in Suite B.
- **3D (optional, wenn Blender installiert ist):** 3 eigene 3D-Modelle aus früheren Projekten nach Textbeschreibung nachbauen. Original und Nachbau werden aus 4 festen Kamerawinkeln gerendert; die Überdeckung der Silhouetten (0–100 %) ist die Punktzahl, dazu optional eine Note 1–5. Blender ist kostenlos und läuft auf allen drei Plattformen.
- **Kennzahlen zusätzlich:** Anzahl Schritte, Tool-Fehler, Abbrüche, Zeit bis fertig.

## Die eigene Leinwand (statt Aseprite)

Aseprite ist kostenpflichtig oder muss selbst kompiliert werden – das ist für eine Gruppe von Testern zu viel. Atelier bringt deshalb eine eigene Pixel-Leinwand als MCP-Server mit: reines Python mit Pillow, ohne Fenster, auf Linux, Windows und macOS gleich.

| Werkzeug | Zweck |
|---|---|
| `new_canvas(w, h)`, `set_palette(colors)` | Leinwand und feste Palette anlegen |
| `draw_pixel_map(grid)`, `get_pixel_map()` | Ganzes Raster als Zeichen schreiben und zurücklesen – der Weg für Modelle ohne Vision |
| `draw_pixels`, `line`, `rect`, `ellipse`, `fill` | Einzelne Formen |
| `mirror(axis)`, `outline(color)` | Symmetrie und Umriss in einem Schritt |
| `layers`, `frames` | Ebenen und einfache Animation |
| `preview()` | PNG-Vorschau (vergrößert) für Vision-Modelle |
| `export(png \| spritesheet \| gif)` | Ergebnis für Spiel und Bewertung |
| `check()` | Raster-Prüfer als Werkzeug: Palette, Symmetrie, Umriss – das Modell kann sich selbst kontrollieren |

- **Live-Staffelei:** Eine lokale Webseite (localhost) zeigt jede Änderung sofort – gut für Demos und die Projekt-Präsentation.
- **Aseprite optional:** Wer Aseprite hat, kann später einen Export als `.aseprite`-Datei nutzen; für Messungen ist es nie nötig.

### Erweiterbarkeit

Jede Aufgabe ist eine kleine Datei (Prompt, Einstellungen, Name des Prüfers) plus eine Python-Prüffunktion. Wer mittestet, kann eigene Aufgaben hinzufügen, ohne den Kern zu ändern.

## Fairness & Messprotokoll

Ergebnisse sind nur vergleichbar, wenn alle unter denselben Regeln messen – die App setzt diese Regeln durch und hält Abweichungen im Bericht fest.

| Regel | Wert | Warum |
|---|---|---|
| Wiederholungen | 3 pro Aufgabe (quick: 1) | Antworten streuen; berichtet werden Mittelwert und Streuung |
| Temperatur | fest 0,6, Seed fest, sofern das Modell keinen anderen Wert vorschreibt | Gleiche Bedingungen, trotzdem realistische Antworten |
| System-Prompt | für alle Modelle identisch | Unterschiede kommen vom Modell, nicht vom Prompt |
| Reasoning | jede Aufgabe mit und ohne Denken, wo abschaltbar | Im Test: ohne Denken 5× schneller bei gleicher Qualität |
| Aufwärmen | 1 verworfener Lauf vor jeder Messung | Shader-Kompilierung verfälscht den ersten Lauf |
| Pause | 20 s zwischen Modellen | Laptop kühlt ab, Drosselung verfälscht weniger |
| Zeitlimit | pro Aufgabe fest (z. B. 5 min) | Endlosschleifen gelten als nicht gelöst |

### Zustand des Geräts wird mitgeschrieben und geprüft

- Netzteil oder Akku: Im Akkubetrieb warnt die App und markiert die Messung als „nicht vergleichbar“.
- Freier GPU-Speicher vor dem Start, Energieprofil, Treiber- und llama.cpp-Version.
- Andere Downloads oder hohe CPU-Last im Hintergrund: Warnung (im Test hat ein laufender Download das Prompt-Einlesen halbiert und die Streuung verfünffacht).

### Ehrliche Kennzeichnung

- Schätzwerte, abgebrochene Läufe und übersprungene Suiten erscheinen im Bericht als solche, nie als 0 oder als Erfolg.
- Jede Zahl im Bericht lässt sich bis zum Rohprotokoll des Laufs zurückverfolgen.

## Ergebnisse, Berichte & Vergleich

Jeder Lauf erzeugt einen Ordner mit Rohdaten und einem fertigen HTML-Bericht; mehrere Personen führen ihre Ergebnisse per Datei zusammen, ohne Server.

### Ausgaben pro Lauf (`results/<datum-uhrzeit>/`)

| Datei | Inhalt |
|---|---|
| `profile.json` | Geräteprofil und Fähigkeits-Matrix aus `bench detect` |
| `runs.jsonl` | Eine Zeile pro Versuch: Modell, Aufgabe, Einstellungen, Tokens, Zeiten, Punkte, Fehler, Kosten, vollständige Antwort |
| `summary.csv` | Mittelwerte und Streuung pro Modell und Aufgabe, für Excel oder Sheets |
| `report.html` | Die Vernissage: eigenständige Galerie-Seite ohne Internet – gerahmte Werke jedes Künstlers nebeneinander, Werkschilder mit Tempo und Punkten, Tabellen, Diagramme, Antworten zum Aufklappen |

### Bewertung

- Pro Suite eine eigene Punktzahl (0–100) statt einer einzigen Gesamtnote, damit Stärken sichtbar bleiben.
- Optional ein Projekt-Score mit eigenen Gewichten in `bench.toml`, z. B. Tool-Use 40 %, Pixel-Raster 30 %, Tempo 20 %, Code 10 %.
- Zusätzlich „Qualität pro Minute“: Punkte geteilt durch Zeit – zeigt, ob langes Nachdenken sich lohnt.

### Kosten

- **Mitgebrachte Agenten:** Tokens und Kosten aus deren eigener maschinenlesbarer Ausgabe im Headless-Modus, wo verfügbar; sonst nur Zeit und Ergebnis, im Bericht als „Kosten unbekannt“ markiert.
- **Lokal:** 0 €; optional geschätzter Stromverbrauch in Wh (aus Akku-Entladung oder CPU-/GPU-Sensoren, wo verfügbar), klar als Schätzung markiert.

### Teilen & Zusammenführen

1. `bench export` packt einen Lauf in eine `.benchpack`-Datei (ZIP). Gerätemodell und Hardware bleiben drin; Benutzername, Hostname, IP-Adressen, Pfade und API-Keys werden entfernt.
2. Die Datei wird per Mail, Messenger oder Git geteilt.
3. `bench merge a.benchpack b.benchpack …` erzeugt einen gemeinsamen Bericht: gleiches Modell auf verschiedenen Geräten, alle Modelle auf einem Gerät, und eine Rangliste pro Suite.
4. Ergebnisse mit unterschiedlicher Aufgaben-Version werden getrennt gezeigt, nie vermischt.

## Bedienung (CLI)

Version 1 ist ein Kommandozeilen-Werkzeug `bench`; ein Erstnutzer kommt mit drei Befehlen zum ersten Bericht.

| Befehl | Was er tut |
|---|---|
| `bench detect` | Hardware, Server, Modelle, mitgebrachte Agenten und Fähigkeiten erkennen; zeigt eine Übersicht |
| `bench tune <modell>` | Schnellste Startoptionen für ein lokales GGUF-Modell suchen und speichern |
| `bench run` | Suiten ausführen; Optionen: `--suite quick\|standard\|full\|A,B,C,D` (standard: alle Aufträge, 1 Wiederholung, ein Denk-Modus), `--models`, `--reasoning on\|off\|both`, `--offline` |
| `bench run --agent <name>` | Dieselben Aufträge an einen mitgebrachten Agenten geben, z. B. `--agent claude-code`; Atelier startet ihn headless mit eingebundenem MCP-Server |
| `bench canvas` | Live-Staffelei im Browser öffnen |
| `bench report` | Vernissage (HTML-Galerie) aus einem oder mehreren Läufen erzeugen und öffnen |
| `bench export` / `bench merge` | Ergebnis teilen / Ergebnisse mehrerer Personen zusammenführen |
| `bench tasks` | Aufträge auflisten, neuen Auftrag aus Vorlage anlegen |

### Typischer erster Lauf

1. `bench detect` zeigt z. B.: Arc B390, 23,6 GB GPU-Speicher, Netzteil; llama.cpp (Vulkan) gefunden; 7 GGUF-Modelle; kein Cloud-Key.
2. Die App fragt einmal: Lokale GGUF-Modelle selbst starten? Sie startet dann llama-server pro Modell nacheinander mit den getunten Optionen und beendet ihn danach – nie zwei Modelle gleichzeitig.
3. `bench run --suite quick` läuft ohne weitere Fragen durch und zeigt den Fortschritt pro Modell und Aufgabe.
4. Am Ende öffnet sich `report.html`; ein Abbruch mit Strg+C lässt sich mit `bench run --resume` fortsetzen.

Konfiguration liegt in `bench.toml` (Modell-Ordner, Ports, Agenten, Gewichte, Zeitlimits). Ohne Datei funktioniert alles mit Standardwerten. Zugangsdaten mitgebrachter Agenten bleiben beim Agenten selbst; Atelier liest und speichert sie nie.

> Hinweis: `bench` ist ein Platzhalter – der Befehl bekommt den endgültigen Produktnamen (z. B. `atelier`).

## Architektur & technische Anforderungen

Die App ist ein Python-Paket mit klar getrennten Bausteinen: Erkennung, Ausführung, Prüfung und Bericht sprechen nur über Dateien und schmale Schnittstellen miteinander, damit neue Anbieter oder Aufgaben ohne Umbau dazukommen.

Oberfläche (geplant): Tauri-Desktop-App (Rust), die den Python-Kern als mitgelieferten Hintergrundprozess startet; die CLI bleibt vollständig nutzbar.

Der Runner schickt jeden Auftrag an einen Künstler; beide Arten von Künstlern geben ihre Werke über denselben MCP-Server ab, danach bewerten die Prüfer und die Vernissage stellt aus.

### Technik

- **Python 3.11+** mit wenigen Abhängigkeiten: httpx, rich, jsonschema, Pillow, mcp, platformdirs. Installation mit `uv tool install` oder `pipx`; für Windows später zusätzlich eine einzelne `.exe`.
- **Atelier-MCP-Server als gemeinsame Werkbank:** Leinwand-Werkzeuge, Schein-Tools für Suite C und ein `submit_work`-Werkzeug zum Abgeben. Lokale Modelle und mitgebrachte Agenten nutzen exakt denselben Server.
- **Lokale Modelle:** ein OpenAI-kompatibler Adapter (llama.cpp, Ollama, LM Studio, vLLM) und ein eigener, schlanker Agent-Loop. Der Runner startet und stoppt llama-server selbst und lädt nie zwei Modelle gleichzeitig.
- **Mitgebrachte Agenten:** pro Agent eine kleine Adapter-Datei, die beschreibt, wie er headless gestartet wird, wie der MCP-Server eingebunden wird und wo Tokens und Kosten in seiner Ausgabe stehen. Neue Agenten kommen ohne Änderung am Kern dazu.
- **Plattformunabhängig:** keine Shell-Skripte im Kern, Pfade über platformdirs, Prozesse über subprocess, Hardware-Erkennung mit je einem Modul für Linux, Windows und macOS.

### Datenmodell: ein Versuch (`runs.jsonl`)

| Feld | Beispiel |
|---|---|
| `run_id`, `timestamp`, `task_id`, `task_version` | `code.lru_cache`, `v1` |
| `model`, `provider`, `quant`, `server_flags` | `qwen3.6-35b-a3b`, `llama.cpp`, `UD-Q4_K_XL`, `-lm none -ngl 99` |
| `reasoning`, `temperature`, `seed`, `attempt` | `off`, `0.6`, `42`, `2/3` |
| `prompt_tokens`, `output_tokens`, `reasoning_tokens` | `412`, `1335`, `0` |
| `ttft_s`, `prefill_tps`, `decode_tps`, `total_s` | `0.6`, `812`, `23.9`, `56` |
| `score`, `passed`, `grader_details` | `86`, `false`, `6/7 Tests` |
| `tool_calls_valid`, `tool_calls_total`, `errors` | `5`, `5`, `[]` |
| `cost_usd`, `energy_wh_est` | `0`, `0.4` |
| `device_profile_hash`, `on_ac_power` | `a3f…`, `true` |
| `major_faults` (nur llama-server unter Linux) | `1840` (Seiten, die während des Versuchs von der SSD kamen) |
| `timeline` (nur MCP-Aufträge) | `works/…__1.timeline.json` (Zeitleiste für das Duell, siehe docs/duell.md) |

### Nicht-funktionale Anforderungen

- **Plattformen in fester Reihenfolge:** Linux voll unterstützt ab Meilenstein 1, Windows ab Meilenstein 3, macOS ab Meilenstein 5. Jede Plattform gilt erst als unterstützt, wenn die Quick-Suite dort auf einem echten Gerät fehlerfrei durchläuft.
- Quick-Suite für ein Modell in höchstens 10 Minuten auf einem Laptop wie dem Galaxy Book6 Pro.
- **Abbruchfest:** Jeder fertige Versuch wird sofort gespeichert; `--resume` setzt fort.
- **Reproduzierbar:** Aufträge tragen eine Version und einen Hash; der Bericht nennt beide.
- **Keine Telemetrie;** die App sendet nichts außer den Anfragen an die gewählten Modelle.

## Sicherheit & Datenschutz

- **Offline-Modus (`--offline`):** Atelier verweigert jede Verbindung außer zu localhost und schließt mitgebrachte Cloud-Agenten aus; der Bericht vermerkt den Modus als Nachweis.
- **Code der Modelle läuft nur in einer Sandbox:** eigener Prozess, temporärer Ordner, Zeit- und Speicherlimit, unter Linux ohne Netzwerk.
- Mitgebrachte Agenten arbeiten in einem eigenen, leeren Arbeitsordner und behalten ihre eigenen Berechtigungs-Einstellungen. Atelier schaltet deren Sicherheitsabfragen nie ohne ausdrückliche Zustimmung der Person ab.
- Zugangsdaten der Agenten liest Atelier nie; Protokolle, Berichte und Exporte enthalten keine Schlüssel, Benutzernamen oder Pfade.
- MCP-Werkzeuge sind auf eine Erlaubnisliste und den Projektordner beschränkt.
- Lokale Server binden an `127.0.0.1` und bekommen einen zufälligen API-Key, damit Webseiten im Browser sie nicht ansprechen können.
- **Online-Rangliste:** Upload nur per ausdrücklichem Klick pro Lauf, im Offline-Modus gesperrt; Inhalt wie `.benchpack` (ohne Namen, Hostnamen, IPs, Pfade, Keys). Keine Telemetrie.
- **Downloads** (Modelle, llama.cpp) nur mit fester Version und Hash-Prüfung; ein optionaler HF-Token wird nie protokolliert oder exportiert.

## Meilensteine, Erfolgskriterien & offene Fragen

Fünf Meilensteine folgen der Plattform-Reihenfolge Linux → Windows → macOS; jeder endet mit einem Prüfpunkt, der auf echter Hardware bestanden sein muss. Feste Termine gibt es nicht (siehe „Zweck und Rahmen“).

| Meilenstein | Plattform | Inhalt | Prüfpunkt |
|---|---|---|---|
| **M1 · Linux-Kern** (aktueller Schritt) | Linux | Erkennung, Suiten A (Tempo) und B (Qualität), Rohdaten und einfacher Bericht | Quick-Suite läuft auf dem Galaxy Book für Qwen, gpt-oss und Gemma |
| **M2 · Werkbank** | Linux | Leinwand-MCP mit Live-Staffelei, Suite C (Tool-Use), Auto-Tuning, Vernissage-Design | Ein lokales Modell zeichnet ein 16×16-Sprite über MCP |
| **M3 · Windows und Aufträge** | Windows | Windows-Unterstützung, Suite D Pixel-Art, Export und Zusammenführen | 3 Personen führen ihre Ergebnisse zu einer Galerie zusammen |
| **M4 · Bring Your Own Agent und 3D** | Linux und Windows | Agent-Adapter (zuerst Claude Code), Blender-Aufträge | Derselbe Auftrag lokal und per Agent im selben Bericht |
| **M5 · macOS** | macOS | macOS-Unterstützung (Metal), Feinschliff | Quick-Suite läuft auf einem Mac |

**Neue Reihenfolge ab 2026-12-03** (ersetzt M3–M5, siehe Plan): 1 · Modell-Download und Referenz-Set → 2 · PC-Score → 3 · llama.cpp-Builds laden → 4 · Oberfläche, dann Tauri-App → 4b · Online-Rangliste → Windows, macOS. Baukasten 2 für die Monster-Aufträge läuft parallel. M1 und M2 sind erreicht.

Ein Meilenstein gilt erst als erreicht, wenn sein Prüfpunkt auf echter Hardware bestanden ist.

### Erfolgskriterien

- Mindestens 3 Personen liefern Ergebnisse, die sich ohne Nacharbeit zu einer Galerie zusammenführen lassen.
- Die Quick-Suite erreicht ohne manuelle Optionen mindestens 90 % der Tempo-Werte, die wir von Hand ermittelt haben (Qwen 3.6 auf dem Galaxy Book6 Pro: 812 t/s Prompt, 31,6 t/s Antwort).
- Der Raster-Prüfer stimmt bei einer Stichprobe von 20 Sprites in mindestens 80 % der Fälle mit der Bewertung eines Menschen überein.
- Ein Offline-Lauf ist ohne einen einzigen Netzwerkzugriff nachweisbar.

### Offene Fragen

- [x] Name: **Hokusai Lab** (2026-12-26, siehe [umbenennung.md](umbenennung.md)); vorher **Hokusai Bench** (2026-12-04), Paket und CLI `hokusai-bench`; „Hokusai“ allein ist als Software-Name belegt. Offen: Markenregister von Hand prüfen, Domain sichern, dann umbenennen.
- [x] Server der Rangliste: eigener Coolify-Server des Projekt-Owners.
- [ ] Online-Rangliste: Standort (EU?), Domain, Backups, Datenschutzerklärung.
- [ ] Welche Agenten unterstützt BYOA zuerst? Vorschlag: Claude Code, dann Codex CLI, Gemini CLI, opencode.
- [ ] Wer liefert Beschreibungen und Referenz-Renders der 3 alten 3D-Modelle?
- [ ] Open Source und unter welcher Lizenz, wenn andere mittesten und Aufträge beitragen?
- [ ] Wie werden Ergebnisse ausgetauscht: gemeinsames Git-Repo oder per Datei?
- [ ] Feste Temperatur 0,6 für alle oder die vom Hersteller empfohlenen Werte?
- [x] Abgabetermin der Uni: entfällt. Atelier ist kein Uni-Projekt (2026-12-05, siehe „Zweck und Rahmen“); Meilensteine bekommen keine festen Termine.
- [ ] Herkunftsnachweis für Assets: wie beweisen wir, dass ein Asset von einem lokalen Modell aus unserem Prompt stammt? Vorschlag: Nachweis-Datei pro Asset (Prompt, Modell-Hash, llama.cpp-Build, Seed, alle Werkzeug-Aufrufe, Offline-Vermerk, Bild-Hash), Nachprüfung durch Wiedergabe der Werkzeug-Aufrufe, Hash im Git-Verlauf als Zeitstempel.
- [ ] Asset-Erzeugung für eigene Spiele: welche Asset-Arten (Sprites, Tiles, 3D, Sound?), welches Format, wie viel Handarbeit danach?
