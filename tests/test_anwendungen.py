"""Schaltflächen für die Anwendung eines Plugins (Dashboard von JSSDB): öffnen, dafür starten, beenden."""
import os
import sys
from pathlib import Path

import pytest

from kern import anwendungen, plugins, programme
from kern.plugins.jssdb import seite
from kern.plugins.schnittstelle import Abbruch, Anwendung

DIENST = "import time; print('Läuft auf http://127.0.0.1:4080 bis Strg+C', flush=True); time.sleep(60)"


@pytest.fixture
def manager():
    m = programme.ProgramManager()
    yield m
    m.clear()


def _eine(monkeypatch, code, **mehr):
    def befehl():
        return [sys.executable, "-c", code]
    a = Anwendung("x:.", "Probe", "Öffnen", befehl, mehr.pop("gehoert", lambda c: "print" in c), **mehr)
    monkeypatch.setattr(plugins, "anwendungen", lambda root, settings: [a])


@pytest.mark.parametrize("zeile, url", [
    ("Läuft auf http://127.0.0.1:4080 bis Strg+C", "http://127.0.0.1:4080"),
    ("  \x1b[32m➜\x1b[39m  Local:   \x1b[36mhttp://localhost:\x1b[1m5173\x1b[22m/\x1b[39m", "http://localhost:5173/"),
    ("Serving on http://0.0.0.0:8000/ (Press CTRL+C)", "http://127.0.0.1:8000/"),
    ("siehe http://localhost:3000.", "http://localhost:3000"),
    ("http://127.0.0.1.evil.example/x", ""), ("http://localhost:80@evil.example/", ""), ("http://localhost.evil.example", ""),
    ("https://example.com", "")])
def test_nur_adressen_auf_diesem_pc(zeile, url):
    assert programme.adresse(zeile) == url


def test_oeffnen_startet_einmal_und_beenden_raeumt_auf(monkeypatch, manager, tmp_path):
    _eine(monkeypatch, DIENST)
    ereignisse, listen = [], []
    manager.on_event, manager.on_liste = ereignisse.append, lambda: listen.append([p["adresse"] for p in programme.laufende()])
    assert anwendungen.liste(tmp_path, {}, manager)[0]["key"] == ""
    url = anwendungen.oeffnen("x:.", tmp_path, {}, manager)
    assert url == anwendungen.oeffnen("x:.", tmp_path, {}, manager) == "http://127.0.0.1:4080" and len(manager.running()) == 1
    [a] = anwendungen.liste(tmp_path, {}, manager)
    assert a["adresse"] == url == programme.adresse_von(a["key"]) and programme.laufende()[0]["key"] == a["key"]
    # Ein Auftrag dazwischen, auch ein gestoppter, lässt sie laufen und zeigt sie nicht im Chat
    manager.beginnen("t1")
    manager.stop_all("user", nur_neue=True)
    assert manager.auftrag_ende(False) == [] and manager.running() and ereignisse == []
    assert programme.beenden(a["key"])
    assert anwendungen.liste(tmp_path, {}, manager)[0]["key"] == "" and manager.alerts() == []
    assert programme.adresse_von(a["key"]) == "" and [url] in listen


def test_vom_modell_gestartete_wird_erkannt(monkeypatch, manager, tmp_path):
    p = manager.start("jssdb app starten .", [sys.executable, "-c", DIENST], tmp_path, dict(os.environ))
    _eine(monkeypatch, "raise SystemExit(9)", gehoert=lambda c: c.startswith("jssdb"))
    assert anwendungen.oeffnen("x:.", tmp_path, {}, manager) == "http://127.0.0.1:4080" and list(manager.programs.values()) == [p]


def test_gescheiterter_start_nennt_den_grund(monkeypatch, manager, tmp_path):
    _eine(monkeypatch, "print('kaputt'); raise SystemExit(1)")
    with pytest.raises(ValueError, match="Probe ließ sich nicht starten: kaputt"):
        anwendungen.oeffnen("x:.", tmp_path, {}, manager)
    assert manager.programs == {}
    with pytest.raises(ValueError, match="gibt es im offenen Projekt nicht mehr"):
        anwendungen.oeffnen("y", tmp_path, {}, manager)
    monkeypatch.setattr(programme, "MAX_PROGRAMS", 0)
    with pytest.raises(ValueError, match="Beende erst eines"):
        anwendungen.oeffnen("x:.", tmp_path, {}, manager)


def _projekt(ordner: Path) -> Path:
    (ordner / "tabellen").mkdir(parents=True)
    (ordner / "tabellen" / "absatz.yaml").write_text("tabelle: absatz\n", encoding="utf-8")
    return ordner


def test_jssdb_projekt_hat_ein_dashboard(tmp_path, monkeypatch):
    assert plugins.anwendungen(tmp_path, {}) == []
    _projekt(tmp_path)
    [a] = plugins.anwendungen(tmp_path, {})
    assert (a.id, a.name, a.knopf) == ("jssdb:.", "JSSDB", "Dashboard öffnen")
    assert plugins.anwendungen(tmp_path, {"plugins_aus": ["jssdb"]}) == []
    for c in ("jssdb app starten .", "jssdb app starten . --port 4080", "cd x && jssdb app starten .", '"/opt/js sdb/jssdb" app starten "."'):
        assert a.gehoert(c), c
    for c in ("jssdb app pruefen .", "echo jssdb", "npm start", "jssdb app 'starten"):
        assert not a.gehoert(c), c
    monkeypatch.setattr(seite.programmpfad, "finde", lambda *_: None)
    with pytest.raises(Abbruch, match="nicht gefunden"):
        a.befehl()
    monkeypatch.setattr(seite.programmpfad, "finde", lambda *_: "/opt/jssdb")
    monkeypatch.setattr(seite, "_port_frei", lambda: True)
    assert a.befehl() == ["/opt/jssdb", "app", "starten", "."]
    monkeypatch.setattr(seite, "_port_frei", lambda: False)
    assert a.befehl()[-2:] == ["--port", "0"]
    assert "woanders geöffnet" in a.fehler("Datenbank x: the database is open elsewhere")


def test_mehrere_projekte_haben_je_eine_schaltflaeche(tmp_path):
    _projekt(tmp_path / "a")
    _projekt(tmp_path / "b c")
    eins, zwei = plugins.anwendungen(tmp_path, {})
    assert (eins.name, zwei.name) == ("JSSDB · a", "JSSDB · b c")
    befehl = anwendungen._zeile(["jssdb", "app", "starten", "b c"])
    assert zwei.gehoert(befehl) and not eins.gehoert(befehl)


@pytest.mark.skipif(not os.environ.get("KERN_JSSDB"), reason="braucht das Programm jssdb (KERN_JSSDB)")
def test_mit_echtem_jssdb(tmp_path, manager, monkeypatch):
    import urllib.request
    monkeypatch.setattr(seite.programmpfad, "finde", lambda *_: os.environ["KERN_JSSDB"])
    monkeypatch.setattr(seite, "_port_frei", lambda: False)
    (tmp_path / "absatz.csv").write_text("kunde;menge\nA;1\nB;2\n", encoding="utf-8")
    import subprocess
    subprocess.run([os.environ["KERN_JSSDB"], "app", "vorschlag", ".", "absatz.csv"], cwd=tmp_path, check=True, capture_output=True)
    url = anwendungen.oeffnen("jssdb:.", tmp_path, {}, manager)
    with urllib.request.urlopen(url, timeout=10) as r:
        assert r.status == 200
    zweiter = programme.ProgramManager()
    with pytest.raises(ValueError, match="woanders geöffnet"):
        anwendungen.oeffnen("jssdb:.", tmp_path, {}, zweiter)
    manager.clear()
    assert anwendungen.oeffnen("jssdb:.", tmp_path, {}, manager)
