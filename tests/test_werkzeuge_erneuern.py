"""Von der App geladene Werkzeuge: Fassung merken, neuere anzeigen, auf Klick erneuern. Die alte bleibt, bis die neue startet."""
import hashlib
import json
import os
import threading
from pathlib import Path

import pytest

from kern import werkzeuge as w
from kern.server import App
from tests.test_core import settings


@pytest.fixture
def b(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    monkeypatch.setenv("PATH", os.environ["PATH"])
    monkeypatch.setattr(w.time, "sleep", lambda s: None)
    monkeypatch.setattr(w, "_startet", lambda cid: None)
    d = w.base()
    d.mkdir(parents=True)
    return d


def _da(b, cid, fassung="", datei="alt"):
    p = b / w.ORDNER.get(cid, "abap-unit")
    p.mkdir(parents=True)
    (p / "inhalt").write_text(datei)
    if fassung:
        w.merken(cid, fassung)
    return p


def _lader(monkeypatch, cid, text, fehler=None):
    reihen = []

    def laden(log, progress, reihe=""):
        reihen.append(reihe)
        p = w.base() / w.ORDNER[cid]
        assert not p.exists()                    # die alte liegt solange daneben
        p.mkdir()
        (p / "inhalt").write_text("neu")
        if fehler:
            raise fehler
        return text
    monkeypatch.setitem(w.INSTALLERS, cid, laden)
    return reihen


# ------------------------------------------------------------------ Merken und Vergleichen
def test_einrichten_merkt_sich_die_fassung(b, monkeypatch):
    _lader(monkeypatch, "node", "Node.js v24.12.0")
    _lader(monkeypatch, "sprachserver", "Sprachserver und abaplint")
    assert all(r["ok"] for r in w.install(["node", "sprachserver"], log=lambda m: None))
    assert w._gemerkt() == {"node": "24.12.0", "sprachserver": " ".join(w.NPM_PACKAGES)}


def test_veraltet_nennt_nur_eigene_und_aeltere(b, monkeypatch):
    _da(b, "node", "Node.js v22.1.0")
    _da(b, "git", "Git v2.60.0.windows.1")
    _da(b, "csharp-ls")                                       # von einer App-Version, die sich nichts gemerkt hat
    monkeypatch.setattr(w, "node_source", lambda: ("v24.12.0", "", ""))
    monkeypatch.setattr(w, "_get", lambda url: b"{}")
    monkeypatch.setattr(w, "git_source", lambda r: ("v2.60.0.windows.1", "", ""))
    d = w.veraltet()                                           # PHP, .NET … liegen nicht im Ordner der App
    assert [(x["id"], x["version"], x["neu"]) for x in d["alt"]] == [("node", "22.1.0", "24.12.0"), ("csharp-ls", "", w.CSHARP_LS)]
    assert d["offen"] == []


def test_ohne_internet_nichts_behaupten(b, monkeypatch):
    _da(b, "node", "Node.js v22.1.0")

    def weg(url, timeout=0):
        raise OSError("kein Netz")
    monkeypatch.setattr(w, "_get", weg)
    assert w.veraltet() == {"alt": [], "offen": ["Node.js"]}


def test_ausgewichen_merkt_sich_die_echte_fassung(b, monkeypatch):
    """csharp-ls: Verträgt sich die neueste nicht mit dem .NET SDK, lädt die App eine ältere."""
    p = _da(b, "csharp-ls", "C#-Sprachserver 0.1.0")
    _lader(monkeypatch, "csharp-ls", "C#-Sprachserver 0.2.0")
    assert w.install(["csharp-ls"], log=lambda m: None, neu=True)[0]["ok"] and p.is_dir()
    assert w._gemerkt()["csharp-ls"] == "0.2.0" and w.veraltet()["alt"] == []
    monkeypatch.setattr(w, "CSHARP_LS", "99.0.0")                # erst eine neue Vorgabe wird wieder angeboten
    assert [(x["version"], x["neu"]) for x in w.veraltet()["alt"]] == [("0.2.0", "99.0.0")]


def test_in_derselben_reihe_bleiben():
    assert w.python_version(["3.13.9", "3.14.1", "3.14.12", "3.15.0"], "3.14") == "3.14.12"
    def php(v):
        return {"version": v, "nts-vs17-x64": {"zip": {"path": v + ".zip", "sha256": "a" * 64}}}
    idx = {"8.4": php("8.4.20"), "8.5": php("8.5.2")}
    assert w.php_source(idx, "8.4")[0] == "8.4.20" and w.php_source(idx, "8.1")[0] == "8.5.2"      # 8.1 wird nicht mehr gepflegt
    net = {"releases-index": [{"release-type": "lts", "support-phase": "active", "channel-version": v, "releases.json": v}
                              for v in ("8.0", "10.0")]}
    assert w.dotnet_channel(net, "8.0") == "8.0" and w.dotnet_channel(net) == "10.0"


# ------------------------------------------------------------------ Erneuern
def test_erneuern(b, monkeypatch):
    p = _da(b, "php", "PHP 8.4.1")
    reihen = _lader(monkeypatch, "php", "PHP 8.4.20")
    r = w.install(["php"], log=lambda m: None, neu=True)
    assert r[0]["ok"] and reihen == ["8.4"]
    assert (p / "inhalt").read_text() == "neu" and w._gemerkt()["php"] == "8.4.20"
    assert sorted(x.name for x in b.iterdir()) == ["fassungen.json", "php"]


@pytest.mark.parametrize("wie", ["pruefsumme", "internet", "start", "abbruch"])
def test_bei_jedem_fehler_bleibt_die_alte(b, monkeypatch, wie):
    p = _da(b, "node", "Node.js v22.1.0")
    fehler = {"pruefsumme": w.ToolError("Prüfsumme"), "internet": OSError("kein Netz"), "abbruch": KeyboardInterrupt()}.get(wie)
    _lader(monkeypatch, "node", "Node.js v24.12.0", fehler)
    if wie == "start":
        def kaputt(cid):
            raise w.ToolError("startet nicht")
        monkeypatch.setattr(w, "_startet", kaputt)
    if wie == "abbruch":
        with pytest.raises(KeyboardInterrupt):
            w.install(["node"], log=lambda m: None, neu=True)
    else:
        assert not w.install(["node"], log=lambda m: None, neu=True)[0]["ok"]
    assert (p / "inhalt").read_text() == "alt" and w._gemerkt()["node"] == "22.1.0"
    assert sorted(x.name for x in b.iterdir()) == ["fassungen.json", "node"]


def test_echte_pruefsumme_beim_erneuern(b, monkeypatch, tmp_path):
    p = _da(b, "git", "Git v2.50.0.windows.1")
    (tmp_path / "m.zip").write_bytes(b"untergeschoben")
    monkeypatch.setattr(w, "_get", lambda url: b"{}")
    monkeypatch.setattr(w, "git_source", lambda r: ("v2.60.0.windows.1", (tmp_path / "m.zip").as_uri(), hashlib.sha256(b"echt").hexdigest()))
    r = w.install(["git"], log=lambda m: None, neu=True)
    assert not r[0]["ok"] and "Prüfsumme" in r[0]["text"] and (p / "inhalt").read_text() == "alt"


def test_gesperrter_ordner(b, monkeypatch):
    p = _da(b, "node", "Node.js v22.1.0")

    def gesperrt(self, ziel):
        raise PermissionError("in Benutzung")
    monkeypatch.setattr(Path, "rename", gesperrt)
    r = w.install(["node"], log=lambda m: None, neu=True)
    assert "benutzt" in r[0]["text"] and (p / "inhalt").read_text() == "alt"


def test_laufendem_programm_nichts_wegnehmen(b, monkeypatch):
    p = _da(b, "node", "Node.js v22.1.0")
    (p / "node.exe").write_text("läuft")
    echt, laeuft = Path.open, [True]

    def oeffnen(self, mode="r", *a, **k):
        if laeuft[0] and self.name == "node.exe" and mode == "r+b":
            raise PermissionError("läuft")
        return echt(self, mode, *a, **k)
    monkeypatch.setattr(Path, "open", oeffnen)
    _lader(monkeypatch, "node", "Node.js v24.12.0")
    for n in (1, 2):                              # auch ein zweites Mal, solange die erste noch liegt
        assert w.install(["node"], log=lambda m: None, neu=True)[0]["ok"]
        (p / "node.exe").write_text("läuft")
        assert len(list(b.glob("node.*.weg"))) == n
    w.aufraeumen()
    assert (b / "node.0.weg/inhalt").read_text() == "alt" and (p / "inhalt").read_text() == "neu"
    laeuft[0] = False
    w.aufraeumen()
    assert sorted(x.name for x in b.iterdir()) == ["fassungen.json", "node"]


def test_abgeloeste_kommt_nicht_zurueck(b, monkeypatch):
    p = _da(b, "node", "Node.js v22.1.0")
    _lader(monkeypatch, "node", "Node.js v24.12.0")
    echt = w._tauschen

    def klemmt(von, nach):
        if nach.suffix == ".weg":
            raise PermissionError("in Benutzung")
        echt(von, nach)
    monkeypatch.setattr(w, "_tauschen", klemmt)
    assert w.install(["node"], log=lambda m: None, neu=True)[0]["ok"] and (b / "node.alt").is_dir()
    w.aufraeumen()
    assert (p / "inhalt").read_text() == "neu"
    monkeypatch.setattr(w, "_tauschen", echt)
    w.aufraeumen()
    assert (p / "inhalt").read_text() == "neu" and not (b / "node.alt").exists()


def test_selbst_installierte_werkzeuge_nie(b):
    r = w.install(["git"], log=lambda m: None, neu=True)
    assert not r[0]["ok"] and "nicht selbst geladen" in r[0]["text"] and not list(b.iterdir())


def test_eigene_python_pakete_kommen_mit(b):
    alt, neu = b / "python.alt", b / "python"
    for d, name in ((alt, "requests"), (alt, "pip"), (alt, "pip-24.0.dist-info"), (neu, "pip")):
        (d / "tools/Lib/site-packages" / name).mkdir(parents=True)
    (alt / "tools/Scripts").mkdir()
    (alt / "tools/Scripts/pytest.exe").write_text("x")
    (neu / "tools/Scripts").mkdir()
    w._eigenes("python", alt, neu)
    assert sorted(p.name for p in (neu / "tools/Lib/site-packages").iterdir()) == ["pip", "requests"]
    assert (neu / "tools/Scripts/pytest.exe").exists()


def test_eigene_node_pakete_gehen_nicht_verloren(b):
    teil = "node_modules" if w.WIN else "lib/node_modules"
    for d, name in (("node.alt", "npm"), ("node.alt", "eigenes"), ("node", "npm")):
        (b / d / teil / name).mkdir(parents=True)
    with pytest.raises(w.ToolError, match="eigenes"):
        w._eigenes("node", b / "node.alt", b / "node")


def test_nach_absturz_kommt_die_alte_zurueck(b):
    (b / "node").mkdir()
    (b / "node/halb").write_text("")
    (b / "node.alt").mkdir()
    (b / "node.alt/inhalt").write_text("alt")
    (b / "php.weg").mkdir()
    w.aufraeumen()
    assert [p.name for p in b.iterdir()] == ["node"] and (b / "node/inhalt").read_text() == "alt"


def test_plugin_baustein(b, monkeypatch):
    from kern.plugins.sap import abapunit
    p = b / "abap-unit"
    p.mkdir()
    (b / "fassungen.json").write_text(json.dumps({"abapunit": "1.0.0"}))
    assert [(x["id"], x["version"], x["neu"]) for x in w.veraltet()["alt"]] == [("abapunit", "1.0.0", abapunit.VERSION)]
    monkeypatch.setattr(abapunit, "install", lambda d, log: (d.mkdir(), (True, "fertig"))[1])
    assert w.install(["abapunit"], log=lambda m: None, neu=True)[0]["ok"] and p.is_dir()
    assert w.veraltet()["alt"] == []


# ------------------------------------------------------------------ App
def test_nur_auf_klick_und_nicht_waehrend_eines_auftrags(b, tmp_path, monkeypatch):
    rufe = []
    monkeypatch.setattr(w, "install", lambda ids, log=None, progress=None, neu=False: rufe.append((ids, neu)) or [])
    monkeypatch.setattr(w, "veraltet", lambda: {"alt": [{"id": "node"}], "offen": []})
    app = App(settings(tmp_path))
    assert app.tools_veraltet()["alt"] and not rufe
    app.queue_cur = {"id": 1}
    with pytest.raises(ValueError):
        app.start_tools_install(["node"], neu=True)
    app.queue_cur = None
    assert app.start_tools_install(["node"], neu=True)
    for t in threading.enumerate():
        if t.name == "werkzeuge":
            t.join(10)
    assert rufe == [(["node"], True)] and app.tools_alt is None
