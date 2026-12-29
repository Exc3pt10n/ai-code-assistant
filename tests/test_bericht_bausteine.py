"""Befunde aus dem App-Bericht vom 29.12.2026, 9:40 Uhr: drei Pull-Requests in einem Auftrag."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kern  # noqa: E402
from kern.agent import TODO_MAHNEN  # noqa: E402
from test_issues import AENDERN, LESEN, lauf, netz, repo  # noqa: E402,F401

UI = Path(kern.__file__).parent / "ui"
TEXT = "Runde auf Cent, committe und öffne einen Pull-Request"
PR = ("create_pull_request", {"title": "Runden", "body": "Rundet auf Cent."})


def antworten(ag, name):
    return [m["content"] for m in ag.history if m.get("role") == "tool" and m.get("name") == name]


def test_pull_request_waits_for_the_commit_of_this_task(repo, tmp_path):
    """Der Zweig hat schon einen Commit, die eigentliche Änderung aber nicht: Früher ging der Pull-Request ohne sie auf."""
    root, gemacht = repo
    erster = ("run_command", {"command": "git checkout -b teil-2 && git commit --allow-empty -m Teil1"})
    ag, _ev, _be = lauf(root, tmp_path, [LESEN, erster, AENDERN, PR, ("git_commit", {"message": "Runden"}), PR, "Fertig."], TEXT)
    erste, zweite = antworten(ag, "create_pull_request")
    assert "Not opened yet" in erste and "preis.py" in erste
    assert "opened the pull request" in zweite and "Not included" not in zweite
    assert len(gemacht) == 1


def test_files_made_by_a_command_count_too(repo, tmp_path):
    root, gemacht = repo
    (root / "eigenes.txt").write_text("vom Nutzer\n")
    (root / "erzeugen.py").write_text("open('liste.json', 'w').write('[]')\n")
    subprocess.run(["git", "add", "erzeugen.py"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "Skript"], cwd=root, check=True)
    ag, _ev, _be = lauf(root, tmp_path, [LESEN, AENDERN, ("run_command", {"command": f'"{sys.executable}" erzeugen.py'}),
                                         ("git_branch", {"name": "runden"}), ("git_commit", {"message": "Runden"}), PR, PR, "Fertig."], TEXT)
    erste, zweite = antworten(ag, "create_pull_request")
    assert "Not opened yet: 1 file(s)" in erste and "liste.json" in erste and "eigenes.txt" not in erste
    assert "opened the pull request" in zweite and len(gemacht) == 1          # beim zweiten Mal gilt es als Absicht


def test_missing_test_tool_is_not_called_a_project_without_tests(repo, tmp_path):
    root, _ = repo
    ag, _ev, _be = lauf(root, tmp_path, ["Hallo."], "Hallo")
    for fehlt, satz in (("pytest", "The project has tests, but they did not run: pytest is missing"), (None, "The project has no tests")):
        (root / "preis.py").write_text(f"# {fehlt}\n")
        ag._pending_commit, ag._no_runner, ag._last_check = {"message": "x", "files": ["preis.py"]}, fehlt, None
        assert satz in ag._commit_vorziehen("t", None, False, [], "hoch")[2]


def test_forgotten_task_list_is_mentioned(repo, tmp_path):
    ag, _ev, _be = lauf(repo[0], tmp_path, ["Hallo."], "Hallo")
    assert ag._todos_mahnen("read_file", True) == ""                         # keine Liste, keine Erinnerung
    ag._update_todos("t", {"items": [{"text": "Teil 1", "status": "in_progress"}, {"text": "Teil 2", "status": "pending"}]})
    saetze = [ag._todos_mahnen("read_file", True) for _ in range(2 * TODO_MAHNEN)]
    assert [i for i, s in enumerate(saetze) if s] == [TODO_MAHNEN - 1, 2 * TODO_MAHNEN - 1]
    assert "0 of 2 done, now: Teil 1" in saetze[TODO_MAHNEN - 1]
    assert [bool(ag._todos_mahnen("create_pull_request", True)) for _ in range(5)] == [False] * 4 + [True]
    ag._update_todos("t", {"items": [{"text": "Teil 1", "status": "done"}]})
    assert not any(ag._todos_mahnen("read_file", True) for _ in range(2 * TODO_MAHNEN))


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_cards_to_pull_requests_are_merged_after_the_task():
    js = (UI / "beobachten.js").read_text(encoding="utf-8")
    teil = js[js.index("const beoEnde"):js.index("function beoNachholen")]
    evs = [{"n": 1, "watch": "a", "art": "start"}, {"n": 2, "watch": "b", "art": "start"}, {"n": 3, "watch": "a", "art": "stand", "karte": "a", "neu": ["rot"]},
           {"n": 4, "watch": "a", "art": "stand", "punkte": [{"art": "kommentar"}]}, {"n": 5, "watch": "a", "art": "stand", "karte": "a", "neu": []}]
    evs = [{"punkte": [], **e} for e in evs]
    aus = subprocess.run(["node", "-"], input=f"{teil}\nconsole.log(JSON.stringify(beoZusammenfassen({json.dumps(evs)}).map((e) => [e.n, beoStill(e)])))",
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert json.loads(aus) == [[2, False], [4, False], [5, False]]            # Kommentar (4): eigene Karte. 5 trägt das Neue aus 3
