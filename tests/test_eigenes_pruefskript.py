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
def test_night_shift_keeps_selftest(tmp_path):
    assert _lauf(tmp_path, [GUT, _schreib(SKRIPT), START, WEG], unattended=True)[0] is False


@pytest.mark.parametrize("teil, ja", [
    ('"C:\\Users\\A B\\php\\php.exe" -d zend.assertions=1 -d assert.exception=1 tmp-test.php', True),
    ("php tools/tmp-test.php", True), ("php -l tmp-test.php", False), ("node --check tmp-test.php", False),
    ("rm tmp-test.php", False), ("php -d zend.assertions=1 -l tmp-test.php", False)])
def test_start_is_recognised(teil, ja):
    assert Agent._startet(teil, "tmp-test.php") is ja


@pytest.mark.parametrize("text, ja", [
    ("$assert(a(), 'x');\n" * 3 + "exit($rot ? 1 : 0);", True), ("$check( 'x', a() );\n" * 3 + "exit( 1 );", True),
    ("assert( a() );\n" * 3, True), ("$assert(a(), 'x');\n" * 3, False), ("console.assert(a());\n" * 3, False)])
def test_script_must_be_able_to_fail(tmp_path, text, ja):
    a = Agent(Project(str(tmp_path)), FakeBackend([]), settings(tmp_path), lambda e: None)
    assert a._taugt_als_test(text) is ja
