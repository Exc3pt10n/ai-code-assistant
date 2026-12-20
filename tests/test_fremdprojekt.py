import subprocess
from pathlib import Path

from tests.test_core import FakeBackend, _mkproj, settings
from kern import fremdprojekt
from kern.agent import Agent
from kern.tools import tool_specs


def test_parse_links():
    assert fremdprojekt.parse("https://github.com/iobroker-community-adapters/ioBroker.kecontact") == \
        ("iobroker-community-adapters", "ioBroker.kecontact")
    assert fremdprojekt.parse("github.com/a/b.git") == ("a", "b")
    assert fremdprojekt.parse("https://github.com/a/b/blob/main/x.js") == ("a", "b")
    assert fremdprojekt.parse("https://example.org/a/b") is None
    assert fremdprojekt.parse("https://github.com/settings/tokens") is None


def test_tool_only_in_free_chat():
    names = lambda s: {t["function"]["name"] for t in tool_specs(s)}
    assert "open_repository" in names({"work_mode": "chat"})
    assert "open_repository" not in names({"work_mode": "chat", "web_access": "aus"})
    assert "open_repository" not in names({"work_mode": "code"})
    assert "open_repository" in names({"work_mode": "code", "repo_into_project": True})
    assert "open_repository" not in names({"work_mode": "chat", "chat_project": True})
    assert "open_repository" not in names({"work_mode": "chat", "unattended": True})


def _fake_repo(tmp_path) -> Path:
    src = tmp_path / "quelle"
    (src / "lib").mkdir(parents=True)
    (src / "main.js").write_text("function checkWallboxPower() {\n  return stopCharging();\n}\n"
                                 "function stopCharging() { return 0; }\n", encoding="utf-8")
    (src / "lib" / "util.js").write_text("module.exports = {};\n", encoding="utf-8")
    return src


def test_open_repository_then_search(tmp_path, monkeypatch):
    src = _fake_repo(tmp_path)
    monkeypatch.setattr(fremdprojekt, "info", lambda o, n: {"size_kb": 10, "full_name": f"{o}/{n}"})
    monkeypatch.setattr(fremdprojekt, "fetch", lambda o, n: src)
    p = _mkproj(tmp_path / "frei", {"notiz.txt": "leer\n"})
    be = FakeBackend([("open_repository", {"url": "https://github.com/acme/wallbox"}),
                      ("search", {"pattern": "stopCharging"}),
                      "stopCharging wird in main.js aufgerufen."])
    events = []
    ag = Agent(p, be, settings(tmp_path, work_mode="chat", web_access="fragen"), events.append)
    ag._ask = lambda kind, d: events.append({"type": "ask", "kind": kind, **d}) or "ja"
    ag.run_turn("Schau dir https://github.com/acme/wallbox an: wo wird das Laden gestoppt?")
    asks = [e for e in events if e["type"] == "ask"]
    assert asks and asks[0]["kind"] == "repo" and asks[0]["name"] == "acme/wallbox"
    tools_after = {t["function"]["name"] for t in be.seen[1][1]}
    assert {"search", "read_file", "find_symbol"} <= tools_after and "edit_file" not in tools_after
    search_result = [m for m in ag.history if m["role"] == "tool"][-1]["content"]
    assert "main.js" in search_result
    assert "open read-only" in be.seen[1][0][0]["content"]
    assert any(e["type"] == "open_suggestion" for e in events)
    assert not any((src / f).exists() for f in (".aica",))           # nichts im fremden Projekt angelegt


def test_open_repository_declined(tmp_path, monkeypatch):
    monkeypatch.setattr(fremdprojekt, "info", lambda o, n: {})
    called = []
    monkeypatch.setattr(fremdprojekt, "fetch", lambda o, n: called.append(1))
    p = _mkproj(tmp_path / "frei", {"notiz.txt": "leer\n"})
    be = FakeBackend([("open_repository", {"url": "https://github.com/acme/wallbox"}), "Dann nicht."])
    ag = Agent(p, be, settings(tmp_path, work_mode="chat"), lambda e: None)
    ag._ask = lambda kind, d: "nein"
    ag.run_turn("Schau dir https://github.com/acme/wallbox an")
    assert not called and not getattr(ag, "_repo", None)
    assert "did not allow" in [m for m in ag.history if m["role"] == "tool"][-1]["content"]


def test_fetch_real_git_clone(tmp_path, monkeypatch):
    # echter flacher Klon aus einem lokalen Repository (statt github.com)
    src = _fake_repo(tmp_path)
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", *cmd], cwd=src, check=True, capture_output=True)
    monkeypatch.setattr(fremdprojekt, "data_dir", lambda: tmp_path / "daten")
    real_git = fremdprojekt._git
    monkeypatch.setattr(fremdprojekt, "_git", lambda args, cwd: real_git(
        [a if not a.startswith("https://github.com/") else src.as_uri() for a in args], cwd))
    dest = fremdprojekt.fetch("acme", "wallbox")
    assert (dest / "main.js").exists() and dest == tmp_path / "daten" / "fremde-projekte" / "acme__wallbox"
    assert fremdprojekt.fetch("acme", "wallbox") == dest                # zweites Mal: aktualisieren


def _git_src(tmp_path):
    src = _fake_repo(tmp_path)
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", *cmd], cwd=src, check=True, capture_output=True)
    return src


def test_empty_code_project_downloads_into_project(tmp_path, monkeypatch):
    src = _git_src(tmp_path)
    real_git = fremdprojekt._git
    monkeypatch.setattr(fremdprojekt, "_git", lambda args, cwd: real_git(
        [a if not a.startswith("https://github.com/") else src.as_uri() for a in args], cwd))
    monkeypatch.setattr(fremdprojekt, "info", lambda o, n: {"size_kb": 10, "full_name": f"{o}/{n}"})
    from kern.project import Project
    (tmp_path / "kecontact").mkdir()
    p = Project(str(tmp_path / "kecontact"))
    p.refresh()
    be = FakeBackend([("open_repository", {"url": "https://github.com/acme/wallbox"}),
                      ("search", {"pattern": "stopCharging"}), "In main.js."])
    events = []
    ag = Agent(p, be, settings(tmp_path, web_access="fragen"), events.append)
    ag._ask = lambda kind, d: events.append({"type": "ask", "kind": kind, **d}) or "ja"
    assert "open_repository" in {t["function"]["name"] for t in ag._tools()}
    ag.run_turn("Schau dir https://github.com/acme/wallbox an: wo wird das Laden gestoppt?")
    ask = [e for e in events if e["type"] == "ask"][0]
    assert ask["into"] == "kecontact"
    root = tmp_path / "kecontact"
    assert (root / "main.js").exists() and (root / ".git").is_dir()
    assert not any(x.name.startswith(".aica-klon") for x in tmp_path.iterdir())
    assert "main.js" in [m for m in ag.history if m["role"] == "tool"][-1]["content"]
    # jetzt hat das Projekt Dateien: Werkzeug und Hinweis verschwinden
    assert "open_repository" not in {t["function"]["name"] for t in ag._tools()}


def test_project_with_files_gets_no_repo_tool_hint(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend(["ok"])
    ag = Agent(p, be, settings(tmp_path, web_access="fragen"), lambda e: None)
    ag.run_turn("Was macht a.py?")
    sysmsg = be.seen[0][0][0]["content"]
    assert "open_repository" not in sysmsg and "raw.githubusercontent.com" in sysmsg
    assert "open_repository" not in {t["function"]["name"] for t in be.seen[0][1]}
