# Chess Review

Lokale Review für fertige Schachpartien unter Windows 10 und 11 (x64).

1. Starte `ChessReview.exe` im Ordner `ChessReview`. Im Projekt liegt er unter `dist\ChessReview`. Wenn du das ZIP verwendest, entpacke zuerst den ganzen Ordner.
2. Kopiere in einer fertigen Chess.com-Partie über **Teilen → PGN** den PGN-Text oder lade die Datei herunter.
3. Füge den Text ein und klicke auf **Analysieren**, oder öffne die Datei mit **PGN öffnen**. Du kannst die Partie sofort nachspielen, während Stockfish die Zugnoten ergänzt.
4. Wähle einen Zug und klicke auf **Bestzug**. Orange markiert den gespielten Zug, Grün die Engine-Empfehlung. Mit der Navigation oder den Pfeiltasten gehst du die Fortsetzung durch. Die Glühbirne öffnet die Erklärung, der Rechtspfeil springt zum nächsten Schlüsselzug.
5. Wenn Chess.com anders urteilt, wähle optional die **Originalnote** und klicke auf **Vergleich kopieren**. Füge den Text zum Abgleich im Chat ein.
6. Für einen eigenen Zug klicke **Vor dem Zug ausprobieren** und ziehe eine Figur auf ein anderes legales Feld. Stockfish zeigt die beste Antwort und die Bewertung aus Weißsicht. **Zurück zur Partie** verwirft die freie Variante. Zeichne eigene Pfeile, indem du mit gedrückter rechter Maustaste von einem Feld zum anderen ziehst.

Die App verarbeitet Standardschach, auch aus einer FEN-Startstellung. Beim Schließen werden Partie und Review verworfen. Die Analyse braucht keine Internetverbindung.

Die HTML-Ansicht läuft im Windows-Programm und wird aus lokalen Dateien geladen. Die Übersicht der Symbole und ihrer Funktionen steht im Quellprojekt unter `web/UI-Referenz.md`.

## Kennzahlen und Abgleich

- Die Grundnoten verwenden die [veröffentlichten Verlustgrenzen von Chess.com](https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc) mit einer eigenen Umrechnung. **Great** kann sowohl einen einzigen deutlich stärkeren Zug als auch das entscheidende Ausnutzen eines Gegnerfehlers markieren. **Brilliant** folgt einer eigenen Opferprüfung. Beide Sondernoten können vom Original abweichen.
- **Book** erkennt zusammenhängende Eröffnungsfolgen über einen lokalen Stellung-und-Zug-Abgleich. Ein Zug mit mindestens fünf Prozentpunkten erwartetem Verlust beendet die Theorie. Die Daten stammen aus [3.865 öffentlichen Lichess-Eröffnungszeilen (CC0)](https://github.com/lichess-org/chess-openings/tree/48a8c0e733facfdc9a3723fe882e51ec28014074).
- **Forced** kennzeichnet den einzigen legalen Zug. **Miss** steht für eine ausgelassene konkrete Gewinnchance, zum Beispiel ein Matt in einem Zug. Ein **Blunder** setzt in der Analyse verlorenes Material oder zugelassenes Matt voraus. [Chess.com Game Review V2](https://www.chess.com/news/view/chesscom-launches-game-review-v2)
- **Accuracy** nutzt die [veröffentlichte Näherung von whatsthisposition](https://github.com/acunli/whatsthisposition/blob/main/docs/HOW-IT-WORKS.md) mit gepaarten Engine-Suchen. Erzwungene Einzelzüge fallen aus dem Mittelwert, Book-Züge zählen als korrekt. Der Wert kann von CAPS2 abweichen.
- **Spiel-Elo** nutzt [öffentliche Rapid- und Blitz-Vergleichskurven](https://github.com/Ginzoh/chess-review/blob/main/public/js/rating.js) ab vier bewertbaren Zügen je Seite. Kurze Partien, Bullet, FEN-Startstellungen und Partien ohne Bedenkzeit sind als grobe Schätzung gekennzeichnet. Der Schätzbereich steht im Tooltip. Das angegebene Spieler-Rating im PGN dient, wenn passend, als Anker.
- Die Tiefe von Stockfish ist auf 20 ausgerichtet. Ein Limit von 1,2 Millionen Knoten pro Suche begrenzt die Rechenzeit, daher kann die erreichte Tiefe je Zug niedriger sein.
- Für ein Spiel mit dokumentierten Originalnoten kann `scripts/compare.py` die Abweichungen und Treffer der Sonderlabels auswerten. Das öffentliche Monatsarchiv liefert teils Accuracy-Werte, aber keine vollständigen Zugnoten. Ähnliche Prozentwerte belegen deshalb keine Übereinstimmung der Labels.

### Erste Vergleichsmessung (Version 0.1)

Drei öffentliche Rapid-Partien derselben Spielerin wurden mit dem Standardprofil ausgewertet. Die 294 Halbzüge benötigten etwa 68–79 Sekunden je Partie auf dem Testrechner. Über sechs Spielergebnisse lag die lokale Accuracy im Mittel **8,75 Prozentpunkte** über dem Chess.com-Wert. Diese kleine Stichprobe enthält keine Chess.com-Zugnoten oder Originalwerte für Spiel-Elo. Dafür lässt sich noch keine Übereinstimmung angeben. [Partie 1](https://www.chess.com/game/live/121986621811), [Partie 2](https://www.chess.com/game/live/121988332017), [Partie 3](https://www.chess.com/game/live/121989565667)

## Aus dem Quellcode starten oder packen

Installiere `requirements.txt` mit Python 3.12 und entpacke das [offizielle Stockfish-19-Archiv für Windows x86-64](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19) nach `engine\stockfish-19`. Die EXE liegt danach unter `engine\stockfish-19\stockfish`. Erzeuge mit `python scripts/make_pieces.py` die Brettgrafiken. Danach startet `python app.py` die App. `build.ps1 -PythonExe <Pfad zu python.exe>` baut den portablen Ordner. Mit `-VersionFolder v0.3.1` entsteht er unter `dist\v0.3.1\ChessReview`. Der mitgelieferte Build setzt keinen lokal installierten Python voraus. Über `ChessReview.exe --classic` lässt sich die vorherige Oberfläche öffnen.

Tests ausführen: `python -m unittest discover -s tests -v`. Die HTML-Oberfläche lässt sich zusätzlich mit `python scripts/verify_html.py` im Windows-Renderer prüfen.

Die Engine [Stockfish 19](https://github.com/official-stockfish/Stockfish/tree/sf_19) steht unter GPLv3. Die Stockfish-Lizenz liegt im `engine`-Unterordner des portablen Pakets. Die HTML-Ansicht verwendet eigene Holzfiguren. Die klassische Ansicht benutzt Brettfiguren aus [python-chess](https://github.com/niklasf/python-chess).
