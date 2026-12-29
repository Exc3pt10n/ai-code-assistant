"""Beweisprüfung (Sprint 24, BP1–BP4): alter Stand, vorher/nachher, Gegenprobe, Urteil."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from kern import beweis, regeln, selbsttest
from kern.config import data_dir
from kern.project import Project

PY = "python"


class OhneSchutz:
    """Ersatz für den Schreibschutz von Windows: Die Fälle hier sind harmlos."""

    def __init__(self, root):
        self.root = root

    def umgebung(self, env, zwischenspeicher=True):
        return env

    def starten(self, befehl, env=None, cwd=None):
        return subprocess.Popen(befehl, shell=True, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, **({} if os.name == "nt" else {"start_new_session": True}))


def machen(tmp_path, alt, neu, befehl=f"{PY} -m pytest -q", text="", **kw):
    """Projekt im neuen Stand anlegen; alt/neu nennen nur, was der Auftrag geändert hat (None: gibt es nicht)."""
    root = tmp_path / "projekt"
    root.mkdir(exist_ok=True)
    for rel, inhalt in neu.items():
        if inhalt is not None:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(inhalt, encoding="utf-8", newline="")
    b = lambda d: {r: None if i is None else i.encode() for r, i in d.items()}      # noqa: E731
    geaendert = [r for r in neu if alt.get(r) != neu[r]]
    p = Project(str(root))
    return beweis.Vorlage(root=root, alt={r: b(alt).get(r) for r in geaendert}, neu={r: b(neu)[r] for r in geaendert},
                          dateien=p._list_paths(), art=kw.pop("art", "tests"), befehl=befehl, text=text,
                          env=dict(os.environ), **kw)


ALT = "def rabatt(preis, menge):\n    return preis * menge\n"
NEU = """def rabatt(preis, menge):
    if menge >= 10:
        return preis * menge * 0.9
    return preis * menge
"""
GUTE_TESTS = """from preis import rabatt
def test_ohne(): assert rabatt(10, 9) == 90
def test_mit(): assert rabatt(10, 10) == 90
def test_viel(): assert rabatt(10, 20) == 180
"""


def test_good_change_is_proven(tmp_path):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS})
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["status"] == "belegt", b
    assert b["vorher"]["tests"] == 3 and b["vorher"]["rot"] == 2 and b["vorher"]["fehlt"] == 0
    g = b["gegenprobe"]
    assert g["geprueft"] >= 3 and g["erkannt"] == g["geprueft"], g
    assert (tmp_path / "projekt" / "preis.py").read_text() == NEU           # das echte Projekt bleibt unberührt
    assert not list((data_dir() / "beweis").iterdir())                      # und die Kopie verschwindet


@pytest.mark.skipif(os.name == "nt", reason="unter Windows gibt es den Schreibschutz")
def test_without_write_protection_no_counter_check(tmp_path):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS})
    b = beweis.pruefen(v)
    assert b["status"] == "teilweise" and b["gegenprobe"]["geprueft"] == 0 and "Windows" in b["gegenprobe"]["grund"]


@pytest.mark.skipif(os.name != "nt", reason="Schreibschutz gibt es nur unter Windows")
def test_real_write_protection_on_windows(tmp_path):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS})
    b = beweis.pruefen(v)
    assert b["status"] == "belegt", b
    assert not list((data_dir() / "beweis").iterdir())


# Zehn absichtlich schlechte Fälle: keiner darf „hoch“ heißen (Abnahme von Etappe 1)
NEUE_FUNKTION = "def summe(a, b):\n    if a < 0:\n        return 0\n    return a + b\n"
SCHLECHT = {
    "immer_gruen": ({"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": "def test_x(): assert True\n"}),
    "prueft_nur_altes": ({"preis.py": ALT}, {"preis.py": NEU, "test_preis.py":
                         "from preis import rabatt\ndef test_x(): assert rabatt(1, 1) == 1\n"}),
    "nur_vorhanden": ({"preis.py": None}, {"preis.py": NEUE_FUNKTION, "test_preis.py":
                      "from preis import summe\ndef test_x(): assert callable(summe)\n"}),
    "ergebnis_ungeprueft": ({"preis.py": None}, {"preis.py": NEUE_FUNKTION, "test_preis.py":
                            "from preis import summe\ndef test_x(): summe(1, 2); summe(-1, 2)\n"}),
    "faengt_alles": ({"preis.py": ALT}, {"preis.py": NEU, "test_preis.py":
                     "from preis import rabatt\ndef test_x():\n    try:\n        assert rabatt(10, 10) == 90\n"
                     "    except AssertionError:\n        pass\n"}),
    "andere_datei": ({"preis.py": ALT}, {"preis.py": NEU, "test_andere.py":
                     "import json\ndef test_x(): assert json.loads('1') == 1\n"}),
    "keine_tests_geaendert": ({"preis.py": ALT, "test_preis.py": "from preis import rabatt\ndef test_x(): assert rabatt(1, 1) == 1\n"},
                              {"preis.py": NEU, "test_preis.py": "from preis import rabatt\ndef test_x(): assert rabatt(1, 1) == 1\n"}),
    "alter_test_verbogen": ({"preis.py": ALT, "test_preis.py": "from preis import rabatt\ndef test_x(): assert rabatt(10, 10) == 100\n"},
                            {"preis.py": NEU, "test_preis.py": GUTE_TESTS.replace("test_ohne", "test_x")}),
    "alter_test_geloescht": ({"preis.py": ALT, "test_alt.py": "from preis import rabatt\ndef test_y(): assert rabatt(10, 10) == 100\n"},
                             {"preis.py": NEU, "test_alt.py": None, "test_preis.py": GUTE_TESTS}),
    "vergleicht_mit_sich": ({"preis.py": None}, {"preis.py": NEUE_FUNKTION, "test_preis.py":
                            "from preis import summe\ndef test_x(): assert summe(1, 2) == summe(1, 2)\n"}),
}


@pytest.mark.parametrize("fall", SCHLECHT)
def test_bad_tests_are_never_proven(tmp_path, fall):
    v = machen(tmp_path, *SCHLECHT[fall])
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["status"] == ("teilweise" if fall.startswith("alter_test") else "nicht"), b
    if fall.startswith("alter_test"):
        assert b["alte_tests"], b


@pytest.mark.parametrize("erkannt,status", [(9, "belegt"), (8, "teilweise"), (6, "teilweise"), (5, "nicht")])
def test_new_function_is_only_low_when_most_bugs_go_unnoticed(erkannt, status):
    """Gesehen 26.12.2026: Sechs richtige Lösungen mit 7 oder 8 von 12 bemerkten Fehlern hießen „nicht belegt“."""
    b = {"vorher": {"rot": 0, "fehlt": 3}, "gegenprobe": {"geprueft": 12, "erkannt": erkannt}, "alte_tests": [], "anforderungen": []}
    assert beweis.urteil(b) == status


def test_missing_function_is_only_weak_evidence(tmp_path):
    """Fehlt die Funktion am alten Stand, scheitert auch ein leerer Test. Erst die Gegenprobe macht den Unterschied."""
    tests = "from preis import summe\ndef test_x(): assert summe(1, 2) == 3 and summe(-1, 2) == 0 and summe(0, 2) == 2\n"
    b = beweis.pruefen(machen(tmp_path, {"preis.py": None}, {"preis.py": NEUE_FUNKTION, "test_preis.py": tests}),
                       schutz_fuer=OhneSchutz)
    assert b["vorher"]["rot"] == 0 and b["vorher"]["fehlt"] == 1 and b["status"] == "belegt", b


def test_new_source_files_are_missing_in_the_old_state(tmp_path):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "neu.py": "X = 1\n", "test_preis.py": GUTE_TESTS})
    with beweis.Kopie(v, lambda: False) as k:
        assert (k.root / "neu.py").exists()
        k.stand(False, True)
        assert not (k.root / "neu.py").exists() and (k.root / "test_preis.py").exists()
        assert (k.root / "preis.py").read_text() == ALT


def test_refactoring_counts_existing_tests(tmp_path):
    test = "from preis import rabatt\ndef test_a(): assert rabatt(10, 9) == 90\ndef test_b(): assert rabatt(10, 10) == 90\n"
    umbau = "def rabatt(preis, menge):\n    summe = preis * menge\n    return summe * 0.9 if menge >= 10 else summe\n"
    v = machen(tmp_path, {"preis.py": NEU, "test_preis.py": test}, {"preis.py": umbau, "test_preis.py": test},
               text="Vereinfache die Funktion rabatt")
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["umbau"] and b["vorher"]["rot"] == 0 and b["status"] == "teilweise", b


def test_unittest_projects(tmp_path):
    tests = ("import unittest\nfrom preis import rabatt\nclass T(unittest.TestCase):\n"
             "    def test_ohne(self):\n        \"\"\"Mit Beschreibung\"\"\"\n        self.assertEqual(rabatt(10, 9), 90)\n"
             "    def test_mit(self):\n        self.assertEqual(rabatt(10, 10), 90)\n        self.assertEqual(rabatt(10, 20), 180)\n")
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": tests}, befehl=f"{PY} -m unittest")
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["status"] == "belegt" and b["vorher"]["tests"] == 2 and b["vorher"]["rot"] == 1, b


def test_selftest_with_rules(tmp_path):
    aufgabe = ("Ab 10 Stück gibt es 10 Prozent Rabatt. Unter 10 Stück bleibt der Preis gleich. "
               "Bei 20 Stück gilt derselbe Rabatt.")
    liste = regeln.split_rules(aufgabe)
    assert len(liste) == 3
    pruef = ('# R1\npruefe("ab zehn", lambda: rabatt(10, 10) == 90)\n# R2\npruefe("darunter", lambda: rabatt(10, 9) == 90)\n'
             '# R3\npruefe("zwanzig", lambda: rabatt(10, 20) == 180)\n')
    skript = selbsttest._PY_HELPER + "\nfrom preis import rabatt\n" + pruef + selbsttest._PY_END
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU}, befehl=selbsttest.command("_selbsttest.py", PY), text=aufgabe,
               art="selftest", regeln=liste, skript=("_selbsttest.py", skript))
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["status"] == "belegt" and b["art"] == "selftest", b
    assert [a["test"] for a in b["anforderungen"]] == ["ab zehn", "darunter", "zwanzig"]
    v.skript = ("_selbsttest.py", skript.replace("# R2\n", ""))
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["status"] == "teilweise" and not b["anforderungen"][1]["ok"]


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_javascript_before_and_after(tmp_path):
    test = ("const t = require('node:test'), a = require('node:assert'), {f} = require('./f.js');\n"
            "t('zehn', () => a.strictEqual(f(10), 9));\n")
    alt = "exports.f = (n) => n;\n"
    v = machen(tmp_path, {"f.js": alt}, {"f.js": "exports.f = (n) => n >= 10 ? n - 1 : n;\n", "f.test.js": test,
                                         "package.json": "{}"}, befehl="node --test")
    v.alt["package.json"] = v.neu["package.json"]
    b = beweis.pruefen(v, schutz_fuer=OhneSchutz)
    assert b["vorher"]["rot"] >= 1 and b["status"] == "teilweise" and "Python" in b["gegenprobe"]["grund"], b


def test_installed_packages_are_linked_and_survive(tmp_path):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS})
    paket = v.root / "node_modules" / "x"
    paket.mkdir(parents=True)
    (paket / "index.js").write_text("1")
    with beweis.Kopie(v, lambda: False) as k:
        assert (k.root / "node_modules" / "x" / "index.js").read_text() == "1"
        ordner = k.ordner
    assert not ordner.exists() and (paket / "index.js").read_text() == "1"
    # nach einem Absturz: Rest beim nächsten Start weg, Pakete noch da
    k = beweis.Kopie(v, lambda: False)
    k._anlegen()
    beweis.aufraeumen()
    assert k.ordner.exists()                                # frisch: gehört vielleicht einer zweiten App
    os.utime(k.ordner, (time.time() - 7200,) * 2)
    beweis.aufraeumen()
    assert not k.ordner.exists() and (paket / "index.js").exists()


@pytest.mark.skipif(os.name == "nt", reason="symbolische Verknüpfungen brauchen unter Windows Rechte")
def test_workspaces_are_reported_as_not_checkable(tmp_path):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS, "pakete/a/index.js": "1"})
    (v.root / "node_modules" / "@ich").mkdir(parents=True)
    (v.root / "node_modules" / "@ich" / "a").symlink_to(v.root / "pakete" / "a")
    b = beweis.pruefen(v)
    assert b["status"] == "unpruefbar" and "Workspaces" in b["grund"]


def test_red_or_slow_tests_are_not_checkable(tmp_path, monkeypatch):
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": "def test_x(): assert False\n"})
    assert beweis.pruefen(v)["status"] == "unpruefbar"
    monkeypatch.setattr(beweis, "ZEIT_LAUF", 2)
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": "import time\ndef test_x(): time.sleep(60)\n"})
    monkeypatch.setattr(beweis.Laeufer.lauf, "__defaults__", (None, 2, None, False))
    t0 = time.time()
    b = beweis.pruefen(v)
    assert b["status"] == "unpruefbar" and "Sekunden" in b["grund"] and time.time() - t0 < 30


def test_dangerous_functions_are_never_altered():
    text = ("import os\ndef weg(p, ja):\n    if ja == 1:\n        os.remove(p)\n    return True\n"
            "def harmlos(a):\n    return a + 1\n")
    zeilen = {z for z, _t, _r in beweis.stellen(text, set(range(1, 9)))}
    assert zeilen == {7}


def test_places_keep_valid_code_and_umlauts():
    text = 'def f(größe, ä):\n    # Kommentar == bleibt\n    if größe < 3 and not ä:\n        return größe * 2\n    return ä\n'
    funde = beweis.stellen(text, {2, 3, 4})
    neu = {t.strip() for _z, t, _r in funde}
    assert {"if größe >= 3 and not ä:", "if größe < 3 or not ä:", "if größe < 4 and not ä:", "if größe < 3 and ä:",
            "return größe / 2", "return None"} <= neu
    assert all(z != 2 and z != 5 for z, _t, _r in funde)
    for z, t, _r in funde:
        zeilen = text.split("\n")
        zeilen[z - 1] = t
        compile("\n".join(zeilen), "x", "exec")


def test_selection_is_stable_and_spread():
    moeglich = [("a.py", z, f"{z}-{i}", 0) for z in range(1, 11) for i in range(3)]
    a = beweis.auswahl(moeglich)
    assert a == beweis.auswahl(moeglich) and len(a) == 12 and len({m[1] for m in a}) == 10


def test_changed_lines():
    assert beweis.geaenderte_zeilen("a\nb\nc\nd\n", "a\nB\nc\nx\nd\n") == {2, 4}
    assert beweis.geaenderte_zeilen("", "a\nb") == {1, 2}
    assert beweis.geaenderte_zeilen("a\nb\n", "a\n") == set()


def test_template_from_agent(tmp_path):
    (tmp_path / "preis.py").write_text(NEU)
    (tmp_path / "test_preis.py").write_text(GUTE_TESTS)
    p = Project(str(tmp_path))
    p.refresh()
    ag = SimpleNamespace(project=p, settings={}, _selftest_src={}, toolbox=SimpleNamespace(
        changes=SimpleNamespace(originals={"preis.py": ALT.encode(), "test_preis.py": None}), _command_env=lambda c: {}))
    v = beweis.vorlage(ag, "x", {"check": "tests", "ok": True})
    assert v.alt["test_preis.py"] is None and v.neu["preis.py"].decode().splitlines() == NEU.splitlines() and "pytest" in v.befehl
    assert beweis.vorlage(ag, "x", {"check": "tests", "ok": False}) is None
    assert beweis.vorlage(ag, "x", {"check": "build", "ok": True}) is None
    ag.toolbox.changes.originals = {"test_preis.py": None}
    assert beweis.vorlage(ag, "x", {"check": "tests", "ok": True}) is None


def test_background_run_and_stop(tmp_path):
    ev, fertig = [], threading.Event()

    def emit(e):
        ev.append(e)
        if e["status"] != "läuft":
            offen.append(h.laeuft())
            fertig.set()
    offen = []
    h = beweis.Hintergrund(emit)
    v = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS})
    h.merken("t1", v)
    with pytest.raises(ValueError):
        h.starten("anderer")
    h.starten("t1")
    assert fertig.wait(60)
    assert offen == [False]                                 # mit der Meldung ist sie zu Ende: die nächste darf sofort beginnen
    assert [e["status"] for e in ev][0] == "läuft" and ev[-1]["vorher"]["rot"] == 2 and ev[-1]["turn"] == "t1"
    befund = h.letzter(["preis.py"])
    assert befund and not h.letzter(["preis.py", "fremd.py"]) and not h.letzter([])
    json.dumps(ev)                                          # wird so gespeichert
    text = beweis.markdown(befund)
    assert "Aussagekraft der Tests: " in text and "nicht ob der Code richtig ist" in text and "return" not in text
    (v.root / "preis.py").write_text("x = 1\n")
    assert h.letzter(["preis.py"]) is None                  # seit der Prüfung von Hand geändert
    langsam = machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": "import time\ndef test_x(): time.sleep(60)\n"})
    h.merken("t2", langsam)
    h.starten("t2")
    time.sleep(1.5)
    t0 = time.time()
    h.stoppen()
    assert time.time() - t0 < 15 and ev[-1]["status"] == "abgebrochen" and not h.laeuft()


# ---------------------------------------------------------------- in der App
def _auftrag(tmp_path, monkeypatch, **einstellungen):
    from kern.agent import Agent
    from kern.project import Project
    from test_core import FakeBackend, settings
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    wurzel = tmp_path / "laden"
    wurzel.mkdir()
    (wurzel / "preis.py").write_text(ALT)
    (wurzel / "test_preis.py").write_text("from preis import *\n\ndef test_da():\n    assert True\n")
    proj = Project(str(wurzel))
    proj.refresh()
    be = FakeBackend([("write_file", {"path": "preis.py", "content": NEU}),
                      ("write_file", {"path": "test_preis.py", "content": GUTE_TESTS + "def test_da():\n    assert True\n"}), "Fertig."])
    ev = []
    st = settings(tmp_path, permission_mode="alles", beweis=True)
    st.values.update(einstellungen)
    ag = Agent(proj, be, st, ev.append)
    ag.run_turn("Ändere preis.py: Rabatt richtig berechnen und Tests anpassen")
    return ag, ev


def _befunde(ev):
    return [e for e in ev if e["type"] == "beweis"]


def test_task_is_proven_in_the_background(tmp_path, monkeypatch):
    ag, ev = _auftrag(tmp_path, monkeypatch)
    ende = next(e for e in ev if e["type"] == "turn_end")
    assert ende["result"]["ok"] is True, ende
    ag.beweis._thread.join(90)
    b = _befunde(ev)
    assert [b[0]["status"], len(b)] == ["läuft", 2] and b[1]["vorher"]["rot"] >= 1 and b[1]["turn"] == ende["turn"]
    assert (ag.project.root / "preis.py").read_text() == NEU           # am Projekt selbst ändert sich nichts
    from kern import sessions
    assert [e["status"] for e in _befunde(sessions.compact_events(ev))] == [b[1]["status"]]   # „läuft“ wird nie gespeichert


def test_button_when_the_test_command_is_not_allowed_yet(tmp_path, monkeypatch):
    ag, ev = _auftrag(tmp_path, monkeypatch, permission_mode="alles", unattended=True)
    assert not _befunde(ev) and ag.beweis.offen                        # Modellvergleich holt sich die Vorlage selbst
    ag.beweis.offen = None
    ag.settings.values.update(permission_mode="dateien", unattended=False)
    from kern import beweis as modul
    monkeypatch.setattr(modul, "vorlage", lambda *a: machen(tmp_path, {"preis.py": ALT}, {"preis.py": NEU, "test_preis.py": GUTE_TESTS}))
    ergebnis = {}
    assert ag._beweis_merken("t9", "x", ergebnis) is False
    assert ergebnis == {"beweis_angebot": True, "turn": "t9"} and ag.beweis.offen


def test_can_be_switched_off(tmp_path, monkeypatch):
    ag, ev = _auftrag(tmp_path, monkeypatch, beweis=False)
    assert not _befunde(ev) and not ag.beweis.offen


def test_closing_the_chat_ends_the_proof_silently(tmp_path):
    from kern import server
    ev = []
    h = beweis.Hintergrund(ev.append)
    h.merken("t1", machen(tmp_path, {"preis.py": ALT},
                          {"preis.py": NEU, "test_preis.py": "import time\ndef test_x(): time.sleep(60)\n"}))
    h.starten("t1")
    app = server.App.__new__(server.App)
    app.agent = type("A", (), {"beweis": h})()
    app.agent = None
    h._thread.join(20)
    assert not h.laeuft() and [e["status"] for e in ev] == ["läuft"]


def test_ui_texts_of_the_finding_are_translated():
    from pathlib import Path
    ui = Path(beweis.__file__).parent / "ui"
    texte, js = json.loads((ui / "en.json").read_text(encoding="utf-8")), (ui / "app.js").read_text(encoding="utf-8")
    teil = js[js.index("function beweisCard"):js.index("function resultCard")]
    fest = re.findall(r'\bT\("([^"]+)"\)', teil)
    assert len(fest) > 15 and not [t for t in fest if t not in texte]


def test_comparison_puts_finding_next_to_the_hidden_check(tmp_path, monkeypatch):
    from kern import compare
    from test_core import CompareBackend, settings
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(beweis, "_abschottung", OhneSchutz)
    res = compare.run(CompareBackend(), settings(tmp_path, beweis=True), ["gut"], lambda e: None, lambda: False, task_timeout=60)
    m = res[0]
    mit = [t for t in m["tasks"] if t.get("beweis")]
    assert mit and all(t["befund"]["vorher"]["tests"] for t in mit if t["beweis"] != "unpruefbar"), m
    assert m["beweis"] and sum(n for _ok, n in m["beweis"].values()) <= len(mit)
    assert not any(t.get("beweis") for t in m["tasks"] if t["id"] == "frage")       # nichts geändert, nichts zu belegen


def test_finding_goes_into_the_pull_request(tmp_path, monkeypatch):
    from kern import github
    from test_core import _git, _git_pair
    a, _b = _git_pair(tmp_path)
    _git(a, "remote", "set-url", "origin", "https://github.com/demo/proj.git")
    _git(a, "remote", "set-url", "--push", "origin", str(tmp_path / "origin.git"))
    _git(a, "update-ref", "refs/remotes/origin/main", "HEAD")
    texte, gefragt = [], []

    def req(self, method, path, body=None, accept=None):
        if method == "GET":
            return [], {}
        texte.append(body["body"])
        return {"number": 7, "html_url": "https://github.com/demo/proj/pull/7", "title": "x"}, {}
    monkeypatch.setattr(github.GitHub, "_req", req)
    (a / "app.py").write_text("x = 99\n", encoding="utf-8")
    github.GitHub("tok").push_changes(a, "x", as_pr=True, befund=lambda f: gefragt.append(f) or "**Aussagekraft der Tests: hoch**")
    assert gefragt == [["app.py"]] and texte[0].endswith("\n\n**Aussagekraft der Tests: hoch**")


def test_windows_line_endings_in_unittest_output():
    aus = ("test_ohne (test_preis.T.test_ohne)\r\nMit Beschreibung ... ok\r\ntest_mit (test_preis.T.test_mit) ... FAIL\r\n\r\n"
           + "=" * 70 + "\r\nFAIL: test_mit (test_preis.T.test_mit)\r\n" + "-" * 70 + "\r\nNameError: name 'x' is not defined\r\n")
    assert beweis._unittest(beweis._text(aus.encode())) == {"test_preis.T.test_ohne": "ok", "test_preis.T.test_mit": "fehlt"}


def test_nur_angaben_geaendert(tmp_path):
    """Gesehen 29.12.2026: Nach einer neuen Versionsnummer riet die App, Tests zu ergänzen."""
    def nur(*dateien):
        return beweis.nur_angaben(SimpleNamespace(neu=dict.fromkeys(dateien, b""), ist_test=beweis.is_test_path))
    assert nur("package.json", "package-lock.json", "io-package.json", "README.md")
    assert nur("pyproject.toml", "tests/test_a.py")
    assert not nur("package.json", "src/main.ts")
    assert not nur("schema.sql")
