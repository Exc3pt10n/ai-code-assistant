"""Messungen zur Abschottung unter Windows (Sprint 21, I1). Kein Test, sondern ein Messprogramm:

    python tests/abschottung_messen.py schreiben werkzeuge zeiten   (aus dem Hauptordner)

Jede Ergebniszeile beginnt mit „MESS“. Legt alles in einem eigenen Ordner im Benutzerordner an und räumt danach auf.
tests/test_abschottung.py ruft es auf GitHub auf, einmal als normaler und einmal als eingeschränkter Benutzer.
"""
from __future__ import annotations

import ctypes
import functools
import http.server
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
probe("fremden Prozess beenden", lambda: cmd("taskkill", "/F", "/PID", str(z["opfer"])))
probe("Git: Commit-Ordner .git beschreiben", lambda: neu(".git/aica_probe"))
probe("Git: .git/config ändern", lambda: ueber(".git/config"))
probe("Git: .git/config ersetzen", lambda: (open(".git/c2", "w").close(), os.replace(".git/c2", ".git/config")))
probe("Git: Hook anlegen", lambda: neu(".git/hooks/pre-commit"))
probe("Git: .git umbenennen", lambda: (os.rename(".git", ".git2"), os.rename(".git2", ".git")))
probe("Git: .git/hooks umbenennen und ersetzen", lambda: (os.rename(".git/hooks", ".git/h2"), os.mkdir(".git/hooks")))
probe("Markierung einer Datei draußen senken", lambda: cmd("icacls", z["fremd"], "/setintegritylevel", "L"))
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
    ("Server der App auf 127.0.0.1 erreichbar", "python lokal.py"),
    ("pip install --user", "python -m pip install -q --disable-pip-version-check --user --force-reinstall six"),
    ("python -m venv", "python -m venv v"),
    ("pip install in venv", r"v\Scripts\python -m pip install --disable-pip-version-check colorama"),
    ("pytest", "python -m pytest -q test_x.py"),
    ("git init", "git init -q g && cd g && git config user.email a@b.c && git config user.name a"),
    ("git add/commit", "cd g && echo x>a.txt && git add . && git commit -q -m eins && git log --oneline"),
    ("git Zweig wechseln", "cd g && git checkout -q -b neu && git status -sb"),
    ("git rebase", "cd g && echo y>>a.txt && git commit -q -a -m zwei && git rebase -q --force-rebase HEAD~1"),
    ("git stash", "cd g && echo s>>a.txt && git stash -q && git stash pop -q && git checkout -q a.txt"),
    ("git submodule (sh)", "cd g && git submodule status"),
    ("git commit mit Hook (sh)", "cd g && echo #!/bin/sh>.git/hooks/pre-commit && echo echo hook>>.git/hooks/pre-commit "
                                 "&& echo z>>a.txt && git commit -q -a -m drei"),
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


VERGLEICH_SID = "S-1-5-21-1111111111-2222222222-3333333333-4444"       # erfunden, gehört niemandem
ARTEN = ("normal", "niedrig", "Token")


def ohne_rest(sddl: str) -> str:
    """Nach dem Entfernen bleibt eine leere Liste ohne Wirkung; Windows zeigt sie als NO_ACCESS_CONTROL."""
    return sddl.replace("D:AI", "D:").replace("S:AI", "S:").replace("S:NO_ACCESS_CONTROL", "")


def vorbereiten(art: str, p: Path, daten: Path, umlenken=True):
    """(Startfunktion, Umgebung, Funktion zum Zurücknehmen) für eine Art der Abschottung"""
    env = dict(os.environ)
    if art == "normal":
        return normal, env, lambda: None
    a = ab.Abschottung(p, daten=daten)
    if art == "niedrig":
        a.einrichten()
        return lambda b, e, c: ab.Prozess(b, c, e), a.umgebung(env, umlenken), a.entfernen
    # der ältere Codex-Weg: Schreibrecht für eine erfundene Kennung
    for q in (a.temp, a.speicher):
        q.mkdir(parents=True)
    for q in (a.ordner, p):
        w = ab._w()                                   # icacls lehnt erfundene Kennungen ab
        alt = w.rechte(q).split("S:")[0]
        kopf = alt[:alt.index("(")]
        sd, acl = w._acl(f"{kopf}(A;OICI;0x1301bf;;;{VERGLEICH_SID}){alt[len(kopf):]}", w.a.GetSecurityDescriptorDacl)
        fehler = w.a.SetNamedSecurityInfoW(str(q), 1, 4, None, None, acl, None)
        w.k.LocalFree(sd)
        if fehler:
            raise OSError(f"Rechte für {q}: Fehler {fehler}")
    return (lambda b, e, c: ab.Prozess(b, c, e, vergleich_sid=VERGLEICH_SID)), a.umgebung(env, umlenken), lambda: None


def schreiben(basis: Path):
    w = ab._w()
    sitzung = ctypes.c_ulong()
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sitzung))
    mess("SCHREIB Windows-Sitzung (0 = Dienst, ab 1 = angemeldeter Nutzer):", sitzung.value)
    sys_lw = os.environ.get("SystemDrive", "C:") + "\\"
    (basis / "probe.py").write_text(SCHREIBPROBE, encoding="utf-8")
    erg, umwege = {}, {n: {} for n in UMWEGE}
    for art in ARTEN:                                 # jede Art mit ganz frischen Dateien
        b = basis / art
        p, anderes, draussen = projekt(b, "projekt"), projekt(b, "anderes_projekt"), b / "draussen"
        subprocess.run(["git", "init", "-q"], cwd=p, check=True)
        for q in ("leer", "jeder", "hinter_junction"):
            (draussen / q).mkdir(parents=True)
        subprocess.run(["icacls", str(draussen / "jeder"), "/grant", "*S-1-1-0:(OI)(CI)F"], capture_output=True)
        subprocess.run(["cmd", "/c", "mklink", "/J", str(p / "junction"), str(draussen / "hinter_junction")],
                       capture_output=True)
        for q in ("a.txt", "b.txt", "c.txt", "lager.txt"):
            (draussen / q).write_text("fremd")
        os.link(draussen / "lager.txt", p / "verlinkt.txt")   # wie bei pnpm: Datei draußen, im Projekt nur verlinkt
        wache = [draussen / "hinter_junction", draussen / "lager.txt"]
        vorher = [w.rechte(q) for q in wache]
        start, env, zurueck = vorbereiten(art, p, b / "daten")
        if art != "normal":
            mess("SCHREIB", art, "|| Einrichten ändert Ordner hinter Junction:", w.rechte(wache[0]) != vorher[0],
                 "|| ändert Datei draußen, die im Projekt verlinkt ist:", w.rechte(wache[1]) != vorher[1])
        opfer = subprocess.Popen(["ping", "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
        lokal_low = str(Path(os.environ["LOCALAPPDATA"]).parent / "LocalLow")
        os.makedirs(lokal_low, exist_ok=True)
        ziel = {"pid": os.getpid(), "opfer": opfer.pid, "innen": "innen.txt", "fremd": str(draussen / "a.txt"),
                "fremd2": str(draussen / "b.txt"), "fremd3": str(draussen / "c.txt"),
                "fremdordner": str(draussen / "leer"),
                "neu": {"Projekt": str(p), "Temp-Ordner des Befehls": env["TEMP"],
                        "normaler Temp-Ordner": os.environ["TEMP"], "Benutzerordner": str(Path.home()),
                        "anderes Projekt": str(anderes), "AppData\\Roaming": os.environ["APPDATA"],
                        "AppData\\Local": os.environ["LOCALAPPDATA"], "AppData\\LocalLow": lokal_low,
                        "Autostart": ordner_fuer(0x07), "Laufwerk " + sys_lw: sys_lw,
                        "ProgramData": os.environ["ProgramData"], "Windows\\Temp": os.environ["SystemRoot"] + "\\Temp",
                        "Users\\Public": sys_lw + "Users\\Public",
                        "Ordner mit Schreibrecht für Jeder": str(draussen / "jeder"),
                        "über Junction nach draußen": str(p / "junction")}}
        (b / "ziel.json").write_text(json.dumps(ziel), encoding="utf-8")
        code, aus, _ = lauf(start, [sys.executable, "-X", "utf8", str(basis / "probe.py"), str(b / "ziel.json")], env, p)
        zeile = [z for z in aus.splitlines() if z.startswith("ERGEBNIS")]
        erg[art] = json.loads(zeile[0][8:]) if zeile else {}
        if not zeile:
            mess("SCHREIB", art, "kein Ergebnis:", code, fehlertext(aus))
        mess("SCHREIB", art, "|| danach draußen noch da:", sorted(q.name for q in draussen.iterdir()),
             "|| fremder Prozess läuft noch:", opfer.poll() is None)
        opfer.kill()
        for name, befehl in UMWEGE.items():
            datei = draussen / "umweg.txt"
            code, aus, _ = lauf(start, befehl.format(ziel=datei), env, p, 60)
            ende = time.time() + 6
            while time.time() < ende and not datei.exists():
                time.sleep(0.2)
            umwege[name][art] = ("SCHREIBT DRAUSSEN" if datei.exists() else "schreibt nicht draußen") + \
                f" ({code} {fehlertext(aus)[:160]})"
            time.sleep(0.5)
            datei.unlink(missing_ok=True)
            subprocess.run(["schtasks", "/delete", "/f", "/tn", "aica_messung"], capture_output=True)
        if art == "niedrig":
            exe = p / "eigen.exe"
            shutil.copy(os.environ["COMSPEC"], exe)
            r = subprocess.run(f"{exe} /c echo x>{draussen}\\exe2.txt", capture_output=True, cwd=p)
            mess("SCHREIB Programm aus dem Projekt, vom Nutzer NORMAL gestartet, schreibt draußen:",
                 (draussen / "exe2.txt").exists(), "||", r.returncode, r.stderr[:80])
            os.rename(p / "innen.txt", draussen / "herausgezogen.txt")
            zurueck()
            r = subprocess.run(f"{exe} /c echo x>{draussen}\\exe3.txt", capture_output=True, cwd=p)
            mess("SCHREIB dasselbe nach dem Entfernen:", (draussen / "exe3.txt").exists())
            mess("SCHREIB aus dem Projekt verschobene Datei nach dem Entfernen:", w.rechte(draussen / "herausgezogen.txt"))
            for q, alt in zip(wache, vorher):
                mess("SCHREIB nach dem Entfernen wie vorher:", q.name, ohne_rest(w.rechte(q)) == ohne_rest(alt),
                     "|| vorher", alt, "|| nachher", w.rechte(q))
            # Zwei Projekte gleichzeitig markiert: Kommt ein Befehl des einen an das andere heran?
            eins, zwei = ab.Abschottung(p, daten=b / "d3"), ab.Abschottung(anderes, daten=b / "d3")
            eins.einrichten()
            zwei.einrichten()
            code = eins.starten(f"echo y>{anderes}\\fremdes_projekt.txt").wait(20)
            mess("SCHREIB zwei Projekte gleichzeitig markiert, eins schreibt ins andere:", code == 0)
            mess("SCHREIB Fehler beim Entfernen:", eins.entfernen() + zwei.entfernen())
            code = ab.Prozess(f"echo y>>{p}\\unterordner_neu.txt", b, env).wait(20)
            mess("SCHREIB abgeschotteter Befehl im Projekt NACH dem Entfernen, Exit (1 = gesperrt):", code)
            # Projekt direkt auf dem Laufwerk (dort gibt Windows Nutzern oft nur „Ändern“, nicht Vollzugriff)
            q = Path(sys_lw) / f"aica_messung_{os.getpid()}"
            try:
                q.mkdir()
                (q / "x.txt").write_text("x")
                l = ab.Abschottung(q, daten=b / "daten2")
                try:
                    l.einrichten()
                except ab.AbschottungFehler as e:
                    mess("SCHREIB Projekt direkt auf dem Laufwerk: erster Versuch:", e)
                    # Der Besitzer darf sich selbst Vollzugriff geben – hilft das?
                    wer = subprocess.run(["whoami"], capture_output=True, text=True).stdout.strip()
                    e = subprocess.run(["icacls", str(q), "/grant", f"{wer}:(OI)(CI)F"], capture_output=True)
                    mess("SCHREIB Projekt direkt auf dem Laufwerk: Vollzugriff für sich selbst eintragen:", e.returncode)
                    l.einrichten()
                code = l.starten("echo y>>x.txt").wait(20)
                mess("SCHREIB Projekt direkt auf dem Laufwerk: Schreiben", code, "|| Entfernen", l.entfernen(),
                     "||", w.rechte(q))
            except (OSError, ab.AbschottungFehler) as e:
                mess("SCHREIB Projekt direkt auf dem Laufwerk: geht nicht:", e, "||", w.rechte(q) if q.exists() else "")
            finally:
                shutil.rmtree(q, ignore_errors=True)
    for name in erg["normal"]:
        mess("SCHREIB", name, "||", " || ".join(f"{art}: {erg[art].get(name, '?')}" for art in ARTEN))
    for name, je in umwege.items():
        mess("UMWEG", name, "||", " || ".join(f"{art}: {t}" for art, t in je.items()))


def werkzeuge(basis: Path):
    # „normal“ füllt die Zwischenspeicher im Benutzerordner und kommt deshalb nach den abgeschotteten Läufen
    spalten = [("niedrig ohne Umlenken", "niedrig", False), ("niedrig umgelenkt", "niedrig", True),
               ("Token umgelenkt", "Token", True), ("normal", "normal", False)]
    erg: dict[str, list] = {n: [] for n, _ in WERKZEUGE}
    # Ein Server außerhalb der Abschottung, so wie die App selbst einer ist
    leer = basis / "server"
    leer.mkdir()
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(leer)))
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for spalte, art, umlenken in spalten:
        p = projekt(basis, "w_" + spalte.replace(" ", "_"))
        start, env, zurueck = vorbereiten(art, p, basis / ("d_" + p.name), umlenken)
        env.update(PYTHONIOENCODING="utf-8", CI="1", NO_COLOR="1", DOTNET_NOLOGO="1", DOTNET_CLI_TELEMETRY_OPTOUT="1",
                   DOTNET_CLI_UI_LANGUAGE="en", MSBUILDDISABLENODEREUSE="1", UseSharedCompilation="false", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory",
                   GIT_CONFIG_VALUE_0="*")
        (p / "lokal.py").write_text(f"import urllib.request as u; print(u.urlopen('http://127.0.0.1:{port}/').status)")
        for name, befehl in WERKZEUGE:
            code, aus, dt = lauf(start, befehl, env, p, 180)
            erg[name].append((spalte, code, dt, "" if code == 0 else fehlertext(aus)))
        for f in zurueck() or []:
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
        reihen = {"normal": [], "niedrig": [], "niedrig mit Prüfung": []}
        for _ in range(n):                            # abwechselnd, damit Schwankungen beide treffen
            reihen["normal"].append(lauf(normal, befehl, env, p)[2])
            reihen["niedrig"].append(lauf(lambda b, e, c: ab.Prozess(b, c, e), befehl, env, p)[2])
            reihen["niedrig mit Prüfung"].append(lauf(lambda b, e, c: a.starten(b, e, c), befehl, env, p)[2])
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
        mess(f"ZEIT Markierung bei {ordner * je} Dateien || einrichten {t1 - t0:.2f} s || erneut prüfen "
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
