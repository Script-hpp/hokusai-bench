# Plugins

Ein Plugin ist ein Zusatz, den nicht jeder braucht. Hokusai liefert keines mit. Der Nutzer lädt es selbst und kann es jederzeit entfernen. Der Code eines ausgeschalteten Plugins wird nie ausgeführt.

Entscheidung (2026-12-25): Plugins liegen im eigenen Repo [hokusai-plugins](https://github.com/Script-hpp/hokusai-plugins), damit niemand etwas mitbekommt, das er nicht will. Hokusai liest nur diese Liste, keinen fremden Code und keinen Marktplatz.

## Laden und entfernen

Eigene Seite „Plugins“ in der Seitenleiste, auch über das Modellmenü in Volta („Use a model on another PC“). Im Terminal: `bench plugins find`, `add`, `on`, `off`, `share`, `remove`, jeweils mit dem Namen.

- GitHub wird gefragt, wenn der Nutzer die Seite öffnet, nie beim Start der App. Auch eine neue Version kommt nur auf Klick. Im Offline-Modus geht es nicht.
- Vor dem Laden steht dort, was das Plugin darf. Es läuft mit denselben Rechten wie Hokusai, ohne Sandbox.
- Jede Datei muss die SHA-256-Prüfsumme aus der Liste haben. Das schützt vor beschädigten Dateien, nicht vor einem gekaperten Repo.
- `remove` löscht das Plugin und alle Angaben dazu.
- `api` in `plugin.toml` muss zu `API` in `plugins.py` passen, sonst wird es nicht geladen.

## Modell auf einem anderen PC (`remote-model`)

Volta arbeitet auf diesem PC, das Modell rechnet auf einem stärkeren.

### Mit einem Code (der einfache Weg)

1. Auf dem starken PC das Plugin laden, ein Modell wählen, „Share“. Im Terminal: `bench plugins share remote-model`.
2. Den Code auf dem anderen PC eintragen und das Modell in Volta wählen.

Kein Konto, kein VPN, kein SSH. Der Code besteht aus dem Namen der Verbindung und dem Schlüssel des Servers. Er bleibt gleich, bis der Nutzer „New code“ wählt, dann gilt der alte nicht mehr. Erreichbar ist nur der Port des Modells.

Die Verbindung macht das offene Programm [dumbpipe](https://github.com/n0-computer/dumbpipe) (v0.40.4, SHA-256 fest im Plugin). Sie ist durchgehend verschlüsselt und geht direkt oder über einen Zwischenserver der Hersteller. Gemessen am 2026-12-25 mit Qwen3.6 35B auf dem Heim-PC: direkt 32 Tokens/s, mit gesperrtem UDP über den Zwischenserver 31 Tokens/s. Ein echtes Uni-Netz ist nicht getestet.

Solange geteilt wird, bleibt das Modell im Speicher, und auf dem starken PC lädt nichts anderes (nie zwei Modelle).

### Was man vom anderen PC sieht

- Seite „Plugins“: Grafikkarte, RAM, Modell, Kontext, Antwortzeit, letztes Tempo und ob er bereit ist, arbeitet oder nicht antwortet. Die Angaben schickt der andere PC beim Modell mit (`--tags`), ohne Namen des PCs oder des Nutzers. Lesen kann sie nur, wer den Schlüssel hat.
- Leiste über dem Chat in Volta, nur mit einem solchen Modell: links der Ordner auf diesem PC, rechts der PC, der rechnet. „Details“ nennt die Dateien, die in diesem Chat gelesen oder geändert wurden. Ein Ordner wird nie geteilt.

### Über SSH

1. Auf dem starken PC Hokusai installieren und SSH einschalten.
2. Auf dem Laptop das Plugin laden und die Adresse eintragen: `name@pc`. Im Terminal: `bench plugins on remote-model`.
3. Ein Modell in der Liste wählen, dort steht „runs on another PC“. Mit dem nächsten Auftrag startet es drüben von selbst.

So läuft es: Ein einziger `ssh`-Aufruf startet drüben `hokusai serve MODELL --attached` und öffnet den Tunnel dorthin. Endet er, aus welchem Grund auch immer, sieht Hokusai drüben das Ende der Eingabe und entlädt das Modell. Der Server lauscht nur auf `127.0.0.1`, und sein Schlüssel ist bei jedem Start neu. SSH muss ohne Passwort gehen, und der PC muss SSH schon bekannt sein. Welches Netz dazwischen liegt, ist egal: Heimnetz, VPN oder ein eigener Server. Ein bestimmtes VPN braucht es nicht.

Mit Schlüssel oder Webadresse nutzt Volta stattdessen einen Server, den der Nutzer selbst mit `bench serve` gestartet hat:

- `name@pc:11600` und Schlüssel: Tunnel zu diesem Port (ohne Angabe 11500).
- `http://` geht nur im eigenen Netz (private Adressen, Tailscale, `.local`), `https://` überall.

„Hokusai there“ braucht nur, wer Hokusai drüben an einem anderen Ort hat.

Regeln:

- Volta wählt ein solches Modell nie von selbst, nur der Nutzer.
- Nachrichten und gelesene Dateien gehen an den anderen PC. Das steht im Formular.
- Ein eingetragener Schlüssel liegt nur für den Nutzer lesbar in `plugins.json` im Datenordner und wird nie angezeigt. Eine neue Adresse bekommt ihn nicht.
- Wird 10 Minuten nicht gearbeitet, entlädt Volta das Modell auch drüben (`[memory] idle_minutes`).
- Den Kontext bestimmt der andere PC.
- Im Offline-Modus gibt es keine Verbindung.

Grenzen: nur llama.cpp als Gegenstelle (`bench serve`), keine Bilder, nur in Volta (nicht in Euler). Der andere PC muss an sein, und dort darf kein anderes Modell geladen sein.

## Aufbau

Ein Ordner im Repo `hokusai-plugins` mit `plugin.toml` (Name, Titel, Zweck, Rechte, Version, Felder) und `plugin.py`. Geladen liegt er in `<Datenordner>/plugins/`. Die App baut das Formular aus den Feldern. Ein Plugin, das Modelle bringt, hat `check(settings)` und `connect(settings, modell, began)`. Wer ein Modell teilen kann, hat dazu `share = "…"` in `plugin.toml` und `share(port, key, seed)`. Mit `look(settings)` sagt ein Plugin, wie es dem anderen PC geht. Felder mit `more = true` stehen hinter einem Aufklapper. Zum Kern gehören nur der Lader (`plugins.py`), die Anzeige und `bench serve --list` und `--attached` für den anderen PC.
