"""Aufnahme in das offizielle ioBroker-Repository (kern/plugins/iobroker/aufnahme.py): Stand, Eintrag, Prüfanleitung, Bericht."""
import datetime
import json

import pytest

from kern.plugins.iobroker import aufnahme as auf
from kern.plugins.iobroker.aufnahme import AufnahmeFehler, Fund

RAW = "https://raw.githubusercontent.com/anna/ioBroker.demo/main/"
COMMON = {"extIcon": RAW + "admin/demo.png", "type": "energy"}
HEUTE = datetime.datetime(2026, 12, 28, tzinfo=datetime.timezone.utc)


def _liste(*namen, **version):
    d = {"_repoInfo": {"stable": True, "name": {"de": "Prüfung"}}}
    for n in sorted(namen):
        r = f"https://raw.githubusercontent.com/x/ioBroker.{n}/main/"
        d[n] = {"meta": r + "io-package.json", "icon": r + f"admin/{n}.png", "type": "energy", **version}
    return json.dumps(d, indent=2, ensure_ascii=False) + "\n"


def _npm(v="1.2.0", tag="2026-12-01T10:00:00.000Z"):
    return {"dist-tags": {"latest": v}, "versions": {v: {}}, "time": {v: tag}}


ANLEITUNG = """---
name: x
---
## ⚠️ REPORT FORMAT
```
**Checklist version:** ioBroker Adapter Checklist V3.5
**Skill version:** 1.31.1
## Pass 1 im Beispiel
```
## Setup
Use TaskCreate.
## Pass 1 — Full Checklist Review
Do not generate a report yet.
### Icon
Unique icon.
```bash
# By extension
### auch kein Titel
```
#### Ausnahme
Nie melden.
### Timers
Clear them.

---

## Pass 2 — Dynamic Object Validation
Scan all code paths.
## Pass 3 — Language
### File names
English.
## Final Report — delivery
Publish an artifact.
"""


@pytest.mark.parametrize("latest, stable, npm, schritt", [
    ({}, {}, None, "npm"), ({}, {}, _npm(), "latest"), ({"demo": {}}, {}, _npm(), "stable"),
    ({"demo": {}}, {"demo": {"version": "1.1.0"}}, _npm(), "update"), ({"demo": {}}, {"demo": {"version": "1.2.0"}}, _npm(), "fertig")])
def test_stand(latest, stable, npm, schritt):
    s = auf.stand("demo", latest, stable, npm, HEUTE)
    assert s.schritt == schritt and not s.zu_jung


def test_junge_version_wird_genannt():
    assert auf.stand("demo", {"demo": {}}, {}, _npm(tag="2026-12-27T10:00:00.000Z"), HEUTE).zu_jung
    assert not auf.stand("demo", {}, {}, _npm(tag="2026-12-27T10:00:00.000Z"), HEUTE).zu_jung       # latest nimmt sie sofort


def test_eintrag_latest_aendert_nur_eine_stelle():
    alt = _liste("alpha", "zeta")
    neu = auf.in_latest(alt, "demo", auf.eintrag("demo", "anna/ioBroker.demo", "main", COMMON))
    assert list(json.loads(neu)) == ["_repoInfo", "alpha", "demo", "zeta"]
    assert json.loads(neu)["demo"] == {"meta": RAW + "io-package.json", "icon": RAW + "admin/demo.png", "type": "energy"}
    assert set(alt.splitlines()) <= set(neu.splitlines()) and "Prüfung" in neu
    with pytest.raises(AufnahmeFehler, match="already"):
        auf.in_latest(neu, "demo", {"type": "energy"})


def test_eintrag_stable():
    alt, latest = _liste("alpha", version="1.0.0"), _liste("alpha", "demo")
    neu = auf.in_stable(alt, latest, "demo", "1.2.0", _npm())
    assert json.loads(neu)["demo"]["version"] == "1.2.0" and list(json.loads(neu)["demo"]) == ["meta", "icon", "type", "version"]
    assert json.loads(auf.in_stable(neu, latest, "demo", "1.3.0", _npm("1.3.0")))["demo"]["version"] == "1.3.0"
    for args in ((alt, _liste("alpha"), "demo", "1.2.0"), (alt, latest, "demo", "9.9.9"), (alt, latest, "demo", "1.2.0-beta.1"),
                 (neu, latest, "demo", "1.2.0")):
        with pytest.raises(AufnahmeFehler):
            auf.in_stable(*args, _npm())


@pytest.mark.parametrize("repo, common", [
    ("anna/demo", COMMON), ("anna/ioBroker.demo", {**COMMON, "extIcon": "https://boese.example/x.png"}),
    ("anna/ioBroker.demo", {**COMMON, "type": ""}), ("anna/x/ioBroker.demo", COMMON)])
def test_falsche_angaben(repo, common):
    with pytest.raises(AufnahmeFehler):
        auf.eintrag("demo", repo, "main", common)


def test_unbekannte_form_der_liste_bricht_ab():
    neu = auf.eintrag("demo", "anna/ioBroker.demo", "main", COMMON)
    for text in ("kaputt", "[]", json.dumps(json.loads(_liste("alpha")), indent=4)):
        with pytest.raises(AufnahmeFehler):
            auf.in_latest(text, "demo", neu)


def test_anleitung_in_abschnitten():
    a = auf.anleitung_lesen(ANLEITUNG)
    assert (a.version, a.checkliste) == ("1.31.1", "ioBroker Adapter Checklist V3.5")
    assert [x.titel for x in a.abschnitte] == ["Icon", "Timers", "Dynamic Object Validation", "File names"]
    assert "Nie melden." in a.abschnitte[0].text and "auch kein Titel" in a.abschnitte[0].text
    alles = "".join(x.text for x in a.abschnitte)
    assert "TaskCreate" not in alles and "artifact" not in alles and "---" not in alles
    assert [len(p) for p in auf.portionen(a, 10_000)] == [4] and [len(p) for p in auf.portionen(a, 1)] == [1, 1, 1, 1]


def test_anleitung_mit_neuem_aufbau():
    with pytest.raises(AufnahmeFehler, match="new structure"):
        auf.anleitung_lesen(ANLEITUNG.replace("## Pass 3", "## Phase 3"))


def _bericht(**mehr):
    werte = dict(name="demo", version="1.2.0", repo="anna/ioBroker.demo", a=auf.anleitung_lesen(ANLEITUNG), pruefer="AI Code Assistant, modell",
                 bestanden=["Icon"], funde=[Fund("Timers not cleared", "# Achtung\nText", [f"main.js:{n}" for n in range(7)])], hinweise=[],
                 jetzt=datetime.datetime(2026, 12, 28, 9, 5, 3))
    return auf.bericht(**{**werte, **mehr})


def test_bericht_im_vorgeschriebenen_format():
    datei, t = _bericht()
    assert datei == "AdapterReview_demo_20261228_090503.md"
    assert t.startswith("**Report generated:** 2026-12-28 09:05:03") and "**Reviewer:** AI Code Assistant, modell / automated review" in t
    stellen = [t.index(x) for x in ("## Status of Previous Review Findings\n\nNo previous review.", "## Full Re-Review Results (Checklist V3.5)",
                                    "#### ✅ PASS items\n\n- [x] Icon", "#### 🔴 ACTIONABLE FINDINGS\n\n#### Timers not cleared",
                                    "#### ⚠️ OBSERVATIONS\n\nnone")]
    assert stellen == sorted(stellen)
    assert "- and 2 more" in t and "\n# Achtung" not in t


def test_nachpruefung_liest_den_alten_bericht():
    assert auf.funde_aus(_bericht()[1]) == ["Timers not cleared"]
    assert auf.funde_aus(_bericht(funde=[])[1]) == [] == auf.funde_aus("etwas anderes")
    assert "- Timers not cleared: fixed" in _bericht(vorher="alt.md", status={"Timers not cleared": "behoben"})[1]
