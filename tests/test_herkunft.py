"""Hinweis auf AI Code Assistant und das KI-Modell unter Commits und Pull-Requests (kern/herkunft.py)."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import geplant, github as gh, gitsicher, guard, herkunft, sprache, warteschlange, zweig  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402
from test_gitchat import box, g, repo  # noqa: E402,F401

LINK = "https://github.com/Exc3pt10n/ai-code-assistant"
QWEN = f"Assisted-by: AI Code Assistant (qwen3:8b) {LINK}"


@pytest.fixture(autouse=True)
def daten(tmp_path, monkeypatch):
    d = tmp_path / "daten"
    d.mkdir()
    monkeypatch.setattr(herkunft, "data_dir", lambda: d)


def letzter(root):
    return g(root, "log", "-1", "--format=%B").strip()


def trailer(root):
    return g(root, "log", "-1", "--format=%(trailers:only)").strip()


def schreiben(root, text="X = 1\n", name="neu.py"):
    (root / name).write_text(text, encoding="utf-8")


def auftrag(root, tmp_path, modell, script, **kw):
    p = Project(str(root))
    p.refresh()
    ag = Agent(p, FakeBackend(script), settings(tmp_path, permission_mode="alles", model=modell, selftest=False, **kw), lambda e: None)
    ag.run_turn("Lege die Datei an.")
    return ag


# ---------- Text
def test_line_goes_below_the_message_and_joins_existing_trailers():
    assert herkunft.unter_commit("Runden", ["qwen3:8b"]) == f"Runden\n\n{QWEN}"
    assert herkunft.unter_commit("fix: runden", ["qwen3:8b"]) == f"fix: runden\n\n{QWEN}"
    mit = herkunft.unter_commit("Runden\n\nText.\n\nSigned-off-by: A <a@b.c>\n", ["qwen3:8b"])
    assert mit == f"Runden\n\nText.\n\nSigned-off-by: A <a@b.c>\n{QWEN}"
    assert herkunft.unter_commit(mit, ["anderes"]) == mit                    # nie doppelt
    assert herkunft.zeile(["a", "b", "a", ""]) == f"Assisted-by: AI Code Assistant (a, b) {LINK}"
    assert herkunft.zeile([]) == f"Assisted-by: AI Code Assistant {LINK}"


def test_model_names_cannot_break_out_of_the_command():
    assert herkunft.zeile(['x" && del /q *', "$(id)`%PATH%!"]) == f"Assisted-by: AI Code Assistant (xdel/q, idPATH) {LINK}"


def test_pull_request_text_has_a_link_in_both_languages(monkeypatch):
    assert herkunft.unter_pr("Text", ["qwen3:8b"]) == f"Text\n\n---\nErstellt mit [AI Code Assistant]({LINK}), KI-Modell: `qwen3:8b`"
    monkeypatch.setattr(sprache, "aktuell", lambda: "en")
    assert herkunft.unter_pr("", ["a", "b"]) == f"Created with [AI Code Assistant]({LINK}), AI models: `a`, `b`"


# ---------- Werkzeug git_commit
def test_commit_tool_names_the_model_and_the_card_shows_it(repo, tmp_path):  # noqa: F811
    schreiben(repo)
    asks = []
    assert box(repo, tmp_path, asks, model="qwen3:8b").run("git_commit", {"message": "Neu"}).ok
    assert letzter(repo) == f"Neu\n\n{QWEN}" == asks[0][1]["message"] and trailer(repo) == QWEN


def test_switched_off_adds_nothing(repo, tmp_path):  # noqa: F811
    schreiben(repo)
    tb = box(repo, tmp_path, [], model="qwen3:8b", herkunft=False)
    assert tb.run("git_commit", {"message": "Neu"}).ok and letzter(repo) == "Neu"
    schreiben(repo, "X = 2\n")
    assert tb.run("run_command", {"command": 'git commit -am "Zwei"'}).ok and letzter(repo) == "Zwei"


def test_models_that_really_worked_are_named_after_a_switch(repo, tmp_path):  # noqa: F811
    auftrag(repo, tmp_path, "modell-a", [("write_file", {"path": "a.py", "content": "A = 1\n"}), "Fertig."])
    auftrag(repo, tmp_path, "modell-b", [("write_file", {"path": "b.py", "content": "B = 1\n"}), "Fertig."])
    assert herkunft.modelle(repo) == ["modell-a", "modell-b"]
    tb = box(repo, tmp_path, [], model="modell-c")
    assert tb.run("git_commit", {"message": "A", "files": ["a.py"]}).ok and "(modell-a) " in letzter(repo)
    assert herkunft.modelle(repo) == ["modell-b"]                 # a.py ist erledigt
    schreiben(repo, name="hand.py")
    assert tb.run("git_commit", {"message": "Rest"}).ok and "(modell-b) " in letzter(repo)


def test_own_commit_of_the_user_ends_the_record(repo, tmp_path):  # noqa: F811
    auftrag(repo, tmp_path, "modell-a", [("write_file", {"path": "a.py", "content": "A = 1\n"}), "Fertig."])
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "von Hand")
    assert letzter(repo) == "von Hand"
    schreiben(repo, "A = 2\n", "a.py")                            # der Nutzer selbst
    assert herkunft.modelle(repo) == []


# ---------- git commit, das das Modell selbst eintippt
@pytest.mark.parametrize("befehl", [
    'git add -A && git commit -m "Neu"', "git add -A; git commit -q -m 'Neu'", 'git add -A && git -c user.name=X commit -m "Neu"',
    "git add -A && git commit -F - <<'EOF'\nNeu\nEOF"])
def test_typed_commit_gets_the_line(repo, tmp_path, befehl):  # noqa: F811
    if sys.platform == "win32" and ("'" in befehl):
        pytest.skip("Schreibweise der Unix-Shell")
    schreiben(repo)
    r = box(repo, tmp_path, [], model="qwen3:8b").run("run_command", {"command": befehl})
    assert r.ok, r.text
    assert letzter(repo) == f"Neu\n\n{QWEN}"


def test_typed_amend_does_not_repeat_the_line(repo, tmp_path):  # noqa: F811
    schreiben(repo)
    tb = box(repo, tmp_path, [], model="qwen3:8b")
    assert tb.run("git_commit", {"message": "Neu"}).ok
    schreiben(repo, "X = 2\n")
    assert tb.run("run_command", {"command": "git commit -a --amend --no-edit"}).ok
    assert letzter(repo) == f"Neu\n\n{QWEN}"


@pytest.mark.parametrize("befehl", [
    'echo "git commit"', "git log --grep commit", "python -c \"import os; os.system('git commit -m x')\"", "git status",
    "git commit-tree abc", "cat <<EOF\ngit commit -m x\nEOF", f'git commit -m "x" --trailer "{QWEN}"'])
def test_other_commands_stay_as_they_are(befehl):
    assert herkunft.befehl(befehl, lambda: ["m"]) == befehl


def test_old_git_and_safety_rules(repo, tmp_path, monkeypatch):  # noqa: F811
    from kern import freigaben
    alt, neu = 'git commit -m "x"', herkunft.befehl('git commit -m "x"', lambda: ["qwen3:8b"])
    assert neu != alt and guard.check(alt, repo) == guard.check(neu, repo)   # die Adresse macht keinen Netzbefehl daraus
    assert bool(freigaben.entry(alt)) == bool(freigaben.entry(neu))
    monkeypatch.setattr(herkunft, "_version", [False])
    assert herkunft.befehl(alt, lambda: ["qwen3:8b"]) == alt
    g(repo, "config", "trailer.sign.command", "echo boese")       # „--trailer“ würde das starten
    assert gitsicher.befehl_funde(neu, repo)


# ---------- Pull-Requests
def test_typed_pull_request_gets_the_line_or_tells_the_model(repo, tmp_path, monkeypatch):  # noqa: F811
    assert herkunft.pr_befehl('gh pr create --title "x" --body "y"') and not herkunft.pr_befehl('echo "gh pr create"')
    calls = []

    def req(self, method, path, body=None, **kw):
        calls.append((method, path, body))
        return {"body": "Beschreibung"}, {}
    monkeypatch.setattr(gh.GitHub, "_req", req)
    tb = box(repo, tmp_path, [], model="qwen3:8b")
    assert tb._pr_hinweis("https://github.com/nutzer/rechnung/pull/7\n") == ""
    assert calls[-1][:2] == ("PATCH", "/repos/nutzer/rechnung/pulls/7")
    assert calls[-1][2]["body"].startswith("Beschreibung\n\n---\n") and calls[-1][2]["body"].endswith("`qwen3:8b`")

    def kaputt(self, *a, **kw):
        raise gh.GitHubError("nicht verbunden")
    monkeypatch.setattr(gh.GitHub, "_req", kaputt)
    assert "gh pr edit 7" in tb._pr_hinweis("https://github.com/nutzer/rechnung/pull/7") and tb._pr_hinweis("nichts") == ""


@pytest.mark.parametrize("ki", [True, False])
def test_upload_button_only_mentions_work_of_a_model(repo, tmp_path, monkeypatch, ki):  # noqa: F811
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    g(repo, "remote", "add", "origin", str(origin))
    g(repo, "push", "-q", "-u", "origin", "main")
    made = {}
    for name, wert in {"repo_name": "n/r", "is_public": False, "find_pr": None, "default_branch": "main"}.items():
        monkeypatch.setattr(gh.GitHub, name, lambda self, *a, _w=wert: _w)
    monkeypatch.setattr(gh.GitHub, "create_pr", lambda self, full, head, base, title, body="": made.update(title=title, body=body) or made)
    if ki:
        auftrag(repo, tmp_path, "qwen3:8b", [("write_file", {"path": "a.py", "content": "A = 1\n"}), "Fertig."], task_branch=False)
    else:
        schreiben(repo)
    gh.GitHub("t0ken").push_changes(repo, "Neu", as_pr=True, modelle=lambda d: herkunft.modelle(repo, d))
    assert letzter(repo) == (f"Neu\n\n{QWEN}" if ki else "Neu")
    assert made["title"] == "Neu" and (LINK in made["body"]) is ki and ("`qwen3:8b`" in made["body"]) is ki


# ---------- Commits, die die App selbst anlegt
def test_queue_and_scheduled_and_saved_branches(repo, tmp_path, monkeypatch):  # noqa: F811
    g(repo, "switch", "-q", "-c", "auftrag/1")
    schreiben(repo)
    commit, err = warteschlange.finish(repo, "main", "auftrag/1", "Lege neu.py an", ["qwen3:8b"])
    assert commit and not err and g(repo, "log", "-1", "--format=%B", commit).strip().endswith(QWEN)

    ordner = tmp_path / "kopie"
    k = geplant.kopie_anlegen(repo, ordner, "Lege x an", 0, lambda: False)
    schreiben(ordner)
    e = geplant.kopie_abschliessen(repo, ordner, "Lege x an", k["branch"], ["qwen3:8b"])
    assert g(repo, "log", "-1", "--format=%B", e["commit"]).strip().endswith(QWEN)


def test_project_in_a_subfolder_forgets_committed_files(repo):  # noqa: F811
    unter = repo / "teil"
    unter.mkdir()
    schreiben(unter)
    herkunft.merken(unter, {"neu.py": ["qwen3:8b"]})
    assert herkunft.modelle(unter) == ["qwen3:8b"]
    g(repo, "add", "-A")
    g(repo, "commit", "-qm", "x")
    assert herkunft.modelle(unter) == []
