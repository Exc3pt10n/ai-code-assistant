"""Neues Python und neue Pakete ausliefern: Vergleich mit der Installation, Installationsprogramm laden, prüfen und starten."""
import hashlib
import json
import sys
import threading
import time

import pytest

from kern import server, unterschrift, updater
from test_unterschrift import COMMIT, OEFF, PRIVAT, Ablage, _programm

SETUP = b"MZ Installationsprogramm"
NAME = "AI-Code-Assistant-Setup-0.40.0.exe"


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    """Version 0.40.0 ist unterschrieben und veröffentlicht, installiert ist 0.39.0 mit mitgeliefertem Python."""
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", (OEFF,))
    monkeypatch.setattr(updater, "data_dir", lambda: tmp_path / "daten")
    monkeypatch.setattr(updater, "__version__", "0.39.0")
    a = Ablage()
    a.dateien["kern/laufzeit.json"] = json.dumps({"python": "3.99.1", "mindestens": "3.10", "pakete": {}})
    veroeffentlichen(a)
    yield a
    a.srv.shutdown()
    a.srv.server_close()


def veroeffentlichen(a, privat=PRIVAT, summe=None):
    a.releases = a.releases[:1]
    a.anlegen("v0.40.0", False)
    r = a.releases[1]
    a.anhaenge[r["id"] + 1] = SETUP
    a.anhaenge[r["id"]] = a.anhaenge[r["id"]].replace(b"c" * 64, (summe or hashlib.sha256(SETUP).hexdigest()).encode())
    if privat:
        a.unterschreiben(1, COMMIT, privat)


@pytest.fixture
def site(tmp_path, monkeypatch):
    s = tmp_path / "python/Lib/site-packages"
    for name, v in (("sqlglot", "30.1.0"), ("Typing_Extensions", "4.0")):
        d = s / f"{name}-{v}.dist-info"
        d.mkdir(parents=True)
        (d / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {v}\n")
    monkeypatch.setattr(updater, "_embedded_site_packages", lambda: s)
    return s


# ------------------------------------------------------------------ Vergleich
def test_was_fehlt(site):
    lz = {"python": "3.14.11", "pakete": {"sqlglot": "30.1.0", "typing-extensions": "4.0"}}
    assert updater.fehlt(lz, version=(3, 14, 11)) == []
    assert updater.fehlt(lz, version=(3, 15, 0)) == []                    # neuer als nötig stört nicht
    assert updater.fehlt(lz, version=(3, 12, 10)) == ["Python 3.14.11"]
    lz["pakete"] = {"sqlglot": "30.2", "neu": "1.0"}
    assert updater.fehlt(lz, version=(3, 14, 11)) == ["sqlglot 30.2", "neu 1.0"]
    assert updater.fehlt({}) == []                                         # ältere Versionen nennen nichts


def test_eigenes_python_pflegt_der_nutzer(monkeypatch):
    monkeypatch.setattr(updater, "_embedded_site_packages", lambda: None)
    assert updater.fehlt({"python": "9.9.9", "pakete": {"neu": "1"}}) == []


@pytest.mark.parametrize("roh", [b"", b"kaputt", b"[]", b'{"pakete": 1}', b"\xff"])
def test_unlesbare_angaben(roh):
    assert updater.laufzeit_lesen(roh) == {}


def test_kleines_update_tauscht_nur_den_code(ablage, site, tmp_path):
    ablage.dateien["kern/laufzeit.json"] = json.dumps({"python": "3.10.0", "pakete": {"sqlglot": "30.0"}})
    veroeffentlichen(ablage)
    root = _programm(tmp_path)
    assert updater.install("o/r", api=ablage.api, root=root)["changed"]
    assert (root / "kern/server.py").read_text() == "neu\n"


def test_neues_python_laesst_die_installation_stehen(ablage, site, tmp_path):
    root = _programm(tmp_path)
    assert updater.install("o/r", api=ablage.api, root=root) == {"version": "0.40.0", "fehlt": ["Python 3.99.1"]}
    assert (root / "kern/server.py").read_text() == "alt\n"


def test_linux_bekommt_nur_einen_hinweis(ablage, tmp_path):
    ablage.dateien["kern/laufzeit.json"] = json.dumps({"python": "3.99.1", "mindestens": "3.98", "pakete": {}})
    veroeffentlichen(ablage)
    root = _programm(tmp_path)
    with pytest.raises(updater.UpdateError, match="3.98"):
        updater.install("o/r", api=ablage.api, root=root)
    assert (root / "kern/server.py").read_text() == "alt\n"


# ------------------------------------------------------------------ Laden und Prüfen
def test_laden(ablage):
    p = updater.installer_laden("o/r", "0.40.0", api=ablage.api)
    assert p.name == NAME and p.read_bytes() == SETUP


@pytest.mark.parametrize("wie, meldung", [({"summe": "d" * 64}, "Prüfsumme"), ({"privat": None}, "unterschrieben"),
                                          ({"privat": bytes(32)}, "unterschrieben")])
def test_falsche_pruefsumme_oder_unterschrift(ablage, tmp_path, wie, meldung):
    veroeffentlichen(ablage, **wie)
    with pytest.raises(updater.UpdateError, match=meldung):
        updater.installer_laden("o/r", "0.40.0", api=ablage.api)
    assert not list((tmp_path / "daten").rglob("*.exe"))


def test_ausgetauschtes_programm(ablage, tmp_path):
    ablage.anhaenge[ablage.releases[1]["id"] + 1] = b"MZ etwas anderes"
    with pytest.raises(updater.UpdateError, match="Prüfsumme"):
        updater.installer_laden("o/r", "0.40.0", api=ablage.api)
    assert not list((tmp_path / "daten").rglob("*.exe"))


def test_nie_eine_aeltere_version(ablage, monkeypatch):
    monkeypatch.setattr(updater, "__version__", "0.41.0")
    with pytest.raises(updater.UpdateError, match="andere Version"):
        updater.installer_laden("o/r", "0.40.0", api=ablage.api)


def test_ohne_internet(ablage, tmp_path):
    with pytest.raises(updater.UpdateError, match="nicht erreichbar"):
        updater.installer_laden("o/r", "0.40.0", api="http://127.0.0.1:9")
    assert not list((tmp_path / "daten").rglob("*.exe"))


# ------------------------------------------------------------------ Starten und Ergebnis
def test_starten(ablage, tmp_path, monkeypatch):
    rufe = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda args, **kw: rufe.append((args, kw)))
    p = updater.installer_laden("o/r", "0.40.0", api=ablage.api)
    updater.installer_starten(p, "0.40.0", "/projekt", root=tmp_path / "app")
    (args, kw), = rufe
    assert args[0] == str(p) and f"/DIR={tmp_path / 'app'}" in args and "/NEUSTART=1" in args
    assert f"/WARTEN={updater.os.getpid()}" in args and kw["cwd"] == str(p.parent)
    # wieder gestartet, aber es läuft noch die alte Version
    r = updater.installer_ergebnis()
    assert r["project"] == "/projekt" and "0.40.0" in r["fehler"] and "installation.log" in r["fehler"]
    assert updater.installer_ergebnis() == {}                              # nur einmal melden


def test_ergebnis_nach_erfolg_raeumt_auf(ablage, tmp_path, monkeypatch):
    monkeypatch.setattr(updater.subprocess, "Popen", lambda *a, **kw: None)
    updater.installer_starten(updater.installer_laden("o/r", "0.40.0", api=ablage.api), "0.40.0")
    monkeypatch.setattr(updater, "__version__", "0.40.0")
    assert updater.installer_ergebnis() == {"project": None, "fehler": ""}
    assert not (tmp_path / "daten/update").exists()


# ------------------------------------------------------------------ App
class _Frei:
    def frei_oder_fehler(self):
        pass


@pytest.fixture
def app(ablage, monkeypatch):
    a = server.App.__new__(server.App)
    a.settings = {"update_repo": "o/r", "update_api": ablage.api, "auto_update": True}
    a.update, a.update_lock, a.project, a.agent, a.queue_cur, a.geplant = {"status": "idle"}, threading.Lock(), None, None, None, _Frei()
    a.gesendet, a.beendet, a.gestartet = [], [], []
    a.bus = type("Bus", (), {"publish": lambda self, ev: a.gesendet.append(ev["status"])})()
    a._beenden = lambda: a.beendet.append(1)
    monkeypatch.setattr(updater, "installer_starten", lambda *x: a.gestartet.append(x))
    return a


def _bis(app, *status):
    ende = time.time() + 10
    while (app.update["status"] not in status or app.update_lock.locked()) and time.time() < ende:
        time.sleep(0.02)
    return app.update


def test_automatisch_nur_anbieten_dann_ein_klick(app, site, tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "INSTALL_DIR", _programm(tmp_path))
    monkeypatch.setattr(updater.install, "__defaults__", (*updater.install.__defaults__[:-1], updater.INSTALL_DIR))
    app.check_update()
    assert app.update["status"] == "installer" and app.update["fehlt"] == ["Python 3.99.1"] and not app.gestartet
    app.installer_update()
    assert _bis(app, "closing")["status"] == "closing"
    for _ in range(100):
        if app.beendet:
            break
        time.sleep(0.02)
    assert app.beendet and app.gestartet[0][1] == "0.40.0"


def test_code_schon_neu_python_noch_alt(app, site, tmp_path, monkeypatch):
    """So kommt es von einer Version, deren Updater die Angaben noch nicht kannte."""
    monkeypatch.setattr(updater, "__version__", "0.40.0")
    root = _programm(tmp_path)
    (root / "kern/laufzeit.json").write_text('{"python": "3.99.1"}')
    monkeypatch.setattr(updater, "INSTALL_DIR", root)
    app.check_update()
    assert app.update["status"] == "installer" and app.update["latest"] == "0.40.0"


def test_fehler_beim_laden_laesst_die_app_laufen(app, ablage):
    veroeffentlichen(ablage, summe="d" * 64)
    app.update = {"status": "installer", "latest": "0.40.0", "fehlt": ["Python 3.99.1"]}
    app.installer_update()
    u = _bis(app, "installer")
    for _ in range(100):
        if u.get("message"):
            break
        time.sleep(0.02)
        u = app.update
    assert "Prüfsumme" in u["message"] and u["fehlt"] and not app.gestartet and not app.beendet


def test_nicht_waehrend_eines_auftrags(app):
    app.update, app.queue_cur = {"status": "installer", "latest": "0.40.0"}, {"id": 1}
    with pytest.raises(ValueError):
        app.installer_update()
    assert app.update["status"] == "installer" and not app.gestartet


def test_ohne_angebot_startet_nichts(app):
    app.installer_update()
    assert not app.gesendet and not app.gestartet


def test_laufende_app_hat_ihre_eigenen_angaben():
    assert updater._hiesige_laufzeit()["python"] and sys.version_info[:2] >= updater.parse_version(updater._hiesige_laufzeit()["mindestens"])
