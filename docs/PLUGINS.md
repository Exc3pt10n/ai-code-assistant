# Ein Plugin für AICA schreiben

*[English version](PLUGINS.en.md)*

Ein Plugin macht AICA in einem Fachgebiet besser, zum Beispiel bei ioBroker-Adaptern, SAP oder WordPress. Es arbeitet nur in passenden Projekten mit und lässt sich unter Einstellungen › Plugins abschalten. Diese Anleitung zeigt, wie du eines baust und einreichst.

## Was in ein Plugin gehört

Gut passt ein Gebiet mit eigenen Regeln, die ein Modell oft falsch macht oder die kein Compiler meldet. Programmiersprachen selbst bleiben im Kern, weil viele Projekte sie mischen.

AICA lädt nur Plugins, die mit der App ausgeliefert werden. Ein Plugin hat alle Rechte der App, darum wird jedes vor der Aufnahme geprüft.

## Schnell anfangen

1. Kopiere [`docs/plugin-beispiel/sprachdateien`](plugin-beispiel/sprachdateien/__init__.py) nach `kern/plugins/` und benenne den Ordner um.
2. Setze in der `__init__.py` `id` auf den Ordnernamen und `name` auf den angezeigten Namen.
3. Trage den Ordner in `kern/plugins/__init__.py` bei `ORDNER` ein.
4. Starte AICA aus dem Quelltext und öffne ein passendes Projekt. Unter Einstellungen › Plugins steht jetzt dein Plugin.

Das Beispiel meldet, wenn ein Text nur in einer von mehreren JSON-Sprachdateien steht. Es zeigt eine Prüfung, eine Regel für das Modell und ein Werkzeug.

## Aufbau

Jedes Plugin ist ein Ordner mit einer `__init__.py`. Darin steht `PLUGIN`, ein Objekt deiner Unterklasse von `Plugin`. Pflicht sind `id`, `name`, `beschreibung`, `kann` und `passt`, alles andere ist freiwillig. Die genauen Angaben stehen als Kommentar in [`schnittstelle.py`](../kern/plugins/schnittstelle.py).

```python
class MeinPlugin(Plugin):
    id = "meinplugin"
    name = "Mein Gebiet"

    def beschreibung(self): return sprache.t("Für Projekte mit …")
    def kann(self): return [sprache.t("…")]
    def passt(self, root): return (root / "erkennungsdatei.json").is_file()

PLUGIN = MeinPlugin()
```

`passt` läuft oft. Sieh nur nach wenigen Dateien und gib ohne passendes Projekt `False` zurück.

### Dem Modell etwas sagen

| Anschluss | Wofür |
|---|---|
| `anweisung` | Regeln, die im ganzen Projekt gelten. Kurz halten, sie kosten bei jedem Auftrag Platz. |
| `hinweis` | Zusatz, wenn der Auftrag etwas Bestimmtes verlangt |
| `sprachregeln` | Regeln zu Dateien einer Sprache, auch wenn `passt` nicht zutrifft |
| `auftragsregeln` | Regeln nach Dateiliste und Text des Auftrags |
| `neues_projekt` | Vorschlag, hier ein Projekt anzufangen, wenn `passt` nicht zutrifft |

Alle bekommen, was sie brauchen, als Angaben, `anweisung` und `hinweis` eine `Lage`. Texte für das Modell sind immer englisch.

### Prüfen

| Anschluss | Wofür |
|---|---|
| `dateipruefung`, `dateifehler` | Eine Datei für sich prüfen |
| `betrifft`, `befunde` | Zusammenhänge zwischen Dateien. Dateien nur über den übergebenen `Stand` lesen, nie direkt. |
| `pruefprogramm` | Ein fremdes Prüfprogramm starten, über `Pruefung` |
| `server_liest` | Befehle auf eigenen Servern (SSH), die nur lesen und ohne Rückfrage laufen: Programm → reguläre Ausdrücke für alles dahinter |
| `vergleiche` | Wie `pruefprogramm`, wenn das Programm auch den alten Stand braucht |
| `pruefbefehl` | Befehl, der das Projekt nur übersetzt |
| `alte_fehler` | Auf `False` setzen, wenn ältere Projekte viele solche Fehler haben |

AICA prüft den Stand vor und nach der Änderung und meldet nur, was neu ist. Zwei Regeln folgen daraus:

- Nenne im Text einer Meldung keine anderen Zeilennummern. Sonst gilt eine alte Meldung als neu, sobald sich Zeilen verschieben.
- Melde lieber zu wenig. Das Modell versucht jede Meldung zu beheben, auch eine falsche.

`Pruefung` bietet `projektprogramm` und `programm` (Programm finden), `dateien` (was geändert wurde), `vertraut`, `starte` (ausführen), `uebrige` (weitere Projektdateien) und `rel` (Pfad im Projekt). Programme aus dem Projektordner laufen nur, wenn der Nutzer dem Projekt vertraut.

### Werkzeuge und Befehle

Ein `Werkzeug` ruft das Modell auf. Trag es bei `werkzeuge` ein und beschreib es in `angebot` mit `funktion(…)`. Seine Funktion `lauf` bekommt als ersten Wert die `App` und gibt `ergebnis(…)` zurück, `anzeige` liefert den Text für die Oberfläche. Drei Schalter gibt es:

- `aendert`: ändert Dateien im Projekt
- `testlauf`: startet etwas zum Prüfen, im Wegwerf-Linux oder in Office
- `fremd`: liefert fremden Text, zum Beispiel den Inhalt einer Seite

Ein `Befehl` ist ein „/name“ mit festem Ablauf, den der Nutzer eintippt. In der Liste nach `/` kennzeichnet ihn die App mit dem Namen des Plugins. Er steht bei `befehle` und bekommt einen `Ablauf` mit `modell`, `schritt` (sichtbarer Schritt), `fragen` (ein Modellaufruf) und `helfer` (das Modell liest selbst nach). Mit `Abbruch` beendest du ihn mit einer Meldung.

### Was die `App` kann

| Bereich | Methoden |
|---|---|
| Projekt | `root`, `settings`, `lesen`, `schreiben`, `package_json` |
| Git und GitHub | `git_fehlt`, `github`, `repository`, `zweig`, `pull_request_vorschlagen` |
| Befehle | `befehl`, `gestoppt`, `verdecken` (Schlüssel unkenntlich machen), `kuerzen` |
| Internet | `internet` |
| Wegwerf-Linux | `linux`, `netz_erlaubt`, `im_linux`, `tunnel` |
| Office | `office_da`, `office_erlaubt`, `im_office` |
| Browser | `seite`, `seite_erlaubt`, `sieht_bilder` |

Alles, was eine Zustimmung braucht, geht über die `App`. Sie fragt den Nutzer. Schreib nie selbst Dateien ins Projekt, starte keine Programme an ihr vorbei und öffne keine eigenen Verbindungen.

### Weitere Anschlüsse

| Anschluss | Wofür |
|---|---|
| `werke` | Ein `Nachschlagewerk` mit Namen einer Bibliothek, das AICA auf Wunsch lädt |
| `testwerke` | Ein `Testwerk` für Tests, die ein Programm des Plugins ausführt |
| `bausteine` | Ein `Baustein` ist ein Programm unter „Werkzeuge einrichten“ |
| `sprachzeilen` | Einträge unter Einstellungen › Programmiersprachen |
| `messumgebung` | Umgebungsvariablen für die Messaufgaben |
| `vor_aenderung` | Eine Änderung von Hand aufhalten und auf ein eigenes Werkzeug verweisen |
| `sperrordner`, `sperrt` | Ordner mit Zugangsdaten oder einer Datenbank, die das Modell nie sehen oder ändern darf. Der Kern sperrt sie überall, auch bei ausgeschaltetem Plugin. |
| `sperre_nur_zeilen` | Dateinamen in gesperrten Ordnern, deren einzelne Werte auch sonst vorkommen, etwa ein Protokoll mit Namen. In Ausgaben verdeckt der Kern daraus nur ganze Zeilen. |
| `befehlsregel` | Befehle eines Programms, die immer eine Rückfrage brauchen (`fragen`) oder nie laufen (`sperren`). `fremd` fragt nur, wenn Texte von anderen im Chat stehen, `verlangt` nur, wenn der Nutzer den Start nicht selbst verlangt hat. |
| `nur_eigene_pruefung` | Dateien, die nur das Programm des Plugins versteht. Selbsttest und SQL-Prüfungen der App entfallen dafür. |
| `anwendungen` | Je `Anwendung` eine Schaltfläche rechts unter „Umgebung“, die die Seite eines Programms öffnet, es dafür startet und wieder beendet. Der Kern startet es als Programm im Hintergrund. |
| `auswahl`, `wert` | Eine Einstellung des Plugins mit festen Werten (`Auswahl`), die nur der Nutzer unter Einstellungen › Plugins ändert. `wert` liefert, was er gewählt hat. |
| `vor_pull_request` | Vor dem Öffnen melden, was die Prüfungen auf GitHub bemängeln würden |
| `nach_hochladen` | Ein eigenes Werkzeug nach `git push` oder einem neuen Pull-Request starten |

## Texte

Was der Nutzer sieht, steht deutsch in `sprache.t("…")` und englisch in `kern/texte_en.json`. Ein Test meldet fehlende Übersetzungen. Was das Modell liest, ist englisch und wird nicht übersetzt.

## Testen

Lege `tests/test_meinplugin.py` an und teste beides: dass echte Fehler gemeldet werden und dass richtige Dateien ohne Meldung bleiben. Probiere Prüfungen außerdem an einigen echten Projekten aus.

```
python -m pytest tests/test_meinplugin.py tests/test_plugins.py tests/test_sprache.py
```

`tests/test_plugins.py` prüft unter anderem, dass der Kern kein Plugin beim Namen kennt. Fehlt dir ein Anschluss, schlag ihn im Issue vor, statt den Kern für dein Plugin zu ändern.

## Einreichen

1. **Öffne zuerst ein [Issue](https://github.com/Exc3pt10n/ai-code-assistant/issues)** und beschreib das Gebiet. So klärt sich früh, ob es passt.
2. **Prüfe die Lizenz.** Dein Beitrag steht danach unter derselben Lizenz wie AICA, also unter der AGPL-3.0 mit den Zusatzerlaubnissen. Näheres steht in [`AICA.md`](../kern/lizenzen/AICA.md).
3. **Öffne den Pull-Request** mit Plugin, Tests und Übersetzungen. Nenne darin, was du an echten Projekten geprüft hast und was nicht.

Bringt dein Plugin fremde Bestandteile mit, müssen sie zur AGPL-3.0 und zu den Zusatzerlaubnissen passen. Das gilt zum Beispiel für MIT, BSD und Apache 2.0. Alles andere, auch GPL und LGPL, klär bitte vorher im Issue. Trag sie in `THIRD-PARTY-NOTICES.md` ein.
