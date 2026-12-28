"""Ein Syntaxfehler in einem Skript der Oberfläche macht die ganze App unbenutzbar – das muss vor dem Release auffallen."""
import json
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


def _farben(css, dunkel):
    bloecke = re.findall(r":root \{(.*?)\n\s*\}", css, re.S)[:2]
    farben = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6})", bloecke[0]))
    return farben | dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6})", bloecke[1])) if dunkel else farben


def _kontrast(a, b):
    def hell(c):
        w = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, bl = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in w]
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    x, y = sorted((hell(a), hell(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


@pytest.mark.parametrize("dunkel", [False, True], ids=["hell", "dunkel"])
def test_text_colours_are_readable(dunkel):
    """WCAG AA: auch Nebentexte (Uhrzeit, Hinweise) brauchen mindestens 4,5:1 auf jedem Untergrund."""
    f = _farben((UI / "style.css").read_text(encoding="utf-8"), dunkel)
    zu_schwach = {(t, g): round(_kontrast(f[t], f[g]), 2) for t in ("text", "muted", "faint", "warn", "err", "ok")
                  for g in ("bg", "panel", "raised") if _kontrast(f[t], f[g]) < 4.5}
    assert not zu_schwach, zu_schwach


def test_layout_follows_the_size_of_the_interface():
    """Media-Queries kennen die eingestellte Größe der Oberfläche nicht: Bei 200 % bräche das Fenster."""
    css, js = (UI / "style.css").read_text(encoding="utf-8"), (UI / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"@media[^{]*(?:min|max)-width", css) and "matchMedia" not in js
    stufen = set(re.search(r"for \(const px of \[([\d, ]+)\]\) c\.toggle", js)[1].split(", "))
    assert set(re.findall(r"\.w(\d{3,4})\b", css)) <= stufen


def test_new_cards_take_the_focus_only_through_the_guard():
    """Wer gerade tippt, darf mit dem nächsten Leerzeichen keinen Plan bestätigen: Nur kartenFokus setzt den Fokus."""
    js = (UI / "app.js").read_text(encoding="utf-8")
    for name in ("questionCard", "planCard", "choiceCard"):
        rumpf = re.search(rf"\nfunction {name}\(.*?\n\}}\n", js, re.S)[0]
        assert "kartenFokus(c, " in rumpf and not re.search(r"setTimeout\([^\n]*focus", rumpf), name


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_collapsed_test_finding_still_names_what_to_look_at():
    """Der Befund ist zugeklappt: Was man sich ansehen sollte, muss trotzdem in der sichtbaren Zeile stehen."""
    js = (UI / "app.js").read_text(encoding="utf-8")
    code = ("const T = (s, ...w) => s.raw ? s.reduce((a, x, i) => a + w[i - 1] + x) : s, esc = (s) => s, ic = () => '';\n"
            "const el = (t, k, html) => ({html, querySelector: () => ({appendChild() {}})});\n"
            + js[js.index("function beweisCard"):js.index("function resultCard")]
            + "const zeile = (b) => beweisCard({vorher: {rot: 0, fehlt: 0}, gegenprobe: {geprueft: 5, erkannt: 5, offen: []}, ...b}).html.match(/<summary>.*?<\\/summary>/s)[0];\n"
              "console.log(JSON.stringify([zeile({status: 'nicht', gegenprobe: {geprueft: 5, erkannt: 3, offen: [{}, {}]}, anforderungen: [{text: 'x', ok: false}]}),"
              " zeile({status: 'teilweise', vorher: {rot: 1, fehlt: 0}, alte_tests: ['test_a.py']}), zeile({status: 'belegt', vorher: {rot: 1, fehlt: 0}})]))")
    gering, mittel, hoch = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert "kein Test scheitert ohne die Änderung" in gering and "2 von 5 eingebauten Fehlern nicht bemerkt" in gering and "nicht jede Regel" in gering
    assert "mittel" in mittel and "frühere Tests angepasst oder entfernt" in mittel
    assert "hoch" in hoch and "bw-kurz" not in hoch
