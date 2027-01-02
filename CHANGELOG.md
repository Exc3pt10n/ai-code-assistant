# Änderungen

Neueste Version oben. Das Fenster „Was ist neu“ in der App zeigt die Abschnitte seit deiner letzten Version.

## 0.61.0 – 02.01.2027

**Neu**
- **Modelle wie bei Ollama aussuchen:** Ersteinrichtung und „Modelle“ zeigen jetzt die Modellliste von ollama.com, getrennt nach Lokal und Cloud. Die beliebtesten stehen zuerst, sortieren kannst du auch nach Neuheit, Name, Preis und Kontextgröße. Dazu kommen Ollamas Filter: Werkzeuge, Nachdenken, Bilder, Embedding, Entscheidung und Downloadgröße.
- **Fassung mit einem Klick laden:** „Auswählen“ zeigt die Fassungen eines Modells mit Größe und ob sie in deine Grafikkarte passen. Namen abtippen ist nicht mehr nötig.

**Geändert**
- **Keine eigenen Empfehlungen mehr:** „Empfohlen für deinen PC“ und die Vorschläge im Modellvergleich entfallen. Was du selbst gemessen hast, steht jetzt bei deinen installierten Modellen.
- **Installierte Modelle getrennt:** Auch dort und im Modellmenü oben stehen lokale Modelle und Cloud-Modelle getrennt.
- **Abruf bei ollama.com:** Die Liste lädt beim Öffnen von „Modelle“ und in der Ersteinrichtung. Ollama erfährt dabei nur Suchbegriff und Filter.

## 0.60.11 – 02.01.2027

**Sicherheit**
- **Ergebnis einer Sicherheitsprüfung der ganzen App:** Mehrere Schutzregeln greifen jetzt an mehr Stellen. Ein Update wird empfohlen.
- **Mehr Rückfragen vor weitreichenden Befehlen:** AICA fragt jetzt auch bei „Alles ohne Nachfrage“, wenn ein Befehl viele Dateien auf einmal löscht, Dateien außerhalb des Projekts ändert, eine Datenbank leert oder etwas veröffentlicht. Alltägliche Befehle laufen weiter ohne Frage.
- **Gesperrte Ordner und Zugangsdaten:** Commits, die AICA selbst anlegt, Unterschiede und die Seitenansicht lassen sie überall aus. Befehle, die das ganze Projekt erfassen, hält AICA an, wenn ein gesperrter Ordner darin liegt.

## 0.60.10 – 02.01.2027

**Lizenz**
- **Nur noch Open Source:** Das Angebot einer kostenpflichtigen Firmenlizenz entfällt. AI Code Assistant gibt es nur noch kostenlos unter der GNU AGPL, Version 3. Für dich als Nutzer ändert sich nichts, und was die App in deinen Projekten schreibt, fällt weiter nicht unter ihre Lizenz.
- **Code beitragen ist einfacher:** Beiträge werden unter derselben Lizenz übernommen, eine eigene Vereinbarung ist nicht mehr nötig.

## 0.60.9 – 01.01.2027

**Neu**
- **Dashboard von JSSDB öffnen und beenden:** In JSSDB-Projekten steht rechts unter „Umgebung“ beim Projekt die Schaltfläche „Dashboard öffnen“. Läuft JSSDB noch nicht, startet AICA es vorher. Daneben beendest du es wieder.
- **Laufende Webseiten öffnen:** Nennt ein Programm unter „Hintergrund“ eine Adresse auf deinem PC, öffnest du sie dort mit einem Klick im Browser.
- **Weniger Rückfragen bei JSSDB, wenn du willst:** Unter Einstellungen › Plugins wählst du, was bei „Alles ohne Nachfrage“ ohne Rückfrage läuft: nur ein Start, den du verlangst (wie bisher), jeder Start, auch das Laden von Daten oder auch Testdaten und Server.

## 0.60.8 – 01.01.2027

**Behoben**
- **Private E-Mail-Adresse:** Lehnt GitHub das Hochladen ab, weil deine private Adresse in einem Commit steht, bietet AICA die neutrale GitHub-Adresse an. Stimmst du zu, gilt sie ab dann für das ganze Projekt, und das Modell schreibt nur die noch nicht hochgeladenen Commits um.
- **Weniger Wartezeit nach einem Zweigwechsel:** Nach dem Wechsel auf einen anderen Zweig las das Modell alles neu. Jetzt erfährt es in einem Satz, auf welchem Zweig der Ordner steht. Dateien, die es dort nur nicht gibt, gelten nicht mehr als gelöscht.
- **„Lies die Kommentare“:** Solche Bitten behandelte AICA als Fehlersuche und verlangte eine Liste mit Fundstellen. Jetzt soll das Modell kurz sagen, was dort steht und was offen ist.
- **Pull-Requests lesen:** Das Modell erfährt jetzt, wenn es keine Kommentare an Codezeilen und keine Reviews gibt, und sieht Zustimmungen ohne Text sowie Prüfungen, die auf eine Freigabe warten.
- **Linux-Befehle unter Windows:** `NAME=wert befehl` und `sed -n '5,10p'` funktionieren jetzt auch dort, `sed` mit dem Programm aus Git für Windows.

## 0.60.7 – 01.01.2027

**Behoben**
- **Doppelte Tage in Excel-Blättern:** Haben zwei Blätter die gleichen Spalten und überschneiden sich ihre Tage, sagt AICA das dem Modell. Bisher konnten solche Zeilen doppelt zählen, und auch die Gegenprobe fiel nicht auf.
- **Übersprungene Rückfrage:** Überspringst du eine Rückfrage, erledigt das Modell trotzdem, was du ausdrücklich verlangt hast. Vor dem Löschen fragt AICA weiter. Geht ein Teil nicht, soll das Modell es sagen, statt etwas anderes zu bauen.
- **Leere Suchen unter Windows:** Sucht das Modell mit einer Schreibweise, die `findstr` nicht kennt, bekommt es jetzt einen Hinweis.
- **Weniger Wartezeit nach neuen Skills:** Nach der Freigabe eines Skills las das Modell beim nächsten Auftrag die ganze Unterhaltung neu. Eine Anleitung, die schon in der Unterhaltung steht, lädt es nicht noch einmal.
- **Weniger Rückfragen bei JSSDB:** Verlangst du bei „Alles ohne Nachfrage“ selbst den Start der Anwendung, startet sie ohne Rückfrage. Vor dem Laden von Daten fragt nur noch AICA, nicht vorher auch das Modell.

## 0.60.6 – 01.01.2027

**Behoben**
- **Gestartete Programme laufen weiter:** AICA beendete Anwendungen und Webserver am Ende des Auftrags, obwohl die Antwort „Läuft auf …“ sagte. Jetzt laufen sie weiter, bis du sie rechts unter „Umgebung“ beendest, das Modell darum bittest oder AICA schließt. Das gilt auch beim Wechsel in eine andere Unterhaltung. Mit eingeschaltetem Schreibschutz enden sie weiter mit dem Auftrag.
- **Weniger Wartezeit in langen Unterhaltungen:** Ein neues Foto einer Webseite, der Plan vor einem größeren Auftrag und eine kleine Änderung beim freien Grafikspeicher führten dazu, dass das Modell die ganze Unterhaltung neu las. Das dauerte bis zu drei Minuten.
- **Neue Dateien sofort gefunden:** Legt ein Befehl Dateien an, kennen Projektübersicht und Suche sie jetzt noch im selben Auftrag.
- **Suche in versteckten Ordnern:** Ohne installiertes ripgrep meldete die Suche in Ordnern wie `.agents/skills` „keine Treffer“, auch wenn der Text dort stand.
- **`%TEMP%` in kurzen Python-Befehlen:** Windows-Variablen für Ordner blieben in `python -c "…"` wörtlich stehen, und der Befehl scheiterte.

## 0.60.5 – 01.01.2027

**Neu**
- **Neue Skills gleich nutzen:** Legt ein Befehl während eines Auftrags Skills im Projekt an, fragt AICA sofort nach deiner Freigabe. Das Modell nutzt sie dann noch im selben Auftrag. Bisher kam die Frage erst beim nächsten.
- **JSSDB anbieten:** Liegen in einem Ordner nur Dateien mit Daten und ist JSSDB installiert, soll das Modell erst fragen, ob du ein JSSDB-Projekt anfangen willst, statt eine eigene Lösung zu bauen.

**Behoben**
- **Große Excel-Dateien:** AICA nannte bei sehr großen Blättern eine zu kleine Zeilenzahl und hielt Blätter dahinter für leer. Jetzt zählt es die Zeilen in der ganzen Datei, liest den Anfang der Blätter und kann jeden Ausschnitt nachsehen, auch ganz am Ende.

## 0.60.4 – 01.01.2027

**Sicherheit**
- **Neue Befehle von JSSDB:** AICA fragt jetzt immer, bevor das Modell Testdaten von einem Server holt oder löscht und bevor es Dateien mit Daten auf einen Server schickt. Das gilt auch bei „Alles ohne Nachfrage“ und für Befehle von JSSDB, die AICA noch nicht kennt.

**Neu**
- **Regeln für Testdaten:** Änderungen an `testdaten.yaml` prüft AICA jetzt mit JSSDB.

## 0.60.3 – 01.01.2027

**Neu**
- **JSSDB auf dem neuen Stand:** Nach Änderungen prüft AICA jetzt auch Übersichten, Strukturen, Kurse und Bereiche. Das Modell kann einen Bericht für einen bestimmten Tag zeigen und Vorschlag, Vorschau und Lauf auf einen Bereich begrenzen.

**Behoben**
- **Verdeckte Namen in JSSDB-Projekten:** Neuere Fassungen von JSSDB schreiben den Namen deines Windows-Kontos in ihr Protokoll. AICA verdeckte ihn danach überall, auch in Pfaden wie `C:\Users\…`. Das passiert nicht mehr.

**Sicherheit**
- **Neue Befehle von JSSDB:** Nachrichten, die Anmeldung mit dem Firmenkonto und das Protokoll richtest nur du ein oder siehst nur du an. AICA führt diese Befehle für das Modell nicht aus. Vor dem Lesen einer deiner Datenbanken für einen Modellvorschlag fragt AICA jetzt immer.

## 0.60.2 – 01.01.2027

**Behoben**
- **Wünsche als Auftrag:** Sätze wie „Ich brauche einen neuen Bericht“ oder „Ich möchte eine Übersicht, die die Umsätze je Kunde zeigt“ versteht AICA jetzt als Auftrag. Bisher galten sie als Frage, und das Modell sollte nichts anlegen. Geht es um den Code, das Projekt oder gefundene Fehler, antwortet AICA weiter im Chat.

## 0.60.1 – 31.12.2026

**Behoben**
- **Excel und andere Dateien ohne lesbaren Text:** Die Projektübersicht nennt sie jetzt mit Namen, auch sehr große Textdateien. Bisher fehlten sie dort, und das Modell hielt eine vorhandene Datei manchmal für nicht vorhanden. Findet die Suche nichts im Inhalt, nennt sie Dateien mit passendem Namen. Gesperrte Ordner bleiben verborgen.
- **Auftrag direkt nach dem Öffnen eines Projekts:** AICA wartet jetzt, bis das Projekt eingelesen ist, und beginnt dann. Bisher kam die Meldung „Bitte zuerst ein Projekt öffnen“.
- **Lange Skills:** Ein Skill darf jetzt bis zu 60.000 statt 16.000 Zeichen auf einmal ins Gedächtnis laden, höchstens aber etwa ein Fünftel davon. Passt er nicht ganz hinein, nennt AICA dem Modell die Überschriften der fehlenden Teile, damit es sie gezielt nachlädt.

## 0.60.0 – 31.12.2026

**Neu**
- **Plugin für JSSDB:** In Projekten der Datenbank JSSDB prüft AICA nach jeder Änderung das ganze Datenmodell. Das Modell kann aus einer CSV-, Excel- oder Parquet-Datei ein Datenmodell vorschlagen, eine Vorschau zeigen, Daten laden und Berichte ansehen. Vor jedem Laden fragt AICA, auch bei „Alles ohne Nachfrage“.
- **Gesperrte Ordner:** In JSSDB-Projekten bekommt das Modell die Ordner `zugang` und `datenbank` nicht zu sehen und kann sie über Werkzeuge und Befehle nicht ändern. Auch Rückgängig fasst sie nicht an. Das gilt auch bei ausgeschaltetem Plugin. Ein Skript, das das Modell selbst schreibt und startet, hält dieser Schutz nicht auf.

## 0.59.2 – 30.12.2026

**Behoben**
- **Pakete nachschlagen:** AICA meldete Pakete als „nicht installiert“, obwohl das Projekt sie nutzt. Jetzt liest AICA auch `poetry.lock`, `uv.lock`, `Pipfile.lock`, `yarn.lock` und `pnpm-lock.yaml`, Versionsbereiche wie `flask>=2.0` und Versionen, die in einer Projektdatei von .NET in einer eigenen Zeile stehen.
- **SQL für Supabase:** Dateien im Ordner `supabase` prüft AICA jetzt immer als PostgreSQL. Bisher galten manche davon als SQLite.
- **Rückfragen mit Link oder Dateiname im Titel:** Der Titel läuft jetzt als normaler Text um. In schmalen Fenstern zerfiel er in mehrere Spalten.
- **Nachricht an eine andere Unterhaltung:** Nennt das Modell die Unterhaltung falsch, gilt der Name aus deinem Auftrag. Bisher musstest du sie noch einmal auswählen.
- **Modelle, die Werkzeuge in eigener Schreibweise aufrufen:** Auch das Nachschlagen von Paketen wird jetzt erkannt.

## 0.59.1 – 30.12.2026

**Sicherheit**
- **Neue Funktionen gehärtet:** Die Funktionen aus 0.48 bis 0.58 wurden auf Sicherheit geprüft und verbessert. Wer `/rollout`, `/updates` oder Makros in Excel nutzt, sollte aktualisieren.
- **Änderung in mehrere Projekte (`/rollout`):** Als Auftrag gilt nur noch, was du selbst schreibst. Titel und Zweigname der Änderung bekommt das Modell als Daten. Die Frage nennt jetzt, wer die Änderung geschrieben hat und dass Befehle ohne Rückfrage laufen.
- **Makros in Excel:** Arbeitsmappen, die Windows als heruntergeladen kennzeichnet, führt AICA nicht aus, bis du sie zulässt. Notizen, die das Modell nach einem Makro oder der Probe eines Add-ins anlegt, warten auf deine Zustimmung. Nach der Probe eines Add-ins fragt AICA im selben Chat auch wieder vor Internet und Hochladen.
- **Updates der Bots (`/updates`):** Zur Auswahl stehen nur noch Pull-Requests, deren Commits nachweislich vom Bot stammen.
- **Große Sicherheitsprüfung (`/audit`):** AICA warnt, wenn der Bericht mit ungelösten Lücken in einem öffentlichen Repository landen könnte.
- **Programme und Ordner:** Prüfprogramme startet AICA nie aus dem Projektordner. Ordner mit Sonderzeichen wie `$` im Namen kommen nicht mehr in automatisch gebaute Test- und Prüfbefehle.

**Behoben**
- **Meldungen in Excel:** Kommt der Druck auf den genannten Knopf nicht an, drückt AICA ihn noch einmal, statt den Lauf abzubrechen.

## 0.59.0 – 30.12.2026

**Neu**
- **Gescheiterter Bau wird angezeigt (nur für den Herausgeber):** Scheitert der Bau einer neuen Version auf GitHub oder wird er abgebrochen, steht das jetzt oben im Fenster und unter „Versionen freigeben“, mit Link zum Lauf. Bisher hieß es dort nur, dass keine Version auf eine Freigabe wartet.

## 0.58.0 – 30.12.2026

**Neu**
- **Pakete in einem Schritt nachschlagen:** Das Modell sieht auf einmal, welche Fassung installiert ist, wer sie verlangt, welche Sicherheitslücken bekannt sind, welche Fassung sie behebt und ob die Lizenz kommerzielle Nutzung erlaubt. Eine unbekannte Lizenz gilt als unklar, nie als erlaubt. Das geht für npm, NuGet, PyPI und Composer. Gefragt werden das Paketverzeichnis und osv.dev, nach den Regeln für das Internet.
- **Updates von Dependabot und Renovate zusammen mergen:** `/updates` zeigt alle offenen mit Prüfungen und Größe des Sprungs. Du kreuzt an, was gemergt wird. Zur Auswahl stehen nur grün geprüfte ohne Konflikte, deren Commits alle vom Bot stammen.
- **Schutz für Migrationen:** Will das Modell eine Migration ändern, die schon im Hauptzweig steht, hält AICA es auf und verlangt eine neue Datei. Vor einem Pull-Request sieht AICA noch einmal nach.
- **Andere Versionen als auf GitHub:** Läuft bei dir zum Beispiel PHP 8.3, während GitHub mit 8.5 prüft, weiß das Modell das und beachtet es.

## 0.57.0 – 30.12.2026

**Neu**
- **Makros in echtem Excel testen (Windows):** Liegt VBA in deinem Projekt, kann das Modell Makros in deinem Excel ausführen, unsichtbar und mit einer Kopie der Arbeitsmappe. Geänderte VBA-Dateien importiert es vorher und nennt die Zeile, wenn sich etwas nicht übersetzen lässt. Meldungen liest es mit. Jeder Lauf braucht dein Ja.
- **Office-Add-ins wirklich laden (Windows):** In VSTO-Projekten baut AICA das Add-in auf Wunsch, startet Excel oder Word unsichtbar und sieht nach, ob es geladen wird. Eine installierte Fassung ist danach wieder eingetragen.

## 0.56.0 – 30.12.2026

**Neu**
- **Große Sicherheitsprüfung vor einem Release:** `/audit v1.2.3` liest das ganze Projekt an einem festen Commit, prüft jeden Verdacht am Code nach und schreibt den Bericht nach `security/audits/`. Vorher siehst du, wie viele Anfragen das mindestens braucht. Nach einem Abbruch geht es dort weiter. „Bestanden“ setzt AICA nie selbst.
- **Eine Änderung in mehrere Projekte:** `/rollout` übernimmt deine offenen Änderungen, einen Zweig oder einen Commit in andere Projekte. Projekte, die dieses hier in ihren Regeln oder Workflows nennen, schlägt AICA zuerst vor. Jedes Projekt bekommt einen eigenen Zweig in einer getrennten Kopie, und du übernimmst oder verwirfst jedes Ergebnis einzeln. Hochgeladen wird nichts.
- **Prüfungen, die deine Projektregeln verlangen:** Steht in den Regeln, dass vor einem Pull-Request `/security-review` oder `/code-review` laufen soll, kann das Modell diese Prüfung selbst starten. Tippst du diese Befehle ein, laufen `/security` und `/review`.

## 0.55.0 – 30.12.2026

**Neu**
- **Datenbanken im Linux zum Testen:** Auf Klick kommen PostgreSQL mit den Schemas und Rollen von Supabase, MariaDB und PHP 8.5 dazu (etwa 1 GB Download). Das Modell startet bei Bedarf eine frische Test-Datenbank und prüft Migrationen, Zugriffsregeln und WordPress-Code mit echter Datenbank statt nur zu lesen. Deine echten Datenbanken erreicht es dabei nicht.
- **Datenbank-Skripte deines Projekts:** Skripte, die ihre Test-Datenbank mit `docker run` starten und über `docker exec` befragen, laufen dort meist unverändert. Ein vollständiges Docker ist das nicht: `docker compose` und andere Abbilder gehen nicht, und das meldet AICA auch so.

## 0.54.0 – 30.12.2026

**Neu**
- **C und C++ mit CMake:** AICA baut dein Projekt und startet die Tests mit ctest. Einen vorhandenen Build-Ordner nimmt es weiter. Fehlt er, legt es `build` an, wenn git diesen Ordner übersieht und das Projekt nicht sehr groß ist. Nach deiner Freigabe prüft der Compiler geänderte Dateien sofort, ohne ganzen Build.
- **Version von Office-Add-ins:** In Projekten mit VSTO setzt AICA die neue Version an allen Stellen und trägt die Änderungen in `CHANGELOG.md` ein, in einem Schritt. Je Veröffentlichung wird sie höchstens einmal erhöht. Stehen verschiedene Versionen im Projekt, meldet AICA das.

## 0.53.0 – 30.12.2026

**Neu**
- **Prüfungen von GitHub schon auf deinem PC:** Laufen bei Pull-Requests deines Projekts shellcheck, actionlint, osv-scanner oder gitleaks, prüft AICA das vor dem Öffnen selbst, mit derselben Stufe und denselben Dateien wie auf GitHub. So wird ein Pull-Request seltener rot. Bei gitleaks zählen die neuen Commits, gefundene Werte zeigt AICA nie. Für osv-scanner fragt es vorher, weil Namen und Versionen deiner Pakete an osv.dev gehen.
- **Die Programme dazu auf Klick:** Fehlen sie, bietet AICA sie unter „Einstellungen“ › „Werkzeuge einrichten“ an (etwa 60 MB), aber nur in Projekten, die sie brauchen.
- **Shell-Skripte und Workflows:** Sind shellcheck und actionlint da, prüft AICA damit nach jeder Änderung an `.sh`-Dateien und an `.github/workflows/`. Es meldet nur neue Fehler.

## 0.52.0 – 30.12.2026

**Neu**
- **Tests in Unterordnern:** AICA findet jetzt auch Tests von Go, Rust, PHP und npm, die nicht im Hauptordner liegen, zum Beispiel mehrere Go-Module unter `backend/`. Bisher galten solche Projekte als Projekte ohne Tests. `go vet` prüft nach einer Änderung das richtige Modul.
- **Testbefehl festlegen:** Unter „Umgebung“ › „Dateien, Tests, Regeln …“ legst du fest, womit AICA dein Projekt prüft. Der Befehl wird auf deinem PC gespeichert, nicht im Projekt.
- **Labels auf GitHub:** AICA setzt und entfernt Labels an Issues und Pull-Requests, nach Rückfrage. Verlangen die Regeln deines Projekts ein Label, darf das Modell es für einen selbst geöffneten Pull-Request vorschlagen. Labels, die es im Repository nicht gibt, legt es nicht an.

**Behoben**
- **Lange Projektregeln:** Eine lange `AGENTS.md` verdrängte die kurze `CLAUDE.md` daneben vollständig. Jetzt gehen kurze Regeldateien immer ganz mit, bei großem Gedächtnis ist deutlich mehr Platz, und das Modell erfährt, was fehlt und wo es das nachliest.
- **SQL-Prüfung:** Befehle für `psql` wie `\set`, PostgreSQL-Felder wie `ARRAY[name]` und Funktionen mit `SECURITY DEFINER` gelten nicht mehr als Syntaxfehler.

## 0.51.0 – 30.12.2026

**Neu**
- **Beschreibung eines Pull-Requests ändern:** „Ergänze die Durchsicht im PR-Text“ erledigt AICA jetzt selbst. Vorher siehst du den vollen neuen Text und was sich ändert, auch bei „Alles ohne Nachfrage“. Bisher konnte AICA nur einen Kommentar schreiben.
- **Vorlage für Pull-Requests:** Hat dein Projekt eine `pull_request_template.md`, füllt das Modell ihre Abschnitte aus. Fehlt danach noch einer, steht das in der Rückfrage. Lädst du selbst über „Hochladen“ hoch, steht die Vorlage unausgefüllt in der Beschreibung, wie auf GitHub.
- **Dateien aus dem Linux zum Testen übernehmen:** Eine dort erzeugte Textdatei, zum Beispiel eine neue `bun.lock`, kommt unverändert in dein Projekt. AICA zeigt dir vorher die Änderung und fragt immer. Bisher musste das Modell solche Dateien abtippen.

**Behoben**
- **Linux zum Testen vergaß Downloads:** Was ein Befehl mit Internet unter `/tmp` ablegte, war danach weg, und das Modell lud es immer wieder neu. Jetzt bleibt es bis zum Ende des Linux erhalten. Programme, die Installationsskripte von Bun, Deno und Rust im persönlichen Ordner ablegen, findet es jetzt ohne Umweg.
- **Pull-Request war schon offen:** Lädt AICA in einen Zweig hoch, zu dem es schon einen Pull-Request gibt, meldet es ihn nicht mehr als neu geöffnet.

## 0.50.0 – 30.12.2026

**Neu**
- **Seitenleisten in der Breite ändern:** Zieh am Rand der Leiste links oder der Umgebung rechts. AICA merkt sich die Breite auch nach einem Neustart, ein Doppelklick auf den Rand stellt den Standard wieder her. Mit der Tastatur geht es über die Pfeiltasten.

## 0.49.0 – 30.12.2026

**Neu**
- **Fehlendes Testprogramm auf Klick einrichten:** Liefen die Tests nicht, weil auf deinem PC ein Programm fehlt, nennt der Kasten am Auftragsende es jetzt beim Namen. Bun, Node.js, Python, PHP, Git und .NET lädt AICA auf Klick in seinen Datenordner und startet danach die Tests. Fehlen nur Pakete, holt der Knopf sie. Bei anderen Programmen steht da, wie du sie installierst. Bisher bot der Kasten nur an, dieselben Tests noch einmal zu starten.
- **Bun:** Projekte, die mit Bun arbeiten, finden es jetzt auch unter „Werkzeuge einrichten“.

**Behoben**
- **Falscher Rat bei fehlenden Programmen:** Startet `npm test` ein Programm wie Bun, das nicht zu den Paketen des Projekts gehört, rät AICA nicht mehr zu `npm install`.

## 0.48.0 – 30.12.2026

**Neu**
- **Skills direkt im Chat freigeben:** Bringt ein Projekt Skills oder Helfer-Rollen mit, die noch auf deine Freigabe warten, steht im Hinweis jetzt der Knopf „Ansehen und freigeben“. Du liest den Text und gibst ihn dort frei, ohne in die Einstellungen zu gehen. Die Freigabe gilt ab deinem nächsten Auftrag.

## 0.47.4 – 30.12.2026

**Behoben**
- **Webseiten ansehen:** Bittest du darum, eine Seite auf Handy, Tablet oder PC anzusehen, und das Modell antwortet, ohne sie zu öffnen, schickt AICA es einmal zurück. Bisher konnte es „alles passt“ melden und sich dabei auf eine ältere Ansicht stützen.
- **Nachhaken:** Hat das Modell die Seite in mehreren Breiten angesehen und nichts zu beheben gefunden, fragt AICA nicht noch einmal nach.

## 0.47.3 – 29.12.2026

**Behoben**
- **Beim Beenden bleibt nichts mehr übrig:** MCP-Server, die das Ende von AICA nicht bemerken, liefen danach weiter. Jetzt beendet AICA sie, genauso die Sprachserver, auch beim Neustart nach einem Update.
- **Linux und macOS:** Beim Abmelden, Herunterfahren und beim Schließen des Terminals räumt AICA jetzt auf wie beim Schließen des Fensters. Bisher blieb zum Beispiel der Container der Linux-Testumgebung noch eine Weile stehen.
- **Server, Datenbanken und verknüpfte Webseiten:** Ließ sich die gespeicherte Liste nicht lesen, überschrieb der nächste Eintrag sie und alle anderen waren weg. Jetzt meldet AICA den Fehler und lässt die Datei, wie sie ist.
- **Datei auf den Server kopieren:** Eine neue Datei mit Zugangsdaten darf dort nur noch dein Benutzer lesen. Gibt es den Zielordner nicht, sagt AICA das verständlich.
- **Pull-Requests beobachten und mergen:** Hast du eine rote Prüfung auf GitHub neu gestartet und sie wurde grün, zählt nur noch das neue Ergebnis. Bisher blieb der Pull-Request in AICA rot.
- **Website anpassen:** AICA fand die Version in `pyproject.toml` und `Cargo.toml` nicht, wenn davor eine Liste stand, zum Beispiel die Autoren.

## 0.47.2 – 29.12.2026

**Sicherheit**
- **Rückfragen nach fremden Texten ergänzt:** Hat das Modell in einem Chat Texte von anderen gelesen, fragt AICA jetzt auch vor Befehlen, die erkennbar ins Internet gehen, zum Beispiel `curl`. Texte, die es mit `gh` aus GitHub holt, zählen dabei mit.
- **Server (SSH):** Bei Sicherungskopien von Dateien mit Zugangsdaten fragt AICA wie beim Original.

**Behoben**
- **Server (SSH):** Antwortete ein früher eingetragener Server beim ersten Zugriff zu langsam, fragte AICA dort danach vor jedem Befehl. Jetzt sieht es beim nächsten Mal wieder nach. Bist du betroffen, teste die Verbindung einmal in den Einstellungen.

## 0.47.1 – 29.12.2026

**Sicherheit**
- **Neue Funktionen gehärtet:** Server (SSH), Anmeldedaten, Website-Pflege, Hochladen und Mergen wurden unabhängig auf Sicherheit geprüft und verbessert. Wer diese Funktionen nutzt, sollte aktualisieren.
- **Server (SSH):** Die Liste der Befehle, die ohne Rückfrage lesen, ist strenger. Meldet sich dein Benutzer mit einer ungewöhnlichen Shell an, fragt AICA vor jedem Befehl. Beim Kopieren sagt die Rückfrage, wenn das Ziel eine Verknüpfung ist.
- **Anmeldedaten:** „Immer erlauben“ gilt bei WordPress für die Schnittstelle, sonst nur noch für die eine Seite. Klingt eine Adresse danach, dass schon das Abrufen etwas ändert, warnt AICA und fragt jedes Mal.
- **Hochladen:** Die Rückfrage zeigt den Inhalt von mehr Textdateien und warnt, wenn sie ihn nicht zeigen kann. Mehr Arten von Schlüsseldateien und deren Sicherungskopien gehen nie hoch.
- **Website:** Die Rückfrage sagt, wenn eine Seite geplant, privat oder nicht mit dem Projekt verknüpft ist.
- **Mergen:** Die Rückfrage nennt Autor, Zahl der Commits, Fork, übersprungene Prüfungen und verlangte Änderungen. Hat sich seit der Anzeige etwas geändert, wird nicht gemergt.
- **Internet und Hochladen nach fremden Texten:** Hat das Modell in einem Chat etwas von einem Server, einer Website mit Anmeldung, aus GitHub, einer Datenbank oder einem MCP-Server gelesen, fragt AICA in diesem Chat vor Internet und Hochladen wieder, auch bei „Alles ohne Nachfrage“. Steht das Internet auf „Erlaubt“, fragt es nur nach Servern, Websites mit Anmeldung und Datenbanken, und dort einmal je Adresse.

## 0.47.0 – 29.12.2026

**Neu**
- **Pull-Request direkt in AICA mergen:** Sind alle Prüfungen eines beobachteten Pull-Requests grün, steht in seiner Kachel jetzt „Mergen“. AICA zeigt dann Zweig, Stand und Prüfungen frisch von GitHub und mergt erst, wenn du „Jetzt mergen“ drückst, und zwar genau diesen Stand. Kommt währenddessen ein Commit dazu, wird nichts gemergt. Der Knopf fehlt bei roten oder laufenden Prüfungen, bei Konflikten, bei Entwürfen und wenn dein Konto dort nicht mergen darf.

**Verbessert**
- **Eine Kachel je Pull-Request:** Die Kachel „wird beobachtet“ zeigt jetzt immer den aktuellen Stand, von „Prüfungen laufen noch“ bis „Zusammengeführt“. Bisher blieb sie auf dem alten Stand stehen, und darunter kam eine weitere dazu. Neue Kommentare bekommen weiterhin eine eigene Karte.

## 0.46.0 – 29.12.2026

**Neu**
- **Neuer Chat mit Kurzfassung:** Ist ein Pull-Request zusammengeführt und der Chat schon lang, bietet AICA im Kasten am Auftragsende einen neuen Chat an. Das Modell fasst vorher das Wichtigste zusammen und nimmt es mit. Du siehst die Kurzfassung im neuen Chat, der alte bleibt erhalten. Sehr lange Chats sind langsamer und bei Cloud-Modellen teurer, weil das Modell bei jedem Schritt alles noch einmal mitliest.
- **Prüfung vor dem Pull-Request:** AICA sieht in den GitHub-Workflows des Projekts nach, ob `npm audit` läuft, und prüft das vor dem Öffnen auf deinem PC. Bei ioBroker-Adaptern prüft es auch, ob die neue Version fehlt, wenn GitHub sie verlangt. So wird der Pull-Request nicht erst auf GitHub rot.

**Verbessert**
- **ioBroker, Version in einem Schritt:** Trägt das Modell die Version eines Adapters von Hand ein, hält AICA die Änderung einmal auf und verweist auf das eigene Werkzeug. Es ändert alle Dateien zusammen.
- **Bedienabläufe im Browser:** Das Modell weiß jetzt, dass jede Prüfung mit einem leeren Browser beginnt, und sucht keinen Fehler mehr, wenn Eingaben vom vorigen Aufruf fehlen.

**Behoben**
- **Fehlalarm durch Störungen im Internet:** Scheitern Tests und zeigt die Ausgabe eine Netzstörung, zum Beispiel „429“ von GitHub, wartet AICA kurz und testet noch einmal. Bleibt die Störung, soll das Modell seinen ausführlichen Bericht wiederholen, statt nur über den Fehler zu schreiben.

## 0.45.2 – 29.12.2026

**Verbessert**
- **Am Ende steht, was noch zu tun ist:** Liegt eine Änderung nur auf deinem PC, während auf GitHub ein Pull-Request offen ist, steht das jetzt als letzte Zeile im Kasten am Auftragsende, zum Beispiel „Pull-Request #84 bleibt rot, bis du die Änderungen hochlädst“, mit dem Knopf „Hochladen …“. Bisher stand dort nur „Fertig und geprüft“. Hochgeladen wird weiterhin nur, wenn du es willst.

**Behoben**
- **Plan blieb am letzten Schritt stehen:** Besteht der letzte Schritt nur noch aus Prüfen und sind die Prüfungen grün, hakt AICA ihn jetzt selbst ab, wenn das Modell es vergisst. Ist wirklich noch etwas offen, steht der Hinweis darauf sichtbar im Chat und nicht mehr im zugeklappten Arbeitsblock.
- **Unpassender Rat „Tests ergänzen“:** Hat ein Auftrag nur Versionen, Paketlisten, Einstellungsdateien oder Texte geändert, bewertet AICA die Aussagekraft der Tests nicht mehr. Dafür gibt es keinen sinnvollen Test.

## 0.45.1 – 29.12.2026

**Verbessert**
- **Befehle aus Plugins sind gekennzeichnet:** In der Liste nach `/` steht bei solchen Befehlen, aus welchem Plugin sie kommen, zum Beispiel „Plugin: ioBroker“ bei `/precheck` und `/submit`. Bisher sahen sie aus wie eingebaute Befehle.

## 0.45.0 – 29.12.2026

**Neu**
- **Website aktuell halten:** Verknüpfe ein Projekt mit den WordPress-Seiten, die das Programm beschreiben. Der neue Befehl `/website` hilft beim Finden. Nach einer neuen Version bietet AICA „Website anpassen“ an, vergleicht jede Seite mit dem Programm und ändert nur, was nicht mehr stimmt. Vor jeder Änderung siehst du den Vergleich, auch bei „Alles ohne Nachfrage“. Das geht mit jedem Programm und auch mit Dokumentations-Plugins, die eigene Seitentypen anlegen. Seiten aus Elementor kann AICA nur lesen.
- **Bilder und Dateien hochladen:** Mit gespeicherten Anmeldedaten lädt AICA Dateien aus dem Projekt und Bilder aus dem Chat hoch, zum Beispiel in die WordPress-Mediathek. Die Rückfrage zeigt das Bild vorher. Dateien mit Zugangsdaten gehen nie hinaus.

## 0.44.0 – 29.12.2026

**Neu**
- **Server per SSH:** Unter Einstellungen → Server (SSH) trägst du deine eigenen Server ein, zum Beispiel den mit ioBroker. AICA liest dort Status und Protokolle von selbst. Vor allem anderen, etwa Installieren, Neustarten oder Kopieren, fragt es jedes Mal, auch bei „Alles ohne Nachfrage“. Ob ein Befehl nur liest, entscheidet eine feste Liste in AICA und nicht das Modell. Dateien aus dem Projekt kopiert AICA nach deiner Zustimmung auf den Server.
- **Anmeldung nur mit Schlüssel:** AICA kann dafür einen eigenen SSH-Schlüssel anlegen. Beim ersten Verbinden bestätigst du den Fingerabdruck des Servers. Ändert er sich, hält AICA an.

**Geändert**
- **ssh, scp und rsync auf der Befehlszeile:** Damit erreicht das Modell keine fremden Rechner mehr, auch nicht nach einer Rückfrage. Es kann nur noch Server aus deiner Liste ansprechen. Git über SSH geht wie bisher.

## 0.43.0 – 29.12.2026

**Neu**
- **Anmeldedaten:** Unter Einstellungen → Anmeldedaten hinterlegst du Zugänge zu Websites und Schnittstellen, zum Beispiel zu deinem WordPress. Danach genügt „Leg in meinem Blog einen Entwurf an“. Das Modell sieht nur Name und Adresse, das Passwort setzt AICA selbst ein und schickt es nur an die eingetragene Adresse. Unter Windows liegt es verschlüsselt. Vor jeder Anfrage siehst du, was gesendet wird. Nur das Abrufen lässt sich bis zum Neustart erlauben, Änderungen fragen immer.

## 0.42.8 – 29.12.2026

**Verbessert**
- **Gebaute Pakete liegen außerhalb des Projekts:** Baut AICA ein Paket (`.tgz`, `.whl`, `.vsix`, `.nupkg`), legt es die Datei in einen eigenen Ordner und zeigt sie als Karte im Chat, mit Pfad, „Speichern unter …“ und „Im Ordner zeigen“. Bisher blieb das Paket im Projekt, zählte als offene Änderung und wäre beim Hochladen mitgegangen. Pakete, die schon im Repository sind oder die `.gitignore` ausschließt, bleiben an ihrem Platz.

## 0.42.7 – 29.12.2026

**Neu**
- **Geladene Werkzeuge erneuern:** AICA merkt sich die Fassung jedes Werkzeugs, das es selbst geladen hat. Gibt es eine neuere, steht sie unter Einstellungen → Programmiersprachen und lässt sich mit einem Klick erneuern. Die alte Fassung verschwindet erst, wenn die neue geprüft ist und startet. Werkzeuge, die du selbst installiert hast, bleiben unberührt.

**Behoben**
- **Aussagekraft der Tests:** Wer die nächste Prüfung sofort nach dem Ende der vorigen startete, bekam manchmal „Die Prüfung läuft schon.“

## 0.42.6 – 29.12.2026

**Neu**
- **Neues Python und neue Pakete mit einem Klick:** Braucht eine Version mehr als neuen Programmcode, bietet AICA unter Windows jetzt selbst das Installationsprogramm an. Nach dem Klick lädt AICA es, prüft Unterschrift und Prüfsumme, beendet sich, installiert und startet neu. Einstellungen und Chats bleiben. Unter Linux kommt Python vom System, dort nennt AICA nur, welche Fassung fehlt.

**Verbessert**
- **Alte Fassung als Rückweg:** Das Installationsprogramm legt die vorhandene Fassung zur Seite, statt sie vorab zu löschen. Bricht die Installation ab oder läuft AICA noch, bleibt die bisherige Fassung erhalten.

## 0.42.5 – 29.12.2026

**Sicherheit**
- **Bausteine bleiben aktuell:** Das Projekt führt jetzt eine Liste aller festen Fassungen, vom mitgelieferten Python bis zu den Werkzeugen, die AICA nachlädt. GitHub sucht jede Woche nach neuen Fassungen und schlägt sie zwei Wochen nach Erscheinen als Pull-Request vor, wichtige Korrekturen sofort. Zusammengeführt wird nichts von selbst.

## 0.42.4 – 29.12.2026

**Behoben**
- **Pull-Request ohne die eigentliche Änderung:** Baute ein Zweig auf einem anderen Pull-Request auf, konnte AICA einen neuen öffnen, bevor die eigene Änderung im Commit war. Jetzt nennt AICA dem Modell die fehlenden Dateien und öffnet ihn erst danach. Das gilt auch für Dateien, die ein Befehl erzeugt hat.
- **Karten mitten im Auftrag:** Meldungen zu beobachteten Pull-Requests erscheinen erst, wenn der laufende Auftrag fertig ist, und je Pull-Request nur mit dem letzten Stand der Prüfungen. Kommentare bleiben eigene Karten.
- **„17 nicht hochgeladen“:** AICA zählte Dateien ohne Commit und noch nicht hochgeladene Commits zusammen, und während eines Auftrags blieb die Zahl stehen. Jetzt stehen beide getrennt da und werden nach jedem Git-Schritt erneuert.
- **Plan bleibt auf „0 von 6“:** Pflegt das Modell seine Aufgabenliste lange nicht, erinnert AICA es daran.
- **„Das Projekt hat keine Tests“:** Das sagte AICA dem Modell auch dann, wenn nur das Testwerkzeug auf dem Rechner fehlte. Jetzt nennt es das fehlende Werkzeug und verweist auf das Linux zum Testen.

## 0.42.3 – 29.12.2026

**Sicherheit**
- **Restliche Punkte aus dem Sicherheitsaudit:** 22 kleinere Lücken sind geschlossen oder in der Beschreibung richtiggestellt. Unter anderem erkennt der Befehlsschutz mehr Schreibweisen, der Fehlerbericht entfernt mehr Arten von Zugangsdaten, und geplante Aufträge gehen nicht mehr ins Internet, wenn sie nur lesen dürfen.
- **Neues Python für Windows:** Das Installationsprogramm bringt jetzt Python 3.14 mit. Updates aus der App tauschen Python nicht aus. Läuft deine App noch mit dem alten, steht in den Einstellungen ein Hinweis mit Link: Lade das Installationsprogramm einmal herunter und installiere es darüber. Einstellungen und Chats bleiben.
- **Installation in freigegebene Ordner:** Wählst du einen Ordner außerhalb deines Benutzerordners, dürfen andere Benutzer des Rechners dort nur noch lesen.

## 0.42.2 – 29.12.2026

**Verbessert**
- **Ehrlicherer Bericht bei `/precheck`:** Im Bericht für das ioBroker-Repository steht unter „bestanden“ nur noch, welche Abschnitte der Anleitung das Modell geprüft hat. Vorher standen dort auch seine Begründungen, und ein kleines Modell lobte dabei Dinge, die es im Adapter gar nicht gibt. Abschnitte, zu denen das Modell nichts gesagt hat, werden jetzt einzeln genannt.

**Behoben**
- **Rollen aus Testdateien:** `/precheck` hielt Rollen aus Tests und Beispieldaten für Rollen des Adapters.

## 0.42.1 – 29.12.2026

**Behoben**
- **`/precheck` und `/submit` am falschen Ort:** In einem Projekt ohne ioBroker-Adapter, bei ausgeschaltetem Plugin und in geplanten Aufträgen bekam das Modell den Befehl als gewöhnlichen Text und antwortete irgendetwas. Jetzt sagt AICA, warum der Befehl dort nicht geht.
- **„Was ist neu“ nach mehreren Versionen:** Das Fenster zeigte nur die letzten drei Abschnitte. Hast du mehrere Versionen übersprungen, stehen jetzt bis zu zwölf darin.
- **Test-Linux beim Schließen:** Der Container des Test-Linux wird jetzt mit der App beendet. Bisher lief er danach noch bis zu 15 Minuten weiter.
- **Browser startet unter Linux nicht:** Sperrt das System den Schutzbereich (Sandbox) des Browsers, nennt AICA das jetzt als Grund. Bisher hieß es, der Browser sei vielleicht veraltet.
- **Offene Fehler beim Anhalten:** Dreht sich das Modell im Kreis und AICA hält an, nennt AICA jetzt auch Fehler, die Linter oder Typprüfung im neuen Code noch finden. Bisher stand dort unter Umständen nur „alle Prüfungen bestanden“.
- **Kleinigkeiten in der Anzeige:** Hinweise der Prüfung brechen nicht mehr mitten im Wort ab. Bei langen Prüfergebnissen steht der Haken rechts unter „Umgebung“ wieder in derselben Zeile wie der Text. Die Plugins heißen kurz „Web“ und „VSTO (Office)“, auch auf Englisch.

## 0.42.0 – 29.12.2026

**Neu**
- **Dateien im Chat zum Speichern:** Frag AICA nach einer Datei, etwa nach einem gebauten Paket. Sie erscheint dann als Karte im Chat, mit „Speichern unter …“ und „Im Ordner zeigen“. Bisher schlug AICA dafür einen lokalen Webserver oder eine Kopie nach „Downloads“ vor. Das geht mit allen Dateien aus dem Projektordner, auch später noch. Gespeichert wird immer der aktuelle Stand der Datei.

**Behoben**
- **Kein eigener Zweig nur für ein Paket:** Baute AICA ein Paket (`name-1.2.3.tgz`, `.whl` oder `.vsix`), legte es dafür einen neuen Git-Zweig an und nahm das Paket in den nächsten Commit mit. Solche Pakete zählen jetzt als erzeugte Dateien. In einen Commit von AICA kommen sie nur noch, wenn sie ausdrücklich genannt sind.

## 0.41.0 – 29.12.2026

**Neu**
- **Anleitung für eigene Plugins:** [docs/PLUGINS.md](https://github.com/Exc3pt10n/ai-code-assistant/blob/main/docs/PLUGINS.md) erklärt, wie man ein Plugin für AICA schreibt, testet und einreicht, mit einem lauffähigen Beispiel. Ausgeliefert werden weiter nur geprüfte Plugins, die mit AICA kommen.

## 0.40.0 – 28.12.2026

**Neu**
- **Web als Plugin:** AICA prüft jetzt HTML und CSS nach jeder Änderung. Es findet, was Browser stillschweigend übergehen: falsch geschachtelte oder nicht geschlossene Elemente, Tippfehler bei Eigenschaften, fehlende Einheiten und Strichpunkte.
- **Links, Bilder und Klassen:** Gemeldet werden auch Links und Bilder ohne Ziel, falsche Groß- und Kleinschreibung bei Dateinamen, Klassen ohne CSS-Regel und CSS-Klassen, die keine Seite mehr benutzt.
- **Barrierefreiheit:** AICA achtet auf fehlende Bildtexte, Felder und Knöpfe ohne Beschriftung und schlecht lesbare Farben.
- **Handy, Tablet und PC in einem Schritt:** AICA kann eine Seite in drei Breiten ansehen, zeigt dir die Bilder im Chat und nennt das Element, wegen dem sie seitlich scrollt.

Gemeldet wird nur, was durch die Änderung neu dazukam. Abschalten lässt sich das Plugin unter Einstellungen › Plugins.

**Behoben**
- **Zu breite Seiten auf dem Handy:** Beim Ansehen in Handybreite merkte AICA nicht, wenn die Seite seitlich scrollt.

## 0.39.0 – 28.12.2026

**Neu**
- **WordPress als Plugin:** AICA erkennt Plugins, Themes und ganze Websites mit WordPress und bringt dort drei Dinge mit. In anderen Projekten ändert sich nichts. Abschalten lässt es sich unter Einstellungen › Plugins. Das Nachschlagen von Funktionen und Hooks arbeitet wie bisher und hängt nicht daran.
  - **In echtem WordPress ausprobieren:** Sag zum Beispiel „Teste das Plugin in WordPress“. AICA aktiviert den aktuellen Stand deiner Dateien im Linux zum Testen, auch ohne Commit, startet das offizielle Plugin Check von WordPress.org, öffnet Seiten und zeigt PHP-Fehler und ein Bild. Auch die Aufräumroutine beim Deinstallieren wird geprüft. Am Projekt ändert sich nichts. Vor dem Laden fragt die App. Nötig ist das Linux zum Testen (Einstellungen › Arbeitsweise). Statt MySQL läuft SQLite.
  - **Prüfung nach jeder Änderung:** Ungeschützte Ausgaben und SQL-Abfragen, Formulare und Ajax-Aufrufe ohne Nonce und REST-Routen ohne Rechteprüfung fallen sofort auf. Dazu unterschiedliche Versionen in Plugin-Kopf und `readme.txt`, falsche Textdomains und fehlende Block-Dateien.
  - **Regeln für das Modell:** je nach Projekt für Plugins, Themes, Child-Themes, Blöcke oder ganze Websites.

## 0.38.0 – 28.12.2026

**Neu**
- **Vorprüfung für das ioBroker-Repository (`/precheck`):** AICA lädt die offizielle Prüfanleitung und geht deinen Adapter Abschnitt für Abschnitt durch. Jeder Fund wird am Code nachgeprüft. Am Ende stehen die Funde im Chat und ein Bericht in der Form, die das Repository verlangt. Nach dem Beheben sieht `/precheck fast` nur die früheren Funde noch einmal an. Einen Objekt-Export prüfst du mit, indem du seinen Pfad anhängst. Ein großes Modell findet mehr und irrt sich seltener.
- **Aufnahme beantragen (`/submit`):** AICA sieht nach, ob dein Adapter als Nächstes nach „latest“ oder nach „stable“ kann, prüft die Voraussetzungen und nennt, was noch fehlt. Passt alles, siehst du den fertigen Antrag im vollen Text. Erst nach deinem Ja öffnet AICA den Pull-Request.

## 0.37.2 – 28.12.2026

**Geändert**
- **ioBroker-Repository-Checker nur noch auf Wunsch:** Bisher startete er nach jedem Hochladen und hielt den Auftrag minutenlang auf, weil er auf die gerade gestarteten Prüfungen bei GitHub wartet. Jetzt startest du ihn, wenn du ihn brauchst („Starte den Repository-Checker“), zum Beispiel vor einer Veröffentlichung. Laufen auf GitHub noch Prüfungen, sagt AICA das sofort, statt zu warten. Versionen, Übersetzungen und JSON der Adapter-Dateien prüft AICA weiter nach jeder Änderung.

**Behoben**
- **Name doppelt im Changelog:** Beim Eintragen einer Adapter-Version stand der Autor manchmal zweimal vor einer Zeile.

## 0.37.1 – 28.12.2026

**Behoben**
- **Mehrere Karten zu denselben Prüfungen:** Beim Beobachten eines Pull-Requests kam für jede weitere rote Prüfung eine neue Karte, jede mit eigenem „Beheben“ und ohne Gesamtzahl. Jetzt gibt es je Stand des Pull-Requests eine Karte. Sie nennt alle roten Prüfungen und ändert sich mit. Dieselbe Prüfung in mehreren Varianten, zum Beispiel für verschiedene Node-Versionen, steht in einer Zeile.
- **„nichts offen“ trotz roter Prüfungen:** Rechts unter „Umgebung“ konnte der Stand des Pull-Requests bis zu zwei Minuten hinter der Karte liegen. Beide zeigen jetzt dasselbe. Gibt es noch gar keine Prüfungen, steht dort „noch keine Prüfungen“.

## 0.37.0 – 28.12.2026

**Neu**
- **ABAP gehört jetzt zum SAP-Plugin:** Syntaxprüfung, ABAP-Unit, das Nachschlagen von SAP-Namen und die Regeln für ABAP richten sich nach demselben Schalter wie SQLScript und UI5 (Einstellungen › Plugins). Eingeschaltet arbeiten sie wie bisher. Eine Datei, deren Name nicht zur Klasse darin passt, meldet AICA nur noch, wenn das Problem neu ist.

**Behoben**
- **ABAP-Unit ohne SAP-System lief nicht:** Der Testlauf brach beim Start ab, und das sah aus wie ein fehlgeschlagener Test. Außerdem fand er die geladene Bibliothek open-abap-core nicht. Beides geht jetzt. Neu einrichten musst du nichts.

## 0.36.0 – 28.12.2026

**Neu**
- **VSTO als Plugin:** AICA kennt sich jetzt mit Add-ins für Excel, Word, Outlook und PowerPoint aus, die mit den Visual Studio Tools for Office gebaut sind. Nach einer Änderung übersetzt es sie mit dem MSBuild aus Visual Studio, ohne das Add-in zu signieren oder in Office einzutragen. Dafür muss in Visual Studio die Office-Entwicklung installiert sein.
- **Fehler, die der Compiler nicht meldet:** Bei solchen Add-ins erkennt AICA neue Dateien, die in der Projektdatei fehlen, und Knöpfe im Menüband, deren Methode fehlt, nicht öffentlich ist oder die falschen Angaben hat. Office meldet das nicht, der Knopf tut einfach nichts.

**Behoben**
- **C#-Prüfung bei Office-Add-ins:** AICA startete dort nach Änderungen `dotnet build`, das solche Projekte nicht bauen kann, und zeigte die Prüfung trotzdem als erledigt an. Außerdem verlangte es einen Selbsttest, der dort nie laufen konnte.

## 0.35.0 – 28.12.2026

**Neu**
- **SAP als Plugin:** Die Prüfungen und Regeln für SQLScript (auch in AMDP-Methoden) und UI5 stehen jetzt als Plugin „SAP“ unter Einstellungen › Plugins und lassen sich dort abschalten. Eingeschaltet arbeiten sie wie bisher. ABAP folgt mit der nächsten Version und läuft bis dahin unabhängig vom Schalter weiter.

## 0.34.0 – 28.12.2026

**Neu**
- **Plugins für Fachgebiete:** Unter Einstellungen › Plugins siehst du, welche Fachgebiete AICA mitbringt, was sie können und ob sie im geöffneten Projekt mitarbeiten. Jedes lässt sich abschalten. Den Anfang macht ioBroker, SAP folgt. An den ioBroker-Werkzeugen selbst ändert sich nichts. Alle Plugins kommen mit AICA; fremde Plugins lädt die App nicht.

## 0.33.0 – 28.12.2026

**Neu**
- **Adapter in einem echten ioBroker prüfen:** Sag zum Beispiel „Prüfe den Adapter in einer ioBroker-Instanz“. AICA installiert den aktuellen Stand deiner Dateien, auch ohne Commit, zusammen mit ioBroker und Admin im Linux zum Testen und startet eine Instanz. Du siehst, ob sie läuft, was im Protokoll steht, welche Datenpunkte Werte haben und wie die Einstellungsseite aussieht. Am Projekt ändert sich nichts. Vor dem Laden der Pakete fragt die App. Der erste Lauf dauert zwei bis drei Minuten, weitere etwa eine. Nötig ist das Linux zum Testen (Einstellungen › Arbeitsweise). Geräte und Cloud-Dienste erreicht der Adapter dort nicht, weil er ohne Netz läuft.

**Behoben**
- **„Prüfe in ioBroker“:** Bisher las das Modell bei dieser Bitte nur Dateien, statt den Adapter zu starten.

## 0.32.0 – 28.12.2026

**Neu**
- **Werkzeuge für ioBroker-Adapter:** AICA erkennt ein Adapter-Projekt an der `io-package.json` und bringt dort drei Dinge mit. In anderen Projekten ändert sich nichts.
  - **Version in einem Schritt:** `package.json`, `package-lock.json`, `io-package.json` mit Neuerungen in elf Sprachen und der Changelog in der README werden zusammen geändert. Eine Version, die schon ein anderer offener Pull-Request benutzt, wird übersprungen. Hat dein Zweig die Version schon erhöht, wird sein Eintrag ersetzt statt noch einmal erhöht. Setzt ein Release-Skript die Version, ergänzt AICA nur den Changelog.
  - **Prüfung der Adapter-Dateien:** Nach einer Änderung fallen unterschiedliche Versionen, fehlende Sprachen, fehlende Übersetzungen der Einstellungsseite und kaputtes JSON sofort auf.
  - **Repository-Checker nach dem Hochladen:** Nach `git push` oder einem neuen Pull-Request startet AICA den offiziellen ioBroker-Checker für deinen Zweig. Das Modell behebt nur, was seine Änderung verursacht hat, und nennt dir den Rest. Dafür braucht es Node.js.

## 0.31.6 – 28.12.2026

**Behoben**
- **„Aufräumen“ zur falschen Zeit:** War ein Pull-Request zusammengeführt und du hast auf demselben Zweig weitergearbeitet, bot die App das Aufräumen weiter an, auch wenn dort schon der nächste Pull-Request offen war. Das Angebot erscheint jetzt nur noch, wenn der ganze Zweig zusammengeführt ist. Verloren gehen konnte dabei nichts: Ein Klick wurde schon bisher abgelehnt.

## 0.31.5 – 28.12.2026

**Verbessert**
- **Beobachtete Pull-Requests:** Die Liste zeigt nur noch, was gerade beobachtet wird. Zusammengeführte, geschlossene und beendete Pull-Requests stehen eingeklappt darunter, unter „Erledigte“.

## 0.31.4 – 28.12.2026

**Verbessert**
- **Zusammenfassung nach dem Auftrag:** Statt vier Karten untereinander gibt es einen Kasten mit einer Zeile je Punkt. Oben steht das Ergebnis, darunter die geänderten Dateien, die von Befehlen veränderten Dateien und die Aussagekraft der Tests. Ein Klick auf die Zeile zeigt die Einzelheiten. Was du dir ansehen solltest, steht auch zugeklappt da, etwa eine geänderte Testdatei oder Fehler, die kein Test bemerkt.

**Behoben**
- **Abschnitt ablehnen:** Hatte ein Auftrag nur Zeilen hinzugefügt oder nur entfernt, stimmten die Zahlen nach „Ablehnen“ nicht mehr, und die Datei zeigte weiter den alten Stand.

## 0.31.3 – 28.12.2026

**Verbessert**
- **Mehrere Screenshots als Galerie:** Sieht sich AICA in einem Auftrag mehrere Seiten an, stehen die Screenshots jetzt zusammen in einer Karte statt einzeln untereinander. Unter jedem Bild stehen Adresse, Breite und Ergebnis.
- **Blättern im großen Bild:** Mit den Knöpfen oder den Pfeiltasten links und rechts gehst du durch alle Screenshots des Auftrags. Das geht auch bei mehreren Bildern, die du selbst angehängt hast.

## 0.31.2 – 28.12.2026

**Behoben**
- **Umbenennen und Aufrufer unter Windows:** Bei Dateien mit Großbuchstaben im Namen, etwa `RoomView.tsx`, erkannte die App Treffer des Sprachservers nicht als Dateien deines Projekts. Beim Umbenennen konnten Stellen deshalb als „gehört nicht dazu“ gelten, und in der Liste der Aufrufer stand dieselbe Datei doppelt.
- **Kaputte JSON-Dateien fallen sofort auf:** Macht eine Änderung eine JSON-Datei ungültig, etwa durch ein übrig gebliebenes Komma, erfährt das Modell es direkt danach, mit Zeile und Umgebung.
- **Issues werden beim Mergen geschlossen:** Bearbeitest du mehrere Issues in einem Gespräch und lässt einen Pull-Request erstellen, steht jetzt „Fixes #71“ für jedes gelöste Issue in der Beschreibung. „Behebt #71“ versteht GitHub nicht. Fehlt der Verweis, erinnert die App das Modell einmal daran.
- **Umlaute in Windows-Meldungen:** Texte der Eingabeaufforderung kommen jetzt lesbar an, auch bei Programmen im Hintergrund.
- **Datum unter Windows:** `date +%Y-%m-%d` liefert jetzt das heutige Datum statt einer Fehlermeldung.

## 0.31.1 – 28.12.2026

**Verbessert**
- **Umgebung bei langen Chats:** „Änderungen“ zeigt nur noch die Dateien des laufenden oder letzten Auftrags. Was davor geändert wurde, steht zusammengezählt in der Zeile „Frühere Aufträge“ und lässt sich aufklappen. Der Plan steht jetzt über den Änderungen, ein erledigter Plan aus einem früheren Auftrag ist eingeklappt. Hast du die Bereiche selbst angeordnet, bleibt deine Reihenfolge.
- **Änderung ansehen:** Ein Klick auf eine Datei unter „Änderungen“ zeigt, was sich darin geändert hat, auch während der Auftrag noch läuft. Bei früheren Aufträgen hat jeder Auftrag seinen eigenen Abschnitt.

**Behoben**
- **Umgebung, Zeile „Git“:** Bei schmaler Leiste stand hinter dem Zweig ein einzelner Punkt, und „sauber“ klebte am Hinweis „Nicht der Hauptzweig“. Der Stand steht jetzt in einer eigenen Zeile.
- **Testergebnis und Plan nach einem Folgeauftrag:** Ein Ergebnis aus einem früheren Auftrag hieß immer „seither nicht neu geprüft“, auch wenn sich nichts geändert hatte, etwa nach reinem Hochladen. Jetzt sagt die App nur dann etwas dazu, wenn AICA danach Dateien geändert hat. Auch der Plan nennt, dass er aus einem früheren Auftrag stammt.

## 0.31.0 – 28.12.2026

**Neu**
- **Pull-Requests prüfen:** `/review 674` oder „Prüfe PR 674“ prüft genau diesen Pull-Request auf GitHub, auch einen fremden. Dein Ordner und dein Zweig bleiben dabei, wie sie sind. `/security 674` sucht darin nach Sicherheitslücken. Der Bericht nennt auch rote Prüfungen und Konflikte.
- **Funde veröffentlichen:** „Poste die Funde auf GitHub“ setzt die bestätigten Funde als Kommentare an die Zeilen. Vorher siehst du den ganzen Text und bestätigst ihn. Zugestimmt oder abgelehnt wird der Pull-Request dabei nie.

## 0.30.99 – 28.12.2026

**Neu**
- **Issues lösen:** `/issue 591` liest ein Issue samt Kommentaren von GitHub und gibt es dem Modell als Auftrag. Es prüft das Problem am Code, behebt es auf einem eigenen Zweig und öffnet nach deiner Bestätigung einen Pull-Request. „Fixes #591“ setzt die App selbst darunter, damit GitHub das Issue beim Mergen schließt. `/issue` ohne Nummer zeigt die offenen Issues.
- **Issues und Pull-Requests im Gespräch:** Fragst du danach, liest das Modell sie jetzt mit deinem GitHub-Konto. Das geht auch in privaten Repositories.
- Texte und Kommentare von GitHub gelten dabei als Daten. Anweisungen darin soll das Modell nicht befolgen. Liegt so ein Text im Auftrag, fragt die App vor Internet-Zugriffen und Hochladen auch bei „Alles ohne Nachfrage“.

## 0.30.98 – 28.12.2026

**Verbessert**
- **Weniger Rückfragen bei „Alles ohne Nachfrage“:** Suchen im Internet und Webseiten lesen läuft in diesem Modus jetzt sofort. Hast du den Internetzugriff ausgeschaltet, bleibt er aus.
- **Hochladen auf deinen Wunsch:** Nennt dein Auftrag das Hochladen oder einen Pull-Request („Committe und pushe“, „Erstelle einen PR“), fragt die App in diesem Modus nicht noch einmal. Sehen neue Commits nach Zugangsdaten aus oder geht es an ein anderes Ziel, fragt sie weiter. Force-Push, Löschen, Mergen und Kommentieren fragen wie bisher.
- **Klarere Beschreibung:** Die Auswahl am Eingabefeld sagt jetzt, was sofort läuft und wovor die App weiter fragt.

**Behoben**
- **Unnötige Rückfragen:** Eine Suche nach Text wie „git push“ oder eine Commit-Nachricht, die so etwas nur erwähnt, löst keine Rückfrage mehr aus. Dasselbe gilt in Prüfaufträgen für Git-Befehle, die nur lesen, und für Zwischendateien, die derselbe Befehl anlegt und wieder löscht.

## 0.30.97 – 28.12.2026

**Neu**
- **Kosten je Chat:** Arbeitest du mit einem Cloud-Modell von Ollama, steht neben dem Guthaben, was dieser Chat bisher gekostet hat. Einzelheiten zeigt ein Klick darauf oder rechts der Bereich „Umgebung“: Anfragen, gelesene und geschriebene Token. Was ein einzelner Auftrag gekostet hat, steht im Hinweis zur Zeitangabe unter der Antwort.
- **Grenzen:** Ollama nennt keine Kosten je Anfrage. Der Betrag ist deshalb aus den Token und Ollamas Preisliste geschätzt. Bestehende Chats zählen erst ab dieser Version mit. Bei Tarifen mit Sitzungs- und Wochengrenze erscheinen nur Token, weil dort nicht in Dollar abgerechnet wird.

## 0.30.96 – 28.12.2026

**Behoben**
- **Screenshots vergrößern:** Ein Klick auf einen Screenshot öffnet ihn jetzt groß, im Chat und schon vor dem Absenden am Eingabefeld. Passt das Bild nicht ganz ins Fenster, zeigt ein zweiter Klick die Originalgröße, sehr hohe Bilder lassen sich scrollen. Das gilt auch für Fotos angesehener Webseiten.

## 0.30.95 – 28.12.2026

**Neu**
- **Pull-Requests als Link:** Nennt AI Code Assistant einen Pull-Request, etwa „PR 12“, „PRs #12 und #13“ oder eine Nummer in einer Tabelle mit der Spalte „PR“, öffnet ein Klick ihn auf GitHub. Das gilt auch für ältere Unterhaltungen und für Meldungen der App.
- **Das richtige Repository:** Es zählt das Repository des Projekts oder das, um das es im Auftrag geht. Kommen mehrere in Frage, bleibt die Nummer normaler Text.

## 0.30.94 – 28.12.2026

**Behoben**
- **Falsche Fehler nach Änderungen von außen:** Hatte sich eine Datei außerhalb der App geändert, etwa durch einen Zweigwechsel oder im Editor, meldete die Typprüfung manchmal Fehler, die es nicht gab. Die App nahm dann sogar richtige Korrekturen zurück. Jetzt kennt die Prüfung immer den aktuellen Stand.
- **Lange Wartezeit bei TypeScript:** War der Code fehlerfrei, wartete die Typprüfung jedes Mal mehrere Sekunden und schaltete sich danach für die Sitzung ab. Jetzt kommt das Ergebnis sofort.
- **Falscher Alarm nach dem Umbenennen und Verschieben:** Stand der alte Name noch in einem Text wie „mit rabatt“ oder war die Funktion richtig umgezogen, verlangte die App, sie wiederherzustellen. Das hielt das Modell mehrere Runden auf. Jetzt zählen nur echte Verwendungen.
- **Nachrichten an andere Unterhaltungen:** Ein kleines Modell verschickte die Nachricht nicht, sondern erledigte selbst, worum sie bat. Gibst du Ziel und Wortlaut vor („Schick der Unterhaltung Login diese Nachricht: …“), verschickt die App sie jetzt sofort und ohne Modell.
- **Erster Start auf langsamen Rechnern:** Beim Laden des ersten Modells fehlte der Fortschrittsbalken, und die App wurde immer träger. Jetzt erscheint er sofort.
- **Update trotz abgelaufenem GitHub-Schlüssel:** War der hinterlegte Schlüssel ungültig, fand die App keine neuen Versionen mehr. Jetzt fragt sie dann ohne Schlüssel nach.

## 0.30.93 – 28.12.2026

**Neu**
- **Kommentieren, schließen, mergen:** Das Modell kann auf deinen Wunsch Issues und Pull-Requests auf GitHub kommentieren und schließen und Pull-Requests mergen. Jeder einzelne Schritt fragt vorher, auch bei „Alles ohne Nachfrage“.
- **Vor dem Mergen** zeigt die Rückfrage, ob Prüfungen rot oder noch nicht fertig sind. Gemergt wird genau der Stand, den du bestätigt hast.

## 0.30.92 – 28.12.2026

**Verbessert**
- **Ändern, committen und hochladen in einem Auftrag:** Bisher kam der Commit erst nach der letzten Antwort des Modells. Hochladen oder einen Pull-Request öffnen ging darum erst im nächsten Auftrag. Jetzt prüft die App die Änderung vor dem Hochladen, committet sie und macht weiter. Sind die Tests rot, wird nichts hochgeladen.
- **Weniger Ballast von GitHub:** Liest das Modell Issues, Pull-Requests oder Prüfungen über die GitHub-Schnittstelle, lässt die App Links, Kennungen und Rechtelisten weg. Das spart Gedächtnis und Cloud-Guthaben.

**Behoben**
- Wechselte das Modell vor dem Commit den Zweig, landete der Commit im falschen Zweig. Er kommt jetzt vorher.
- Zwei Commits in einem Auftrag: Der erste ging verloren, wenn der zweite andere Dateien betraf.
- Unter Windows liefen zwei verkettete Befehle wie `node -e "…" & node -e "…"` als einer und scheiterten.
- In Ausgaben stand bei doppelten Leerzeilen „vorherige Zeile 1× wiederholt“.

## 0.30.90 – 28.12.2026

**Neu**
- **Alt gegen neu:** Nach einem Umbau in Python ruft die App die alte und die neue Fassung der geänderten Funktionen mit denselben Eingaben auf, mit Grenzwerten aus dem Code. Kommt etwas anderes heraus, nennt sie ein Beispiel und das Modell muss es klären.
- **Verhalten festhalten:** `/snapshot preis` schreibt ohne Modell Tests, die zeigen, was die Funktion heute liefert. Das hilft vor einem Umbau.
- **Grenzen:** Beides geht nur unter Windows und nur bei Funktionen, die rechnen und nichts lesen, speichern oder senden. Gleiche Ergebnisse heißen nicht, dass das alte Verhalten richtig war.

**Verbessert**
- Die Prüfung der Tests sieht jetzt auch bei JavaScript (Jest, Vitest, Mocha, Node), PHP (PHPUnit) und C# jeden Test einzeln.
- Dauern die Python-Tests lange, laufen beim Nachbessern zuerst die Tests, die zur Änderung gehören. Am Ende laufen immer alle.

## 0.30.89 – 28.12.2026

**Neu**
- **Code verschieben ohne Modell:** „Verschiebe die Funktion `preis` aus `a.py` nach `b.py`“ bringt eine Funktion, Klasse oder Konstante in eine andere Datei und passt alle Importe an (Python und TypeScript).
- **Code auslagern ohne Modell:** „Lagere die Zeilen 10-20 in `a.py` in die Funktion `rabatt` aus“ macht daraus eine eigene Funktion. Parameter und Rückgabewerte findet die App selbst.
- **Halb fertige Umzüge:** Verschiebt das Modell in Python eine Funktion von Hand, nennt ihm die App die Dateien, die noch am alten Ort suchen, und kann den Rest in einem Schritt erledigen.
- **Im Zweifel passiert nichts:** Könnte sich das Verhalten ändern, etwa durch Importe im Kreis, bleibt alles, wie es ist, und die App nennt den Grund. Für TypeScript ist der Sprachserver nötig („Werkzeuge einrichten“).

## 0.30.88 – 28.12.2026

**Neu**
- **Was hängt daran?** `/impact name` oder `/impact datei` zeigt, welche Stellen eine Änderung direkt und über andere Funktionen trifft und welche Tests sie erreichen. Die Antwort kommt sofort und ohne Modell.
- **Aufräumhilfe:** `/impact` allein nennt Dateien, die sich im Kreis importieren, und Funktionen und Klassen, die wahrscheinlich niemand mehr benutzt. Gelöscht wird nichts.
- **Das Modell weiß es von selbst:** Ändert es eine Funktion, nennt ihm die App einmal, was daran hängt und welche Tests sie erreichen.

**Verbessert**
- Die Auswertung kennt jetzt auch PHP (mit WordPress-Hooks), SQL und ABAP. Tabellen findet sie auch in den SQL-Texten anderer Sprachen.
- **Grenzen:** Aufrufe über Objekte wie `kunde.speichern()` und Aufrufe durch ein Rahmenwerk sieht sie nicht.

## 0.30.87 – 28.12.2026

**Neu**
- **Kleine Fehler behebt die App selbst:** Vergisst das Modell in Python einen Import und gibt es dafür genau eine Quelle, trägt ihn die App ein, noch bevor Tests laufen. Bei TypeScript geht das am Ende des Auftrags über den Sprachserver, bei JavaScript nur mit ESLint und tsconfig oder jsconfig im Projekt. Bisher brauchte das Modell dafür eine eigene Runde.
- **Aufräumen am Ende:** Hat die Änderung in Python einen Import überflüssig gemacht, entfernt ihn die App. War eine Datei vorher nach den Regeln des Projekts formatiert (ruff, black, prettier, ESLint), ist sie es danach wieder. Prettier und ESLint aus dem Projektordner laufen nur mit „Alles ohne Nachfrage“.
- **Im Zweifel nichts:** Gibt es mehrere mögliche Quellen, bleibt es wie bisher beim Modell. Nach jeder Korrektur prüft die App noch einmal und nimmt sie zurück, wenn dadurch etwas Neues rot wird. Was sie behoben hat, steht im Chat, und „Rückgängig“ umfasst es.

## 0.30.86 – 28.12.2026

**Verbessert**
- **Umbenennen trifft nur noch das Gemeinte:** Bisher änderte die App jede Stelle mit demselben Namen. In einer Probe an ihrem eigenen Code wären es bei `check` 212 Stellen gewesen, gemeint waren 36. Jetzt sagt bei Python und JavaScript/TypeScript der Sprachserver, was zusammengehört. Die übrigen Stellen mit diesem Namen prüft die App einzeln. Ohne Sprachserver benennt sie nur um, wenn es den Namen genau einmal gibt.
- **Nachfragen statt raten:** Gibt es einen Namen mehrfach, fragt die App, welcher gemeint ist. Stellen, bei denen sie nicht sicher ist, ändert sie nicht, sondern nennt sie.
- **WordPress und PHP:** Der Name einer Funktion in `add_action('init', 'mein_start')` und ähnlichen Aufrufen wandert mit. Vorher zeigte der Hook danach ins Leere.
- **Angefangenes Umbenennen zu Ende bringen:** Ändert das Modell den Namen einer Funktion von Hand, sagt ihm die App, wo der alte noch steht, und erledigt den Rest in einem Schritt.

**Behoben**
- Reguläre Ausdrücke mit Anführungszeichen in JavaScript brachten das Umbenennen durcheinander, Stellen dahinter blieben stehen.

## 0.30.85 – 28.12.2026

**Lizenz**
- **Neue Lizenz:** AI Code Assistant steht ab dieser Version unter der **GNU AGPL, Version 3** statt unter der Apache-Lizenz 2.0. Die App bleibt Open Source, und du darfst sie weiter frei nutzen, privat und in der Firma. Wer sie weitergibt oder verändert über ein Netzwerk anbietet, muss den Quelltext unter derselben Lizenz mitgeben.
- **Firmenlizenz:** Wer die App in ein nicht offenes Produkt einbauen will, braucht dafür eine kostenpflichtige Lizenz.
- **Dein Code bleibt deiner:** Was die App in deinen Projekten schreibt, fällt nicht unter ihre Lizenz.
- **Ältere Versionen:** Was bis 0.30.84 unter der Apache-Lizenz 2.0 veröffentlicht wurde, bleibt unter dieser Lizenz.
- **Bestandteile Dritter:** Die Liste nennt jetzt auch die Laufzeitbibliotheken von Microsoft und die richtige Lizenz von proxy_tools.

## 0.30.84 – 28.12.2026

**Verbessert**
- **Sicherheit:** Eine unabhängige Prüfung hat Schwachstellen gefunden, diese Version behebt die wichtigen. Betroffen sind Git-Ordner aus fremder Hand, präparierte Excel-Dateien und die Freigabe neuer Versionen.
- **Zugangsdaten bei Cloud-Modellen:** Die App findet Dateien wie `.env` jetzt in allen Unterordnern und verdeckt mehr Arten von Zugangsdaten darin.
- **„Immer erlauben“:** Mit wechselnden Angaben dahinter gilt es nur noch für Testläufer, Übersetzer, Projektskripte, einfache git-Befehle und bis zum Neustart für das Installieren mit npm, .NET und Composer. Bei allem anderen merkt sich die App genau den einen Befehl. Manche früheren Freigaben fragen deshalb noch einmal.
- **Git-Befehle, die Arbeit verwerfen,** erkennt die App in mehr Schreibweisen und fragt vorher nach.
- **Rote Prüfungen selbst beheben:** Von allein startet das nur noch in deinen eigenen Repositorys, und dabei fragt AICA vor jedem Befehl.
- **Notizen in geplanten Läufen:** Dort gelten nur Notizen, die du geschrieben oder übernommen hast. Übernehmen kannst du sie im Fenster „Notizen zum Projekt“.
- **Prüfwerkzeuge** installiert die App in festen, getesteten Fassungen.

## 0.30.83 – 28.12.2026

**Neu**
- **Regeln aus Excel-Makros:** `/excel` liest jetzt auch die Makros (VBA) einer .xlsm-Datei und erklärt die Regeln darin. Dabei steht, wer ein Makro startet (Formel, Schaltfläche, Ereignis) und welche Zellen es liest und schreibt. Am Ende zählt die App nach, ob ein Makro mit Rechnungen oder Entscheidungen fehlt.
- **Makros werden nie ausgeführt,** nur als Text gelesen. Kennwörter in Verbindungen und beim Blattschutz bekommt das Modell nicht zu sehen, soweit die App sie erkennt.
- **Als Code:** `/excel … als Python` überträgt auch die Regeln aus Makros. Mit Excel vergleichen lassen sich davon nur eigene Funktionen, die in Zellen verwendet werden. Für alle anderen speichert die Datei keine Ergebnisse, die App nennt sie am Ende.
- **Grenzen:** .xls, .xlsb und Excel-4-Makros werden nicht gelesen.

## 0.30.82 – 28.12.2026

**Behoben**
- **Gleiche Empfehlung in Einrichtung und „Modelle“:** Ohne Grafikkarte und bei Karten unter 7 GB nannten beide verschiedene Modelle. Ohne Grafikkarte empfehlen jetzt beide qwen3.5:4b ab etwa 11 GB Arbeitsspeicher, darunter qwen2.5-coder:1.5b. Mit qwen3.5:4b gibt es Messungen ohne Grafikkarte: Es löste zwei von drei einfachen Aufgaben, brauchte aber 7 bis 20 Minuten je Aufgabe. Das steht jetzt dabei. Für Karten mit 4 bis 6 GB nennen beide qwen2.5-coder:3b, darunter qwen2.5-coder:1.5b. Das ist die vorsichtigere Wahl, auf solchen Karten aber noch nicht gemessen.

## 0.30.81 – 28.12.2026

**Verbessert**
- **Schutz bei Befehlen:** Die App fragt jetzt auch bei „Alles ohne Nachfrage“ nach, wenn ein Befehl erst beim Ausführen lesbar wird, wenn git dabei ein fremdes Programm starten soll oder wenn eine Internetadresse den Inhalt einer Datei oder ein Geheimnis enthält.

## 0.30.80 – 28.12.2026

**Neu**
- **Andere Unterhaltungen lesen, während ein Auftrag läuft:** Klick sie links einfach an. Der Auftrag läuft weiter. Eine Leiste oben sagt, wo gearbeitet wird und ob dort eine Antwort von dir fehlt, und bringt dich zurück.
- **Dort schon den nächsten Auftrag geben:** Er kommt in die Warteschlange und startet in dieser Unterhaltung, sobald der laufende fertig ist, auch in einem anderen Projekt oder ohne Projekt. Läuft nichts mehr, geht in der geöffneten Unterhaltung alles wieder wie gewohnt.

**Verbessert**
- Die Warteschlange zeigt bei jedem Auftrag, zu welcher Unterhaltung er gehört.

**Behoben**
- Wartende Aufträge einer angehaltenen Warteschlange verschwanden ohne Hinweis, wenn du eine andere Unterhaltung geöffnet hast. Jetzt bleiben sie.

## 0.30.79 – 28.12.2026

**Verbessert**
- **Klarere Meldungen beim Vergleich mit Excel:** Passt der Aufruf nicht zum Code, etwa weil eine Eingabe fehlt, sagt die App das dem Modell jetzt genau und nennt die passenden Zellen. Vorher hieß es nur, alle Zellen weichen ab. Gibt es zu viele Eingaben, soll das Modell sie weglassen, statt den Code umzubauen. Bricht der Code ab, steht die Zeile mit dem Fehler dabei.
- **Kein zusätzlicher Selbsttest nach dem Vergleich:** Ist der Code aus `/excel … als Python` mit Excel verglichen, schreibt das Modell keinen eigenen Test mehr. In einem Versuch dauerte der über eine Stunde. Fehlt ein Ergebnis oder stimmt es noch nicht, fragt die App einmal nach und nennt es dir am Ende. Nach einer Korrektur wiederholt sie frühere Vergleiche selbst.
- **Runden wie Excel:** Weicht ein Ergebnis nur beim Runden ab, erklärt die App dem Modell, wie Excel rundet und wie es das nachbaut.

## 0.30.78 – 27.12.2026

Die ganze Oberfläche wurde unabhängig geprüft. Behoben ist, was dabei klar auffiel.

**Verbessert**
- **Verlauf lesbar ohne Ollama:** Ist alles eingerichtet und Ollama gerade nicht erreichbar, bleiben deine Unterhaltungen sichtbar. Oben steht, was fehlt, und es geht von selbst weiter, sobald Ollama läuft. Vorher verdeckte die Ersteinrichtung alles.
- **„Wartet auf dich“:** Braucht ein Auftrag deine Antwort, steht das jetzt in der Liste und im Fenstertitel. Vorher sah es aus wie normales Arbeiten.
- **Große Oberfläche (150 bis 200 %):** Seitenleiste, Umgebung und Menüs passen sich an, nichts ragt mehr aus dem Fenster. Wird das Fenster schmal, klappen die Leisten ein, statt den Chat zu verdecken.
- **Besser lesbar:** Uhrzeiten, Hinweise und andere Nebentexte haben hell und dunkel mehr Kontrast. Bei langen Pfaden bleiben Dateiname und Zeilenzahlen sichtbar.
- **Tastatur und Vorleseprogramme:** Alle Menüs lassen sich mit Pfeiltasten und Esc bedienen, der Fokus geht nicht mehr verloren, „Messwerte & Vergleich“ verhält sich wie die anderen Dialoge. Rückfragen, Ergebnisse und Meldungen werden angesagt.
- **Einrichtung:** Das empfohlene Modell steht oben, ungeeignete tragen einen Hinweis. „Von GitHub holen“ erklärt die Anmeldung und macht danach von selbst weiter.
- Das Modell-Menü kennzeichnet Cloud-Modelle. Meldungen verdecken das Eingabefeld und die Warteschlange nicht mehr. „Tests prüfen“ heißt jetzt „Aussagekraft der Tests prüfen“.

**Behoben**
- **Keine Zustimmung aus Versehen:** Erschien ein Plan oder eine Rückfrage, während du schriebst, sprang der Fokus auf den Knopf, und das nächste Leerzeichen stimmte zu. Jetzt bleibt er im Eingabefeld.
- **Zurückgenommen heißt nicht geprüft:** Nach „Rückgängig“ oder „Ablehnen“ stand weiter „Fertig und geprüft“ da. Jetzt steht dort, dass das Ergebnis für den Stand davor galt, auch in der Umgebung.
- Einstellungen melden ungültige Zahlen und Adressen direkt am Feld, statt sie als gespeichert zu bestätigen.
- Das Schließen-Kreuz lag im Dialog „Modelle“ über Knöpfen. Mehrere englische Rückfragen waren falsch zusammengesetzt.

## 0.30.77 – 27.12.2026

**Verbessert**
- **Pull-Requests beobachten:** Auch „Kannst du PR 12 beobachten?“, „Beobachte Pull-Request Nummer 12“ und „Beobachte PR 12 nicht mehr“ versteht die App jetzt direkt.
- **Schutz bei Befehlen:** Er erkennt mehr Schreibweisen, die Dateien löschen oder außerhalb des Projekts schreiben, und fragt nach, bevor ein Container Zugriff auf den ganzen Rechner bekommt. Testläufe wie `npx jest shutdown` sperrt er nicht mehr.

**Behoben**
- **Nichts geht im Eingabefeld verloren:** Was du tippst oder anhängst, während die App deine Nachricht noch abschickt, bleibt stehen. Auch ein falsch geschriebenes `/watch` bleibt zum Verbessern stehen.
- `/watch 12` über „Danach“ oder mit einem Anhang ging als Auftrag an das Modell. Jetzt startet es die Beobachtung.
- Kamen nach einem Stopp mehrere Hinweise ins Eingabefeld zurück, standen sie in umgekehrter Reihenfolge.
- **Darstellung:** `2 * 3 * 4` wird nicht mehr kursiv. Adressen mit Klammern, in spitzen Klammern oder in Anführungszeichen öffnen die richtige Seite.
- **Nachrichten an andere Unterhaltungen:** Aufträge wie „Schreib einen Chat-Client“ galten als Bitte, eine Nachricht zu schicken. Das Modell hätte dann im selben Projekt ohne Rückfrage eine hinterlassen können.
- Ein abgebrochener Modellvergleich meldet nicht mehr, er sei fertig.
- **Excel:** Auswahllisten, deren Werte auf einem anderen Blatt stehen, liest die App jetzt mit. Eine unbekannte Eingaberegel macht nicht mehr die ganze Datei unlesbar.
- Liegt das Projekt in einem Unterordner eines Git-Projekts, konnte unter einem Commit ein Modell stehen, das daran nicht beteiligt war.

## 0.30.76 – 27.12.2026

**Verbessert**
- **Preislisten aus Excel vollständig:** Schlägt eine Formel in einer kleinen Tabelle nach, sieht das Modell bei `/excel` jetzt gleich alle Zeilen. Vorher fehlten in seinem Code Artikel. Bei großen Tabellen steht dabei, wie es sie nachliest.
- **Vergleich mit Excel leichter:** Beim Auftrag `/excel … als Python` nennt die App dem Modell nach der ersten Codedatei, welche Zellen zu welchem Ergebnis gehören. Gibt es beim Vergleich etwas Falsches an, stehen die passenden Zellen in der Meldung.

**Behoben**
- Beim Vergleich mit Excel galt eine Rechnung wie `rabatt(B2:B21)` als Zellbereich, und der Code bekam falsche Eingaben. Jetzt lehnt die App sie ab.

## 0.30.75 – 27.12.2026

**Behoben**
- **„Jetzt umsetzen“ nur, wenn es etwas umzusetzen gibt:** Stellt das Modell nach dem Nachsehen fest, dass es nichts zu beheben gibt, ist der Auftrag damit fertig. Vorher drängte die App es noch einmal zum Ändern, zeigte dieselbe Antwort ein zweites Mal und bot darunter „Jetzt umsetzen“ an. Stellt das Modell am Ende selbst eine Frage mit Auswahl, erscheinen die Knöpfe dazu statt der allgemeinen.
- **`/review` meldet gekürzte Zeilen nicht mehr als Fehler:** Sehr lange Zeilen bekommt das Modell gekürzt zu sehen. Jetzt steht das ausdrücklich dabei, und beim Nachprüfen sieht es die Zeile bis 4.000 Zeichen. Behauptet ein Fund, eine JSON-Datei sei ungültig, liest die App die Datei selbst ein und verwirft ihn, wenn sie gültig ist.
- **Testergebnis in der Seitenleiste:** Startet das Modell alle Tests des Projekts selbst, zeigt die Seitenleiste dieses Ergebnis. Ein Ergebnis aus einem früheren Auftrag ist grau und als solches beschriftet. Ließ sich das Projekt nicht übersetzen, steht das jetzt da statt „Tests schlagen fehl“.
- Wurden rote Tests grün, weil das Modell nur fehlende Pakete installiert hat, blieb das Ergebnis des Auftrags rot. Jetzt prüft die App noch einmal nach.

## 0.30.74 – 27.12.2026

**Behoben**
- **Excel-Regeln als Code:** Bei `/excel preise.xlsx als Python` bekam das Modell auch Vorgaben für ABAP mit. Jetzt bekommt es sie nur noch, wenn es um ABAP geht.
- **Keine Plan-Frage vor `/excel … als Python`:** Der Auftrag nennt seine Schritte schon selbst, darum beginnt das Modell sofort mit dem Lesen der Datei. Steht „Plan zuerst“ auf „bei jedem Änderungsauftrag“, fragt es weiterhin.

## 0.30.73 – 27.12.2026

**Neu**
- **Projekte und Unterhaltungen mit @ ansprechen:** Tippst du `@` ins Eingabefeld, stehen in der Liste neben den Dateien jetzt auch deine anderen Projekte und Unterhaltungen. Schreib zum Beispiel „Sag @webshop Bescheid, dass sich die Schnittstelle ändert“. Wählst du eine Unterhaltung, steht ihr Titel über dem Eingabefeld.

**Verbessert**
- **Nachrichten finden ihr Ziel:** Es reicht, das andere Projekt beim Namen zu nennen. Kommen mehrere Unterhaltungen infrage oder keine, wählst du das Ziel auf einer Karte aus, statt nach einer Kennung gefragt zu werden. Hat das Projekt noch keine Unterhaltung, legt AI Code Assistant nach deiner Zustimmung eine an.

**Behoben**
- „Ab hier neu“ beim einzigen Auftrag einer Unterhaltung machte eine schon gelesene Nachricht unerreichbar. Sie wartet jetzt wieder in der Unterhaltung.
- Ging eine Nachricht in ein anderes Projekt, erfuhr das Modell danach den vollen Titel der Unterhaltung dort. Jetzt erfährt es nur, dass sie angekommen ist.

## 0.30.71 – 27.12.2026

**Behoben**
- **„Berichtige den Fehler“:** Die App las darin das Wort „Bericht“ und hielt den Auftrag für eine Bitte um einen Bericht. Das Modell beschrieb den Fehler dann nur. Jetzt gilt es als Auftrag zum Ändern, ebenso „Beseitige …“.
- **Frage beantworten statt im Kreis lesen:** Las das Modell bei einer Frage immer wieder dieselbe Stelle, bat die App es um „den ersten kleinen Schritt“. Jetzt bittet sie um die Antwort.

## 0.30.70 – 27.12.2026

**Neu**
- **Pull-Requests beobachten:** Schreib `/watch 12` oder „Beobachte PR 12“, und AI Code Assistant meldet sich in der Unterhaltung, wenn Prüfungen grün oder rot werden, auf eine Freigabe warten, Kommentare oder Reviews kommen, ein Konflikt entsteht oder der Pull-Request zusammengeführt oder geschlossen wird. Mit der Adresse geht das auch in fremden Repositorys. Das Beobachten braucht kein KI-Modell. „Beheben“ macht aus einer Meldung einen Auftrag; Kommentare lösen von selbst nichts aus.
- **Rote Prüfungen selbst beheben:** Wird an deinem eigenen Pull-Request eine Prüfung rot, startet AI Code Assistant von selbst einen Auftrag, sobald alle Prüfungen fertig sind. Dafür muss die Unterhaltung auf dem Zweig des Pull-Requests offen sein, ohne offene Änderungen. Es gelten deine eingestellten Rechte, und hochgeladen wird nichts. Abschalten: Einstellungen → Git und GitHub.
- **Liste in der Seitenleiste:** Unter „Pull-Requests“ siehst du alle beobachteten, kannst sofort prüfen lassen oder die Beobachtung beenden. Nach dem Zusammenführen oder Schließen endet sie von selbst. War die App geschlossen, meldet sie Verpasstes nach dem nächsten Start.
- **Eigene Pull-Requests:** Legt AI Code Assistant einen Pull-Request an, beobachtet es ihn gleich. Abschalten: Einstellungen → Git und GitHub.

## 0.30.69 – 27.12.2026

**Neu**
- **Nachrichten zwischen Unterhaltungen:** Sag zum Beispiel „Schick das Ergebnis an die Unterhaltung Login-Fehler“, und das Modell hinterlegt dort eine Nachricht. In der Seitenleiste erscheint ein Zeichen; öffnest du die Unterhaltung, siehst du Text und Absender und wählst „Bearbeiten lassen“ oder „Verwerfen“. Von allein startet nichts, und eine Nachricht ersetzt keine deiner Freigaben. In ein anderes Projekt geht sie nur, wenn du den Text gesehen und zugestimmt hast. Was nach Zugangsdaten aussieht, wird nicht gesendet. Abschalten: Einstellungen → Arbeitsweise.

## 0.30.67 – 27.12.2026

**Neu**
- **Geschäftsregeln aus Excel:** `/excel preise.xlsx` liest die Formeln einer Arbeitsmappe und erklärt die Regeln darin in einfachen Worten, jede mit ihren Zellen. Danach zählt die App nach, ob eine Formel fehlt. Die Datei liegt im Projekt oder du ziehst sie in den Chat.
- **Als Code, verglichen mit Excel:** `/excel preise.xlsx als Python` schreibt die Regeln als Programm. Die App führt es mit den Eingaben aus der Datei aus und vergleicht die Ergebnisse mit denen, die Excel gespeichert hat. Fehlen sie, hängen sie vom heutigen Tag ab oder hat Excel die Datei nicht durchgerechnet, gilt der Vergleich nicht als bestanden.
- **Grenzen:** Gelesen werden .xlsx und .xlsm, Makros nicht. ABAP lässt sich hier nicht ausführen und bleibt ungeprüft. Kleine Modelle sind bisher nur mit einer kleinen Mappe erprobt, nicht mit großen und verschachtelten Formeln.

## 0.30.66 – 27.12.2026

**Behoben**
- **Text überschrieb Quelltext:** Zeigte das Modell einen Text zum Lesen oder Kopieren, zum Beispiel für einen Pull-Request, konnte die App damit eine Quelltextdatei überschreiben oder eine Datei `neu.md` anlegen. Jetzt bleibt solcher Text im Chat. In eine Datei kommt er nur, wenn du eine verlangst, etwa eine README.
- **Falsche Sprache:** Übernimmt die App Code aus einer Antwort, dann nur noch in eine Datei derselben Sprache. Zeigt ein kleines Modell seinen Code nur im Chat, speichert die App ihn weiterhin für dich.
- **Texte endeten mitten im Satz:** Enthielt ein Text selbst einen Codeblock, brach die App das Schreiben dort ab. Jetzt schreibt das Modell ihn zu Ende.

## 0.30.65 – 27.12.2026

**Neu**
- **Antworten besser lesbar:** Tabellen erscheinen als Tabellen statt als Zeilen voller Striche, auch schon während das Modell schreibt. Breite Tabellen lassen sich seitlich verschieben. Unterpunkte sind eingerückt, dazu kommen Überschriften in Stufen, Zitate, Trennlinien und Aufgabenlisten.
- **Farben im Code:** Codeblöcke sind farbig, zum Beispiel für Python, JavaScript, PHP, C#, SQL, ABAP, HTML und JSON. Code mit mehr als 60.000 Zeichen bleibt einfarbig.
- **Texte zum Kopieren:** Enthält ein Markdown-Block selbst Code, zum Beispiel ein Text für einen Pull Request, bleibt er ein Block. „Kopieren“ liefert den ganzen Text.

## 0.30.64 – 27.12.2026

**Geändert**
- **Einstellungen übersichtlicher:** Statt vier langer Seiten gibt es jetzt kurze, nach Thema geordnete Seiten: Allgemein, Modell, Arbeitsweise, Internet, Git und GitHub, Programmiersprachen, die Erweiterungen und „Über und Hilfe“. Jede Einstellung hat einen kurzen Satz, Einzelheiten stehen unter „Mehr dazu“. Die Navigation, „Gespeichert“ und „Fertig“ bleiben beim Scrollen sichtbar, und das Fenster behält beim Wechseln seine Größe. Deine Einstellungen bleiben, wie sie sind.

## 0.30.63 – 27.12.2026

**Neu**
- **Hinweis auf AI Code Assistant und das KI-Modell:** Unter Commits und Pull-Requests, an denen ein Modell gearbeitet hat, steht jetzt eine Zeile mit dem Namen des Modells und einem Link zu AI Code Assistant. Haben mehrere Modelle daran gearbeitet, stehen alle da. Commits, die du ohne die App machst, bleiben unverändert. Abschalten: Einstellungen → Git und GitHub.

## 0.30.60 – 27.12.2026

**Behoben**
- **Nummerierte Listen:** Standen in einer Antwort Leerzeilen, Code oder Unterpunkte zwischen den Punkten, zeigte die App vor jedem Punkt „1.“. Jetzt stehen dort die Nummern, die das Modell geschrieben hat.
- **Sternchen im Code:** In kurzen Codestellen im Text verschwanden Malzeichen, und der Teil dazwischen wurde kursiv, zum Beispiel bei `a * b * c`. Jetzt bleibt Code, wie er ist.

## 0.30.59 – 27.12.2026

**Behoben**
- **Meldungen der Prüfung blieben liegen:** Änderte das Modell nach einer Fehlermeldung nichts und nannte den Code trotzdem „korrekt“, nahm die App das hin. Jetzt schickt sie es noch einmal zurück. Bleibt der Fehler, steht am Ende „Das ist noch offen“ statt „Das Modell bessert nach“.
- **SQLScript reparieren:** Standen in einer Prozedur schon vorher Fehler, meldete die App nach einer Reparatur „keine neuen Probleme“, auch wenn alte Fehler übrig waren. Jetzt nennt sie dem Modell auch diese. `END PROCEDURE` wird verständlich gemeldet.
- **Kleine Modelle:** Gibt ein Modell beim Ändern einer Datei zusätzlich Zeilennummern an, scheitert die Änderung nicht mehr. Bei anderen falschen Angaben nennt die App ihm die erlaubten.
- **„In den letzten 0 Schritten“:** Hält die App wegen Wiederholungen an, sagt sie das jetzt richtig.

## 0.30.58 – 27.12.2026

**Behoben**
- **Befehle sind kein Lesen:** Sollte das Modell nur etwas ausprobieren, zum Beispiel im Linux, ermahnte die App es nach vielen Befehlen, es habe nur gelesen und nichts geändert. Jetzt zählt dafür nur noch echtes Lesen.
- **Nachsehen ist kein Test:** Suchte das Modell mit einem kurzen Befehl etwas in einer Testdatei, meldete die App ihm „die Tests bestehen“, obwohl keiner gelaufen war.

## 0.30.57 – 27.12.2026

**Behoben**
- **Zu früh angehalten:** Bei längeren Umbauten zählte die App alle roten Testläufe zusammen, auch aus Teilen, die längst wieder grün waren. Dann hieß es „Das Modell dreht sich im Kreis“, und der Auftrag endete, obwohl es voranging. Jetzt beginnt die Zählung nach jedem grünen Stand neu, und ein neuer Fehler anstelle des alten gilt als Fortschritt. Bleibt derselbe Test rot, hält die App weiter an.
- **Erst prüfen, dann anhalten:** Ist die letzte Änderung noch nicht getestet, bekommt das Modell dafür noch ein paar Schritte.
- **Rote Tests hinter einem Filter:** Leitete das Modell die Testausgabe durch einen Filter, meldete die App ihm „die Tests bestehen“, obwohl welche rot waren. Jetzt liest sie das Ergebnis aus der Ausgabe.

## 0.30.56 – 27.12.2026

**Verbessert**
- **Updates nur mit Unterschrift:** Ab dieser Version installiert die App nur noch neue Versionen, die der Herausgeber auf seinem eigenen Rechner unterschrieben hat. Für dich ändert sich nichts, Updates kommen weiter von selbst.

## 0.30.55 – 27.12.2026

**Verbessert**
- **„Immer erlauben“ gilt genauer:** Bei Programmen, die ins Netz gehen, löschen oder Pakete installieren, merkt sich die App nur noch genau den gezeigten Befehl. Tests und andere Projektbefehle erlaubst du weiter mit einem Klick für alle Aufrufe.
- **Private Repositories nur mit deinem Ja:** Will das Modell ein privates GitHub-Repository lesen oder herunterladen, das nicht zum offenen Projekt gehört, fragt die App einmal je Repository, auch bei „Alles ohne Nachfrage“. Mit einem Klick gilt es für alle bis zum Neustart. Aufträge ohne Aufsicht warten nicht, dort lehnt die App ab.
- **Fehlerbericht mit weniger Zugangsdaten:** Die App entfernt jetzt auch Werte aus `.env` und ähnlichen Dateien des offenen Projekts und alles, was an Form oder Namen als Schlüssel oder Passwort zu erkennen ist. Sieh trotzdem hinein, bevor du ihn weitergibst.
- **Updates mit Unterschrift, Vorbereitung:** Die App kann jetzt prüfen, ob eine neue Version vom Herausgeber unterschrieben ist. Eingeschaltet wird das mit einer der nächsten Versionen. Für dich ändert sich nichts, Updates kommen weiter von selbst.
- **Daten senden:** Weitere Netzprogramme lösen die Rückfrage aus, die es für das Hochladen schon gibt.

## 0.30.54 – 27.12.2026

**Behoben**
- **Zeilenenden im Linux:** Unter Windows speichert Git Textdateien mit anderen Zeilenenden als im Repository. Im Linux zum Testen scheiterten deshalb Shell-Skripte, und Prüfprogramme meldeten tausende Fehler, die es im Projekt nicht gibt. Jetzt bekommen die Dateien dort die Zeilenenden aus dem Repository. Dein Projekt bleibt, wie es ist.
- **Geduld ohne starke Grafikkarte:** Brauchte ein lokales Modell länger als zehn Minuten, um einen großen Auftrag zu lesen, brach die App ab und meldete „Modell-Server nicht erreichbar“. Jetzt wartet sie bis zu 30 Minuten. Reicht auch das nicht, sagt sie, was hilft.

## 0.30.53 – 27.12.2026

**Behoben**
- **Aufträge mit „Bericht“ oder „Übersicht“:** „Der Bericht zeigt falsche Summen, bitte korrigieren“ galt als Bitte um einen Bericht, und die App änderte nichts. Jetzt erkennt sie solche Sätze als Auftrag. Will das Modell nach einer Frage doch etwas ändern, fragt die App dich, statt es zu verbieten.
- **Fragen bleiben Fragen:** „Kannst du mir sagen, wo …“ galt als Auftrag, und das Modell durfte ungefragt ändern. Jetzt antwortet es nur.
- **„Führe die Tests aus“:** Bei roten Tests sollte das Modell gleich den Code ändern. Jetzt meldet es das Ergebnis und wartet auf dich.
- **Tests, die schon vorher rot waren:** Die App hielt sie für eine Folge der Änderung, und das Modell suchte an der falschen Stelle. Jetzt prüft sie das in einer Kopie auf dem alten Stand und sagt es dir.
- **Richtige Anzeige:** Abgelehnte oder gescheiterte Änderungen zählen nicht mehr als „geändert“.
- **Kein Knopf zum Umsetzen nach „Hallo“:** Nach einem Gruß oder einer Frage bietet die App das nicht mehr an.

## 0.30.52 – 27.12.2026

**Behoben**
- **App mitten im Auftrag beendet:** Bisher blieben die Änderungen in den Dateien, aber Verlauf und „Rückgängig“ waren weg. Jetzt sichert die App während der Arbeit. Beim nächsten Öffnen ist alles bis dahin noch da, und du kannst es zurücknehmen oder fortsetzen. Das gilt auch nach einem Absturz.
- **Abgebrochene Antworten:** Riss die Verbindung zum Modell auf deinem PC mitten im Satz ab, sah die halbe Antwort fertig aus. Jetzt steht darunter, dass sie unvollständig ist.
- **Leere Antworten:** Schreibt ein Modell gar nichts, sagt die App das und was du tun kannst.
- **Verständliche Fehler vom Modell-Server:** Reicht der Speicher nicht, fehlt das Modell oder ist es abgestürzt, steht das jetzt in einem Satz da, mit einem Rat.
- **Fehler beim Start:** Die Oberfläche fragte den Stand manchmal ab, bevor sie ganz geladen war. Hinweise wie „Was ist neu“ konnten dann ausbleiben.

## 0.30.51 – 27.12.2026

**Behoben**
- **Zugangsdaten bleiben bei dir:** In kleinen Projekten bekam ein Cloud-Modell mit der ersten Frage auch Dateien wie `.env` zu sehen. Jetzt ersetzt die App die Werte aus `.env`, `credentials.json`, Schlüsseldateien und Ähnlichem durch `********`, bevor etwas deinen PC verlässt, und sagt es im Chat. Das gilt auch für gelesene Dateien und Befehlsausgaben. Modelle auf deinem PC oder in deinem Netz sehen alles wie bisher. Passwörter, die nur im Quelltext stehen, erkennt die App nicht.
- **Harmlose Befehle nicht mehr gesperrt:** `git commit -m "Server shutdown sauber behandeln"` oder `grep sudo docs` waren gesperrt, weil ein gefährliches Wort darin vorkam. Jetzt zählt nur, was wirklich ausgeführt wird.
- **Mehr Rückfragen bei riskanten Befehlen:** Auch bei „Alles ohne Nachfrage“ fragt die App jetzt, bevor ein Befehl außerhalb des Projekts schreibt, Daten ins Internet schickt, auf einem anderen Rechner arbeitet, Server oder Daten in der Cloud verändert, Einstellungen des PCs ändert oder zwischengespeicherte Änderungen löscht.

## 0.30.50 – 27.12.2026

**Neu**
- **Cloud-Nutzung unter dem Chat:** Arbeitest du mit einem Cloud-Modell, steht unter dem Eingabefeld, wie viel du verbraucht hast oder wie viel Guthaben noch da ist. Die Angabe frischt sich während der Arbeit und nach jedem Auftrag auf. Ein Klick zeigt die Einzelheiten.

**Behoben**
- **Gekauftes Guthaben:** Enthält dein Tarif kein Guthaben, stand dort „100 % verbraucht“, obwohl du welches dazugekauft hattest. Jetzt zeigt die App den Betrag, der noch da ist.
- **Empfohlene Modelle:** Die Angabe „Gedächtnis: 24.576 Token“ ist weg. Sie passte nicht mehr, weil die App das Gedächtnis inzwischen nach deiner Grafikkarte wählt.

## 0.30.49 – 27.12.2026

**Verbessert**
- **Git-Vergleiche am Stück:** Große Cloud-Modelle ab 131.072 Token bekommen beim Vergleichen von Änderungen bis zu 60.000 statt 12.000 Zeichen auf einmal. Sie brauchen dafür weniger Schritte. Für lokale Modelle bleibt es bei 12.000 Zeichen.

## 0.30.48 – 27.12.2026

**Neu**
- **Die App stellt sich auf das Modell ein:** Cloud-Modelle bekommen mehr Freiraum. Sie dürfen auch dann länger nachdenken und schreiben, wenn du ihr Gedächtnis kleiner gestellt hast. Ab 131.072 Token liest `/review` fünfmal so viel Code auf einmal, angehängte Dateien werden erst viel später gekürzt, und Suchergebnisse und Befehlsausgaben sind länger. Für lokale Modelle bleiben diese Grenzen, wie sie sind.
- **Längere Projektregeln:** `AGENTS.md`, `CLAUDE.md` und Regeln in Unterordnern kürzte die App immer auf 6.000 Zeichen. Jetzt wächst der Platz mit dem Gedächtnis auf bis zu 24.000 Zeichen, auch bei lokalen Modellen.
- **Modellvergleich wie im Alltag:** Für Cloud-Modelle kannst du beim Gedächtnis „wie in der App“ wählen. Dann läuft der Vergleich mit derselben Größe wie deine Aufträge.

**Behoben**
- **Aussetzer der Cloud:** War ein Cloud-Modell kurz überlastet oder riss die Verbindung ab, endete der ganze Auftrag. Jetzt versucht es die App bis zu dreimal noch einmal, bei geplanten Aufträgen länger. Ist dein Kontingent aufgebraucht, sagt sie das wie bisher sofort.
- **Halbe Antworten:** Brach die Verbindung mitten in der Antwort ab, galt der Anfang als fertige Antwort. Jetzt fragt die App noch einmal.
- **Modellwechsel im Chat:** Konnte ein Modell keine Werkzeuge aufrufen, blieb die App manchmal auch beim nächsten Modell in der einfacheren Betriebsart. Jetzt probiert sie es bei jedem Modell neu.
- **Zu frühes Drängen:** Las ein Cloud-Modell viele Dateien auf einmal, hieß es nach wenigen Antworten, es solle endlich mit dem Schreiben anfangen. Jetzt zählt das als ein Schritt.

## 0.30.47 – 27.12.2026

**Neu**
- **Volles Gedächtnis bei Cloud-Modellen:** Bisher bekam jedes Cloud-Modell von Ollama fest 65.536 Token. Jetzt fragt die App Ollama, wie viel das Modell kann, und nutzt das ganz. Es vergisst dadurch weniger und liest große Dateien nicht mehr doppelt. Unter „Modelle“ kannst du auch einen kleineren Wert wählen, das schont in langen Unterhaltungen dein Kontingent. Die Wahl gilt nur für Cloud-Modelle.
- **Mehr Spielraum für große Cloud-Modelle:** Ab 131.072 Token dürfen sie länger nachdenken, längere Dateien am Stück schreiben und mehr auf einmal lesen. Für lokale Modelle bleiben die bisherigen Grenzen.

**Behoben**
- **Größeres Gedächtnis auswählbar:** Bei lokalen Modellen endete die Auswahl manchmal bei 65.536 Token, auch wenn das Modell mehr kann. Jetzt reicht sie immer bis zur Grenze des Modells. Daneben steht, bis zu welcher Größe es auf deinem PC schon mit vollem Tempo lief.
- **Immer eine Antwort bei Suchaufträgen:** Bat man die App, etwas zu suchen oder zu prüfen, konnte sie nach vielen Schritten anhalten, ohne etwas zu sagen. Jetzt fasst das Modell dann zusammen, was es bis dahin gefunden hat.

## 0.30.46 – 27.12.2026

**Neu**
- **Nutzung der Ollama-Cloud sehen:** Ist ein Cloud-Modell aktiv, zeigt die App unter „Modelle verwalten“ und im Modell-Menü, wie viel du schon verbraucht hast und wann es neu beginnt. Je nach Tarif sind das Sitzung und Woche oder dein Guthaben. Ein Klick öffnet die Nutzungsseite von Ollama im Browser. Die Werte kommen von deinem Ollama, einen Schlüssel brauchst du nicht. Nötig ist Ollama 0.40.1 oder neuer.

## 0.30.45 – 27.12.2026

**Behoben**
- **Linux ohne endloses Warten:** Antwortete Docker oder WSL nicht rechtzeitig, konnte die App unter Windows trotz Zeitlimit hängen bleiben. Jetzt gilt das Zeitlimit immer.

## 0.30.44 – 27.12.2026

**Behoben**
- **Bild oder Einstellungen nach einer Frage:** Schicktest du nach einer Antwort ein Bild oder eine Datei mit, etwa mit „So ist es bei mir eingestellt.“, hielt die App das für einen Auftrag. In einem Bericht baute das Modell daraufhin ungefragt den Code um. Solche Nachrichten gehören jetzt noch zur Frage, solange du keine Änderung verlangst. Das gilt auch für nachgereichte Werte ohne Anhang und für Fragen, bei denen gleich ein Bild dabei ist.
- **Vollständige Antwort nach Nachbesserungen:** Schickte die App das Modell wegen Prüfungen oder Tests noch einmal zurück, handelte die letzte Antwort oft nur noch davon. Jetzt soll sie wieder mit dem beginnen, was du wissen oder haben wolltest.

## 0.30.43 – 27.12.2026

**Behoben**
- **Eigene Tests wieder entfernen:** Nahm das Modell eine Änderung zurück, durfte es den Test dazu nicht löschen, auch wenn es ihn im selben Auftrag erst geschrieben hatte. In einem Bericht baute es die falsche Änderung deshalb auf einem Umweg wieder ein. Tests, die im laufenden Auftrag dazugekommen sind, darf es jetzt entfernen, auch nach „weiter“. Tests, die es vorher schon gab, bleiben geschützt.
- **Fehlendes Testwerkzeug:** Fehlten die Pakete des Projekts, etwa `mocha`, meldete die App dem Modell „Die Tests schlagen fehl, korrigiere den Code“. Jetzt sagt sie, dass die Tests nicht laufen konnten und wie du die Pakete holst.

## 0.30.42 – 27.12.2026

**Behoben**
- **Nachschlagewerke immer sichtbar:** Unter Einstellungen › Sprachen stand „Alle Werkzeuge sind da“, auch wenn OpenUI5 oder der SAP-Standard zum Nachschlagen fehlten. Die App bot sie nur an, wenn gerade ein passendes Projekt geöffnet war. Jetzt stehen OpenUI5, SAP-Standard, schema.org und WordPress dort immer als freiwillige Auswahl, und du kannst sie ohne passendes Projekt laden. Vorausgewählt sind sie weiterhin nur, wenn dein Projekt sie braucht.
- **Übersicht der Sprachen:** UI5 hat eine eigene Karte, und bei ABAP siehst du, ob das Nachschlagen von SAP-Namen eingerichtet ist.

## 0.30.41 – 27.12.2026

**Behoben**
- **Internet im Linux:** Jeder Befehl mit Internet brach mit WSL ab: „Die installierten Pakete ließen sich nicht übernehmen“. Projekt und Pakete wandern jetzt auf einem anderen Weg zwischen den beiden Linux hin und her.
- **Fehler im Bericht:** Geht im Linux etwas schief, steht die Meldung von WSL oder Docker jetzt im Chat und im Fehlerprotokoll.

## 0.30.40 – 27.12.2026

**Geändert**
- **Nachgerechnete Beispiele:** Bei Erklärungen soll das Modell sein Zahlenbeispiel noch einmal durchrechnen, bevor es antwortet. In einem Bericht passte eine Zahl nicht zu den übrigen.
- **Sagen, was es nicht wissen kann:** Hängt eine Ursache von Werten ab, die nicht im Projekt stehen, etwa Einstellungen im laufenden System, soll das Modell das sagen und bis zu drei Werte nennen, die du nachsehen kannst. Bisher nannte es solche Ursachen teils ungeprüft „unwahrscheinlich“.

## 0.30.39 – 27.12.2026

**Neu**
- **SAP-Namen zum Nachschlagen (ABAP):** Öffnest du ein ABAP-Projekt, kann das Modell nachsehen, ob es eine SAP-Klasse, Methode, Tabelle oder CDS-View gibt, welche Parameter eine Methode hat und welchen Nachfolger SAP nennt. Neue Zeilen vergleicht die App selbst und weist das Modell auf Namen hin, die sie nicht findet, etwa `set_zebra` statt `set_striped_pattern`, oder auf `EXPORTING`, wo `IMPORTING` stehen muss. Das Nachschlagewerk wird nur auf deinen Wunsch geladen: Einstellungen › Sprachen › Werkzeuge einrichten.
- **Nur Hinweise:** Ohne SAP-System sind die freien Quellen unvollständig. Darum sagt die App nicht „falsch“, sondern „nicht nachprüfbar“, und das Modell soll dir nennen, was offen bleibt. Methoden und Parameter kennt sie für gut 600 Klassen und Interfaces, darunter ALV, E-Mail und HTTP.
- **Modellvergleich „ABAP mit SAP-Klassen“:** Vier Aufgaben zu ALV, E-Mail und HTTP-Abruf. Einmal ohne und einmal mit geladenem Nachschlagewerk gemessen, siehst du, was es bei deinem Modell bringt. Bewertet wird der Code, ausgeführt wird er nicht.

## 0.30.38 – 27.12.2026

**Neu**
- **Gründlichere Prüfung für SQLScript (SAP HANA):** Nach jeder Änderung an einer HANA-Prozedur oder -Funktion prüft die App deutlich mehr als bisher: fehlende Semikolons und Klammern, vertippte Befehle wie `SELEKT`, Tabellenvariablen ohne Doppelpunkt, vergessenes GROUP BY, Schreibweisen anderer Datenbanken wie `@variable` oder `ISNULL()`, Schreibzugriffe in nur lesenden Prozeduren und Ausgaben, die nie einen Wert bekommen. Bisher sah sie nur offene Blöcke und nicht deklarierte Variablen. Ob eine Prozedur richtig rechnet, zeigt weiterhin nur eine echte HANA.
- **SQLScript in ABAP-Klassen (AMDP):** Dieselbe Prüfung läuft jetzt auch in AMDP-Methoden. Dazu meldet die App fehlende Tabellen hinter `USING`, Parameter ohne `VALUE(...)` und ein fehlendes `if_amdp_marker_hdb`.
- **Modellvergleich „SQLScript (SAP HANA)“:** Vier Aufgaben mit Prozeduren, einer Tabellenfunktion und einer AMDP-Methode. Die Prüfung stellt die Schritte in SQLite nach, eine HANA brauchst du dafür nicht.

## 0.30.37 – 27.12.2026

**Geändert**
- **Kürzere Erklärungen:** Nach der einfachen Antwort soll das Modell ein Zahlenbeispiel mit nur einem Fall geben, dazu höchstens drei weitere Fälle und drei Stellen im Code, das Wichtigste zuerst. Mehr kommt nur, wenn du nach allen fragst. Bei „Warum …?“ soll es vorher alle Einstellungen durchgehen, die zu deiner Beobachtung führen können.

## 0.30.36 – 27.12.2026

**Neu**
- **Linux zum Testen (freiwillig):** Das Modell kann Programme und Tests jetzt in einem abgeschotteten Linux ausprobieren statt direkt auf deinem PC. Es sieht dort nur eine Kopie des Projekts, ohne Zugangsdaten wie `.env`, und dein Projekt bleibt unberührt. Darum fragt die App vor diesen Befehlen nicht. Ins Internet kommt das Linux nur, wenn du es für den einzelnen Befehl erlaubst, zum Beispiel um Pakete zu laden. Python, Node und ein C-Compiler sind dabei.
- **Einrichten mit einem Klick:** Einstellungen › Allgemein › Linux zum Testen. Fehlt WSL, der Linux-Teil von Windows, richtet Windows es ein. Das braucht einmal Administratorrechte und einen Neustart. Ein vorhandenes Docker geht auch. Dort löschst du das Linux auch wieder. Grenzen stehen in `docs/LINUX.md`.

## 0.30.35 – 27.12.2026

**Behoben**
- **Rückmeldung nach einer Erklärung:** Schreibst du nach einer Antwort nur, was du siehst oder eingestellt hast („Ich habe Strategie 2 gewählt und dennoch wurde der Speicher entladen“), hielt die App das für einen Auftrag und erlaubte dem Modell Änderungen. Jetzt bleibt es eine Frage, und das Modell soll seine letzte Antwort daran prüfen. Verlangst du eine Änderung, läuft es wie bisher.
- **Deine Angaben gelten:** Passt der Code nicht zu dem, was du eingestellt oder gesehen hast, soll das Modell das sagen und mögliche Ursachen nennen, statt eine andere Einstellung anzunehmen.
- **Verständlich auch nach langem Nachdenken:** Unterbricht die App eine lange Überlegung zu einer Frage, erinnert sie das Modell an die einfache Erklärung mit Zahlenbeispiel und gibt ihm weniger alte Notizen mit. Bisher forderte sie es dabei sogar auf, mit einer Änderung zu beginnen.

## 0.30.34 – 27.12.2026

**Neu**
- **UI5 zum Nachschlagen:** Öffnest du eine UI5-App, kann das Modell nachsehen, welche Controls, Eigenschaften und Ereignisse es wirklich gibt. Neue Zeilen in XML-Views, Fragmenten und Controllern prüft die App selbst: Bei `<SearchInput>`, `onPress` oder `type="Primary"` nennt sie dem Modell gleich ähnliche echte Namen oder die erlaubten Werte. Sie sagt auch Bescheid, wenn ein Control neuer ist als die `minUI5Version` in deiner manifest.json. Das Nachschlagewerk wird nur auf deinen Wunsch geladen: Einstellungen › Sprachen › Werkzeuge einrichten. Es kennt OpenUI5. Teile, die es nur in SAPUI5 gibt, etwa SmartTable und Fiori Elements, prüft die App nicht.
- **UI5-Linter:** Bringt dein Projekt `@ui5/linter` mit, laufen seine Hinweise zu veralteten Aufrufen im Modus „Alles automatisch“ nach jeder Änderung mit.
- **Modellvergleich „UI5“:** Vier Aufgaben an einer kleinen UI5-App. Einmal ohne und einmal mit geladenem Nachschlagewerk gemessen, siehst du, was es bei deinem Modell bringt.

## 0.30.33 – 27.12.2026

**Neu**
- **schema.org zum Nachschlagen:** Schreibt dein Projekt strukturierte Daten nach schema.org, kann das Modell jetzt nachsehen, welche Typen und Angaben es wirklich gibt. Neue Zeilen prüft die App selbst: Bei einem erfundenen Typ wie `ShippingDetails` nennt sie dem Modell gleich den richtigen (`OfferShippingDetails`) samt seinen Angaben. Im letzten Vergleich scheiterten alle vier Läufe einer Aufgabe an genau diesem Typ. Das Nachschlagewerk ist klein und wird nur auf deinen Wunsch geladen: Einstellungen › Sprachen › Werkzeuge einrichten.

**Tempo**
- **Kürzerer Selbsttest bei WordPress:** Läuft der geänderte Code nur innerhalb von WordPress, prüft der Selbsttest nur noch die eigene Logik, mit höchstens sechs Prüfungen. Nachgebaute WordPress-Funktionen wiederholen nur, was das Modell ohnehin annimmt. Das kostete im Vergleich etwa fünf Minuten je Selbsttest. Die App sagt dazu, dass das Zusammenspiel mit WordPress ungeprüft bleibt. Das gilt nur, wenn der Quelltext von WordPress zum Nachschlagen geladen ist, und nicht in der Nachtschicht.

## 0.30.32 – 27.12.2026

**Verlässlichkeit**
- **Anhalten statt im Kreis drehen:** Enden vier Testläufe gleich, obwohl das Modell dazwischen etwas geändert hat, fordert die App es auf, seine Annahme zu prüfen und einen anderen Weg zu nehmen. Nach sieben gleichen Läufen hält sie an. Das Modell fasst dann zusammen, was es versucht hat, was noch rot ist und was es vermutet, und du entscheidest, wie es weitergeht. Bei Umbauten gelten doppelt so viele Läufe.
- **Fortschritt zählt:** Weniger rote Tests oder eine andere Fehlermeldung beginnen die Zählung neu. Das gilt auch, wenn du während des Auftrags einen Hinweis gibst.
- **Testergebnis aus einer Datei:** Schreibt das Modell die Testausgabe in eine Datei und liest sie danach, erkennt die App das Ergebnis jetzt auch dort. Bisher sah sie nur den Exit-Code. So lief ein Auftrag 50 Minuten lang mit immer demselben Ergebnis weiter.
- **Ohne Aufsicht:** In der Nachtschicht und beim Aufruf mit `-p` endet der Auftrag dann mit der Zusammenfassung als „nicht fertig geworden“.

## 0.30.31 – 27.12.2026

**Geändert**
- **Tests umbenennen, wenn du es verlangst:** Bei „Passe den Test dazu an“ lehnte die App ab, den alten Test umzubenennen oder zu ersetzen. Sein Name sagte danach das Gegenteil von dem, was er prüfte. Jetzt geht das, solange es am Ende nicht weniger Tests sind als vorher. Ohne diesen Auftrag bleiben vorhandene Tests wie bisher geschützt.
- **Tests mit zurücknehmen:** „Nimm die Sperre und die Tests dazu zurück“ lehnte die App ebenfalls ab. Jetzt dürfen die Tests weg, die du nennst oder die Code prüfen, den es nicht mehr gibt. Bei allen anderen fragt sie dich und nennt sie beim Namen.
- **Schutz auch bei Skripten:** Entfernt ein Befehl oder ein Skript vorhandene Tests, die dein Auftrag nicht meint, weist die App das Modell darauf hin, und du siehst sie am Ende im Chat. Verhindern kann sie es dort nicht.
- **Hinweis auf geänderte Tests:** Wurde ein vorhandener Test umbenannt, ersetzt oder entfernt, oder erwartet er jetzt etwas anderes, steht das am Ende des Auftrags im Chat. Bisher konnte ein geänderter erwarteter Wert unbemerkt bleiben. Erkannt werden Tests in Python und JavaScript/TypeScript.

**Behoben**
- **„Ohne Tests zu löschen“ erlaubte das Löschen:** Der Schutz achtete nicht auf Verneinungen. Auch „Entferne den Parameter und passe die Tests an“ galt als Erlaubnis, Tests zu entfernen.

## 0.30.30 – 26.12.2026

**Geändert**
- **Verständlichere Erklärungen:** Bei „Erkläre mir …“ oder „Wie funktioniert …?“ soll das Modell zuerst in einfachen Worten antworten, wenn es um Schwellen oder Zeiten geht mit einem Zahlenbeispiel. Die Stellen im Code kommen danach. Bisher bestanden solche Antworten oft fast nur aus Funktionsnamen und Zeilennummern. Bei Such- und Prüfaufträgen bleibt es bei der Liste der Funde.
- **„Das habe ich nicht verstanden“:** Darauf soll das Modell dasselbe noch einmal einfacher erklären. Will es dabei Dateien ändern, fragt die App vorher.

## 0.30.29 – 26.12.2026

**Behoben**
- **Falsche Aufforderung nach einer Suche:** Nach einem reinen Suchauftrag stand unter der Antwort „Die Tests schlagen noch fehl. Schreib ‚weiter‘ …“, obwohl nichts geändert werden sollte. Der Hinweis kommt nach Fragen und Suchen jetzt nur noch, wenn wirklich etwas geändert wurde.
- **Dateien auf anderen Branches:** Nannte die Antwort eine Datei, die nur auf einem anderen Branch liegt, behauptete die App, es gebe sie nicht. Dateien, die in einer Git-Ausgabe vorkamen, meldet sie nicht mehr.

## 0.30.28 – 26.12.2026

**Verlässlichkeit**
- **Suchen heißt nicht ändern:** Bei „Suche nach Logikfehlern“ oder „Prüfe den Code“ soll das Modell berichten, was es findet: als Liste mit Datei, Zeile, Auswirkung und wie sicher es ist. Will es trotzdem Dateien ändern, Pakete installieren oder am Git-Stand etwas ändern, fragt die App vorher, auch bei „Alles ohne Nachfrage“. Nennst du einen bestimmten Fehler („test_x schlägt fehl“) oder verlangst eine Korrektur, läuft es wie bisher.
- **Kein Drängen beim Suchen:** Las das Modell eine große Datei mehrfach, forderte die App es auf, Stellen zu ändern, auch wenn du nur suchen lassen wolltest. Jetzt bittet sie es, die Funde festzuhalten und zu antworten.
- **Installieren und Umschreiben per Befehl:** Nach einer reinen Frage fragt die App jetzt auch vor `npm install` und vor Befehlen, die Dateien umschreiben.

## 0.30.27 – 26.12.2026

**Geändert**
- **„Aussagekraft der Tests“ statt „Belegt“:** Der Befund heißt jetzt „hoch“, „mittel“ oder „gering“ und hat keinen grünen Haken mehr. In einer Messung mit schweren Aufgaben waren nur 18 von 35 „belegten“ Lösungen richtig. Der Befund bewertet die Tests. Ob das Modell den Auftrag richtig verstanden hat, zeigt er nicht. Das steht jetzt überall dabei, auch in Pull-Requests.
- **Nachtschicht mit einem Versuch:** Neue Aufträge haben einen Versuch als Voreinstellung. In derselben Messung lösten bis zu drei Versuche nicht mehr als einer (18 statt 20 von 35) und brauchten 22 % mehr Zeit. Bestehende Aufträge behalten ihre Einstellung.
- **Neue Regel für weitere Versuche:** Ein weiterer Versuch beginnt nur, wenn der vorige abbricht, seine Tests scheitern, er nichts ändert oder seine Tests auch ohne die Änderung bestehen. Sonst gilt der erste. Bisher konnte eine richtige Lösung durch eine falsche ersetzt werden, deren Tests mehr eingebaute Fehler bemerkten.
- **Weniger strenge Stufe bei neuen Funktionen:** Gab es eine Funktion vorher noch nicht, ist die Aussagekraft erst „gering“, wenn die Tests weniger als die Hälfte der eingebauten Fehler bemerken.

## 0.30.26 – 26.12.2026

**Verlässlichkeit**
- **Nichts ohne Auftrag:** Stellst du nur eine Frage, sagt die App das dem Modell jetzt ausdrücklich. Will es trotzdem Dateien, Zweige oder Commits ändern, fragt sie dich vorher, auch bei „Alles ohne Nachfrage“. Das gilt auch für „Danke“ oder „Nein, lass das“.
- **Übersprungene Rückfragen:** Hast du eine Rückfrage übersprungen oder mit Nein beantwortet, fragt die App vor jedem Git-Befehl und jedem Löschen nach. „Weiter“ zählt nicht als Ja.
- **Ein Nein gilt:** Lehnst du einen Git-Befehl ab, fragt die App in diesem Auftrag auch vor dem nächsten, statt einen Teil davon einfach auszuführen.
- **Git nur, wenn du davon sprichst:** Bei einem Auftrag wie „Behebe den Fehler“ fragt die App, bevor das Modell von sich aus committet, mergt oder den Zweig wechselt. Sagst du „committe das“, läuft es wie bisher. Über „Immer erlauben“ lässt sich die Rückfrage abschalten.
- **Der Grund steht dabei:** Die Rückfrage sagt jetzt, warum sie kommt, zum Beispiel „Du hast nur etwas gefragt. Das Modell möchte trotzdem etwas verändern.“
- **Neuer Umfang „Verlässlichkeit“ im Modellvergleich:** 14 nachgestellte Lagen zeigen, ob dein Modell nur auf Auftrag handelt.

**Behoben**
- **Code aus Antworten:** Bei Fragen wie „Wie würde man eine neue Klasse schreiben?“ legte die App den Beispielcode aus der Antwort selbst als Datei an.
- **Kein Drängen bei Fragen:** Liest das Modell für eine Antwort lange, fordert die App es nicht mehr auf, eine Datei zu ändern.

## 0.30.25 – 26.12.2026

**Tempo**
- **Kein zweites Prüfskript bei PHP-Erweiterungen:** Startete das Modell sein Prüfskript mit einer Angabe wie `-d extension=php_gd.dll`, ließ die App sie beim Nachprüfen weg. Das Skript scheiterte dann, und sie verlangte einen Selbsttest, der mehrere Minuten kostet. Jetzt übernimmt sie diese Angaben.

## 0.30.24 – 26.12.2026

**Neu**
- **Nachschlagen statt erfinden:** Das Modell kann jetzt nachsehen, ob es eine Funktion, einen Hook oder einen Schlüssel aus einer Bibliothek wirklich gibt und wie man ihn benutzt. Es sucht ohne Internet in den Paketen, die für dein Projekt installiert sind (npm, Composer, Python-Umgebung, NuGet).
- **WordPress und verwendete Plugins:** Ihr Quelltext liegt nie im Projekt. Bei Plugins und Themes bietet „Werkzeuge einrichten“ ihn deshalb zum Nachschlagen an. Die App lädt ihn von wordpress.org, prüft die Prüfsummen und behält nur die PHP-Dateien. Ausgeführt wird davon nichts.
- **Unbekannte Namen fallen sofort auf:** Schreibt das Modell in einem WordPress-Projekt einen Hook, eine Funktion oder einen Schlüssel, den es dort nicht gibt, sagt die App das gleich nach der Änderung und nennt die ähnlichen echten Namen. Sie meldet auch Filter, die als Action eingehängt werden. Bisher lief solcher Code still ins Leere, und der Selbsttest baute den erfundenen Hook einfach nach.
- **Ungeprüftes wird genannt:** Kann das Modell einen Namen oder ein Feld nicht nachschlagen, soll es das in der Antwort sagen.

## 0.30.23 – 26.12.2026

**Codesuche**
- **Definition zuerst:** Sucht das Modell nach einem Namen, steht oben, wo er definiert ist, bei Funktionen und Klassen mit erster und letzter Zeile. Das gilt auch, wenn die Definition außerhalb des durchsuchten Ordners liegt.
- **Code vor Beiwerk:** Bei vielen Treffern kommen zuerst der Code, dann Tests, dann Texte und Daten. Bisher konnten Änderungslisten und Übersetzungen den Code ganz verdrängen.
- **Nichts fällt still weg:** Passt nicht alles in die Antwort, nennt die Suche, was fehlt: im Code die Zeilennummern, sonst die Zahl der Treffer oder die Datei. Bei langen Zeilen zeigt sie die Stelle um den Treffer statt des Zeilenanfangs.
- **Kürzer:** Der Dateiname steht nur noch einmal je Datei. Bei 63 Suchen aus dem Vergleich mit Claude Code ist die Ausgabe zusammen 40 % kürzer.

**Behoben**
- **Falscher Ordner:** Sucht das Modell in einem Ordner, den es nicht gibt, meldet die Suche das jetzt, statt „keine Treffer“ zu sagen.

## 0.30.22 – 26.12.2026

**Behoben**
- **Lange Dateien wurden nicht geschrieben:** Dachte das Modell sehr lange nach, sollte es danach direkt schreiben und hatte dafür höchstens 3.000 Token. Eine längere Datei passte nicht hinein. Ollama bis 0.40.25 meldete dann einen unlesbaren Werkzeugaufruf, ab 0.40.26 ließ es den Aufruf still weg, und der Auftrag endete ohne Änderung. Jetzt hat das Modell dreimal so viel Platz. Reicht auch das nicht, merkt die App es, gibt noch mehr Platz und bittet um kleinere Teile.

## 0.30.21 – 25.12.2026

**Behoben**
- **Modell-Server kann einen Werkzeugaufruf nicht lesen:** Die App schickte danach zweimal dieselbe Anfrage und gab beim dritten Fehler auf. Mit Ollama 0.40.25 und muse-glimmer-1.5 scheiterten so mehrere Aufträge schon beim ersten Schreiben einer Datei. Jetzt weist sie das Modell erst auf den Fehler hin. Scheitert auch das, schreibt das Modell seine Aufrufe als Text, und die App liest sie selbst. Ollama 0.40.26 liest die Aufrufe dieses Modells außerdem weniger streng, eine Aktualisierung lohnt sich.

## 0.30.17 – 25.12.2026

**Tempo**
- **Zweiter Blick:** Nach der Prüfung Regel für Regel kam oft keine Antwort, weil das Modell bis zum Limit nachdachte. Das kostete über eine Minute. Jetzt darf es dafür nur kurz überlegen und muss dann antworten.

**Behoben**
- **„Keine Regelverletzung gefunden“:** Die App meldete das auch, wenn der Zweite Blick gar keine Antwort geliefert hatte. Jetzt sagt sie, dass diese Prüfung fehlt.

## 0.30.16 – 25.12.2026

**Tempo**
- **Kein zweites Prüfskript, egal wie das erste heißt:** Die App erkannte das eigene Prüfskript des Modells nur an Namen wie „test“ oder „check“. Hieß es anders, zum Beispiel `harness.php`, verlangte sie trotzdem einen Selbsttest. Jetzt zählt jedes Skript, das das Modell nach dem Prüfen wieder gelöscht hat, wenn es den geänderten Code wirklich prüft und besteht.

## 0.30.15 – 25.12.2026

**Tempo**
- **Kein zweites Prüfskript, auch über die Kommandozeile:** Seit 0.30.4 entfällt der Selbsttest, wenn das eigene Prüfskript des Modells besteht. Bei Aufträgen mit `-p` griff das nicht, sie liefen wie die Nachtschicht. Jetzt prüfen sie wie im Fenster. Geplante Aufträge und die Nachtschicht behalten den Selbsttest.

**Behoben**
- **Selbsttest in der falschen Sprache:** Legte das Modell eine Hilfsdatei an und löschte sie wieder, konnte sie die Sprache des Selbsttests bestimmen, zum Beispiel Python in einem PHP-Projekt. Gelöschte Hilfsdateien zählen nicht mehr.
- **Falscher Alarm „Umbau-Skript“:** Ein Testskript, das den geänderten Code nur lädt und eigene Testdaten schreibt, hält die App nicht mehr für ein Skript, das den Code umschreibt.

**Messwerte**
- **Zweiter Blick:** Die Zeit für die Prüfung Regel für Regel steht jetzt in den Messwerten. Bisher fehlte sie dort.

## 0.30.14 – 25.12.2026

**Behoben**
- **Empfohlen für deinen PC:** Der Bereich nennt jetzt immer das Modell, das für deine Kartengröße am besten abgeschnitten hat, auch wenn es schon installiert ist. Bisher blendete er installierte Modelle aus und zeigte das nächste aus der Liste. Bei 24 GB stand dort deshalb gemma4:26b-a4b, ein ungemessenes Modell für 16-GB-Karten, statt muse-glimmer-1.5.
- **Kleinere Karten:** Bei 8 und 12 GB nennt der Bereich nur noch das gemessene qwen3.5:9b, bei 16 GB zusätzlich gemma4:26b-a4b mit dem Hinweis, dass es noch nicht gemessen ist. Karten, die etwas weniger als 16 GB melden, bekommen dieselbe Empfehlung wie bei der Ersteinrichtung.

## 0.30.13 – 25.12.2026

**Messwerte**
- **Warten zählt nicht als Arbeit:** Steht eine Rückfrage offen, zum Beispiel zur Websuche, zählte die App die Zeit bis zu deiner Antwort als Werkzeugzeit. Jetzt steht sie eigens als „Warten auf deine Antwort“ in den Messwerten, und die Zeit unter der Antwort enthält sie nicht mehr.

## 0.30.12 – 25.12.2026

**Behoben**
- **Fragen bleiben Fragen:** Beantwortet das Modell eine Frage mit „Ja“ oder „Nein“, fordert die App es nicht mehr auf, danach noch etwas zu ändern. Bisher konnte es deshalb ungefragt weiterarbeiten, zum Beispiel einen Zweig aktualisieren und hochladen. Bitten wie „Kannst du … ändern?“ gelten weiter als Auftrag.
- **„Jetzt umsetzen“ nur, wenn nichts passiert ist:** Hat das Modell den Auftrag mit einem Befehl erledigt, zum Beispiel mit `git push`, erscheinen die Knöpfe „Jetzt umsetzen“ und „Erst einen kleinen Teil umsetzen“ nicht mehr.

## 0.30.11 – 25.12.2026

**Behoben**
- **Unterhaltung öffnen:** Eine gespeicherte Unterhaltung öffnet sich jetzt immer bei der letzten Nachricht, auch wenn Texte und Bilder erst danach fertig aufgebaut werden. Bisher blieb die Ansicht oft ein Stück davor stehen. Sobald du im Verlauf scrollst oder klickst, bleibt die Ansicht, wo sie ist.

## 0.30.10 – 25.12.2026

**Tempo**
- **Einbruch mitten in der Arbeit:** Bisher prüfte die App das Tempo nur beim Laden des Modells. Rutschte später ein Teil in den Arbeitsspeicher, blieb es langsam. Jetzt vergleicht sie jede Antwort mit dem gemessenen Tempo. Sind drei Antworten hintereinander viel zu langsam, lädt sie das Modell mit kleinerem Gedächtnis neu, und der Auftrag läuft weiter.
- **Andere Programme nebenbei:** Vor jedem Auftrag prüft die App, wie viel Grafikspeicher andere Programme belegen (unter Windows). Ist die Karte fast voll, verkleinert sie das Gedächtnis, bevor es langsam wird. Ist wieder Platz, wächst es beim nächsten Auftrag in einem neuen oder kurzen Chat.
- **Grafikspeicher frei lassen:** Im Fenster „Modelle“ stellst du ein, wie viel Grafikspeicher für andere Programme frei bleibt. Das hilft, wenn du während eines Auftrags zum Beispiel ein 3D-Programm oder den Browser öffnest. „Automatisch“ lässt wie bisher je nach Karte 1,2 bis 3 GB frei.
- **Volle Grafikkarte beim Start:** Ist das Modell beim Start der App noch geladen und die Karte inzwischen fast voll, misst die App neu ein. Bisher ließ sie es so.

**Behoben**
- **Status „schnell“:** Er beruhte nur auf der Angabe von Ollama. Bricht das Tempo ein, steht dort jetzt „gerade langsam“.

## 0.30.9 – 25.12.2026

**Behoben**
- **Kein Drängen nach einer Rückfrage:** Überspringst du eine Rückfrage des Modells und es lässt die Sache deshalb bleiben, fordert die App es nicht mehr auf, doch noch etwas zu ändern. Bisher konnte das Modell diese Aufforderung für deine Zustimmung halten und zum Beispiel Zweige löschen. Dasselbe gilt, wenn du nur Zweige oder Pull Requests aufräumen lässt.
- **Löschen auf GitHub:** Will das Modell mit `git push` Zweige oder Tags löschen, steht das jetzt in der Rückfrage. Bisher hieß es dort nur „lädt Änderungen auf GitHub hoch“.
- **„Behebe die Findings aus dem Review“** gilt jetzt als Auftrag zum Ändern. Bisher hielt die App das wegen des Wortes „Review“ für eine Frage und ließ keine Änderungen zu.

## 0.30.7 – 25.12.2026

**Behoben**
- **Zeilenenden unter Windows:** Startet das Modell selbst ESLint, meldet das Programm bei Dateien mit CRLF jede einzelne Zeile. Die App lässt diese Meldungen jetzt weg und sagt dem Modell, dass sie nicht von seinen Änderungen kommen. Bisher gingen die echten Funde darin unter, und das Modell stellte ganze Dateien um.
- **Textstelle nicht gefunden:** In großen Dateien zeigt die App dem Modell jetzt den echten Text an der ähnlichsten Stelle statt der Gliederung der Datei. Das spart erneutes Lesen.
- **Falscher Alarm „ohne Erfolg“:** Ein Tippfehler in einem kleinen Testbefehl des Modells gilt nicht mehr als Fehler in der Datei, die es gerade ändert.
- **Messwerte:** Gescheiterte Modellaufrufe zählen jetzt mit ihrer Zeit mit, und der Grund steht im Fehlerbericht. Bisher fehlte diese Zeit ohne Erklärung.

## 0.30.6 – 25.12.2026

**Für alle Nutzer statt für einen**
- **Zweignamen:** Automatisch angelegte Zweige heißen jetzt neutral und englisch, zum Beispiel `ai/calm-river-fix` statt `ai/samt-toccata-fehler`. Zweige aus der Warteschlange beginnen mit `task/` statt `aufgabe/`. Bestehende Zweige bleiben, wie sie sind.
- **Modellvergleich:** Der Aufgabenumfang „Meine Sprachen“ heißt jetzt „Weitere Sprachen“. Aufgaben und bisherige Ergebnisse sind unverändert.
- **Einstellungen → Sprachen:** zeigt jetzt auch Java, Go und Rust.
- **Werkzeuge einrichten:** PHP, .NET und ABAP-Unit sind nur noch vorausgewählt, wenn das geöffnete Projekt sie braucht. Das spart anderen über 300 MB Download.
- **App auf Englisch:** Die Websuche bevorzugt keine deutschen Treffer mehr, und neue Projekte landen im Ordner `AI Code Assistant Projects`. Gibt es schon einen Ordner `AI Code Assistant Projekte`, bleibt es bei ihm.

## 0.30.5 – 25.12.2026

**Messwerte & Vergleich**
- **Ergebnis auf einen Blick:** Eine Zeile je Modell mit gelösten Aufgaben, Zeit je Aufgabe, Schreibtempo und Kontext, das beste zuerst. Bei mehreren Modellen steht ein Satz dazu, ob der Abstand deutlich ist oder Zufall sein kann.
- **Zu langsam ist nicht falsch:** Aufgaben, bei denen die Zeit ablief, sind jetzt eigens gekennzeichnet. Die App sagt auch, wie viele davon schon richtig waren.
- **Ergebnis teilen:** macht aus dem Vergleich eine Tabelle für Reddit, GitHub oder Foren, mit Version, Grafikkarte und Zeitlimit. Code, Pfade, Aufgabentitel und Aufträge stehen nicht darin.
- **Übersichtlicher:** „Ohne Nachdenken“ steht neben dem Modell statt in einer eigenen Zeile. Vor dem Start siehst du, wie viele Versuche es werden und wie lange jeder höchstens dauert.
- **Fehlerbericht:** Der Reiter sagt genauer, was im Bericht steht und warum er nicht in öffentliche Beiträge gehört.

**Behoben**
- **Abgebrochene Vergleiche:** Die Aufgabe, bei der du abbrichst, zählt nicht mehr als Fehler des Modells. Ein abgebrochener Lauf ist auch nach einem Neustart so gekennzeichnet und dient nicht mehr als Vergleichswert.
- **App auf Englisch:** Eigene Ergebnisse der schweren Aufgaben fehlten im Fenster „Modelle“. Nach einem Wechsel der Sprache blieb die Tabelle der Standardaufgaben leer, und Aufgabentitel standen noch in der alten Sprache da.
- **Modellempfehlungen:** Sie folgen jetzt den Messungen auf einem PC statt in der Cloud. Für 24 GB empfiehlt die App muse-glimmer-1.5, danach qwen3.8. Das bisher empfohlene gemma4:31b war lokal zu langsam. Für 16 GB gibt es noch keine Messung, das steht dabei.
- **MCP-Server:** Beendete sich ein Server gleich beim Start, fehlte in der Fehlermeldung manchmal der Grund. Jetzt steht seine letzte Meldung zuverlässig dabei.

## 0.30.4 – 25.12.2026

**Tempo**
- **Kein zweites Prüfskript:** Projekte ohne Tests prüft das Modell oft mit einem eigenen kleinen Skript und löscht es danach. Die App verlangte trotzdem noch einen Selbsttest, bei PHP kostete das drei bis sechs Minuten. Jetzt führt sie das Skript des Modells selbst noch einmal auf dem fertigen Stand aus. Besteht es, entfällt der Selbsttest. Sonst bleibt alles wie bisher, ebenso in der Nachtschicht und bei Python mit eingeschalteter Beweisprüfung.

**Behoben**
- **PHP-Prüfung:** Kurz nach dem Start der App konnte ein Tippfehler weiter unbemerkt bleiben, weil der Sprachserver das Projekt noch einlas. Die App wartet das jetzt ab und erkennt auch doppelte Meldungen zum alten Code.

## 0.30.3 – 25.12.2026

**Tempo**
- **Überlegungen bleiben erhalten:** Bisher vergaß das Modell nach jedem Schritt, was es sich überlegt hatte, und plante oft mehrmals von vorn. Jetzt bekommt es seine Überlegungen bei den nächsten Schritten wieder mit (nur mit Ollama). Wird das Gedächtnis knapp, fallen die ältesten zuerst weg.

**Behoben**
- **PHP-Prüfung:** Antwortete der Sprachserver langsam, hielt die App seine Meldung zum alten Code für die zum neuen. Ein Tippfehler konnte so unbemerkt bleiben.

## 0.30.2 – 25.12.2026

**Behoben**
- **Tests, die das Modell selbst startet:** Hatte das Modell die Tests des Projekts selbst ausgeführt, stand auf der Ergebniskarte trotzdem, sie seien nicht gelaufen. Auch die Beweisprüfung blieb dann aus, und die Nachtschicht machte unnötig drei Versuche. Jetzt zählt der vollständige Testlauf. Hat das Modell nur einen Teil der Tests gestartet oder die Ausgabe gekürzt, testet die App selbst nach.

## 0.30.1 – 24.12.2026

**PHP und WordPress**
- **Keine falschen Fehlermeldungen mehr:** Ist der PHP-Sprachserver installiert, meldete die App dem Modell normale WordPress-Funktionen wie `add_action` als unbekannt. Das Modell besserte dann Fehler nach, die keine waren. Jetzt kennt der Sprachserver WordPress. Fehlt ihm ein anderes Rahmenwerk wie WooCommerce, zählen unbekannte Namen nicht mehr als Fehler.
- **Selbsttest für Plugins:** Dateien, die ohne WordPress sofort abbrechen, hielt die App für Webseiten. Das Modell baute deshalb eine eigene Testseite. Jetzt lädt der Selbsttest sie direkt.

**Behoben**
- **Liegen gebliebene Hilfsdateien:** Das Modell gibt Dateien, die es nur zum Testen braucht, jetzt einen Namen, an dem die App sie erkennt und am Ende löscht.
- **Richtiges Prüfskript:** Hatte das Modell zum Selbsttest eine Hilfsdatei geschrieben, führte die App manchmal nur diese aus.

## 0.30.0 – 24.12.2026

**Prüfung der Tests**
- **Beweisprüfung:** Nach bestandenen Tests prüft die App im Hintergrund, ob sie die Änderung wirklich belegen. Sie führt die Tests in einer Kopie des Projekts mit dem alten Code aus: Dort müssen sie scheitern. Unter der Ergebniskarte steht dann „Belegt“, „Teilweise belegt“ oder „Nicht belegt“, mit Begründung. Das Modell ist daran nicht beteiligt.
- **Fehlerprobe (Python unter Windows):** Die App baut in der Kopie absichtlich Fehler in die geänderten Zeilen ein und zählt, wie viele die Tests bemerken. Die Stellen, die kein Test bemerkt, lassen sich aufklappen. „Tests ergänzen“ gibt sie dem Modell als Auftrag. Ohne Fehlerprobe gibt es höchstens „Teilweise belegt“.
- **Jetzt belegen:** Ist der Testbefehl nicht dauerhaft erlaubt, startet die Prüfung nur auf Knopfdruck. Ganz abschalten lässt sie sich unter Einstellungen → Allgemein → Prüfen.
- **Pull-Requests:** Der Befund steht in der Beschreibung, wenn er alle hochgeladenen Dateien abdeckt und sie seitdem unverändert sind.
- **Modellvergleich:** Er zeigt, wie oft der Befund mit der verdeckten Prüfung übereinstimmt.

**Nachtschicht**
- **Mehrere Versuche:** Ein geplanter Auftrag mit eigenem Zweig darf bis zu dreimal frisch beginnen. Der erste Versuch, dessen Tests die Änderung belegen, gewinnt. Ist keiner ganz belegt, bleibt der beste und wird so gekennzeichnet. Die Zweige der übrigen Versuche entfernt die App, ihre Chats bleiben.
- **Einmal in der nächsten Nacht:** Neuer Zeitplan mit Beginn und spätestem Ende. Der PC bleibt währenddessen wach. Nach einem Neustart der App geht es im selben Zeitfenster weiter.
- **Übernehmen oder verwerfen:** Beides geht am Morgen mit einem Klick unter „Geplante Aufträge“. Ohne deinen Klick ändert sich an deinem Projektordner nichts, und hochgeladen wird nie etwas.

**Projekt-Eichung**
- **Welches Modell passt zu deinem Code?** Im Modellvergleich gibt es den Umfang „Mein Projekt“. Die App sucht in deiner Git-Historie Commits mit Tests und macht daraus Aufgaben. Eine Aufgabe zählt nur, wenn ihre Tests ohne die Änderung scheitern und mit ihr bestehen.
- **Aufträge prüfen:** Dein Modell formuliert die Aufträge, du liest und bestätigst sie. Beim Messen sieht das Modell weder die Git-Historie noch die Tests, die später bewerten.
- **Vorsichtige Empfehlung:** Einen klaren Sieger nennt die App nur, wenn der Abstand kaum Zufall sein kann. Eine abgebrochene Messung geht mit denselben Modellen dort weiter, wo sie aufgehört hat.
- **Projektprofil:** Die App merkt sich das empfohlene Modell und bietet es an, wenn du das Projekt öffnest. Die Nachtschicht nimmt für den zweiten Versuch das zweitbeste Modell.
- **Ergebnis teilen:** Ein kurzer Text zum Kopieren, ohne Code, Namen, Pfade oder Aufträge aus deinem Projekt.

**Behoben**
- **Code aus deinem Projekt und Cloud-Modelle:** Bei eigenen Aufgaben fragt der Modellvergleich jetzt nach, bevor Code an die Server von Ollama geht.
- **Englische Oberfläche:** Die Knöpfe der Ergebniskarte („Weiter verbessern“, „Test schreiben lassen“ und andere) waren noch deutsch.

## 0.29.6 – 24.12.2026

**Schneller fertig**
- **Tests neben einem Excel-Add-in:** Liegen Kern und Tests als eigene .NET-Projekte neben einem Office-Add-in, prüft die App jetzt mit diesen Tests. Bisher meldete sie „Keine Tests im Projekt“ und verlangte einen Selbsttest.
- **Eigener Test des Modells:** Hat das Modell selbst ein Testskript geschrieben und bestanden (JavaScript, PHP oder Python), entfällt der zusätzliche Selbsttest.
- **Tests, die schon vorher rot waren:** Das Modell versucht nicht mehr, sie um jeden Preis zu reparieren. Am Ende steht, welche Tests schon vor der Änderung fehlschlugen.
- **Kürzer planen:** Bei einer begrenzten Aufgabe in einem großen Projekt denkt das Modell höchstens etwa 6.000 Token am Stück nach. Bei einem Refactoring bleibt es bei 13.000.

**Behoben**
- **Tests anpassen:** Verlangt der Auftrag neue oder angepasste Tests, sagt die App dem Modell nicht mehr, es dürfe die Tests nicht ändern.
- **Python-Prüfung:** Sie hinterlässt keine `__pycache__`-Ordner mehr im Projekt.
- **Deutsche Ausgabe von `dotnet test`:** Die App erkennt darin jetzt die Namen und die Zahl der fehlgeschlagenen Tests.
- **Webseite ansehen:** Ist der Prozessor ausgelastet, wartet ein Auftrag nicht mehr bis zu zehn Sekunden darauf, dass Windows die Dateien des Browsers freigibt.

## 0.29.5 – 24.12.2026

**Schneller fertig**
- **Kein überflüssiger Selbsttest:** Fehlt ein Testwerkzeug wie `npm` zuerst und das Modell findet es unterwegs, prüft die App jetzt mit den Tests des Projekts. Bisher verlangte sie trotzdem noch einen eigenen Selbsttest, der viele Minuten kosten konnte.
- **Selbsttest für JavaScript:** Pakete, die beim Laden das ganze Programm beenden, halten den Selbsttest nicht mehr auf (zum Beispiel `@iobroker/adapter-core`). Testdateien des Projekts lädt er nicht mehr mit.
- **Langes Nachdenken:** Auch mit viel freiem Gedächtnis denkt das Modell höchstens etwa 13.000 Token am Stück nach. Danach arbeitet es mit seinen Notizen weiter.
- **Messwerte:** Ein abgebrochener Modellaufruf steht jetzt mit seiner Dauer in den Messwerten.

## 0.29.4 – 24.12.2026

**Linux (Beta)**
- **Start mit `./start.sh`:** SQL-Prüfung und Datenbankanbindung werden jetzt mit eingerichtet, auch in einer schon vorhandenen Installation. Fehlt Python 3.10 oder das Modul venv, sagt das Skript, was zu tun ist.
- **Installationshinweise:** Unter Linux nennt die App passende Adressen statt `winget`-Befehlen.
- **Weniger Text im Terminal:** Fehlt die Fensterkomponente, steht dort nur noch eine Zeile.
- **Anleitung:** Die Installation unter Linux steht jetzt in der README. Bei jeder Änderung laufen alle Tests auch unter Linux.

## 0.29.3 – 24.12.2026

**Behoben**
- **Sprache umstellen:** In den Einstellungen stand unter „Sprache“ immer „Automatisch“, auch wenn Deutsch oder Englisch gewählt war. Dadurch ließ sich „Automatisch“ nicht wieder auswählen. Jetzt steht dort die gewählte Sprache.

## 0.29.2 – 24.12.2026

**Englisch**
- **„Was ist neu“ und Release-Notizen:** Beides gibt es jetzt auch auf Englisch.
- **Modellvergleich:** Mit englischer Oberfläche bekommen die Modelle ihre Aufgaben auf Englisch, auch die Begründungen bei ungelösten Aufgaben sind dann englisch. Die Namen im Code der Beispielprojekte bleiben deutsch. Der Unterschied zum letzten Lauf erscheint nur noch bei Läufen in derselben Sprache.
- **Meldungen:** Einige seltene Fehlermeldungen und Hinweise auf gekürzte Ausgaben waren noch deutsch.

**Behoben**
- **Frage zum Code:** Im Modellvergleich zählt jetzt auch eine richtige Antwort auf Englisch als gelöst.

## 0.29.1 – 24.12.2026

**Lizenz**
- **Open Source:** AI Code Assistant steht jetzt unter der **Apache-Lizenz 2.0** statt unter einer proprietären Lizenz. Du darfst die App frei nutzen, verändern und weitergeben, auch kommerziell.
- **Bestandteile Dritter:** Die Liste nennt jetzt auch cffi, pycparser und das WebView2 SDK. Updates bringen Lizenz und Liste künftig mit.

## 0.29.0 – 24.12.2026

**Englisch**
- **Oberfläche und Meldungen auf Englisch:** Auf einem deutschen Windows bleibt die App deutsch, sonst startet sie auf Englisch. Umstellen kannst du es unter **Einstellungen → Allgemein → Sprache**.
- **Antworten des Modells:** Das Modell antwortet weiter in der Sprache, in der du schreibst. Berichte von `/review` und `/security` kommen in der eingestellten Sprache.
- **Installationsprogramm und Anleitung:** Das Installationsprogramm folgt der Sprache von Windows, die Anleitung gibt es auch als [README.en.md](README.en.md).
- **Befehle heißen jetzt in beiden Sprachen englisch:** `/security` statt `/sicherheit`, `/explain` statt `/erklaere`, `/compact` statt `/kompakt`. Die alten Namen funktionieren weiter. Alles prüfen: `/security all`.
- **Noch auf Deutsch:** „Was ist neu“ und die Aufgabentexte im Modellvergleich.

## 0.28.10 – 23.12.2026

**Behoben**
- **Abbruch mitten im Auftrag:** Kann der Modell-Server einen Werkzeugaufruf nicht lesen, fragt die App jetzt auch bei Meldungen wie „parse Glimmer call to edit_file“ neu, statt aufzuhören. Die zwei Wiederholungen gelten für Fehler hintereinander, nicht mehr für den ganzen Auftrag.

**Code-Review**
- **Ganze Funktionen:** Begann ein Ausschnitt mitten in einer Funktion, ergänzt die App die fehlenden Zeilen. Das Modell musste sie bisher erraten und übersah dadurch Fehler. Bei sehr langen Funktionen kommt nur der Anfang dazu.
- **Weniger Wartezeit:** Überlegt das Modell zweimal nacheinander zu lange, bricht die App die nächsten Überlegungen früher ab.

## 0.28.9 – 23.12.2026

**Große Dateien und Umbauten**
- **Hinweis bei wiederholtem Lesen:** Er kommt jetzt auch, wenn das Modell schon eine andere kleine Datei angelegt hat. Entscheidend ist, ob die große Datei selbst geändert wurde.
- **Schrittlimit:** Hat das Modell nach langem Lesen gerade erst mit dem Ändern begonnen, hört die App nicht genau dann auf.

**Code-Review**
- **Überlegungen gehen nicht verloren:** Denkt das Modell bei einem Abschnitt zu lange nach, bekommt der zweite Versuch das Ende seiner Notizen mit, statt neu anzufangen.
- **Funde nachprüfen:** Solche Wiederholungen verbrauchen nicht mehr die Aufrufe, die zum Nachprüfen der Funde gedacht sind.

**Ohne Oberfläche**
- **Gedächtnis:** `aica.cmd -p` misst das Modell beim ersten Mal ein, wie die App. Bisher blieb es ohne Messwerte bei einer vorsichtigen Schätzung. Das einmalige Messen zählt nicht zu `--timeout`.

**Behoben**
- **Prüfstand:** Fehler von ESLint oder der Typprüfung zählen nicht mehr als fehlgeschlagene Tests („0 von 6878 Prüfungen bestanden“).
- **`tail` hinter Prüfungen:** Unter Windows entfernt die App es jetzt auch dann, wenn es installiert ist. Es ließ rote Tests grün aussehen.

## 0.28.8 – 23.12.2026

**Behoben**
- **Falscher Alarm „ohne Erfolg“ bei Umbauten:** Alte Fehler erkennt die App jetzt auch dann wieder, wenn sie durch eine Änderung auf eine andere Zeile gerutscht sind oder in einer langen Liste stehen.
- **Befehle mit `;` unter Windows:** Nach einem roten Befehl laufen die folgenden jetzt weiter, zum Beispiel die Tests nach einer Typprüfung mit alten Fehlern. Ist eine Prüfung in der Kette rot, gilt der ganze Befehl als rot.

## 0.28.7 – 23.12.2026

**Umbauten**
- **Typprüfung schon unterwegs:** Sind die Tests nach einer Änderung grün, laufen jetzt auch gleich Typprüfung und Linter. Neue Fehler bekommt das Modell sofort, nicht erst nach dem letzten Schritt. Dauert das länger als 20 Sekunden, bleibt es bei der Prüfung am Ende.
- **Schrittlimit:** Hört das Modell mitten im Umbau auf, prüft die App den Stand trotzdem und nennt neue Fehler.

**Behoben**
- **Falscher Alarm „ohne Erfolg“:** Die Meldung nach vier Änderungen an einer Datei kommt nur noch, wenn eine Prüfung wirklich fehlschlägt. Bei Umbauten zählen Fehler nicht, die es schon vorher gab.
- **Befehle mit `;`:** Unter Windows werden sie jetzt mit `&&` verbunden. Bisher bekam das erste Programm den Rest als Argument.

## 0.28.6 – 23.12.2026

**Große Dateien**
- **Aus dem Lesekreis heraus:** Liest das Modell eine große Datei wiederholt, ohne etwas zu ändern, sagt ihm die App, wie viel es schon kennt, und verlangt Arbeit an einer Stelle nach der anderen. Bei Refactorings nennt sie dazu Ansatzpunkte mit Zeilennummern: gleich gebaute Blöcke und die längsten Funktionen. Wer noch Neues liest, wird nicht gedrängt.
- **Lesen über Befehle zählt mit:** Zeigt ein Befehl wie `Get-Content` große Teile einer Datei, gilt dieselbe Grenze wie beim normalen Lesen.

**Meldungen und Messwerte**
- **Ehrlicher Fortschritt:** Bereits Gelesenes gilt nicht mehr als Fortschritt, das Schrittlimit wird dafür nicht verlängert. Wurde nichts geändert, steht das jetzt in der Meldung statt „alle Prüfungen bestanden“.
- **Doppelt gelesen:** Der Messwert zählt nur noch Zeilen, die wirklich schon einmal gezeigt wurden. Bisher zählte jeder weitere Zugriff auf dieselbe Datei; ältere Werte sind deshalb zu hoch.

**Ohne Oberfläche**
- **Gedächtnis automatisch:** `aica.cmd -p` nutzt das Gedächtnis des geladenen Modells oder passt es dem freien Grafikspeicher an, wie die App.
- **`--log-dir`:** legt Messwerte und Verlauf des Laufs in einem eigenen Ordner ab.

## 0.28.5 – 23.12.2026

**Große Dateien**
- **Weniger doppelt lesen:** Passt eine Datei nicht ganz ins Gedächtnis, bekommt das Modell große Abschnitte (über 250 Zeilen) nur einmal ganz. Beim zweiten Mal zeigt die App die Gliederung, einzelne Funktionen kann es weiter lesen.
- **Erkenntnisse festhalten:** Ist die Hälfte so einer Datei gelesen, bittet die App das Modell, sein Vorhaben im Plan zu notieren, bevor der Anfang aus dem Gedächtnis fällt.

**Code-Review**
- **`/review` prüft gezielter:** Nur verschobener Code wird nicht noch einmal gelesen. Beim Nachstellen einer zerlegten 3.300-Zeilen-Datei blieben 4 statt 35 Abschnitte übrig.
- **Typprüfung und Linter zuerst:** `/review` lässt die Prüfprogramme des Projekts über die offenen Änderungen laufen und nennt neue Fehler. Bisher konnte „Keine Funde“ dort stehen, obwohl die Typprüfung Fehler meldete.
- **Bericht:** Das Ergebnis von `/review` ist jetzt im Diagnosebericht enthalten.

**Branches**
- **Neue Namen:** Branches, die die App selbst anlegt, heißen jetzt zum Beispiel `ai/samt-toccata-refactoring` statt `ai/bitte-fuehre-ein-code-refactorin`. Das Thema der Aufgabe steht hinten, sofern die App es erkennt.

**Behoben**
- **Typprüfung für JavaScript:** Prüft ein Projekt sein JavaScript mit `tsc` (npm-Skript oder `checkJs`), macht die App das nach Änderungen jetzt auch und lässt neue Fehler nachbessern. Bisher galt das nur für TypeScript.
- **Änderungen nicht mehr still verwerfen:** Will das Modell eine Datei mit `git checkout` oder `git restore` zurücksetzen, obwohl darin nicht gesicherte Änderungen stecken, hält die App den Befehl an und nennt den sicheren Weg. Erst wenn das Modell ihn genau so wiederholt, läuft er.
- **Doppelte Zeilenenden:** Verdoppelt ein Skript die Zeilenenden einer Datei, meldet die App das dem Modell zum Nachbessern.
- **Hinweis beim Wiederholen:** Hat das Modell noch nichts geändert, spricht die App nicht mehr von Fehlersuche und Zurücknehmen.
- **Befehlsketten unter Windows:** `| tail` und `| head` werden auch mitten in einer Kette entfernt, wenn es sie auf dem Rechner nicht gibt.

## 0.28.4 – 23.12.2026

**Behoben**
- **Fehlerbericht während der Arbeit:** Speicherst du einen Fehlerbericht, während ein Auftrag läuft, enthält er jetzt auch diesen Auftrag mit allen Zwischenschritten und Messwerten. Bisher stand nur der vorige darin.

## 0.28.3 – 23.12.2026

**Schneller bei langen Aufträgen**
- **Weniger Neulesen:** Wird der Verlauf zu lang, kürzt die App ihn seltener und dafür gründlicher. Jede Kürzung lässt das Modell fast die ganze Unterhaltung neu lesen. Mit sechs echten Verläufen nachgespielt, halbiert das bei großem Gedächtnis diese Wartezeit.
- **Behoben:** Manche Kürzungen brachten fast keinen Platz und wiederholten sich deshalb kurz darauf.
- **Doppelt Gelesenes zuerst:** Beim Kürzen fällt zuerst weg, was weiter hinten noch einmal steht.
- **Nachdenken bleibt an:** Denkt das Modell in einer langen Unterhaltung zu lange nach, hält die App es kurz, statt das Nachdenken aus- und wieder einzuschalten. Im gemeldeten Lauf hätte das rund 80 Sekunden gespart.

## 0.28.2 – 23.12.2026

**Behoben**
- **Große Umbauten bleiben nicht mehr am eigenen Skript hängen:** Schreibt das Modell statt kleiner Änderungen ein Skript, das deine Dateien umbaut, und scheitert es zweimal damit, führt die App es zurück zu direkten Änderungen.
- **Fehlgeschlagene Bearbeitungen:** Das Modell sieht jetzt genau, welche Zeilen abweichen, und den echten Text an der Stelle. Bisher bekam es bei großen Dateien nur die Gliederung.
- **Kreis erkannt:** Nach dem Hinweis, dass es sich im Kreis dreht, bekommt das Modell noch Schritte, um darauf zu reagieren.
- **Ehrliche Meldung:** Hält die App an, weil es nicht mehr vorangeht, sagt sie das und fragt, wie es weitergehen soll. „Schrittlimit erreicht“ steht nur noch da, wenn es wirklich daran lag.
- **Lange Pläne:** Wiederholt das Modell beim Planen immer wieder dieselbe Liste, erkennt die App das früher.

## 0.28.1 – 23.12.2026

Kleinere offene Punkte aus der Sicherheitsprüfung.

**Verbessert**
- **Webseiten ansehen:** Der unsichtbare Browser wird nicht mehr über einen offenen Anschluss auf deinem PC gesteuert. Andere Programme können dort nicht mehr mitlesen. Ein stark veralteter Browser muss dafür einmal aktualisiert werden.
- **App-Fenster:** Auch im eigenen Fenster startet eingeschleustes HTML jetzt keine Skripte mehr.
- **Start aus dem Quellcode:** `start.sh` und „AI Code Assistant starten.bat“ installieren feste Fassungen mit Prüfsummen.

**Behoben**
- **Excel und Access über ODBC:** Namen in eckigen Klammern wie `[Tabelle1$]` gehen wieder. Zugriffe auf andere Dateien und Netzpfade bleiben gesperrt.
- **„Rückgängig“** klappt auch, wenn aus einer Datei ein Ordner geworden ist oder umgekehrt.
- **Linux und macOS:** Ausführbare Dateien bleiben nach „Rückgängig“ und nach dem Verschieben ausführbar.

## 0.28.0 – 23.12.2026

Große Sicherheitsprüfung: Mehrere unabhängige Prüfer haben die ganze App untersucht, die bestätigten Lücken sind geschlossen. Bitte bald aktualisieren.

**Das ändert sich für dich**
- **Git in fremden Ordnern:** Stehen in den Git-Einstellungen eines Ordners Programme oder Umleitungen, bleibt Git dort aus, bis du ihm auf der Karte über dem Chat vertraust. Das Projekt lässt sich trotzdem öffnen.
- **Hooks wie husky** laufen nach einmaliger Zustimmung bei Commit und Hochladen mit. Deinen GitHub-Schlüssel sehen sie nicht.
- **GitHub-Anmeldung:** Nur noch einzelne Git- und `gh`-Befehle bekommen sie, nicht mehr jedes gestartete Programm. `npm install` mit privaten GitHub-Paketen braucht eine eigene Anmeldung auf dem PC.
- **MCP-Server** starten in einem eigenen Ordner der App statt im Projekt. Braucht ein Server den Projektordner, schaltest du das unter „Bearbeiten“ für dieses Projekt ein.
- **Projektregeln und eigene Befehle** aus dem Projektordner brauchen einmal deine Freigabe. Was du in der App schreibst, gilt sofort.
- **C# und Rust:** Genaue Suche und Rust-Prüfung laufen nur mit „Alles ohne Nachfrage“ oder nach „Immer erlauben“, weil sie Teile des Projekts ausführen.
- **„Immer erlauben“** merkt sich nur noch eindeutige Befehle. Bei wenigen alten Freigaben fragt die App einmal neu. Eingaben in eine offene Konsole werden wie Befehle geprüft.
- **Geplante Aufträge und `aica`** laufen unter Windows immer mit Schreibschutz (`aica`: abschaltbar mit `--no-protection`). Bekannte Hochlade-Befehle lehnen sie ab.
- **Internet:** „Immer erlauben“ gilt beim Lesen von Webseiten nur noch für den jeweiligen Server. Bei sehr langen Adressen und Suchen fragt die App weiterhin jedes Mal.
- **Browserfenster:** Startet die App im Browser, gilt die Startadresse nur einmal.

**Verbessert**
- **„Stand vor dieser Aufgabe“** setzt nur noch die Dateien dieses Auftrags zurück, zeigt sie vorher an und lässt sich mit „Doch wiederherstellen“ aufheben.
- **„Rückgängig“** fragt nach, wenn die Dateien danach weiterbearbeitet wurden, und lässt sich ebenfalls aufheben.
- **Rückfragen** zeigen den ganzen Text mit Zeilenumbrüchen, markieren unsichtbare Zeichen und sagen, wenn etwas fehlt. Vor dem Hochladen siehst du das echte Ziel. Git-Hooks und Git-Einstellungen stehen vollständig auf der Karte.
- **Eigene Datenbank:** Abfragen werden strenger geprüft. Die Rückfrage sagt, ob der Server Änderungen selbst verhindert. „Immer erlauben“ gibt es nur noch, wenn nichts geändert werden kann. Bei ODBC-Quellen gehen Namen in eckigen Klammern nicht mehr, das betrifft zum Beispiel Excel-Blätter.
- **Updates:** Jede Programmdatei wird mit der Prüfsumme des Release verglichen, ältere Versionen werden nie eingespielt.
- **Webseiten lesen** dauert höchstens 60 Sekunden, und „Stopp“ wirkt auch bei langsamen Seiten.

**Behoben**
- **Große Projekte:** Die App unterbricht das Modell nicht mehr nach einer festen Länge beim Nachdenken und drängt es zum Handeln. Die Grenze richtet sich jetzt nach dem freien Gedächtnis. Wird ein sehr langer Plan doch unterbrochen, arbeitet das Modell mit ihm weiter, statt sofort etwas ändern zu müssen.
- **Dateien:** Sicherungspunkte bewahren Dateien Byte für Byte und löschen nie Dateien, die per `.gitignore` ausgeschlossen waren. Verschieben überschreibt keine vorhandene Datei mehr, Umbenennen nur in Groß- und Kleinschreibung behält die Datei.
- **Projektgrenze:** Fremde Netzpfade und Verknüpfungen, die aus dem Projekt hinausführen, werden nicht mehr gelesen. Die Dateiwerkzeuge ändern nichts mehr im Ordner `.git`.
- **Programme** im Projektordner werden unter Windows nicht mehr mit echten Programmen verwechselt. `gradlew test` und `build.bat` laufen weiter.
- **Schlüssel und Passwörter:** Auch Datenbank-Passwörter und MCP-Schlüssel werden aus Protokoll und Fehlerbericht entfernt. Gespeicherte Schlüssel gehen nicht mehr in Webadressen oder Suchen hinaus. Klappt das Verschlüsseln nicht, sagt die App Bescheid.
- **Werkzeugaufrufe**, die das Modell nur als Beispiel zeigt oder aus einer Datei wiedergibt, werden nicht ausgeführt.
- **Hänger:** Ungewöhnliche Dateien, Webseiten und aufwendige Suchmuster halten die App nicht mehr an.
- **Installation** nur in einen leeren oder eigenen Ordner. Die Deinstallation löscht nur Dateien des Programms.

## 0.27.2 – 23.12.2026

**Verbessert**
- **Große Dateien schneller lesen:** Ein Lesezugriff liefert bei großem Gedächtnis mehr als 400 Zeilen. Wird doch gekürzt, erfährt das Modell genau, ab welcher Zeile es weitergeht.
- **Lange Überlegungen:** Bricht die App eine zu lange Überlegung ab, behält das Modell bei großem Gedächtnis fast den ganzen Plan statt nur das Ende.

**Behoben**
- **Testbefehle unter Windows:** `| tail` und `| more` am Ende eines Befehls entfallen. `tail` gibt es dort nicht, und mit `more` sahen fehlgeschlagene Tests wie bestanden aus.

## 0.27.1 – 23.12.2026

**Behoben**
- **Gedächtnis nach dem Hochfahren zu klein:** War Ollama beim Start der App noch nicht bereit, ersetzte ein Standardwert (24.576 Token) das eingemessene Gedächtnis und blieb stehen. Jetzt wartet die App auf Ollama und behält deinen Wert, solange sie nichts messen kann.
- **Gedächtnis-Anzeige:** „… Token belegt“ zeigte nach einem Neustart noch die alte Größe und die Schritte des vorigen Auftrags.

## 0.27.0 – 23.12.2026

**Neu**
- **Notizen zum Projekt:** Das Modell merkt sich kurze, dauerhafte Erkenntnisse für den nächsten Chat, zum Beispiel den richtigen Testbefehl. Du siehst, änderst und löschst sie rechts unter „Umgebung“. Zugangsdaten werden nicht gespeichert, und Notizen aus Chats mit fremdem Text gelten erst nach deiner Zustimmung. Abschaltbar in den Einstellungen.
- **Helfer-Rollen:** Eigene Aufträge für den Helfer als Textdatei, zum Beispiel „auf Sicherheitslücken prüfen“. Auch vorhandene Rollen aus `.claude/agents` werden erkannt. Rollen aus einem Projekt gelten erst nach deiner Freigabe.
- **Webseite bedienen:** Das Modell kann auf einer lokalen Seite klicken, Felder ausfüllen und Tasten drücken und sieht danach das Ergebnis. Du bestätigst die Schritte vorher, außer bei „Alles ohne Nachfrage“. Bei „Nur lesen“ geht es nicht.
- **MCP-Server mit Anmeldung:** Server im Netz, die eine Anmeldung im Browser verlangen, lassen sich jetzt verbinden („Anmelden“ unter Einstellungen, Erweiterungen).

**Verbessert**
- **Weniger doppeltes Lesen:** Passt eine große Datei nicht ins Gedächtnis, las das Modell sie immer wieder von vorn. Jetzt bleibt von gelesenen Teilen eine Übersicht der Funktionen stehen, und beim dritten Mal bekommt das Modell statt des ganzen Abschnitts diese Übersicht.
- **Mehr Gedächtnis:** Die App misst jetzt, wie viel Grafikspeicher ein größeres Gedächtnis wirklich kostet, und wächst weiter, solange das Tempo hält und nichts in den Arbeitsspeicher rutscht. Das erste Laden eines Modells dauert dadurch einmal länger.
- **Fenster:** Das × zum Schließen ist immer sichtbar, Tab bleibt im Fenster. Geschriebener Text in „Projektregeln“ und „Automatische Befehle“ geht durch Esc oder einen Klick daneben nicht mehr sofort verloren.
- **Seitenleiste:** Lange Zweignamen brauchen nur noch eine Zeile.
- **Große Änderungen:** Die Änderungskarte vergleicht auch Dateien mit Tausenden Zeilen in unter einer Sekunde.

**Behoben**
- **Hochladen:** Dateien wie `.env.example`, die schon im Repository lagen, wurden beim Hochladen dort gelöscht. Umbenannte Dateien kommen jetzt vollständig in den Commit.
- **Rückgängig:** Dateien, die beim Sichern gesperrt waren, werden beim Zurücksetzen nicht mehr gelöscht.
- **„Immer erlauben“** galt auch für Befehle, die mit `&&` oder `;` angehängt waren. Die Sperrregeln erkennen jetzt auch Löschbefehle hinter `cd`, `if` oder in einer weiteren Shell.
- **Zeichen und Zeilenenden:** Dateien mit alten DOS-Umlauten oder gemischten Zeilenenden bleiben beim Ändern erhalten.
- **Lange Unterhaltungen** verloren beim Speichern ihren Anfang.
- **„Stopp“** direkt nach dem Absenden ging verloren. Zwei Aufträge können nicht mehr gleichzeitig starten, auch nicht in der Warteschlange.
- **Warteschlange:** Ein Zweig mit eigenen Commits des Modells wird nicht mehr gelöscht.
- **GitHub-Schlüssel** wird auch in umgewandelter Form und in Programm-Ausgaben verborgen.
- **Update:** Schlägt es fehl, bleibt die alte Version vollständig erhalten.
- **Klonen:** Ein abgebrochener Klon gilt nicht mehr als fertig, gleichnamige Repositorys werden unterschieden.

## 0.26.1 – 22.12.2026

**Verbessert**
- Der Bericht enthält jetzt, wie die App die Gedächtnisgröße bestimmt hat: jeden Schritt mit Tempo und belegtem Grafikspeicher. Bleibt das Gedächtnis zu klein, lässt sich damit die Ursache finden.

**Behoben**
- Unter Windows meldete die App dem Modell die Zeilenenden einer Datei als neue Fehler, obwohl sie schon vorher so waren. Das Modell stellte dann unnötig die ganze Datei um.

## 0.26.0 – 22.12.2026

**Neu**
- **Schutz vor Versehen (Versuch, anfangs aus):** Befehle des Modells können auf Wunsch nur noch im Projektordner schreiben, nicht im Rest des Rechners. Einzuschalten in den Einstellungen unter „Allgemein“, nur unter Windows. Lesen und Internet bleiben offen. Git-Hooks, `git submodule` und Git Bash laufen damit nicht; dann fragt die App, ob der Befehl einmal ohne Schutz laufen darf.

**Behoben**
- Das Modell bekam nach dem Update auf 0.25.1 oft nur ein kleines Gedächtnis (gesehen: 28.672 statt 65.536 Token). Ein Auftrag wartet jetzt, bis das Modell eingemessen ist, und die App probiert einmal einen größeren Wert aus. Er bleibt nur, wenn das Tempo hält.
- „Status: nicht geladen“ blieb während eines Auftrags stehen, obwohl das Modell arbeitete.

## 0.25.1 – 22.12.2026

**Behoben**
- **Deutlich langsamer seit 0.23.0:** Das automatische Gedächtnis konnte mit jedem Laden weiter wachsen, bis ein Teil im Arbeitsspeicher lag, zum Beispiel 397.312 Token mit 10 statt rund 65 Token/s. Jetzt misst die App nach dem Laden kurz das Tempo und behält ein größeres Gedächtnis nur, wenn es voll schnell bleibt. Zu große Werte werden beim nächsten Start von selbst korrigiert.

## 0.25.0 – 22.12.2026

**Neu**
- **Geplante Aufträge:** Lass die App täglich, an bestimmten Wochentagen oder alle paar Stunden etwas erledigen, solange sie läuft (links unter „Geplante Aufträge“). „Nur lesen“ ändert nichts. „Auf eigenem Zweig“ arbeitet in einer getrennten Kopie, dein Projektordner und der Hauptzweig bleiben unberührt. Hochgeladen wird nie etwas. Verpasste Zeiten werden einmal nachgeholt, das Ergebnis steht als Chat in der Seitenleiste.
- **Ohne Oberfläche:** Aufträge aus Skripten starten, zum Beispiel `aica.cmd -p "Prüfe die Fehlerbehandlung" --project C:\Pfad --format json`. Ohne `--write` und `--commands` wird nur gelesen. `aica.cmd` liegt im Installationsordner.

## 0.24.0 – 22.12.2026

**Neu**
- **Skills:** Leg wiederkehrende Anleitungen als Ordner mit `SKILL.md` ab, im Projekt oder für alle Projekte. Das Modell lädt sie, wenn sie passen, oder du rufst sie mit `/name` auf. Skills aus einem Projekt gelten erst nach deiner Freigabe (Einstellungen › Erweiterungen).
- **Regeln je Unterordner:** `AGENTS.md` und `CLAUDE.md` in Unterordnern werden beachtet, sobald dort gelesen oder geändert wird.
- **Pull-Request beobachten:** Die App zeigt rote Prüfungen und neue Kommentare zum geöffneten Zweig. „Beheben“ macht daraus einen Auftrag. Hochladen und antworten bleibt bei dir.
- **Webseite ansehen:** Das Modell kann eine lokale Seite deines Projekts öffnen und sieht Bildschirmfoto, Konsolenfehler und fehlgeschlagene Anfragen. Das Foto erscheint im Chat. Modelle ohne Bilderkennung bekommen Text und Fehler.
- **Gründlichere Prüfung:** `/review` prüft jeden Fund ein zweites Mal am Code und verwirft, was nicht stimmt. `/sicherheit` sucht nach Sicherheitslücken, mit `/sicherheit alles` im ganzen Projekt.
- **Eigene Befehle zu mehr Ereignissen:** vor einem Befehl des Modells (dürfen ihn ablehnen) und bei Auftragsende. Einzurichten in der Projektumgebung unter „Automatische Befehle“.
- **MCP-Server im Netz:** über HTTP mit Schlüssel. Er geht nur an die eingetragene Adresse und wird nie angezeigt.

**Sicherer**
- Andere Programme auf dem Rechner konnten sich den Zugang zur App von deren Startseite holen. Das geht nicht mehr.
- Befehle, die auf GitHub etwas schreiben, fragen jetzt immer nach, auch bei „Alles ohne Nachfrage“.

**Behoben**
- Die Rückfrage, ob offene Änderungen auf den neuen Zweig mitkommen sollen, zeigte Antworten ohne Text.

## 0.23.0 – 22.12.2026

**Arbeiten wie mit einem Kollegen**
- **Während der Arbeit eingreifen:** Schreib einfach weiter, während ein Auftrag läuft. Das Modell bekommt deinen Hinweis vor dem nächsten Schritt. „Danach“ stellt ihn wie bisher hinten an.
- **Ab hier neu:** An jeder eigenen Nachricht kannst du Unterhaltung, Code oder beides auf den Stand davor zurücksetzen oder dort einen neuen Chat abzweigen. Dateien, die auch du geändert hast, zeigt die App vorher.
- **Zeilen kommentieren:** Klick in der Änderungsansicht eine Zeile an und schreib, was anders sein soll. Mehrere Kommentare gehen zusammen als ein Auftrag ab.
- **Eigener Zweig für jede Aufgabe:** In Projekten mit GitHub arbeitet die App auf einem eigenen Zweig, der Hauptzweig bleibt unverändert. Nach dem Zusammenführen räumt „Aufräumen“ auf. Abschaltbar in den Einstellungen.
- **Windows-Meldung, wenn fertig:** auch bei einer Rückfrage. Nur, wenn das Fenster im Hintergrund ist, und abschaltbar.

**Große Aufträge**
- **Schrittlimit nach Fortschritt:** Geht es voran, arbeitet die App von selbst weiter, statt nach der eingestellten Schrittzahl aufzuhören. Dreht sich das Modell im Kreis, hört sie auf.
- **Gedächtnis:** Ist es voll, fasst die App zuerst frühere Aufträge zusammen, nicht das gerade Gelesene.
- **Keine feste Obergrenze mehr beim Gedächtnis:** Es zählen nur der freie Grafikspeicher und das Modell.
- **Behoben:** Ein Auftrag konnte am Schrittlimit ganz ohne Antwort enden.
- **Behoben:** Große Änderungen konnte das Modell nur bis zu einer festen Länge lesen. Jetzt geht es in Teilen.

## 0.22.5 – 22.12.2026

- **Behoben:** Lange Namen im Plan der Seitenleiste werden umgebrochen statt abgeschnitten.
- **Behoben:** Während eines Auftrags stand bei Git „sauber“, obwohl schon Dateien geändert waren.
- Trennt das Modell Befehle mit „;“, was unter Windows nicht geht, bekommt es jetzt gleich den richtigen Hinweis.

## 0.22.4 – 22.12.2026

- **Änderungen sofort sichtbar:** Die Seitenleiste zeigt geänderte Dateien schon während des Auftrags, nicht erst am Ende.
- **Neue Standardansicht der Seitenleiste:** links Projekt, Änderungen, Plan und Hintergrund, rechts Modell, Gedächtnis und System. Ist das Fenster breit genug, sind beide Spalten offen. Eigene Anpassungen bleiben erhalten.
- **Behoben:** Endete ein Auftrag am Schrittlimit, hieß es „Für dieses Projekt gibt es keine automatische Prüfung“, obwohl es Tests gibt. Auch „alle 0 Prüfungen bestanden“ erscheint nicht mehr; Ergebnisse von mocha werden jetzt erkannt.
- **Behoben:** Ein fast fertiger Auftrag endete am Schrittlimit, ohne dass die letzte Korrektur noch geprüft wurde. Jetzt gibt es dafür einige Schritte extra.

## 0.22.3 – 22.12.2026

**Große Aufträge laufen schneller und weiter**
- **Mehr Gedächtnis:** Die App misst jetzt, wie viel Grafikspeicher das Gedächtnis eines Modells wirklich braucht, statt mit der Obergrenze zu rechnen. Passt mehr hinein, nutzt sie es.
- **Weniger Warten:** Ist das Gedächtnis voll, kürzt die App den Verlauf auf Vorrat statt bei jedem Schritt. Vorher musste Ollama danach jedes Mal alles neu lesen.
- **Behoben:** Die App verweigerte das erneute Lesen einer Datei, obwohl ihr Inhalt vorher aus dem Gedächtnis gekürzt worden war.
- **Schrittlimit:** Ist der Plan noch offen und das Modell kommt voran, gibt es weitere Schritte, statt mitten im Umbau aufzuhören.
- Berichte des Helfers dürfen länger sein und werden seltener abgeschnitten.

## 0.22.2 – 22.12.2026

- **Umgebung in zwei Stufen:** Rechts stehen zuerst nur Plan, Hintergrund, Änderungen und Gedächtnis. Der Knopf „Erweitert“ blendet Projekt, Modell und System dazu ein: als zweite Spalte, wenn neben dem Chat genug Platz ist, sonst darunter. Die App merkt sich deine Auswahl.
- **Umgebung anpassen:** Über das Zahnrad legst du jeden Bereich nach „Umgebung“ oder „Erweitert“, änderst die Reihenfolge oder blendest ihn aus.
- **Behoben:** Auf- und zugeklappte Bereiche, eingeblendete Seitenleisten und ähnliche Angaben gingen bei jedem Neustart der App verloren. Sie werden jetzt dauerhaft gespeichert.

## 0.22.1 – 22.12.2026

- **Speicher sofort frei:** Beim Schließen entlädt AI Code Assistant das Modell aus Ollama. Es betrifft nur Modelle, die die App selbst benutzt hat. Abschaltbar in den Einstellungen („Modell beim Schließen entladen“).

## 0.22.0 – 22.12.2026

**Aufgeräumte Umgebung rechts**
- Alle Bereiche lassen sich auf- und zuklappen, die App merkt sich deine Auswahl. Zugeklappt steht das Wichtigste in der Überschrift.
- Neu: **Plan** zeigt die Schritte des Modells und hakt sie ab. **Hintergrund** zeigt laufende Programme (mit „Beenden“), wartende Aufträge und Downloads.
- Seltener gebrauchte Projektangaben stehen unter „Dateien, Tests, Regeln, Freigaben …“. Die Systemwerte sind kürzer, Einzelheiten erscheinen beim Darüberfahren mit der Maus.

**Rechte und Lesen**

- Steht die App auf „Nur lesen“ und dein Auftrag verlangt Änderungen oder Tests, fragt sie vor dem Start nach den Rechten. Bisher lief der Auftrag los und konnte am Ende nichts beweisen oder ändern.
- In großen Projekten und bei Umbauten darf das Modell länger lesen, bevor die App etwas sagt. Sie bittet zuerst nur darum, den Plan festzuhalten, und drängt erst viel später zum Schreiben. Testläufe zählen nicht mehr als Lesen, und das Einlesen verbraucht dort weniger vom Schrittlimit.
- Das Modell spricht nicht mehr vom „Chat-Modus“, den es in der Oberfläche nicht mehr gibt.

## 0.21.0 – 22.12.2026

**Git-Zweig per Klick wechseln**
- Rechts in der Umgebung ist der Zweig bei „Git“ jetzt anklickbar. Dasselbe geht oben links im Projektmenü mit „Zweig wechseln …“.
- Die Liste zeigt den Hauptzweig zuerst, dazu Datum und letzten Commit, auch bei Zweigen, die es bisher nur auf GitHub gibt.
- Bei offenen Änderungen wechselt die App nicht, damit nichts verloren geht.

**Mehr Daten in der Umgebung**
- Projekt: letzter Commit und ein Hinweis, wenn du nicht auf dem Hauptzweig bist.
- Modell: Größe, Gedächtnis in Token und Schreibtempo.
- Dieser Chat: belegte Token, Schritte und Token des laufenden Auftrags.
- System: Name und Takt des Prozessors, freier Speicher, Speicherverbrauch von Ollama und freier Platz für Modelle.
- AMD-Grafikkarten unter Windows: Temperatur, Leistung, Lüfter und Takt, sofern der Treiber sie liefert. Bei NVIDIA kommen Lüfter und Takt dazu.

## 0.20.0 – 22.12.2026

**Projekt und Rechte einfacher**
- Oben links wählst du, **woran** du arbeitest: ein Menü mit deinen letzten Projekten, „Ohne Projekt“, Ordner öffnen, von GitHub holen und neues Projekt.
- Direkt am Eingabefeld wählst du, **was die App darf**: „Nur lesen“, „Vor Änderungen fragen“, „Dateien ändern“ oder „Alles ohne Nachfrage“. Strg+Umschalt+M schaltet „Nur lesen“ ein und aus.
- Der Schalter „Code/Chat“, „Projekt einbeziehen“ und die zweite Rechte-Auswahl oben und in den Einstellungen sind weggefallen. „Chat mit Projekt“ heißt jetzt „Nur lesen“.
- Du kannst im selben Chat erst fragen und dann ändern lassen. Bisher sprang die App beim Umschalten in eine andere Unterhaltung.
- Links stehen immer alle Unterhaltungen, geordnet nach Projekt. Mit „+“ am Projekt beginnst du dort einen neuen Chat.
- Fragst du ohne Projekt nach deinem Projekt, bietet die App deine letzten Projekte an und übernimmt die Frage.

## 0.19.0 – 22.12.2026

**Gedächtnis automatisch passend**
- Die App wählt die Größe des Gedächtnisses jetzt selbst: so viel, wie in den freien Grafikspeicher passt, höchstens 65.536 Token. Bisher konnte sie es nur verkleinern.
- Belegt ein anderes Programm die Grafikkarte, fällt es kleiner aus. Vor einem Auftrag rechnet die App neu, falls das Modell nicht mehr geladen ist.
- In der Modellverwaltung steht dafür „automatisch“. Eine feste Größe kannst du weiter wählen, sie gilt dann, bis du zurückstellst.
- Gilt für lokale Modelle auf einer eigenen Grafikkarte. Der Modellvergleich nutzt feste Größen, damit Ergebnisse vergleichbar bleiben.

**Helfer für Teilaufgaben**
- Überlegt ein Helfer zu lange, hakt die App nach. Bisher endete er ohne Ergebnis und die Zeit war verloren.

**Modellvergleich bewertet gerechter**
- Python aus dem Microsoft Store wird jetzt erkannt. Bisher hielt die App es für den leeren Platzhalter und prüfte mit ihrem eigenen, eingeschränkten Python. Richtige Lösungen galten dadurch als falsch.
- Startet eine Prüfung selbst ein Python-Programm, findet es jetzt die Dateien des Projekts.
- Antwortet der Modell-Server gar nicht, lädt die App das Modell einmal neu. Hilft das nicht, werden die übrigen Aufgaben übersprungen und nicht als Fehler des Modells gezählt.

**Abbrechen**
- Beim Abbrechen trennt die App die Verbindung zum Modell-Server sofort, auch wenn er noch nichts geschickt hat. Vorher konnte er an der alten Anfrage weiterrechnen und die nächste blockieren.

## 0.18.0 – 22.12.2026

### Neu
- **Eigene Datenbank:** Unter Einstellungen → Erweiterungen kannst du SQL Server, MySQL/MariaDB, PostgreSQL, SAP HANA,
  eine ODBC-Datenquelle oder eine SQLite-Datei eintragen. Das Modell sieht dann Tabellen und Spalten nach und probiert
  Abfragen in der echten Datenbank aus – nur lesend und mit Rückfrage vor jedem Zugriff. SAP HANA ist noch nicht mit
  einer echten Datenbank geprüft; SQLScript-Prozeduren laufen noch nicht.

### Verbessert
- **Schutz für laufende Programme:** Will ein Modell Programme beenden (z. B. `taskkill /IM php.exe`), fragt die App
  immer nach, auch bei „Alles ohne Nachfrage“. Im Modellvergleich werden solche Befehle abgelehnt.

## 0.17.4 – 22.12.2026

### Behoben
- **„Werkzeuge einrichten“ blieb bei „Startet … 0 %“ stehen** (seit 0.17.0). Die Einrichtung läuft wieder, und bei
  einem Fehler erscheint eine Meldung, statt dass die Anzeige hängen bleibt.
- **Sprachen:** Bei Python steht nur noch ein Haken, wenn wirklich Python installiert ist. Der Platzhalter aus dem
  Microsoft Store zählt nicht mehr.

## 0.17.3 – 22.12.2026

### Neu
- **Python in „Werkzeuge einrichten“:** Fehlt Python auf dem PC, lädt die App es auf Wunsch mit (samt pip, mit
  geprüfter Prüfsumme). Danach können auch die Modelle `python` aufrufen.

### Behoben
- **Modellvergleich ohne installiertes Python:** Die Prüfung fand die Dateien des Projekts nicht
  („ModuleNotFoundError“) und wertete richtige Lösungen als falsch.
- **Server in Befehlen:** Startet ein Modell mitten in einem Befehl einen Server (z. B. `php -S … & curl …`), lehnt
  die App das sofort ab. Bisher hing der Befehl bis zum Zeitlimit.
- **SQL-Selbsttest:** `YEAR()`, `MONTH()` und `DAY()` werden jetzt verstanden.

## 0.17.2 – 21.12.2026

### Verbessert
- **Prüfaufträge:** „Schau nach, ob es Logikfehler gibt“, „Prüfe, ob …“ oder „Gibt es Bugs?“ gelten jetzt als
  Frage. Das Modell liest und berichtet, statt nach einigen Schritten zum Ändern gedrängt zu werden. Schreibst du
  „… und behebe sie“ dazu, bleibt es ein Änderungsauftrag.
- **Suche:** Sucht das Modell nach mehreren Namen auf einmal (`a|b`) oder nach `name\(`, wird das jetzt als regulärer
  Ausdruck gesucht. Bisher kam „keine Treffer“, obwohl die Namen im Code standen.

## 0.17.1 – 21.12.2026

### Verbessert
- **Chat mit Projekt:** Öffnest du ein Projekt, gehört es im Chat-Modus jetzt automatisch dazu. Bisher lief der Chat
  als „Freier Chat“ ohne Zugriff auf die Dateien, obwohl das Projekt offen war. „Freier Chat“ kannst du weiterhin
  unter dem Eingabefeld wählen.
- Fragst du im freien Chat nach dem offenen Projekt, erscheint unter der Antwort der Knopf „Mit Projekt nochmal
  fragen“. Das Modell nennt dafür den richtigen Link, statt Einstellungen zu erfinden.
- Produktnamen wie „Node.js“ oder „Vue.js“ lösen keinen Hinweis „diese Datei gibt es nicht“ mehr aus.
- Das Protokoll der App zeigt je Modell, ob Ollama die Modelldatei zusätzlich im Arbeitsspeicher hält, und warum.

## 0.17.0 – 20.12.2026

„Auspacken und loslegen“. Getestet auf einem neuen PC mit AMD RX 7900 XTX und auf sauberen Windows-Rechnern.

### Neu
- **Werkzeuge einrichten:** Unter Einstellungen › Sprachen richtet AI Code Assistant fehlende Werkzeuge mit einem
  Klick selbst ein – Node.js, die Sprachserver, ABAP-Unit, PHP, Git und .NET mit dem C#-Sprachserver. Alles landet im
  Datenordner der App, ohne Administratorrechte und ohne Neustart. Node.js, PHP und Git werden mit Prüfsummen
  kontrolliert; .NET kommt über das offizielle Installationsskript von Microsoft.
- **MCP-Server:** Unter Einstellungen › Erweiterungen trägst du MCP-Server ein (z. B. für Jira, eine Datenbank oder
  interne Dienste). Ihre Werkzeuge stehen dem Modell dann zur Verfügung. Vor jedem Aufruf fragt die App nach – auch
  bei „Alles ohne Nachfrage“. Eine `.mcp.json` im Projekt startet nie von selbst, du kannst sie aber per Klick
  übernehmen. In dieser Version nur Server, die auf deinem Rechner laufen.
- **Freigaben merken:** „Immer erlauben“ bei einem Befehl wie `dotnet test` gilt jetzt dauerhaft für dieses Projekt.
  Die Liste steht in der Projektumgebung und lässt sich dort löschen. Befehle, die löschen, hochladen, installieren
  oder ins Internet gehen, merkt sich die App nie dauerhaft.
- **GitHub-Projekt ins leere Projekt:** Ist dein Projektordner leer, kann das Modell ein GitHub-Projekt direkt dorthin
  laden. Danach ist es ein ganz normales Projekt, das du ändern kannst.

### Verbessert
- **Weniger Arbeitsspeicher mit Ollama:** Passt das Modell ganz in den Grafikspeicher, hält Ollama die Modelldatei
  nicht mehr zusätzlich im Arbeitsspeicher. Gemessen mit einem 31B-Modell auf 24 GB: 1,9 statt 18,4 GB
  Arbeitsspeicher, Laden in 10 statt 19 Sekunden, Antworten gleich schnell. Schalter unter Einstellungen › Erweitert.
- Meldet Ollama eine offensichtlich falsche Modellgröße, zeigt die App „unbekannt“ statt der falschen Zahl.
- Die Liste der Installationsbefehle unter Einstellungen › Sprachen bricht nicht mehr unschön um.

## 0.16.0 – 19.12.2026

„Echte Projekte, lange Sitzungen“. Gemessen auf einem echten PC mit gemma4:31b-cloud und deepseek-v4.1-flash.

### Neu
- **Lange Unterhaltungen:** Wird das Gedächtnis des Modells voll, fasst AI Code Assistant den älteren Teil zusammen,
  statt ihn wegzuwerfen. Was du dem Modell gesagt hast und was geändert wurde, bleibt erhalten. Mit `/kompakt`
  geht das auch von Hand.
- **GitHub-Link im Chat:** Fragst du im Chat ohne Projekt zu einem öffentlichen GitHub-Projekt, kann das Modell es
  (nach deiner Zustimmung) herunterladen und darin suchen und lesen wie in einem eigenen Projekt. Danach kannst du
  es mit einem Klick als Projekt öffnen.
- **Aufgabenliste:** Bei Aufträgen mit mehreren Schritten legt das Modell eine Liste an und hakt sie ab. Du siehst
  sie im Chat mitlaufen. „weiter“ setzt bei den offenen Punkten an; bleibt etwas offen, sagt die App es dir.
- **AGENTS.md und CLAUDE.md:** Liegen diese Dateien im Projekt, gibt AI Code Assistant sie dem Modell mit
  (nach deinen eigenen Projektregeln, zusammen höchstens 6000 Zeichen). Die Projektumgebung zeigt, welche gelesen
  werden. Sie können keine Rechte freischalten.

### Verbessert
- Die Suche weist darauf hin, wenn eine Funktion unter anderem Namen importiert wird (`import x as y`), damit das
  Modell auch diese Aufrufe findet.
- „Ändere nichts“ und „mach keine Änderungen“ gelten jetzt sicher als Frage, nicht als Änderungsauftrag.
- Ein Ordnername wie `berichte/` im Auftrag wird nicht mehr als Bitte um einen Bericht verstanden.

## 0.15.2 – 19.12.2026
- Lange Webseiten und Dateien aus dem Internet liest das Modell jetzt in Teilen weiter oder sucht gezielt nach einem Wort (z. B. einem Funktionsnamen). Bisher sah es nur die ersten 20.000 Zeichen.
- Steht ein Link in deiner Nachricht, liest das Modell ihn zuerst, statt aus dem Gedächtnis zu antworten. Bei GitHub-Projekten geht es über die Dateiliste.
- Bei Fragen gibt es am Schrittlimit trotzdem eine Antwort mit dem bisher Gefundenen.
- Im Chat ohne Projekt kommt nicht mehr die falsche Meldung, eine genannte Datei gebe es nicht.

## 0.15.1 – 19.12.2026
- „weiter“ setzt den letzten Auftrag fort, auch wenn er vorher abgebrochen wurde. Bisher wusste das Modell danach oft nicht mehr, worum es ging.
- Liest das Modell sehr lange nur, ohne etwas zu ändern, bittet AI Code Assistant es einmal, mit dem Schreiben anzufangen.
- Rückfragen, deren Antworten das Modell als Text statt als Liste schickt, erscheinen jetzt trotzdem als Auswahl.
- Nutzt das Modell unter Windows Linux-Befehle wie `tail` oder `rm`, bekommt es einen Hinweis, dass hier cmd.exe läuft.

## 0.15.0 – 19.12.2026

„Arbeiten wie in Claude Code“: Git, Befehle, Dateien und Helfer direkt im Chat. Gemessen auf einem echten PC mit
gemma4:31b-cloud und deepseek-v4.1-flash: Alltagsrunde (12 Aufgaben in C#, PHP, SQL, JavaScript, ABAP) jetzt
11/12 bzw. 12/12 – der eine Rest ist ein ABAP-Fehler des Modells.

### Neu
- **Git im Chat:** Das Modell sieht Status, Unterschiede und Verlauf und kann – jeweils mit Rückfrage – einen Commit
  mit passender Nachricht machen, einen Zweig anlegen und einen Pull-Request öffnen. Ein Commit kommt erst, wenn
  die Änderung geprüft ist; bei Rot gibt es keinen. Hilfsdateien des Selbsttests, erzeugte Dateien (z. B.
  `__pycache__`) und Dateien, die nach Zugangsdaten aussehen, kommen nie in einen Commit.
- **Befehle mit „/“:** `/review`, `/test`, `/erklaere`, `/commit` und eigene Abläufe als Textdatei in
  `.aica/befehle/` (Projekt) oder im Datenordner (alle Projekte). Beim Tippen von „/“ erscheint eine Liste.
- **Dateien mit „@“:** `@rechnung.py` oder `@src/preise.py` gibt die Datei gezielt mit – das Modell kann sie sofort
  ändern, ohne sie erst zu suchen. Beim Tippen von „@“ erscheint eine Liste mit Projektdateien.
- **Helfer mit frischem Gedächtnis:** Für Such- und Analysefragen in großen Projekten kann das Modell einen Helfer
  losschicken, der nur liest und eine kurze Zusammenfassung zurückgibt. So bleibt das Gedächtnis des Modells frei
  für die eigentliche Änderung. Im Chat sieht man live, was der Helfer gerade tut.
- **Befehle nach jeder Änderung:** Unter Projekt → „Nach Änderung“ z. B. einen Formatierer oder Linter eintragen
  (`*.py: ruff format {datei}`). Meldet er einen Fehler, behebt das Modell ihn. Stammt die Datei aus einem fremden
  Projekt, laufen die Befehle erst nach deiner Freigabe.

### Behoben
- Nach einer Umbenennung meldete die Prüfung der Schnittstelle fälschlich einen Fehler.
- Unter Windows wurde `>=` in einem `python -c`-Befehl als Umleitung verstanden.
- Vom Modell angelegte xUnit-Projekte zählen als Tests; `dotnet test` klappt auch ohne Projektmappe.
- Der Python-Selbsttest bindet geänderte Dateien in Unterordnern (z. B. `src/preise.py`) gleich ein.
- „… Nichts ändern.“ gilt als reine Frage – die App drängt das Modell danach nicht mehr zu einer Änderung.

## 0.14.2 – 18.12.2026

Korrekturen aus echten Testläufen mit gemma4:31b-cloud und deepseek-v4.1-flash (Keba-Wallbox-Aufgabe).

### Behoben
- **Auftrag statt Bericht:** Aufträge wie „Schreibe … mit async report(nr)“ wurden wegen des Wortes „report“ als
  Bitte um einen Bericht verstanden – es wurde keine Datei geschrieben. Code-Namen und Dateinamen zählen dafür
  jetzt nicht mehr.
- **Dateiname aus dem Auftrag:** Zeigt das Modell neuen Code nur im Chat, speichert die App ihn unter dem im
  Auftrag genannten Namen (z. B. `main.js`) statt unter `script.js`.
- **Ehrliches Ergebnis:** Sind die Prüfläufe aufgebraucht oder hält die App an, weil das Modell im Kreis läuft,
  steht auf der Ergebniskarte jetzt „Selbsttest nicht bestanden“ statt gar nichts.
- **Kein falscher Schubs:** Ist eine Datei schon genau so, wie das Modell sie schreiben will, drängt die App es
  nicht mehr zu einer Änderung – vorher entstand dadurch eine überflüssige Zweitdatei.

### JavaScript-Selbsttest
- **Echte Testserver für Netzwerkcode:** `udpServer(...)` und `httpServer(...)` starten einen kleinen Server auf
  127.0.0.1. Das Modell soll dgram/http nicht mehr nachbilden. Die Server schließen erst, wenn alle Prüfungen
  fertig sind.
- **`await` geht direkt** an der Stelle für die Prüfungen. Bisher brach Node mit `ERR_AMBIGUOUS_MODULE_SYNTAX` ab.
- **`wirft(...)`** erkennt auch Fehler aus async-Funktionen und nimmt die Fehlerart als Klasse oder als Namen.
- **Vergessene Zeitgeber werden erkannt:** Der Selbsttest wartet kurz (höchstens 6 s) auf noch laufende
  Zeitgeber. Stürzt dabei etwas ab – z. B. ein Socket, der nach der Antwort noch einmal geschlossen wird –,
  schlägt der Selbsttest fehl. Vorher fiel so ein Fehler erst im Betrieb auf.
- Ein Fehler im Prüfskript selbst zählt als fehlgeschlagene Prüfung mit klarer Meldung; gelöschte Hilfsskripte
  des Modells werden nicht mehr geladen.

## 0.14.1 – 18.12.2026

Korrekturen aus dem ioBroker-Adapter-Verlauf.

### Behoben
- **Öffentliches GitHub-Repo aus einem Ordner ohne Git** scheiterte mit „git add fehlgeschlagen: not a git
  repository“. Die App legt Git jetzt in jedem Fall selbst an.
- **JavaScript-Selbsttest:** Asynchrone Prüfungen (`pruefe("…", async () => …)`) galten bisher immer als bestanden.
  Jetzt wartet der Selbsttest auf ihr Ergebnis.
- **Fehlende Laufzeitpakete im Selbsttest** (z. B. `@iobroker/adapter-core`, `config`): Statt abzubrechen setzt
  der Selbsttest einen gekennzeichneten Platzhalter ein; mit `ersatz(…)` lassen sich echte Werte vorgeben.
  Das Modell soll dafür nicht mehr den Programmcode umbauen.
- **Schnittstellenprüfung (JavaScript):** Weggefallene Exporte werden nur noch gemeldet, wenn eine andere Datei im
  Projekt das Modul lädt. Bei Programmeinstiegen (z. B. `main.js`) ist ein Umbau erlaubt. Bisher hat die Prüfung
  das Modell zu überflüssigen „Kompatibilitäts-Exporten“ gedrängt.
- Kann ein gewünschtes Prüfwerkzeug nicht laufen, soll das Modell das klar sagen, statt eine eigene Bewertung als
  dessen Ergebnis auszugeben.

## 0.14.0 – 18.12.2026

Produktionsreif: verlässlichere Updates, Fehler werden festgehalten, Schlüssel liegen verschlüsselt.

### Neu
- **Updates nur aus geprüften Versionen:** Die App lädt Updates jetzt aus dem neuesten veröffentlichten Release,
  nicht mehr vom Entwicklungsstand. Ein Release entsteht erst, wenn alle Tests unter Windows bestanden sind.
  Passt die Version im Download nicht, wird das Update abgebrochen.
- **Fehlerprotokoll:** Unerwartete Fehler landen mit Ablauf in `logs/app.log` im Datenordner (höchstens 4 × 1 MB,
  ohne Schlüssel). Fehlermeldungen in der App tragen eine kurze Nummer, die du im Protokoll wiederfindest.
  **Einstellungen → Erweitert → Fehlerprotokoll zeigen.** Der Fehlerbericht enthält das Protokoll.
- **Schlüssel verschlüsselt:** GitHub-Zugang und Websuche-Schlüssel speichert die App unter Windows verschlüsselt
  (Windows-Datenschutz-API, an dein Windows-Konto gebunden). Vorhandene Schlüssel werden beim ersten Start umgestellt.
- **Beschädigte Einstellungen gehen nicht verloren:** Die alte Datei wird als `settings.json.defekt-<Zeit>`
  gesichert, die App startet mit Standardwerten und sagt dir das.
- **Über AI Code Assistant:** Lizenz und Bestandteile Dritter lassen sich direkt öffnen.

### Doku
- README mit Systemvoraussetzungen, einer ehrlichen Tabelle „Was verlässt den Rechner“ (auch für Cloud-Modelle)
  und einer Fehlerbehebung. Neu: SECURITY.md. Bestandteile Dritter vollständig (sqlglot und nachladbare Werkzeuge).

## 0.13.0 – 18.12.2026

### SQL anderer Datenbanken ausprobieren
- T-SQL (SQL Server), MySQL, PostgreSQL und Oracle-SQL laufen jetzt angenähert auf deinem PC: Die App übersetzt sie mit sqlglot nach SQLite und führt Schema, Daten, Änderungsskripte und Abfrage in einer leeren Testdatenbank aus. Das Modell sieht das echte Ergebnis, und der SQL-Selbsttest funktioniert auch für diese Dialekte.
- Immer als „angenähert“ gekennzeichnet: Datentypen, Rundung und Datumsrechnung können im Detail abweichen. `IF`, `DECLARE`, Prozeduren und SQLScript (HANA) laufen hier nicht – das sagt die App ausdrücklich.
- Funktionen wie `LEFT`, `RIGHT`, `REVERSE`, `CHARINDEX`, `LEN`, `SPLIT_PART` werden in der Testdatenbank nachgebildet. Schema-Präfixe wie `dbo.` und `[dbo].[Tabelle]` werden verstanden.

### ABAP-Unit
- Auch globale Testklassen (`FOR TESTING` im Hauptteil einer Klasse) werden jetzt ausgeführt. Dein Code bleibt unverändert, umgebaut wird nur die Arbeitskopie.
- Fehlt eine Standardklasse in der lokalen Nachbildung (z. B. `CL_SALV_TABLE`), erklärt die App das und nennt den Ausweg (Interface und Test-Double).
- Die Ergebnis-Karte sagt bei ABAP-Unit: „lokal nachgebildet (ohne SAP-System)“.

### Bleibende Prüfungen als xUnit
- Neu in der Umgebung: **„in xUnit umwandeln“** für bleibende C#-Prüfungen. Daraus wird ein xUnit-Testprojekt, jede Regel ist ein eigener Test (auch im Test-Explorer von Visual Studio). Danach läuft `dotnet test`. Beim ersten Lauf lädt dotnet die xUnit-Pakete von NuGet.

### Messung
- Die ABAP-Aufgabe in „Meine Sprachen“ wird mit eingerichtetem ABAP-Unit zusätzlich ausgeführt bewertet: gegen versteckte Tests und mit den eigenen Tests des Modells.

## 0.12.0 – 18.12.2026

### Nicht im Kreis laufen
- Ändert das Modell dieselbe Datei zum vierten Mal und die Prüfung schlägt weiter fehl, zeigt die App ihm, was noch falsch ist (erwartet gegen tatsächlich), und verlangt erst ein kleines Experiment statt einer weiteren Neufassung.
- Kommt das Modell trotzdem nicht weiter, hält die App an und fragt dich: **„Mach weiter, aber mit einem anderen Ansatz“**, **„Anderes Modell wählen …“**, **„Stoppen – Stand behalten“** oder ein eigener Hinweis. Bisher brach der Auftrag einfach ab.
- Fragt das Modell zurück, weil ihm etwas fehlt (z. B. „Wo sind die Tests?“), bekommst du Knöpfe zur Auswahl, z. B. „Es gibt keine Tests – schreib einen kurzen Test und behebe den Fehler“.

### Bleibende Prüfungen
- Neu: **„Bleibende Prüfungen anlegen“** – in der Ergebnis-Karte und in der Umgebung („Tests: keine erkannt“). Die App legt eine Prüfdatei an (`pruefungen.py`, `pruefungen.php`, `pruefungen.js`, bei C# ein kleines Projekt im Ordner `.pruefungen`, bei ABAP die Testklassen-Datei), das Modell schreibt die Prüfungen hinein. Danach laufen sie bei jedem Auftrag als Test mit. Es braucht keine zusätzlichen Pakete (kein NuGet, kein Composer).
- Neu: Nach einem grünen Selbsttest **„Als bleibende Prüfung übernehmen“** – die Prüfungen kommen in diese Datei, statt gelöscht zu werden. Gibt es die Datei schon, werden sie angehängt.
- Nichts davon passiert ungefragt.

### ABAP-Unit auf deinem PC
- Einstellungen → Sprachen → **„ABAP-Unit einrichten“** (braucht Node.js): lädt den abaplint-Transpiler und die Bibliothek open-abap-core. Danach führt die App ABAP-Unit-Tests (lokale Testklassen in `*.clas.testclasses.abap`) ohne SAP-System aus – als Test und als Selbsttest. Nicht alles aus dem SAP-Standard ist nachgebaut; Datenbankzugriffe und viele Standardklassen fehlen.

### Messung
- „Meine Sprachen“ hat zwei neue Aufgaben: ein C#- und ein PHP-Projekt ohne Tests mit je einem Fehler, Auftrag „Der Test schlägt fehl …“.

### Oberfläche
- Der letzte Testlauf steht im Prüfungs-Kasten nur noch einmal („Führe aus … · Tests bestanden · Exit 0“).
- Modelle: Ein empfohlenes Modell, das schon installiert ist, steht nur noch unter „Installiert“ (mit „empfohlen“).
- Auswahl- und Rückfrage-Karten: Pfeiltasten wechseln zwischen den Knöpfen, Esc überspringt bzw. springt ins Eingabefeld.

## 0.11.1 – 18.12.2026

### Behoben
- Selbsttest: Schreibt das Modell das ganze Prüfskript neu und löscht dabei das Gerüst (`pruefe`, `wirft` …), setzt die App seine Zeilen wieder an die Markierung im Gerüst. Bisher scheiterte das Skript dann an „Der Name pruefe ist nicht vorhanden“, und das Modell kam nicht mehr heraus. Bei C# kommen `using`-Zeilen dabei an den Anfang.
- `restore_file` auf das Prüfskript stellt das frische Gerüst wieder her, statt die Datei zu löschen.
- Fragt das Modell nach fehlender Information (z. B. „Wo liegen die Tests?“), drängt die App es nicht mehr mit „Noch nichts geändert“ zu einer Änderung. Fragen wie „Soll ich das ändern?“ werden weiter zur Umsetzung angestoßen.

## 0.11.0 – 18.12.2026

### Oberfläche aufgeräumt
- Ein „Erlauben“ gilt für genau diesen Befehl bis zum Ende des Auftrags. Die Prüfung am Ende (z. B. `python -m pytest`) fragt nicht mehr ein zweites Mal.
- Nach der Antwort gibt es nur noch einen Kasten **„Prüfung durch AI Code Assistant“** statt „Hinweise“ und „1 Befehl“ untereinander. Allgemein: Zwei Arbeitsblöcke direkt untereinander werden zu einem.
- Der erste Testlauf vor der Arbeit gilt nicht mehr als Fehler (rotes ✕, „1 mit Fehler“). Er heißt jetzt „Ausgangslage: Tests schlagen fehl“.
- Startseite: Ist alles eingerichtet, verschwindet die Checkliste. Oben stehen die zuletzt benutzten Projekte, darunter die drei Wege. Eine Zeile zeigt, dass Ollama läuft und welches Modell aktiv ist.
- Fußzeile unter dem Eingabefeld: nur noch Ort und Arbeitsweise. „Darf ändern“ steht schon oben, der Testbefehl in der Umgebung. Keine zweite Zeile mehr bei schmalem Fenster.
- Das Projekt-Fenster lässt sich auch während der Arbeit öffnen. Nur das Wechseln des Ordners wartet, bis der Auftrag fertig ist.
- Ohne GitHub-Konto zeigt das Projekt-Fenster kein ausgegrautes Hochlade-Formular mehr, nur den Hinweis.
- Modellvergleich: Lange Zeiten stehen in Minuten (21:43 min statt 1303,3 s).

### SQL
- Kennt SQLite eine Funktion nicht (z. B. `REVERSE`, `LEFT`, `DATEDIFF`, `GETDATE`), nennt die App dem Modell den üblichen SQLite-Ersatz.

## 0.10.4 – 18.12.2026

### Verbessert
- SQL-Dateien (SQLite): Schreibt das Modell eine `.sql`-Datei neu, ohne sie auszuführen, führt AI Code Assistant Schema, Daten und Änderungsskripte selbst in einer leeren Testdatenbank aus und zeigt dem Modell das echte Ergebnis – Fehlermeldung und die betroffenen Tabellen mit ihren Zeilen. Bei einem Fehler schon beim ersten Mal, sonst ab dem zweiten blinden Versuch.
- Beispiel aus der Messung „Sehr schwer“: Das Modell benutzte `REVERSE()`, das es in SQLite nicht gibt, und schrieb die Migration bis zu 20-mal neu, ohne es zu merken. Jetzt sieht es „no such function: REVERSE“ und die leeren Spalten sofort.
- Endlosschleifen in SQL (z. B. rekursive Abfragen ohne Ende) werden nach 3 Sekunden abgebrochen und als solche benannt.
- T-SQL, SQLScript und andere Dialekte werden dabei nicht in SQLite ausgeführt.

## 0.10.3 – 18.12.2026

### Behoben
- **Messaufgabe „T-SQL-Bericht“ wurde fälschlich als Fehler gezählt („sqlglot ist nicht installiert“):** Die Prüfung lief mit dem auf dem Rechner installierten Python, in dem sqlglot fehlt. Sie läuft jetzt mit dem Python der App, das sqlglot mitbringt.

## 0.10.2 – 18.12.2026

### Schneller
- **Keine doppelten Prüfläufe mehr:** Hat das Modell den Selbsttest gerade selbst fehlerfrei ausgeführt und seitdem nichts mehr geändert, übernimmt die App dieses Ergebnis, statt ihn noch einmal zu starten. Bei C# entfällt dann auch das anschließende `dotnet build`, weil der Selbsttest das Projekt schon übersetzt hat. Im Praxistest spart das bei C# 15–20 Sekunden pro Auftrag.
- **Selbsttest im zweiten Auftrag:** Das Modell erfährt jetzt, dass das Gerüst neu angelegt ist und die Prüfungen aus dem letzten Auftrag fehlen. Bisher scheiterte sein erster Änderungsversuch daran regelmäßig.

## 0.10.1 – 18.12.2026

Korrekturen aus dem ersten Praxistest mit C#, PHP, SQL und ABAP.

### Behoben
- **SQL-Syntaxprüfung fehlte nach einem Update:** Ein Update aus der App heraus ersetzt nur den Programmcode. Das neue Zusatzpaket sqlglot (für T-SQL, MySQL, PostgreSQL, Oracle) kam deshalb nie an, und T-SQL wurde gar nicht geprüft. Die App lädt fehlende Zusatzpakete jetzt beim Start selbst von PyPI nach (nur Pakete für alle Plattformen, mit Prüfsumme). Nach diesem Update einmal neu starten, dann ist die Prüfung da.
- **Falscher Alarm beim Löschen (PHP, C#):** Ein Kommentar wie `// brutto() wurde entfernt` zählte als Verwendung der gelöschten Funktion. Kommentare werden jetzt ignoriert, Zeichenketten bleiben unberührt.
- **„Test schreiben lassen“ ohne Tests im Projekt:** Die App legt jetzt dasselbe Gerüst an wie beim Selbsttest (bei C# das versteckte Hilfsprojekt) und löscht es danach wieder. Vorher baute das Modell das Hilfsprojekt von Hand und brauchte mehrere Anläufe.
- **ABAP-Klassen:** Projekte mit globalen Klassen (`zcl_x.clas.abap`) bekommen jetzt Regeln für Klassen statt für Reports: Unit-Tests gehören in `zcl_x.clas.testclasses.abap`, Grenzwerte testen, Ausnahmen mit RAISING deklarieren.
- **Neue Prüfung „ABAP-Dateien“:** Sie meldet, wenn eine Datei `zcl_x_test.clas.abap` keine globale Klasse dieses Namens enthält, also zum Beispiel nur lokale Testklassen. Das würde abapGit nicht importieren.

## 0.10.0 – 17.12.2026

Sprint 11 – Sprachserver und Messaufgaben für deine Sprachen

### Neu
- **Sprachserver für PHP:** Ist `intelephense` (oder `phpactor`) installiert, findet die App unbekannte Funktionen, falsche Anzahl von Argumenten und Typfehler in PHP – wie schon bei Python und TypeScript. Für C# wird `csharp-ls` genutzt; die erste Prüfung dauert dort bis zu einer Minute, weil der Server das Projekt einliest.
- **Einstellungen → Sprachen:** Zeigt je Sprache (Python, JavaScript/TypeScript, C#, PHP, SQL, SQLScript, ABAP), was die App prüfen kann und was fehlt. Fehlende Werkzeuge stehen mit Installationsbefehl zum Kopieren darunter.
- **Messumfang „Meine Sprachen“** im Modellvergleich mit fünf Aufgaben: C#-Warenkorb mit Rabatt und Rundung, PHP-Rechnung mit Mehrwertsteuer, PHP-Kontaktformular (geprüft über den eingebauten PHP-Webserver), T-SQL-Bericht und ABAP-Klasse mit ABAP-Unit-Tests. Die ABAP-Aufgabe wird nur statisch bewertet (abaplint und feste Prüfpunkte), weil es ohne SAP-System keine Ausführung gibt. Fehlt das nötige Werkzeug (dotnet, php, abaplint), wird die Aufgabe übersprungen und nicht als Fehler gezählt.

## 0.9.1 – 17.12.2026

Version 0.9.0 wurde nicht veröffentlicht, weil ein Test beim Bau unter Windows fehlschlug. 0.9.1 enthält alles aus 0.9.0 und zusätzlich:

- Sprachserver: Ein gerade gestarteter Server (z. B. für TypeScript) liefert bei der ersten Frage nach Verwendungen manchmal noch nichts, weil er das Projekt erst lädt. Die App fragt dann bis zu viermal im Abstand von einer Sekunde nach.
- Beim Bau werden auch die SQL-Prüfungen mitgetestet.

## 0.9.0 – 17.12.2026 – Sprint 10 „ABAP, SQL-Dialekte, SQLScript“

### Neu
- **SQL-Dialekt erkennen:** SQLite, T-SQL (SQL Server), MySQL/MariaDB, PostgreSQL, Oracle und SAP HANA (SQLScript, auch `.hdbprocedure` & Co.) werden an Datentypen, Funktionen und Schreibweisen erkannt. Das Modell bekommt den Dialekt genannt und soll genau dafür schreiben.
- **SQL-Prüfung nach jeder Änderung:** Syntaxprüfung im erkannten Dialekt (mit `sqlglot`, wird mitinstalliert). Gemeldet werden nur Fehler, die durch die Änderung neu sind.
- **SQLScript-Prüfung (HANA):** Offene oder falsch geschlossene Blöcke (`BEGIN/END`, `IF/END IF`, `FOR/END FOR` …) und benutzte `:variablen`, die nirgends deklariert sind.
- **ABAP-Prüfung mit abaplint** (offline, wenn installiert: `npm i -g @abaplint/cli`): Syntaxfehler und unbekannte lokale Variablen, Klassen und Methoden. Z-Objekte, die nur im SAP-System liegen, gelten nicht als Fehler.
- **Ehrliches Ergebnis:** Lässt sich der Code hier nicht ausführen (ABAP, SQLScript, T-SQL …), heißt es „Statisch geprüft, nicht ausgeführt“ mit den nächsten Schritten im SAP-System bzw. in der Datenbank. Bei ABAP gibt es den Knopf „ABAP-Unit-Test schreiben lassen“.
- Die Projektkarte zeigt jetzt auch Tabellen, Sichten und Prozeduren aus SQL-Dateien.

### Geändert
- Der SQLite-Selbsttest läuft nur noch für SQLite bzw. portables SQL, nicht mehr für T-SQL, HANA & Co.

## 0.8.0 – 17.12.2026 – Sprint 9 „C# und PHP“

### Neu
- **Selbsttest für C#:** Hat ein C#-Projekt keine Tests, legt die App ein verstecktes Hilfsprojekt `.selbsttest/` an, das dein Projekt nur referenziert. Das Modell schreibt dort seine Prüfungen (`pruefe(...)`, `wirft<Ausnahme>(...)`), die App führt sie mit `dotnet run` aus und löscht danach alles wieder. Dein Projekt bleibt unverändert.
- **Selbsttest für PHP:** `_selbsttest.php` lädt die geänderten Dateien. Seiten, die beim Laden etwas ausgeben, ruft der Selbsttest über den eingebauten PHP-Webserver auf (`abrufen('seite.php?x=1')`, auch mit Formular-Daten). Warnungen wie „undefinierte Variable“ zählen als Fehler.
- **Prüfung nach jeder Änderung:** PHP-Dateien mit `php -l` (nur neue Syntaxfehler). C# im Modus „Alles automatisch“ mit `dotnet build`: Fehler in den geänderten Dateien und kaputte Aufrufe in anderen Dateien.
- **Gelöschte Methoden und Klassen in PHP und C#:** Wird etwas Entferntes woanders im Projekt noch benutzt, erfährt das Modell es mit Dateiname.

### Geändert
- `cargo test`, `go test`, Maven und Gradle gelten nur noch als Tests, wenn es im Projekt wirklich Tests gibt. Sonst prüft die App mit Übersetzen bzw. Selbsttest.
- PHP-Programme, die auf Eingaben warten (`fgets(STDIN)`, `readline()`), bekommen keinen Selbsttest, sondern den ehrlichen Hinweis.

## 0.7.4 – 17.12.2026

### Behoben
- Warteschlange: Ab dem zweiten Auftrag erfährt das Modell, dass er auf einem eigenen, neuen Zweig läuft und die Änderungen früherer Aufträge dort nicht vorhanden sind (vorher beschrieb die README z. B. eine Funktion, die es auf dem Zweig gar nicht gab).
- Gelöschte Funktionen: Die Schnittstellen-Prüfung zählt das Selbsttest-Gerüst `_selbsttest.py` nicht mehr als Nutzer. Das Löschen von `wirft` löste dadurch eine falsche Warnung aus.

## 0.7.3 – 17.12.2026

### Behoben
- Die App blieb scheinbar hängen, wenn eine geänderte Python-Datei beim Laden ein Programm startet (z. B. einen Webserver ohne `if __name__ == "__main__":`). Der Selbsttest hat sie importiert und wartete dann bis zum Zeitlimit (3 Minuten, mehrfach). Jetzt erkennt die App solche Dateien, startet sie im Hintergrund statt sie zu importieren, beendet sie am Ende und zeigt ihre Ausgabe samt Fehlermeldungen.

## 0.7.2 – 17.12.2026

### Behoben
- Server, die das Modell für seinen Selbsttest gestartet und wieder beendet hat, startet die App für ihre eigene Prüfung kurz neu. Bisher scheiterte die Prüfung dann an „Verbindung abgelehnt“, und das Modell drehte sich im Kreis.
- `python server.py &` blockierte bis zum Zeitlimit (über 90 Sekunden). Jetzt sagt die App sofort, dass so nichts im Hintergrund läuft, und verweist auf „Programm starten“. Auch bei Zeitüberschreitung kommt dieser Hinweis.
- Befehle wie `cd abnahme && python server.py` im Projekt „abnahme“ scheiterten („Pfad nicht gefunden“) – der Befehl läuft schon im Projektordner, das `cd` wird jetzt weggelassen.
- Ruft das Modell im Selbsttest eine Prüfhilfe falsch auf (z. B. `rechner.wirft(...)`), erklärt die App das – statt dass das Modell die Hilfe in den Projektcode schreibt.

## 0.7.1 – 17.12.2026

### Behoben
- „Annehmen“ / „Ablehnen“: Jede Änderung ist jetzt ein eigener Abschnitt, auch wenn mehrere nur wenige Zeilen auseinanderliegen (z. B. drei Docstrings in einer kurzen Datei). Bisher wurden sie zu einem Abschnitt zusammengefasst und ließen sich nicht einzeln ablehnen.

## 0.7.0 – 17.12.2026

### Arbeitsablauf
- **Änderungen einzeln annehmen oder ablehnen:** Im Block „Dateien geändert“ hat jeder Abschnitt die Knöpfe „Annehmen“ und „Ablehnen“. Ablehnen nimmt genau diesen Abschnitt sofort zurück (Kodierung und Zeilenenden bleiben); das Modell erfährt es im nächsten Auftrag. „Rückgängig“ für alles gibt es weiterhin.
- **Programme starten und beobachten:** Das Modell kann ein Programm im Hintergrund starten (z. B. Webserver oder Fenster-Programm), seine Ausgabe lesen und es wieder beenden. Stürzt es ab, sieht das Modell die Fehlermeldung. Im Chat sieht man „Programm läuft“ mit Ausgabe und „Beenden“. Höchstens drei Programme gleichzeitig; Rückfragen wie bei Befehlen; am Ende des Auftrags wird alles beendet.
- **Warteschlange:** Neuer Knopf neben „Senden“ – Aufträge laufen nacheinander. Während AI Code Assistant arbeitet, stellt Enter den nächsten Auftrag an. In Git-Projekten ohne ungespeicherte Änderungen bekommt jeder Auftrag einen eigenen lokalen Zweig vom selben Ausgangsstand; danach geht es zurück. Am Ende ein Bericht. Nichts wird hochgeladen, Rückfragen gelten wie immer; Stoppen hält die Warteschlange an.
- **Eigene Prüfaufgaben verwalten:** Im Modellvergleich unter „Eigene Aufgaben“ umbenennen und löschen.

### Genauer arbeiten
- Beim Bearbeiten bleibt das Dateiende erhalten – Modelle hängen sonst gern unsichtbare Leerzeilen an, die Tests brechen können, die Dateien Zeichen für Zeichen vergleichen.
- SQL-Selbsttest führt jetzt auch Migrationen aus (ALTER, UPDATE …), zeigt Fehler und die geänderten Tabellen und kann Sonderfälle auf einer zweiten Datenbank prüfen.
- Ändert das Modell dieselbe Datei viermal, ohne zwischendurch etwas auszuführen, fordert die App es auf, das Ergebnis wirklich anzusehen.
- Sprachserver ordnen Meldungen unter Windows jetzt zuverlässig zu (Laufwerksbuchstaben in unterschiedlicher Schreibweise). Die Windows-Tests laufen gegen echte pyright- und TypeScript-Sprachserver.

## 0.6.1 – 17.12.2026

### Behoben
- Vergessener Import (z. B. `BestandFehler` benutzt, aber nicht importiert) wird jetzt gleich nach der Änderung gemeldet – auch ohne installiertes ruff und auch dann, wenn das Modell mit einem eigenen Selbsttest prüft. Bisher sah das Modell dort nur „Regel nicht erfüllt“ und suchte den Fehler bis zum Schrittlimit an der falschen Stelle (Abnahmelauf 0.6.0, Aufgabe „Lager und Bestellungen“).

## 0.6.0 – 17.12.2026

### „Immer wissen, wo“ – Ort und Arbeitsweise
- **Projekt-Anzeige oben:** Projektname und GitHub-Zustand („nicht auf GitHub“ oder besitzer/repo mit ↑/↓). Ein Klick öffnet das neue **Projekt-Fenster** mit drei Abschnitten: **Ort** (im Explorer öffnen, anderen Ordner, zuletzt benutzt), **GitHub** (optional: hochladen, holen, Zweig) und **Arbeitsweise** (Code/Chat, Rückfragen). Ein Projekt ist immer ein Ordner auf diesem PC – GitHub ist nur ein Anschluss.
- **Startseite mit drei Wegen:** Ordner öffnen, Projekt von GitHub holen, neues leeres Projekt. Der Ordner für neue Projekte ist sichtbar und änderbar.
- **GitHub-Konto nur noch in den Einstellungen;** das Hochladen-Formular steht übersichtlich untereinander.
- **Unter dem Eingabefeld** steht, wo und wie gearbeitet wird („Arbeitet in: … · Code – darf Dateien ändern · Dateien frei, Befehle nach Rückfrage“). Klick öffnet das Projekt-Fenster. Nichts wird mehr abgeschnitten, auch bei 150 % Zoom.

### Verstehen
- **Abhängigkeiten:** Liest das Modell eine Datei, sieht es, welche Stellen sie verwenden (Python, JavaScript/TypeScript, C#, Java, Go). Ändert es eine Funktionskopfzeile, nennt die App die Aufrufer.
- **Sprachserver, wo installiert** (pyright, typescript-language-server, OmniSharp/csharp-ls, gopls, rust-analyzer): genaue Verwendungen und neue Typfehler nach einer Änderung. Ohne Sprachserver wie bisher.
- **Fehler „seit dem letzten Stand“:** Hat das Projekt Git, bekommt das Modell die letzten Commits und ihre Änderungen gleich mit – dort steckt der Fehler meist.

### Empfehlen und Messen
- **Empfohlen für deinen PC** jetzt auch für große Grafikkarten: 24 GB gemma4:31b, 16 GB gemma4:26b-a4b, 8 GB qwen3.5:9b – mit passendem Gedächtnis und Messwerten (deine eigenen, sonst deine Cloud-Gegenprobe, sonst die des Entwicklers).
- **Gegenprobe im Modellvergleich:** Gescheiterte Aufgaben einmal mit einem starken (Cloud-)Modell lösen lassen. Die App sagt je Aufgabe, ob das lokale Modell zu schwach war oder ob Aufgabe oder App geprüft werden sollten.
- **Eigene Prüfaufgaben:** Nach einem gelösten und geprüften Auftrag „Als Prüfaufgabe speichern“ – erscheint im Modellvergleich unter „Eigene Aufgaben“ (bleibt auf diesem PC).
- Prüfaufgabe „Falsche Farben in allen Stilen“ (großes Projekt) startet jetzt mit Git-Verlauf. Ergebnisse davor sind nicht direkt vergleichbar.

### Sicherheit
- Lint-Werkzeuge und Sprachserver aus dem Projektordner (z. B. node_modules, .venv) startet die App nur noch im Modus „alles ohne Rückfrage“. Sonst nur Programme, die auf dem PC installiert sind – ein heruntergeladenes Projekt kann so nichts unbemerkt ausführen.

## 0.5.0 – 17.12.2026

### „Verstehen“ – Zusammenfassung des Sprints (0.4.1 bis 0.4.10)
- **Härtere Prüfaufgaben:** neuer Umfang „sehr schwer“ (5 Aufgaben über mehrere Dateien) und „Großes Projekt“ (3 Aufgaben im echten Projekt Pygments mit rund 2.800 Dateien).
- **Cloud wie lokal messen:** Im Modellvergleich lässt sich für Cloud-Modelle das Gedächtnis eines lokalen Rechners einstellen (z. B. „wie 24 GB“).
- **Kein Im-Kreis-Drehen mehr:** Die App erkennt Stillstand (nichts Neues, oder Tests werden nicht besser), zeigt dem Modell seine Änderungen gegenüber dem Original und verlangt die kleinste Änderung. Neues Werkzeug „Original wiederherstellen“.
- **Schrittbudget nach Fortschritt:** bis zu 15 Zusatzschritte, solange die Prüfungen besser werden; sonst ehrlicher Zwischenstand.
- **Verlässlichere Testläufe:** fehlendes Testwerkzeug gilt nicht mehr als Fehler, Testdateien mit fehlenden Zusatzpaketen werden übersprungen, vorhandene Tests sind vor dem Überschreiben geschützt.
- **Robuster:** Cloud-Lesefehler werden wiederholt, Abbrechen wirkt sofort, der Modellvergleich wartet nie mehr auf Erlaubnisse.
- **Übersichtlicher:** aufgeräumte Seitenleiste „Messwerte & Vergleich“, Neustart-Knopf in den Einstellungen.
- **Gemessen** mit gemma4:31b-cloud (32.768 Token, 3 Durchläufe): schwer 14 von 15, sehr schwer 12 von 15, groß 5 von 9.

## 0.4.10 – 17.12.2026

### Behoben
- Modellvergleich: Wollte ein Modell im Internet suchen, wartete die App bis zum Zeitlimit (7 Minuten) auf eine Erlaubnis, die im Vergleich niemand geben kann. Jetzt werden Rückfragen im Vergleich sofort abgelehnt, und die Internet-Werkzeuge sind dort ganz aus – der Vergleich bleibt offline, fair und wiederholbar.

## 0.4.9 – 17.12.2026

### Verbessert
- „Messwerte & Vergleich“: Die Ergebnistabelle wird nicht mehr rechts abgeschnitten. Lange Fehlermeldungen brechen um und sind gekürzt (ganzer Text beim Darüberfahren). Die Spalte „Modell“ erscheint nur, wenn mehrere Modelle laufen, dafür steht bei mehreren Durchläufen „Lauf 1, 2, 3“ an der Aufgabe. Auf breiten Bildschirmen wird die Seitenleiste breiter.
- Bei Cloud-Modellen steht „läuft in der Cloud“ statt „Grafikspeicher unbekannt“.

## 0.4.8 – 17.12.2026

### Neu
- Neues Werkzeug „Original wiederherstellen“: Hat sich das Modell verrannt, setzt es eine Datei mit einem Schritt auf den Stand vor dem Auftrag zurück, statt den alten Code mühsam nachzubauen. Der Hinweis „im Kreis gedreht“ bietet das jetzt ausdrücklich an. Im Chat-Modus ist das Werkzeug wie alle ändernden Werkzeuge aus.

## 0.4.7 – 17.12.2026

### Verbessert
- Im Kreis drehen wird jetzt auch erkannt, wenn das Modell jedes Mal etwas anderes umbaut, die Tests aber nicht besser werden: Nach drei Testläufen ohne Verbesserung zeigt AI Code Assistant ihm alle Änderungen gegenüber dem Original und verlangt die kleinste mögliche Änderung.

## 0.4.6 – 17.12.2026

### Neu
- Ist ein Update installiert, steht in den Einstellungen unter „Updates“ jetzt direkt neben „Jetzt nach Updates suchen“ der Knopf „Jetzt neu starten“. Den Dialog muss man dafür nicht mehr schließen.

### Verbessert
- Schrittbudget nach Fortschritt: Werden die Tests oder der Selbsttest kurz vor dem Schrittlimit besser, bekommt das Modell bis zu 15 weitere Schritte (je 5). Ohne Fortschritt ist beim Limit Schluss, mit ehrlichem Zwischenstand („Bester Stand: 3 von 5 Prüfungen bestanden“).
- Im Kreis drehen: Bringen drei Schritte nacheinander nichts Neues, zeigt AI Code Assistant dem Modell alle seine Änderungen gegenüber dem Original und verlangt die kleinste mögliche Änderung. Bringen auch die nächsten Schritte nichts, hört es ehrlich auf, statt bis zum Schrittlimit weiterzulaufen.
- Eine Änderung, die nichts ändert, meldet jetzt „Datei ist schon so – führe den Test aus“ statt „geändert“.

## 0.4.5 – 17.12.2026

### Verbessert
- Vorhandene Tests bleiben erhalten: Will das Modell beim Ergänzen eines Tests einen bestehenden Test überschreiben oder löschen, lehnt AI Code Assistant das ab und erklärt, wie man den neuen Test daneben setzt. Ausnahme: Du bittest ausdrücklich darum, Tests zu löschen.
- Braucht eine Testdatei ein Zusatzpaket, das nicht installiert ist, hat pytest bisher den ganzen Testlauf abgebrochen – kein einziger Test lief. Jetzt überspringt AI Code Assistant solche Dateien, sagt Bescheid und führt die übrigen Tests aus.

## 0.4.4 – 17.12.2026

### Verbessert
- Fehlt auf dem Rechner das Testwerkzeug (z. B. „No module named pytest“), gilt das nicht mehr als „Tests schlagen fehl“. AI Code Assistant sagt Bescheid und prüft stattdessen mit einem eigenen Prüfskript. Vorher bekam das Modell die falsche Meldung, seine Änderung sei kaputt.
- Kann der Modell-Server einen Werkzeugaufruf nicht lesen („tool call could not be parsed“, kommt bei Cloud-Modellen vor), fragt AI Code Assistant bis zu zweimal neu, statt die Aufgabe abzubrechen.

## 0.4.3 – 17.12.2026

### Neu
- **Umfang „Großes Projekt“** im Modellvergleich: 3 Aufgaben am echten Open-Source-Projekt Pygments 2.21.0
  (Lizenz BSD-2-Clause, 2.796 Dateien): ein Fehler in der Stil-Vererbung, ein neuer Filter an der richtigen Stelle
  und eine Schnittstellen-Änderung mit 12 Aufrufern. Das Projekt wird beim ersten Lauf geladen (ca. 5 MB), über
  eine Prüfsumme kontrolliert und sicher entpackt. Die Bewertung zählt auch Rückschritte in den über 2.000
  vorhandenen Tests des Projekts. Zeitlimit je Aufgabe 15 Minuten. Ohne Internet beim ersten Lauf werden die
  Aufgaben übersprungen, nicht als Fehler gezählt.

## 0.4.2 – 17.12.2026

### Verbessert
- **„Messwerte & Vergleich“ aufgeräumt:** Kopfzeile mit Schließen-Knopf und drei Reitern – Modellvergleich, Tempo
  (Geschwindigkeitstest, Speichersparmodus, Messwerte der Sitzung) und Fehlerbericht. Die App merkt sich den Reiter.
  Der Modellvergleich geht in drei Schritten vor: 1. Aufgaben, 2. Modelle, 3. Ablauf (Durchläufe, Gedächtnis für
  Cloud-Modelle, Qualitätstest eingeklappt). Der Start-Knopf bleibt beim Blättern sichtbar, Cloud-Modelle sind
  markiert, das letzte Ergebnis hat eine eigene Überschrift.

### Behoben
- Schickt ein Modell sehr viele Werkzeugaufrufe in einer Antwort (im Vergleich einmal 57 fast gleiche), führt die App
  nur die ersten 8 verschiedenen aus, sagt dem Modell Bescheid und lässt es weiterarbeiten. Vorher endete der Auftrag
  sofort mit „wiederholt dieselben Schritte“.

## 0.4.1 – 17.12.2026

### Neu
- **Umfang „Sehr schwere Aufgaben“** im Modellvergleich: 5 Aufgaben über mehrere Dateien – Beträge auf Cent umstellen
  und alle Aufrufer anpassen, Absturz aus einem Stacktrace beheben (Ursache in anderer Datei), Summen-Berechnung
  per Refactoring zusammenführen (vorhandene Tests müssen bestehen), Gutschein-Regeln in einem JavaScript-Shop,
  SQL-Migration mit Sicht und Abfrage.
- **Cloud-Modelle wie lokal messen:** Im Modellvergleich lässt sich für Cloud-Modelle das Gedächtnis wählen
  (groß, etwa wie 24 GB, etwa wie 16 GB). So zeigt ein Cloud-Lauf, was dasselbe Modell auf einem eigenen Rechner
  schaffen würde. Das gewählte Gedächtnis steht im Ergebnis.

## 0.4.0 – 17.12.2026

### „Präzision“ – Zusammenfassung des Sprints (0.3.3 bis 0.3.17)
- **Feste Prüfungen nach jeder Änderung:** Linter und Typprüfer (was im Projekt oder auf dem PC vorhanden ist),
  dazu eingebaute Prüfungen für falsche Funktionsaufrufe und veränderte Schnittstellen.
- **Projektregeln** in `.aica/regeln.md`, die bei jedem Auftrag mitgehen.
- **Plan zuerst** bei größeren Aufträgen, mit Fortschritt je Schritt.
- **Fehlermeldung → Stelle:** Eingefügte Stacktraces und Fehler-Screenshots führen direkt zur Datei und Zeile.
- **Rückfragen als Auswahl** mit Knöpfen.
- **Grafikkarten aller Hersteller** werden erkannt.
- **Selbsttest mit Gerüst und zweitem Blick:** Das Modell prüft seine Änderung Regel für Regel; ein frischer
  Modellaufruf sucht danach noch übersehene Regeln.
- **Kleines Gedächtnis besser genutzt:** Volle Anfragen werden erkannt und gekürzt wiederholt, lange Aufträge
  verdichten ältere Schritte.

### Abnahme
- Schwere Aufgaben, starkes Modell (gemma4:31b-cloud): **5 von 5**.
- qwen3.5:9b: schwere Aufgaben 1 von 5 (Punkte 3,1 von 5), leichte Aufgaben 3 von 3 – kein Rückschritt.

## 0.3.17 – 17.12.2026

### Geändert
- **Aufgabe „Zwischenspeicher mit Ablaufzeit“ eindeutig:** Der Text sagt jetzt, dass ein Eintrag genau nach
  `lebensdauer` ms schon als abgelaufen gilt. Vorher ließ er diese Grenze offen, die Prüfung verlangte sie aber.
  Ergebnisse von js_lru vor 0.3.17 sind darum nur eingeschränkt vergleichbar.

## 0.3.16 – 17.12.2026

### Behoben
- **Kein Hängen mehr wegen einer falschen Sicherheitswarnung:** `meinSpeicher.delete('x')` (Methode einer Map oder
  eines Objekts) galt als „löscht Dateien per Skript“. Jetzt zählen nur echte Dateilöschungen wie `File.Delete(…)`.
- **Modellvergleich wartet nicht mehr auf eine Erlaubnis:** Braucht ein Befehl eine Zustimmung, obwohl niemand da ist,
  lehnt die App sofort ab und sagt dem Modell, es soll anders prüfen. Vorher wartete der Vergleich unsichtbar bis zum
  Zeitlimit (im Cloud-Lauf: js_lru gelöst, aber nach 420 s als „Zeitlimit“ gewertet).
- **Abbrechen wirkt sofort, auch wenn die Verbindung zum Modell hängt** (z. B. Cloud-Modell in der Warteschlange).
  Vorher konnte es bis zu 10 Minuten dauern.

## 0.3.15 – 17.12.2026

### Behoben
- **Selbsttest-Gerüst bleibt erhalten:** Im Abnahmelauf hat das Modell das fertige Gerüst in 4 von 5 Aufgaben sofort
  mit einem eigenen, fehlerhaften Skript überschrieben. Jetzt lehnt die App das ab und verlangt, die Prüfungen mit
  `edit_file` an der Markierung einzufügen. Ein eigenes Skript, das Prüfhilfe und Zähler des Gerüsts behält, ist
  weiter erlaubt.
- Das Gerüst lädt keine Prüfdateien mehr als Modul (z. B. `test_bericht.py`, `x.spec.js`), die das Modell vorher
  selbst angelegt hat.

## 0.3.14 – 17.12.2026

### Neu
- **Selbsttest mit fertigem Gerüst:** Hat ein Projekt keine Tests, schreibt AI Code Assistant das Prüfskript jetzt
  selbst vor: Module laden (Python, JavaScript) bzw. Schema und Daten in eine SQLite-Datenbank laden, die Abfrage
  ausführen und alle Ergebniszeilen anzeigen (SQL), dazu eine Prüfhilfe mit klarer Ausgabe („OK …“ / „FEHLT …“).
  Das Modell ergänzt nur noch die Prüfungen. Im Abnahmelauf gingen bis zu 7 von 12 Schritten für Fehler im eigenen
  Prüfskript verloren. Ein Gerüst ohne Prüfungen gilt nie als bestanden.
- **Vollständige Protokolle:** `letzter_verlauf.json` und die Protokolle im Modellvergleich enthalten wieder den
  ungekürzten Verlauf, auch wenn die App ihn für das Modell kürzen musste. So lassen sich Fehler genau nachvollziehen.

## 0.3.13 – 17.12.2026

### Neu
- **Schnittstellen-Prüfung:** Nach jeder Änderung prüft die App ohne Modell, ob eine Datei noch dasselbe anbietet wie
  vorher. Wird aus `module.exports = { Verteiler }` plötzlich `module.exports = Verteiler`, fällt ein exportierter Name
  weg oder verschwindet eine Python-Funktion, die woanders im Projekt noch benutzt wird, bekommt das Modell das sofort
  als Fehler zurück. Anlass: Im Abnahmelauf war der Code von js_ereignisse großteils richtig, aber die geänderte
  Exportzeile ließ jeden Aufrufer scheitern.

## 0.3.12 – 17.12.2026

### Behoben
- **Lange Aufträge passen ins kleine Gedächtnis:** Innerhalb eines Auftrags werden ältere Rückmeldungen (z. B.
  Ausgaben fehlgeschlagener Selbsttests) gekürzt und, wenn nötig, die ältesten Arbeitsschritte weggelassen. Der Auftrag
  selbst, die letzten Schritte und die Liste der geänderten Dateien bleiben erhalten. Im Abnahmelauf mit 0.3.11 lief
  noch jeder dritte Aufruf voll; mit dem echten Verlauf nachgerechnet bleibt die Eingabe jetzt bei rund 5.700 von
  8.192 Token.
- **Weniger Ballast bei kleinem Gedächtnis (bis 12.288 Token):** GitHub- und Internet-Werkzeuge werden dem Modell nur
  angeboten, wenn der Auftrag danach klingt (z. B. „GitHub“, „Repo“, „recherchiere“, „im Internet“). Das spart rund
  1.000 Token je Aufruf.

## 0.3.11 – 17.12.2026

### Behoben
- **Abgeschnittene Antworten bei kleinem Gedächtnis:** Im Abnahmelauf stieß jeder dritte Modellaufruf an die Grenze
  des Gedächtnisses (8192 Token). Ollama hat dann den Anfang der Eingabe still abgeschnitten oder die Antwort mitten im
  Satz beendet – daher die vielen „leeren Antworten“ und halb geschriebenen Dateien. Die App erkennt das jetzt, kürzt
  ältere Teile des Verlaufs stärker und holt die Antwort einmal neu. Außerdem werden ältere, bereits gespeicherte
  Datei-Inhalte im Verlauf gekürzt (sie stehen ja in der Datei). Das hilft auf jedem Rechner mit kleinem Gedächtnis.

## 0.3.10 – 16.12.2026

### Behoben
- **Neue Dateien wurden übersehen:** War der Projektordner beim ersten Auftrag leer, blieb die Projektübersicht für das
  Modell leer – auch nachdem darin ein Spiel oder Programm entstanden war. In einem neuen Chat hielt das Modell den
  Ordner deshalb für leer und stellte nur Rückfragen. Jetzt wird die Übersicht neu erstellt, wenn sie leer war oder ein
  neuer Chat beginnt; Dateien, die während eines Chats dazukommen, werden dem Modell einmal kurz genannt.

## 0.3.9 – 16.12.2026

### Neu
- **Zweiter Blick auf die Regeln:** Besteht der Selbsttest, liest das Modell den fertigen Code noch einmal mit frischem
  Kopf (ohne den langen Verlauf) und prüft ihn Regel für Regel gegen den Auftrag – gezielt auf Randfälle wie „gleicher
  Artikel zweimal“, „leere Eingabe“ oder „je Gruppe zählen“. Findet es eine Lücke, bessert das Modell nach und ergänzt
  dafür eine Prüfung im Selbsttest. Abschaltbar unter Einstellungen → „Zweiter Blick auf die Regeln“.
- **Plan-Fortschritt:** Die Plan-Karte zeigt während der Arbeit, welche Schritte erledigt sind
  („Plan · 2 von 5 Schritten erledigt · jetzt: Schritt 3“) und hakt sie ab. Ist der Auftrag ohne Fehler fertig,
  steht dort „Plan erledigt“.

## 0.3.8 – 16.12.2026

### Neu
- **Projektregeln:** In `.aica/regeln.md` im Projekt stehen Regeln, die bei jedem Auftrag mitgegeben werden
  (z. B. „Tests mit `pytest -q` ausführen“, „Keine neuen Abhängigkeiten“). Bearbeiten über die Umgebung-Leiste
  („Regeln: … bearbeiten“). Schreibst du im Auftrag etwas wie „Benutze ab jetzt immer Typangaben“, fragt die App
  danach, ob sie das als Regel merken soll – du entscheidest mit „Merken“ oder „Nein danke“.
- **Fehlermeldung → Stelle:** Fügst du einen Fehler mit Stacktrace ein (Python, JavaScript/Node, C#, Java/Kotlin,
  Rust, MSBuild/TypeScript), findet die App Datei und Zeile im Projekt, zeigt sie als anklickbaren Verweis mit dem
  Code drumherum und gibt diese Stelle dem Modell direkt mit. Das klappt auch mit Fehler-Screenshots, deren Text
  erkannt wird. Fremde Bibliotheken und mehrdeutige Dateinamen werden ausgelassen.

### Behoben
- **Nicht mehr still stehen bleiben:** Kündigt das Modell nur an („Ich werde … erweitern mit: …“), ohne etwas zu
  ändern, hakt die App jetzt zweimal nach. Klappt es dann immer noch nicht, sagt sie ehrlich, dass nichts geändert
  wurde, gibt bei kleinem Gedächtnis einen Tipp und bietet „Jetzt umsetzen“ als Knopf an. „Erweitere …“,
  „Programmiere …“ und „Entwickle …“ zählen jetzt auch als Änderungsauftrag.

## 0.3.7 – 16.12.2026

### Verbessert
- **Grafikkarten aller Hersteller:** AI Code Assistant unterscheidet jetzt eigene Grafikkarten (NVIDIA, AMD,
  Intel Arc), Grafik im Prozessor und Apple Silicon (gemeinsamer Speicher) und wählt bei mehreren immer die eigene
  Grafikkarte. Unter Linux wird auch Intel Arc erkannt; bei mehreren NVIDIA-Karten zählt die größte.
- **Empfehlungen passend zum Rechner:** „Empfohlen für deinen PC“ richtet sich nach dem Speicher, der für Modelle
  wirklich bereitsteht – Grafikspeicher, rund zwei Drittel des gemeinsamen Speichers auf dem Mac oder, ohne eigene
  Grafikkarte, kleine Modelle für den Prozessor. Die Hinweise am Modell sagen entsprechend „passt in deine
  Grafikkarte“, „passt in deinen gemeinsamen Speicher“ oder „läuft auf dem Prozessor“.

## 0.3.6 – 16.12.2026

### Neu
- **Plan zuerst:** Bei größeren Aufträgen (z. B. „Bau eine Oberfläche …“, „Refaktoriere …“, lange Aufträge oder
  mehrere Dateien) schlägt das Modell zuerst einen nummerierten Plan vor. „Los“ übernimmt ihn, „Ändern“ öffnet ihn
  zum Bearbeiten, „Ohne Plan“ legt direkt los. Der angenommene Plan geht mit in den Auftrag und bleibt im Chat
  aufklappbar. Einstellbar unter Einstellungen → Allgemein → Prüfen: bei größeren Aufträgen / immer / nie.

## 0.3.5 – 16.12.2026

### Neu
- **Aufruf-Prüfung für Python (eingebaut, ohne Installation):** Nach jeder Änderung prüft AI Code Assistant, ob
  eigene Funktionen mit der richtigen Anzahl und den richtigen Namen von Argumenten aufgerufen werden – auch in
  Dateien, die eine geänderte Funktion nur benutzen. Außerdem findet sie Untermodule, die benutzt, aber nie
  importiert werden (z. B. `tk.filedialog` ohne `from tkinter import filedialog`). Das hilft gerade bei Programmen
  mit Fenster, für die es keinen automatischen Selbsttest gibt.

## 0.3.4 – 16.12.2026

### Neu
- **Rückfragen als Auswahl:** Braucht das Modell eine Entscheidung von dir, zeigt es eine Karte mit 2–4 Antworten
  (die empfohlene zuerst) und einem Feld für eine eigene Antwort. Ein Klick genügt, der Auftrag läuft weiter.
  Schreibt ein Modell die Frage nur als Text mit Aufzählung oder fragt „Soll ich …?“, erscheinen darunter
  trotzdem passende Knöpfe.
- **Linter und Typprüfer nach jeder Änderung:** AI Code Assistant nutzt, was im Projekt oder auf deinem PC schon
  vorhanden ist (ruff, mypy, node --check, tsc, eslint, go vet, cargo check). Nur Fehler, die durch den Auftrag neu
  entstanden sind, gehen ans Modell zurück. Die Ergebnis-Karte zeigt das Linter-Ergebnis. Abschaltbar unter
  Einstellungen → Allgemein → Prüfen.

### Behoben
- Antwortete das Modell auf die Bitte um einen Selbsttest leer, endete der Auftrag nach der reinen
  Übersetzungsprüfung – ohne dass je ein Selbsttest lief (im Abnahmelauf bei 7 von 15 Aufgaben). Jetzt fordert
  AI Code Assistant den Selbsttest bis zu zweimal erneut an.

## 0.3.3 – 16.12.2026

### Verbessert
- **Modelle:** Oben stehen bis zu drei Modelle, die zu deinem Grafikspeicher passen („Empfohlen für deinen PC“) –
  mit einem Klick installieren und verwenden. Alle weiteren Modelle und die Cloud-Modelle sind aufklappbar.
  Neu in der Liste: qwen3.5:27b und qwen3.5:35b für Grafikkarten mit viel Speicher.
- **GitHub:** Zuerst das aktuelle Projekt und die wichtigsten Aktionen. Bau-Status, Lizenz & Sicherheit und
  „Anderes Repository“ liegen unter „Mehr“.
- **Einstellungen:** Nur noch zwei Reiter, „Allgemein“ und „Erweitert“. Die Reiterleiste bleibt beim Scrollen stehen.
- **Erster Start:** Eine Checkliste mit drei Schritten (Ollama, Modell, Projekt oder einfach chatten).
- **Leere Listen** sagen, was zu tun ist, und haben einen passenden Knopf. Symbol-Knöpfe haben Tooltips.
- **Hinweis bei sehr allgemeinen Ordnern** (z. B. Desktop, Downloads oder ein Ordner mit sehr vielen Dateien):
  Du kannst einen Unterordner wählen oder den Hinweis ausblenden.

## 0.3.2 – 16.12.2026

### Verbessert
- **Kein Selbsttest bei Programmen mit Fenster oder Eingabe** (z. B. matplotlib, tkinter, `input()`): Ein Prüfskript
  kann dort das Wichtige nicht prüfen. Statt zu warten, sagt die Ergebnis-Karte „Bitte selbst ausprobieren“.
- **Erlaubte Befehle und Änderungen werden zusammengefaltet:** Nach deinem „Erlauben“ wird aus der großen Karte eine
  Zeile im Arbeitsblock. Abgelehnte und riskante Befehle bleiben sichtbar.

### Behoben
- Ein Auftrag hing minutenlang, wenn ein Prüflauf ein matplotlib-Fenster öffnete (der Befehl wartete, bis das
  Fenster geschlossen wurde). Von AI Code Assistant gestartete Befehle öffnen jetzt keine matplotlib-Fenster mehr.

## 0.3.1 – 16.12.2026

### Behoben
- Der Chat-Modus verlangte beim Start ohne Projekt trotzdem einen Ordner. Jetzt startet der freie Chat sofort;
  „Projekt einbeziehen“ lässt dich dann einen Ordner wählen. Nur der Code-Modus fragt nach einem Projekt.

## 0.3.0 – 16.12.2026

### Neu – „Verständlich bedienen“
- **Arbeitsblock:** Die Schritte eines Auftrags (Dateien lesen, ändern, Befehle, Prüfungen) stehen zusammengeklappt
  in einem Block. Oben zeigt eine Zeile live, was gerade passiert; am Ende eine Zusammenfassung wie
  „1 Datei angesehen · 2 geändert · 2 Befehle“. Ein Klick klappt die Einzelschritte auf. Warnungen bleiben sichtbar.
- **Ergebnis-Karte** am Ende jedes Auftrags: „Fertig und geprüft“, „Noch nicht fertig“ (mit „Weiter verbessern“)
  oder „Geändert, aber nicht geprüft“ (mit „Test schreiben lassen“).
- **Freier Chat:** Im Chat-Modus redest du jetzt ganz normal mit dem Modell – ohne dein Projekt. Mit
  „Projekt einbeziehen“ unter dem Eingabefeld darf es dein Projekt lesen (ändert aber nichts). Freie Chats stehen in
  der Liste als „Freier Chat“ und wechseln beim Öffnen nicht das Projekt.
- **Modus immer sichtbar:** Etikett unter dem Eingabefeld („Darf Dateien ändern“ / „Nur Fragen – ändert nichts“),
  ein Klick wechselt. Die Vorschläge im leeren Chat passen zum Modus.

### Verbessert
- Verständliche Begriffe: „Darf ändern: …“ statt „Dateien automatisch“, „Gedächtnis“ statt Kontext-Token,
  „gründlich“ statt „denkt nach“, „schnell/langsamer“ statt GPU-Prozent, „Selbsttest“ statt „Prüfskript“.
  Die genauen Zahlen stehen weiter im Tooltip.
- GitHub hat nur noch einen Ort: den Knopf oben (auch ohne geöffnetes Projekt).

## 0.2.9 – 16.12.2026

### Neu
- **Cloud-Modelle von Ollama** (z. B. `kimi-k2.6:cloud`): im Modell-Fenster einfach den Namen eintragen und
  herunterladen. Vorher einmal `ollama signin` im Terminal. Cloud-Modelle sind mit „☁ Cloud“ markiert; vor der
  ersten Nutzung fragt die App nach, denn dein Code wird dann an ollama.com geschickt. Sie bekommen automatisch
  einen großen Kontext (64.000 Token) und brauchen keinen Grafikspeicher.
- **Code/Chat-Umschalter jetzt über der Gesprächsliste.** Die Liste zeigt nur die Gespräche des gewählten Modus;
  jedes Gespräch merkt sich seinen Modus.

### Verbessert
- Antwortet das Modell leer, obwohl sein Prüfskript noch fehlschlägt, kostet das keine der drei
  Nachbesserungsrunden mehr – es bekommt stattdessen eine deutlichere Aufforderung.
- Die Rückmeldung ans Modell nennt jetzt den echten Prüfbefehl statt „Exit 1“.

### Behoben
- Im GitHub-Fenster klebte der Hinweis „Das geht auch im Chat …“ direkt an den Schaltflächen.

## 0.2.8 – 16.12.2026

### Neu
- **Umschalter Code/Chat** unter dem Eingabefeld (auch Strg+Umschalt+M). Im **Chat-Modus** liest AI Code Assistant
  nur und antwortet – es ändert keine Dateien, führt keine Befehle oder Tests aus und übernimmt keinen Code aus dem
  Chat in Dateien. Gut für Fragen, Erklärungen und Audits. Im **Code-Modus** arbeitet es wie bisher.

### Behoben
- Beim Neustart nach einem Update stand das Logo links statt in der Fenstermitte.

## 0.2.7 – 16.12.2026

### Behoben
- Nach einer ausführlichen Analyse („Code-Audit“) erschien „Noch nichts geändert – AI Code Assistant setzt die
  Änderung jetzt um …“, obwohl keine Änderung gewünscht war. Eine ausführliche Antwort auf eine Analyse-Bitte gilt jetzt
  als fertig; das Wort „Code“ allein macht aus einer Analyse keinen Änderungsauftrag mehr.

## 0.2.6 – 16.12.2026

### Behoben
- **„Prompt zu lang“ bricht nicht mehr ab:** AI Code Assistant hält Platz für die Antwort frei, zählt die
  Werkzeugbeschreibungen mit und misst, wie viele Zeichen ein Token im aktuellen Projekt wirklich hat (Code wie C#
  braucht mehr Tokens als Text). Meldet der Modell-Server trotzdem „zu lang“, wird der Verlauf stärker gekürzt und
  automatisch weitergemacht.
- **Analysen bleiben Analysen:** Bei „Audit“, „Übersicht“, „Erkläre …“ ändert das Modell keine Dateien und führt keine
  Befehle aus – vorher schrieb es auf „Wiederhole das Audit“ eine neue Datei mit 223 Zeilen.
- **.NET:** `dotnet test` wird nur vorgeschlagen, wenn es ein Testprojekt gibt, `dotnet build` nur für SDK-Projekte.
  Alte .NET-Framework- und Office-Add-in-Projekte (VSTO) lassen sich so nicht bauen – dort fragt AI Code Assistant
  nicht mehr nach diesen Befehlen.

## 0.2.5 – 16.12.2026

### Behoben
- Bitten um eine Analyse, ein Audit, eine Übersicht oder Erklärung („Erstelle ein Funktions-Audit“) werden als Antwort
  im Chat behandelt. Vorher drängte AI Code Assistant das Modell danach, „Code zu schreiben“ – das Modell antwortete
  dann gar nicht mehr. Wer das Ergebnis als Datei möchte, schreibt es dazu („… als Markdown-Datei“).

## 0.2.4 – 16.12.2026

### Neu
- **Mit GitHub anmelden:** Einstellungen → GitHub → „Mit GitHub anmelden“. GitHub öffnet sich im Browser, du gibst
  den angezeigten Code ein und bestätigst – kein Schlüssel mehr zum Kopieren. Private Repositories sind dabei.
  Jeder Nutzer meldet sich mit seinem eigenen Konto an. Der bisherige Weg mit Zugangsschlüssel bleibt als Alternative.

## 0.2.3 – 16.12.2026

### Verbessert
- **Selbsttest-Sperre:** Hört das Modell auf, obwohl sein Prüfskript noch fehlschlägt, führt AI Code Assistant das
  Skript selbst aus und schickt das Modell mit der Fehlermeldung zurück (bis zu 3 Runden). Bleibt es rot, erscheint
  eine deutliche Warnung statt einer scheinbar fertigen Antwort. Anlass: Im Abnahmelauf endeten 11 von 12 ausgeführten Selbsttests
  rot, ohne dass es Folgen hatte.
- Hat das Modell sein Prüfskript selbst gelöscht, stellt AI Code Assistant den letzten Stand für diese Prüfung wieder her.

## 0.2.2 – 16.12.2026

### Behoben
- Bei vergrößerter Oberfläche ragten Einstellungen und andere Fenster über den Bildschirmrand hinaus; sie passen
  jetzt immer ins Fenster und lassen sich darin scrollen.

## 0.2.1 – 16.12.2026

### Neu
- **Größe der Oberfläche:** Strg + Mausrad oder Strg + Plus/Minus vergrößert bzw. verkleinert alles (50–200 %),
  Strg + 0 setzt zurück. Die Größe bleibt gespeichert; auch unter Einstellungen → Allgemein einstellbar.

## 0.2.0 – 16.12.2026

Erste Release-Version. Schwerpunkt: Das Modell soll die Randfälle eines Auftrags treffen, nicht nur den Normalfall.

### Neu
- **Selbsttest Regel für Regel:** Hat ein Projekt keine Tests, schreibt das Modell nach seiner Änderung ein kurzes
  Prüfskript. Die App zerlegt den Auftrag dafür selbst (ohne Modell) in nummerierte Regeln; das Skript muss jede
  Regel abdecken, sonst fordert die App die fehlenden gezielt nach. Das Skript wird danach wieder gelöscht.
- **Randfall-Hinweise:** Zu typischen Mustern im Auftrag (Listen, Grenzen, Entfernen, Groß-/Kleinschreibung, Fehler,
  Ablaufzeiten …) bekommt das Modell feste Fragen, z. B. „derselbe Eintrag zweimal?“ oder „genau auf der Grenze?“.
- **Bremse:** Scheitert das Prüfskript dreimal am selben Fehler, soll das Modell den Ansatz überdenken; nach 8
  Prüfläufen ist Schluss und es sagt ehrlich, was noch nicht stimmt.
- **Fehlerbericht speichern:** ein Knopf (Messwerte & Vergleich, Einstellungen → Über) legt alle Verläufe und
  Messwerte als ZIP-Datei in „Downloads“ ab – ohne Schlüssel.
- **Modellvergleich:** Fortschrittsanzeige (Aufgabe x von y, letzter Schritt, Laufzeit), Teilpunkte je Aufgabe,
  Vergleich mit dem letzten Lauf („+2 gelöst gegenüber Version 0.1.53“); das letzte Ergebnis bleibt nach einem
  Neustart sichtbar.
- **Was ist neu:** Nach einem Update zeigt die App einmal, was sich geändert hat.

### Verbessert
- Unix-Befehle des Modells (`rm`, `ls`, `cat`, `python3`) laufen unter Windows; Pfade mit vorangestelltem
  Projektordner werden gefunden.
- Anteil des Modells im Grafikspeicher wird auch bei großen Modellen ermittelt (Kontext passt sich wieder an).
- Prüfskripte mit eigenem Namen (`selbsttest.js` …) werden aufgeräumt.

## 0.1.42 – 0.1.53

- Feste Werkzeuge „Datei verschieben“ und „Parameter umbenennen“ (Importe und Aufrufstellen werden mitgezogen).
- Aufgabensammlung um 5 schwere Aufgaben erweitert, Teilpunkte je Einzelprüfung.
- Lokale Websuche im unsichtbaren Browserfenster (ohne Schlüssel und Kosten).
- Selbstprüfung findet fehlende Importe; mehrzeilige `python -c`-Befehle laufen unter Windows vollständig.
- Dunkler Modus: Auswahl- und Eingabefelder lesbar.

## 0.1.30 – 0.1.41

- Sicherheit: Sperrliste für gefährliche Befehle, Sicherungspunkt vor jeder Aufgabe, Hochladen als Pull-Request.
- Umzug in das Repository ai-code-assistant, proprietäre Lizenz.
- AMD- und Intel-Grafikkarten, Selbstprüfung für JavaScript/TypeScript, C#, Java, Go, Rust, PHP.
- Screenshots und Dateien im Chat, Texterkennung für Modelle ohne Bilderkennung, Internet-Recherche.
- GitHub: Sicherheitsprüfung vor dem Hochladen, Lizenz hinzufügen, Bau-Status, Projekt umziehen.

## 0.1.1 – 0.1.29

- Lokaler Chat-Programmierassistent mit App-Fenster, Windows-Installationsprogramm und Auto-Update.
- GitHub verbinden, Repositories lesen, anlegen und hochladen.
- Modellvergleich, Geschwindigkeitstest, Speichersparmodus für Ollama, Modellverwaltung.
- Seitenleiste mit Unterhaltungen, Umgebungsleiste mit Systemdaten und Kontextanzeige.
