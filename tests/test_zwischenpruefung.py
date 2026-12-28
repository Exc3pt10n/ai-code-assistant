"""PC-Test 0.28.6 vom 23.12.2026: Typfehler erst am Ende geprüft, falscher Alarm „ohne Erfolg“, „;“ unter Windows."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox, _rot_merken, adapt_command  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

UMBAU = "Mach ein Refactoring von a.py"


def _lauf(tmp_path, schritte, text=UMBAU, dateien=None, **mehr):
    root = tmp_path / "p"
    root.mkdir()
    for n, t in ({"lauf.py": "print('ok')\n"} | (dateien or {"a.py": "w = 0\n"})).items():
        (root / n).write_text(t, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    ev = []
    a = Agent(p, FakeBackend(schritte + ["Fertig."] * 6), settings(tmp_path, **{"permission_mode": "alles", "selftest": False, "lint": True, **mehr}), ev.append)
    a.run_turn(text)
    return a, [e["text"] for e in ev if e.get("type") == "notice"], [str(m.get("content")) for m in a.history if m["role"] == "tool"]


def _aendern(i):
    return ("edit_file", {"path": "a.py", "old_text": f"w = {i}", "new_text": f"w = {i + 1}"})


def _py(code):
    return ("run_command", {"command": f'"{sys.executable}" -c "{code}"'})


ROT = _py("raise SystemExit('test: ERROR main.test.js alt')")
GRUEN = ("run_command", {"command": f'"{sys.executable}" lauf.py test'})
LIES = ("read_file", {"path": "a.py"})


@pytest.mark.parametrize("schritte, alarm", [
    ([LIES, *map(_aendern, range(5))], False),                                                    # nichts ist rot
    ([LIES, ROT, *map(_aendern, range(5))], False),                                               # war schon vorher rot
    ([LIES, _aendern(0), ROT, GRUEN, *map(_aendern, range(1, 4))], False),                        # inzwischen grün
    ([LIES, _aendern(0), ROT, *map(_aendern, range(1, 5))], True)])                               # neu rot
def test_no_alarm_without_a_failing_check(tmp_path, schritte, alarm):
    _a, notes, tools = _lauf(tmp_path, schritte, lint=False)
    assert any("ohne Erfolg" in n for n in notes) == alarm == any("ONE small experiment" in t for t in tools)


def _pruefer(monkeypatch, antworten):
    rufe = []

    def check(root, changes, **kw):
        rufe.append(dict(changes))
        a = antworten.pop(0) if antworten else []
        return ["tsc"], [lint.Issue("tsc", "a.py", 3, "TS2448", m) for m in a]
    monkeypatch.setattr(lint, "check", check)
    return rufe


def test_type_errors_are_reported_right_after_green_tests(tmp_path, monkeypatch):
    rufe = _pruefer(monkeypatch, [["used before its declaration"], ["used before its declaration"], []])
    _a, notes, tools = _lauf(tmp_path, [LIES, _aendern(0), GRUEN, GRUEN, _aendern(1), GRUEN, _aendern(2), GRUEN])
    mit = [t for t in tools if "the tests pass, but tsc found" in t]
    assert len(mit) == 1 and "used before its declaration" in mit[0]         # einmal genannt, nicht bei jedem Lauf
    assert tools.index(mit[0]) == 2                                          # gleich beim ersten grünen Lauf
    assert len(rufe) == 4                                                    # je Stand einmal, dazu die Prüfung am Ende


def test_slow_type_check_waits_for_the_end(tmp_path, monkeypatch):
    rufe = _pruefer(monkeypatch, [])
    monkeypatch.setattr("kern.agent.LINT_ZWISCHEN_MAX", 0)
    _lauf(tmp_path, [LIES, _aendern(0), GRUEN, _aendern(1), GRUEN])
    assert len(rufe) == 1


def test_stop_at_the_limit_names_what_is_still_broken(tmp_path, monkeypatch):
    _pruefer(monkeypatch, [["fehlt noch"]])
    _a, notes, _t = _lauf(tmp_path, [LIES, *map(_aendern, range(8))], max_steps=3, steps_auto=False, unattended=True)
    assert any("fehlt noch" in n and "Das ist noch offen." in n for n in notes), notes


@pytest.mark.parametrize("vorher", [[], ["Fertig."]])                    # „Fertig.“: gemeldet, aber nicht behoben
def test_stop_in_a_circle_names_what_is_still_broken(tmp_path, monkeypatch, vorher):
    _pruefer(monkeypatch, [["fehlt noch"]] * 9)
    _a, notes, _t = _lauf(tmp_path, [LIES, _aendern(0), *vorher, *[LIES] * 30], unattended=True)
    halt = next(i for i, n in enumerate(notes) if "hat angehalten" in n)
    assert "fehlt noch" in notes[halt - 1] and "Das ist noch offen." in notes[halt - 1], notes


@pytest.mark.skipif(not shutil.which("tsc"), reason="tsc fehlt")
def test_shadowed_variable_from_the_report_with_real_tsc(tmp_path):
    alt = ("function getType(nr) {\n    const type = nr.slice(0, 2);\n    if (type === 'P2') {\n        return type;\n    }\n"
           "    return '';\n}\nmodule.exports = { getType };\n")
    cfg = json.dumps({"compilerOptions": {"checkJs": True, "allowJs": True, "noEmit": True, "strict": True, "noImplicitAny": False,
                                          "types": [], "skipLibCheck": True}, "include": ["a.js"]})
    aendern = ("edit_file", {"path": "a.js", "old_text": "    if (type === 'P2') {\n        return type;",
                             "new_text": "    if (nr) {\n        const type = type.trim();\n        return type;"})
    _a, _n, tools = _lauf(tmp_path, [("read_file", {"path": "a.js"}), aendern, GRUEN], "Mach ein Refactoring von a.js",
                          {"a.js": alt, "tsconfig.json": cfg}, language_server=False)
    assert "TS2448" in tools[2] and "used before" in tools[2]


def test_semicolon_becomes_a_chain_on_windows(tmp_path):
    def a(c, windows=True):
        return adapt_command(c, tmp_path, windows, lambda n: None)
    assert a("npm test 2>&1 | tail -8; node --check main.js && echo SYNTAX_OK") == "npm test 2>&1 & node --check main.js && echo SYNTAX_OK"
    assert a("npm test ;") == "npm test"
    for c in ('node -e "a(); b()"', "node -e 'a(); b()'", 'powershell -Command Get-Content x; dir', 'powershell -Command "a; b"',
              "set PATH=C:\\x; dir", "for %i in (1; 2) do echo %i", "echo a;b"):
        assert a(c) == c
    assert a("npm test ; dir", windows=False) == "npm test ; dir"


# ---------- PC-Test 0.28.7: erster vollständiger Lauf, zwei Reste ----------
def _eslint(ab, mehr=""):
    zeilen = "".join(f"  {ab + i}:80  error  Delete ␍  prettier/prettier\n" for i in range(30))
    return ("run_command", {"command": f'"{sys.executable}" lint.py {ab}'}), f"import sys\nsys.stdout.reconfigure(encoding='utf-8')\nprint({zeilen + mehr!r})\nsys.exit(1)\n"


@pytest.mark.parametrize("neu, alarm", [("", False), ("  7:1  error  wert is not defined  no-undef\n", True)])
def test_old_errors_on_other_lines_are_not_new(tmp_path, neu, alarm):
    vorher, skript = _eslint(1)
    nachher, skript2 = _eslint(41, neu)
    dateien = {"a.py": "w = 0\n", "lint.py": skript, "lint2.py": skript2}
    zweiter = ("run_command", {"command": nachher[1]["command"].replace("lint.py", "lint2.py")})
    _a, notes, tools = _lauf(tmp_path, [LIES, vorher, _aendern(0), zweiter, *map(_aendern, range(1, 5))], dateien=dateien, lint=False)
    assert any("ohne Erfolg" in n for n in notes) == alarm
    mit = [t for t in tools if "ONE small experiment" in t]
    assert len(mit) == alarm and (not alarm or ("wert is not defined" in mit[0] and "Delete" not in mit[0]))


def test_red_check_in_a_chain_stays_red():
    def m(c, original, windows=True):
        return _rot_merken(c, original, windows)
    assert m("npm test 2>&1 & node x.js", "npm test 2>&1; node x.js") == \
        'npm test 2>&1 || set "AICA_ROT=1" & node x.js || set "AICA_ROT=1" & if defined AICA_ROT exit 1'
    assert m("dir & npm test", "dir; npm test") == "dir & npm test"                      # letzter Befehl zählt ohnehin
    assert m("npm test & dir", "npm test & dir") == "npm test & dir"                     # so vom Modell gewollt
    assert m("npm test & dir", "npm test; dir", windows=False) == "npm test & dir"
    assert m('npm test & echo "a & b"', 'npm test; echo "a & b"').endswith('& echo "a & b" || set "AICA_ROT=1" & if defined AICA_ROT exit 1')


@pytest.mark.skipif(os.name != "nt", reason="nur Windows")
def test_chain_runs_to_the_end_and_reports_red(tmp_path):
    (tmp_path / "check_rot.py").write_text("print('rot'); raise SystemExit(3)\n")
    (tmp_path / "check_gut.py").write_text("print('gut')\n")
    p = Project(str(tmp_path))
    p.refresh()
    tb = Toolbox(p, settings(tmp_path, permission_mode="alles"), lambda *a: "ja", lambda: False)
    py = f'"{sys.executable}" tools\\..\\'
    (tmp_path / "tools").mkdir()
    rot, gut = f"{py}lint\\..\\check_rot.py", f"{py}lint\\..\\check_gut.py"
    (tmp_path / "lint").mkdir()
    r = tb.run("run_command", {"command": f"{rot}; echo danach"})
    assert not r.ok and "rot" in r.text and "danach" in r.text.split("]", 1)[1]
    r = tb.run("run_command", {"command": f"{gut}; echo danach"})
    assert r.ok and "danach" in r.text.split("]", 1)[1]
    r = tb.run("run_command", {"command": f"{gut}; {rot}"})
    assert not r.ok
    r = tb.run("run_command", {"command": "npm run check; echo danach"})                 # npm ist eine Batch-Datei
    assert not r.ok and "danach" in r.text.split("]", 1)[1]


def test_example_in_the_notice_ends_cleanly():
    from kern.agent import _beispiel
    assert _beispiel("a.py:1: fehlt.") == "a.py:1: fehlt"
    assert _beispiel("wort " * 40).endswith("wort …") and len(_beispiel("wort " * 40)) <= 122
