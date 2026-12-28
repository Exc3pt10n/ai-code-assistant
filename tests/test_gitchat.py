"""Sprint 15, C1: Git im Chat – Status, Unterschiede, Verlauf, Commit, Zweig, Pull-Request."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import github as gh  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox, tool_specs  # noqa: E402
from test_core import settings  # noqa: E402


def g(root, *a):
    return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    g(root, "init", "-q", "-b", "main")
    g(root, "config", "user.email", "t@example.invalid")
    g(root, "config", "user.name", "Test")
    (root / "rechnung.py").write_text("def netto(b):\n    return b / 1.19\n", encoding="utf-8")
    (root / "README.md").write_text("Rechnung\n", encoding="utf-8")
    g(root, "add", "-A")
    g(root, "commit", "-q", "-m", "Start")
    return root


def changed(root):
    (root / "rechnung.py").write_text("def netto(b):\n    return round(b / 1.19, 2)\n", encoding="utf-8")
    (root / "neu.py").write_text("X = 1\n", encoding="utf-8")
    (root / "_selbsttest.py").write_text("print('ok')\n", encoding="utf-8")
    (root / ".env").write_text("KEY=geheim\n", encoding="utf-8")


def box(root, tmp_path, asks, answer="ja", **kw):
    def ask(kind, data):
        asks.append((kind, data))
        return answer
    return Toolbox(Project(root), settings(tmp_path, permission_mode="fragen", **kw), ask, lambda: False)


def test_status_diff_log_show_changes_and_mark_helpers(repo, tmp_path):
    changed(repo)
    tb = box(repo, tmp_path, [])
    st = tb.run("git_status", {})
    assert st.ok and "Branch: main" in st.text
    assert "rechnung.py" in st.text and "+1 -1" in st.text and "neu.py" in st.text
    assert any("_selbsttest.py" in l and "self-test helper" in l for l in st.text.splitlines())
    d = tb.run("git_diff", {"path": "rechnung.py"})
    assert d.ok and "+    return round(b / 1.19, 2)" in d.text and d.diff
    d_all = tb.run("git_diff", {})
    assert "neu.py" in d_all.text and "_selbsttest.py" not in d_all.text
    lg = tb.run("git_log", {"count": 5})
    assert lg.ok and "Test: Start" in lg.text


def test_commit_asks_and_leaves_helpers_and_secrets_out(repo, tmp_path):
    changed(repo)
    asks = []
    tb = box(repo, tmp_path, asks)
    r = tb.run("git_commit", {"message": "Netto auf Cent runden"})
    assert r.ok, r.text
    assert asks and asks[0][0] == "git_commit"
    data = asks[0][1]
    assert sorted(data["files"]) == ["neu.py", "rechnung.py"] and data["branch"] == "main"
    assert any("_selbsttest.py" in s for s in data["skipped"]) and any(".env" in s for s in data["skipped"])
    assert g(repo, "log", "-1", "--format=%s").strip() == "Netto auf Cent runden"
    assert sorted(g(repo, "show", "--name-only", "--format=", "HEAD").split()) == ["neu.py", "rechnung.py"]
    rest = g(repo, "status", "--porcelain", "--untracked-files=all")
    assert "_selbsttest.py" in rest and ".env" in rest


def test_commit_only_given_files_and_refusal_commits_nothing(repo, tmp_path):
    changed(repo)
    tb = box(repo, tmp_path, [], answer="nein")
    r = tb.run("git_commit", {"message": "x"})
    assert not r.ok and "did not allow" in r.text
    assert g(repo, "rev-list", "--count", "HEAD").strip() == "1"
    tb = box(repo, tmp_path, [])
    r = tb.run("git_commit", {"message": "Nur die Rechnung", "files": ["rechnung.py"]})
    assert r.ok
    assert g(repo, "show", "--name-only", "--format=", "HEAD").split() == ["rechnung.py"]
    assert "neu.py" in g(repo, "status", "--porcelain", "--untracked-files=all")


def test_commit_without_asking_in_full_auto_mode(repo, tmp_path):
    changed(repo)
    asks = []
    tb = Toolbox(Project(repo), settings(tmp_path, permission_mode="alles"),
                 lambda k, d: asks.append(k) or "nein", lambda: False)
    assert tb.run("git_commit", {"message": "auto"}).ok and asks == []


def test_branch_moves_changes_and_rejects_bad_names(repo, tmp_path):
    changed(repo)
    tb = box(repo, tmp_path, [])
    r = tb.run("git_branch", {"name": "fix/rundung"})
    assert r.ok, r.text
    assert g(repo, "branch", "--show-current").strip() == "fix/rundung"
    assert "rechnung.py" in g(repo, "status", "--porcelain")
    assert not tb.run("git_branch", {"name": "-x"}).ok
    assert not tb.run("git_branch", {"name": "fix/rundung"}).ok


def test_no_git_repo_gives_clear_message(tmp_path):
    root = tmp_path / "plain"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    tb = box(root, tmp_path, [])
    r = tb.run("git_status", {})
    assert not r.ok and "not a git repository" in r.text


def test_tool_lists_per_mode(tmp_path):
    names = lambda s: {t["function"]["name"] for t in tool_specs(s)}  # noqa: E731
    chat = names(settings(tmp_path, work_mode="chat", chat_project=True))
    assert {"git_status", "git_diff", "git_log"} <= chat and not ({"git_commit", "create_pull_request"} & chat)
    st = settings(tmp_path, work_mode="code")
    st.values["unattended"] = True          # wie im Modellvergleich (nur im Speicher)
    unatt = names(st)
    assert "git_status" in unatt and not ({"git_commit", "git_branch", "create_pull_request"} & unatt)


def test_pull_request_needs_branch_and_commit_then_always_asks(repo, tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    g(repo, "remote", "add", "origin", str(origin))
    g(repo, "push", "-q", "-u", "origin", "main")
    made = {}
    monkeypatch.setattr(gh.GitHub, "repo_name", lambda self, root: "nutzer/rechnung")
    monkeypatch.setattr(gh.GitHub, "is_public", lambda self, root: False)
    monkeypatch.setattr(gh.GitHub, "find_pr", lambda self, full, br: None)
    monkeypatch.setattr(gh.GitHub, "default_branch", lambda self, root: "main")

    def create_pr(self, full, head, base, title, body=""):
        made.update(full=full, head=head, base=base, title=title)
        return {"number": 7, "html_url": "https://github.com/nutzer/rechnung/pull/7", "title": title}
    monkeypatch.setattr(gh.GitHub, "create_pr", create_pr)
    changed(repo)
    asks = []
    tb = Toolbox(Project(repo), settings(tmp_path, permission_mode="alles", github_token="t0ken"),
                 lambda k, d: asks.append((k, d)) or "ja", lambda: False)
    r = tb.run("create_pull_request", {"title": "Rundung"})
    assert not r.ok and "main branch" in r.text
    assert tb.run("git_branch", {"name": "fix/rundung"}).ok
    r = tb.run("create_pull_request", {"title": "Rundung"})
    assert not r.ok and "uncommitted" in r.text and "git_commit" in r.text
    assert tb.run("git_commit", {"message": "Netto runden"}).ok
    r = tb.run("create_pull_request", {"title": "Rundung", "body": "Getestet mit pytest"})
    assert r.ok, r.text
    assert [k for k, _ in asks] == ["github_pr"]          # Hochladen fragt auch bei „Alles automatisch“
    assert asks[0][1]["count"] == 1 and asks[0][1]["base"] == "main" and asks[0][1]["uncommitted"] == [".env"]
    assert ".env" in r.text and "stay local" in r.text
    assert made == {"full": "nutzer/rechnung", "head": "fix/rundung", "base": "main", "title": "Rundung"}
    assert "fix/rundung" in subprocess.run(["git", "branch"], cwd=origin, capture_output=True, text=True).stdout
    assert r.event and r.event["url"].endswith("/pull/7")
    # Hat der Nutzer den Pull-Request verlangt, fragt „Alles ohne Nachfrage“ nicht noch einmal
    from kern.ohneauftrag import Auftrag
    for auftrag, erwartet in (("Bitte erstelle einen PR", 0), ("Behebe den Rundungsfehler", 1)):
        asks.clear()
        tb.auftrag = Auftrag(auftrag)
        assert tb.run("create_pull_request", {"title": "Rundung"}).ok
        assert len(asks) == erwartet


def test_agent_commit_request_runs_without_nudges(repo, tmp_path):
    from kern.agent import Agent
    from test_core import FakeBackend
    changed(repo)
    (repo / ".env").unlink()
    be = FakeBackend([("git_status", {}), ("git_diff", {}),
                      ("git_commit", {"message": "Netto auf Cent runden, neu.py ergänzt"}),
                      "Committet als ein Commit auf main."])
    events = []
    p = Project(str(repo))
    p.refresh()
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles"), events.append)
    ag.run_turn("Committe bitte die Änderungen mit einer passenden Nachricht.")
    assert not any(e["type"] == "notice" and "Noch nichts" in e.get("text", "") for e in events)
    assert g(repo, "log", "-1", "--format=%s").strip() == "Netto auf Cent runden, neu.py ergänzt"
    assert "Git: use git_status" in be.seen[0][0][0]["content"]
    end = [e for e in events if e["type"] == "turn_end"][-1]
    assert end["error"] is None


def _agent(repo, tmp_path, script, text, **kw):
    from kern.agent import Agent
    from test_core import FakeBackend
    events = []
    p = Project(str(repo))
    p.refresh()
    be = FakeBackend(script)
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", **kw), events.append)
    ag.toolbox.ask = lambda kind, data: "ja"          # „git push“ fragt immer nach
    ag.run_turn(text)
    return events


def test_commit_waits_until_the_change_is_checked(repo, tmp_path):
    # Gesehen 18.12.2026 (C1, gemma4): Commit vor dem Selbsttest – bei Rot wäre Ungeprüftes committet gewesen
    (repo / "test_rechnung.py").write_text("from rechnung import netto\n\ndef test_netto():\n"
                                            "    assert netto(119) == 100\n", encoding="utf-8")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "Test")
    script = [("edit_file", {"path": "rechnung.py", "old_text": "return b / 1.19", "new_text": "return round(b / 1.19, 2)"}),
              ("git_commit", {"message": "Netto auf Cent runden"}), "Erledigt und committet."]
    ev = _agent(repo, tmp_path, script, "Runde netto auf Cent und committe die Änderung.")
    steps = [(e["type"], e.get("tool")) for e in ev if e["type"] in ("step_start", "verified")]
    first_commit = next(e for e in ev if e["type"] == "step_end" and e.get("summary") == "Commit folgt nach der Prüfung")
    assert first_commit
    i_ver = steps.index(("verified", None))
    i_commit = max(i for i, s in enumerate(steps) if s == ("step_start", "git_commit"))
    assert i_ver < i_commit, steps
    assert g(repo, "log", "-1", "--format=%s").strip() == "Netto auf Cent runden"
    assert "rechnung.py" not in g(repo, "status", "--porcelain")


def test_commit_skipped_when_check_is_red(repo, tmp_path):
    (repo / "test_rechnung.py").write_text("from rechnung import netto\n\ndef test_netto():\n"
                                            "    assert netto(119) == 99\n", encoding="utf-8")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "Test")
    script = [("edit_file", {"path": "rechnung.py", "old_text": "return b / 1.19", "new_text": "return round(b / 1.19, 2)"}),
              ("git_commit", {"message": "Netto runden"})] + ["Fertig."] * 8
    ev = _agent(repo, tmp_path, script, "Runde netto auf Cent und committe die Änderung.", max_steps=6)
    assert g(repo, "rev-list", "--count", "HEAD").strip() == "2"
    assert any(e["type"] == "notice" and "Commit nicht ausgeführt" in e.get("text", "") for e in ev)


def test_branch_name_with_fix_does_not_start_test_run(repo, tmp_path):
    (repo / "test_rechnung.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "Test")
    ev = _agent(repo, tmp_path, [("git_branch", {"name": "fix/netto-runden"}), "Zweig angelegt."],
                "Lege einen Branch fix/netto-runden an.")
    assert not any("führt zuerst die Tests aus" in e.get("text", "") for e in ev if e["type"] == "notice")
    assert g(repo, "branch", "--show-current").strip() == "fix/netto-runden"


def test_history_context_lists_new_files(repo):
    from kern import verlauf
    changed(repo)
    text, info = verlauf.context_block(repo, "Was habe ich seit dem letzten Commit geändert?")
    assert "neu.py" in text and "_selbsttest.py" not in text and "neu.py" in info["files"]


def test_build_artifacts_stay_out_and_deferred_commit_takes_task_files(repo, tmp_path):
    # Gesehen 18.12.2026 (C1, gemma4): zurückgestellter Commit nahm __pycache__/rechnung.cpython-312.pyc mit
    (repo / "notizen.txt").write_text("alte offene Notiz\n", encoding="utf-8")
    script = [("edit_file", {"path": "rechnung.py", "old_text": "return b / 1.19", "new_text": "return round(b / 1.19, 2)"}),
              ("run_command", {"command": "python -c \"import py_compile; py_compile.compile('rechnung.py')\""}),
              ("git_commit", {"message": "Netto auf Cent runden"}), "Erledigt."]
    _agent(repo, tmp_path, script, "Runde netto auf Cent und committe die Korrektur.", selftest=False)
    assert (repo / "__pycache__").is_dir()
    assert g(repo, "show", "--name-only", "--format=", "HEAD").split() == ["rechnung.py"]
    assert "notizen.txt" in g(repo, "status", "--porcelain", "--untracked-files=all")


def test_commit_plan_skips_artifacts_unless_named(repo):
    from kern import gitchat
    (repo / "__pycache__").mkdir()
    (repo / "__pycache__" / "x.pyc").write_bytes(b"\0")
    (repo / ".env").write_text("K=1\n", encoding="utf-8")
    keep, skipped = gitchat.commit_plan(repo, [], gh.SECRET_PATTERNS)
    assert keep == [] and any("x.pyc" in s for s in skipped) and any(".env" in s for s in skipped)
    keep, _ = gitchat.commit_plan(repo, ["__pycache__/x.pyc"], gh.SECRET_PATTERNS)
    assert keep == ["__pycache__/x.pyc"]


# ---------- Gesehen 28.12.2026: Commit erst nach der letzten Antwort, Hochladen im selben Auftrag unmöglich ----------
_EDIT = ("edit_file", {"path": "rechnung.py", "old_text": "return b / 1.19", "new_text": "return round(b / 1.19, 2)"})


def _mit_ziel(repo, tmp_path, soll=100):
    (repo / "test_rechnung.py").write_text("from rechnung import netto\n\ndef test_netto():\n"
                                            f"    assert netto(119) == {soll}\n", encoding="utf-8")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "Test")
    g(repo, "checkout", "-q", "-b", "fix/netto")
    ziel = tmp_path / "ziel.git"
    subprocess.run(["git", "init", "-q", "--bare", str(ziel)], check=True)
    g(repo, "remote", "add", "origin", str(ziel))
    return ziel


def _ziel_log(ziel, zweig="fix/netto"):
    return subprocess.run(["git", "-C", str(ziel), "log", "--format=%s", zweig], capture_output=True, text=True).stdout.split("\n")


def test_push_in_the_same_task_commits_first(repo, tmp_path):
    ziel = _mit_ziel(repo, tmp_path)
    script = [_EDIT, ("git_commit", {"message": "Netto auf Cent runden"}),
              ("run_command", {"command": "git push origin fix/netto"}), "Committet und hochgeladen."]
    ev = _agent(repo, tmp_path, script, "Runde netto auf Cent, committe und lade es hoch.")
    assert _ziel_log(ziel)[0] == "Netto auf Cent runden"
    folge = [e.get("tool") or "verified" for e in ev if e["type"] in ("step_start", "verified")]
    assert folge.index("verified") < len(folge) - 1 - folge[::-1].index("git_commit"), folge
    assert folge.count("git_commit") == 2, folge                     # zurückgestellt und ausgeführt, am Ende nicht noch einmal
    assert folge.count("verified") == 1, folge                       # die Tests laufen am Ende nicht doppelt


def test_push_with_red_tests_uploads_nothing(repo, tmp_path):
    ziel = _mit_ziel(repo, tmp_path, soll=99)
    script = [_EDIT, ("git_commit", {"message": "Netto runden"}),
              ("run_command", {"command": "git push origin fix/netto"})] + ["Die Tests sind rot."] * 8
    ev = _agent(repo, tmp_path, script, "Runde netto auf Cent, committe und lade es hoch.", max_steps=8)
    assert _ziel_log(ziel) == [""]
    assert g(repo, "log", "-1", "--format=%s").strip() == "Test"
    assert any(e["type"] == "step_end" and "Prüfung ist rot" in (e.get("summary") or "") for e in ev)


def test_branch_switch_keeps_the_commit_on_its_branch(repo, tmp_path):
    _mit_ziel(repo, tmp_path)
    script = [_EDIT, ("git_commit", {"message": "Netto auf Cent runden"}),
              ("run_command", {"command": "git checkout -b andere"}), "Fertig."]
    _agent(repo, tmp_path, script, "Runde netto auf Cent, committe und lege danach den Zweig andere an.")
    assert g(repo, "log", "-1", "--format=%s", "fix/netto").strip() == "Netto auf Cent runden"
    assert g(repo, "branch", "--show-current").strip() == "andere"


def test_two_commits_with_different_files_are_both_made(repo, tmp_path):
    _mit_ziel(repo, tmp_path)
    script = [_EDIT, ("git_commit", {"message": "Netto auf Cent runden", "files": ["rechnung.py"]}),
              ("write_file", {"path": "steuer.py", "content": "SATZ = 19\n"}),
              ("git_commit", {"message": "Steuersatz ergänzen", "files": ["steuer.py"]}), "Fertig."]
    _agent(repo, tmp_path, script, "Runde netto auf Cent, lege steuer.py mit SATZ an und committe beides getrennt.")
    assert g(repo, "log", "-2", "--format=%s").split("\n")[:2] == ["Steuersatz ergänzen", "Netto auf Cent runden"]


def test_own_git_commit_leaves_no_failed_step_at_the_end(repo, tmp_path):
    _mit_ziel(repo, tmp_path)
    script = [_EDIT, ("git_commit", {"message": "Netto runden"}),
              ("run_command", {"command": 'git commit -a -m "Netto selbst committet"'}), "Fertig."]
    ev = _agent(repo, tmp_path, script, "Runde netto auf Cent und committe die Änderung.")
    assert g(repo, "log", "-1", "--format=%s").strip() == "Netto selbst committet"
    assert not any(e["type"] == "step_end" and "nichts zu committen" in (e.get("summary") or "") for e in ev)


def test_which_commands_need_the_commit_first(repo, tmp_path):
    from kern.agent import Agent
    from test_core import FakeBackend
    p = Project(str(repo))
    p.refresh()
    ag = Agent(p, FakeBackend([]), settings(tmp_path), lambda e: None)
    ag._pending_commit = {"message": "x", "files": ["rechnung.py"]}

    def art(cmd):
        return ag._braucht_commit({"name": "run_command", "arguments": {"command": cmd}})
    assert art("git push") == art("git -C . push origin x") == art("gh pr create --fill") == "hoch"
    assert art("git checkout main && git checkout -b neu") == art("git switch main") == art("git checkout main") == "zweig"
    for cmd in ("git checkout rechnung.py", "git checkout -- rechnung.py", "git status", "npm test", "git stash",
                "git commit -a -m x && git push", "git log --oneline"):
        assert art(cmd) == "", cmd
