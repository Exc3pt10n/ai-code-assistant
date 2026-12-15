# Sprint 1 – „Seriös entwickeln“

Ziel: AI Code Assistant so absichern und erweitern, dass man damit an echten Projekten arbeiten kann,
ohne Angst um den Rechner oder den Hauptzweig zu haben – und Verbesserungen messbar werden.

Reihenfolge nach Nutzen pro Aufwand. Hardware/Modellgröße (Punkt 1 der Liste) ist kein Software-Thema
und bleibt außerhalb des Sprints.

| # | Thema | Ergebnis | Status |
|---|-------|----------|--------|
| 1 | Sicherheit beim Ausführen | Sperrliste für gefährliche Befehle (auch bei „Alles automatisch“), Rückfrage bei riskanten Befehlen, Sicherungspunkt vor jeder Aufgabe mit „Stand vor dieser Aufgabe wiederherstellen“ | erledigt (0.1.30) |
| 2 | Zweige & Pull-Requests | Pro Aufgabe optional ein eigener Zweig; im GitHub-Fenster „Als Pull-Request hochladen“ statt direkt auf main | erledigt (0.1.31) |
| 3 | Mehr Sprachen prüfen | Test-/Build-Erkennung für JavaScript/TypeScript, C#, Java, Go, Rust, PHP; Selbstprüfung nach Änderungen auch dort | als Nächstes |
| 4 | Aufgabensammlung | Feste Sammlung echter Aufgaben in mehreren Sprachen, automatisch auswertbar; im Modellvergleich wählbar | offen |
| 5 | VS-Code-Anbindung | Erweiterung: markierten Code/aktuelle Datei an AI Code Assistant schicken, Projekt automatisch öffnen | offen |
| 6 | Große Projekte | Gezielte Suche nach den relevanten Stellen statt ganzer Dateien (Stufe 2 des Konzepts) | offen – Forschung, nach Messung |

Definition of Done je Punkt: automatische Tests (Linux + Windows-CI grün), in der Oberfläche durchgeklickt,
Version auf GitHub, kurze Beschreibung im README.
