"""Sprint 19, G3: laufenden Auftrag lenken – Hinweis während der Arbeit."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

READ = ("read_file", {"path": "app.py"})


def edit(a, b):
    return ("edit_file", {"path": "app.py", "old_text": a, "new_text": b})


class Backend(FakeBackend):
    """(Hinweis, Antwort) im Drehbuch: Der Hinweis kommt, während das Modell diese Antwort schreibt."""
    agent = None

    def chat(self, model, messages, *a):
        if isinstance(self.script[0], dict):
            step = self.script.pop(0)
            for t in step["hints"]:
                self.agent.steer(t)
            if step.get("stop"):
                self.agent.stop()
            self.script.insert(0, step["then"])
        return super().chat(model, list(messages), *a)


def run(tmp_path, script, text="Setze x auf 2", queued=False, **kw):
    root = tmp_path / "p"
    root.mkdir()
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    events, be = [], Backend(script)
    kw = {"selftest": False, "rule_review": False, "chat_project": True, **kw}
    ag = be.agent = Agent(p, be, settings(tmp_path, permission_mode="alles", **kw), events.append)
    ag.queued = queued
    ag.run_turn(text)
    return root, ag, be, events


def states(events):
    return [e["status"] for e in events if e["type"] == "steer"]


def test_hint_reaches_the_next_step(tmp_path):
    root, ag, be, ev = run(tmp_path, [{"hints": ["Nimm lieber 3 statt 2"], "then": READ}, edit("x = 1", "x = 3"), "Fertig."])
    assert not any("lieber 3" in str(m) for m in be.seen[0][0])
    last = be.seen[1][0][-1]
    assert last["role"] == "user" and "Nimm lieber 3 statt 2" in last["content"] and "newer message wins" in last["content"]
    assert be.seen[1][0][:len(be.seen[0][0])] == be.seen[0][0]         # Anfang unverändert: Zwischenspeicher bleibt gültig
    assert (root / "app.py").read_text() == "x = 3\n" and states(ev) == ["waiting", "delivered"]
    end = [e for e in ev if e["type"] == "turn_end"][-1]
    assert end["error"] is None and "follow" not in end
    assert "lieber 3" in ag._task_text                                # auch „weiter“ kennt den Hinweis


def test_hint_during_final_answer_becomes_follow_up(tmp_path):
    _, ag, _, ev = run(tmp_path, [READ, edit("x = 1", "x = 2"), {"hints": ["Und y = 1 dazu", "bitte darunter"], "then": "Fertig."}])
    end = [e for e in ev if e["type"] == "turn_end"][-1]
    assert end["follow"] == "Und y = 1 dazu\n\nbitte darunter" and states(ev)[-2:] == ["late", "late"]
    with pytest.raises(ValueError):
        ag.steer("zu spät")


@pytest.mark.parametrize("kw", [{"queued": True}, {"stop": True}])
def test_hint_comes_back_after_stop_or_in_queue(tmp_path, kw):
    script = [READ, edit("x = 1", "x = 2"), {"hints": ["Noch was"], "then": "Fertig.", "stop": kw.get("stop")}]
    *_, ev = run(tmp_path, script, queued=kw.get("queued", False))
    end = [e for e in ev if e["type"] == "turn_end"][-1]
    assert "follow" not in end and states(ev)[-1] == "returned"


def test_question_can_become_a_task(tmp_path):
    root, _, _, ev = run(tmp_path, [{"hints": ["Ändere x jetzt gleich auf 2"], "then": READ}, edit("x = 1", "x = 2"), "Erledigt."],
                         text="Analysiere app.py und gib mir eine Übersicht")
    assert (root / "app.py").read_text() == "x = 2\n"


def test_read_only_stays_read_only(tmp_path):
    root, _, _, _ = run(tmp_path, [{"hints": ["Ändere x jetzt gleich auf 2"], "then": READ}, edit("x = 1", "x = 2"), "Geht nicht."],
                        text="Was macht app.py?", work_mode="chat")
    assert (root / "app.py").read_text() == "x = 1\n"


def test_hint_near_step_limit_gets_steps(tmp_path):
    root, _, _, ev = run(tmp_path, [READ, {"hints": ["Nimm 3"], "then": ("search", {"pattern": "x"})}, ("search", {"pattern": "x ="}),
                                    edit("x = 1", "x = 3"), "Fertig."], max_steps=3)
    assert (root / "app.py").read_text() == "x = 3\n"


def test_hint_survives_trimming(tmp_path):
    _, ag, _, _ = run(tmp_path, [READ, edit("x = 1", "x = 2"), "Fertig."])
    ag.history = [{"role": "user", "content": "Auftrag", "_turn": ag.turn_id},
                  {"role": "user", "content": "HINWEIS " + "h" * 900, "_steer": True}]
    for i in range(30):
        ag.history += [{"role": "assistant", "content": "", "tool_calls": [{"id": str(i), "function": {"name": "read_file", "arguments": {}}}]},
                       {"role": "tool", "tool_call_id": str(i), "content": "z" * 4000}]
    ag.settings.update(num_ctx=8192)
    out = ag._fit_history()
    hint = [m for m in out if str(m.get("content")).startswith("HINWEIS")]
    assert len(out) < 40 and hint and len(hint[0]["content"]) == 908


def test_commands_and_empty_hints_are_refused(tmp_path):
    _, ag, _, _ = run(tmp_path, ["Hallo."], text="Hallo")
    ag._steer_open, ag._stop = True, False
    for bad in ("", "   ", "/review"):
        with pytest.raises(ValueError):
            ag.steer(bad)


def test_server_runs_follow_up_in_same_chat(tmp_path, monkeypatch):
    from kern.server import App
    app = App(settings(tmp_path, model="m"))
    seen = []

    class A:
        busy = True
    app.agent = A()
    monkeypatch.setattr(app, "save_session", lambda: None)
    monkeypatch.setattr(app, "chat", seen.append)
    app._emit({"type": "turn_end", "turn": "t", "follow": "Weiter so"})
    time.sleep(0.25)
    assert not seen                                                   # erst, wenn der alte Auftrag wirklich fertig ist
    app.agent.busy = False
    for _ in range(40):
        if seen:
            break
        time.sleep(0.05)
    assert seen == ["Weiter so"]
    with pytest.raises(ValueError):
        app.steer("nichts läuft")
