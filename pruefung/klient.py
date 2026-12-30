"""Bedient AICA über dieselbe Schnittstelle wie die Oberfläche. Nur für den Volltest, gehört nicht zur App."""
import json, os, queue, re, shutil, subprocess, sys, threading, time, traceback, urllib.error, urllib.request
from pathlib import Path


class Fehler(Exception):
    pass


class Klient:
    def __init__(self, basis: Path, projekt: Path, einst: dict, befehl=None, port=8790, cwd=None):
        self.home, self.port = basis / "home", port
        self.home.mkdir(parents=True, exist_ok=True)
        f = self.home / "settings.json"
        alt = json.loads(f.read_text("utf-8")) if f.exists() else {}
        f.write_text(json.dumps({**alt, **einst}), "utf-8")
        self.befehl = (befehl or [sys.executable, "-m", "kern"]) + ["--headless", "--port", str(port), "--project", str(projekt)]
        self.cwd = str(cwd or Path(__file__).resolve().parent.parent)
        self.basis, self.projekt = basis, projekt
        self.starten()

    def starten(self):
        self.log = self.basis / f"app-{int(time.time() * 1000)}.log"
        self.p = subprocess.Popen(self.befehl, cwd=self.cwd, stdout=open(self.log, "w"), stderr=subprocess.STDOUT,
                                  env={**os.environ, "KERN_HOME": str(self.home), "PYTHONUTF8": "1"})
        ende = time.time() + 90
        while time.time() < ende:
            m = re.search(r"http://127\.0\.0\.1:\d+/\S*token=(\S+)", self.log.read_text("utf-8", "replace"))
            if m:
                self.token = m[1]
                break
            if self.p.poll() is not None:
                raise Fehler("App beendet: " + self.log.read_text("utf-8", "replace")[-1500:])
            time.sleep(.2)
        else:
            raise Fehler("App startet nicht: " + self.log.read_text("utf-8", "replace")[-1500:])
        self.ev, self.q = [], queue.Queue()
        threading.Thread(target=self._lesen, args=(self.p,), daemon=True).start()
        ende = time.time() + 60
        while time.time() < ende:
            s = self.api("/api/state")
            if s["project"] and s["project"]["indexed"] and not s["project"]["indexing"]:
                return
            time.sleep(.2)
        raise Fehler("Projekt wird nicht fertig eingelesen")

    def stoppen(self):
        self.p.terminate()
        try:
            self.p.wait(20)
        except subprocess.TimeoutExpired:
            self.p.kill()

    def _lesen(self, p):
        while p.poll() is None:
            try:
                r = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/events?replay=0&token={self.token}", timeout=60)
                for z in r:
                    if z.startswith(b"data: "):
                        e = json.loads(z[6:])
                        self.ev.append(e)
                        self.q.put(e)
            except Exception:
                time.sleep(.3)

    def api(self, pfad, body=None, fehler_ok=False, zeit=120):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{pfad}", data=None if body is None else json.dumps(body).encode(),
                                   headers={"X-Kern-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=zeit) as x:
                return json.loads(x.read() or b"{}")
        except urllib.error.HTTPError as e:
            t = e.read().decode("utf-8", "replace")
            if fehler_ok:
                try:
                    return json.loads(t)
                except ValueError:
                    return {"ok": False, "error": t}
            raise Fehler(f"{pfad}: {e.code} {t[:400]}") from None

    def auftrag(self, text, antworten=None, zeit=60, anhang=()):
        """→ dict mit antwort, fragen, ereignisse. antworten: Funktion(Ereignis) → Antwort, sonst „ja“."""
        while not self.q.empty():
            self.q.get()
        r = self.api("/api/chat", {"text": text, "attachments": list(anhang)})
        if r.get("need_access"):
            raise Fehler("Die App verlangt mehr Rechte")
        return self.warten(antworten, zeit)

    def warten(self, antworten=None, zeit=60):
        ev, fragen, ende, t0 = [], [], time.time() + zeit, time.time()
        while time.time() < ende:
            try:
                e = self.q.get(timeout=1)
            except queue.Empty:
                continue
            ev.append(e)
            if e["type"] == "permission":
                a = (antworten(e) if antworten else None) or ("ja" if e.get("kind") != "question" else json.dumps(["1"]))
                fragen.append({**e, "gegeben": a})
                self.api("/api/permission", {"id": e["id"], "answer": a}, fehler_ok=True)
            if e["type"] == "turn_end":
                break
        else:
            self.api("/api/stop", {})
            while time.time() < ende + 60:
                try:
                    e = self.q.get(timeout=1)
                except queue.Empty:
                    continue
                ev.append(e)
                if e["type"] == "turn_end":
                    break
            return self._form(ev, fragen, t0) | {"zeitlimit": True}
        for _ in range(100):
            if not self.api("/api/state")["busy"]:
                break
            time.sleep(.1)
        return self._form(ev, fragen, t0)

    @staticmethod
    def _form(ev, fragen, t0):
        fertig, jetzt = [], ""
        for e in ev:
            if e["type"] == "text":
                jetzt += e.get("delta") or ""
            elif e["type"] == "text_replace":
                jetzt = e.get("text") or ""
            elif e["type"] == "text_end":
                fertig, jetzt = [*fertig, jetzt], ""
        return {"ev": ev, "fragen": fragen, "sek": round(time.time() - t0, 1), "zeitlimit": False,
                "text": "\n".join(x for x in [*fertig, jetzt] if x.strip()),
                "hinweise": [e.get("text", "") for e in ev if e["type"] == "notice"],
                "schritte": [(e.get("tool"), e.get("label")) for e in ev if e["type"] == "step_start"],
                "ende": next((e for e in ev[::-1] if e["type"] == "turn_end"), {})}


def git(ordner, *a):
    return subprocess.run(["git", *a], cwd=ordner, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def projekt(ordner: Path, dateien: dict) -> Path:
    shutil.rmtree(ordner, ignore_errors=True)
    for rel, t in dateien.items():
        (ordner / rel).parent.mkdir(parents=True, exist_ok=True)
        (ordner / rel).write_text(t, "utf-8", newline="\n")
    for a in (["init", "-q", "-b", "main"], ["config", "user.name", "T"], ["config", "user.email", "t@example.com"],
              ["config", "core.autocrlf", "false"], ["add", "."], ["commit", "-qm", "Start"]):
        subprocess.run(["git", *a], cwd=ordner, check=True, capture_output=True)
    return ordner


ERG = []


def pruef(name):
    def deko(f):
        t = time.time()
        if not re.search(os.environ.get('NUR', ''), name):
            return f
        try:
            r = f()
            ERG.append((name, True, str(r or "")))
        except Exception as e:
            ERG.append((name, False, f"{type(e).__name__}: {e}"))
            if not isinstance(e, (AssertionError, Fehler)):
                traceback.print_exc()
        n, ok, t2 = ERG[-1]
        print(f"{'OK  ' if ok else 'ROT '} {n} [{time.time() - t:.1f}s] {t2[:1500]}", flush=True)
        return f
    return deko


def schluss():
    rot = [n for n, ok, _ in ERG if not ok]
    print(f"\nGESAMT {len(ERG)} Prüfungen, rot: {rot}", flush=True)
    return 1 if rot else 0
