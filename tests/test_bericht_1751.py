"""Befunde aus dem App-Bericht vom 28.12.2026, 17:51 Uhr (ioBroker.smartvis)."""
import json
import os
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import issues, programme  # noqa: E402
from kern.sprachserver import LspClient, path_to_uri  # noqa: E402
from kern.tools import Toolbox, adapt_command  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402
from test_issues import AENDERN, LESEN, lauf, netz, repo  # noqa: E402,F401


def _tb(root):
    return Toolbox(Project(root), settings(root, permission_mode="alles"), lambda *a: "ja", lambda: False)


# ---------------------------------------------------------------- Sprachserver: Groß- und Kleinschreibung
def test_language_server_paths_keep_their_capitals(tmp_path):
    f = tmp_path / "src" / "views" / "RoomView.tsx"
    f.parent.mkdir(parents=True)
    f.write_text("export {}\n")
    c = LspClient.__new__(LspClient)
    c.root = tmp_path.resolve()
    uri = path_to_uri(f.resolve())
    assert c._rel(uri) == "src/views/RoomView.tsx"
    if os.name == "nt":                       # Server schreiben das Laufwerk auch klein und mit %3A
        klein = re.sub(r"^file:///(\w)(?::|%3A)", lambda m: f"file:///{m[1].lower()}%3A", uri, flags=re.I)
        assert klein != uri and c._rel(klein) == "src/views/RoomView.tsx"
    assert c._rel(path_to_uri(tmp_path.parent / "fremd.ts")) is None


# ---------------------------------------------------------------- JSON
NEWS = '{\n  "news": {\n    "2": {\n      "de": "neu"\n    },\n    "1": {\n      "de": "alt"\n    }\n  }\n}\n'


def test_leftover_comma_in_json_is_reported_until_fixed(tmp_path):
    (tmp_path / "io-package.json").write_text(NEWS)
    tb = _tb(tmp_path)
    r = tb.run("edit_file", {"path": "io-package.json", "old_text": '    "1": {\n      "de": "alt"\n    }\n  }', "new_text": "  }"})
    assert r.ok and "not valid JSON now" in r.text and "    5|     }," in r.text
    r = tb.run("edit_file", {"path": "io-package.json", "old_text": '"neu"', "new_text": '"ganz neu"'})
    assert "not valid JSON now" in r.text
    r = tb.run("edit_file", {"path": "io-package.json", "old_text": "    },\n  }", "new_text": "    }\n  }"})
    assert r.ok and "valid JSON" not in r.text
    assert json.loads((tmp_path / "io-package.json").read_text())["news"] == {"2": {"de": "ganz neu"}}


def test_json_with_comments_stays_quiet(tmp_path):
    (tmp_path / "tsconfig.json").write_text('{\n  // streng\n  "strict": true,\n}\n')
    tb = _tb(tmp_path)
    assert "valid JSON" not in tb.run("edit_file", {"path": "tsconfig.json", "old_text": "true", "new_text": "false"}).text
    assert "valid JSON" not in tb.run("write_file", {"path": "neu.json", "content": '{\n  // a\n  "a": 1\n}\n'}).text
    assert "valid JSON" not in tb.run("write_file", {"path": "gut.json", "content": '{"a": 1}\n'}).text
    assert "not valid JSON now" in tb.run("write_file", {"path": "schlecht.json", "content": '{"a": 1,}\n'}).text


# ---------------------------------------------------------------- Befehle unter Windows
def test_date_command_on_windows(tmp_path):
    def a(c, windows=True):
        return adapt_command(c, tmp_path, windows, which=lambda n: None)
    heute = time.strftime("%Y-%m-%d")
    for c in ("date +%Y-%m-%d", 'date "+%Y-%m-%d"', "date '+%Y-%m-%d'", 'date +"%Y-%m-%d"', "date +%F"):
        assert a(c) == f"echo {heute}", c
    assert a("git status && date +%F; npm test") == f"git status && echo {heute} & npm test"
    assert a("date").startswith(f"echo {heute} ")
    for c in ("date /t", "date 28-12-26", "date +%A", "date -d tomorrow +%F", "npm run date", 'echo "a & date"', "date +%F > x.txt"):
        assert a(c) == c, c
    assert a("date +%F", False) == "date +%F"


def test_console_output_in_the_code_page_of_windows():
    e = programme.entziffern
    roh = "Datum kann nicht übernommen werden.\r\n".encode("cp850") + "✓ grün\n".encode()
    assert e(roh, "cp850") == "Datum kann nicht übernommen werden.\r\n✓ grün\n"
    assert e("✓ grün".encode(), "cp850") == "✓ grün"
    assert e("grün ✓".encode()[:-1], "cp850") == "grün �"                     # abgeschnitten bleibt UTF-8
    assert e(b"\x81ber", "") == "�ber"


@pytest.mark.skipif(os.name != "nt", reason="nur cmd.exe")
def test_real_cmd_message_is_readable(tmp_path):
    (tmp_path / "a.cmd").write_bytes("@echo off\r\necho für alle\r\n".encode("oem"))
    r = _tb(tmp_path).run("run_command", {"command": ".\\a.cmd"})
    assert "für alle" in r.text, r.text


# ---------------------------------------------------------------- Pull-Request für mehrere Issues
def test_which_issues_lack_a_reference():
    gelesen = {("n/r", 5), ("n/r", 71), ("oben/r", 9)}
    f = issues.ohne_verweis
    assert f("Behebt #71 und #5", "n/r", gelesen) == ["#5", "#71"]
    assert f("Behebt #710 und PR #6", "n/r", gelesen) == []
    assert f("Behebt #71.\n\nFixes #5", "n/r", gelesen) == []                # das Modell hat ausgewählt
    assert f("Siehe oben/r#9", "n/r", gelesen) == ["oben/r#9"]


def test_pull_request_without_reference_is_sent_back_once(repo, tmp_path):
    root, gemacht = repo
    commit = ("git_commit", {"message": "Runden"})
    ohne = ("create_pull_request", {"title": "Runden", "body": "Behebt #5."})
    mit = ("create_pull_request", {"title": "Runden", "body": "Behebt #5.\n\nFixes #5"})
    lauf(root, tmp_path, [("github_issue", {"number": 5}), LESEN, AENDERN, ("git_branch", {"name": "fix/runden"}), commit, ohne, mit, "Fertig."],
         "Sieh dir die Issues an, behebe sie, committe und öffne einen Pull-Request")
    assert len(gemacht) == 1 and "Fixes #5" in gemacht[0][1]


def test_model_may_insist_that_nothing_is_solved(repo, tmp_path):
    root, gemacht = repo
    commit = ("git_commit", {"message": "Runden"})
    ohne = ("create_pull_request", {"title": "Runden", "body": "Vorarbeit zu #5."})
    lauf(root, tmp_path, [("github_issue", {"number": 5}), LESEN, AENDERN, ("git_branch", {"name": "fix/runden"}), commit, ohne, ohne, "Fertig."],
         "Sieh dir die Issues an, bereite die Lösung vor, committe und öffne einen Pull-Request")
    assert len(gemacht) == 1 and "Fixes" not in gemacht[0][1]
