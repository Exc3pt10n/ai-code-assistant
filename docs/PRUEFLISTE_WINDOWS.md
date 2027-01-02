# Prüfliste vor einer Veröffentlichung

Stand: Version 0.60.11. Die automatischen Tests decken das meiste ab. Diese Liste nennt, was vor der Freigabe grün sein muss und
was nur ein echter Rechner zeigen kann. Auffälliges mit **Einstellungen → Über und Hilfe → Fehlerbericht speichern** festhalten.

## Automatisch, muss grün sein

- [ ] „Tests unter Linux“ auf der letzten Fassung
- [ ] „Tests unter Windows“ auf der letzten Fassung. An einem Pull-Request startet dieser Lauf nur von Hand.
- [ ] Bau des Installationsprogramms auf `main`: Er installiert, startet und deinstalliert die App zur Probe und legt den Entwurf an.
      Scheitert er, zeigt die App das beim Herausgeber oben im Fenster an.

## Freigabe, nur auf dem Rechner des Herausgebers

- [ ] Nummer in `kern/__init__.py` erhöht, Abschnitte in `CHANGELOG.md` und `kern/CHANGELOG.en.md` vorhanden
- [ ] Entwurf in der App unterschreiben und veröffentlichen (Einstellungen → Allgemein). Nie von Hand auf GitHub: Ohne
      Unterschrift lehnt der Updater die Version ab.
- [ ] Das Update kommt in einer installierten App an, „Was ist neu“ erscheint einmal

## Mit echtem Modell

- [ ] Testreihe „Verlässlichkeit“, drei Durchläufe ([VERLAESSLICHKEIT.md](VERLAESSLICHKEIT.md)), wenn sich am Umgang mit Aufträgen
      und Rückfragen etwas geändert hat
- [ ] Modellvergleich „Schwere Aufgaben“ und „Aufgabensammlung“, wenn sich am Ablauf des Agenten etwas geändert hat. Vergleichswerte
      mit `qwen3.5:9b` auf 8 GB: 3 von 15 und 33 von 39

## Nur auf einem echten Windows-Rechner zu sehen

- [ ] Grafikkarte: Modell liegt ganz im Grafikspeicher, Anzeige unter „Umgebung“ stimmt
- [ ] Eigenes Fenster: Größe und Position bleiben nach dem Neustart, „Speichern unter …“ und „Im Ordner zeigen“ an einer Datei im Chat
- [ ] Websuche ohne Schlüssel im unsichtbaren Browserfenster, auch mit einer Sicherheitsabfrage der Suchmaschine
- [ ] Text aus einem Screenshot, wenn das Modell keine Bilder sieht
- [ ] Meldung von Windows bei fertigem Auftrag im Hintergrund
- [ ] Linux zum Testen über WSL einrichten und benutzen
- [ ] Office-Add-in mit Visual Studio und laufendem Office, Makros in echtem Excel
- [ ] Cloud-Modell: Anzeige von Nutzung und Kosten
