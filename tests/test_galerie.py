"""Screenshots im Chat als Galerie (kern/ui/galerie.js)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from kern import server

UI = Path(__file__).resolve().parent.parent / "kern" / "ui"


def _node(skript):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    skript = f"const G = require({json.dumps(str(UI / 'galerie.js'))});\n{skript}"
    r = subprocess.run([node, "-"], input=skript, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


@pytest.mark.parametrize("url, name", [
    ("http://localhost:8099/", "localhost:8099"), ("http://localhost:8099/#/rooms", "/#/rooms"),
    ("http://localhost:8099/a%20b?x=1", "/a b?x=1"), ("http://localhost:8099/100%", "/100%"),
    ("file:///C:/Projekt/index.html", "index.html"), ("site/index.html", "site/index.html")])
def test_short_name_tells_pages_apart(url, name):
    assert _node(f"console.log(JSON.stringify(G.kurz({json.dumps(url)})))") == name


def test_work_goes_on_above_the_gallery():
    """Steht nur die Galerie (und „Denkt nach …“) unter dem Arbeitsblock, geht es darin weiter. Nach einer Antwort nicht."""
    assert _node("""
const reihe = (...n) => n.map((name) => ({ name })).map((e, i, a) => Object.assign(e, { previousElementSibling: a[i - 1] || null }));
const t = (liste, g, d) => ({ el: { lastElementChild: liste.at(-1) }, galerie: g && { karte: g }, thinking: d || null });
const a = reihe("arbeit", "galerie"), b = reihe("arbeit", "galerie", "denkt"), c = reihe("arbeit", "galerie", "antwort"), d = reihe("arbeit");
console.log(JSON.stringify([t(a, a[1]), t(b, b[1], b[2]), t(c, c[1]), t(d)].map((x) => G.letzter(x).name)));
""") == ["arbeit", "arbeit", "antwort", "arbeit"]


def test_every_script_of_the_page_is_served():
    skripte = re.findall(r'<script src="([^"]+)"', (UI / "index.html").read_text(encoding="utf-8"))
    assert "/galerie.js" in skripte and not set(skripte) - set(server.STATIC)
