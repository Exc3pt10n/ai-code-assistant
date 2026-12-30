# Wegwerf-Linux zum Testen

Freiwillige Funktion, anfangs aus. Einrichten unter **Einstellungen › Arbeitsweise › Linux zum Testen**. Danach hat das Modell
das Werkzeug `run_in_linux` und soll Programme, Skripte und Tests zuerst dort ausprobieren statt auf deinem PC.

## Was es braucht

| | |
|---|---|
| Windows | WSL ab Version 3.0.5 mit seinen eingebauten Containern (`wslc`). Fehlt es, startet „Einrichten“ den Befehl `wsl --install --no-distribution`. Windows fragt nach Administratorrechten, danach ist ein Neustart nötig. |
| Docker | Ein vorhandenes Docker mit Linux-Containern geht auch, unter Linux ist es der einzige Weg. |
| Platz | 6 GB frei zum Einrichten. Etwa 500 MB Download, fertig rund 2 GB. |

Geladen werden die offiziellen Abbilder von Python und Node (Debian) von Docker Hub und `pytest` von PyPI. Die App liefert
nichts davon mit.

## So läuft ein Befehl

1. Das Projekt wird in den Container kopiert, danach nur noch, was sich geändert hat. Textdateien, die Git nur unter Windows mit
   Windows-Zeilenenden ablegt, kommen mit den Zeilenenden aus dem Repository an.
2. Der Befehl läuft dort ohne Verwalterrechte und ohne Netz.
3. Was er an Dateien anlegt oder ändert, bleibt im Linux. Das Modell bekommt nur die Namen genannt.
4. Braucht das Projekt eine davon, zum Beispiel eine neu erzeugte Lock-Datei, holt das Modell sie mit `copy_from_linux`. Du siehst die
   Änderung vorher und wirst immer gefragt, auch bei „Alles ohne Nachfrage“. Das geht mit Textdateien bis 2 MB.

Der Container bleibt zwischen den Befehlen bestehen, damit Installiertes und gestartete Server erhalten bleiben. Er endet
mit der App. Nach 15 Minuten ohne Befehl beendet er sich selbst, auch wenn die App abgestürzt ist.

**Internet** gibt es nur für einzelne Befehle, zum Beispiel `npm ci`, und nur nach Rückfrage, auch bei „Alles ohne Nachfrage“.
Ein solcher Befehl läuft in einem zweiten Container. Das Projekt, das persönliche Verzeichnis und `/tmp` wandern danach in den ohne
Netz. Programme in `~/.local/bin` findet jeder Befehl. Auch was die Installationsskripte von Bun, Deno und Rust ablegen, liegt im Suchpfad.

## ioBroker-Adapter

Ist das Projekt ein ioBroker-Adapter, hat das Modell zusätzlich `iobroker_run`. Es baut das Paket wie für npm (`npm pack`), installiert
es mit `js-controller` und Admin (mit Rückfrage wegen des Internets), richtet ioBroker ohne Netz frisch ein und startet eine Instanz.
Danach stehen Zustand, Protokoll, Datenpunkte und ein Bild der Einstellungsseite im Chat, und ioBroker wird wieder beendet.

- Das Bild macht ein unsichtbarer Browser auf deinem PC (Edge, Chrome …) mit den Sperren von „Webseite ansehen“. Er erreicht den Admin
  über einen Tunnel, den die App auf 127.0.0.1 öffnet und nach dem Bild schließt. In dieser Zeit könnte auch ein anderes Programm auf
  deinem PC diesen Test-Admin öffnen. Der Container selbst bekommt kein Netz.
- Geräte und Cloud-Dienste sind nicht erreichbar. Verbindungsfehler dazu im Protokoll sind normal. Ein nachgestelltes Gerät kann das
  Modell mit `run_in_linux` starten und dem Adapter über dessen Einstellungen nennen.
- Verschlüsselte Einstellungen wie Passwörter lassen sich nicht vorgeben. Die Tests des Adapters laufen dabei nicht mit.

## WordPress

Enthält das Projekt ein Plugin oder Theme, hat das Modell zusätzlich `wordpress_run`. PHP und MySQL gibt es im Linux nicht. Beides
ersetzt WordPress Playground: PHP als WebAssembly in Node, dazu SQLite. Beim ersten Mal lädt die App nach Rückfrage Playground von npm,
WordPress und das offizielle Plugin Check von wordpress.org und WP-CLI von GitHub, dazu die Plugins unter „Requires Plugins“ und das
Eltern-Theme. Nichts davon liegt AICA bei.

Danach läuft alles ohne Netz: frische Datenbank, aktivieren, Plugin Check, Seiten als Administrator öffnen, PHP-Meldungen lesen, ein Bild
machen, deaktivieren und die Aufräumroutine für das Deinstallieren starten. Das Modell kann einen Testbeitrag mit Shortcode oder Block
anlegen und eigenen PHP-Code in WordPress ausführen. Kopiert wird, was auch im Paket läge: ohne versteckte Dateien und ohne das, was
`.distignore` nennt.

- SQLite ist nicht MySQL: Eigene Tabellen und besondere SQL-Befehle können sich anders verhalten.
- Externe Dienste sind nicht erreichbar, ebenso Übersetzungen und Updates von wordpress.org.
- PHP ist 8.3 oder neuer, wenn das Plugin es verlangt. Blöcke müssen vorher gebaut sein (`npm run build`).
- Für das Bild gilt dasselbe wie bei ioBroker.

## Was geschützt ist

- Keine Windows-Laufwerke, keine Windows-Programme, keine Grafikkarte im Container.
- Keine Sonderrechte: Auch `root` könnte dort kein Laufwerk einbinden.
- Höchstens 4 GB Arbeitsspeicher, 4 Prozessorkerne, 1024 Prozesse und 10 Minuten je Befehl.
- Dateien, die nach Zugangsdaten aussehen (`.env`, Schlüssel, `.npmrc` …), werden nicht kopiert, ebenso `.git`, `node_modules`,
  virtuelle Umgebungen und Verknüpfungen.
- Vor dem ersten Einschalten prüft die App, ob das Linux wirklich abgeschottet ist. Sonst bleibt es aus.
- Geht das Linux gerade nicht, meldet die App das. Sie weicht nie still auf deinen PC aus.

## Grenzen

- Mit erlaubtem Internet erreicht der Befehl auch dein Heimnetz und die Kopie deines Projekts. Zugangsdaten mitten im Code
  erkennt die App beim Kopieren nicht.
- Für den Platz auf der Festplatte gibt es keine Obergrenze.
- Die Tests, die die App am Ende eines Auftrags selbst startet, laufen weiter auf deinem PC, weil dort die Pakete des Projekts sind.
- PHP (außer für WordPress, siehe oben), .NET, Java und andere Sprachen sind nicht dabei. Programme mit Fenstern lassen sich nicht ansehen.
- In „Nur lesen“, in der Nachtschicht und im Modellvergleich steht das Linux nicht zur Verfügung.
- „Linux löschen“ entfernt Container und Abbild. WSL bleibt, und Reste des Downloads können im Zwischenspeicher von WSL oder
  Docker liegen bleiben.

## Messwerte

Ein eigener Versuch auf Windows 11 Pro (WSL 3.0.5, 27.12.2026) bestand alle 16 Prüfungen zu Abschottung, Speichergrenze und
Netz. Start 0,2 Sekunden, die Linux-Maschine von WSL belegte dabei 1,3 bis 2,9 GB Arbeitsspeicher.

`wslc` begrenzt nur den Arbeitsspeicher, nicht das Auslagern auf die Platte (1546 MB ausgelagert bei 512 MB Grenze). Die App
schaltet das Auslagern deshalb nach dem Start für ihren Container ab.

Tests: `tests/test_linux.py`, mit echtem Container `KERN_LINUX_ECHT=1`.
