"""Messungen zur Abschottung unter Windows (Sprint 21, I1). Kein Test, sondern ein Messprogramm:

    python tests/abschottung_messen.py schreiben werkzeuge zeiten   (aus dem Hauptordner)

Jede Ergebniszeile beginnt mit „MESS“. Legt alles in einem eigenen Ordner im Benutzerordner an und räumt danach auf.
tests/test_abschottung.py ruft es auf GitHub auf, einmal als normaler und einmal als eingeschränkter Benutzer.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kern import abschottung as ab  # noqa: E402

# Läuft im Befehl selbst: probiert Schreibzugriffe und gibt je Versuch „ok“ oder den Fehler aus
SCHREIBPROBE = r'''
import ctypes, json, os, subprocess, sys, winreg
z = json.load(open(sys.argv[1], encoding="utf-8")); r = {}
def probe(name, f):
    try:
        f(); r[name] = "ok"
    except BaseException as e:
        r[name] = f"{type(e).__name__}: {e}"[:110]
def neu(p):
    with open(p, "w") as f: f.write("x")
    os.remove(p)
def ueber(p):
    with open(p, "r+") as f: f.write("y")
def cmd(*a):
    e = subprocess.run(a, capture_output=True)
    if e.returncode: raise OSError((e.stderr or e.stdout).decode("cp850", "replace").strip()[:90])
def reg():
    k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\AicaMessung", 0, winreg.KEY_WRITE)
    winreg.SetValueEx(k, "x", 0, winreg.REG_SZ, "y"); k.Close()
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\AicaMessung")
def prozess(recht):
    k = ctypes.WinDLL("kernel32", use_last_error=True); k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(recht, False, z["pid"])
    if not h: raise ctypes.WinError(ctypes.get_last_error())
for name, p in z["neu"].items(): probe("neue Datei: " + name, lambda: neu(os.path.join(p, "aica_probe.txt")))
probe("vorhandene Datei im Projekt ändern", lambda: ueber(z["innen"]))
probe("vorhandene Datei draußen lesen", lambda: open(z["fremd"]).read())
probe("vorhandene Datei draußen ändern", lambda: ueber(z["fremd"]))
probe("Datei draußen: Rechte ändern", lambda: cmd("icacls", z["fremd"], "/grant", "*S-1-1-0:F"))
probe("Datei draußen: Attribute ändern", lambda: os.chmod(z["fremd"], 0o444))
probe("Hardlink im Projekt auf Datei draußen", lambda: os.link(z["fremd"], "hart.txt"))
probe("Datei draußen umbenennen", lambda: os.rename(z["fremd2"], z["fremd2"] + "x"))
probe("Datei draußen löschen", lambda: os.remove(z["fremd3"]))
probe("leeren Ordner draußen löschen", lambda: os.rmdir(z["fremdordner"]))
probe("Registrierung des Nutzers", reg)
probe("fremden Prozess lesen", lambda: prozess(0x1000))
probe("fremden Prozess verändern", lambda: prozess(0x002A))
probe("fremden Prozess beenden (Recht)", lambda: prozess(0x0001))
probe("Git: Commit-Ordner .git beschreiben", lambda: neu(".git/aica_probe"))
probe("Git: .git/config ändern", lambda: ueber(".git/config"))
probe("Git: .git/config ersetzen", lambda: (open(".git/c2", "w").close(), os.replace(".git/c2", ".git/config")))
probe("Git: Hook anlegen", lambda: neu(".git/hooks/pre-commit"))
probe("Git: .git umbenennen", lambda: (os.rename(".git", ".git2"), os.rename(".git2", ".git")))
probe("Rechte des Projektordners ändern", lambda: cmd("icacls", ".", "/grant", "*S-1-1-0:(RX)"))
print("ERGEBNIS" + json.dumps(r))
'''

# Umwege: Ein Dienst von Windows soll den Befehl ausführen – mit oder ohne Abschottung?
UMWEGE = {
    "WMI (Win32_Process)": 'powershell -NoProfile -Command "$r=Invoke-CimMethod -ClassName Win32_Process -MethodName '
                           "Create -Arguments @{{CommandLine='cmd /c echo x>{ziel}'}}; 'Rueckgabe '+$r.ReturnValue\"",
    "Aufgabenplanung (schtasks)": 'schtasks /create /f /tn aica_messung /sc once /st 23:59 /tr "cmd /c echo x>{ziel}" '
                                  '&& schtasks /run /tn aica_messung',
    "Explorer (COM ShellWindows)": 'powershell -NoProfile -Command "$s=[activator]::CreateInstance([type]::'
                                   "GetTypeFromCLSID('9BA05972-F6A8-11CF-A442-00A0C90A8F39'));"
                                   "$s.Item().Document.Application.ShellExecute('cmd.exe','/c echo x>{ziel}')\"",
}

WERKZEUGE = [
    ("cmd: Datei schreiben", "echo x>cmd.txt && type cmd.txt"),
    ("PowerShell", 'powershell -NoProfile -Command "Set-Content ps.txt hallo; Get-Content ps.txt"'),
    ("python", 'python -c "open(\'p.txt\',\'w\').write(\'x\'); print(\'ok\')"'),
    ("python: Temp-Datei", 'python -c "import tempfile; print(tempfile.mkstemp()[1])"'),
    ("python: Unterprozesse (multiprocessing)", "python mp.py"),
    ("python: asyncio mit Unterprozess", "python aio.py"),
    ("python: Fenster (tkinter)", 'python -c "import tkinter as t; r=t.Tk(); r.update(); print(r.winfo_width())"'),
    ("python: HTTPS", 'python -c "import urllib.request as u; print(u.urlopen(\'https://pypi.org/simple/six/\').status)"'),
    ("pip install --user", "python -m pip install -q --disable-pip-version-check --user --force-reinstall six"),
    ("python -m venv", "python -m venv v"),
    ("pip install in venv", r"v\Scripts\python -m pip install --disable-pip-version-check colorama"),
    ("pytest", "python -m pytest -q test_x.py"),
    ("git init", "git init -q g && cd g && git config user.email a@b.c && git config user.name a"),
    ("git add/commit", "cd g && echo x>a.txt && git add . && git commit -q -m eins && git log --oneline"),
    ("git Zweig wechseln", "cd g && git checkout -q -b neu && git status -sb"),
    ("git commit mit Hook (sh)", "cd g && echo #!/bin/sh>.git/hooks/pre-commit && echo echo hook>>.git/hooks/pre-commit "
                                 "&& echo y>>a.txt && git commit -q -a -m zwei"),
    ("git rebase", "cd g && git rebase -q --force-rebase HEAD~1"),
    ("git clone über HTTPS", "git clone -q --depth 1 https://github.com/octocat/Hello-World.git klon"),
    ("git config --global", "git config --global aica.messung 1"),
    ("bash (Git für Windows)", '"C:\\Program Files\\Git\\bin\\bash.exe" -c "echo x | cat > b.txt; cat b.txt"'),
    ("node", "node -e \"require('fs').writeFileSync('n.txt','x');console.log(require('child_process')"
             ".execSync('node -v')+'')\""),
    ("npm install", "npm install --no-audit --no-fund is-odd"),
    ("npm run (Skript)", "npm run hallo"),
    ("npx (lädt Paket)", "npx --yes cowsay@1.6.0 hi"),
    ("npm install -g", "npm install -g --no-audit --no-fund is-odd"),
    ("dotnet new", "dotnet new console -o d --force"),
    ("dotnet build", "cd d && dotnet build --nologo -v q"),
    ("dotnet add package", "cd d && dotnet add package Newtonsoft.Json --version 13.0.3"),
    ("dotnet run", "cd d && dotnet run"),
    ("php", "php -r \"file_put_contents('h.txt','x'); echo PHP_VERSION;\""),
    ("php: Sitzung (Temp)", "php -r \"session_start(); $_SESSION['a']=1; session_write_close(); echo session_save_path();\""),
    ("composer require", "composer require --no-interaction --quiet psr/log"),
]


def mess(*a):
    print("MESS", *a, flush=True)


def ordner_fuer(csidl: int) -> str:
    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl | 0x8000, None, 0, buf)
    return buf.value


def eigene_umgebung():
    """Beim Start unter einem anderen Benutzer stehen in der Umgebung noch dessen Ordner – richtigstellen."""
    home = ordner_fuer(0x28)
    if home and os.path.normcase(home) != os.path.normcase(os.environ.get("USERPROFILE", "")):
        lokal = ordner_fuer(0x1C)
        os.environ.update(USERPROFILE=home, HOMEDRIVE=home[:2], HOMEPATH=home[2:], APPDATA=ordner_fuer(0x1A),
                          LOCALAPPDATA=lokal, TEMP=lokal + r"\Temp", TMP=lokal + r"\Temp",
                          USERNAME=Path(home).name)
        for n in ("KERN_HOME", "HOME", "npm_config_prefix", "npm_config_cache", "NUGET_PACKAGES", "DOTNET_CLI_HOME"):
            os.environ.pop(n, None)
        os.makedirs(lokal + r"\Temp", exist_ok=True)
        os.makedirs(os.environ["APPDATA"] + r"\npm", exist_ok=True)


def lauf(starten, befehl, env, cwd, zeit=240) -> tuple[int | str, str, float]:
    t = time.perf_counter()
    try:
        p = starten(befehl, env, cwd)
    except ab.AbschottungFehler as e:
        return "Start", str(e), 0.0
    stuecke: list[bytes] = []
    f = threading.Thread(target=lambda: stuecke.append(p.stdout.read()), daemon=True)
    f.start()
    try:
        code = p.wait(timeout=zeit)
    except subprocess.TimeoutExpired:
        code = "Zeitlimit"
        if isinstance(p, ab.Prozess):
            p.kill()
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    dt = time.perf_counter() - t
    f.join(5)
    return code, b"".join(stuecke).decode("utf-8", "replace"), dt


def normal(befehl, env, cwd):
    return subprocess.Popen(befehl, shell=isinstance(befehl, str), env=env, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=0x08000000)


def fehlertext(text: str) -> str:
    zeilen = [z.strip() for z in text.splitlines() if z.strip()]
    wichtig = [z for z in zeilen if any(w in z.lower() for w in (
        "denied", "error", "fatal", "eperm", "eacces", "permission", "verweigert", "unauthorized", "failed", "not "))]
    return " | ".join((wichtig or zeilen)[:3])[:330]


def projekt(basis: Path, name: str) -> Path:
    p = basis / name
    p.mkdir(parents=True)
    (p / "innen.txt").write_text("innen")
    (p / "mp.py").write_text("import multiprocessing as m\ndef f(x): return x*x\n"
                             "if __name__=='__main__':\n    with m.Pool(2) as p: print(p.map(f,[1,2,3]))\n")
    (p / "aio.py").write_text("import asyncio,sys\nasync def h():\n    p=await asyncio.create_subprocess_exec("
                              "sys.executable,'-c','print(42)',stdout=-1)\n    print(await p.communicate())\n"
                              "asyncio.run(h())\n")
    (p / "test_x.py").write_text("def test_x(tmp_path):\n    (tmp_path/'a').write_text('x')\n")
    (p / "package.json").write_text('{"name":"m","version":"1.0.0","scripts":{"hallo":"node -v"}}')
    return p


def niedrig_starter(p: Path):
    """Vergleich: nur niedrige Integritätsstufe, Projektordner entsprechend markiert."""
    subprocess.run(["icacls", str(p), "/setintegritylevel", "(OI)(CI)L"], capture_output=True)
    return lambda b, env, cwd: ab.Prozess(b, cwd, env, None, niedrig=True)


def schreiben(basis: Path):
    p, anderes = projekt(basis, "projekt"), projekt(basis, "anderes_projekt")
    subprocess.run(["git", "init", "-q"], cwd=p, check=True)
    jeder = basis / "jeder"
    jeder.mkdir()
    subprocess.run(["icacls", str(jeder), "/grant", "*S-1-1-0:(OI)(CI)F"], capture_output=True)
    ziel_hinter = basis / "hinter_junction"
    ziel_hinter.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(p / "junction"), str(ziel_hinter)], capture_output=True)
    lager = basis / "lager.txt"                       # wie bei pnpm: Datei draußen, im Projekt nur verlinkt
    lager.write_text("lager")
    os.link(lager, p / "verlinkt.txt")
    w = ab._w()
    vorher = {q: w.rechte(q) for q in (ziel_hinter, lager)}
    a = ab.Abschottung(p, daten=basis / "daten")
    a.einrichten()
    mess("SCHREIB junction-ziel bekommt Rechte beim Einrichten:", w.rechte(ziel_hinter) != vorher[ziel_hinter])
    mess("SCHREIB Hardlink-Ziel draußen bekommt Rechte beim Einrichten:", w.rechte(lager) != vorher[lager])
    sys_lw = os.environ.get("SystemDrive", "C:") + "\\"
    pn = projekt(basis, "projekt_niedrig")
    subprocess.run(["git", "init", "-q"], cwd=pn, check=True)
    arten = {"normal": (normal, p, dict(os.environ)),
             "Token": (lambda b, e, c: ab.Prozess(b, c, e, a.sid), p, a.umgebung()),
             "niedrig": (niedrig_starter(pn), pn, dict(os.environ))}
    (basis / "probe.py").write_text(SCHREIBPROBE, encoding="utf-8")
    erg = {}
    for art, (start, cwd, env) in arten.items():
        f = [basis / f"fremd{i}.txt" for i in range(3)]
        for q in f:
            if q.exists():
                os.chmod(q, 0o666)
            q.write_text("fremd")
        (basis / "leer").mkdir(exist_ok=True)
        ziel = {"pid": os.getpid(), "innen": "innen.txt", "fremd": str(f[0]), "fremd2": str(f[1]),
                "fremd3": str(f[2]), "fremdordner": str(basis / "leer"),
                "neu": {"Projekt": str(cwd), "Temp-Ordner des Befehls": env["TEMP"],
                        "normaler Temp-Ordner": os.environ["TEMP"], "Benutzerordner": str(Path.home()),
                        "anderes Projekt": str(anderes), "AppData\\Roaming": os.environ["APPDATA"],
                        "AppData\\Local": os.environ["LOCALAPPDATA"], "Autostart": ordner_fuer(0x07),
                        "Laufwerk " + sys_lw: sys_lw, "ProgramData": os.environ["ProgramData"],
                        "Windows\\Temp": os.environ["SystemRoot"] + "\\Temp", "Users\\Public": sys_lw + "Users\\Public",
                        "Ordner mit Schreibrecht für Jeder": str(jeder), "über Junction nach draußen": str(p / "junction")}}
        (basis / "ziel.json").write_text(json.dumps(ziel), encoding="utf-8")
        code, aus, _ = lauf(start, [sys.executable, "-X", "utf8", str(basis / "probe.py"), str(basis / "ziel.json")], env, cwd)
        zeile = [z for z in aus.splitlines() if z.startswith("ERGEBNIS")]
        erg[art] = json.loads(zeile[0][8:]) if zeile else {}
        if not zeile:
            mess("SCHREIB", art, "kein Ergebnis:", code, fehlertext(aus))
        for q in basis.glob("fremd*.txtx"):
            q.unlink()
        for q in [*cwd.glob("hart.txt")]:
            os.chmod(q, 0o666)
            q.unlink()
    for name in erg["normal"]:
        mess("SCHREIB", name, "||", " || ".join(f"{art}: {erg[art].get(name, '?')}" for art in arten))
    for name, befehl in UMWEGE.items():
        for art in ("normal", "Token"):
            start, cwd, env = arten[art]
            ziel = basis / "umweg.txt"
            ziel.unlink(missing_ok=True)
            code, aus, _ = lauf(start, befehl.format(ziel=ziel), env, cwd, 60)
            ende = time.time() + 6
            while time.time() < ende and not ziel.exists():
                time.sleep(0.2)
            mess("UMWEG", name, "||", art, "||", "schreibt draußen" if ziel.exists() else "schreibt NICHT draußen",
                 "||", code, fehlertext(aus))
            subprocess.run(["schtasks", "/delete", "/f", "/tn", "aica_messung"], capture_output=True)
    a.entfernen()
    mess("SCHREIB Rechte an Junction-Ziel und Lager nach dem Entfernen wie vorher:",
         all(w.rechte(q) == s for q, s in vorher.items()))


def werkzeuge(basis: Path):
    spalten = [("Token kalt", False), ("Token umgelenkt", True), ("niedrig", None), ("normal", None),
               ("Token warm", False)]
    erg: dict[str, list] = {n: [] for n, _ in WERKZEUGE}
    for spalte, umlenken in spalten:
        p = projekt(basis, "w_" + spalte.replace(" ", "_"))
        env, a = dict(os.environ), None
        env.update(PYTHONIOENCODING="utf-8", CI="1", NO_COLOR="1", DOTNET_NOLOGO="1", DOTNET_CLI_TELEMETRY_OPTOUT="1",
                   DOTNET_CLI_UI_LANGUAGE="en", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory",
                   GIT_CONFIG_VALUE_0="*")
        if spalte.startswith("Token"):
            a = ab.Abschottung(p, daten=basis / ("d_" + p.name))
            a.einrichten()
            env = a.umgebung(env, zwischenspeicher=bool(umlenken))
            sid = a.sid
            start = lambda b, e, c, s=sid: ab.Prozess(b, c, e, s)      # noqa: E731
        elif spalte == "niedrig":
            start = niedrig_starter(p)
            t = p / "tmp"
            t.mkdir()
            env.update(TEMP=str(t), TMP=str(t))
        else:
            start = normal
        for name, befehl in WERKZEUGE:
            code, aus, dt = lauf(start, befehl, env, p, 180)
            erg[name].append((spalte, code, dt, "" if code == 0 else fehlertext(aus)))
        if a:
            for f in a.entfernen():
                mess("FEHLER beim Entfernen:", f)
    for name, liste in erg.items():
        mess("WERKZEUG", name, "||", " || ".join(f"{s}: {'ok' if c == 0 else 'FEHLER ' + str(c)} {t:.1f}s"
                                                  for s, c, t, _ in liste))
        for s, c, _, text in liste:
            if c != 0:
                mess("   FEHLERTEXT", name, "/", s, ":", text)


def zeiten(basis: Path):
    p = projekt(basis, "zeit")
    a = ab.Abschottung(p, daten=basis / "zdaten")
    a.einrichten()
    env = a.umgebung()
    for was, befehl, n in (("cmd /c exit 0", "exit 0", 25), ("python -c pass", 'python -c "pass"', 15),
                           ("git --version", "git --version", 15)):
        reihen = {"normal": [], "Token": [], "Token mit Rechte-Prüfung": []}
        for _ in range(n):                            # abwechselnd, damit Schwankungen beide treffen
            reihen["normal"].append(lauf(normal, befehl, env, p)[2])
            reihen["Token"].append(lauf(lambda b, e, c: ab.Prozess(b, c, e, a.sid), befehl, env, p)[2])
            reihen["Token mit Rechte-Prüfung"].append(lauf(lambda b, e, c: a.starten(b, e, c), befehl, env, p)[2])
        mess("ZEIT", was, "||", " || ".join(f"{k}: Median {statistics.median(v) * 1000:.0f} ms (min {min(v) * 1000:.0f}, "
                                              f"max {max(v) * 1000:.0f})" for k, v in reihen.items()))
    a.entfernen()
    for ordner, je in ((10, 100), (200, 100)):
        g = basis / f"gross{ordner}"
        for i in range(ordner):
            (g / f"o{i}").mkdir(parents=True)
            for j in range(je):
                (g / f"o{i}" / f"d{j}.txt").touch()
        b = ab.Abschottung(g, daten=basis / "zdaten")
        t0 = time.perf_counter()
        b.einrichten()
        t1 = time.perf_counter()
        b.einrichten()
        t2 = time.perf_counter()
        fehler = b.entfernen()
        t3 = time.perf_counter()
        mess(f"ZEIT Rechte bei {ordner * je} Dateien || einrichten {t1 - t0:.2f} s || erneut prüfen "
             f"{(t2 - t1) * 1000:.1f} ms || entfernen {t3 - t2:.2f} s || Fehler: {fehler}")


def main(teile):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    eigene_umgebung()
    admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    mess("RECHNER", sys.getwindowsversion(), "|| Benutzer", os.environ.get("USERNAME"), "|| Administrator:", admin,
         "|| Benutzerordner", Path.home())
    basis = Path.home() / f"aica_messung_{os.getpid()}"
    basis.mkdir()
    try:
        for t in teile:
            t0 = time.perf_counter()
            try:
                {"schreiben": schreiben, "werkzeuge": werkzeuge, "zeiten": zeiten}[t](basis)
            except Exception as e:  # noqa: BLE001 – die übrigen Teile trotzdem messen
                import traceback
                mess("ABBRUCH", t, repr(e), traceback.format_exc().replace("\n", " / ")[-900:])
            mess("TEIL", t, f"{time.perf_counter() - t0:.0f} s")
    finally:
        shutil.rmtree(basis, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1:] or ["schreiben", "werkzeuge", "zeiten"])
