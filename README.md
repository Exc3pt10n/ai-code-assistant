# KERN – lokaler Programmier-Assistent (Stufe 1)

KERN ist ein Chat-Assistent für deine Software-Projekte, ähnlich wie Claude Code oder Codex. Er läuft aber **komplett auf deinem Rechner**. Du schreibst, was du willst. KERN sucht im Projekt, liest den Code, ändert Dateien, führt Tests aus und zeigt dir am Ende, was geändert wurde. Jede Änderung kannst du mit einem Klick rückgängig machen.

## Installation (Windows)

1. **Python** installieren (Version 3.10 oder neuer): https://www.python.org/downloads/
   Beim Installieren „Add python.exe to PATH“ anhaken.
2. **Ollama** installieren: https://ollama.com/download
   Ollama führt das Sprachmodell auf deiner Grafikkarte aus. Danach läuft es unauffällig im Hintergrund.
3. Diesen Ordner irgendwo ablegen und **„KERN starten.bat“ doppelklicken**.

Beim ersten Start richtet KERN sich in etwa einer Minute selbst ein. Danach führt dich ein Assistent durch drei Schritte:

1. KERN prüft, ob Ollama läuft.
2. Du wählst ein Modell. Für eine RTX-Grafikkarte mit 8 GB ist **„Qualität“** (`qwen2.5-coder:7b`, 4,7 GB) empfohlen. Der Download startet per Klick.
3. Du wählst deinen Projektordner.

Danach arbeitest du nur noch im Chat.

Linux/macOS: `./kern-starten.sh`

## Bedienung

- **Chat:** einfach die Aufgabe beschreiben, z. B. „Der Login schlägt bei E-Mails mit Großbuchstaben fehl. Repariere das und schreib einen Test.“
- **Schritte:** Unter jeder Antwort siehst du, was KERN getan hat (gesucht, gelesen, geändert, ausgeführt). Ein Klick auf einen Schritt zeigt Details.
- **Änderungen:** Am Ende erscheint eine Karte mit allen geänderten Dateien. Dort kannst du sie **ansehen** oder **rückgängig machen**.
- **Rückfragen:** Oben rechts stellst du ein, was KERN ohne Nachfrage darf:
  - *Vor jeder Änderung fragen*
  - *Dateien ändern, Befehle erst fragen* (Standard)
  - *Alles ohne Rückfrage*
- **Selbstprüfung:** Hat KERN etwas geändert und gibt es Tests, führt KERN sie **selbst** aus, bevor er „fertig“ meldet. Schlagen sie fehl, bekommt das Modell das echte Ergebnis und bessert nach.
- **📊 Messwerte:** zeigen, wofür die Zeit gebraucht wurde (Lesen, Schreiben, Werkzeuge) und wie oft unveränderter Code erneut gelesen wurde. Das ist die Messgrundlage für die nächsten Ausbaustufen.
- **Geschwindigkeitstest** (in den Messwerten): misst in ca. 30 Sekunden, wie schnell das Modell liest und schreibt – erst mit einer ganz einfachen Anfrage, dann Schritt für Schritt so, wie KERN fragt. Zeigt, ob ein Engpass an der Grafikkarte, an Ollama oder an KERN liegt.

## Was KERN schon schneller macht als ein „nacktes“ lokales Modell

| Technik | Wirkung |
|---|---|
| **Projektübersicht statt ganzer Dateien** | Das Modell sieht von jeder Datei nur Klassen und Funktionen mit Zeilennummern, typischerweise 5–15 % der Token. Ganze Dateien liest es nur gezielt nach. |
| **Einmal einlesen, dann nur Änderungen** | Übersichten werden pro Dateiinhalt gespeichert (auch über Neustarts). Nach dem Speichern einer Datei wird nur diese neu berechnet. |
| **Stabiler Prompt-Anfang** | Die Projektübersicht ändert sich während einer Sitzung nicht. So kann Ollama bereits verarbeiteten Text aus dem Zwischenspeicher nutzen, statt ihn neu zu lesen. Änderungen werden als kurze Notiz nachgereicht. |
| **Verdichtete Werkzeug-Ausgaben** | Aus 2000 Zeilen Testlog werden die Fehlerzeilen mit Kontext. |
| **Kleine, gezielte Änderungen** | KERN ändert per Suchen/Ersetzen und schreibt keine ganzen Dateien neu. |
| **Modell bleibt geladen** | Das Modell wird beim Start mit der richtigen Kontextgröße geladen und bleibt 30 Minuten im Grafikspeicher. Die festen Anweisungen liest es dabei schon einmal, damit die erste Aufgabe sie nicht mehr lesen muss. |
| **Kleine Projekte und genannte Dateien gehen direkt mit** | Ist das Projekt klein oder nennst du eine Datei, schickt KERN ihren Inhalt gleich mit. Das spart einen Modellaufruf zum Lesen. |
| **Code aus dem Chat wird gespeichert** | Soll etwas Neues erstellt werden und zeigt das Modell den Code nur im Chat, legt KERN die Datei selbst an (rückgängig machbar), ohne weiteren Modellaufruf. |

## Updates

KERN sucht beim Start auf GitHub nach einer neuen Version und installiert sie selbst. Danach erscheint oben
„KERN wurde auf Version … aktualisiert – **Jetzt neu starten**“. Ohne Klick wird die neue Version beim nächsten
Start aktiv. Ersetzt werden nur die Programmdateien. Einstellungen, Messwerte und die Python-Umgebung bleiben.

**Solange das Repository privat ist**, braucht KERN dafür einmalig einen GitHub-Zugangsschlüssel:

1. GitHub → Profilbild → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Name z. B. „KERN Updates“, Ablaufdatum nach Wunsch. Bei **Repository access** „Only select repositories“ → `kern`.
3. Bei **Permissions** → **Repository permissions** → **Contents**: *Read-only*. Sonst nichts.
4. Token erzeugen, kopieren, in KERN unter ⚙ → **Updates** einfügen und „Jetzt nach Updates suchen“ klicken.

Der Schlüssel liegt nur in `settings.json` im KERN-Datenordner und wird nur an GitHub geschickt.
Automatische Updates lassen sich in ⚙ abschalten. Ist der Programmordner ein Git-Klon, aktualisiert KERN per `git pull`.

## Einstellungen (⚙)

- **Modell-Server:** Ollama (empfohlen) oder ein beliebiger OpenAI-kompatibler lokaler Server (z. B. `llama-server` aus llama.cpp).
- **Modell:** jedes installierte Modell. Über „anderes Modell laden …“ kann jedes Ollama-Modell nachgeladen werden.
- **Kontextgröße:** wie viel KERN gleichzeitig „im Kopf“ hat. Für 7B-Modelle auf 8 GB sind 24 576 Token ein guter Wert.
- **Werkzeug-Aufrufe:** *automatisch* nutzt die eingebaute Werkzeug-Unterstützung des Modells. Fehlt sie, schaltet KERN selbst auf ein Textprotokoll um (Suchen/Ersetzen-Blöcke, funktioniert mit jedem Modell).

Tipp für mehr Kontext bei gleichem Grafikspeicher: In den Windows-Umgebungsvariablen `OLLAMA_FLASH_ATTENTION=1` und `OLLAMA_KV_CACHE_TYPE=q8_0` setzen und Ollama neu starten. Das halbiert den Speicherbedarf des Kontexts ungefähr.

## Datenschutz und Sicherheit

- Alles bleibt lokal. KERN baut keine Verbindung ins Internet auf (außer zu Ollama auf deinem Rechner, und Ollama nur beim Modell-Download).
- Der KERN-Server ist nur von deinem eigenen Rechner erreichbar und mit einem pro Start neu erzeugten Schlüssel geschützt. Webseiten im Browser können ihn nicht fernsteuern.
- Befehle laufen im Projektordner. Ohne deine Erlaubnis (Standard) wird kein Befehl ausgeführt.
- Daten liegen unter `%LOCALAPPDATA%\KERN` (Windows) bzw. `~/.kern`:
  - `settings.json`: Einstellungen
  - `cache/`: gespeicherte Projektübersichten
  - `messungen.jsonl`: Messwerte jeder Aufgabe, auch einzeln pro Modellaufruf
  - `geschwindigkeit.jsonl`: Ergebnisse des Geschwindigkeitstests
  - `letzter_verlauf.json`: der letzte Gesprächsverlauf mit dem Modell (zur Fehlersuche)

## Grenzen (ehrlich)

- **Die Qualität hängt stark vom Modell ab.** Getestet wurde in der Entwicklung nur ohne Grafikkarte, mit kleinen Modellen (1,5 und 3 Mrd. Parameter). Für selbstständige Agentenarbeit waren beide **zu schwach**: Sie haben sich im Kreis gedreht, falsche Änderungen gemacht und „Tests bestanden“ behauptet. KERN fängt das ab: Wiederholungsschutz, Begrenzung der Antwortlänge, Änderungen nur an real existierendem Text, und KERN prüft selbst mit den Tests und meldet ehrlich „Tests schlagen fehl“. Intelligenz kann KERN aber nicht ersetzen. Für echte Arbeit mindestens das Profil **„Qualität“ (7B) auf der Grafikkarte** nutzen. Mit diesem Modell ist KERN noch nicht getestet: Das ist der nächste Schritt auf deinem Laptop.
- **Testdateien:** Ändert KERN eine Testdatei, wird sie in der Änderungsübersicht markiert. Bitte prüfen, ob der Test noch das Richtige prüft.
- Neue, schwierige Probleme löst ein großes Cloud-Modell besser.

## Für Entwickler

```
kern/
  __main__.py   Start, Fenster (pywebview → Edge/Chrome-App-Modus → Browser)
  server.py     lokaler HTTP-Server, Token-Schutz, Live-Ereignisse (SSE)
  agent.py      Agenten-Schleife, Textprotokoll, Schutzmechanismen, Messung
  tools.py      Werkzeuge: Übersicht, Symbolsuche, Suche, Lesen, Ändern, Befehle; Rückgängig
  project.py    Dateiindex, Inhalts-Hashes, Übersichten-Cache, Projektkarte
  outline.py    Übersichten (Deklarationen) für Python, JS/TS, Java/C#/Kotlin, Go, Rust, C/C++ u. a.
  compact.py    Verdichtung von Werkzeug-Ausgaben
  backends.py   Ollama (nativ) und OpenAI-kompatible Server
  ui/           Oberfläche (HTML/CSS/JS ohne Abhängigkeiten)
tests/          automatische Tests:  python -m pytest -q
```

KERN selbst braucht nur die Python-Standardbibliothek. `pywebview` ist optional (natives Fenster mit Ordner-Dialog).
