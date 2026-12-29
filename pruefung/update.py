"""Windows: alte Version installieren, benutzen, aus der App aktualisieren, dann den neuen Installer darüber."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
import schein
from klient import Klient, projekt, pruef, schluss, Fehler
from dateien import LADEN
ALT, NEU, VERSION = sys.argv[1:4]
B = Path(os.environ["RUNNER_TEMP"]) / "upd"; B.mkdir(); DIR = B / "Programm mit Leer"; PY = DIR / "python/python.exe"
URL = schein.start(); P = projekt(B / "laden", LADEN)
def setup(exe): 
    r = subprocess.run([exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={DIR}"]); assert r.returncode == 0, r.returncode
setup(ALT)
K = Klient(B, P, {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "permission_mode": "alles", "language": "de"}, befehl=[str(PY), "-m", "kern"], cwd=DIR)
@pruef("Alte Version läuft, Unterhaltung und Einstellungen anlegen")
def _():
    K.api("/api/settings", {"ui_zoom": 1.1, "command_timeout": 77}); K.auftrag("Sag hallo Alt"); return K.api("/api/state")["version"]
@pruef("Update aus der App (veröffentlichte Version)")
def _():
    vor = K.api("/api/state")["version"]; K.api("/api/update/check", {}); ende = time.time() + 400; u = {}
    while time.time() < ende:
        u = K.api("/api/state").get("update") or {}
        if u.get("status") == "available": K.api("/api/update/install", {})
        if u.get("status") == "installer":
            print("Installationsprogramm noetig:", u, flush=True); K.api("/api/update/installer", {})
            t = time.time(); K.p.wait(300); print("App beendet nach", round(time.time() - t), "s", flush=True)
            init = DIR / "kern/__init__.py"; ende = time.time() + 240
            while time.time() < ende and (f'"{vor}"' in init.read_text("utf-8") if init.exists() else True): time.sleep(1)
            time.sleep(25)
            lauf = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ? {$_.CommandLine -match 'Programm mit Leer|Setup-0'} | % {$_.ProcessId.ToString() + ' ' + $_.CommandLine}"], capture_output=True, text=True).stdout
            print("Laeuft danach:", lauf, flush=True); assert "kern" in lauf, "App startet nach dem Installer nicht neu"
            subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ? {$_.CommandLine -match 'Programm mit Leer'} | % {Stop-Process -Id $_.ProcessId -Force}"]); time.sleep(3)
            reste = [x.name for x in DIR.iterdir()]; print("Ordner:", reste, flush=True); assert not [x for x in reste if x.endswith(".alt")], reste
            K.starten(); s = K.api("/api/state"); assert s["version"] != vor, s["version"]
            fehlt = subprocess.run([str(PY), "-c", "from kern import updater; print(updater.fehlt())"], cwd=DIR, capture_output=True, text=True).stdout; assert fehlt.strip() == "[]", fehlt
            return vor + " -> " + s["version"] + " per Installer"
        if u.get("status") in ("installed", "error", "current", "no_access"): break
        time.sleep(2)
    assert u.get("status") == "installed", u; K.stoppen(); K.starten(); s = K.api("/api/state"); assert s["version"] != vor and s["whats_new"], s["version"]; return vor + " → " + s["version"]
def heil():
    s = K.api("/api/state"); assert any("Sag hallo Alt" in x["title"] for x in s["sessions"]), s["sessions"]; assert s["settings"]["command_timeout"] == 77 and s["settings"]["ui_zoom"] == 1.1, s["settings"]; return s["version"]
pruef("Nach dem Update ist alles noch da")(heil)
K.stoppen(); time.sleep(2)
@pruef("Neuer Installer darüber")
def _():
    setup(NEU); K.starten(); v = heil(); assert v == VERSION, v; r = K.auftrag("Benenne `rabatt` in `nachlass` um"); assert "ohne Modell" in r["text"], r["text"]; return v
@pruef("Update-Prüfung mit abgelaufenem Schlüssel")
def _():
    K.api("/api/settings", {"github_token": "x-probe-abgelaufen"}, fehler_ok=True); K.stoppen(); d = json.loads((K.home / "settings.json").read_text("utf-8")); d["github_token"] = "x-probe-abgelaufen"; (K.home / "settings.json").write_text(json.dumps(d), "utf-8"); K.starten()
    K.api("/api/update/check", {}); ende = time.time() + 40; u = {}
    while time.time() < ende and u.get("status") not in ("current", "error", "no_access"): time.sleep(1); u = K.api("/api/state").get("update") or {}
    assert u.get("status") == "current", u
K.stoppen(); time.sleep(2)
@pruef("Fenster geht auf")
def _():
    exe = DIR / "python/AI Code Assistant.exe"; p = subprocess.Popen([str(exe), "-m", "kern"], cwd=DIR, env={**os.environ, "KERN_HOME": str(K.home)}); titel = ""
    for _i in range(40):
        time.sleep(1); titel = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process | ? {$_.MainWindowTitle -match 'Code Assistant'} | % {$_.ProcessName + ': ' + $_.MainWindowTitle}"], capture_output=True, text=True).stdout.strip()
        if titel: break
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True); assert titel; return titel
@pruef("Deinstallieren lässt die Daten stehen")
def _():
    time.sleep(3); subprocess.run([str(DIR / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"]); time.sleep(5); assert not (DIR / "kern").exists() and (K.home / "settings.json").exists() and list((K.home / "sitzungen").iterdir())
sys.stdout.flush(); os._exit(schluss())
