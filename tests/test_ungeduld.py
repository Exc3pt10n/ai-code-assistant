"""0.30.57: Nicht anhalten, solange es vorangeht (Bericht vom 27.12.2026, 16:15 Uhr).

Refactoring von kecontact: vorher alles grün, zwei Teile, in jedem ein paar rote Tests, jedes Mal behoben. Die App zählte
alle roten Läufe zusammen, sprach von „im Kreis“ und hielt nach 79 Schritten an, als der letzte Fehler gerade behoben war."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from test_core import FakeBackend, _mkproj, settings  # noqa: E402

GRUEN = "  79 passing (10ms)\n  61 passing (330ms)"
# Ausgaben aus dem Bericht, je Stand von a.py
BERICHT = [GRUEN, "  76 passing (2s)\n  3 failing\n      AssertionError: expected Set{ 'a' } to deeply equal Set{ 'b' }",
           "  76 passing (2s)\n  3 failing\n      Error: Timeout of 2000ms exceeded.", GRUEN,
           "  78 passing (12ms)\n  1 failing\n      AssertionError: expected [] to deeply equal [ +0 ]",
           "  78 passing (10ms)\n  1 failing\n      AssertionError: expected +0 to equal 1", GRUEN]
GLEICH = "  78 passing (9ms)\n  1 failing\n      AssertionError: expected [] to deeply equal [ +0 ]"

# Das Testprogramm gibt aus, was zum Stand w von a.py gehört. Der Filter dahinter endet wie findstr immer mit 0.
TEST = "import a, sys\nt = open('aus.txt', encoding='utf-8').read().split('#')\nprint(t[min(a.w, len(t) - 1)])\nsys.exit('failing' in t[min(a.w, len(t) - 1)])\n"
FILTER = "import sys\nsys.stdout.write(sys.stdin.read())\n"
LIES = ("read_file", {"path": "a.py"})


def _aendern(i):
    return ("edit_file", {"path": "a.py", "old_text": f"w = {i}", "new_text": f"w = {i + 1}"})


def _test(filter=True):
    return ("run_command", {"command": f'"{sys.executable}" -B test_lauf.py' + (f' | "{sys.executable}" durch.py' if filter else "")})


def _lauf(tmp_path, ausgaben, schritte, text="Führe bitte ein Refactoring durch.", **mehr):
    p = _mkproj(tmp_path / "p", {"a.py": "w = 0\n", "test_lauf.py": TEST, "durch.py": FILTER, "aus.txt": "#".join(ausgaben)})
    ev = []
    be = FakeBackend(list(schritte))
    st = settings(tmp_path, **{"permission_mode": "alles", "selftest": False, "lint": False, "rule_review": False, "steps_auto": True, **mehr})
    ag = Agent(p, be, st, ev.append)
    ag.run_turn(text)
    return ag, be, [e["text"] for e in ev if e["type"] == "notice"]


@pytest.mark.parametrize("filter", [True, False])
def test_run_from_the_report_is_not_stopped(tmp_path, filter):
    schritte = [LIES, _test(filter)]
    for i in range(len(BERICHT) - 1):
        schritte += [_aendern(i), _test(filter)]
    ag, be, notes = _lauf(tmp_path, BERICHT, schritte + ["Fertig."] * 3, max_steps=5)
    assert (ag.project.root / "a.py").read_text(encoding="utf-8") == f"w = {len(BERICHT) - 1}\n", notes
    assert not any("im Kreis" in n or "nicht mehr voranging" in n or "ohne Erfolg" in n for n in notes), notes
    assert ag.history[-1]["content"] == "Fertig."


def test_real_loop_is_still_stopped(tmp_path):
    schritte = [LIES, _test()]
    for i in range(20):
        schritte += [_aendern(i), _test()]
    _ag, be, notes = _lauf(tmp_path, [GRUEN] + [GLEICH] * 21, schritte + ["Fertig."], max_steps=5)
    assert any("im Kreis" in n for n in notes) and any("nicht mehr voranging" in n for n in notes), notes
    assert len(be.seen) < 20


def test_always_another_failure_does_not_go_on_forever(tmp_path):
    woerter = "eins zwei drei vier acht neun zehn elf gelb rot blau lila grau weiss warm kalt nass hell laut leise".split()
    schritte = [LIES, _test()]
    for i in range(20):
        schritte += [_aendern(i), _test()]
    _ag, be, notes = _lauf(tmp_path, [GRUEN] + [f"  78 passing\n  1 failing\n   Error: {w} fehlt" for w in woerter],
                           schritte + ["Fertig."], max_steps=5)
    assert any("nicht mehr voranging" in n for n in notes) and be.script, notes


def _agent(tmp_path):
    ag = Agent(_mkproj(tmp_path / "p", {"a.py": "w = 0\n"}), FakeBackend([]), settings(tmp_path), lambda e: None)
    ag._prog = {"best": None, "at": -1, "stuck": 0}
    staende = iter(range(1000))
    ag._files_state = lambda nur_code=False: str(next(staende))          # vor jedem Lauf wurde etwas geändert
    return ag


def test_single_green_test_file_does_not_hide_a_loop(tmp_path):
    ag = _agent(tmp_path)
    for _ in range(4):
        ag._note_progress(GLEICH)
        ag._note_progress("  5 passing (3ms)")
    assert ag._prog["stuck"] == 3
    ag._note_progress(GRUEN)
    assert ag._prog["stuck"] == 0


def test_closer_look_at_the_same_result_is_free_once(tmp_path):
    ag = _agent(tmp_path)
    ag._files_state = lambda nur_code=False: "gleich"
    ag._note_progress(GLEICH)
    ag._note_progress(GLEICH + "\n      at Context.<anonymous> (main.test.js:283:41)")
    assert ag._prog["stuck"] == 0
    ag._note_progress(GLEICH)
    ag._note_progress(GLEICH)
    assert ag._prog["stuck"] == 2


def test_unchecked_change_is_checked_before_stopping(tmp_path):
    # Dreimal gleich rot, dann die richtige Änderung genau an der Grenze: Das alte Ergebnis darf nicht entscheiden
    schritte = [LIES, _test()]
    for i in range(6):
        schritte += [_aendern(i), _test()]
    schritte += [_aendern(6), _test()]
    ausgaben = [GRUEN] + [GLEICH] * 6 + [GRUEN]
    _ag, be, notes = _lauf(tmp_path, ausgaben, schritte + ["Fertig."] * 3, max_steps=14)
    assert any("noch nicht geprüft" in n for n in notes) and not any("nicht mehr voranging" in n for n in notes), notes


def test_filtered_red_tests_do_not_count_as_passed(tmp_path):
    ag, _be, _notes = _lauf(tmp_path, [GRUEN, GLEICH, GLEICH], [LIES, _aendern(0), _test(), "Fertig."] + ["Fertig."] * 5, lint=True)
    tools = [str(m["content"]) for m in ag.history if m["role"] == "tool"]
    assert any("[exit code 0" in t and "1 failing" in t for t in tools)          # so sah es im Bericht aus
    assert not any("the tests pass" in t for t in tools) and not ag._ok_runs


@pytest.mark.parametrize("befehl, text, rot", [
    ('npm test 2>&1 | findstr "failing"', "  1 failing", True), ("npm test 2>&1", "  1 failing", False),
    ("npm test | tail -5", "Tests:       2 failed, 9 passed, 11 total", True), ("pytest -q | tail -1", "1 failed, 9 passed in 2.1s", True),
    ("pytest -q | tail -1", "9 passed in 2.1s", False), ("npm test | tail", "  9 passing\nretry: 2 failed logins", False),
    ("type notiz.txt | more", "  1 failing", False)])
def test_red_result_behind_a_filter(tmp_path, befehl, text, rot):
    from kern.tools import ToolResult
    assert _agent(tmp_path)._verdeckt_rot(befehl, ToolResult(text, "ok", True)) == rot


def test_two_changes_per_attempt_are_not_four_attempts(tmp_path):
    zwei = [("write_file", {"path": "a.py", "content": f"w = 1  # {i}\n"}) for i in range(2)]
    text = "Behebe den roten Test"
    ag, _be, notes = _lauf(tmp_path, [GLEICH, GLEICH], [LIES, _aendern(0), _test(), *zwei, _test(), *zwei, "Fertig."] + ["Fertig."] * 5, text)
    assert not any("ohne Erfolg" in n for n in notes), notes
    ag, _be, notes = _lauf(tmp_path / "x", [GLEICH, GLEICH], [LIES, _aendern(0), _test(), *([zwei[0], _test(), zwei[1], _test()] * 2), "Fertig."]
                           + ["Fertig."] * 5, text)
    assert sum("ohne Erfolg" in n for n in notes) == 1, notes


# ---------- Bericht vom 27.12.2026, 16:41 Uhr ----------
def test_looking_into_a_test_file_is_not_a_test_run(tmp_path, monkeypatch):
    from kern import lint
    monkeypatch.setattr(lint, "check", lambda root, changes, **kw: (["tsc"], [lint.Issue("tsc", "a.py", 1, "X", "fehlt")]))
    suchen = ("run_command", {"command": f'"{sys.executable}" -c "print(\'main.test.js\')"'})
    ag, _be, _notes = _lauf(tmp_path, [GRUEN, GRUEN], [LIES, _aendern(0), suchen, ("run_command", {"command": _test(False)[1]["command"] + " test"})] + ["Fertig."] * 5, lint=True)
    tools = [str(m["content"]) for m in ag.history if m["role"] == "tool"]
    assert ["the tests pass" in t for t in tools] == [False, False, False, True]


@pytest.mark.parametrize("name, mahnung", [("run_in_linux", False), ("read_file", True)])
def test_running_commands_is_not_reading(tmp_path, monkeypatch, name, mahnung):
    from kern.tools import Toolbox, ToolResult
    echt, n = Toolbox.run, iter(range(1000))
    monkeypatch.setattr(Toolbox, "run", lambda self, w, a: ToolResult(f"Ausgabe {next(n)}", "ok", True) if w == name else echt(self, w, a))
    schritte = [(name, {"command": f"echo {i}", "path": f"d{i}.py"}) for i in range(40)]
    ag, _be, _notes = _lauf(tmp_path, [GRUEN], schritte + ["Läuft."] * 3, "Bitte teste den Adapter in einer echten ioBroker Instanz.", max_steps=60)
    assert any("without changing a file" in str(m["content"]) for m in ag.history) == mahnung
