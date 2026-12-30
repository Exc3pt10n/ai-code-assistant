import json, os, sys, time, subprocess
from pathlib import Path
sys.path.insert(0, "/home/claude/ai-code-assistant/pruefung")
import schein
from klient import Klient, git, projekt, pruef, schluss
B = Path("/tmp/w/ssh/lauf"); B.mkdir(exist_ok=True)
URL = schein.start(11450)
P = projekt(B / "p", {"a.py": "x = 1\n", "gr oß'e.txt": "Hallo äöü\n", "leer.txt": "", ".env": "PASSWORT=abc123geheim\n"})
K = Klient(B, P, {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "permission_mode": "alles", "language": "de", "num_ctx": 16384, "ctx_auto": False, "beweis": False, "selftest": False, "task_branch": False, "plan_mode": "nie"}, port=8794)
folge = lambda *a: "Auf dem Server nachsehen: WERKZEUGE=" + json.dumps(a, ensure_ascii=False) + "ENDE"
def run(c, a="nein", **kw):
    r = K.auftrag(folge(["server_run", {"command": c, **kw}]), antworten=lambda e: a, zeit=90)
    return r
@pruef("Einrichten")
def _():
    print(K.api("/api/ssh/save", {"name": "mein pi", "host": "127.0.0.1", "port": 2222, "user": "aicatest"}))
    pub = K.api("/api/ssh/key", {})["schluessel"]
    n = "mein_pi"
    l = K.api("/api/ssh/look", {"name": n}, fehler_ok=True); print(l)
    print("vor Schlüssel:", K.api("/api/ssh/test", {"name": n}, fehler_ok=True))
    print("bestätigen:", K.api("/api/ssh/confirm", {"name": n, "fingerprint": l["fingerprint"]}))
    print("ohne authorized_keys:", K.api("/api/ssh/test", {"name": n}, fehler_ok=True))
    ak = Path("/home/aicatest/.ssh/authorized_keys"); ak.write_text(pub + "\n"); subprocess.run("chown -R aicatest /home/aicatest/.ssh; chmod 700 /home/aicatest/.ssh; chmod 600 /home/aicatest/.ssh/authorized_keys", shell=True)
    t = K.api("/api/ssh/test", {"name": n}); print(t); assert t["works"]
    return K.api("/api/ssh")
LESEN = ["uptime", "df -h", "free -m", "ps aux --sort=-%mem | head -5", "ls -la", "ls -la /var/log | tail -n 5", "cat /etc/os-release", "cat /etc/hostname", "tail -n 20 /var/log/dpkg.log", "grep -i error /var/log/dpkg.log | tail -5",
 "systemctl status ssh", "systemctl list-units --type=service --state=running", "journalctl -u ssh -n 20 --no-pager", "journalctl -p err -b --no-pager | tail -20", "docker ps -a", "docker logs --tail 50 web", "ip a", "ip route", "ss -tlnp", "find /var/log -name '*.log' -mtime -1", "find . -maxdepth 2 -type f",
 "cat /proc/cpuinfo | grep 'model name' | uniq -c", "uname -a && uptime", "du -sh /var/log/* 2>/dev/null | sort -h | tail", "which python3 node docker", "python3 --version", "cat /proc/meminfo | head -3", "echo hallo; whoami", "ls /etc/nginx/sites-enabled 2>/dev/null || echo kein", "cat /etc/passwd | cut -d: -f1", "wc -l /etc/passwd",
 "awk '{print $1}' /etc/passwd | sort | uniq -c | sort -rn | head -10", "cd /var/log && ls -lt | head", "head -c 100 /etc/fstab", "stat /etc/passwd", "date", "id", "lsblk", "top -b -n 1 | head -15", "crontab -l", "dpkg -l | grep openssh", "apt list --installed 2>/dev/null | head -3", "ls -d /home/*/", "ls *.txt", "iobroker status", "iobroker list instances",
 "ls -lh /opt", "docker compose ps", "cat /etc/ssh/sshd_config | grep -v '^#' | grep -v '^$'", "hostname -I", "cat /sys/class/thermal/thermal_zone0/temp", "systemctl --failed", "tail -100 /var/log/dpkg.log", "sudo systemctl status ssh", "grep -r foo /var/log", "journalctl --since '1 hour ago' --no-pager", "docker stats --no-stream", "docker inspect web", "cat ~/.bashrc", "ls -la ~", "nginx -t", "nginx -v", "node -v", "getent passwd aicatest", "lsof -i :80", "tail -n 50 /var/log/nginx/error.log", "zcat /var/log/syslog.2.gz | tail", "git -C /opt/x status", "git log --oneline -5", "test -f /etc/hosts && echo ja", "env", "printenv PATH", "history", "netstat -tulpn", "vcgencmd measure_temp", "pm2 list", "pm2 status", "certbot certificates", "ufw status", "last -n 5", "sort /etc/passwd", "cat /etc/hosts /etc/hostname", "ls -1 /opt/iobroker/node_modules | grep iobroker", "mysql --version", "df -h /", "du -sh .", "grep -c processor /proc/cpuinfo", "cat /var/log/syslog | grep -i 'fail' | wc -l"]
@pruef("Lesende Befehle")
def _():
    frei, frage = [], []
    for c in LESEN:
        r = run(c); (frage if r["fragen"] else frei).append(c)
    print("FRAGT:", *frage, sep="\n   "); return f"{len(frei)} frei"
@pruef("Ausgabe und Fehler")
def _():
    for c in ("cat /etc/hostname", "ls /gibtsnicht", "echo 'äöü ß'; ls /x", "cat gibtsnicht.txt || echo ersatz"):
        r = run(c); print(c, "->", r["text"][-400:].replace("\n", " | "), [e.get("summary") for e in r["ev"] if e["type"] == "step_end"])
@pruef("Ändern: ja und nein")
def _():
    r = run("mkdir neu && echo hallo > neu/a.txt"); assert r["fragen"] and not Path("/home/aicatest/neu").exists(); print(json.dumps(r["fragen"][0], ensure_ascii=False)[:600])
    r = run("mkdir neu && echo hallo > neu/a.txt", "ja"); assert Path("/home/aicatest/neu/a.txt").read_text() == "hallo\n"; print(r["text"][:300])
    r = run("exit 7", "ja"); print([e.get("summary") for e in r["ev"] if e["type"] == "step_end"])
    r = run("exit 255", "ja"); print(r["text"][:300], [e.get("summary") for e in r["ev"] if e["type"] == "step_end"])
    t = time.time(); r = run("sleep 30", "ja", timeout=5); print(round(time.time() - t, 1), r["text"][:400])
@pruef("Endlos")
def _(): return run("tail -f /var/log/dpkg.log")["text"][:300]
@pruef("Kopieren")
def _():
    ziel = Path("/home/aicatest")
    def cp(p, t, a="ja"): return K.auftrag(folge(["server_copy", {"path": p, "target": t}]), antworten=lambda e: a, zeit=60)
    for p, t, soll in (("a.py", "neu/", "neu/a.py"), ("gr oß'e.txt", "neu/x y'z.txt", "neu/x y'z.txt"), ("leer.txt", "~/leer.txt", "leer.txt"), ("a.py", "neu", "neu/a.py"), ("a.py", "", "a.py"), ("a.py", "fehlt/ordner/a.py", None), ("a.py", "/root/x", None), (".env", "neu/.env", "neu/.env")):
        r = cp(p, t); s = [e.get("summary") for e in r["ev"] if e["type"] == "step_end"]; print(p, "→", t, s, r["text"][-250:].replace("\n", " "), [ (f.get("ersetzt"), f.get("nach"), f.get("geheim")) for f in r["fragen"]])
        if soll: assert (ziel / soll).read_bytes() == (P / p).read_bytes(), soll
    subprocess.run("chmod 755 /home/aicatest/neu/a.py", shell=True); cp("a.py", "neu/a.py"); assert oct((ziel / "neu/a.py").stat().st_mode)[-3:] == "755"
    print(subprocess.run("ls -la /home/aicatest /home/aicatest/neu", shell=True, capture_output=True, text=True).stdout)
@pruef("Nur lesen")
def _():
    K.api("/api/settings", {"work_mode": "chat"}); r = run("rm -rf neu", "ja"); assert not r["fragen"] and Path("/home/aicatest/neu").exists(); print(r["text"][:300]); r = run("uptime"); print(r["text"][:200]); K.api("/api/settings", {"work_mode": "code"})
@pruef("Server weg / anderer Schlüssel")
def _():
    pid = int(Path("/tmp/w/ssh/sshd.pid").read_text()); os.kill(pid, 15); time.sleep(.5); r = run("uptime"); print(r["text"][:300])
    subprocess.run("ssh-keygen -q -t ed25519 -N '' -f hk2; sed 's#/hk$#/hk2#' sshd_config > c2; /usr/sbin/sshd -f /tmp/w/ssh/c2", shell=True, cwd="/tmp/w/ssh"); time.sleep(.5); r = run("uptime"); print(r["text"][:400])
    os.kill(int(Path("/tmp/w/ssh/sshd.pid").read_text()), 15); time.sleep(.5); subprocess.run("/usr/sbin/sshd -f /tmp/w/ssh/sshd_config", shell=True)
K.stoppen(); sys.stdout.flush(); os._exit(schluss())
