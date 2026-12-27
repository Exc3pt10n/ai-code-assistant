"""I1: Schreibschutz in der App – Ablauf mit nachgestellter Abschottung, unter Windows zusätzlich echt."""
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import abschottung as ab  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

PY = f'"{sys.executable}"' if " " in sys.executable else sys.executable


class Falsch:
    """Tut so, als wäre alles gesperrt, was „draussen“ im Befehl hat."""
    starts = []

    def einrichten(self):
        return False

    def umgebung(self, env):
        return env

    def starten(self, befehl, env=None, cwd=None, stdin=subprocess.DEVNULL):
        Falsch.starts.append(befehl)
        if "draussen" in str(befehl):
            befehl = f"{PY} -c \"import sys; print('Access is denied.'); sys.exit(5)\""
        return subprocess.Popen(befehl, shell=isinstance(befehl, str), cwd=cwd, env=env, stdin=stdin,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(ab, "verfuegbar", lambda: True)
    monkeypatch.setattr(ab, "fuer", lambda root: Falsch())
    Falsch.starts = []
    root = tmp_path / "p"
    root.mkdir()
    fragen = []

    def ask(kind, detail):
        fragen.append((kind, detail))
        return box.antwort if kind == "sandbox" else "ja"
    box = Toolbox(Project(str(root)), settings(tmp_path, permission_mode="alles", sandbox=True), ask, lambda: False)
    box.antwort, box.fragen = "nein", fragen
    return box


def test_inside_runs_without_a_question(box):
    r = box.run("run_command", {"command": "echo hallo"})
    assert r.ok and "hallo" in r.text and Falsch.starts and not box.fragen


def test_blocked_command_asks_and_stays_blocked(box):
    r = box.run("run_command", {"command": "echo draussen"})
    assert not r.ok and "write protection" in r.text and [k for k, _ in box.fragen] == ["sandbox"]
    box.run("run_command", {"command": "echo draussen"})
    assert len(box.fragen) == 1                                  # derselbe Befehl fragt im Auftrag nicht noch einmal


def test_allowed_once_without_protection(box):
    box.antwort = "ja"
    r = box.run("run_command", {"command": "echo draussen"})
    assert r.ok and "draussen" in r.text and "allowed this run" in r.text and len(Falsch.starts) == 1
    box.run("run_command", {"command": "echo wieder draussen"})
    assert len(box.fragen) == 2                                  # gilt nur für diesen einen Lauf


def test_ordinary_failure_does_not_ask(box):
    r = box.run("run_command", {"command": f"{PY} -c \"raise SystemExit(3)\""})
    assert not r.ok and not box.fragen


def test_never_silently_without_protection(box, monkeypatch):
    def geht_nicht(root):
        raise ab.AbschottungFehler("Das Laufwerk kennt keine Zugriffsrechte.")
    monkeypatch.setattr(ab, "fuer", geht_nicht)
    for name in ("run_command", "start_program"):
        r = box.run(name, {"command": "echo hallo"})
        assert not r.ok and "Not run" in r.text and "Laufwerk" in r.text
    box.schutz_nein.clear()
    box.antwort = "ja"
    assert box.run("run_command", {"command": "echo hallo"}).ok


def test_off_by_default(box, monkeypatch):
    from kern.config import DEFAULTS
    assert DEFAULTS["sandbox"] is False
    box.settings.update(sandbox=False)
    assert box.run("run_command", {"command": "echo draussen"}).ok and not Falsch.starts


def test_hard_links_and_git_programs_are_noticed(tmp_path):
    (tmp_path / "p" / ".git" / "hooks").mkdir(parents=True)
    f = tmp_path / "original.txt"
    f.write_text("x")
    assert ab.verlinkt(tmp_path / "p") is None
    os.link(f, tmp_path / "p" / "kopie.txt")
    assert ab.verlinkt(tmp_path / "p") == "kopie.txt"
    cfg = tmp_path / "p" / ".git" / "config"
    cfg.write_text("[core]\n\tbare = false\n")
    a = ab.git_stand(tmp_path / "p")
    cfg.write_text("[core]\n\tbare = false\n[remote \"origin\"]\n\turl = https://x\n")
    assert ab.git_stand(tmp_path / "p") == a                      # harmlos
    cfg.write_text("[core]\n\tfsmonitor = boese.exe\n")
    b = ab.git_stand(tmp_path / "p")
    assert b != a
    (tmp_path / "p" / ".git" / "hooks" / "pre-commit").write_text("x")
    assert ab.git_stand(tmp_path / "p") != b


@pytest.mark.skipif(os.name != "nt", reason="nur Windows")
def test_real_task_writes_only_in_the_project(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    ort = Path.home() / f"aica_test_{secrets.token_hex(4)}"       # tmp_path taugt hier nicht, siehe test_abschottung.py
    p = ort / "projekt"
    p.mkdir(parents=True)
    monkeypatch.setattr(ab, "data_dir", lambda: ort / "daten")
    try:
        (p / "app.py").write_text("x = 1\n")
        ev = []
        be = FakeBackend([("run_command", {"command": "echo innen>innen.txt"}),
                          ("run_command", {"command": f"echo x>\"{ort / 'aussen.txt'}\""}),
                          ("start_program", {"command": f"{PY} -c \"import time; open('prog.txt','w').write('x'); time.sleep(60)\""}),
                          "Fertig."])
        ag = Agent(Project(str(p)), be, settings(tmp_path, permission_mode="alles", sandbox=True, selftest=False), ev.append)
        echt = ag.toolbox.ask
        # Vor dem Schreiben nach draußen fragt schon der Befehlsschutz. Auch nach einem Ja hält der Schreibschutz dicht
        ag.toolbox.ask = lambda kind, d: {"sandbox": "nein", "command": "ja"}.get(kind) or echt(kind, d)
        ag.run_turn("Lege die Datei innen.txt an")
        assert (p / "innen.txt").exists() and not (ort / "aussen.txt").exists(), ev
        assert (p / "prog.txt").exists(), ev
        assert ab._eigene_marke(ab._w().rechte(p)) is None and not ab._liste()      # nach dem Auftrag wieder normal
        assert not any("Schreibschutz ließ sich nicht" in str(e.get("text")) for e in ev)
    finally:
        ab._AKTIV.clear()
        shutil.rmtree(ort, ignore_errors=True)
