"""Breite der Seitenleisten (kern/ui/leisten.js)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from kern import server

UI = Path(__file__).resolve().parent.parent / "kern" / "ui"


def _node(ausdruck):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    skript = f"const L = require({json.dumps(str(UI / 'leisten.js'))});\nconsole.log(JSON.stringify({ausdruck}));"
    r = subprocess.run([node, "-"], input=skript, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


@pytest.mark.parametrize("roh, breite", [
    ("null", 272), ('""', 272), ('"quatsch"', 272), ('"Infinity"', 272), ('"350"', 350), ('"5"', 220), ('"99999"', 640)])
def test_saved_width_is_checked(roh, breite):
    assert _node(f"L.gelesen(L.ARTEN.sb, {roh})") == breite


def test_minimum_wins_when_there_is_no_room():
    assert _node("[L.passt(500, 200, 120), L.passt(500, 200, 400), L.passt(10, 200, 400), L.passt(300.4, 200, 400)]") == [200, 400, 200, 300]


def test_keys_are_stored_and_defaults_match_the_stylesheet():
    arten = _node("L.ARTEN")
    werte = {a["key"]: "300" for a in arten.values()}
    assert server.clean_prefs(werte) == werte
    css = (UI / "style.css").read_text(encoding="utf-8")
    for a in arten.values():
        assert re.search(rf"width: var\({a['css']}, {a['std']}px\);[^}}]*min-width: {a['min']}px", css), a
