# Prüfliste für Windows (Release 0.2.0)

Diese Punkte lassen sich nur auf einem echten Windows-Rechner mit Grafikkarte prüfen. Abhaken, Auffälliges mit
**Einstellungen → Über und Hilfe → Fehlerbericht speichern** festhalten und die ZIP-Datei weitergeben.

## Vor jeder Veröffentlichung
- [ ] Testreihe „Verlässlichkeit“ mit echtem Modell bestanden, drei Durchläufe ([VERLAESSLICHKEIT.md](VERLAESSLICHKEIT.md))

## Installation und Update
- [ ] Update von 0.1.x auf 0.2.0 kommt automatisch, nach „Jetzt neu starten“ läuft 0.2.0
- [ ] Fenster „Was ist neu“ erscheint einmal; nach „Verstanden“ beim nächsten Start nicht mehr
- [ ] Fenstergröße und Maximierung bleiben nach dem Neustart erhalten

## Chat und Selbsttest
- [ ] Projekt ohne Tests: nach einer Änderung erscheint „prüft seine Änderung … Regel für Regel“
- [ ] Prüfskript wird danach gelöscht (kein `_selbsttest…` / `selbsttest…` im Projekt)
- [ ] Hinweis „Das Prüfskript deckt die Regeln … noch nicht ab“ erscheint, wenn Regeln fehlen (nicht bei jedem Auftrag)
- [ ] Befehle wie `rm datei` oder `cat datei` des Modells laufen (Schritt zeigt „adapted from: …“)
- [ ] Screenshot per Strg+V anhängen; bei Modell ohne Bilderkennung wird Text erkannt (Texterkennung)

## Internet
- [ ] Websuche ohne Schlüssel: Frage mit Recherche liefert Treffer (unsichtbares Browserfenster, Bing)
- [ ] Bei einer Sicherheitsabfrage der Suchmaschine öffnet sich das Fenster sichtbar und schließt danach wieder

## GitHub
- [ ] Repository öffnen, Änderung „Als Pull-Request“ hochladen, Pull-Request erscheint auf GitHub
- [ ] Bau-Status und Lizenz werden im GitHub-Fenster angezeigt

## Modellvergleich (Abnahme Sprint 3)
- [ ] „Schwere Aufgaben“, nur `qwen3.5:9b`, 3 Durchläufe: Fortschrittsbalken und letzter Schritt bewegen sich
- [ ] Ergebnis: mindestens **6 / 15 gelöst** und **12 / 15 Punkte**, höchstens **40 min** (vorher 3 / 15, ca. 10,8 Punkte, 36 min)
- [ ] Unter dem Ergebnis steht der Vergleich mit dem letzten Lauf
- [ ] „Aufgabensammlung“ mit `qwen3.5:9b`: mindestens 33 / 39 (kein Rückschritt)
- [ ] Fehlerbericht speichern → ZIP in „Downloads“, im Explorer markiert
