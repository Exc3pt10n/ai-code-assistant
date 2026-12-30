"""Wegwerf-Linux (kern/linux.py). Die Tests mit echtem Container laufen nur, wenn Docker das Abbild schon hat oder mit
KERN_LINUX_ECHT=1 (dann wird es vorher gebaut, etwa 500 MB Download)."""
import io
import os
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

from kern import linux, server
from kern.project import Project
from kern.tools import Toolbox, tool_specs
from test_core import settings

AN = {"linux": True, "linux_abbild": linux.ABBILD}


def _namen(st):
    return {t["function"]["name"] for t in tool_specs(st)}


def _werkzeug(tmp_path, antwort="nein", **st):
    p = tmp_path / "projekt"
    p.mkdir(exist_ok=True)
    (p / "a.py").write_text("print('hallo')\n", encoding="utf-8")
    s, fragen = settings(tmp_path), []
    s.update(**{**AN, **st})
    tb = Toolbox(Project(p), s, lambda art, d: fragen.append((art, d)) or antwort, lambda: False)
    return tb, fragen


class Nachgestellt:
    warnung, neu, ausgelassen, abbild = "", False, [".env"], linux.ABBILD

    def __init__(self, code=0, aus="ok"):
        self.code, self.aus, self.aufrufe = code, aus, []

    def befehl(self, text, sekunden, netz, stopp):
        self.aufrufe.append((text, sekunden, netz))
        return self.code, False, self.aus

    def geaendert(self):
        return ["neu.txt"]


# ---------------------------------------------------------------- Wann das Modell es benutzen darf
def test_only_offered_when_set_up_and_switched_on():
    assert "run_in_linux" in _namen({**AN})
    assert "run_in_linux" not in _namen({"linux": True})                                    # nie eingerichtet
    assert "run_in_linux" not in _namen({"linux": True, "linux_abbild": "aica-linux:0"})     # Abbild einer alten Fassung
    assert "run_in_linux" not in _namen({**AN, "linux": False})
    for k in ({"unattended": True}, {"messlauf": True}, {"work_mode": "chat", "chat_project": True}):
        assert "run_in_linux" not in _namen({**AN, **k})


def test_switched_off_tool_refuses(tmp_path):
    tb, fragen = _werkzeug(tmp_path, linux=False)
    assert not tb.run("run_in_linux", {"command": "ls"}).ok and not fragen


def test_command_runs_without_question_and_reports_changes(tmp_path):
    tb, fragen = _werkzeug(tmp_path)
    tb._linux = l = Nachgestellt()
    r = tb.run("run_in_linux", {"command": "python3 a.py"})
    assert r.ok and not fragen and l.aufrufe == [("python3 a.py", 180, False)]
    assert "neu.txt" in r.text and "NOT in the project" in r.text and ".env" not in r.text
    tb._linux = Nachgestellt(1)
    assert ".env" in tb.run("run_in_linux", {"command": "x"}).text                           # könnte der Grund sein


@pytest.mark.parametrize("rechte", ["fragen", "dateien", "alles"])
def test_internet_always_asks(tmp_path, rechte):
    tb, fragen = _werkzeug(tmp_path, permission_mode=rechte)
    tb._linux = l = Nachgestellt()
    r = tb.run("run_in_linux", {"command": "npm ci", "internet": True})
    assert not r.ok and "did not allow" in r.text and not l.aufrufe
    assert fragen == [("linux_netz", {"command": "npm ci"})]
    tb.ask = lambda art, d: fragen.append(art) or "ja"
    for _ in range(2):                                                                       # auch beim zweiten Mal
        assert tb.run("run_in_linux", {"command": "npm ci", "internet": "true"}).ok
    assert len(fragen) == 3 and l.aufrufe == [("npm ci", 180, True)] * 2


def test_missing_engine_never_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(linux, "motor", lambda: None)
    tb, _ = _werkzeug(tmp_path)
    monkeypatch.setattr(tb, "t_run_command", lambda **k: pytest.fail("lief auf dem PC"))
    r = tb.run("run_in_linux", {"command": "ls"})
    assert not r.ok and "nothing ran on the user's computer" in r.text


def test_home_folder_is_never_copied(monkeypatch):
    monkeypatch.setattr(linux, "motor", lambda: "docker")
    with pytest.raises(linux.LinuxFehler):
        linux.fuer(linux.Path.home())


# ---------------------------------------------------------------- Datei ins Projekt holen
class MitDatei(Nachgestellt):
    def __init__(self, inhalt):
        super().__init__()
        self.inhalt = inhalt

    def holen(self, name):
        if isinstance(self.inhalt, Exception):
            raise self.inhalt
        return self.inhalt


@pytest.mark.parametrize("rechte", ["fragen", "dateien", "alles"])
def test_file_reaches_the_project_only_after_the_user_saw_it(tmp_path, rechte):
    tb, fragen = _werkzeug(tmp_path, permission_mode=rechte)
    lock = tb.project.root / "bun.lock"
    lock.write_bytes(b"eins\r\nzwei\r\n")
    tb._linux = MitDatei("eins\ndrei ä\n".encode())
    r = tb.run("copy_from_linux", {"path": "/projekt/bun.lock"})
    assert not r.ok and lock.read_bytes() == b"eins\r\nzwei\r\n"
    (art, d), = fragen
    assert art == "edit" and d["linux"] and d["path"] == "bun.lock" and "-zwei" in d["diff"] and "+drei ä" in d["diff"]
    tb.ask = lambda art, d: "ja"
    r = tb.run("copy_from_linux", {"path": "bun.lock"})
    assert r.ok and "+1 -1" in r.text and lock.read_bytes() == "eins\r\ndrei ä\r\n".encode()      # Zeilenenden der Datei bleiben
    assert "bun.lock" in tb.changes.originals                                                      # lässt sich rückgängig machen
    assert "bun.lock" not in tb.seen_files


def test_new_file_is_copied_byte_for_byte(tmp_path):
    tb, _ = _werkzeug(tmp_path, "ja")
    tb._linux = MitDatei(b"a\n\n\n")
    assert tb.run("copy_from_linux", {"path": "neu/x.lock"}).ok
    assert (tb.project.root / "neu" / "x.lock").read_bytes() == b"a\n\n\n"


@pytest.mark.parametrize("pfad, inhalt", [("../weg.txt", b"x"), (".git/config", b"x"), ("a.py", b"\0\1"), ("a.py", b"\xff\xfe"),
                                          ("a.py", linux.LinuxFehler("gibt es nicht"))])
def test_what_cannot_be_copied_changes_nothing(tmp_path, pfad, inhalt):
    tb, fragen = _werkzeug(tmp_path, "ja")
    tb._linux = MitDatei(inhalt)
    assert not tb.run("copy_from_linux", {"path": pfad}).ok and not fragen
    assert (tb.project.root / "a.py").read_text(encoding="utf-8") == "print('hallo')\n" and not (tmp_path / "weg.txt").exists()


def test_file_changed_while_asking_is_not_overwritten(tmp_path):
    tb, _ = _werkzeug(tmp_path)
    datei = tb.project.root / "a.py"
    tb._linux = MitDatei(b"neu\n")
    tb.ask = lambda art, d: datei.write_text("vom Nutzer", encoding="utf-8") and "ja"
    assert not tb.run("copy_from_linux", {"path": "a.py"}).ok and datei.read_text(encoding="utf-8") == "vom Nutzer"


def test_copying_needs_the_linux(tmp_path):
    assert "copy_from_linux" in _namen({**AN}) and "copy_from_linux" not in _namen({**AN, "linux": False})
    tb, fragen = _werkzeug(tmp_path, "ja")
    assert "no Linux yet" in tb.run("copy_from_linux", {"path": "a.py"}).text and not fragen


# ---------------------------------------------------------------- Kopie
def test_copy_leaves_out_secrets_links_and_big_folders(tmp_path):
    p = tmp_path / "p"
    for n in ("src/a.py", ".env", ".env.local", ".env.example", "server.key", ".npmrc", "node_modules/x/i.js", ".git/config", "ä b.txt"):
        (p / n).parent.mkdir(parents=True, exist_ok=True)
        (p / n).write_text("x", encoding="utf-8")
    try:
        (p / "link").symlink_to(tmp_path)
    except OSError:                                      # Windows ohne Entwicklermodus
        pass
    da, weg = linux.dateien(p)
    assert set(da) == {"src/a.py", ".env.example", "ä b.txt"}
    assert {".env", ".env.local", "server.key", ".npmrc", "node_modules/", ".git/"} <= set(weg)
    f = io.BytesIO()
    assert linux.packen(p, [*da, "gibtsnicht"], f) == ["gibtsnicht"]
    f.seek(0)
    with tarfile.open(fileobj=f) as tar:
        assert {t.name for t in tar} == {"src", *da} and all(t.uid == 1000 for t in tar)


def test_windows_line_endings_become_lf_only_where_git_keeps_lf(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *a], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / ".gitattributes").write_bytes(b"*.bat text eol=crlf\n")
    (tmp_path / "ä b.sh").write_bytes(b"echo 1\necho 2\n")
    (tmp_path / "start.bat").write_bytes(b"echo 1\r\n")
    (tmp_path / "alt.txt").write_bytes(b"im Repository mit CRLF\r\n")
    (tmp_path / "bild.bin").write_bytes(b"\x00\r\n\x01")
    git("add", "-A")
    git("commit", "-q", "-m", "x")
    (tmp_path / "ä b.sh").write_bytes(b"echo 1\r\necho 3\r\n")       # so legt Git für Windows die Datei hin
    (tmp_path / "neu.txt").write_bytes(b"noch nicht in Git\r\n")
    lf = linux.windows_zeilenenden(tmp_path)
    assert lf == {"ä b.sh"}
    f = io.BytesIO()
    assert linux.packen(tmp_path, linux.dateien(tmp_path)[0], f, lf) == []
    f.seek(0)
    with tarfile.open(fileobj=f) as tar:
        inhalt = {t.name: tar.extractfile(t).read() for t in tar if t.isfile()}
    assert inhalt["ä b.sh"] == b"echo 1\necho 3\n"
    for n in ("start.bat", "alt.txt", "bild.bin", "neu.txt"):
        assert inhalt[n] == (tmp_path / n).read_bytes(), n
    assert (tmp_path / "ä b.sh").read_bytes().count(b"\r\n") == 2        # das Projekt selbst bleibt, wie es ist


def test_line_endings_without_git(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"x\r\n")
    assert linux.windows_zeilenenden(tmp_path) == set()


def test_version_and_engine():
    assert linux._version("wslc version 3.0.5.0") == (3, 0, 5) >= linux.MINDEST > linux._version("2.9.1") > linux._version("?")
    assert linux._ist_wslc("wslc.exe") and not linux._ist_wslc("/usr/bin/docker")


# ---------------------------------------------------------------- Einrichten in der App
@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    a = server.App(settings(tmp_path))
    monkeypatch.setattr(a, "warmup", lambda: None)
    return a


def _fertig(app):
    ende = time.time() + 10
    while app.linux_job["running"] and time.time() < ende:
        time.sleep(0.01)
    return app.linux_job


def test_switches_on_only_after_successful_setup(app, monkeypatch):
    monkeypatch.setattr(linux, "einrichten", lambda log: (False, "Neustart nötig"))
    assert app.start_linux() and _fertig(app)["ok"] is False and not linux.an(app.settings)

    def scheitert(log):
        raise linux.LinuxFehler("nicht dicht")
    monkeypatch.setattr(linux, "einrichten", scheitert)
    app.start_linux()
    assert _fertig(app)["text"] == "nicht dicht" and not linux.an(app.settings)

    weiter = threading.Event()
    monkeypatch.setattr(linux, "einrichten", lambda log: (weiter.wait(10), "bereit"))
    assert app.start_linux() and not app.start_linux()                                       # nur einmal gleichzeitig
    weiter.set()
    assert _fertig(app)["ok"] and linux.an(app.settings)

    monkeypatch.setattr(linux, "entfernen", lambda: "weg")
    app.start_linux(entfernen=True)
    assert _fertig(app)["ok"] and not linux.eingerichtet(app.settings) and not app.settings.get("linux")


def test_time_limit_holds_when_a_helper_keeps_the_output_open():
    """docker und wslc starten Hilfsprogramme. Lebt eins weiter, darf die App nach dem Zeitlimit nicht darauf warten."""
    kind = "import time; time.sleep(25)"
    t0 = time.monotonic()
    code, _ = linux._kurz([sys.executable, "-c", f"import subprocess, sys; subprocess.run([sys.executable, '-c', '{kind}'])"], 3)
    assert code and time.monotonic() - t0 < 15


# ---------------------------------------------------------------- Mit echtem Container
@pytest.fixture(scope="session")
def docker():
    echt = os.environ.get("KERN_LINUX_ECHT") == "1"
    if os.environ.get("GITHUB_ACTIONS") and not echt:        # dort läuft das im Job „wegwerf-linux“. Beim Fragen von wslc in den
        pytest.skip("eigener Job wegwerf-linux")             # anderen Jobs blieben Windows-Rechner mehrmals ganz stehen (27.12.2026)
    d = linux.motor()
    if not d or not echt and linux._kurz([d, "image", "inspect", linux.ABBILD])[0]:
        assert not echt, "Docker fehlt"
        pytest.skip("Docker mit dem Abbild fehlt")
    if echt:
        assert linux.einrichten(print)[0]
    return d


@pytest.fixture
def l(tmp_path, docker):
    (tmp_path / "a.txt").write_text("eins", encoding="utf-8")
    x = linux.Linux(tmp_path, docker)
    yield x
    x.weg()
    assert not set(linux._LEBEND)


def test_real_sync_and_project_stays_untouched(l):
    assert l.befehl("cat a.txt; echo neu > b.txt; rm a.txt; echo 'ä \"q\" $HOME'")[2] == 'einsä "q" $HOME\n'
    assert l.geaendert() == ["b.txt"]
    assert os.listdir(l.ordner) == ["a.txt"] and (l.ordner / "a.txt").read_text() == "eins"
    (l.ordner / "a.txt").write_text("zwei!")
    (l.ordner / "unter").mkdir()
    (l.ordner / "unter" / "c.txt").write_text("c")
    assert l.befehl("cat a.txt unter/c.txt")[2] == "zwei!c"
    (l.ordner / "unter" / "c.txt").unlink()
    assert l.befehl("ls unter; ls b.txt")[2] == "b.txt\n"
    assert not l.geaendert()


def test_real_is_closed(l):
    aus = l.befehl("id -u; grep CapEff /proc/self/status; ls /sys/class/net; "
                   "timeout 3 bash -c '</dev/tcp/1.1.1.1/443' 2>/dev/null && echo offen; mount -t tmpfs x /mnt 2>/dev/null && echo mount; true")[2]
    assert aus.split() == ["1000", "CapEff:", "0" * 16, "lo"]
    if not linux._ist_wslc(l.programm):
        assert l.befehl("grep NoNewPrivs /proc/self/status")[2].split()[1] == "1"


def test_real_background_server_survives_next_command(l):
    l.befehl("python3 -m http.server 8000 > /tmp/log 2>&1 &")
    assert l.befehl("curl -s --retry 9 --retry-delay 1 --retry-connrefused http://127.0.0.1:8000/a.txt")[2] == "eins"


def test_real_timeout_keeps_linux_and_stop_discards_it(l):
    l.befehl("touch ~/da")
    code, abgelaufen, _ = l.befehl("echo x; sleep 60", 1)
    assert code == 124 and abgelaufen
    assert l.befehl("ls ~")[2] == "da\n" and not l.neu
    with pytest.raises(linux.Abgebrochen):
        l.befehl("sleep 60", stopp=lambda: True)
    assert not l.name and l.befehl("ls ~")[2] == ""


def test_real_memory_limit(l):
    assert l.befehl("python3 -c 'x = bytearray(6 * 1024**3)'")[0] == 137
    assert l.befehl("echo lebt")[2] == "lebt\n"


def test_real_installed_packages_move_to_closed_linux(l):
    """Der Befehl mit Netz läuft in einem zweiten Container; Installiertes bleibt, das Netz nicht."""
    code, _, aus = l.befehl("ls /sys/class/net | grep -c eth; cat a.txt; mkdir -p node_modules/.bin ~/.local/bin; echo x > node_modules/x; "
                            "ln -s ../x node_modules/.bin/x; printf '#!/bin/sh\\necho lief' > ~/.local/bin/ding; chmod +x ~/.local/bin/ding", netz=True)
    assert code == 0 and aus == "1\neins"
    assert l.befehl("ding; cat node_modules/.bin/x; ls /sys/class/net; touch node_modules/y ~/z && echo darf")[2] == "lief\nx\nlo\ndarf\n"
    ids = subprocess.run([l.programm, "container", "list", "--quiet", "--filter", f"label={linux.MARKE}=1"], capture_output=True, text=True).stdout.split()
    assert len(ids) == 1


def test_real_downloads_in_tmp_stay(l):
    """Gesehen 30.12.2026: Bun lag nach einem Befehl mit Internet unter /tmp, war danach weg und wurde zehnmal geladen."""
    l.befehl("echo offen > /tmp/vorhanden; (while :; do echo x >> /tmp/log; sleep 0.2; done) > /dev/null 2>&1 &")
    code, _, aus = l.befehl("cat /tmp/vorhanden; mkdir -p '/tmp/b c' && printf '#!/bin/sh\\necho lief' > '/tmp/b c/ding' && chmod +x '/tmp/b c/ding' "
                            "&& touch -d 2020-01-01 '/tmp/b c/ding'; mkdir -p ~/.bun/bin && cp '/tmp/b c/ding' ~/.bun/bin/bun", netz=True)
    assert code == 0 and aus == "offen\n"
    assert l.befehl("'/tmp/b c/ding'; bun; ls -a ~ | grep aica-tmp")[2] == "lief\nlief\n"
    a, b = (int(l.befehl("wc -l < /tmp/log; sleep 1")[2]) for _ in range(2))
    assert b > a                                                     # das Protokoll eines laufenden Servers bleibt seins


def test_real_file_comes_back_unchanged(l):
    l.befehl("printf 'ä\\r\\nb\\n\\n' > 'neu x.lock'; head -c 3000000 /dev/zero > gross; mkdir ordner; head -c 1900000 /dev/urandom > zufall")
    assert l.holen("neu x.lock") == "ä\r\nb\n\n".encode()
    assert len(l.holen("zufall")) == 1900000
    for name in ("gross", "fehlt", "ordner"):
        with pytest.raises(linux.LinuxFehler):
            l.holen(name)
    l.weg()
    with pytest.raises(linux.LinuxFehler):
        l.holen("neu x.lock")


@pytest.mark.skipif(os.name == "nt", reason="Hülle ist ein Shell-Skript")
def test_real_move_works_without_pipes_and_logs_errors(l, tmp_path_factory, monkeypatch):
    """wslc 3.0.5 kopiert aus einer Pipe nur einen Teil oder nichts. So scheiterte jeder Befehl mit Internet."""
    huelle = tmp_path_factory.mktemp("huelle") / "docker"
    huelle.write_text(f"""#!/bin/sh
if [ "$1 $2 $3" = "container cp -" ] && [ ! -f /proc/self/fd/0 ]; then echo "unexpected EOF" >&2; exit 1; fi
case "$*" in *"/home/aica -") [ -e "$0.kaputt" ] && {{ echo "Ursache von wslc" >&2; exit 1; }};; esac
exec {l.programm} "$@"
""")
    huelle.chmod(0o755)
    l.programm = str(huelle)
    assert l.befehl("echo x > ~/da", netz=True)[0] == 0 and l.befehl("cat ~/da")[2] == "x\n"
    (huelle.parent / "docker.kaputt").touch()
    zeilen = []
    monkeypatch.setattr(linux.protokoll.LOG, "warning", lambda m, *a: zeilen.append(m % a))
    with pytest.raises(linux.LinuxFehler, match="Ursache von wslc"):
        l.befehl("true", netz=True)
    assert "Ursache von wslc" in zeilen[0]


@pytest.mark.skipif(os.environ.get("KERN_LINUX_ECHT") != "1", reason="lädt Pakete aus dem Internet")
def test_real_npm_and_pip_packages_work_offline_afterwards(l):
    code, _, aus = l.befehl("npm install --no-audit --no-fund is-odd && pip install -q six", netz=True)
    assert code == 0, aus
    code, _, aus = l.befehl("node -p \"require('is-odd')(3)\" && python3 -c 'import six; print(six.__name__)'")
    assert code == 0 and aus == "true\nsix\n"


def test_real_ended_linux_is_replaced(l):
    l.befehl("true")
    subprocess.run([l.programm, "container", "rm", "-f", l.name], capture_output=True)
    assert l.befehl("cat a.txt")[2] == "eins" and l.neu


def test_containers_go_when_the_app_ends(monkeypatch):
    """Die App endet mit os._exit, atexit läuft dann nicht."""
    from kern import programme
    rufe = []
    monkeypatch.setattr(linux, "_LEBEND", {"aica-x": "docker"})
    monkeypatch.setattr(linux, "_kurz", lambda b, *a, **k: rufe.append(b) or (0, ""))
    programme.stop_everything()
    assert rufe == [["docker", "container", "rm", "-f", "aica-x"]] and not linux._LEBEND


def test_real_quit_removes_the_container(tmp_path, docker):
    code = ("import sys; from pathlib import Path; from kern import __main__, linux; "
            f"l = linux.Linux(Path({str(tmp_path)!r}), {docker!r}); l.befehl('true'); print(*linux._LEBEND, flush=True); __main__._quit()")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180,
                       env={**os.environ, "KERN_HOME": str(tmp_path / "home")}, cwd=Path(linux.__file__).parent.parent)
    name = r.stdout.strip()
    assert name, r.stderr
    assert name not in linux._kurz([docker, "container", "ls", "-a"])[1]
