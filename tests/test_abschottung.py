"""Abschottung unter Windows (Sprint 21, I1 – Prototyp, von der App noch nicht benutzt). Läuft nur unter Windows.

Die Messungen für docs/ABSCHOTTUNG.md dauern Minuten und laufen nur mit KERN_ABSCHOTTUNG_MESSEN=1 oder auf GitHub
im Zweig teil-i1; ihre Zeilen beginnen im Protokoll mit „MESS“.
"""
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from kern import abschottung as ab

pytestmark = pytest.mark.skipif(os.name != "nt", reason="nur Windows")

HIER = Path(__file__).resolve().parent
MESSEN = os.environ.get("KERN_ABSCHOTTUNG_MESSEN") == "1" or (
    os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_REF_NAME") == "teil-i1")
messen = pytest.mark.skipif(not MESSEN, reason="Messung nur mit KERN_ABSCHOTTUNG_MESSEN=1")


@pytest.fixture
def ort():
    """Ordner direkt im Benutzerordner. tmp_path taugt hier nicht: Python legt ihn auf dem GitHub-Rechner so an, dass
    nur Administratoren hineindürfen – und diese Rolle verliert ein abgeschotteter Befehl."""
    p = Path.home() / f"aica_test_{secrets.token_hex(4)}"
    p.mkdir()
    yield p
    shutil.rmtree(p, ignore_errors=True)


@pytest.fixture
def a(ort):
    p = ort / "projekt"
    (p / "unter").mkdir(parents=True)
    (p / "unter" / "alt.txt").write_text("alt")
    x = ab.Abschottung(p, daten=ort / "daten")
    yield x
    x.entfernen()


def _aus(a, befehl, **kw):
    p = a.starten(befehl, **kw)
    text = p.stdout.read().decode("utf-8", "replace")
    return p.wait(timeout=60), text


def _rechte(ordner: Path) -> dict:
    # „AI“ ist nur ein Vermerk von Windows, dass Vererbung schon verarbeitet wurde – kein Recht. Und nach dem
    # Entfernen bleibt eine leere Liste ohne Wirkung zurück, die Windows als NO_ACCESS_CONTROL zeigt.
    return {str(p): ab._w().rechte(p).replace("D:AI", "D:").replace("S:AI", "S:").replace("S:NO_ACCESS_CONTROL", "")
            for p in [ordner, *ordner.rglob("*")]}


def _py(code: str) -> list[str]:
    return [sys.executable, "-X", "utf8", "-c", code]


def test_schreibt_im_projekt_und_im_temp_ordner(a):
    code, text = _aus(a, "echo neu>unter\\neu.txt && echo mehr>>unter\\alt.txt && echo t>%TEMP%\\t.txt && del unter\\neu.txt")
    assert code == 0, text
    assert "mehr" in (a.projekt / "unter" / "alt.txt").read_text() and (a.temp / "t.txt").exists()


@pytest.mark.parametrize("tat", ["open(p,'w').write('x')", "open(p,'a').write('x')", "os.remove(p)",
                                 "os.rename(p,'geholt.txt')", "os.chmod(p,0o444)", "os.link(p,'hart.txt')",
                                 "open(os.path.join(os.path.dirname(p),'neu.txt'),'w')"])
def test_draussen_nur_lesen(a, ort, tat):
    fremd = ort / "fremd.txt"
    fremd.write_text("fremd")
    # Gegenprobe: ohne Abschottung ginge es – sonst bewiese der Test nichts
    code, text = _aus(a, _py(f"import os; p={str(fremd)!r}; print(open(p).read()); {tat}"))
    assert "fremd" in text and code != 0 and "PermissionError" in text, text
    assert fremd.read_text() == "fremd" and not (ort / "neu.txt").exists()
    subprocess.run(_py(f"import os; p={str(fremd)!r}; {tat}"), cwd=a.projekt, check=True)
    if fremd.exists():
        os.chmod(fremd, 0o666)


def test_unterprozess_bleibt_abgeschottet(a, ort):
    ziel = ort / "enkel.txt"
    code, _ = _aus(a, _py(f"import subprocess,sys; sys.exit(subprocess.call('cmd /c echo x>\"{ziel}\"', shell=True))"))
    assert code != 0 and not ziel.exists()


def test_git_hooks_und_einstellungen_bleiben_gesperrt(a):
    subprocess.run(["git", "init", "-q"], cwd=a.projekt, check=True)
    # Ersetzen und Umbenennen verhindert die Markierung nicht sicher, siehe docs/ABSCHOTTUNG.md
    for tat in ("open('.git/config','a')", "open('.git/hooks/pre-commit','w')"):
        code, text = _aus(a, _py(f"import os; {tat}"))
        assert code != 0 and "PermissionError" in text, (tat, text)
    code, text = _aus(a, 'git add . && git -c user.name=a -c user.email=a@b.c commit -q -m eins && git log --oneline')
    assert code == 0 and "eins" in text, text


def test_rechte_werden_vollstaendig_zurueckgenommen(a):
    subprocess.run(["git", "init", "-q"], cwd=a.projekt, check=True)
    vorher = _rechte(a.projekt)
    assert a.einrichten() is True
    assert a.einrichten() is False                       # zweites Mal: nichts zu tun
    assert _rechte(a.projekt) != vorher
    code, text = _aus(a, "echo x>vom_befehl.txt")
    assert code == 0, text
    assert a.entfernen() == []
    nachher = _rechte(a.projekt)
    a.temp.mkdir(parents=True)
    assert ab.Prozess("echo x>unter\\danach.txt", a.projekt, a.umgebung()).wait(20) != 0     # wieder gesperrt
    neu = nachher.pop(str(a.projekt / "vom_befehl.txt"))
    assert nachher == vorher
    # Was ein Befehl neu anlegt, trägt die Markierung selbst; auch die darf nicht übrig bleiben
    assert ";;;LW)" not in neu, neu
    assert ab._liste(a.daten) == []


def test_absturz_hinterlaesst_liste_und_aufraeumen_hilft(a):
    vorher = _rechte(a.projekt)
    code = (f"import os; from kern import abschottung as ab; ab.Abschottung({str(a.projekt)!r}, "
            f"daten={str(a.daten)!r}).einrichten(); os._exit(3)")
    assert subprocess.run([sys.executable, "-c", code], cwd=HIER.parent).returncode == 3
    assert ab._eigene_marke(ab._w().rechte(a.projekt)) == "LW"   # das bleibt nach einem Absturz zurück
    assert any(e["pfad"] == str(a.projekt) for e in ab._liste(a.daten))
    assert ab.aufraeumen(a.daten) == []
    assert _rechte(a.projekt) == vorher, "Rest"
    assert ab._liste(a.daten) == []


def test_beenden_trifft_den_ganzen_baum(a):
    psutil = pytest.importorskip("psutil")
    p = a.starten(_py("import subprocess,sys; k=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
                      "print(k.pid,flush=True)"))
    kind = int(p.stdout.readline())
    assert p.wait(timeout=20) == 0 and psutil.pid_exists(kind)   # Elternprozess weg, Kind lebt noch
    p.kill()
    for _ in range(50):
        if not psutil.pid_exists(kind):
            return
        time.sleep(0.1)
    raise AssertionError("Unterprozess läuft noch")


def test_server_und_eingabe(a):
    (a.projekt / "index.html").write_text("hallo")
    s = a.starten(_py("import http.server as h; s=h.HTTPServer(('127.0.0.1',0),h.SimpleHTTPRequestHandler);"
                      "print(s.server_port,flush=True); s.serve_forever()"))
    port = int(s.stdout.readline())
    assert urllib.request.urlopen(f"http://127.0.0.1:{port}/index.html", timeout=10).read() == b"hallo"
    assert s.poll() is None
    s.kill()
    assert s.wait(timeout=10) == 1
    p = a.starten(_py("print('gelesen', input())"), stdin=subprocess.PIPE)
    p.stdin.write(b"text\n")
    p.stdin.close()
    assert b"gelesen text" in p.stdout.read() and p.wait(timeout=10) == 0


def test_zu_allgemeiner_ordner_wird_abgelehnt(tmp_path):
    for p in (Path.home(), Path.home().parent, Path(Path.home().anchor)):
        with pytest.raises(ab.AbschottungFehler):
            ab.Abschottung(p, daten=tmp_path / "daten").einrichten()
    assert ab._liste(tmp_path / "daten") == []


# ---------- Messungen für docs/ABSCHOTTUNG.md ----------

def _zeigen(capsys, titel, text):
    with capsys.disabled():
        print(f"\n===== {titel} =====")
        for z in text.splitlines():
            if z.startswith("MESS"):
                print(z)


@messen
@pytest.mark.parametrize("teil", ["schreiben", "werkzeuge", "zeiten"])
def test_messung(capsys, teil):
    r = subprocess.run([sys.executable, "-X", "utf8", str(HIER / "abschottung_messen.py"), teil], capture_output=True,
                       cwd=HIER.parent)
    aus = r.stdout.decode("utf-8", "replace")
    _zeigen(capsys, "Benutzer des GitHub-Rechners: " + teil, aus)
    assert r.returncode == 0 and "ABBRUCH" not in aus, r.stderr.decode("utf-8", "replace")[-2000:]


@messen
@pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") != "true", reason="legt einen Benutzer an, nur auf GitHub")
@pytest.mark.parametrize("teil", ["schreiben", "werkzeuge"])
def test_messung_als_normaler_benutzer(capsys, teil):
    """Der GitHub-Rechner arbeitet als Administrator. Erst ein frischer Benutzer ohne solche Rechte zeigt,
    dass es wirklich ohne Administratorrechte geht (und mit leeren Zwischenspeichern)."""
    name, wort = "aicamess", "Aa1!" + secrets.token_hex(5)   # über 14 Zeichen fragt „net user“ nach
    ort = Path(os.environ["PUBLIC"]) / f"aica_i1_{teil}"
    shutil.rmtree(ort, ignore_errors=True)
    for d in ("kern", "tests"):
        shutil.copytree(HIER.parent / d, ort / d, ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["net", "user", name, wort, "/add"], check=True, capture_output=True)
    try:
        subprocess.run(["icacls", str(ort), "/grant", f"{name}:(OI)(CI)M"], check=True, capture_output=True)
        ps = (f"$c=New-Object pscredential('{name}',(ConvertTo-SecureString $env:AICA_WORT -AsPlainText -Force));"
              f"$env:AICA_WORT='';"
              f"$p=Start-Process -FilePath '{sys.executable}' -ArgumentList '-X','utf8','tests\\abschottung_messen.py',"
              f"'{teil}' -Credential $c -LoadUserProfile -WorkingDirectory '{ort}' -PassThru "
              f"-RedirectStandardOutput '{ort}\\aus.txt' -RedirectStandardError '{ort}\\fehler.txt';"
              # nicht -Wait: Das wartet auch auf übrig gebliebene Hintergrunddienste (.NET), also ewig
              "$null=$p.Handle; if(-not $p.WaitForExit(780000)){'Zeitlimit'; $p.Kill()}; exit $p.ExitCode")
        with open(ort / "ps.txt", "wb") as log:           # Datei statt Pipe: übrige Dienste halten eine Pipe offen
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], stdout=log, stderr=log, timeout=840,
                           env={**os.environ, "AICA_WORT": wort})
        aus = (ort / "aus.txt").read_text(encoding="utf-8", errors="replace") if (ort / "aus.txt").exists() else ""
        _zeigen(capsys, "Neuer Benutzer ohne Administratorrechte: " + teil, aus)
        fehler = (ort / "fehler.txt").read_text(errors="replace") if (ort / "fehler.txt").exists() else ""
        assert "MESS TEIL" in aus and "ABBRUCH" not in aus, ((ort / "ps.txt").read_text(errors="replace") + fehler)[-2500:]
        assert "Administrator: False" in aus
    finally:
        subprocess.run(["taskkill", "/F", "/FI", f"USERNAME eq {name}"], capture_output=True)
        subprocess.run(["net", "user", name, "/delete"], capture_output=True)
        shutil.rmtree(ort, ignore_errors=True)
