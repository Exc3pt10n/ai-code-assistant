"""Ein Syntaxfehler in einem Skript der Oberfläche macht die ganze App unbenutzbar – das muss vor dem Release auffallen."""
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
