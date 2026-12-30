"""Die Tests des Projekts brauchen ein Programm, das fehlt: Der Kasten am Auftragsende nennt es und bietet den Weg an, der hilft.
Gesehen 30.12.2026: „npm test“ rief „bun test src“ auf, der Kasten bot nur an, dieselben Tests noch einmal zu starten."""
import json
import sys

import pytest

from kern import werkzeuge as w
from kern.agent import Agent
from kern.project import Project
from kern.server import App
from tests.test_core import FakeBackend, settings


def _agent(tmp_path, pkg=None):
    p = tmp_path / "p"
    p.mkdir()
    if pkg is not None:
        (p / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
    return Agent(Project(str(p)), FakeBackend([]), settings(tmp_path), lambda e: None)


def test_bun_laedt_die_app_selbst(tmp_path):
    ag = _agent(tmp_path, {"scripts": {"test": "bun test src"}})
    assert ag._was_hilft("npm test", "bun") == {"name": "bun", "baustein": {"id": "bun", "label": "Bun", "mb": w.baustein_zu("bun")["mb"]}}
    assert ag._pakete_hinweis("npm test", "bun") == ""                      # „npm install“ hülfe nicht


@pytest.mark.parametrize("cmd, miss, pkg, befehl", [
    ("npm test", "mocha", {"devDependencies": {"mocha": "1"}}, "npm install"),
    ("npm test", "bun", {"devDependencies": {"bun": "1"}}, "npm install"),   # Bun als Paket des Projekts
    ("yarn test", "vitest", None, "yarn install"),
    ("composer test", "phpunit", None, "composer install"),
    ("python -m pytest -q", "pytest", None, "python -m pip install pytest")])
def test_fehlende_pakete(tmp_path, cmd, miss, pkg, befehl):
    ag = _agent(tmp_path, pkg)
    assert ag._was_hilft(cmd, miss)["befehl"] == befehl
    assert (befehl in ag._pakete_hinweis(cmd, miss)) == ("pip" not in befehl)


@pytest.mark.parametrize("cmd, miss", [("composer test", "composer"), ("mvn -q test", "mvn")])
def test_ohne_bekannten_weg_nichts_erfinden(tmp_path, cmd, miss):
    assert _agent(tmp_path)._was_hilft(cmd, miss) == {"name": miss}


def test_andere_programme_nennen_den_eigenen_weg(tmp_path):
    ag = _agent(tmp_path, {"scripts": {"test": "pnpm -r test"}})
    assert ag._was_hilft("npm test", "pnpm")["selbst"] == "npm install -g pnpm"
    assert ag._was_hilft("go test ./...", "go")["selbst"]


def test_ergebnis_nennt_das_fehlende_programm(tmp_path):
    p = tmp_path / "p"
    p.mkdir()
    (p / "dependencies.yml").write_text("name: alt\n", encoding="utf-8")
    (p / "npm.py").write_text("print('> p@1.0.0 test\\n> bun test src\\n')\nprint('sh: 1: bun: not found')\nraise SystemExit(127)\n", encoding="utf-8")
    proj = Project(str(p))
    proj.detect_test_command = lambda: "npm test"
    proj.verify_command = lambda *_: ("npm test", "tests")
    events = []
    ag = Agent(proj, FakeBackend([("edit_file", {"path": "dependencies.yml", "old_text": "alt", "new_text": "neu"})] + ["Fertig."] * 6),
               settings(tmp_path, permission_mode="alles"), events.append)
    echt = ag.toolbox._ausfuehren
    ag.toolbox._ausfuehren = lambda c, *a: echt(c.replace("npm test", f'"{sys.executable}" npm.py'), *a)
    ag.run_turn("Ändere den Namen in dependencies.yml auf neu")
    r = next(e["result"] for e in reversed(events) if e.get("result"))
    assert not r["check"] and r["has_tests"] and r["fehlt"]["baustein"]["id"] == "bun"


@pytest.mark.parametrize("dateien, ja", [
    ({"bun.lock": "{}"}, True), ({"package.json": '{"scripts": {"test": "bun test src"}}'}, True),
    ({"package.json": '{"scripts": {"x": "tsc && bunx eslint"}}'}, True), ({"package.json": '{"packageManager": "bun@1.4.5"}'}, True),
    ({"package.json": '{"scripts": {"test": "node bun.js", "b": "ubuntu"}}'}, False), ({"package.json": "[]"}, False), ({}, False)])
def test_bun_nur_in_passenden_projekten_anbieten(tmp_path, monkeypatch, dateien, ja):
    monkeypatch.setattr(w, "_have", lambda cid: False)
    for n, t in dateien.items():
        (tmp_path / n).write_text(t, encoding="utf-8")
    assert ("bun" in [x["id"] for x in w.plan(list(dateien), tmp_path)]) == ja


def test_bun_ohne_pruefsumme_wird_nicht_geladen(monkeypatch):
    monkeypatch.setattr(w, "_get", lambda url: b'{"dist": {"tarball": "https://x/y.tgz"}}')
    monkeypatch.setattr(w, "download", lambda *a, **k: pytest.fail("geladen"))
    with pytest.raises(w.ToolError):
        w.install_bun(lambda m: None, None)


def test_knopf_laedt_vorhandenes_nicht_noch_einmal(tmp_path, monkeypatch):
    """Der Knopf steht auch noch in alten Nachrichten."""
    import threading
    import urllib.request
    from kern.server import serve
    app = App(settings(tmp_path))
    geladen = []
    monkeypatch.setattr(app, "start_tools_install", lambda ids, neu=False: geladen.append(ids) or True)
    srv = serve(app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def klick():
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/tools/install", headers={"X-Kern-Token": app.token, "Content-Type": "application/json"},
                                     data=json.dumps({"ids": ["bun"], "nur_fehlende": True}).encode())
        return json.load(urllib.request.urlopen(req, timeout=10))
    try:
        monkeypatch.setattr(w, "_have", lambda cid: True)
        assert klick().get("da") and geladen == []
        monkeypatch.setattr(w, "_have", lambda cid: False)
        assert not klick().get("da") and geladen == [["bun"]]
    finally:
        srv.shutdown()
        srv.server_close()
