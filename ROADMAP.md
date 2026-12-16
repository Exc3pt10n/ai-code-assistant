# Roadmap AI Code Assistant

Stand: Version 0.2.2 (Dezember 2026). Sprint-Details stehen in [SPRINT.md](SPRINT.md), umgesetzte Änderungen in
[CHANGELOG.md](CHANGELOG.md).

## Leitlinien

1. **Universell statt maßgeschneidert.** AI Code Assistant läuft auf jedem üblichen Rechner: Windows, macOS, Linux;
   NVIDIA, AMD, Intel, Apple Silicon oder nur Prozessor; mit Ollama, llama.cpp, LM Studio, vLLM oder jedem
   OpenAI-kompatiblen Server; mit jedem Modell, das Werkzeuge bedienen kann. Nichts im Code setzt eine bestimmte
   Grafikkarte, Speichergröße oder ein bestimmtes Modell voraus.
2. **Die App passt sich an, nicht der Nutzer.** Hardware und Modellfähigkeiten werden erkannt und gemessen;
   daraus folgen Modell-Empfehlung, Kontextgröße und wie viel Prüfaufwand sich lohnt.
3. **Lokal zuerst, Cloud nur auf Wunsch.** Alles funktioniert ohne Internet und ohne Konto. Ein Cloud-Modell ist
   eine ausdrücklich eingeschaltete Option, nie Voraussetzung.
4. **Feste Werkzeuge vor Modell.** Was sich deterministisch lösen lässt (Umbenennen, Prüfen, Regeln zerlegen,
   Linter), löst ein Werkzeug. Das Modell entscheidet, das Werkzeug führt aus. Das macht kleine Modelle stark
   und große Modelle schneller.
5. **Messen statt glauben.** Jede Stufe hat ein messbares Ziel, gemessen auf **mehreren Hardware-Klassen**,
   nicht nur auf einem Rechner.

## Hardware-Klassen (Messgrundlage)

| Klasse | Beispiel | Typisches Modell | Gemessen von |
|---|---|---|---|
| K1 – nur Prozessor | Laptop ohne Grafikkarte, 16 GB RAM | 1,5–4 Mrd. Parameter | automatisch in der Cloud-CI (klein) |
| K2 – Grafikkarte 8 GB | RTX 4060/5050, RX 7600 | 7–9 Mrd. | Entwickler-Laptop (RTX 5050) |
| K3 – Grafikkarte 12–16 GB | RTX 4070/5070 Ti, RX 9070 XT, Arc B580 | 14 Mrd. | Freiwillige / später |
| K4 – 24 GB+ oder Apple mit 32 GB+ | RTX 4090, RX 7900 XTX, M-Pro/Max | 30–35 Mrd. | Freiwillige / später |
| K5 – Server oder Cloud | vLLM, OpenAI-kompatibel | beliebig | auf Wunsch |

Ein Ergebnis gilt erst als Fortschritt, wenn es auf mindestens zwei Klassen nicht schlechter wird.

## Gefundene Stellen, die auf einen Rechner zugeschnitten sind

- Modellkatalog und Texte nennen „RTX 5050 (8 GB)“ und „8 GB Grafikspeicher“ als Maßstab.
- Fest eingestellte Empfehlung `qwen3.5:9b`, unabhängig von der erkannten Hardware.
- Kontext-Anpassung an den Grafikspeicher funktioniert nur mit Ollama.
- Installationsprogramm und Auto-Update nur für Windows; macOS/Linux nur per Startskript.
- Modellfähigkeiten (Werkzeuge, Nachdenken, Bilder) teils über Modellnamen statt gemessen.
- Oberfläche nur auf Deutsch.

## Stufen

### 0.3 – Universell (Fundament)
**Ziel:** Jeder Rechner bekommt automatisch eine passende Einrichtung; keine Annahme über eine bestimmte Hardware.
- Hardware-Profil beim Start (Klasse K1–K5) → Modell-Empfehlung, Kontextgröße, Prüf-Budget daraus abgeleitet.
- Modellfähigkeiten beim ersten Laden kurz **messen** (Werkzeugaufrufe, Nachdenken, Bilder, Tempo) statt Namenslisten.
- Kontext-Anpassung für alle Server (llama.cpp, LM Studio, vLLM) über gemessene Geschwindigkeit, nicht nur Ollama.
- Modell-Server im Netzwerk sauber unterstützen: API-Schlüssel mitschicken (für Ollama hinter einem Proxy mit
  Anmeldung), Hardware-Anzeige und Empfehlungen für den Server statt für den eigenen Rechner.
- Auswahlhilfe im Modellkatalog nach Klasse („passt zu deinem Rechner“), Texte ohne feste GB-Angaben.
- Pakete für macOS und Linux, Auto-Update dort; CI baut und testet auf allen drei Systemen.
- Mini-Vergleich in der CI mit einem kleinen Modell auf Prozessor (Klasse K1) bei jeder Änderung.
- **Abnahme:** Neue Installation auf K1 und K2 findet ohne Handarbeit ein funktionierendes Modell; Aufgabensammlung
  auf K2 ohne Rückschritt; Test-Matrix Windows/macOS/Linux grün.

### 0.4 – Präzision (Qualität mit festen Werkzeugen)
**Ziel:** Weniger Fehler unabhängig von der Modellgröße.
- **Linter und Typprüfer automatisch** nach jeder Änderung (ruff/pyright, eslint/tsc, go vet, cargo check …, nur was
  installiert ist); Fehlerliste geht exakt ans Modell.
- **Projektwissen:** Datei `.aica/regeln.md` im Projekt (Konventionen, Befehle, Verbote); Vorschläge daraus lernt die App
  aus wiederholten Korrekturen, du bestätigst.
- **Plan zuerst** bei größeren Aufträgen: nummerierter Plan, bestätigen oder ändern, dann Schritt für Schritt mit Prüfung.
- **Fehlermeldung → Stelle:** Stacktrace oder Screenshot einfügen, App springt zu Datei und Zeile.
- **Abnahme:** schwere Aufgaben auf K2 mindestens +3 gelöst gegenüber 0.2; auf K1 ohne Rückschritt.

### 0.5 – Verstehen (große Projekte)
**Ziel:** Projekte mit hunderten bis tausenden Dateien so gut wie kleine.
- **Sprachserver (LSP)**: Definition, Verwendungen, Fehleranzeige, sicheres Umbenennen in allen Sprachen mit Sprachserver.
- Projektindex mit Abhängigkeiten; das Modell bekommt gezielt die zusammengehörigen Stellen statt Textsuche.
- **Eigene Aufgaben als Prüfaufgabe aufnehmen** (ein Klick nach einem gelösten Auftrag) – Messung am echten Alltag.
- **Abnahme:** Aufgaben an einem großen Open-Source-Projekt (≥ 500 Dateien) mit gleicher Erfolgsquote wie an kleinen.

### 0.6 – Arbeitsablauf
**Ziel:** Dort arbeiten, wo man ohnehin arbeitet, und Wartezeit nutzen.
- Änderungen **pro Abschnitt annehmen/ablehnen**.
- **VS-Code-Erweiterung** (Auswahl schicken, Änderungen im Editor, gleicher lokaler Dienst wie die App).
- **Aufträge über Nacht:** Warteschlange, je Auftrag ein Zweig mit Pull-Request und Prüfbericht.
- **Programm starten und beobachten:** Ausgabe und Fehler laufender Programme gehen live ans Modell.

### 0.7 – Tempo und Skalierung
**Ziel:** Schneller auf schwacher Hardware, besser auf starker.
- **Modell nach Aufgabe:** kleines Modell für einfache Schritte, großes für schwere – automatisch je nach vorhandenen Modellen.
- **Mehrere Lösungsversuche** (Selbsttest entscheidet) – automatisch nur, wenn die Hardware schnell genug ist (K3+).
- **Spekulatives Schreiben** über llama.cpp, wo verfügbar.
- **Optionaler Cloud-Helfer:** auf Wunsch, mit eigenem Schlüssel, nur nach gescheitertem lokalen Versuch; zeigt vorher,
  was hochgeladen würde.

### 1.0 – Produktreif
- Signierte Installationsprogramme (kein „Windows hat den PC geschützt“), stabile Update-Kanäle (stabil/Vorschau).
- Oberfläche auf **Deutsch und Englisch**; Bedienung mit Tastatur und Bildschirmleser.
- Sicherheitsprüfung (Befehle, Netz, Zugangsdaten), Fehlerberichte bleiben freiwillig und ohne Telemetrie.
- Vollständige Dokumentation, öffentliche Messtabelle über alle Hardware-Klassen.

## Risiken

- **Messen auf fremder Hardware:** Ohne Freiwillige gibt es für K3/K4 keine echten Zahlen. Gegenmittel: Vergleichsergebnis
  als anonymisierte Datei teilbar machen (ohne Code und Pfade).
- **Kleine Modelle bleiben begrenzt:** Feste Werkzeuge helfen viel, ersetzen aber kein großes Modell bei neuen Problemen.
- **Breite kostet Zeit:** Drei Betriebssysteme und mehrere Server vervielfachen den Testaufwand – daher CI-Matrix ab 0.3.
