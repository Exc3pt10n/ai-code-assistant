"""App-Bericht vom 01.01.2027, 22:14: Kommentare zu einem Pull-Request lesen, umsetzen und hochladen."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import github, guard, issues, ohneauftrag, tools  # noqa: E402
from test_schritte import agent as _agent  # noqa: E402

GH007 = "remote: error: GH007: Your push would publish a private email address.\n ! [remote rejected] x -> x"
NEU = "7+muster@users.noreply.github.com"


def agent(tmp_path, script, **kw):
    ag, be, _ = _agent(tmp_path, script, **kw)
    return ag, be, ag.project.root


def g(root, *a):
    return subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def repo(root):
    g(root, "init", "-q", "-b", "main")
    g(root, "config", "user.name", "Muster")
    g(root, "config", "user.email", "privat@example.invalid")
    g(root, "add", "-A")
    g(root, "commit", "-q", "--allow-empty", "-m", "Start")


# ---------------------------------------------------------------- private E-Mail-Adresse
def _mail(tmp_path, monkeypatch, antwort="ja", commits=1, **kw):
    ag, _, root = agent(tmp_path, [], **kw)
    repo(root)
    g(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    for i in range(commits):
        (root / f"c{i}.txt").write_text("x")
        g(root, "add", "-A")
        g(root, "commit", "-q", "-m", f"c{i}")
    fragen = []
    ag.toolbox.ask = lambda kind, d: fragen.append((kind, d)) or antwort
    monkeypatch.setattr(github.GitHub, "user", lambda self: {"id": 7, "login": "muster"})
    return ag.toolbox, fragen, root


def test_refused_private_address_is_replaced_after_a_question(tmp_path, monkeypatch):
    tb, fragen, root = _mail(tmp_path, monkeypatch)
    assert tb._private_mail("everything up to date") == "" and not fragen
    text = tb._private_mail(GH007)
    assert fragen == [("git_mail", {"neu": NEU})] and g(root, "config", "--local", "user.email") == NEU
    assert "--amend --reset-author" in text and "rebase" not in text
    assert tb._private_mail(GH007) and len(fragen) == 1              # schon eingestellt: nicht noch einmal fragen


def test_several_commits_are_rewritten_with_the_named_command(tmp_path, monkeypatch):
    tb, _, root = _mail(tmp_path, monkeypatch, commits=3)
    befehl = tb._private_mail(GH007).split("`")[1]
    subprocess.run(befehl, shell=True, cwd=root, check=True, capture_output=True)
    assert set(g(root, "log", "-3", "--format=%ae %ce").split()) == {NEU}
    assert "privat@example.invalid" in g(root, "log", "-4", "--format=%ae")     # der hochgeladene bleibt


@pytest.mark.parametrize("antwort, kw, gefragt", [("nein", {}, 1), ("ja", {"unattended": True}, 0)])
def test_without_a_yes_the_address_stays(tmp_path, monkeypatch, antwort, kw, gefragt):
    tb, fragen, root = _mail(tmp_path, monkeypatch, antwort)
    tb.settings.values.update(kw)
    assert "Do not change the address" in tb._private_mail(GH007) and len(fragen) == gefragt
    assert g(root, "config", "user.email") == "privat@example.invalid"


def test_commits_of_others_are_not_rewritten(tmp_path, monkeypatch):
    tb, _, root = _mail(tmp_path, monkeypatch)
    g(root, "-c", "user.email=andere@example.invalid", "commit", "-q", "--allow-empty", "-m", "fremd")
    assert "do not rewrite them" in tb._private_mail(GH007)


# ---------------------------------------------------------------- Zweigwechsel
def _zweige(tmp_path):
    ag, be, root = agent(tmp_path, ["eins", "zwei", "drei", "vier"], compact=False)
    for i in range(6):
        (root / f"m{i}.py").write_text(f"def f{i}():\n    return {i}\n", encoding="utf-8")
    repo(root)
    g(root, "branch", "fix")
    (root / "neu.py").write_text("def neu():\n    return 1\n", encoding="utf-8")
    g(root, "add", "-A")
    g(root, "commit", "-q", "-m", "ausgelagert")
    return ag, be, root


def test_switching_the_branch_keeps_the_prompt(tmp_path):
    ag, _, root = _zweige(tmp_path)
    ag.run_turn("Was macht f1?")
    vorher = ag.system
    g(root, "checkout", "-q", "fix")
    ag.run_turn("Und was macht f2?")
    text = ag.history[-2]["content"]
    assert ag.system == vorher and "neu.py" in vorher
    assert "now on git branch fix" in text and "neu.py" in text and "(deleted)" not in text and "switch from git branch main to fix" in text
    ag.run_turn("Und was macht f3?")
    assert "git branch" not in ag.history[-2]["content"]             # nur einmal
    g(root, "checkout", "-q", "main")
    ag.run_turn("Und was macht f4?")
    assert ag.system == vorher and "branch main again" in ag.history[-2]["content"]


def test_deleted_files_still_renew_the_map(tmp_path):
    ag, _, root = _zweige(tmp_path)
    ag.run_turn("Was macht f1?")
    g(root, "checkout", "-q", "-b", "aufgabe")                       # neuer Zweig auf demselben Stand
    (root / "neu.py").unlink()
    ag.run_turn("Und was macht f2?")
    assert "neu.py" not in ag.system and "neu.py (deleted)" in ag.history[-2]["content"] and "git branch" not in ag.history[-2]["content"]


# ---------------------------------------------------------------- „Lies …“
@pytest.mark.parametrize("text, ja", [
    ("Lies bitte die Kommentare zum PR (https://github.com/a/b/pull/674)", True), ("Lies die README", True),
    ("Read the review comments", True),
    ("Lies den Code und such nach Fehlern", False), ("Lies a.py und sag mir, ob das stimmt", False), ("Prüfe die Datei", False),
    ("Lies die Kommentare und setze sie um", False),
])
def test_reading_is_not_a_search_for_bugs(text, ja):
    assert ohneauftrag.nur_vorlesen(text) is ja


def test_reading_gets_its_own_note(tmp_path):
    ag, _, _ = agent(tmp_path, ["Da steht nichts.", "Fertig."])
    ag.run_turn("Lies bitte die Kommentare zum PR")
    text = ag.history[0]["content"]
    assert ohneauftrag.LESE_HINWEIS in text and ohneauftrag.SUCH_HINWEIS not in text
    assert ag._was_read_only()


# ---------------------------------------------------------------- Pull-Request lesen
def _pr(**kw):
    return {"pr": True, "number": 1, "repo": "a/b", "state": "open", "created": "", "title": "t", "author": "x", "labels": [], "head": "h",
            "base": "m", "dateien": 2, "konflikt": False, "checks": [], "text": "t", "comments": [], "anzahl": 0, **kw}


def test_pull_request_says_what_is_not_there():
    text = issues.daten(_pr())
    assert "GitHub reports none" in text and "no comments on lines of code and no reviews" in text
    k = {"author": "x", "text": "", "time": "2027-01-01", "kind": "review", "state": "APPROVED"}
    text = issues.daten(_pr(comments=[k], anzahl=1, checks=[{"title": "ci", "stand": "wartet"}]))
    assert "1 waiting for approval" in text and "Verdict: approved" in text and "no reviews" not in text and "no comments on lines" in text


# ---------------------------------------------------------------- Linux-Schreibweisen unter Windows
def _win(befehl, root, da=()):
    return tools.adapt_command(befehl, root, windows=True, which=lambda n: n if n in da else None)


@pytest.mark.parametrize("befehl, neu", [
    ("GIT_A=1+x@y.z GIT_B='b c' git commit --amend", 'set "GIT_A=1+x@y.z"&& set "GIT_B=b c"&& git commit --amend'),
    ("CI=true npm test", 'set "CI=true"&& npm test'),
    ("git show x:R.md | sed -n '121,140p'", 'git show x:R.md | sed -n "121,140p"'),
    ("A=$B npm test", "A=$B npm test"), ('node -e "a=1 b"', 'node -e "a=1 b"'), ("git log --format=%h", "git log --format=%h"),
    ("sed -i s/a/b/ x", "sed -i s/a/b/ x"),
])
def test_linux_notation_is_translated(tmp_path, befehl, neu):
    assert _win(befehl, tmp_path, da=("sed",)) == neu


def test_sed_comes_from_git(tmp_path, monkeypatch):
    exe = tmp_path / "Git" / "usr" / "bin" / "sed.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr(tools.gitsicher, "finden", lambda n, projekt=None: str(tmp_path / "Git" / "cmd" / "git.exe"))
    assert _win("git log | sed -n 5p", tmp_path / "p") == f'git log | "{exe}" -n "5p"'


def test_translated_commands_keep_the_safety_rules(tmp_path):
    for befehl in ("A=1 git push --force", "A=1 git reset --hard", "A=1 rm -rf /"):
        assert guard.check(_win(befehl, tmp_path), tmp_path)[0] != "ok" and guard.check(befehl, tmp_path)[0] == guard.check(_win(befehl, tmp_path), tmp_path)[0]
    assert ohneauftrag.git_tat(_win("A=1 git commit --amend", tmp_path))
    sed = '"C:\\Program Files\\Git\\usr\\bin\\sed.exe" -n "1,5p" main.js'
    assert guard.check(sed, tmp_path)[0] == "ok" and not ohneauftrag.veraendert(sed)
