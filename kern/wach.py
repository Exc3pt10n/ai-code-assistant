"""Rechner wach halten, solange lange gearbeitet wird (Nachtschicht, Projekt-Eichung). Der Bildschirm darf ausgehen.

Klappt es nicht, läuft die Arbeit trotzdem; geht der Rechner dabei schlafen, macht sie nach dem Aufwachen weiter."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from contextlib import contextmanager

_WEITER, _SYSTEM = 0x80000000, 0x00000001      # ES_CONTINUOUS, ES_SYSTEM_REQUIRED


def _windows(an: bool) -> None:
    """Gilt für den aufrufenden Thread, bis er es zurücknimmt oder endet."""
    import ctypes
    f = ctypes.windll.kernel32.SetThreadExecutionState
    f.argtypes, f.restype = [ctypes.c_uint32], ctypes.c_uint32
    f(_WEITER | _SYSTEM if an else _WEITER)


def _befehl() -> list[str] | None:
    if sys.platform == "darwin" and shutil.which("caffeinate"):
        return ["caffeinate", "-i", "-w", str(os.getpid())]
    if sys.platform.startswith("linux") and shutil.which("systemd-inhibit"):
        return ["systemd-inhibit", "--what=idle:sleep", "--who=AI Code Assistant", "--why=Nachtschicht",
                "tail", f"--pid={os.getpid()}", "-f", "/dev/null"]       # endet mit der App, auch nach einem Absturz
    return None


@contextmanager
def halten():
    p = None
    try:
        if os.name == "nt":
            _windows(True)
        elif cmd := _befehl():
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001 – Zugabe, darf keinen Auftrag verhindern
        pass
    try:
        yield
    finally:
        try:
            if os.name == "nt":
                _windows(False)
            elif p:
                p.terminate()
                p.wait(5)
        except Exception:  # noqa: BLE001
            pass
