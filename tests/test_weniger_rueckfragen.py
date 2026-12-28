"""„Alles ohne Nachfrage“: was seit 0.30.98 ohne Rückfrage läuft und was weiter fragt (Entscheidung Sebastian 28.12.2026)."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import guard  # noqa: E402
from kern.ohneauftrag import Auftrag, ohne_zwischendatei, veraendert, verlangt_hochladen  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402

FRAGE = "Kann ich das gefahrlos machen?"


def _git(ordner, *a):
    subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@x.invalid", *a], cwd=ordner, capture_output=True, check=True)


def _box(root, auftrag, **kw):
    fragen = []
    root.mkdir(parents=True, exist_ok=True)
    tb = Toolbox(Project(root), settings(root.parent, **{"permission_mode": "alles", "web_access": "fragen", **kw}),
                 lambda k, d: fragen.append((k, d)) or "nein", lambda: False)
    tb.auftrag = auftrag
    return tb, fragen


@pytest.fixture
def repo(tmp_path):
    fern, root = tmp_path / "fern.git", tmp_path / "p"
    root.mkdir()
    _git(tmp_path, "init", "-q", "--bare", str(fern))
    _git(root, "init", "-q", "-b", "main")
    _git(root, "remote", "add", "origin", str(fern))
    (root / "a.py").write_text("x = 1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "eins")
    _git(root, "push", "-q", "-u", "origin", "main")
    (root / "a.py").write_text("x = 2\n")
    _git(root, "commit", "-q", "-am", "zwei")
    return root


# ---------- Fehlalarme ----------
@pytest.mark.parametrize("windows", [True, False])
@pytest.mark.parametrize("befehl", [
    'grep -rn "git push" docs', 'rg "DROP TABLE" src', 'grep -rn "npm publish" . | head -5', 'git commit -m "Hinweis zu git push --force"',
    'git commit -am "drop table entfernt"', 'git log --oneline --grep="git rebase"', 'git log -S "git reset --hard" --oneline',
    "if defined GH_TOKEN echo gesetzt"])
def test_only_mentioned(tmp_path, befehl, windows):
    assert guard.check(befehl, tmp_path, windows=windows) == ("ok", "")


@pytest.mark.parametrize("windows", [True, False])
@pytest.mark.parametrize("befehl", [
    "git push --force", 'git push "--force"', 'git commit -m "x" && git push', 'git commit -m "$(git push)"', 'grep -h "DROP TABLE" a.sql | psql',
    'echo "DROP TABLE x" | sqlite3 a.db', 'grep "git push" a > b.sh && bash b.sh', "echo $GH_TOKEN", 'grep "$(git push)" a', 'sqlite3 a.db "drop table x"',
    'git commit -m "x" ; npm publish', "git push origin --delete a", 'git push origin ":a"', "git reset --hard", "rm -rf src", "git rebase main"])
def test_really_done_still_asks(tmp_path, befehl, windows):
    assert guard.check(befehl, tmp_path, windows=windows)[0] == "ask"


def test_reading_git_command_in_a_question():
    a = Auftrag(FRAGE, True)
    assert not a.anlass('git merge-tree --write-tree HEAD FETCH_HEAD 2>&1 | findstr /C:"CONFLICT"')
    assert veraendert("npx prettier --write .") and veraendert("npx eslint . --fix")


def test_temporary_file(tmp_path):
    a = Auftrag(FRAGE, True)
    assert not a.anlass("git show HEAD:main.js > alt.txt & findstr /C:x alt.txt & del alt.txt", root=tmp_path)
    assert not a.anlass("git show HEAD:main.js > alt.txt && grep x alt.txt; rm -f alt.txt", root=tmp_path)
    (tmp_path / "da.txt").write_text("wichtig")
    for b in ("git show HEAD:main.js > alt.txt", "echo x > da.txt & del da.txt", "echo x > alt.txt & del da.txt", "del alt.txt & echo x > alt.txt",
              "cd sub & echo x > alt.txt & del alt.txt", "echo x > alt.txt & npm install & del alt.txt", "echo x > ../alt.txt & del ../alt.txt"):
        assert a.anlass(b, root=tmp_path), b
    assert ohne_zwischendatei("npm test 2>&1", tmp_path) == "npm test 2>&1"


# ---------- Internet ----------
def test_internet_without_question(tmp_path):
    tb, fragen = _box(tmp_path / "p", Auftrag("Bau das ein."))
    assert tb._permit_web("search", "python 3.14") is None and tb._permit_web("fetch", "https://example.org/a") is None and not fragen
    assert tb._permit_web("fetch", "https://example.org/?" + "a" * 500) and len(fragen) == 1


@pytest.mark.parametrize("kw", [{"permission_mode": "dateien"}, {"permission_mode": "fragen"}, {"work_mode": "chat"}])
def test_internet_still_asks(tmp_path, kw):
    tb, fragen = _box(tmp_path / "p", Auftrag("Bau das ein."), **kw)
    assert tb._permit_web("search", "x") and fragen


def test_internet_off_and_foreign_message(tmp_path):
    tb, fragen = _box(tmp_path / "p", Auftrag("Bau das ein."), web_access="aus")
    assert tb._permit_web("search", "x") and not fragen
    tb, fragen = _box(tmp_path / "q", Auftrag("Bau das ein."))
    tb.auftrag.nachricht = True
    assert tb._permit_web("search", "x") and fragen
    tb, fragen = _box(tmp_path / "r", Auftrag("Bau das ein."))
    tb.selbst = True
    assert tb._permit_web("search", "x") and fragen


# ---------- Hochladen ----------
@pytest.mark.parametrize("text, hoch, pr", [
    ("Bitte pushe/commite deine Änderungen", True, False), ("Lade die Änderungen bitte auf GitHub hoch.", True, False),
    ("Lade die Änderungen bitte hoch", True, False), ("Committe und pushe", True, False), ("Kannst du das pushen?", True, False),
    ("Bitte commite deine Anpassungen und erstelle einen PR", True, True), ("Bitte erstelle zwei PR's in Richtung des Eltern-Repo.", True, True),
    ("Commit and push the changes", True, False), ("Please open a pull request", True, True), ("Behebe den Fehler und mach einen PR auf", True, True),
    ("Bitte bearbeite die PRs und die Issues", False, False), ("Bitte erledige die offenen Punkte", False, False), ("Committe das", False, False),
    ("Pushe noch nichts", False, False), ("Behebe es, aber ohne zu pushen", False, False), ("Pushe erst, wenn ich es sage", False, False),
    ("Baue Push-Benachrichtigungen ein", False, False), ("Baue eine Funktion zum Hochladen von Bildern", False, False),
    ("Sieh dir PR 13 an und erstelle einen Test", False, False), ("Hast du schon gepusht?", False, False), ("Behebe den Fehler aus `git push`", False, False),
    ("Benutze items.push(x) statt concat", False, False), ("Frag mich, bevor du pushst", False, False)])
def test_did_the_user_ask_for_the_upload(text, hoch, pr):
    assert (verlangt_hochladen(text), verlangt_hochladen(text, True)) == (hoch, pr)


def test_yes_to_a_question():
    assert Auftrag("Ja", vorher="Alles fertig. Soll ich das pushen?").hochladen_verlangt()
    assert not Auftrag("Ja", vorher="Soll ich den Fehler beheben? Danach kannst du pushen.").hochladen_verlangt()
    assert not Auftrag("Ja", vorher="Soll ich pushen oder nur committen?").hochladen_verlangt()
    a = Auftrag("Räum den Code auf.")
    a.antwort([("Soll ich pushen oder nur committen?", "Nur committen")])
    assert not a.hochladen_verlangt()
    a.antwort([("Soll ich das pushen?", "Ja")])
    assert a.hochladen_verlangt()
    a.dazu("Doch nicht pushen", False)
    assert not a.hochladen_verlangt()


def test_requested_push_runs(repo):
    tb, fragen = _box(repo, Auftrag("Bitte committe und pushe."))
    for b in ("git push", "git push -u origin main 2>&1", 'git add -A && git commit -m "drei" && git push origin main'):
        assert tb._permit_command(b)[2] is None, b
    assert not fragen


@pytest.mark.parametrize("befehl", [
    "git push --force", "git push -f origin main", "git push origin --delete main", "git push origin +main", "git push origin main:anders", "git push --tags",
    "git push --all", "git push upstream main", "git push https://example.org/x.git main", "git push && npm publish", "git push && git reset --hard",
    "cd .. && git push", "git -c x.y=z push", "git remote set-url origin https://example.org/x && git push", "git push origin gibtsnicht",
    "git checkout -b neu && git push origin main"])
def test_other_uploads_still_ask(repo, befehl):
    tb, fragen = _box(repo, Auftrag("Bitte committe und pushe."))
    assert tb._permit_command(befehl)[2] is not None and fragen


@pytest.mark.parametrize("modus, auftrag, eigen", [
    ("alles", "Behebe den Fehler", {}), ("dateien", "Bitte pushe das.", {}), ("alles", "Bitte pushe das.", {"fremd": True}),
    ("alles", "Bitte pushe das.", {"nachricht": True}), ("alles", "Bitte pushe das.", {"offen": True})])
def test_push_asks_without_a_request(repo, modus, auftrag, eigen):
    a = Auftrag(auftrag)
    for k, v in eigen.items():
        setattr(a, k, v)
    tb, fragen = _box(repo, a, permission_mode=modus)
    assert tb._permit_command("git push")[2] is not None and fragen


def test_possible_secrets_still_ask(repo):
    (repo / "b.py").write_text('KEY = "ghp_' + "aB3dE5fG7h" * 4 + '"\n')
    tb, fragen = _box(repo, Auftrag("Bitte committe und pushe."))
    assert tb._permit_command('git add -A && git commit -m "x" && git push')[2] is not None and len(fragen) == 1
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "drei")
    assert tb._hochladen_frei("git push") is False


def test_other_target_or_more_than_the_branch(repo):
    tb, _ = _box(repo, Auftrag("Bitte committe und pushe."))
    assert tb._hochladen_frei("git push")
    _git(repo, "config", "remote.origin.mirror", "true")
    assert not tb._hochladen_frei("git push")
    _git(repo, "config", "--unset", "remote.origin.mirror")
    _git(repo, "config", "remote.origin.pushurl", "https://example.org/x.git")
    assert not tb._hochladen_frei("git push")
