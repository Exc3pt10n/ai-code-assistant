"""Alle Dateien im Datenordner beschädigt oder mit falscher Form: Startet die App, antworten die Seiten, bleiben die Dateien erhalten?"""
import json, os, shutil, subprocess, sys, time, urllib.request, urllib.error, re
from pathlib import Path
B = Path("/tmp/w/kaputt" + sys.argv[1]); shutil.rmtree(B, ignore_errors=True); H = B / "home"; H.mkdir(parents=True); P = B / "p"; P.mkdir()
subprocess.run("git init -q -b main; echo x=1 > a.py; git add .; git -c user.name=T -c user.email=t@e.de commit -qm x", shell=True, cwd=P)
art = {"0": '{"a": [', "1": "[]", "2": "null", "3": '[null, 5, "x", {"name": null}, {"name": "a", "host": 5, "url": 7, "id": 3}]', "4": '{"a": null, "jobs": [null], "pull_requests": [null, 5], "pages": 5, "x": {"pages": 3}}', "5": "\x00\xff\xfe"}[sys.argv[1]]
NAMEN = "ssh_server websites zugaenge datenbanken datenbank mcp mcp_server mcp_servers geplant nachrichten pr_beobachtung freigaben befehle letzter_verlauf skills plugins hooks kosten modellprofile profile eichung notizen".split()
NAMEN += sorted({m for p in Path("kern").rglob("*.py") for m in re.findall(r'data_dir\(\) / "([\w-]+)\.json"', p.read_text())})
for n in set(NAMEN): (H / f"{n}.json").write_bytes(art.encode("latin-1"))
(H / "messungen.jsonl").write_text(art + "\n")
port = 8900 + int(sys.argv[1]); log = open(B / "log", "w+")
p = subprocess.Popen([sys.executable, "-m", "kern", "--headless", "--port", str(port), "--project", str(P)], env={**os.environ, "KERN_HOME": str(H)}, stdout=log, stderr=log)
for _ in range(100):
    time.sleep(.1); t = (B / "log").read_text()
    if "token=" in t or p.poll() is not None: break
if p.poll() is not None: print("START SCHEITERT", t[-1500:]); sys.exit()
tok = re.search(r"token=(\S+)", t)[1]
def api(w, b=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{w}", json.dumps(b).encode() if b is not None else None, {"Content-Type": "application/json", "Cookie": "kern_token=" + tok, "X-Token": tok, "X-Kern-Token": tok, "Authorization": "Bearer " + tok})
    try: return urllib.request.urlopen(r, timeout=20).status, b""
    except urllib.error.HTTPError as e: return e.code, e.read()[:200].decode("utf-8", "replace")
time.sleep(1.5)
wege = sorted(set(re.findall(r'u\.path == "(/api/[\w/-]+)"', Path("kern/server.py").read_text())) - {"/api/events"})
print("Art", sys.argv[1], len(wege), "Seiten", [(w, r) for w in wege if (r := api(w))[0] not in (200, 400, 404)][:12])
for w, b in (("/api/ssh/save", {"name": "n", "host": "10.0.0.1", "user": "u"}), ("/api/logins/save", {"name": "n", "type": "basic", "url": "http://127.0.0.1:9", "user": "u", "password": "geheim12345"}), ("/api/db/save", {"name": "n", "type": "sqlite", "database": "x.db"}),
             ("/api/mcp/save", {"name": "n", "command": "true"}), ("/api/website/done", {}), ("/api/new_chat", {})):
    print("  ", w, api(w, b))
p.terminate(); p.wait(20)
lf = H / "logs" / "app.log"; tx = lf.read_text() if lf.exists() else ""
print("   Fehler im Protokoll:", tx.count("Traceback"), "\n".join(sorted(set(re.findall(r"^\w*(?:Error|Exception).*", tx, re.M)))[:8]))
print("   weg:", [n for n in sorted(set(NAMEN)) if not any(q.name.startswith(n + ".") and art.encode("latin-1") in q.read_bytes() for q in H.iterdir() if q.is_file())])
