"""Feste Fassungen: Liste (kern/bausteine.json), Prüfung gegen den Code und der wöchentliche Workflow."""
import datetime
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

from kern import bausteine as B

WURZEL = Path(__file__).resolve().parents[1]


def _skript():
    pfad = WURZEL / ".github" / "scripts" / "bausteine.py"
    spec = importlib.util.spec_from_file_location("bausteine_skript", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_liste_ist_vollstaendig_und_ohne_veraltete_eintraege():
    unterschied = B.pruefen(WURZEL)
    assert unterschied["fehlt"] == [], f"Diese festen Fassungen stehen im Code, aber nicht in kern/bausteine.json: {unterschied['fehlt']}"
    assert unterschied["ueberzaehlig"] == [], f"Diese Eintraege stehen in kern/bausteine.json, aber nicht mehr im Code: {unterschied['ueberzaehlig']}"


def test_neue_feste_fassung_im_code_faellt_auf(tmp_path):
    """Wird eine feste Fassung im Code geändert und die Liste nicht, schlägt die Prüfung an."""
    (tmp_path / "installer").mkdir()
    (tmp_path / "installer" / "build.ps1").write_text(
        '$PyVersion = "3.99.0"\n$InnoSha = "' + "a" * 64 + '"      # 6.7.1\n'
        'Get-Geprueft "https://github.com/electron/rcedit/releases/download/v2.0.0/rcedit-x64.exe"\n',
        encoding="utf-8")
    unterschied = B.pruefen(tmp_path, B.laden())
    assert ("python (eingebettet)", "3.99.0", "installer/build.ps1") in unterschied["fehlt"]
    assert ("python (eingebettet)", "3.14.11", "installer/build.ps1") in unterschied["ueberzaehlig"]


def test_jeder_eintrag_nennt_fassung_fundstelle_und_quelle():
    for e in B.laden():
        assert e["version"] and e["stelle"] and e["quelle"], e
        assert (WURZEL / e["stelle"]).exists(), f"Fundstelle fehlt: {e['stelle']}"
        assert isinstance(e["warten"], int) and e["warten"] >= 0


def test_mitgelieferte_bausteine_stehen_in_den_dritthersteller_hinweisen():
    hinweise = (WURZEL / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8").lower()
    for e in B.laden():
        if not e["mitgeliefert"]:
            continue
        name = e["name"].split("(")[0].strip().lower()
        muster = re.escape(name).replace(r"\-", "[-_]")
        assert re.search(muster, hinweise), f"{e['name']} fehlt in THIRD-PARTY-NOTICES.md"


def test_keine_gpl_oder_lgpl_ohne_ausdruecklichen_wunsch():
    for e in B.laden():
        lizenz = e["lizenz"].upper().replace(" ", "")
        if "GPL" in lizenz:
            assert e["nur_auf_wunsch"] and not e["mitgeliefert"], f"{e['name']} ({e['lizenz']}) wird ohne Wunsch geladen"


def test_wartezeit_zwei_wochen_und_dringend_sofort():
    heute = datetime.date(2026, 12, 29)
    assert B.darf_uebernehmen(heute - datetime.timedelta(days=13), heute) is False
    assert B.darf_uebernehmen(heute - datetime.timedelta(days=14), heute) is True
    assert B.darf_uebernehmen(None, heute) is False
    assert B.darf_uebernehmen(heute, heute, dringend=True) is True
    assert B.darf_uebernehmen(heute - datetime.timedelta(days=400), heute, warten=30) is True


def test_neuere_fassung_und_reihen_bleiben():
    s = _skript()
    assert s.neuer("3.14.11", "3.14.12") is True
    assert s.neuer("3.14.11", "3.14.11") is False
    assert s.neuer("3.12", "3.12.7") is False           # Reihe gemeint: bleibt
    assert s.neuer("20", "22.12.0") is False
    assert s.neuer("8.0.x", "10.0.0") is False
    assert s.neuer("3.14.11", "3.15.0", gleiche_reihe=True) is False
    assert s.neuer("4.4.0", "4.5.0") is True


def _kandidat(neu, datum, dringend=False, version=None):
    return lambda e: {"version": version or neu, "datum": datum, "dringend": dringend}


def test_plan_nimmt_neue_fassung_erst_nach_wartezeit():
    s = _skript()
    eintrag = {"name": "pywebview", "version": "6.2.1", "stelle": "installer/requirements.lock",
               "quelle": "pypi:pywebview", "art": "pip", "warten": 14}
    heute = datetime.date(2026, 12, 29)
    frisch = s.plan([eintrag], _kandidat("6.3.0", heute - datetime.timedelta(days=3)), heute)
    assert frisch == []
    alt = s.plan([eintrag], _kandidat("6.3.0", heute - datetime.timedelta(days=15)), heute)
    assert [u["neu"] for u in alt] == ["6.3.0"]


def test_plan_nimmt_sicherheitskorrektur_sofort():
    s = _skript()
    eintrag = {"name": "pywebview", "version": "6.2.1", "stelle": "installer/requirements.lock",
               "quelle": "pypi:pywebview", "art": "pip", "warten": 14}
    heute = datetime.date(2026, 12, 29)
    sofort = s.plan([eintrag], _kandidat("6.2.2", heute, dringend=True), heute)
    assert [u["neu"] for u in sofort] == ["6.2.2"]


def test_schwere_luecke_wird_erkannt():
    s = _skript()
    assert s.schwere_luecke({"vulns": [{"database_specific": {"severity": "HIGH"}}]}) is True
    assert s.schwere_luecke({"vulns": [{"database_specific": {"severity": "MODERATE"}}]}) is False
    assert s.schwere_luecke({"vulns": [{"severity": [{"score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}]}]}) is True
    assert s.schwere_luecke({"vulns": [{"severity": [{"score": "CVSS:3.1/AV:L/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N"}]}]}) is False
    assert s.schwere_luecke({}) is False


def test_bericht_und_ausgabe_nennen_keine_luecken():
    """Das Repository ist öffentlich: kein Hinweis auf eine offene Lücke, keine Kennung."""
    s = _skript()
    updates = [{"name": "pywebview", "version": "6.2.1", "neu": "6.2.2", "dringend": True,
                "art": "pip", "stelle": "installer/requirements.lock", "quelle": "pypi:pywebview"}]
    text = s.bericht(updates) + "\n" + s.kurz(updates)
    assert "6.2.2" in text
    for verboten in ("CVE-", "GHSA-", "OSV-", "PYSEC-", "lücke", "luecke", "schwachstelle", "vulnerab", "dringend", "sofort"):
        assert verboten.lower() not in text.lower(), f"Ausgabe verrät zu viel: {verboten}"


def test_anwenden_ersetzt_fassung_und_schreibt_liste(tmp_path):
    s = _skript()
    (tmp_path / "kern").mkdir()
    (tmp_path / "kern" / "werkzeuge.py").write_text(
        'NPM_PACKAGES = ["pyright@1.1.414", "typescript@5.9.3"]\nCSHARP_LS = "0.30.0"\n', encoding="utf-8")
    updates = [{"name": "pyright", "version": "1.1.414", "neu": "1.1.500", "stelle": "kern/werkzeuge.py",
                "quelle": "npm:pyright", "art": "npm"},
               {"name": "csharp-ls", "version": "0.30.0", "neu": "0.31.0", "stelle": "kern/werkzeuge.py",
                "quelle": "nuget:csharp-ls", "art": "nuget"}]
    fertig = s.anwenden(tmp_path, updates)
    assert [u["name"] for u in fertig] == ["pyright", "csharp-ls"]
    t = (tmp_path / "kern" / "werkzeuge.py").read_text(encoding="utf-8")
    assert "pyright@1.1.500" in t and 'CSHARP_LS = "0.31.0"' in t and "typescript@5.9.3" in t
    liste = json.loads((tmp_path / "kern" / "bausteine.json").read_text(encoding="utf-8"))["bausteine"]
    assert ("pyright", "1.1.500", "kern/werkzeuge.py") in {(e["name"], e["version"], e["stelle"]) for e in liste}


def test_sperrlisten_werden_mit_datum_der_wartezeit_neu_geschrieben(tmp_path, monkeypatch):
    s = _skript()
    (tmp_path / "installer").mkdir()
    (tmp_path / "installer" / "x.lock").write_text(
        "# Neu erzeugen:\n#   uv pip compile --python-version 3.14 --generate-hashes --exclude-newer <Datum> "
        "requirements.txt -o installer/x.lock\npywebview==6.2.1 \\\n    --hash=sha256:aa\n", encoding="utf-8")
    gerufen = []

    class R:
        returncode = 0
    monkeypatch.setattr(s.subprocess, "run", lambda cmd, **kw: gerufen.append(cmd) or R())
    s.sperrlisten(tmp_path, ["x.lock"])
    assert len(gerufen) == 1
    erwartet = (datetime.date.today() - datetime.timedelta(days=B.WARTEN)).isoformat()
    assert f"--exclude-newer {erwartet}" in gerufen[0] and "requirements.txt" in gerufen[0]


def test_workflow_ist_woechentlich_prueft_osv_und_merged_nie():
    t = (WURZEL / ".github" / "workflows" / "bausteine.yml").read_text(encoding="utf-8")
    assert 'cron: "' in t and "workflow_dispatch" in t
    assert "gh pr create" in t and "--base main" in t
    assert "gh pr merge" not in t and "merge" not in t.split("gh pr create")[1]
    assert "osv" in (WURZEL / ".github" / "scripts" / "bausteine.py").read_text(encoding="utf-8").lower()
    assert "pull-requests: write" in t


def test_liste_laesst_sich_aus_dem_code_neu_schreiben(tmp_path):
    """--neu schreibt die Liste aus dem Code, ohne Netz – hier in einen Zwischenordner."""
    s = _skript()
    (tmp_path / "kern").mkdir()
    s.json_schreiben(tmp_path, B.sammeln(WURZEL))
    geschrieben = json.loads((tmp_path / "kern" / "bausteine.json").read_text(encoding="utf-8"))
    assert B.pruefen(WURZEL, geschrieben["bausteine"]) == {"fehlt": [], "ueberzaehlig": []}
    r = subprocess.run([__import__("sys").executable, "-c",
                        "import importlib.util,sys;spec=importlib.util.spec_from_file_location('b','.github/scripts/bausteine.py');"
                        "m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);print(m.bericht([])[:20])"],
                       cwd=WURZEL, capture_output=True, text=True)
    assert r.returncode == 0 and "Bausteine" in r.stdout
