"""Sprint 19, G1 + G2: eigener Zweig je Aufgabe, Aufräumen nach dem Zusammenführen."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import zweig, zweigname  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.gitchat import GitError  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, _git_pair, settings  # noqa: E402
from test_gitchat import g  # noqa: E402

EDIT = ("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})
READ = ("read_file", {"path": "app.py"})


@pytest.fixture
def pair(tmp_path, monkeypatch):
    """Zweignamen sind zufällig: für diese Tests ein fester Vorrat."""
    monkeypatch.setattr(zweigname.random, "shuffle", lambda x: None)
    return _git_pair(tmp_path)


def agent(root, tmp_path, script, answer=None, **kw):
    kw = {"selftest": False, "rule_review": False, "plan_mode": "nie", "lint": False, **kw}
    p = Project(str(root))
    p.refresh()
    events, asks = [], []
    ag = Agent(p, FakeBackend(script), settings(tmp_path, permission_mode="alles", **kw), events.append)
    ag.settings.values.update({k: v for k, v in kw.items() if k == "unattended"})
    if answer:
        def ask(kind, detail):
            asks.append((kind, detail))
            return answer
        ag._ask = ask
        ag.toolbox.ask = ask
    ag.events, ag.asks = events, asks
    return ag


def branch(root):
    return g(root, "branch", "--show-current").strip()


def made(ag):
    return [e for e in ag.events if e["type"] == "task_branch"]


def test_first_change_creates_branch_and_followups_stay(pair, tmp_path):
    a, _ = pair
    ag = agent(a, tmp_path, [READ, EDIT, "Fertig.", READ, ("edit_file", {"path": "app.py", "old_text": "x = 2", "new_text": "x = 3"}), "Fertig."])
    ag.run_turn("Setze x auf 2")
    assert branch(a) == "ai/calm-river" and [e["base"] for e in made(ag)] == ["main"]
    assert g(a, "show", "main:app.py") == "x = 1\n" and (a / "app.py").read_text() == "x = 2\n"
    assert sum("new git branch ai/calm-river" in str(m.get("content")) for m in ag.history) == 1
    ag.run_turn("Setze x auf 3")
    assert branch(a) == "ai/calm-river" and len(made(ag)) == 1


def test_question_or_rejected_change_creates_no_branch(pair, tmp_path):
    a, _ = pair
    ag = agent(a, tmp_path, [READ, "x ist 1."])
    ag.run_turn("Welchen Wert hat x?")
    assert branch(a) == "main" and not made(ag)
    ag = agent(a, tmp_path, [READ, EDIT, "Dann nicht."], answer="nein")
    ag.settings.update(permission_mode="fragen")
    ag.run_turn("Setze x auf 2")
    assert branch(a) == "main" and not made(ag)


@pytest.mark.parametrize("kw,text", [({"task_branch": False}, "Setze x auf 2"), ({"unattended": True}, "Setze x auf 2"),
                                     ({}, "Setze x auf 2, direkt auf main"), ({}, "Setze x auf 2 ohne eigenen Zweig")])
def test_switched_off(pair, tmp_path, kw, text):
    a, _ = pair
    ag = agent(a, tmp_path, [READ, EDIT, "Fertig."], **kw)
    ag.run_turn(text)
    assert branch(a) == "main" and (a / "app.py").read_text() == "x = 2\n"


def test_without_github_everything_stays_as_before(pair, tmp_path):
    a, _ = pair
    g(a, "remote", "remove", "origin")
    ag = agent(a, tmp_path, [READ, EDIT, "Fertig."])
    ag.run_turn("Setze x auf 2")
    assert branch(a) == "main" and (a / "app.py").read_text() == "x = 2\n"


@pytest.mark.parametrize("answer,want", [('["Auf den neuen Zweig mitnehmen"]', "ai/calm-river"),
                                         ('["Auf main bleiben"]', "main"), ("nein", "main")])
def test_open_changes_on_main_are_asked_about(pair, tmp_path, answer, want):
    a, _ = pair
    (a / "eigenes.txt").write_text("von Hand\n", encoding="utf-8")
    ag = agent(a, tmp_path, [READ, EDIT, "Fertig."], answer=answer)
    ag.run_turn("Setze x auf 2")
    assert branch(a) == want and (a / "eigenes.txt").read_text() == "von Hand\n"
    assert (a / "app.py").read_text() == "x = 2\n"
    qs = [d for k, d in ag.asks if k == "question"]
    assert len(qs) == 1 and "eigenes.txt" in qs[0]["questions"][0]["question"]
    # Form, die die Oberfläche erwartet – mit bloßen Texten standen dort leere Antworten
    assert [o["label"] for o in qs[0]["questions"][0]["options"]] == ["Auf den neuen Zweig mitnehmen", "Auf main bleiben"]


def test_command_that_writes_files_moves_to_branch(pair, tmp_path):
    a, _ = pair
    cmd = f'"{sys.executable}" -c "open(\'neu.txt\', \'w\').write(\'x\')"'
    ag = agent(a, tmp_path, [("run_command", {"command": cmd}), "Fertig."])
    ag.run_turn("Erzeuge neu.txt")
    assert (a / "neu.txt").exists() and branch(a) == "ai/calm-river-feature"


def test_unused_branch_is_removed_again(pair, tmp_path):
    a, _ = pair
    back = ("edit_file", {"path": "app.py", "old_text": "x = 2", "new_text": "x = 1"})
    ag = agent(a, tmp_path, [READ, EDIT, back, "Doch nicht."])
    ag.run_turn("Setze x auf 2")
    assert branch(a) == "main" and "ai/" not in g(a, "branch") and made(ag)[-1].get("dropped")


def test_name_is_unique(pair):
    a, _ = pair
    g(a, "branch", "ai/calm-river-tests")
    g(a, "update-ref", "refs/remotes/origin/ai/calm-maple-tests", "HEAD")
    assert zweig.start(a, "Test") == "ai/calm-harbor-tests"


def test_leave_saves_work_but_no_secrets(pair):
    a, _ = pair
    g(a, "switch", "-qc", "ai/eins")
    (a / "app.py").write_text("x = 5\n", encoding="utf-8")
    (a / "Größe [neu].txt").write_text("n\n", encoding="utf-8")
    (a / ".env").write_text("KEY=1\n", encoding="utf-8")
    r = zweig.leave(a)
    assert r == {"base": "main", "branch": "ai/eins", "saved": 2, "deleted": False} and branch(a) == "main"
    assert (a / "app.py").read_text() == "x = 1\n" and (a / ".env").exists()
    assert ".env" not in g(a, "ls-tree", "--name-only", "ai/eins")
    assert g(a, "show", "ai/eins:app.py") == "x = 5\n"
    g(a, "switch", "-qc", "ai/zwei")
    assert zweig.leave(a)["deleted"] and "ai/zwei" not in g(a, "branch")
    with pytest.raises(GitError):
        zweig.leave(a)                             # auf main gibt es nichts zu verlassen


def _merged(a, b, squash=True):
    g(a, "switch", "-qc", "ai/eins")
    (a / "app.py").write_text("x = 5\n", encoding="utf-8")
    g(a, "commit", "-qam", "fünf"); g(a, "push", "-q", "-u", "origin", "ai/eins")
    sha = g(a, "rev-parse", "HEAD").strip()
    g(b, "fetch", "-q"); g(b, "merge", "-q", *(["--squash"] if squash else ["--no-ff"]), "origin/ai/eins")
    if squash:
        g(b, "commit", "-qm", "Squash")
    g(b, "push", "-q", "origin", "main")
    return {"number": 1, "sha": sha, "base": "main"}


@pytest.mark.parametrize("squash", [True, False])
def test_cleanup_after_merge(pair, squash):
    a, b = pair
    pr = _merged(a, b, squash)
    zweig.cleanup(a, "ai/eins", pr, lambda: g(a, "pull", "-q", "--ff-only"))
    assert branch(a) == "main" and "ai/eins" not in g(a, "branch", "--list") and (a / "app.py").read_text() == "x = 5\n"


def test_cleanup_never_loses_work(pair):
    a, b = pair
    pr = _merged(a, b)
    def pull():
        g(a, "pull", "-q", "--ff-only")
    with pytest.raises(GitError, match="nicht in main"):
        zweig.cleanup(a, "ai/eins", {**pr, "base": "develop"}, pull)
    (a / "app.py").write_text("x = 6\n", encoding="utf-8")
    with pytest.raises(GitError, match="offene"):
        zweig.cleanup(a, "ai/eins", pr, pull)
    g(a, "commit", "-qam", "später")
    with pytest.raises(GitError, match="nicht Teil"):
        zweig.cleanup(a, "ai/eins", pr, pull)
    g(a, "reset", "-q", "--hard", "HEAD~1")
    def broken():
        raise GitError("offline")
    with pytest.raises(GitError, match="offline"):
        zweig.cleanup(a, "ai/eins", pr, broken)
    assert "ai/eins" in g(a, "branch")


def test_merged_pr_needs_a_merge(monkeypatch):
    from kern import github
    gh = github.GitHub("t")
    prs = [{"number": 1, "html_url": "u", "merged_at": None, "head": {"sha": "a"}, "base": {"ref": "main"}}]
    monkeypatch.setattr(gh, "_req", lambda *a, **k: (prs, {}))
    assert gh.merged_pr("o/r", "ai/x") is None
    prs.append({**prs[0], "number": 2, "merged_at": "2026-12-22T10:00:00Z"})
    assert gh.merged_pr("o/r", "ai/x") == {"number": 2, "html_url": "u", "title": "", "sha": "a", "base": "main"}


class GitHubStand:
    """GitHub, wie es der Zweig nach dem Zusammenführen sieht: #1 ist zusammengeführt, offen ist nur, was in `offen` steht."""
    token, offen = "t", None

    def __init__(self, pr):
        self.pr = {"html_url": "u", "title": "", **pr}

    def repo_name(self, root):
        return "o/r"

    def fetch(self, root):
        g(root, "fetch", "-q")

    def pull(self, root):
        g(root, "pull", "-q", "--ff-only")

    def find_pr(self, full, br):
        return self.offen

    def merged_pr(self, full, br):
        return self.pr


@pytest.fixture
def app(pair, tmp_path, monkeypatch):
    from kern import server
    a, b = pair
    gh = GitHubStand(_merged(a, b))
    app = server.App(settings(tmp_path, auto_update=False))
    app.project = Project(str(a))
    monkeypatch.setattr(app, "_gh", lambda: gh)
    app.stand = gh
    return app


def test_cleanup_is_offered_only_when_everything_is_merged(app):
    """Gesehen 28.12.2026: #19 war zusammengeführt, auf demselben Zweig war #20 offen, „Aufräumen“ stand trotzdem da."""
    a = app.project.root
    assert app.git_fetch()["merged"]["number"] == 1
    app.stand.pr["base"] = "develop"
    assert app.git_fetch()["merged"] is None
    app.stand.pr["base"] = "main"
    (a / "app.py").write_text("x = 6\n", encoding="utf-8")
    g(a, "commit", "-qam", "später")
    assert app.git_fetch()["merged"] is None                      # noch ohne neuen Pull-Request
    app.stand.offen = {"number": 2, "html_url": "u", "title": ""}
    r = app.git_fetch()
    assert r["merged"] is None and r["pr"]["number"] == 2


def test_click_on_a_stale_offer_deletes_nothing(app):
    a = app.project.root
    (a / "app.py").write_text("x = 6\n", encoding="utf-8")
    g(a, "commit", "-qam", "später")
    head = g(a, "rev-parse", "HEAD")
    for offen in ({"number": 2, "html_url": "u", "title": ""}, None):
        app.stand.offen = offen
        with pytest.raises(ValueError):
            app.git_cleanup()
        assert branch(a) == "ai/eins" and g(a, "rev-parse", "HEAD") == head


def test_offer_disappears_with_new_commit_or_open_pr():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    js = (Path(__file__).resolve().parent.parent / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    js = js[js.index("const mergeKey = "):js.index("const onTaskBranch = ")]
    r = subprocess.run([node, "-"], input="""
let offen = null; const prNow = () => offen;
const S = { project: { path: "p", git: { branch: "ai/x", last: { hash: "a" } } } };
""" + js + """
const m = mergedFrom({ ...S.project.git, merged: { number: 19 } }), aus = [];
const zeigt = () => aus.push(!!mergedNow(m));
zeigt(); offen = { number: 19 }; zeigt(); offen = { number: 20 }; zeigt();
offen = null; S.project.git = { branch: "ai/x", last: { hash: "b" } }; zeigt();
aus.push(!!mergedNow(mergedFrom(S.project.git)));
console.log(JSON.stringify(aus));
""", capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    assert json.loads(r.stdout) == [True, True, False, False, False]
