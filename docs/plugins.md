# Plugins

Ein Plugin ist ein Zusatz, den nicht jeder braucht. Es ist ausgeschaltet, bis der Nutzer es einschaltet. Der Code eines ausgeschalteten Plugins wird nie geladen.

Entscheidung (2026-12-25): Zuerst ein echtes Plugin bauen und das Format daraus ableiten. Darum liest Hokusai vorerst nur mitgelieferte Plugins, keinen fremden Code und keinen Marktplatz.

## Modell auf einem anderen PC (`remote-model`)

Volta arbeitet auf diesem PC, das Modell rechnet auf einem stärkeren.

1. Auf dem starken PC Hokusai installieren und SSH einschalten.
2. In Volta unter „Tools“, „Plugins“ die Adresse eintragen: `name@pc`. Im Terminal: `bench plugins on`.
3. Ein Modell in der Liste wählen, dort steht „runs on another PC“. Mit dem nächsten Auftrag startet es drüben von selbst.

So läuft es: Ein einziger `ssh`-Aufruf startet drüben `hokusai serve MODELL --attached` und öffnet den Tunnel dorthin. Endet er, aus welchem Grund auch immer, sieht Hokusai drüben das Ende der Eingabe und entlädt das Modell. Der Server lauscht nur auf `127.0.0.1`, und sein Schlüssel ist bei jedem Start neu. SSH muss ohne Passwort gehen, und der PC muss SSH schon bekannt sein. Das geht auch über Tailscale.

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

Ein Ordner in `src/atelier/plugins/` mit `plugin.toml` (Name, Titel, Zweck, Rechte, Felder) und `plugin.py`. Die App baut das Formular aus den Feldern. Ein Plugin, das Modelle bringt, hat `check(settings)` und `connect(settings, modell, began)`.
