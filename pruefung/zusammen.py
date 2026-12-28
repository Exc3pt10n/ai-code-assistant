"""Plugins und Zusammenspiel über die laufende App, ohne echtes Modell: python pruefung/zusammen.py [ORDNER]"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
import schein
from klient import Klient, git, projekt, pruef, schluss, Fehler
B = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()).resolve(); B.mkdir(parents=True, exist_ok=True)
PORT = int(os.environ.get("AICA_PORT", "8791")); URL = schein.start(int(os.environ.get("SCHEIN_PORT", "11435")))
from zusammendaten import SEITE, CSS, WP, IO, UI5, WEB
P = {"web": projekt(B / "web", {"index.html": SEITE, "stil.css": CSS}), "wordpress": projekt(B / "mein-plugin", WP), "iobroker": projekt(B / "ioBroker.probe", IO), "sap": projekt(B / "ui5", UI5),
     "py": projekt(B / "py", {"a.py": "x = 1\n"})}
EINST = {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "work_mode": "code", "permission_mode": "alles", "language": "de", "num_ctx": 16384, "ctx_auto": False, "beweis": False, "selftest": False, "task_branch": False, "plan_mode": "nie"}
K = Klient(B, P["web"], EINST, port=PORT)
def auf(n):
    K.api("/api/project", {"path": str(P[n])}); ende = time.time() + 30
    while time.time() < ende:
        s = K.api("/api/state")["project"]
        if s and s["path"] == str(P[n]) and s["indexed"] and not s["indexing"]: return P[n]
        time.sleep(.1)
    raise Fehler(str(K.api("/api/state")["project"]))
def zurueck(n): git(P[n], "checkout", "-q", "."); git(P[n], "clean", "-fdq")
def folge(*a): return "WERKZEUGE=" + json.dumps(a, ensure_ascii=False) + "ENDE"
def system(): m = schein.VOLL[-1]["messages"][0]; return m["content"] if m["role"] == "system" else ""
def werkzeuge(): return [t["function"]["name"] for t in schein.VOLL[-1].get("tools") or []]
def ergebnisse(): return [m["content"] for m in schein.VOLL[-1]["messages"] if m["role"] == "tool"]
def ersetze(rel, alt, neu): return ["read_file", {"path": rel}], ["edit_file", {"path": rel, "old_text": alt, "new_text": neu}]

@pruef("Welche Plugins wo mitarbeiten")
def _():
    out = {}
    for n in P:
        auf(n); K.auftrag("Sag hallo"); d = K.api("/api/plugins", {})
        out[n] = [[p["id"] for p in d["plugins"] if p["passt"]], len(system()), [w for w in werkzeuge() if w in ("view_page_sizes", "wordpress_run", "adapter_version", "adapter_check", "iobroker_run")], sum(len(json.dumps(t)) for t in schein.VOLL[-1]["tools"])]
    assert out["py"][0] == [] and "web" in out["web"][0] and "wordpress" in out["wordpress"][0] and "iobroker" in out["iobroker"][0] and "sap" in out["sap"][0], out
    return json.dumps(out)

@pruef("Web: Fehler nach einer Änderung")
def _():
    auf("web"); r = K.auftrag("Ändere die Farbe: " + folge(*ersetze("stil.css", "color: #222;", "colr: #222;\n  width: 20;"), *ersetze("index.html", "<p>Hallo</p>", '<p>Hallo <img src="fehlt.png"></p><a href="nix.html">x</a>')), zeit=90)
    t = json.dumps(schein.VOLL[-1]["messages"][-6:], ensure_ascii=False) + str(r["hinweise"]); assert "colr" in t and "fehlt.png" in t and "nix.html" in t, t[-3000:]; return str(r["hinweise"])
zurueck("web")

@pruef("Web: drei Breiten ansehen, Bilder in der Unterhaltung")
def _():
    auf("web"); r = K.auftrag("Sieh dir die Seite an: " + folge(["view_page_sizes", {"page": "index.html"}]), zeit=90)
    b = [e for e in r["ev"] if e["type"] == "page_view"]; assert [x["width"] for x in b] == [390, 820, 1280], (r["text"][:800], b)
    return json.dumps(b, ensure_ascii=False)[:400] + r["text"][:600]

@pruef("Web: abschalten wirkt in derselben Unterhaltung, anschalten auch")
def _():
    auf("web"); K.auftrag("Sag hallo"); a = len(system()); K.api("/api/plugins/switch", {"id": "web", "on": False}); r = K.auftrag("Ändere: " + folge(["view_page_sizes", {"page": "index.html"}], *ersetze("stil.css", "color: #222;", "colr: #222;")), zeit=60)
    b, w = len(system()), "view_page_sizes" in werkzeuge(); t = " ".join(ergebnisse()[-3:]); K.api("/api/plugins/switch", {"id": "web", "on": True}); K.auftrag("Sag hallo"); c = len(system())
    assert b < a == c and not w and not [e for e in r["ev"] if e["type"] == "page_view"], (a, b, c, w); return (a, b, c, t[:300], r["hinweise"])
zurueck("web")

@pruef("WordPress und Web zusammen: unsichere Ausgabe, falsche Eigenschaft, Version")
def _():
    auf("wordpress"); r = K.auftrag("Ändere: " + folge(*ersetze("mein-plugin.php", "\treturn '<p", "\techo $_GET['x'];\n\treturn '<p"), *ersetze("mein-plugin.php", "Version: 1.0.0", "Version: 1.1.0"), *ersetze("css/stil.css", "color: #222;", "colr: #222;")), zeit=90)
    t = json.dumps(schein.VOLL[-1]["messages"][-8:], ensure_ascii=False) + str(r["hinweise"]); assert "colr" in t and "1.1.0" in t and "WordPress" in t, t[-3000:]; return str(r["hinweise"]) + t[-1800:]
zurueck("wordpress")

@pruef("ioBroker: Version eintragen, rückgängig, wiederherstellen")
def _():
    auf("iobroker"); n = {s: "Neu " + s for s in "en de ru pt nl fr it es pl uk zh-cn".split()}
    r = K.auftrag("Erhöhe die Version: " + folge(["adapter_version", {"version": "patch", "news": n}]), zeit=90); st = git(P["iobroker"], "status", "--short")
    assert '"version": "0.1.1"' in (P["iobroker"] / "package.json").read_text("utf-8") and "0.1.1" in (P["iobroker"] / "README.md").read_text("utf-8"), r["text"][:800] + str(r["schritte"])
    T = [e for e in K.ev if e["type"] == "turn_start"][-1]["turn"]; K.api("/api/undo", {"turn": T}); assert not git(P["iobroker"], "status", "--short").strip()
    K.api("/api/undo/zurueck", {"turn": T}); assert git(P["iobroker"], "status", "--short") == st; return st + r["text"][:300]
zurueck("iobroker")

@pruef("/precheck und /submit ohne GitHub und mit falschen Angaben")
def _():
    auf("iobroker"); out = []
    for t in ("/submit", "/submit quatsch", "/precheck quatsch"):
        r = K.auftrag(t, zeit=60); out.append((t, r["text"][:300], r["ende"].get("error"), len(r["fragen"])))
    assert all(x[2] or x[1] for x in out), out; return json.dumps(out, ensure_ascii=False)

@pruef("/submit in fremdem Projekt, mit Plugin aus, in der Warteschlange")
def _():
    auf("py"); a = K.auftrag("/submit"); namen = [c["name"] for c in K.api("/api/befehle")["befehle"]] if False else None
    auf("iobroker"); K.api("/api/plugins/switch", {"id": "iobroker", "on": False}); b = K.auftrag("/submit"); K.api("/api/plugins/switch", {"id": "iobroker", "on": True})
    n = len(K.ev); K.api("/api/chat", {"text": "LANGSAM"}); time.sleep(.5); K.api("/api/queue/add", {"text": "/submit"}); ende = time.time() + 40
    while time.time() < ende and sum(e["type"] == "turn_end" for e in K.ev[n:]) < 2: time.sleep(.2)
    time.sleep(.5); c = [e for e in K.ev[n:] if e["type"] == "turn_end"][-1]; assert "GitHub" in str(c.get("error")), K.ev[n:]
    return json.dumps([a["text"][:200], b["text"][:200], c.get("error")], ensure_ascii=False)

@pruef("Ohne Oberfläche: /submit und Plugin-Werkzeuge")
def _():
    out = []
    for t in ("/submit", "Sag hallo"):
        r = subprocess.run([sys.executable, "-m", "kern", "-p", t, "--project", str(P["iobroker"]), "--format", "json"], cwd=K.cwd, env={**os.environ, "KERN_HOME": str(K.home), "PYTHONUTF8": "1"}, capture_output=True, text=True, encoding="utf-8", timeout=90)
        d = json.loads(r.stdout); out.append((t, r.returncode, d["status"], str(d.get("antwort"))[:200], str(d.get("fehler") or d.get("error"))[:200], [w for w in werkzeuge() if w.startswith("adapter")] if t != "/submit" else None))
    return json.dumps(out, ensure_ascii=False)

@pruef("SAP und Web: jede Prüfung meldet nur Eigenes")
def _():
    auf("sap"); r = K.auftrag("Ändere: " + folge(["write_file", {"path": "db/p.hdbprocedure", "content": "PROCEDURE \"p\" (IN a INTEGER)\nLANGUAGE SQLSCRIPT AS\nBEGIN\n  DECLARE x INTEGER;\n  x := :a + 1;\n  IF :x > 1 THEN\n    SELECT :y FROM DUMMY;\nEND;\n"}], *ersetze("webapp/css/style.css", "color: #222;", "colr: #222;")), zeit=90)
    t = str(r["hinweise"]) + json.dumps(schein.VOLL[-1]["messages"][-8:], ensure_ascii=False); assert "p.hdbprocedure:" in t and "colr" in t, t[-2500:]; return str(r["hinweise"])
zurueck("sap")

def hol(ev, nr=0, sicht=""):
    import urllib.request, urllib.error
    from urllib.parse import quote
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{K.port}/api/angebot?id={ev['id']}&nr={nr}&sicht={quote(sicht)}&token={K.token}"); return r.status, r.headers.get("Content-Disposition"), r.read()
    except urllib.error.HTTPError as e: return e.code, "", e.read()[:300]
def karte(): return [e for e in K.ev if e["type"] == "angebot"][-1]

@pruef("Datei anbieten: Umlaute, mehrere, neuer Stand, Neustart, andere Unterhaltung")
def _():
    auf("py"); (P["py"] / "Größe ä & b.txt").write_text("eins", "utf-8"); (P["py"] / "dist").mkdir(exist_ok=True); (P["py"] / "dist/p-1.0.0.tgz").write_bytes(b"x" * 3000000)
    r = K.auftrag("Gib mir die Datei: " + folge(["offer_file", {"paths": ["Größe ä & b.txt", "dist/p-1.0.0.tgz"]}])); ev = karte(); assert len(ev["dateien"]) == 2, r["text"]
    a = hol(ev); (P["py"] / "Größe ä & b.txt").write_text("zwei", "utf-8"); b, c = hol(ev), hol(ev, 1); assert a[0] == 200 and a[2] == b"eins" and b[2] == b"zwei" and len(c[2]) == 3000000, (a, b, c[:2])
    sid = K.api("/api/state")["session_id"]; K.stoppen(); K.starten(); auf("py"); K.api("/api/session/open", {"id": sid}); assert hol(ev)[2] == b"zwei", hol(ev)
    K.api("/api/new_chat", {}); ohne, mit = hol(ev), hol(ev, 0, sid); assert ohne[0] >= 400 and mit[2] == b"zwei", (ohne, mit)
    K.api("/api/session/open", {"id": sid}); (P["py"] / "Größe ä & b.txt").unlink(); d = K.api("/api/angebot/pruefen", {"id": ev["id"], "nr": 0}, fehler_ok=True); assert not d.get("ok") and "nicht mehr" in str(d), d
    assert hol(ev, 7)[0] >= 400 and hol(ev, "x")[0] >= 400; return a[1], d

@pruef("Datei anbieten: außerhalb, Ordner, .git, fehlt")
def _():
    out = []
    for x in ("../web/index.html", "/etc/hosts", ".git/config", "dist", "nix.txt", ""):
        r = K.auftrag("Gib mir die Datei: " + folge(["offer_file", {"paths": [x]}])); assert not [e for e in r["ev"] if e["type"] == "angebot"], x; out.append(r["text"][24:150])
    return out

@pruef("Datei anbieten: danach „Ab hier neu“ und Abzweig")
def _():
    (P["py"] / "b.txt").write_text("b"); K.api("/api/new_chat", {}); K.auftrag("Sag hallo"); K.auftrag("Gib mir die Datei: " + folge(["offer_file", {"paths": ["b.txt"]}])); ev = karte(); t = [e for e in K.ev if e["type"] == "turn_start"][-1]["turn"]
    K.api("/api/rewind", {"turn": t, "code": False, "chat": True, "files": []}); return hol(ev)[:1], (P["py"] / "b.txt").exists()

@pruef("Englisch: keine deutschen Reste")
def _():
    import re
    K.api("/api/settings", {"language": "en"}); out = []
    d = json.dumps(K.api("/api/plugins", {}), ensure_ascii=False); out += re.findall(r"[^\"]*\b(?:und|nicht|der|die|das|für|oder)\b[^\"]*", d)
    for n, t in (("iobroker", "/submit"), ("iobroker", "/precheck foo"), ("web", "Look at it: " + folge(["view_page_sizes", {"page": "index.html"}])), ("web", "Change it: " + folge(*ersetze("stil.css", "color: #222;", "colr: #222;"))), ("wordpress", "Change it: " + folge(*ersetze("mein-plugin.php", "\treturn '<p", "\techo $_GET['x'];\n\treturn '<p")))):
        auf(n); r = K.auftrag(t, zeit=90)
        for e in r["ev"]:
            for k in ("text", "label", "summary", "error", "title"):
                if isinstance(e.get(k), str) and e["type"] != "turn_start" and re.search(r"\b(und|nicht|der|die|das|für|oder|keine|Fehler)\b|[äöüß]", e[k]): out.append((n, e["type"], k, e[k][:200]))
    zurueck("web"); zurueck("wordpress"); K.api("/api/settings", {"language": "de"}); assert not out, out
K.stoppen(); sys.stdout.flush(); os._exit(schluss())
