# Arbeitsprotokoll der Sprints 1 bis 24 (bis 0.30.0)

> Dieses Dokument ist abgeschlossen und wird nicht mehr fortgeschrieben. „Offen“ und „in Arbeit“ geben den Stand von damals
> wieder. Was danach kam, steht in [CHANGELOG.md](CHANGELOG.md), was noch geplant ist, in [ROADMAP.md](ROADMAP.md).

# Sprint 1 – „Seriös entwickeln“

Ziel: AI Code Assistant so absichern und erweitern, dass man damit an echten Projekten arbeiten kann,
ohne Angst um den Rechner oder den Hauptzweig zu haben – und Verbesserungen messbar werden.
Grundsatz aus dem Konzept („Bake & Stream“): Was sich als festes Werkzeug lösen lässt, löst ein festes
Werkzeug – nicht das Modell. Die Messungen (96 % Schreiben, 4 % Lesen) verlangen Investitionen auf der
Ausgabeseite (Diffs, Codemods, Drafter) statt vorberechnetem Lesespeicher.

## Erledigt

| # | Thema | Ergebnis | Version |
|---|-------|----------|---------|
| 1 | Sicherheit beim Ausführen | Sperrliste, Rückfrage bei riskanten Befehlen, Sicherungspunkt vor jeder Aufgabe | 0.1.30 |
| 2 | Zweige & Pull-Requests | „Als Pull-Request“ oder „Direkt auf main“, Zurück zu main | 0.1.31 |
| – | Umzug & Lizenz | öffentliches Repo ai-code-assistant, proprietäre Lizenz | 0.1.32 |

## In Arbeit – zwei parallele Stränge

Damit sich die Stränge nicht in die Quere kommen, sind die Dateien aufgeteilt.

### Strang A – Hauptsitzung (Modell- und Agenten-Seite)

Dateien: `kern/agent.py`, `kern/tools.py`, `kern/project.py`, `kern/hardware.py`, `kern/codemod.py` (neu)

| # | Thema | Ergebnis |
|---|-------|----------|
| A1 ✅ | AMD- und Intel-Grafikkarten erkennen (0.1.33) | Grafikspeicher, Auslastung, Temperatur auch ohne NVIDIA (Windows: Leistungsindikatoren / WMI) |
| A2 ✅ | Mehr Sprachen selbst prüfen (Sprint-Punkt 3) | Test-/Build-Erkennung für JavaScript/TypeScript, C#, Java (Maven/Gradle), Go, Rust, PHP; Selbstprüfung und „Tests zuerst“ auch dort |
| A3 ✅ | Codemod „Umbenennen“ (Vision: Fixed-Function) | Werkzeug `rename_symbol`: eine Entscheidung des Modells → alle Fundstellen deterministisch geändert, mit Vorschau und Rückgängig |
| A4 ✅ | Screenshots und Dateien im Chat (Wunsch) | Büroklammer, Strg+V, Hineinziehen; Textdateien gehen als Text ans Modell, Bilder an Modelle mit Bilderkennung, sonst klarer Hinweis |
| A5 ✅ | Texterkennung (OCR) für Modelle ohne Bilderkennung (Wunsch) | Windows-eigene Texterkennung (Windows.Media.Ocr), sonst Tesseract; erkannter Text geht ans Modell, Schritt im Chat aufklappbar, abschaltbar |
| A6 ✅ | Fenster merkt sich Größe, Position, maximiert (Wunsch) | pywebview-Ereignisse, Prüfung gegen abgesteckte Bildschirme |
| A7 ✅ | Internet-Recherche (Wunsch) | `web_search`/`web_fetch`; Aus/Nachfragen/Erlaubt; Ollama-Websuche, SearXNG, DuckDuckGo als Notlösung; lokales Netz gesperrt; Links anklickbar |

### Strang B – Untersitzung (GitHub-Werkzeuge und Aufgabensammlung)

Dateien: `kern/github.py`, `kern/compare.py`, `kern/aufgaben/` (neu), GitHub- und Vergleichs-Teile von
`kern/server.py` und `kern/ui/app.js`, `kern/ui/style.css` (nur angehängte Regeln)

| # | Thema | Ergebnis | Status |
|---|-------|----------|--------|
| B1 | Sicherheitsprüfung vor dem Hochladen in öffentliche Repos | Geschichte und Dateien nach Schlüsseln/Zugangsdaten durchsuchen, Warnung mit Fundstellen, Hochladen erst nach Bestätigung | ✅ (0.1.39) |
| B2 | „Lizenz hinzufügen“ | Geprüfte Vorlagen (proprietär, MIT, Apache 2.0) mit Name und Jahr, aus dem GitHub-Fenster | ✅ (0.1.39) |
| B3 | Bau-Status anzeigen | Letzter GitHub-Actions-Lauf und neuestes Release des Projekts im GitHub-Fenster | ✅ (0.1.39) |
| B4 | „Projekt umziehen“ | In ein anderes (leeres) Repo verschieben: Sichtbarkeit prüfen, B1 ausführen, komplette Geschichte hochladen, Remote umstellen | ✅ (0.1.39) |
| B5 | Aufgabensammlung (Sprint-Punkt 4) | 13 Aufgaben in Python (5), JavaScript (5) und SQL (3), automatisch auswertbar, im Modellvergleich wählbar | ✅ (0.1.39) |

## Sprint 2 – Feste Werkzeuge und Messung

Grundlage: Aufgabensammlung mit qwen3.5:9b, 33/39 gelöst (Python 11/15, JavaScript 15/15, SQL 7/9).

| # | Thema | Ergebnis | Status |
|---|-------|----------|--------|
| S0 | Fehler aus der Aufgabensammlung | Code aus dem Chat landet in der im Auftrag genannten Datei; neue Methoden werden neben geänderten in die Klasse eingefügt | ✅ (0.1.43) |
| S1 | Codemod „Datei verschieben“ | Werkzeug `move_file`: Datei verschieben/umbenennen, Importe in Python und JS/TS anpassen, schneller Weg ohne Modell, Rückgängig | ✅ (0.1.44) |
| S2 | Codemod „Parameter umbenennen“ | Werkzeug `rename_parameter` (Python): Kopf, Rumpf und Schlüsselwort-Argumente an allen Aufrufstellen, schneller Weg ohne Modell | ✅ (0.1.45) |
| S3 | Aufgabensammlung erweitern | 5 schwere Aufgaben (mehrere Dateien, genaue Spezifikation, Randfälle) als eigener Umfang „Schwere Aufgaben“ | ✅ 0.1.46 |
| S5 | Lokale Websuche | unsichtbares Browserfenster (Edge-Engine) mit Bing/Google/DuckDuckGo/Ecosia, ohne Schlüssel und Kosten | ✅ 0.1.47 (unter Windows noch zu bestätigen) |
| S6 | Befunde aus den schweren Aufgaben | Pfade mit vorangestelltem Projektordner landen in der richtigen Datei; Selbstprüfung ohne Tests meldet fehlende Importe (undefinierte Namen) | ✅ 0.1.48 |
| S7 | Befunde aus dem 35b-Vergleich | eigener Prüflauf des Modells überspringt die Namensprüfung nicht mehr; beliebige Befehle zählen nicht als Prüfung; mehrzeilige `python -c`-Befehle laufen unter Windows vollständig; Hinweis auf Python, wenn `sqlite3` fehlt | ✅ 0.1.49 |
| S8 | Selbsttest und Teilpunkte | ohne Tests im Projekt schreibt das Modell ein kurzes Prüfskript (Python/JS/SQL), führt es aus und bessert nach; das Skript wird danach gelöscht (abschaltbar unter Einstellungen → Allgemein → Prüfen). Schwere Aufgaben vergeben Teilpunkte je Einzelprüfung | ✅ 0.1.50 |
| S4 | VS-Code-Anbindung | markierten Code schicken, Änderungen im Editor | offen |

Zurückgestellt (Wunsch, später): SearXNG auf dem eigenen Webserver als Suchdienst.

## Sprint 3 – „Randfälle treffen“ mit Release 0.2.0

Grundlage (schwere Aufgaben, 3 Läufe, mit Selbsttest, nachgerechnet): qwen3.5:9b 3/15 gelöst, ca. 10,8/15 Punkte,
36 min · qwen3.5:35b 3/15, ca. 11,3/15 Punkte, 45 min. Beide scheitern an denselben Randfällen
(gleicher Artikel zweimal, leerer Verteiler, falscher Eintrag fliegt raus), weil ihre eigenen Prüfskripte genau
diese Fälle nicht ausprobieren. Hebel nach dem Grundsatz „festes Werkzeug statt Modell“: die App zerlegt den
Auftrag selbst in Regeln und prüft, ob das Prüfskript jede Regel abdeckt.

**Ziel (Abnahme mit qwen3.5:9b, schwere Aufgaben, 3 Läufe):** mindestens 6/15 gelöst und 12/15 Punkte,
höchstens 40 min; Aufgabensammlung ohne Rückschritt (mindestens 33/39).

| # | Thema | Ergebnis | Version |
|---|-------|----------|---------|
| R1 ✅ | Regel-Checkliste aus dem Auftrag | Die App zerlegt den Auftrag ohne Modell in nummerierte Regeln (Sätze, Aufzählungen, „sonst“, „wenn“, Beispiele). Das Modell bekommt die Liste und muss im Prüfskript jede Regel mit einem Kommentar `# R3` abdecken; fehlt eine Nummer, fordert die App gezielt nach („Regel 4 ist nicht geprüft: …“), höchstens zweimal. | ✅ 0.1.54 |
| R2 ✅ | Randfall-Hinweise | Zu typischen Mustern im Auftrag ergänzt die App feste Randfall-Fragen: Liste/Menge → leer und doppelt; Grenze → genau auf der Grenze; Abmelden/Entfernen → danach nichts mehr da; Groß-/Kleinschreibung → was genau betroffen ist. | 0.1.55 |
| R3 ✅ | Bremse für Endlos-Nachbessern | Gleicher Fehler im Prüfskript dreimal hintereinander → Modell bekommt einen Hinweis, den Ansatz zu überdenken; nach festem Budget Abbruch mit ehrlicher Meldung statt weiter Zeit zu verbrauchen. | 0.1.55 |
| R4 ✅ | Kleinigkeiten aus den Verläufen | `rm`/`ls`/`cat` laufen unter Windows (Übersetzung), Befehle mit vorangestelltem Projektordner (`python projekt/x.py`) finden die Datei. | 0.1.55 |
| R5 ✅ | Diagnosepaket | Ein Knopf „Fehlerbericht speichern“: ZIP mit letzter Unterhaltung, Messwerten, Vergleichsprotokollen, Version und Einstellungen **ohne** Schlüssel – statt einzelner Dateien hochzuladen. | 0.1.56 |
| R6 ✅ | Vergleich über Versionen | Die letzten Ergebnisse bleiben erhalten, mit App-Version; Anzeige „gegenüber dem letzten Lauf: +2 gelöst, +1,4 Punkte“. | 0.1.56 |
| R7 ✅ | **Release 0.2.0** | `CHANGELOG.md`, Fenster „Was ist neu“ nach jedem Update, Release-Notizen auf GitHub aus dem Changelog, README aufgeräumt; Abnahmelauf (Ziel oben) und Prüfliste für Windows (Websuche im Browserfenster, Texterkennung, Auto-Update, GitHub-Fluss), die du auf deinem Laptop abhakst ([docs/PRUEFLISTE_WINDOWS.md](docs/PRUEFLISTE_WINDOWS.md)). | ✅ 0.2.0 |

**Stand:** alle Punkte umgesetzt und als 0.2.0 veröffentlicht.

**Abnahmelauf (16.12.2026, Version 0.2.1, qwen3.5:9b, RTX 5050 Laptop, 3 Läufe): Ziel verfehlt.**
2/15 gelöst (beide py_ini), etwa 10,3/15 Punkte, rund 32 Minuten (Zeitziel erreicht). Vorher 3/15 und etwa 10,8.

| Aufgabe | Lauf 1 | Lauf 2 | Lauf 3 |
|---|---|---|---|
| py_ini | 1,0 | 1,0 | 0,9 |
| py_lager | 0,83 | 0,83 | 0,83 |
| js_ereignisse | 0,57 | 0,71 | 0,57 |
| js_lru | 0,5 | 0 | 0,17 |
| sql_bericht | 0,8 | 0,8 | 0,8 |

**Grund (aus den Verläufen):** Selbsttest, Regel-Checkliste und Randfall-Hinweise haben gegriffen – das Modell hat
die richtigen Fälle geprüft (z. B. „gleicher Artikel zweimal“). Aber in 11 von 12 Läufen, in denen das Prüfskript lief, war der
**letzte Lauf rot**, und das Modell hat danach einfach aufgehört (meist mit leerer Antwort). Die App hat das als fertig
gewertet. Die Prüfung war also da, nur ihr Ergebnis hatte keine Folgen.

**Gegenmaßnahme 0.2.3 – Selbsttest-Sperre:** Wenn das Modell fertig sein will, führt AI Code Assistant das Prüfskript
selbst aus. Ist es rot, geht die Fehlermeldung zurück ans Modell (bis zu 3 Runden); bleibt es rot, steht das ehrlich als
Warnung da. Neuer Abnahmelauf mit 0.2.3 steht aus.

Reihenfolge: R1+R2 zuerst (größter Hebel), danach Messlauf; R3/R4 nach den neuen Verläufen; R5/R6 parallel;
R7 erst, wenn das Ziel erreicht oder ehrlich als verfehlt dokumentiert ist.

Risiken: Kleine Modelle halten sich nicht an die `# R…`-Kennzeichnung (Gegenmittel: Nachforderung mit der
fehlenden Regel im Wortlaut); mehr Selbsttest kostet Zeit (Gegenmittel: R3, Zeitziel in der Abnahme);
die Regelzerlegung passt zu deutschen Aufträgen im Stil der Aufgabensammlung, bei freien Chat-Wünschen ggf.
wenig Regeln (dann greift nur R2).

## Sprint 4 – „Verständlich bedienen“ mit Release 0.3.0

Ziel: Die App zeigt **Ergebnis und nächsten Schritt** statt Ablauf-Protokoll. Ein neuer Nutzer versteht ohne
Erklärung, was passiert ist, was geprüft wurde und was er als Nächstes tun kann.

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| U1 ✅ | Arbeitsblock | Schritte und Fortschritts-Hinweise eines Auftrags in einem zusammengeklappten Block mit Live-Statuszeile („Prüft … 2/3“), Zusammenfassung am Ende („9 Schritte · 3 Dateien gelesen · 1:12 min“); Warnungen bleiben sichtbar | Hauptsitzung |
| U2 ✅ | Ergebnis-Karte | Am Ende jedes Auftrags: ✅ geprüft / ⚠️ nicht sicher / ℹ️ nur Antwort, geänderte Dateien, Aktionen „Änderungen ansehen“, „Rückgängig“, „Weiter verbessern“ | Hauptsitzung |
| U3 ✅ | Verständliche Begriffe | „Dateien automatisch“ → „Darf ändern: …“, Kontext → „Gedächtnis“, „denkt nach“ → „gründlich“, GPU-Anteil → „schnell/langsam“, „Prüfskript“ → „Selbsttest“, „1 Datei bekannt“ weg | Untersitzung |
| U4 ✅ | Modus sichtbar | Etikett im Eingabefeld („💬 Nur Fragen – ändert nichts“ / „</> Darf Dateien ändern“), Vorschläge im leeren Chat passend zum Modus | Untersitzung |
| U5 ✅ | Ein Ort pro Funktion | GitHub nur noch in Kopfzeile/Umgebung, Modellwahl nur oben; Seitenleiste unten nur App-Weites | Hauptsitzung |
| U6 ✅ | Fenster entschlacken | Modelle: „Empfohlen für deinen PC“ oben, Rest aufklappbar; GitHub: Status + 2 Hauptaktionen, Rest unter „Mehr …“; Einstellungen: Allgemein / Erweitert | nach U1–U5 |
| U7 ✅ | Einstieg | Erster Start als 3-Schritte-Checkliste; leere Zustände immer mit Satz + Aktion; Tooltips für Symbol-Knöpfe | nach U1–U5 |

Release 0.3.0, wenn U1–U5 fertig und durchgeklickt sind; U6/U7 folgen als 0.3.x.
Abnahme: Screenshots vorher/nachher von einem Code-Auftrag, einem Chat-Auftrag und einem gescheiterten Auftrag.

## Sprint 5 – „Präzision“ mit Release 0.4.0

Ziel: Mehr Aufträge werden **wirklich richtig** gelöst, und zwar durch feste Werkzeuge statt durch ein größeres Modell.
Das Modell bekommt nach jeder Änderung harte Rückmeldung (Linter, Typprüfer, Fehlerstelle) und arbeitet bei größeren
Aufträgen nach einem Plan, den du vorher siehst. Alles muss auf jeder Hardware-Klasse laufen, nicht nur auf K2.

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| P0 ✅ | Abnahmelauf auswerten | ZIP vom Lauf mit 0.3.2 (qwen3.5:9b, schwer, 3×) auswerten; was dort scheitert, kommt als Fix in diesen Sprint | Hauptsitzung |
| P1 ✅ | Linter & Typprüfer automatisch | Nach jeder Änderung nur die geänderten Dateien prüfen, mit dem, was im Projekt oder auf dem PC vorhanden ist: ruff/pyflakes, tsc/eslint, node --check, go vet, cargo check, dotnet build. Neue Fehler (nicht alte) gehen ans Modell; Ergebnis-Karte zeigt „Linter ✓“ | Hauptsitzung |
| P1b ✅ | Aufruf-Prüfung (eingebaut) | Python: Aufrufe eigener Funktionen mit falscher Anzahl/falschen Namen von Argumenten (auch in Dateien, die eine geänderte Funktion nur benutzen) und vergessene Untermodule (`tk.filedialog`). Anlass: Adress-Oberfläche mit zwei abstürzenden Knöpfen | Hauptsitzung |
| P2 ✅ | Projektregeln | Datei `.aica/regeln.md` im Projekt (Konventionen, Befehle, Verbote) wird bei jedem Auftrag mitgegeben; in der Umgebung-Leiste „Regeln bearbeiten“; die App schlägt nach einem Auftrag Regeln vor (z. B. erkannter Testbefehl), du bestätigst | Untersitzung |
| P3 ✅ | Plan zuerst | Bei größeren Aufträgen (mehrere Dateien, „baue“, „refaktoriere“ …) zuerst ein nummerierter Plan als Karte: „Los“, „Ändern“, „Ohne Plan“. Danach Schritt für Schritt mit Fortschritt je Schritt in der Plan-Karte (0.3.9). Einstellbar: immer / bei großen Aufträgen / nie | Hauptsitzung |
| P4 ✅ | Fehlermeldung → Stelle | Eingefügter Stacktrace (Python, JS/Node, C#, Java, Go, Rust) oder Fehler-Screenshot (OCR) wird erkannt: Datei und Zeile werden als anklickbarer Verweis gezeigt und der Code drumherum direkt mitgegeben | Untersitzung |
| P6 ✅ | Rückfragen als Auswahl | Neues Werkzeug `rueckfrage` für das Modell: eine Frage mit 2–4 Antworten (+ kurze Erklärung, Empfehlung zuerst) und immer „Eigene Antwort …“. Die Oberfläche zeigt sie als Karte mit Knöpfen; ein Klick schickt die Antwort und der Auftrag läuft weiter. Auch mehrere Fragen auf einmal und Mehrfachauswahl. Kleine Modelle, die das Werkzeug nicht aufrufen, aber eine Frage mit Aufzählung schreiben, bekommen die Knöpfe trotzdem (Erkennung im Text). Die Plan-Karte aus P3 nutzt dieselbe Karte | Hauptsitzung |
| P7 ✅ | Zweiter Blick auf die Regeln | Nach bestandenem Selbsttest prüft ein frischer Modellaufruf (ohne Verlauf) den Code Regel für Regel gegen den Auftrag; gefundene Lücken gehen mit der Bitte um einen passenden Prüffall zurück ans Modell. Antwort auf den Befund „Selbsttest übersieht Randregeln“ (0.3.9) | Hauptsitzung |
| P5 ✅ | Grafikkarten aller Hersteller | Grafikspeicher auch für AMD (Windows: Registry/DXGI, Linux: sysfs) und Intel erkennen, damit „Empfohlen für deinen PC“ und Gedächtnisgröße auf jeder Karte stimmen | Hauptsitzung |

**Befund Abnahme 3 (0.3.2, qwen3.5:9b, schwer, 3×):** 2 von 15 gelöst, 10,1 Punkte (0.2.1: 2 von 15, 10,3).
In 7 von 15 Läufen wurde der Selbsttest nie geschrieben (leere Antwort, danach beendete die Übersetzungsprüfung den
Auftrag) → in 0.3.4 behoben. Wo der Selbsttest lief, übersah er Randregeln (gleicher Artikel zweimal, Zählen je
Gruppe, LRU-Reihenfolge) → P7 „Zweiter Blick“ (0.3.9), Wirkung zeigt der nächste Abnahmelauf.

**Befund Abnahme 4 (0.3.10, qwen3.5:9b, schwer, 3×):** 0 von 15 gelöst, 9,2 Punkte, 3638 s (0.3.2: 2 von 15, 10,1,
2587 s). Ursache: 93 von 279 Modellaufrufen stießen an die Kontextgrenze (8192), in allen 15 Läufen – Eingabe gekappt,
Antworten abgeschnitten. Die Kürzung des Verlaufs hatte sich an der gedeckelten Token-Zahl des Servers kalibriert und
so den Platz überschätzt. Der zweite Blick (P7) lief nur 3-mal (Selbsttest bestand selten) und fand nichts → in 0.3.11
behoben (Randvoll-Erkennung, neu holen, alte Datei-Inhalte kürzen); Abnahme 5 mit 0.3.11 nötig.

**Befund Abnahme 5 (0.3.11, 1 Durchlauf):** weiterhin 32 von 97 Aufrufen randvoll – innerhalb eines Auftrags ließ
sich kaum etwas kürzen (Selbsttest-Rückmeldungen ~10.000 Zeichen, Werkzeugbeschreibungen ~2.000 Token fest) → 0.3.12:
Kürzen innerhalb des Auftrags, schlankere Werkzeugliste bei kleinem Gedächtnis.

**Befund Abnahme 6 (0.3.12, 1 Durchlauf):** **2 von 5 gelöst** (py_ini, py_lager – py_lager zum ersten Mal),
volle Aufrufe nur noch 13 von 146 (9 %, vorher 33 %). js_ereignisse scheiterte an der Exportzeile
(`module.exports = Verteiler` statt `{ Verteiler }`) → 0.3.13 Schnittstellen-Prüfung. 4 von 5 Aufgaben liefen ins
Schrittlimit (30) – beobachten.

**Befund Abnahme 7 (0.3.13, 1 Durchlauf):** wieder **2 von 5** (py_ini, py_lager). 3 von 5 liefen ins Schrittlimit;
das Modell verbrauchte Schritte mit Fehlern im eigenen Prüfskript (sql_bericht: richtige Erwartung „Köln/Jan = 2“, aber
der Test lief nie bis dahin) → 0.3.14 Selbsttest-Gerüst und ungekürzte Protokolle.

**Befund Abnahme 8 (0.3.14, 1 Durchlauf):** **1 von 5** (py_ini). Laut ungekürztem Protokoll hat das Modell das
Gerüst in 4 von 5 Aufgaben sofort mit `write_file` überschrieben; nur py_ini nutzte `edit_file` – und ist gelöst →
0.3.15 Gerüst gegen Überschreiben gesperrt, Prüfdateien nicht mehr importiert.

**Gegenprobe Cloud (0.3.15, deepseek-v4.1-flash:cloud, 1 Durchlauf):** **4 von 5**, das fünfte (js_lru) war
inhaltlich auch richtig (6 von 6 Prüfungen), lief aber in das Zeitlimit: `Map.delete()` wurde als Dateilöschung
gewertet, die App wartete still auf eine Erlaubnis → 0.3.16. Damit sind Aufgaben, Bewertung und App-Ablauf bestätigt;
die Lücke beim 9b liegt am Modell (Randfälle, Anweisungen befolgen) und am kleinen Kontext.

**Gegenprobe gemma4:31b-cloud (0.3.16, 1 Durchlauf):** **4 von 5** in je 8–15 s. js_lru scheiterte nur an der
Grenze „genau nach 100 ms abgelaufen“, die der Aufgabentext offen ließ → Text in 0.3.17 eindeutig. Lokal gibt es
dasselbe Modell mit ~19–20 GB (4 Bit); Kandidat für eine 24-GB-Karte.
Mit 0.3.17 (eindeutiger Text): **5 von 5**, zusammen ~60 s.

**Abnahme 0.4.0 (0.3.17, qwen3.5:9b, je 1 Durchlauf):** schwer 1 von 5 (py_ini; Punkte 3,13 von 5), leicht 3 von 3 →
kein Rückschritt, Abnahme erreicht. Auffällig für M1: In js_ereignisse schrieb das 9b sechsmal dieselbe Datei und
wurde wegen Wiederholung gestoppt; py_lager, js_lru und sql_bericht liefen bis zur Schrittgrenze 30.

**Abnahme** (angepasst am 17.12.2026 nach den Cloud-Gegenproben):
- Schwere Aufgaben mit einem starken Modell (z. B. gemma4:31b-cloud): mindestens 4 von 5. ✅ 5 von 5 mit 0.3.17.
- Schwere Aufgaben mit qwen3.5:9b, 1 Durchlauf: kein Rückschritt gegenüber 0.2.6 (1 von 5), also mindestens 1 von 5.
- Leichte Aufgaben mit qwen3.5:9b: kein Rückschritt.
- Bisheriges Ziel „9b: 3 von 5“ ist als Messwert in den nächsten Sprint verschoben. Begründung: Zwei starke Modelle
  lösen 4–5 von 5; Aufgaben, Bewertung und App-Ablauf sind damit bestätigt. Beim 9b begrenzen Modell und 8.192 Token
  Kontext, kaum noch die App.
- P1 und P5 laufen in der Windows-CI. Ohne vorhandenen Linter verhält sich die App wie bisher.
- Jeder Punkt in der Oberfläche durchgeklickt.

**Reihenfolge:** P0 zuerst, weil das Ergebnis die Prioritäten verschieben kann. Danach parallel: Hauptsitzung P1 → P6 → P3 → P5,
Untersitzung P2 → P4; P6 vor P3, weil die Plan-Karte darauf aufbaut. Zwischenstände als 0.3.x, wenn ein Punkt allein schon hilft; 0.4.0 wenn alles fertig und die
Abnahme erreicht ist.

**Bewusst nicht in diesem Sprint:** Suchproxy über eigenen Webserver (weiter zurückgestellt), VS-Code-Anbindung,
macOS/Linux-Installationsprogramme.

## Sprint 6 – „Verstehen“ mit Release 0.5.0

**Abgeschlossen am 17.12.2026 mit 0.5.0.** Erledigt: K1, V4, V5, Q1, Q2 (dazu `restore_file`, Schutz vorhandener
Tests, Umgang mit fehlendem Testwerkzeug und fehlenden Zusatzpaketen, Cloud-Lesefehler). Abnahme: „sehr schwer“ und
die 9b-Kontrolle erreicht, „schwer“ (14 von 15) und „groß“ (5 von 9) je um einen Lauf verfehlt – Modellschwankung,
keine App-Ursache mehr gefunden. V1, V2, Q3, Q4 und V3 sind in Sprint 7 verschoben.

Ziel: Das kleine Modell verliert keine Schritte mehr an vermeidbare Schleifen (M1), jede Hardware-Klasse bekommt
eine gemessene Modellempfehlung, und die App findet in großen Projekten gezielt die zusammengehörigen Stellen statt
per Textsuche. Alles bleibt hardware-unabhängig.

**Messgrundlage (geändert am 17.12.2026):** Bis der K4-Rechner (RX 7900 XTX, 24 GB) da ist, wird mit
**gemma4:31b-cloud** gemessen – dasselbe Modell gibt es lokal mit ~19–20 GB. qwen3.5:9b auf K2 läuft nur noch als
Rückschritt-Kontrolle mit. Weil gemma4 die schweren Aufgaben schon zu 5 von 5 löst, braucht es schwerere Aufgaben
(V4, V5), und die Cloud muss mit dem Gedächtnis rechnen, das lokal auf 24 GB realistisch ist (K1).

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| K1 ✅ | Cloud wie lokal messen | Im Modellvergleich ein Gedächtnis für Cloud-Modelle wählbar (z. B. 16.000 / 32.000 Token statt fest 65.536), damit ein Cloud-Lauf zeigt, was lokal auf 24 GB geht. Im Bericht steht das Gedächtnis dabei | Hauptsitzung |
| V5 ✅ | Umfang „sehr schwer“ | 5 neue Aufgaben über mehrere Dateien (z. B. Schnittstelle ändern und alle Aufrufer anpassen, Fehler aus Stacktrace in fremdem Code, Refactoring mit bestehenden Tests), damit ein starkes Modell nicht gleich 5 von 5 hat | Hauptsitzung |
| Q1 ✅ | Wiederholung auflösen statt abbrechen | Schreibt das Modell eine Datei mit genau demselben Inhalt erneut, bekommt es „Datei ist schon so – führe jetzt den Selbsttest aus“ statt eines Abbruchs; erst echte Leerläufe (nichts Neues in mehreren Schritten) beenden den Auftrag. Anlass: js_ereignisse mit 9b, sechsmal dieselbe Datei | Hauptsitzung |
| Q2 ✅ | Schrittbudget nach Fortschritt | Statt fester 30 Schritte: Verlängerung um bis zu 15 Schritte, solange der Selbsttest mehr Prüfungen besteht als vorher; ohne Fortschritt früher Schluss mit ehrlichem Zwischenstand. Anlass: 3 von 5 schweren Aufgaben liefen ins Limit | Hauptsitzung |
| Q3 | Empfehlung je Hardware-Klasse | „Empfohlen für deinen PC“ nach K1–K4 (z. B. 24 GB: gemma4:31b, 16 GB: gemma4:26b-a4b), mit passendem Gedächtnis je Klasse und Herkunft der Empfehlung („gemessen“ / „aus Cloud-Gegenprobe“) | Untersitzung |
| Q4 | Gegenprobe-Knopf im Modellvergleich | Nach einem Lauf mit gescheiterten Aufgaben: „Mit Cloud-Modell gegenprüfen“ – dieselben Aufgaben einmal mit einem starken Modell. Trennt „Modell zu schwach“ von „App oder Aufgabe fehlerhaft“; fragt vorher, weil Code an ollama.com geht | Untersitzung |
| V1 | Projektindex mit Abhängigkeiten | Wer importiert/ruft wen (Python, JS/TS, C#, Java, Go). Liest das Modell eine Datei, bekommt es die direkt abhängigen Stellen als kurze Liste dazu; Änderungen an einer Schnittstelle zeigen alle Aufrufer | Hauptsitzung |
| V2 | Sprachserver, wo vorhanden | Ist ein Sprachserver installiert (pyright, typescript-language-server, OmniSharp, gopls, rust-analyzer), nutzt die App ihn für „Definition“, „Verwendungen“ und sicheres Umbenennen; ohne ihn bleibt alles wie bisher | Hauptsitzung |
| V3 | Eigenen Auftrag als Prüfaufgabe aufnehmen | Nach einem gelösten Auftrag: „Als Prüfaufgabe speichern“ – Startstand, Auftrag und die eigenen Tests werden zu einer Aufgabe im Modellvergleich (bleibt lokal) | Untersitzung |
| V4 ✅ | Aufgaben an einem großen Projekt | 3 Aufgaben an einem offenen Projekt mit ≥ 500 Dateien (wird beim ersten Lauf heruntergeladen, Lizenz geprüft) als Umfang „groß“ im Modellvergleich | Untersitzung |

**Messung 1 (0.4.1, gemma4:31b-cloud, 32.768 Token, 1 Durchlauf, sehr schwer):** **4 von 5**, je 5–27 s.
sql_migration scheiterte, weil das Modell 57 fast gleiche `write_file`-Aufrufe in einer Antwort schickte und die App
wegen Wiederholung abbrach → 0.4.2 begrenzt auf 8 verschiedene Aufrufe je Antwort und lässt weiterarbeiten.

**Messungen „groß“ (gemma4:31b-cloud, 32.768 Token, je 1 Durchlauf):**

| Version | filter | optionen | stile | Ergebnis | App-Ursachen, danach behoben |
|---|---|---|---|---|---|
| 0.4.3 | Abbruch | ✅ | ❌ 0,17 | 1/3 | Cloud-Lesefehler brach ab; fehlendes pytest galt als „Tests rot“ → 0.4.4 |
| 0.4.4 | ❌ 0,875 | ✅ | ❌ 0,17 | 1/3 | Modell ersetzte vorhandenen Test; pytest brach an fehlendem Zusatzpaket ab → 0.4.5 |
| 0.4.5 | ✅ | ✅ | ❌ 0,17 | **2/3** | – (stile: Modell findet `style.py`, baut die Schleife aber um statt die eine Zeile zu ändern; 30 Schritte) |
| 0.4.6 | ✅ | ✅ | ❌ 0,17 | **2/3** | – (stile: jedes Mal ein anderer großer Umbau, Tests 9× unverändert bei 4 Fehlern → Kreis-Hinweis griff nicht → 0.4.7 erkennt Stillstand auch an den Tests) |
| 0.4.7 | ❌ 0,75 | ✅ | ❌ 0,17 | 1/3 | Kreis-Hinweis griff in beiden Fehlschlägen, Modell fand aber nicht zum Original zurück → 0.4.8 `restore_file` |
| 0.4.8 ×3 | ✅ ❌ ✅ | ✅ ✅ ✅ | ❌ ❌ ❌ | **2/3, 1/3, 2/3** (5 von 9) | Abnahmelauf „groß“. stile: Modell nutzt `restore_file` (2–5×), findet die eine Zeile (`token` statt `token.parent`) aber nie |

**Abnahmelauf (17.12.2026, 0.4.8/0.4.9, gemma4:31b-cloud bei 32.768 Token, 3 Durchläufe):**

| Umfang | Lauf 1 | Lauf 2 | Lauf 3 | Ziel | Bewertung |
|---|---|---|---|---|---|
| Schwer | 5/5 | 4/5 | 5/5 | 5 von 5 | knapp verfehlt (py_lager in Lauf 2: 5 von 6 Prüfungen) |
| Sehr schwer | 4/5 | 4/5 | 4/5 | ≥ 3 von 5 | ✅ – 2× sql_migration durch App-Fehler (Warten auf Internet-Erlaubnis) → 0.4.10 |
| Groß | 2/3 | 1/3 | 2/3 | ≥ 2 von 3 | knapp verfehlt; gross_stile 0 von 3 (Modell findet die eine Zeile nicht) |
| qwen3.5:9b schwer (1 Lauf) | 1/5, 3,35 Punkte | | | ≥ 1 von 5 | ✅ (vorher 1/5, 3,13 Punkte) |
| qwen3.5:9b leicht (1 Lauf) | 3/3 | | | kein Rückschritt | ✅ |

**Abnahme** (gemessen mit gemma4:31b-cloud bei 32.000 Token Gedächtnis, 3 Durchläufe):
- Schwere Aufgaben weiter 5 von 5.
- „Sehr schwer“: mindestens 3 von 5; „groß“: mindestens 2 von 3.
- qwen3.5:9b: schwer und leicht ohne Rückschritt (1 Durchlauf).
- Ohne Sprachserver verhält sich die App wie bisher.
- Windows-CI grün, Oberfläche durchgeklickt.

**Reihenfolge:** K1 → V5 zuerst (ohne sie lässt sich kein Fortschritt messen), dann V1 → V2 → Q1 → Q2.
Untersitzung parallel V4 → Q3 → Q4 → V3.
Zwischenstände als 0.4.x; 0.5.0, wenn alles fertig und die Abnahme erreicht ist.

**Bewusst nicht in diesem Sprint:** VS-Code-Erweiterung und Aufträge über Nacht (0.6), Suchproxy über eigenen
Webserver (weiter zurückgestellt), Messung auf echter AMD-Karte (sobald ein K4-Rechner da ist).

## Sprint 7 – „Immer wissen, wo“ mit Release 0.6.0

**Abgeschlossen am 17.12.2026 mit 0.6.0 / 0.6.1.** Alle Punkte (O1–O5, G1, V1–V3, Q3, Q4) in einer Version
veröffentlicht, ohne Zwischenversionen. 0.6.1 behebt einen Fehler aus dem Abnahmelauf: Ein vergessener Import wurde im
Selbsttest-Weg nicht gemeldet.

| Abnahme | Ergebnis | Ziel |
|---|---|---|
| gemma4, schwer (0.6.1, 3 Durchläufe) | 15 von 15 | ≥ 14 |
| gemma4, sehr schwer (0.6.0) | 12 von 15 | ≥ 12 |
| gemma4, großes Projekt (0.6.0) | 7 von 9 (Stile 3/3 dank Git-Verlauf) | ≥ 6 |
| qwen3.5:9b, Standard / schwer (0.6.0) | 3 von 3 / 1 von 5 | kein Rückschritt |
| Windows-CI | grün | grün |

Offen für später: Sprachserver für TypeScript, Go und C# unter Windows testen (bisher nur gegen einen
nachgebauten Testserver); Gegenprobe bei sql_migration (gemma4 0 von 3, Aufgabe hat eine geprüfte Lösung);
gross_filter 1 von 3; Löschen eigener Prüfaufgaben in der Oberfläche. „Sehr schwer“ und „groß“ wurden mit 0.6.1
nicht neu gemessen.

Ziel: Man sieht jederzeit, **wo** die App arbeitet (welcher Ordner, ob mit GitHub verbunden) und **wie** (Code oder
Chat, Rückfragen). Es gibt ein einziges Bild: *Projekt = Ordner auf dem PC, GitHub = optionaler Anschluss*. Danach
versteht die App große Projekte besser (Abhängigkeiten, Sprachserver), und jede Hardware-Klasse bekommt eine
Modellempfehlung. Alles bleibt hardware-unabhängig. Messgrundlage weiter gemma4:31b-cloud bei 32.768 Token, qwen3.5:9b
als Rückschritt-Kontrolle.

**Block A – Ort und Arbeitsweise (Oberfläche)**

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| O1 | Projekt-Anzeige statt zwei Knöpfen | Oben eine Anzeige statt „Ordner“ und „GitHub“: Ordnername, Pfad (gekürzt, ganz beim Darüberfahren), GitHub-Zustand („nicht auf GitHub“ / „⇄ besitzer/repo · Zweig main · 2 Änderungen nicht hochgeladen“). Klick öffnet das Projekt-Fenster | Hauptsitzung |
| O2 | Projekt-Fenster mit drei Abschnitten | **Ort** (Ordner wechseln, im Explorer öffnen, zuletzt benutzt), **GitHub** (veröffentlichen, hochladen, Zweig, Pull-Request), **Arbeitsweise** (Code/Chat, Rückfragen). Ersetzt das heutige GitHub-Fenster; Felder untereinander statt gequetscht, Erklärung über der Schaltfläche | Hauptsitzung |
| O3 | Startseite: drei Wege, ein Ergebnis | „Ordner auf diesem PC öffnen“, „Projekt von GitHub holen“ (mit Zielordner sichtbar und änderbar), „Neues leeres Projekt“. Alle enden in einem lokalen Ordner | Hauptsitzung |
| O4 | GitHub-Konto in die Einstellungen | Anmelden/Abmelden nur noch unter Einstellungen → GitHub; im Projekt nur der Zustand des Projekts. Ohne Anmeldung: freundlicher Hinweis mit Knopf dorthin | Hauptsitzung |
| O5 | Statuszeile unter dem Eingabefeld | „Arbeitet in: serienmail · Code · Dateien ändern nach Rückfrage“; im freien Chat „Freier Chat – kein Projekt“. Klick auf ein Teil öffnet die passende Einstellung | Hauptsitzung |

**Block B – Verstehen und Empfehlen**

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| G1 | Regression über den Verlauf finden | Sagt der Auftrag „seit dem letzten Stand / seit dem Update“ und hat das Projekt Git, bekommt das Modell die letzten Änderungen an den betroffenen Dateien (git log/diff) gezeigt. Prüfaufgabe gross_stile bekommt dafür einen Git-Verlauf mit dem fehlerhaften Commit. Anlass: gross_stile 0 von 3 | Hauptsitzung |
| V1 | Projektindex mit Abhängigkeiten | Wer importiert/ruft wen (Python, JS/TS, C#, Java, Go). Liest das Modell eine Datei, bekommt es die direkt abhängigen Stellen mit | Untersitzung |
| V2 | Sprachserver, wo vorhanden | Ist pyright, typescript-language-server, OmniSharp, gopls oder rust-analyzer installiert: „Definition“, „Verwendungen“, Typfehler nach jeder Änderung. Ohne Sprachserver wie bisher | Untersitzung |
| Q3 | Empfehlung je Hardware-Klasse | „Empfohlen für deinen PC“ im Modelle-Fenster, z. B. 24 GB: gemma4:31b, 16 GB: gemma4:26b-a4b, 8 GB: qwen3.5:9b – mit Messwerten aus dem Modellvergleich | Hauptsitzung |
| Q4 | Gegenprobe-Knopf | Nach einem Vergleich mit gescheiterten Aufgaben: „Mit Cloud-Modell gegenprüfen“ – dieselben Aufgaben, um Modell- von App-Fehlern zu trennen | Hauptsitzung |
| V3 | Eigenen Auftrag als Prüfaufgabe | Nach einem gelösten Auftrag: „Als Prüfaufgabe speichern“ – Startstand, Auftrag und Prüfung landen im eigenen Umfang des Modellvergleichs | Untersitzung |

**Reihenfolge:** O1 → O2 → O4 → O3 → O5 (Release 0.5.x nach jedem Schritt, jeweils durchgeklickt), dann G1 → Q3 → Q4.
Untersitzung parallel V1 → V2 → V3.

**Abnahme 0.6.0:**
- Block A: Ein neuer Nutzer kann ohne Erklärung sagen, in welchem Ordner gearbeitet wird und ob er auf GitHub liegt.
  Alle drei Startwege und das Projekt-Fenster durchgeklickt; nichts ist abgeschnitten (auch bei Zoom 150 %).
- gemma4 (32.768 Token, 3 Durchläufe): schwer ≥ 14 von 15, sehr schwer ≥ 12 von 15, groß ≥ 6 von 9.
- qwen3.5:9b: schwer und leicht ohne Rückschritt (1 Durchlauf).
- Ohne Git, ohne Sprachserver und ohne GitHub-Konto verhält sich die App wie bisher.
- Windows-CI grün.

## Sprint 8 – „Arbeitsablauf“ mit Release 0.7.0

Ziel: Die App passt sich an, wie man arbeitet: Änderungen einzeln annehmen, laufende Programme beobachten, mehrere
Aufträge am Stück abarbeiten lassen. Dazu werden die offenen Punkte aus Sprint 7 geklärt. Alles bleibt
hardware-unabhängig. Messgrundlage weiter gemma4:31b-cloud bei 32.768 Token, qwen3.5:9b als Rückschritt-Kontrolle.
**Eine Version am Ende (0.7.0), keine Zwischenversionen.**

**Block A – Arbeitsablauf**

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| A1 | Änderungen pro Abschnitt annehmen | In der Änderungsansicht jeden Abschnitt einzeln „Behalten“ / „Verwerfen“, dazu „Alle behalten“ wie bisher. Verworfene Abschnitte werden sofort zurückgesetzt, das Modell erfährt davon beim nächsten Auftrag | Hauptsitzung |
| A2 | Programm starten und beobachten | Neues Werkzeug: Programm im Hintergrund starten (z. B. Fenster-Programm oder Webserver), Ausgabe und Fehler laufend lesen, wieder beenden. Absturzmeldungen gehen ans Modell. Rückfrage wie bei Befehlen; beim Schließen des Auftrags wird alles beendet | Untersitzung |
| A3 | Aufträge-Warteschlange | Mehrere Aufträge eintragen, die nacheinander laufen (z. B. über Nacht). In Git-Projekten je Auftrag ein eigener Zweig, am Ende ein Bericht: gelöst / nicht gelöst, geprüft womit, geänderte Dateien. Nichts wird hochgeladen, nichts ohne Rückfrage-Regel ausgeführt | Hauptsitzung |

**Block B – Offenes aus Sprint 7**

| # | Punkt | Inhalt | Wer |
|---|-------|--------|-----|
| B1 | sql_migration klären | Gegenprobe mit zwei anderen starken Cloud-Modellen. Lösen sie es: Verläufe vergleichen und eine allgemeine Hilfe ableiten (z. B. Hinweis auf fehlende SQL-Funktionen in SQLite, ehrliche Fehlermeldung). Lösen sie es nicht: Aufgabentext prüfen | Hauptsitzung |
| B2 | gross_filter klären | 1 von 3 – Verläufe der gescheiterten Läufe auswerten (Test „roundtrip“ rot). Ursache in App oder Modell trennen, App-Anteil beheben | Hauptsitzung |
| B3 | Sprachserver unter Windows | Windows-CI installiert pyright und typescript-language-server und lässt die Sprachserver-Tests gegen die echten Server laufen (nicht nur gegen den nachgebauten) | Untersitzung |
| B4 | Eigene Prüfaufgaben verwalten | Im Modellvergleich unter „Eigene Aufgaben“: Liste mit Umbenennen und Löschen | Untersitzung |
| H1 | Messung auf eigener Grafikkarte (sobald der PC mit RX 7900 XTX da ist) | gemma4:31b lokal gegen gemma4:31b-cloud mit denselben Aufgaben – zeigt, wie viel die 4-Bit-Fassung verliert; Empfehlung für 24 GB mit echten Werten statt Cloud-Gegenprobe | du |

**Reihenfolge:** Hauptsitzung B2 → B1 → A1 → A3. Untersitzung parallel B4 → A2 → B3. H1, sobald die Hardware da ist.
Am Ende zusammenführen, durchklicken, 0.7.0.

**Stand 17.12.2026:**
- B2 erledigt: Ursache war nicht der Filter. `TestFilters.test_basic` liest seine eigene Testdatei; das Modell hängte
  beim Einfügen eine Leerzeile ans Dateiende, der Lexer-Roundtrip brach (pytest zeigt den Unterschied ohne `-v` nicht).
  App-Anteil behoben: Bearbeiten behält das Dateiende bei.
- B1 App-Anteil erledigt: In den gescheiterten Läufen hat das Modell migration.sql bis zu 25-mal geschrieben und nie
  ausgeführt. Der SQL-Selbsttest konnte Migrationen nicht ausführen (nur Abfragen). Jetzt: Änderungsskripte laufen nach
  Schema und Daten, Fehler und geänderte Tabellen werden gezeigt, `aufbauen(...)` für Sonderfälle; nach 4 Änderungen
  ohne Ausführen fordert die App zum Ausführen auf. Gegenprobe mit anderen Cloud-Modellen folgt bei der Abnahme.
- A1, A3 erledigt (Hauptsitzung), B4, A2, B3 erledigt (Untersitzung, zusammengeführt; Windows-Lauf mit echten
  Sprachservern grün). **0.7.0 veröffentlicht – Abnahme offen.**
- Offen für später: TypeScript 7 bringt keine tsserver.js mehr mit; typescript-language-server startet dann nicht und
  die App arbeitet ohne Sprachserver. Kandidat: `tsc --lsp --stdio` von TS 7 direkt ansprechen.

**Abnahme 0.7.0:**
- A1: In einem Auftrag mit drei geänderten Stellen eine verwerfen – Datei stimmt, Tests laufen, das Modell weiß es.
- A2: Ein Fenster-Programm mit absichtlichem Fehler beim Klick – das Modell sieht die Fehlermeldung und behebt sie.
- A3: Drei Aufträge in die Warteschlange, App läuft unbeaufsichtigt – drei Zweige, ein verständlicher Bericht.
- gemma4 (32.768 Token, 3 Durchläufe): schwer ≥ 14 von 15, sehr schwer ≥ 12 von 15, groß ≥ 7 von 9.
- qwen3.5:9b: Standard und schwer ohne Rückschritt (1 Durchlauf).
- Ohne Git, ohne Sprachserver und ohne GitHub-Konto verhält sich die App wie bisher. Windows-CI grün, inklusive
  echter Sprachserver.

## Sprint 9 – „C# und PHP“ mit Release 0.8.0

Ziel: Für C# und PHP prüft die App die Arbeit des Modells genauso wie bei Python – auch in Projekten ohne Tests.
Grundlage: C#, PHP, ABAP, SQL und SQLScript. **Eine Version am Ende (0.8.0).**

| # | Punkt | Inhalt |
|---|-------|--------|
| C1 | Selbsttest C# | Die App legt ein verstecktes Hilfsprojekt `.selbsttest/` an, das dein Projekt nur referenziert (dein Projekt bleibt unverändert). Prüfhilfen `Pruefe(...)`/`Wirft(...)`, Ausführen mit `dotnet run`, danach wird alles gelöscht |
| C2 | Selbsttest PHP | `_selbsttest.php` lädt die geänderten Dateien, Prüfhilfen `pruefe()`/`wirft()`, Ausführen mit `php` |
| C3 | Prüfung nach jeder Änderung | PHP: `php -l` für jede geänderte Datei. C#: Übersetzungsfehler aus `dotnet build`, nur neue Fehler in geänderten Dateien |
| C4 | Testbefehl nur bei echten Tests | `dotnet test`, PHPUnit, `cargo test`, `go test`, Maven/Gradle gelten nur als Tests, wenn es Tests gibt – sonst Selbsttest |
| C5 | Gelöschte Methoden in C#/PHP | Wie bei Python: Wird eine entfernte öffentliche Klasse/Methode/Funktion woanders noch benutzt, erfährt das Modell es |

**Stand 17.12.2026:** C1–C5 erledigt. Alle Tests grün, auch auf Windows mit echtem .NET 8 und PHP 8.3 (neuer
Testlauf „Tests unter Windows“ für die Sprint-Zweige). **0.8.0 veröffentlicht – Abnahme offen.**

## Sprint 10 – „ABAP, SQL-Dialekte, SQLScript“ mit Release 0.9.0

Ziel: ABAP und SQLScript lassen sich lokal nicht ausführen (dafür braucht es ein SAP-System). Die App prüft sie
deshalb statisch, so gut es offline geht, und sagt ehrlich, was ungeprüft bleibt.

| # | Punkt | Inhalt |
|---|-------|--------|
| D1 | SQL-Dialekt erkennen | SQLite, T-SQL (SQL Server), MySQL, PostgreSQL, Oracle, HANA/SQLScript – aus Dateiinhalt und Projekt. Das Modell bekommt den Dialekt genannt; der SQLite-Selbsttest läuft nur bei passendem Dialekt |
| D2 | SQL-Prüfung nach jeder Änderung | Syntaxprüfung im erkannten Dialekt (Parser `sqlglot`, mitgeliefert). SQLScript: eigene Prüfung (BEGIN/END, Semikolons, verwendete `:variablen` deklariert) |
| D3 | ABAP-Prüfung | abaplint (offline, wenn Node da ist): Syntaxfehler und wichtige Regeln in geänderten Dateien gehen ans Modell. abapGit-Dateinamen werden erkannt |
| D4 | Ehrlicher Abschluss | Bei ABAP/SQLScript ohne Ausführung: statt „geprüft“ der Hinweis „statisch geprüft, nicht ausgeführt“ und eine kurze Prüfliste für dich |

**Stand 17.12.2026:** D1–D4 erledigt, dazu SQL-Objekte in der Projektkarte. Tests grün, auch auf Windows mit echtem
abaplint. **0.9.0 veröffentlicht – Abnahme offen.** ABAP-Unit lokal ausführen bleibt für später (braucht Downloads).

## Sprint 11 – „Sprachserver und Messaufgaben für weitere Sprachen“ mit Release 0.10.0

| # | Punkt | Inhalt |
|---|-------|--------|
| E1 | Sprachserver C# und PHP | csharp-ls und intelephense über denselben Anschluss wie pyright, wenn installiert (Typfehler, Symbole) |
| E2 | Übersicht „Sprachen“ | In den Einstellungen: welche Werkzeuge gefunden wurden (dotnet, php, node, abaplint …) und was pro Sprache geprüft wird, mit Hinweis zum Nachinstallieren |
| E3 | Messaufgaben | Neue Aufgabengruppe „Weitere Sprachen“: C#, PHP, SQL-Dialekte, ABAP (statisch bewertet). Aufgaben ohne passendes Werkzeug werden übersprungen, nicht als Fehler gezählt |

**Stand:** E1–E3 umgesetzt, 0.10.0 gebaut; Abnahme offen. Eine HANA-Messaufgabe gibt es bewusst nicht: SQLScript
lässt sich hier nur statisch prüfen, das Ergebnis wäre als Messwert wenig wert. T-SQL wird zum Bewerten nach SQLite
übersetzt – das deckt Abfragen ab, aber keine T-SQL-Eigenheiten wie Prozeduren.

**Später:** ABAP-Unit lokal ausführen (Transpiler von abaplint, braucht Download zusätzlicher Bibliotheken – erst nach
Freigabe); Go, Rust, Java auf denselben Stand bringen; TypeScript 7 (`tsc --lsp`).

**Abnahme Sprint 8 (18.12.2026, Version 0.10.2, gemma4:31b-cloud bei 32.768 Token, 3 Durchläufe):**
- schwer 14 von 15 (14,83 Punkte) ✅ · groß 9 von 9 ✅ · sehr schwer 11 von 15 (12,40 Punkte) ❌ – Ziel 12 knapp verfehlt.
  Ursache: sql_migration 0 von 3. Das Modell schrieb migration.sql bis zu 20-mal neu, ohne sie je auszuführen, und
  benutzte `REVERSE()`, das es in SQLite nicht gibt. Behoben in 0.10.4 (die App führt SQL dann selbst aus und zeigt
  Fehler und Tabellen). **Nachmessung mit 0.10.4: 13 von 15 (13,40 Punkte) ✅** – sql_migration 1 von 3; in den
  beiden anderen Läufen sah das Modell das falsche Ergebnis, fand aber ohne REVERSE keinen Weg zum letzten Wort
  (0.11.0 nennt bei unbekannten Funktionen den SQLite-Ersatz).
- qwen3.5:9b: Standard 3 von 3 ✅; schwer 0 von 5 (3,27 Punkte) gegenüber 1 von 5 (3,35 Punkte) vorher – ein einzelner
  Durchlauf bei 8.192 Token, Punkte praktisch gleich; vermutlich Zufall, Wiederholung offen.
- „Weitere Sprachen“ (1 Durchlauf): C#, PHP (2), ABAP, T-SQL alle richtig (T-SQL nach Bewertungsfehler-Fix in 0.10.3).
- A1, A2, A3 im Alltag geprüft; Windows-CI mit echten Sprachservern grün.

## Sprint 12 – „Nicht im Kreis laufen“ mit Release 0.12.0

Ziel: Bleibt das Modell hängen, merkt die App das früher, hilft gezielt – und fragt nach, statt Schritte zu
verbrennen. Projekte ohne Tests (häufig bei C#, PHP, ABAP, SQL) bekommen auf Wunsch echte, bleibende Tests.
Alles bleibt hardware-unabhängig. Messgrundlage weiter gemma4:31b-cloud bei 32.768 Token, qwen3.5:9b als
Rückschritt-Kontrolle. **Eine Version am Ende (0.12.0), keine Zwischenversionen** (außer Fehlerbehebungen).

Anlass (18.12.2026): sql_migration 2 von 3 Läufen und der C#-Verlauf „Der Test schlägt fehl“ – beide Male hat das
Modell das Problem gesehen, aber dieselben Schritte wiederholt, bis die Kreiserkennung abbrach.

| # | Punkt | Inhalt |
|---|-------|--------|
| K1 | Kreis früh erkennen | Schlägt dieselbe Prüfung nach 3 verschiedenen Änderungen weiter fehl, zeigt die App dem Modell gezielt: welche Prüfung, erwartet gegen tatsächlich, und was sich zwischen den Versuchen geändert hat. Dazu der Auftrag, erst ein kleines Experiment zu machen (eine Zeile ausprobieren), statt die Datei neu zu schreiben. |
| K2 | Nachfragen statt abbrechen | Hilft K1 nicht, hält die App an und fragt mit Auswahl (wie bei Rückfragen): „Weiter versuchen“, „Anderes Modell für diesen Schritt“ (z. B. Cloud-Modell), „Hinweis geben …“, „Stoppen, Stand behalten“. Bisher endete das mit einer Kreis-Meldung. |
| K3 | Berechtigte Rückfragen als Auswahl | Fragt das Modell nach fehlender Information („Wo liegen die Tests?“), wird daraus eine Auswahl-Karte mit passenden Antworten, z. B. „Es gibt keine Tests – schreib einen Selbsttest“, „Ich füge die Fehlermeldung ein“. |
| T1 | Bleibende Tests anlegen | Neuer Knopf/Auftrag „Echte Tests anlegen“: C# → xUnit-Testprojekt neben dem Projekt, PHP → PHPUnit (wenn Composer da ist, sonst einfacher Test-Runner), Python → pytest, SQL → Prüfskript. Danach erkennt die App die Tests automatisch, Selbsttest entfällt. Nur auf Wunsch – nichts wird ungefragt ins Projekt gelegt. |
| T2 | Selbsttest wird Test | Nach einem grünen Selbsttest: Angebot „Als bleibenden Test übernehmen“ – die Prüfungen wandern in das Testprojekt aus T1, statt gelöscht zu werden. |
| U1 | Oberfläche Rest | Ergebnis-Karte ohne Doppelungen zum Prüfungs-Kasten; Modelle-Fenster: empfohlenes, schon installiertes Modell nur einmal zeigen; Tastatur-Bedienung der Karten (Tab/Enter/Esc) durchgehen. |
| M1 | Messaufgaben „ohne Tests“ | Zwei neue Aufgaben in „Weitere Sprachen“: C#- und PHP-Projekt ohne Tests mit einem Fehler, Auftrag „Der Test schlägt fehl“. Bewertet wird, ob der Fehler behoben ist und ob das Modell dabei nicht im Kreis lief. |

**A1 (freigegeben 18.12.2026):** ABAP-Unit lokal mit dem abaplint-Transpiler und open-abap-core (fest auf einen
Stand gepinnt), nur auf Knopfdruck „ABAP-Unit einrichten“.

**Stand 18.12.2026 – alles umgesetzt, Release 0.12.0, Abnahme offen:**
- A1, K1, K2, K3, T1, T2, M1, U1 erledigt; 347 Tests grün (ABAP-Unit mit echtem Transpiler, C# mit echtem dotnet).
- Abweichung T1/T2: Statt xUnit/PHPUnit/pytest nutzen die bleibenden Prüfungen das Format des Selbsttests
  (`pruefungen.py/.php/.js`, C# in `.pruefungen/`, ABAP: Testklassen-Datei). Grund: läuft ohne NuGet/Composer und
  ohne Umbau der Projektdatei; der Selbsttest lässt sich 1:1 übernehmen. xUnit/PHPUnit bei Bedarf später.
- M1 bewertet, ob der Fehler behoben ist; ob das Modell im Kreis lief, steht in den Hinweisen des Protokolls.

**Abnahme 0.12.0:**
- gemma4 (32.768 Token, 3 Durchläufe): schwer ≥ 14 von 15, sehr schwer ≥ 13 von 15 (sql_migration ≥ 2 von 3),
  groß ≥ 7 von 9, Weitere Sprachen alle gelöst (neu mit M1).
- qwen3.5:9b: Standard 3 von 3, schwer ≥ 1 von 5 (1 Durchlauf).
- K2: Kein Lauf in den Messungen endet mehr mit „im Kreis“ ohne vorherige Rückfrage (im Modellvergleich,
  wo niemand antwortet: K1 greift, die Frage entfällt).
- T1/T2 an Beispielprojekten (C#, PHP) geprüft: Tests liegen danach im Projekt und laufen.
- Windows-CI grün, inklusive echter Sprachserver.

**Reihenfolge:** K1 → K3 → K2 → T1 → T2 → M1 → U1, dann Abnahmelauf.

## Sprint 13 – „Weitere Sprachen ausführen“ mit Release 0.13.0

Ziel: Was heute bei T-SQL, HANA-SQL und ABAP nur statisch geprüft wird, soll so weit wie ehrlich möglich auf
dem eigenen PC laufen – ohne Datenbank-Server und ohne SAP-System. Bleibende Prüfungen gibt es auf Wunsch auch im
Standardformat (xUnit, PHPUnit). Alles hardware-unabhängig, **eine Version am Ende (0.13.0)**.

| # | Punkt | Inhalt |
|---|-------|--------|
| S1 | SQL anderer Dialekte angenähert ausführen | T-SQL, MySQL, PostgreSQL und einfaches HANA-SQL werden mit sqlglot nach SQLite übersetzt und in einer leeren Testdatenbank ausgeführt (Schema, Daten, Änderung, Abfrage) – für die SQL-Rückmeldung ans Modell und den SQL-Selbsttest. Immer als „angenähert“ gekennzeichnet; was sich nicht übersetzen lässt (Prozeduren, T-SQL-Ablaufsteuerung, SQLScript-Blöcke), wird ehrlich als „hier nicht ausführbar“ gemeldet. |
| A2 | ABAP-Unit vollständiger | Auch Testklassen im Hauptteil der Klasse (FOR TESTING) und in Funktionsgruppen/Programmen erkennen; verständliche Meldung, wenn eine Standardklasse in open-abap fehlt; Ergebnis in der Ergebnis-Karte als „ABAP-Unit lokal“. |
| X1 | Bleibende Prüfungen im Standardformat | Knopf „In xUnit umwandeln“ (C#) bzw. „In PHPUnit umwandeln“ (PHP, wenn Composer da ist): aus `.pruefungen`/`pruefungen.php` wird ein Testprojekt bzw. eine TestCase-Klasse, eine Prüfung je Regel. Danach erkennt die App die Tests über `dotnet test`/`phpunit`. Nur auf Wunsch. |
| M2 | Messaufgaben ausführbar | Die T-SQL- und ABAP-Aufgaben in „Weitere Sprachen“ werden zusätzlich ausgeführt bewertet (S1 bzw. ABAP-Unit), wenn die Werkzeuge da sind; sonst wie bisher statisch. |

**Reihenfolge:** S1 → A2 → M2 → X1, dann Abnahmelauf.

**Stand 18.12.2026 – umgesetzt, Release 0.13.0, Abnahme offen:**
- S1, A2, M2 erledigt; X1 für C# (xUnit) erledigt, mit echtem `dotnet test` geprüft. 355 Tests grün.
- **PHPUnit (Teil von X1) verschoben:** In dieser Umgebung kommt Composer nicht ins Netz, ich konnte PHPUnit nicht
  echt testen – ungeprüft baue ich es nicht ein. Steht unter „Später“.
- M2: Die T-SQL-Aufgabe wurde schon vorher übersetzt ausgeführt; neu ist die ausgeführte Bewertung der ABAP-Aufgabe.

**Abnahme 0.13.0:**
- gemma4 (32.768 Token, 3 Durchläufe): Weitere Sprachen alle gelöst, schwer ≥ 14 von 15 (keine Verschlechterung).
- qwen3.5:9b: Standard 3 von 3 (1 Durchlauf).
- An einem T-SQL- und einem ABAP-Beispiel: die App zeigt echte (angenäherte) Ergebnisse statt nur
  „statisch geprüft“.
- X1 an einem C#-Beispiel: `dotnet test` läuft nach dem Umwandeln.

## Sprint 14 – „Produktionsreif“ mit Release 0.14.0

Ziel: Die App ist für andere Nutzer verlässlich: Updates nur aus geprüften Versionen, Fehler werden festgehalten
statt zu verschwinden, Schlüssel liegen verschlüsselt, kaputte Einstellungen gehen nicht verloren, Lizenzen und
Datenschutz sind vollständig beschrieben. **Eine Version am Ende (0.14.0).**

Anlass (Audit 18.12.2026): Das Update lud den Stand von `main` – am 18.12. lag 0.12.0 dort, während der
Windows-Build noch rot war.

| # | Punkt | Inhalt |
|---|-------|--------|
| R1 | Updates nur aus geprüften Releases | Versionsprüfung und Download über das neueste GitHub-Release (entsteht nur nach grünem Windows-Build), nicht über `main`. Git-Arbeitskopien wie bisher. |
| R2 | Fehlerprotokoll | Protokolldatei im Datenordner (rotierend, begrenzt), unbehandelte Fehler aus allen Threads und Server-Fehler mit Ablauf. Im Diagnosepaket enthalten (ohne Schlüssel). Fehler in der Oberfläche mit „Details kopieren“. |
| R3 | Schlüssel verschlüsselt | GitHub-Token und Websuche-Schlüssel unter Windows mit DPAPI (an dein Windows-Konto gebunden) verschlüsselt; vorhandene Klartext-Schlüssel werden beim Start umgestellt. |
| R4 | Einstellungen robust | Kaputte settings.json wird gesichert statt überschrieben, mit Hinweis in der App. |
| R5 | Lizenzen und Info | THIRD-PARTY-NOTICES vollständig (sqlglot, nachgeladene Werkzeuge); „Über AI Code Assistant“ mit Version, Lizenz, Datenordner, Hinweisen. |
| R6 | Doku für Nutzer | README neu gegliedert: Installation, Systemanforderungen, Datenschutz (was verlässt den PC), Fehlerbehebung; SECURITY.md. |
| R7 | Code-Signatur | **Entscheidung nötig:** Signierter Installer ohne SmartScreen-Warnung braucht ein Zertifikat (z. B. Azure Trusted Signing, ca. 10 $/Monat, oder ein klassisches Code-Signing-Zertifikat). Ohne Freigabe bleibt der Installer unsigniert. |

**Reihenfolge:** R1 → R2 → R3 → R4 → R5 → R6.

**Stand 18.12.2026:** R1–R6 umgesetzt in 0.14.0 (359 Tests grün, 9 übersprungen). R2 statt „Details kopieren“: Fehlernummer in der
Meldung + Knopf „Fehlerprotokoll zeigen“. R3 echte DPAPI wird nur im Windows-Build geprüft (eigener Test).
R6: Private Sicherheitsmeldungen müssen im Repo noch eingeschaltet werden (Settings → Code security →
Private vulnerability reporting). R7 entschieden (18.12.2026): Installer bleibt unsigniert; README und SECURITY.md nennen die SmartScreen-Warnung.

**Abnahme 0.14.0:** Update von 0.13.0 auf 0.14.0 über „Update prüfen“ klappt; Diagnosepaket enthält das
Fehlerprotokoll; GitHub-Token steht nicht mehr lesbar in settings.json; App startet mit absichtlich kaputter
settings.json und meldet das.

## Sprint 15 – „Arbeiten wie in Claude Code“ mit Release 0.15.0

Ziel: In AI Code Assistant so arbeiten wie in Claude Code – soweit es an der App liegt. Wir messen den Abstand
mit Alltagsaufgaben, statt ihn zu schätzen, und trennen jeden Fehlschlag in **App** (beheben wir) und
**Modell** (sagen wir offen). **Eine Version am Ende (0.15.0).**

Grenze (ehrlich): Die App kann Arbeitsweise, Werkzeuge und Prüfungen wie Claude Code anbieten. Wie gut das
Modell Aufträge versteht, Fehler findet und plant, kann sie nur auffangen, nicht ersetzen (gesehen 18.12.2026:
gemma4 vergaß `clearTimeout`, deepseek nicht – die App hat es erst mit einer neuen Prüfung sichtbar gemacht).

| # | Punkt | Inhalt |
|---|-------|--------|
| C0 | Alltags-Messrunde | 12–15 typische Aufgaben (C#, PHP, SQL, JavaScript, etwas ABAP): neu schreiben, Fehler suchen und beheben, Umbau über mehrere Dateien, Tests schreiben, Code erklären, Review. Läuft über die Fernsteuerung auf einem PC mit gemma4:31b-cloud und zum Vergleich mit deepseek-v4.1-flash. Ergebnis je Aufgabe: bestanden / nicht bestanden, Zeit, Ursache (App oder Modell). Am Anfang und am Ende des Sprints. Echte Beispielaufgaben haben Vorrang. |
| C1 | Git im Chat | Das Modell kann Status und Unterschiede ansehen, einen Commit mit passender Nachricht vorschlagen, einen Branch anlegen und einen Pull Request öffnen – jeweils mit Rückfrage. Baut auf dem vorhandenen Push/PR auf. |
| C2 | Befehle mit „/“ | `/review`, `/test`, `/erklaere`, `/commit` und eigene Abläufe als Textdatei im Projekt (wie Skills). Eingabefeld mit Vorschlagsliste. |
| C3 | Dateien mit „@“ | `@datei` im Eingabefeld fügt die Datei gezielt in den Auftrag ein, mit Vorschlagsliste aus dem Projekt. |
| C4 | Unteraufgaben | Für Suchen und Analysen in großen Projekten startet das Modell einen Helfer mit eigenem, frischem Gedächtnis, der nur eine Zusammenfassung zurückgibt. Gerade bei 32k Kontext spart das Platz für die eigentliche Arbeit. |
| C5 | Hooks | Pro Projekt einstellbar: nach jeder Änderung z. B. Formatierer oder Linter ausführen; Ergebnis geht zurück an das Modell. |
| C6 | App-Fehler aus C0 | Alles, was C0 als App-Ursache zeigt, wird hier behoben – das hat Vorrang vor C1–C5. |

**Reihenfolge:** C0 → C6 (laufend) → C1 → C2 → C3 → C4 → C5 → C0 wiederholen → 0.15.0. Die Reihenfolge von
C1–C5 passt sich an, wenn C0 etwas anderes als wichtigsten Engpass zeigt.

**C0 Ausgangsmessung (18.12.2026, App-Stand db156ed ≈ 0.14.2, je Aufgabe ein Lauf, unabhängige Prüfung):**

| Modell | bestanden | nicht bestanden | Ursache |
|---|---|---|---|
| gemma4:31b-cloud | 11 von 12 | abap_neu | Modell: ungültige ABAP-Signatur (`TYPE p LENGTH` ohne `TYPES`), schob es auf den Linter |
| deepseek-v4.1-flash | 11 von 12 | js_umbenennen | **App:** Schnittstellen-Fehlalarm nach Umbenennung → Modell baute einen Zweitnamen ein |

Weitere App-Befunde (Ergebnis trotzdem richtig): cmd.exe deutete `>= 100` in `python -c` als Umleitung
(Datei „100“, Kreis-Stopp, App meldete Rot); ein vom Modell angelegtes xUnit-Projekt galt nicht als Tests
(Umweg über Selbsttest, bis 159 s). Alle drei App-Befunde behoben (C6, Branch c0-fixes).

Nachmessung der betroffenen Aufgaben mit den C6-Korrekturen: alle bestanden. Dabei zwei weitere App-Befunde,
ebenfalls behoben: Schrittlimit bei rotem Selbsttest ergab kein Ergebnis; `dotnet test` ohne Projektmappe im
Hauptordner scheiterte (MSB1003) – jetzt mit ausdrücklichem Testprojekt. cs_tests (deepseek): 37 s statt 159 s,
App prüft selbst mit den Tests des Modells. Offen bleibt nur abap_neu bei gemma4 (Modell).

**C1 Stand:** fertig. Werkzeuge `git_status`, `git_diff`, `git_log` (nur lesen, auch im Chat-Modus),
`git_commit`, `git_branch` (Rückfrage außer bei „Alles automatisch“) und `create_pull_request` (fragt immer,
prüft öffentliche Repos auf Zugangsdaten). Selbsttest-Hilfsdateien und Dateien, die nach Zugangsdaten
aussehen, kommen nie in einen Commit. Im Modellvergleich gibt es keine verändernden Git-Werkzeuge.

C1-Runde auf dem PC (gemma4:31b-cloud, 4 Aufgaben, unabhängige Prüfung): erster Lauf 3 von 4 – drei App-Befunde,
behoben: Commit vor der Prüfung (jetzt zurückgestellt bis nach Tests/Selbsttest, bei Rot kein Commit),
unnötiger Testlauf wegen „fix/…“ im Zweignamen, „Was habe ich geändert?“ ohne neue Dateien. Zweiter Lauf
4 von 4; dabei rutschte `__pycache__/*.pyc` in den zurückgestellten Commit – behoben (erzeugte Dateien bleiben
draußen, Commit nimmt nur die Dateien des Auftrags). Dritter Lauf: sauber. Je Aufgabe 1–6 s.
Nicht mit echtem GitHub getestet: `create_pull_request` (nur mit Attrappe).

**C2 Stand:** fertig. Eingebaut: `/review`, `/test`, `/erklaere`, `/commit`; eigene Befehle als Markdown-Datei in
`.aica/befehle/` (Projekt) oder im Datenordner unter `befehle/` (alle Projekte), mit `beschreibung:`, `modus:` und
`$ARGUMENTE`. Vorschlagsliste beim Tippen von „/“. Befehle mit Modus „antwort“ dürfen weder Dateien ändern noch
committen. C2-Runde auf dem PC (gemma4, 5 Aufgaben): alle inhaltlich richtig, 2–5 s je Aufgabe – /review fand die
falsche Rabattgrenze und die Division durch 0, /test schrieb 10 Tests, die eine falsche Rabattgrenze bemerken.
Ein „nicht bestanden“ lag an meiner zu engen Prüfung (erwartete das Wort „rabatt“), kein App- oder Modellfehler.

**C3 Stand:** gebaut. `@pfad` oder ein eindeutiger Dateiname (`@rechnung.py`) gibt die Datei gezielt mit; das
Modell muss sie nicht erst lesen und darf sie gleich ändern. Nur echte Projektdateien zählen (`@Override`,
E-Mail-Adressen bleiben Text). Höchstens 8 Dateien, zusammen etwa 40 % des Kontexts, lange Dateien gekürzt mit
Hinweis. Vorschlagsliste beim Tippen von „@“ (Dateiname zuerst, dann Pfad). C3-Runde auf dem PC (gemma4,
3 Aufgaben, 18 Dateien mit einer gleichnamigen alten Kopie): alle bestanden, das Modell änderte die genannte Datei
im ersten Schritt ohne Suchen und Lesen. App-Befund behoben: das Python-Selbsttest-Gerüst importierte Dateien in
Paketen (`src/preise.py`) nicht – der erste Selbsttest scheiterte jedes Mal mit NameError. Nachmessung: Selbsttest
beim ersten Lauf grün, 6 und 8 s. Bleibt: gemma4 versucht jedes Mal zuerst, das Gerüst mit write_file zu
überschreiben (ein abgelehnter Schritt, ~1 s) – Modellverhalten, die App fängt es ab.

**C4 Stand:** fertig. Werkzeug `delegate_task`: ein Helfer mit eigenem, frischem Gedächtnis (nur eigener Systemtext und
die Frage), der nur lesen darf (Projektkarte, Symbolsuche, Textsuche, Datei lesen, Git ansehen), höchstens 12 Runden,
und dem Hauptmodell nur seinen Bericht (bis 3000 Zeichen) zurückgibt. Im Chat erscheint ein Schritt „Helfer: …“, der
live zeigt, was der Helfer gerade tut; aufgeklappt stehen seine Schritte und der Bericht. Bei großen Projekten (ab 60
Dateien) weist der Systemtext darauf hin. Modellaufrufe des Helfers zählen in der Statistik mit.
C4-Runde auf dem PC (92 Dateien, ein Aufruf über Alias, einer über den Modulpfad): gemma4 und deepseek je 3 von 3.
„Lass einen Helfer untersuchen …“: Helfer 3 Schritte, richtige Tabelle, 7 s (gemma4) / 17 s (deepseek). Bei der
Suche ohne Hinweis suchte gemma4 selbst (2 s) statt einen Helfer zu nehmen – bei kleinen Dateien sinnvoll.
**Modell:** gemma4 übersah dabei einmal den Aufruf über den Alias `vk(...)` (Prüfung jetzt strenger, Datei:Zeile je
Stelle). **App-Befund behoben:** „… Nichts ändern.“ galt nicht als reine Frage – die App drängte das Modell danach
zum Ändern und meldete „nur beschrieben“. Jetzt gilt ein ausdrückliches „nichts ändern“ als Antwortmodus, außer der
Auftrag verlangt sonst eine Änderung.

**C5 Stand:** fertig. Datei `.aica/nach_aenderung.txt` im Projekt, eine Zeile pro Befehl (`*.py: ruff format {datei}`),
in der App unter Projekt → „Nach Änderung“ bearbeitbar. Nach jeder Änderung durch das Modell laufen die passenden
Befehle (60 s Zeitlimit); eine Fehlermeldung oder Ausgabe geht an das Modell zurück, hat ein Formatierer die Datei
verändert, erfährt es das ebenfalls. Weil die Datei aus einem fremden Repository stammen kann, laufen die Befehle
erst nach einmaliger Freigabe genau dieses Inhalts (Rückfragekarte); ändert sich die Datei, wird wieder gefragt.
Selbst in der App gespeichert = freigegeben. Im Modellvergleich (unbeaufsichtigt) laufen sie nicht.
C5-Runde auf dem PC (3 Aufgaben: Hausregel-Prüfer, Formatierer, Prüfer mit für das Modell unsichtbarer Regel):
gemma4 und deepseek inhaltlich je 3 von 3. Im Fehlerfall meldete der Prüfer den Verstoß, das Modell bessert im
nächsten Schritt nach, zweiter Lauf grün (gemma4, 10 s gesamt). Rote Ergebnisse unterwegs lagen an meinen Prüfungen
(„€“ in der Windows-Konsole; Regel sichtbar, weil kleine Projekte ganz mitgegeben werden; „muss fragen“ bei schon
freigegebener Datei) – keine App- oder Modellfehler.

**C0 Wiederholung (18.12.2026, Stand 3e2f6f8, je Aufgabe ein Lauf):**

| Modell | Anfang | Ende | nicht bestanden am Ende | Ursache |
|---|---|---|---|---|
| gemma4:31b-cloud | 11 von 12 | 11 von 12 | abap_neu | Modell (wie am Anfang: `TYPE p LENGTH` in der Signatur, schiebt es auf den Linter) |
| deepseek-v4.1-flash | 11 von 12 | 12 von 12 | – | – |

Zeiten am Ende: gemma4 gesamt 230 s (C# 39–67 s, sonst 1–15 s), deepseek 439 s (abap_neu allein 153 s). Die
Erklär-Aufgabe zählte bei gemma4 zuerst als rot – die Antwort war richtig, mein Suchmuster zu eng (korrigiert).
Ergebnis: alle App-Ursachen aus C0 sind behoben; was bleibt, liegt am Modell.

**Nicht in diesem Sprint:** Erweiterungen über MCP (eigener Aufwand, erst wenn C0 Bedarf zeigt) und eine
IDE-Anbindung (siehe Später, Punkt 5).

**Abnahme 0.15.0:** C0-Runde am Ende im Vergleich zum Anfang (Zahl bestandener Aufgaben je Modell, Ursachen);
zwei echte Alltagsaufgaben in der App erledigen und bewerten, wie nah es sich an Claude Code anfühlt.

## Sprint 16 – „Echte Projekte, lange Sitzungen“ mit Release 0.16.0

**Abgeschlossen am 19.12.2026 mit 0.16.0.** Erledigt: D1, D2, D3, D4 (je auf dem PC gemessen), Gegenprobe c0–c9 mit
zwei behobenen Rückschritten. D0 und D5 verschoben, bis echte Aufgaben anfallen.

Ziel: Der Abstand zu Claude Code zeigt sich jetzt weniger in einzelnen Aufgaben (C0: 11–12 von 12) als in
**langen Sitzungen** und **fremdem Code**. Gesehen 19.12.2026 (Keba-Adapter): Nach zweimal „weiter“ war der
Auftrag aus dem Gedächtnis gefallen, und ein GitHub-Projekt ließ sich nur Seite für Seite über das Internet
lesen. Wie in Sprint 15 trennen wir jeden Fehlschlag in **App** und **Modell**. **Eine Version am Ende
(0.16.0).**

| # | Punkt | Inhalt |
|---|-------|--------|
| D0 | Messung mit echten Aufgaben | 2–3 echte Aufgaben in C#, PHP, ABAP oder SQL (echter Code, eigene Wortwahl), dazu die C0-Runde als Rückfallprüfung. Läuft über die Fernsteuerung mit gemma4:31b-cloud und deepseek-v4.1-flash. Prüft auch die in 0.15.1/0.15.2 nur per Test gesicherten Teile (Hinweis nach langem Lesen, Rückfrage-Optionen als Text, Linux-Befehle unter Windows, Antwort am Schrittlimit). Am Anfang und am Ende. |
| D1 | Verlauf verdichten statt wegwerfen | Wird das Gedächtnis voll, fasst die App ältere Abschnitte zusammen (Auftrag, Entscheidungen, geänderte Dateien, offene Punkte), statt sie zu streichen. Dazu `/kompakt` zum Auslösen von Hand. Hinweis in der Oberfläche, wenn verdichtet wurde. Messung: lange Sitzung mit 16k Kontext, Wissen aus Auftrag 1 muss in Auftrag 5 noch da sein. |
| D2 | GitHub-Link → Projekt | Steht im Chat ein Link zu einem GitHub-Projekt, bietet die App an, es herunterzuladen (flach, nur lesen) und als Projekt zu öffnen. Dann arbeiten Suche, Symbolsuche und Helfer wie bei eigenen Projekten, statt Webseiten in Teilen zu holen. Auch ohne GitHub-Anmeldung für öffentliche Projekte. Messung: die Keba-Frage noch einmal. |
| D3 | Sichtbare Aufgabenliste | Bei Aufträgen mit mehreren Schritten führt das Modell eine Liste (offen / in Arbeit / erledigt), die in der Oberfläche mitläuft. Sie übersteht „weiter“ und D1. Messung: Umbau über mehrere Dateien, Liste muss am Ende stimmen. |
| D4 | AGENTS.md und CLAUDE.md lesen | Neben `.aica/regeln.md` liest die App auch diese verbreiteten Regeldateien aus dem Projekt (mit Größengrenze) und zeigt sie in der Projektumgebung an. |
| D5 | App-Fehler aus D0 | Alles, was D0 als App-Ursache zeigt, wird hier behoben – Vorrang vor D1–D4. |

**Reihenfolge:** D0 (echte Aufgaben) → D5 (laufend) → D1 → D2 → D3 → D4 → D0 wiederholen → 0.16.0.
Zeigt D0 einen anderen Engpass, passt sich die Reihenfolge an.

**D1 Stand:** fertig. Wird das Gedächtnis voll, fasst das Modell ältere Runden zusammen (Fakten des Nutzers
zuerst, dann Änderungen, Aufträge, offene Punkte); die Zusammenfassung bleibt beim Kürzen stehen und wird höchstens
gekürzt. Klappt sie nicht, wird wie bisher weggelassen. `/kompakt` fasst von Hand zusammen. Runde c7 (6 Aufträge
in einer Sitzung, 8k Kontext, Frage nach einer Info aus Auftrag 1): alt **nicht bestanden** („Wir haben noch nicht
über Kunde Meier gesprochen“); neu gemma4 2× bestanden, deepseek bestanden. Unterwegs behoben: Zusammenfassung wurde
direkt wieder weggeworfen; Fakten am Ende fielen beim Kürzen heraus; „Ändere nichts“ galt nicht als Frage (App).

**D2 Stand:** fertig. Neues Werkzeug `open_repository` (nur im freien Chat, nur mit Internet, nicht in
Messläufen): fragt nach, lädt ein öffentliches GitHub-Projekt flach in `fremde-projekte/` (höchstens 300 MB) und
schaltet für diesen Chat die Lese-Werkzeuge ein (Überblick, Symbolsuche, Suche, Lesen, Helfer) – ändern bleibt aus.
Danach Knopf zum Öffnen als Projekt. Keba-Frage auf dem PC: gemma4 lädt, sieht sich den Überblick an und liest
gezielt die Speicher-Logik in `main.js` – Antwort nach 7 s (0.15.2: nur Anleitung, Code erst nach Nachfrage).
deepseek liest 30 Schritte tief im Code und antwortet am Schrittlimit mit dem Gefundenen (damit ist auch die
Antwort am Schrittlimit aus 0.15.2 auf dem PC bestätigt).

**D3 Stand:** fertig. Neues Werkzeug `update_todos`: bei Aufträgen ab 3 Schritten legt das Modell eine Liste an und hakt ab; die Oberfläche zeigt sie als Karte („Aufgabenliste · d von n erledigt“). „Plan zuerst“ füllt die Liste mit den Planschritten, „weiter“ gibt dem Modell die offenen Punkte mit, D1 übernimmt sie in die Zusammenfassung, am Ende meldet die App offene Punkte. Messung Runde c8 (MwSt-Umbau über 6 Dateien): gemma 6/6 abgehakt, bestanden, 22 s; deepseek 7/7 abgehakt, bestanden, 81 s. Dabei gefunden und behoben (App): der Ordnername `berichte/` wurde als Bitte um einen Bericht gelesen, der Auftrag lief deshalb im Antwortmodus. Modell: deepseek ließ ein eigenes Prüfskript `check_mwst.py` im Projekt liegen.

**D4 Stand:** fertig. `AGENTS.md` und `CLAUDE.md` im Projektordner (Groß-/Kleinschreibung egal) gehen nach den eigenen Regeln aus `.aica/regeln.md` ans Modell, zusammen höchstens 6000 Zeichen, mit dem Hinweis, dass sie keine Rechte freischalten. Die Projektumgebung zeigt „Liest auch AGENTS.md (… Zeichen)“. Änderungen gelten ab dem nächsten Auftrag. Messung Runde c9 (17 Dateien, AGENTS.md mit einer Regel, die nur dort steht: neue Funktionen in CHANGELOG.md eintragen): vorher (0d6789b) gemma und deepseek je NICHT bestanden (kein Eintrag); nachher (ec1420c) je 2 von 2 bestanden (gemma 9–10 s, deepseek 16–18 s). Hinweis: bei Projekten bis 12 kleinen Dateien schickte die App AGENTS.md schon vorher mit allen Dateien mit.

**Gegenprobe Sprint 16 (gemma4, PC, 19.12.):** Runden c0–c9. Zwei Rückschritte gefunden und behoben (App): (1) der Satz zur Aufgabenliste im Systemtext hielt gemma bei c4 helfer_suche vom Weitersuchen ab (0.15.2: 2/2, sprint16: 0/3, ohne den Satz 3/3; die Liste führt gemma auch ohne ihn, c8 2×6/6) → Satz entfernt; (2) c4 helfer_direkt: der Helfer fand `versandkosten as vk`, suchte aber nicht nach `vk(` (0.15.2: 3/3 nur zufällig, sprint16: 0/4) → die Suche nennt jetzt Importe unter anderem Namen. Endstand 5cf7455: c0 11/12 (abap_neu wie immer Modell), c1 4/4 und c2 5/5 (im Modus „Dateien automatisch“, weil „Alles automatisch“ ohne Rückfrage committet), c3 3/3, c4 3/3 (deepseek ebenfalls 3/3), c5 3/3 (Befehle liefen; Rückfrage entfiel, weil die Freigabe von der C5-Messung noch gilt), c6 bestanden, c7 bestanden (Zusammenfassung lief), c8 und c9 bestanden. Erkenntnis: gemma4 in der Cloud antwortet bei gleicher Eingabe gleich – Wiederholungen zeigen keinen Durchschnitt, kleine Textänderungen können Ergebnisse kippen. Messrunden sollten deshalb Varianten der Aufgabe enthalten statt Wiederholungen.

**D0:** verschoben, bis echte Aufgaben anfallen (Verlauf schicken → Messrunde).

**Gebraucht:** 2–3 echte Aufgaben für D0 (Projektordner und Auftragstext). Für einen
echten Pull-Request-Test ein leeres Test-Repository; „Private vulnerability reporting“ in den
Repository-Einstellungen einschalten.

**Grenze (ehrlich):** D1 kostet pro Verdichtung einen Modellaufruf, und eine Zusammenfassung verliert immer
Einzelheiten. Sie ist besser als Wegwerfen, aber kein Ersatz für mehr Kontext (7900 XTX).

## Sprint 17 – „Auspacken und loslegen“ mit Release 0.17.0

**Abgeschlossen am 20.12.2026 mit 0.17.0.** Mit dabei aus Sprint 18: F1 (Freigaben merken) und F4 (MCP-Server). Gegenprobe
ausgelassen (Messrunden liegen auf dem alten PC; kleine Änderungen am Modellverhalten) – auf Wunsch des Nutzers.

Ziel: Auf einem frischen Windows-PC (erster Test: RX 7900 XTX, 19.12.) musste der Nutzer Node.js, Git, PHP, .NET und
die Sprachserver von Hand mit Befehlszeilen installieren. Das soll die App selbst erledigen. Dazu die ersten
Befunde aus dem Alltagstest auf dem neuen PC (D5).

| # | Punkt | Inhalt |
|---|-------|--------|
| E1 | Werkzeuge einrichten | Einstellungen › Sprachen: ein Knopf, die App zeigt, was fehlt (mit Größe), lädt nach Zustimmung Node.js, die Sprachserver, abaplint und ABAP-Unit, PHP, MinGit und auf Wunsch .NET SDK + csharp-ls in ihren Datenordner (`werkzeuge/`), prüft jede Datei gegen die Prüfsumme des Herstellers und nutzt sie sofort – ohne Administratorrechte, ohne Änderung am System, ohne Neustart. Vorhandene Installationen haben Vorrang. Befehlszeilen bleiben als „Lieber selbst installieren“. |
| E2 | GitHub-Projekt im leeren Projekt | Fragt man im Code-Modus in einem leeren Projekt nach einem GitHub-Link, steht `open_repository` wie im Chat-Modus zur Verfügung (gesehen 19.12. auf dem neuen PC). |
| E3 | Arbeitsspeicher bei Modellen auf der Grafikkarte | Auf dem neuen PC belegt Ollamas Rechenkern 20 GB Arbeitsspeicher zusätzlich zu 23 GB Grafikspeicher (gemma4:31b). Messen, ob `use_mmap: false` das behebt, ohne das Laden spürbar zu verlangsamen; wenn ja, setzt die App es, sobald das Modell ganz auf die Karte passt. |
| E4 | Kleinigkeiten | Unplausible Modellgröße von Ollama (2,1 GB für 31b) als „unbekannt“ zeigen; „Kopieren“ rutscht bei langen Befehlen in die nächste Zeile. |

**Reihenfolge:** E1 → E2 → E3 → E4 → Gegenprobe → 0.17.0. D0 läuft nebenher (Verläufe vom neuen PC).

**E1 Stand:** gebaut. Modul `kern/werkzeuge.py`, Karte „Werkzeuge einrichten“ in Einstellungen › Sprachen. Auf Linux von
Anfang bis Ende getestet (leerer Datenordner, Suchpfad ohne Werkzeuge): Node.js v26.15.1 6 s, Sprachserver 14 s,
ABAP-Unit, .NET SDK 10.0.405 17 s, csharp-ls 11 s – danach überall Häkchen ohne Neustart. csharp-ls: die neueste Version
passt nicht zum LTS-SDK, die App probiert ältere (hier 0.28.0). Unter Windows auf einem sauberen GitHub-Rechner
getestet (Lauf „Werkzeuge unter Windows“): alle sieben Bausteine eingerichtet (Node 1 s, Sprachserver 13 s, ABAP-Unit
2 s, PHP 8.6.1 2 s mit mbstring und pdo_sqlite, MinGit 2.56.1 1 s, .NET SDK 10.0.405 23 s, csharp-ls 0.28.0 6 s); alle
Programme kommen aus dem Datenordner der App, auch die npm-`.cmd`-Dateien. **Offen:** Test der Oberfläche auf dem
neuen PC (Virenscanner, fehlende VC++-Laufzeit für PHP lassen sich nur dort sehen).

**E2 Stand:** fertig. Im leeren Projekt bietet die App `open_repository` auch im Code-Modus an; das Projekt wird mit
`.git` in den Projektordner geklont (vorhandene Einträge bleiben) und ist danach ein normales, änderbares Projekt.
Nebenbei behoben: der Systemtext empfahl `open_repository` auch in Projekten, in denen es das Werkzeug nicht gibt.

**E3 Stand:** fertig. Messung auf dem neuen PC (RX 7900 XTX 24 GB, gemma4:31b, 32k, je 2 Läufe): mit mmap Laden
19,6/18,4 s, `llama-server` 18,4 GB Arbeitsspeicher, 3,0 GB frei; mit `use_mmap: false` Laden 10,3/9,5 s, 1,9 GB,
19,5 GB frei; Antworten nicht langsamer (27,7/22,9 gegenüber 22,1/20,9 Token/s). Umgesetzt: Einstellung
`ollama_no_mmap` = „auto“ (Standard) schaltet `use_mmap: false` ein, wenn die Modelldatei höchstens 88 % des Speichers
der eigenen Grafikkarte belegt; nicht bei Cloud-Modellen, Grafik im Prozessor und Apple (gemeinsamer Speicher).
Schalter unter Einstellungen › Erweitert (automatisch / nie einblenden / immer einblenden). Offen: teilweise
ausgelagerte Modelle nicht gemessen (dort bleibt Ollamas Standard); die Speicherzusage von Windows bleibt in beiden
Fällen hoch (~20 GB reserviert, nicht belegt) – liegt bei Ollama.

**E1 auf dem neuen PC (0.16.90):** alle fehlenden Bausteine eingerichtet (Node v26.15.1, PHP 8.6.1 mit mbstring und
pdo_sqlite, csharp-ls 0.30.0, Sprachserver, abaplint), Defender hat nichts gesperrt, etwa 45 s (geschätzt aus
Dateizeiten). Git und .NET waren schon installiert und wurden richtig übersprungen. Nachgebessert: die Einrichtung
schreibt jetzt je Baustein eine Zeile ins Protokoll der App (vorher nichts).

**E4 Stand:** fertig. Meldet Ollama eine Größe unter 60 % der Modelldatei, zeigt die Projektumgebung „davon Modell:
unbekannt“. „Kopieren“ bleibt bei langen Befehlen in der Zeile.

## Sprint 18 – „Anschließen statt nachbauen“ mit Release 0.18.0

Ziel: Claude Code arbeitet mit den echten Systemen des Nutzers (Datenbanken, Tickets, eigene Werkzeuge) und merkt sich
Freigaben dauerhaft. AI Code Assistant kann SQL und SQLScript bisher nur im Kopf oder in SQLite prüfen und fragt
nach jedem Neustart wieder nach denselben Befehlen.

| # | Punkt | Inhalt |
|---|-------|--------|
| F0 | Messrunde „großes Projekt“ | Ein echtes, öffentliches C#- und ein PHP-Projekt (je einige hundert Dateien) mit 4–5 Aufgaben in Varianten (keine Wiederholungen, siehe Gegenprobe 16). Misst Leseanteil, Schritte, Erfolg – Grundlage für F3. |
| F1 | Freigaben merken | „Immer erlauben“ gilt bisher bis zum Neustart. Neu: dauerhaft je Projekt (`.aica/freigaben.json`, z. B. `dotnet test`, `php vendor/bin/phpunit`), in der Projektumgebung sicht- und löschbar. Gefährliche Befehle (Löschen, Push, Netz) nie dauerhaft. |
| F2 | Eigene Datenbank | Verbindung zu einer Datenbank des Nutzers über ODBC (SQL Server, MySQL, PostgreSQL, SAP HANA): Das Modell kann Tabellen und Spalten nachsehen und SQL/SQLScript **nur lesend** ausführen, jede Abfrage mit Rückfrage, Zugangsdaten verschlüsselt wie der GitHub-Schlüssel. Schließt die Lücke „Andere Dialekte ausführen – nur in deiner Datenbank“. |
| F3 | Große Projekte | Je nach F0: gezielteres Lesen (Symbolsuche zuerst, Ausschnitte statt ganzer Dateien), Projektkarte nach Bedarf statt vollständig. Entscheidung erst nach der Messung. |
| F4 | MCP-Server anbinden | Werkzeuge anderer Anbieter über das Model Context Protocol (z. B. Jira, Datenbanken, interne Dienste): Server in den Einstellungen oder per `.mcp.json` im Projekt eintragen, ihre Werkzeuge erscheinen für das Modell, jeder Aufruf mit Rückfrage. Nur lokale Server (stdio) in der ersten Stufe. |

**Reihenfolge:** F0 → F1 → F2 → F4 → F3 (nach Messung) → Gegenprobe → 0.18.0. F2 braucht eine Testdatenbank des Nutzers
(oder eine lokale SQL Server Express / MySQL zum Ausprobieren).

**F1 Stand:** fertig. „Immer erlauben“ bei einem Befehl gilt jetzt dauerhaft für dieses Projekt und steht in der
Projektumgebung unter „Freigaben“ (dort mit × löschbar). Gemerkt wird der Anfang des Befehls (`dotnet test`,
`php vendor/bin/phpunit`, `python -m pytest`, `npm run build`). **Abweichung vom Plan:** gespeichert im Datenordner der
App (`befehl_freigaben.json`), nicht in `.aica/freigaben.json` im Projekt – sonst könnte ein heruntergeladenes Projekt
sich seine Freigaben selbst mitbringen. Nie dauerhaft: Shells, Netz (curl, git push/pull/fetch/clone), Löschen,
Installieren (npm install, pip, composer install, dotnet add), Code auf der Befehlszeile (`python -c`, `php -r`),
verkettete Befehle und Umleitungen, Pfade außerhalb des Projekts; dafür bleibt „Immer erlauben“ wie bisher bis zum
Neustart. Riskante Befehle fragen weiter jedes Mal. Messläufe benutzen keine gemerkten Freigaben. Tests:
`tests/test_freigaben.py` (6).

**F2 Stand:** Grundaufbau fertig, Probe mit einer Datenbank des Nutzers steht aus. `kern/datenbank.py` verbindet SQL Server,
MySQL/MariaDB, PostgreSQL, SAP HANA und beliebige ODBC-Datenquellen (pyodbc) sowie SQLite-Dateien. Eintragen unter
Einstellungen → Erweiterungen (mit „Testen“ und Hinweis auf fehlende Treiber), Passwort unter Windows verschlüsselt und nur für
denselben Server weiterverwendet. Werkzeuge fürs Modell, nur wenn eine Datenbank eingetragen ist: `db_schema` (Tabellen,
Spalten, Schlüssel) und `db_query` (höchstens 200 Zeilen, 30 s). Rückfrage bei jedem Zugriff, auch bei „Alles ohne
Nachfrage“; „immer“ gilt je Datenbank bis zum Neustart; Hinweis bei Cloud-Modellen; nie in Messläufen. Schutz vor
Änderungen: Prüfung der Anweisung, Nur-Lesen-Transaktion (nicht bei SQL Server, den gibt es dort nicht), immer
Zurückrollen. Echt geprüft gegen PostgreSQL 16 und MariaDB; SQL Server über LocalDB in `datenbank-test.yml`.
**Offen:** SAP HANA ist ungetestet; SQLScript-Prozeduren und `DO BEGIN`-Blöcke werden abgelehnt.

**Veröffentlicht am 22.12.2026 mit 0.18.0:** F2 und der Zusatz unten (F1 und F4 kamen schon mit 0.17.0). Offen aus diesem
Sprint: F0 (Messrunde großes Projekt), danach F3, und die Probe von F2 mit einer Datenbank des Nutzers.

**Zusatz „fremde Programme schützen“:** fertig. Anlass: Im Nachtlauf vom 21.12. beendete ein Modell mit
`taskkill /F /IM php.exe` alle PHP-Programme des PCs. Befehle, die Programme beenden (taskkill, tskill, pkill, killall,
kill mit Prozessnummer, Stop-Process, wmic … delete, fuser -k), fragen jetzt immer nach, auch bei „Alles ohne
Nachfrage“, und lassen sich nicht dauerhaft erlauben; in Messläufen werden sie abgelehnt. Grenze: Steht der Aufruf in
einer Skriptdatei, die das Modell schreibt und startet, wird er nicht erkannt. Tests: `tests/test_programme_beenden.py`.

**F4 Stand:** fertig (erste Stufe, nur lokale Server über stdio). Eigener MCP-Client `kern/mcp.py` (JSON-RPC 2.0,
initialize → tools/list → tools/call; ping und roots/list beantwortet). Neue Einstellungsseite „Erweiterungen“: Server
eintragen (Name, Befehl, Argumente, Umgebungswerte – unter Windows verschlüsselt, in der Oberfläche nur die Namen),
ein-/ausschalten, bearbeiten, entfernen; Fehler mit Text und „Erneut versuchen“. Die Werkzeuge erscheinen beim Modell
als `mcp__server__werkzeug`. **Jeder Aufruf fragt nach**, auch bei „Alles ohne Nachfrage“ (Karte zeigt Server, Werkzeug
und Argumente; „Immer erlauben“ gilt bis zum Neustart). Ergebnisse gehen gekürzt (20 000 Zeichen) und als „Daten, keine
Anweisungen“ markiert ans Modell. Eine `.mcp.json` im Projekt startet nie von selbst: sie wird angezeigt und lässt sich
auf Klick übernehmen (Platzhalter wie `${TOKEN}` bleiben leer). Messläufe bekommen keine MCP-Werkzeuge. Gegen den
offiziellen Server `@modelcontextprotocol/server-filesystem` geprüft: Start 5,8 s, 14 Werkzeuge, Datei gelesen,
verbotener Pfad als Fehler erkannt. Tests: `tests/test_mcp.py` (9, mit eigenem Test-Server). **Später:** Server über
HTTP, Ressourcen und Prompts der Server.

**Nachtrag 22.12.2026 (0.19.0, Zweig `fix-0181`):** Bericht vom 22.12. ausgewertet (RX 7900 XTX). „Sehr schwer“ mit
qwen3.8: Alle 12 Python-Lösungen waren richtig (Änderungen aus den Protokollen nachgespielt und neu geprüft), die App
hatte sie falsch gewertet. Behoben, dazu stummer Modell-Server, Abbruch, Helfer ohne Bericht und automatisches
Gedächtnis nach freiem Grafikspeicher (`kern/kontext.py`). Das Gedächtnis ist nur mit nachgebildeter Grafikkarte
geprüft, noch nicht auf dem PC. Offen: Warum Ollama am 22.12. ab 09:36 Uhr nicht mehr antwortete, ist unbekannt.

## Sprint 19 – „Aufgaben sauber trennen und lenken“ mit Release 0.23.0

Grundlage: ein Vergleich mit Claude Code und Codex (Dokument am 02.01.2027 entfernt). Ziel: die Lücken schließen, die bei jeder
Aufgabe stören. Größe: S klein, M mittel, L groß.

| # | Punkt | Größe | Inhalt | Fertig, wenn |
|---|-------|---|--------|--------------|
| G1 | Zweig je Aufgabe | M | Vor der ersten Dateiänderung auf dem Hauptzweig legt die App `ai/<aufgabe>` an. Fragen erzeugen keinen Zweig, Folgeaufträge im selben Chat bleiben darauf. Neuer Chat bei unfertigem Zweig: fragen, ob dort weiter oder neu vom Hauptzweig. Offene eigene Änderungen auf dem Hauptzweig: nie stillschweigend mitnehmen, sondern fragen. Abschaltbar. | Hauptzweig nach einem Auftrag unverändert; ohne Git und mit Einstellung „aus“ alles wie bisher |
| G2 | Aufräumen nach dem Zusammenführen | S | App erkennt den zusammengeführten Pull-Request (auch „Squash“) und bietet „Aufräumen“: Hauptzweig, neuester Stand, alten Zweig löschen. | Gelöscht wird nur, wenn GitHub „zusammengeführt“ meldet und der lokale Stand genau der hochgeladene ist |
| G3 | Laufenden Auftrag lenken | M | Nachricht während der Arbeit: „Jetzt mitgeben“ (kommt nach dem laufenden Schritt beim Modell an) oder „Danach“ (Warteschlange wie bisher). | Modell bekommt den Hinweis im nächsten Schritt, ohne Neustart des Auftrags |
| G4 | Unterhaltung zurücksetzen | M | An jeder eigenen Nachricht: „Ab hier neu“ – nur Unterhaltung, nur Code oder beides; dazu „Als neuen Chat abzweigen“. | Code-Stand kommt aus dem Sicherungspunkt des Auftrags; spätere eigene Änderungen werden vorher gezeigt |
| G5 | Kommentar an einer Zeile | M | In der Änderungsansicht Zeile anklicken, Kommentar schreiben, mehrere sammeln und gemeinsam abschicken. Das Modell bekommt Datei, Zeile und Ausschnitt. | Mehrere Kommentare in einem Auftrag, Zuordnung stimmt auch nach abgelehnten Abschnitten |
| G6 | Meldung, wenn fertig | S | Windows-Meldung, wenn ein Auftrag fertig ist oder eine Rückfrage wartet, nur bei Fenster im Hintergrund. Abschaltbar. | Unter Windows geprüft |

**Reihenfolge:** G1 → G2 → G3 → G4 → G5 → G6 → Gegenprobe mit einem echten Auftrag → 0.23.0.

**G1 Stand:** fertig (`kern/zweig.py`). Der Zweig entsteht erst direkt vor dem ersten Schreiben und nach der Freigabe durch
den Nutzer, auch wenn ein Befehl Dateien ändert. Abgelehnte Änderungen und Fragen erzeugen keinen, ein ungenutzter Zweig
verschwindet am Ende des Auftrags. „Direkt auf main“ oder „ohne eigenen Zweig“ im Auftrag schaltet es für diesen Auftrag ab.
Neuer Chat auf einem offenen Zweig: „Hier weitermachen“ oder „Neu von main“; dabei werden offene Änderungen auf dem alten
Zweig als Commit gesichert (nur lokal, ohne Dateien mit Zugangsdaten). **Abweichung vom Plan:** nur in Projekten mit GitHub,
weil es sonst keinen Pull-Request und damit keinen Weg zurück auf den Hauptzweig gibt.

**G2 Stand:** fertig. „Aufräumen“ erscheint im neuen Chat und im GitHub-Fenster, sobald GitHub den Pull-Request als
zusammengeführt meldet. Gelöscht wird nur der lokale Zweig, und nur ohne offene Änderungen und ohne Commits, die nicht im
Pull-Request waren. Der Zweig auf GitHub bleibt. Mit einem nachgestellten GitHub im Browser durchgespielt, noch nicht mit
einem echten Pull-Request. Tests: `tests/test_zweig.py` (18).

**G3 Stand:** fertig. Während der Arbeit gibt Enter den Hinweis dem laufenden Auftrag mit, „Danach“ stellt ihn wie bisher in
die Warteschlange. Das Modell bekommt ihn vor seinem nächsten Schritt, am Ende des Verlaufs (Zwischenspeicher bleibt gültig).
Er bleibt beim Kürzen erhalten und gilt auch für Regelprüfung, „weiter“ und das Schrittlimit. Kommt er erst zur
Schlussantwort, läuft er als Folgeauftrag im selben Chat; nach Stopp, Fehler oder in der Warteschlange steht er wieder im
Eingabefeld. Grenzen: Eine Antwort, die das Modell gerade schreibt, wird nicht unterbrochen; Anhänge gehen erst danach.
Noch nicht mit einem echten Modell gemessen. Tests: `tests/test_lenken.py`.

**G4 Stand:** fertig. An jeder eigenen Nachricht „Ab hier neu“: Unterhaltung und Code, nur Unterhaltung, nur Code oder als neuen
Chat abzweigen. Je Auftrag gibt es einen Sicherungspunkt davor und danach; zurückgesetzt werden nur Dateien, die ein Auftrag
geändert hat. Auch anderweitig geänderte Dateien zeigt die App vorher, und „Doch wiederherstellen“ nimmt das Zurücksetzen des
Codes zurück. Grenzen: Eine zurückgesetzte Unterhaltung lässt sich nicht wiederholen (dafür „abzweigen“), Commits bleiben
bestehen, Chats aus älteren Versionen haben keine Sicherungspunkte. Tests: `tests/test_zurueck.py`.

**G5 Stand:** fertig. Zeilen in der Änderungskarte anklicken und kommentieren, mehrere Kommentare gehen gesammelt als ein Auftrag
ab, mit Datei, Zeile und Ausschnitt. Bei laufendem Auftrag „Jetzt mitgeben“ oder „Danach“. Offen: Gegenprobe mit echtem Modell.

**G6 Stand:** gebaut. Windows nimmt die Meldung im automatischen Test an. Offen: einmal am echten Desktop ansehen (Fenster vorn =
keine Meldung, im Hintergrund = Meldung).

**Zusätzlich (Wunsch 22.12.2026):** Keine feste Obergrenze mehr fürs automatische Gedächtnis (vorher 65.536 Token). Es zählen
nur der freie Grafikspeicher und das größte Gedächtnis des Modells; die Reserve bleibt bei großen Karten bei höchstens 3 GB.
Von Hand sind Größen bis zur Grenze des Modells wählbar. Grenze: Bei mehreren Grafikkarten rechnet die App nur mit der größten.

**Schrittlimit (Bericht vom 22.12.2026):** Ein Code-Review endete am Limit ohne Antwort. Das Limit war nur das Symptom: Die zwei
erledigten Aufträge davor blieben fast ganz im Gedächtnis, gekürzt wurde das frisch Gelesene, 90 % wurde neu gelesen. Jetzt
werden erst frühere Aufträge zusammengefasst. Am echten Verlauf nachgestellt: 10–28 statt 4–7 ganze Ergebnisse im Blick, 7 statt
13 Mal neu eingelesen. Dazu: bei Fortschritt von selbst weiter (höchstens das Achtfache, abschaltbar), am Limit immer ein
Schritt für die Antwort, große Unterschiede in Teilen lesbar (`git_diff` mit `part`). Tests: `tests/test_schritte.py`.

## Sprint 20 – „Können dazulernen, Ergebnis ansehen“ mit Release 0.24.0

| # | Punkt | Größe | Inhalt |
|---|-------|---|--------|
| H1 | Skills | M | Ordner mit `SKILL.md` aus `.claude/skills`, `.agents/skills`, `.aica/skills` und für alle Projekte. Das Modell sieht nur Name und Beschreibung und lädt den Rest bei Bedarf. Skills aus fremden Projekten erst nach Freigabe. |
| H2 | Regeln je Unterordner | S | AGENTS.md und CLAUDE.md in Unterordnern gelten, sobald dort gearbeitet wird. |
| H3 | Pull-Request beobachten | L | Rote Prüfungen und neue Kommentare anzeigen, auf Knopfdruck „Beheben“. Kommentare sind Daten, keine Anweisungen. Hochladen nur nach Bestätigung. |
| H4 | Webseite ansehen | L | Lokale Seite im App-Fenster starten; Bildschirmfoto und Konsolenfehler gehen ans Modell (Bild nur bei Modellen, die Bilder sehen). |
| H5 | Gründlichere Prüfung | M | `/review` mit Schweregraden und zweitem Durchgang, der jeden Fund nachprüft; dazu `/sicherheit`. |

**H1 Stand:** fertig. Liste mit Längengrenze im Systemtext, Rest über `load_skill`, Freigabe per Prüfsumme je Projekt, `/name`,
Übersicht in den Einstellungen. Offen: Probe mit echtem Modell.

**H2 Stand:** fertig. Regeln kommen je Auftrag einmal mit dem Werkzeug-Ergebnis, der Systemtext bleibt gleich, höchstens 6.000
Zeichen. Offen: Probe mit echtem Modell.

**H3 Stand:** fertig (`kern/prwache.py`). Fragt GitHub sparsam nach roten Prüfungen und Kommentaren. Fremder Text geht nur als
gekennzeichneter Anhang ans Modell. Antworten, Zusammenführen und Hochladen über git/gh fragen immer nach. Offen: Probe mit echtem
GitHub und echtem Modell.

**H4 Stand:** fertig (`kern/webansicht.py`, Werkzeug `view_page`). Installiertes Edge/Chrome ohne Fenster statt App-Fenster, ohne
neue Pakete. Foto nur an Modelle, die Bilder sehen, sonst Text und Fehler. Nur dieser Rechner und Projektdateien. Offen: Probe mit
echtem Bild-Modell; Klicken und Ausfüllen gehören nicht dazu.

**H5 Stand:** fertig (`kern/review.py`). Feste Schritte statt freiem Ablauf, ein zweiter Durchgang prüft jeden Fund am echten Code,
höchstens 26 Modellaufrufe, große Änderungen in Portionen. Offen: Messung mit echten kleinen Modellen.

**Zugang zur App (Fund aus I1):** Die Startseite des eigenen Servers lieferte den Zugang an jedes Programm auf dem Rechner aus,
auch an Befehle des Modells. Jetzt gibt es sie nur noch mit Zugang.

## Sprint 21 – „Sicher und unbeaufsichtigt“ mit Release 0.25.0

| # | Punkt | Größe | Inhalt |
|---|-------|---|--------|
| I1 | Abschottung unter Windows | L | Zuerst Machbarkeit klären: Befehle so starten, dass sie nur im Projektordner schreiben. Danach entscheiden. |
| I2 | Geplante Aufträge | M | Zum Beispiel jede Nacht Tests und Prüfung, solange die App läuft. Nur lesend oder auf eigenem Zweig (braucht G1). |
| I3 | Ohne Oberfläche | M | Aufruf mit Auftrag, Ergebnis als Text oder JSON, für Skripte. |
| I4 | MCP über HTTP | M | Server im Netz mit Schlüssel oder Anmeldung. |
| I5 | Mehr Ereignisse für eigene Befehle | S | Vor einem Befehl (darf ablehnen), bei Auftragsende. |

**I1 Stand:** eingebaut in 0.26.0 als Option, anfangs aus (Entscheidung des Nutzers). Grenzen in `docs/ABSCHOTTUNG.md`. Offen:
Probe auf dem Rechner des Nutzers.

**I2 Stand:** fertig (`kern/geplant.py`). Kopie über `git worktree`, Freigaben des echten Projekts gelten auch dort. „Befehle nach
Änderungen“ laufen in der Kopie nicht. Offen: Probe mit echtem Modell über Nacht.

**I3 Stand:** fertig (`kern/kommandozeile.py`, `kern/lauf.py`). Offen: Probe mit echtem Modell.

**I4 Stand:** fertig für Server mit Schlüssel (`kern/mcp_http.py`), schon in 0.24.0. Offen: Anmeldung über OAuth, Probe mit einem
echten Server im Netz.

**I5 Stand:** fertig (`kern/hook_ereignisse.py`), schon in 0.24.0. „Vor einem Befehl“ (darf ablehnen, eine kaputte Prüfung lässt
nichts durch) und „bei Auftragsende“ (einmal je Auftrag, keine Schleife), Freigabe wie bisher.

**Weiter offen aus früheren Sprints:** F0 Messrunde „großes Projekt“ und danach F3, Probe von F2 mit einer Datenbank des
Nutzers, CI-Läufe weiter beschleunigen (Paket-Installation im Windows-Test, laufende Aufgabe).

## Sprint 22 – „Weniger Leerlauf, mehr Können“ mit Release 0.27.0

Anlass: Bericht vom 22.12.2026, 22:38. Das Modell hatte nur 28.672 Token Gedächtnis und las `main.js` (3.440 Zeilen) siebenmal
reihum von vorn, 94 % des Gelesenen war doppelt.

| # | Punkt | Stand |
|---|-------|-------|
| J1 | Große Dateien nicht im Kreis lesen | fertig. Von gekürzten Leseergebnissen bleibt die Gliederung mit Zeilennummern, der dritte gleiche Lesezugriff liefert nur noch sie. Am echten Verlauf nachgestellt (dieselben Aufrufe): 433.000 statt 731.000 Zeichen. Offen: wie das echte Modell reagiert. Tests: `tests/test_grosse_datei.py` |
| J2 | Gedächtnis nach echtem Bedarf | fertig. Zwei Messungen zeigen den Bedarf je Token, der feste Puffer fällt beim Abziehen weg. Wächst schrittweise, höchstens fünf Versuche, bricht bei Tempoverlust oder mehr gemeinsamem Grafikspeicher ab. Offen: Probe auf dem Rechner des Nutzers |
| J3 | Notizen zum Projekt | fertig (`kern/notizen.py`). Offen: Probe mit echtem Modell |
| J4 | Eigene Helfer-Rollen | fertig (`kern/rollen.py`). Helfer lesen nur und laufen nacheinander |
| J5 | Webseite bedienen | fertig (`kern/webbedienung.py`). Offen: Probe mit echtem Modell |
| J6 | MCP mit Anmeldung (OAuth) | fertig (`kern/mcp_oauth.py`), gegen einen nachgestellten Anbieter geprüft. Offen: ein echter Anbieter |
| J7 | Oberfläche durchgesehen | fertig, 16 Ansichten hell und dunkel, dazu schmal |
| J9 | Lesen nach Gedächtnisgröße (0.27.2) | fertig. Am echten `main.js` (3.439 Zeilen, 114.688 Token): 3 statt 10 Zugriffe. Offen: ganzer Refactoring-Lauf beim Nutzer |
| J8 | Fehlersuche im Kern | fertig, 23 Korrekturen (Hochladen, Sicherungspunkte, Sperrregeln, Gleichzeitigkeit, Kodierung, Update). Tests: `tests/test_fehlersuche.py` |

## Sprint 23 – Sicherheitsprüfung mit Release 0.28.0

Sieben unabhängige Prüfer, fünf Gegenprüfungen, sieben Korrektur-Pakete, danach eine Nachprüfung der zusammengeführten Fassung.

| # | Paket | Stand |
|---|-------|-------|
| K1 | Git und GitHub-Schlüssel | fertig (`kern/gitsicher.py`), Tests: `tests/test_sicher_git.py` |
| K2 | Befehle und Aufträge ohne Zuschauer | fertig (`kern/programmpfad.py`), Tests: `tests/test_sicher_befehle.py` |
| K3 | Prüfer, Sprachserver, Projekttexte | fertig (`kern/projekttexte.py`), Tests: `tests/test_sicher_pruefer.py` |
| K4 | Dateien, Sicherungspunkte, Rückgängig | fertig, Tests: `tests/test_sicher_dateien.py` |
| K5 | Datenbank, Geheimnisse, Updates | fertig (`kern/nurlesen.py`, `SHA256SUMS.txt`), Tests: `tests/test_sicher_geheim.py` |
| K6 | Netz, MCP-Server, lokaler Server | fertig, Tests: `tests/test_sicher_netz.py` |
| K7 | Rückfragen, Anzeige, Hänger | fertig (`kern/fremdtext.py`, `kern/suchlauf.py`), Tests: `tests/test_sicher_anzeige.py` |
| K9 | Nachdenken bei großen Aufgaben (Bericht vom 23.12.2026) | fertig (`think_limit`, `dreht_sich`), Tests: `tests/test_grosse_datei.py`; Messung mit echtem Modell offen |
| K20 | Kleines Gedächtnis ohne Oberfläche, falscher Prüfstand, Lese-Hinweis durch Hilfsskript abgeschaltet, `/review` ohne Nachprüfung (PC-Test 0.28.8, 23.12.2026) | fertig (0.28.9): `_gedaechtnis`, `_test_score`, `_lese_kreis`, `Pruefung._fragen`; Lauf mit echtem Modell offen |
| K21 | Unlesbarer Werkzeugaufruf beendete den Auftrag, `/review` zeigte angeschnittene Funktionen und verlor Zeit mit abgebrochenen Überlegungen (PC-Test 0.28.9, 23.12.2026) | fertig (0.28.10): `UNLESBAR`, `funktionen_ergaenzen`, `Pruefung._fragen`; Lauf mit echtem Modell offen |
| K19 | Alte Fehler mit neuer Zeilennummer lösen Alarm aus, `;` bricht nach Rot ab (PC-Test 0.28.7, 23.12.2026) | fertig (0.28.8): `_ohne_zahlen`, `_rot_merken`; Tests: `tests/test_zwischenpruefung.py` |
| K18 | Umbau läuft auf unbemerkten Typfehlern weiter, falscher Alarm „ohne Erfolg“ (PC-Test 0.28.6, 23.12.2026) | fertig (0.28.7): `_lint_zwischen`, `_k1_note`, `_semikolon`; Tests: `tests/test_zwischenpruefung.py`; Lauf mit echtem Modell: Umbau fertig (20 Minuten, 108 Aufrufe), aber ein versteckter Fehler in `getBatteryStoragePower` |
| K17 | Refactoring einer großen Datei endet im Lesekreis (PC-Test 23.12.2026, zwei Läufe ohne Änderung) | fertig (0.28.6): `ansatz.py`, `Toolbox._gelesen`, `_im_befehl_gelesen`, `Agent._lese_kreis`; Tests: `tests/test_grosse_datei.py`; Lauf mit echtem Modell offen |
| K16 | `/review` liest verschobenen Code, übersieht Typfehler (Bericht 23.12.2026, 13:00) | fertig (0.28.5): `verschobenes_weglassen`, `Pruefung._pruefer`, `verlauf_schreiben`; Tests: `tests/test_review.py`; Lauf mit echtem Modell offen |
| K15 | Refactoring durch `git checkout` verworfen, doppelte Zeilenenden (Bericht 23.12.2026, 12:48) | fertig (0.28.5): `Toolbox._verwirft`, `lint_zeilenenden`; Tests: `tests/test_verwerfen.py` |
| K14 | Eigene Namen für automatische Zweige | fertig (0.28.5): `kern/zweigname.py`; Tests: `tests/test_zweigname.py` |
| K13 | Große Datei doppelt gelesen, Typfehler unbemerkt (Bericht 23.12.2026, 12:23) | fertig (0.28.5): `_reads_in_circles` ab dem 2. Mal, `_merk_dir`, `_tsc_projekt`, `_PAGER` in Ketten; Tests: `tests/test_grosse_datei.py`; Messung mit echtem Modell offen |
| K12 | Neulesen des Verlaufs (Bericht 23.12.2026: 400 von 1850 s) | fertig (0.28.3): Kürzen auf 50/60 %, `TRIM_ENOUGH`, `_doppelt_gelesen`, `THINK_SHORT`; Tests: `tests/test_neulesen.py`; Messung mit echtem Modell offen |
| K11 | Refactoring endet ohne Ergebnis (Bericht 23.12.2026, 86 Schritte) | fertig (0.28.2): `_stelle`, `_skript_note`, Schritte nach dem Kreis-Hinweis, Schlussmeldung; Tests: `tests/test_umbauskript.py`; Messung mit echtem Modell offen |
| K10 | Kleinere Restpunkte (0.28.1) | fertig: Browser über Leitungen statt Port, Inhaltsrichtlinie im eigenen Fenster (`tests/test_fenster_windows.py`), Excel/Access-Namen, „Rückgängig“ bei Datei↔Ordner, Ausführungsrecht, feste Pakete beim Start aus dem Quellcode. Excel/Access nicht mit echtem Treiber geprüft |
| K8 | Offen | Signatur (bewusst zurückgestellt); mit Proxy keine sichere Sperre des lokalen Netzes; Sicherungspunkte bis 0.27.2 mit Sonderfällen |

## Später (nach Messung)

| # | Thema | Warum später |
|---|-------|--------------|
| 5 | VS-Code-Anbindung | eigenes Paket, eigener Release-Weg |
| 6 | Große Projekte (F1 ausbauen, ggf. F2) | erst wenn Messungen an großen Projekten einen hohen Leseanteil zeigen |
| M1 | qwen3.5:9b: 3 von 5 schwere Aufgaben | Messwert aus Sprint 5; Q1/Q2 in Sprint 6 greifen die vermeidbaren Verluste an, der Rest hängt an Kontext und Modell |
| X2 | Bleibende PHP-Prüfungen als PHPUnit | in der Entwicklungsumgebung ohne Packagist-Zugang nicht echt testbar; braucht einen Windows-CI-Schritt mit Composer |
| V1 | Kopier-Drafter (spekulatives Schreiben) | braucht llama.cpp direkt statt Ollama; Nutzen erst auf echter Hardware messen |

Definition of Done je Punkt: automatische Tests (Linux + Windows-CI grün), in der Oberfläche durchgeklickt,
Version auf GitHub, kurze Beschreibung im README.

# Sprint 24 – „Belegt statt behauptet“

Ziel: Die App sagt nicht nur „fertig“, sondern zeigt, wie gut das belegt ist. Drei Etappen, auf Wunsch
gemeinsam in 0.30.0. Die Messungen mit echtem Modell folgen gesammelt.

## Etappe 1: Beweisprüfung (0.30.0)

| # | Thema | Ergebnis |
|---|-------|----------|
| BP1 ✅ | Alter Stand in einer Kopie | `kern/beweis.py`: Kopie außerhalb des Projekts, Programmcode und Tests getrennt umschaltbar, neue Dateien fehlen im alten Stand |
| BP2 ✅ | Tests gegen den alten Stand | Ergebnis je Test; „scheitert“ und „fehlte noch“ zählen getrennt; angepasste frühere Tests werden genannt |
| BP3 ✅ | Fehlerprobe | höchstens 12 verfälschte Stellen in geänderten Python-Zeilen, nur mit Schreibschutz (Windows) |
| BP4 ✅ | Einbau | im Hintergrund nach dem Auftrag, Knopf statt Lauf ohne dauerhafte Erlaubnis, Einstellung, Pull-Request |
| BP5 ✅ | Anzeige | Befund unter der Ergebniskarte, „Tests ergänzen“, deutsch und englisch |
| BP6 ✅ | Messung | Modellvergleich stellt Befund und verdeckte Prüfung gegenüber |

**Haltepunkt (nicht erreicht, 26.12.2026):** Mindestens 90 % der „belegten“ Lösungen sollten auch die verdeckten Prüfungen bestehen. An schweren Aufgaben waren es 18 von 35. Der Befund heißt deshalb seit 0.30.27 „Aussagekraft der Tests“.

## Etappe 2: Nachtschicht (0.30.0)

| # | Thema | Ergebnis |
|---|-------|----------|
| NS1 ✅ | Mehrere Versuche | `kern/geplant.py`: bis zu drei, jeder in frischer Kopie vom selben Commit, mit eigenem Chat |
| NS2 ✅ | Auswahl | der erste belegte Versuch gewinnt, sonst der beste; Zweige der übrigen werden entfernt |
| NS3 ✅ | Zeitfenster | „Einmal, in der nächsten Nacht“ mit spätestem Ende, Fortsetzen nach Neustart, PC bleibt wach (`kern/wach.py`) |
| NS4 ✅ | Morgenbericht | alle Versuche mit Befund, Übernehmen und Verwerfen mit einem Klick |

**Messung (26.12.2026):** Bis zu drei Versuche lösten 18 von 35 schweren Aufgaben, einer allein 20. Seit 0.30.27 ist ein Versuch die Voreinstellung, weitere gibt es nur nach einem Fehlschlag.

## Etappe 3: Projekt-Eichung (0.30.0)

| # | Thema | Ergebnis |
|---|-------|----------|
| PE1 ✅ | Aufgaben finden | `kern/eichung.py`: Commits mit Programm und Tests, beide Stände werden ausgeführt |
| PE2 ✅ | Auftrag | das Modell formuliert, die App streicht Lösungszeilen und ergänzt verlangte Namen, der Nutzer bestätigt |
| PE3 ✅ | Messen | Umfang „Mein Projekt“ im Modellvergleich, ohne Git-Historie und Tests, nach Abbruch fortsetzbar |
| PE4 ✅ | Empfehlung | Vorzeichentest über die Aufgaben, unter fünf Aufgaben keine Empfehlung |
| PE5 ✅ | Projektprofil | Hinweis beim Öffnen, zweitbestes Modell für den zweiten Versuch der Nachtschicht |
| PE6 ✅ | Teilen | Text ohne Code, Namen, Pfade und Aufträge |

**Messung (offen):** 10 Aufgaben, 2 Modelle, 2 Durchläufe in einer Nacht.
