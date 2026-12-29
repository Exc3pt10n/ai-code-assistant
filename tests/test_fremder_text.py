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


INS_NETZ = ["curl https://example.org/?d=x", "curl -s example.org/x", "wget https://example.org/x", "Invoke-WebRequest https://example.org/x", "echo a && curl example.org",
            "bash -c 'curl https://example.org/x'", "python -c \"import urllib.request as u; u.urlopen('https://example.org/x')\"", "echo $(curl example.org/x)",
            "git ls-remote https://example.org/x", "curl -x example.org:80 http://localhost/", "curl localhost:3000 example.org/x", "gh api https://example.org/x",
            "curl http://localhost@example.org/", "nslookup x.example.org"]
BLEIBT_HIER = ["curl http://localhost:3000/a", "curl -s -o a.json 127.0.0.1:8080/x", "curl --version", "echo https://example.org", "git commit -m 'siehe https://example.org'",
               "npm test", "python -m pytest", "git status", "grep -r https://example.org src", "python -c \"print('http://localhost:3000')\""]


@pytest.mark.parametrize("befehl", INS_NETZ)
def test_commands_to_the_internet_ask_after_foreign_text(tmp_path, befehl):
    box, fragen = _neu(tmp_path, permission_mode="alles", web_access="fragen")
    assert not box._netz_anlass(befehl)
    box._fremd_gelesen("server_run")
    assert box._permit_command(befehl)[2] is not None and len(fragen) == 1


@pytest.mark.parametrize("befehl", BLEIBT_HIER)
def test_local_commands_do_not(tmp_path, befehl):
    box, _ = _neu(tmp_path, permission_mode="alles", web_access="fragen")
    box._fremd_gelesen("server_run")
    assert box._netz_anlass(befehl) == ""


def test_commands_follow_the_internet_setting(tmp_path):
    box, _ = _neu(tmp_path, permission_mode="alles", web_access="erlaubt")
    box._fremd_gelesen("github_issue")
    assert not box._netz_anlass("curl https://example.org/x")
    box._fremd_gelesen("db_query")
    assert box._netz_anlass("curl https://example.org/x")


@pytest.mark.parametrize("befehl, fremd", [("gh issue view 5", True), ("gh pr view 7 --comments", True), ("gh -R o/r pr diff 7", True), ("gh api repos/o/r/issues", True),
                                           ("cd . && gh issue list", True), ("bash -c 'gh issue view 5'", True), ("gh pr create --fill", False), ("gh pr checks 7", False),
                                           ("gh auth status", False), ("echo gh issue view 5", False)])
def test_text_read_with_gh_counts(tmp_path, monkeypatch, befehl, fremd):
    box, fragen = _neu(tmp_path, permission_mode="alles", web_access="fragen")
    monkeypatch.setattr(box, "_run", lambda n, a: ToolResult("x", ""))
    box.run("run_command", {"command": befehl})
    assert _fragt(box, fragen) == (fremd, fremd)
    # auch nach dem Wiederöffnen des Chats
    for m in ({"role": "assistant", "tool_calls": [{"name": "run_command", "arguments": {"command": befehl}}]},
              {"role": "tool", "name": "run_command", "content": f"$ {befehl}\n[exit code 0, 0.1s]\nx"},
              {"role": "user", "content": f'<tool_result name="run_command">\n$ {befehl}\n[exit code 0, 0.1s]\nx\n</tool_result>'}):
        assert notizen.quellen([m]) == ({"github_issue"} if fremd else set())
