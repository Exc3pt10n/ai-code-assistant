"""Server per SSH: Liste, Fingerabdruck, was ohne Rückfrage läuft, Kopieren. Der zweite Teil läuft gegen einen echten sshd auf diesem Rechner."""
import getpass
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import guard, pakete, plugins, ssh, sshlesen, tools  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402

SCHLUESSEL = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMgzYBGOmkbVpqYjOCr8aUqMXzXQp6rNDHhhBMxsGdLw"


@pytest.fixture(autouse=True)
def daten(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "daten"))
    return tmp_path / "daten"


def kasten(tmp_path, antwort="nein", **werte):
    root = tmp_path / "projekt"
    root.mkdir(exist_ok=True)
    p = Project(str(root))
    p.refresh()
    st = settings(tmp_path)
    for k, v in werte.items():
        st.values[k] = v
    gefragt = []

    def ask(kind, detail):
        gefragt.append((kind, detail))
        return antwort
    return tools.Toolbox(p, st, ask, lambda: False), gefragt


def eintragen(**werte):
    e = {"name": "heim", "host": "127.0.0.1", "port": 22, "user": "pi", "key": "", "enabled": True, "hostkey": SCHLUESSEL, "system": "Linux", "shell": "bash", **werte}
    ssh.save([e])
    return e


# ---------------------------------------------------------------- Liste der lesenden Befehle
LIEST = """systemctl status nginx --no-pager
systemctl --no-pager status 'web*'
systemctl list-units --type=service --state=failed
journalctl -u nginx --since "1 hour ago" | grep -i error | tail -20
journalctl -b -1 -p err -n 100 --no-pager
df -h && free -m; uptime
tail -100 /var/log/nginx/*.log
cat /etc/os-release 2>/dev/null
cd /opt/app && ls -la node_modules | head -5
ps aux --sort=-%mem | head -10
ps -aux | grep node
docker ps -a --format '{{.Names}}: {{.Status}}'
docker logs --tail 50 web 2>&1 | grep -v "^#"
sed -n '10,20p' /etc/hosts
df -h | awk 'NR>1 {print $5}'
find /var/log -name '*.log' -mtime -1 -size +10M
grep -rn "ERROR" /var/log
ip addr show eth0
ss -tulpn
node -v; npm -v
echo '--- Platz ---'; df -h
top -b -n 1 | head -15
apt list --upgradable 2>/dev/null
crontab -l
journalctl -n 50 -u nginx
journalctl --lines 50 --boot -1
systemctl show --value -p ActiveState nginx
head -n -5 /etc/hosts
cat /etc/hosts | grep -v '^#' -
cd ~ && ls | head -5
sort /etc/hosts -k 2""".split("\n")

FRAGT = """rm -rf /tmp/x
systemctl restart nginx
systemctl -H anderer status
journalctl --vacuum-time=1d
sudo cat /var/log/syslog
cat /etc/shadow
cat /var/log/../../etc/shadow
cat /etc/shado?
cat /etc/*
cat ~/.ssh/id_ed25519
cat .env
cd /dev && cat watchdog
cat /dev/ttyUSB0
cat /proc/1/environ
grep -r password /etc
cat $(ls)
cat `ls`
echo "$HOME"
echo x > /tmp/a
echo ok 2>/tmp/x
cat < /etc/hosts
uptime & reboot
uptime &
ls; rm x
ls | sh
ls | tee x
uniq a b
sort -o /etc/passwd x
sed -i s/a/b/ x
sed -n '1w /tmp/x' y
awk 'BEGIN{system("id")}'
awk '{print $1 > "/tmp/x"}' y
awk '{print $1 | "sh"}' y
find / -delete
find / -exec rm {} +
find / -fprint /tmp/x
ip link set eth0 down
ip route del default
hostname neu
date -s 2020-01-01
dmesg -C
dmesg -n 1
ss -K
ps auxe
docker inspect web
docker top web auxe
docker exec web sh
env
X=1 ls
/bin/rm x
crontab x
crontab -r
curl http://x
ping -c 1 geheim.example
jq -n '$ENV'
cat 'a
ls {a,b}
cd /x || ls
bash -c id
journalctl -n --vacuum-size=1
journalctl --lines --rotate
journalctl -n --cursor-file=/tmp/x
journalctl -n datei
journalctl -u --rotate
systemctl show --value -Hroot@h:22 nginx
systemctl show -p --host=h nginx
dmesg -l -C
grep -v - ~/.ssh/id_ed25519
grep -v - /etc/shadow
awk '{print}' - /etc/shadow
head /etc/hosts -n /etc/shadow
grep x -e /etc/shadow
cat /.//proc/1/environ
cat //proc/1/environ
cat /./dev/watchdog
cd /. && cat proc/1/environ
awk '{print}' /inet/tcp/0/example.org/80
awk '{print}' /inet4/tcp/0/example.org/80
cd /gibtsnicht/log && true; cat .e* .bash_h*
cd /gibtsnicht/log && true || cat a.log
cat /var/log/.*
cat /etc/master.passwd
cat /var/backups/shadow.bak
cat /etc/mysql/debian.cnf
cat ~/.config/rclone/rclone.conf
cat ~/.local/share/keyrings/login.keyring""".split("\n") + ["ls \\\nrm", "uptime\nreboot", "ls\x0bx", "cat /x\\'y'", ""]


def test_reading_commands_run_freely_and_everything_else_asks():
    for c in LIEST:
        assert sshlesen.pruefen(c), c
    frei = []
    for c in FRAGT:
        try:
            frei.append((c, sshlesen.pruefen(c)))
        except sshlesen.Unklar:
            pass
    assert not frei


def test_what_is_sent_is_rebuilt_and_quoted():
    assert sshlesen.pruefen('grep "a b" /etc/hosts') == "grep 'a b' /etc/hosts"
    assert sshlesen.pruefen("grep 'a$b`c;d' /etc/hosts") == "grep 'a$b`c;d' /etc/hosts"
    assert sshlesen.pruefen("uptime\n\nls &&\n df") == "uptime; ls && df"


@pytest.mark.skipif(os.name == "nt", reason="braucht sh")
def test_shell_sees_the_same_words():
    """Die Shell zerlegt den neu geschriebenen Text in genau die Wörter, die geprüft wurden."""
    for worte in (["a b", "$HOME", "`id`", "x;y", "it's", "#", "{a,b}", "*"], ["%", "a=b", "!x", "", "ä ö"]):
        text = " ".join(sshlesen._schreiben(sshlesen.Wort(w)) for w in worte)
        aus = subprocess.run(["sh", "-c", f"printf '%s\\n' {text}"], capture_output=True, text=True, encoding="utf-8").stdout
        assert aus.split("\n")[:-1] == worte


def test_plugin_adds_reading_commands(tmp_path):
    zusatz = plugins.server_liest(settings(tmp_path))
    assert sshlesen.pruefen("iobroker status", zusatz) and sshlesen.pruefen("iobroker list instances | grep hm", zusatz)
    for c in ("iobroker stop", "iobroker restart web.0", "iobroker status; iobroker stop", "iobroker host this", "iobroker object get system.config"):
        with pytest.raises(sshlesen.Unklar):
            sshlesen.pruefen(c, zusatz)
    with pytest.raises(sshlesen.Unklar):
        sshlesen.pruefen("iobroker status")


def test_endless_commands():
    for c in ("tail -f /x", "tail -n 5 -F /x", "journalctl -fu nginx", "docker logs -f web", "watch df"):
        assert sshlesen.endlos(c), c
    for c in ("tail -n 5 /x", "journalctl -u my-f", "grep -f a b", "timeout 5 tail -f /x"):
        assert not sshlesen.endlos(c), c


# ---------------------------------------------------------------- Einträge
def test_entries_are_checked():
    for falsch in ({"host": "-oProxyCommand=x"}, {"host": ""}, {"host": "a b"}, {"user": ""}, {"user": "-x"}, {"port": "x"}, {"port": 70000}, {"key": 'a"b'}):
        with pytest.raises(ValueError):
            ssh.upsert({"name": "a", "host": "h", "user": "u", **falsch})
    assert ssh.upsert({"host": "fe80::1", "user": "u"})["name"]


def test_confirmed_key_belongs_to_one_address():
    eintragen()
    assert ssh.upsert({"old_name": "heim", "name": "haus", "host": "127.0.0.1", "port": 22, "user": "neu"})["hostkey"] == SCHLUESSEL
    assert ssh.upsert({"old_name": "haus", "name": "haus", "host": "127.0.0.2", "user": "neu", "hostkey": SCHLUESSEL})["hostkey"] == ""
    assert not ssh.bereit() and not ssh.specs(True)
    with pytest.raises(ValueError):
        ssh.upsert({"name": "Haus", "host": "x", "user": "u"})


def test_fingerprint_must_be_the_one_shown():
    eintragen(hostkey="", system="")
    with pytest.raises(ValueError):
        ssh.bestaetigen("heim", "SHA256:x")
    ssh._gesehen["heim"] = ("127.0.0.1", 22, SCHLUESSEL)
    with pytest.raises(ValueError):
        ssh.bestaetigen("heim", "SHA256:x")
    ssh.bestaetigen("heim", ssh.fingerabdruck(SCHLUESSEL))
    assert ssh.bereit()[0]["hostkey"] == SCHLUESSEL


# ---------------------------------------------------------------- Rechte
def test_changes_ask_every_time_even_without_questions(tmp_path, monkeypatch):
    eintragen()
    liefen = []
    monkeypatch.setattr(ssh, "ausfuehren", lambda e, c, *a, **k: liefen.append(c) or ssh.Lauf(0, "ok", "", ""))
    tb, gefragt = kasten(tmp_path, "immer", permission_mode="alles")
    assert tb.run("server_run", {"command": "uptime"}).ok and not gefragt
    for _ in range(2):
        assert tb.run("server_run", {"command": "systemctl restart nginx"}).ok
    assert [k for k, _ in gefragt] == ["server", "server"] and liefen == ["uptime"] + ["systemctl restart nginx"] * 2
    tb, gefragt = kasten(tmp_path, "nein", permission_mode="alles")
    assert not tb.run("server_run", {"command": "sudo rm -rf /opt/x"}).ok
    assert gefragt[0][1]["riskant"] and len(liefen) == 3


def test_unknown_system_unattended_and_read_only(tmp_path, monkeypatch):
    monkeypatch.setattr(ssh, "ausfuehren", lambda *a, **k: ssh.Lauf(0, "ok", "", ""))
    eintragen(system="")
    tb, gefragt = kasten(tmp_path)
    assert not tb.run("server_run", {"command": "uptime"}).ok and gefragt      # cmd.exe zerlegt anders als eine Unix-Shell
    eintragen()
    tb, gefragt = kasten(tmp_path, "ja", work_mode="chat")
    assert tb.run("server_run", {"command": "uptime"}).ok
    assert not tb.run("server_run", {"command": "reboot"}).ok and not gefragt
    assert [s["function"]["name"] for s in ssh.specs(False)] == ["server_run"]
    tb, gefragt = kasten(tmp_path, "ja", unattended=True)
    assert not tb.run("server_run", {"command": "uptime"}).ok
    tb, gefragt = kasten(tmp_path)
    tb.selbst = True
    assert not tb.run("server_run", {"command": "uptime"}).ok and gefragt


def test_only_servers_from_the_list(tmp_path):
    eintragen()
    tb, gefragt = kasten(tmp_path, "ja", permission_mode="alles")
    assert "Available: heim" in tb.run("server_run", {"server": "fremd", "command": "uptime"}).text
    for c in ("ssh pi@fremd uptime", "echo x && scp a pi@fremd:/tmp", "bash -c 'ssh fremd id'", "rsync -a . pi@fremd:/x", "timeout 5 ssh fremd id"):
        r = tb.run("run_command", {"command": c})
        assert not r.ok and "server_run" in r.text, c
    assert not gefragt
    for c in ("ssh -V", "grep ssh README.md", "git push git@github.com:a/b", "rsync -a a b", "ssh-keygen -l -f x", "echo ssh a b"):
        assert not guard.fern(c), c


def test_credentials_in_output_are_hidden():
    text = ("DB_PASSWORD=abc123 rest\nuser: anna\n\"apiKey\": \"zzz yyy\", \"port\": 1\nmqtt://u:geheim@h\nAuthorization: Basic QUJD\n"
            "run --token xyz9\n-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----\nFailed password for root from 1.2.3.4\ntoken: true")
    aus = ssh.verdecken(text)
    for weg in ("abc123", "zzz", "yyy", "geheim", "QUJD", "xyz9", "AAAA"):
        assert weg not in aus, weg
    for da in ("rest", "user: anna", '"port": 1', "Failed password for root from 1.2.3.4", "token: true"):
        assert da in aus, da


# ---------------------------------------------------------------- Echter Server
def _sshd():
    if os.name == "nt":
        return ssh.programm("sshd")
    return shutil.which("sshd") or next((p for p in ("/usr/sbin/sshd", "/usr/local/sbin/sshd") if Path(p).is_file()), None)


unix = pytest.mark.skipif(os.name == "nt", reason="Der Server braucht eine Unix-Shell")


@pytest.fixture
def server(tmp_path):
    """sshd ohne Systemdienst, nur auf 127.0.0.1, mit eigenem Schlüssel."""
    if not _sshd() or not ssh.programm("ssh-keygen"):
        pytest.skip("kein sshd")
    if os.name != "nt" and os.getuid() == 0:
        Path("/run/sshd").mkdir(exist_ok=True)
    d = tmp_path / "sshd"
    d.mkdir(mode=0o700)
    port = 0
    pub = ssh.schluessel_anlegen()
    (d / "auth").write_text(pub + "\n")
    laufend = []

    def starten(schluessel="host"):
        if not (d / schluessel).exists():
            subprocess.run([ssh.programm("ssh-keygen"), "-q", "-t", "ed25519", "-N", "", "-f", str(d / schluessel)], check=True)
        (d / "log").write_text("")
        (d / "conf").write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {(d / schluessel).as_posix()}\n"
                                f"AuthorizedKeysFile {(d / 'auth').as_posix()}\nStrictModes no\nPasswordAuthentication no\nPermitRootLogin yes\n"
                                + ("" if os.name == "nt" else "PidFile none\nUsePAM no\n"))
        p = subprocess.Popen([_sshd(), "-D", "-e", "-f", str(d / "conf")], stderr=open(d / "log", "w"))
        laufend.append(p)
        for _ in range(200):
            if "listening on 127.0.0.1" in (d / "log").read_text():     # nur dieser sshd, nicht ein anderer Dienst auf dem Port
                return True
            if p.poll() is not None:
                break
            time.sleep(0.05)
        return False

    def stoppen():
        for p in laufend:
            p.terminate()
            p.wait()
        laufend.clear()

    def neu(schluessel):
        stoppen()
        assert starten(schluessel), (d / "log").read_text()
    for _ in range(5):                      # den freien Port kann bis zum Start ein anderer Test belegen
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        if starten():
            break
    else:
        pytest.fail((d / "log").read_text())
    ssh.upsert({"name": "echt", "host": "127.0.0.1", "port": port, "user": getpass.getuser()})
    yield {"d": d, "neu": neu, "stoppen": stoppen}
    stoppen()


def bestaetigt():
    n = ssh.nachsehen("echt")
    ssh.bestaetigen("echt", n["fingerprint"])
    return n


@unix
def test_real_setup_run_and_changed_key(tmp_path, server):
    with pytest.raises(ssh.SshError):
        ssh.ausfuehren(ssh.eintrag("echt"), "id")                    # noch nicht bestätigt
    n = bestaetigt()
    erwartet = subprocess.run(["ssh-keygen", "-lf", str(server["d"] / "host.pub")], capture_output=True, text=True).stdout.split()[1]
    assert n["fingerprint"] == erwartet and not n["bekannt"] and n["datei"].endswith("ed25519_key.pub")
    assert ssh.eintrag("echt")["system"] == ""
    ssh.test("echt")
    assert ssh.eintrag("echt")["system"] in ssh.UNIX
    tb, gefragt = kasten(tmp_path)
    r = tb.run("server_run", {"command": "echo 'a  $b'; ls /gibtsnicht"})
    assert "a  $b" in r.text and "gibtsnicht" in r.text and not r.ok and not gefragt
    marke = tmp_path / "marke"
    assert not tb.run("server_run", {"command": f"touch {marke}"}).ok and gefragt and not marke.exists()
    tb, _ = kasten(tmp_path, "ja")
    assert tb.run("server_run", {"command": f"X=1; touch {marke}; exit 3"}).summary.startswith("Exit 3") and marke.exists()
    t0 = time.time()
    assert "may still be running" in tb.run("server_run", {"command": "sleep 60", "timeout": 5}).text and time.time() - t0 < 20

    server["neu"]("anderer")
    marke.unlink()
    r = tb.run("server_run", {"command": f"touch {marke}"})
    assert not r.ok and sum(w in r.text for w in ("anderen Schlüssel", "different key")) and not marke.exists()
    n = ssh.nachsehen("echt")
    assert not n["bekannt"] and n["vorher"] == erwartet
    server["stoppen"]()
    with pytest.raises(ssh.SshError):
        ssh.nachsehen("echt")


def test_real_key_not_accepted(server):
    bestaetigt()
    (server["d"] / "auth").write_text("")
    with pytest.raises(ssh.SshError, match="authorized_keys"):
        ssh.test("echt")


@unix
def test_real_copy(tmp_path, server):
    bestaetigt()
    ssh.test("echt")
    tb, gefragt = kasten(tmp_path, "ja")
    inhalt = os.urandom(300_000) + b"\r\n\x00"
    (tmp_path / "projekt" / "paket v1.tgz").write_bytes(inhalt)
    ziel = tmp_path / "ziel mit 'x'"
    ziel.mkdir()
    r = tb.run("server_copy", {"path": "paket v1.tgz", "target": str(ziel)})
    assert r.ok and (ziel / "paket v1.tgz").read_bytes() == inhalt and gefragt[-1][1]["ersetzt"] is None, r.text
    f = ziel / "alt.conf"
    f.write_text("alt")
    f.chmod(0o640)
    assert tb.run("server_copy", {"path": "paket v1.tgz", "target": str(f)}).ok
    assert gefragt[-1][1]["ersetzt"] == 3 and f.read_bytes() == inhalt and f.stat().st_mode & 0o777 == 0o640
    assert sorted(p.name for p in ziel.iterdir()) == ["alt.conf", "paket v1.tgz"]
    assert not tb.run("server_copy", {"path": "paket v1.tgz", "target": "/gibtsnicht/x"}).ok
    assert not tb.run("server_copy", {"path": "paket v1.tgz", "target": "/dev/null"}).ok
    assert not tb.run("server_copy", {"path": "../aussen", "target": "/tmp/"}).ok
    paket = pakete.ordner(tb.project.root) / "adapter-1.0.0.tgz"        # von AICA gebaut, liegt außerhalb des Projekts
    paket.parent.mkdir(parents=True)
    paket.write_bytes(b"gebaut")
    assert tb.run("server_copy", {"path": str(paket), "target": str(ziel)}).ok and gefragt[-1][1]["quelle"] == paket.name
    assert (ziel / paket.name).read_bytes() == b"gebaut"
    assert not tb.run("server_copy", {"path": str(paket.parent.parent / "fremd.tgz"), "target": str(ziel)}).ok
    tb, gefragt = kasten(tmp_path, "nein")
    f.write_text("bleibt")
    assert not tb.run("server_copy", {"path": "paket v1.tgz", "target": str(f)}).ok and f.read_text() == "bleibt"


def test_real_client_accepts_all_settings(tmp_path, server):
    """Auf jedem System: Schlüssel holen, anmelden, anderen Schlüssel ablehnen. Unter Windows mit dem mitgelieferten SSH."""
    n = bestaetigt()
    assert n["fingerprint"].startswith("SHA256:")
    r = ssh.ausfuehren(ssh.eintrag("echt"), "echo hallo")
    assert r.aus.strip() == "hallo" and r.code == 0 and not r.fehler, r
    assert ssh.ausfuehren(ssh.eintrag("echt"), "exit 3").code == 3
    inhalt = os.urandom(300_000) + b"\r\n\x1a\x00\n"                 # kommt Byte für Byte an
    (tmp_path / "bytes").write_bytes(inhalt)
    with open(tmp_path / "bytes", "rb") as f:
        r = ssh.ausfuehren(ssh.eintrag("echt"), f'{sys.executable} -c "import sys,hashlib;print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())"', eingabe=f)
    assert r.aus.strip() == hashlib.sha256(inhalt).hexdigest(), r
    ssh.test("echt")
    assert (ssh.eintrag("echt")["system"] in ssh.UNIX) == (os.name != "nt")
    server["neu"]("anderer")
    with pytest.raises(ssh.SshError, match="Fingerabdruck|fingerprint"):
        ssh.ausfuehren(ssh.eintrag("echt"), "echo hallo")


@unix
def test_task_on_the_server_does_not_push_for_code(tmp_path, server):
    """Ein Auftrag, der nur auf dem Server wirkt, ist ohne geänderte Datei im Projekt fertig."""
    from kern.server import App
    from test_core import FakeBackend
    bestaetigt()
    ssh.test("echt")
    (tmp_path / "p").mkdir()
    a = App(settings(tmp_path, permission_mode="alles", selftest=False, rule_review=False, num_ctx=32768))
    a.project = Project(str(tmp_path / "p"))
    a.project.refresh()
    marke = tmp_path / "marke"
    a.backend = FakeBackend([("server_run", {"command": f"touch {marke}"}), "Der Ordner ist angelegt.",
                             ("write_file", {"path": "neu.py", "content": "x"}), "Fertig."])
    a.backend.status = lambda: {"running": False}
    a.agent = a._make_agent(a.project)
    a.agent.toolbox.ask = lambda art, d: "ja"
    a.agent.run_turn("Erstelle auf dem Server einen Ordner für Backups")
    assert marke.exists() and not (a.project.root / "neu.py").exists()


@pytest.mark.parametrize("datei", ["~/.my.cnf.bak", "~/.bash_history.1", "~/.my.cnf.gz", "/etc/shadow.bak.gz", "~/.pgpass~", "/srv/.env.old.gz"])
def test_backup_copies_of_secret_files_ask(datei):
    from kern import sshlesen
    with pytest.raises(sshlesen.Unklar):
        sshlesen.pruefen("zcat " + datei)
    assert sshlesen.pruefen("zcat /var/log/syslog.2.gz")


def test_a_slow_server_is_checked_again(monkeypatch):
    from types import SimpleNamespace
    from kern import ssh
    gemerkt = []
    monkeypatch.setattr(ssh, "_aendern", lambda name, **k: gemerkt.append(k))
    antwort = SimpleNamespace(aus="", status="Zeitlimit")
    monkeypatch.setattr(ssh, "ausfuehren", lambda *a: antwort)
    e = {"name": "s", "system": "Linux", "shell": ""}
    assert not ssh.liest_frei(ssh.kennen(e)) and not gemerkt
    antwort.aus, antwort.status = "Linux\nshell=/bin/bash\n", ""
    assert ssh.liest_frei(ssh.kennen(e)) and gemerkt == [{"system": "Linux", "shell": "bash"}]


def test_damaged_file_is_not_overwritten(tmp_path):
    """Eine unlesbare Datei gilt beim Ändern nicht als leer: Sonst löschte das nächste Speichern alle anderen Server."""
    eintragen()
    f = ssh._file()
    kaputt = f.read_text(encoding="utf-8")[:-3]
    f.write_text(kaputt, encoding="utf-8")
    assert ssh.load() == []
    for tun in (lambda: ssh.upsert({"name": "neu", "host": "10.0.0.9", "user": "ich"}), lambda: ssh.remove("echt"), lambda: ssh.set_enabled("echt", False)):
        with pytest.raises(ValueError):
            tun()
    assert f.read_text(encoding="utf-8") == kaputt


@unix
def test_real_copy_keeps_credentials_private(tmp_path, server):
    """Eine neue Datei mit Zugangsdaten darf auf dem Server nur der angemeldete Benutzer lesen."""
    bestaetigt()
    ssh.test("echt")
    tb, _ = kasten(tmp_path, "ja")
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    for name, rechte in ((".env", 0o600), ("seite.html", 0o644)):
        (tmp_path / "projekt" / name).write_text("x=1", encoding="utf-8")
        assert tb.run("server_copy", {"path": name, "target": str(ziel)}).ok
        assert (ziel / name).stat().st_mode & 0o777 == rechte
    r = tb.run("server_copy", {"path": "seite.html", "target": str(ziel / "fehlt" / "x.html")})
    assert not r.ok and str(ziel / "fehlt") in r.text and "No such file" not in r.text and "rm:" not in r.text
