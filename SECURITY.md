# Sicherheit

## Eine Schwachstelle melden

Bitte melde Sicherheitslücken **nicht** als öffentliches Issue. Nutze stattdessen auf GitHub
**Security → Report a vulnerability** (private Meldung) in diesem Repository.
Fehlt diese Schaltfläche, öffne ein Issue mit dem Titel „Sicherheitsmeldung – bitte Kontakt“ **ohne Einzelheiten**;
der Kontakt für die Details wird dann privat vereinbart.

Hilfreich sind: betroffene Version (Einstellungen → Erweitert → Über), Schritte zum Nachstellen und was ein
Angreifer damit erreichen könnte. Du bekommst eine Eingangsbestätigung, sobald die Meldung gelesen wurde.
Behoben wird in der nächsten Version; die automatische Aktualisierung verteilt sie an alle Nutzer.

## Unterstützte Versionen

Sicherheitskorrekturen gibt es nur für die jeweils neueste Version. Die App aktualisiert sich standardmäßig selbst.

## Wie AI Code Assistant geschützt ist

- **Lokaler Server:** nur an `127.0.0.1` gebunden, mit einem bei jedem Start neu erzeugten Schlüssel und Prüfung des
  `Host`-Kopfes. Webseiten im Browser können die App nicht fernsteuern.
- **Befehle:** laufen nur im Projektordner. Eine Sperrliste verhindert gefährliche Befehle immer; riskante Befehle
  (z. B. `git push`, ganze Ordner löschen) werden immer nachgefragt. Programme aus dem Projekt selbst laufen ohne
  Rückfrage nur im Modus „Alles ohne Nachfrage“.
- **Schlüssel:** GitHub-Zugang und Websuche-Schlüssel werden unter Windows mit der Windows-Datenschutz-API (DPAPI)
  verschlüsselt gespeichert und erscheinen nie in Protokollen, Fehlerberichten oder der Oberfläche.
- **GitHub-Anmeldung:** über den Geräte-Code-Ablauf von GitHub; die App kennt kein Passwort und kein Client-Secret.
- **Updates:** nur aus veröffentlichten GitHub-Releases. Ein Release entsteht erst, wenn alle Tests unter Windows
  bestanden sind; die Version im heruntergeladenen Archiv muss zum Release passen, sonst wird abgebrochen.
- **Inhalte aus dem Internet** (Suchergebnisse, Webseiten) gelten als nicht vertrauenswürdig und werden dem Modell
  als Daten, nicht als Anweisung übergeben.

## Bekannte Grenzen

- Das Installationsprogramm ist **nicht digital signiert**. Windows SmartScreen warnt deshalb beim ersten Start.
- Die Befehlsregeln schützen vor typischen Fehlgriffen eines Sprachmodells, sie sind **keine Sandbox**. Bei
  fremden Projekten den Modus „Nur mit Nachfrage“ verwenden.
- Mit einem Cloud-Modell verlassen Auftrag, gelesene Dateiausschnitte und Befehlsausgaben den Rechner.
