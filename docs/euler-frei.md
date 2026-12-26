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

Grenzen: 420 s und 24 Antworten für ein neues Objekt, 240 s und 12 Antworten für eine Änderung. „Good enough“ beendet die Arbeit früher.

Während der Arbeit zeigt die App die Kommentare aus dem Code, den das Modell gerade schreibt. Nichts davon ist erfunden.

## Hilfen gegen kleine Fehler

Ein Lauf mit Qwen3.6 35B (UD-IQ3_XXS) am 2026-12-26 brachte zuerst kein Objekt: Der Code brach an Kleinigkeiten ab, und das Modell schrieb jedes Mal alles neu. Darum gibt es:

- `paint(obj, "#rrggbb")` und `tube(name, punkte, radius, farbe)` als fertige Helfer. Schreibt das Modell eigene Fassungen davon, gelten trotzdem die fertigen.
- Die Fehlermeldung nennt die Zeile und was schon in der Szene steht. Das Modell macht ab dort weiter.
- Variablen bleiben zwischen den Läufen erhalten.
- Ein Objekt, das schon in der Sammlung ist, bricht den Code nicht mehr ab.
- Farben, die nur für die Vorschau gesetzt sind, gelten auch im Export.
- Runde Flächen werden geglättet, Kanten über 34 Grad bleiben scharf. Hat das Modell selbst geglättet, bleibt seine Wahl.

## Läufe mit echten Modellen

Beide am 2026-12-26, je ein Objekt, nach Augenschein beurteilt.

### Qwen4 35B A3B UD-IQ2_S, mit Bildern, auf dem Laptop

- **Ablauf:** Freies Bauen wurde von selbst gewählt. 12 Entwürfe in 5:18 min, kein Code-Fehler, nichts schwebt. Der erste Entwurf stand nach 36 s. „make the straw green“ dauerte 11 s und traf nur den Strohhalm.
- **Ergebnis:** ab Entwurf 1 klar ein Smoothie: Becher, Deckel, Strohhalm, Erdbeere.
- **Schwächen:** Viele Entwürfe drehten sich nur um den Knick im Strohhalm, weil `tube` jede Ecke rundete. Dafür gibt es jetzt `bend=True`. Rundungen waren eckig, sie werden jetzt geglättet. Beides lief noch nicht mit einem echten Modell.
- **Falsche Wahl:** Das Modell nahm Entwurf 12. Dort liegen Deckel und Schaum genau aufeinander und flackern. Entwurf 11 war besser.

### Qwen3.6 35B

Qwen3.6 35B A3B UD-IQ3_XXS mit Bildern auf dem Heim-PC (GTX 1660 Super, 16 GB RAM), Blender auf dem Laptop. Auftrag „Build a smoothie“, danach „make the straw green“. Ein Objekt, ein Lauf mit allen Hilfen.

- **Ablauf:** 6 Entwürfe in 7:24 min, keiner mit schwebenden Teilen, ein Code-Lauf mit Fehler. Die Änderung traf nur den Strohhalm.
- **Ergebnis:** schwach. Ein niedriger, deckender Zylinder mit Strohhalm und Kirsche, nicht als Smoothie zu erkennen. Vom ersten bis zum sechsten Entwurf wurde es kaum besser.
- **Folge:** Qwen3.6 baut nicht von selbst frei. Das „Glas“ verdeckte den Inhalt, weil Euler keine Durchsicht kennt. Das steht jetzt im Auftrag an das Modell, ein Lauf damit fehlt.

## Sicherheit

- Linux mit bubblewrap: System nur lesbar, kein Home-Ordner, kein Netzwerk, schreibbar ist nur der eigene Arbeitsordner. Euler folgt keinen Verknüpfungen, die der Code dort anlegt.
- Windows, macOS und Linux ohne bubblewrap: keine Sperre. Euler startet erst, wenn der Nutzer zustimmt, und wählt freies Bauen nie von selbst.
- Nach jedem Auftrag endet dieses Blender. Gespeicherte Szenen öffnet Euler ohne Skripte.

## Offen

- Ein Lauf durch die echte App.
- Messen, ob zwei Flächen genau aufeinander liegen. Sie flackern, und das Modell übersieht es.
- Früher aufhören, wenn neue Entwürfe nichts mehr bringen.
- Sperre für Blender unter Windows und macOS.
- Blender des Nutzers über MCP.
