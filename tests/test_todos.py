from tests.test_core import FakeBackend, _mkproj, settings
from kern.agent import Agent
from kern.tools import normalize_todos, tool_label


def test_normalize_todos():
    assert normalize_todos('[{"text": "A", "status": "completed"}, "B"]') == \
        [{"text": "A", "status": "done"}, {"text": "B", "status": "pending"}]
    assert normalize_todos([{"content": "X", "status": "in-progress"}]) == [{"text": "X", "status": "in_progress"}]
    assert normalize_todos("- eins\n- zwei")[1]["text"] == "zwei"
    assert normalize_todos(None) == []
    assert len(normalize_todos([f"s{i}" for i in range(30)])) == 12
    assert tool_label("update_todos", {"items": [{"text": "a", "status": "done"}, "b"]}) == \
        "Aufgabenliste: 1 von 2 erledigt"


def _agent(tmp_path, script, **kw):
    p = _mkproj(tmp_path / "p", {"a.py": "def f():\n    return 1\n", "b.py": "def g():\n    return 2\n"})
    events = []
    ag = Agent(p, FakeBackend(script), settings(tmp_path, permission_mode="alles", **kw), events.append)
    return ag, events


def test_todos_shown_and_open_items_reported(tmp_path):
    items1 = [{"text": "a.py ändern", "status": "in_progress"}, {"text": "b.py ändern", "status": "pending"}]
    items2 = [{"text": "a.py ändern", "status": "done"}, {"text": "b.py ändern", "status": "in_progress"}]
    ag, events = _agent(tmp_path, [("update_todos", {"items": items1}),
                                   ("edit_file", {"path": "a.py", "old_text": "return 1", "new_text": "return 10"}),
                                   ("update_todos", {"items": items2}),
                                   "Fertig."], selftest=False)
    ag.run_turn("Ändere f in a.py und g in b.py so, dass sie das Zehnfache liefern")
    todos = [e for e in events if e["type"] == "todos"]
    assert len(todos) == 2 and todos[-1]["items"][0]["status"] == "done"
    assert "update_todos" in {t["function"]["name"] for t in ag.backend.seen[0][1]}
    # kein eigener Satz im Systemtext: er lenkte gemma bei Suchaufträgen vom Weitersuchen ab (Gegenprobe c4)
    assert "update_todos first" not in ag.backend.seen[0][0][0]["content"]
    notes = [e["text"] for e in events if e["type"] == "notice"]
    assert any(n.startswith("Laut Aufgabenliste noch offen (1): b.py ändern") for n in notes), notes


def test_continue_brings_the_list_back(tmp_path):
    items = [{"text": "Schritt 1", "status": "done"}, {"text": "Schritt 2", "status": "in_progress"}]
    ag, events = _agent(tmp_path, [("update_todos", {"items": items}), "Zwischenstand.", "Weiter gemacht."])
    ag.run_turn("Baue die Funktionen f und g in a.py und b.py um")
    ag.run_turn("weiter")
    sent = ag.backend.seen[-1][0]
    last_user = [m for m in sent if m["role"] == "user"][-1]["content"]
    assert "Your task list so far" in last_user and "[x] Schritt 1" in last_user and "[>] Schritt 2" in last_user
    assert [e for e in events if e["type"] == "todos"][-1]["items"] == items


def test_finished_list_is_cleared_for_a_new_task(tmp_path):
    items = [{"text": "Schritt 1", "status": "done"}]
    ag, events = _agent(tmp_path, [("update_todos", {"items": items}), "Fertig.", "Neue Antwort."])
    ag.run_turn("Baue f in a.py um")
    ag.run_turn("Was macht g?")
    assert ag._todos == []


def _pruefschritt(tmp_path, letzter, befehl="python -m pytest -q", antwort="Fertig."):
    items = [{"text": "f anpassen", "status": "done"}, {"text": letzter, "status": "in_progress"}]
    p = _mkproj(tmp_path / "p", {"a.py": "def f():\n    return 1\n",
                                 "test_a.py": "from a import f\n\n\ndef test_f():\n    assert f() > 0\n"})
    events = []
    ag = Agent(p, FakeBackend([("edit_file", {"path": "a.py", "old_text": "return 1", "new_text": "return 10"}),
                               ("update_todos", {"items": items}),
                               *([("run_command", {"command": befehl})] if befehl else []), antwort, antwort, antwort]),
               settings(tmp_path, permission_mode="alles", selftest=False), events.append)
    ag.run_turn("Ändere f in a.py so, dass es 10 liefert")
    assert any(e["type"] == "verified" and e["ok"] for e in events)
    offen = any(e["type"] == "notice" and e["text"].startswith("Laut Aufgabenliste noch offen") for e in events)
    fertig = all(i["status"] == "done" for i in [e for e in events if e["type"] == "todos"][-1]["items"])
    assert fertig != offen
    return fertig


def test_vergessener_pruefschritt_wird_abgehakt(tmp_path):
    """Gesehen 29.12.2026: „Fertig und geprüft“, der Plan stand weiter auf 3 von 4."""
    assert _pruefschritt(tmp_path, "audit, test, lint, check, build prüfen und Diffs kontrollieren")


def test_testschritt_belegt_auch_der_lauf_der_app(tmp_path):
    assert _pruefschritt(tmp_path, "Tests ausführen", befehl="")


def test_offenes_bleibt_offen(tmp_path):
    for n, (text, befehl) in enumerate([("Changelog schreiben und prüfen", "python -m pytest -q"),
                                        ("Pull-Request öffnen und Checks prüfen", "python -m pytest -q"),
                                        ("README anpassen", "python -m pytest -q"),
                                        ("lint und build prüfen", ""),
                                        ("lint und build prüfen", "python -c \"raise SystemExit(1)\"")]):
        assert not _pruefschritt(tmp_path / str(n), text, befehl), text
