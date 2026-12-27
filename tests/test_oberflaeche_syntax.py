"""Ein Syntaxfehler in einem Skript der Oberfläche macht die ganze App unbenutzbar – das muss vor dem Release auffallen."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "kern" / "ui"


@pytest.mark.parametrize("datei", sorted(p.name for p in UI.glob("*.js")))
def test_script_is_valid(datei):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    r = subprocess.run([node, "--check", str(UI / datei)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-600:]


def test_every_setting_on_the_settings_pages_is_saved():
    """Ein Schalter ohne Handler sieht bedienbar aus, speichert aber nichts."""
    js = "".join((UI / n).read_text(encoding="utf-8") for n in ("app.js", "notizen.js", "meldung.js", "nachrichten.js"))
    ids = set(re.findall(r'set(?:Switch|Select)\("(\w+)"', js)) | set(re.findall(r'<input id="(s[A-Z]\w+)"', js))
    assert len(ids) > 15
    handler = set(re.findall(r'\$\("(\w+)"\)\.on(?:change|keydown)\b', js)) | {"sWebKey"}     # Schlüssel: eigener Knopf
    assert not ids - handler, ids - handler


def test_every_jump_into_the_settings_has_a_page():
    js = "".join(p.read_text(encoding="utf-8") for p in UI.glob("*.js"))
    seiten = re.search(r"const SETTINGS_NAV = \[(.*?)\n\];\n.*?const SETTINGS_JUMP = \{(.*?)\}", js, re.S)
    bekannt = set(re.findall(r'\["(\w+)", T\(', seiten[1])) | set(re.findall(r"(\w+):", seiten[2]))
    ziele = set(re.findall(r'openSettings\("(\w+)"\)', js))
    assert ziele and not ziele - bekannt, ziele - bekannt
