"""Plugins (kern/plugins): Schnittstelle, An/Aus, und dass der Kern kein Plugin beim Namen kennt."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint, linux, plugins  # noqa: E402
from kern.plugins.schnittstelle import App, Lage, Pruefung  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import TOOL_NAMES, Toolbox  # noqa: E402
from test_core import FakeBackend, run_agent, settings  # noqa: E402
from test_iobroker import NEWS, _adapter, _stand  # noqa: E402

KERN = Path(plugins.__file__).resolve().parents[1]
FALSCH = {"package.json": ('{"name": "iobroker.demo", "version": "0.2.1"}', '{"name": "iobroker.demo", "version": "9.9.9"}')}


def _kasten(root, s, ask=lambda *a, **k: "ja"):
    p = Project(str(root))
    p.refresh()
    return Toolbox(p, s, ask, lambda: False)


# ---------------------------------------------------------------- Schnittstelle
def test_every_folder_is_a_complete_plugin():
    ordner = {p.parent.name for p in (KERN / "plugins").glob("*/__init__.py")}
    assert ordner == set(plugins.ORDNER) == {p.id for p in plugins.alle()}
    for p in plugins.alle():
        assert p.name and p.beschreibung() and p.kann()
    namen = [w.name for p in plugins.alle() for w in p.werkzeuge]
    assert len(namen) == len(set(namen)) and not set(namen) & TOOL_NAMES


def test_core_names_no_plugin():
    """Neue Eingriffe bitte als Methode in schnittstelle.Plugin, nicht als Sonderfall im Kern."""
    muster = re.compile("|".join([rf"plugins\.{o}\b|plugins import {o}\b" for o in plugins.ORDNER] + [rf"[\"']{re.escape(n)}[\"']" for n in plugins.namen()]))
    module = {f.stem for f in (KERN / "plugins").glob("*/*.py")} - {"__init__"}
    muster = re.compile(muster.pattern + rf"|^\s*from \.(?:\w+)? import .*\b(?:{'|'.join(module - {f.stem for f in KERN.glob('*.py')})})\b")
    funde = [f"{f.name}:{i}" for f in KERN.glob("*.py") for i, z in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if muster.search(z)]
    assert not funde


def test_offered_tools_exist_and_texts_are_safe_without_project(tmp_path):
    s = settings(tmp_path)
    for p in plugins.alle():
        assert not p.passt(tmp_path) and not p.passt(tmp_path / "fehlt")
        assert {t["function"]["name"] for t in p.angebot(tmp_path, s)} <= {w.name for w in p.werkzeuge}
        lage = Lage(tmp_path, s)
        assert p.hinweis(lage, "") == "" and p.anweisung(lage)[:1] in ("", "\n")


def test_internet_needs_consent_for_exactly_this_command(tmp_path):
    class L:
        rufe, abbild = [], linux.ABBILD

        def befehl(self, skript, sekunden, netz, stopp):
            self.rufe.append((skript, netz))
            return 0, False, "gut"
    antwort = ["nein"]
    tb = _kasten(tmp_path, settings(tmp_path), lambda *a, **k: antwort[0])
    tb._linux = L()
    app = App(tb, "demo")
    assert not app.netz_erlaubt("npm install")
    for skript in ("npm install", "curl boese"):
        with pytest.raises(PermissionError):
            app.im_linux(skript, 5, netz=True)
    antwort[0] = "ja"
    assert app.netz_erlaubt("npm install")
    with pytest.raises(PermissionError):
        app.im_linux("curl boese", 5, netz=True)
    assert app.im_linux("npm install", 5, netz=True) == (0, "gut")
    with pytest.raises(PermissionError):
        app.im_linux("npm install", 5, netz=True)
    assert L.rufe == [("npm install", True)]


def test_wrong_arguments_name_the_allowed_ones(tmp_path):
    r = _kasten(_adapter(tmp_path), settings(tmp_path)).run("adapter_version", {"art": "patch"})
    assert not r.ok and "Allowed: version, news, changelog. Leave out: art" in r.text


# ---------------------------------------------------------------- An und aus
def test_switch_is_stored_and_shown(tmp_path):
    s, root = settings(tmp_path), _adapter(tmp_path)
    stand = lambda r=root: next(p for p in plugins.uebersicht(r, s)["plugins"] if p["id"] == "iobroker")  # noqa: E731
    assert stand()["an"] and stand()["passt"] and not stand(tmp_path)["passt"] and not stand(None)["passt"]
    # Die Umgebung zeigt aktive Plugins nur zum Ordner, für den die Antwort gilt (beim Ansehen einer anderen Unterhaltung ein anderer)
    assert plugins.uebersicht(root, s)["ordner"] == str(root) and plugins.uebersicht(None, s)["ordner"] == ""
    plugins.schalten(s, "iobroker", False)
    plugins.schalten(s, "iobroker", False)
    assert not stand()["an"] and s["plugins_aus"] == ["iobroker"] and type(s)(s.path)["plugins_aus"] == ["iobroker"]
    plugins.schalten(s, "iobroker", True)
    assert stand()["an"] and s["plugins_aus"] == []
    with pytest.raises(ValueError):
        plugins.schalten(s, "../boese", False)


def test_switched_off_plugin_takes_no_part(tmp_path):
    root = _adapter(tmp_path)
    s = settings(tmp_path)
    assert plugins.specs(root, s) and plugins.anweisungen(root, s) and any(i.tool == "ioBroker" for i in lint.check(root, FALSCH, lsp=False)[1])
    s.update(plugins_aus=["iobroker"])
    assert not plugins.specs(root, s) and not plugins.anweisungen(root, s) and not plugins.hinweise(root, s, "Starte ihn in ioBroker")
    assert "ioBroker" not in lint.check(root, FALSCH, lsp=False, plugins_aus=plugins.aus(s))[0]
    tb = _kasten(root, s)
    vorher = _stand(root)
    r = tb.run("adapter_version", {"version": "patch", "news": NEWS})
    assert not r.ok and "unknown tool" in r.text and _stand(root) == vorher and not plugins.nach_hochladen(tb, True)
    # Messläufe bleiben vergleichbar: Prüfungen aller Plugins, unabhängig vom Schalter
    assert plugins.aus({"messlauf": True, "plugins_aus": ["iobroker"]}) == frozenset()


def test_sap_switch_covers_checks_rules_and_lookup(tmp_path, monkeypatch):
    from kern import nachschlagen, werkzeuge
    from kern.agent import Agent
    root = tmp_path / "p"
    root.mkdir()
    (root / "p.hdbprocedure").write_text("PROCEDURE p AS BEGIN END", encoding="utf-8")
    (root / "A.view.xml").write_text('<mvc:View xmlns="sap.m" xmlns:mvc="sap.ui.core.mvc"/>', encoding="utf-8")
    lager = tmp_path / "lager" / "openui5"
    lager.mkdir(parents=True)
    (lager / "quelle.json").write_text('{"version": "1"}', encoding="utf-8")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(lager.parent))
    alt, neu = "PROCEDURE p AS BEGIN\nEND", "PROCEDURE p AS BEGIN\n IF 1 = 1 THEN\n x = 1;\nEND"
    s = settings(tmp_path)
    p = Project(str(root))
    p.refresh()
    for an in (True, False):
        s.update(plugins_aus=[] if an else ["sap"])
        weg = plugins.aus(s)
        a = Agent(p, FakeBackend([]), s, lambda e: None)
        assert ("SQLScript rules" in a._language_note() and "UI5 rules" in a._language_note()) is an and "SAP HANA" in a._language_note()
        assert bool(a._find_quellen()) is an and (nachschlagen.bedarf(root, weg) == ["openui5"]) is an
        assert any(t["id"] == "nachschlagen:openui5" and not t.get("optional") for t in werkzeuge.plan(["x"], root, weg)) is an
        namen, funde = lint.check(root, {"p.hdbprocedure": (alt, neu)}, plugins_aus=weg)
        assert ("SQLScript-Prüfung" in namen and bool(funde)) is an and bool(lint.vorher_schon({"p.hdbprocedure": (neu, neu + "\n")}, weg)) is an


def test_sap_switch_covers_abap(tmp_path, monkeypatch):
    from kern import pruefungen, sprachen, werkzeuge
    from kern.agent import Agent
    from kern.plugins.sap import abapunit
    monkeypatch.setattr(abapunit, "ready", lambda: True)
    root = tmp_path / "p"
    root.mkdir()
    klasse = "CLASS zcl_a DEFINITION PUBLIC.\nENDCLASS.\n"
    (root / "zcl_a.clas.abap").write_text(klasse, encoding="utf-8")
    s = settings(tmp_path)
    p = Project(str(root))
    p.refresh()
    for an in (True, False):
        s.update(plugins_aus=[] if an else ["sap"])
        weg = plugins.aus(s)
        a = Agent(p, FakeBackend([]), s, lambda e: None)
        assert ("ABAP rules" in a._context_hint("Schreibe einen ABAP-Report")) is an and ("ABAP-Unit tests run" in a._language_note()) is an
        assert (a._selftest_lang(["zcl_a.clas.abap"]) == "abap") is an and (pruefungen.language(list(p.files), weg) == "abap") is an
        assert ("ABAP-Dateien" in lint.check(root, {"zcl_a.clas.abap": (None, klasse)}, lsp=False, plugins_aus=weg)[0]) is an
        assert ("ABAP" in [x["name"] for x in sprachen.overview(weg)["languages"]]) is an
        assert ("abapunit" in [x["id"] for x in werkzeuge.plan(["a.abap"], root, weg)]) is an
        (root / "zcl_a.clas.testclasses.abap").write_text("CLASS l DEFINITION FOR TESTING.\nENDCLASS.\n", encoding="utf-8")
        p.refresh()
        assert ("abapunit.py" in (p.detect_test_command() or "")) is an
        (root / "zcl_a.clas.testclasses.abap").unlink()
        p.refresh()


def test_component_of_a_plugin_is_installed_after_what_it_needs(tmp_path, monkeypatch):
    from kern import werkzeuge as w
    from kern.plugins.sap import abapunit
    monkeypatch.setattr(w, "base", lambda: tmp_path)
    monkeypatch.setattr(w, "activate", lambda: None)
    antwort = [(False, "kein Netz")]
    monkeypatch.setattr(abapunit, "install", lambda ordner, log=print: antwort[0])
    monkeypatch.setitem(w.INSTALLERS, "node", lambda log, progress: "Node")
    assert [(r["id"], r["ok"], r["text"]) for r in w.install(["abapunit", "node"], log=lambda m: None)] == [("node", True, "Node"), ("abapunit", False, "kein Netz")]
    antwort[0] = (True, "fertig")
    assert w.install(["abapunit"], log=lambda m: None)[0]["ok"]

    def kaputt(log, progress):
        raise w.ToolError("boom")
    monkeypatch.setitem(w.INSTALLERS, "node", kaputt)
    assert [r["ok"] for r in w.install(["node", "abapunit"], log=lambda m: None)] == [False, False]


@pytest.mark.parametrize("datei, text, passt", [
    ("a.hdbview", "", True), ("a.sql", "CREATE COLUMN TABLE t (id INT);", True), ("a.sql", "SELECT 1;", False), ("z.prog.abap", "REPORT z.", True),
    ("manifest.json", '{"sap.ui5": {}}', True)])
def test_sap_projects_are_recognized(tmp_path, datei, text, passt):
    (tmp_path / datei).write_text(text, encoding="utf-8")
    assert next(p for p in plugins.alle() if p.id == "sap").passt(tmp_path) is passt


def test_checks_from_the_project_folder_need_trust(tmp_path):
    exe = tmp_path / "node_modules" / ".bin" / ("x.cmd" if sys.platform == "win32" else "x")
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert Pruefung(tmp_path, (), False).projektprogramm("x") is None and Pruefung(tmp_path, (), True).projektprogramm("x") == str(exe)


@pytest.mark.parametrize("aus", [[], ["iobroker"]])
def test_agent_works_with_and_without(tmp_path, aus):
    root = _adapter(tmp_path)
    p = Project(str(root))
    p.refresh()
    be = FakeBackend([("adapter_version", {"version": "patch", "news": NEWS}), "Fertig."])
    agent, ev = run_agent(p, tmp_path, be, "Erhöhe die Version.", plugins_aus=aus)
    assert ("ioBroker adapter" in agent.system) is not bool(aus)
    schritt = next(e for e in ev if e["type"] == "step_start" and e["tool"] == "adapter_version")
    ende = next(e for e in ev if e["type"] == "step_end" and e["step"] == schritt["step"])
    assert schritt["aendert"] is True and ende["ok"] is not bool(aus) and _stand(root)[0] == ("0.2.1" if aus else "0.2.2")
