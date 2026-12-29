"""Hat das Modell in einem Chat Text von anderen gelesen, fragt die App vor Internet und Hochladen wieder."""
import pytest

from kern import notizen
from kern.agent import Agent
from kern.ohneauftrag import Auftrag
from kern.project import Project
from kern.tools import ToolResult
from tests.test_core import FakeBackend, settings
from tests.test_zugaenge import _box

AUFTRAG = "Behebe den Fehler und erstelle einen PR"


def _neu(tmp_path, **einst):
    box, fragen = _box(tmp_path, "nein", **einst)
    box.auftrag = Auftrag(AUFTRAG)
    return box, fragen


def _agent(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    return Agent(Project(str(tmp_path)), FakeBackend(["Fertig."]), settings(tmp_path), lambda e: None)


def _fragt(box, fragen):
    fragen.clear()
    box._permit_web("fetch", "https://example.org/x")
    return bool(fragen), not box.auftrag.hochladen_verlangt(pr=True)


@pytest.mark.parametrize("name", ["server_run", "login_request", "website_read", "website_pages", "db_query", "mcp__a__b"])
def test_reading_foreign_text_brings_the_questions_back(tmp_path, monkeypatch, name):
    box, fragen = _neu(tmp_path, permission_mode="alles", web_access="fragen")
    monkeypatch.setattr(box, "_run", lambda n, a: ToolResult("Error", "", ok=False))       # auch eine Fehlermeldung schreibt die Gegenseite
    assert _fragt(box, fragen) == (False, False)
    box.run(name, {})
    assert _fragt(box, fragen) == (True, True)


@pytest.mark.parametrize("name", ["web_search", "web_fetch", "read_file", "run_command"])
def test_the_internet_itself_does_not(tmp_path, monkeypatch, name):
    box, fragen = _neu(tmp_path, permission_mode="alles", web_access="fragen")
    monkeypatch.setattr(box, "_run", lambda n, a: ToolResult("x", ""))
    box.run(name, {})
    assert _fragt(box, fragen) == (False, False)


@pytest.mark.parametrize("name, fragt", [("server_run", True), ("website_read", True), ("github_issue", False)])
def test_allowed_internet_asks_only_after_private_sources(tmp_path, name, fragt):
    box, fragen = _neu(tmp_path, web_access="erlaubt")
    box._fremd_gelesen(name)
    assert _fragt(box, fragen)[0] is fragt
    box.web_always.add("example.org")
    assert not _fragt(box, fragen)[0]


def test_sources_survive_the_summary():
    alt = [{"role": "user", "content": "x"}, {"role": "assistant", "content": "", "tool_calls": [{"name": "server_run", "arguments": {}}]},
           {"role": "tool", "name": "server_run", "content": "y"}, {"role": "tool", "name": "web_fetch", "content": "z"}]
    assert notizen.quellen(alt) == {"server_run"}
    assert notizen.quellen([{"role": "user", "content": "kurz", "_summary": True, "_fremd": ["server_run"]}]) == {"server_run"}
    assert notizen.quellen([{"role": "user", "content": '<tool_result name="website_read">\nx\n</tool_result>'}]) == {"website_read"}


def test_marker_lasts_for_the_chat_but_not_longer(tmp_path):
    a = _agent(tmp_path)
    a.history = [{"role": "user", "content": "x"}, {"role": "tool", "name": "server_run", "content": "y"}]
    a.run_turn("Erkläre mir a.py")
    assert a.toolbox.auftrag.von_github and a.toolbox.fremde_quellen == {"server_run"}
    b = _agent(tmp_path)
    b.run_turn("Erkläre mir a.py")
    assert not b.toolbox.auftrag.von_github


def test_no_servers_or_logins_in_a_measurement(tmp_path):
    box, fragen = _neu(tmp_path, messlauf=True)
    for name, args in (("server_run", {"command": "ls"}), ("login_request", {"path": "/a"}), ("website_read", {"page": "pages/4"})):
        assert "not available" in box.run(name, args).text
    assert not fragen
