# Sprint 1 – „Seriös entwickeln“

Ziel: AI Code Assistant so absichern und erweitern, dass man damit an echten Projekten arbeiten kann,
ohne Angst um den Rechner oder den Hauptzweig zu haben – und Verbesserungen messbar werden.
Grundsatz aus dem Konzept („Bake & Stream“): Was sich als festes Werkzeug lösen lässt, löst ein festes
Werkzeug – nicht das Modell. Die Messungen (96 % Schreiben, 4 % Lesen) verlangen Investitionen auf der
Ausgabeseite (Diffs, Codemods, Drafter) statt vorberechnetem Lesespeicher.

## Erledigt

| # | Thema | Ergebnis | Version |
|---|-------|----------|---------|
| 1 | Sicherheit beim Ausführen | Sperrliste, Rückfrage bei riskanten Befehlen, Sicherungspunkt vor jeder Aufgabe | 0.1.30 |
| 2 | Zweige & Pull-Requests | „Als Pull-Request“ oder „Direkt auf main“, Zurück zu main | 0.1.31 |
| – | Umzug & Lizenz | öffentliches Repo ai-code-assistant, proprietäre Lizenz | 0.1.32 |

## In Arbeit – zwei parallele Stränge

Damit sich die Stränge nicht in die Quere kommen, sind die Dateien aufgeteilt.

### Strang A – Hauptsitzung (Modell- und Agenten-Seite)

Dateien: `kern/agent.py`, `kern/tools.py`, `kern/project.py`, `kern/hardware.py`, `kern/codemod.py` (neu)

| # | Thema | Ergebnis |
|---|-------|----------|
| A1 ✅ | AMD- und Intel-Grafikkarten erkennen (0.1.33) | Grafikspeicher, Auslastung, Temperatur auch ohne NVIDIA (Windows: Leistungsindikatoren / WMI) |
| A2 ✅ | Mehr Sprachen selbst prüfen (Sprint-Punkt 3) | Test-/Build-Erkennung für JavaScript/TypeScript, C#, Java (Maven/Gradle), Go, Rust, PHP; Selbstprüfung und „Tests zuerst“ auch dort |
| A3 ✅ | Codemod „Umbenennen“ (Vision: Fixed-Function) | Werkzeug `rename_symbol`: eine Entscheidung des Modells → alle Fundstellen deterministisch geändert, mit Vorschau und Rückgängig |
| A4 ✅ | Screenshots und Dateien im Chat (Wunsch) | Büroklammer, Strg+V, Hineinziehen; Textdateien gehen als Text ans Modell, Bilder an Modelle mit Bilderkennung, sonst klarer Hinweis |
| A5 ✅ | Texterkennung (OCR) für Modelle ohne Bilderkennung (Wunsch) | Windows-eigene Texterkennung (Windows.Media.Ocr), sonst Tesseract; erkannter Text geht ans Modell, Schritt im Chat aufklappbar, abschaltbar |
| A6 ✅ | Fenster merkt sich Größe, Position, maximiert (Wunsch) | pywebview-Ereignisse, Prüfung gegen abgesteckte Bildschirme |
| A7 ✅ | Internet-Recherche (Wunsch) | `web_search`/`web_fetch`; Aus/Nachfragen/Erlaubt; Ollama-Websuche, SearXNG, DuckDuckGo als Notlösung; lokales Netz gesperrt; Links anklickbar |

### Strang B – Untersitzung (GitHub-Werkzeuge und Aufgabensammlung)

Dateien: `kern/github.py`, `kern/compare.py`, `kern/aufgaben/` (neu), GitHub- und Vergleichs-Teile von
`kern/server.py` und `kern/ui/app.js`, `kern/ui/style.css` (nur angehängte Regeln)

| # | Thema | Ergebnis | Status |
|---|-------|----------|--------|
| B1 | Sicherheitsprüfung vor dem Hochladen in öffentliche Repos | Geschichte und Dateien nach Schlüsseln/Zugangsdaten durchsuchen, Warnung mit Fundstellen, Hochladen erst nach Bestätigung | ✅ (0.1.39) |
| B2 | „Lizenz hinzufügen“ | Geprüfte Vorlagen (proprietär, MIT, Apache 2.0) mit Name und Jahr, aus dem GitHub-Fenster | ✅ (0.1.39) |
| B3 | Bau-Status anzeigen | Letzter GitHub-Actions-Lauf und neuestes Release des Projekts im GitHub-Fenster | ✅ (0.1.39) |
| B4 | „Projekt umziehen“ | In ein anderes (leeres) Repo verschieben: Sichtbarkeit prüfen, B1 ausführen, komplette Geschichte hochladen, Remote umstellen | ✅ (0.1.39) |
| B5 | Aufgabensammlung (Sprint-Punkt 4) | 13 Aufgaben in Python (5), JavaScript (5) und SQL (3), automatisch auswertbar, im Modellvergleich wählbar | ✅ (0.1.39) |

## Sprint 2 – Feste Werkzeuge und Messung

Grundlage: Aufgabensammlung mit qwen3.5:9b, 33/39 gelöst (Python 11/15, JavaScript 15/15, SQL 7/9).

| # | Thema | Ergebnis | Status |
|---|-------|----------|--------|
| S0 | Fehler aus der Aufgabensammlung | Code aus dem Chat landet in der im Auftrag genannten Datei; neue Methoden werden neben geänderten in die Klasse eingefügt | ✅ (0.1.43) |
| S1 | Codemod „Datei verschieben“ | Werkzeug `move_file`: Datei verschieben/umbenennen, Importe in Python und JS/TS anpassen, schneller Weg ohne Modell, Rückgängig | ✅ (0.1.44) |
| S2 | Codemod „Parameter umbenennen“ | Werkzeug `rename_parameter` (Python): Kopf, Rumpf und Schlüsselwort-Argumente an allen Aufrufstellen, schneller Weg ohne Modell | ✅ (0.1.45) |
| S3 | Aufgabensammlung erweitern | 5 schwere Aufgaben (mehrere Dateien, genaue Spezifikation, Randfälle) als eigener Umfang „Schwere Aufgaben“ | ✅ 0.1.46 |
| S5 | Lokale Websuche | unsichtbares Browserfenster (Edge-Engine) mit Bing/Google/DuckDuckGo/Ecosia, ohne Schlüssel und Kosten | ✅ 0.1.47 (unter Windows noch zu bestätigen) |
| S6 | Befunde aus den schweren Aufgaben | Pfade mit vorangestelltem Projektordner landen in der richtigen Datei; Selbstprüfung ohne Tests meldet fehlende Importe (undefinierte Namen) | ✅ 0.1.48 |
| S7 | Befunde aus dem 35b-Vergleich | eigener Prüflauf des Modells überspringt die Namensprüfung nicht mehr; beliebige Befehle zählen nicht als Prüfung; mehrzeilige `python -c`-Befehle laufen unter Windows vollständig; Hinweis auf Python, wenn `sqlite3` fehlt | ✅ 0.1.49 |
| S8 | Selbsttest und Teilpunkte | ohne Tests im Projekt schreibt das Modell ein kurzes Prüfskript (Python/JS/SQL), führt es aus und bessert nach; das Skript wird danach gelöscht (abschaltbar unter Einstellungen → Allgemein → Prüfen). Schwere Aufgaben vergeben Teilpunkte je Einzelprüfung | ✅ 0.1.50 |
| S4 | VS-Code-Anbindung | markierten Code schicken, Änderungen im Editor | offen |

Zurückgestellt (Wunsch, später): SearXNG auf dem eigenen Webserver als Suchdienst.

## Später (nach Messung)

| # | Thema | Warum später |
|---|-------|--------------|
| 5 | VS-Code-Anbindung | eigenes Paket, eigener Release-Weg |
| 6 | Große Projekte (F1 ausbauen, ggf. F2) | erst wenn Messungen an großen Projekten einen hohen Leseanteil zeigen |
| V1 | Kopier-Drafter (spekulatives Schreiben) | braucht llama.cpp direkt statt Ollama; Nutzen erst auf echter Hardware messen |

Definition of Done je Punkt: automatische Tests (Linux + Windows-CI grün), in der Oberfläche durchgeklickt,
Version auf GitHub, kurze Beschreibung im README.
