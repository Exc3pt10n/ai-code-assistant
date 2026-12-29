"""Neuer Chat mit Kurzfassung nach dem Mergen, und ein zweiter Testlauf nach einer Störung im Internet."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import SUMMARY_MARK, Agent  # noqa: E402
from kern.project import netzfehler  # noqa: E402
from kern.server import App  # noqa: E402
from kern.tools import ToolResult, _VIEW_STEPS  # noqa: E402
from test_core import FakeBackend, _mkproj, settings  # noqa: E402

NOTIZEN = "- Rabatt in rechnung.py ab 50 Euro, Pull-Request 84 zusammengeführt\n- Offen: Anzeige im Menü"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    a = App(settings(tmp_path, model="m", permission_mode="alles"))
    a.open_project(str(p.root))
    for _ in range(200):
        if a.agent and not a.indexing:
            break
        __import__("time").sleep(0.05)
    a.agent.history += [{"role": "user", "content": "Ändere den Rabatt", "_turn": "a"}, {"role": "assistant", "content": "Erledigt."}]
    a.bus.publish({"type": "turn_start", "turn": "a", "text": "Ändere den Rabatt"})
    a.bus.publish({"type": "turn_end", "turn": "a", "stats": None, "result": None})
    a.save_session()
    return a


def test_new_chat_starts_with_the_notes_and_keeps_the_old_one(app):
    alt = app.session_id
    app.agent.backend = be = FakeBackend([NOTIZEN])
    app.new_chat_mit_kurzfassung()
    assert app.session_id != alt and not app.beschaeftigt() and "new conversation" in be.seen[0][0][0]["content"]
    assert [m["content"] for m in app.agent.history] == [SUMMARY_MARK + "\n" + NOTIZEN]
    ev = next(e for e in app.bus.log if e["type"] == "uebergabe")
    assert ev["von"] == alt and ev["titel"] == "Ändere den Rabatt" and ev["text"] == NOTIZEN
    assert len(app.sessions.load(alt)["history"]) == 2
    # Schon vor dem ersten Auftrag gespeichert; danach heißt der Chat nach dem Auftrag
    neu = app.session_id
    app.open_session(alt)
    app.open_session(neu)
    assert app.agent.history[0]["content"].endswith(NOTIZEN)
    app.bus.publish({"type": "turn_start", "turn": "b", "text": "Baue das Menü"})
    app.save_session()
    assert next(m["title"] for m in app.sessions.list() if m["id"] == neu) == "Baue das Menü"


def test_failed_summary_leaves_everything_as_it_is(app):
    alt = app.session_id
    app.agent.backend = FakeBackend([""])
    with pytest.raises(ValueError, match="nicht geklappt"):
        app.new_chat_mit_kurzfassung()
    assert app.session_id == alt and not app.beschaeftigt() and len(app.agent.history) == 2


def test_network_problem_is_tested_again(tmp_path, monkeypatch):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    events = []
    ag = Agent(p, FakeBackend([]), settings(tmp_path, permission_mode="alles"), events.append)
    ag.NETZ_PAUSE = 0
    rot = ToolResult("1 failing\nError: Request failed with status code 429", "Exit 1", ok=False)
    for antworten, laeufe in (([rot, ToolResult("ok", "Exit 0")], 2), ([rot, rot], 2),
                              ([ToolResult("AssertionError: 1 != 2", "Exit 1", ok=False)], 1)):
        rest, n = list(antworten), []
        monkeypatch.setattr(ag, "_run_step", lambda *a: n.append(1) or rest.pop(0))
        r = ag._tests_fahren("t", "npm test", True, [])
        assert len(n) == laeufe and r is antworten[-1]
    assert sum("Störung im Internet" in e.get("text", "") for e in events) == 2


@pytest.mark.parametrize("text, ja", [
    ("Could not get io-package.json schema: Request failed with status code 429", True), ("Error: getaddrinfo ENOTFOUND github.com", True),
    ("AssertionError: expected 429 to equal 430", False), ("✓ returns 503 items", False)])
def test_recognizes_network_problems(text, ja):
    assert bool(netzfehler("a\n" + text + "\nb")) is ja


def test_model_knows_that_the_browser_starts_empty():
    assert "starts with an empty browser, without input" in _VIEW_STEPS
