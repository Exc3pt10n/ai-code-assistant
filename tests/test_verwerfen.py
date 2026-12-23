"""Bericht vom 23.12.2026, 12:48 Uhr: „git checkout -- main.js“ verwarf das Refactoring des Auftrags davor, und ein Skript
hinterließ doppelte Zeilenenden, die kein Test bemerkte."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import verworfene_pfade  # noqa: E402
from test_core import FakeBackend, _git_pair, settings  # noqa: E402


@pytest.fixture
def tb(tmp_path):
    a, _ = _git_pair(tmp_path)
    p = Project(str(a))
    p.refresh()
    t = Agent(p, FakeBackend([]), settings(tmp_path, permission_mode="alles"), lambda e: None).toolbox
    (a / "app.py").write_text("x = 'aus dem Auftrag davor'\n", encoding="utf-8")
    return t


@pytest.mark.parametrize("befehl, pfade", [
    ("git checkout -- main.js && python do_split.py", ["main.js"]), ("git checkout HEAD -- lib/a.js b.js", ["lib/a.js", "b.js"]),
    ("npm test; git restore .\\lib\\a.js 2>nul", ["lib/a.js"]), ("git restore --source HEAD~1 'a b.js'", ["a b.js"]),
    ("git restore --staged a.js", []), ("git checkout -b neu", []), ("git checkout -q main", []), ("git stash", []),
    ('git commit -m "git checkout -- a"', []), ("git status", [])])
def test_which_paths_are_reset(befehl, pfade):
    assert verworfene_pfade(befehl) == pfade


def test_uncommitted_work_is_not_thrown_away_silently(tb):
    datei, cmd = Path(tb.project.root) / "app.py", "git checkout -- app.py"
    r = tb.t_run_command(cmd)
    assert not r.ok and "Not run" in r.text and "app.py" in r.text and "davor" in datei.read_text(encoding="utf-8")
    assert "restore_file" not in r.text                            # in diesem Auftrag noch nicht geändert
    tb.t_read_file("app.py")
    assert tb.t_write_file("app.py", "x = 'zweiter Versuch'\n").ok
    r = tb.t_run_command(cmd)                                      # neuer Stand: neue Warnung, jetzt mit Ausweg
    assert not r.ok and "restore_file for app.py" in r.text
    assert tb.t_restore_file("app.py").ok and "davor" in datei.read_text(encoding="utf-8")
    assert tb.t_run_command(cmd).ok and datei.read_text(encoding="utf-8") == "x = 1\n"      # ausdrücklich noch einmal


def test_other_git_commands_run(tb):
    assert tb.t_run_command("git checkout -b neu").ok
    assert "Not run" not in tb.t_run_command("git checkout -- gibtsnicht.py").text


def test_double_line_endings_are_reported(tmp_path):
    alt, neu = "a\r\nb\r\n", "a\r\nb\r\r\nc\r\r\n"
    (tmp_path / "x.txt").write_bytes(neu.encode())
    used, issues = lint.check(tmp_path, {"x.txt": (alt, neu)})
    assert used == ["Zeilenenden"] and issues[0].line == 2 and issues[0].msg.startswith("2 lines")
    assert not lint.check(tmp_path, {"x.txt": (alt, alt + "c\r\n")})[1]
    assert not lint.check(tmp_path, {"x.txt": (neu, neu + "d\r\n")})[1]                      # war schon vorher so
