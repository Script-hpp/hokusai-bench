# Euler: frei bauen

Stand 2026-12-26. Das Modell schreibt den Blender-Code selbst, sieht das Ergebnis und bessert nach. Code: `src/atelier/euler/free.py`.

## Warum

Mit einem kurzen Vergleich (Qwen4 35B, UD-IQ2_S, zwei Objekte: Sellerie und Smoothie) war freies Bauen beide Male besser als Euler ohne Vorlagen. Die Bilder wurden nicht blind bewertet, und zwei Objekte sind wenig. Kleine Modelle wurden dabei nicht geprüft. Aus älteren Messungen ist bekannt, dass Vorlagen das 9B-Modell von 1 auf 15 von 16 Aufträgen bringen. Darum:

- Qwen4 35B baut frei, wenn „Euler finds a start“ gewählt ist und der Code eingesperrt läuft. Tiere entstehen weiter nach Regeln, weil sie laufen können.
- Alle anderen Modelle beginnen mit Vorlagen. Wer trotzdem frei bauen will, bekommt vorher eine Warnung.

## Ablauf

1. Das Modell hat zwei Werkzeuge: `run_bpy` und, wenn es Bilder sieht, `look`.
2. Nach jedem Lauf misst Euler, ob Teile schweben, ob das Objekt auf dem Boden steht und wie viele Dreiecke es hat. Das Modell bekommt die Fehler als Text.
3. Jeder Lauf, der etwas zeigt, wird ein Entwurf (`drafts<n>/d<m>.glb`, `.blend`, `.json`). Ein späterer Entwurf ist nicht immer besser.
4. Am Ende wählt das Modell unter den letzten vier Entwürfen. Sieht es keine Bilder, gilt der neueste. Der Nutzer kann einen anderen nehmen.
5. Eine Änderung beginnt mit der gespeicherten Szene. Dort gilt der neueste Entwurf.

Grenzen: 10 Antworten und 420 s für ein neues Objekt, 5 Antworten und 240 s für eine Änderung. „Good enough“ beendet die Arbeit früher.

Während der Arbeit zeigt die App die Kommentare aus dem Code, den das Modell gerade schreibt. Nichts davon ist erfunden.

## Sicherheit

- Linux mit bubblewrap: System nur lesbar, kein Home-Ordner, kein Netzwerk, schreibbar ist nur der eigene Arbeitsordner. Euler folgt keinen Verknüpfungen, die der Code dort anlegt.
- Windows, macOS und Linux ohne bubblewrap: keine Sperre. Euler startet erst, wenn der Nutzer zustimmt, und wählt freies Bauen nie von selbst.
- Nach jedem Auftrag endet dieses Blender. Gespeicherte Szenen öffnet Euler ohne Skripte.

## Offen

- Lauf mit echtem Qwen4 durch die App. Bisher liefen ein nachgestelltes Modell und früher aufgezeichneter Qwen4-Code.
- Sperre für Blender unter Windows und macOS.
- Blender des Nutzers über MCP.
