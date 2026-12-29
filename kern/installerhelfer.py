"""Helfer nach einem Klick auf „Installationsprogramm installieren“.

Startet als eigener Prozess (python -m kern.installerhelfer <pid> <setup.exe> <aica.exe>), wartet, bis AICA
beendet ist, führt das Installationsprogramm still über die bestehende Installation aus und startet AICA danach
neu. Bricht die Installation ab oder schlägt sie fehl, bleibt die alte Fassung liegen und wird gestartet –
Einstellungen und Chats liegen im Datenordner und werden nie angefasst.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

BEFEHL = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]        # Inno Setup: ohne Fenster, ohne Neustart
WARTEN = 120.0                                                     # Sekunden, die AICA zum Beenden hat
TIMEOUT = 900                                                      # Sekunden für das Installationsprogramm


def _lebt(pid: int) -> bool:
    if sys.platform == "win32":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x00100000, False, int(pid))         # SYNCHRONIZE
            if not h:
                return False
            try:
                return k.WaitForSingleObject(h, 0) == 0x102     # WAIT_TIMEOUT: läuft noch
            finally:
                k.CloseHandle(h)
        except (AttributeError, OSError, ValueError):
            return False
    return Path(f"/proc/{int(pid)}").exists()


def warten(pid: int, timeout: float = WARTEN, schlaf=time.sleep, uhr=time.monotonic) -> bool:
    """Wartet, bis der Prozess beendet ist. True: er ist weg, False: Zeit abgelaufen."""
    ende = uhr() + timeout
    while uhr() < ende:
        if not _lebt(pid):
            return True
        schlaf(0.5)
    return not _lebt(pid)


def installieren(setup: str, run=subprocess.run) -> int:
    """Führt das Installationsprogramm aus. Rückgabewert von Inno Setup: 0 = fertig, 5 = vom Nutzer abgebrochen."""
    return run([str(setup), *BEFEHL], timeout=TIMEOUT).returncode


def starten(exe: str, popen=subprocess.Popen) -> bool:
    """Startet AICA wieder (auch nach einem Abbruch: dann läuft die alte Fassung)."""
    if not exe or not Path(exe).exists():
        return False
    popen([str(exe), "-m", "kern"], cwd=str(Path(exe).resolve().parent.parent),
          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    return True


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        return 2
    pid, setup = int(argv[0]), argv[1]
    exe = argv[2] if len(argv) > 2 else ""
    warten(pid)
    code = 1
    try:
        code = installieren(setup)
    except (OSError, subprocess.SubprocessError):
        code = 1
    finally:
        Path(setup).unlink(missing_ok=True)                 # der Download im Temp-Ordner wird nicht gebraucht
        starten(exe)
    return 0 if code in (0, 5) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
