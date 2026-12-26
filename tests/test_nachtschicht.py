"""Sprint 24, Etappe 2: mehrere Versuche je geplantem Auftrag, weiter nur nach einem Fehlschlag."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import beweis, geplant, wach  # noqa: E402
from test_geplant import EDIT, NACHTS, app, fertig, git, plan, ts  # noqa: E402, F401


def befund(status, **kw):
    return {"status": status, "art": "tests", "grund": "", "vorher": {"tests": 1, "rot": 1, "fehlt": 0, "beispiele": []},
            "gegenprobe": {"geprueft": 4, "erkannt": 4, "offen": [], "grund": ""}, "alte_tests": [], "anforderungen": [],
            "umbau": False, "dateien": ["app.py"], "sekunden": 0.1, **kw}


def setze(n):
    return ("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": f"x = {n}"})


@pytest.fixture
def urteile(monkeypatch):
    """Befunde der Reihe nach vorgeben; ohne Tests im Projekt gäbe es sonst keine Vorlage."""
    liste = []
    monkeypatch.setattr(beweis, "vorlage", lambda *a: object())
    monkeypatch.setattr(beweis, "pruefen", lambda v, stopp=None: liste.pop(0))
    return liste


def leer(status="nicht", **kw):
    """Die Tests bestehen auch ohne die Änderung."""
    return befund(status, vorher={"tests": 1, "rot": 0, "fehlt": 0, "beispiele": []}, **kw)


def zweige(app):  # noqa: F811
    return [b for b in git(app.root, "branch", "--format=%(refname:short)").split() if b != "main"]


# ---------------------------------------------------------------- Auswahl
def test_empty_tests_start_another_attempt_and_the_next_one_counts(app, urteile):  # noqa: F811
    urteile += [leer(), befund("belegt")]
    plan(app, [setze(2), "Eins.", setze(3), "Zwei.", setze(4), "Drei."], versuche=3)
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["beweis"] == "belegt" and last["gewaehlt"] == 2 and [v["beweis"] for v in last["versuche"]] == ["nicht", "belegt"]
    assert git(app.root, "show", f"{last['branch']}:app.py") == "x = 3\n"        # frisch vom selben Stand, nicht auf Versuch 1 aufgebaut
    assert zweige(app) == [last["branch"]] and (app.root / "app.py").read_text() == "x = 1\n"
    assert len(git(app.root, "worktree", "list").splitlines()) == 1
    eins, zwei = (app.sessions.load(v["sid"]) for v in last["versuche"])
    assert eins["events"][-1]["gewaehlt"] == 2 and eins["events"][-1]["branch"] is None and "discarded" in eins["history"][-1]["content"]
    assert zwei["title"].endswith("(Versuch 2)") and "show nothing" in json.dumps(zwei["history"])
    assert any(e["type"] == "beweis" for e in zwei["events"]) and last["sid"] == zwei["id"]


def test_best_attempt_stays_when_none_succeeds(app, urteile):  # noqa: F811
    urteile += [leer(), leer(), leer()]
    plan(app, [setze(2), "Eins.", setze(3), "Zwei.", setze(4), "Drei."], versuche=3)
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["gewaehlt"] == 1 and last["gelungen"] is False and len(last["versuche"]) == 3
    assert git(app.root, "show", f"{last['branch']}:app.py") == "x = 2\n" and zweige(app) == [last["branch"]]


@pytest.mark.parametrize("b", [
    befund("teilweise", vorher={"tests": 1, "rot": 0, "fehlt": 1, "beispiele": []}, gegenprobe={"geprueft": 12, "erkannt": 7, "offen": [], "grund": ""}),
    befund("nicht", vorher={"tests": 1, "rot": 0, "fehlt": 1, "beispiele": []}, gegenprobe={"geprueft": 12, "erkannt": 2, "offen": [], "grund": ""}),
    befund("teilweise", alte_tests=["t"]),
    leer("teilweise", umbau=True),
    leer("unpruefbar"),
])
def test_first_finished_attempt_counts(app, urteile, b):  # noqa: F811
    """Gesehen 26.12.2026: Zwei richtige erste Lösungen wurden durch falsche ersetzt, deren Tests mehr Fehler bemerkten."""
    urteile += [b, befund("belegt")]
    plan(app, [setze(2), "Eins.", setze(3), "Zwei."], versuche=3)
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert len(last["versuche"]) == 1 and last["gelungen"] and git(app.root, "show", f"{last['branch']}:app.py") == "x = 2\n"


def test_attempt_without_a_change_starts_another_one(app, urteile):  # noqa: F811
    urteile += [befund("belegt")]
    plan(app, ["Es gibt nichts zu tun.", setze(3), "Zwei."], versuche=3)
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["gewaehlt"] == 2 and len(last["versuche"]) == 2 and last["gelungen"]
    assert "without changing any file" in json.dumps(app.sessions.load(last["sid"])["history"])


def test_commit_during_the_night_does_not_change_the_start(app, urteile, monkeypatch):  # noqa: F811
    def pruefen(v, stopp=None):
        if not (app.root / "neu.py").exists():
            (app.root / "neu.py").write_text("n = 1\n")
            git(app.root, "add", "neu.py")
            git(app.root, "commit", "-q", "-m", "nachts")
        return leer()
    monkeypatch.setattr(beweis, "pruefen", pruefen)
    plan(app, [setze(2), "Eins.", setze(3), "Zwei."], versuche=2)
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert "neu.py" not in git(app.root, "ls-tree", "--name-only", last["branch"]).split()


# ---------------------------------------------------------------- einmal heute Nacht
def test_window_once_and_over_midnight():
    n = ts(2026, 3, 2, 18)
    assert geplant.fenster("22:00", "06:00", n) == (ts(2026, 3, 2, 22), ts(2026, 3, 3, 6))
    assert geplant.fenster("02:00", "06:00", n) == (ts(2026, 3, 3, 2), ts(2026, 3, 3, 6))
    assert geplant.fenster("22:00", "06:00", ts(2026, 3, 3, 1)) == (ts(2026, 3, 2, 22), ts(2026, 3, 3, 6))      # läuft schon
    assert geplant.fenster("22:00", "06:00", ts(2026, 3, 3, 5, 55)) == (ts(2026, 3, 3, 22), ts(2026, 3, 4, 6))  # lohnt nicht mehr


def test_once_runs_once_and_is_never_caught_up_late(app, urteile):  # noqa: F811
    urteile += [befund("belegt")]
    jid = plan(app, [setze(2), "Fertig."], kind="einmal", until="06:00", versuche=2)
    assert not app.geplant.tick(ts(2026, 3, 2, 23)) and app.geplant.ansicht(NACHTS - 3600)["jobs"][0]["next"] == ts(2026, 3, 3, 2)
    assert not app.geplant.tick(ts(2026, 3, 3, 5, 55)) and app.geplant.ansicht(ts(2026, 3, 3, 9))["jobs"][0]["verpasst"]
    app.geplant._setzen(jid, ende=time.time() + 7200)                   # das Ende zählt in echter Zeit
    assert app.geplant.tick(NACHTS)
    fertig(app)
    j = app.geplant._job(jid)
    assert not j["enabled"] and j["zwischen"] is None and not app.geplant.tick(NACHTS + 86400)


def test_no_new_attempt_shortly_before_the_end(app, urteile):  # noqa: F811
    urteile += [leer()]
    jid = plan(app, [setze(2), "Eins."], kind="einmal", until="06:00", versuche=3)
    app.geplant._setzen(jid, ende=time.time() + 300, am=1.0, stand=0.0)
    with app.geplant.lock:
        app.geplant._start(app.geplant._job(jid), time.time(), weiter=True)
    assert len(fertig(app)["versuche"]) == 1


def test_continues_after_a_hard_crash(app, urteile):  # noqa: F811
    urteile += [befund("belegt")]
    jid = plan(app, [setze(3), "Zwei."], kind="einmal", until="06:00", versuche=3)
    ab = git(app.root, "rev-parse", "HEAD").strip()
    git(app.root, "branch", "ai/geplant-alt-20260303-0201")
    eins = {"nr": 1, "sid": "s1", "status": "fertig", "text": "", "branch": "ai/geplant-alt-20260303-0201", "commit": "x",
            "base": "main", "note": "", "befund": leer(), "sekunden": 5, "modell": "m", "dateien": 1, "abgelehnt": []}
    app.geplant._setzen(jid, enabled=False, ende=time.time() + 7200, last={"start": 1, "status": "läuft", "sid": "s1", "text": ""},
                        zwischen={"neustarts": 0, "ab": ab, "versuche": [eins]})
    assert app.geplant.tick()
    last = fertig(app)
    assert last["gewaehlt"] == 2 and last["beweis"] == "belegt" and zweige(app) == [last["branch"]]
    # nach zwei Neustarts ist Schluss, sonst liefe ein Auftrag, der die App abstürzen lässt, die ganze Nacht
    app.geplant._setzen(jid, last={"start": 1, "status": "läuft", "sid": "s1", "text": ""}, zwischen={"neustarts": 2, "ab": ab, "versuche": []})
    assert not app.geplant.tick() and app.geplant.ansicht()["jobs"][0]["last"]["label"] == "gestoppt"


def test_form_rejects_wrong_values(app):  # noqa: F811
    for bad in ({"versuche": 4}, {"versuche": 0}, {"versuche": "2"}, {"kind": "einmal"}, {"kind": "einmal", "until": "02:00"}):
        with pytest.raises(ValueError):
            plan(app, [], **bad)
    jid = plan(app, [], mode="lesen", versuche=3)
    assert app.geplant._job(jid)["versuche"] == 1                       # nur lesen: nichts auszuwählen


# ---------------------------------------------------------------- Morgenbericht
def test_accept_and_discard(app, urteile):  # noqa: F811
    urteile += [befund("belegt")] * 2
    jid = plan(app, [EDIT, "Fertig."])
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert last["da"]
    (app.root / "app.py").write_text("x = 9\n", encoding="utf-8")
    with pytest.raises(ValueError, match="offene Änderungen"):
        app.geplant_uebernehmen(jid)
    git(app.root, "commit", "-qam", "eigene Zeile")
    with pytest.raises(ValueError, match="passt nicht mehr"):
        app.geplant_uebernehmen(jid)
    assert (app.root / "app.py").read_text(encoding="utf-8") == "x = 9\n" and not git(app.root, "status", "--porcelain")
    git(app.root, "reset", "-q", "--hard", "HEAD~1")
    assert app.geplant_uebernehmen(jid)["art"] == "zusammen" and (app.root / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    res = app.geplant.verwerfen(jid)
    assert res["commit"] and not zweige(app)
    with pytest.raises(ValueError, match="keinen Zweig"):
        app.geplant.verwerfen(jid)
    with pytest.raises(geplant.GitError):
        geplant.zweig_loeschen(app.root, "main")


def test_accept_on_github_main_only_switches(app, urteile):  # noqa: F811
    urteile += [befund("belegt")]
    git(app.root, "remote", "add", "origin", "https://github.com/demo/x.git")
    git(app.root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(app.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    jid = plan(app, [EDIT, "Fertig."])
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert app.geplant_uebernehmen(jid) == {"art": "gewechselt", "zweig": last["branch"]}
    assert git(app.root, "show", "main:app.py") == "x = 1\n"
    with pytest.raises(ValueError):
        app.geplant.verwerfen(jid)                                      # der Zweig ist gerade geöffnet
    assert zweige(app) == [last["branch"]]


# ---------------------------------------------------------------- mit echter Beweisprüfung
def test_real_proof_decides(app, monkeypatch):  # noqa: F811
    from test_beweis import OhneSchutz
    monkeypatch.setattr(beweis, "_abschottung", OhneSchutz)
    (app.root / "app.py").write_text("def f(a):\n    return a\n", encoding="utf-8")
    (app.root / "test_app.py").write_text("def test_da():\n    assert True\n", encoding="utf-8")
    git(app.root, "add", "-A")
    git(app.root, "commit", "-q", "-m", "Tests")
    neu = ("edit_file", {"path": "app.py", "old_text": "return a", "new_text": "return a * 2"})

    def test(z):
        return ("edit_file", {"path": "test_app.py", "old_text": "def test_da():", "new_text": f"{z}\n\n\ndef test_da():"})
    plan(app, [neu, test("def test_f():\n    assert True"), "Eins.",
               neu, test("from app import f\n\n\ndef test_f():\n    assert f(3) == 6"), "Zwei."], versuche=3, text="f soll verdoppeln, mit Test")
    assert app.geplant.tick(NACHTS)
    last = fertig(app)
    assert [v["beweis"] for v in last["versuche"]] == ["nicht", "belegt"] and "a * 2" in git(app.root, "show", f"{last['branch']}:app.py")
    assert not list((data := geplant.data_dir() / "beweis").glob("*")) or not data.exists()


@pytest.mark.skipif(os.name != "nt", reason="nur Windows")
def test_windows_stays_awake():
    with wach.halten():
        r = subprocess.run(["powercfg", "/requests"], capture_output=True, text=True, errors="replace")
        assert r.returncode or "python" in r.stdout.lower()             # ohne Adminrechte verweigert Windows die Auskunft


def test_staying_awake_never_gets_in_the_way(monkeypatch):
    monkeypatch.setattr(wach, "_befehl", lambda: ["gibt-es-nicht"])
    with wach.halten():
        pass
    assert datetime.now()
