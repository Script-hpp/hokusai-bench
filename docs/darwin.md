# Darwin: Modell passend zum PC

Darwin sucht zu einem Modell die Version (Quantisierung), die Aufteilung auf Grafikspeicher und RAM und die Startoptionen.

## Quantisierung ohne Messung wählen

`bench darwin <repo oder lokaler Name> [--wish fast|balanced|strong] [--json]`

- `quantpeek.py` liest von Hugging Face nur den Kopf jeder GGUF-Datei (einige MB, dann je Version wenige 100 KB). Dort stehen alle Tensoren mit ihrer Größe. Das Modell selbst wird nicht geladen. Ergebnisse liegen in `<data_dir>/quantpeek/`.
- **Verlust:** Ein Bit weniger pro Gewicht macht den Rundungsfehler etwa viermal so groß. Der Fehlerwert ist das Mittel von 4^-Bits über alle Gewichte, mal 35 ergibt die erwartete KL-Divergenz.
- **Aufteilung:** Auf die Karte kommt zuerst, was jedes Token braucht, dann so viele Experten wie passen, der Rest in den RAM.
- **Tempo:** gelesene Bytes pro Token, geteilt durch das Tempo des jeweiligen Speichers. Eine Zahl in Token/s erscheint nur, wenn eine Version des Modells auf diesem PC gemessen ist.
- **Wahl:** kleinste Zeit × e^(Gewicht × Verlust), nur unter Versionen, die höchstens 90 % des Speichers brauchen.

### Prüfung (2026-12-24, Qwen3.6 35B A3B, Bezug Q4_K_XL, `quant.kld`-Text)

| Version | Fehlerwert | KLD gemessen | Faktor | gleiches Top-Token |
|---|---|---|---|---|
| Q4_K_S | 0,0018 | 0,066 | 37 | 90 % |
| IQ4_XS | 0,0061 | 0,236 | 39 | 81 % |
| Q3_K_XL | 0,0095 | 0,284 | 30 | 80 % |

Grenzen: drei Versionen eines Modells, deutscher Prosatext, 5120 Token, und der Bezug ist selbst quantisiert. Die Reihenfolge ist damit gestützt, die absoluten Werte sind Schätzungen. Unterhalb von 3 Bit ist nichts gemessen. Der Verlust vergleicht nur Versionen desselben Modells, nie zwei verschiedene Modelle.

## Grafikspeicher und RAM

Passt ein Modell nicht auf die Karte, misst `tuning.tune` mehrere Reserven (`-fitt`) und Blockgrößen (`-ub`), dann Lademodus, KV-Typ und Threads. Gespeichert werden nur Reserve und Blockgröße, keine Schichtzahlen: Der Server teilt bei jedem Start neu auf, passend zum gerade freien Grafikspeicher.

### Messung (2026-12-24, GTX 1660 Super 6 GB, i7-10700, 16 GB DDR4, gpt-oss-20b mit 12,1 GB, Vulkan)

| Reserve auf der Karte | Blockgröße | Lesen t/s | Antwort t/s | Arbeitsschritt |
|---|---|---|---|---|
| 1024 MiB (llama.cpp allein) | 512 | 431 | 20,8 | 21,8 s |
| 512 MiB | 512 | 443 | 21,7 | 21,0 s |
| 2048 MiB | 512 | 405 | 18,6 | 23,9 s |
| 1024 MiB | 2048 | 663 | 17,4 | 20,9 s |
| 1024 MiB, KV q8_0 | 2048 | 659 | 17,9 | 20,5 s |

Ein Arbeitsschritt sind 4096 gelesene und 256 geschriebene Token. Gewinn gegenüber llama.cpp allein: 6 %, je Einstellung nur ein Durchlauf. Die große Blockgröße liest 54 % schneller, schreibt aber 16 % langsamer. Mehr Reserve kostet Tempo, die Zahl der Threads ändert kaum etwas. Die Suche misst darum nur noch drei Aufteilungen und eine Thread-Zahl.

Ein ganzer Durchgang von Darwin auf demselben PC danach: gpt-oss-20b gewinnt mit 23,1 t/s gegen qwen3-4b mit 71,2 t/s, weil es in unseren Tests stärker und schnell genug ist. Beste Einstellung ist 512 MiB Reserve mit Blockgröße 2048: 19,8 statt 21,9 Sekunden je Arbeitsschritt (10 %), Lesen 429 auf 667 t/s, Schreiben 20,7 auf 18,6 t/s. Etwa 9 Minuten, das meiste davon Laden von der Festplatte.

## In der App

Seite „Optimize“ (`app/ui/darwin.js`, `darwin.css`), gespeist von `bench darwin --json` (`darwin.compete`):

1. Hardware mit einem freundlichen Satz (je nach RAM, VRAM, Kernen).
2. Wettbewerb: pro Modell die beste lokale Version, höchstens sechs. Vorhandene Messungen werden mit Datum übernommen, der Rest wird kurz gemessen. Es gewinnt das stärkste Modell, das schnell genug ist (Mindesttempo je Wunsch: 30, 15 oder 5 Token/s). Die Stärke ist die Reihenfolge `RANKED` aus unseren eigenen Tests, Darwin misst selbst keine Qualität.
3. Quantisierung: dieselbe Welle, mit weniger Bits gröber. Ein Download wird nur empfohlen, wenn er sich klar lohnt.
4. Speicher: gemeinsamer Speicher als ein Becken (andere Programme, Modell, Chat, frei), eigene Grafikkarte als zwei Becken mit den gemessenen Aufteilungen. GB auf der Karte sind geschätzt.
5. Startoptionen, dann das Ergebnis. „Use it in Volta“ speichert die Wahl in `<data_dir>/darwin.json`.

Während der Messung zeigen zwei Anzeigen den echten RAM und die echte CPU-Last (Linux je Kern, Windows gesamt, macOS keine CPU-Anzeige).

### Kontext und Qwen4 auf Karten mit eigenem Speicher (ab 1.2.1)

- **Kontext zählt mit** (`models.crowded`). Seine Größe kommt aus einer früheren Messung, sonst aus dem Dateikopf (`gguf.context_bytes`), sonst 64 KB pro Token. Beispiel Qwen3 14B: 8,6 GB Datei und 5 GB für 32k Token, zusammen zu viel für 12 GB. Bis 1.2.0 kam alles auf die Karte.
- **Modelle mit Tabelle** (Qwen4): `--fit` von llama.cpp bricht ab, sobald `-ot` gesetzt ist („tensor_buft_overrides already set by user“), und legt dann alles auf die Karte. Darum rechnet `models.split_by_hand` selbst aus, für wie viele Schichten die Experten im RAM bleiben.
- Gemessen mit Qwen4 35B IQ2_S, 32k Kontext, vorgetäuschte 11,2 GB frei (Arc B390, Vulkan): 8,6 GB auf der Karte, vorher 13,6 GB. Auf einer echten Karte mit 12 GB noch nicht geprüft.
- **Karte trotzdem voll:** ein zweiter Versuch mit mehr Reserve.

### Erster Start

Ohne Modell zeigt „My PC“ statt leerer Listen zwei Vorschläge: das stärkste Modell aus `models.STARTERS`, das in Speicher und auf die Platte passt, und das nächstkleinere. Ein Knopf installiert die AI-Engine, falls sie fehlt, lädt das Modell und führt zu Volta. Im Terminal: `bench models starter`. Die Reihenfolge stammt aus unseren eigenen Tests (`darwin.ORDER`). „free for models“ zählt bei eigener Grafikkarte Karte und RAM zusammen.

### Vorausraten (ab 1.3)

Volta und Euler starten llama-server mit `--spec-type ngram-simple` (`server.guess_ahead`). Die Engine schlägt Text vor, der im Gespräch schon einmal stand, und das Modell prüft ihn in einem Schritt. Es behält nur, was es selbst geschrieben hätte. Nur mit unserem festen llama.cpp-Build, andere kennen die Option vielleicht nicht. Kepler nutzt es nicht, damit Messwerte vergleichbar bleiben.

Gemessen am 2026-12-24 mit Qwen4 35B IQ2_S (Arc B390, Vulkan), ein Durchgang pro Aufgabe, Token pro Sekunde:

| Variante | Code ändern | Neuer Code | Text |
|---|---|---|---|
| ohne (am Anfang und am Ende) | 32 und 25 | 27 und 26 | 26 und 26 |
| `ngram-simple` | 87 | 27 | 26 |
| `ngram-mod` | 85 | 27 | 26 |
| Hilfsmodell MTP (1,6 GB) | 45 | 35 | 29 |
| Hilfsmodell dflash (0,4 GB) | 36 | 38 | 31 |
| `ngram-simple` und MTP | 129 | 35 | 30 |

„Code ändern“ gab viel vorhandenen Text wieder, im Alltag ist der Gewinn oft kleiner. Offen: Darwin könnte das Hilfsmodell MTP anbieten, wenn genug Speicher frei ist.

## Simulation ohne Download (2026-12-25)

In der App: Models → Hugging Face → „Simulate on my PC“. Dahinter steht `bench darwin <besitzer/repo> --json`. Gelesen werden nur die Dateiköpfe, das dauert etwa 5 bis 9 Sekunden, beim zweiten Mal weniger.

- **Speicher:** aus den genauen Tensorgrößen, mit Reserve für Chat und andere Programme.
- **Tempo:** zuerst Messungen anderer Versionen desselben Modells auf diesem PC. Fehlen sie, nimmt `pace()` den mittleren Abstand zwischen Formel und Messung aller Modelle gleicher Bauart (dicht oder MoE). Auf dem Referenz-Laptop lagen neun Modelle zwischen 1,12 und 1,37 (dicht) und 0,80 und 1,11 (MoE). Die App zeigt darum eine Spanne von ±25 Prozent. Ohne eine einzige Messung gibt es keine Zahl.
- **Qualität:** aus den Bits pro Gewicht geschätzt. Das vergleicht nur Versionen desselben Modells und sagt nichts darüber, wie gut das Modell selbst ist.

**Herkunft:** `hub.trust()` kennt die Konten der Hersteller (`official`) und bekannte Konvertierer (`verified`, nur wenn das genannte Ursprungsmodell von einem Hersteller stammt). Die App zeigt für beide dasselbe Zeichen „✓ Verified“ und schreibt dazu, wer das Modell gemacht und wer es umgewandelt hat. Neue Modelle dieser Konten sind sofort markiert. Neue Hersteller kommen von Hand in die Liste.

## Fremde Formate (2027-01-02)

Manche GGUF-Dateien enthalten Tensor-Typen, die llama.cpp nicht kennt, zum Beispiel `EQ1` bis `EQ8` von Magnitude (Typen 10101 bis 10108). Früher scheiterte erst der Start, mit einem Rohprotokoll der Engine.

- `gguf.foreign_type` vergleicht die Typen im Dateikopf mit `TENSOR_TYPES`. Diese Liste gehört zum festen llama.cpp-Build und muss bei einem neuen Build geprüft werden.
- `llamacpp.blocked` macht daraus den Satz für den Nutzer. Bei einem eigenen llama.cpp werden nur Magnitude-Formate abgelehnt, weil der eigene Build neuere Typen kennen kann.
- **Auf dem PC:** Das Modell bleibt sichtbar, ist aber als „Format not supported“ markiert. Darwin und Kepler lassen es aus, ohne Punkte zu vergeben.
- **Vor dem Download:** `bench models pull` und die Simulation lesen nur den Dateikopf. Lässt er sich nicht lesen, läuft der Download wie bisher.
