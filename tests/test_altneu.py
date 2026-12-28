"""Verhalten vorher und nachher vergleichen (kern/altneu.py), /snapshot."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import abschottung, altneu, beweis  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.altneu import Unrein  # noqa: E402
from kern.kleinfehler import _Projekt  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, run_agent  # noqa: E402


class OhneSchutz:
    """Ersatz für den Schreibschutz von Windows: Die Fälle hier sind harmlos."""

    def __init__(self, root):
        self.root = root

    def umgebung(self, env, zwischenspeicher=True):
        return env

    def starten(self, befehl, env=None, cwd=None):
        return subprocess.Popen(befehl, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)


def vergleiche(alt, neu, **weitere):
    """Eine Datei a.py vorher und nachher → {Name: Befund}."""
    return {b.name: b for b in altneu.vergleichen({**weitere, "a.py": alt}, {**weitere, "a.py": neu}, schutz_fuer=OhneSchutz)}


STAFFEL = ('from h import runde\n\nSATZ = {"gold": 0.2, "silber": 0.1}\n\n\ndef preis(menge, art="gold"):\n    if menge < 0:\n        raise ValueError("negativ")\n'
           "    r = SATZ.get(art, 0)\n    if menge > 100:\n        r += 0.05\n    return runde(menge * (1 - r))\n")
HILFE = {"h.py": "def runde(x):\n    return round(x, 2)\n"}


def test_shifted_limit_is_found_with_a_short_example():
    b = vergleiche(STAFFEL, STAFFEL.replace("menge > 100", "menge >= 100"), **HILFE)["preis"]
    assert b.anders and all(a[0].startswith("preis(100") for a in b.anders)
    assert "preis(100" in altneu.bericht([b]) and "before, now" in altneu.fuers_modell([b])


def test_same_behaviour_after_a_real_rebuild():
    neu = STAFFEL.replace("    r = SATZ.get(art, 0)\n    if menge > 100:\n        r += 0.05\n    return runde(menge * (1 - r))\n",
                          "    return runde(menge * (1 - satz(menge, art)))\n\n\ndef satz(m, a):\n    return SATZ.get(a, 0) + (0.05 if m > 100 else 0)\n")
    b = vergleiche(STAFFEL, neu, **HILFE)["preis"]
    assert not b.anders and not b.grund and not b.offen and b.faelle > 50
    assert altneu.fuers_modell([b]) == ""


@pytest.mark.parametrize("alt, neu", [
    # Fehlerfall fehlt / Schlüssel in Listen / Eingabe verändert / Ausgabe / Länge / Suchmuster / Schleife ohne Ende
    ("def f(x):\n    if x < 0:\n        raise ValueError('x')\n    return x\n", "def f(x):\n    return x\n"),
    ("def f(l):\n    return sum(p['preis'] for p in l if p['preis'] > 50)\n", "def f(l):\n    return sum(p['preis'] for p in l if p['preis'] >= 50)\n"),
    ("def f(l: list[int]):\n    return sorted(l)[:2]\n", "def f(l: list[int]):\n    l.sort()\n    return l[:2]\n"),
    ("def f(x: int):\n    print('a', x)\n", "def f(x: int):\n    print('b', x)\n"),
    ("def f(t):\n    return len(t.strip()) > 20\n", "def f(t):\n    return len(t.strip()) > 21\n"),
    ("import re\nM = re.compile(r'(\\d{3})-(\\w+)')\n\n\ndef f(t):\n    m = M.match(t)\n    return m.group(1) if m else ''\n",
     "import re\nM = re.compile(r'(\\d{3})-(\\w+)')\n\n\ndef f(t):\n    m = M.match(t)\n    return m.group(2) if m else ''\n"),
    ("def f(n: int):\n    while n > 0:\n        n -= 1\n    return n\n", "def f(n: int):\n    while n > 0:\n        n -= 0\n    return n\n")])
def test_other_differences_are_found(alt, neu):
    assert vergleiche(alt, neu)["f"].anders


def test_tiny_rounding_differences_do_not_count():
    assert not vergleiche("def f(a: float, b: float):\n    return a * 0.1 * b\n", "def f(a: float, b: float):\n    return a * (0.1 * b)\n")["f"].anders


@pytest.mark.parametrize("code, grund", [
    ("def f(x):\n    return open(x).read()\n", "open"), ("import os\n\n\ndef f(x):\n    os.remove(x)\n", "os.remove"),
    ("import datetime\n\n\ndef f(x):\n    return datetime.datetime.now()\n", "now"), ("def f(x):\n    return x.__class__\n", "__class__"),
    ("import re\n\n\ndef f(x):\n    return re.functools\n", "functools"), ("def f(x):\n    return eval(x)\n", "eval"),
    ("def f(x):\n    import os\n    return os\n", "import"), ("import json\n\n\ndef f(x):\n    return json\n", "json"),
    ("from json import codecs\n\n\ndef f(x):\n    return codecs.open(x)\n", "codecs"), ("def f(x):\n    return getattr(x, 'a')\n", "getattr"),
    ("import subprocess\n\n\ndef h(x):\n    subprocess.run(x)\n\n\ndef f(x):\n    return h(x)\n", "subprocess"),
    ("import operator\n\n\ndef f(x):\n    return operator.attrgetter(x)\n", "attrgetter")])
def test_only_harmless_code_is_run(code, grund):
    with pytest.raises(Unrein, match=grund):
        altneu.ausschnitt(_Projekt({"a.py": code}), "a.py", "f")
    b = vergleiche(code, code.replace("(x):\n", "(x):\n    x = x\n"))["f"]
    assert b.grund and not b.faelle and altneu.bericht([b]) == ""


def test_module_code_is_never_run(tmp_path):
    datei = tmp_path / "spur"
    kopf = f"open({str(datei)!r}, 'w').write('x')\n\n\n"
    b = vergleiche(kopf + "def f(x):\n    return x + 1\n", kopf + "def f(x):\n    return 1 + x\n")["f"]
    assert b.faelle and not b.anders and not datei.exists()


def test_no_claim_without_evidence():
    b = vergleiche("C = {}\n\n\ndef f(x):\n    C[x] = 1\n", "C = {}\n\n\ndef f(x):\n    C[x] = 2\n")["f"]
    assert b.grund and not b.faelle                        # liefert immer None: das belegt nichts
    b = vergleiche("def f(x):\n    return x\n", "def f(x, y):\n    return x + y\n")["f"]
    assert b.grund
    b = vergleiche("def f(x: int):\n    if x == 77 * 3 * 5:\n        return 0\n    return x\n", "def f(x: int):\n    if x == 77 * 5 * 3:\n        return 0\n    return x\n")["f"]
    assert b.offen == ["return 0"] and "f." in altneu.bericht([b])


def test_unchanged_and_only_moved_functions_are_left_out():
    alt = {"a.py": "def f(x):\n    return x\n\n\ndef g(x):\n    return x * 2\n", "b.py": "y = 1\n"}
    neu = {"a.py": "def f(x):\n    return x\n", "b.py": "y = 1\n\n\ndef g(x):\n    return x * 2\n"}
    assert altneu.vergleichen(alt, neu, schutz_fuer=OhneSchutz) == []
    neu["b.py"] = neu["b.py"].replace("x * 2", "x * 3")
    assert [(b.name, b.datei, bool(b.anders)) for b in altneu.vergleichen(alt, neu, schutz_fuer=OhneSchutz)] == [("g", "b.py", True)]


def test_inputs_are_always_the_same():
    p = _Projekt({"a.py": STAFFEL, **HILFE, "t.py": "from a import preis\npreis(7, art='silber')\n"})
    a = altneu.ausschnitt(p, "a.py", "preis")
    e = altneu.eingaben(p, "preis", a, a)
    assert e == altneu.eingaben(p, "preis", a, a) and (["7"], {"art": "'silber'"}) == e[0]
    assert {"100", "101", "99", "-1", "0"} <= {f[0][0] for f in e if f[0]}


# ---------------------------------------------------------------- bleibende Tests
def test_snapshot_file_passes_and_notices_a_change(tmp_path):
    quellen = {"shop/a.py": STAFFEL.replace("from h", "from shop.h"), "shop/h.py": HILFE["h.py"]}
    ziel, text, zahl = altneu.testdatei(quellen, "shop/a.py", "preis", schutz_fuer=OhneSchutz)
    assert ziel == "tests/test_a_preis.py" and zahl >= 10 and "'silber'" in text and "assertRaises(ValueError)" in text

    def lauf():
        for rel, t in {**quellen, ziel: text}.items():
            (tmp_path / rel).parent.mkdir(exist_ok=True)
            (tmp_path / rel).write_text(t, encoding="utf-8")
        return subprocess.run([sys.executable, "-B", "-m", "unittest", ziel], cwd=tmp_path, capture_output=True, text=True)
    assert lauf().returncode == 0
    quellen["shop/a.py"] = quellen["shop/a.py"].replace("menge > 100", "menge >= 100")
    assert lauf().returncode == 1


def _projekt(tmp_path, dateien):
    root = tmp_path / "p"
    for rel, t in dateien.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(t, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    return p, root


def _hinweise(ev):
    return [e["text"] for e in ev if e["type"] == "notice"]


def test_snapshot_command_needs_no_model(tmp_path, monkeypatch):
    monkeypatch.setattr(Agent, "vergleich_schutz", OhneSchutz)
    p, root = _projekt(tmp_path, {"a.py": STAFFEL, **HILFE})
    _, ev = run_agent(p, tmp_path, FakeBackend([]), "/snapshot preis")
    text = "".join(e["delta"] for e in ev if e["type"] == "text")
    assert (root / "test_a_preis.py").is_file() and "test_a_preis.py" in text and "Tests laufen weiter durch" in text


def test_model_is_asked_once_when_a_rebuild_changes_results(tmp_path, monkeypatch):
    monkeypatch.setattr(Agent, "vergleich_schutz", OhneSchutz)
    p, root = _projekt(tmp_path, {"a.py": STAFFEL, **HILFE})
    be = FakeBackend([("read_file", {"path": "a.py"}), ("edit_file", {"path": "a.py", "old_text": "    if menge > 100:", "new_text": "    if menge >= 100:"}),
                      "Umgebaut.", ("edit_file", {"path": "a.py", "old_text": "    if menge >= 100:", "new_text": "    if 100 < menge:"}), "Fertig."])
    ag, ev = run_agent(p, tmp_path, be, "Refactoring: vereinfache preis in a.py", selftest=False, beweis=True)
    fragen = [m["content"] for m in ag.history if m["role"] == "user" and "old and the new version" in str(m["content"])]
    assert len(fragen) == 1 and "preis(100" in fragen[0] and "100 < menge" in (root / "a.py").read_text()
    assert any("Verhalten geändert" in h for h in _hinweise(ev)) and any("gleiche Ergebnisse" in h for h in _hinweise(ev))


def test_other_tasks_are_not_compared(tmp_path, monkeypatch):
    monkeypatch.setattr(Agent, "vergleich_schutz", OhneSchutz)
    p, _ = _projekt(tmp_path, {"a.py": STAFFEL, **HILFE})
    be = FakeBackend([("read_file", {"path": "a.py"}), ("edit_file", {"path": "a.py", "old_text": "    if menge > 100:", "new_text": "    if menge >= 100:"}), "Fertig."])
    ag, ev = run_agent(p, tmp_path, be, "Der Zuschlag soll schon ab 100 gelten, ändere preis in a.py", selftest=False, beweis=True)
    assert not any("vorher" in h and "jetzt" in h for h in _hinweise(ev))


@pytest.mark.skipif(not abschottung.verfuegbar(), reason="Schreibschutz gibt es nur unter Windows")
def test_with_the_real_write_protection():
    b, = altneu.vergleichen({"a.py": STAFFEL, **HILFE}, {"a.py": STAFFEL.replace("menge > 100", "menge >= 100"), **HILFE})
    assert b.anders


@pytest.mark.skipif(abschottung.verfuegbar(), reason="nur ohne Schreibschutz")
def test_without_write_protection_nothing_runs():
    with pytest.raises(beweis.Unpruefbar):
        altneu.vergleichen({"a.py": STAFFEL, **HILFE}, {"a.py": STAFFEL.replace("menge > 100", "menge >= 100"), **HILFE})


# ---------------------------------------------------------------- einzelne Testergebnisse außerhalb von Python
@pytest.mark.parametrize("skript, erwartet", [
    ("jest --ci", "npm test -- --json --outputFile=.beweis.xml"), ("vitest run", "npm test -- --run --reporter=junit --outputFile=.beweis.xml"),
    ("mocha test/*.js", "npm test -- --reporter xunit --reporter-option output=.beweis.xml"), ("node --test", "npm test"),
    ("eslint . && jest", None), ("jest --watch", None), ("tsc", None)])
def test_js_commands_get_a_report(tmp_path, skript, erwartet):
    (tmp_path / "package.json").write_text('{"scripts": {"test": "%s"}}' % skript, encoding="utf-8")
    r = beweis.mit_bericht("npm test", tmp_path)
    assert (r and r[0]) == erwartet


def test_other_commands_get_a_report(tmp_path):
    assert beweis.mit_bericht("vendor/bin/phpunit", tmp_path)[0].endswith("--log-junit .beweis.xml")
    assert beweis.mit_bericht('dotnet test "a.csproj" && dotnet test "b.csproj"', tmp_path)[0].count("LogFilePrefix=beweis") == 2
    assert beweis.mit_bericht("cargo test", tmp_path) is None and beweis.mit_bericht("composer test", tmp_path) is None


def test_reports_are_read(tmp_path):
    def lies(text):
        (tmp_path / ".beweis.xml").write_text(text, encoding="utf-8")
        return beweis.bericht_lesen(tmp_path)
    assert lies('{"testResults": [{"assertionResults": [{"fullName": "P gut", "status": "passed"}, {"fullName": "P weg", "status": "failed", '
                '"failureMessages": ["ReferenceError: x is not defined"]}, {"fullName": "P aus", "status": "pending"}]}]}') == {"P gut": "ok", "P weg": "fehlt"}
    assert lies('<testsuites><testsuite name="s"><testsuite name="PreisTest"><testcase name="testA" classname="PreisTest"/>'
                '<testcase name="testB" classname="PreisTest"><failure type="X">PreisTest::testB\nFailed asserting that 1 is 2</failure></testcase>'
                "</testsuite></testsuite></testsuites>") == {"PreisTest::testA": "ok", "PreisTest::testB": "rot"}
    assert lies("kaputt") == {}
    (tmp_path / ".beweis.xml").unlink()
    (tmp_path / ".beweis_trx").mkdir()
    (tmp_path / ".beweis_trx" / "beweis_1.trx").write_text(
        '<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results><UnitTestResult testName="T.A" outcome="Passed"/>'
        '<UnitTestResult testName="T.B" outcome="Failed"><Output><ErrorInfo><Message>Assert.Equal() Failure</Message></ErrorInfo></Output></UnitTestResult>'
        '<UnitTestResult testName="T.C" outcome="NotExecuted"/></Results></TestRun>', encoding="utf-8")
    assert beweis.bericht_lesen(tmp_path) == {"T.A": "ok", "T.B": "rot"}


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_node_names_each_test(tmp_path):
    alt, neu = "exports.f = (x) => x;\n", "exports.f = (x) => x * 2;\n"
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.js").write_text(neu, encoding="utf-8")
    (root / "a.test.js").write_text("const {test, describe} = require('node:test'); const assert = require('assert'); const {f} = require('./a');\n"
                                    "describe('Preis', () => { test('null', () => assert.equal(f(0), 0)); test('zwei', () => assert.equal(f(1), 2)); });\n", encoding="utf-8")
    v = beweis.Vorlage(root=root, alt={"a.js": alt.encode()}, neu={"a.js": neu.encode()}, dateien=["a.js", "a.test.js"], art="tests", befehl="node --test")
    with beweis.Kopie(v, lambda: False) as k:
        lauf = beweis.Laeufer(k, lambda: False).lauf()
        if not lauf.tests:
            pytest.skip("dieses node kennt keinen JUnit-Bericht")
        assert lauf.ok and lauf.tests == {"Preis::null": "ok", "Preis::zwei": "ok"}
        k.stand(False, True)
        assert beweis.Laeufer(k, lambda: False).lauf().tests == {"Preis::null": "ok", "Preis::zwei": "rot"}


# ---------------------------------------------------------------- betroffene Tests zuerst
def test_affected_tests_run_first_when_the_suite_is_slow(tmp_path, monkeypatch):
    monkeypatch.setattr(Agent, "LANGE_TESTS", 0.0)
    dateien = {"a.py": "def f(x):\n    return x\n", "test_a.py": "from a import f\n\n\ndef test_f():\n    assert f(1) == 1\n",
               **{f"test_{n}.py": "def test_x():\n    assert True\n" for n in "bcd"}}
    p, root = _projekt(tmp_path, dateien)
    def aendern(alt, neu):
        return "edit_file", {"path": "a.py", "old_text": f"return {alt}", "new_text": f"return {neu}"}
    be = FakeBackend([("read_file", {"path": "a.py"}), aendern("x", "x + 5000"), "Fertig.", aendern("x + 5000", "x + 40"), "Fertig.", aendern("x + 40", "x * 1"), "Fertig."])
    _, ev = run_agent(p, tmp_path, be, "Ändere f in a.py: rechne anders")
    befehle = [e["label"] for e in ev if e["type"] == "step_start" and "pytest" in e.get("label", "")]
    assert any(b.endswith('"test_a.py"') for b in befehle) and not befehle[-1].endswith('"test_a.py"'), befehle
    assert "x * 1" in (root / "a.py").read_text()
