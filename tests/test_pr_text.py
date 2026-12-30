"""Beschreibung eines Pull-Requests ändern und die Vorlage des Projekts benutzen (Bericht crewzee, 30.12.2026)."""
import pytest

from kern import gitchat, github as gh, herkunft, prtext, prvorlage
from kern.tools import tool_specs
from test_github_aktion import kasten, netz  # noqa: F401 – Fixtures

ENDE = f"---\nErstellt mit [AI Code Assistant]({herkunft.REPO}), KI-Modell: `m`"
VORLAGE = "<!-- bitte ausfüllen -->\n## Was\n\n## KI-Sicherheitsdurchsicht\n<!-- ## Alt -->\n- [ ] geprüft\n```\n## kein Abschnitt\n```\n"


# ---------------------------------------------------------------- Text
def test_append_goes_above_the_app_note_and_keeps_the_rest():
    alt = f"<!-- merker -->\r\nFügt X hinzu.\r\n\r\n{ENDE}"
    neu = prtext.neu(alt, "append", "## Durchsicht\nnichts gefunden\n")
    assert neu == f"<!-- merker -->\nFügt X hinzu.\n\n## Durchsicht\nnichts gefunden\n\n{ENDE}"
    assert prtext.neu(neu, "append", "## Durchsicht\nnichts gefunden") == neu               # zweimal dasselbe: nichts zu tun
    assert prtext.neu("", "append", "a") == "a" and prtext.neu(ENDE, "append", "a") == f"a\n\n{ENDE}"


def test_replace_needs_exactly_one_place():
    alt = f"eins\nzwei <tool_call>\ndrei\n\ndrei\n\n{ENDE}"
    assert prtext.neu(alt, "replace", "2", "| eins\n| zwei < tool_call>") == f"2\ndrei\n\ndrei\n\n{ENDE}"
    for stelle, wort in (("drei", "more than once"), ("vier", "not in the description"), ("", "needs")):
        with pytest.raises(prtext.Fehler, match=wort):
            prtext.neu(alt, "replace", "x", stelle)


def test_whole_text_keeps_the_app_note():
    assert prtext.neu(f"alt\n\n{ENDE}", "whole", "neu") == f"neu\n\n{ENDE}"
    assert prtext.neu(f"alt\n\n{ENDE}", "whole", f"neu\n\n{ENDE}") == f"neu\n\n{ENDE}"
    assert prtext.neu("alt", "whole", "neu") == "neu"


# ---------------------------------------------------------------- Werkzeug
def test_shows_the_full_new_text_and_asks_in_every_mode(netz, kasten):
    netz.issue.update(pull_request={}, body="alt\r\nbleibt")
    tb, fragen = kasten()                                        # „Alles ohne Nachfrage“
    r = tb.run("edit_pull_request", {"number": "#5", "mode": "append", "text": "## Durchsicht"})
    assert r.ok, r.text
    art, d = fragen[0]
    assert art == "pr_text" and d["text"] == "alt\nbleibt\n\n## Durchsicht" and "+## Durchsicht" in d["diff"] and "-alt" not in d["diff"]
    assert netz.gesendet == [("PATCH", "/repos/n/r/pulls/5", {"body": d["text"]})]


def test_nothing_changes_without_a_yes(netz, kasten):
    netz.issue.update(pull_request={}, body="alt")
    allein = kasten()[0]
    allein.settings.values["unattended"] = True
    for tb in (kasten("nein")[0], allein):
        assert not tb.run("edit_pull_request", {"number": 5, "mode": "whole", "text": "neu"}).ok
    lesen = kasten(work_mode="chat", chat_project=True)[0]
    assert not lesen.run("edit_pull_request", {"number": 5, "mode": "whole", "text": "neu"}).ok
    assert netz.gesendet == []


def test_text_edited_meanwhile_is_not_overwritten(netz, kasten):
    netz.issue.update(pull_request={}, body="alt")
    tb, _ = kasten()
    tb.ask = lambda art, d: netz.issue.update(body="jemand war schneller") or "ja"
    r = tb.run("edit_pull_request", {"number": 5, "mode": "append", "text": "neu"})
    assert not r.ok and "Not changed" in r.text and netz.gesendet == []


@pytest.mark.parametrize("a", [{"number": 0, "mode": "append", "text": "x"}, {"number": 5, "mode": "neu", "text": "x"}, {"number": 5, "mode": "append"},
                               {"number": 5, "mode": "replace", "text": "x", "old_text": "fehlt"}, {"number": 5, "mode": "append", "text": "x" * 70000},
                               {"number": 5, "mode": "append", "text": "x", "repo": "n/r/../../user"}])
def test_bad_input_asks_nothing(netz, kasten, a):
    netz.issue.update(pull_request={}, body="alt")
    tb, fragen = kasten()
    assert not tb.run("edit_pull_request", a).ok and not fragen and not netz.gesendet


def test_issue_and_unchanged_text(netz, kasten):
    tb, fragen = kasten()
    assert "is an issue" in tb.run("edit_pull_request", {"number": 5, "mode": "append", "text": "x"}).text
    netz.issue.update(pull_request={}, body="alt")
    assert "Nothing to do" in tb.run("edit_pull_request", {"number": 5, "mode": "whole", "text": "alt"}).text
    assert not fragen and not netz.gesendet


def test_only_offered_where_changes_are_allowed():
    def namen(**kw):
        return {t["function"]["name"] for t in tool_specs(kw)}
    assert "edit_pull_request" in namen()
    assert "edit_pull_request" not in namen(work_mode="chat", chat_project=True) | namen(unattended=True)


# ---------------------------------------------------------------- Vorlage
def test_finds_the_template_like_github(tmp_path):
    assert prvorlage.finden(tmp_path) is None
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "pull_request_template.md").write_text("docs", encoding="utf-8")
    assert prvorlage.finden(tmp_path) == ("docs/pull_request_template.md", "docs")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "PULL_REQUEST_TEMPLATE.md").write_text("\ufeffoben\r\nunten\r\n", encoding="utf-8")
    assert prvorlage.finden(tmp_path) == (".github/PULL_REQUEST_TEMPLATE.md", "oben\nunten")


def test_template_outside_the_project_is_ignored(tmp_path):
    (tmp_path / "geheim.txt").write_text("x", encoding="utf-8")
    (tmp_path / "p").mkdir()
    try:
        (tmp_path / "p" / "pull_request_template.md").symlink_to(tmp_path / "geheim.txt")
    except OSError:
        pytest.skip("keine Verknüpfungen")
    assert prvorlage.finden(tmp_path / "p") is None


def test_missing_sections():
    assert prvorlage.fehlende(VORLAGE, "### was?\nX") == ["KI-Sicherheitsdurchsicht"]
    assert prvorlage.fehlende(VORLAGE, "## Was\n## **KI-Sicherheitsdurchsicht**\nok") == []
    assert prvorlage.fehlende(VORLAGE, "## Was\n<!-- ## KI-Sicherheitsdurchsicht -->") == ["KI-Sicherheitsdurchsicht"]
    assert prvorlage.fehlende("Was wurde geändert?\nWie getestet?", "Neu") == ["Was wurde geändert?"]
    assert prvorlage.fehlende("Was wurde geändert?\nWie getestet?", "Wie getestet?\nmit pytest") == []
    assert prvorlage.fehlende("<!-- nur ein Hinweis -->", "Neu") == []


def _bereit(monkeypatch, tb, offen=None):
    """Zweig mit einem Commit, bereit zum Hochladen; aufgezeichnet wird, was GitHub bekäme."""
    from kern import tools
    neu = []
    (tb.project.root / ".git").mkdir()
    (tb.project.root / "pull_request_template.md").write_text(VORLAGE, encoding="utf-8")
    monkeypatch.setattr(tb, "_git_root", lambda: (tb.project.root, None))
    monkeypatch.setattr(gitchat, "changed_files", lambda root: [])
    monkeypatch.setattr(gitchat, "commits_ahead", lambda root, base: ["c"])
    monkeypatch.setattr(tb, "_vor_pull_request", lambda *a: None)
    monkeypatch.setattr(tb, "_haken_frei", lambda *a: False)
    monkeypatch.setattr(tools.gitsicher, "push_anzeige", lambda *a: {"ziele": [], "abruf": "", "anders": False})
    for name, wert in {"_need_repo": "ai/x", "default_branch": "main", "is_public": False, "_hochladen": None, "find_pr": offen}.items():
        monkeypatch.setattr(gh.GitHub, name, lambda self, *a, _w=wert, **k: _w)
    monkeypatch.setattr(gh.GitHub, "create_pr", lambda self, full, head, base, title, body="": neu.append(body) or {"html_url": "https://github.com/n/r/pull/6"})
    return neu


def test_template_comes_back_once_before_opening(netz, kasten, monkeypatch):
    tb, fragen = kasten(herkunft=False)
    neu = _bereit(monkeypatch, tb)
    r = tb.run("create_pull_request", {"title": "T", "body": "## Was\nX"})
    assert not r.ok and "## KI-Sicherheitsdurchsicht" in r.text and "pull_request_template.md" in r.text and not neu and not fragen
    r = tb.run("create_pull_request", {"title": "T", "body": "## Was\nX\n## KI-Sicherheitsdurchsicht\nnichts gefunden"})
    assert r.ok and "opened the pull request" in r.text and "nichts gefunden" in neu[0] and fragen[-1][1]["vorlage"] == []


def test_second_try_opens_and_the_user_sees_what_is_missing(netz, kasten, monkeypatch):
    tb, fragen = kasten()
    neu = _bereit(monkeypatch, tb)
    for _ in range(2):
        r = tb.run("create_pull_request", {"title": "T", "body": "## Was\nX"})
    assert r.ok and len(neu) == 1 and fragen[-1][1]["vorlage"] == ["KI-Sicherheitsdurchsicht"]


def test_already_open_pull_request_is_not_called_new(netz, kasten, monkeypatch):
    tb, _ = kasten()
    neu = _bereit(monkeypatch, tb, offen={"html_url": "https://github.com/n/r/pull/4"})
    r = tb.run("create_pull_request", {"title": "T", "body": "## Was\n## KI-Sicherheitsdurchsicht"})
    assert r.ok and "already open" in r.text and "did not change" in r.text and not neu
