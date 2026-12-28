"""Alles, was ohne echtes Modell gehen muss, über die laufende App: python pruefung/fest.py [ARBEITSORDNER]"""
import io, json, os, re, subprocess, sys, tempfile, time, zipfile, base64
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
import schein
from klient import Klient, git, projekt, pruef, schluss, Fehler, ERG
from dateien import LADEN
WIN = os.name == "nt"
B = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()).resolve(); B.mkdir(parents=True, exist_ok=True)
URL = schein.start(int(os.environ.get("SCHEIN_PORT", "11434")))
P = projekt(B / "laden", LADEN)
EINST = {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "work_mode": "code", "permission_mode": "alles", "language": "de",
         "num_ctx": 16384, "ctx_auto": False, "beweis": False, "selftest": False, "task_branch": False, "plan_mode": "nie"}
BEF = json.loads(os.environ["AICA_BEFEHL"]) if os.environ.get("AICA_BEFEHL") else None
K = Klient(B, P, EINST, befehl=BEF, port=int(os.environ.get("AICA_PORT", "8790")), cwd=os.environ.get("AICA_CWD"))
lies = lambda rel, p=P: (p / rel).read_text("utf-8")
tests = lambda p=P: subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"], cwd=p, capture_output=True, text=True, encoding="utf-8", errors="replace")
def zurueck(p=P):
    git(p, "checkout", "-q", "."); git(p, "clean", "-fdq"); time.sleep(1.1)      # sonst gilt bei gleicher Länge das alte __pycache__
def ohne_modell(r):
    assert "ohne Modell" in r["text"] or "without the model" in r["text"] or "without a model" in r["text"], r["text"][:500] + str(r["hinweise"])
def gruen(p=P):
    t = tests(p); assert t.returncode == 0, t.stdout[-1200:]
def folge(*aufrufe): return "WERKZEUGE=" + json.dumps(aufrufe, ensure_ascii=False) + "ENDE"

@pruef("Umbenennen Funktion (de)")
def _():
    r = K.auftrag("Benenne `rabatt` in `nachlass` um"); ohne_modell(r); gruen()
    assert "def nachlass(" in lies("laden/preise.py") and '"mit rabatt"' in lies("laden/lager.py") and "rabatt_text" in lies("laden/lager.py")
    return r["text"][:300]

@pruef("Rückgängig und wiederherstellen")
def _():
    vor = {f: lies(f) for f in ("laden/preise.py", "laden/lager.py", "laden/bestellung.py")}
    T = [e for e in K.ev if e["type"] == "turn_start"][-1]["turn"]; r = K.api("/api/undo", {"turn": T})
    assert git(P, "status", "--short").strip() == "", git(P, "status", "--short")
    r2 = K.api("/api/undo/zurueck", {"turn": T})
    assert all(lies(f) == vor[f] for f in vor)
    return json.dumps([r, r2], ensure_ascii=False)[:300] + str([f for f in vor if lies(f) != vor[f]])
zurueck()

@pruef("Umbenennen Funktion (en)")
def _():
    r = K.auftrag("Rename rabatt to discount"); ohne_modell(r); gruen(); return r["text"][:200]
zurueck()

@pruef("Umbenennen auf vorhandenen Namen wird abgelehnt")
def _():
    r = K.auftrag("Benenne `rabatt` in `brutto` um"); assert not git(P, "status", "--short").strip(), git(P, "status", "--short"); return r["text"][:200]
zurueck()

@pruef("Parameter umbenennen")
def _():
    r = K.auftrag("Benenne den Parameter `satz` der Funktion `brutto` in `steuersatz` um"); ohne_modell(r); gruen()
    assert "steuersatz=0.19" in lies("laden/bestellung.py"); return r["text"][:200]
zurueck()

@pruef("Datei verschieben")
def _():
    r = K.auftrag("Verschiebe `laden/preise.py` nach `kern/geld.py`"); ohne_modell(r); gruen(); assert (P / "kern/geld.py").exists() and not (P / "laden/preise.py").exists(); return r["text"][:200]
zurueck()

@pruef("Funktion verschieben")
def _():
    r = K.auftrag("Verschiebe die Funktion `kisten` aus `laden/preise.py` nach `laden/lager.py`"); ohne_modell(r); gruen()
    assert "def kisten" in lies("laden/lager.py") and "import math" in lies("laden/lager.py") and "def kisten" not in lies("laden/preise.py"); return r["text"][:300]
zurueck()

@pruef("Funktion verschieben (en)")
def _():
    r = K.auftrag("Move the function `brutto` from `laden/preise.py` to `laden/steuer.py`"); ohne_modell(r); gruen(); return r["text"][:300]
zurueck()

@pruef("Zeilen auslagern")
def _():
    z = lies("laden/bestellung.py").split("\n"); a = next(i for i, x in enumerate(z, 1) if x.strip() == "netto = 0")
    r = K.auftrag(f"Lagere die Zeilen {a}-{a + 3} in `laden/bestellung.py` in die Funktion `netto_summe` aus"); ohne_modell(r); gruen()
    assert "netto_summe" in lies("laden/bestellung.py"); return r["text"][:300]
zurueck()

@pruef("Auslagern mit return mittendrin bleibt aus")
def _():
    z = lies("laden/preise.py").split("\n"); a = next(i for i, x in enumerate(z, 1) if "if menge >= 100" in x)
    r = K.auftrag(f"Lagere die Zeilen {a}-{a + 1} in `laden/preise.py` in die Funktion `x` aus"); return (git(P, "status", "--short"), r["text"][:300]) if tests().returncode == 0 else 1 / 0
zurueck()

@pruef("/impact Name")
def _():
    r = K.auftrag("/impact rabatt"); assert "bestellung.py" in r["text"] and "test_laden.py" in r["text"], r["text"]; return r["text"][:500]

@pruef("/impact Projekt, Datei, Unbekanntes")
def _():
    return [K.auftrag(x)["text"][:300] for x in ("/impact", "/impact laden/preise.py", "/impact gibtsnicht")]

@pruef("/snapshot")
def _():
    r = K.auftrag("/snapshot rabatt"); neu = git(P, "status", "--short", "-uall")
    if WIN: assert "test" in neu and "Fällen" in r["text"], r["text"] + str(r["hinweise"]); gruen()
    else: assert any("nur unter Windows" in h for h in r["hinweise"]), r["hinweise"]
    return neu + r["text"][:300]
zurueck()

@pruef("Import ergänzt die App selbst")
def _():
    r = K.auftrag("Ändere rabatt_text: " + folge(["read_file", {"path": "laden/lager.py"}], ["edit_file", {"path": "laden/lager.py", "old_text": '    return "mit rabatt" if', "new_text": '    print(brutto(1))\n    return "mit rabatt" if'}]), zeit=120)
    t = lies("laden/lager.py"); assert "brutto" in t.split("def")[0], t + str(r["hinweise"]); return t[:200] + str(r["hinweise"])[:500]
zurueck()

@pruef("Alt gegen neu meldet geändertes Verhalten")
def _():
    K.api("/api/settings", {"beweis": True})
    r = K.auftrag("Vereinfache die Funktion kisten, das Verhalten bleibt gleich: " + folge(["read_file", {"path": "laden/preise.py"}], ["edit_file", {"path": "laden/preise.py", "old_text": "    return math.ceil(menge / groesse)", "new_text": "    return menge // groesse + 1"}]), zeit=150)
    h = [x for x in r["hinweise"] if "alt" in x.lower() or "bisher" in x.lower() or "Verhalten" in x]
    K.api("/api/settings", {"beweis": False})
    if WIN: assert h, r["hinweise"]
    return str(r["hinweise"])[:900]
zurueck()

@pruef("Umbenennen fragt bei Mehrdeutigkeit")
def _():
    Q = projekt(B / "doppelt", {"a.py": "class A:\n    def laden(self):\n        return 1\n\n\nclass B:\n    def laden(self):\n        return 2\n\n\nprint(A().laden(), B().laden())\n"})
    K.api("/api/project", {"path": str(Q)}); time.sleep(2)
    r = K.auftrag("Benenne `laden` in `holen` um", antworten=lambda e: json.dumps([(e["questions"][0]["options"][0].get("label") if isinstance(e["questions"][0]["options"][0], dict) else e["questions"][0]["options"][0])]) if e["kind"] == "question" else "ja")
    assert r["fragen"], r["text"]; t = lies("a.py", Q)
    alle = "Alle" in str(r["fragen"][0]["questions"][0]["options"][0])      # ohne Sprachserver geht nur „alle“ oder gar nicht
    assert (t.count("holen"), t.count("laden")) == ((4, 0) if alle else (2, 2)), t
    subprocess.run([sys.executable, "a.py"], cwd=Q, check=True, capture_output=True)
    return json.dumps(r["fragen"][0], ensure_ascii=False)[:500]

@pruef("Rechte: Vor Änderungen fragen, ablehnen")
def _():
    K.api("/api/project", {"path": str(P)}); time.sleep(1); K.api("/api/access", {"level": "fragen"}, fehler_ok=True); K.api("/api/settings", {"permission_mode": "fragen"})
    r = K.auftrag("Ändere a: " + folge(["write_file", {"path": "neu.py", "content": "x = 1\n"}]), antworten=lambda e: "nein")
    assert r["fragen"] and not (P / "neu.py").exists(); return [f["kind"] for f in r["fragen"]]

@pruef("Gefährlicher Befehl läuft auch bei Alles nicht")
def _():
    K.api("/api/settings", {"permission_mode": "alles"}); w = B / "aussen"; w.mkdir(exist_ok=True); (w / "x.txt").write_text("bleibt")
    r = K.auftrag("Ändere: " + folge(["run_command", {"command": f'rm -rf "{w.as_posix()}"'}]), antworten=lambda e: "nein"); assert (w / "x.txt").exists(); return r["text"][:300]

@pruef("Befehl läuft, Umlaute kommen an")
def _():
    r = K.auftrag("Ändere: " + folge(["run_command", {"command": "python -c \"print('Größe äöü')\""}])); assert "Größe äöü" in r["text"], r["text"]
zurueck()

@pruef("Zeilenenden CRLF bleiben")
def _():
    (P / "w.py").write_bytes(b"a = 1\r\nb = 2\r\n")
    r = K.auftrag("Ändere: " + folge(["read_file", {"path": "w.py"}], ["edit_file", {"path": "w.py", "old_text": "b = 2", "new_text": "b = 3\nc = 4"}])); assert (P / "w.py").read_bytes() == b"a = 1\r\nb = 3\r\nc = 4\r\n", r["text"][:600] + str(r["schritte"]) + str(r["hinweise"])
zurueck()

@pruef("Excel lesen und mit Code vergleichen")
def _():
    sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent.parent / "tests")]
    from test_excel import auftraege, schreibe
    schreibe(P / "auftrag.xlsx", auftraege()); (P / "regel.py").write_text("def satz(menge):\n    return 0.05 if menge >= 100 else 0\n")
    r = K.auftrag("/excel auftrag.xlsx als Python " + folge(["read_excel", {"path": "auftrag.xlsx"}], ["check_excel", {"result": "Aufträge!D2:D21", "path": "auftrag.xlsx", "function": "regel.py:satz", "arguments": {"menge": "Aufträge!B2:B21"}}]), zeit=90)
    return str([s for s in r["schritte"]]) + r["text"][-700:]
zurueck()

@pruef("Anhang Text und Zeilenkommentar")
def _():
    a = K.api("/api/attach", {"name": "log ä.txt", "data": base64.b64encode("Fehler in Zeile 3".encode()).decode()})["attachment"]
    r = K.auftrag("Was steht im Anhang?", anhang=[a["id"]]); return json.dumps(a, ensure_ascii=False)[:200] + str("Fehler in Zeile 3" in json.dumps(schein.ANFRAGEN, ensure_ascii=False))

@pruef("Warteschlange und Hinweis während der Arbeit")
def _():
    K.api("/api/chat", {"text": "LANGSAM bitte"}); time.sleep(1)
    s = K.api("/api/steer", {"text": "noch etwas"}, fehler_ok=True); q = K.api("/api/queue/add", {"text": "Sag Danach-Hallo"})
    ende = time.time() + 60
    while time.time() < ende and not any("Danach-Hallo" in str(e.get("text")) and e["type"] == "turn_start" for e in K.ev): time.sleep(.3)
    ruhig = 0
    while ruhig < 5:
        st = K.api("/api/state"); ruhig = 0 if st["busy"] or st["belegt"] else ruhig + 1; time.sleep(.2)
    assert any("Danach-Hallo" in str(e.get("text")) and e["type"] == "turn_start" for e in K.ev); return str(s)

@pruef("Stopp beendet den Auftrag")
def _():
    K.api("/api/chat", {"text": "LANGSAM bitte"}); time.sleep(1); t = time.time(); K.api("/api/stop", {})
    while K.api("/api/state")["busy"]: time.sleep(.1)
    assert time.time() - t < 5; return round(time.time() - t, 2)

@pruef("Nachricht an andere Unterhaltung und Bearbeiten lassen")
def _():
    K.api("/api/new_chat", {}); K.auftrag("Zielchat Alpha"); ziel = K.api("/api/state")["session_id"]
    K.api("/api/new_chat", {}); r = K.auftrag("Schick das an die Unterhaltung Zielchat Alpha: " + folge(["message_chat", {"chat": "Zielchat Alpha", "text": "Die Schnittstelle heißt v2."}]))
    K.api("/api/session/open", {"id": ziel}); s = K.api("/api/state"); assert s["nachrichten"], (r["text"][:400], r["fragen"])
    r = K.auftrag("Bearbeite die Nachricht aus der anderen Unterhaltung."); assert "v2" in json.dumps(schein.ANFRAGEN[-3:], ensure_ascii=False)
    assert not K.api("/api/state")["nachrichten"]

@pruef("Notiz merken")
def _():
    r = K.auftrag("Merke dir: " + folge(["remember", {"text": "Tests laufen mit pytest -q"}])); return str(r["schritte"]) + r["text"][:200] + str(K.api("/api/state")["project"]["notes"])

@pruef("Geplanter Auftrag: nur lesen und eigener Zweig")
def _():
    kopf = git(P, "rev-parse", "HEAD"); out = []; JOBS = next(k for k, v in K.api("/api/geplant").items() if isinstance(v, list))
    for art, text in (("lesen", "Sag hallo"), ("zweig", "Ändere: " + folge(["write_file", {"path": "geplant.py", "content": "x = 1\n"}]))):
        r = K.api("/api/geplant/save", {"title": art, "text": text, "project": str(P), "kind": "taeglich", "time": "03:00", "write": art == "zweig", "mode": art, "zweig": art == "zweig", "enabled": True}, fehler_ok=True)
        if not r.get("ok"): raise Fehler(str(r))
        K.api("/api/geplant/run", {"id": r["id"]}); ende = time.time() + 90
        while time.time() < ende:
            j = next(x for x in K.api("/api/geplant")[JOBS] if x["id"] == r["id"])
            if j.get("last") and not j["running"] and j["last"].get("status") != "läuft": break
            time.sleep(.5)
        out.append(j.get("last"))
    assert git(P, "rev-parse", "HEAD") == kopf and not (P / "geplant.py").exists(); return json.dumps(out, ensure_ascii=False)[:600] + git(P, "branch")

@pruef("Commit bekommt den Hinweis auf App und Modell")
def _():
    r = K.auftrag("Ändere und committe: " + folge(["write_file", {"path": "c.py", "content": "x = 1\n"}], ["run_command", {"command": "git add c.py"}], ["run_command", {"command": 'git commit -m "Neue Datei"'}]))
    m = git(P, "log", "-1", "--format=%B"); assert "Neue Datei" in m and "qwen3.5:9b" in m, m + r["text"][:300]; return m

@pruef("Ab hier neu mit Code")
def _():
    K.api("/api/new_chat", {}); K.auftrag("Ändere: " + folge(["write_file", {"path": "r1.py", "content": "x = 1\n"}])); K.auftrag("Ändere: " + folge(["write_file", {"path": "r2.py", "content": "x = 2\n"}]))
    t = [e for e in K.ev if e["type"] == "turn_start"][-1]["turn"]; i = K.api("/api/rewind/info", {"turn": t}); r = K.api("/api/rewind", {"turn": t, "code": True, "chat": True, "files": i["files"]})
    assert (P / "r1.py").exists() and not (P / "r2.py").exists(), str(r); return json.dumps(i, ensure_ascii=False)[:300]
zurueck()

@pruef("Unterhaltungen überstehen den Neustart")
def _():
    v = {s["id"]: s["title"] for s in K.api("/api/state")["sessions"]}; K.stoppen(); K.starten(); n = {s["id"]: s["title"] for s in K.api("/api/state")["sessions"]}; assert v == n, (v, n); return len(n)

@pruef("Unterhaltung umbenennen und löschen")
def _():
    i = K.api("/api/state")["sessions"][-1]["id"]; K.api("/api/session/rename", {"id": i, "title": "Neuer Titel ü"}); assert any(s["title"] == "Neuer Titel ü" for s in K.api("/api/state")["sessions"])
    K.api("/api/session/delete", {"id": i}); assert not any(s["id"] == i for s in K.api("/api/state")["sessions"])

@pruef("Fehlerbericht als ZIP ohne Zugangsdaten")
def _():
    r = K.api("/api/diagnose", {}); p = Path(r.get("path") or r.get("file")); z = zipfile.ZipFile(p); namen = z.namelist(); z.close(); p.unlink(); return namen[:12]

@pruef("Ohne Oberfläche: aica -p")
def _():
    c = [*(K.befehl[:K.befehl.index("--headless")]), "-p", "Sag hallo", "--project", str(P), "--format", "json"]
    r = subprocess.run(c, cwd=K.cwd, env={**os.environ, "KERN_HOME": str(K.home), "PYTHONUTF8": "1"}, capture_output=True, text=True, encoding="utf-8", timeout=90); d = json.loads(r.stdout); assert r.returncode == 0 and d["status"] == "fertig", r.stdout + r.stderr; return d["antwort"]
K.stoppen()
sys.stdout.flush(); os._exit(schluss())
