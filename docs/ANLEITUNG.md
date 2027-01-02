# Anleitung

[← Zur Startseite](../README.de.md) · **Deutsch** · [English](MANUAL.md)

Stand: Version 0.60.14 (Januar 2027). Was sich geändert hat: [CHANGELOG.md](../CHANGELOG.md) · Was geplant ist: [ROADMAP.md](../ROADMAP.md)

**Inhalt:** [Voraussetzungen](#systemvoraussetzungen) · [Installation](#installation-windows-1011) · [Linux](#installation-unter-linux-beta) · [Bedienung](#bedienung) · [Updates](#updates) · [GitHub](#github) · [Einstellungen](#einstellungen-) · [Internet](#internet-recherche) · [Datenschutz](#datenschutz-und-sicherheit) · [Fehlerbehebung](#fehlerbehebung) · [Grenzen](#grenzen-ehrlich) · [Für Entwickler](#für-entwickler) · [Lizenz](#lizenz)

AI Code Assistant ist ein Chat-Assistent für deine Software-Projekte. Mit einem lokalen Modell läuft er **komplett auf deinem Rechner**. Du schreibst, was du willst. AI Code Assistant sucht im Projekt, liest den Code, ändert Dateien, führt Tests aus und zeigt dir am Ende, was geändert wurde. Jede Änderung kannst du mit einem Klick rückgängig machen.

## Systemvoraussetzungen

| | Mindestens | Empfohlen |
|---|---|---|
| Betriebssystem | Windows 10 (64 Bit) oder Linux (Beta) | Windows 11 |
| Arbeitsspeicher | 16 GB | 32 GB |
| Grafikkarte (lokale Modelle) | 8 GB Grafikspeicher, NVIDIA, AMD oder Intel | 16–24 GB |
| Festplatte | 2 GB für die App + 5–20 GB je Modell | SSD |
| Modell-Server | [Ollama](https://ollama.com/download) (oder ein OpenAI-kompatibler Server) | |

Ohne passende Grafikkarte geht es auch mit einem Cloud-Modell von Ollama (Name endet auf `-cloud`) –
dann verlässt dein Code allerdings den Rechner (siehe „Datenschutz“).
Optional, nur für die jeweilige Sprache: Git, Node.js, Bun, .NET SDK, PHP. Was fehlt, zeigt
**Einstellungen → Programmiersprachen**. Unter „Werkzeuge einrichten“ lädt die App es dort nach deiner Zustimmung selbst,
ohne Administratorrechte. Den Befehl zum selbst Installieren zeigt sie auch. Gibt es zu einem so geladenen Werkzeug eine neuere
Fassung, steht sie dort unter „Neuere Fassungen“ und lässt sich mit einem Klick erneuern. Läuft gerade noch ein Programm aus der alten Fassung, löscht AICA sie erst bei einem späteren Start.

## Installation (Windows 10/11)

1. **Installationsprogramm herunterladen:** Auf GitHub rechts unter **Releases** die neueste Version öffnen und
   `AI-Code-Assistant-Setup-….exe` herunterladen.
2. **Doppelklicken und installieren.** Administratorrechte sind nicht nötig. Python ist eingebaut.
   Meldet Windows „Der Computer wurde durch Windows geschützt“: **Weitere Informationen → Trotzdem ausführen**.
   (Das Programm ist nicht digital signiert.)
3. **Starten** über das Startmenü oder das Desktop-Symbol.

Beim ersten Start führt dich der Assistent durch drei Schritte:

1. Er prüft, ob **Ollama** läuft, und zeigt sonst den Download-Link (https://ollama.com/download).
   Ollama führt das Sprachmodell auf deiner Grafikkarte aus und läuft danach unauffällig im Hintergrund.
2. Du wählst ein Modell. Für eine Grafikkarte mit 8 GB ist **`qwen3.5:9b`** (6,6 GB) empfohlen, für 16 GB `gemma4:26b-a4b` (18 GB, noch nicht gemessen), für 24 GB **`muse-glimmer-1.5`** (19 GB) und für 4 bis 6 GB `qwen2.5-coder:3b` (1,9 GB, auf solchen Karten noch nicht gemessen). Ohne Grafikkarte empfiehlt die App ab etwa 11 GB Arbeitsspeicher `qwen3.5:4b` (3,3 GB), einfache Aufgaben dauern damit viele Minuten. Der Download startet per Klick.
3. Du wählst deinen Projektordner (oder ein Repository von GitHub).

Danach arbeitest du nur noch im Chat. Neue Versionen installiert das Programm selbst (siehe „Updates“).

**Deinstallieren:** Windows-Einstellungen → Apps → „AI Code Assistant“. Deine Einstellungen bleiben in
`%LOCALAPPDATA%\AI Code Assistant` liegen und können von Hand gelöscht werden.

**Ohne Installationsprogramm** (z. B. für Entwickler): Python 3.10+ installieren, diesen Ordner ablegen und
„AI Code Assistant starten.bat“ doppelklicken.

## Installation unter Linux (Beta)

Unter Linux startest du die App aus dem Quellcode. Du brauchst Python 3.10 oder neuer und [Ollama](https://ollama.com/download).

```bash
sudo apt install git python3-venv unixodbc    # Debian/Ubuntu; unixodbc nur für die Datenbankanbindung
git clone https://github.com/Exc3pt10n/ai-code-assistant.git
cd ai-code-assistant
./start.sh
```

Der erste Start richtet alles ein. Die App öffnet sich als eigenes Fenster von Chrome, Chromium oder Edge, sonst im
Standardbrowser. Updates kommen über `git pull`, auch aus der App heraus. Einstellungen liegen in `~/.kern`.

Nur unter Windows gibt es bisher: Texterkennung in Bildern, Meldung bei fertigem Auftrag, „Schutz vor Versehen“, den Vergleich
alt gegen neu nach einem Umbau, eingebaute Fehler bei „Aussagekraft der Tests“, Makros und Add-ins in echtem Office,
Speichersparmodus per Klick und verschlüsselte Zugangsdaten. Unter Linux liegen die Zugangsdaten unverschlüsselt in
`~/.kern`; den Ordner kann nur dein Benutzerkonto öffnen. macOS ist noch nicht getestet.

**Sprache:** Auf einem deutschen Windows ist die App deutsch, sonst englisch. Umstellen: ⚙ → Allgemein → Sprache.

## Bedienung

### Chat und Aufträge

- **Chat:** einfach die Aufgabe beschreiben, z. B. „Der Login schlägt bei E-Mails mit Großbuchstaben fehl. Repariere das und schreib einen Test.“
- **Plan zuerst:** Bei größeren Aufträgen schlägt das Modell vor der Arbeit einen nummerierten Plan vor. Du sagst „Los“, änderst ihn oder machst ohne Plan weiter. Unter Einstellungen → Arbeitsweise stellst du ein, ob das bei jedem Änderungsauftrag oder nie geschieht.
- **Was darf die App?** Das wählst du direkt am Eingabefeld, auch mitten in einer Unterhaltung:
  - *Nur lesen*: beantwortet Fragen zum Projekt und ändert nichts (Strg+Umschalt+M schaltet um)
  - *Vor Änderungen fragen*: zeigt jede Änderung und jeden Befehl und wartet auf dein OK
  - *Dateien ändern*: ändert Dateien direkt und fragt vor Befehlen
  - *Alles ohne Nachfrage*: auch Befehle, Internet-Recherche und Hochladen, das du verlangt hast, laufen sofort. Vor riskanten Schritten fragt die App weiter
- **Projekt wählen:** Oben links. Das Menü zeigt deine letzten Projekte, „Ohne Projekt“ (einfach chatten, die App sieht keine Dateien), „Ordner öffnen“, „Von GitHub holen“ und „Neues leeres Projekt“.
- **Unterhaltungen (links):** Jeder Chat wird automatisch gespeichert und erscheint in der Seitenleiste unter seinem Projekt (oder unter „Ohne Projekt“), das zuletzt benutzte Projekt oben. Mit „+“ am Projekt beginnst du dort einen neuen Chat. Ein Klick öffnet ihn wieder, samt Projekt und Verlauf, und du kannst einfach weiterschreiben. Über „⋯“ lässt sich ein Chat umbenennen oder löschen (deine Projektdateien bleiben dabei unverändert). „＋ Neuer Chat“ (Strg+N) beginnt eine neue Unterhaltung dort, wo du gerade bist. Auch „Rückgängig“ funktioniert nach einem Neustart noch.
- **Dateien nennen:** Tippe `@` und wähle eine Datei. Ihr Inhalt geht dann gezielt mit dem Auftrag mit.
- **Screenshots und Dateien anhängen:** Büroklammer neben dem Eingabefeld, **Strg+V** (z. B. ein Screenshot aus der Zwischenablage) oder Datei ins Fenster ziehen. Ein Klick auf ein Bild zeigt es groß. Bei mehreren Bildern blätterst du mit den Pfeiltasten. Textdateien wie Logs, Code oder CSV liest das Modell direkt mit. Bilder sieht nur ein Modell mit dem Merkmal **„sieht Bilder“** (🧠 Modelle). Kann dein Modell das nicht, **liest AI Code Assistant den Text aus dem Bild** (Texterkennung von Windows, dieselbe wie im Snipping Tool; ohne Zusatzinstallation, alles bleibt auf deinem Rechner) und gibt ihn dem Modell. Das reicht für Fehlermeldungen, Logs und Code auf Screenshots; Aufbau, Farben und Grafiken gehen dabei verloren. Der erkannte Text ist im Chat aufklappbar. Abschalten: ⚙ → Arbeitsweise → „Text in Bildern erkennen“. Anhänge bleiben auf deinem Rechner (Datenordner `anhaenge/`, nach 60 Tagen gelöscht) und landen nicht im Projekt.
- **Dateien aus dem Projekt speichern:** „Gib mir die Datei“ oder „Biete mir das Paket hier an“ legt die Datei als Karte in den Chat. **Speichern unter …** kopiert sie an einen Ort deiner Wahl, **Im Ordner zeigen** öffnet ihren Ordner. Das geht mit Dateien aus dem Projektordner, einen ganzen Ordner packt das Modell vorher als ZIP. Gespeichert wird der Stand beim Klick. Baut AICA mit einem Befehl selbst ein Paket (z. B. mit `npm pack`), kommt die Karte von allein. Das Paket liegt dann im Datenordner unter `pakete/` statt im Projekt und zählt nicht als offene Änderung. Alte Pakete dort löschst du selbst.
- **Während der Arbeit eingreifen:** Schreib einfach weiter. **Enter** („Jetzt mitgeben“) gibt dem Modell den Hinweis vor seinem nächsten Schritt, **„Danach“** macht daraus einen eigenen Auftrag im Anschluss.
- **Mehrere Aufträge:** Weitere Aufträge kommen in die Warteschlange und laufen nacheinander. Während ein Auftrag läuft, kannst du andere Unterhaltungen lesen und dort schon den nächsten Auftrag geben.
- **Nachrichten zwischen Unterhaltungen:** Auf deine Bitte gibt das Modell ein Ergebnis an eine andere Unterhaltung weiter. Die Nachricht wartet dort, bis du sie bearbeiten lässt; von allein startet nichts, und sie ersetzt keine Freigabe. Nenne das Ziel beim Namen oder wähle mit `@` ein Projekt oder eine Unterhaltung aus. In ein anderes Projekt geht sie nur nach einer Rückfrage. Gibst du den Wortlaut vor („Schick der Unterhaltung Login diese Nachricht: …“), verschickt die App ihn sofort und ohne Modell.
- **Notizen zum Projekt:** Das Modell merkt sich kurze Erkenntnisse, zum Beispiel welcher Testbefehl funktioniert, und kennt sie im nächsten Chat. Du siehst jede neue Notiz und kannst sie ändern, löschen oder die Funktion abschalten. In geplante Läufe gehen nur Notizen, die du geschrieben oder übernommen hast. Notizen liegen auf deinem Rechner, nicht im Projekt; was nach Zugangsdaten aussieht, wird nicht gespeichert.
- **Meldung, wenn fertig:** Windows meldet sich, wenn ein Auftrag fertig ist oder eine Rückfrage wartet. Nur, wenn das Fenster im Hintergrund ist, und abschaltbar.

### Oberfläche und Modelle

- **Umgebung (rechts, Knopf ◫ oben):** Bereiche zum Auf- und Zuklappen, über das Zahnrad frei anordbar, zweite Spalte über „Erweitert“. Zeigt den Plan des Modells, Hintergrundaufgaben, das Projekt mit Git-Zweig und offenen Änderungen, das aktive Modell, was der laufende oder letzte Auftrag geändert und getestet hat (Klick auf eine Datei zeigt den Unterschied, frühere Aufträge sind eingeklappt), und wie voll der Kontext ist. Optional zeigt der Bereich „System“ alle 2,5 Sekunden Auslastung und Takt des Prozessors, Arbeitsspeicher (auch den Anteil von Ollama), Grafikkarte, Grafikspeicher und freien Festplattenplatz. Temperatur, Leistung und Lüfter der Grafikkarte kommen vom NVIDIA- oder AMD-Treiber. Den Git-Zweig wechselst du dort mit einem Klick.
- **Programme laufen weiter:** Startet das Modell eine Anwendung oder einen Webserver, läuft sie nach dem Auftrag weiter. Rechts unter „Umgebung“ siehst du sie, auch aus anderen Unterhaltungen, und beendest sie mit einem Klick. Nennt ein Programm eine Adresse auf deinem PC, öffnet „Öffnen“ sie im Browser. Es endet spätestens mit der App, mit „Stopp“ oder einem Fehler im selben Auftrag, und mit eingeschaltetem Schreibschutz am Ende des Auftrags.
- **Breite der Leisten:** Am Rand der Leiste links oder der Umgebung rechts ziehen. Die Breite bleibt gemerkt, ein Doppelklick auf den Rand stellt den Standard wieder her. Mit der Tastatur: Rand mit Tab ansteuern, dann Pfeiltasten (mit Umschalt größere Schritte), Enter für den Standard. Der Chat behält immer genug Platz.
- **Modell wechseln:** oben rechts auf den Modellnamen klicken.
- **🧠 Modelle (links unten):** zeigt alle installierten Modelle mit Größe, Fähigkeiten (z. B. „denkt nach“) und ob sie gerade im Grafikspeicher liegen. Dort kannst du Modelle verwenden, aus dem Speicher nehmen, löschen und neue herunterladen (mit Fortschritt und „Abbrechen“). Eine Liste empfohlener Modelle zeigt, ob sie in deine Grafikkarte passen. Für das aktive Modell stellst du Kontextgröße und Nachdenken ein.
- **Kontextanzeige:** Unter dem Eingabefeld steht, wie viel vom Kontext belegt ist (z. B. „Gedächtnis 34 %“).
- **Kontext passend zum Grafikspeicher:** Passt ein Modell mit der eingestellten Kontextgröße nicht ganz in den Grafikspeicher, verkleinert AI Code Assistant den Kontext automatisch (bis minimal 8.192 Token) und sagt das an. Teilweise auf dem Prozessor schreibt ein Modell mehrfach langsamer.
- **Gestoppt oder Fehler?** Unter dem Auftrag erscheint „↻ Fortsetzen“ bzw. „↻ Erneut senden“. Enter stoppt nie einen laufenden Auftrag, nur der ■-Knopf.

### Änderungen ansehen und zurücknehmen

- **Schritte:** Unter jeder Antwort siehst du, was AI Code Assistant getan hat (gesucht, gelesen, geändert, ausgeführt). Ein Klick auf einen Schritt zeigt Details.
- **Änderungen:** Am Ende steht ein Kasten mit einer Zeile je Punkt: Ergebnis, geänderte Dateien, Aussagekraft der Tests. Ein Klick auf die Zeile zeigt die Einzelheiten. Dort kannst du die Änderungen **ansehen** oder **rückgängig machen**. Gibt es zum Zweig einen offenen Pull-Request, dem die Änderungen noch fehlen, steht das in der letzten Zeile, mit **Hochladen …**. Ist ein Pull-Request zusammengeführt und der Chat schon lang, steht dort auch **„Neuer Chat mit Kurzfassung“**: Das Modell nimmt das Wichtigste in einen neuen Chat mit, der alte bleibt erhalten.
- **Zeilen kommentieren:** In der Änderungsansicht eine Zeile anklicken, Kommentar schreiben, mehrere sammeln und zusammen als einen Auftrag abschicken.
- **Ab hier neu:** An jeder eigenen Nachricht kannst du die Unterhaltung, den Code oder beides auf den Stand davor zurücksetzen oder dort einen neuen Chat abzweigen. Was du selbst geändert hast, zeigt die App vorher.

### Ergebnis prüfen

- **Selbstprüfung:** Hat AI Code Assistant etwas geändert und gibt es Tests, führt AI Code Assistant sie **selbst** aus, bevor er „fertig“ meldet. Schlagen sie fehl, bekommt das Modell das echte Ergebnis und bessert nach. Bei „Repariere den Fehler“ startet die App die Tests schon vorher und gibt dem Modell die Fehlermeldung mit. Gibt es keine Tests, prüft er, ob sich das Projekt übersetzen lässt – bei Python zusätzlich, ob alle benutzten Namen definiert oder importiert sind (fängt den häufigen „Import vergessen“-Fehler ab, bevor er beim Ausführen auffällt). Außerdem bittet er das Modell, seine Änderung mit einem kurzen **Selbsttest-Skript** (`_selbsttest…`) auszuprobieren; das Skript wird danach automatisch gelöscht. Dafür zerlegt die App den Auftrag selbst (ohne Modell) in nummerierte Regeln; das Prüfskript muss jede Regel mit einem Kommentar wie `# R3` abdecken, sonst fordert die App die fehlenden Regeln gezielt nach. Abschaltbar unter Einstellungen → Arbeitsweise → Ergebnis prüfen.
- **Zweiter Blick:** Nach einem bestandenen Selbsttest liest das Modell den fertigen Code noch einmal und prüft ihn Regel für Regel gegen deinen Auftrag. Findet es eine Lücke, bessert es nach. Das kostet einen zusätzlichen Modellaufruf und lässt sich an derselben Stelle abschalten.
- **Linter und Typprüfer:** Nach jeder Änderung laufen die Prüfprogramme mit, die im Projekt oder auf deinem PC vorhanden sind, zum Beispiel ruff, mypy, tsc, eslint, go vet, shellcheck, actionlint und Sprachserver. Nur neue Fehler gehen ans Modell zurück. Programme aus dem Projektordner laufen nur mit „Alles ohne Nachfrage“ oder nach deiner Freigabe.
- **Aussagekraft der Tests:** Nach bestandenen Tests prüft die App im Hintergrund und ohne Modell, wie viel diese Tests aussagen. In einer Kopie des Projekts sollen sie mit dem alten Code scheitern und absichtlich eingebaute Fehler bemerken. Der Befund („hoch“, „mittel“, „gering“) steht unter der Ergebniskarte und in neuen Pull-Requests. Er bewertet nur die Tests. Ob das Modell den Auftrag richtig verstanden hat, zeigt er nicht, denn meist hat es die Tests selbst geschrieben: In einer Messung mit schweren Aufgaben war trotz des besten Befunds nur etwa die Hälfte der Lösungen richtig (18 von 35). Eingebaute Fehler gibt es bisher nur für Python unter Windows, weil sie einen Schreibschutz brauchen. Überall sonst endet der Befund höchstens bei „mittel“.

  | Sprache | Tests | Ohne Tests: Übersetzen |
  |---|---|---|
  | Python | `python -m pytest` / `python -m unittest` | `python -m compileall` |
  | JavaScript / TypeScript | `npm test`, sonst `node --test` | `tsc --noEmit` (bei `tsconfig.json`) |
  | Go | `go test ./...` | `go vet ./...` |
  | Rust | `cargo test` | `cargo check` |
  | C / C++ mit CMake | `cmake --build`, dann `ctest` | `cmake --build` |
  | Java | `mvn test` / `gradle test` (auch mit Wrapper) | `mvn compile` / `gradle classes` |
  | C# | `dotnet test` | `dotnet build` |
  | C#, Office-Add-in (VSTO) | – | MSBuild aus Visual Studio |
  | PHP | `composer test` / `phpunit` | – |

  Die Werkzeuge der jeweiligen Sprache müssen auf deinem Rechner installiert sein. Liefen die Tests nicht, weil eines fehlt, nennt es der Kasten
  am Auftragsende. Bun, Node.js, Python, PHP, Git und .NET richtet die App dort auf Klick ein und startet danach die Tests.

- **Nachschlagen statt erfinden:** Das Modell sieht nach, ob es eine Funktion, einen Hook oder eine Eigenschaft wirklich gibt. Dafür liest es ohne Internet die Pakete, die für dein Projekt installiert sind. Für WordPress und verbreitete WordPress-Plugins, schema.org, OpenUI5 und SAP-Standardklassen lädt die App die Namen auf Wunsch einmal herunter („Werkzeuge einrichten“).
- **Kleine Fehler ohne Modell:** Fehlt nach einer Änderung in Python oder TypeScript ein Import und gibt es genau eine Quelle dafür, trägt die App ihn selbst ein. In Python entfernt sie am Ende auch Importe, die erst die Änderung überflüssig gemacht hat. Dateien, die vorher nach den Regeln des Projekts formatiert waren (ruff, black, prettier, ESLint), formatiert sie wieder so. Danach prüft sie noch einmal und nimmt die Korrektur zurück, wenn etwas Neues rot wird.
- **Alt gegen neu nach einem Umbau (Python, Windows):** Die App ruft die alte und die neue Fassung geänderter Funktionen mit denselben Eingaben auf und meldet Unterschiede mit einem Beispiel. `/snapshot preis` hält das heutige Verhalten einer Funktion als Test fest. Beides gilt nur für Funktionen, die rechnen und nichts lesen, speichern oder senden, und läuft mit Schreibschutz. Ob das alte Verhalten richtig war, zeigt es nicht.
- **Anhalten statt im Kreis drehen:** Bleiben die Tests trotz mehrerer Änderungen gleich rot, soll das Modell einen anderen Weg suchen. Hilft das nicht, hält die App an und das Modell fasst zusammen, was noch offen ist.
- **Gründliche Prüfung:** `/review` prüft offene Änderungen, Dateien oder einen Zweig, `/security` sucht nach Sicherheitslücken. Jeder Fund hat Schwere, Datei und Zeile und wird am Code nachgeprüft. Beide ändern nichts. Nennen die Regeln deines Projekts eine solche Prüfung vor dem Pull-Request, startet das Modell sie selbst.
- **Große Sicherheitsprüfung vor einem Release:** `/audit v1.2.3` liest das ganze Projekt an einem festen Commit und schreibt den Bericht nach `security/audits/v1.2.3.md`. Vorher siehst du, wie viele Anfragen das mindestens braucht. Nach einem Abbruch macht dieselbe Prüfung dort weiter. Das Ergebnis bleibt auf „offen“, bis du es selbst auf „bestanden“ setzt. Der Bericht beschreibt ungelöste Lücken: Ist das Repository öffentlich, warnt AICA davor, ihn hochzuladen.
- **Webseite ansehen und bedienen:** Das Modell öffnet lokale Seiten deines Projekts in einem unsichtbaren Browser und sieht Bildschirmfoto, Konsolenfehler und fehlgeschlagene Anfragen. Braucht Edge, Chrome, Chromium oder Brave; Internet-Adressen sind dabei gesperrt. Auf Wunsch klickt es, füllt Felder aus und drückt Tasten; das bestätigst du vorher, außer bei „Alles ohne Nachfrage“. Bei „Nur lesen“ ist es gesperrt.

### Umbauen ohne Modell

- **Umbenennen ohne Modell:** „Benenne `getUser` in `fetchUser` um“ (oder „Rename getUser to fetchUser“) erledigt ein festes Werkzeug in Sekunden statt Minuten: im ganzen Projekt, in allen gängigen Sprachen, ohne Texte in Anführungszeichen, Kommentare oder längere Namen (`user` in `username`) anzufassen. Danach laufen die Tests, und wie immer gibt es „Rückgängig“. Geändert wird nur, was gemeint ist: Gibt es den Namen mehrfach, fragt die App, welcher es sein soll, und unklare Stellen nennt sie, statt sie zu ändern. Am genauesten ist das bei Python und JavaScript/TypeScript mit Sprachserver („Werkzeuge einrichten“). Gibt es den neuen Namen schon, wird nichts geändert und das Modell fragt nach. Bei anderen Aufträgen kann das Modell das Werkzeug ebenfalls benutzen.
- **Verschieben ohne Modell:** „Verschiebe `app/util.py` nach `lib/helpers.py`“ (oder „Move src/a.js to src/lib/“) verschiebt die Datei und passt alle Importe an – in Python (absolute und relative Importe, `import paket.modul`, `from paket import modul`) und JavaScript/TypeScript (relative `import`/`require`/`import()`). Die Importe der verschobenen Datei selbst werden mitgerechnet, ein fehlendes `__init__.py` im Zielordner wird angelegt. Danach laufen die Tests, „Rückgängig“ stellt alles wieder her. Verweise in anderen Sprachen und in Texten (README) werden nicht angepasst.
- **Funktionen verschieben und auslagern ohne Modell:** „Verschiebe die Funktion `preis` aus `a.py` nach `b.py`“ passt alle Importe an, „Lagere die Zeilen 10-20 in `a.py` in die Funktion `rabatt` aus“ macht daraus eine eigene Funktion. Beides geht in Python und mit Sprachserver in TypeScript. Könnte sich das Verhalten ändern, bleibt alles, wie es ist, und die App nennt den Grund. Tests, die etwas über den alten Ort ersetzen, nennt sie zum Nachsehen.
- **Parameter umbenennen ohne Modell (Python):** „Benenne den Parameter `satz` der Funktion `brutto` in `steuersatz` um“ ändert den Parameter im Funktionskopf, im Rumpf und überall dort, wo er als Schlüsselwort übergeben wird (`brutto(100, satz=0.07)`). Texte, Kommentare, `self.satz` und gleichnamige Schlüsselwörter anderer Aufrufe bleiben unberührt. Gibt es mehrere Funktionen dieses Namens, wird die genommen, die den Parameter hat.
- **Was hängt daran? (`/impact`)** `/impact getUser` zeigt ohne Modell, welche Dateien eine Änderung direkt und über andere Funktionen trifft und welche Tests sie erreichen. `/impact` allein nennt Importe im Kreis und wahrscheinlich unbenutzten Code, gelöscht wird nichts. Ausgewertet werden Python, JavaScript/TypeScript, PHP, C#, Java/Kotlin, Go, SQL und ABAP. Aufrufe über Objekte (`kunde.speichern()`) und durch ein Rahmenwerk sieht die Auswertung nicht.

### Pull-Requests

- **Pull-Request im Blick:** Rote Prüfungen und neue Kommentare zum geöffneten Zweig erscheinen in der App. „Beheben“ macht daraus einen Auftrag im Chat; hochgeladen wird nur, wenn du es bestätigst.
- **Pull-Requests als Link:** Nennt eine Antwort einen Pull-Request („PR 12“, „#13“, `besitzer/name#7`), öffnet ein Klick ihn auf GitHub. Gemeint ist das Repository des Projekts oder das aus dem Auftrag. Kommen mehrere in Frage, etwa bei einem Fork, bleibt die Nummer normaler Text. Ob es den Pull-Request gibt, prüft die App dabei nicht.
- **Pull-Requests beobachten:** `/watch 12` oder `/watch` mit der Adresse, auch für fremde Repositorys. Eine Kachel in der Unterhaltung zeigt immer den aktuellen Stand, neue Kommentare kommen als eigene Karte. Sind die Prüfungen grün, steht dort „Mergen“: AICA zeigt, was gemergt wird, und tut es erst nach deiner Bestätigung. Rote Prüfungen an eigenen Pull-Requests in eigenen Repositorys behebt sie von selbst (abschaltbar), fragt dabei vor jedem Befehl und lädt nichts hoch. Kommentare lösen nie etwas aus.
- **Pull-Request prüfen:** `/review 674` oder „Prüfe PR 674“ prüft genau diesen Pull-Request, auch einen fremden, ohne den Zweig zu wechseln. `/security 674` sucht darin nach Sicherheitslücken. Der Bericht nennt auch rote Prüfungen und Konflikte. „Poste die Funde auf GitHub“ veröffentlicht die bestätigten Funde als Kommentare an den Zeilen. Vorher siehst du den ganzen Text und bestätigst ihn, auch bei „Alles ohne Nachfrage“. Zugestimmt oder abgelehnt wird der Pull-Request dabei nie.
- **Updates von Dependabot und Renovate:** `/updates` listet die offenen Pull-Requests der beiden Bots mit Prüfungen und Größe des Sprungs. Danach kreuzt du an, welche AICA mergen soll. Zur Auswahl stehen nur solche mit grünen Prüfungen, ohne Konflikte und mit Commits, die nachweislich alle vom Bot stammen. Bei einem selbst betriebenen Renovate ohne unterschriebene Commits steht deshalb keiner zur Auswahl. Kam seit der Anzeige etwas dazu, wird nicht gemergt.
- **Pakete nachschlagen:** Vor einer neuen oder geänderten Abhängigkeit sieht das Modell in einem Schritt nach: installierte Fassung, wer sie verlangt, bekannte Lücken, kleinste Fassung ohne Lücken und Lizenz. Name und Version gehen dafür an das Paketverzeichnis und an osv.dev. Die Einordnung der Lizenz ist eine Hilfe und keine Rechtsberatung.
- **Migrationen:** Dateien wie `migrations/0012_name.sql`, die schon im Hauptzweig stehen, ändert das Modell nicht nebenbei. AICA hält es einmal auf und verweist auf eine neue Migration. Willst du ausdrücklich die alte ändern, geht das.

### Unbeaufsichtigt arbeiten

- **Eine Änderung in mehrere Projekte:** `/rollout` nimmt deine offenen Änderungen, den Zweig oder den letzten Commit und fragt, welche Projekte sie bekommen. Projekte, die dieses hier in ihren Regeln oder Workflows nennen, stehen oben. Danach arbeitet das Modell ein Projekt nach dem anderen ab, jedes in einer getrennten Kopie auf eigenem Zweig. Befehle laufen dabei ohne Rückfrage, die Frage davor nennt auch, wer die Änderung geschrieben hat. Die Ergebnisse übernimmst oder verwirfst du einzeln unter „Geplante Aufträge“. Hochgeladen wird nichts.
- **Geplante Aufträge:** täglich, an Wochentagen oder alle paar Stunden, solange die App läuft. Nur lesend oder in einer getrennten Kopie auf eigenem Zweig; die Änderungen landen auf einem eigenen Zweig, die App lädt nichts hoch. Befehle des Modells und Skripte des Projekts können trotzdem auf das Netz und, außer unter Windows, auf andere Ordner zugreifen. Skills aus dem Projekt laufen dabei nur, wenn du sie vorher freigegeben hast.
- **Nachtschicht:** Ein geplanter Auftrag auf eigenem Zweig läuft regelmäßig oder einmalig in der nächsten Nacht mit festem Ende. Auf Wunsch beginnt er bis zu dreimal frisch, wenn ein Versuch abbricht, seine Tests scheitern, er nichts ändert oder seine Tests auch ohne die Änderung bestehen. Übernehmen oder verwerfen kannst du das Ergebnis mit einem Klick. Ob eine fertige Lösung richtig ist, erkennt die App nicht, bitte sieh sie dir vorher an.
- **Ohne Oberfläche:** `aica.cmd -p "Auftrag" --project PFAD` für Skripte, Ergebnis als Text oder mit `--format json`. Standard ist nur lesen; `--write` erlaubt Änderungen, `--commands` Befehle. Dazu `--model`, `--timeout`, `--max-steps` und `--log-dir` für Messwerte und Verlauf. Unter Windows laufen Befehle mit Schreibschutz; `--no-protection` schaltet ihn ab. Rückgabewert 0 heißt fertig, alles andere ist in `--help` und im Ergebnis erklärt.

### Zusätzlicher Schutz

- **Schutz vor Versehen (Versuch, nur Windows, anfangs aus):** Befehle des Modells können außerhalb des Projektordners nichts ändern oder löschen. Lesen und Internet bleiben offen, es ist also kein Schutz gegen gezielte Angriffe. Grenzen und Messwerte: [docs/ABSCHOTTUNG.md](ABSCHOTTUNG.md).
- **Linux zum Testen (freiwillig):** Das Modell probiert Programme und Tests in einem abgeschotteten Linux aus statt direkt auf deinem PC. Es sieht dort nur eine Kopie des Projekts und kommt nur ins Internet, wenn du es jedes Mal erlaubst. Eine dort erzeugte Textdatei, etwa eine neue Lock-Datei, kommt nur ins Projekt, nachdem du die Änderung gesehen und bestätigt hast. Einrichten mit einem Klick in den Einstellungen; Windows braucht dafür WSL, vorhandenes Docker geht auch. Mit einem zweiten Klick kommen Test-Datenbanken (PostgreSQL mit Supabase, MariaDB) und PHP dazu. Grenzen: [docs/LINUX.md](LINUX.md).

### Fachgebiete (Plugins)

- **Plugins:** AICA bringt Fachgebiete mit, die nur in passenden Projekten mitarbeiten, bisher ioBroker-Adapter, SAP (ABAP, SQLScript und UI5), Office-Add-ins mit VSTO, WordPress, Webseiten mit HTML und CSS und Datenmodelle mit JSSDB. Unter Einstellungen › Plugins siehst du, was sie können, und schaltest sie ab. Wie du selbst eines schreibst, steht in [PLUGINS.md](PLUGINS.md).
- **Webseiten:** In Projekten mit eigenen HTML- oder CSS-Dateien meldet AICA nach jeder Änderung neue Fehler, die Browser stillschweigend übergehen, dazu tote Links, fehlende Bilder, CSS-Klassen ohne Regel und Mängel bei der Barrierefreiheit. Es kann eine Seite in einem Schritt in den Breiten von Handy, Tablet und PC ansehen und nennt das Element, wegen dem sie seitlich scrollt.
- **SAP:** ABAP wird nach jeder Änderung auf Syntaxfehler geprüft (braucht abaplint). ABAP-Unit-Tests laufen in einer Nachbildung ohne SAP-System. SQLScript prüft AICA auch in AMDP-Methoden. In UI5 erkennt es erfundene Controls, Eigenschaften und Ereignisse. Unbekannte SAP-Namen in ABAP nennt es nur „nicht nachprüfbar“, denn ohne SAP-System sind die freien Quellen unvollständig.
- **ioBroker-Adapter:** Liegt im Projekt eine `io-package.json`, trägt AICA eine neue Version samt Neuerungen in elf Sprachen und Changelog in einem Schritt ein („Erhöhe die Version auf Minor“), prüft die Adapter-Dateien nach jeder Änderung und startet auf Wunsch den ioBroker-Repository-Checker („Starte den Repository-Checker“), zum Beispiel vor einer Veröffentlichung. Der Checker prüft den Stand auf GitHub, wird bei jedem Lauf über `npx` in der neuesten Fassung geholt und braucht Node.js und Internet. Laufen auf GitHub noch Prüfungen, würde er bis zu zehn Minuten auf sie warten. AICA startet ihn dann nicht und sagt das sofort.
- **Adapter in ioBroker prüfen:** „Prüfe den Adapter in einer ioBroker-Instanz“ startet den aktuellen Stand im Linux zum Testen in einem echten ioBroker und zeigt Zustand, Protokoll, Datenpunkte und ein Bild der Einstellungsseite. Einzelheiten und Grenzen: [LINUX.md](LINUX.md).
- **Ins offizielle ioBroker-Repository:** `/precheck` sieht den Adapter nach der [offiziellen Prüfanleitung](https://github.com/iobroker-bot-orga/myClaude) durch, die bei jedem Lauf aktuell geladen wird. Der Bericht liegt im Datenordner unter `iobroker/`. `/precheck fast` prüft nur die früheren Funde, `/precheck export.json` zusätzlich einen Objekt-Export. Das kostet viele Modellaufrufe und braucht ein Modell, das Werkzeuge bedienen kann. `/submit` prüft npm, Wartezeit, Forum-Thread und den Repository-Checker und bereitet dann den Antrag für „latest“ oder „stable“ vor. Spricht etwas dagegen, stellt AICA ihn nur mit `/submit trotzdem`. Veröffentlicht wird immer erst nach deinem Ja, dafür entsteht eine Kopie (Fork) des Repositorys in deinem GitHub-Konto. Bei neuen Adaptern hängst du den Objekt-Export selbst im Browser an, das kann AICA nicht.
- **WordPress-Projekte:** Nach jeder Änderung meldet AICA ungeschützte Ausgaben und SQL-Abfragen, Formulare ohne Nonce, REST-Routen ohne Rechteprüfung und Angaben, die nicht zusammenpassen, etwa die Version in Plugin-Kopf und `readme.txt`. Gemeldet wird nur, was an der Stelle selbst zu sehen ist. Eine Zeile mit `phpcs:ignore` bleibt ohne Meldung.
- **In WordPress ausprobieren:** „Teste das Plugin in WordPress“ aktiviert den aktuellen Stand eines Plugins oder Themes im Linux zum Testen in einem echten WordPress, startet das offizielle Plugin Check, öffnet Seiten und zeigt PHP-Fehler und ein Bild. Einzelheiten und Grenzen: [LINUX.md](LINUX.md).
- **Office-Add-ins mit VSTO:** AICA übersetzt sie mit dem MSBuild aus Visual Studio, ohne sie in Office einzutragen. Dafür muss dort die Office-Entwicklung installiert sein. Es meldet neue Dateien, die in der Projektdatei fehlen, und Knöpfe im Menüband, deren Methode fehlt oder falsch gebaut ist. Eine neue Version trägt es an allen Stellen samt `CHANGELOG.md` in einem Schritt ein.
- **Add-in in Office laden:** Auf Wunsch baut AICA das Add-in vollständig, startet Excel oder Word unsichtbar und sieht nach, ob es geladen wird. Danach ist eine installierte Fassung wieder eingetragen. Ob Knöpfe und Fenster richtig arbeiten, zeigt das nicht. Auch hier fragt AICA jedes Mal. Outlook und PowerPoint gehen nicht.
- **Datenmodelle mit JSSDB:** In Projekten der Datenbank [JSSDB](https://github.com/Exc3pt10n/jssdb) prüft AICA nach jeder Änderung das ganze Modell und meldet neue Fehler mit Datei und Zeile, auch wenn sie in einer anderen Datei entstehen. Das Modell kann aus einer CSV-, Excel- oder Parquet-Datei ein Datenmodell vorschlagen, eine Vorschau zeigen, Daten laden und Berichte ansehen. Vor jedem Laden fragt AICA, auch bei „Alles ohne Nachfrage“, denn das lässt sich nicht rückgängig machen. Die Seite von JSSDB startet dort ohne Rückfrage, wenn du den Start selbst verlangst. Was bei „Alles ohne Nachfrage“ ohne Rückfrage läuft, stellst du unter Einstellungen › Plugins ein: nur ein verlangter Start, jeder Start, auch das Laden von Daten oder auch Testdaten und Server. Ebenso fragt es, bevor Testdaten von einem Server kommen oder Dateien dorthin gehen. Läuft das Modell in der Cloud, fragt es auch vor jedem Bericht. Einen Bericht zeigt es auf Wunsch für einen bestimmten Tag, und in Projekten mit Bereichen lädt es nur einen davon. `jssdb` muss im Suchpfad liegen. Liegen in einem Ordner nur Dateien mit Daten, soll das Modell dir ein neues JSSDB-Projekt anbieten, bevor es etwas anderes baut. Das Dashboard öffnest du rechts unter „Umgebung“ beim Projekt mit „Dashboard öffnen“. Läuft JSSDB noch nicht, startet AICA es dafür, und daneben beendest du es wieder. Solange es läuft, lädst du Daten auf seiner Seite und nicht über das Modell.
- **Gesperrte Ordner in JSSDB-Projekten:** Die Ordner `zugang` und `datenbank` bekommt das Modell nicht zu sehen. AICA lehnt Dateizugriffe und Befehle dorthin ab, streicht Inhalte daraus aus Ausgaben und lässt sie beim Rückgängigmachen unberührt. Das gilt auch, wenn das Plugin ausgeschaltet ist. Nutzer, Datenbankzugänge, Nachrichten und die Anmeldung mit dem Firmenkonto richtest du selbst im Terminal ein. Ein Skript, das das Modell schreibt und startet, läuft mit deinen Rechten und könnte die Ordner trotzdem lesen oder ändern.

### Excel, Datenbanken und Websites

- **Geschäftsregeln aus Excel:** `/excel preise.xlsx` erklärt Formeln und Makros einer Arbeitsmappe als Regeln mit ihrer Fundstelle, `/excel preise.xlsx als Python` schreibt sie als Code und vergleicht dessen Ergebnisse mit den Werten in der Datei. Liest .xlsx und .xlsm. Makros (VBA) werden nur gelesen, nie ausgeführt. Von sehr großen Blättern liest AICA den Anfang, nennt die Zeilenzahl der ganzen Datei und sieht andere Ausschnitte bei Bedarf nach.
- **Makros in echtem Excel testen (Windows):** Ist Excel installiert und liegt VBA im Projekt, kann das Modell Makros ausführen. Excel läuft dabei unsichtbar mit einer Kopie der Arbeitsmappe. Vorher lassen sich geänderte `.bas`-, `.cls`- und `.frm`-Dateien importieren, dafür muss in Excel „Zugriff auf das VBA-Projektobjektmodell vertrauen“ an sein. Meldungen liest AICA mit, reine Hinweise bestätigt es selbst. Masken und Dateiauswahl kann es nicht bedienen. Jeder Lauf braucht dein Ja, denn Makros laufen mit deinen Rechten und ohne Schreibschutz. Arbeitsmappen, die Windows als heruntergeladen kennzeichnet, führt AICA nicht aus, bis du sie im Explorer unter Eigenschaften zulässt.
- **Eigene Datenbank:** Unter Einstellungen → Datenbank verbindest du SQL Server, MySQL/MariaDB, PostgreSQL, SAP HANA oder andere Quellen über ODBC sowie SQLite-Dateien. Das Modell sieht Tabellen nach und führt nur lesende Abfragen aus. Vor jedem Zugriff fragt die App, auch bei „Alles ohne Nachfrage“. Gelesene Zeilen stehen danach in der Unterhaltung und gehen bei einem Cloud-Modell auch an den Anbieter.
- **Anmeldedaten für Websites:** Unter Einstellungen → Anmeldedaten trägst du Adresse, Benutzer und Passwort oder Schlüssel ein. Für WordPress führt „In WordPress anlegen“ zu der Seite, auf der du ein Anwendungspasswort erzeugst. Das Modell kann dann Beiträge, Seiten und andere Inhalte über die Schnittstelle der Website (REST-API) lesen und ändern. Es sieht Name und Adresse, nie das Passwort. Vor jeder Anfrage fragt die App, auch bei „Alles ohne Nachfrage“; nur das Abrufen lässt sich bis zum Neustart erlauben, bei WordPress für die Schnittstelle, sonst für die eine Seite. Dateien aus dem Projekt und Bilder, die du an den Chat gehängt hast, kann das Modell hochladen, zum Beispiel in die Mediathek. Die Rückfrage zeigt die Datei, Bilder als Vorschau, und warnt, wenn sie den Inhalt nicht zeigen kann. Höchstens 25 MB, Dateien mit Zugangsdaten nie. Anmeldefenster im Browser füllt die App nicht aus.
- **Website aktuell halten (`/website`):** Zu jedem Projekt lassen sich die WordPress-Seiten verknüpfen, die das Programm beschreiben, zum Beispiel Produktseite, Dokumentation und Download. Beim ersten `/website` sucht AICA sie und fragt, welche dazugehören. Hat das Programm danach eine neue Version, erscheint über dem Eingabefeld „Website anpassen“. AICA liest dann jede Seite, vergleicht sie mit dem Programm und den Änderungen seit dem letzten Abgleich und ersetzt nur, was nicht mehr stimmt. Vor jeder Änderung siehst du den Vergleich. Die Version kommt aus `package.json`, `pyproject.toml`, dem Kopf eines WordPress-Plugins und ähnlichen Dateien, sonst vom höchsten Git-Tag. Auf einem Arbeitszweig erscheint der Hinweis nicht. Verknüpfungen löst du unter Einstellungen → Anmeldedaten. Seiten aus Elementor kann AICA nur lesen, und neue Bildschirmfotos macht sie dafür nicht selbst.

### Eigene Server (SSH)

- **Einrichten:** Unter Einstellungen → Server (SSH) trägst du Name, Adresse und Benutzer ein. AICA erreicht nur Server aus dieser Liste. Angemeldet wird mit einem SSH-Schlüssel, nie mit einem Passwort. AICA kann einen eigenen anlegen und zeigt den Befehl, mit dem du ihn auf dem Server einträgst. Ein Schlüssel mit Passwort muss im Schlüsseldienst (ssh-agent) geladen sein. Deine Datei `~/.ssh/config` benutzt AICA nicht.
- **Fingerabdruck:** Beim ersten Verbinden vergleichst und bestätigst du ihn. Meldet sich später ein Rechner mit einem anderen, bricht AICA ab, bevor es etwas sendet.
- **Lesen ohne Rückfrage:** `systemctl status`, `journalctl`, `tail`, `df`, `docker ps` und ähnliche Befehle laufen sofort. Welche dazugehören, steht fest in AICA. Bei allem Unbekannten, bei `sudo` und bei Dateien, in denen üblicherweise Zugangsdaten stehen, fragt es.
- **Ändern und Kopieren:** AICA fragt jedes Mal, auch bei „Alles ohne Nachfrage“. In „Nur lesen“ geht beides nicht. Auf dem Server gibt es kein Rückgängig. Kopiert wird je eine Datei aus dem Projekt; die Rückfrage sagt, ob am Ziel schon eine liegt oder eine Verknüpfung.
- **Grenzen:** Ohne Rückfrage lesen geht nur auf Linux, macOS und BSD und nur mit einer üblichen Shell (sh, bash, zsh und ähnliche). Programme mit Eingaben laufen nicht.

### Anpassen und erweitern

- **Projektregeln:** In `.aica/regeln.md` stehen Regeln, die bei jedem Auftrag im Projekt gelten, zum Beispiel „Tests mit `pytest -q` ausführen“. Du bearbeitest sie in der App unter „Umgebung“. `AGENTS.md` und `CLAUDE.md` liest AICA auch. Sind sie zu lang für das Gedächtnis, bekommt das Modell den Anfang und einen Hinweis, wo der Rest steht.
- **Testbefehl:** AICA erkennt die Tests deines Projekts selbst, auch in Unterordnern. Passt das nicht, legst du unter „Umgebung“ › „Dateien, Tests, Regeln …“ einen eigenen Befehl fest, zum Beispiel `python tools/check_all.py`. Das hilft auch bei großen C++-Projekten, in denen nur schnelle Tests laufen sollen: `ctest --test-dir build -L schnell`.
- **Regeln je Unterordner:** `AGENTS.md` und `CLAUDE.md` gelten auch in Unterordnern, sobald dort gelesen oder geändert wird. Der tiefere Ordner gewinnt.
- **Eigene Befehle:** Eine Datei `.aica/befehle/changelog.md` wird zu `/changelog`. Sie enthält den Auftrag, `$ARGUMENTE` steht für den Text hinter dem Befehl. Im Ordner `befehle` des Datenordners gelten sie für alle Projekte.
- **Automatische Befehle:** Unter „Umgebung“ legst du Befehle fest, die nach jeder Änderung (`.aica/nach_aenderung.txt`), vor einem Befehl des Modells (`.aica/vor_befehl.txt`, darf ihn ablehnen) oder am Ende eines Auftrags laufen (`.aica/auftragsende.txt`). Sie gelten erst nach deiner Freigabe, nach jeder Änderung der Datei erneut.
- **Skills:** Ordner mit einer Anleitung (`SKILL.md`) aus `.claude/skills`, `.agents/skills`, `.aica/skills` oder für alle Projekte. Das Modell lädt sie bei Bedarf, du rufst sie mit `/name` auf; Skills aus einem Projekt gelten erst nach deiner Freigabe. Wartet einer darauf, steht im Chat ein Hinweis mit dem Knopf „Ansehen und freigeben“. Legt ein Befehl während eines Auftrags neue Skills an, fragt AICA sofort, und das Modell nutzt sie noch in diesem Auftrag. Eine lange Anleitung lädt das Modell bei kleinem Gedächtnis in Teilen; klare Überschriften helfen ihm, den richtigen Teil zu finden.
- **Eigene Helfer-Rollen:** Markdown-Datei mit `name`, `description` und einem Auftrag in `.aica/agents`, `.claude/agents` oder im Ordner für alle Projekte. Helfer lesen nur; Rollen aus einem Projekt gelten erst nach deiner Freigabe.
- **MCP-Server im Netz:** mit festem Schlüssel oder Anmeldung im Browser (OAuth). Die Zugangsdaten bleiben auf diesem PC, unter Windows verschlüsselt.

### Befehle mit „/“

Tippe `/` ins Eingabefeld, dann erscheint die Liste.

| Befehl | Wirkung |
|---|---|
| `/review`, `/security` | Änderungen, Dateien, einen Zweig oder einen Pull-Request prüfen |
| `/audit` | große Sicherheitsprüfung vor einem Release, mit Bericht im Projekt |
| `/test` | bleibende Tests schreiben und ausführen |
| `/explain` | Code verständlich erklären |
| `/impact` | zeigen, was an einer Stelle hängt (ohne Modell) |
| `/snapshot` | heutiges Verhalten einer Python-Funktion als Test festhalten |
| `/excel` | Geschäftsregeln aus einer Excel-Datei auslesen |
| `/commit` | offene Änderungen mit passender Nachricht committen |
| `/issue` | ein Issue von GitHub lösen, ohne Nummer die offenen zeigen |
| `/website` | WordPress-Seiten und Dokumentation zum Programm auf den aktuellen Stand bringen |
| `/rollout` | eine Änderung in andere Projekte übernehmen |
| `/updates` | offene Updates von Dependabot und Renovate prüfen und zusammen mergen (ohne Modell) |
| `/watch` | Pull-Request beobachten, mit `stop` beenden, mit `list` auflisten |
| `/compact` | bisherige Unterhaltung zusammenfassen und Platz im Kontext schaffen |
| `/precheck`, `/submit` | **Plugin: ioBroker**, nur bei Adaptern: Vorprüfung und Antrag auf Aufnahme |

Dazu kommen deine eigenen Befehle und Skills. Befehle aus einem Plugin erscheinen nur in passenden Projekten und tragen in der Liste den Namen des Plugins, zum Beispiel „Plugin: ioBroker“.

### Messen und vergleichen

- **📊 Messwerte & Vergleich** (Seitenleiste) hat drei Reiter: Modellvergleich, Tempo und Fehlerbericht.
- **Modellvergleich:** Mehrere installierte Modelle lösen dieselben Aufgaben, automatische Prüfungen bewerten sie. Die Prüfungen bekommt das Modell nicht zu sehen. Dein eigenes Projekt bleibt unberührt. Zuerst wählst du eine Stufe. Die App empfiehlt eine, die zu deinem Rechner passt:

  | Stufe | Inhalt | Sinnvoll für |
  |---|---|---|
  | Leicht | kleine Änderungen, meist in einer Datei | den Einstieg, kleine Modelle bis etwa 8 GB |
  | Mittel | genaue Vorgaben mit vielen Randfällen, etwa ein INI-Leser oder ein Raumkalender | den Alltag, Grafikkarten ab etwa 16 GB |
  | Schwer | Umbauten mit allen Aufrufern, Fehler aus dem Stacktrace, Umstellung einer Datenbank | große Modelle ab etwa 24 GB und Cloud-Modelle |

  Dazu wählst du deine **Programmiersprachen**: Python, JavaScript, TypeScript, Java, C#, Go, PHP, SQL oder T-SQL. Nicht jede gibt es in jeder Stufe, die Zahl daneben nennt die Aufgaben. Für Java brauchst du ein JDK, für Go und C# (dotnet) und PHP das jeweilige Programm, für TypeScript node ab Version 22.18. ABAP erscheint, wenn abaplint eingerichtet ist. Voreingestellt sind Python, JavaScript und SQL. Nur diese Auswahl vergleicht die App mit Ergebnissen früherer Versionen und zeigt sie im Fenster „Modelle“.

  Unter **Etwas anderes messen** gibt es außerdem:

  | Umfang | Inhalt |
  |---|---|
  | Kurztest | 3 einfache Aufgaben an einem Rechnungsprogramm in Python. Empfohlen ohne Grafikkarte |
  | UI5 | 4 Aufgaben an einer kleinen UI5-App, mit oder ohne Nachschlagen in OpenUI5 (braucht node) |
  | SQLScript (SAP HANA) | 4 Aufgaben mit Prozeduren, einer Tabellenfunktion und einer AMDP-Methode; geprüft wird angenähert in SQLite, ohne HANA |
  | ABAP mit SAP-Klassen | 4 Aufgaben zu ALV, E-Mail und HTTP-Abruf, mit oder ohne Nachschlagen von SAP-Namen; bewertet wird der Code, ohne SAP-System |
  | Verlässlichkeit | 18 nachgestellte Lagen mit Git: Handelt das Modell nur auf Auftrag? Siehe [docs/VERLAESSLICHKEIT.md](VERLAESSLICHKEIT.md) |
  | Großes Projekt | 3 Aufgaben am echten Projekt **Pygments** (BSD-Lizenz, rund 2.800 Dateien, etwa 5 MB). Es wird beim ersten Lauf geladen und per Prüfsumme geprüft |
  | Eigene Aufgaben | deine gelösten Aufträge, gespeichert mit „Als Prüfaufgabe speichern“ |
  | Mein Projekt | Aufgaben aus der Git-Historie deines Projekts, siehe Projekt-Eichung |

  **So liest du das Ergebnis:** „Gelöst“ zählt nur Aufgaben, bei denen alle Prüfungen bestehen und das Modell rechtzeitig fertig war (7 Minuten je Aufgabe, 10 bei eigenen Aufgaben, 15 im großen Projekt und in deinem Projekt). „Teilpunkte“ zeigt den Anteil bestandener Teilprüfungen, „Zeitlimit“ die Aufgaben, bei denen die Zeit ablief. Ein Modell, das oft am Zeitlimit endet, ist auf deinem Rechner zu langsam, aber nicht unbedingt schlecht. Übersprungene und von dir abgebrochene Aufgaben zählen nicht mit.

  **Wie weit das Ergebnis trägt:** Es sind wenige Aufgaben, und Modelle antworten nicht jedes Mal gleich. Darum sind drei Durchläufe voreingestellt. Ab fünf Aufgaben nennt die App einen klaren Sieger, aber nur, wenn der Abstand kaum Zufall sein kann. Gemessen wird das Modell zusammen mit dieser App auf deinem Rechner. Mit öffentlichen Ranglisten lässt sich das nicht vergleichen.

  **Ergebnis teilen …** macht daraus eine Tabelle für Reddit, GitHub oder Foren, mit Version, Grafikkarte, Kontext und Zeitlimit. Code, Pfade, Aufgabentitel und Aufträge stehen nicht darin. Beim nächsten Lauf mit demselben Modell und gleich vielen Versuchen zeigt die App den Unterschied.

- **Projekt-Eichung** (Modellvergleich → „Mein Projekt“): macht aus Commits deines Projekts, die Programm und Tests ändern, bis zu zehn Aufgaben und misst damit deine Modelle. Die Aufträge bestätigst du vorher, die Tests bekommt das Modell nicht zu sehen. Ab fünf Aufgaben gibt es eine Empfehlung, einen klaren Sieger aber nur bei deutlichem Abstand. Python-Tests laufen mit dem installierten Python, Pakete aus einer virtuellen Umgebung (`.venv`) findet die Suche nicht. Beim Suchen führt die App Tests früherer Stände in einer Kopie aus, mit deinen Benutzerrechten. Mit lokalen Modellen bleibt alles auf deinem PC.
- **Tempo:** Der Geschwindigkeitstest misst in etwa 30 Sekunden, wie schnell das Modell liest und schreibt, erst mit einer ganz einfachen Anfrage, dann Schritt für Schritt so, wie AI Code Assistant fragt. So zeigt sich, ob es an der Grafikkarte, an Ollama oder an AI Code Assistant hakt. Darunter steht, wofür in dieser Sitzung die Zeit gebraucht wurde (Lesen, Schreiben, Werkzeuge).
- **Fehlerbericht speichern** (auch unter Einstellungen → Über und Hilfe): legt Verläufe, Messwerte, Vergleichsprotokolle und das Fehlerprotokoll als ZIP-Datei in „Downloads“ ab. Erkannte Schlüssel und Passwörter werden entfernt, Dateipfade und Code aus deinen Aufgaben bleiben enthalten. Häng die Datei deshalb nicht an öffentliche Beiträge an.

## Was AI Code Assistant schon schneller macht als ein „nacktes“ lokales Modell

| Technik | Wirkung |
|---|---|
| **Projektübersicht statt ganzer Dateien** | Das Modell sieht von jeder Datei nur Klassen und Funktionen mit Zeilennummern, typischerweise 5–15 % der Token. Ganze Dateien liest es nur gezielt nach. |
| **Einmal einlesen, dann nur Änderungen** | Übersichten werden pro Dateiinhalt gespeichert (auch über Neustarts). Nach dem Speichern einer Datei wird nur diese neu berechnet. |
| **Stabiler Prompt-Anfang** | Die Projektübersicht ändert sich während einer Sitzung nicht. So kann Ollama bereits verarbeiteten Text aus dem Zwischenspeicher nutzen, statt ihn neu zu lesen. Änderungen werden als kurze Notiz nachgereicht. |
| **Verdichtete Werkzeug-Ausgaben** | Aus 2000 Zeilen Testlog werden die Fehlerzeilen mit Kontext. |
| **Kleine, gezielte Änderungen** | AI Code Assistant ändert per Suchen/Ersetzen und schreibt keine ganzen Dateien neu. |
| **Modell bleibt geladen** | Das Modell wird beim Start mit der richtigen Kontextgröße geladen und bleibt 30 Minuten im Grafikspeicher. Die festen Anweisungen liest es dabei schon einmal, damit die erste Aufgabe sie nicht mehr lesen muss. |
| **Kleine Projekte und genannte Dateien gehen direkt mit** | Ist das Projekt klein oder nennst du eine Datei, schickt AI Code Assistant ihren Inhalt gleich mit. Das spart einen Modellaufruf zum Lesen. |
| **Code aus dem Chat wird gespeichert** | Soll etwas Neues erstellt werden und zeigt das Modell den Code nur im Chat, legt AI Code Assistant die Datei selbst an (rückgängig machbar), ohne weiteren Modellaufruf. |

## Updates

AI Code Assistant sucht beim Start auf GitHub nach einer neuen Version und installiert sie selbst. Danach erscheint oben
„AI Code Assistant wurde auf Version … aktualisiert – **Jetzt neu starten**“. Ohne Klick wird die neue Version beim nächsten
Start aktiv. Ersetzt werden nur die Programmdateien. Einstellungen, Messwerte und die Python-Umgebung bleiben. 
Braucht eine Version unter Windows ein neueres Python oder neuere Pakete, reicht das nicht. Dann erscheint oben **Installieren und neu
starten**: AI Code Assistant lädt das Installationsprogramm, prüft Unterschrift und Prüfsumme, beendet sich, installiert und startet neu.
Einstellungen und Chats bleiben. Klappt etwas nicht, läuft die bisherige Fassung weiter. Unter Linux kommt Python vom System, dort sagt
die App nur, welche Fassung sie braucht.

Nach dem Neustart zeigt das Fenster **„Was ist neu“** einmal die Änderungen seit deiner letzten Version.

Die Versionen kommen aus dem öffentlichen Repository https://github.com/Exc3pt10n/ai-code-assistant (Releases).
Dafür ist keine GitHub-Verbindung nötig. Installationen, die noch im alten Repository `kern` nachsehen, stellen
sich beim ersten Start von Version 0.1.32 oder neuer selbst um.

Automatische Updates lassen sich in ⚙ abschalten. Ist der Programmordner ein Git-Klon, aktualisiert AI Code Assistant per `git pull`.

## GitHub

Unter ⚙ → **Git und GitHub** verbindest du dein Konto:

1. **„Mit GitHub anmelden“** klicken. GitHub öffnet sich im Browser, AI Code Assistant zeigt einen kurzen Code
   (er liegt auch schon in der Zwischenablage).
2. Bei GitHub anmelden, den Code eingeben und **Authorize** klicken. Kurz darauf ist AI Code Assistant verbunden –
   mit Zugriff auf deine Repositories, auch die privaten.

Jeder meldet sich mit seinem eigenen Konto an; der Zugang bleibt nur auf dem eigenen Rechner. Alternativ geht es
weiterhin mit einem selbst erstellten Zugangsschlüssel („Stattdessen mit einem Zugangsschlüssel verbinden“).

Danach findest du alles im **GitHub-Fenster** (Knopf „GitHub“ oben neben dem Projektnamen oder links unten):

- **Hochladen:** kurze Beschreibung eingeben, AI Code Assistant speichert die Änderungen (Commit) und lädt sie hoch. Die Zahl am Knopf (z. B. ↑2) zeigt, was noch nicht hochgeladen ist, ↓1 einen neueren Stand auf GitHub.
- **Als Pull-Request oder direkt:** Beim Hochladen wählst du, ob die Änderung direkt auf den Hauptzweig (`main`) geht oder als **Pull-Request** auf einem eigenen Zweig (z. B. `ai/calm-river-fix`). Beim Pull-Request bleibt `main` unverändert, bis du ihn auf GitHub prüfst und zusammenführst. Das Fenster zeigt dann den Zweig, einen Link zum Pull-Request und **„Zurück zu main“**. Die Wahl wird gemerkt.
- **Eigener Zweig je Aufgabe:** In Projekten mit GitHub legt AI Code Assistant vor der ersten Änderung einen Zweig `ai/…` an, `main` bleibt unverändert. Ist der Pull-Request zusammengeführt, holt **„Aufräumen“** den neuesten Stand und löscht den erledigten Zweig auf deinem PC. Abschaltbar in den Einstellungen.
- **Committen und hochladen in einem Auftrag:** „Behebe das und öffne einen Pull-Request“ geht in einem Schritt. Vor dem Hochladen prüft die App die Änderung mit den Tests des Projekts und committet sie. Sind die Tests rot, wird nichts hochgeladen. Hat das Projekt keine Tests, wird ungeprüft committet, und das Modell soll es dir sagen. Das Hochladen bestätigst du vorher. Nur bei „Alles ohne Nachfrage“ entfällt das, wenn dein Auftrag es ausdrücklich verlangt. Läuft in den GitHub-Workflows `npm audit`, prüft die App das vor dem Pull-Request schon auf deinem PC, bei ioBroker-Adaptern auch die neue Version. Dasselbe gilt für shellcheck, actionlint, osv-scanner und gitleaks. Fehlt eins dieser Programme, richtest du es unter „Einstellungen“ › „Werkzeuge einrichten“ ein; bis dahin prüft es erst GitHub, und das Modell soll es dir sagen.
- **Private E-Mail-Adresse:** Lehnt GitHub das Hochladen ab, weil deine private Adresse in einem Commit steht, fragt die App, ob sie in diesem Projekt die neutrale GitHub-Adresse verwenden darf. Schon hochgeladene Commits ändern sich nicht.
- **Issues lösen (`/issue`):** `/issue 591` oder „Behebe Issue 591 und öffne einen PR“ liest das Issue samt Kommentaren und gibt es dem Modell als Auftrag. Es prüft das Problem zuerst am Code. Trifft es zu, ändert es den Code auf einem eigenen Zweig und öffnet einen Pull-Request, den du vorher bestätigst. „Fixes #591“ ergänzt die App selbst. Hinter der Nummer kannst du einen Wunsch angeben, zum Beispiel `/issue 591 ändere die Einstellungen nicht`. `/issue` allein zeigt die offenen Issues, ohne Modell. Vor Internet-Zugriffen und Hochladen fragt die App dabei auch bei „Alles ohne Nachfrage“. Bei einem Fork gelten die Issues des ursprünglichen Repositorys, wenn es im Fork keine passenden gibt. In geplanten Aufträgen geht das nicht, denn der Text der Issues kommt von Fremden.
- **Issues und Pull-Requests lesen:** „Welche Issues sind offen?“ oder „Worum geht es in PR 13?“ beantwortet das Modell mit deinem GitHub-Konto, auch in privaten Repositories. Gehört das private Repository nicht zum offenen Projekt, fragt die App vorher.
- **Kommentieren, schließen, mergen:** „Schließ Issue 9 mit einer kurzen Begründung“ oder „Merge PR 13“ erledigt AI Code Assistant mit deinem GitHub-Konto. Jeder einzelne Schritt fragt vorher und zeigt Titel und vollen Text, auch bei „Alles ohne Nachfrage“. Vor dem Mergen siehst du den Autor und ob Prüfungen rot, übersprungen oder noch nicht fertig sind. Gemergt wird genau der Stand, den du bestätigt hast. Entwürfe und Pull-Requests mit Konflikten werden nicht gemergt.
- **Labels:** „Setze an PR 12 das Label minor“ setzt vorhandene Labels, ebenfalls nach Rückfrage. Verlangen die Projektregeln ein Label, schlägt AICA es nach dem Öffnen eines Pull-Requests selbst vor.
- **Beschreibung eines Pull-Requests ändern:** „Ergänze in PR 65 den Abschnitt zur Durchsicht“ ändert den Text des Pull-Requests. AICA zeigt vorher den vollen neuen Text und was sich ändert, auch bei „Alles ohne Nachfrage“.
- **Vorlage für Pull-Requests:** Liegt im Projekt eine `pull_request_template.md` (in `.github`, im Hauptordner oder in `docs`), füllt das Modell ihre Abschnitte aus. Fehlt einer, steht das in der Rückfrage vor dem Öffnen.
- **Hinweis auf App und Modell:** Unter Commits und Pull-Requests, an denen ein Modell gearbeitet hat, steht eine Zeile mit dem Namen des Modells und einem Link zu AI Code Assistant. Commits, die du ohne die App machst, bleiben unverändert. Abschaltbar in den Einstellungen.
- **Neuesten Stand holen** und **Auf GitHub ansehen**.
- **Auf GitHub veröffentlichen**, wenn das Projekt noch kein Repository hat.
- **Sicherheitsprüfung vor öffentlichen Uploads:** Bevor ein Projekt öffentlich wird (Veröffentlichen als öffentliches
  Repo, Hochladen in ein öffentliches Repo, Umzug in ein öffentliches Repo), durchsucht AI Code Assistant die Dateien
  **und die Git-Geschichte** nach Schlüsseln und Zugangsdaten (z. B. GitHub-, OpenAI-, AWS-Schlüssel, private
  Schlüssel, Passwörter im Code, `.env`-Inhalte). Fundstellen werden mit Datei, Zeile und Commit angezeigt – der Wert
  selbst nur gekürzt. Hochgeladen wird erst, wenn du bestätigst. Mit **„Auf Zugangsdaten prüfen“** geht das jederzeit.
- **Bau-Status:** letzter GitHub-Actions-Lauf (läuft / erfolgreich / fehlgeschlagen, mit Link) und neuestes Release.
- **Lizenz hinzufügen:** geprüfte Vorlagen für **proprietär** (alle Rechte vorbehalten), **MIT** und **Apache 2.0**.
  Du gibst Rechteinhaber und Jahr ein; die Datei `LICENSE` geht beim nächsten Hochladen mit. Eine vorhandene Lizenz
  wird nur nach Rückfrage ersetzt.
- **Projekt umziehen:** verschiebt das Projekt mit **kompletter Geschichte** (alle Zweige und Versionsmarken) in ein
  anderes, **leeres** Repository. Ist das Ziel öffentlich, fragt AI Code Assistant deutlich nach und prüft vorher auf
  Zugangsdaten. Danach zeigt `origin` aufs neue Repo; das alte bleibt als Remote `alt` erhalten. Es wird nichts
  gelöscht oder archiviert.
- Dieselben Knöpfe stehen auch in der Umgebungsleiste unter „GitHub“.

Außerdem kann AI Code Assistant:

- **Repositories öffnen:** bei der Projektwahl **„Von GitHub …“**. AI Code Assistant lädt das Repository nach `AI Code Assistant Projekte` (auf Englisch `AI Code Assistant Projects`) in deinem Benutzerordner herunter (oder aktualisiert es dort) und öffnet es.
- **Im Chat mit GitHub arbeiten:** z. B. „Welche Repos habe ich?“, „Was steht in der README von meinem Repo xyz?“, „Lade mein Repo xyz herunter“, „Erstelle ein privates Repo für dieses Projekt“. Vor dem Zugriff auf private Repositories, die nicht zum offenen Projekt gehören, fragt die App einmal.
- **Neue Repositories anlegen und das Projekt hochladen.** Das fragt AI Code Assistant immer vorher, auch im Modus „Alles ohne Nachfrage“. Eine `.gitignore` wird angelegt, und Dateien wie `.env` oder Schlüsseldateien gehen nicht mit hoch, ebenso wenig die Ordner `zugang` und `datenbank` eines JSSDB-Projekts.
- **`git push` / `git pull`** über Befehle ausführen. Die Anmeldung kommt automatisch mit, der Schlüssel landet aber nie in `.git/config` oder einer anderen Projektdatei.

Für Herunterladen und Hochladen muss **Git** installiert sein: https://git-scm.com/download/win
Der Schlüssel liegt nur in `settings.json` im Datenordner des Programms und wird nur an GitHub geschickt. Mit **Trennen** wird er gelöscht.

## Einstellungen (⚙)

Die Einstellungen sind in Seiten gegliedert: Allgemein, Modell, Arbeitsweise, Internet, Git und GitHub, Programmiersprachen, dazu die Erweiterungen (Plugins, Skills, Helfer-Rollen, Datenbank, Server (SSH), MCP-Server, Anmeldedaten) sowie Über und Hilfe. Jede Änderung wird sofort gespeichert. Unter „Über und Hilfe“ steht der Pfad zum Datenordner.

- **Allgemein:** Sprache, Größe der Oberfläche (auch mit Strg + Mausrad), Meldungen und Updates.
- **Modell-Server:** Ollama (empfohlen) oder ein beliebiger OpenAI-kompatibler lokaler Server (z. B. `llama-server` aus llama.cpp oder LM Studio).
- **Modell und Kontextgröße:** in der Modellverwaltung (🧠 Modelle). Die Kontextgröße bestimmt, wie viel AI Code Assistant gleichzeitig „im Kopf“ hat; auf 8 GB sind 24 576 Token ein guter Wert. Cloud-Modelle bekommen automatisch so viel, wie das Modell kann.
- **Cloud-Nutzung:** Bei Cloud-Modellen von Ollama steht unter dem Eingabefeld, wie viel du verbraucht hast oder wie viel Guthaben noch da ist.
- **Kosten je Chat:** Bei Cloud-Modellen steht unter dem Eingabefeld neben dem Guthaben, was dieser Chat bisher gekostet hat. Das ist eine Schätzung aus den Token und Ollamas Preisliste, denn Ollama nennt keine Kosten je Anfrage. Verbindlich ist die Abrechnung auf ollama.com.
- **Werkzeug-Aufrufe:** *automatisch* nutzt die eingebaute Werkzeug-Unterstützung des Modells. Fehlt sie, schaltet AI Code Assistant selbst auf ein Textprotokoll um (Suchen/Ersetzen-Blöcke, funktioniert mit jedem Modell).
- **Arbeitsspeicher (Seite „Modell“, mit Ollama):** Beim Schließen entlädt die App das Modell. Passt es ganz in den Grafikspeicher, liegt die Modelldatei nicht zusätzlich im Arbeitsspeicher. Beides lässt sich umstellen.
- **Arbeitsweise:** Plan zuerst, Notizen, Nachrichten, Texterkennung, die Prüfungen nach einer Änderung, „Schutz vor Versehen“ und das Linux zum Testen.
- **Grenzen (Seite „Arbeitsweise“):** höchstens 30 Schritte je Aufgabe und 180 Sekunden je Befehl. Macht das Modell Fortschritte, arbeitet es von selbst weiter, höchstens bis zum Achtfachen der Schritte. Beide Grenzen kannst du ändern, das Weiterarbeiten abschalten.

Tipp für mehr Kontext bei gleichem Grafikspeicher: Schalte unter Windows auf der Seite „Modell“ den **Speichersparmodus** ein. Er halbiert den Speicherbedarf des Kontexts ungefähr und startet Ollama neu. Unter Linux setzt du dafür selbst die Umgebungsvariablen `OLLAMA_FLASH_ATTENTION=1` und `OLLAMA_KV_CACHE_TYPE=q8_0` für Ollama.

## Internet-Recherche

Das Modell kann im Internet suchen (`web_search`) und Webseiten lesen (`web_fetch`), z. B. für Bibliotheks-Dokumentation, Fehlermeldungen oder aktuelle Versionen. Einstellbar unter ⚙ → Internet:

| Stufe | Verhalten |
|---|---|
| Aus | Das Modell bekommt die Internet-Werkzeuge gar nicht erst angeboten. |
| Nachfragen (Standard) | Vor jeder Suche und jedem Seitenabruf erscheint eine Karte mit dem Suchbegriff bzw. der Adresse: Erlauben, Immer erlauben (bis zum Neustart), Ablehnen. Bei „Alles ohne Nachfrage“ entfällt die Karte, außer bei sehr langen Angaben und wenn das Modell in diesem Chat Texte von Servern, Websites mit Anmeldung, aus GitHub, Datenbanken oder MCP-Servern gelesen hat. |
| Erlaubt | Ohne Rückfrage. Nur wenn das Modell in diesem Chat etwas von einem Server, einer Website mit Anmeldung oder aus einer Datenbank gelesen hat, fragt die App einmal je Adresse. |

- **Suchdienst (Standard, kostenlos): lokales Browserfenster.** AI Code Assistant öffnet ein unsichtbares Fenster mit der Edge-Engine (WebView2, ist in Windows enthalten), lädt dort die Ergebnisseite der gewählten Suchmaschine und liest die Treffer heraus. Wählbar unter ⚙ → Internet → Suchmaschine: **Bing** (Standard), Google, DuckDuckGo, Ecosia. Fragt die Suchmaschine „Bist du ein Mensch?“ oder nach Cookies, erscheint das Fenster „Websuche“ zum Bestätigen und verschwindet danach wieder (bis zu 3 Minuten Zeit). Das Fenster hat ein eigenes Profil im Datenordner (`browser/`), damit die Cookie-Abfrage nur einmal kommt. Klemmt das Fenster, sucht AI Code Assistant direkt bei DuckDuckGo.
- **Ehrlicher Hinweis:** Die Nutzungsbedingungen von Google und Bing erlauben automatische Abfragen eigentlich nicht. Bei gelegentlichen Suchen eines einzelnen Nutzers fällt das kaum auf, ist aber eine Grauzone. Sauber sind ein eigener **SearXNG-Server** (⚙ → Internet) oder die **Ollama-Websuche** (kostenpflichtiges Kontingent, Schlüssel unter ollama.com → Settings → Keys). Ist eines davon eingetragen, wird es vor dem Browserfenster genutzt.
- Das Browserfenster gibt es nur im App-Fenster (pywebview). Im Browser-Modus wird direkt bei DuckDuckGo gesucht.
- **Sicherheit:** Adressen im lokalen Netz (z. B. `127.0.0.1`, `192.168.…`, auch über Weiterleitungen) sind gesperrt. Webinhalte gibt AI Code Assistant dem Modell ausdrücklich als Daten, nicht als Anweisungen. Seiten werden auf 20 000 Zeichen gekürzt, PDFs werden nicht gelesen. Mit eingestelltem Proxy löst dieser die Namen auf; dann kann die App das lokale Netz nicht sicher sperren.
- Links in Antworten lassen sich anklicken und öffnen sich im normalen Browser.

## Fenster

AI Code Assistant merkt sich Größe, Position und ob das Fenster maximiert war, und startet beim nächsten Mal genauso. Wurde ein zweiter Bildschirm abgesteckt, landet das Fenster wieder auf dem Hauptbildschirm.

## Datenschutz und Sicherheit

**Was deinen Rechner verlässt – und was nicht:**

| Wann | Was geht hinaus | Wohin |
|---|---|---|
| Lokales Modell (Standard) | nichts – Code und Chat bleiben auf dem PC | – |
| Cloud-Modell (Name endet auf `-cloud`) | dein Auftrag, die gelesenen Dateiausschnitte und Befehlsausgaben. In kleinen Projekten alle Textdateien. Was in `.env`, `credentials.json` und ähnlichen Dateien nach Zugangsdaten aussieht, wird vorher durch `********` ersetzt. Passwörter im Quelltext erkennt die App nicht | Ollama-Cloud |
| Update-Prüfung | nur die Abfrage der neuesten Version | GitHub |
| GitHub verbunden | was du ausdrücklich hoch- oder herunterlädst, dazu Abfragen zu Prüfungen, Kommentaren und Stand deiner Pull-Requests | GitHub |
| Internet-Recherche (falls eingeschaltet) | Suchbegriffe und Webadressen. Die formuliert das Modell; sie können Teile aus dem Projekt enthalten. Bei „Nachfragen“ siehst du sie vorher. Enthalten sie einen in der App gespeicherten Schlüssel, werden sie nicht gesendet | gewählter Suchdienst |
| Pakete nachschlagen | Name und Version des Pakets, nach den Regeln für die Internet-Recherche. Der osv-scanner schickt vor einem Pull-Request nach Rückfrage Namen und Versionen deiner Pakete | npm, PyPI, NuGet, Packagist, osv.dev |
| Werkzeuge und Nachschlagewerke laden | die Downloads, die du anstößt, und die Frage nach neueren Fassungen der geladenen Werkzeuge | Seiten der Hersteller, npm, NuGet, GitHub, wordpress.org |
| Linux zum Testen (falls eingerichtet) | Downloads beim Einrichten. Danach nur Befehle, denen du einzeln Internet erlaubst; sie erreichen auch die Kopie deines Projekts | Docker Hub, PyPI, je nach Befehl |
| Datenbank oder MCP-Server (falls eingerichtet) | Abfragen und Angaben des Modells, jeweils nach deiner Zustimmung | der Server, den du einträgst |
| Server per SSH (falls eingerichtet) | lesende Befehle von selbst, alles andere und Dateien nach deiner Zustimmung. Die Ausgabe geht an das Modell, übliche Zugangsdaten sind darin verdeckt | nur Server aus deiner Liste |
| Anmeldedaten (falls eingetragen) | die Anmeldung und was du in der Rückfrage siehst, jeweils nach deiner Zustimmung | nur die eingetragene Adresse |
| ioBroker: `/precheck`, `/submit`, Repository-Checker | Abrufe öffentlicher Seiten; den Antrag erst nach deinem Ja | GitHub, npm, ioBroker-Forum |

Es gibt keine Telemetrie und keine Nutzungsstatistik. Ein Fehlerbericht entsteht nur, wenn du ihn selbst speicherst,
und du entscheidest, wem du ihn schickst.

- Schlüssel und Passwörter (GitHub-Zugang, Websuche, Anmeldedaten) speichert AI Code Assistant unter Windows verschlüsselt (Windows-Datenschutz-API):
  Nur dein Windows-Konto auf diesem PC kann sie lesen. Schlüssel und Passwörter, die die App kennt, werden aus Protokoll und Fehlerbericht entfernt; Werte unter 8 Zeichen lassen sich nicht sicher erkennen.
- Der GitHub-Schlüssel geht nur an einzelne Git- und `gh`-Netzbefehle zu GitHub, nie an Hooks, Tests oder Aufträge ohne Zuschauer.
- Projektregeln und Befehle aus `.aica` gelten erst nach deiner Freigabe als deine Worte. Ändert sich die Datei, fragt die App erneut.
- Verhindert der Datenbankserver Änderungen nicht selbst, sagt die Rückfrage das. Am sichersten ist eine Anmeldung, die nur lesen darf.
- Updates kommen nur aus veröffentlichten Releases. Ein Release entsteht erst, wenn alle Tests unter Windows bestanden sind. Jedem Release liegt `SHA256SUMS.txt` bei, der Updater prüft damit jede Programmdatei. Ab 0.30.56 muss außerdem die Unterschrift des Herausgebers stimmen.
- Der AI Code Assistant-Server ist nur von deinem eigenen Rechner erreichbar und mit einem pro Start neu erzeugten Schlüssel geschützt. Webseiten im Browser können ihn nicht fernsteuern.
- Befehle laufen im Projektordner. Ohne deine Erlaubnis (Standard) wird kein Befehl ausgeführt.
- **Sperrliste:** Manche Befehle führt AI Code Assistant nie aus, auch nicht bei „Alles ohne Nachfrage“: Löschen außerhalb des Projektordners, Laufwerke formatieren, Rechner herunterfahren, Registrierung ändern, Skripte aus dem Internet direkt ausführen, `sudo`. Das Modell bekommt dann die Meldung „gesperrt“. Die App erkennt das am Text des Befehls; verschleierte Befehle und Skripte erfasst sie nicht.
- **Riskante Befehle** werden immer nachgefragt und lassen sich nicht dauerhaft erlauben: z. B. ganze Ordner löschen, Dateien außerhalb des Projekts ändern, Datenbanken leeren, `git push` (vor allem `--force`; ein normales Hochladen fragt bei „Alles ohne Nachfrage“ nicht, wenn dein Auftrag es nennt und nichts nach Zugangsdaten aussieht), `git reset --hard`, `git clean`, `gh`-Befehle, die etwas ändern, Pakete oder Websites veröffentlichen, globale Installationen.
- **Sicherungspunkt vor jeder Aufgabe:** AI Code Assistant hält vor jeder Aufgabe den Stand aller Projektdateien fest (in einem eigenen Speicher im Datenordner, das Projekt selbst wird nicht angefasst). Haben Befehle Dateien verändert, erscheint im Chat **„Stand vor dieser Aufgabe“** – damit setzt du die Dateien dieses Auftrags zurück; die App zeigt sie vorher an und sichert den jetzigen Stand. Per `.gitignore` ausgeschlossene Dateien und Bau-/Paketordner (`node_modules`, `build`, …) werden nicht gesichert.
- Die Regeln sind eine Schutzschicht gegen typische Fehlgriffe eines Modells, keine vollständige Abschottung. Bei fremden, unbekannten Projekten bleib bei „Vor Änderungen fragen“.
- Daten liegen unter `%LOCALAPPDATA%\AI Code Assistant` (Windows) bzw. `~/.kern`:
  - `sitzungen/`: deine Unterhaltungen; `anhaenge/`: angehängte Bilder und Dateien; `notizen/`: Notizen zu Projekten
  - `settings.json`: Einstellungen (Schlüssel verschlüsselt). Ist die Datei beschädigt, wird sie als
    `settings.json.defekt-<Zeit>` gesichert und die App startet mit Standardwerten.
  - `logs/app.log`: Fehlerprotokoll (höchstens 4 × 1 MB, ohne Schlüssel)
  - `cache/`: gespeicherte Projektübersichten
  - `messungen.jsonl`: Messwerte jeder Aufgabe, auch einzeln pro Modellaufruf
  - `geschwindigkeit.jsonl`: Ergebnisse des Geschwindigkeitstests
  - `modellvergleich.jsonl`: Ergebnisse des Modellvergleichs (Arbeitskopien im Ordner `modellvergleich`)
  - `projekt_aufgaben`: Aufgaben und Ergebnisse der Projekt-Eichung, enthalten Code aus deinen Projekten
  - `letzter_verlauf.json`: der letzte Gesprächsverlauf mit dem Modell (zur Fehlersuche)
  - `pakete/`: von AICA gebaute Pakete; `werkzeuge/`: geladene Entwicklerwerkzeuge
  - `sicherungspunkte/`: Sicherungspunkte vor jeder Aufgabe (je Projekt die letzten 60)

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| „Der Computer wurde durch Windows geschützt“ | **Weitere Informationen → Trotzdem ausführen**. Das Installationsprogramm ist nicht digital signiert. |
| „Modell-Server nicht erreichbar“ | Ollama starten (Startmenü) oder in **Einstellungen → Modell → Modell-Server** die Adresse prüfen. |
| Antworten sehr langsam | Modell zu groß für den Grafikspeicher. Ein kleineres Modell oder weniger Kontext wählen; **Modelle** in der Seitenleiste zeigt, was passt. |
| Assistent dreht sich im Kreis | Er fragt nach einigen Versuchen selbst nach. Sonst: Auftrag genauer formulieren oder ein stärkeres Modell wählen. |
| Eine Sprache wird „nicht geprüft“ | **Einstellungen → Programmiersprachen** zeigt das fehlende Werkzeug und den Installationsbefehl. |
| Fehlermeldung mit „Nr. …“ | Die Nummer steht im Fehlerprotokoll: **Einstellungen → Über und Hilfe → Fehlerprotokoll zeigen**. |
| Etwas anderes geht schief | **Einstellungen → Über und Hilfe → Fehlerbericht speichern** und den Bericht (ZIP) weitergeben. Schlüssel sind entfernt, **Dateipfade und Codeausschnitte aus deinen Aufgaben aber enthalten** – vorher hineinschauen, wenn das Projekt vertraulich ist. |

## Grenzen (ehrlich)

- **Die Qualität hängt stark vom Modell ab.** Gemessen auf einem Laptop mit RTX 5050 (8 GB) und `qwen3.5:9b`: leichte Aufgaben 33 von 39 gelöst; mittlere Aufgaben (mehrere Dateien, genaue Spezifikation, Randfälle) nur 3 von 15 – mit 22 GB großem `qwen3.5:35b` ebenfalls 3 von 15. Auf einer RX 7900 XTX (24 GB) löste `muse-glimmer-1.5` in einem Durchlauf 5 von 5 mittleren Aufgaben und 10 von 20 Versuchen an Aufgaben aus einem echten Projekt. `qwen3.8` kam dort auf 6 von 20 und brauchte je Aufgabe ein Vielfaches der Zeit. Kleine Modelle übersehen vor allem Randfälle, die im Auftrag stehen. AI Code Assistant fängt viel ab (Selbsttest Regel für Regel, eigene Testläufe, ehrliche Meldung „Tests schlagen fehl“), kann fehlende Intelligenz aber nicht ersetzen.
- **Testdateien:** Ändert AI Code Assistant eine Testdatei, wird sie in der Änderungsübersicht markiert. In Python und JavaScript/TypeScript nennt der Chat außerdem vorhandene Tests, die anders heißen, fehlen oder etwas anderes erwarten. Bitte prüfen, ob der Test noch das Richtige prüft.
- Neue, schwierige Probleme löst ein großes Cloud-Modell besser.

## Für Entwickler

```
kern/
  __main__.py   Start, Fenster (pywebview → Edge/Chrome-App-Modus → Browser)
  server.py     lokaler HTTP-Server, Zugangsschutz, Live-Ereignisse (SSE)
  config.py     Einstellungen, Ablageorte, empfohlene Modelle
  sprache.py    Deutsch und Englisch (Texte: texte_en.json, ui/en.json)
  ui/           Oberfläche (HTML/CSS/JS ohne Abhängigkeiten)

  Agent und Werkzeuge
  agent.py      Agenten-Schleife, Textprotokoll, Schutzmechanismen, Messung
  tools.py      Werkzeuge: Übersicht, Suche, Lesen, Ändern, Befehle, Rückgängig
  backends.py   Ollama (nativ) und OpenAI-kompatible Server
  kontext.py    Kontextgröße nach freiem Grafikspeicher
  project.py, outline.py, suche.py, compact.py   Dateiindex, Übersichten, Suche, Verdichten von Ausgaben
  absicht.py, ohneauftrag.py   Frage oder Auftrag? Rückfrage, wenn das Modell ohne Auftrag handelt
  befehle.py, skills.py, rollen.py, projektregeln.py, hooks.py, hook_ereignisse.py   Anpassungen je Projekt
  nachschlagen.py, schemaorg.py   gibt es diesen Namen wirklich?

  Prüfen
  lint.py, sprachserver.py, pycheck.py   Linter, Typprüfer, fehlende Namen in Python
  selbsttest.py, regeln.py   Selbsttest ohne Projekttests, Regel-Checkliste
  beweis.py     Aussagekraft der Tests: scheitern sie ohne die Änderung? (ohne Modell)
  testschutz.py, stillstand.py   Schutz vorhandener Tests, Anhalten bei gleich roten Tests
  review.py, prpruefung.py   /review und /security, auch für Pull-Requests
  audit.py      /audit, große Sicherheitsprüfung mit Bericht
  altneu.py     alte und neue Fassung einer Funktion vergleichen, /snapshot

  Umbauen ohne Modell
  umbenennen.py, codemod.py, verschieben.py, auslagern.py   Umbenennen, Verschieben, Auslagern
  kleinfehler.py   fehlende und überflüssige Importe, Format
  wirkung.py, abhaengigkeiten.py   /impact

  Git und GitHub
  gitsicher.py  die eine Stelle, über die die App Git startet
  gitchat.py, zweig.py, zweigname.py   Commit, eigener Zweig je Aufgabe, Aufräumen
  github.py     Verbindung, Repositories, Zugangsdaten-Prüfung, Bau-Status, Lizenzen
  issues.py, prwache.py, beobachtung.py   /issue, Pull-Request im Blick, /watch

  Schutz
  guard.py, freigaben.py   Regeln für Befehle, „Immer erlauben“
  abschottung.py, linux.py   Schutz vor Versehen (Windows), Linux zum Testen (Datenbanken: linuxdatenbank.py, linuxdocker.py)
  geheim.py, geheimdateien.py, fremdtext.py   Schlüssel, Zugangsdaten im Projekt, fremder Text
  checkpoint.py, zurueck.py   Sicherungspunkte, „Ab hier neu“

  Unbeaufsichtigt
  geplant.py, lauf.py, kommandozeile.py, warteschlange.py   geplante Aufträge, ohne Oberfläche, Warteschlange
  nachziehen.py   /rollout, eine Änderung in andere Projekte
  updates.py, paketinfo.py   /updates, Pakete nachschlagen (Fassung, Lücken, Lizenz)
  migrationen.py, fassungsvergleich.py   Schutz für Migrationen, Versionen hier und auf GitHub

  Daten und Netz
  excel.py, vba.py, datenbank.py   Excel-Regeln, Makros lesen, Datenbank nur lesend
  office.py     Makros in echtem Excel ausführen, Add-ins laden (Windows)
  web.py, browsersuche.py, webansicht.py, webbedienung.py   Internet-Recherche, lokale Seiten ansehen und bedienen
  ssh.py, sshlesen.py   eigene Server, Liste der lesenden Befehle
  mcp.py, mcp_http.py, mcp_oauth.py   MCP-Server
  zugaenge.py                 Anmeldedaten für Websites, Anfragen damit
  website.py                  WordPress-Seiten zum Programm: verknüpfen, ändern, /website

  Messen
  compare.py, eichung.py, verlaesslich.py, speed.py   Modellvergleich, Projekt-Eichung, Verlässlichkeit, Tempo
  aufgaben/     je Aufgabe aufgabe.json, start/ (Startprojekt), pruefung/ (versteckte Prüfung)
  diagnose.py   Fehlerbericht als ZIP (ohne bekannte Schlüssel)

  Updates
  updater.py, unterschrift.py   Update von GitHub, Unterschrift prüfen
  freigeben.py  Versionen unterschreiben und veröffentlichen (nur Herausgeber)
  changelog.py  liest CHANGELOG.md und kern/CHANGELOG.en.md für „Was ist neu“ und die Release-Notizen

  plugins/      Fachgebiete; schnittstelle.py beschreibt, was ein Plugin liefern kann
    iobroker/ jssdb/ sap/ vsto/ web/ wordpress/
  sperre.py     Ordner, die das Modell nie sieht (Zugangsdaten, Datenbanken)
  lizenzen/     Lizenz der App (AICA.md, AGPL-3.0) und Vorlagen für deine Projekte
installer/      Windows-Installationsprogramm (Inno Setup, eingebettetes Python)
tests/          automatische Tests:  python -m pytest -q tests
```

Das ist eine Auswahl. Wozu eine Datei da ist, steht in ihrer ersten Zeile.

Der Paketname im Code ist aus Kompatibilitätsgründen weiter `kern` (Auto-Updates bestehender Installationen).

**Neue Version:** Die Nummer steht in `kern/__init__.py`, dazu gehört je ein Abschnitt in `CHANGELOG.md` und
`kern/CHANGELOG.en.md`. Nach einer Änderung auf `main` baut GitHub Actions (`.github/workflows/windows-installer.yml`) das
Installationsprogramm auf einem Windows-Rechner, installiert, startet und deinstalliert es zur Probe und legt die Version als
Entwurf ab. Veröffentlicht wird sie erst, wenn der Herausgeber sie in der App auf seinem eigenen Rechner unterschreibt
(Einstellungen → Allgemein). Was vorher zu prüfen ist, steht in [PRUEFLISTE_WINDOWS.md](PRUEFLISTE_WINDOWS.md) und
[VERLAESSLICHKEIT.md](VERLAESSLICHKEIT.md).

Feste Fassungen: Alle Bausteine stehen in `.github/bausteine.json`, ein Test vergleicht die Liste mit dem Code. Nach einer Änderung von
Hand schreibt `python .github/scripts/bausteine.py --liste` sie neu. Der Workflow „Bausteine“ sucht jeden Montag neue Fassungen und
öffnet einen Pull-Request. Neue Hauptversionen und Fassungen in Workflow-Dateien nennt er dort nur, sie werden von Hand eingebaut.

Lokal bauen: `.\installer\build.ps1 -Version 0.60.14` (braucht Python 3.14 und Inno Setup 6).

AI Code Assistant selbst braucht nur die Python-Standardbibliothek. `pywebview` ist optional (natives Fenster mit Ordner-Dialog).

## Lizenz

Copyright (C) 2026 Sebastian Jansen. Ab Version 0.30.85 steht AI Code Assistant unter der
**GNU Affero General Public License, Version 3 (AGPL-3.0)** und bleibt damit Open Source.

- **Nutzen:** kostenlos, privat und in der Firma.
- **Weitergeben oder verändert über ein Netzwerk anbieten:** nur unter der AGPL, mit Quelltext.
- **Code, den die App in deinen Projekten schreibt,** fällt nicht unter diese Lizenz.

Einzelheiten und Zusatzerlaubnisse stehen in [kern/lizenzen/AICA.md](../kern/lizenzen/AICA.md), der volle Lizenztext in
[LICENSE](../LICENSE), Fremdkomponenten in [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md). Was bis 0.30.84 unter der
Apache-Lizenz 2.0 veröffentlicht wurde, bleibt unter dieser Lizenz. Wer Code beitragen möchte, öffnet bitte zuerst ein Issue.
