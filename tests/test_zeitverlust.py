"""Zeitverluste aus dem Vergleich vom 24.12.2026: Selbsttest trotz grüner Projekttests, zu langes Nachdenken,
abgebrochene Aufrufe ohne Messwert."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from kern import selbsttest
from kern.agent import (TESTS_ANPASSEN, THINK_AUFGABE, THINK_LIMIT, THINK_MAX, Agent, ist_umbau, pfad_vorsatz,
                        think_limit)
from kern.backends import Cancelled
from kern.project import Project, failing_tests
from test_core import FakeBackend, settings


def test_path_prefix_is_taken_from_the_models_command():
    win = r"set PATH=C:\Program Files\NodeJs;%PATH% & "
    assert pfad_vorsatz(win + "npm ci --ignore-scripts 2>&1", "npm") == win
    assert pfad_vorsatz(win + "node --version & npm test", "npm") == win
    assert pfad_vorsatz('export PATH="/opt/node/bin:$PATH" && npm test', "npm") == 'export PATH="/opt/node/bin:$PATH" && '
    assert pfad_vorsatz('$env:PATH = "C:\\node;$env:PATH"; npm test', "npm") == '$env:PATH = "C:\\node;$env:PATH"; '
    assert pfad_vorsatz("python -m pytest -q", "pytest") == ""
    for cmd in ("where node npm npx", "dir node_modules", "git status", "echo npm", win + "node -e 1"):
        assert pfad_vorsatz(cmd, "npm") is None, cmd


def _projekt(tmp_path, gruen=True):
    """Projekt, dessen Testwerkzeug „pruefer“ nicht im Suchpfad liegt, sondern in einem eigenen Ordner."""
    p, bin_ = tmp_path / "p", tmp_path / "bin"
    p.mkdir()
    bin_.mkdir()
    (p / "rechner.py").write_text("def plus(a, b):\n    return a - b\n")
    skript = bin_ / "pruefer"
    skript.write_text("#!/bin/sh\n" + ("grep -q 'a + b' rechner.py && echo '1 passed'\n" if gruen
                                       else "echo '1 failed'; exit 1\n"))
    skript.chmod(0o755)
    proj = Project(str(p))
    proj.detect_test_command = lambda: "pruefer test"
    proj.verify_command = lambda *_: ("pruefer test", "tests")
    return proj, f'export PATH="{bin_}:$PATH" && '


@pytest.mark.skipif(os.name == "nt", reason="Suchpfad-Schreibweise der Unix-Shell")
def test_found_test_tool_replaces_the_self_test(tmp_path):
    proj, vorsatz = _projekt(tmp_path)
    be = FakeBackend([
        ("edit_file", {"path": "rechner.py", "old_text": "a - b", "new_text": "a + b"}),
        ("run_command", {"command": vorsatz + "pruefer test"}),
        "Fertig: plus rechnet jetzt richtig.",
    ] + ["Fertig."] * 6)
    events = []
    ag = Agent(proj, be, settings(tmp_path, permission_mode="alles"), events.append)
    ag.run_turn("Behebe den Fehler in plus")
    notices = " ".join(e["text"] for e in events if e["type"] == "notice")
    assert "nicht installiert" in notices and "Selbsttest" not in notices, notices
    assert [(e["kind"], e["ok"]) for e in events if e["type"] == "verified"] == [("tests", True)]
    assert len(be.seen) == 3


@pytest.mark.skipif(os.name == "nt", reason="Suchpfad-Schreibweise der Unix-Shell")
def test_failing_project_tests_still_block_after_the_tool_was_found(tmp_path):
    proj, vorsatz = _projekt(tmp_path, gruen=False)
    be = FakeBackend([
        ("edit_file", {"path": "rechner.py", "old_text": "a - b", "new_text": "a + b"}),
        ("run_command", {"command": vorsatz + "pruefer --version"}),
    ] + ["Fertig."] * 9)
    events = []
    ag = Agent(proj, be, settings(tmp_path, permission_mode="alles"), events.append)
    ag.run_turn("Behebe den Fehler in plus")
    assert any(e["type"] == "verified" and e["kind"] == "tests" and e["ok"] is False for e in events)


def test_thinking_is_capped_with_much_free_memory():
    assert think_limit(188416, 81801, True) == THINK_MAX
    assert think_limit(188416, 81801, False) == THINK_LIMIT


def test_aborted_call_is_measured(tmp_path):
    p = tmp_path / "p"
    p.mkdir()
    (p / "a.py").write_text("x = 1\n")

    class Abbruch(FakeBackend):
        def chat(self, *a):
            if len(self.seen) == 1:
                from kern.backends import ChatResult
                self.laufend = ChatResult(thinking_chars=5000)
                raise Cancelled()
            return super().chat(*a)
    events = []
    ag = Agent(Project(str(p)), Abbruch([("read_file", {"path": "a.py"})]), settings(tmp_path), events.append)
    ag.write_logs, ag.log_dir = True, tmp_path
    ag.run_turn("Ändere x in a.py auf 2")
    rufe = json.loads((tmp_path / "messungen.jsonl").read_text(encoding="utf-8").splitlines()[-1])["calls"]
    assert len(rufe) == 2 and "abgebrochen" not in rufe[0]
    assert rufe[1]["abgebrochen"] is True and rufe[1]["denken_zeichen"] == 5000


@pytest.mark.skipif(not shutil.which("node"), reason="Node fehlt")
def test_js_frame_survives_a_package_that_ends_the_process(tmp_path):
    paket = tmp_path / "node_modules" / "@x" / "kern"
    paket.mkdir(parents=True)
    (paket / "index.js").write_text("require('./innen');\n")
    (paket / "innen.js").write_text("console.log('Umgebung fehlt'); process.exit(10);\n")
    (tmp_path / "main.js").write_text("const k = require('@x/kern');\nclass A extends k.Adapter { zwei() { return 2; } }\n"
                                      "module.exports = () => new A();\n")
    (tmp_path / "main.test.js").write_text("describe('x', () => {});\n")
    name, text, note = selbsttest.scaffold("js", tmp_path, ["main.js", "main.test.js"])
    assert "main.test.js" not in note and "main.test.js" not in text
    (tmp_path / name).write_text(text.replace(selbsttest.MARK["js"], 'pruefe("R1", () => mainModul().zwei() === 2);'),
                                 encoding="utf-8")
    r = subprocess.run(["node", name], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0 and "1 von 1 Prüfungen bestanden" in r.stdout, r.stdout + r.stderr


# ---------------------------------------------------------------- Zweite Runde des Vergleichs (24.12.2026)
SDK = '<Project Sdk="Microsoft.NET.Sdk">\n{0}</Project>\n'
VSTO = ('<Project ToolsVersion="15.0" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">\n'
        '<Import Project="$(VSToolsPath)\\OfficeTools\\Microsoft.VisualStudio.Tools.Office.targets" />\n</Project>\n')


def _anlegen(root, dateien):
    for name, text in dateien.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    return p


def _verweis(ziel):
    return f'<PackageReference Include="xunit" />\n<ProjectReference Include="..\\{ziel}\\{ziel}.csproj" />\n'


def test_tests_next_to_an_excel_addin_are_found(tmp_path, monkeypatch):
    from kern.plugins.vsto import addin
    monkeypatch.setattr(addin, "msbuild", lambda: None)
    p = _anlegen(tmp_path / "a", {"X.sln": "", "X/X.csproj": VSTO, "X.Core/X.Core.csproj": SDK.format(""),
                                  "X.Tests/X.Tests.csproj": SDK.format(_verweis("X.Core"))})
    assert p.verify_command() == ('dotnet test "X.Tests/X.Tests.csproj"', "tests")
    # Tests, die (auch über Umwege) das Add-in selbst brauchen, lassen sich ohne Visual Studio nicht bauen
    p = _anlegen(tmp_path / "b", {"X/X.csproj": VSTO, "X.Core/X.Core.csproj": SDK.format(_verweis("X")),
                                  "X.Tests/X.Tests.csproj": SDK.format(_verweis("X.Core"))})
    assert p.verify_command() is None


def test_german_dotnet_output_is_understood():
    out = ('[xUnit.net 00:00:00.17]     N.T.Passt(name: "a b", nr: 1) [FAIL]\n'
           '  Fehler N.T.Passt(name: "a b", nr: 1) [32 ms]\n  Fehlermeldung:\n   Assert.Equal() Failure\n'
           '  Failed N.T.Zwei [< 1 ms]\n'
           'Fehler!      : Fehler:     2, erfolgreich:    41, übersprungen:     0, gesamt:    43, Dauer: 346 ms - T.dll\n')
    assert sorted(failing_tests(out)) == ['N.T.Passt(name: "a b", nr: 1)', "N.T.Zwei"]
    assert Agent._test_score(out) == (41, 2)
    assert Agent._test_score("Passed!  - Failed:     0, Passed:   204, Skipped:     0, Total:   204") == (204, 0)


def test_request_for_new_tests_is_recognised():
    for t in ("Bring auch die Tests auf den neuen Stand.", "Ergänze passende Tests.", "Please add matching tests", "Bitte die Tests anpassen"):
        assert TESTS_ANPASSEN.search(t), t
    for t in ("Passe den Code an, damit die Tests laufen", "Die Tests schlagen fehl. Behebe die Fehler.", "fix the failing tests"):
        assert not TESTS_ANPASSEN.search(t), t


def _lauf(p, tmp_path, script, text):
    events, be = [], FakeBackend(script)
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", lint=False), events.append)
    ag.run_turn(text)
    return ag, events, be


ALT = {"a.py": "def f():\n    return 1\n", "test_alt.py": "def test_alt():\n    assert 1 == 2\n",
       "test_a.py": "from a import f\n\n\ndef test_f():\n    assert f() in (1, 2)\n"}


def test_tests_red_before_the_change_do_not_keep_the_model_busy(tmp_path):
    p = _anlegen(tmp_path / "p", ALT)
    ag, ev, be = _lauf(p, tmp_path, [("edit_file", {"path": "a.py", "old_text": "return 1", "new_text": "return 2"}),
                                     "Fertig.", "Fertig, test_alt war schon vorher rot."],
                       "Behebe den Fehler: f in a.py soll 2 liefern. Ergänze passende Tests.")
    assert not be.script and ev[-1]["error"] is None
    texte = [str(m.get("content")) for m in ag.history if m["role"] == "user"]
    assert "leave them alone" in texte[0] and "not the tests" not in texte[0]
    assert any("already failed BEFORE your change" in t and "test_alt" in t for t in texte)
    hinweise = [e["text"] for e in ev if e["type"] == "notice"]
    assert any("schon vor der Änderung fehlschlugen" in h for h in hinweise)
    assert [e["ok"] for e in ev if e["type"] == "verified"] == [False]          # rot bleibt rot, nur ohne Endlosschleife


def test_newly_broken_test_is_not_excused(tmp_path):
    p = _anlegen(tmp_path / "p", ALT)
    ag, ev, be = _lauf(p, tmp_path, [("edit_file", {"path": "a.py", "old_text": "return 1", "new_text": "return 3"}), "Fertig.",
                                     ("edit_file", {"path": "a.py", "old_text": "return 3", "new_text": "return 2"}), "Fertig.", "Fertig."],
                       "Behebe den Fehler: f in a.py soll 2 liefern. Ergänze passende Tests.")
    texte = [str(m.get("content")) for m in ag.history if m["role"] == "user"]
    assert any("The tests FAIL after your change" in t for t in texte) and not be.script


EIGEN = ("const { f } = require('../a.js');\nlet rot = 0;\nfunction check(n, ok) { if (!ok) { rot++; } console.log(n, ok); }\n"
         "check('a', f(1) === 2);\ncheck('b', f(2) === 3);\ncheck('c', f(0) === 1);\nprocess.exit(rot ? 1 : 0);\n")


@pytest.mark.skipif(not shutil.which("node"), reason="Node fehlt")
@pytest.mark.parametrize("befehl, danach, entfaellt, nachlauf", [
    ("node tools/test-a.js", None, True, False),
    ("node --check tools/test-a.js", None, False, False),               # nur Schreibweise geprüft
    ("node tools/test-a.js || echo egal", None, True, True),            # Rot ginge verloren: Die App führt es selbst aus
    ("node tools/test-a.js", ("a.js", "x + 1", "1 + x"), True, True),   # danach wieder geändert, besteht weiterhin
    ("node tools/test-a.js", ("a.js", "x + 1", "x + 2"), False, True),  # danach kaputt gemacht
    ("node tools/test-a.js", ("CHANGELOG.md", "neu", "neu: f"), True, False),
])
def test_own_green_test_replaces_the_self_test(tmp_path, befehl, danach, entfaellt, nachlauf):
    p = _anlegen(tmp_path / "p", {"a.js": "exports.f = (x) => x;\n", "CHANGELOG.md": "neu\n"})
    script = [("edit_file", {"path": "a.js", "old_text": "=> x;", "new_text": "=> x + 1;"}),
              ("write_file", {"path": "tools/test-a.js", "content": EIGEN}), ("run_command", {"command": befehl})]
    if danach:
        script.append(("edit_file", {"path": danach[0], "old_text": danach[1], "new_text": danach[2]}))
    ag, ev, be = _lauf(p, tmp_path, script + ["Fertig."] + ["Fertig."] * 8, "Ändere f in a.js: es soll eins mehr liefern")
    hinweise = " ".join(e["text"] for e in ev if e["type"] == "notice")
    assert ("ein zusätzlicher Selbsttest entfällt" in hinweise) is entfaellt
    assert ("kurzen Selbsttest" in hinweise) is not entfaellt
    laeufe = [e for e in ev if e["type"] == "step_start" and e["tool"] == "run_command" and 'node "tools/test-a.js"' in str(e)]
    assert bool(laeufe) is nachlauf


def test_syntax_check_leaves_no_files_behind(tmp_path):
    p = _anlegen(tmp_path / "p", {"a.py": "x = 1\n"})
    ag, ev, be = _lauf(p, tmp_path, [], "")
    r = ag.toolbox.run("run_command", {"command": p.verify_command()[0]})
    assert r.ok and not (p.root / "__pycache__").exists()


def test_syntax_check_writes_into_the_protected_temp_folder(tmp_path):
    """Mit Schreibschutz ist der allgemeine Temp-Ordner gesperrt: Die Prüfung schlug dort unter Windows immer fehl."""
    from kern.abschottung import Abschottung
    a = Abschottung(tmp_path / "p", daten=tmp_path / "daten")
    env = a.umgebung({"PYTHONPYCACHEPREFIX": "C:\\Temp\\aica-pycache"})
    assert env["PYTHONPYCACHEPREFIX"] == str(a.temp / "pyc")
    assert "PYTHONPYCACHEPREFIX" not in a.umgebung({})


def test_bounded_task_in_a_big_project_plans_shorter():
    assert think_limit(188416, 81801, True, ist_umbau("Fehler im Adapter: " + "x" * 80)) == THINK_AUFGABE
    assert ist_umbau("mach weiter") and ist_umbau("Bitte ein Refactoring der Datei main.js, " + "x" * 80)
