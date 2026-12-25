# Plugins

Ein Plugin ist ein Zusatz, den nicht jeder braucht. Es ist ausgeschaltet, bis der Nutzer es einschaltet. Der Code eines ausgeschalteten Plugins wird nie geladen.

Entscheidung (2026-12-25): Zuerst ein echtes Plugin bauen und das Format daraus ableiten. Darum liest Hokusai vorerst nur mitgelieferte Plugins, keinen fremden Code und keinen Marktplatz.

## Modell auf einem anderen PC (`remote-model`)

Volta arbeitet auf diesem PC, das Modell rechnet auf einem stärkeren.

1. Auf dem starken PC: `bench serve [Modell]`. Der Befehl zeigt Schlüssel und Port.
2. In Volta unter „Tools“, „Plugins“ Adresse und Schlüssel eintragen. Im Terminal: `bench plugins on`.
3. Das Modell in der Modell-Liste wählen, dort steht „runs on another PC“.

Adresse:

- `name@pc` baut einen SSH-Tunnel auf, auch über Tailscale. `bench serve` lauscht weiter nur auf `127.0.0.1`, im Netz wird nichts geöffnet. SSH muss ohne Passwort gehen, und der PC muss SSH schon bekannt sein. Ein anderer Port von `bench serve` steht dahinter: `name@pc:11600`.
- `http://` geht nur im eigenen Netz (private Adressen, Tailscale, `.local`), `https://` überall.

Regeln:

- Volta wählt ein solches Modell nie von selbst, nur der Nutzer.
- Nachrichten und gelesene Dateien gehen an den anderen PC. Das steht im Formular.
- Der Schlüssel liegt nur für den Nutzer lesbar in `plugins.json` im Datenordner und wird nie angezeigt. Bei einer neuen Adresse muss man ihn neu eingeben.
- Den Kontext bestimmt der andere PC.
- Im Offline-Modus gibt es keine Verbindung.

Grenzen: nur llama.cpp als Gegenstelle (`bench serve`), keine Bilder, nur in Volta (nicht in Euler). `bench serve` startet man auf dem anderen PC selbst.

## Aufbau

Ein Ordner in `src/atelier/plugins/` mit `plugin.toml` (Name, Titel, Zweck, Rechte, Felder) und `plugin.py`. Die App baut das Formular aus den Feldern. Ein Plugin, das Modelle bringt, hat `check(settings)`, `connect(settings)` und `offered(link)`.
