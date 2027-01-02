# Sicherheit

## Eine Schwachstelle melden

Bitte melde Sicherheitslücken **nicht** als öffentliches Issue. Nutze stattdessen auf GitHub
**Security → Report a vulnerability** (private Meldung) in diesem Repository.
Fehlt diese Schaltfläche, öffne ein Issue mit dem Titel „Sicherheitsmeldung – bitte Kontakt“ **ohne Einzelheiten**;
der Kontakt für die Details wird dann privat vereinbart.

Hilfreich sind: betroffene Version (Einstellungen → Über und Hilfe), Schritte zum Nachstellen und was ein
Angreifer damit erreichen könnte. Du bekommst eine Eingangsbestätigung, sobald die Meldung gelesen wurde.
Behoben wird in der nächsten Version; die automatische Aktualisierung verteilt sie an alle Nutzer.
Ausnahme ist die mitgelieferte Python-Laufzeit unter Windows: Sie kommt nur mit dem Installationsprogramm. Ist sie
veraltet, weist die App unter „Über und Hilfe“ darauf hin.

## Unterstützte Versionen

Sicherheitskorrekturen gibt es nur für die jeweils neueste Version. Die App aktualisiert sich standardmäßig selbst.

## Wie AI Code Assistant geschützt ist

- **Lokaler Server:** nur an `127.0.0.1` gebunden, mit einem bei jedem Start neu erzeugten Schlüssel und Prüfung des
  `Host`-Kopfes. Webseiten im Browser können die App nicht fernsteuern.
- **Befehle:** laufen nur im Projektordner. Eine Sperrliste verhindert bekannte gefährliche Befehle in jedem Modus; bei bekannten
  riskanten Befehlen (z. B. `git push`, ganze Ordner löschen, Dateien außerhalb des Projekts ändern) fragt die App nach. Sie erkennt beides am Text des
  Befehls: Verschleierte Befehle und Skripte erfasst sie nicht. Ausnahme: Ein normales Hochladen, das dein Auftrag verlangt,
  läuft bei „Alles ohne Nachfrage“ ohne Rückfrage, solange nichts nach Zugangsdaten aussieht. Programme aus dem Projekt selbst laufen ohne
  Rückfrage nur im Modus „Alles ohne Nachfrage“. Programme sucht die App nur im Suchpfad, nie im Projektordner.
  Eingaben in eine offene Konsole gelten als Befehle. Sieht eine Eingabe in ein anderes Programm wie ein riskanter Befehl
  aus, fragt die App ebenfalls.
- **Dateien:** Netz- und Gerätepfade außerhalb des Projekts lehnt die App allein am Text ab, ohne darauf zuzugreifen.
  Hat eine Datei im Projekt einen zweiten Namen (harte Verknüpfung), trennt die App ihn vor dem Ändern.
- **Schlüssel:** GitHub-Zugang und Websuche-Schlüssel werden unter Windows mit der Windows-Datenschutz-API (DPAPI)
  verschlüsselt gespeichert, ebenso Datenbank-Passwörter und MCP-Schlüssel. Schlüssel und Passwörter, die die App
  kennt, werden aus Protokoll und Fehlerbericht entfernt; Werte unter 8 Zeichen lassen sich nicht sicher erkennen.
- **Anmeldedaten für Websites:** Das Modell bekommt Name und Adresse, nie das Passwort. Die App setzt es ein und schickt es nur an
  die eingetragene Adresse, nie an eine Weiterleitung zu einem anderen Server, und ohne Verschlüsselung (`http://`) nur an den eigenen
  Rechner. Steht es in der Antwort, wird es ersetzt. Jede Änderung fragt nach, Aufträge ohne Zuschauer nutzen keine Anmeldedaten.
  Hochgeladen werden nur Dateien aus dem Projekt und Bilder aus dem Chat, nie aus `.git` und nie Dateien mit Zugangsdaten. Gesendet wird
  genau der Inhalt, den die Rückfrage zeigt; kann sie ihn nicht zeigen, warnt sie.
- **GitHub-Schlüssel:** geht nur an einzelne Git- und `gh`-Netzbefehle zu GitHub, nie an Hooks, Tests oder Aufträge
  ohne Zuschauer.
- **Git:** Nennt ein Ordner in seinen Git-Einstellungen Programme, bleibt Git dort aus, bis der Nutzer zustimmt. Hooks
  laufen erst nach Zustimmung. Zustimmungen liegen als Prüfsumme im Datenordner; ändern sich die Einträge, fragt die
  App neu.
- **Server per SSH:** Die App erreicht nur Server, die der Nutzer eingetragen und deren Schlüssel er bestätigt hat. Ein anderer
  Schlüssel bricht die Verbindung ab. Ohne Rückfrage laufen nur Befehle, die eine feste Liste als lesend kennt; die App
  schreibt sie neu und mit Anführungszeichen, bevor sie zum Server gehen. Passwörter kennt sie nicht. Der auf Wunsch
  angelegte Schlüssel liegt ohne Passwort im Datenordner, lesbar nur für das eigene Konto. Zugangsdaten in der Ausgabe
  verdeckt sie nach üblichen Namen und Formen. Bei einer unbekannten Shell fragt sie vor jedem Befehl. Skripte, die selbst eine Verbindung aufbauen, erkennt sie nicht.
- **Prüfer und Sprachserver**, die Projektcode ausführen, starten nur mit „Alles ohne Nachfrage“ oder nach
  ausdrücklicher Freigabe, nie in „Nur lesen“.
- **GitHub-Anmeldung:** über den Geräte-Code-Ablauf von GitHub; die App kennt kein Passwort und kein Client-Secret.
- **Updates:** nur aus veröffentlichten GitHub-Releases. Ein Release entsteht erst, wenn alle Tests unter Windows
  bestanden sind; die Version im heruntergeladenen Archiv muss zum Release passen, sonst wird abgebrochen.
  Jedem Release liegt `SHA256SUMS.txt` bei; der Updater prüft damit jede Programmdatei und spielt nie eine ältere
  Version ein.
- **Linux zum Testen (freiwillig):** Programme und Tests laufen in einem Container ohne Netz mit einer Kopie des Projekts.
  Eine Datei daraus kommt nur nach Ansicht der Änderung und Zustimmung ins Projekt.
  Grenzen: [docs/LINUX.md](docs/LINUX.md).
- **Makros und Add-ins in Office:** Jeder Lauf in Excel oder Word braucht eine Zustimmung. Excel bekommt eine Kopie der Arbeitsmappe.
  Arbeitsmappen, die Windows als heruntergeladen kennzeichnet, führt die App nicht aus. Makros laufen trotzdem mit deinen
  Rechten und ohne Schreibschutz.
- **Mergen:** nur nach Ansicht und Zustimmung, und nur genau der angezeigte Stand. Bei Updates von Dependabot und Renovate stehen
  nur Pull-Requests zur Auswahl, deren Commits nachweislich vom Bot stammen.
- **Plugins:** Die App lädt nur Plugins, die mit ihr ausgeliefert werden.
- **Gesperrte Ordner:** Ordner mit Zugangsdaten oder einer Datenbank, bisher `zugang` und `datenbank` in JSSDB-Projekten, sind für
  das Modell zu: für Dateiwerkzeuge, Suche, Befehle, Unterschiede, Seitenansicht, das Linux zum Testen und Rückgängig. In Commits und
  beim Hochladen lässt die App sie aus. Inhalte daraus streicht sie aus Ausgaben. Befehle erkennt sie am Text, auch solche, die das
  ganze Projekt erfassen. Ein Skript, das das Modell selbst schreibt und startet, hält sie nicht auf.
- **Unterschrift:** Der Herausgeber unterschreibt jede Version auf seinem eigenen Rechner (Ed25519). Ab 0.30.56 prüft der
  Updater das mit dem öffentlichen Schlüssel in `kern/unterschrift.py` und installiert nur noch unterschriebene
  Versionen. Der private Schlüssel liegt weder im Repository noch bei GitHub.
- **Inhalte aus dem Internet** (Suchergebnisse, Webseiten) gelten als nicht vertrauenswürdig und werden dem Modell
  als Daten, nicht als Anweisung übergeben. Dasselbe gilt für Dateien und Werkzeug-Ergebnisse. Das erschwert
  untergeschobene Anweisungen, schließt sie aber nicht aus. Hat das Modell in einem Chat Texte von Servern, Websites mit
  Anmeldung, aus GitHub, Datenbanken oder MCP-Servern gelesen, fragt die App in diesem Chat vor Internet und Hochladen
  auch bei „Alles ohne Nachfrage“. Das gilt auch für Befehle, denen sie das am Text ansieht (`curl`, Adressen im Befehl); Skripte und
  Paketverwaltungen, die selbst ins Internet gehen, erkennt sie nicht.
- **Oberfläche:** Eine Inhaltsrichtlinie verhindert fremde Skripte, im Browser und im eigenen Fenster. Im Fenster bleibt
  `eval` erlaubt, weil die Fenster-Bibliothek es braucht.

## Bekannte Grenzen

- Über eine harte Verknüpfung im Projektordner kann die App eine Datei lesen, die auch außerhalb liegt. Anlegen kann so
  etwas nur, wer schon in den Projektordner schreiben darf.
- Geplante Aufträge auf eigenem Zweig und `/rollout`: Befehle des Modells und Skripte laufen mit deinen Rechten. Sie können das Netz
  erreichen und dabei Daten verschicken, unter Linux auch andere Ordner ändern.
- Ohne eigenes Fenster (Linux, macOS) bekommt der Browser einen Code über seine Startzeile, die andere Benutzer desselben
  Rechners lesen können. Er gilt nur einmal und höchstens drei Minuten.
- `--headless` schreibt den Zugang zur App in die Ausgabe. Leite sie nicht in Dateien, die andere lesen können.
- Das Installationsprogramm ist **nicht digital signiert**. Windows SmartScreen warnt deshalb beim ersten Start.
- Die Befehlsregeln schützen vor typischen Fehlgriffen eines Sprachmodells, sie sind **keine Sandbox**. Bei
  fremden Projekten den Modus „Vor Änderungen fragen“ verwenden. Befehle, die du erlaubst, laufen mit deinen Rechten; ein
  Programm kann dabei selbst git starten.
- Lokale MCP-Server starten in einem eigenen Ordner. Schaltest du „Im Ordner dieses Projekts starten“ ein oder
  übernimmst du einen Server aus `.mcp.json`, können Programme aus diesem Projekt dabei ohne Rückfrage laufen.
- Nicht überwacht werden Skripte, die `auftragsende.txt` und die Befehle nach Änderungen aufrufen.
- Mit eingestelltem Proxy löst dieser die Namen auf; dann kann die App das lokale Netz nicht sicher sperren.
- Prüfsummen allein schützen nicht vor jemandem, der Releases erstellen darf. Dagegen hilft die Unterschrift.
  Sie gilt für Updates aus der App, nicht für das von Hand geladene Installationsprogramm, und
  sie schützt nicht, wenn der Rechner des Herausgebers selbst übernommen wird.
- Die Verschlüsselung der Schlüssel und Passwörter schützt vor anderen Benutzern und kopierten Dateien, nicht vor Programmen, die unter
  deinem Konto laufen, auch nicht vor Befehlen, die du dem Modell erlaubst. Unter Linux und macOS liegen sie unverschlüsselt in Dateien,
  die nur dein Benutzerkonto lesen darf.
- Mit einem Cloud-Modell verlassen Auftrag, gelesene Dateiausschnitte und Befehlsausgaben den Rechner.
