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


def pytest_configure(config):
    from kern import linux
    alt = linux._kurz

    def kurz(cmd, *a, **k):
        m = os.path.join(O, "marke.txt")
        with open(m, "a") as f:
            f.write(f"{time.strftime('%M:%S')} > {os.path.basename(cmd[0])} {' '.join(map(str, cmd[1:2]))}\n")
        time.sleep(4)                       # Zeit, die Marke zu melden, bevor der Befehl läuft
        r = alt(cmd, *a, **k)
        with open(m, "a") as f:
            f.write(f"{time.strftime('%M:%S')} < {r[0]}\n")
        return r
    if os.name == "nt":
        linux._kurz = kurz
        if os.environ.get('OHNE_LINUX'):
            linux.motor = lambda: None
