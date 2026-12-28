"""/review mit der Nummer eines Pull-Requests: Stand holen, prüfen, Funde nach einem Ja veröffentlichen."""
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import github as gh  # noqa: E402
from kern import prpruefung  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402
from test_review import Modell  # noqa: E402

ALT = "def schnitt(werte):\n    if not werte:\n        return 0\n    return sum(werte) / len(werte)\n\n\ndef netto(b):\n    return b / 1.19\n"
NEU = ALT.replace("    if not werte:\n        return 0\n", "").replace("1.19", "1.19  # Satz")
FUND = "hoch | a.py:2 | Division durch 0 bei leerer Liste, frag @anna | Vorher prüfen"
JA = "URTEIL: STIMMT\nZEILE: 2\nBELEG: return sum(werte) / len(werte)\nSCHWERE: hoch\nGRUND: Leere Liste."


def git(root, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *a], cwd=root, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def pr(tmp_path, monkeypatch):
    """Lokaler Klon auf main; der Pull-Request liegt nur auf der Gegenseite, und main ist dort schon weiter."""
    oben, quelle, hier = tmp_path / "oben.git", tmp_path / "quelle", tmp_path / "hier"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(oben)], check=True)
    quelle.mkdir()
    git(quelle, "init", "-q", "-b", "main")
    (quelle / "a.py").write_text(ALT, encoding="utf-8", newline="\n")
    git(quelle, "add", "-A")
    git(quelle, "commit", "-qm", "eins")
    git(quelle, "push", "-q", str(oben), "main")
    subprocess.run(["git", "clone", "-q", str(oben), str(hier)], check=True, capture_output=True)
    git(quelle, "switch", "-qc", "fremd")
    (quelle / "a.py").write_text(NEU, encoding="utf-8", newline="\n")
    git(quelle, "commit", "-qam", "zwei")
    git(quelle, "push", "-q", str(oben), "fremd:refs/pull/12/head")
    sha = git(quelle, "rev-parse", "HEAD")
    git(quelle, "switch", "-q", "main")
    alt = git(quelle, "rev-parse", "HEAD")
    (quelle / "nur_main.py").write_text("x = 1\n", encoding="utf-8")
    git(quelle, "add", "-A")
    git(quelle, "commit", "-qm", "drei")
    git(quelle, "push", "-q", str(oben), "main")

    class Netz:
        antwort = {"title": "[Klick](https://evil.example) schneller", "html_url": "https://github.com/n/r/pull/12", "user": {"login": "mallory"},
                   "head": {"sha": sha, "ref": "fremd"}, "base": {"sha": alt, "ref": "main"}, "mergeable": False}
        gesendet, ablehnen = [], False

        def req(self, _c, method, path, body=None, **_k):
            if method == "POST":
                if self.ablehnen and body.get("comments"):
                    raise gh.GitHubError("Line could not be resolved", 422)
                self.gesendet.append((path, body))
                return {"html_url": "https://github.com/n/r/pull/12#pullrequestreview-1"}, {}
            if path == "/repos/n/r/pulls/12":
                return self.antwort, {}
            if "/check-runs" in path:
                return {"total_count": 1, "check_runs": [{"id": 1, "name": "windows", "status": "completed", "conclusion": "failure"}]}, {}
            if path.endswith("/status?per_page=100"):
                return {"statuses": []}, {}
            raise gh.GitHubError("Nicht gefunden", 404)
    n = Netz()
    n.gesendet, n.root, n.quelle, n.oben = [], hier, quelle, oben
    monkeypatch.setattr(gh.GitHub, "_req", lambda self, *a, **k: n.req(self, *a, **k))
    monkeypatch.setattr(gh.GitHub, "repo_name", lambda self, root: "n/r")
    return n


def lauf(n, tmp_path, be, *texte, antwort="ja", unter="", allein=False, **kw):
    ev = []

    def ereignis(e):
        ev.append(e)
        if e["type"] == "permission":
            threading.Timer(0.02, ag.answer_permission, (e["id"], antwort)).start()
    ag = Agent(Project(str(n.root / unter)), be, settings(tmp_path, **{"permission_mode": "alles", "github_token": "t0ken", **kw}), ereignis)
    ag.settings.values["unattended"] = allein
    for t in texte:
        ag.run_turn(t)
    return ev, "".join(e["delta"] for e in ev if e["type"] == "text")


# ---------------------------------------------------------------- verstehen
def test_what_counts_as_a_pull_request():
    z = prpruefung.ziel
    assert z("674") == z("#674") == z("PR 674") == z("pull request #674") == ("", 674, "")
    assert z("674 achte auf Nullwerte") == ("", 674, "achte auf Nullwerte") and z("a/b#3") == ("a/b", 3, "")
    assert z("https://github.com/a/b/pull/3/files") == ("a/b", 3, "")
    for anderes in ("", "all", "main", "1234567", "a.py", "0", "674abc", "https://github.com/a/b/issues/3", "https://evil.example/a/b/pull/3", "achte auf 12"):
        assert z(anderes) is None, anderes


def test_sentences():
    v, p = prpruefung.verstehen, prpruefung.posten_verlangt
    assert v("Prüfe PR 12") == v("Review PR #12, bitte".replace(",", "")) == v("please review the pull request 12") == "/review #12"
    assert v("Prüfe den PR 12 auf Sicherheitslücken.") == "/security #12"
    assert not v("Prüfe PR 12 und merge ihn") and not v("Prüfe Rechnung 12") and not v("Worum geht es in PR 12?")
    for ja in ("Poste die Funde auf GitHub", "Bitte veröffentliche das Review im PR 12".replace("im", "in"), "Schreibe die Funde als Kommentar an den PR", "Post the findings on GitHub."):
        assert p(ja), ja
    for nein in ("Poste die Funde nicht auf GitHub", "Schreibe die Funde in eine Datei", "Poste die Funde auf GitHub und merge"):
        assert not p(nein), nein


# ---------------------------------------------------------------- prüfen
def test_reviews_the_pull_request_without_touching_the_folder(pr, tmp_path):
    vorher = (git(pr.root, "rev-parse", "HEAD"), git(pr.root, "for-each-ref", "refs/heads"), git(pr.root, "status", "--porcelain"))
    be = Modell(FUND, JA)
    ev, text = lauf(pr, tmp_path, be, "/review 12 achte auf Nullwerte")
    assert not ev[-1]["error"], ev[-1]
    assert "     -|     if not werte:" in be.seen[0] and "achte auf Nullwerte" in be.seen[0] and "nur_main" not in be.seen[0]
    assert "evil.example" not in "".join(be.seen) and "mallory" not in "".join(be.seen)                # Titel und Namen sieht das Modell nicht
    assert "Pull-Request #12" in text and "**1 Fund** (1 hoch)" in text and "`a.py:2`" in text
    assert "[Klick](" not in text and "windows" in text and "Konflikte" in text and "Poste die Funde auf GitHub" in text and "Behebe Fund 1" not in text
    assert vorher == (git(pr.root, "rev-parse", "HEAD"), git(pr.root, "for-each-ref", "refs/heads"), git(pr.root, "status", "--porcelain"))
    assert (pr.root / "a.py").read_text(encoding="utf-8") == ALT and pr.gesendet == []


def test_merged_pull_request_shows_its_own_changes(pr, tmp_path):
    git(pr.quelle, "merge", "-q", "--no-edit", "fremd")
    git(pr.quelle, "push", "-q", str(pr.oben), "main")
    pr.antwort.update(merged_at="2026-12-28T10:00:00Z")
    be = Modell("KEINE FUNDE")
    _, text = lauf(pr, tmp_path, be, "Prüfe PR 12")
    assert "=== a.py" in be.seen[0] and "Keine Funde" in text and "Konflikte" not in text


def test_errors_are_clear(pr, tmp_path):
    for text, teil, kw in (("/review 99", "Nicht gefunden", {}), ("/review fremd/x#1", "fremd/x", {}), ("/review 12", "nicht verbunden", {"github_token": ""}),
                           ("/review 12", "wenn du dabei bist", {"allein": True})):
        ev, _ = lauf(pr, tmp_path, Modell("KEINE FUNDE"), text, **kw)
        assert teil in (ev[-1]["error"] or ""), (text, ev[-1])


# ---------------------------------------------------------------- veröffentlichen
def test_findings_are_posted_only_after_a_yes(pr, tmp_path):
    ev, text = lauf(pr, tmp_path, Modell(FUND, JA), "/review 12", "Poste die Funde auf GitHub", antwort="nein")
    frage = [e for e in ev if e["type"] == "permission"]
    assert len(frage) == 1 and frage[0]["kind"] == "github_action" and "Division durch 0" in frage[0]["text"] and "`a.py:2`" in frage[0]["text"]
    assert pr.gesendet == [] and "Nicht veröffentlicht" in text
    ev, text = lauf(pr, tmp_path, Modell(FUND, JA), "/review 12", "Poste die Funde auf GitHub", "Poste die Funde auf GitHub")
    (pfad, body), = pr.gesendet                                                                        # beim zweiten Mal nicht noch einmal
    assert pfad == "/repos/n/r/pulls/12/reviews" and body["event"] == "COMMENT" and body["commit_id"] == pr.antwort["head"]["sha"]
    assert body["comments"] == []                         # Zeile 2 selbst ist unverändert (nur davor wurde gelöscht): steht im Text
    assert "`a.py:2`" in body["body"] and "@anna" not in body["body"] and "test-model" in body["body"]


def test_changed_line_gets_the_comment_and_a_refusal_falls_back(pr, tmp_path):
    fund, ja = "mittel | a.py:6 | Satz fest im Code | Konstante", "URTEIL: STIMMT\nZEILE: 6\nBELEG: return b / 1.19  # Satz\nGRUND: x"
    lauf(pr, tmp_path, Modell(fund, ja), "/review 12", "Post the findings on GitHub")
    k, = pr.gesendet.pop()[1]["comments"]
    assert (k["path"], k["line"], k["side"]) == ("a.py", 6, "RIGHT")
    pr.ablehnen = True
    _, text = lauf(pr, tmp_path, Modell(fund, ja), "/review 12", "Poste die Funde auf GitHub", herkunft=False)
    body = pr.gesendet.pop()[1]
    assert "comments" not in body and "`a.py:6`" in body["body"] and "test-model" not in body["body"] and "davon 0" in text


def test_old_forms_of_review_still_work(pr, tmp_path):
    be = Modell("KEINE FUNDE")
    ev, text = lauf(pr, tmp_path, be, "/review a.py")
    assert not ev[-1]["error"] and "a.py" in text and "Pull-Request" not in text
