"""Projekt-Eichung: Aufgaben aus der Git-Historie, verdeckte Tests, Fortsetzen, vorsichtige Empfehlung."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from kern import beweis, compare, eichung, geplant, server
from kern.config import data_dir
from test_core import FakeBackend, settings

GEHEIM = "assert steuer(100) == 19"


def _git(d, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *a], cwd=d, check=True,
                   capture_output=True)


def _commit(d, text, **dateien):
    for name, inhalt in dateien.items():
        f = d / name.replace("__", ".")
        f.write_text(inhalt, encoding="utf-8", newline="\n")
    _git(d, "add", "-A")
    _git(d, "commit", "-q", "-m", text)


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "laden"
    d.mkdir()
    _git(d, "init", "-q")
    _commit(d, "Anfang", preis__py="def netto(x):\n    return x\n", test_preis__py="from preis import netto\ndef test_netto():\n    assert netto(1) == 1\n")
    _commit(d, "Steuer berechnen\n\nDer Satz beträgt 19 %.", preis__py="def netto(x):\n    return x\n\n\ndef steuer(betrag):\n    return round(betrag * 0.19, 2)\n",
            test_preis__py=f"from preis import netto, steuer\ndef test_netto():\n    assert netto(1) == 1\ndef test_steuer():\n    {GEHEIM}\n")
    _commit(d, "Nur aufgeräumt", preis__py="# Preise\ndef netto(x):\n    return x\n\n\ndef steuer(betrag):\n    return round(betrag * 0.19, 2)\n",
            test_preis__py=f"# Tests\nfrom preis import netto, steuer\ndef test_netto():\n    assert netto(1) == 1\ndef test_steuer():\n    {GEHEIM}\n")
    _commit(d, "Lies mich", README__md="Laden\n")
    return d


@pytest.fixture
def aktiv(repo, monkeypatch):
    eichung.finden(repo, lambda s: None, lambda: False)
    eichung.aendern(repo, "p01", bestaetigt=True)
    monkeypatch.setattr(eichung, "AKTIV", repo)
    return repo


def test_only_commits_whose_tests_prove_the_change_become_tasks(repo):
    vorher = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
    assert [c["betreff"] for c in eichung.kandidaten(repo)] == ["Nur aufgeräumt", "Steuer berechnen"]
    r = eichung.finden(repo, lambda s: None, lambda: False)
    assert r == {"gefunden": 1, "geprueft": 2}                  # „Nur aufgeräumt“ besteht auch ohne die Änderung
    t = eichung.aufgaben(repo)[0]
    assert t["titel"] == "Steuer berechnen" and not t["bestaetigt"] and "`steuer` (preis.py)" in t["auftrag"] and "19 %" in t["auftrag"]
    assert eichung.load(repo) == []                             # erst nach der Bestätigung
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout == vorher
    assert len(subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True, text=True).stdout.splitlines()) == 1
    assert not list((data_dir() / "eichung").iterdir())


def test_model_sees_neither_history_nor_hidden_tests(aktiv, tmp_path):
    task = compare.tasks_for("projekt")[0]
    assert "commit" not in task
    dest = tmp_path / "arbeit" / task["id"]
    be = FakeBackend([("read_file", {"path": "test_preis.py"}), ("run_command", {"command": "git log --oneline"}), "Fertig."])
    r = compare.run_task(be, settings(tmp_path), "m", task, dest, lambda: False, 120)
    gesehen = json.dumps([m for c in be.calls for m in (c if isinstance(c, list) else c.get("messages", []))], ensure_ascii=False, default=str) \
        if getattr(be, "calls", None) else (dest.parent / f"{task['id']}_verlauf.json").read_text(encoding="utf-8")
    assert GEHEIM not in gesehen and "Nur aufgeräumt" not in gesehen
    assert not (dest / ".git").exists() and not r["ok"]         # ohne Lösung scheitern die verdeckten Tests


def test_right_solution_passes_the_hidden_tests(aktiv, tmp_path):
    task = compare.tasks_for("projekt")[0]
    be = FakeBackend([("write_file", {"path": "preis.py", "content": "def netto(x):\n    return x\ndef steuer(b):\n    return b * 19 / 100\n"}), "Fertig."])
    assert compare.run_task(be, settings(tmp_path), "m", task, tmp_path / "a" / "x", lambda: False, 120)["ok"]


def _run(modelle, stopp=lambda: False, **kw):
    be = FakeBackend([])
    be.warmup = lambda *a, **k: None
    return compare.run(be, {"num_ctx": 8192, "ctx_auto": False}, modelle, lambda e: None, stopp, suite="projekt", **kw)


def test_stopped_calibration_continues(aktiv, monkeypatch):
    gelaufen, halt = [], []

    def lauf(backend, st, model, task, *a, **k):
        gelaufen.append(model)
        if len(gelaufen) == 3:
            halt.append(1)                                     # der dritte Lauf wird mittendrin abgebrochen
        return {"id": task["id"], "task": "x", "ok": True, "seconds": 1, "out_tokens": 0}
    monkeypatch.setattr(compare, "run_task", lauf)
    _run(["a", "b"], lambda: bool(halt), repeats=2)
    assert gelaufen == ["a", "a", "b"] and not (eichung.ordner(aktiv) / "ergebnis.json").exists()
    halt.clear()
    r = _run(["a", "b"], repeats=2)
    assert gelaufen == ["a", "a", "b", "b", "b"] and [x["attempts"] for x in r] == [2, 2]
    assert (eichung.ordner(aktiv) / "ergebnis.json").exists() and not (eichung.ordner(aktiv) / "stand.json").exists()
    assert "projekt" not in compare.measured().get("a", {})    # ein einzelnes Projekt ist keine allgemeine Messung


def test_changed_task_starts_from_scratch(aktiv):
    s = eichung.Zwischenstand(aktiv, "1", eichung.load(aktiv))
    s.merke("a", "projekt_p01", 1, {"ok": True})
    assert eichung.Zwischenstand(aktiv, "1", eichung.load(aktiv)).hole("a", "projekt_p01", 1)
    assert not eichung.Zwischenstand(aktiv, "2", eichung.load(aktiv)).laeufe
    eichung.aendern(aktiv, "p01", "Anderer Auftrag")
    assert not eichung.Zwischenstand(aktiv, "1", eichung.load(aktiv)).laeufe


def _erg(name, muster, sek=60):
    return {"model": name, "eintrag": name, "solved": sum(muster), "attempts": len(muster),
            "tasks": [{"id": f"p{i}", "ok": bool(x), "seconds": sek, "sprache": "Python"} for i, x in enumerate(muster)]}


@pytest.mark.parametrize("a, b, art, modell", [
    (_erg("a", [1] * 8), _erg("b", [0] * 4 + [1] * 4), "sieger", "a"),              # 4 zu 0
    (_erg("a", [1] * 6 + [0] * 2), _erg("b", [0, 0, 0] + [1] * 3 + [0] * 2), "keiner", "a"),   # 3 zu 0 kann Zufall sein
    (_erg("a", [1] * 8, 100), _erg("b", [1] * 8, 50), "tempo", "b"),
    (_erg("a", [1] * 4), _erg("b", [0] * 4), "wenig", None),
    (_erg("a", [0] * 8), _erg("b", [0] * 8), "keiner", None)])
def test_recommendation_is_careful(a, b, art, modell):
    w = eichung.auswerten([a, b])
    assert (w["art"], w["modell"]) == (art, modell)
    assert w["zweites"] == ({"a": "b", "b": "a"}[modell] if modell else None)


def test_shared_text_contains_nothing_private():
    r = _erg("qwen3:8b", [1] * 6)
    for t in r["tasks"]:
        t["task"] = "Geheimer Titel"
        t["detail"] = "C:/Kunden/Meier"
    text = eichung.teilen([r, _erg("b", [0] * 6)], "0.30.0", "RTX 4090")
    assert "qwen3:8b | 6 / 6" in text and "Geheim" not in text and "Meier" not in text


def test_task_text_reveals_no_solution():
    d = {"betreff": "Steuer", "text": "", "code": ["a.py", "neu.py"], "tests": ["test_a.py"],
         "alt": {"a.py": b"x = 1\n", "neu.py": None, "test_a.py": None},
         "neu": {"a.py": b"x = 1\ndef steuer(betrag):\n    return round(betrag * 0.19, 2)\n", "neu.py": b"WERT = 1\n",
                 "test_a.py": b"from a import steuer\n"}}
    roh = ("<think>geheim</think>Die Steuer wird berechnet.\nNutze return round(betrag * 0.19, 2) dafuer.\n"
           "```python\nx\n```\nSiehe 1a2b3c4d5e.")
    text = eichung.ergaenzen(eichung.bereinigen(roh, d), d)
    assert "Die Steuer wird berechnet." in text and "round(" not in text and "geheim" not in text and "1a2b3c4d5e" not in text
    assert "`steuer` (a.py)" in text and "`neu.py`" in text and "WERT" not in text


def _app(tmp_path, repo, **st):
    be = FakeBackend([])
    be.list_models = lambda: [{"name": n} for n in ("a", "b", "x:cloud")]
    be.think = True
    app = server.App(settings(tmp_path, model="b", **st))
    app.backend, app.warmup = be, lambda *a, **k: None
    app.open_project(str(repo))
    ende = time.time() + 20
    while app.indexing and time.time() < ende:
        time.sleep(0.02)
    return app


def test_profile_is_applied_only_on_request_and_offered_on_opening(aktiv, tmp_path, monkeypatch):
    app = _app(tmp_path, aktiv)
    monkeypatch.setattr(eichung, "MIN_AUFGABEN", 1)
    eichung.ergebnis_sichern(aktiv, [{**_erg("a (ohne Nachdenken)", [1] * 4), "eintrag": "a" + compare.NOTHINK}, _erg("b", [0] * 4)], "0.30.0")
    alle = {"a", "b"}
    i = app.eichung.info(alle)
    assert i["auswertung"]["modell"] == "a" + compare.NOTHINK and i["angebot"] is None and app.settings["model"] == "b"
    app.eichung.uebernehmen()
    assert app.settings["model"] == "a" and app.settings["think"] is False
    app.settings.update(model="b")
    assert app.eichung.info(alle)["angebot"] and not app.eichung.info({"b"})["angebot"]
    app.eichung.still()
    assert not app.eichung.info(alle)["angebot"]
    eichung.aendern(aktiv, "p01", "Neu")                       # andere Aufgaben: altes Ergebnis zählt nicht mehr
    assert app.eichung.info(alle)["auswertung"] is None


def test_search_blocks_other_work_and_reports(repo, tmp_path):
    app = _app(tmp_path, repo)
    app.settings.update(model="")
    app.eichung.suchen()
    with pytest.raises(ValueError):
        app.eichung.suchen()
    ende = time.time() + 60
    while app.comparing and time.time() < ende:
        time.sleep(0.05)
    assert not app.eichung.fehler and len(app.eichung.info(set())["aufgaben"]) == 1


def test_second_night_attempt_uses_the_second_best_model(aktiv, tmp_path):
    app = _app(tmp_path, aktiv)
    k = eichung.schluessel(aktiv)
    app.settings.update(projektprofile={k: {"modell": "b", "zweites": "a" + compare.NOTHINK}})
    assert eichung.zweites_modell(app, aktiv, "b") == ("a", False)
    assert eichung.zweites_modell(app, aktiv, "anderes") is None
    app.settings.update(projektprofile={k: {"modell": "b", "zweites": "x:cloud"}})
    assert eichung.zweites_modell(app, aktiv, "b") is None     # kein Code ungefragt in die Cloud
