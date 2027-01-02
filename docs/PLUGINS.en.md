# Writing a plugin for AICA

*[Deutsche Fassung](PLUGINS.md)*

A plugin makes AICA better in a special field, such as ioBroker adapters, SAP or WordPress. It only takes part in matching projects and can be turned off under Settings › Plugins. This guide shows how to build one and how to submit it.

The code of AICA is written in German: names, comments and the texts in the source. You do not have to speak German to contribute, but the names below are the real ones.

## What belongs in a plugin

A good fit is a field with its own rules that models often get wrong or that no compiler reports. Programming languages themselves stay in the core, because many projects mix them.

AICA only loads plugins that ship with the app. A plugin has all the rights of the app, so each one is reviewed before it is accepted.

## Quick start

1. Copy [`docs/plugin-beispiel/sprachdateien`](plugin-beispiel/sprachdateien/__init__.py) to `kern/plugins/` and rename the folder.
2. In its `__init__.py`, set `id` to the folder name and `name` to the name users see.
3. Add the folder to `ORDNER` in `kern/plugins/__init__.py`.
4. Start AICA from source and open a matching project. Your plugin now appears under Settings › Plugins.

The example reports a text that exists in only one of several JSON language files. It shows a check, a rule for the model and a tool.

## Structure

Each plugin is a folder with an `__init__.py`. It contains `PLUGIN`, an object of your subclass of `Plugin`. Required are `id`, `name`, `beschreibung` (description), `kann` (list of abilities) and `passt` (does it match?). Everything else is optional. The exact parameters are documented in [`schnittstelle.py`](../kern/plugins/schnittstelle.py).

```python
class MyPlugin(Plugin):
    id = "myplugin"
    name = "My field"

    def beschreibung(self): return sprache.t("Für Projekte mit …")
    def kann(self): return [sprache.t("…")]
    def passt(self, root): return (root / "marker-file.json").is_file()

PLUGIN = MyPlugin()
```

`passt` runs often. Look at a few files only, and return `False` when the project does not match.

### Telling the model something

| Hook | Purpose |
|---|---|
| `anweisung` | Rules for the whole project. Keep them short, they take up space in every task. |
| `hinweis` | An addition when the task asks for something specific |
| `sprachregeln` | Rules for files of one language, even if `passt` is false |
| `auftragsregeln` | Rules based on the file list and the text of the task |
| `neues_projekt` | Suggestion to start a project here when `passt` does not apply |

They receive what they need as parameters; `anweisung` and `hinweis` get a `Lage` (situation). Texts for the model are always in English.

### Checking

| Hook | Purpose |
|---|---|
| `dateipruefung`, `dateifehler` | Check a file on its own |
| `betrifft`, `befunde` | Relations between files. Read files only through the `Stand` you are given, never directly. |
| `pruefprogramm` | Run an external checker, through `Pruefung` |
| `server_liest` | Commands on the user's servers (SSH) that only read and run without asking: program → regular expressions for everything after it |
| `vergleiche` | Like `pruefprogramm`, when the checker also needs the old state |
| `pruefbefehl` | A command that only compiles the project |
| `alte_fehler` | Set to `False` if older projects have many such mistakes |

AICA checks the state before and after a change and reports only what is new. Two rules follow from that:

- Do not mention other line numbers in the text of a message. Otherwise an old message counts as new as soon as lines move.
- Rather report too little. The model tries to fix every message, even a wrong one.

`Pruefung` offers `projektprogramm` and `programm` (find a program), `dateien` (what was changed), `vertraut` (trusted?), `starte` (run it), `uebrige` (other project files) and `rel` (path inside the project). Programs from the project folder only run when the user trusts the project.

### Tools and commands

The model calls a `Werkzeug` (tool). List it in `werkzeuge` and describe it in `angebot` with `funktion(…)`. Its function `lauf` gets the `App` as the first value and returns `ergebnis(…)`; `anzeige` provides the text for the interface. There are three switches:

- `aendert`: changes files in the project
- `testlauf`: starts something to check it, in the disposable Linux or in Office
- `fremd`: returns text from outside, such as the content of a page

A `Befehl` (command) is a “/name” with fixed steps that the user types. In the list after `/`, the app labels it with the name of the plugin. It is listed in `befehle` and gets an `Ablauf` with `modell`, `schritt` (a visible step), `fragen` (one model call) and `helfer` (the model reads the project itself). Raise `Abbruch` to end it with a message.

### What the `App` can do

| Area | Methods |
|---|---|
| Project | `root`, `settings`, `lesen` (read), `schreiben` (write), `package_json` |
| Git and GitHub | `git_fehlt`, `github`, `repository`, `zweig` (branch), `pull_request_vorschlagen` |
| Commands | `befehl`, `gestoppt` (stopped?), `verdecken` (hide secrets), `kuerzen` (shorten) |
| Internet | `internet` |
| Disposable Linux | `linux`, `netz_erlaubt`, `im_linux`, `tunnel` |
| Office | `office_da`, `office_erlaubt`, `im_office` |
| Browser | `seite`, `seite_erlaubt`, `sieht_bilder` |

Everything that needs consent goes through the `App`, which asks the user. Never write files into the project yourself, never start programs around it and never open your own connections.

### Further hooks

| Hook | Purpose |
|---|---|
| `werke` | A `Nachschlagewerk` (reference) with the names of a library, downloaded on request |
| `testwerke` | A `Testwerk` for tests that a program of the plugin runs |
| `bausteine` | A `Baustein` is a program under “Set up tools” |
| `sprachzeilen` | Entries under Settings › Programming languages |
| `messumgebung` | Environment variables for the benchmark tasks |
| `vor_aenderung` | Hold back a manual edit and point to a tool of your own |
| `sperrordner`, `sperrt` | Folders with credentials or a database that the model must never see or change. The core closes them everywhere, even when the plugin is turned off. |
| `sperre_nur_zeilen` | File names in closed folders whose single values also occur elsewhere, such as a log with names. The core hides only whole lines of them in output. |
| `befehlsregel` | Commands of a program that always need a question (`fragen`) or never run (`sperren`). `fremd` asks only if texts by others are in the chat, `verlangt` only if the user did not ask for the start themselves. |
| `nur_eigene_pruefung` | Files that only the plugin's program understands. The app skips its self-test and SQL checks for them. |
| `anwendungen` | One button per `Anwendung` on the right under “Environment”. It opens the page of a program, starts the program for that and ends it again. The core runs it as a background program. |
| `auswahl`, `wert` | A setting of the plugin with fixed values (`Auswahl`) that only the user changes under Settings › Plugins. `wert` returns what they chose. |
| `vor_pull_request` | Report what the checks on GitHub would reject before the pull request opens |
| `nach_hochladen` | Start one of your tools after `git push` or a new pull request |

## Texts

What the user sees is German inside `sprache.t("…")` and English in `kern/texte_en.json`. A test reports missing translations. If you do not speak German, write a first version and say so in the pull request. What the model reads is English and is not translated.

## Testing

Create `tests/test_myplugin.py` and test both sides: real mistakes are reported, and correct files stay without a message. Also try your checks on a few real projects.

```
python -m pytest tests/test_myplugin.py tests/test_plugins.py tests/test_sprache.py
```

Among other things, `tests/test_plugins.py` checks that the core does not know any plugin by name. If you miss a hook, propose it in the issue instead of changing the core for your plugin.

## Submitting

1. **Open an [issue](https://github.com/Exc3pt10n/ai-code-assistant/issues) first** and describe the field. That settles early whether it fits.
2. **Check the license.** Your contribution will be under the same license as AICA, that is the AGPL-3.0 with the additional permissions. See [`AICA.md`](../kern/lizenzen/AICA.md).
3. **Open the pull request** with plugin, tests and translations. Say what you checked on real projects and what you did not.

If your plugin includes third-party parts, they must fit the AGPL-3.0 and the additional permissions. MIT, BSD and Apache 2.0 do, for example. Please settle anything else, including GPL and LGPL, in the issue first. Add them to `THIRD-PARTY-NOTICES.md`.
