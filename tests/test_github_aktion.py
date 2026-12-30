"""Kommentieren, schließen und mergen auf GitHub: jeder Schritt mit Rückfrage (Entscheidung Sebastian 28.12.2026)."""
import pytest

from kern import github as gh
from kern.project import Project
from kern.tools import Toolbox, tool_specs
from test_core import settings


class Netz:
    """Statt GitHub: feste Antworten, alle ändernden Anfragen werden aufgezeichnet."""
    def __init__(self):
        self.issue = {"number": 5, "title": "Lampe flackert", "state": "open", "html_url": "https://github.com/n/r/issues/5"}
        self.pr = {"head": {"sha": "abcdef1234567", "ref": "fix/lampe"}, "commits": 2, "draft": False, "mergeable": True,
                   "base": {"ref": "main", "repo": {"allow_merge_commit": False, "allow_squash_merge": True}}}
        self.laeufe = [{"name": "tests", "status": "completed", "conclusion": "success"}]
        self.gesendet = []

    def __call__(self, _client, method, path, body=None, **_kw):
        if method != "GET":
            self.gesendet.append((method, path, body))
            return {"html_url": "https://github.com/n/r/issues/5#c1", "sha": "99887766"}, {}
        if "/check-runs" in path:
            return {"total_count": len(self.laeufe), "check_runs": self.laeufe}, {}
        if path.endswith("/status"):
            return {"statuses": []}, {}
        return (self.pr if "/pulls/" in path else self.issue), {}


@pytest.fixture
def netz(monkeypatch):
    n = Netz()
    monkeypatch.setattr(gh.GitHub, "_req", lambda self, *a, **k: n(self, *a, **k))
    monkeypatch.setattr(gh.GitHub, "repo_name", lambda self, root: "n/r")
    return n


@pytest.fixture
def kasten(netz, tmp_path):
    (tmp_path / "p").mkdir()
    fragen = []

    def bauen(antwort="ja", **kw):
        return Toolbox(Project(tmp_path / "p"), settings(tmp_path, **{"permission_mode": "alles", "github_token": "t0ken", **kw}),
                       lambda k, d: fragen.append((k, d)) or antwort, lambda: False), fragen
    return bauen


def test_every_step_asks_even_in_automatic_mode(netz, kasten):
    tb, fragen = kasten()
    assert tb.run("github_action", {"action": "comment", "number": 5, "text": "Behoben in 1.2"}).ok
    assert tb.run("github_action", {"action": "close", "number": "#5", "reason": "not_planned"}).ok
    assert [(k, d["action"], d["title"]) for k, d in fragen] == [("github_action", "comment", "Lampe flackert"),
                                                                 ("github_action", "close", "Lampe flackert")]
    assert fragen[0][1]["text"] == "Behoben in 1.2" and fragen[0][1]["repo"] == "n/r"
    assert netz.gesendet == [("POST", "/repos/n/r/issues/5/comments", {"body": "Behoben in 1.2"}),
                             ("PATCH", "/repos/n/r/issues/5", {"state": "closed", "state_reason": "not_planned"})]


def test_nothing_is_sent_after_a_no_or_without_anyone_to_ask(netz, kasten):
    netz.issue["pull_request"] = {}
    unbeaufsichtigt = kasten()[0]
    unbeaufsichtigt.settings.values["unattended"] = True        # wie in geplanten Läufen und beim Modellvergleich
    for tb in (kasten("nein")[0], unbeaufsichtigt):
        for a in ({"action": "comment", "text": "x"}, {"action": "close"}, {"action": "merge"}):
            assert not tb.run("github_action", {"number": 5, **a}).ok
    assert netz.gesendet == []


def test_merge_takes_exactly_the_confirmed_version(netz, kasten):
    netz.issue["pull_request"] = {"merged_at": None}
    netz.laeufe += [{"name": "windows", "status": "completed", "conclusion": "failure"}, {"name": "linux", "status": "in_progress"}]
    tb, fragen = kasten()
    r = tb.run("github_action", {"action": "merge", "number": 5})
    assert r.ok and "into main" in r.text
    d = fragen[0][1]
    assert (d["rot"], d["offen"], d["gruen"], d["bekannt"], d["base"], d["sha"]) == (["windows"], ["linux"], 1, True, "main", "abcdef1")
    assert netz.gesendet == [("PUT", "/repos/n/r/pulls/5/merge", {"sha": "abcdef1234567", "merge_method": "squash"})]


def test_merge_that_cannot_work_does_not_ask(netz, kasten):
    tb, fragen = kasten()
    assert "not a pull request" in tb.run("github_action", {"action": "merge", "number": 5}).text
    netz.issue["pull_request"] = {}
    netz.pr["draft"] = True
    assert "draft" in tb.run("github_action", {"action": "merge", "number": 5}).text
    netz.pr.update(draft=False, mergeable=False)
    assert "conflicts" in tb.run("github_action", {"action": "merge", "number": 5}).text
    netz.issue.update(state="closed", pull_request={"merged_at": "2026-12-28"})
    assert "already merged" in tb.run("github_action", {"action": "merge", "number": 5}).text
    assert fragen == [] and netz.gesendet == []


def test_unknown_checks_are_reported_as_unknown(netz, kasten, monkeypatch):
    netz.issue["pull_request"] = {}

    def req(self, method, path, body=None, **k):
        if "/check-runs" in path:
            raise gh.GitHubError("403", 403)
        return netz(self, method, path, body, **k)
    monkeypatch.setattr(gh.GitHub, "_req", req)
    tb, fragen = kasten("nein")
    tb.run("github_action", {"action": "merge", "number": 5})
    assert fragen[0][1]["bekannt"] is False


@pytest.mark.parametrize("a", [{"action": "delete", "number": 5}, {"action": "close", "number": 0}, {"action": "comment", "number": 5},
                               {"action": "close", "number": 5, "text": "Grund"}, {"action": "close", "number": 5, "repo": "../user"},
                               {"action": "close", "number": 5, "repo": "n/r/../../user"}])
def test_bad_input_changes_nothing(netz, kasten, a):
    tb, fragen = kasten()
    assert not tb.run("github_action", a).ok
    assert fragen == [] and netz.gesendet == []


def test_not_offered_when_reading_only_or_unattended():
    def namen(**kw):
        return {t["function"]["name"] for t in tool_specs(kw)}
    assert "github_action" in namen()
    assert "github_action" not in namen(work_mode="chat", chat_project=True) | namen(unattended=True)


def test_labels_are_set_after_a_question_and_must_exist(netz, kasten, monkeypatch):
    netz.issue.update({"pull_request": {}, "labels": [{"name": "bug"}]})
    monkeypatch.setattr(gh.GitHub, "labels", lambda self, repo: ["major", "minor", "no-release", "bug", "gut so"])
    tb, fragen = kasten()
    r = tb.run("github_action", {"action": "label", "number": 5, "labels": ["Minor", "gut so"], "remove_labels": "bug, major"})
    assert r.ok and "added minor, gut so" in r.text and "removed bug" in r.text
    assert (fragen[0][1]["dazu"], fragen[0][1]["weg"]) == (["minor", "gut so"], ["bug"])       # major hing gar nicht dran
    assert netz.gesendet == [("POST", "/repos/n/r/issues/5/labels", {"labels": ["minor", "gut so"]}),
                             ("DELETE", "/repos/n/r/issues/5/labels/bug", None)]
    netz.gesendet.clear()
    r = tb.run("github_action", {"action": "label", "number": 5, "labels": ["feature"]})
    assert not r.ok and "minor" in r.text                       # GitHub würde es sonst still anlegen
    assert "Nothing to do" in tb.run("github_action", {"action": "label", "number": 5, "labels": ["bug"]}).text
    assert not tb.run("github_action", {"action": "label", "number": 5}).ok
    assert not kasten("nein")[0].run("github_action", {"action": "label", "number": 5, "labels": ["minor"]}).ok
    assert netz.gesendet == [] and len(fragen) == 2
