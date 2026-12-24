"""Deutsch und Englisch: Umschaltung, Platzhalter und Vollständigkeit der Übersetzungen."""
import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from kern import config, geplant, github, guard, lauf, sprache

KERN = Path(sprache.__file__).parent
UI = KERN / "ui"
TEXTE = json.loads((KERN / "texte_en.json").read_text(encoding="utf-8"))
OBERFLAECHE = json.loads((UI / "en.json").read_text(encoding="utf-8"))


@pytest.fixture
def englisch(monkeypatch):
    monkeypatch.setenv("KERN_SPRACHE", "en")


def _aufrufe():
    """(Datei, Zeile, Text) aller Texte, die im Code übersetzt werden."""
    for f in KERN.glob("*.py"):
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
    p = sprache.tief(config.PROFILES, "label", "text")
    assert p[0]["label"] == "Very thorough" and p[0]["id"] == config.PROFILES[0]["id"]
    assert config.PROFILES[0]["label"] == "Sehr gründlich"              # die Tabelle selbst bleibt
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
