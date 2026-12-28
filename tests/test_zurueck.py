"""Sprint 19, G4: „Ab hier neu“ – Unterhaltung, Code oder beides zurücksetzen, abzweigen."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import checkpoint, zurueck  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.server import App  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def write(path, text):
    return ("write_file", {"path": path, "content": text})


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "heim"))
    root = tmp_path / "p"
    root.mkdir()
    for n in ("a", "b", "eigen"):
        (root / f"{n}.txt").write_text(f"{n}0\n", encoding="utf-8")
    a = App(settings(tmp_path, permission_mode="alles", selftest=False, rule_review=False, chat_project=True))
    a.project = Project(str(root))
    a.project.refresh()
    a.indexing = False
    a.backend = FakeBackend([])
    a.agent = a._make_agent(a.project)
    a.root = root
    return a


def turn(app, text, *script):
    app.backend.script += [*script, f"Antwort auf {text}"]
    app.agent.run_turn(text)
    return app.agent.turn_id


def types(app, kind):
    return [e for e in app.bus.log if e["type"] == kind]


def txt(app, name):
    p = app.root / f"{name}.txt"
    return p.read_text(encoding="utf-8").strip() if p.exists() else None


def three(app):
    return (turn(app, "Setze a auf eins", write("a.txt", "a1\n")),
            turn(app, "Setze a auf zwei und lege neu an", write("a.txt", "a2\n"), write("neu.txt", "neu\n")),
            turn(app, "Setze b auf drei", write("b.txt", "b3\n")))


def test_code_and_chat_go_back_before_the_message(app):
    t1, t2, t3 = three(app)
    (app.root / "eigen.txt").write_text("von mir\n", encoding="utf-8")
    info = app.rewind_info(t2)
    assert (info["later"], info["files"], info["mixed"], info["other"]) == (2, ["a.txt", "b.txt", "neu.txt"], [], ["eigen.txt"])
    r = app.rewind(t2, True, True, seen=info["files"])
    assert r["text"] == "Setze a auf zwei und lege neu an"
    assert [txt(app, n) for n in ("a", "b", "neu", "eigen")] == ["a1", "b0", None, "von mir"]
    assert zurueck.order(app.bus.log) == [t1] and list(app.agent.turn_changes) == [t1]
    assert not any("zwei" in str(m.get("content")) for m in app.agent.history)
    gespeichert = app.sessions.load(app.session_id)
    assert zurueck.order(gespeichert["events"]) == [t1] and gespeichert["turns"] == 1
    turn(app, "Und jetzt?")                                      # es geht normal weiter
    assert "Antwort auf Setze a auf eins" in str(app.backend.seen[-1][0])


def test_own_changes_to_the_same_file_are_shown_first(app):
    _, t2, _ = three(app)
    (app.root / "a.txt").write_text("a2 und von mir\n", encoding="utf-8")
    info = app.rewind_info(t2)
    assert info["mixed"] == ["a.txt"]
    (app.root / "neu.txt").unlink()                              # nach der Vorschau hat sich etwas geändert
    with pytest.raises(ValueError, match="noch einmal"):
        app.rewind(t2, True, False, seen=info["files"])
    assert txt(app, "a") == "a2 und von mir"


def test_change_between_two_tasks_is_not_ours(app):
    t1 = turn(app, "Setze a auf eins", write("a.txt", "a1\n"))
    (app.root / "eigen.txt").write_text("dazwischen\n", encoding="utf-8")
    turn(app, "Setze b auf zwei", write("b.txt", "b2\n"))
    info = app.rewind_info(t1)
    assert info["files"] == ["a.txt", "b.txt"] and info["other"] == ["eigen.txt"]


def test_files_changed_by_commands_are_reset_too(app):
    t1 = turn(app, "Führe den Befehl aus", ("run_command", {"command": "echo x> befehl.txt"}))
    assert app.rewind_info(t1)["files"] == ["befehl.txt"]


def test_code_only_keeps_chat_and_can_be_taken_back(app):
    t1, t2, t3 = three(app)
    app.rewind(t2, True, False, seen=app.rewind_info(t2)["files"])
    assert txt(app, "a") == "a1" and len(zurueck.order(app.bus.log)) == 3
    assert {e["turn"] for e in types(app, "undone")} == {t2, t3} and list(app.agent.turn_changes) == [t1]
    assert "reset these files" in app.agent.history[-1]["content"]
    point = types(app, "rewound")[0]["id"]
    app.rewind_undo(point)
    assert [txt(app, n) for n in ("a", "b", "neu")] == ["a2", "b3", "neu"]
    with pytest.raises(ValueError):
        app.rewind_undo(point)


def test_chat_only_keeps_files(app):
    _, t2, _ = three(app)
    app.rewind(t2, False, True)
    assert txt(app, "a") == "a2" and txt(app, "b") == "b3" and len(zurueck.order(app.bus.log)) == 1


def test_first_message_empties_the_chat(app):
    t1, *_ = three(app)
    sid = app.session_id
    app.rewind(t1, True, True, seen=app.rewind_info(t1)["files"])
    assert app.agent.history == [] and zurueck.order(app.bus.log) == [] and txt(app, "a") == "a0"
    assert sid not in [m["id"] for m in app.sessions.list()]


def test_fork_leaves_the_old_chat_alone(app):
    t1, t2, _ = three(app)
    old, hist = app.session_id, len(app.agent.history)
    app.agent.session_stats["kosten_usd"] = 0.5
    app.rewind(t2, False, False, fork=True)
    assert app.agent.session_stats["kosten_usd"] == 0            # der Abzweig hat selbst noch nichts gekostet
    assert app.sessions.load(old)["stats"]["kosten_usd"] == 0.5
    assert app.session_id != old and zurueck.order(app.bus.log) == [t1] and txt(app, "b") == "b3"
    alt = app.sessions.load(old)
    assert alt["turns"] == 3 and len(alt["history"]) == hist
    assert app.sessions.load(app.session_id)["title"].endswith("(Abzweig)")


def test_summary_is_rebuilt_from_the_chat(app):
    _, t2, _ = three(app)
    app.agent.history = [{"role": "user", "content": "[Summary] alles bis b3", "_summary": True}]
    app.rewind(t2, False, True)
    assert [(m["role"], m["content"]) for m in app.agent.history] == [
        ("user", "Setze a auf eins"), ("assistant", "Antwort auf Setze a auf eins")]


def test_works_after_restart_and_without_savepoint(app):
    _, t2, _ = three(app)
    app.open_session(app.session_id)
    assert app.rewind_info(t2)["files"] == ["a.txt", "b.txt", "neu.txt"]
    app.bus.log = [e for e in app.bus.log if e["type"] != "savepoint"]      # Chat aus einer älteren Version
    info = app.rewind_info(t2)
    assert info["code"] is False and "keinen Sicherungspunkt" in info["reason"]
    with pytest.raises(ValueError):
        app.rewind(t2, True, True, seen=[])
    assert txt(app, "a") == "a2" and len(zurueck.order(app.bus.log)) == 3


def test_interrupted_task_counts_as_unclear(app):
    t1 = turn(app, "Setze a auf eins", write("a.txt", "a1\n"))
    app.bus.log = [e for e in app.bus.log if not (e["type"] == "savepoint" and "end" in e)]
    assert app.rewind_info(t1)["mixed"] == ["a.txt"]


def test_not_while_working(app):
    t1, *_ = three(app)
    app.agent.busy = True
    with pytest.raises(ValueError):
        app.rewind(t1, False, True)


def test_question_reuses_the_first_savepoint(app):
    turn(app, "Was steht in a.txt?", ("read_file", {"path": "a.txt"}))
    s = types(app, "savepoint")
    assert s[0]["start"] == s[1]["end"]


def test_diff_refuses_unknown_points(app):
    three(app)
    for bad in ("", "--output=x", "0" * 40):
        with pytest.raises(checkpoint.CheckpointError):
            checkpoint.diff(app.root, bad, None)
