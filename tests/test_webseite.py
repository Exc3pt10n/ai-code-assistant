from kern.tools import web_page_part


def _page(n=3000):
    return "\n".join(f"zeile {i} " + ("x" * 40) + (" checkWallboxPower()" if i == 2500 else "") for i in range(1, n + 1))


def test_long_page_comes_in_parts():
    body, summary = web_page_part(_page())
    assert body.startswith("zeile 1 ") and "start_line=" in body and "of 3000" in body
    nxt = int(body.rsplit("start_line=", 1)[1].split(",")[0])
    body2, _ = web_page_part(_page(), start_line=nxt)
    assert body2.startswith(f"zeile {nxt} ")


def test_find_shows_only_matching_places():
    body, summary = web_page_part(_page(), find="checkwallboxpower")
    assert "2500: zeile 2500" in body and "1 matching lines, all shown" in body
    assert "zeile 1 " not in body
    none, s = web_page_part(_page(), find="gibtsnicht")
    assert "No line" in none and s == "nichts gefunden"


def test_short_page_unchanged():
    body, _ = web_page_part("kurz\ntext")
    assert body == "kurz\ntext"


def test_fetch_uses_cache_and_parts(monkeypatch, tmp_path):
    from kern import web
    from kern.tools import Toolbox
    calls = []

    def fake(url, max_chars=0, should_stop=None):
        calls.append(url)
        return {"url": url, "title": "", "text": _page(), "shortened": False}
    monkeypatch.setattr(web, "fetch", fake)
    tb = Toolbox.__new__(Toolbox)
    tb.settings = {"web_access": "erlaubt"}
    tb.web_always, tb.should_stop, tb.fremde_quellen = True, lambda: False, set()
    r1 = tb.t_web_fetch("https://example.org/main.js")
    r2 = tb.t_web_fetch("https://example.org/main.js", find="checkWallboxPower")
    assert len(calls) == 1 and "2500:" in r2.text and "start_line=" in r1.text


def test_question_gets_answer_at_step_limit(tmp_path, monkeypatch):
    from kern import web
    from tests.test_core import FakeBackend, _mkproj, run_agent
    monkeypatch.setattr(web, "fetch", lambda url, max_chars=0: {"url": url, "title": "", "text": url, "shortened": False})
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend([("web_fetch", {"url": f"https://example.org/{i}"}) for i in range(3)]
                     + ["Bisher gefunden: X. Nicht geprüft: Y."])
    ag, events = run_agent(p, tmp_path, be, text="Schau dir den Adapter an, warum lädt er weiter?",
                           work_mode="chat", web_access="erlaubt", max_steps=3)
    notes = [e["text"] for e in events if e["type"] == "notice"]
    assert any("mit dem bisher Gefundenen" in n for n in notes), notes
    assert be.seen[-1][1] is None                                   # letzte Runde ohne Werkzeuge
    assert "Step limit reached" in be.seen[-1][0][-1]["content"]
    assert ag.history[-1]["content"].startswith("Bisher gefunden")
    assert not any(n.startswith("Schrittlimit erreicht.") for n in notes)


def test_link_hint_in_free_chat(tmp_path):
    from tests.test_core import FakeBackend, _mkproj, run_agent
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend(["ok"])
    run_agent(p, tmp_path, be, text="Schau dir https://github.com/a/b an", work_mode="chat")
    assert "contains a link, read it before answering" in be.seen[0][0][0]["content"]
    be = FakeBackend(["ok"])
    run_agent(p, tmp_path, be, text="Hallo", work_mode="chat", web_access="aus")
    assert "contains a link" not in be.seen[0][0][0]["content"]


def test_free_chat_does_not_report_missing_files(tmp_path):
    from tests.test_core import FakeBackend, _mkproj, run_agent
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend(["In main.js ruft checkWallboxPower() in Zeile 2484 die Funktion auf."])
    ag, events = run_agent(p, tmp_path, be, text="Wie funktioniert der Adapter?", work_mode="chat")
    assert not any("diese Datei gibt es nicht" in e.get("text", "") for e in events if e["type"] == "notice")


def test_github_answers_come_without_ballast():
    # Gesehen 28.12.2026: Links, Kennungen und Rechtelisten füllten über die Hälfte einer Unterhaltung
    import json

    from kern import web
    person = {"login": "dana", "id": 1, "node_id": "x", "avatar_url": "https://a", "url": "https://u", "type": "User"}
    lauf = {"id": 7, "node_id": "n", "name": "lint", "status": "completed", "conclusion": "failure",
            "url": "https://api.github.com/x", "html_url": "https://github.com/x",
            "output": {"title": None, "annotations_count": 2, "annotations_url": "https://api.github.com/a"},
            "app": {"slug": "github-actions", "client_id": "I", "owner": person, "permissions": {"actions": "write"}}}
    text = web._github_json(json.dumps({"total_count": 1, "check_runs": [lauf], "user": person, "body": "siehe _url"}))
    assert text.startswith(web.GH_HINWEIS)
    assert json.loads(text[len(web.GH_HINWEIS):]) == {
        "total_count": 1, "user": "dana", "body": "siehe _url",
        "check_runs": [{"id": 7, "name": "lint", "status": "completed", "conclusion": "failure", "html_url": "https://github.com/x",
                        "output": {"title": None, "annotations_count": 2}, "app": "github-actions"}]}
    assert web._github_json("kein json") == "kein json"


def test_blank_lines_are_not_reported_as_repeated():
    from kern.compact import collapse_repeats
    assert collapse_repeats(["a", "", "", "", "b"]) == ["a", "", "b"]
    assert "2×" in "\n".join(collapse_repeats(["x", "x", "x"]))


def test_two_chained_inline_scripts_stay_two_commands():
    # Gesehen 28.12.2026 unter Windows: Der zweite Befehl landete als Text im ersten
    from kern.tools import inline_script
    for cmd in ('node -e "console.log(1)" & node -e "console.log(2)"', 'python -c "a = 1 > 0" && python -c "print(2)"',
                'node -e "a(1)" & npm test & node -e "b(2)"'):
        assert inline_script(cmd, windows=True) is None, cmd
    ganz = 'python -c "print(\\"a\\" if 1 & 1 else \\"b\\")"'
    assert inline_script(ganz, windows=True) == ["python", "-c", 'print("a" if 1 & 1 else "b")']
    assert inline_script('python -c "\nprint("x")\n"') == ["python", "-c", '\nprint("x")\n']
