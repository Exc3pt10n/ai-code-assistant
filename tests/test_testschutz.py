"""Schutz vorhandener Tests: Umbenennen nur auf Wunsch, geänderte Erwartungen werden genannt (Vorfall vom 26.12.2026)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from kern.ohneauftrag import Auftrag  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.testschutz import anpassen_verlangt, entfernen_verlangt, ruecknahme_verlangt, vergleiche  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

AUFTRAG = "Wenn der dynamische Mindest-SoC über 100 liegt, soll der eingestellte Wert batteryMinSoC gelten. Passe den Test dazu an"
JS = """describe('soc', () => {
    it('falls back when the dynamic value is 0', () => {
        const a = create({ soc: 21, dyn: 0 });
        expect(a.power(true)).to.equal(3300);
    });

    it('treats an out-of-range dynamic minimum SoC as 0', () => {
        const a = create({ soc: 10, dyn: 101 });
        expect(a.power(true)).to.equal(3300); // 10 > 0
    });
});
"""
ALT = "it('treats an out-of-range dynamic minimum SoC as 0', () => {"
NEU = "it('falls back when the dynamic value is above 100', () => {"


@pytest.mark.parametrize("text, ja", [
    (AUFTRAG, True), ("Passe die Tests an", True), ("Passe die Funktion und die Tests an.", True), ("Aktualisiere den alten Test", True),
    ("Die Tests müssen angepasst werden", True), ("Den Test bitte auf das neue Verhalten anpassen", True), ("Benenne den Test um", True),
    ("Bring die Tests auf den neuesten Stand", True), ("Update the existing tests", True), ("Rename the test", True),
    ("Change plus to add 1 and adjust the test accordingly", True), ("Ändere den Namen des Tests", True), ("Passe main.test.js an", True),
    ("Kannst du den Test anpassen?", True), ("Passe den Test an, der nicht mehr stimmt", True),
    ("Passe den Test an, aber lösche keinen", True),
    ("Schreib einen Test dazu", False), ("Ergänze die Tests", False), ("Ändere die Funktion plus und schreib einen Test dazu", False),
    ("Passe die Tests nicht an", False), ("Ändere plus, ohne die Tests anzupassen", False), ("Behebe den Fehler", False),
    ("Fix the failing test", False), ("Sind die Tests schon angepasst?", False), ("Update the latest version", False),
    ("Ändere plus, die Tests müssen grün bleiben", False), ("Change foo and the tests must still pass", False),
    ("Passe die Test-Datenbank an", False), ("Make the tests pass", False), ("Passe die Tests an.\nDoch nicht, ändere die Tests nicht", False)])
def test_does_the_task_ask_to_adapt_tests(text, ja):
    assert anpassen_verlangt(text) == ja


@pytest.mark.parametrize("text, ja", [
    ("Lösche den Test test_alt", True), ("Entferne foo und die Tests dazu", False), ("Remove the old tests", True),
    ("Die Tests können gelöscht werden", True), ("Entferne keine Tests", False), ("Räum auf, ohne Tests zu löschen", False),
    ("Entferne den Parameter x und passe die Tests an", False), ("Passe den Test an und entferne foo", False), (AUFTRAG, False)])
def test_does_the_task_ask_to_remove_tests(text, ja):
    assert entfernen_verlangt(text) == ja


def _box(tmp_path, auftrag, inhalt=JS, name="main.test.js"):
    p = tmp_path / "p"
    p.mkdir()
    (p / name).write_text(inhalt, encoding="utf-8")
    tb = Toolbox(Project(str(p)), settings(tmp_path, permission_mode="alles"), lambda *a, **k: "ja", lambda: False)
    tb.auftrag = Auftrag(auftrag)
    return tb, p / name


def _edit(tb, old, new, name="main.test.js"):
    return tb.run("edit_file", {"path": name, "old_text": old, "new_text": new})


def test_rename_on_request(tmp_path):
    tb, f = _box(tmp_path, AUFTRAG)
    assert _edit(tb, ALT, NEU).ok and "above 100" in f.read_text() and "as 0'" not in f.read_text()


def test_rename_without_request_is_refused_with_the_reason(tmp_path):
    tb, f = _box(tmp_path, "Ergänze einen Test für Werte über 100")
    r = _edit(tb, ALT, NEU)
    assert not r.ok and "did not ask to rename" in r.text and f.read_text() == JS


def test_adapting_does_not_allow_dropping_tests(tmp_path):
    tb, f = _box(tmp_path, AUFTRAG)
    block = JS[JS.index("    " + ALT):JS.rindex("});")]
    r = _edit(tb, block, "")
    assert not r.ok and "fewer tests" in r.text and f.read_text() == JS
    # erst den neuen Test daneben, dann den alten weg: danach sind es so viele wie vorher
    assert _edit(tb, block, block + block.replace("treats an out-of-range dynamic minimum SoC as 0", "uses the configured value")).ok
    assert _edit(tb, block, "").ok
    assert not tb.run("write_file", {"path": "main.test.js", "content": "it('x', () => { expect(1).to.equal(1); });\n"}).ok


def test_answered_question_allows_the_rename(tmp_path):
    tb, _ = _box(tmp_path, "Behebe den Fehler")
    tb.auftrag.antwort([("Soll ich den veralteten Test umbenennen?", "Ja")])
    assert _edit(tb, ALT, NEU).ok


@pytest.mark.parametrize("auftrag, satz", [("Behebe den Fehler", "Keep the names"), (AUFTRAG, "rename the test too")])
def test_changed_expectation_is_noted_for_the_model(tmp_path, auftrag, satz):
    tb, _ = _box(tmp_path, auftrag)
    r = _edit(tb, "equal(3300); // 10 > 0", "equal(800);")
    assert r.ok and "as 0'" in r.text and satz in r.text
    assert "[Note" not in _edit(tb, "    it('falls", "    it('neu', () => { expect(1).to.equal(1); });\n\n    it('falls").text


PY = '''import pytest


@pytest.mark.parametrize("a, b", [
    (1, 2),
])
def test_eins(a, b):
    assert plus(a) == b  # Kommentar


class TestX:
    def test_zwei(
        self,
    ) -> None:
        with pytest.raises(ValueError):
            plus(None)
'''


@pytest.mark.parametrize("alt, neu, namen", [
    ("(1, 2)", "(1, 3)", ["test_eins"]), ("== b  # Kommentar", ">= b", ["test_eins"]), ("    assert plus(a)", "    # assert plus(a)", ["test_eins"]),
    ("ValueError", "ValueError, match='x'", []), ("plus(None)", "plus(1)", ["test_zwei"]),
    ("    assert plus(a) == b", "    pytest.skip()\n    assert plus(a) == b", ["test_eins"]),
    ("== b  #", "== b or True  #", ["test_eins"]),
    ("plus(", "addiere(", []), ("  # Kommentar", "", []), ("== b  #", "== b\n    assert plus(5) == 6  #", []),
    ("class TestX", "def helfer():\n    return 7\n\n\nclass TestX", [])])
def test_which_tests_expect_something_else(alt, neu, namen):
    assert alt in PY and vergleiche("test_a.py", PY, PY.replace(alt, neu)).erwartung == namen


def test_same_name_twice_in_javascript():
    a = "describe('a', () => {\n  it('x', () => {\n    expect(f()).toBe(1);\n  });\n});\n"
    b = a.replace("'a'", "'b'").replace("toBe(1)", "toBe(2)")
    assert not vergleiche("a.test.js", a + b, b + a).erwartung
    assert vergleiche("a.test.js", a + b, a + b.replace("toBe(2)", "toBe(3)")).erwartung == ["x"]


def _lauf(tmp_path, auftrag, *schritte):
    p = tmp_path / "p"
    p.mkdir()
    (p / "main.test.js").write_text(JS, encoding="utf-8")
    events = []
    ag = Agent(Project(str(p)), FakeBackend([*schritte, "Fertig."] + ["Fertig."] * 5), settings(tmp_path, permission_mode="alles"), events.append)
    ag.run_turn(auftrag)
    return [e["text"] for e in events if e["type"] == "notice" and "Vorhandene Tests" in e["text"]], (p / "main.test.js").read_text()


def _schritt(old, new):
    return "edit_file", {"path": "main.test.js", "old_text": old, "new_text": new}


def test_user_sees_what_happened_to_the_tests(tmp_path):
    texte, datei = _lauf(tmp_path, AUFTRAG, _schritt(ALT, NEU), _schritt("equal(3300); // 10 > 0", "equal(800);"))
    assert NEU in datei and "equal(800)" in datei
    assert len(texte) == 1 and "„treats an out-of-range dynamic minimum SoC as 0“ → „falls back when the dynamic value is above 100“" in texte[0]


def test_user_sees_a_changed_expectation(tmp_path):
    texte, _ = _lauf(tmp_path, "Behebe den Fehler in main.js", _schritt("equal(3300); // 10 > 0", "equal(800);"))
    assert len(texte) == 1 and "Erwartet jetzt etwas anderes: „treats" in texte[0]


def test_added_tests_need_no_notice(tmp_path):
    texte, _ = _lauf(tmp_path, "Ergänze einen Test", _schritt("    it('falls", "    it('neu', () => { expect(1).to.equal(1); });\n\n    it('falls"))
    assert texte == []


SPERRE = ("Nimm die Sperre bei Speicherentladung in main.js und die Tests dazu zurück, alles andere bleibt. Ergänze die Fake-PV um einen "
          "Speicher. Ändere main.js dabei nicht.")


@pytest.mark.parametrize("text, ja", [
    (SPERRE, True), ("Entferne foo und die Tests dazu", True), ("Revert the lock and its tests", True), ("Mach die Tests dazu rückgängig", True),
    ("Nimm die Sperre zurück samt der Tests", True), ("Die Tests dazu bitte zurücknehmen", True),
    ("Remove foo and the tests for it", True), ("Nimm die Sperre zurück und passe die Tests an", False),
    ("Nimm die Sperre zurück, aber nicht die Tests", False), ("Nimm die Sperre zurück", False), ("Lösche die alten Tests", False),
    ("Revert the lock, the tests must still pass", False), ("Behebe den Fehler", False)])
def test_does_the_task_ask_to_take_tests_back(text, ja):
    assert ruecknahme_verlangt(text) == ja and not entfernen_verlangt(SPERRE)


PROGRAMM = "class A {\n    istEntladend() {\n        return this.x > 0;\n    }\n\n    leistung() {\n        return 1;\n    }\n}\n"
METHODE = "    istEntladend() {\n        return this.x > 0;\n    }\n\n"
T_WEG = "it('erkennt Entladung', () => {\n    expect(a.istEntladend()).toBe(true);\n});\n"
T_UNKLAR = "it('stoppt am Abend', () => {\n    expect(a.leistung()).toBe(1);\n});\n"


def _ruecknahme(tmp_path, antwort="ja", **kw):
    p = tmp_path / "p"
    p.mkdir()
    (p / "main.js").write_text(PROGRAMM, encoding="utf-8")
    (p / "main.test.js").write_text(T_WEG + T_UNKLAR, encoding="utf-8")
    fragen = []

    def ask(kind, detail):
        fragen.append(detail)
        return antwort
    tb = Toolbox(Project(str(p)), settings(tmp_path, permission_mode="alles"), ask, lambda: False)
    tb.settings.values.update(kw)
    tb.project.refresh()
    tb.auftrag = Auftrag(SPERRE)
    return tb, p / "main.test.js", fragen


def test_tests_of_removed_code_go_without_a_question(tmp_path):
    tb, f, fragen = _ruecknahme(tmp_path)
    assert _edit(tb, METHODE, "", "main.js").ok
    assert _edit(tb, T_WEG, "").ok and not fragen and f.read_text() == T_UNKLAR


def test_code_used_elsewhere_still_counts_as_there(tmp_path):
    tb, _, fragen = _ruecknahme(tmp_path)
    (tmp_path / "p" / "lib.js").write_text("function istEntladend() {}\n")
    tb.project.refresh()
    assert _edit(tb, METHODE, "", "main.js").ok and _edit(tb, T_WEG, "").ok and len(fragen) == 1


@pytest.mark.parametrize("antwort", ["ja", "nein"])
def test_other_tests_are_asked_about_by_name(tmp_path, antwort):
    tb, f, fragen = _ruecknahme(tmp_path, antwort)
    _edit(tb, METHODE, "", "main.js")
    r = _edit(tb, T_WEG + T_UNKLAR, "// leer\n")
    assert r.ok == (antwort == "ja") and len(fragen) == 1
    assert "stoppt am Abend" in fragen[0]["anlass"] and "erkennt Entladung" not in fragen[0]["anlass"]
    assert ("stoppt am Abend" in f.read_text()) == (antwort == "nein")


def test_unattended_keeps_tests_that_are_not_clearly_meant(tmp_path):
    tb, f, fragen = _ruecknahme(tmp_path, unattended=True)
    r = _edit(tb, T_UNKLAR, "")
    assert not r.ok and "nobody is there" in r.text and not fragen and "stoppt" in f.read_text()


def _skript(tb, code):
    (tb.project.root / "_weg.py").write_text(code, encoding="utf-8")
    return tb.run("run_command", {"command": f'"{sys.executable}" _weg.py'})


def test_script_that_removes_tests_is_noticed(tmp_path):
    tb, f, _ = _ruecknahme(tmp_path)
    r = _skript(tb, f"open('main.test.js', 'w').write({T_WEG!r})")
    assert "[Note: this command removed" in r.text and "stoppt am Abend" in r.text and "main.test.js" in tb.tests_vorher
    assert "[Note: this command" not in _skript(tb, "print(1)").text


def test_script_may_remove_what_the_task_means(tmp_path):
    tb, _, _ = _ruecknahme(tmp_path)
    _edit(tb, METHODE, "", "main.js")
    assert "[Note: this command" not in _skript(tb, f"open('main.test.js', 'w').write({T_UNKLAR!r})").text


def test_user_sees_tests_removed_by_a_script(tmp_path):
    code = "s = open('main.test.js').read()\nopen('main.test.js', 'w').write(s[:s.index('    it(\\'treats')] + '});\\n')\n"
    texte, datei = _lauf(tmp_path, "Behebe den Fehler", ("write_file", {"path": "_weg.py", "content": code}),
                         ("run_command", {"command": f'"{sys.executable}" _weg.py'}))
    assert "treats" not in datei and len(texte) == 1 and "Entfernt: „treats" in texte[0]


EIGEN = "    it('neu', () => {\n        expect(f()).to.equal(1);\n    });\n\n"


def test_own_tests_of_this_task_may_go_again(tmp_path):
    tb, f = _box(tmp_path, "Behebe den Fehler")
    assert _edit(tb, "    it('falls", EIGEN + "    it('falls").ok
    r = _edit(tb, EIGEN, "")
    assert r.ok and "which you added in this task" in r.text and f.read_text() == JS
    # zusammen mit einem vorhandenen Test geht es weiter nicht
    assert _edit(tb, "    it('falls", EIGEN + "    it('falls").ok
    r = tb.run("write_file", {"path": "main.test.js", "content": "// leer\n"})
    assert not r.ok and "treats" in r.text and "'neu'" not in r.text


@pytest.mark.parametrize("zweiter, weg", [("weiter", True), ("Behebe noch einen Fehler", False)])
def test_own_tests_after_continue(tmp_path, zweiter, weg):
    p = tmp_path / "p"
    p.mkdir()
    (p / "main.test.js").write_text(JS, encoding="utf-8")
    be = FakeBackend([_schritt("    it('falls", EIGEN + "    it('falls"), "Fertig."] + ["Fertig."] * 8)
    ag = Agent(Project(str(p)), be, settings(tmp_path, permission_mode="alles"), lambda e: None)
    ag.run_turn("Behebe den Fehler")
    assert "it('neu'" in (p / "main.test.js").read_text()
    be.script[:] = [_schritt(EIGEN, ""), "Fertig."] + ["Fertig."] * 8
    ag.run_turn(zweiter)
    assert ("it('neu'" not in (p / "main.test.js").read_text()) == weg


NPM = """
> iobroker.kecontact@3.9.0 test
> npm run test:js && npm run test:package

> iobroker.kecontact@3.9.0 test:js
> mocha --config test/mocharc.custom.json "*.test.js"

"""


@pytest.mark.parametrize("ausgabe, fehlt", [
    (NPM + 'Der Befehl "mocha" ist entweder falsch geschrieben oder\nkonnte nicht gefunden werden.\n', "mocha"),
    (NPM + "'mocha' is not recognized as an internal or external command,\noperable program or batch file.\n", "mocha"),
    (NPM + "sh: 1: mocha: not found\n", "mocha"), (NPM + "sh: mocha: command not found\n", "mocha"),
    (NPM + "  1 failing\n  AssertionError: expected 1 to equal 2\n", None),
    (NPM + "  1) startet git\n     sh: 1: git: not found\n", None)])
def test_tool_started_by_npm_is_missing(ausgabe, fehlt):
    assert Agent._runner_missing("npm test", ausgabe) == fehlt


def test_missing_packages_are_not_a_fault_in_the_code(tmp_path):
    """Nachgestellt nach dem Bericht vom 27.12.2026; danach holt das Modell die Pakete, und die Tests des Projekts gelten wieder."""
    p = tmp_path / "p"
    p.mkdir()
    (p / "a.js").write_text("module.exports = 1;\n", encoding="utf-8")
    (p / "npm.py").write_text("import os, sys\nprint('> p@1.0.0 test\\n> mocha x\\n')\nif os.path.exists('da'):\n    sys.exit(0)\n"
                              "print(\"'mocha' is not recognized as an internal or external command\")\nsys.exit(1)\n", encoding="utf-8")
    proj = Project(str(p))
    proj.detect_test_command = lambda: "npm test"
    proj.verify_command = lambda *_: ("npm test", "tests")
    events = []
    ag = Agent(proj, FakeBackend([("edit_file", {"path": "a.js", "old_text": "1", "new_text": "2"}), "Fertig.",
                                  ("write_file", {"path": "da", "content": "x"}), ("run_command", {"command": "npm test"}), "Fertig."]
                                 + ["Fertig."] * 6), settings(tmp_path, permission_mode="alles"), events.append)
    echt = ag.toolbox._ausfuehren
    ag.toolbox._ausfuehren = lambda c, *a: echt(c.replace("npm test", f'"{sys.executable}" npm.py'), *a)
    ag.run_turn("Ändere a.js auf 2")
    nutzer = "\n".join(str(m["content"]) for m in ag.history if m["role"] == "user")
    assert "is not installed on this computer" in nutzer and "tests FAIL" not in nutzer
    assert any("npm install" in e.get("text", "") for e in events if e["type"] == "notice")
    assert [e["ok"] for e in events if e["type"] == "verified"][-1:] == [True] and "all tests passed" in nutzer
