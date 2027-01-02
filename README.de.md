<div align="center">

<img src="kern/ui/logo.svg" width="88" alt="Logo von AI Code Assistant">

# AI Code Assistant

**Der Programmier-Assistent, der auf deinem eigenen PC läuft.**<br>
Du beschreibst die Aufgabe. Die App liest den Code, ändert Dateien, führt die Tests aus und zeigt dir jede Änderung.

[![Version](https://img.shields.io/github/v/release/Exc3pt10n/ai-code-assistant?label=Version&color=4f46e5)](https://github.com/Exc3pt10n/ai-code-assistant/releases/latest)
[![Tests unter Linux](https://github.com/Exc3pt10n/ai-code-assistant/actions/workflows/linux-tests.yml/badge.svg?branch=main)](https://github.com/Exc3pt10n/ai-code-assistant/actions/workflows/linux-tests.yml)
![Windows 10/11, Linux Beta](https://img.shields.io/badge/Windows%2010%2F11-Linux%20(Beta)-4f46e5)
[![Lizenz: AGPL-3.0](https://img.shields.io/badge/Lizenz-AGPL--3.0-4f46e5)](LICENSE)

[English](README.md) · **Deutsch**

### [⬇ Für Windows herunterladen](https://github.com/Exc3pt10n/ai-code-assistant/releases/latest)

[Installation](#installation) · [Welches Modell?](#welches-modell) · [Grenzen](#grenzen) · [Anleitung](docs/ANLEITUNG.md) · [Was ist neu](CHANGELOG.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/hero-de-dark.webp">
  <img src="docs/bilder/hero-de-light.webp" width="880" alt="Ein Auftrag im Chat: Die App hat einen Fehler behoben, zeigt die geänderten Zeilen und meldet bestandene Tests.">
</picture>

*Aufgenommen in der App mit einem Beispielprojekt. Die Antworten des Modells sind für die Bilder nachgestellt.*

</div>

## Warum AI Code Assistant?

- 🔒 **Dein Code bleibt bei dir.** Mit einem lokalen Modell verlassen Code und Chat den PC nicht. Es gibt keine Telemetrie.
- ✅ **Prüft selbst nach.** Nach einer Änderung laufen Tests oder Übersetzer. Schlagen sie fehl, bessert das Modell nach.
- ↩️ **Alles umkehrbar.** Vor jeder Aufgabe wird der Stand gesichert. Ein Klick macht die Änderungen rückgängig.
- 🎮 **Passt zu deiner Grafikkarte.** Du durchsuchst die Modelle von Ollama in der App, siehst, was in deine Karte passt, und lädst es herunter. Die Kontextgröße stellt die App passend ein.

## Du entscheidest, was passiert

Vier Stufen, umschaltbar direkt am Eingabefeld: nur lesen, vor Änderungen fragen, Dateien ändern oder alles ohne Nachfrage.
Besonders gefährliche Befehle, die die App erkennt, führt sie nie aus. Vor riskanten fragt sie nach.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/ask-de-dark.webp">
  <img src="docs/bilder/ask-de-light.webp" width="680" alt="Die App zeigt eine geplante Änderung und wartet auf die Knöpfe Ändern oder Ablehnen.">
</picture>
</div>

## Umbenennen ohne Modell

Für Umbenennen und Verschieben braucht es kein Sprachmodell. Das erledigen feste Werkzeuge im ganzen Projekt, danach laufen die Tests.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/rename-de-dark.webp">
  <img src="docs/bilder/rename-de-light.webp" width="680" alt="Eine Funktion wurde an acht Stellen in drei Dateien umbenannt, ohne Modell.">
</picture>
</div>

## Miss selbst, welches Modell taugt

Lass deine Modelle auf deinem PC dieselben Aufgaben lösen, auf Wunsch auch Aufgaben aus der Git-Historie deines eigenen Projekts.
Automatische Prüfungen, die das Modell nicht sieht, bewerten das Ergebnis.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/compare-de-dark.webp">
  <img src="docs/bilder/compare-de-light.webp" width="480" alt="Fenster Messwerte und Vergleich mit Auswahl von Aufgaben und Modellen.">
</picture>
</div>

## Was noch drin ist

| Bereich | Was es kann |
|---|---|
| 🐙 **Git und GitHub** | Eigener Zweig je Aufgabe, Pull-Requests anlegen, beobachten und nach deinem Ja mergen, Issues lösen mit `/issue`, Updates von Bots mit `/updates` |
| 🔍 **Prüfen** | `/review` für Änderungen und Pull-Requests, `/security` für Sicherheitslücken, `/audit` für das ganze Projekt vor einem Release |
| 🔗 **Auswirkungen** | `/impact getUser` zeigt ohne Modell, was an einer Funktion hängt |
| 🌙 **Geplante Aufträge** | Regelmäßig oder nachts, auf einem eigenen Zweig. `/rollout` bringt eine Änderung in mehrere Projekte |
| 🖼️ **Bilder und Dateien** | Screenshots, Logs und Code in den Chat ziehen |
| 📊 **Excel** | `/excel` erklärt Formeln und Makros als Regeln oder schreibt sie als Python. Makros testet die App unter Windows in deinem Excel |
| 🏢 **SAP** | ABAP-Unit ohne SAP-System, SQLScript angenähert, Nachschlagen von SAP-Namen |
| 🧰 **Weitere Fachgebiete** | Mitgelieferte Plugins für ioBroker-Adapter, WordPress, HTML/CSS, Office-Add-ins (VSTO) und JSSDB |
| 🌐 **Server, Datenbank, Website** | Server über SSH ansehen und nach Rückfrage ändern, eigene Datenbank nur lesend abfragen, WordPress-Seiten pflegen mit `/website` |
| 🐧 **Linux zum Testen** | Probiert Programme in einem abgeschotteten Container aus statt auf deinem PC, auf Wunsch mit Test-Datenbanken (freiwillig) |
| 🧩 **Erweiterbar** | Skills, MCP-Server, eigene Helfer-Rollen, `AGENTS.md` und `CLAUDE.md` |
| ⌨️ **Ohne Oberfläche** | `aica.cmd -p "Auftrag"` für Skripte |

Automatische Tests laufen für Python, JavaScript/TypeScript, Go, Rust, Java, C#, PHP und C/C++ mit CMake. Alle Funktionen stehen in der **[Anleitung](docs/ANLEITUNG.md)**.

## Installation

### Windows 10/11

1. [Neueste Version öffnen](https://github.com/Exc3pt10n/ai-code-assistant/releases/latest) und `AI-Code-Assistant-Setup-….exe` herunterladen.
2. Doppelklicken und installieren. Administratorrechte und Python sind nicht nötig.
3. Starten. Der Assistent hilft bei [Ollama](https://ollama.com/download), Modell und Projektordner.

> [!NOTE]
> Das Programm ist nicht digital signiert. Meldet Windows „Der Computer wurde durch Windows geschützt“,
> geht es mit **Weitere Informationen → Trotzdem ausführen** weiter.

### Linux (Beta)

Du brauchst Python 3.10 oder neuer und [Ollama](https://ollama.com/download).

```bash
sudo apt install git python3-venv unixodbc    # Debian/Ubuntu
git clone https://github.com/Exc3pt10n/ai-code-assistant.git
cd ai-code-assistant
./start.sh
```

Einige Funktionen gibt es [nur unter Windows](docs/ANLEITUNG.md#installation-unter-linux-beta). macOS ist noch nicht getestet.

## Welches Modell?

Das entscheidest du. Die App zeigt die Liste von Ollama, die beliebtesten zuerst, und empfiehlt selbst kein Modell. Gemessen haben wir diese:

| Grafikspeicher | Gemessenes Modell | Größe | Ergebnis |
|---|---|---|---|
| 24 GB | `muse-glimmer-1.5` | 19 GB | 5 von 5 schweren Aufgaben, 10 von 20 Versuchen an einem echten Projekt |
| 8 GB | `qwen3.5:9b` | 6,6 GB | 33 von 39 kleinen Aufgaben, 3 von 15 schweren |
| keine Grafikkarte | `qwen3.5:4b` | 3,3 GB | 2 von 3 einfachen Aufgaben, 0 von 5 schweren, viele Minuten je Aufgabe |

*Eigene Messungen des Entwicklers mit wenigen Aufgaben, nicht mit öffentlichen Ranglisten vergleichbar. 24 GB: RX 7900 XTX, schwere Aufgaben in einem Durchlauf. 8 GB: Laptop mit RTX 5050.*

Empfohlen sind 32 GB Arbeitsspeicher, mindestens 16 GB. Du kannst auch Cloud-Modelle von Ollama nutzen, dann verlässt dein Code aber den PC.

## Grenzen

- **Die Qualität hängt stark vom Modell ab.** Kleine Modelle übersehen vor allem Randfälle. Bei neuen, schwierigen Problemen ist ein großes Cloud-Modell besser.
- **Bestandene Tests sind kein Beweis.** Meist hat das Modell sie selbst geschrieben. Sieh dir Änderungen an, bevor du sie übernimmst.
- **Die Schutzregeln sind keine Abschottung.** Sie fangen typische Fehlgriffe ab. Bei fremden Projekten bleib bei „Vor Änderungen fragen“.

## Mehr lesen

[Anleitung](docs/ANLEITUNG.md) · [Plugin schreiben](docs/PLUGINS.md) · [Was sich geändert hat](CHANGELOG.md) · [Was geplant ist](ROADMAP.md) · [Datenschutz](docs/ANLEITUNG.md#datenschutz-und-sicherheit) · [Sicherheitslücke melden](SECURITY.md) · [Für Entwickler](docs/ANLEITUNG.md#für-entwickler)

Fehler gefunden oder eine Idee? Öffne ein [Issue](https://github.com/Exc3pt10n/ai-code-assistant/issues).

## Lizenz

[AGPL-3.0](LICENSE), Copyright (C) 2026 Sebastian Jansen. Die Nutzung ist kostenlos, privat und in der Firma. Code, den die App in deinen
Projekten schreibt, fällt nicht unter diese Lizenz.
[Einzelheiten](docs/ANLEITUNG.md#lizenz) · [Fremdkomponenten](THIRD-PARTY-NOTICES.md)
