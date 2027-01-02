# Roadmap AI Code Assistant

Stand: Version 0.60.10 (02.01.2027). Umgesetzte Änderungen stehen in [CHANGELOG.md](CHANGELOG.md), die Arbeit bis 0.30.0 im
[Arbeitsprotokoll](SPRINT.md). Termine gibt es nicht.

## Leitlinien

1. **Für alle, nicht für einen Rechner.** Nichts im Code setzt eine bestimmte Grafikkarte, Speichergröße oder ein bestimmtes
   Modell voraus. Unterstützt werden Windows und als Beta Linux, mit Ollama oder einem OpenAI-kompatiblen Server.
2. **Die App passt sich an, nicht der Nutzer.** Aus Hardware und Modell folgen Empfehlung, Kontextgröße und Grenzen.
3. **Lokal zuerst, Cloud nur auf Wunsch.** Nach dem Herunterladen des Modells geht das Arbeiten ohne Internet und ohne Konto.
4. **Feste Werkzeuge vor Modell.** Was sich eindeutig lösen lässt, löst ein Werkzeug. Das macht kleine Modelle stärker und große schneller.
5. **Messen statt glauben.** Behauptungen über Qualität brauchen Zahlen, und die Grenzen der Messung stehen dabei.

## Erreicht

| Stufe | Was davon da ist |
|---|---|
| Fundament | Modell-Empfehlung nach Grafik- und Arbeitsspeicher, Kontextgröße nach freiem Grafikspeicher (Ollama), Cloud-Modelle mit voller Länge, Oberfläche auf Deutsch und Englisch, Linux als Beta |
| Präzision | Linter und Typprüfer nach jeder Änderung, Projektregeln, Plan zuerst, Selbsttest, Nachschlagen von Namen, kleine Fehler ohne Modell |
| Verstehen | Sprachserver, Index der Abhängigkeiten, `/impact`, eigene Aufträge als Prüfaufgabe, Aufgaben aus der Git-Historie |
| Arbeitsablauf | Änderungen je Abschnitt ablehnen, Warteschlange, geplante Aufträge und Nachtschicht, Issues und Pull-Requests, `/watch`, `/updates`, `/rollout`, Linux zum Testen mit Datenbanken, eigene Server über SSH, Website-Pflege |
| Fachgebiete | Plugins für ioBroker, SAP, VSTO, WordPress, Web und JSSDB, mit [Anleitung](docs/PLUGINS.md) für weitere |
| Sicherheit | mehrere Prüfungen, unterschriebene Updates, wöchentliche Suche nach neuen Fassungen der Bausteine, `/audit` für eigene Projekte, keine Telemetrie |

## Offen

Die Reihenfolge ist keine Zusage.

**Messen auf mehr Hardware**

| Klasse | Stand |
|---|---|
| nur Prozessor | gemessen mit `qwen3.5:4b`: 2 von 3 einfachen Aufgaben, 0 von 5 schweren |
| 4 bis 6 GB | Empfehlung noch nicht gemessen |
| 8 GB | gemessen auf einer RTX 5050 (Laptop) |
| 12 bis 16 GB | Empfehlung noch nicht gemessen |
| 24 GB | gemessen auf einer RX 7900 XTX |
| Apple | nicht getestet |

- Öffentliche Messtabelle über alle Klassen. Ergebnisse lassen sich in der App schon ohne Code und Pfade teilen.

**Qualität**
- Eingebaute Fehler bei „Aussagekraft der Tests“ auch für andere Sprachen als Python und ohne Windows. Pausiert.
- Neue Fachgebiete mit echten Modellen erproben, vor allem VSTO, WordPress und Web.

**Verbreitung**
- Signiertes Installationsprogramm, damit Windows nicht mehr warnt. Zurückgestellt.
- Fertiges Paket für Linux statt Start aus dem Quellcode.
- macOS. Vorerst nicht geplant.
- Update-Kanäle „stabil“ und „Vorschau“.

**Ideen ohne Termin**
- Erweiterung für VS Code.
- Kontextgröße auch bei anderen Servern als Ollama automatisch anpassen, API-Schlüssel für Modell-Server im Netz.
- Je nach Aufgabe automatisch ein kleines oder großes Modell wählen.
- Spekulatives Schreiben über llama.cpp.

## Bewusst nicht geplant

- **Cloud-Sitzungen, Handy, Slack:** brauchen einen Server und widersprechen „läuft auf deinem Rechner“.
- **Mehrere große Modelle gleichzeitig:** passen auf übliche Grafikkarten nicht. Aufträge laufen nacheinander.
- **Fremde Plugins laden:** Ein Plugin hat alle Rechte der App. Darum gibt es nur geprüfte, die mit ihr ausgeliefert werden.
  Wer eines beitragen möchte, findet den Weg in [PLUGINS.md](docs/PLUGINS.md). Für eigene Anpassungen gibt es Skills und MCP.

## Risiken

- **Messen auf fremder Hardware:** Ohne Freiwillige gibt es für viele Karten keine echten Zahlen.
- **Kleine Modelle bleiben begrenzt:** Feste Werkzeuge helfen viel, ersetzen aber kein großes Modell bei neuen Problemen.
- **Breite kostet Zeit:** Zwei Betriebssysteme, viele Sprachen und Fachgebiete vervielfachen den Testaufwand.
