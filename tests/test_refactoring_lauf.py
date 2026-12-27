"""Bericht 0.30.6 vom 25.12.2026 (Refactoring einer Datei mit 3440 Zeilen): ESLint und CRLF, Textstelle, falscher Alarm, Zeitlücke."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from kern.backends import BackendError  # noqa: E402
from kern.compact import ZEILENENDEN_NOTIZ, ohne_zeilenenden  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

CR = "".join(f"  {i}:14   error    Delete `␍`      prettier/prettier\n" for i in range(1, 3021))
ECHT = "  583:21  error    Unnecessary 'else' after 'return'   no-else-return\n"
SUMME = "\n✖ 3021 problems (3021 errors, 0 warnings)\n  3020 errors and 0 warnings potentially fixable with the `--fix` option.\n"


def _projekt(tmp_path, dateien):
    root = tmp_path / "p"
    root.mkdir()
    for n, t in dateien.items():
        (root / n).write_bytes(t.encode("utf-8"))
    p = Project(str(root))
    p.refresh()
    return p


def _drucker(text):
    return f"import sys\nsys.stdout.reconfigure(encoding='utf-8')\nprint({text!r})\nsys.exit(1)\n"


LINT = ("run_command", {"command": f'"{sys.executable}" lint.py'})


def test_only_pure_line_ending_messages_are_dropped():
    text, n = ohne_zeilenenden(CR + ECHT + "  9:1  error  Delete `␍⏎····`  prettier/prettier\n"
                               "  4:1  error  Expected linebreaks to be 'LF' but found 'CRLF'  linebreak-style\n")
    assert n == 3021 and "no-else-return" in text and "␍⏎" in text and "Delete `␍` " not in text
    assert ohne_zeilenenden("Delete `␍` steht hier nur im Text\n") == ("Delete `␍` steht hier nur im Text\n", 0)


@pytest.mark.parametrize("vorher, weg", [("w = 0\r\nx = 1\r\n", True), ("w = 0\nx = 1\n", False)])
def test_real_findings_stay_visible_between_3020_line_ending_messages(tmp_path, vorher, weg):
    p = _projekt(tmp_path, {"a.py": vorher, "lint.py": _drucker(CR[:len(CR) // 2] + "\n" + ECHT + CR[len(CR) // 2:] + SUMME)})
    tb = Toolbox(p, settings(tmp_path, permission_mode="alles"), lambda *a: "ja", lambda: False)
    assert tb.run("edit_file", {"path": "a.py", "old_text": "w = 0", "new_text": "w = 1"}).ok
    if not weg:                                                    # erst jetzt CRLF: Dann ist die Meldung berechtigt
        (p.root / "a.py").write_bytes(b"w = 1\r\nx = 1\r\n")
    r = tb.run(*LINT)
    assert not r.ok and (ZEILENENDEN_NOTIZ in r.text) == weg
    if weg:
        assert "no-else-return" in r.text and "Delete" not in r.text and "Do not convert" in r.text


def test_not_found_in_a_big_file_shows_the_place(tmp_path):
    zeilen = [f"def f{i}():\n    return {i}\n" for i in range(400)]
    zeilen[300] = "def f300():\n    self.wert_fuer_aus = wert_aus\n    return 300\n"
    p = _projekt(tmp_path, {"gross.py": "\n".join(zeilen)})
    tb = Toolbox(p, settings(tmp_path, permission_mode="alles"), lambda *a: "ja", lambda: False)
    falsch = "    self.wert_fuer_aus = self.config.wert_aus\n    if self.config:\n        self.anders = 1\n    self.min_sec = 305"
    r = tb.run("edit_file", {"path": "gross.py", "old_text": falsch, "new_text": "x"})
    assert not r.ok and "|     self.wert_fuer_aus = wert_aus" in r.text and "return 299" in r.text
    assert "return 5\n" not in r.text and len(r.text) < 3000
    assert tb.run("edit_file", {"path": "gross.py", "old_text": "    self.wert_fuer_aus = wert_aus", "new_text": "    pass"}).ok


def _aendern(i):
    return ("edit_file", {"path": "a.py", "old_text": f"w = {i}", "new_text": f"w = {i + 1}"})


def _lauf(tmp_path, schritte, dateien, be=None):
    p = _projekt(tmp_path, dateien)
    ev = []
    a = Agent(p, be or FakeBackend(schritte + ["Fertig."] * 6),
              settings(tmp_path, permission_mode="alles", selftest=False, lint=False), ev.append)
    a.run_turn("Mach ein Refactoring von a.py")
    return a, ev, [str(m.get("content")) for m in a.history if m["role"] == "tool"]


NODE_KAPUTT = ("[eval]:1\nconst fs=require('fs') & node -e \"const s=1\n          ^^^^^\nExpected ';', '}' or <eof>\n\n"
               "SyntaxError: Unexpected string\n    at makeContextifyScript (node:internal/vm:194:14)\n")
PY_KAPUTT = "  File \"<string>\", line 1\n    print(\n         ^\nSyntaxError: '(' was never closed\n"
NODE_ROT = "[eval]:1\nthrow new Error('f(2) expected 4')\n^\n\nError: f(2) expected 4\n    at [eval]:1:7\n"


@pytest.mark.parametrize("ausgabe, alarm", [
    (NODE_KAPUTT, False), (PY_KAPUTT, False), (NODE_ROT, True),    # nur der Einzeiler war kaputt / das Ergebnis ist falsch
    (CR + SUMME, False), (CR + ECHT + SUMME, True)], ids=["node-tippfehler", "python-tippfehler", "node-rot", "nur-crlf", "crlf-und-echt"])
def test_alarm_only_for_errors_about_the_code(tmp_path, ausgabe, alarm):
    _a, _ev, tools = _lauf(tmp_path, [("read_file", {"path": "a.py"}), _aendern(0), LINT, *map(_aendern, range(1, 5))],
                           {"a.py": "w = 0\r\n", "lint.py": _drucker(ausgabe)})
    mit = [t for t in tools if "ONE small experiment" in t]
    assert len(mit) == alarm and all("␍" not in t and "potentially fixable" not in t for t in mit)


def test_failed_model_calls_are_measured_and_logged(tmp_path, monkeypatch):
    from kern import protokoll
    gemeldet = []
    monkeypatch.setattr(protokoll, "error", lambda m, e=None: gemeldet.append(m) or "abc")

    class Einmal(FakeBackend):
        n = 0

        def chat(self, *a):
            self.n += 1
            if self.n == 1:
                time.sleep(0.3)
                raise BackendError("parse Glimmer call to edit_file: missing ATEM function_calls wrapper")
            return super().chat(*a)
    _a, ev, _t = _lauf(tmp_path, None, {"a.py": "w = 0\n"}, Einmal([("read_file", {"path": "a.py"}), _aendern(0)] + ["Fertig."] * 4))
    s = ev[-1]["stats"]
    assert ev[-1]["error"] is None and s["model_ms"] >= 300
    assert [c.get("abgebrochen") for c in s["calls"]][:2] == [True, None] and json.dumps(s)
    assert len(gemeldet) == 1 and "missing ATEM" in gemeldet[0]
