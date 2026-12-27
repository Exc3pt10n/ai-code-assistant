"""Auftrag endet, bevor er fertig ist: App beendet oder abgestürzt, Antwort abgerissen, Antwort leer (gesehen 27.12.2026)."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import sessions  # noqa: E402
from test_modellprofile import CLOUD, KLEIN, agent, fehler, notizen, ollama  # noqa: E402,F401
from test_zurueck import app, turn, txt, write  # noqa: E402,F401


def test_crash_in_the_middle_keeps_history_and_undo(app):  # noqa: F811
    turn(app, "Setze b auf eins", write("b.txt", "b1\n"))
    gesichert = {}

    class Absturz(BaseException):
        pass
    speichern = app.save_session

    def merken(laufend=False):
        speichern(laufend)
        if laufend and txt(app, "a") == "a1":
            gesichert.update(app.sessions.load(app.session_id))
    app.save_session = merken
    turn(app, "Setze a auf eins", write("a.txt", "a1\n"))
    app.save_session = speichern
    assert gesichert, "nach der ersten Änderung ist gesichert"

    app.sessions._write(app.session_id, gesichert)            # so läge es nach einem Absturz auf der Platte
    app.open_session(app.session_id)
    tid = [e for e in app.bus.log if e["type"] == "turn_start"][-1]["turn"]
    arten = [e["type"] for e in app.bus.log if e.get("turn") == tid]
    assert arten[-1] == "turn_end" and "changes" in arten and "notice" in arten
    rufe = {c["id"] for m in app.agent.history for c in m.get("tool_calls") or []}
    assert rufe == {m["tool_call_id"] for m in app.agent.history if m["role"] == "tool"}
    assert "app was closed" in app.agent.history[-1]["content"]
    assert app.undo(tid)["files"] == ["a.txt"]
    assert (txt(app, "a"), txt(app, "b")) == ("a0", "b1")


def test_open_calls_get_a_result_in_the_right_place():
    v = [{"role": "assistant", "tool_calls": [{"id": "1", "name": "x"}, {"id": "2", "name": "y"}]},
         {"role": "tool", "tool_call_id": "1", "content": "ok"}]
    assert [m.get("tool_call_id") for m in sessions.ohne_offene_rufe(v)] == [None, "1", "2"]
    assert len(v) == 2


@pytest.mark.parametrize("model", [KLEIN, CLOUD])
def test_answer_that_broke_off_is_not_finished(tmp_path, ollama, model):  # noqa: F811
    a, ev = agent(tmp_path, ollama, model)
    ollama.skript = [{"halb": "Die Summe wird in"}] * 9
    a.run_turn("Wo wird die Summe berechnet?")
    assert "mitten in der Antwort" in fehler(ev)


def test_empty_answer_is_named(tmp_path, ollama):  # noqa: F811
    a, ev = agent(tmp_path, ollama, KLEIN)
    ollama.skript = ["", "", ""]
    a.run_turn("Wo wird die Summe berechnet?")
    assert [n for n in notizen(ev) if "keine Antwort geschrieben" in n]


def test_normal_answer_has_no_such_note(tmp_path, ollama):  # noqa: F811
    a, ev = agent(tmp_path, ollama, KLEIN)
    ollama.skript = ["In rechnen.py."]
    a.run_turn("Wo wird die Summe berechnet?")
    assert not [n for n in notizen(ev) if "geschrieben" in n]


@pytest.mark.skipif(not shutil.which("node"), reason="Node fehlt")
def test_server_errors_are_explained():
    js = (ROOT / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    fn = re.search(r"function friendlyError.*?\n}\n", js, re.S)[0]
    faelle = {'HTTP 500: {"error": "model requires more system memory (9 GiB) than is available (3 GiB)"}': "Der Speicher reicht",
              'HTTP 404: {"error": "model \'x:7b\' not found"}': "nicht installiert",
              'HTTP 500: {"error": "llama runner process has terminated: exit status 2"}': "abgestürzt",
              'HTTP 500: {"error": "irgendwas"}': "noch einmal", 'HTTP 400: {"error": {"message": "bad"}}': "abgelehnt",
              'HTTP 500: {"error": "abgeschnitten': "noch einmal", "Kein Modell ausgewählt.": "Kein Modell ausgewählt."}
    code = ("const T=(s,...v)=>typeof s==='string'?s:s.reduce((a,x,i)=>a+x+(i<v.length?v[i]:''),'');\n" + fn
            + f"console.log(JSON.stringify({json.dumps(list(faelle))}.map(friendlyError)))")
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    for text, soll in zip(out, faelle.values()):
        assert soll in text and '{"' not in text, text


def test_ui_waits_for_all_scripts():
    """refresh() ruft renderCalHint aus eichung.js auf, das nach app.js geladen wird."""
    js = (ROOT / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    assert re.search(r'DOMContentLoaded", \(\) => \{ connectEvents\(\); refresh\(\); \}', js)
    assert not re.search(r"^refresh\(\);", js, re.M)
