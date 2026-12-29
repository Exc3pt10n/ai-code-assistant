"""Liste der festen Fassungen (.github/bausteine.json) und das Skript, das sie erneuert. Alles ohne Internet."""
import datetime
import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bausteine_skript", ROOT / ".github/scripts/bausteine.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

HEUTE = datetime.datetime(2026, 12, 29, tzinfo=datetime.timezone.utc)


def _vor(tage):
    return (HEUTE - datetime.timedelta(days=tage)).isoformat()


# ------------------------------------------------------------------ Liste
def test_liste_passt_zum_code():
    liste = [{k: v for k, v in e.items() if k != "verfuegbar"} for e in b.laden()]
    assert liste == b.sammeln(), "Bitte ausführen: python .github/scripts/bausteine.py --liste"


def test_laufzeit_passt_zum_installationsprogramm():
    d = json.loads((ROOT / "kern/laufzeit.json").read_text(encoding="utf-8"))
    assert d == b.laufzeit(), "Bitte ausführen: python .github/scripts/bausteine.py --liste"
    start = (ROOT / "start.sh").read_text(encoding="utf-8")
    assert f"sys.version_info < ({d['mindestens'].replace('.', ', ')})" in start
    assert {"pywebview", "sqlglot", "pyodbc"} <= set(d["pakete"])


def test_jede_feste_fassung_gehoert_zu_einer_regel():
    assert b.unbekannte() == [], "Neue Regel in REGELN (.github/scripts/bausteine.py) eintragen"


def test_jede_regel_findet_etwas():
    for muster, regel, *_ in b.REGELN:
        assert any(re.search(regel, p.read_text(encoding="utf-8"), re.M) for p in b._dateien(ROOT, muster)), (muster, regel)


@pytest.mark.parametrize("zeile", [
    'PAKET = "neues-paket@1.2.3"', 'SHA256 = "' + "a" * 64 + '"', 'befehl = "pip install neu==1.2"',
    'URL = "https://example.org/releases/download/v1.2.3/neu.zip"', 'STAND = "' + "b" * 40 + '"', "FROM docker.io/library/neu:1"])
def test_unbekannte_fassung_faellt_auf(tmp_path, zeile):
    (tmp_path / "kern").mkdir()
    (tmp_path / "kern/neu.py").write_text(zeile + "\n", encoding="utf-8")
    assert len(b.unbekannte(tmp_path)) == 1


# ------------------------------------------------------------------ Auswahl
class Netz:
    """Nachgestellte Quellen: Fassung → Alter in Tagen, dazu Fassungen mit schwerer Lücke."""

    def __init__(self, fassungen, schwer=(), kaputt=()):
        self.fassungen_, self.schwer_, self.kaputt = fassungen, set(schwer), kaputt

    def __call__(self, url, daten=None):
        if any(k in url for k in self.kaputt):
            raise OSError("kein Internet")
        if "osv.dev" in url:
            vulns = [{"id": "GEHEIM-1", "database_specific": {"severity": "HIGH"}}] if daten["version"] in self.schwer_ else []
            return json.dumps({"vulns": vulns}).encode()
        if url.endswith(".zip"):
            return b"python " + url.encode()
        if url == "https://www.python.org/ftp/python/":
            return "".join(f'<a href="{v}/">{v}/</a>  {HEUTE - datetime.timedelta(days=t):%d-%b-%Y} 10:00  -\n'
                           for v, t in self.fassungen_.items()).encode()
        if "registry.npmjs.org" in url:
            return json.dumps({"time": {v: _vor(t) for v, t in self.fassungen_.items()},
                               "versions": {v: {"dist": {"integrity": "sha512-NEU" + v}} for v in self.fassungen_}}).encode()
        raise OSError(url)


def _wahl(fassungen, jetzt, schwer=()):
    return b.auswahl(b.Quellen(Netz(fassungen, schwer)), "npm:x", jetzt, HEUTE)


def test_neue_fassung_erst_nach_zwei_wochen():
    assert _wahl({"1.0.0": 90, "1.1.0": 13}, "1.0.0") == ("", "")
    assert _wahl({"1.0.0": 90, "1.1.0": 14, "1.2.0": 3}, "1.0.0") == ("1.1.0", "1.1.0")


def test_schwere_luecke_ohne_wartezeit():
    alle = {"1.0.0": 90, "1.1.0": 20, "1.2.0": 1, "1.3.0": 0}
    assert _wahl(alle, "1.0.0", ["1.0.0", "1.1.0"])[0] == "1.2.0"      # die älteste ohne Lücke
    assert _wahl(alle, "1.0.0", ["1.0.0"])[0] == "1.1.0"


def test_andere_hauptversion_nur_melden():
    assert _wahl({"1.0.0": 90, "2.0.0": 30}, "1.0.0") == ("", "2.0.0")


def test_vorabversionen_und_zurueckgezogene_zaehlen_nicht():
    d = {"time": {"1.1.0": _vor(30), "1.2.0-rc1": _vor(30)}, "versions": {"1.1.0": {"deprecated": "kaputt"}, "1.2.0-rc1": {}}}
    assert b.Quellen(lambda *a: json.dumps(d).encode()).fassungen("npm:x") == {}


@pytest.mark.parametrize("vektor, wert", [("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
                                          ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1), ("CVSS:3.1/AV:N", 0)])
def test_schwere_aus_dem_vektor(vektor, wert):
    assert b.cvss3(vektor) == wert


# ------------------------------------------------------------------ Ändern
@pytest.fixture
def kopie(tmp_path):
    for s in ("installer/build.ps1", "kern/plugins/sap/ui5.py", "installer/requirements.lock", "kern/updater.py"):
        (tmp_path / s).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / s).write_bytes((ROOT / s).read_bytes().replace(b"\r\n", b"\n"))      # Git legt sie unter Windows mit \r\n ab
    (tmp_path / ".github").mkdir()
    b.schreiben(tmp_path)
    return tmp_path


def _fassung(root, name):
    return next(e["fassung"] for e in b.sammeln(root) if e["name"] == name)


def test_python_samt_pruefsumme(kopie):
    q = b.Quellen(Netz({"3.14.99": 20, "3.15.1": 20, "3.16.0": 20}, kaputt=["npmjs", "github", "pypi"]))
    b.erneuern(kopie, q, HEUTE, sperre=lambda *a: None)
    text = (kopie / "installer/build.ps1").read_text(encoding="utf-8")
    assert '$PyVersion = "3.14.99"' in text
    summe = hashlib.sha256(b"python https://www.python.org/ftp/python/3.14.99/python-3.14.99-embed-amd64.zip").hexdigest()
    assert summe in text
    assert next(e for e in b.laden(kopie) if e["quelle"] == "python")["verfuegbar"] == "3.15.1"


def test_npm_samt_pruefsumme(kopie):
    b.erneuern(kopie, b.Quellen(Netz({"1.999.0": 20}, kaputt=["python.org", "github", "pypi"])), HEUTE, sperre=lambda *a: None)
    text = (kopie / "kern/plugins/sap/ui5.py").read_text(encoding="utf-8")
    assert 'VERSION = "1.999.0"' in text and 'SHA512 = "NEU1.999.0"' in text


@pytest.mark.parametrize("kaputt", [["npmjs", "python.org", "github", "pypi"], ["osv.dev", "python.org"], [".zip", "npmjs"]])
def test_ohne_internet_bleibt_der_code(kopie, kaputt):
    vorher = {p: p.read_bytes() for p in kopie.rglob("*") if p.is_file()}
    offen = b.erneuern(kopie, b.Quellen(Netz({"3.14.99": 20, "1.999.0": 20}, kaputt=kaputt)), HEUTE, sperre=lambda *a: None)
    assert {"Python (mitgeliefert)", "@openui5/types"} <= set(offen)
    assert {p: p.read_bytes() for p in kopie.rglob("*") if p.is_file()} == vorher


def _sperre(kopie, ergebnis, code=0):
    gesehen = []

    def lauf(args, cwd, **_):
        gesehen.append(args)
        (Path(cwd) / args[args.index("-o") + 1]).write_text(ergebnis, encoding="utf-8")
        return type("R", (), {"returncode": code})()
    q = b.Quellen(lambda url, d=None: json.dumps({"releases": {}}).encode())
    try:
        b.sperre_erneuern(kopie, "installer/requirements.lock", q, HEUTE, lauf)
    finally:
        assert gesehen[0][:3] == ["uv", "pip", "compile"] and "2026-12-15T00:00:00+00:00" in gesehen[0]


def test_sperrliste_behaelt_ihren_kopf(kopie):
    kopf = (kopie / "installer/requirements.lock").read_text(encoding="utf-8").splitlines()[:2]
    _sperre(kopie, "# von uv\nneu==1.0\n")
    assert (kopie / "installer/requirements.lock").read_text(encoding="utf-8").splitlines() == [*kopf, "neu==1.0"]


def test_sperrliste_bleibt_bei_fehler(kopie):
    vorher = (kopie / "installer/requirements.lock").read_bytes()
    with pytest.raises(ValueError):
        _sperre(kopie, "halb", 1)
    assert (kopie / "installer/requirements.lock").read_bytes() == vorher


def test_updater_folgt_der_sperrliste(kopie, monkeypatch):
    p, alt = kopie / "installer/requirements.lock", _fassung(kopie, "sqlglot")
    p.write_text(re.sub(rf"^sqlglot=={re.escape(alt)}(?:.*\\\n)+.*\n", "sqlglot==99.1 \\\n    --hash=sha256:" + "c" * 64 + " \\\n    --hash=sha256:" + "d" * 64 + "\n",
                        p.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    urls = {"urls": [{"filename": "sqlglot-99.1-py3-none-any.whl", "digests": {"sha256": "c" * 64}}]}
    monkeypatch.setattr(b, "holen", lambda url, d=None: json.dumps(urls).encode())
    b.feste_pakete(kopie)
    assert f'"sqlglot": ("99.1", "{"c" * 64}")' in (kopie / "kern/updater.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------ Pull-Request
def test_text_nennt_nur_bausteine_und_fassungen(kopie):
    vorher = b.laden(kopie)
    netz = Netz({"3.14.99": 1, "1.999.0": 1}, schwer=[e["fassung"] for e in vorher], kaputt=["github", "pypi"])
    b.erneuern(kopie, b.Quellen(netz), HEUTE, sperre=lambda *a: None)
    text = b.pr_text(vorher, b.laden(kopie))
    assert "1.999.0" in text
    assert not re.search(r"(?i)lücke|sicherheit|cve|ghsa|osv|dringend|geheim", text + (kopie / b.LISTE).read_text(encoding="utf-8"))


def test_ohne_aenderung_kein_pull_request(kopie):
    assert b.pr_text(b.laden(kopie), b.laden(kopie)) == ""


def test_workflow_fuehrt_nie_zusammen():
    text = (ROOT / ".github/workflows/bausteine.yml").read_text(encoding="utf-8")
    assert "pr merge" not in text and "auto" not in text
    assert "linux-tests.yml" in text and "windows-tests.yml" in text
