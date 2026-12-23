"""Sprint 21, I2: geplante Aufträge – Zeitplan (nachgestellt) und Läufe mit Schein-Modell."""
import re
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import geplant, server  # noqa: E402
from kern.config import data_dir  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def ts(*a):
    return datetime(*a).timestamp()


def job(kind="taeglich", stand=0.0, **kw):
    return {"id": "a", "kind": kind, "time": "02:00", "days": [], "hours": 6, "enabled": True, "stand": stand, **kw}


# ---------------------------------------------------------------- Zeitplan
def test_daily_runs_once_and_catches_up_once():
    j = job(stand=ts(2026, 3, 2, 12))
    assert not geplant.faellig(j, ts(2026, 3, 3, 1, 59)) and geplant.faellig(j, ts(2026, 3, 3, 2, 0))
    assert geplant.naechster_termin(j, ts(2026, 3, 2, 12)) == ts(2026, 3, 3, 2)
    late = ts(2026, 3, 6, 9)                      # drei Nächte verpasst: ein Lauf, dann erst wieder nachts
    assert geplant.faellig(j, late)
    j["stand"] = late
    assert not geplant.faellig(j, late + 3600) and geplant.naechster_termin(j, late) == ts(2026, 3, 7, 2)
    assert not geplant.faellig({**j, "enabled": False}, ts(2026, 3, 9, 9))


def test_weekdays():
    j = job("wochentage", stand=ts(2026, 3, 6, 3), days=[0, 4])          # Montag und Freitag; 6.3.2026 ist ein Freitag
    assert not geplant.faellig(j, ts(2026, 3, 8, 23)) and geplant.faellig(j, ts(2026, 3, 9, 2, 1))
    assert geplant.naechster_termin(j, ts(2026, 3, 9, 2, 1)) == ts(2026, 3, 13, 2)


def test_every_x_hours():
    j = job("stunden", stand=1000.0)
    assert not geplant.faellig(j, 1000 + 6 * 3600 - 1) and geplant.faellig(j, 1000 + 6 * 3600)
    assert geplant.letzter_termin(j, 1000 + 20 * 3600) == 1000 + 18 * 3600


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Zeitzone lässt sich unter Windows nicht umstellen")
def test_daylight_saving(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        for start, ende in ((ts(2026, 3, 27, 12), ts(2026, 3, 31, 12)), (ts(2026, 10, 23, 12), ts(2026, 10, 27, 12))):
            j, runs, now = job(stand=start, time="02:30"), [], start
            while now < ende:                     # alle fünf Minuten nachsehen, über die Umstellung hinweg
                if geplant.faellig(j, now):
                    j["stand"] = now
                    runs.append(datetime.fromtimestamp(now))
                now += 300
            assert [r.day for r in runs] == sorted({r.day for r in runs}) and len(runs) == 4      # jede Nacht genau einmal
        t = ts(2026, 3, 28, 12)
        assert datetime.fromtimestamp(geplant.naechster_termin(job(time="02:30"), t)).hour == 3   # 02:30 gibt es nicht
    finally:
        monkeypatch.undo()
        time.tzset()


# ---------------------------------------------------------------- Läufe
def git(root, *a):
    return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b", *a], cwd=root, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


class Backend(FakeBackend):
    """Schein-Modell; hält auf Wunsch vor der ersten Antwort an."""

    def __init__(self, script):
        super().__init__(script)
        self.weiter, self.dran = threading.Event(), threading.Event()
        self.weiter.set()

    def warmup(self, *a):
        pass

    def status(self):
        return {"running": True, "version": "0"}

    def chat(self, *a):
        self.dran.set()
        while not self.weiter.wait(0.05):
            if a[-1] and a[-1]():
                break
        return super().chat(*a)


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "projekt"
    root.mkdir()
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".gitignore").write_text("node_modules/\n__pycache__/\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "core.autocrlf", "false")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Start")
    a = server.App(settings(tmp_path, auto_update=False, selftest=False, rule_review=False, permission_mode="alles",
                            github_token="ghp_" + "a1B2" * 9))
    a.root = root
    a._ctx_auto = lambda: False
    return a


def plan(app, script, mode="zweig", text="Setze x auf 2", **kw):
    app.backend = Backend(script)
    app.root_job = {"project": str(app.root), "text": text, "mode": mode, "kind": "taeglich", "time": "02:00", **kw}
    return app.geplant.sichern(app.root_job, now=ts(2026, 3, 2, 12))


NACHTS = ts(2026, 3, 3, 2, 1)


def fertig(app):
    app.geplant._thread.join(60)
    assert app.geplant.cur is None
    return app.geplant.ansicht(NACHTS + 60)["jobs"][0]["last"]


EDIT = ("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})


def test_branch_run_leaves_the_folder_alone(app):
    (app.root / "app.py").write_text("x = 1\nmeins = True\n", encoding="utf-8")       # offene Änderung des Nutzers
    (app.root / "notiz.txt").write_text("privat", encoding="utf-8")
    (app.root / "node_modules").mkdir()
    (app.root / "node_modules" / "p.js").write_text("1", encoding="utf-8")
    before, st = git(app.root, "status", "--porcelain"), dict(app.settings.values)
    plan(app, [("run_command", {"command": 'python -c "import os; print(os.listdir(\'node_modules\'))"'}), EDIT,
               ("run_command", {"command": "git push origin main"}), "Erledigt."])
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["status"] == "fertig" and re.fullmatch(r"ai/geplant-[a-z]+-[a-z]+(-[a-z]+)?-\d{8}-\d{4}(-\d+)?", last["branch"])
    assert git(app.root, "branch", "--show-current").strip() == "main" and git(app.root, "status", "--porcelain") == before
    assert (app.root / "app.py").read_text(encoding="utf-8") == "x = 1\nmeins = True\n"
    assert git(app.root, "show", f"{last['branch']}:app.py") == "x = 2\n"
    assert git(app.root, "log", "--format=%s", "main").split() == ["Start"]
    assert git(app.root, "diff", "--name-only", "main", last["branch"]).split() == ["app.py"]     # keine Pakete, keine Notiz
    assert len(git(app.root, "worktree", "list").splitlines()) == 1 and not list((data_dir() / "geplant").glob("*/*"))
    assert "offenen Änderungen" in last["note"] and dict(app.settings.values) == st
    chat = app.sessions.load(last["sid"])
    assert chat["title"] == "Geplant: Setze x auf 2" and chat["project"] == str(app.root) and not chat["undo"]
    rep = chat["events"][-1]
    assert rep["type"] == "geplant_bericht" and rep["branch"] == last["branch"] and "git push" in rep["abgelehnt"][0]["schritt"]
    assert "p.js" in json.dumps(chat["events"]) and "NOT in the files" in chat["history"][-1]["content"]
    assert "ghp_" not in json.dumps(chat) + geplant.Geplant._datei().read_text(encoding="utf-8")
    assert not app.geplant.tick(NACHTS + 600)                 # für diese Nacht erledigt


def test_no_changes_no_branch_and_read_only(app):
    plan(app, ["Alles gut."], text="Führe die Tests aus")
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["branch"] is None and git(app.root, "branch", "--list").split() == ["*", "main"]
    jid = app.geplant.ansicht()["jobs"][0]["id"]
    app.geplant.loeschen(jid)
    plan(app, [EDIT, ("run_command", {"command": "echo hallo > neu.txt"}), "Nur gelesen."], mode="lesen", text="Setze x auf 2")
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["text"] == "Nur gelesen." and (app.root / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert not (app.root / "neu.txt").exists() and app.sessions.load(last["sid"])["mode"] == "chat"


def test_waits_for_other_work_and_keeps_the_open_chat(app):
    app.open_project(str(app.root))
    for _ in range(100):
        if app.agent:
            break
        time.sleep(0.05)
    sid, agent = app.session_id, app.agent
    plan(app, ["Antwort."], mode="lesen")
    app.agent.busy = True
    assert not app.geplant.tick(NACHTS) and app.geplant.ansicht(NACHTS)["jobs"][0]["waiting"]
    app.agent.busy = False
    app.backend.weiter.clear()
    assert app.geplant.tick(NACHTS + 5 * 3600)               # später, aber nur einmal
    assert app.backend.dran.wait(20)
    assert app.session_id == sid and app.agent is agent and not app.agent.busy and not app.bus.log[1:]
    for f in (lambda: app.chat("Hallo"), lambda: app.geplant.jetzt("x"), lambda: app.compare_start(["test-model"])):
        with pytest.raises(ValueError, match="geplante Auftrag"):
            f()
    run = app.geplant.cur["sid"]
    for f in (app.open_session, app.delete_session):
        with pytest.raises(ValueError, match="läuft noch"):
            f(run)
    app.backend.weiter.set()
    assert fertig(app)["status"] == "fertig" and not app.geplant.tick(NACHTS + 6 * 3600)
    app.open_session(run)
    assert app.session_id == run


def test_stop_keeps_finished_work_on_the_branch(app):
    jid = plan(app, [EDIT, "Nie."])
    b = app.backend
    orig, zweite = b.chat, []

    def chat(*a):
        if len(b.seen) == 1:
            b.dran.clear()
            b.weiter.clear()
            zweite.append(1)
        return orig(*a)
    b.chat = chat
    app.geplant.jetzt(jid, NACHTS)
    while not zweite or not b.dran.is_set():             # erst in der zweiten Antwort stoppen
        time.sleep(0.02)
    app.geplant.beenden(30)
    last = fertig(app)
    assert last["status"] == "abgebrochen" and git(app.root, "show", f"{last['branch']}:app.py") == "x = 2\n"


def test_leftover_copy_after_a_crash_is_rescued(app):
    jid = plan(app, ["Nichts zu tun."])
    ordner = geplant.Geplant._ordner({"id": jid, "project": str(app.root)})
    k = geplant.kopie_anlegen(app.root, ordner, "Setze x auf 2", NACHTS - 86400)
    (ordner / "app.py").write_text("x = 5\n", encoding="utf-8")
    (ordner / ".env").write_text("KEY=1", encoding="utf-8")
    app.geplant._setzen(jid, last={"start": NACHTS - 86400, "status": "läuft", "sid": "x", "text": ""})
    assert app.geplant.ansicht()["jobs"][0]["last"]["label"] == "gestoppt"
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert k["branch"] in last["note"] and git(app.root, "show", f"{k['branch']}:app.py") == "x = 5\n"
    assert ".env" not in git(app.root, "ls-tree", "--name-only", k["branch"]) and not ordner.exists()


def test_errors_are_shown_not_hidden(app):
    plan(app, [])
    app.backend.status = lambda: {"running": False}
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["status"] == "fehler" and "nicht erreichbar" in last["text"] and last["sid"] is None
    assert git(app.root, "branch", "--list").split() == ["*", "main"]
    assert not app.geplant.tick(NACHTS + 60)                 # nicht in Dauerschleife


def test_form_checks_and_schedule_changes(app, tmp_path):
    leer = tmp_path / "ohne-git"
    leer.mkdir()
    ok = {"project": str(app.root), "text": "Prüfe", "mode": "lesen", "kind": "taeglich", "time": "02:00"}
    for bad in ({"text": " "}, {"project": str(tmp_path / "fehlt")}, {"project": ""}, {"project": str(Path.home())}, {"mode": "alles"},
                {"kind": "x"}, {"time": "25:00"}, {"kind": "stunden", "hours": 0}, {"kind": "wochentage", "days": []},
                {"project": str(leer), "mode": "zweig"}, {"id": "gibtsnicht"}):
        with pytest.raises(ValueError):
            app.geplant.sichern({**ok, **bad})
    t = ts(2026, 3, 2, 12)
    jid = app.geplant.sichern(ok, now=t)
    app.geplant.sichern({**ok, "id": jid, "time": "01:00"}, now=NACHTS)       # neue Zeit liegt schon hinter uns: nicht nachholen
    assert not app.geplant.tick(NACHTS)
    app.geplant.schalten(jid, False, now=NACHTS)
    assert app.geplant.ansicht()["jobs"][0]["next"] is None and not app.geplant.tick(NACHTS + 9 * 86400)
    app.geplant.schalten(jid, True, now=NACHTS + 9 * 86400)
    assert not app.geplant.tick(NACHTS + 9 * 86400 + 60)
    app.geplant.loeschen(jid)
    assert app.geplant.ansicht()["jobs"] == []


def test_damaged_file_and_clock_set_back(app):
    plan(app, ["ok"], mode="lesen")
    app.geplant._setzen(app.geplant.ansicht()["jobs"][0]["id"], stand=NACHTS + 400 * 86400)
    assert not app.geplant.tick(NACHTS) and app.geplant._laden()[0]["stand"] == NACHTS
    geplant.Geplant._datei().write_text("{kaputt", encoding="utf-8")
    assert app.geplant._laden() == [] and list(data_dir().glob("geplante_auftraege.json.defekt-*"))


def test_symlinked_packages_are_measured(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x").write_bytes(b"12345")
    assert geplant._groesse(tmp_path / "a") == 5
    if os.name != "nt":
        (tmp_path / "a" / "l").symlink_to(tmp_path)
        assert geplant._groesse(tmp_path / "a") >= 5


# ---------------------------------------------------------------- Zusammenspiel mit Sprint 19 und 20
def ereignisse(app, vor="", ende=""):
    from kern import hook_ereignisse as he, hooks
    (app.root / ".aica").mkdir(exist_ok=True)
    for rel, text in ((he.VOR, vor), (he.ENDE, ende)):
        if text:
            (app.root / rel).write_text(text, encoding="utf-8")
            hooks.trust_text(app.root, rel, text)


def test_approved_checks_also_hold_in_the_copy(app):
    """Die Freigaben gelten dem echten Projekt; die Kopie liegt woanders und kennt nicht committete Dateien nicht."""
    ereignisse(app, vor="*geheim*: python -c \"import sys; print('nicht erlaubt'); sys.exit(1)\"\n",
               ende="immer: python -c \"open('ende.txt','w').write('x')\"\n")
    plan(app, [("run_command", {"command": "echo geheim"}), EDIT, "Erledigt."])
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    ev = json.dumps(app.sessions.load(last["sid"])["events"], ensure_ascii=False)
    assert "abgelehnt: nicht erlaubt" in ev and "nicht freigegeben" not in ev
    assert git(app.root, "show", f"{last['branch']}:ende.txt") == "x" and not (app.root / "ende.txt").exists()


def test_read_only_run_starts_no_end_commands(app):
    ereignisse(app, ende="immer: python -c \"open('ende.txt','w').write('x')\"\n")
    plan(app, ["Nur gelesen."], mode="lesen", text="Was macht app.py?")
    assert app.geplant.tick(NACHTS)
    assert fertig(app)["status"] == "fertig" and not (app.root / "ende.txt").exists()


def test_skills_in_scheduled_runs(app):
    from kern import skills
    d = app.root / ".claude" / "skills" / "pruefen"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: pruefen\ndescription: Prüft das Projekt\n---\nGEHEIMZEILE", encoding="utf-8")
    jid = plan(app, ["Geprüft."], text="/pruefen alles")
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["status"] == "fehler", app.sessions.load(last["sid"])["events"]
    assert "nicht freigegeben" in last["text"] and not app.backend.seen
    s = next(x for x in skills.found(app.root) if x["name"] == "pruefen")
    skills.trust(app.root, s["id"], s["digest"])
    app.geplant.jetzt(jid, NACHTS + 60)
    assert fertig(app)["status"] == "fertig" and "GEHEIMZEILE" in json.dumps(app.backend.seen, default=str)


def test_review_can_be_scheduled(app):
    plan(app, ["KEINE FUNDE"], mode="lesen", text="/review alles")
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["status"] == "fertig" and "Keine Funde" in last["text"], last
