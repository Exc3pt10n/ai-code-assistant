"""Zeitverluste aus dem Vergleich vom 24.12.2026: Selbsttest trotz grüner Projekttests, zu langes Nachdenken,
abgebrochene Aufrufe ohne Messwert."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from kern import selbsttest
from kern.agent import THINK_LIMIT, THINK_MAX, Agent, pfad_vorsatz, think_limit
from kern.backends import Cancelled
from kern.project import Project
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
    proj.verify_command = lambda: ("pruefer test", "tests")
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
