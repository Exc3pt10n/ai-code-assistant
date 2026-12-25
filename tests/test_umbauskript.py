"""Bericht vom 23.12.2026: Refactoring einer Datei mit 3440 Zeilen, nach 86 Schritten nichts geändert.

Eine Bearbeitung scheiterte an zwei ausgelassenen Zeilen, die App zeigte nur die Gliederung, das Modell schrieb ein Umbau-Skript
und reparierte es bis zum Schluss. Der Hinweis „du drehst dich im Kreis“ kam im letzten Schritt."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import ohne_wiederholung  # noqa: E402
from kern.backends import dreht_sich  # noqa: E402
from kern.tools import _stelle  # noqa: E402
from test_schritte import agent, notices, read  # noqa: E402

KOPF = ("// Kopf\r\nconst utils = require('core');\r\n\r\n// Load your modules here\r\nconst dgram = require('dgram');\r\n"
        "const axios = require('axios');\r\n" + "".join(f"function f{i}() {{ return {i}; }}\r\n" for i in range(400)))


def test_failed_edit_shows_what_differs(tmp_path):
    ag, _, _ = agent(tmp_path, [])
    f = ag.project.root / "main.js"
    f.write_bytes(KOPF.encode())
    ag.project.refresh()
    alt = "const utils = require('core');\nconst dgram = require('dgram');\nconst axios = require('axios');"
    r = ag.toolbox.t_edit_file("main.js", alt, "x")
    assert not r.ok and "    4| // Load your modules here" in r.text and "never the cause" in r.text
    assert "missing or different in your old_text:\n3| \n4| // Load" in r.text and len(r.text) < 2000
    # Mit dem gezeigten Text klappt es, und die Zeilenenden bleiben
    r = ag.toolbox.t_edit_file("main.js", "const dgram = require('dgram');\nconst axios = require('axios');", "const neu = 1;\nconst zwei = 2;")
    assert r.ok and b"here\r\nconst neu = 1;\r\nconst zwei = 2;\r\nfunction f0" in f.read_bytes()


def test_place_is_only_named_when_it_is_clear():
    text = "\n".join(f"zeile nummer {i}" for i in range(500))
    assert _stelle(text, "gibt es nicht\nauch nicht") == "" and _stelle(text, "}\n)") == ""
    assert _stelle(text, "zeile nummer 5\nganz\nanders\nund mehr\nnoch etwas") == ""        # nur eine von fünf passt
    out = _stelle(text, "zeile nummer 300\nzeile nummer 301 falsch\nzeile nummer 302")
    assert "around line 301" in out and "302| zeile nummer 301" in out and "zeile nummer 301 falsch" in out


SKRIPT = "const fs = require('fs');\nlet s = fs.readFileSync('gross.js', 'utf8');\nfs.writeFileSync('gross.js', s);\n"


def lauf(n):
    return ("run_command", {"command": f"node umbau.js {n} && exit 1 || exit 1"})


def test_one_off_script_is_given_up_after_two_failures(tmp_path):
    ag, be, ev = agent(tmp_path, [read(1, 40), ("write_file", {"path": "umbau.js", "content": SKRIPT}), lauf(1), lauf(2), lauf(3), "Ende."],
                       max_steps=20)
    ag.run_turn("Bitte führe ein Code Refactoring durch.")
    hinweise = [m["content"] for m in ag.history if "one-off script" in str(m.get("content"))]
    assert len(hinweise) == 1 and "change gross.js directly with edit_file" in hinweise[0] and "failed 2 times" in hinweise[0]
    assert sum("Umbau-Skript" in n for n in notices(ev)) == 1


@pytest.mark.parametrize("text, inhalt", [
    ("Schreib mir ein Skript umbau.js, das gross.js umbaut.", SKRIPT),                    # so verlangt
    ("Bitte führe ein Code Refactoring durch.", "console.log(require('./gross.js'));\n"),   # schreibt nichts
    ("Bitte führe ein Code Refactoring durch.",                                           # Test: schreibt nur Testdaten
     "const g = require('./gross.js');\nrequire('fs').writeFileSync('daten.txt', 'x');\nprocess.exit(1);\n")])
def test_other_scripts_may_be_repaired(tmp_path, text, inhalt):
    ag, be, ev = agent(tmp_path, [read(1, 40), ("write_file", {"path": "umbau.js", "content": inhalt}), lauf(1), lauf(2), lauf(3), "Ende."],
                       max_steps=20)
    ag.run_turn(text)
    assert not any("one-off script" in str(m.get("content")) for m in ag.history)


def test_circle_hint_at_the_limit_leaves_time_to_react(tmp_path):
    ag, be, ev = agent(tmp_path, [read(1, 50), read(51, 100), read(101, 150)] + [read(1, 50)] * 5 + [
        ("edit_file", {"path": "gross.js", "old_text": "const a1 = 1;", "new_text": "const eins = 1;"}), "Fertig."],
                       max_steps=4)            # mit den Lese-Schritten endet das Limit genau beim Hinweis
    ag.run_turn("Benenne in gross.js die Konstante a1 um.")
    assert any("im Kreis" in n for n in notices(ev))
    assert "const eins = 1;" in (ag.project.root / "gross.js").read_text(encoding="utf-8")


def test_stalled_run_does_not_blame_the_step_limit(tmp_path):
    script = [("write_file", {"path": "neu.js", "content": "const a = 1;\n"}), read(1, 60)] + [read(1 + i, 60 - i) for i in range(1, 25)]
    ag, be, ev = agent(tmp_path, script, max_steps=12)
    ag.run_turn("Ergänze eine Datei neu.js mit einer Konstanten.")
    assert any("nicht mehr voranging" in n for n in notices(ev)) and not any("Schrittlimit" in n for n in notices(ev)), notices(ev)
    assert any(e["type"] == "choices" and "kommt nicht weiter" in e["question"] for e in ev)


def test_repeated_plans():
    liste = [f"- getMethode{i}: nach lib/helfer.js auslagern" for i in range(35)]
    plan = "\n".join(["Plan:"] + liste + ["Noch einmal:"] + liste + ["Und:"] + liste + ["Hm"])
    assert dreht_sich(plan) and not dreht_sich("\n".join(["Plan:"] + liste + ["Noch einmal:"] + liste))
    kurz = ohne_wiederholung(plan)
    assert kurz.count("getMethode7:") == 1 and "Und:" in kurz
    code = "if (a) {\n    return false;\n}\nif (b) {\n    return false;\n}"
    assert ohne_wiederholung(code) == code
