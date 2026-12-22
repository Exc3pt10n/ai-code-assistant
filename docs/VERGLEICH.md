# Vergleich: AI Code Assistant, Claude Code, OpenAI Codex

Stand: 22.12.2026, App-Version 0.27.0. Die Spalte „App“ ist im Code geprüft. Die anderen beiden stammen aus der offiziellen
Dokumentation und wurden nicht selbst ausprobiert. Zeichen: ✅ vorhanden · 🟡 teilweise · ❌ fehlt · – dort nicht beschrieben
gefunden (heißt nicht sicher „gibt es nicht“).

## Arbeiten im Projekt

| Funktion | App | Claude Code | Codex |
|---|---|---|---|
| Lesen, suchen, ändern, Befehle, Tests | ✅ | ✅ | ✅ |
| Plan zuerst, Aufgabenliste | ✅ | ✅ | ✅ |
| Stufen für Erlaubnisse | ✅ 4 Stufen, Freigaben je Projekt | ✅ 6 Modi, einer davon mit automatischer Prüfung | ✅ dazu automatische Prüfung |
| Abschottung durch das Betriebssystem | 🟡 „Schutz vor Versehen“ unter Windows (anfangs aus): Schreiben nur im Projekt | 🟡 macOS, Linux, WSL2, nicht Windows direkt | ✅ auch Windows |
| Laufenden Auftrag lenken | ✅ Hinweis während der Arbeit oder Warteschlange | ✅ | ✅ |
| Helfer (Unteragenten) | 🟡 eigene Rollen, nur lesend, nacheinander | ✅ mehrere, eigene Rollen | ✅ parallel, eigene Rollen |
| Projektregeln | ✅ `.aica`, AGENTS.md, CLAUDE.md, auch je Unterordner und Dateimuster | ✅ auch je Unterordner und Dateimuster | ✅ AGENTS.md |
| Automatisches Gedächtnis | ✅ Notizen je Projekt, dazu Regelvorschläge | ✅ | ✅ (ab Werk aus) |
| Eigene Befehle | ✅ | ✅ | ✅ über Skills |
| Skills (`SKILL.md`), vom Modell selbst gewählt | ✅ | ✅ | ✅ |
| Befehle bei Ereignissen (Hooks) | ✅ nach Änderungen, vor Befehlen, bei Auftragsende | ✅ viele Ereignisse | ✅ viele Ereignisse |
| Fremde Werkzeuge (MCP) | ✅ lokal und im Netz, mit Schlüssel oder Anmeldung | ✅ | ✅ auch über HTTP mit Anmeldung |
| Plugins | ❌ | ✅ | ✅ |

## Änderungen, Git und GitHub

| Funktion | App | Claude Code | Codex |
|---|---|---|---|
| Änderungen ansehen, abschnittsweise ablehnen | ✅ | ✅ | ✅ |
| Kommentar an eine Zeile, Modell bessert nach | ✅ | ✅ Desktop | ✅ App |
| Code zurücksetzen | ✅ auch Änderungen durch Befehle | ✅ nur Änderungen der Dateiwerkzeuge | ✅ Abschnitt, Datei, alles |
| Unterhaltung zurücksetzen oder abzweigen | ✅ | ✅ | 🟡 abzweigen |
| Eigener Zweig je Aufgabe | ✅ Zweig je Aufgabe, geplante Aufträge in eigener Kopie | ✅ über Worktrees | ✅ über Worktrees |
| Aufräumen nach dem Zusammenführen | ✅ | 🟡 Worktree beim Beenden, Archivieren nach dem Pull-Request | ✅ alte Worktrees |
| Pull-Request anlegen | ✅ | ✅ | 🟡 Cloud; in der App auf GitHub |
| Pull-Request beobachten: rote Prüfungen und Kommentare beheben | ✅ solange die App offen ist | ✅ | – |
| Code-Prüfung (`/review`) | ✅ mit Schweregraden und Sicherheitsprüfung | ✅ mit Schweregraden, Sicherheitsprüfung, Kommentare auf GitHub | ✅ |

## Oberfläche und Automatik

| Funktion | App | Claude Code | Codex |
|---|---|---|---|
| Desktop-App für Windows | ✅ | ✅ | ✅ |
| Eingebauter Browser: Webseite starten, ansehen, prüfen | ✅ ansehen und bedienen, nur lokale Seiten | ✅ Desktop | ✅ App |
| Meldung, wenn ein Auftrag fertig ist | ✅ | ✅ | – |
| Mehrere Aufträge gleichzeitig | ❌ nacheinander | ✅ | ✅ |
| Geplante Aufträge | ✅ solange die App offen ist | ✅ | ✅ |
| Ohne Oberfläche für Skripte und CI | ✅ | ✅ | ✅ |
| Vom Handy steuern, Cloud-Sitzungen | ❌ | ✅ | ✅ |
| VS-Code-Erweiterung | ❌ | ✅ | ✅ |

## Was die App den anderen voraushat

Die gelesenen Seiten beschreiben Vergleichbares nicht oder nur in Teilen:

- **Für lokale Modelle gebaut:** Gedächtnis passend zum Grafikspeicher, Modellverwaltung, Modellvergleich mit eigenen Aufgaben.
  Codex kann Ollama und LM Studio ebenfalls ansprechen.
- **Prüft selbst nach:** Tests, Übersetzen, Linter, Sprachserver und ein Selbsttest, wenn das Projekt keine Tests hat.
- **ABAP und SQL:** ABAP-Unit ohne SAP-System, SQL-Dialekte angenähert ausführen, Datenbank nur lesend abfragen.
- **Umbenennen und Verschieben ohne Modell**, Text aus Bildern lesen, Suche nach Zugangsdaten vor dem Hochladen.

## Bewusst nicht geplant

- **Cloud-Sitzungen, Handy, Slack:** brauchen einen Server und widersprechen „läuft auf deinem Rechner“.
- **Mehrere große Modelle gleichzeitig:** passen auf übliche Grafikkarten nicht. Aufträge laufen nacheinander.
- **Eigener Plugin-Marktplatz:** Skills und MCP decken den Nutzen ab.

## Quellen

Claude Code: [Desktop](https://code.claude.com/docs/en/desktop) · [Worktrees](https://code.claude.com/docs/en/worktrees) ·
[Checkpoints](https://code.claude.com/docs/en/checkpointing) · [Skills](https://code.claude.com/docs/en/skills) ·
[Hooks](https://code.claude.com/docs/en/hooks-guide) · [Unteragenten](https://code.claude.com/docs/en/sub-agents) ·
[Sandbox](https://code.claude.com/docs/en/sandboxing) · [Pull-Requests](https://code.claude.com/docs/en/ship-command) ·
[Befehle](https://code.claude.com/docs/en/commands) · [Gedächtnis](https://code.claude.com/docs/en/memory)

Codex: [App](https://learn.chatgpt.com/docs/app) · [Worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees) ·
[Änderungen prüfen](https://learn.chatgpt.com/docs/code-review?surface=app) · [Browser](https://learn.chatgpt.com/docs/browser) ·
[Geplante Aufträge](https://learn.chatgpt.com/docs/automations?surface=app) · [Skills](https://learn.chatgpt.com/docs/build-skills) ·
[MCP](https://learn.chatgpt.com/docs/extend/mcp) · [Windows-Sandbox](https://learn.chatgpt.com/docs/windows/windows-sandbox) ·
[Unteragenten](https://learn.chatgpt.com/docs/agent-configuration/subagents) ·
[Einstellungen](https://learn.chatgpt.com/docs/config-file/config-reference)

Nicht gelesen: das Codex-Änderungsprotokoll (nicht erreichbar) und die Seiten zu beiden VS-Code-Erweiterungen.
