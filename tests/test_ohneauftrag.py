"""Zusätzliche Rückfrage, wenn das Modell etwas tun will, das niemand verlangt hat (Vorfälle vom 25.12.2026)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent, only_asks  # noqa: E402
from kern.ohneauftrag import FRAGE_HINWEIS, Auftrag, git_tat, ist_nein, kein_auftrag, loescht_dateien, spricht_von_git  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


@pytest.mark.parametrize("befehl, tat", [
    ("git status", ""), ("git branch -a", ""), ("git branch --merged master", ""), ("git branch -vv --sort=-committerdate", ""),
    ("git branch --list 'ai/*'", ""), ("git branch -r --no-merged origin/master", ""), ("git fetch --all --prune", ""), ("git tag -l 'v*'", ""),
    ("git stash list", ""), ("git remote -v", ""), ("git checkout -- a.py", ""), ("git checkout HEAD~1 -- a.py", ""), ("git add -A", ""),
    ("git restore a.py", ""), ("git worktree list", ""), ("git log --oneline | head", ""), ("git push --dry-run", ""), ("echo git commit", ""),
    ("git commit -m x", "aendert"), ("cd x && git merge master", "aendert"), ("git -C . pull", "aendert"), ("git stash", "aendert"),
    ("git stash pop", "aendert"), ("git checkout master", "aendert"), ("git switch -c neu", "aendert"), ("git branch neu", "aendert"),
    ("git tag v1", "aendert"), ("git reset --hard", "aendert"), ("cmd /c \"git commit -m x\"", "aendert"), ("git remote remove upstream", "aendert"),
    ("git branch -d alt", "loescht"), ("git branch -D alt", "loescht"), ("git push origin --delete a", "loescht"), ("git push origin :a", "loescht"),
    ("git tag -d v1", "loescht"), ("git stash drop", "loescht"), ("git fetch && git branch -d alt", "loescht")])
def test_what_a_git_command_does(befehl, tat):
    assert git_tat(befehl) == tat


@pytest.mark.parametrize("befehl, ja", [("rm a.py", True), ("del a.py", True), ("cd x && rm -f a", True), ("git rm a.py", True),
                                        ("python t.py", False), ("grep -r rm .", False)])
def test_deleting_files(befehl, ja):
    assert loescht_dateien(befehl) == ja


@pytest.mark.parametrize("text, aendern, loeschen", [
    ("Committe die Änderung", True, False), ("Pushe den Branch x", True, False), ("Lösche den Branch alt", True, True),
    ("Sind überflüssige Branches vorhanden? Kannst du die bitte löschen", True, True), ("Gibt es alte Branches? Lösch sie.", True, True),
    ("Räum die Branches auf", True, True), ("Bring master auf den Stand von upstream", True, False), ("Delete the merged branches", True, True),
    ("Merge x in master und lösche danach den Branch", True, True), ("Update den Stand mit einem Tag v1", True, False),
    ("Behebe den Fehler in a.py", False, False), ("Behebe den Fehler auf dem Branch fix/x", False, False),
    ("Behebe den Fehler, aber nicht committen", False, False), ("Fix the bug without pushing", False, False),
    ("Entferne den else-Zweig in main.js", False, False), ("Ist der Branch gemergt? Behebe danach den Fehler in a.py", False, False),
    ("Gibt es alte Branches? Lösche die Datei b.py.", False, False)])
def test_what_the_task_covers(text, aendern, loeschen):
    assert (spricht_von_git(text), spricht_von_git(text, True)) == (aendern, loeschen)


@pytest.mark.parametrize("text, ja", [
    ("Danke, lass das erst mal so.", True), ("Thanks, leave it like that for now.", True), ("Danke!", True),
    ("Lass das Feld leer", False), ("Nein, lass das", True), ("Passt so, danke", True), ("ok", True), ("no thanks", True),
    ("Nein, nimm lieber blau", False), ("Danke, jetzt behebe noch den Fehler", False), ("ja", False), ("weiter", False)])
def test_remarks_without_a_task(text, ja):
    assert kein_auftrag(text) == ja


@pytest.mark.parametrize("text, ja", [
    ("Ist unser Fork auf dem aktuellen Stand", True), ("Warum schlagen die Tests fehl", True), ("Is the fork up to date", True),
    ("Ist kaputt, bitte reparieren", False), ("Prüfe rechnung.py", False), ("Ist rot. Behebe das", False)])
def test_question_without_a_question_mark(text, ja):
    assert only_asks(text) == ja


@pytest.mark.parametrize("antwort, ja", [("Keine", True), ("Nein, behalten", True), ("Lieber nicht", True), ("Nur anzeigen", True),
                                         ("Alle", False), ("Ja, löschen", False), ("feature/alt", False)])
def test_no_as_an_answer(antwort, ja):
    assert ist_nein(antwort) == ja


def test_answers_decide():
    a = Auftrag("Lösche alte Branches")
    assert not a.anlass("git branch -d alt")
    a.antwort(None)
    assert "nicht beantwortet" in a.anlass("git branch -d alt") and a.anlass("rm a.py") and not a.anlass("python t.py")
    a.antwort([("Welche löschen?", "Alle")])
    assert not a.anlass("git branch -d alt")
    a = Auftrag("Ist der Fork aktuell?", True)
    a.antwort([("Meinst du den Fork oder upstream?", "den Fork")])       # klärt nur, erlaubt nichts
    assert a.anlass("git merge upstream/master") and a.anlass()
    a.antwort([("Soll ich upstream mergen?", "Ja")])
    assert not a.anlass("git merge upstream/master")


def test_yes_to_an_offer_covers_it():
    assert not Auftrag("ja", vorher="Soll ich das auf master mergen?").anlass("git merge x")
    assert Auftrag("ja", vorher="Soll ich die Funktion umbauen?").anlass("git merge x")
    assert Auftrag("Nein, lass das", True, "Soll ich das mergen?").anlass("git merge x")


# ---------- im Agenten, mit „Alles ohne Nachfrage“
def _git(ordner, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=ordner, check=True, capture_output=True,
                          text=True).stdout


def _agent(tmp_path, skript, antwort="nein", **kw):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "a")
    _git(root, "branch", "alt")
    p = Project(str(root))
    p.refresh()
    fragen = []
    ag = Agent(p, FakeBackend(skript), settings(tmp_path, permission_mode="alles", **kw), lambda e: None)

    def ask(kind, d):
        fragen.append((kind, d))
        return antwort(kind, d) if callable(antwort) else antwort
    ag.toolbox.ask = ask
    return ag, fragen, root


WEG = ("run_command", {"command": "git branch -d alt"})


def test_question_then_branch_deletion_is_asked(tmp_path):
    ag, fragen, root = _agent(tmp_path, [WEG, "Ja, alt ist gemergt."])
    ag.run_turn("Ist der Branch alt gemergt?")
    assert "nur etwas gefragt" in fragen[0][1]["anlass"] and "alt" in _git(root, "branch")
    assert FRAGE_HINWEIS in ag.history[0]["content"]
    assert "did not ask for this step" in next(m["content"] for m in ag.history if m["role"] == "tool")


def test_task_without_git_asks_before_a_commit_but_not_for_edits(tmp_path):
    ag, fragen, root = _agent(tmp_path, [("read_file", {"path": "a.py"}), ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"}),
                                         ("run_command", {"command": "git commit -am x"}), "Fertig."], selftest=False)
    ag.run_turn("Ändere x in a.py auf 2")
    assert [k for k, _ in fragen] == ["command"] and "erwähnt das nicht" in fragen[0][1]["anlass"]
    assert (root / "a.py").read_text(encoding="utf-8") == "x = 2\n" and _git(root, "log", "--oneline").count("\n") == 1


def test_ordered_deletion_runs_without_a_question(tmp_path):
    ag, fragen, root = _agent(tmp_path, [WEG, "Erledigt."])
    ag.run_turn("Lösche den Branch alt")
    assert fragen == [] and "alt" not in _git(root, "branch")


def test_continue_does_not_answer_the_skipped_question(tmp_path):
    frage = ("ask_user", {"question": "Welche löschen?", "options": ["Keine", "Alle"]})
    ag, fragen, root = _agent(tmp_path, [frage, "Ich warte.", WEG, "Erledigt."], lambda k, d: "skip" if k == "question" else "nein")
    ag.run_turn("Lösche überflüssige Branches")
    ag.run_turn("weiter")
    assert [k for k, _ in fragen] == ["question", "command"] and "alt" in _git(root, "branch")


def test_allowed_edit_after_a_question_counts_for_the_whole_task(tmp_path):
    ag, fragen, root = _agent(tmp_path, [("write_file", {"path": "b.py", "content": "b = 1\n"}), ("write_file", {"path": "c.py", "content": "c = 1\n"}),
                                         "Fertig.", "Fertig."], "ja", selftest=False)
    ag.run_turn("Was fehlt in a.py?")
    assert len(fragen) == 1 and (root / "b.py").exists() and (root / "c.py").exists()


def test_code_in_an_answer_is_not_saved(tmp_path):
    """Bisher legte die App Code aus der Antwort selbst als Datei an, sobald in der Frage „neue“ oder „schreiben“ vorkam."""
    ag, fragen, root = _agent(tmp_path, ["So:\n\n`neu.py`\n```python\nclass Neu:\n    def a(self):\n        return 1\n```"])
    ag.run_turn("Wie würde man eine neue Klasse schreiben?")
    assert sorted(p.name for p in root.glob("*.py")) == ["a.py"] and fragen == []


def test_long_reading_for_a_question_is_not_pushed_to_write(tmp_path, monkeypatch):
    monkeypatch.setattr("kern.agent.read_limit", lambda *a: 2)
    ag, _, _ = _agent(tmp_path, [("search", {"pattern": f"x{i}"}) for i in range(6)] + ["Nein."], max_steps=20)
    ag.run_turn("Wird x noch benutzt?")
    assert not any("without changing" in str(m["content"]) for m in ag.history)


def test_unattended_runs_stay_as_they_are(tmp_path):
    ag, fragen, _ = _agent(tmp_path, [("run_command", {"command": "git stash list"}), WEG, "Fertig."], unattended=True)
    ag.run_turn("Ändere nichts an main, sag nur Hallo")
    assert fragen == []


def test_user_answer_reaches_the_task(tmp_path):
    frage = ("ask_user", {"question": "Soll ich alt löschen?", "options": ["Ja", "Nein"]})
    ag, fragen, root = _agent(tmp_path, [frage, WEG, "Erledigt."], lambda k, d: json.dumps(["Ja"]) if k == "question" else "nein")
    ag.run_turn("Ist der Branch alt noch nötig?")
    assert [k for k, _ in fragen] == ["question"] and "alt" not in _git(root, "branch")
