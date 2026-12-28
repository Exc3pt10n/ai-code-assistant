"""Bild vom 27.12.2026: Auf „Behebe die gefundenen Fehler“ stellte das Modell einen Fehlalarm fest. Die App hakte trotzdem nach,
bekam dieselbe Antwort noch einmal und bot „Jetzt umsetzen“ an. Die Seitenleiste zeigte dazu ein älteres rotes Testergebnis."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent, nichts_zu_tun  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

LIES = ("read_file", {"path": "a.py"})
FEHLALARM = "Nichts zu beheben, der Fund war ein Fehlalarm: `a.py` ist in Ordnung."
AUFTRAG = "Bitte behebe die gefundenen Fehler"


def _lauf(tmp_path, schritte, text=AUFTRAG, dateien=None, **kw):
    root = tmp_path / "p"
    for rel, inhalt in {"a.py": "x = 1\n", **(dateien or {})}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(inhalt, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    cmd = p.detect_test_command()
    schritte = [("run_command", {"command": s.format(cmd)}) if isinstance(s, str) and "{0}" in s else s for s in schritte]
    ev, be = [], FakeBackend(schritte)
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", selftest=False, lint=False, **kw), ev.append)
    ag.run_turn(text)
    return ev, be, ag


def _knoepfe(ev):
    return [e["options"] for e in ev if e["type"] == "choices"]


def test_checked_and_nothing_to_fix_is_the_end(tmp_path):
    ev, be, _ = _lauf(tmp_path, [LIES, FEHLALARM, "zu viel"])
    assert be.script == ["zu viel"] and _knoepfe(ev) == []
    assert not any(e["type"] == "notice" and ("nichts geändert" in e["text"] or "nur beschrieben" in e["text"]) for e in ev)


def test_claim_without_a_look_is_checked_once_and_gets_no_buttons(tmp_path):
    ev, be, ag = _lauf(tmp_path, [FEHLALARM, LIES, "In a.py gibt es keinen Fehler.", "zu viel"])
    assert be.script == ["zu viel"] and _knoepfe(ev) == []
    assert sum("have not looked at the project" in str(m["content"]) for m in ag.history) == 1


def test_stubborn_claim_without_a_look_gets_no_buttons_either(tmp_path):
    ev, _, _ = _lauf(tmp_path, [FEHLALARM, FEHLALARM])
    assert _knoepfe(ev) == []


def test_real_proposal_still_gets_buttons(tmp_path):
    ev, _, _ = _lauf(tmp_path, [LIES, "Man müsste x auf 2 setzen.", "Man müsste x auf 2 setzen."])
    assert _knoepfe(ev) == [["Jetzt umsetzen", "Erst einen kleinen Teil umsetzen"]]


def test_own_question_of_the_model_wins_over_the_general_buttons(tmp_path):
    ende = "Man müsste x ändern.\nSoll ich x auf 2 setzen?"
    ev, _, _ = _lauf(tmp_path, [LIES, ende, ende])
    assert _knoepfe(ev) == [["Ja", "Nein"]]


@pytest.mark.parametrize("text, ja", [
    (FEHLALARM, True), ("Ich habe nichts geändert, weil es keinen Fehler gibt.", True),
    ("Es gibt hier keinen Fehler.", True), ("Keine Änderung nötig.", True), ("Der Fehler ist bereits behoben.", True),
    ("Nothing to fix: the finding was a false positive.", True), ("No changes are needed.", True),
    ("I didn't change anything because there is no bug.", True),
    ("So ginge es.", False), ("Ich habe nichts geändert.", False), ("", False),
    ("Es gibt keinen Syntaxfehler, aber die Summe ist falsch.", False),
    ("Fund 1 ist ein Fehlalarm. Fund 2 sollte man mit einer Prüfung beheben.", False),
    ("Es gibt kein Problem mit x. Soll ich y ändern?", False),
    ("There is no syntax error, but the total is wrong.", False), ("Der Kommentar sagt „nichts zu ändern“.", False)])
def test_what_counts_as_nothing_to_do(text, ja):
    assert nichts_zu_tun(text) == ja


# ---------- Testergebnis in der Seitenleiste ----------
TESTS = {"tests/__init__.py": "", "tests/test_a.py":
         "import unittest\nimport a\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(a.x, 1)\n"}


@pytest.mark.parametrize("befehl, erwartet", [
    ("{0}", [True]), ("{0} 2>&1", [True]), ("{0} && echo ok", [True]),
    ("{0} | more", []), ("cd tests && {0}", []), ("{0} tests.test_a", [])])
def test_full_run_by_the_model_updates_the_side_panel(tmp_path, befehl, erwartet):
    ev, _, _ = _lauf(tmp_path, [befehl, FEHLALARM], dateien=TESTS)
    assert [e["ok"] for e in ev if e["type"] == "testlauf"] == erwartet
    assert next(e for e in ev if e["type"] == "turn_end")["result"]["check"] is None     # die Karte bleibt, wie sie war


def test_red_run_by_the_model_is_shown_red(tmp_path):
    rot = {**TESTS, "tests/test_a.py": TESTS["tests/test_a.py"].replace("a.x, 1", "a.x, 2")}
    ev, _, _ = _lauf(tmp_path, ["{0}", "Der Test ist rot, wo soll ich suchen?"], "Behebe das", dateien=rot)
    assert [e["ok"] for e in ev if e["type"] == "testlauf"][:1] == [False]


def test_green_after_a_repair_outside_the_changed_files(tmp_path):
    """Rot, weil etwas in der Umgebung fehlte (Pakete); danach grün, ohne dass sich eine geänderte Datei ändert."""
    tests = {**TESTS, "tests/test_a.py": TESTS["tests/test_a.py"].replace("import a\n", "import a\nimport os\n").replace(
        "self.assertEqual(a.x, 1)", "self.assertTrue(os.path.exists('da.tmp'))")}
    anlegen = ("run_command", {"command": f'"{sys.executable}" -c "open(\'da.tmp\', \'w\').close()"'})
    ev, _, _ = _lauf(tmp_path, [LIES, ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 1  # eins"}), "Fertig.",
                                anlegen, "{0}", "Jetzt grün."], "Ändere den Kommentar in a.py", dateien=tests)
    assert [e["ok"] for e in ev if e["type"] == "verified"] == [False, True]
    assert next(e for e in ev if e["type"] == "turn_end")["result"]["ok"] is True


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_side_panel_names_the_check_and_its_age():
    js = (Path(__file__).resolve().parent.parent / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    funktion = js[js.index("function envTestHtml"):js.index("function envOnEvent")]
    texte = js[js.index("const CHECK_TEXT = {"):]
    code = ("const T = (s) => s, esc = (s) => s, ic = (s) => `<${s}>`;\n" + texte[:texte.index("};") + 2] + "\n" + funktion
            + "console.log(JSON.stringify([envTestHtml({ok:false,kind:'tests',summary:'Exit 1',alt:true}),"
              "envTestHtml({ok:false,kind:'build'}), envTestHtml({ok:true})]))")
    alt, bau, gut = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert 'class="env-test alt"' in alt and "Exit 1 · aus einem früheren Auftrag" in alt
    assert 'class="env-test bad"' in bau and "nicht übersetzen" in bau and "Tests" not in bau
    assert 'class="env-test ok"' in gut and "Tests bestanden" in gut


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_result_and_plan_after_a_follow_up_task():
    """Gesehen 28.12.2026: Nach dem Hochladen stand „seither nicht neu geprüft“ neben dem Plan mit abgehakten Tests."""
    js = (Path(__file__).resolve().parent.parent / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    texte = js[js.index("const CHECK_TEXT = {"):]
    code = ("const T = (s) => s, esc = (s) => s, ic = (s) => `<${s}>`, renderEnv = () => {};\n"
            "let envLive = [], envTest = null, envTodos = [], envTodosAlt = false; let envTurn = null; const envTurns = new Map(), envTexte = new Map(), envProgs = new Map(), secOpen = () => false;\n"
            + texte[:texte.index("};") + 2] + "\n" + js[js.index("function envTestHtml"):js.index("const meter =")]
            + js[js.index("function planHtml"):js.index("function bgItems")]
            + "const f = [{path: 'a', added: 1, removed: 0}], aus = [];\n"
              "const spiele = (...e) => { e.forEach(envOnEvent); aus.push([envTestHtml(envTest), planHtml()]); };\n"
              "spiele({type: 'turn_start'}, {type: 'todos', items: [{status: 'pending', text: 'Prüfen'}]}, {type: 'changes_live', files: f},"
              " {type: 'testlauf', ok: true, summary: 'Exit 0'}, {type: 'changes', files: f}, {type: 'turn_end'});\n"
              "spiele({type: 'turn_start'}, {type: 'changes_live', files: []}, {type: 'turn_end'});\n"      # nur hochgeladen
              "spiele({type: 'turn_start'}, {type: 'changes', files: f}, {type: 'turn_end'});\n"
              "spiele({type: 'testlauf', ok: true}, {type: 'todos', items: [{status: 'done', text: 'Neu'}]});\n"
              "console.log(JSON.stringify(aus));")
    gleich, danach, geaendert, neu = json.loads(
        subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    frueher = "aus einem früheren Auftrag"
    assert frueher not in "".join(gleich) and frueher not in "".join(neu)
    assert danach[0].count(frueher) == 1 and "geändert" not in danach[0] and frueher in danach[1]
    assert "danach wurden Dateien geändert" in geaendert[0]


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_side_panel_separates_the_current_task_from_earlier_ones():
    """Sebastian am 28.12.2026: „Bei längeren Chats wird das sehr unübersichtlich“, 17 Dateien aus mehreren Aufträgen in einer Liste."""
    js = (Path(__file__).resolve().parent.parent / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    code = ("const renderEnv = () => {}, document = {getElementById: () => null};\n"
            "let envLive = [], envTest = null, envTodos = [], envTodosAlt = false, envTurn = null; const envTurns = new Map(), envTexte = new Map(), envProgs = new Map();\n"
            + js[js.index("function envSumme"):js.index("const meter =")]
            + "const f = (path, added) => ({path, added, removed: 1}), aus = [];\n"
              "const auftrag = (turn, ...files) => [{type: 'turn_start', turn}, {type: 'changes', turn, files}, {type: 'turn_end', turn}].forEach(envOnEvent);\n"
              "const stand = () => aus.push([[...(envTurns.get(envTurn) || new Map())], [...envFrueher()]].map((l) => l.map(([p, x]) => [p, x.added, x.undone])));\n"
              "auftrag('1', f('a', 1), f('b', 2)); stand(); auftrag('2', f('a', 10), f('c', 3)); stand();\n"
              "envOnEvent({type: 'turn_start', turn: 'k', command: {name: 'compact'}}); stand();\n"
              "envOnEvent({type: 'turn_start', turn: '3'}); stand();\n"
              "envOnEvent({type: 'undone', turn: '2', files: ['a', 'c']}); stand();\n"
              "envOnEvent({type: 'undone_zurueck', turn: '2', files: ['a', 'c']}); envOnEvent({type: 'undone', turn: '1', files: ['a']}); stand();\n"
              "console.log(JSON.stringify(aus));")
    erst, zweit, gekuerzt, dritt, zurueck, erster_zurueck = json.loads(
        subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert erst == [[["a", 1, False], ["b", 2, False]], []]
    assert zweit == gekuerzt == [[["a", 10, False], ["c", 3, False]], [["a", 1, False], ["b", 2, False]]]
    assert dritt == [[], [["a", 11, False], ["b", 2, False], ["c", 3, False]]]
    assert zurueck == [[], [["a", 1, False], ["b", 2, False], ["c", 3, True]]]
    assert erster_zurueck[1] == [["a", 11, True], ["b", 2, False], ["c", 3, False]]      # auch, was später an a geschah
