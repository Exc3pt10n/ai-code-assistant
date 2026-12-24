"""Vorübergehend: Messung auf dem Windows-Rechner, wird wieder entfernt."""
import os, shutil, subprocess, sys, tempfile, time
import pytest
from kern import programme, webansicht
from kern.project import NO_WINDOW


def liste():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"name='msedge.exe'\" | % { \"$($_.ProcessId) $($_.ParentProcessId) \" + "
                        "$(if($_.CommandLine){[regex]::Match($_.CommandLine,'--type=[^ ]+').Value + ' L' + $_.CommandLine.Length}else{'OHNE'}) + ' T' + $_.ThreadCount + ' H' + $_.HandleCount }"],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    return [z.strip() for z in r.stdout.splitlines() if z.strip()]


def weg_nach(pfad, grenze=45):
    t = time.time()
    while time.time() - t < grenze:
        shutil.rmtree(pfad, ignore_errors=True)
        if not pfad.exists():
            break
        time.sleep(0.1)
    return round(time.time() - t, 1)


@pytest.mark.skipif(os.name != "nt", reason="nur Windows")
@pytest.mark.parametrize("last", [0, 6])
@pytest.mark.parametrize("art", ["bitten", "leitung", "taskkill", "job", "leitung_job"])
def test_stress(tmp_path, monkeypatch, art, last):
    if os.environ.get("MESSTEIL") not in (None, "1" if last == 0 else "2"):
        pytest.skip("anderer Teil")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    exe, z = webansicht.find_browser(), []
    spin = [subprocess.Popen([sys.executable, "-c", "while 1: pass"]) for _ in range(last)]
    try:
        for ruhe in (0, 2):
            t = time.time(); b = webansicht.Browser(exe); start = round(time.time() - t, 1)
            time.sleep(ruhe)
            m, t = {"ruhe": ruhe, "start": start}, time.time()
            if art == "bitten":
                b.send("Browser.close")
            elif art.startswith("leitung"):
                b.send("Browser.close"); b.ws.close()
            if art == "taskkill":
                r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(b.proc.pid)], capture_output=True, text=True)
                m["tk"] = (round(time.time() - t, 1), r.returncode, (r.stdout + r.stderr)[-200:])
            if "job" in art:
                b._end_job(); b._end_job = None
            try:
                b.proc.wait(timeout=20); m["ende"] = round(time.time() - t, 1)
            except subprocess.TimeoutExpired:
                m["ende"] = "lebt nach 20"; m["prozesse"] = liste()
            m["profil"] = weg_nach(b.profile, 3)
            if b.profile.exists():
                m["prozesse2"] = liste(); m["profil"] += weg_nach(b.profile, 20)
            b.ws.close(); b.close()
            z.append(m)
    finally:
        for p in spin: p.kill()
    print(f"MESSUNG {art} last={last} {z}")
