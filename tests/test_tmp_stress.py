"""Vorübergehend: Messung auf dem Windows-Rechner, wird wieder entfernt."""
import os, sys, time, tempfile, threading, subprocess
from pathlib import Path
import pytest
from kern import webansicht
sys.path.insert(0, os.path.dirname(__file__))
from test_webansicht import _running


@pytest.mark.skipif(os.name != "nt", reason="nur Windows")
@pytest.mark.parametrize("neu", [False, True])
def test_stress(tmp_path, monkeypatch, neu):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    if not neu:
        monkeypatch.setattr(webansicht, "ANGEHALTEN", 0); monkeypatch.setattr(webansicht, "_loslassen", lambda p: None)
    monkeypatch.setattr(webansicht, "_remove", lambda f, tries=0: None)
    exe, zeilen, ende = webansicht.find_browser(), [], time.time() + 75
    last = [subprocess.Popen([sys.executable, "-c", "while 1: pass"]) for _ in range(6)]
    try:
        while time.time() < ende:
            b = webansicht.Browser(exe)
            t0 = time.time(); b.close(); t1 = time.time()
            import shutil
            weg = None
            for i in range(60):
                shutil.rmtree(b.profile, ignore_errors=True)
                if not b.profile.exists():
                    weg = round(time.time() - t1, 1); break
                if i == 15: lebt = _running(tmp_path); rest = [str(p.relative_to(b.profile)) for p in b.profile.rglob("*")][:6]
                time.sleep(0.2)
            zeilen.append((round(t1 - t0, 1), weg) + ((lebt, rest) if weg is None or weg > 3.2 else ()))
    finally:
        for p in last: p.kill()
    pytest.fail(f"MESSUNG neu={neu} n={len(zeilen)} {zeilen}")
