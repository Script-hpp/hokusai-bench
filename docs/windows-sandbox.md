# Sandbox für Volta unter Windows

Stand 25.12.2026, `src/atelier/winbox.py`. Getestet auf einem PC mit einer Vorabversion von Windows 11 (Build 26300), ohne Adminrechte.

**Braucht ein neues Windows.** Unter Windows 11 24H2 (Build 26100) und Windows Server 2022 darf ein Container `NUL` nicht öffnen, gemessen auf den Rechnern von GitHub. Git und Cargo brechen dort sofort ab. Freigeben könnte das nur ein Administrator. Volta prüft `NUL` darum beim Start. Geht es nicht, gibt es dort keine Sandbox und Volta fragt vor Befehlen wie bisher. Ab welchem Build es geht, ist nicht bekannt.

Befehle und Programme laufen in einem AppContainer. Das ist eine Windows-Funktion, die auch Store-Apps einsperrt. Nur Standardbibliothek (`ctypes`), keine Adminrechte.

- **Dateien:** Schreiben geht nur im Projekt und im eigenen Heimordner des Projekts. Der Rest des Benutzerordners ist auch nicht lesbar, außer den Werkzeugen unten.
- **`.git`:** nur lesbar. Windows beachtet ein Verbot für Container nicht. Darum erbt `.git` keine Rechte mehr und bekommt nur das Leserecht. Git selbst startet Volta außerhalb, wie ein Terminal.
- **Netz:** aus, auch zu diesem PC. Nach einem Ja gibt es Internet für diesen einen Befehl. Dann war im Versuch auch der Router im Heimnetz erreichbar.
- **Ende:** Ein Job Object beendet alle Kindprozesse mit.
- **Kein stiller Rückfall:** Volta prüft beim Start mit einem kleinen Befehl, ob die Sandbox hält. Hält sie nicht, fragt Volta wie bisher. Hält sie, aber ein Projektordner lässt sich nicht sperren (FAT-Laufwerk, ganzer Benutzerordner), läuft dort kein Befehl.

## Was sich auf dem PC ändert

- Der Projektordner bekommt einen Eintrag in den Zugriffsrechten, `.git` eigene Rechte. Die Rechte des Nutzers bleiben.
- Leserecht für alle Volta-Container auf Werkzeuge im Benutzerordner: Python, `.cargo/bin`, `.rustup`, `.local/bin`, `.bun/bin`, `.deno/bin`, `go/bin`. Nicht auf ganz `.cargo`, dort kann ein Schlüssel liegen.
- Python aus dem Microsoft Store und Node sind für Container gesperrt. Volta legt davon Kopien im Datenordner an (`volta/sandbox/tools`). Node braucht etwa 100 MB. Der erste Befehl dauerte dadurch 18 s, mit den Rechten für `.rustup` 28 s. Volta sagt das vorher einmal. Danach brauchen einfache Befehle 0,2 bis 0,7 s.
- Rust, CMake und `cl` finden Visual Studio im Container nicht selbst. Volta fragt darum einmal außerhalb nach dem Ort des Compilers (etwa 3 s) und gibt ihn weiter.
- Pro Projekt entsteht ein Container-Profil unter `%LOCALAPPDATA%\Packages\hokusai.volta.*`. Aufgeräumt wird noch nicht.

## Grenzen

- `ping` geht nicht, auch nicht als Pause.
- Pakete, die der Nutzer mit `pip install --user` installiert hat, sieht ein Befehl nicht.
- Das Feld `server` von `run` geht unter Windows weiterhin nicht.
- Rust und C bauen und laufen in der Sandbox (Visual Studio 18, cargo 1.95). Die installierte App ist geprüft: „Run“ mit Eingabe und ein Befehl von Qwen3 4B. Nicht geprüft: Go, Python von python.org, sehr große Projektordner, Windows 11 25H2.
