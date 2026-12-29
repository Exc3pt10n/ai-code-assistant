"""Teil 2: Jedes Release nennt Python und Pakete; reicht der Tausch des Programmcodes nicht, bietet AICA das
Installationsprogramm an – geladen, geprüft (Prüfsumme und Unterschrift), darüber installiert und neu gestartet."""
import datetime
import hashlib
import importlib.util
import io
import json
import threading
import urllib.error
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from kern import installerhelfer, unterschrift, updater

WURZEL = Path(__file__).resolve().parents[1]
PRIVAT = bytes(range(32))
OEFFENTLICH = unterschrift.oeffentlich(PRIVAT).hex()
SETUP_NAME = "AI-Code-Assistant-Setup-9.9.9.exe"
SETUP_INHALT = b"MZ" + b"setup-inhalt" * 100
LAUFZEIT = {"python": "3.14.12", "reihe": "3.14",
            "pakete": {"pywebview": "6.2.1", "sqlglot": "30.39.0", "pyodbc": "5.5.0"}}


def _laufzeit(root: Path) -> dict:
    spec = importlib.util.spec_from_file_location("laufzeit_skript", root / ".github" / "scripts" / "laufzeit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.laufzeit(root)


class _Release:
    """Fake-GitHub: ein Release mit Installationsprogramm, Laufzeit-Angaben, Prüfsummen und Unterschrift."""

    def __init__(self, version="9.9.9", laufzeit=None, mit_setup=True, mit_unterschrift=True,
                 falsche_summe=False, mit_laufzeit=True):
        self.version = version
        self.assets: dict[int, tuple[str, bytes]] = {}
        dateien: dict[str, bytes] = {}
        if mit_setup:
            dateien[SETUP_NAME] = SETUP_INHALT
        if mit_laufzeit:
            dateien[updater.LAUFZEIT] = json.dumps(laufzeit or LAUFZEIT).encode()
        summen = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in dateien.items())
        if falsche_summe:
            summen = summen.replace(hashlib.sha256(SETUP_INHALT).hexdigest(), "0" * 64)
        self.assets[1] = (updater.PRUEFSUMMEN, summen.encode())
        self.assets[2] = (unterschrift.DATEI,
                          json.dumps(unterschrift.freigabe(PRIVAT, version, "a" * 40, summen.encode())).encode())
        nr = 3
        for name, daten in dateien.items():
            self.assets[nr] = (name, daten)
            nr += 1
        if not mit_unterschrift:
            self.assets.pop(2)

    def start(self):
        release = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.endswith("/releases/latest"):
                    body = json.dumps({"tag_name": f"v{release.version}", "draft": False, "prerelease": False}).encode()
                elif f"/releases/tags/v{release.version}" in self.path:
                    body = json.dumps({"tag_name": f"v{release.version}", "assets": [
                        {"id": nr, "name": n, "digest": "sha256:" + hashlib.sha256(d).hexdigest()}
                        for nr, (n, d) in release.assets.items()]}).encode()
                elif "/releases/assets/" in self.path:
                    nr = int(self.path.rsplit("/", 1)[1])
                    if nr not in release.assets:
                        self.send_response(404); self.end_headers(); return
                    name, daten = release.assets[nr]
                    body = daten if name != updater.PRUEFSUMMEN else daten
                else:
                    self.send_response(404); self.end_headers(); return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@pytest.fixture
def unterschrieben(monkeypatch):
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", (OEFFENTLICH,))


def test_release_nennt_python_und_pakete():
    lz = _laufzeit(WURZEL)
    assert lz["python"].count(".") == 2 and lz["reihe"] == ".".join(lz["python"].split(".")[:2])
    assert {"pywebview", "sqlglot", "pyodbc"} <= set(lz["pakete"])
    text = (WURZEL / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8")
    assert "laufzeit.py > AICA-LAUFZEIT.json" in text
    assert 'pruefsummen.py "$setup" AICA-LAUFZEIT.json' in text
    assert 'gh release create "$tag" "$setup" AICA-LAUFZEIT.json' in text


def test_laufzeit_kommt_nur_mit_passender_unterschrift_ins_release(tmp_path, unterschrieben):
    srv, api = _Release().start()
    try:
        info = updater.laufzeit("o/kern", "v9.9.9", "", api)
        assert info == LAUFZEIT
    finally:
        srv.shutdown()


def test_laufzeit_mit_falscher_summe_wird_abgelehnt(tmp_path, unterschrieben, monkeypatch):
    release = _Release()
    # Die Laufzeit-Angaben werden nach der Unterschrift ausgetauscht
    for nr, (name, daten) in list(release.assets.items()):
        if name == updater.LAUFZEIT:
            release.assets[nr] = (name, json.dumps({**LAUFZEIT, "python": "3.99.0"}).encode())
    srv, api = release.start()
    try:
        with pytest.raises(updater.UpdateError) as e:
            updater.laufzeit("o/kern", "v9.9.9", "", api)
        assert "Prüfsummen" in str(e.value)
    finally:
        srv.shutdown()


def test_vergleich_auch_bei_kleineren_unterschieden():
    info = {"python": "3.14.12", "pakete": {"pywebview": "6.2.1", "pyodbc": "5.5.0"}}
    gleich = updater.braucht_installer(info, (3, 14, 12), {"pywebview": "6.2.1", "pyodbc": "5.5.0"}, eingebettet=True)
    assert gleich["noetig"] is False and gleich["gruende"] == []
    kleiner = updater.braucht_installer(info, (3, 14, 11), {"pywebview": "6.2.1", "pyodbc": "5.5.0"}, eingebettet=True)
    assert kleiner["noetig"] and any("3.14.11" in g for g in kleiner["gruende"])
    paket = updater.braucht_installer(info, (3, 14, 12), {"pywebview": "6.2.0", "pyodbc": "5.5.0"}, eingebettet=True)
    assert paket["noetig"] and any("pywebview" in g for g in paket["gruende"])
    fehlt = updater.braucht_installer(info, (3, 14, 12), {"pywebview": "6.2.1"}, eingebettet=True)
    assert fehlt["noetig"] and any("pyodbc" in g for g in fehlt["gruende"])
    ohne = updater.braucht_installer(info, (3, 14, 11), {"pywebview": "6.2.0", "pyodbc": "1"}, eingebettet=False)
    assert ohne["noetig"] is False               # Linux, .venv: Python kommt vom System
    assert updater.braucht_installer(None, (3, 14, 11), {}, eingebettet=True)["noetig"] is False


def test_installationsprogramm_wird_geprueft_geladen_und_gestartet(tmp_path, unterschrieben):
    srv, api = _Release().start()
    try:
        info = updater.installationsprogramm("o/kern", "v9.9.9", "", api)
        assert info["name"] == SETUP_NAME and info["sha256"] == hashlib.sha256(SETUP_INHALT).hexdigest()
        ziel = tmp_path / SETUP_NAME
        datei = updater.lade_installer("o/kern", "v9.9.9", "", api, ziel=ziel)
        assert datei.read_bytes() == SETUP_INHALT
    finally:
        srv.shutdown()


def test_falsche_pruefsumme_des_installationsprogramms(tmp_path, unterschrieben):
    release = _Release(falsche_summe=True)
    srv, api = release.start()
    ziel = tmp_path / SETUP_NAME
    try:
        with pytest.raises(updater.UpdateError) as e:
            updater.lade_installer("o/kern", "v9.9.9", "", api, ziel=ziel)
        assert "Prüfsumme" in str(e.value)
        assert not ziel.exists(), "die geladene Datei muss wieder weg sein"
    finally:
        srv.shutdown()


def test_fehlende_unterschrift_des_herausgebers(tmp_path, unterschrieben):
    srv, api = _Release(mit_unterschrift=False).start()
    try:
        with pytest.raises(updater.UpdateError) as e:
            updater.installationsprogramm("o/kern", "v9.9.9", "", api)
        assert "unterschrieben" in str(e.value)
        with pytest.raises(updater.UpdateError):
            updater.lade_installer("o/kern", "v9.9.9", "", api, ziel=tmp_path / SETUP_NAME)
        assert not (tmp_path / SETUP_NAME).exists()
    finally:
        srv.shutdown()


def test_fehlendes_internet_haelt_die_alte_fassung(unterschrieben):
    def kein_netz(url):
        raise urllib.error.URLError("kein Netz")
    with pytest.raises(updater.UpdateError) as e:
        updater.lade_installer("o/kern", "v9.9.9", "", "http://127.0.0.1:1", ziel=Path("/tmp/gibt-es-nicht"),
                               fetch=lambda url: (_ for _ in ()).throw(updater.UpdateError("GitHub nicht erreichbar (kein Netz).")))
    assert "nicht erreichbar" in str(e.value)


def test_abbruch_der_installation_startet_die_alte_fassung(tmp_path, monkeypatch):
    """Bricht der Nutzer das Installationsprogramm ab (Inno Setup: 5), bleibt die alte Fassung und wird gestartet."""
    setup = tmp_path / SETUP_NAME
    setup.write_bytes(b"x")
    exe = tmp_path / "AI Code Assistant.exe"
    exe.write_bytes(b"x")
    gestartet = []
    monkeypatch.setattr(installerhelfer, "warten", lambda pid, **k: True)
    monkeypatch.setattr(installerhelfer, "starten", lambda e: gestartet.append(e) or True)

    class R:
        returncode = 5                                   # vom Nutzer abgebrochen
    monkeypatch.setattr(installerhelfer, "installieren", lambda s: R().returncode)
    assert installerhelfer.main(["0", str(setup), str(exe)]) == 0
    assert not setup.exists(), "der Download im Temp-Ordner wird aufgeräumt"
    assert gestartet == [str(exe)], "nach dem Abbruch startet die alte Fassung wieder"

    # Fehler im Installationsprogramm: alte Fassung wird ebenfalls wieder gestartet
    gestartet.clear()
    monkeypatch.setattr(installerhelfer, "installieren", lambda s: (_ for _ in ()).throw(OSError("kaputt")))
    assert installerhelfer.main(["0", str(tmp_path / "fehlt.exe"), str(exe)]) == 1
    assert gestartet == [str(exe)]


def test_installerhelfer_wartet_auf_das_ende_von_aica(monkeypatch):
    folge = iter([True, True, False])
    monkeypatch.setattr(installerhelfer, "_lebt", lambda pid: next(folge))
    zeit = {"t": 0.0}

    def uhr():
        zeit["t"] += 0.4
        return zeit["t"]
    assert installerhelfer.warten(123, timeout=10, schlaf=lambda s: None, uhr=uhr) is True
    monkeypatch.setattr(installerhelfer, "_lebt", lambda pid: True)
    assert installerhelfer.warten(123, timeout=0.5, schlaf=lambda s: None, uhr=uhr) is False


def test_installer_startet_aica_nach_dem_ausfuehren_wieder(tmp_path):
    exe = tmp_path / "AI Code Assistant.exe"
    exe.write_bytes(b"x")
    gerufen = []
    assert installerhelfer.starten(str(exe), popen=lambda args, **kw: gerufen.append(args))
    assert gerufen and gerufen[0][0] == str(exe) and "-m" in gerufen[0]
    assert installerhelfer.starten(str(tmp_path / "fehlt.exe"), popen=lambda *a, **k: None) is False


def test_befehl_des_installationsprogramms_ist_still(tmp_path):
    gerufen = []

    class R:
        returncode = 0
    assert installerhelfer.installieren("C:/Setup.exe", run=lambda args, **kw: gerufen.append(args) or R()) == 0
    assert gerufen[0][0] == "C:/Setup.exe"
    assert "/VERYSILENT" in gerufen[0] and "/NORESTART" in gerufen[0] and "/SUPPRESSMSGBOXES" in gerufen[0]


def test_unter_linux_nur_ein_hinweis(monkeypatch, tmp_path):
    """Unter Linux kommt Python vom System: kein Installationsprogramm, nur ein Hinweis."""
    from kern import server
    from test_core import settings
    import sys as _sys
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(_sys, "platform", "linux")
    monkeypatch.setattr(updater, "installer_moeglich", lambda: False)
    app = server.App(settings(tmp_path))
    monkeypatch.setattr(app, "warmup", lambda: None)
    app.install_update_installer()
    assert app.update["status"] == "error"
    assert "nur für Windows" in app.update["message"]
    assert app.state()["update"]["installer_moeglich"] is False


def test_fehlgeschlagener_download_laesst_die_alte_fassung_weiterlaufen(monkeypatch, tmp_path):
    from kern import server
    from test_core import settings

    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(updater, "installer_moeglich", lambda: True)
    app = server.App(settings(tmp_path))
    monkeypatch.setattr(app, "warmup", lambda: None)
    monkeypatch.setattr(updater, "latest_release", lambda repo, token, api: ("v9.9.9", "9.9.9"))
    monkeypatch.setattr(updater, "lade_installer", lambda *a, **k: (_ for _ in ()).throw(updater.UpdateError("kein Netz")))
    gestartet = []
    monkeypatch.setattr(updater, "installer_starten", lambda *a, **k: gestartet.append(a))
    app.update = {**app.update, "status": "available", "latest": "9.9.9"}
    app.install_update_installer()
    assert app.update["status"] == "error" and "kein Netz" in app.update["message"]
    assert gestartet == [], "ohne geprüftes Installationsprogramm wird nichts gestartet"
    assert app.update["current"] == updater.__version__


def test_erfolgreicher_installer_ablauf_beendet_aica(monkeypatch, tmp_path):
    from kern import server
    from test_core import settings
    import threading as _th

    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(updater, "installer_moeglich", lambda: True)
    app = server.App(settings(tmp_path))
    monkeypatch.setattr(app, "warmup", lambda: None)
    setup = tmp_path / SETUP_NAME
    setup.write_bytes(b"x")
    monkeypatch.setattr(updater, "latest_release", lambda repo, token, api: ("v9.9.9", "9.9.9"))
    monkeypatch.setattr(updater, "lade_installer", lambda *a, **k: setup)
    gestartet = []
    monkeypatch.setattr(updater, "installer_starten", lambda s, *a, **k: gestartet.append(s))
    monkeypatch.setattr(server.programme, "stop_everything", lambda: gestartet.append("gestoppt"))
    beendet = []
    monkeypatch.setattr(server.threading, "Timer", lambda s, fn: type("T", (), {"start": lambda self: beendet.append(s)})())
    app.install_update_installer()
    assert gestartet == [setup, "gestoppt"] and app.update["status"] == "installer_started"
    assert beendet, "AICA beendet sich, damit das Installationsprogramm darüber installieren kann"


def test_unterschrift_deckt_das_installationsprogramm_ab(unterschrieben):
    """SHA256SUMS.txt nennt das Installationsprogramm, und die Unterschrift deckt SHA256SUMS.txt."""
    text = (WURZEL / ".github" / "scripts" / "pruefsummen.py").read_text(encoding="utf-8")
    assert "def zeilen(dateien" in text
    assert "hashlib.sha256(summen)" in (WURZEL / "kern" / "unterschrift.py").read_text(encoding="utf-8")
    summen = b"abc  AI-Code-Assistant-Setup-1.2.3.exe\n"
    beleg = json.dumps(unterschrift.freigabe(PRIVAT, "1.2.3", "b" * 40, summen)).encode()
    assert unterschrift.freigegeben(beleg, "1.2.3", summen) == "b" * 40
    geaendert = summen.replace(b"abc", b"def")           # anderes Installationsprogramm
    assert unterschrift.freigegeben(beleg, "1.2.3", geaendert) is None
    freigabe_text = (WURZEL / "kern" / "freigeben.py").read_text(encoding="utf-8")
    assert "updater.LAUFZEIT" in freigabe_text
