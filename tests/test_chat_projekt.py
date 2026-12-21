"""0.17.1: Im Chat gehört ein offenes Projekt dazu; freier Chat nur auf Wunsch – und dann ein klarer Hinweis."""
import sys
import time
from pathlib import Path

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


def test_old_setting_is_switched_on_once(tmp_path):
    from kern import server
    st = settings(tmp_path, auto_update=False, chat_project_auto=False)   # Stand vor 0.17.1
    app = server.App(st)
    assert app.settings.get("chat_project") and app.settings.get("chat_project_auto")
    app.settings.update(chat_project=False)                               # danach bewusst „Freier Chat“
    app2 = server.App(st)
    assert not app2.settings.get("chat_project")


def test_opening_a_project_includes_it_in_chat(tmp_path):
    from kern import server
    app = server.App(settings(tmp_path, auto_update=False, work_mode="chat"))
    assert not app.settings.get("chat_project")
    app.open_project(str(_proj(tmp_path / "p").root))
    assert app.settings.get("chat_project")


def test_free_chat_with_open_project_offers_to_ask_again(tmp_path):
    p = _proj(tmp_path / "p")
    be = FakeBackend(["Das Projekt ist in diesem Chat nicht einbezogen."])
    events = []
    ag = Agent(p, be, settings(tmp_path, work_mode="chat"), events.append)
    ag.run_turn("Erstelle mir eine Übersicht von dem Projekt")
    system = be.seen[0][0][0]["content"]
    assert "Projekt einbeziehen" in system and '"p"' in system and "below the input field" in system
    sug = [e for e in events if e["type"] == "suggest_project"]
    assert sug and sug[0]["text"] == "Erstelle mir eine Übersicht von dem Projekt" and sug[0]["name"] == "p"


def test_no_suggestion_for_general_questions_or_without_project(tmp_path):
    p = _proj(tmp_path / "p")
    events = []
    ag = Agent(p, FakeBackend(["Ein Monad ist …"]), settings(tmp_path, work_mode="chat"), events.append)
    ag.run_turn("Was ist ein Monad?")
    assert not [e for e in events if e["type"] == "suggest_project"]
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
