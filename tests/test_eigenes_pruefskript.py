"""Vergleich vom 25.12.2026: Das Modell prüfte mit eigenem Skript, löschte es und musste dann ein zweites schreiben."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

KOPF = "const {f} = require('./rechner.js');\nlet rot = 0;\n" \
       "const check = (n, ok) => { console.log((ok ? 'OK ' : 'FAIL ') + n); if (!ok) rot++; };\n"
PRUEF = "check('eins', f(1) === 2);\ncheck('null', f(0) === 1);\ncheck('minus', f(-1) === 0);\n"
ENDE = "process.exit(rot ? 1 : 0);\n"
SKRIPT = KOPF + PRUEF + ENDE
GUT = ("edit_file", {"path": "rechner.js", "old_text": "return x;", "new_text": "return x + 1;"})
KAPUTT = ("edit_file", {"path": "rechner.js", "old_text": "return x + 1;", "new_text": "return x + 5;"})
UMBAU = ("edit_file", {"path": "rechner.js", "old_text": "return x + 1;", "new_text": "return 1 + x;"})
START = ("run_command", {"command": "node scratch-test.js; echo exit:$?"})
WEG = ("run_command", {"command": ("del" if sys.platform == "win32" else "rm") + " scratch-test.js"})


def _schreib(text, name="scratch-test.js"):
    return ("write_file", {"path": name, "content": text})


def _lauf(tmp_path, schritte, **einst):
    root = tmp_path / "p"
    root.mkdir()
    (root / "rechner.js").write_text("function f(x) {\n  return x;\n}\nmodule.exports = {f};\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    ev = []
    a = Agent(p, FakeBackend([("read_file", {"path": "rechner.js"})] + schritte + ["Fertig."] * 12),
              settings(tmp_path, permission_mode="alles", selftest=True, lint=False, beweis=False), ev.append)
    a.settings.values.update(einst)
    a.run_turn("Ändere f in rechner.js so, dass 1 dazukommt")
    texte = [e.get("text", "") for e in ev if e.get("type") == "notice"]
    entfaellt = any("Selbsttest entfällt" in t for t in texte)
    verlangt = any("kurzen Selbsttest" in t for t in texte)
    assert entfaellt != verlangt
    assert not (root / "scratch-test.js").exists() or WEG not in schritte
    return entfaellt, next(e["result"] for e in ev if e.get("type") == "turn_end")


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js fehlt")
@pytest.mark.parametrize("schritte, entfaellt", [
    ([GUT, _schreib(SKRIPT), START, WEG], True),                    # gelöscht, Rückgabewert verdeckt: App führt es aus
    ([GUT, _schreib(SKRIPT), START, UMBAU, WEG], True),             # danach geändert, besteht weiterhin
    ([GUT, _schreib(SKRIPT), START, KAPUTT, WEG], False),           # danach kaputt gemacht
    ([GUT, _schreib(SKRIPT), WEG], False),                          # nie gestartet
    ([GUT, _schreib(KOPF + PRUEF), START, WEG], False),             # kann nicht rot werden
    ([GUT, KAPUTT, _schreib(KOPF + PRUEF + "if (0) process.exit(1);\n"), START, WEG], False),    # schreibt nur FAIL
    ([GUT, _schreib(KOPF + "check('eins', f(1) === 2);\n" + ENDE), START, WEG], False),          # prüft fast nichts
    ([GUT, _schreib(SKRIPT.replace("require('./rechner.js')", "{f: x => x + 1}")), START, WEG], False),   # anderer Code
])
def test_own_script_replaces_selftest(tmp_path, schritte, entfaellt):
    ist, erg = _lauf(tmp_path, schritte)
    assert ist is entfaellt
    if entfaellt:
        assert (erg["check"], erg["ok"], erg["changed"]) == ("selftest", True, 1)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js fehlt")
@pytest.mark.parametrize("geloescht", [True, False])
def test_deleted_script_counts_under_any_name(tmp_path, geloescht):
    """jso-harness.php (25.12.2026): Der Name sagt nichts, aber wer es wieder löscht, hat damit nur geprüft."""
    neu = "jso-harness.js"
    schritte = [GUT, _schreib(SKRIPT, neu), ("run_command", {"command": f"node {neu}"})]
    if geloescht:
        schritte.append(("run_command", {"command": WEG[1]["command"].replace("scratch-test.js", neu)}))
    assert _lauf(tmp_path, schritte)[0] is geloescht
    assert (tmp_path / "p" / neu).exists() is not geloescht


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js fehlt")
def test_night_shift_keeps_selftest(tmp_path):
    assert _lauf(tmp_path, [GUT, _schreib(SKRIPT), START, WEG], unattended=True, lauf=True)[0] is False


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js fehlt")
def test_single_command_line_task_works_like_the_window(tmp_path, monkeypatch):
    """Der Vergleich startet die App mit -p. Dort griff 0.30.4 nicht (gesehen 25.12.2026 in 4 von 4 Läufen)."""
    import argparse

    from kern import kommandozeile, lauf
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "daten"))
    monkeypatch.setattr(kommandozeile, "_gedaechtnis", lambda *a: None)
    gesehen = []
    monkeypatch.setattr(lauf.Lauf, "ausfuehren", lambda self, *a: gesehen.append(dict(self.st.values)) or {"status": "fertig", "ok": True})
    (tmp_path / "p").mkdir()
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=str(tmp_path / "p"))
    kommandozeile.optionen(ap)
    kommandozeile.ausfuehren(ap.parse_args(["-p", "Hallo", "--model", "x", "--write", "--commands"]),
                             FakeBackend([]))
    assert gesehen[0]["unattended"] and gesehen[0]["direkt"]
    (tmp_path / "zwei").mkdir()
    assert _lauf(tmp_path / "zwei", [GUT, _schreib(SKRIPT), START, WEG], unattended=True, lauf=True, direkt=True)[0] is True


def test_deleted_helper_file_does_not_choose_the_language(tmp_path):
    """PHP-Projekt, gelöschte inspect_tmp.py: Die App verlangte einen Selbsttest in Python (gesehen 25.12.2026)."""
    a = Agent(Project(str(tmp_path)), FakeBackend([]), settings(tmp_path, selftest=True), lambda e: None)
    (tmp_path / "a.js").write_text("module.exports = 1;\n", encoding="utf-8")
    a.toolbox.changes.originals.update({"inspect_tmp.py": None, "a.js": "alt"})
    assert a._selftest_lang() == "js" and a._ohne_geloeschte_hilfsdateien() == ["a.js"]
    (tmp_path / "inspect_tmp.py").write_text("x = 1\n", encoding="utf-8")
    assert a._selftest_lang() == "py"


@pytest.mark.parametrize("teil, ja", [
    ('"C:\\Users\\A B\\php\\php.exe" -d zend.assertions=1 -d assert.exception=1 tmp-test.php', True),
    ("php tools/tmp-test.php", True), ("php -l tmp-test.php", False), ("node --check tmp-test.php", False),
    ("rm tmp-test.php", False), ("php -d zend.assertions=1 -l tmp-test.php", False),
    ('php -d extension=php_gd.dll -d error_reporting="E_ALL & ~E_DEPRECATED" tmp-test.php', True)])
def test_start_is_recognised(teil, ja):
    assert Agent._startet(teil, "tmp-test.php") is ja


@pytest.mark.parametrize("text, ja", [
    ("$assert(a(), 'x');\n" * 3 + "exit($rot ? 1 : 0);", True), ("$check( 'x', a() );\n" * 3 + "exit( 1 );", True),
    ("assert( a() );\n" * 3, True), ("$assert(a(), 'x');\n" * 3, False), ("console.assert(a());\n" * 3, False)])
def test_script_must_be_able_to_fail(tmp_path, text, ja):
    a = Agent(Project(str(tmp_path)), FakeBackend([]), settings(tmp_path), lambda e: None)
    assert a._taugt_als_test(text) is ja


@pytest.mark.skipif(not shutil.which("php"), reason="PHP fehlt")
@pytest.mark.parametrize("angabe", ["-d precision=7", '-d precision=7 -d error_reporting="E_ALL & ~E_DEPRECATED"'])
def test_php_options_of_the_model_are_kept(tmp_path, angabe):
    """Ohne `-d extension=php_gd.dll` scheiterte das bestandene Skript beim Nachprüfen (gesehen 25.12.2026)."""
    p = tmp_path / "p"
    p.mkdir()
    (p / "rechner.php").write_text("<?php\nfunction f($x) {\n  return $x;\n}\n", encoding="utf-8")
    skript = ("<?php\nrequire 'rechner.php';\nassert(ini_get('precision') === '7');\n"
              "assert(f(1) === 2);\nassert(f(0) === 1);\nassert(f(-1) === 0);\n")
    ev = []
    a = Agent(Project(str(p)), FakeBackend([
        ("read_file", {"path": "rechner.php"}),
        ("edit_file", {"path": "rechner.php", "old_text": "return $x;", "new_text": "return $x + 1;"}),
        _schreib(skript, "stub-test.php"), ("run_command", {"command": f"php {angabe} stub-test.php"}),
        ("run_command", {"command": WEG[1]["command"].replace("scratch-test.js", "stub-test.php")})] + ["Fertig."] * 12),
        settings(tmp_path, permission_mode="alles", selftest=True, lint=False), ev.append)
    a.run_turn("Ändere f in rechner.php so, dass 1 dazukommt")
    assert any("Selbsttest entfällt" in e.get("text", "") for e in ev if e.get("type") == "notice")
