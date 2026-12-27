"""Text aus einer Antwort darf keinen Quelltext überschreiben (Vorfall vom 27.12.2026)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import _LANG_EXT, Agent, _code_blocks  # noqa: E402
from kern.antwortcode import bloecke, darf_in_datei, ist_fliesstext, will_kopieren, will_nur_text, will_textdatei  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

LADEN = ("'use strict';\n\nfunction summe(a, b) {\n    return a + b;\n}\n\nfunction preis(netto) {\n    return netto * 1.19;\n}\n\n"
         "module.exports = { summe, preis };\n")
PR_TEXT = ("Dieser Pull Request zieht die Berechnung in ein eigenes Modul.\n\n## Ergebnis\n\n| Modul | Inhalt |\n|---|---|\n"
           "| `lib/laden.js` | Summe und Preis mit Steuer |\n\nDas Verhalten der Anwendung ist unverändert, und die Tests sind grün.\n"
           "Die Aufrufer werden nicht angepasst, weil die Namen gleich bleiben.\n")


def _lauf(tmp_path, dateien, antworten, *auftraege, recent=()):
    root = tmp_path / "projekt"
    for name, inhalt in dateien.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(inhalt, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be = FakeBackend(list(antworten))
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", selftest=False), lambda e: None)
    ag.recent_files = list(recent)
    for a in auftraege:
        ag.run_turn(a)
    return {f.relative_to(root).as_posix(): f.read_text(encoding="utf-8") for f in root.rglob("*") if f.is_file()}, be


# ---------------------------------------------------------------- ganze Läufe
@pytest.mark.parametrize("sprache", ["markdown", "md", "text", ""])
@pytest.mark.parametrize("auftrag", ["Bitte so, dass ich es kopieren kann", "Bitte auch für den ersten PR", "Bitte noch etwas kürzer",
                                     "Bitte erstelle mir einen sauberen Text für den zweiten PR", "Passe die Beschreibung an"])
def test_text_for_the_user_never_reaches_a_file(tmp_path, sprache, auftrag):
    antwort = f"**Beschreibung** zu `lib/laden.js`:\n\n```{sprache}\n{PR_TEXT}```\n"
    vorher = {"lib/laden.js": LADEN, "main.js": "require('./lib/laden');\n"}
    nachher, _ = _lauf(tmp_path, vorher, [antwort, "Fertig.", "Fertig."], auftrag, recent=["lib/laden.js"])
    assert nachher == vorher


@pytest.mark.parametrize("antwort", [f"```markdown\n{PR_TEXT}```\n", PR_TEXT])
def test_requested_text_is_not_pushed_into_a_file(tmp_path, antwort):
    _, be = _lauf(tmp_path, {"a.js": LADEN}, [antwort, "zu viel"], "Bitte erstelle mir einen sauberen Text für den zweiten PR")
    assert len(be.seen) == 1


def test_code_to_copy_stays_in_the_chat(tmp_path):
    neu = LADEN.replace("1.19", "1.07")
    nachher, be = _lauf(tmp_path, {"laden.js": LADEN}, [f"`laden.js`:\n```js\n{neu}```", "x"], "Gib mir die Datei so, dass ich sie kopieren kann")
    assert nachher == {"laden.js": LADEN} and len(be.seen) == 1


def test_block_of_another_language_does_not_replace_source(tmp_path):
    fremd = "```json\n{\n" + ",\n".join(f'  "schluessel{i}": "wert{i}"' for i in range(12)) + "\n}\n```"
    nachher, _ = _lauf(tmp_path, {"laden.js": LADEN}, ["`laden.js`\n" + fremd, "x", "x"], "Ändere laden.js")
    assert nachher == {"laden.js": LADEN}


def test_help_for_small_models_still_works(tmp_path):
    neu = LADEN.replace("1.19", "1.07")
    for i, sprache in enumerate(["js", "javascript", "typescript", ""]):
        nachher, _ = _lauf(tmp_path / str(i), {"laden.js": LADEN}, [f"So geht es:\n```{sprache}\n{neu}```", "x"], "Ändere den Steuersatz in laden.js auf 7 %")
        assert nachher == {"laden.js": neu}, sprache


def test_code_wins_over_a_longer_text_block(tmp_path):
    neu = LADEN.replace("1.19", "1.07")
    nachher, _ = _lauf(tmp_path, {"laden.js": LADEN}, [f"```js\n{neu}```\n\nErklärung:\n\n```markdown\n{PR_TEXT * 3}```", "x"],
                       "Ändere den Steuersatz in laden.js auf 7 %")
    assert nachher == {"laden.js": neu}


@pytest.mark.parametrize("auftrag, name", [("Schreibe eine README für das Projekt", "README.md"), ("Erstelle docs/start.md mit einer Anleitung", "docs/start.md")])
def test_requested_text_file_is_saved_completely(tmp_path, auftrag, name):
    text = "# Laden\n\nSo wird es gestartet:\n\n```\nnpm install\nnpm start\n```\n\nDanach läuft es.\n\n```js\nsumme(1, 2);\n```\n\nEnde.\n"
    nachher, be = _lauf(tmp_path, {"laden.js": LADEN}, [f"```markdown\n{text}```", "x"], auftrag)
    assert nachher == {"laden.js": LADEN, name: text} and len(be.seen) == 1


@pytest.mark.parametrize("auftrag", ["Bitte erstelle mir einen sauberen Text für den zweiten PR", "Schreibe eine README für das Projekt",
                                     "Erstelle eine Übersicht zum Umbau"])
def test_writing_is_not_stopped_inside_a_text(tmp_path, auftrag):
    """Gesehen 27.12.2026: Am ersten Codeblock im Text hielt die App das Schreiben an, und der Text endete mitten im Satz."""
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.js").write_text(LADEN, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    feed, halt = Agent(p, FakeBackend([]), settings(tmp_path), lambda e: None)._make_cutter(auftrag, True)
    for stueck in ("```markdown\n# Titel\n\nDer Fehler sah so aus:\n\n```\nTypeError: x\n", "".join(f"    at main.js:{i}\n" for i in range(40)), "```\n\n",
                   "".join(f"Satz {i} beschreibt, was sich geändert hat.\n" for i in range(20)), "\n```js\na();\nb();\nc();\n```\n\n",
                   "".join(f"Punkt {i} kommt danach.\n" for i in range(30)), "```\n"):
        feed(stueck)
        assert not halt()


def test_section_does_not_replace_the_whole_readme(tmp_path):
    alt = "# Laden\n\nEin kleiner Laden.\n\n## Start\n\nnpm start\n"
    nachher, _ = _lauf(tmp_path, {"README.md": alt}, ["```markdown\n## Lizenz\n\nApache 2.0, siehe die Datei LICENSE im Projekt.\n```", "x", "x"],
                       "Ergänze in README.md einen Abschnitt zur Lizenz")
    assert nachher == {"README.md": alt}


# ---------------------------------------------------------------- Blöcke finden
def _alt(text):
    return [(b.lang, b.code) for b in bloecke(text)]


def test_nested_blocks_belong_to_the_markdown_block():
    innen = "Fehler:\n\n```\nTypeError\n```\n\n```js\na();\n```\n\nEnde.\n"
    assert _alt(f"Text\n```markdown\n{innen}```\n\nDanach:\n\n```js\nb();\n```\n") == [("markdown", innen), ("js", "b();\n")]
    assert _alt(f"````md\n{innen}```js\n````") == [("md", innen + "```js\n")]      # kürzere Zäune zählen innen nicht


def test_simple_blocks_as_before():
    assert _alt("a\n```py\nx = 1\n```\nb\n```\nls\n```") == [("py", "x = 1\n"), ("", "ls\n")]
    assert _alt("Text: ```js\na();```\nmehr") == [("js", "a();\n")]
    assert _alt("```markdown\nText\n```\n\n```\nls\n```\n") == [("markdown", "Text\n"), ("", "ls\n")]
    assert _alt("```python title=\"a.py\"\nx\n```") == [("python", "x\n")]
    assert _alt("Nur ```kurz``` im Satz\nund weiter") == []


def test_unfinished_markdown_block_gives_nothing():
    assert _alt("```markdown\nText:\n\n```js\na();\n```\n\nnoch nicht") == []


def test_backticks_inside_code_do_not_end_the_block():
    code = 'zaun = "```"\ntext = f"```{zaun}"\nprint(text)\n'
    assert _alt(f"```python\n{code}```") == [("python", code)] and _code_blocks(f"```python\n{code}```")[1] == code


# ---------------------------------------------------------------- Regeln
@pytest.mark.parametrize("lang, rel, ja", [
    ("js", "a.ts", True), ("javascript", "a.mjs", True), ("html", "a.vue", True), ("cpp", "a.h", True), ("sqlscript", "a.hdbprocedure", True),
    ("yaml", "a.yml", True), ("vba", "Modul1.bas", True), ("abap", "ZREPORT", True), ("scss", "a.scss", True), ("toml", "a.toml", True),
    ("dockerfile", "Dockerfile", True), ("text", "requirements.txt", True),
    ("markdown", "a.js", False), ("text", "a.py", False), ("json", "a.js", False), ("bash", "a.js", False), ("java", "a.cs", False),
    ("html", "a.php", False), ("diff", "a.js", False), ("console", "a.py", False), ("js", "a.vue", False), ("markdown", "Makefile", False),
    ("markdown", "README.md", False), ("js", "README.md", False)])
def test_block_fits_the_file(lang, rel, ja):
    assert darf_in_datei(lang, "x = 1\n", rel, _LANG_EXT, False) == ja


def test_prose_and_code_without_a_language():
    assert ist_fliesstext(PR_TEXT) and not ist_fliesstext(LADEN)
    for code in ("SELECT name FROM kunden\nWHERE ort IS NOT NULL\nORDER BY name;\n", "# die Summe der Werte mit Steuer\nx = 1\nreturn a if b else c\n",
                 "REPORT ztest.\nLOOP AT p_table INTO ls_table.\n  WRITE ls_table-name.\nENDLOOP.\n"):
        assert not ist_fliesstext(code), code


@pytest.mark.parametrize("auftrag, nur_text", [
    ("Bitte so, dass ich es kopieren kann", True), ("Gib mir den Text zum Kopieren.", True), ("Give it to me so I can copy it", True),
    ("Schreibe mir eine Commit-Nachricht", True), ("Write a pull request description for this", True), ("Formuliere eine Mail an den Kunden", True),
    ("Schreibe ein Skript zum Kopieren von Dateien", False), ("Kopiere die Funktion summe nach b.js", False),
    ("Erstelle ein Textfeld für den Namen", False), ("Schreibe eine Funktion, die einen Text kürzt", False),
    ("Schreibe den Text in eine Datei", False), ("Erstelle notizen.md mit dem Text", False), ("Ändere den Text auf dem Button", False),
    ("Create a post handler", False), ("Baue eine Nachricht in main.js ein", False)])
def test_what_counts_as_text_for_the_user(auftrag, nur_text):
    assert will_nur_text(auftrag) == nur_text


def test_copying_and_text_files():
    assert not will_kopieren("Der Nutzer soll Dateien kopieren") and will_textdatei("Lege eine neue Datei mit dem Text an")
    assert not will_textdatei("Schreibe einen Text über die geänderten Dateien")
