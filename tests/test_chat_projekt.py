"""Zwei Fragen in der Oberfläche: Wo (Projekt oder ohne) und was darf die App (nur lesen … alles)."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def _proj(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "main.js").write_text("function start() { return 1; }\n", encoding="utf-8")
    p = Project(root)
    p.refresh()
    return p


def _app(tmp_path, **kw):
    from kern import server
    return server.App(settings(tmp_path, auto_update=False, **kw))


def _ready(app):
    for _ in range(200):
        if app.agent is not None and not app.indexing:
            return app
        time.sleep(0.05)
    raise AssertionError("Projekt wurde nicht eingelesen")


def _say(app, text, turn="t1"):
    app.bus.publish({"type": "turn_start", "turn": turn, "text": text})
    app.save_session()
    return app.session_id


def test_old_chat_with_project_becomes_read_only(tmp_path):
    app = _app(tmp_path / "a", work_mode="chat", chat_project=True)
    assert app.settings["project_mode"] == "chat"
    app.open_project(str(_proj(tmp_path / "p").root))
    assert app.settings["work_mode"] == "chat"                     # bleibt „Nur lesen“, wird nicht still mehr
    app = _app(tmp_path / "b", work_mode="chat", chat_project=False)
    assert app.settings["project_mode"] == "code"


def test_without_project_is_its_own_place_and_rights_come_back(tmp_path):
    from kern.config import is_free_dir
    app = _app(tmp_path)
    p = _proj(tmp_path / "p")
    app.open_project(str(p.root))
    _ready(app)
    app.set_access("alles")
    app.open_free_chat()
    _ready(app)
    assert is_free_dir(app.project.root) and app.agent.free_chat()
    with pytest.raises(ValueError):
        app.set_access("dateien")                                  # ohne Projekt gibt es nichts zu ändern
    assert not any(is_free_dir(x) for x in app.settings.get("recent_projects") or [])
    app.open_project(str(p.root))
    _ready(app)
    assert not app.agent.free_chat()
    assert app.settings["work_mode"] == "code" and app.settings["permission_mode"] == "alles"


def test_start_without_project_only_after_a_free_chat(tmp_path):
    app = _app(tmp_path, work_mode="chat", chat_project=False)
    st = app.state()
    assert st["project"] and st["project"]["free"]
    app = _app(tmp_path / "x", work_mode="chat", chat_project=True)
    assert app.state()["project"] is None                          # zuletzt im Projekt: Startseite mit Auswahl


def test_changing_rights_keeps_the_conversation(tmp_path):
    app = _app(tmp_path)
    app.open_project(str(_proj(tmp_path / "p").root))
    _ready(app)
    app.set_access("lesen")
    sid = _say(app, "Erkläre start")
    app.set_access("dateien")
    assert app.session_id == sid and app.settings["work_mode"] == "code"
    app.open_session(sid)                                          # Öffnen ändert die Rechte nicht
    assert app.settings["work_mode"] == "code"
    with pytest.raises(ValueError):
        app.set_access("quatsch")


def test_opening_conversations_switches_place(tmp_path):
    from kern.config import is_free_dir
    app = _app(tmp_path)
    a, b = _proj(tmp_path / "a"), _proj(tmp_path / "b")
    app.open_project(str(a.root))
    _ready(app)
    sid_a = _say(app, "Baue etwas")
    app.open_free_chat()
    _ready(app)
    sid_free = _say(app, "Was ist ein Monad?", "t2")
    assert {x["id"]: x["free"] for x in app.sessions.list()} == {sid_a: False, sid_free: True}
    app.open_project(str(b.root))
    _ready(app)
    app.open_session(sid_free)
    _ready(app)
    assert is_free_dir(app.project.root) and app.session_id == sid_free
    app.open_session(sid_a)
    _ready(app)
    assert app.project.root == a.root.resolve() and app.settings["work_mode"] == "code"


def test_same_chat_first_read_only_then_changes(tmp_path):
    p = _proj(tmp_path / "p")
    be = FakeBackend(["start gibt 1 zurück.", "Erledigt.", "Erledigt.", "Erledigt.", "Erledigt.", "Erledigt."])
    ag = Agent(p, be, settings(tmp_path, work_mode="chat", chat_project=True, permission_mode="alles"), lambda e: None)
    ag.run_turn("Was macht start?")
    names = {t["function"]["name"] for t in be.seen[0][1]}
    assert "read_file" in names and "edit_file" not in names
    ag.settings.update(work_mode="code")
    n = len(be.seen)
    ag.run_turn("Ändere den Rückgabewert auf 2")
    msgs, tools = be.seen[n]
    assert "edit_file" in {t["function"]["name"] for t in tools}
    last = [m for m in msgs if m["role"] == "user" and "Ändere den" in m["content"]][0]["content"]
    assert "now allows changes" in last
    assert any("Was macht start?" in str(m["content"]) for m in msgs)      # Verlauf bleibt erhalten


def test_chat_without_project_offers_projects(tmp_path):
    p = _proj(tmp_path / "p")
    for text, want in (("Erstelle mir eine Übersicht von dem Projekt", True), ("Was ist ein Monad?", False)):
        events, be = [], FakeBackend(["…"])
        ag = Agent(p, be, settings(tmp_path, work_mode="chat"), events.append)
        ag.run_turn(text)
        assert "project menu at the top left" in be.seen[0][0][0]["content"]
        assert bool([e for e in events if e["type"] == "suggest_project"]) is want
    events = []
    ag = Agent(p, FakeBackend(["…"]), settings(tmp_path, work_mode="chat", chat_project=True), events.append)
    ag.run_turn("Erstelle mir eine Übersicht von dem Projekt")
    assert not [e for e in events if e["type"] == "suggest_project"]


def test_product_names_are_not_missing_files(tmp_path):
    p = _proj(tmp_path / "p")
    be = FakeBackend(["Anforderungen: Node.js ≥ 22, Vue.js. Einstieg ist `main.js`, Tests in `fehlt.js`."])
    events = []
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", work_mode="chat", chat_project=True), events.append)
    ag.run_turn("Wie ist das Projekt aufgebaut?")
    notes = " ".join(e["text"] for e in events if e["type"] == "notice")
    assert "Node.js" not in notes and "Vue.js" not in notes and "fehlt.js" in notes
