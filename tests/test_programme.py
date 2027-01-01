"""A2: Programme im Hintergrund starten und beobachten (start_program, read_output, send_input, stop_program)."""
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import programme  # noqa: E402
from kern.tools import Toolbox, tool_specs  # noqa: E402
from test_core import FakeBackend, _mkproj, run_agent, settings  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _box(p, tmp_path, ask=lambda *a: "ja", **kw):
    return Toolbox(p, settings(tmp_path, **{"permission_mode": "alles", **kw}), ask, lambda: False)


def _wait(cond, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


SERVER = '''import http.server
import sys


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        werte = []
        durchschnitt = sum(werte) / len(werte)      # Fehler erst beim Aufruf
        self.send_response(200)
        self.end_headers()
        self.wfile.write(str(durchschnitt).encode())


srv = http.server.HTTPServer(("127.0.0.1", {port}), H)
print("Server bereit auf Port {port}", flush=True)
srv.serve_forever()
'''

KLICK = '''import urllib.request
try:
    urllib.request.urlopen("http://127.0.0.1:{port}/", timeout=5)
except Exception as e:
    print("Aufruf gescheitert:", type(e).__name__)
'''


def test_modell_sieht_traceback_eines_http_servers(tmp_path):
    """Abnahme A2: ein Programm, das erst beim Aufruf einen Fehler wirft – das Modell sieht den Traceback."""
    port = _free_port()
    p = _mkproj(tmp_path / "p", {"server.py": SERVER.replace("{port}", str(port)),
                                 "klick.py": KLICK.replace("{port}", str(port))})
    be = FakeBackend([
        ("start_program", {"command": "python3 server.py"}),
        ("run_command", {"command": "python3 klick.py"}),
        ("read_output", {"id": 1, "wait": 5}),
        "Der Server stürzt bei leerer Liste ab.",
    ])
    ag, events = run_agent(p, tmp_path, be, text="Starte den Server in server.py und ruf die Seite auf.")
    tools = [m for m in be.seen[-1][0] if m.get("role") == "tool"]
    assert "Started program 1" in tools[0]["content"] and "Server bereit" in tools[0]["content"]
    seen = "\n".join(m.get("content") or "" for m in be.seen[-1][0])
    assert "Traceback (most recent call last)" in seen and "ZeroDivisionError" in seen
    # Oberfläche: Eintrag „läuft“, Ausgabe, am Ende beendet
    progs = [e for e in events if e["type"] == "program"]
    assert progs[0]["running"] and progs[0]["command"] == "python3 server.py" and progs[0]["turn"]
    assert _wait(lambda: any(e["type"] == "program" and not e["running"] for e in events))
    assert any(e["type"] == "program_output" and "ZeroDivisionError" in e["text"] for e in events)
    # Auftrag zu Ende → Programm beendet, Port wieder frei
    assert ag.toolbox.programs.programs == {}

    def port_free():
        with socket.socket() as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", port)) != 0
    assert _wait(port_free)
    # Systemprompt erklärt, wann das Werkzeug passt
    assert "start_program" in be.seen[0][0][0]["content"]


def test_absturz_wird_beim_naechsten_schritt_gemeldet(tmp_path):
    p = _mkproj(tmp_path / "p", {"app.py": "import time\nprint('gestartet', flush=True)\ntime.sleep(1.5)\n"
                                           "raise RuntimeError('Knopf kaputt')\n"})
    be = FakeBackend([
        ("start_program", {"command": "python3 app.py"}),
        ("run_command", {"command": "python3 -c \"import time; time.sleep(3)\""}),
        "Fertig.",
    ])
    ag, events = run_agent(p, tmp_path, be, text="Starte app.py.")
    first = [m for m in be.seen[1][0] if m.get("role") == "tool"][-1]["content"]
    assert "keeps running" in first                                         # beim Start lief es noch
    notes = [m["content"] for m in be.seen[2][0] if m.get("role") == "user" and "Note from AI Code Assistant: program"
             in (m.get("content") or "")]
    assert len(notes) == 1 and "exited with code 1" in notes[0] and "RuntimeError: Knopf kaputt" in notes[0]
    assert any(e["type"] == "notice" and "meldet einen Fehler" in e["text"] for e in events)


def test_ringpuffer_und_hinweis_nur_einmal(tmp_path):
    p = _mkproj(tmp_path / "p", {"viel.py": "for i in range(500):\n    print('Zeile', i)\nraise SystemExit(3)\n"})
    box = _box(p, tmp_path)
    r = box.run("start_program", {"command": "python3 viel.py"})
    prog = box.programs.get(1)
    assert _wait(lambda: prog.done.is_set() and prog.code is not None)
    assert len(prog.lines) <= programme.MAX_LINES and prog.seq == 500 and prog.dropped == 300
    out = box.run("read_output", {"id": 1, "since": 0}).text
    assert "older lines were dropped" in out and "Zeile 499" in out and "Zeile 100\n" not in out
    assert "exited with code 3" in out and "since=500" in out
    assert box.programs.alerts() == []                    # Modell hat das Ende selbst gelesen
    assert "ended right away" in r.text or "keeps running" in r.text
    box.programs.clear()


def test_hinweis_wenn_modell_nicht_selbst_liest(tmp_path):
    p = _mkproj(tmp_path / "p", {"gui.py": "import sys, time\nprint('Fenster offen', flush=True)\n"
                                           "time.sleep(0.5)\nprint('Exception in Tkinter callback', flush=True)\n"
                                           "print('Traceback (most recent call last):', flush=True)\n"
                                           "print('ValueError: falsch', flush=True)\ntime.sleep(30)\n"})
    box = _box(p, tmp_path)
    box.run("start_program", {"command": "python3 gui.py"})
    prog = box.programs.get(1)
    assert _wait(lambda: prog.crash_seq > 0)
    _wait(lambda: prog.seq >= 4, 2)
    notes = box.programs.alerts()
    assert len(notes) == 1 and "still running" in notes[0] and "ValueError: falsch" in notes[0]
    assert box.programs.alerts() == []                    # einmal je Absturz
    box.run("stop_program", {"id": 1})
    assert prog.code is not None and box.programs.alerts() == []
    box.programs.clear()


def test_rueckfrage_wie_bei_befehlen_und_gemeinsame_freigabe(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "print('hallo')\n"})
    asked = []

    def ask(kind, detail):
        asked.append((kind, detail["key"]))
        return answers.pop(0)
    answers = ["nein"]
    box = _box(p, tmp_path, ask=ask, permission_mode="dateien")
    r = box.run("start_program", {"command": "python3 a.py"})
    assert not r.ok and "did not allow" in r.text and box.programs.programs == {}
    answers = ["immer"]
    assert box.run("run_command", {"command": "python3 a.py"}).ok        # „Immer erlauben“ für python3 a.py
    r = box.run("start_program", {"command": "python3 a.py"})
    assert r.ok and asked == [("command", "python3 a.py"), ("command", "python3 a.py")]   # keine dritte Frage
    # Sicherheitsregeln gelten genauso
    r = box.run("start_program", {"command": "rm -rf /"})
    assert not r.ok and box.programs.get(2) is None
    box.programs.clear()


def _unattended(tmp_path):
    st = settings(tmp_path)
    st.values.update(unattended=True)              # wie im Modellvergleich (compare.py)
    return st


def test_im_modellvergleich_aus(tmp_path):
    names = {t["function"]["name"] for t in tool_specs(_unattended(tmp_path))}
    assert not names & programme_tools()
    assert programme_tools() <= {t["function"]["name"] for t in tool_specs(settings(tmp_path))}
    p = _mkproj(tmp_path / "p", {"a.py": "print(1)\n"})
    r = Toolbox(p, _unattended(tmp_path), lambda *a: "ja", lambda: False).run("start_program", {"command": "python3 a.py"})
    assert not r.ok
    # Chat-Modus: nur lesen
    names = {t["function"]["name"] for t in tool_specs(settings(tmp_path, work_mode="chat", chat_project=True))}
    assert not names & programme_tools()


def programme_tools():
    from kern.tools import PROGRAM_TOOLS
    return PROGRAM_TOOLS


def test_hoechstens_drei_eingabe_und_prozessbaum(tmp_path):
    kind = tmp_path / "kind_lebt.txt"
    p = _mkproj(tmp_path / "p", {
        "echo.py": "import sys\nfor z in sys.stdin:\n    print('Echo:', z.strip(), flush=True)\n",
        "warte.py": "import time\nprint('wartet', flush=True)\ntime.sleep(60)\n",
        "eltern.py": "import subprocess, sys, time\n"
                     "subprocess.Popen([sys.executable, 'kind.py'])\nprint('eltern', flush=True)\ntime.sleep(60)\n",
        "kind.py": f"import time\nwhile True:\n    open(r'{kind}', 'w').write(str(time.time()))\n    time.sleep(0.1)\n"})
    box = _box(p, tmp_path)
    assert box.run("start_program", {"command": "python3 echo.py"}).ok
    assert box.run("send_input", {"id": 1, "text": "hallo"}).ok
    r = box.run("read_output", {"id": 1, "wait": 5})
    assert "Echo: hallo" in r.text
    assert box.run("start_program", {"command": "python3 warte.py"}).ok
    assert box.run("start_program", {"command": "python3 eltern.py"}).ok
    r = box.run("start_program", {"command": "python3 warte.py"})
    assert not r.ok and "already 3 programs" in r.text
    assert _wait(lambda: kind.exists())
    r = box.run("stop_program", {"id": 3})
    assert r.ok and "stopped" in r.text
    time.sleep(0.5)
    before = kind.read_text()
    time.sleep(0.6)
    assert kind.read_text() == before                     # Kindprozess ist mit beendet
    r = box.run("read_output", {"id": 9})
    assert not r.ok and "no program with id 9" in r.text
    box.programs.clear()
    assert box.programs.programs == {}


def test_beenden_ueber_server(tmp_path):
    from kern.server import App, serve
    from test_verstehen import _settings
    p = _mkproj(tmp_path / "p", {"warte.py": "import time\nprint('x', flush=True)\ntime.sleep(60)\n"})
    app = App(_settings(tmp_path))
    from kern.agent import Agent
    events = []
    app.project, app.agent = p, Agent(p, FakeBackend([]), _settings(tmp_path), events.append)
    app.agent.toolbox.run("start_program", {"command": "python3 warte.py"})
    httpd = serve(app, 0)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"X-Kern-Token": app.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    try:
        prog = app.agent.toolbox.programs.get(1)
        assert post("/api/program/stop", {"id": 1}) == 200
        assert prog.code is not None and prog.stopped_by == "user"
        assert "stopped by the user" in app.agent.toolbox.run("read_output", {"id": 1}).text
        assert post("/api/program/stop", {"id": 7}) == 400
    finally:
        httpd.shutdown()
        programme.stop_everything()


# ---------------------------------------------------------------- Programme laufen nach dem Auftrag weiter (Bericht 01.01.2027)
WARTE = {"warte.py": "import time\nprint('bereit', flush=True)\ntime.sleep(120)\n"}


def _fenster(tmp_path, script, text="Starte warte.py."):
    """Agent wie im App-Fenster; die nächsten Aufträge laufen mit demselben Agenten."""
    from kern.agent import Agent
    from test_verstehen import _settings
    p = _mkproj(tmp_path / "p", WARTE)
    events = []
    ag = Agent(p, FakeBackend(script), _settings(tmp_path), events.append)
    ag.programme_behalten = True
    ag.run_turn(text)
    return ag, events


def test_program_keeps_running_after_the_task(tmp_path):
    ag, events = _fenster(tmp_path, [("start_program", {"command": "python3 warte.py"}), "Läuft."])
    try:
        prog = ag.toolbox.programs.get(1)
        assert prog.running and programme.laufende()[0]["key"] == prog.key
        antwort = [m["content"] for m in ag.history if m["role"] == "tool"][0]
        assert "also after this task" in antwort
        assert any(e["type"] == "notice" and "Läuft weiter" in e["text"] and "warte.py" in e["text"] for e in events)
        # Der nächste Auftrag kennt es, „Stopp“ und ein Fehler darin lassen es in Ruhe, das Modell kann es beenden
        ag.backend.script[:] = [("start_program", {"command": "python3 warte.py"}), RuntimeError("weg")]
        ag.run_turn("Noch eins.")
        assert "1 (python3 warte.py)" in [m["content"] for m in ag.history if m["role"] == "user"][-1]
        assert prog.running and list(ag.toolbox.programs.programs) == [1]
        ag.stop()
        assert prog.running
        ag.backend.script[:] = [("stop_program", {"id": 1}), "Beendet."]
        ag.run_turn("Beende das Programm.")
        assert not prog.running and ag.toolbox.programs.programs == {} and programme.laufende() == []
    finally:
        ag.toolbox.programs.clear()


def test_other_chats_know_the_program(tmp_path):
    """Neuer Chat im selben Projekt: gleiche Programme, aber kein Eintrag im fremden Chat. Beenden geht auch von dort."""
    from kern.server import App
    from test_verstehen import _settings
    p = _mkproj(tmp_path / "p", WARTE)
    app = App(_settings(tmp_path))
    app.project = p
    try:
        erster = app._make_agent(p)
        erster.toolbox.programs.beginnen("t1")
        erster.toolbox.programs.bleibt = True
        erster.toolbox.run("start_program", {"command": "python3 warte.py"})
        zweiter = app._make_agent(p)
        prog = zweiter.toolbox.programs.get(1)
        assert prog.running and app._make_agent(_mkproj(tmp_path / "q", WARTE)).toolbox.programs.programs == {}
        app.bus.clear()
        q = app.bus.subscribe(False)
        assert programme.beenden(prog.key) and not programme.beenden("gibtsnicht")
        assert _wait(lambda: any(e["type"] == "programs" and e["items"] == [] for e in list(q.queue)))
        assert not any(e["type"].startswith("program") for e in app.bus.log)
    finally:
        programme.stop_everything()


def test_write_protected_program_ends_with_the_task(tmp_path):
    ag, _ = _fenster(tmp_path, ["Ok."], "Hallo")
    m = ag.toolbox.programs
    m.beginnen("t")
    prog = m.start("python3 warte.py", None, ag.project.root, dict(os.environ))
    prog.geschuetzt = True                      # die Freigabe der Ordner endet mit dem Auftrag
    assert m.auftrag_ende(True) == [] and not prog.running and m.next_id == 1


def test_new_files_from_a_command_are_found(tmp_path):
    from kern import programmpfad
    p = _mkproj(tmp_path / "p", {"a.txt": "x\n"})
    from kern.agent import Agent
    from test_verstehen import _settings
    box = Agent(p, FakeBackend([]), _settings(tmp_path), lambda e: None).toolbox
    alt = programmpfad.finde
    programmpfad.finde = lambda name, *a, **k: None if name == "rg" else alt(name, *a, **k)
    try:
        box.run("run_command", {"command": "python3 -c \"import os; os.makedirs('.agents/skills/s'); "
                                           "open('.agents/skills/s/SKILL.md','w').write('ohne Filter'); open('neu.yaml','w').write('merkmal: land')\""})
        assert "neu.yaml" in box.run("project_overview", {}).text
        assert "neu.yaml" in box.run("search", {"pattern": "merkmal"}).text and "neu.yaml" in box.neu_gefunden
        for muster in ("Filter", "nicht|ohne"):             # ohne ripgrep, wie auf vielen Windows-Rechnern
            assert "SKILL.md" in box.run("search", {"pattern": muster, "path": ".agents/skills/s"}).text
    finally:
        programmpfad.finde = alt


def test_path_variables_in_inline_python(monkeypatch):
    from kern.tools import inline_script
    monkeypatch.setenv("TEMP", r"C:\Temp")
    monkeypatch.setenv("GEHEIM", "abc")
    code = inline_script('python -c "print(r\'%TEMP%\\x\', \'%GEHEIM%\', \'%d%%\' % 3)"', windows=True)[2]
    assert code == r"print(r'C:\Temp\x', '%GEHEIM%', '%d%%' % 3)"
