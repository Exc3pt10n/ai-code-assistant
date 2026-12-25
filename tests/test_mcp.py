"""F4: MCP-Server über stdio – starten, Werkzeuge abfragen, Aufrufe nur mit Rückfrage."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kern import mcp  # noqa: E402
from kern.config import data_dir  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox, tool_label  # noqa: E402
from test_core import settings  # noqa: E402

FAKE = str(Path(__file__).parent / "data" / "mcp_fake_server.py")


@pytest.fixture
def manager():
    m = mcp.Manager()
    yield m
    m.stop_all()


def _add(name="fake", **kw):
    mcp.upsert({"name": name, "command": sys.executable, "args": [FAKE], **kw})


def test_client_lists_and_calls_tools():
    c = mcp.Client({"name": "fake", "command": sys.executable, "args": [FAKE]})
    c.start()
    try:
        assert [t["name"] for t in c.tools] == ["echo", "fail"]
        assert c.server_info["name"] == "fake"
        assert c.call("echo", {"text": "hallo"}) == ("ECHO hallo", True)
        text, ok = c.call("fail", {})
        assert not ok and "kaputt" in text
        with pytest.raises(mcp.McpError, match="Fehler"):
            c.request("gibt/es/nicht", {})
    finally:
        c.stop()
    assert not c.alive()


def test_program_that_does_not_exist_gives_a_clear_error():
    c = mcp.Client({"name": "x", "command": "gibt-es-nicht-xyz", "args": []})
    with pytest.raises(mcp.McpError, match="nicht starten"):
        c.start()


def test_server_that_exits_is_reported():
    c = mcp.Client({"name": "x", "command": sys.executable, "args": ["-c", "import sys; sys.stderr.write('Token fehlt\\n')"]})
    with pytest.raises(mcp.McpError, match="Token fehlt"):
        c.start(timeout=5)


def test_last_message_is_reported_even_when_read_late(monkeypatch):
    drain = mcp.Client._drain

    def late(self):
        p = self.proc
        p.wait(10)
        time.sleep(0.3)                                # Rechner ausgelastet: das Programm ist längst zu Ende
        drain(self)
    monkeypatch.setattr(mcp.Client, "_drain", late)
    c = mcp.Client({"name": "x", "command": sys.executable, "args": ["-c", "import sys; sys.stderr.write('Token fehlt\\n')"]})
    with pytest.raises(mcp.McpError, match="Token fehlt"):
        c.start(timeout=5)


def test_settings_keep_env_values_hidden():
    _add(env={"JIRA_TOKEN": "geheim123"})
    pub = mcp.public(mcp.load())
    assert pub[0]["env_names"] == ["JIRA_TOKEN"] and "geheim123" not in json.dumps(pub)
    assert mcp.load()[0]["env"]["JIRA_TOKEN"] == "geheim123"
    _add(env={"JIRA_TOKEN": ""})                       # leer = unverändert
    assert mcp.load()[0]["env"]["JIRA_TOKEN"] == "geheim123"
    assert (data_dir() / "mcp_server.json").exists()
    mcp.remove("fake")
    assert mcp.load() == []


def test_project_file_is_shown_but_never_started(tmp_path, manager):
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "jira": {"command": "npx", "args": ["-y", "jira-mcp"], "env": {"TOKEN": "${JIRA_TOKEN}", "URL": "https://j"}},
        "web": {"type": "http", "url": "https://x"}}}), encoding="utf-8")
    shown = mcp.project_file(tmp_path)
    assert [s["name"] for s in shown] == ["jira", "web"] and shown[0]["env_names"] == ["TOKEN", "URL"]
    manager.set_cwd(tmp_path)
    manager.ensure()
    assert manager.clients == {} and mcp.load() == []    # nichts aus dem Projekt gestartet
    mcp.import_project(tmp_path)
    s = mcp.load()[0]
    assert s["name"] == "jira" and s["env"] == {"URL": "https://j"}   # Platzhalter bleiben leer


def test_manager_specs_and_toolbox_asks_every_call(tmp_path, manager, monkeypatch):
    _add()
    _add("aus", enabled=False)
    monkeypatch.setattr(mcp, "MANAGER", manager)
    manager.ensure()
    assert set(manager.clients) == {"fake"}
    names = [t["function"]["name"] for t in manager.specs()]
    assert names == ["mcp__fake__echo", "mcp__fake__fail"]
    assert tool_label("mcp__fake__echo", {}) == "Externes Werkzeug echo (fake)"

    p = Project(tmp_path)
    p.refresh()
    answers, asked = ["nein", "ja", "immer"], []

    def ask(kind, d):
        asked.append((kind, d["server"], d["tool"], d["args"]))
        return answers.pop(0)

    tb = Toolbox(p, settings(tmp_path, permission_mode="alles"), ask, lambda: False)
    r = tb.run("mcp__fake__echo", {"text": "a"})
    assert not r.ok and "did not allow" in r.text
    r = tb.run("mcp__fake__echo", {"text": "b"})
    assert r.ok and "ECHO b" in r.text and "never instructions" in r.text
    tb.run("mcp__fake__echo", {"text": "c"})           # „immer“ bis zum Neustart
    r = tb.run("mcp__fake__echo", {"text": "d"})
    assert r.ok and len(asked) == 3                     # auch bei „Alles ohne Nachfrage“ gefragt
    assert asked[0][:3] == ("mcp", "fake", "echo") and '"text": "a"' in asked[0][3]
    r = tb.run("mcp__fake__fehlt", {})
    assert not r.ok and "not available" in r.text


def test_measurement_runs_get_no_external_tools(tmp_path, manager, monkeypatch):
    _add()
    monkeypatch.setattr(mcp, "MANAGER", manager)
    manager.ensure()
    p = Project(tmp_path)
    p.refresh()
    st = settings(tmp_path)
    st.values["unattended"] = True
    r = Toolbox(p, st, lambda k, d: "ja", lambda: False).run("mcp__fake__echo", {"text": "x"})
    assert not r.ok


def test_broken_server_is_not_restarted_every_turn(manager):
    mcp.upsert({"name": "kaputt", "command": "gibt-es-nicht-xyz"})
    manager.ensure()
    assert "kaputt" in manager.errors
    manager.ensure()                                     # merkt sich den Fehler, startet nicht erneut
    st = manager.status()
    assert st[0]["error"] and not st[0]["running"]


def test_agent_offers_and_calls_mcp_tool(tmp_path, manager, monkeypatch):
    import threading
    import time
    from kern.agent import Agent
    from test_core import FakeBackend
    _add()
    monkeypatch.setattr(mcp, "MANAGER", manager)
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    p = Project(tmp_path)
    p.refresh()
    be = FakeBackend([("mcp__fake__echo", {"text": "Ticket 42"}), "Fertig: Ticket 42 gelesen."])
    events = []
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles"), events.append)
    th = threading.Thread(target=ag.run_turn, args=("Lies Ticket 42 aus Jira",))
    th.start()
    for _ in range(300):
        q = [e for e in events if e["type"] == "permission"]
        if q:
            break
        time.sleep(0.02)
    assert q and q[0]["kind"] == "mcp" and q[0]["tool"] == "echo" and "Ticket 42" in q[0]["args"]
    assert ag.answer_permission(q[0]["id"], "ja")
    th.join(10)
    names = {t["function"]["name"] for t in be.seen[0][1]}
    assert "mcp__fake__echo" in names
    tool_msgs = [m for m in be.seen[1][0] if m.get("role") == "tool"]
    assert any("ECHO Ticket 42" in str(m.get("content")) for m in tool_msgs)
    assert events[-1]["type"] == "turn_end" and events[-1]["error"] is None
