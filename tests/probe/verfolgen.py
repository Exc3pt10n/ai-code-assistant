"""Nur für die Fehlersuche an hängenden Testrechnern: merkt je Arbeiter den laufenden Test und was taskkill beendet hat."""
import os, subprocess, time
O = os.environ["SPUR"]
W = os.environ.get("PYTEST_XDIST_WORKER", "main")


def pytest_runtest_logstart(nodeid, location):
    with open(os.path.join(O, W + ".txt"), "w") as f:
        f.write(nodeid.split("::")[-1][:60])


_run = subprocess.run


def run(cmd, *a, **k):
    r = _run(cmd, *a, **k)
    if isinstance(cmd, (list, tuple)) and "taskkill" in str(cmd[0]).lower():
        with open(os.path.join(O, "kill.log"), "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {W} {cmd[1:]} -> {r.returncode} {(r.stdout or b'')!r}\n")
    return r


subprocess.run = run
