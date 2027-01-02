"""Deutsch und Englisch: Umschaltung, Platzhalter und Vollständigkeit der Übersetzungen."""
import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from kern import aufgaben, changelog, compare, geplant, github, guard, lauf, sprache

KERN = Path(sprache.__file__).parent
UI = KERN / "ui"
TEXTE = json.loads((KERN / "texte_en.json").read_text(encoding="utf-8"))
OBERFLAECHE = json.loads((UI / "en.json").read_text(encoding="utf-8"))


@pytest.fixture
def englisch(monkeypatch):
    monkeypatch.setenv("KERN_SPRACHE", "en")


def _aufrufe():
    """(Datei, Zeile, Text) aller Texte, die im Code übersetzt werden."""
    for f in [*KERN.glob("*.py"), *KERN.glob("plugins/**/*.py"), KERN / "aufgaben" / "__init__.py"]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "sprache.t" and n.args:
                yield from ((f.name, c.lineno, c.value, len(n.args) - 1) for c in [n.args[0]]
                            if isinstance(c, ast.Constant))


def test_every_message_is_translated():
    fehlt = [f"{f}:{z} {t!r}" for f, z, t, _ in _aufrufe() if t not in TEXTE]
    assert not fehlt, "Übersetzung fehlt in kern/texte_en.json:\n" + "\n".join(fehlt)


def test_german_text_only_uses_given_values():
    for f, z, t, n in _aufrufe():
        assert all(int(i) < n for i in re.findall(r"\{(\d+)\}", t)) or n == 0, f"{f}:{z}"


@pytest.mark.parametrize("texte", [TEXTE, OBERFLAECHE], ids=["kern", "oberflaeche"])
def test_translations_use_only_known_placeholders(texte):
    for de, en in texte.items():
        assert en.strip() or de in ("Uhr",), de          # „um 8:00 Uhr“
        assert set(re.findall(r"\{(\d+)", en)) <= set(re.findall(r"\{(\d+)", de)) or "Formatierung abweicht" in de, de
        # Leerzeichen und Umbrüche am Rand gehören zum Zusammensetzen der Sätze
        assert de[:1].isspace() == en[:1].isspace() and de[-1:].isspace() == en[-1:].isspace(), de


def test_choice_of_language(monkeypatch):
    monkeypatch.delenv("KERN_SPRACHE")
    monkeypatch.setattr(sprache, "_gewaehlt", "auto")
    monkeypatch.setattr(sprache, "vom_system", lambda: "en")
    assert sprache.aktuell() == "en"
    sprache.setzen("de")
    assert sprache.aktuell() == "de" and sprache.t("Neuer Chat") == "Neuer Chat"
    sprache.setzen("en")
    assert sprache.t("Neuer Chat") == "New chat"
    sprache.setzen("quatsch")
    assert sprache.aktuell() == "en"                    # wie automatisch


def test_values_plural_and_numbers(englisch):
    assert sprache.t("{0} Treffer", 1) == "1 match" and sprache.t("{0} Treffer", 12) == "12 matches"
    assert sprache.t("Lese {0}{1}", "{0}", "") == "Read {0}"           # Werte werden nicht noch einmal ersetzt
    assert sprache.t("gibt es nicht {0}", 5) == "gibt es nicht 5"       # ohne Übersetzung bleibt der deutsche Text
    assert sprache.zahl("1.5") == "1.5" and sprache.tausend(24576) == "24,576"


def test_german_numbers():
    assert sprache.zahl("1.5") == "1,5" and sprache.tausend(24576) == "24.576"


def test_tables_and_reasons(englisch, tmp_path):
    assert guard.check("git push", tmp_path) == ("ask", "uploads changes to GitHub")
    tabelle = [{"id": "x", "label": "Modelle suchen", "text": "Neuer Chat"}]
    assert sprache.tief(tabelle, "text") == [{"id": "x", "label": "Modelle suchen", "text": "New chat"}]
    assert tabelle[0]["text"] == "Neuer Chat"                           # die Tabelle selbst bleibt
    assert sprache.t(geplant.STATUS["fehler"]) == "error"
    f = github.scan_text("a.py", 'password = "geheim-9x8y7z6w"')
    assert f and f[0]["kind"] == "Password/key in the code"
    assert not github.scan_text("a.py", 'password = "changeme"')


def test_rejection_is_recognised_in_both_languages():
    for s in ("abgelehnt", "rejected – stopped", "blocked: x", "Answer only – no change"):
        assert sprache.beginnt(s, *lauf._ABGELEHNT)
    assert not sprache.beginnt("Exit 1 rejected", *lauf._ABGELEHNT)


def test_ui_translation_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    js = f"""const {{i18nMachen}} = require({json.dumps(str(UI / "i18n.js"))});
      const E = i18nMachen(require({json.dumps(str(UI / "en.json"))})), D = i18nMachen(null), n = 3, m = "<b>Modelle</b>";
      console.log(JSON.stringify([E("Modelle"), D("Modelle"), D`${{n}} Zeilen`, E("gibt es nicht"), D`<i>${{m}}</i>`]));"""
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    assert json.loads(r.stdout) == ["Models", "Modelle", "3 Zeilen", "gibt es nicht", "<i><b>Modelle</b></i>"]


# ---------------------------------------------------------------- Was ist neu, Modellvergleich
def _nr(v):
    return tuple(int(x) for x in v.split("."))


def test_changelog_has_english_section_for_every_version():
    en = {s["version"]: s for s in changelog.sections(changelog.PATH_EN.read_text(encoding="utf-8"))}
    de = [s for s in changelog.sections() if _nr(s["version"]) >= (0, 28, 9)]
    fehlt = [s["version"] for s in de if s["version"] not in en]
    assert not fehlt, f"Abschnitt fehlt in kern/CHANGELOG.en.md: {fehlt}"
    assert all(en[s["version"]]["text"] and en[s["version"]]["text"] != s["text"] for s in de)


def test_whats_new_in_chosen_language(monkeypatch):
    assert "Oberfläche und Meldungen" in changelog.whats_new("0.28.10", "0.29.0")[0]["text"]
    monkeypatch.setenv("KERN_SPRACHE", "en")
    neu = changelog.whats_new("0.28.8", "0.29.0")
    assert [s["version"] for s in neu] == ["0.29.0", "0.28.10", "0.28.9"]
    assert "Interface and messages in English" in neu[0]["text"] and neu[0]["datum"] == "December 24, 2026"
    alt = changelog.whats_new("0.28.7", "0.28.8")
    assert "Falscher Alarm" in alt[0]["text"]                           # ohne Übersetzung bleibt der deutsche Abschnitt


def test_comparison_tasks_are_translated(englisch):
    for t in aufgaben.load(None) + compare.tasks_for("gross") + compare.tasks_for():
        assert "auftrag_en" not in t and not re.search(r"\b(und|nicht|Behebe|Schreibe|wird)\b", t["prompt"]), t["id"]


def test_english_tasks_name_the_same_code(monkeypatch):
    """Dateien, Funktionen und Klassen aus dem Auftrag müssen in der Übersetzung unverändert vorkommen."""
    de = {t["id"]: t["prompt"] for t in aufgaben.load(None) + compare.tasks_for("gross") + compare.tasks_for()}
    monkeypatch.setenv("KERN_SPRACHE", "en")
    for t in aufgaben.load(None) + compare.tasks_for("gross") + compare.tasks_for():
        code = set(re.findall(r"\b[\w/]+\.(?:py|js|php|sql|cs|abap)\b|\b\w+(?=\()|\b[a-zäöü]+_\w+\b", de[t["id"]]))
        assert not {c for c in code if c not in t["prompt"]}, t["id"]


def test_check_reasons_are_translated(monkeypatch):
    text = "FEHLER: 1. Oktober: ist \"01.09.2024\", erwartet \"01.10.2024\""
    assert aufgaben.begruendung(text) == text
    monkeypatch.setenv("KERN_SPRACHE", "en")
    assert aufgaben.begruendung(text) == "ERROR: October 1: is \"01.09.2024\", expected \"01.10.2024\""
    assert aufgaben.begruendung("OK: 6 Prüfungen bestanden") == "OK: 6 checks passed"
    fehlt = []
    for f in [*KERN.glob("aufgaben*/*/pruefung/*"), *KERN.glob("aufgaben_gross/_pruefung*.py")]:
        for name in re.findall(r"\b(?:P|pruefe|pruefung)\(\s*[\"']([^\"'\n]{4,})[\"']", f.read_text(encoding="utf-8")):
            if aufgaben.begruendung(name) == name and name not in ("rechnung_text", "pygmentize -F removecomments", "Entfernen", "leer", "VERSANDFREI"):
                fehlt.append(f"{f.parent.parent.name}: {name}")
    assert not fehlt, "Übersetzung fehlt in kern/aufgaben/pruefung_en.json:\n" + "\n".join(fehlt)


def test_question_task_accepts_english_answer(tmp_path):
    task = next(t for t in compare.TASKS if t["id"] == "frage")
    compare.write_project(tmp_path, compare.start_files(task))
    assert compare.grade(task, tmp_path, "Due dates on a weekend move to Monday.")[0]
    assert not compare.grade(task, tmp_path, "It adds 14 days.")[0]


def test_ui_gets_every_setting_it_can_change(tmp_path, monkeypatch):
    """Fehlt eine Einstellung im Zustand, zeigt die Oberfläche immer den Standardwert (gesehen bei „Sprache“)."""
    from kern import server
    from test_core import settings
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    app = server.App(settings(tmp_path))
    monkeypatch.setattr(app, "warmup", lambda: None)
    try:
        app.update_settings({"language": "en"})
        assert app.state()["settings"]["language"] == "en"
        app.update_settings({"language": "auto"})
        assert app.state()["settings"]["language"] == "auto"
    finally:
        sprache.setzen("auto")
    fehlt = server.EINSTELLBAR - set(app.state()["settings"]) - {"web_ollama_key", "ui_prefs"}   # Schlüssel geht nie zurück
    assert not fehlt, fehlt


def test_builtin_commands_are_translated():
    from kern import befehle
    for name, c in befehle.BUILTIN.items():
        for feld in ("beschreibung", "argumente", "text", "code"):
            assert not c.get(feld) or c[feld] in TEXTE, f"/{name}: {feld}"
