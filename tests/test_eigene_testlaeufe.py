"""Vergleich vom 25.12.2026: Testläufe, die das Modell selbst startet, zählten auf der Ergebniskarte nicht."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

TEST = "import unittest\nfrom a import f\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n        self.assertEqual(f(1), 2)\n"
LIES = ("read_file", {"path": "a.py"})
GUT = ("edit_file", {"path": "a.py", "old_text": "return x", "new_text": "return x + 1"})
SCHLECHT = ("edit_file", {"path": "a.py", "old_text": "return x", "new_text": "return x + 2"})
BESSER = ("edit_file", {"path": "a.py", "old_text": "return x + 2", "new_text": "return x + 1"})
README = ("write_file", {"path": "README.md", "content": "# Hallo\n"})


def _lauf(tmp_path, schritte):
    root = tmp_path / "p"
    (root / "tests").mkdir(parents=True)
    (root / "a.py").write_text("def f(x):\n    return x\n", encoding="utf-8")
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (root / "tests" / "test_a.py").write_text(TEST, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    cmd = p.detect_test_command()
    ev = []
    schritte = [("run_command", {"command": s.format(cmd)}) if isinstance(s, str) and "{0}" in s else s for s in schritte]
    a = Agent(p, FakeBackend(schritte + ["Fertig."] * 6),
              settings(tmp_path, permission_mode="alles", selftest=False, lint=False, beweis=True), ev.append)
    a.settings.values["unattended"] = True             # nur vormerken, nicht gleich im Hintergrund prüfen
    a.run_turn("Ändere f in a.py so, dass 1 dazukommt")
    selbst = sum("prüft die Änderung selbst" in e.get("text", "") for e in ev if e.get("type") == "notice")
    return a, next(e["result"] for e in ev if e.get("type") == "turn_end"), selbst


@pytest.mark.parametrize("schritte, selbst", [
    ([LIES, GUT, "{0}"], 0),                       # ganzer Testlauf: zählt, kein zweiter Lauf
    ([LIES, GUT, "{0} 2>&1"], 0),
    ([LIES, GUT, "{0}", README], 1),               # danach noch etwas geändert: die App prüft wie bisher nach
    ([LIES, GUT, "{0} 2>&1 | more"], 1),           # der Rückgabewert der Tests geht verloren
    ([LIES, GUT, "{0} tests"], 1),                 # vielleicht nur ein Teil
    ([LIES, GUT], 1)])
def test_own_test_run_counts(tmp_path, schritte, selbst):
    a, erg, n = _lauf(tmp_path, schritte)
    assert (erg["check"], erg["ok"], n) == ("tests", True, selbst)
    assert a.beweis.offen and a.beweis.offen[1]       # damit gibt es auch einen Beweis


def test_red_tests_behind_a_pipe_are_found(tmp_path):
    _a, erg, n = _lauf(tmp_path, [LIES, SCHLECHT, "{0} 2>&1 | more"])
    assert (erg["check"], erg["ok"]) == ("tests", False) and n >= 1


def test_green_run_replaces_an_earlier_red_result(tmp_path):
    _a, erg, n = _lauf(tmp_path, [LIES, SCHLECHT, "Fertig.", BESSER, "{0}"])
    assert (erg["check"], erg["ok"], n) == ("tests", True, 1)
