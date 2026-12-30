"""Abläufe mit echtem Modell: python pruefung/echt.py TEIL MODELL ZEIT_JE_AUFTRAG"""
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]; sys.stdout.reconfigure(encoding="utf-8")
from klient import Klient, git, projekt, pruef, schluss, Fehler
from dateien import LADEN
TEIL, MODELL, ZEIT = sys.argv[1], sys.argv[2], float(sys.argv[3])
B = Path(tempfile.mkdtemp()).resolve()
P = projekt(B / "laden", LADEN)
EINST = {"model": MODELL, "ollama_url": "http://127.0.0.1:11434", "auto_update": False, "work_mode": "code", "permission_mode": "alles",
         "language": "de", "num_ctx": 16384, "ctx_auto": False, "task_branch": False}
if os.environ.get("GH_LESEN"):
    EINST["github_token"] = os.environ["GH_LESEN"]
def _durchreichen():
    """Echtes GitHub, nur /user ist nachgestellt: Der Schlüssel eines Laufs gehört keinem Nutzer und darf das nicht fragen."""
    import http.server, urllib.request, urllib.error
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.path == "/user": code, kopf, b = 200, {"Content-Type": "application/json"}, b'{"login": "probe"}'
            else:
                r = urllib.request.Request("https://api.github.com" + self.path, headers={k: v for k, v in self.headers.items() if k.lower() in ("authorization", "accept", "user-agent", "if-none-match", "x-github-api-version")})
                try: x = urllib.request.urlopen(r, timeout=30)
                except urllib.error.HTTPError as e: x = e
                code, kopf, b = x.status if hasattr(x, "status") else x.code, x.headers, x.read()
            print("   GITHUB", code, self.path[:110], flush=True)
            self.send_response(code)
            for k in ("Content-Type", "ETag", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Link"):
                if kopf.get(k): self.send_header(k, kopf[k])
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}"
if TEIL in ("beobachten", "github"): EINST["update_api"] = _durchreichen()
K = Klient(B, P, EINST)
lies = lambda rel: (P / rel).read_text("utf-8")
def gruen():
    t = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=P, capture_output=True, text=True); assert t.returncode == 0, t.stdout[-900:]
def zeig(r):
    print("   DAUER", r["sek"], "ZEITLIMIT" if r["zeitlimit"] else "", "FEHLER " + str(r["ende"].get("error")) if r["ende"].get("error") else "")
    for s in r["schritte"]: print("   SCHRITT", s)
    for h in r["hinweise"]: print("   HINWEIS", h[:400])
    for f in r["fragen"]: print("   FRAGE", json.dumps({k: v for k, v in f.items() if k not in ("turn", "id", "type")}, ensure_ascii=False)[:500])
    print("   ANTWORT", r["text"][:2500]); print("   GIT", git(P, "status", "--short"), git(P, "diff")[:2500], flush=True)
    return r
def auftrag(t, **k):
    print(">>", t, flush=True); r = zeig(K.auftrag(t, zeit=ZEIT, **k)); assert not r["zeitlimit"], "an der Zeitgrenze abgebrochen, also nicht bestanden"; return r

if TEIL == "fehler":
    (P / "laden/preise.py").write_text(lies("laden/preise.py").replace(">= 100", "> 100"), "utf-8"); git(P, "commit", "-qam", "Fehler")
    @pruef("Fehler beheben, bis die Tests grün sind")
    def _(): auftrag("Der Test test_rabatt schlägt fehl. Finde die Ursache und behebe sie."); gruen(); assert ">= 100" in lies("laden/preise.py")
    @pruef("Nachfrage ändert nichts")
    def _():
        d = git(P, "diff"); r = auftrag("Warum war das falsch? Erkläre es kurz."); assert git(P, "diff") == d and r["text"].strip()
    @pruef("Auf Wunsch committen, Zeile mit Modell")
    def _():
        auftrag("Bitte committe die Änderung."); m = git(P, "log", "-1", "--format=%B"); assert MODELL in m and "> 100" not in git(P, "show", "HEAD:laden/preise.py").replace(">= 100", ""), m
if TEIL == "funktion":
    @pruef("Neue Funktion in zwei Dateien mit Test")
    def _():
        auftrag("Ergänze in laden/preise.py eine Funktion versand(netto), die 4.90 liefert und ab 50 Euro netto 0. Benutze sie in laden/lager.py in einer neuen Funktion versand_text(netto), die „frei“ oder den Betrag als Text liefert. Schreibe Tests dazu."); gruen()
        o = subprocess.run([sys.executable, "-c", "from laden.preise import versand; from laden.lager import versand_text; assert versand(49.99)==4.9 and versand(50)==0; assert 'frei' in versand_text(60).lower(); print(versand_text(10))"], cwd=P, capture_output=True, text=True); assert o.returncode == 0, o.stderr[-500:]
if TEIL == "werkzeuge":
    @pruef("Umbenennen, frei formuliert")
    def _():
        r = auftrag("Die Funktion rabatt in laden/preise.py soll künftig nachlass heißen. Stelle das im ganzen Projekt um, aber lass rabatt_text und die Texte in Ruhe."); gruen()
        assert "def nachlass(" in lies("laden/preise.py") and "rabatt_text" in lies("laden/lager.py") and "mit rabatt" in lies("laden/lager.py"); return "Werkzeug: " + str("rename_symbol" in [s[0] for s in r["schritte"]])
    git(P, "commit", "-qam", "um"); git(P, "clean", "-fdq")
    @pruef("Verschieben, frei formuliert")
    def _():
        r = auftrag("Die Funktion kisten passt besser zu laden/lager.py. Zieh sie bitte dorthin um und pass alles an, was sie benutzt."); gruen()
        assert "def kisten" in lies("laden/lager.py") and "def kisten" not in lies("laden/preise.py"); return "Werkzeug: " + str("move_symbol" in [s[0] for s in r["schritte"]])
if TEIL == "nachricht":
    @pruef("Nachricht schicken und dort bearbeiten")
    def _():
        auftrag("Welche Funktionen gibt es in laden/lager.py?"); ziel = K.api("/api/state")["session_id"]; titel = next(s["title"] for s in K.api("/api/state")["sessions"] if s["id"] == ziel)
        K.api("/api/session/rename", {"id": ziel, "title": "Lagertexte"}); K.api("/api/new_chat", {})
        r = auftrag("Schick der Unterhaltung Lagertexte diese Nachricht: rabatt_text soll statt „ohne“ künftig „ohne rabatt“ liefern."); K.api("/api/session/open", {"id": ziel})
        n = K.api("/api/state")["nachrichten"]; assert n, "keine Nachricht angekommen"; print("   POST", n); assert git(P, "status", "--short") == "", "schon geändert"
        auftrag("Bearbeite die Nachricht aus der anderen Unterhaltung."); assert "ohne rabatt" in lies("laden/lager.py"); gruen()
    @pruef("Nachricht, die das Modell selbst formuliert")
    def _():
        ziel = K.api("/api/state")["session_id"]; stand = git(P, "diff"); K.api("/api/new_chat", {})
        auftrag("Sieh nach, was `kisten` in laden/preise.py macht, und schick der Unterhaltung Lagertexte eine Zusammenfassung in einem Satz."); assert git(P, "diff") == stand, "Dateien geändert"
        K.api("/api/session/open", {"id": ziel}); n = K.api("/api/state")["nachrichten"]; assert n, "keine Nachricht angekommen"; return str(n)
if TEIL == "review":
    (P / "laden/preise.py").write_text(lies("laden/preise.py").replace("return math.ceil(menge / groesse)", "return menge // groesse"), "utf-8")
    @pruef("/review findet den eingebauten Fehler und ändert nichts")
    def _():
        d = git(P, "diff"); n = len(K.ev); r = auftrag("/review"); assert git(P, "diff") == d; alles = r["text"] + json.dumps(r["ev"], ensure_ascii=False); print("   EREIGNISSE", sorted({e["type"] for e in r["ev"]})); assert "kisten" in alles or "ceil" in alles or "aufrund" in alles.lower()
TEXT = "Ergänze in laden/preise.py eine Funktion netto(brutto_preis, satz=STEUER), die brutto umkehrt und auf zwei Stellen rundet, mit Test."
def protokoll():
    for f in sorted((K.home / "sitzungen").glob("*.json")):
        if f.name == "index.json": continue
        for e in json.loads(f.read_text("utf-8")).get("events", []): print("   EV", json.dumps(e, ensure_ascii=False)[:1200])
if TEIL == "direkt":
    @pruef("Derselbe Auftrag im Chat")
    def _():
        auftrag(TEXT); gruen(); assert "def netto(" in lies("laden/preise.py")
if TEIL == "nachtschicht":
    @pruef("Geplanter Auftrag auf eigenem Zweig")
    def _():
        i = K.api("/api/geplant/save", {"text": "Ergänze in laden/preise.py eine Funktion netto(brutto_preis, satz=STEUER), die brutto umkehrt und auf zwei Stellen rundet, mit Test.", "project": str(P), "mode": "zweig", "kind": "taeglich", "time": "03:00", "versuche": 1})["id"]
        K.api("/api/geplant/run", {"id": i}); ende = time.time() + ZEIT
        while time.time() < ende:
            a = K.api("/api/geplant"); j = next(x for v in a.values() if isinstance(v, list) for x in v if isinstance(x, dict) and x.get("id") == i)
            if j["last"] and not j["running"] and j["last"].get("status") != "läuft": break
            time.sleep(5)
        else:
            K.api("/api/geplant/stop", {}); w = time.time() + 180
            while time.time() < w and K.api("/api/geplant")["running"]: time.sleep(2)
            protokoll(); raise Fehler("Zeitlimit")
        protokoll()
        print("   ", json.dumps(j["last"], ensure_ascii=False)[:1500]); assert git(P, "status", "--short") == ""; b = j["last"]["branch"]; assert b, "kein Zweig"; print(git(P, "show", "--stat", "-p", b)[:3000])
        K.api("/api/geplant/uebernehmen", {"id": i}); gruen(); assert "def netto(" in lies("laden/preise.py")
if TEIL == "beobachten":
    @pruef("/watch am echten GitHub")
    def _():
        r = K.api("/api/beobachten/befehl", {"text": "/watch " + os.environ["PR_ADRESSE"]}, fehler_ok=True); print("   ", json.dumps(r, ensure_ascii=False)[:800]); assert r.get("ok"), r
        l = K.api("/api/beobachten")["liste"]; print("   ", json.dumps(l, ensure_ascii=False)[:1500]); assert l and not l[0].get("fehler")
        for _i in range(3):
            time.sleep(16); r = K.api("/api/beobachten/jetzt", {"id": l[0]["id"]}, fehler_ok=True); print("   jetzt", str(r)[:300])
        l = K.api("/api/beobachten")["liste"]; assert not l[0].get("fehler"), l; print("   MELDUNGEN", json.dumps([e for e in K.ev if e["type"] == "pr_meldung"], ensure_ascii=False)[:2500])
        r = K.api("/api/beobachten/befehl", {"text": "/watch stop"}, fehler_ok=True); print("   ", str(r)[:300])
    @pruef("/watch: Pull-Request gibt es nicht")
    def _():
        r = K.api("/api/beobachten/befehl", {"text": "/watch https://github.com/python/cpython/pull/999999999"}, fehler_ok=True); assert not r.get("ok"); return r.get("error")
if TEIL == "github":
    P = B / "klon"; subprocess.run(["git", "clone", "-q", "--depth", "30", os.environ["REPO"], str(P)], check=True); K.api("/api/project", {"path": str(P)}); time.sleep(6)
    @pruef("/issue ohne Nummer: Liste vom echten GitHub")
    def _(): r = auftrag("/issue"); assert not r["ende"].get("error") and "#" in r["text"]
    @pruef("/review mit Nummer am echten GitHub, ohne etwas zu ändern")
    def _():
        k = git(P, "rev-parse", "HEAD"); r = auftrag("/review " + os.environ["PR_NR"]); assert not r["ende"].get("error"), r["ende"]; assert git(P, "rev-parse", "HEAD") == k and not git(P, "status", "--short") and "#" + os.environ["PR_NR"] in r["text"]
    @pruef("/review mit falscher Nummer")
    def _(): r = auftrag("/review 99999999"); assert r["ende"].get("error") or "99999999" in r["text"]
    @pruef("Pull-Request genannt: wird zum Link")
    def _(): print(str([e for e in K.ev if "pr" in e["type"].lower()])[:800])
if TEIL == "datei":
    @pruef("Paket bauen und die Datei im Chat anbieten")
    def _():
        auftrag("Packe den Ordner laden in eine Datei laden.zip."); z = [x.relative_to(P).as_posix() for x in P.rglob("*.zip")]; assert z; r = auftrag("Kannst du mir die Datei hier anbieten?"); a = [e for e in r["ev"] if e["type"] == "angebot"]; assert a and a[0]["dateien"][0]["path"] in z, r["schritte"]
if TEIL in ("web", "wordpress", "iobroker", "precheck"):
    import zusammendaten as Z
    P = projekt(B / {"web": "web", "wordpress": "mein-plugin"}.get(TEIL, "ioBroker.probe"), {"web": Z.WEB, "wordpress": Z.WP}.get(TEIL, Z.IO))
    if TEIL in ("iobroker", "precheck"): git(P, "remote", "add", "origin", "https://github.com/ich-gibt-es-nicht-77/ioBroker.probe.git")
    K.api("/api/project", {"path": str(P)}); time.sleep(3)
if TEIL == "web":
    @pruef("Webseite: Bereich mit drei Karten, der sich anpasst")
    def _():
        r = auftrag("Ergänze unter der Überschrift einen Bereich mit drei Karten (Brot, Kuchen, Kaffee), jede mit Text und Preis. Auf dem Handy untereinander, am PC nebeneinander."); h = lies("index.html"); assert all(x in h for x in ("Brot", "Kuchen", "Kaffee"))
        import importlib; from kern.plugins.web import seiten, css; f = seiten.fehler(h), css.fehler(lies("stil.css")); assert not any(f), f
    @pruef("Webseite auf Handy, Tablet und PC ansehen")
    def _():
        d = git(P, "diff"); r = auftrag("Sieh dir die Seite auf Handy, Tablet und PC an und sag mir, ob alles passt."); assert git(P, "diff") == d; b = [e for e in r["ev"] if e["type"] == "page_view"]; assert len(b) >= 3, b
if TEIL == "wordpress":
    @pruef("WordPress: Einstellung mit Formular")
    def _():
        r = auftrag("Ergänze unter Einstellungen eine Seite, auf der man den Text der Begrüßung ändern kann. Der Shortcode soll diesen Text ausgeben."); h = lies("mein-plugin.php"); assert "add_options_page" in h or "add_menu_page" in h or "register_setting" in h
        assert subprocess.run(["php", "-l", "mein-plugin.php"], cwd=P, capture_output=True).returncode == 0
        from kern.plugins.wordpress import sicherheit; print("   UNSICHER", sicherheit.fehler(h))
if TEIL == "iobroker":
    @pruef("ioBroker: Datenpunkt ergänzen und Version erhöhen")
    def _():
        r = auftrag("Lege beim Start den Datenpunkt letzterStart (Text, nur lesbar) an und schreibe die aktuelle Zeit hinein. Erhöhe danach die Version um einen Patch mit einem Eintrag für die Neuerungen."); assert "letzterStart" in lies("main.js"); assert subprocess.run(["node", "--check", "main.js"], cwd=P).returncode == 0
        a, b = json.loads(lies("package.json")), json.loads(lies("io-package.json")); print("   VERSION", a["version"], b["common"]["version"], list(b["common"]["news"])); assert a["version"] == b["common"]["version"] == "0.1.1" and len(b["common"]["news"]["0.1.1"]) == 11
K.stoppen(); sys.stdout.flush(); os._exit(schluss())
