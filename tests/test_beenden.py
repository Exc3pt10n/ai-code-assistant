"""Das System beendet die App (Abmelden, Herunterfahren, Terminal schließen): Sie räumt vorher auf."""
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

unix = pytest.mark.skipif(os.name == "nt", reason="Signale gibt es so nur unter Linux und macOS")
CODE = """
import os, sys, time
from kern import __main__ as m
m._cleanup = lambda app: print("aufgeraeumt", flush=True)
class A:
    agent = None
m._signale(A())
print("bereit", flush=True)
%s
"""


def _start(tmp_path, warten="time.sleep(20)", **kw):
    return subprocess.Popen([sys.executable, "-c", CODE % warten], cwd=Path(__file__).parents[1], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "KERN_HOME": str(tmp_path / "h")}, **kw)


@unix
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_signal_cleans_up_first(tmp_path, name):
    p = _start(tmp_path)
    assert p.stdout.readline() == "bereit\n"
    p.send_signal(getattr(signal, name))
    assert p.communicate(timeout=15)[0] == "aufgeraeumt\n" and p.returncode == 0


@unix
def test_works_while_the_window_holds_the_main_thread(tmp_path):
    """Ein Fenster hält den Hauptthread in fremdem Code fest, dort läuft kein Python. Hier spielt das ein Warten in C, das ein Signal
    nicht unterbricht."""
    p = _start(tmp_path, "import ctypes; libc = ctypes.CDLL(None)\n"
                         "while True: libc.sleep(20)")
    assert p.stdout.readline() == "bereit\n"
    p.send_signal(signal.SIGTERM)
    assert p.communicate(timeout=15)[0] == "aufgeraeumt\n"


@unix
def test_nohup_stays_in_effect(tmp_path):
    p = _start(tmp_path, preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
    assert p.stdout.readline() == "bereit\n"
    p.send_signal(signal.SIGHUP)
    with pytest.raises(subprocess.TimeoutExpired):
        p.wait(1)
    p.send_signal(signal.SIGTERM)
    assert p.communicate(timeout=15)[0] == "aufgeraeumt\n"


SRV = """import json, sys, threading, time
def lies():
    for z in sys.stdin:
        m = json.loads(z)
        if "id" in m:
            r = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}, "tools/list": {"tools": []}}.get(m["method"], {})
            print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
threading.Thread(target=lies, daemon=True).start()
time.sleep(60)
"""


def test_quit_stops_mcp_servers_that_ignore_the_end_of_input(tmp_path):
    """Die App endet mit os._exit, da läuft atexit nicht. Ein Server, der das Ende der Eingabe überhört, blieb bis zum Neustart übrig."""
    (tmp_path / "srv.py").write_text(SRV)
    (tmp_path / "start.py").write_text("import subprocess, sys\np = subprocess.Popen([sys.executable, 'srv.py'])\nopen('pid', 'w').write(str(p.pid))\np.wait()\n")
    code = f"""
import sys
from kern import __main__ as m, mcp
from pathlib import Path
c = mcp.Client({{"name": "x", "command": sys.executable, "args": ["start.py"]}}, Path({str(tmp_path)!r}))
c.start(20)
mcp.MANAGER.clients["x"] = c
class A:
    agent = None
    settings = {{"unload_on_exit": False}}
m._quit(A())
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1], timeout=40, capture_output=True, text=True,
                       env={**os.environ, "KERN_HOME": str(tmp_path / "h")})
    assert r.returncode == 0, r.stderr
    pid = int((tmp_path / "pid").read_text())
    laeuft = (str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, errors="replace").stdout if os.name == "nt"
              else _lebt(pid))
    assert not laeuft


def _lebt(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        pass
    try:
        os.kill(pid, 0)
        return not Path("/proc").is_dir()
    except OSError:
        return False
