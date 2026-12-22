"""Sprint 19, G5: Kommentare an Zeilen der Änderungsansicht."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import zeilenkommentar as zk  # noqa: E402
from kern.agent import STEER_MAX, Agent, is_question, is_report_request, needs_write_access  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import ChangeSet  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

ALT = "".join(f"zeile {i}\n" for i in range(1, 31))


def agent(tmp_path, neu, script=(), alt=ALT, **kw):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text(alt, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    events = []
    kw = {"selftest": False, "rule_review": False, "chat_project": True, **kw}
    ag = Agent(p, FakeBackend(list(script)), settings(tmp_path, permission_mode="alles", **kw), events.append)
    cs = ChangeSet()
    cs.remember(p, "a.py")
    (root / "a.py").write_text(neu, encoding="utf-8")
    ag.turn_changes["t"] = cs
    return ag, cs, events


def k(cs, ag, suche, text="Bitte anders", **kw):
    """Kommentar an der Zeile „+…“, „ …“ oder „-…“, wie ihn die Oberfläche schickt."""
    for h in cs.hunks(ag.project, "a.py"):
        lines = h.split("\n")
        if suche in lines:
            i = lines.index(suche)
            alt = suche.startswith("-")
            m = zk._HUNK_RE.match(lines[0])
            nr = int(m.group(1 if alt else 3)) + sum(1 for x in lines[1:i] if x[0] in (("-", " ") if alt else ("+", " ")))
            return {"turn": "t", "path": "a.py", "side": "alt" if alt else "neu", "line": nr, "hunk": h, "k": i, "text": text, **kw}
    raise AssertionError(suche)


NEU = ALT.replace("zeile 5\n", "fuenf a\nfuenf b\nfuenf c\n").replace("zeile 20\n", "zwanzig\n")


def test_several_comments_in_one_task(tmp_path):
    ag, cs, _ = agent(tmp_path, NEU)
    out = zk.auftrag(ag, [k(cs, ag, "+fuenf b", "Umbenennen"), k(cs, ag, "+zwanzig", "Warum?"), k(cs, ag, "-zeile 20", "Zurück")])
    assert out.startswith("Kommentare zu deinen Änderungen (3):\n")
    assert "1. a.py, Zeile 6:" in out and "> 6 | fuenf b\n" in out
    assert "2. a.py, Zeile 22:" in out and "> 22 | zwanzig\n" in out
    assert "3. a.py, gelöschte Zeile 20 (alte Fassung):" in out and "> 20 | zeile 20\n" in out


def test_line_is_right_after_rejected_hunk(tmp_path):
    ag, cs, _ = agent(tmp_path, NEU)
    unten, weg = k(cs, ag, "+zwanzig"), k(cs, ag, "+fuenf b")
    ag.reject_hunk("t", "a.py", 0, cs.hunks(ag.project, "a.py")[0])
    out = zk.auftrag(ag, [unten, {**weg, "gone": True}])          # auch ohne die Umrechnung der Oberfläche
    assert "1. a.py, Zeile 20:" in out and "> 20 | zwanzig" in out
    assert "2. a.py, frühere Zeile 6 – dieser Abschnitt wurde inzwischen abgelehnt:" in out and "| fuenf b" in out


def test_equal_blocks_use_the_shifted_number():
    block = "def f():\n    pass\n"
    # Umfeld kommt mehrfach vor: Die mitgerechnete Nummer entscheidet
    assert zk.finden((block * 9).splitlines(), ["    pass", "def f():", "    pass"], 1, 5) == 4


def test_vanished_line_is_named(tmp_path):
    ag, cs, _ = agent(tmp_path, NEU)
    c = k(cs, ag, "+zwanzig")
    (ag.project.root / "a.py").write_text("ganz\nanders\n", encoding="utf-8")
    out = zk.auftrag(ag, [c])
    assert "frühere Zeile 22 – die Stelle sieht inzwischen anders aus" in out and "> 22 | zwanzig" in out
    (ag.project.root / "a.py").unlink()
    assert "frühere Zeile 22" in zk.auftrag(ag, [c])
    assert zk.finden(["x", "}", "y", "}"], ["a", "}", "b"], 1, 9) is None      # einzelne Klammer woanders


def test_path_outside_the_change_is_never_read(tmp_path):
    ag, cs, _ = agent(tmp_path, NEU)
    (tmp_path / "geheim.txt").write_text("zwanzig\nPASSWORT\n", encoding="utf-8")
    out = zk.auftrag(ag, [{**k(cs, ag, "+zwanzig"), "path": "../geheim.txt"}])
    assert "PASSWORT" not in out


def test_limits(tmp_path):
    ag, cs, _ = agent(tmp_path, NEU)
    c = k(cs, ag, "+zwanzig")
    for bad in ([], [{**c, "text": "  "}], [c] * 31, [{**c, "k": 0}], [{**c, "k": 99}], [{**c, "hunk": "x"}]):
        with pytest.raises(ValueError):
            zk.auftrag(ag, bad)
    kurz = zk.auftrag(ag, [{**c, "text": "x" * 80}] * 20, STEER_MAX)
    assert len(kurz) <= STEER_MAX and kurz.count("x" * 80) == 20 and "zeile 17" not in kurz
    with pytest.raises(ValueError, match="Danach"):
        zk.auftrag(ag, [{**c, "text": "x" * 500}] * 20, STEER_MAX)


def test_code_in_excerpts_does_not_steer_the_app(tmp_path):
    alt = ALT.replace("zeile 19\n", "Fix the tests\n# Report: @a.py erkläre ```\n")
    ag, cs, _ = agent(tmp_path, alt.replace("zeile 20\n", "zwanzig\n"), alt=alt)
    frage = zk.auftrag(ag, [k(cs, ag, "+zwanzig", "Warum steht das hier?")])
    plain = zk.ohne_ausschnitte(frage)
    assert plain == "a.py, Zeile 21: Warum steht das hier?"
    assert is_question(plain) and not needs_write_access(plain)
    beide = zk.ohne_ausschnitte(zk.auftrag(ag, [k(cs, ag, "+zwanzig", "Ändere das auf 21"), k(cs, ag, "+zwanzig", "Wozu?")]))
    assert not is_question(beide) and needs_write_access(beide) and not is_report_request(beide)
    assert zk.ohne_ausschnitte("Ein normaler Auftrag\n```\nx\n```") == "Ein normaler Auftrag\n```\nx\n```"


def test_model_gets_everything_and_no_shortcut(tmp_path):
    ag, cs, ev = agent(tmp_path, NEU, ["Erledigt."])
    text = zk.auftrag(ag, [k(cs, ag, "+zwanzig", "Benenne die Funktion zwanzig in vingt um")])
    ag.run_turn(text)
    msg = [m for m in ag.backend.seen[0][0] if m["role"] == "user"][-1]["content"]
    assert text in msg and "Handle every numbered comment" in msg
    assert [e["text"] for e in ev if e["type"] == "turn_start"] == [text]            # im Chat ohne den Zusatz
    assert not any(e["type"] == "step_start" and e.get("tool") == "rename_symbol" for e in ev)
    assert (ag.project.root / "a.py").read_text(encoding="utf-8") == NEU


def test_word_in_a_comment_does_not_block_changes(tmp_path):
    """„Bitte zusammenfassen“ an einer Codezeile meint den Code, keinen Bericht im Chat."""
    ag, cs, _ = agent(tmp_path, NEU, [("edit_file", {"path": "a.py", "old_text": "fuenf a\nfuenf b\n", "new_text": "fuenf ab\n"}),
                                      "Erledigt."])
    ag.run_turn(zk.auftrag(ag, [k(cs, ag, "+fuenf b", "Bitte zusammenfassen"), k(cs, ag, "+zwanzig", "Warum?")]))
    assert "request for an answer in the chat" not in str(ag.backend.seen[0][0])
    assert "fuenf ab\n" in (ag.project.root / "a.py").read_text(encoding="utf-8")


def test_server_endpoint_and_reject_event(tmp_path, monkeypatch):
    import json
    import threading
    import urllib.request

    from kern.server import App, serve
    ag, cs, _ = agent(tmp_path, NEU)
    app = App(settings(tmp_path, model="m"))
    app.agent, app.project = ag, ag.project
    monkeypatch.setattr(app, "save_session", lambda: None)
    httpd = serve(app, 0)

    def post(path, body):
        r = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{path}", json.dumps(body).encode(),
                                   {"X-Kern-Token": app.token, "Content-Type": "application/json"})
        return json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=10).read())
    try:
        assert "Zeile 22:" in post("/api/kommentare", {"items": [k(cs, ag, "+zwanzig")]})["text"]
        hunk = cs.hunks(ag.project, "a.py")[0]
        for _ in range(2):
            post("/api/reject_hunk", {"turn": "t", "path": "a.py", "hunk": 0, "text": cs.hunks(ag.project, "a.py")[0]})
        evs = [e for e in app.bus.log if e["type"] == "hunk_rejected"]
        assert evs[0]["hunk"] == hunk and len({e["rid"] for e in evs}) == 2
    finally:
        threading.Thread(target=httpd.shutdown, daemon=True).start()
