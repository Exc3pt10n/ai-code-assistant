"""Das System beendet die App (Abmelden, Herunterfahren, Terminal schließen): Sie räumt vorher auf."""
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Signale gibt es so nur unter Linux und macOS")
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


@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_signal_cleans_up_first(tmp_path, name):
    p = _start(tmp_path)
    assert p.stdout.readline() == "bereit\n"
    p.send_signal(getattr(signal, name))
    assert p.communicate(timeout=15)[0] == "aufgeraeumt\n" and p.returncode == 0


def test_works_while_the_window_holds_the_main_thread(tmp_path):
    """Ein Fenster hält den Hauptthread in fremdem Code fest, dort läuft kein Python. Hier spielt das ein Warten in C, das ein Signal
    nicht unterbricht."""
    p = _start(tmp_path, "import ctypes; libc = ctypes.CDLL(None)\n"
                         "while True: libc.sleep(20)")
    assert p.stdout.readline() == "bereit\n"
    p.send_signal(signal.SIGTERM)
    assert p.communicate(timeout=15)[0] == "aufgeraeumt\n"


def test_nohup_stays_in_effect(tmp_path):
    p = _start(tmp_path, preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
    assert p.stdout.readline() == "bereit\n"
    p.send_signal(signal.SIGHUP)
    with pytest.raises(subprocess.TimeoutExpired):
        p.wait(1)
    p.send_signal(signal.SIGTERM)
    assert p.communicate(timeout=15)[0] == "aufgeraeumt\n"
