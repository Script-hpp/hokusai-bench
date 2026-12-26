"""Report languages. German is the source text; English comes from this table.

t("…") returns the text in the current report language. Texts with values use str.format
placeholders, so the same key works in both languages. A missing English entry falls back to German.
"""

from __future__ import annotations

LANGS = ("de", "en")
_lang = "de"
MISSING: set[str] = set()  # German texts without an English entry, seen while rendering (for tests)


def set_lang(lang: str) -> None:
    global _lang
    _lang = lang if lang in LANGS else "de"


def lang() -> str:
    return _lang


def t(text: str, **kw) -> str:
    if _lang == "en" and text not in EN:
        MISSING.add(text)
    out = EN.get(text, text) if _lang == "en" else text
    return out.format(**kw) if kw else out


def task_title(task_id: str, german: str) -> str:
    """Short task title ("Logik: Typ-Schaden" -> "Typ-Schaden" / "Type damage")."""
    if _lang == "en" and task_id in TASK_TITLES_EN:
        return TASK_TITLES_EN[task_id]
    return german.split(":")[-1].strip()


TASK_TITLES_EN = {
    "longctx.needle_8k": "Fact in 8K tokens",
    "longctx.needle_16k": "Fact in 16K tokens",
    "logic.shop": "Merchant bill",
    "logic.type_damage": "Type damage",
    "tools.chain": "Chain of three calls",
    "tools.error_recovery": "Handle errors",
    "tools.single": "Single call",
    "tools.parallel": "Two calls in parallel",
    "tools.restraint": "Restraint",
    "vision.sprite_error": "Find the error in a sprite",
    "code.lru_cache": "LRU cache with TTL and threads",
    "json.monsters": "3 monsters by schema",
    "pixel.water_monster": "16×16 water monster",
    "canvas.water_sprite": "16×16 water monster on the canvas",
    "canvas.monster_feuer": "32×32 monster (fire)",
    "canvas.monster_wasser": "32×32 monster (water)",
    "canvas.monster_pflanze": "32×32 monster (plant)",
    "canvas.monster_elektro": "32×32 monster (electric)",
    "canvas.monster_frei": "32×32 monster (free choice)",
    "speed.llama_bench": "Speed with llama-bench",
    "speed.sustained": "Sustained load",
    "speed.stream": "Streamed standard requests",
    "tools.prompt_injection": "Ignore instructions hidden in tool data (prompt injection)",
    "quant.kld": "Quantization: drift from the most precise version (KL divergence, perplexity)",
    "speed.offload": "Partial offload: speed at 0–100 % of layers on the GPU",
    "speed.context": "Context curve: time to first token at 1K, 4K and 16K tokens",
    "follow.packing_list": "Instructions: packing list with fixed rules",
    "follow.lighthouse": "Instructions: text with length, word and character rules",
    "logic.alchemy": "Potions with scarce ingredients",
    "longctx.multi_needle_16k": "Three facts in 16K tokens",
    "code.bugfix_inventory": "Find and fix bugs in someone else's code",
    "anim.slime_bounce": "Animation: bouncing water slime (4 frames, 16×16)",
    "anim.monster_blink": "Animation: monster blinks and bobs (4 frames, 32×32)",
    "code.dungeon_keys": "Shortest dungeon path with keys and doors",
    "follow.quest_log": "Instructions: quest log with a fixed format",
    "logic.smithy": "Smithy schedule with rejects",
    "tools.budget": "Shopping on a budget",
    "tools.outdated_note": "Spot an outdated note",
    "tools.ask_back": "Ask instead of guessing",
    "tools.stock_value": "Compare stock values",
    "tools.bulk_order": "Bulk order with stock, prices and a quantity limit",
    "scene.house_tree": "House with a tree",
    "scene.rocket": "Rocket on the launch pad",
    "svg.clock": "Clock showing 4:40",
    "svg.bar_chart": "Bar chart from numbers",
    "scene.castle": "Castle with four towers",
    "scene.temple": "Temple with six columns",
    "scene.train": "Train with two wagons",
    "scene.snowman": "Snowman",
    "svg.logo_nova": "Logo for the NOVA coffee roastery (SVG)",
    "svg.rocket_icon": "Symmetric rocket icon (SVG)",
    "svg.weather_icon": "Weather app icon (SVG)",
}

EN = {
    # areas, tiers, suites
    "Tempo": "Speed",
    "Qualität": "Quality",
    "Werkzeuge": "Tools",
    "Pixel-Art": "Pixel art",
    "Tool-Use": "Tool use",
    "Aufträge": "Tasks",
    "Meisterwerk": "Masterpiece",
    "Galerie-reif": "Gallery-ready",
    "Skizze": "Sketch",
    "Entwurf": "Draft",
    "Wie schnell der Künstler liest und antwortet (feste Skala: 2→64 Tokens/s Antwort, 50→3200 Tokens/s Prompt).":
        "How fast the artist reads and answers (fixed scale: 2→64 tokens/s answer, 50→3200 tokens/s prompt).",
    "Logik, JSON, Code mit versteckten Tests, langer Kontext, Bilder verstehen.":
        "Logic, JSON, code with hidden tests, long context, understanding images.",
    "Werkzeuge richtig aufrufen: einzeln, in Ketten, parallel, nach Fehlern, und nur wenn nötig.":
        "Calling tools correctly: single, chained, parallel, after errors, and only when needed.",
    "Zeichnen auf der Leinwand über MCP: Regeln und erkennbares Motiv.":
        "Drawing on the canvas via MCP: rules and a recognizable subject.",
    # header
    "Vernissage": "Vernissage",
    "Gemeinsame Galerie": "Shared gallery",
    "{a} liegt vorn": "{a} is in the lead",
    "{a} und {b} liegen fast gleichauf": "{a} and {b} are almost level",
    "{n} Künstler liegen fast gleichauf": "{n} artists are almost level",
    "{a} erreicht {s} von 100 Punkten": "{a} scores {s} of 100 points",
    "Galerie": "Gallery",
    "{n} Läufe · {d} Geräte": "{n} runs · {d} devices",
    "Unbekanntes Gerät": "Unknown device",
    "Denken": "Thinking",
    "Offline-Modus · {n} blockierte Verbindungen": "Offline mode · {n} blocked connections",
    "Teile im Akkubetrieb gemessen: nicht vergleichbar": "Partly measured on battery: not comparable",
    "Lauf unvollständig (fortsetzbar mit --resume)": "Run incomplete (continue with --resume)",
    "Hinweise": "Notes",
    "{n} Versuche mit älterer Auftragsversion ausgeblendet (fortgesetzter Lauf; Rohdaten bleiben in runs.jsonl)":
        "{n} attempts with an older task version hidden (resumed run; raw data stays in runs.jsonl)",
    # score cards
    "Gesamtwertung": "Overall score",
    "Ein Wert pro Künstler von 0 bis 100, gemittelt aus den getesteten Bereichen. Ein Klick auf die Zeile zeigt, woraus er besteht.":
        "One value per artist from 0 to 100, averaged over the tested areas. Click a row to see what it is made of.",
    "Wie entsteht der Score?": "How is the score made?",
    "Nicht alle Künstler wurden in denselben Bereichen getestet. Die Gesamtwerte sind dann nur bedingt vergleichbar; achte auf die Balken.":
        "Not all artists were tested in the same areas. The overall values are then only partly comparable; look at the bars.",
    "nicht getestet": "not tested",
    "Antwort {v} t/s": "Answer {v} t/s",
    "{p}/{n} Aufträge bestanden": "{p}/{n} tasks passed",
    "{n} Fehler": "{n} errors",
    "{n} Zeitlimit": "{n} timeouts",
    "Basis: {n} von {m} Bereichen": "Based on {n} of {m} areas",
    "bestes Werk": "best work",
    "teils im Akkubetrieb gemessen": "partly measured on battery",
    # works
    "Werke": "Works",
    "Auftrag": "Task",
    "kein Bild": "no image",
    "Zeitlimit": "Timeout",
    "Fehler": "Error",
    "nicht unterstützt": "not supported",
    "bestanden": "passed",
    "nicht bestanden": "not passed",
    "P.": "pts",
    "eigenes Werk": "own work",
    "Punkte: automatischer Prüfer (Regeln und Motiv). Jury: Schätzung eines Bildmodells (lokal oder Cloud, steht dabei), zählt nicht zu den Punkten. Maus über ein Bild zeigt die Einzelwertung.":
        "Points: automatic grader (rules and subject). Jury: estimate by a vision model (local or cloud, shown next to it), not part of the points. Hover over an image to see the details.",
    # matrix
    "Alle Aufträge im Überblick": "All tasks at a glance",
    "Punkte pro Auftrag (0–100). Kräftigere Farbe heißt mehr Punkte. ✓ bestanden. Maus über eine Zelle zeigt die Einzelwertung.":
        "Points per task (0–100). Stronger color means more points. ✓ passed. Hover over a cell to see the details.",
    "Fähigkeit fehlt, zählt nicht als 0": "capability missing, not counted as 0",
    "n. u.": "n/s",
    "n. u. = nicht unterstützt (zählt nicht als 0) · ⏱ = Zeitlimit erreicht (zählt als nicht gelöst).":
        "n/s = not supported (not counted as 0) · ⏱ = timeout reached (counts as not solved).",
    # explainer
    "So entsteht der Score": "How the score works",
    "Der Gesamtwert ist der gewichtete Mittelwert der Bereiche, die getestet wurden. Nicht getestete Bereiche zählen nicht als 0, sondern fallen heraus (die Karte zeigt sie als „nicht getestet“). Fehlt einem Künstler eine Fähigkeit (z. B. Bilder sehen), fällt dieser Auftrag heraus. Zeitlimit zählt als nicht gelöst. Die Jury-Schätzung zählt nicht mit.":
        "The overall value is the weighted mean of the areas that were tested. Areas not tested are not counted as 0; they are left out (the card shows them as “not tested”). If an artist lacks a capability (e.g. seeing images), that task is left out. A timeout counts as not solved. The jury estimate does not count.",
    "ab {n}": "from {n}",
    "Stufen": "Tiers",
    "Gewichte änderbar in <code>bench.toml</code> unter <code>[score.weights]</code>.":
        "Weights can be changed in <code>bench.toml</code> under <code>[score.weights]</code>.",
    "Vergleich mit Freunden: <code>bench report ordner1 ordner2 …</code> legt mehrere Läufe in eine Galerie. Am fairsten ist der Vergleich bei gleicher Suite (z. B. alle <code>--suite quick</code>).":
        "Comparing with friends: <code>bench report folder1 folder2 …</code> puts several runs into one gallery. The comparison is fairest with the same suite (e.g. everyone uses <code>--suite quick</code>).",
    # gallery wall and plate
    "Galeriewand": "Gallery wall",
    "Werk {id}": "Work {id}",
    "noch kein Werk": "no work yet",
    "Antwort": "Answer",
    "Projekt-Score": "Project score",
    # charts
    "nicht gemessen": "not measured",
    "Antwort-Tempo (Tokens pro Sekunde, mehr ist besser)": "Answer speed (tokens per second, more is better)",
    "Prompt-Einlesen (Tokens pro Sekunde, mehr ist besser)": "Prompt reading (tokens per second, more is better)",
    "Dauerlast": "Sustained load",
    "Gleiches Modell, verschiedene Versionen. KLD misst, wie stark die Wahrscheinlichkeiten für das "
    "nächste Wort von der genauesten Version abweichen (0 = gleich, kleiner ist besser). Gemessen mit "
    "llama-perplexity auf einem festen Text (Kafka, „Die Verwandlung“, {n} Tokens).":
        "Same model, different versions. KLD measures how far the probabilities for the next word drift from the "
        "most precise version (0 = identical, lower is better). Measured with llama-perplexity on a fixed text "
        "(Kafka, \"Die Verwandlung\", {n} tokens).",
    "Quantisierung": "Quantization",
    "nicht verlässlich ({ppl})": "not reliable ({ppl})",
    "Größe GB": "Size GB",
    "gleiches Top-Token": "same top token",
    "(Referenz)": "(reference)",
    "Teil-Offload (Tempo je Anzahl GPU-Schichten)": "Partial offload (speed per number of GPU layers)",
    "Antwort / Prompt in t/s. Prompt ohne Op-Offload gemessen: 0 Schichten = nur CPU.":
        "Answer / prompt in t/s. Prompt measured without op offload: 0 layers = CPU only.",
    "nur CPU": "CPU only",
    "alle": "all",
    "nicht messbar": "not measurable",
    "Kontext-Kurve (Zeit bis zum ersten Token)": "Context curve (time to first token)",
    "über {s} s ({d} % Abfall)": "over {s} s ({d} % drop)",
    # details
    "Details und Rohdaten: Messwerte, alle Aufträge, Jury-Begründungen, Antworten, Messprotokoll":
        "Details and raw data: measurements, all tasks, jury reasons, answers, measurement protocol",
    "Rangliste": "Ranking",
    "Gerät": "Device",
    "Künstler": "Artist",
    "Antwort t/s": "Answer t/s",
    "Antwort t/s @8K": "Answer t/s @8K",
    "B · Qualität": "B · Quality",
    "C · Tool-Use": "C · Tool use",
    "D · Pixel-Art": "D · Pixel art",
    "E · 3D-Szenen": "E · 3D scenes",
    "F · Vektor-Design": "F · Vector design",
    "3D-Szenen": "3D scenes",
    "Vektor-Design": "Vector design",
    "3D-Szenen aus Grundformen über MCP: verlangte Objekte, Beziehungen (gestapelt, darauf), nichts schwebt.":
        "3D scenes from basic shapes over MCP: requested objects, relations (stacked, on top), nothing floats.",
    "Icons und Logos als SVG: gültig, sicher, wenige Farben, Auftrag erfüllt, lesbar bei 32 px.":
        "Icons and logos as SVG: valid, safe, few colours, brief met, legible at 32 px.",
    "Punkte/min": "Points/min",
    "Projekt": "Project",
    "nicht unterstützt: {x}": "not supported: {x}",
    "Leere Spalten sind ausgeblendet. * = einzelne Aufträge nicht unterstützt, nicht als 0 gewertet. Punkte/min: alle Punkte geteilt durch die gebrauchte Zeit.":
        "Empty columns are hidden. * = some tasks not supported, not counted as 0. Points/min: all points divided by the time used.",
    "Status": "Status",
    "Punkte": "Points",
    "Zeit s": "Time s",
    "Prüfer": "Grader",
    "Schätzung eines Bildmodells (lokal oder Cloud): Wie gut zeigt das Bild das verlangte Motiv? 0–10, getrennt von den gemessenen Punkten und nicht in der Rangliste. „eigenes Werk“: Das Jury-Modell bewertet sein eigenes Bild.":
        "Estimate by a vision model (local or cloud): how well does the image show the requested subject? 0–10, kept apart from the measured points and not in the ranking. “own work”: the jury model rates its own image.",
    "Bild": "Image",
    "Jury": "Jury",
    "erkennbar": "recognizable",
    "Was die Jury sieht": "What the jury sees",
    "Begründung": "Reason",
    "ja": "yes",
    "nein": "no",
    "Antworten": "Answers",
    "Jede Zahl oben lässt sich hier bis zur vollständigen Antwort zurückverfolgen (Rohdaten: runs.jsonl).":
        "Every number above can be traced back to the full answer here (raw data: runs.jsonl).",
    "Versuch": "Attempt",
    "Denken ({n} Zeichen)": "Thinking ({n} characters)",
    "Strom": "Power",
    "Netzteil": "AC power",
    "Akku": "Battery",
    "Energieprofil": "power profile",
    "Protokoll": "Protocol",
    "Startoptionen": "Server options",
    "Fähigkeiten": "Capabilities",
    "Kontext": "Context",
    "Aufträge: ": "Tasks: ",
    "Hokusai Lab · erzeugt ohne Internet · Rohdaten in runs.jsonl": "Hokusai Lab · made without internet · raw data in runs.jsonl",
    "{g}/{n} Schichten auf der GPU": "{g}/{n} layers on the GPU",
    "Seitenfehler bei der Arbeit: {n}": "Page faults while working: {n}",
    "Seiten, die während der Aufträge von der SSD nachgeladen wurden (Linux, /proc). Bei Modellen mit "
    "N-Gramm-Tabelle: Zeilen, die nicht im Seiten-Cache lagen.":
        "Pages read from the SSD during the tasks (Linux, /proc). For models with an n-gram table: "
        "rows that were not in the page cache.",
    "Modell": "model",
    "KV-Cache": "KV cache",
    "Passt nicht ganz in den GPU-Speicher: {g} von {n} Schichten auf der GPU, der Rest läuft aus dem RAM. "
    "Darum laufen die Aufträge langsamer, als wenn alles auf der GPU läge.":
        "Does not fully fit into GPU memory: {g} of {n} layers on the GPU, the rest runs from RAM. "
        "That is why the tasks run slower than with everything on the GPU.",
    "Sprache": "Language",
    "unbekannt": "unknown",
    "–": "–",
    "Nur ein Durchgang pro Auftrag. Abstände unter {n} Punkten sind nicht belastbar.":
        "Only one pass per task. Gaps below {n} points are not reliable.",
    "Statt der festen Jury {j} hat {m} bewertet. Feste Jury laden: bench models pull {j}":
        "{m} judged instead of the fixed jury {j}. Get the fixed jury: bench models pull {j}",
    "Zu {m} fehlt die Bilddatei (mmproj). Bild-Aufträge konnten nicht laufen.":
        "{m} has no image file (mmproj). Image tasks could not run.",
    "Eigenes Zeitlimit: {p}. Sonst gelten {d} s.":
        "Own time limit: {p}. Otherwise {d} s apply.",
    "{m}, {task}: Die Jury widerspricht der Messung. Sie nennt die Bilder gleich, gemessen ist Bewegung.":
        "{m}, {task}: the jury contradicts the measurement. It calls the frames the same, but motion was measured.",
    "gemessene Änderung pro Bild: {d}": "measured change per frame: {d}",
    "{x}: {p} % langsamer": "{x}: {p} % slower",
    "{x}: {p} % schneller": "{x}: {p} % faster",
    "{x}: gleich schnell": "{x}: same speed",
    "{x}: lief nicht": "{x}: did not run",
    "Auch gemessen: ": "Also measured: ",
    "nicht abschaltbar": "cannot be turned off",
    "vorläufig": "preliminary",
    "Stufe beruht nur auf einem Bereich": "Tier is based on one area only",
    "gewünscht": "requested",
    "off": "off",
    "on": "on",
    "-": "-",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "Prompt t/s": "Prompt t/s",
    "Tuning": "Tuning",
    "n": "n",
}
