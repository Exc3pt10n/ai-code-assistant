"""Prüfläufe in echtem Docker über die laufende App: ioBroker und WordPress, Ablehnen, Stopp mittendrin, Bild, Kasten."""
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
import schein
from klient import Klient, git, projekt, pruef, schluss
from zusammendaten import WP, IO
B = Path(tempfile.mkdtemp()).resolve(); URL = schein.start(11435); NUR = os.environ.get("ART", "iobroker wordpress")
P = {"iobroker": projekt(B / "ioBroker.probe", IO), "wordpress": projekt(B / "mein-plugin", WP)}
K = Klient(B, P["iobroker"], {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "work_mode": "code", "permission_mode": "alles", "language": "de", "num_ctx": 16384, "ctx_auto": False, "beweis": False, "selftest": False, "task_branch": False, "plan_mode": "nie", "linux": True}, port=8793)
folge = lambda *a: "WERKZEUGE=" + json.dumps(a, ensure_ascii=False) + "ENDE"
def container(): return subprocess.run("docker ps -q", shell=True, capture_output=True, text=True).stdout.split()
@pruef("Linux einrichten über die App")
def _():
    r = K.api("/api/linux/install", {}, fehler_ok=True); ende = time.time() + 900
    while time.time() < ende and (K.api("/api/linux")["job"] or {}).get("running", True): time.sleep(3)
    K.api("/api/settings", {"linux": True}); d = K.api("/api/linux"); assert d["ready"], d; print(json.dumps(d, ensure_ascii=False)[:900]); return str(r)
for art, tool in (("iobroker", "iobroker_run"), ("wordpress", "wordpress_run")):
    if art not in NUR: continue
    def auf(art=art): K.api("/api/project", {"path": str(P[art])}); time.sleep(3)
    @pruef(art + ": Internet ablehnen")
    def _(tool=tool):
        auf(); r = K.auftrag("Teste es: " + folge([tool, {}]), zeit=200, antworten=lambda e: "nein"); assert r["fragen"] and not [e for e in r["ev"] if e["type"] == "page_view"], (r["text"][:900], r["schritte"]); return r["text"][:300]
    @pruef(art + ": Lauf mit Bild")
    def _(tool=tool, art=art):
        r = K.auftrag("Teste es: " + folge([tool, {}]), zeit=900); b = [e for e in r["ev"] if e["type"] == "page_view"]; print(r["text"][:2500]); assert b and not git(P[art], "status", "--short"), (r["sek"], r["schritte"]); return (r["sek"], b[0]["url"], [e.get("summary") for e in r["ev"] if e["type"] == "step_end"])
    @pruef(art + ": Stopp mittendrin räumt auf, danach geht es wieder")
    def _(tool=tool):
        threading.Timer(12, lambda: K.api("/api/stop", {})).start(); t = time.time(); r = K.auftrag("Teste es: " + folge([tool, {}]), zeit=300); d = time.time() - t; assert d < 40, d
        r2 = K.auftrag("Teste es: " + folge([tool, {}]), zeit=600); assert [e for e in r2["ev"] if e["type"] == "page_view"], r2["text"][:1500]; return (d, r["ende"].get("error"), r2["sek"])
K.stoppen(); time.sleep(6)
@pruef("Nach dem Beenden der App läuft kein Container weiter")
def _(): assert not container(), container()
sys.stdout.flush(); os._exit(schluss())
