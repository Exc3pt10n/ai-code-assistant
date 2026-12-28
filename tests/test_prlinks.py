"""Genannte Pull-Requests als Link (kern/ui/prlinks.js): die richtigen Stellen, das richtige Repository, sonst kein Link."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from kern import project

UI = Path(__file__).resolve().parent.parent / "kern" / "ui"
EIGEN = "ich/app"


def _node(ausdruck):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    skript = f"const P = require({json.dumps(str(UI / 'prlinks.js'))});\nconsole.log(JSON.stringify({ausdruck}))"
    r = subprocess.run([node, "-"], input=skript, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


def links(text, spalte=False, absatz=None, **k):
    """[(Linktext, „besitzer/name/Nummer“)] eines Absatzes; antwort ist der ganze Text."""
    k = {"projekt": EIGEN, "antwort": text, **k}
    absatz = absatz or text
    treffer = _node(f"P.finden({json.dumps(absatz)}, P.kontext({json.dumps(k)}), {json.dumps(spalte)})")
    return [(absatz[t["von"]:t["bis"]], t["url"].removeprefix("https://github.com/").replace("/pull/", "/")) for t in treffer]


def nummern(text, **k):
    return [int(u.rsplit("/", 1)[1]) for _, u in links(text, **k)]


@pytest.mark.parametrize("text, erwartet", [
    ("PR 12 ist offen.", ["PR 12"]), ("Siehe PR #12.", ["PR #12"]), ("(Pull-Request #12)", ["Pull-Request #12"]),
    ("Pull Request 12", ["Pull Request 12"]), ("pull request #12, done", ["pull request #12"]), ("PR: #12", ["PR: #12"]), ("PR Nr. 12", ["PR Nr. 12"]),
    ("PRs #12, #13 und #14", ["#12", "#13", "#14"]), ("PRs 57 bis 59", ["57", "59"]), ("PRs 1, 2, and 3", ["1", "2", "3"]),
    ("PR #12 und #13", ["PR #12", "#13"]), ("#12 – offene PRs", ["#12"]), ("PR #12 und PR 13", ["PR #12", "PR 13"]),
])
def test_mentions_become_links(text, erwartet):
    assert [t for t, _ in links(text)] == erwartet


@pytest.mark.parametrize("text", [
    "3 PRs offen", "PRs: 3 offen", "PR 1.5", "PR 50 %", "PR50", "Der PR hat 12 Dateien", "SPR 12", "Farbe #123456 im PR", "Farbe #12ab im PR",
    "Im PR ist Schritt #3 offen", "PR und Issue #9", "a#12 im PR", "Fehler #2", "- #1 Wichtig", "docs/x.md#3 im PR", "PR 0.30.95"])
def test_other_numbers_stay_text(text):
    assert links(text) == []


def test_singular_does_not_take_the_next_number():
    assert nummern("PR 12, 3 Dateien und 4 Tests") == [12]


def test_question_about_prs_makes_bare_numbers_links():
    assert nummern("#12 Neue Suche", auftrag="Welche PRs sind offen?") == [12]
    assert nummern("#12 Neue Suche", auftrag="Was ist offen?") == []


def test_number_column_of_a_table():
    assert links("12", spalte=True) == [("12", "ich/app/12")]
    assert links("12") == [] and links("12 Dateien", spalte=True) == []


# ---------------------------------------------------------------- das richtige Repository
def test_no_link_without_a_repository():
    assert links("PR 12", projekt="") == []


def test_full_name_always_links():
    assert links("Siehe andere/lib#7.", projekt="") == [("andere/lib#7", "andere/lib/7")]


def test_address_in_the_answer_decides():
    text = "PR 7 ist offen: https://github.com/andere/lib/pull/7"
    assert links(text) == [("PR 7", "andere/lib/7")]
    assert links("PR 7: https://github.com/a/b/pull/7 und https://github.com/c/d/pull/7") == []


def test_other_repository_in_the_task_is_ambiguous():
    k = {"auftrag": "Welche PRs hat https://github.com/andere/lib?"}
    assert links("PR 7", **k) == []                                          # Projekt oder das andere?
    assert links("PR 7", projekt="", **k) == [("PR 7", "andere/lib/7")]
    assert links("PR 7", auftrag="Prüfe https://github.com/ICH/App") == [("PR 7", "ICH/App/7")]


@pytest.mark.parametrize("schritt", ["Lese Webseite https://api.github.com/repos/andere/lib/pulls?state=open", "Führe aus: gh pr list -R andere/lib"])
def test_steps_show_the_repository(schritt):
    assert links("PR 7", projekt="", schritte=schritt) == [("PR 7", "andere/lib/7")]
    assert links("PR 7", schritte=schritt) == []
    assert links("PR 7", schritte="Lese Webseite https://github.com/andere/lib/releases") == [("PR 7", "ich/app/7")]


def test_repository_named_right_after():
    assert links("PR 7 in fremd/ding") == [] and links("PR 7 in ich/app") == [("PR 7", "ich/app/7")]
    assert links("PR 7 von feature/login nach main") == [("PR 7", "ich/app/7")]


def test_follow_up_stays_with_the_same_repository():
    assert links("PR 7", projekt="", vorher=["andere/lib"]) == [("PR 7", "andere/lib/7")]
    assert links("PR 7", vorher=["andere/lib"]) == []
    assert links("PR 7", vorher=["andere/lib"], auftrag="Und in github.com/ich/app?") == [("PR 7", "ich/app/7")]


def test_number_confirmed_by_github():
    assert links("PR 7", vorher=["andere/lib"], fest=[["ich/app", 7]]) == [("PR 7", "ich/app/7")]


def test_nothing_freezes():
    n = 20000
    boese = ["PR " * n, "PR" + " " * n, "PRs 1" + " " * n, "PRs " + "1, " * n, "#" * n, "a/" * n, "a" * n, "github.com/" * n, "github.com/" + "a" * n,
             "PR #1 " * 5000, "." * n + "#1", "-" * n, "PR 1 in " * 5000]
    for i, ms in enumerate(_node(f"{json.dumps(boese)}.map((b) => {{ const t = performance.now(); P.finden(b, P.kontext({{ projekt: 'a/b', antwort: b, auftrag: b }})); return performance.now() - t; }})")):
        assert ms < 2000, (i, boese[i][:20], ms)


# ---------------------------------------------------------------- Fork
def test_git_info_knows_a_fork(tmp_path):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("remote", "add", "origin", "https://github.com/ich/lib.git")
    project.git_info_reset(tmp_path)
    assert project.git_info(tmp_path)["upstream"] is False
    git("remote", "add", "upstream", "https://github.com/andere/lib.git")
    project.git_info_reset(tmp_path)
    assert project.git_info(tmp_path)["upstream"] is True
