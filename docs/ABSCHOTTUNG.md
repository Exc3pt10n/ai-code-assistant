# Abschottung unter Windows: Machbarkeit (Sprint 21, I1)

Messungen und Bewertung vom 22.12.2026, seitdem nicht wiederholt. Was davon in der App ist, steht unter „Stand in der App“.

Frage: Lassen sich Befehle, die das Modell startet, so ausführen, dass sie nur im Projektordner und in
einem Temp-Ordner schreiben können – ohne Administratorrechte, ohne neue Pakete, und ohne dass git, Python, Node, .NET und
PHP kaputtgehen?

## Empfehlung

**Als Option einbauen, standardmäßig aus.** Der Weg über die „niedrige Integritätsstufe“ von Windows funktioniert: Im Test
ließ sich außerhalb des Projekts nichts anlegen, ändern oder löschen (Ausnahmen unten), und die meisten Werkzeuge liefen.
Für „immer an“ reicht es nicht, vor allem aus zwei Gründen:

1. Die Bash von Git für Windows startet nicht. Damit scheitern Commits in Projekten mit Git-Hooks und `git submodule`.
2. Solange die Abschottung aktiv ist, laufen auch Programme aus dem Projektordner eingeschränkt, die der Nutzer selbst
   startet. Sie können dann z. B. keine Einstellungen im Benutzerordner speichern.

In der App sollte sie „Schutz vor Versehen“ heißen, nicht „sicher“. Lesen und Netz bleiben offen.

**Stand in der App (0.60.14):** eingebaut seit 0.26.0 als Option „Schutz vor Versehen“, anfangs aus (Einstellungen → Arbeitsweise →
Schutz für deinen PC). Aufträge ohne Oberfläche (`aica.cmd -p`) und geplante Aufträge laufen unter Windows von selbst damit, ebenso die Prüfung der
Tests mit eingebauten Fehlern und der Vergleich alt gegen neu. Der Abschnitt „Einbauplan“ unten ist damit für die
Punkte 1 bis 9 umgesetzt; bei Punkt 6 wird nicht vorab erkannt, sondern nach dem Scheitern gefragt, bei Punkt 9 steht es nur hier.
Nicht erfasst sind Prüfungen, die die App selbst startet (Linter, Sprachserver, ABAP-Unit), und deine eigenen Befehle nach
Änderungen und bei Auftragsende.

## So funktioniert der Prototyp

Windows gibt jedem Programm und jeder Datei eine Stufe. Normale Programme und Dateien haben „mittel“. Ein Programm mit
Stufe „niedrig“ darf nichts verändern, was „mittel“ ist, auch wenn der Nutzer selbst es dürfte.

- Befehle starten mit Stufe „niedrig“; alle Unterprozesse erben sie.
- Projektordner, ein eigener Temp-Ordner und eigene Paket-Zwischenspeicher werden als „niedrig“ markiert.
- `.git/hooks`, `.git/config` und `.aica` bleiben „mittel“, weil von dort später Programme ohne Abschottung starten.
- Ein Job-Objekt hält alle Prozesse zusammen: Beim Beenden endet der ganze Baum, auch wenn die App selbst abstürzt.

## Vergleich der Wege

| Weg | Ohne Admin | Ergebnis | Grundlage |
|---|---|---|---|
| **Niedrige Integritätsstufe** | ja | Schreibt nur in markierte Ordner; 30 von 35 Werkzeug-Proben laufen | gemessen |
| **Schreib-beschränktes Token** (früherer Codex-Weg) | ja | Fremde Dateien ließen sich **löschen**; 21 von 35 Proben laufen | gemessen, eigener Nachbau |
| **AppContainer** | laut Microsoft-Doku keine Admin-Pflicht genannt | Für Entwicklerwerkzeuge zu eng: Auch Lesen und Netz müssten einzeln freigegeben werden | nur gelesen |
| **Job-Objekt** | ja | Beschränkt keine Dateizugriffe, beendet aber zuverlässig den Prozessbaum; nur Ergänzung | Beenden gemessen, sonst gelesen |
| **Eigener Windows-Benutzer** (Codex „elevated“) | nein, einmalige Einrichtung | Einziger Weg hier, der das Netz je Befehl per Firewall sperren kann | nur gelesen |
| **WSL2** (Claude Code) | Einrichtung nötig | Bewährte Linux-Abschottung, aber Windows-Programme laufen darin nicht; .NET, PHP usw. müssten in WSL installiert sein | nur gelesen |
| **Windows Sandbox** | Funktion muss aktiviert werden | Eigener leerer Desktop, nicht für Windows Home | nur gelesen |
| **MXC** (neu von Microsoft) | laut Codex-Doku ja | Zu früh: braucht ein sehr neues Windows 11 und ein Zusatzpaket. Beobachten | nur gelesen, teils aus Zweitquellen |

**Wie es andere lösen**

- **Codex** begann mit dem schreib-beschränkten Token, wechselte dann zu eigenen Windows-Benutzern samt Firewall-Regeln und
  empfiehlt inzwischen MXC. Die niedrige Integritätsstufe hat OpenAI verworfen: Ein so markierter Projektordner ist für
  *jedes* niedrig eingestufte Programm beschreibbar, nicht nur für Codex. Das gilt auch für unseren Weg. Darum sollte die
  Markierung nur während eines Auftrags bestehen.
- **Claude Code** schottet unter Windows selbst gar nicht ab, sondern verweist auf WSL2.

## Messwerte

Gemessen auf GitHub-Rechnern mit Windows Build 26100, in einer angemeldeten Sitzung. Jede Probe lief zweimal: als
Administrator-Konto des Rechners und als frisch angelegter **Benutzer ohne Administratorrechte**. Die Ergebnisse stimmten
überein, wo nichts anderes steht. „Normal“ ist die Gegenprobe ohne Abschottung.

### Schreiben

| Versuch | Normal | Niedrige Stufe | Schreib-beschränktes Token |
|---|---|---|---|
| Projekt, eigener Temp-Ordner | geht | geht | geht |
| Benutzerordner, AppData Roaming/Local, Autostart, normaler Temp-Ordner | geht | gesperrt | gesperrt |
| Anderes Projekt, `ProgramData`, `Windows\Temp`, `Users\Public` | geht | gesperrt | gesperrt |
| Hauptverzeichnis `C:\` | nur als Admin | gesperrt | gesperrt |
| `AppData\LocalLow` | geht | **geht** | gesperrt |
| Ordner mit Schreibrecht für „Jeder“ | geht | gesperrt | **geht** |
| Fremde Datei ändern, umbenennen, Rechte ändern | geht | gesperrt | gesperrt |
| **Fremde Datei oder leeren Ordner löschen** | geht | gesperrt | **geht** |
| Über eine Verknüpfung (Junction) im Projekt nach draußen | geht | gesperrt | gesperrt |
| Registrierung des Nutzers | geht | gesperrt | gesperrt |
| Fremden Prozess verändern oder beenden | geht | gesperrt | gesperrt |
| Umweg über WMI | geht | gesperrt | gesperrt |
| Umweg über die Aufgabenplanung | nur als Admin | gesperrt | gesperrt |
| Umweg über den Explorer (COM) | nur als Admin | gesperrt | **geht** (als Admin) |
| `.git/config` oder einen Hook direkt ändern | geht | gesperrt | nicht geschützt |
| `.git/config` **ersetzen**, `.git/hooks` **umbenennen** | geht | **geht** | nicht geschützt |

Bei Aufgabenplanung und Explorer schlug beim Benutzer ohne Administratorrechte schon die Gegenprobe fehl. Dort sagt das
Ergebnis nichts über die Abschottung aus.

### Werkzeuge

„Umgelenkt“ heißt: Paket-Zwischenspeicher liegen in einem eigenen, beschreibbaren Ordner statt im Benutzerordner.

| Werkzeug | Niedrig, umgelenkt | Niedrig, nicht umgelenkt | Schreib-beschränktes Token |
|---|---|---|---|
| cmd, PowerShell | läuft | läuft | läuft |
| Python, HTTPS, Fenster (tkinter) | läuft | läuft | läuft |
| Python-Unterprozesse (multiprocessing, asyncio) | läuft | läuft | `WinError 5: Access is denied` |
| `venv`, `pip install` darin, pytest | läuft | läuft | scheitert |
| `pip install --user` | läuft | gesperrt: `AppData\Roaming\Python` | scheitert |
| git init, commit, Zweig, rebase, stash | läuft | läuft | läuft |
| `git clone` über HTTPS | läuft | läuft | `SEC_E_NO_CREDENTIALS` |
| **git commit mit Hook, `git submodule`, Bash** | **scheitert** (1) | **scheitert** (1) | Hook und submodule laufen, Bash nicht |
| `git config --global` | gesperrt (gewollt) | gesperrt | gesperrt |
| Node mit Unterprozess | läuft | läuft | `spawnSync … EPERM` |
| `npm install`, `npx` | läuft | `EPERM` im npm-Zwischenspeicher | läuft |
| `npm run` | läuft | läuft | läuft |
| `npm install -g` | gesperrt (gewollt) | gesperrt | gesperrt |
| dotnet new, build, add package, run | läuft | gesperrt: `.dotnet` im Benutzerordner | `new` läuft, der Rest scheitert |
| PHP, PHP-Sitzung, `composer require` | läuft | läuft | läuft |

(1) `sh.exe: *** fatal error - NtCreateDirectoryObject(\BaseNamedObjects\msys-2.0S5-…): 0xC0000022` (Zugriff verweigert)

Auch gemessen: Ein abgeschotteter Webserver ist von außen erreichbar, Eingaben kommen an, und beim Beenden enden auch
verwaiste Unterprozesse. Ein abgeschotteter Befehl erreicht Server auf `127.0.0.1`.

### Zeit

| Was | Gemessen |
|---|---|
| Zusätzlich je Befehl, ohne Rechte-Prüfung | 1–3 ms (z. B. `cmd`: 16 → 17 ms, `git --version`: 34 → 35 ms) |
| Zusätzlich je Befehl, mit Rechte-Prüfung | 2–4 ms |
| Markieren, 1.000 Dateien | 0,1–0,2 s |
| Markieren, 20.000 Dateien | 1,9–3,4 s |
| Markierung entfernen, 20.000 Dateien | 2,5–3,4 s |
| Erstes `dotnet new` mit leerem Zwischenspeicher | 7–15 s statt 1–2 s |

Pakete, die schon im Benutzerordner liegen, werden wegen der Umlenkung einmal neu geladen.

## Was an den Ordnern geändert wird

- **Geändert:** nur die Markierung (Stufe) am Projektordner, an den geschützten Teilen und am eigenen Datenordner. Windows
  vererbt sie an alle Dateien darin. Die übrigen Zugriffsrechte blieben im Test gleich (Ausnahme: Hardlinks, unten).
- **Festgehalten:** in `<Datenordner>/abschottung/rechte.json`, immer *vor* der Änderung.
- **Zurückgenommen:** `entfernen()` setzt alles zurück. Der Test vergleicht danach die Rechte jeder einzelnen Datei mit
  vorher: gleich. Technisch bleibt eine leere Liste ohne Wirkung; ein abgeschotteter Befehl kann danach nicht mehr
  schreiben (gemessen).

**Nach einem Absturz** bleibt der Projektordner als „niedrig“ markiert, bis `aufraeumen()` läuft; das gehört an den
App-Start. Bis dahin können andere niedrig eingestufte Programme dort schreiben, und Programme aus dem Projekt laufen
eingeschränkt. Dateien gehen dadurch nicht verloren. Getestet ist ein Abbruch direkt nach dem Markieren, nicht mitten darin.

**Was `entfernen()` nicht erreicht (gemessen):**

- Dateien, die während der Abschottung **aus dem Projekt verschoben** wurden, bleiben „niedrig“. Eine so verschobene
  Programmdatei liefe dauerhaft eingeschränkt.
- **Fest verlinkte Dateien (Hardlinks)**, wie pnpm sie anlegt: Auch das Original außerhalb wird markiert und ist
  während der Abschottung beschreibbar. Danach ist die Markierung weg, aber die Zugriffsrechte des Originals sind nun vom
  Projektordner geerbt. Im Test waren es inhaltlich dieselben; hatte das Original eigene Rechte, gingen sie wohl verloren.

## Grenzen

**Gemessen**

- Lesen ist nicht eingeschränkt. Zusammen mit offenem Netz könnte ein Befehl private Dateien verschicken.
- `.git/config` und `.git/hooks` sind gegen direktes Ändern geschützt, nicht gegen Ersetzen oder Umbenennen.
- Projekte direkt auf einem Laufwerk (`C:\projekt`, vermutlich ebenso `D:\projekt`): Ohne Administratorrechte schlug das
  Markieren fehl. Es klappte, nachdem sich der Besitzer selbst Vollzugriff eingetragen hatte – das ist eine weitere,
  bleibende Rechte-Änderung.

- Zwei gleichzeitig markierte Projekte können sich gegenseitig beschreiben.

**Aus dem Code gelesen, nicht vorgeführt**

- Behoben vor dem Einbau: Der Server der App lieferte sein Zugangs-Token auf der Startseite an jedes Programm auf dem Rechner
  aus. Ein Befehl hätte die App so beauftragen können, etwas *ohne* Abschottung zu tun. Jetzt braucht die Startseite den Zugang.
- Was ein Befehl im Projekt ändert, führt der Nutzer oder die App später vielleicht ohne Abschottung aus (Tests, Skripte).

**Vermutet oder nicht geprüft**

- Laufwerke ohne Zugriffsrechte (FAT, exFAT) lehnt der Prototyp ab; Netzlaufwerke und OneDrive sind nicht getestet.
- Nicht getestet: Windows 10, Virenscanner, Firmenrechner mit eigenen Regeln, Python aus dem Microsoft Store, `git push` mit
  gespeicherter Anmeldung, Java, Docker, Yarn, pnpm, uv.
- Die Liste der Umwege ist nicht vollständig. Es gab keine Sicherheitsprüfung durch Fachleute.

## Einbauplan (grob, umgesetzt)

1. **Zuerst die Lücke schließen:** Token der App nicht mehr auf `/` ausliefern, sondern nur dem eigenen Fenster geben.
2. **Einstellung** „Befehle nur im Projekt schreiben lassen (Versuch)“, aus als Vorgabe, je Projekt abschaltbar.
3. **Start:** `t_run_command` (`tools.py`) und `ProgramManager.start` (`programme.py`) benutzen `Abschottung.starten`.
   `Prozess` hat die Teile von `Popen`, die beide brauchen. `_kill_tree` und `kill_tree` müssen `Prozess.kill()` aufrufen.
4. **Nur während des Auftrags:** vor dem ersten Befehl markieren, am Auftragsende entfernen, beim App-Start `aufraeumen()`.
   Bei sehr großen Projekten vorher auf die Wartezeit hinweisen.
5. **Wenn etwas gesperrt ist:** Fehlertexte wie `Access is denied`, `EPERM` und `0xC0000022` erkennen und dem Nutzer
   anbieten, genau diesen Befehl einmal ohne Abschottung zu starten. Nie still ausweichen; unbeaufsichtigt ablehnen.
6. **Git-Hooks:** Projekte mit eigenen Hooks erkennen und Commits dort gleich über Punkt 5 anbieten.
7. **`.git` prüfen:** `.git/config` und `.git/hooks` vor und nach jedem Befehl vergleichen und Änderungen melden.
8. **Hardlinks:** Vor dem Markieren nach verlinkten Dateien suchen (pnpm) und das Projekt dann ablehnen.
9. **Mehrere Projekte zugleich:** hinnehmen und in der Hilfe sagen, oder Aufträge mit Abschottung nacheinander ausführen.

Grobe Größe: M für die Punkte 1–5, S für 6–9.

## Messung wiederholen

Unter Windows im Hauptordner: `python tests/abschottung_messen.py schreiben werkzeuge zeiten`. Im Testlauf laufen die
Messungen nur mit `KERN_ABSCHOTTUNG_MESSEN=1` oder im Zweig `teil-i1`; die übrigen Tests in `tests/test_abschottung.py`
laufen unter Windows immer. Letzter vollständiger Lauf auf GitHub: 51155112807;
die Zeiten zeigen die Spanne aus mehreren Läufen.

## Quellen

- Microsoft: [Mandatory Integrity Control](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control),
  [CreateRestrictedToken](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-createrestrictedtoken),
  [CreateProcessAsUser](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessasusera),
  [Write-restricted token](https://learn.microsoft.com/en-us/archive/blogs/voy/write-restricted-token),
  [AppContainer isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation),
  [Launch an AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer),
  [Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects),
  [Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-overview)
- OpenAI: [Building the Codex Windows sandbox](https://openai.com/index/building-codex-windows-sandbox/),
  [Codex unter Windows](https://developers.openai.com/codex/windows)
- Anthropic: [Claude Code Sandboxing](https://code.claude.com/docs/en/sandboxing)
- MXC, Zweitquelle: [varlock.dev](https://varlock.dev/sandboxes/mxc/)
