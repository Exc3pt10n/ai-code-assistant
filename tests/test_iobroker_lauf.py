"""Prüflauf für Adapter in einem echten ioBroker (kern/plugins/iobroker/lauf.py). Der Test mit echtem Container lädt ioBroker von npm und
läuft nur mit KERN_LINUX_ECHT=1."""
import json
import os
import socket
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import linux, plugins, tunnel, webansicht  # noqa: E402
from kern.plugins.iobroker import lauf  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, run_agent, settings  # noqa: E402
from test_iobroker import ersetze  # noqa: E402

AN = {"linux": True, "linux_abbild": linux.ABBILD}
MAIN = """const utils = require("@iobroker/adapter-core");
class Mini extends utils.Adapter {
  constructor(o) { super({...o, name: "mini"}); this.on("ready", () => this.los()); this.on("unload", (fertig) => fertig()); }
  async los() { await this.setState("wert", this.config.zahl, true); this.log.info("bereit mit " + this.config.zahl); }
}
if (require.main !== module) module.exports = (o) => new Mini(o); else new Mini();
"""


def _adapter(tmp_path, main=MAIN, common=None, native=None, **paket):
    p = tmp_path / "ioBroker.mini"
    (p / "admin").mkdir(parents=True, exist_ok=True)
    c = {"name": "mini", "version": "0.1.0", "titleLang": {"en": "Mini"}, "desc": {"en": "Mini"}, "mode": "daemon", "platform": "Javascript/Node.js",
         "type": "utility", "loglevel": "info", "adminUI": {"config": "json"}, "licenseInformation": {"type": "free", "license": "MIT"}, "news": {},
         **(common or {})}
    zustand = {"_id": "wert", "type": "state", "common": {"name": "w", "type": "number", "role": "value", "read": True, "write": False}, "native": {}}
    (p / "io-package.json").write_text(json.dumps({"common": c, "native": {"zahl": 1, "kennwort": ""} if native is None else native,
                                                   "encryptedNative": ["kennwort"], "instanceObjects": [zustand]}), encoding="utf-8")
    (p / "package.json").write_text(json.dumps({"name": "iobroker.mini", "version": "0.1.0", "main": "main.js", "files": ["main.js", "io-package.json", "admin/"],
                                                "dependencies": {"@iobroker/adapter-core": "^3.0.0"}, **paket}), encoding="utf-8")
    (p / "admin" / "jsonConfig.json").write_text(json.dumps({"type": "panel", "items": {"zahl": {"type": "number", "label": "Lieblingszahl des Adapters"}}}),
                                                 encoding="utf-8")
    (p / "main.js").write_text(main, encoding="utf-8")
    return p


def _werkzeug(tmp_path, root, antwort="ja", **st):
    p, fragen = Project(str(root)), []
    p.refresh()
    s = settings(tmp_path)
    s.update(**{**AN, "permission_mode": "alles", **st})
    return Toolbox(p, s, lambda art, d: fragen.append((art, d)) or antwort, lambda: False), fragen


ZEILE = "2026-12-28 19:00:0{} .100  - {}: {} {}".replace(" .", ".")


def _ausgabe(*zeilen, alive="true", werte="1\nmini.0.wert = 7", einmal=""):
    log = "\n".join(ZEILE.format(i, *z) if isinstance(z, tuple) else z for i, z in enumerate(zeilen))
    return f"@@alive\n{alive}\n@@log\n{log}\n@@einmal\n{einmal}\n@@werte\n{werte}\n"


START = ("\x1b[32minfo\x1b[39m", "mini.0", "(12) starting. Version 0.1.0 in /x, node: v24, js-controller: 8")


class Nachgestellt:
    """Linux ohne Container: beantwortet die Skripte nach ihrem Inhalt."""
    warnung, neu, ausgelassen, programm, name, abbild = "", False, [], "docker", "x", linux.ABBILD

    def __init__(self, ergebnis=None, codes=None):
        self.ergebnis, self.codes, self.stand, self.aufrufe = ergebnis or _ausgabe(START), codes or {}, "", []

    def befehl(self, text, sekunden, netz=False, stopp=None):
        art = ("stand" if text.startswith("cat ") else "weg" if text.startswith("rm ") else "laden" if "> stand" in text else
               "auswerten" if "@@alive" in text else "starten" if "controller.js" in text else "erneuern")
        self.aufrufe.append((art, netz))
        if art == "laden":
            self.stand = text.rsplit("echo ", 1)[1].split()[0]
        return self.codes.get(art, 0), False, {"stand": self.stand, "auswerten": self.ergebnis}.get(art, "Ausgabe von " + art)


# ---------------------------------------------------------------- Wann?
@pytest.mark.parametrize("text", [
    "Prüfe bitte den aktuellen Stand des Adapters in einer ioBroker Instanz",
    "Bitte starte deinen Branch als Instanz in einer ioBroker Instanz auf dem Test-Linux",
    "Kannst du den Adapter mal im Test-ioBroker laufen lassen?", "Behebe den Fehler und teste es dann in ioBroker.",
    "Test the adapter in a real ioBroker instance", "Please run it in the test Linux.".replace("test Linux", "test-linux"),
    "Lass den Adapter auf dem js-controller laufen"])
def test_request_is_recognised(text):
    assert lauf.gemeint(text)


@pytest.mark.parametrize("text", [
    "Der Adapter startet in ioBroker nicht", "Warum stürzt er beim Starten in ioBroker ab?", "Prüfe die Texte im ioBroker-Adapter",
    "Prüfe den Code in ioBroker.smartvis", "Führe die Tests aus", "Der Test in ioBroker schlägt fehl", "Ergänze einen Schalter, der in ioBroker sichtbar ist",
    "Prüfe die Übersetzungen", ""])
def test_other_messages_are_not(text):
    assert not lauf.gemeint(text)


def test_only_offered_for_adapters_with_linux(tmp_path):
    root = _adapter(tmp_path)

    def da(r, **st):
        s = settings(tmp_path)
        s.update(**{**AN, **st})
        return lauf.TOOL in {t["function"]["name"] for t in plugins.specs(r, s)}
    assert da(root)
    assert not da(root, linux=False) and not da(root, work_mode="chat") and not da(tmp_path)


@pytest.mark.parametrize("an, satz", [(True, "Call iobroker_run"), (False, "not set up")])
def test_model_is_told_what_to_do(tmp_path, monkeypatch, an, satz):
    """Bericht vom 28.12.2026: „Prüfe … in einer ioBroker Instanz“ galt als reine Durchsicht ohne Installieren."""
    root = _adapter(tmp_path)
    monkeypatch.setattr(linux, "an", lambda s: an)
    p = Project(str(root))
    p.refresh()
    be = FakeBackend([("iobroker_run", {}), "Er läuft."] if an else ["Das Linux ist aus."])
    gerufen = []

    def gelaufen(app, **k):
        from kern.tools import ToolResult
        gerufen.append(k)
        return ToolResult("The instance started and is still running.", "läuft")
    ersetze(monkeypatch, lauf.TOOL, gelaufen)
    agent, _ = run_agent(p, tmp_path, be, "Prüfe bitte den aktuellen Stand des Adapters in einer ioBroker Instanz")
    assert satz in next(m["content"] for m in agent.history if m["role"] == "user")
    assert gerufen == ([{}] if an else [])


# ---------------------------------------------------------------- Ablauf
def test_asks_once_for_the_internet_and_not_again_while_packages_fit(tmp_path):
    root = _adapter(tmp_path, common={"adminUI": {"config": "none"}})
    tb, fragen = _werkzeug(tmp_path, root)
    tb._linux = l = Nachgestellt()
    r = tb.run("iobroker_run", {})
    assert r.ok and "still running" in r.text and "mini.0.wert = 7" in r.text and "0 errors" in r.text, r.text
    assert [a for a, _ in fragen] == ["linux_netz"] and "iobroker.js-controller iobroker.admin ./paket/*.tgz" in fragen[0][1]["command"]
    assert [a for a, netz in l.aufrufe if netz] == ["laden"]
    l.aufrufe.clear()
    (root / "main.js").write_text(MAIN + "// neu", encoding="utf-8")
    assert tb.run("iobroker_run", {}).ok and len(fragen) == 1
    assert [a for a, _ in l.aufrufe] == ["stand", "erneuern", "starten", "auswerten"] and not any(n for _, n in l.aufrufe)
    _adapter(tmp_path, common={"adminUI": {"config": "none"}}, dependencies={"axios": "^1.0.0"})
    assert tb.run("iobroker_run", {}).ok and len(fragen) == 2


def test_no_internet_means_no_test(tmp_path):
    tb, _ = _werkzeug(tmp_path, _adapter(tmp_path), antwort="nein")
    tb._linux = l = Nachgestellt()
    r = tb.run("iobroker_run", {})
    assert not r.ok and "do not claim" in r.text and [a for a, _ in l.aufrufe] == ["stand"]


@pytest.mark.parametrize("wo, satz", [("laden", "installing it failed"), ("starten", "setting up ioBroker failed")])
def test_failed_preparation_is_no_result(tmp_path, wo, satz):
    tb, _ = _werkzeug(tmp_path, _adapter(tmp_path))
    tb._linux = l = Nachgestellt(codes={wo: 1})
    r = tb.run("iobroker_run", {})
    assert not r.ok and satz in r.text and "Ausgabe von " + wo in r.text and l.aufrufe[-1][0] == wo


def test_page_question_and_missing_browser(tmp_path, monkeypatch):
    root = _adapter(tmp_path)
    tb, fragen = _werkzeug(tmp_path, root, antwort="immer", permission_mode="fragen")
    tb.ask = lambda art, d: fragen.append((art, d)) or ("ja" if art == "linux_netz" else "immer")
    tb._linux = Nachgestellt()
    monkeypatch.setattr(webansicht, "find_browser", lambda: "browser")
    res = {"url": "u", "title": "t", "status": 200, "loaded": True, "width": 1280, "height": 800, "shown": 800, "image": "iVBORw0KGgo=", "too_wide": 0,
           "text": "Übersicht\n0\nmini.0\n\nLieblingszahl", "text_cut": False, "console": [], "failed": [], "blocked": [], "dialogs": [], "left_page": "",
           "steps": {"failed": None}, "new_text": ""}
    monkeypatch.setattr(webansicht, "view", lambda *a, **k: json.loads(json.dumps(res)))
    r = tb.run("iobroker_run", {})
    assert r.ok and r.event["type"] == "page_view" and "mini.0\nLieblingszahl" in r.text and "Übersicht" not in r.text
    assert [a for a, _ in fragen] == ["linux_netz"] and fragen[0][1]["zusatz"]          # die erste Frage nennt das Foto schon
    for _ in range(2):
        assert tb.run("iobroker_run", {}).event
    assert [a for a, _ in fragen] == ["linux_netz", "page"]                            # danach „immer“
    monkeypatch.setattr(webansicht, "find_browser", lambda: None)
    r = tb.run("iobroker_run", {})
    assert r.ok and not r.event and "No screenshot" in r.text


def test_broken_files_and_settings_are_refused(tmp_path):
    root = _adapter(tmp_path)
    tb, fragen = _werkzeug(tmp_path, root)
    tb._linux = l = Nachgestellt()
    assert "encrypted" in tb.run("iobroker_run", {"settings": {"kennwort": "x"}}).text
    assert not tb.run("iobroker_run", {"settings": "kein json"}).ok
    (root / "io-package.json").write_text("{", encoding="utf-8")
    assert "Repair it first" in tb.run("iobroker_run", {}).text
    assert not fragen and not l.aufrufe


def test_scripts_quote_values_and_install_needed_adapters(tmp_path):
    a = lauf.Adapter(_adapter(tmp_path, common={"dependencies": [{"js-controller": ">=6"}, "web", {"x; rm -rf /": "*"}]}, scripts={"build": "tsc"}))
    assert a.andere() == ["web"]
    text = lauf.laden(a)
    assert "npm install --no-audit --no-fund\nnpm run build" in text and "iobroker.admin iobroker.web ./paket" in text and "x;" not in text
    assert """'{"native": {"zahl": "a'"'"'b"}}'""" in lauf.starten(a, {"zahl": "a'b"}, 5, "de")


# ---------------------------------------------------------------- Auswertung
def test_reads_log_of_the_instance_only(tmp_path):
    a = lauf.Adapter(_adapter(tmp_path))
    r = lauf.lesen(a, _ausgabe(START, ("error", "host.pc", "Cannot download repository"), ("error", "mini.0", "(12) weg"), "    at x (main.js:3)",
                               ("warn", "admin.0", "(3) Repository"), "    at y (admin.js:3)"))
    assert r["alive"] and r["version"] == "0.1.0" and r["fehler"] == 1 and not r["warnungen"] and not r["abgestuerzt"]
    assert len(r["zeilen"]) == 3 and r["zeilen"][2].strip() == "at x (main.js:3)" and r["anzahl"] == 1


@pytest.mark.parametrize("ende, alive", [
    (("error", "host.pc", "instance system.adapter.mini.0 terminated with code 6 (UNCAUGHT_EXCEPTION)"), "true"),      # schon neu gestartet
    (("info", "host.pc", "Restart adapter system.adapter.mini.0 because enabled"), "true"),
    (("info", "mini.0", "(12) stopped"), "false")])
def test_crash_is_not_running(tmp_path, ende, alive):
    a = lauf.Adapter(_adapter(tmp_path))
    gut, text, kurz = lauf.bericht(a, lauf.lesen(a, _ausgabe(START, ende, alive=alive)), None, "")
    assert not gut and "still running" not in text and kurz.startswith("läuft nicht")


@pytest.mark.parametrize("art, code, zeilen, gut", [("schedule", 11, [START], True), ("schedule", 0, [START], True), ("schedule", 6, [START], False),
                                                    ("schedule", 1, [], False), ("once", None, [START], True), ("once", None, [], False)])
def test_adapters_that_end_themselves(tmp_path, art, code, zeilen, gut):
    a = lauf.Adapter(_adapter(tmp_path, common={"mode": art}))
    assert lauf.bericht(a, lauf.lesen(a, _ausgabe(*zeilen, alive="false")), code, "")[0] is gut
    assert ("--force" in lauf.starten(a, {}, 5, "de")) is (art == "schedule")


def test_tunnel_passes_bytes_and_closes():
    """Echo statt Container: große Daten kommen vollständig an, nach dem Schließen ist der Zugang zu."""
    class L:
        programm, name = "x", "y"
    t = tunnel.Tunnel(L(), 8081)
    t.befehl = [sys.executable, "-c", "import os\nwhile d := os.read(0, 65536):\n  while d: d = d[os.write(1, d):]"]
    daten = os.urandom(700_000)
    with t:
        c = socket.create_connection(("127.0.0.1", t.port), 10)
        c.settimeout(20)
        import threading
        threading.Thread(target=lambda: (c.sendall(daten), c.shutdown(socket.SHUT_WR)), daemon=True).start()
        zurueck = b""
        while teil := c.recv(65536):
            zurueck += teil
        assert zurueck == daten
        hing = socket.create_connection(("127.0.0.1", t.port), 10)
        ende = time.monotonic() + 10
        while len(t.offen) < 2 and time.monotonic() < ende:
            time.sleep(0.02)
        prozess = t.offen[-1][1]
    assert prozess.poll() is not None
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", t.port), 2)
    hing.close()
    c.close()


# ---------------------------------------------------------------- Mit echtem Container
@pytest.mark.skipif(os.environ.get("KERN_LINUX_ECHT") != "1", reason="lädt ioBroker aus dem Internet (KERN_LINUX_ECHT=1)")
def test_real_iobroker_runs_the_adapter_and_shows_its_settings(tmp_path):
    motor = linux.motor()
    assert motor, "kein WSL-Container und kein Docker"
    if linux._kurz([motor, "image", "inspect", linux.ABBILD])[0]:
        assert linux.einrichten(print)[0]
    root = _adapter(tmp_path)
    tb, fragen = _werkzeug(tmp_path, root)
    try:
        r = tb.run("iobroker_run", {"settings": {"zahl": 42}, "seconds": 3})
        print(r.text)
        assert r.ok and "bereit mit 42" in r.text and "mini.0.wert = 42" in r.text
        assert webansicht.find_browser() is None or r.event and "Lieblingszahl des Adapters" in r.text
        (root / "main.js").write_text(MAIN.replace("this.log.info", "setTimeout(() => { throw new Error('Absicht'); }, 500); this.log.info"), encoding="utf-8")
        r = tb.run("iobroker_run", {"seconds": 5})
        print(r.text)
        assert not r.ok and "crashed" in r.text and "Absicht" in r.text and len(fragen) == 1
        assert sorted(os.listdir(root)) == ["admin", "io-package.json", "main.js", "package.json"]
    finally:
        if tb._linux:
            tb._linux.weg()
