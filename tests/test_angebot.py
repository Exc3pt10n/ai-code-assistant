"""Dateien im Chat anbieten (kern/angebot.py): Werkzeug, Karte, Speichern und Herunterladen."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import angebot, diagnose, gitchat, tools  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.server import App, serve  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

PAKET = "iobroker.cortex-0.0.2.tgz"
INHALT = bytes(range(256)) * 9000            # mehr als ein Stück


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "p"
    (root / "büro").mkdir(parents=True)
    (root / PAKET).write_bytes(INHALT)
    (root / "büro" / "Übersicht 1.csv").write_text("a;b\n", encoding="utf-8")
    a = App(settings(tmp_path, permission_mode="alles", selftest=False, rule_review=False, num_ctx=32768))
    a.project = Project(str(root))
    a.project.refresh()
    a.backend = FakeBackend([])
    a.backend.status = lambda: {"running": False}
    a.agent = a._make_agent(a.project)
    a.root = root
    return a


def biete(app, *paths, frage="Kannst du mir die Datei hier anbieten?"):
    app.backend.script[:] = [("offer_file", {"paths": list(paths)}), "Bitte schön."]
    app.agent.run_turn(frage)
    return [e for e in app.bus.log if e["type"] == "angebot"]


def test_question_for_a_file_shows_a_card(app):
    [ev] = biete(app, PAKET, PAKET, "büro/Übersicht 1.csv")
    assert [(d["path"], d["size"]) for d in ev["dateien"]] == [(PAKET, len(INHALT)), ("büro/Übersicht 1.csv", 4)]
    assert ev["turn"] and app.angebotene_datei(ev["id"], 1).read_text(encoding="utf-8") == "a;b\n"
    assert not any(e["type"] == "permission" for e in app.bus.log)


@pytest.mark.parametrize("path, grund", [
    ("fehlt.tgz", "nicht gefunden"), ("büro", "ist ein Ordner"), ("../draussen.txt", "außerhalb"), ("", "Es fehlt"),
    (".git/config", ".git")])
def test_only_files_of_the_project(app, path, grund):
    (app.root.parent / "draussen.txt").write_text("x")
    (app.root / ".git").mkdir()
    (app.root / ".git" / "config").write_text("x")
    assert not biete(app, path)
    r = app.agent.toolbox.run("offer_file", {"paths": [path]})
    assert not r.ok and grund in r.text and r.event is None


def test_saved_state_is_the_current_one(app, tmp_path):
    [ev] = biete(app, PAKET)
    (app.root / PAKET).write_bytes(b"neu")
    q = app.angebotene_datei(ev["id"], 0)
    assert angebot.speichern(q, str(tmp_path / "x.tgz")) and (tmp_path / "x.tgz").read_bytes() == b"neu"
    angebot.speichern(q, str(q))                                    # auf sich selbst: bleibt heil
    assert q.read_bytes() == b"neu"
    with pytest.raises(ValueError, match="Speichern ging nicht"):
        angebot.speichern(q, str(tmp_path / "gibtsnicht" / "x.tgz"))
    q.unlink()
    with pytest.raises(ValueError, match="nicht mehr"):
        app.angebotene_datei(ev["id"], 0)


@pytest.mark.parametrize("form", [lambda z: (z,), lambda z: z, lambda z: None])
def test_dialog_of_the_window(app, tmp_path, form):
    """pywebview liefert je nach Fassung Text oder Liste, beim Abbrechen None."""
    [ev] = biete(app, PAKET)
    ziel, gefragt = tmp_path / "ziel.tgz", {}

    class Fenster:
        def create_file_dialog(self, art, directory="", allow_multiple=False, save_filename="", file_types=()):
            gefragt.update(art=art, name=save_filename)
            return form(str(ziel))
    wv = SimpleNamespace(FileDialog=SimpleNamespace(SAVE=30), windows=[Fenster()])
    res = angebot.dialog(app, wv, ev["id"], 0, "")
    assert gefragt == {"art": 30, "name": PAKET}
    assert res == ({"path": str(ziel)} if form("x") else None) and ziel.exists() is bool(res)
    assert "error" in angebot.dialog(app, wv, "fremd", 0)


def test_replaced_by_a_link_to_the_outside(app, tmp_path):
    [ev] = biete(app, PAKET)
    (tmp_path / "geheim").write_text("x")
    (app.root / PAKET).unlink()
    try:
        (app.root / PAKET).symlink_to(tmp_path / "geheim")
    except OSError:
        pytest.skip("keine Verknüpfungen erlaubt")
    with pytest.raises(ValueError, match="außerhalb"):
        app.angebotene_datei(ev["id"], 0)


@pytest.mark.parametrize("nr", [-1, 1, "x", None])
def test_unknown_number_or_id(app, nr):
    [ev] = biete(app, PAKET)
    with pytest.raises(ValueError):
        app.angebotene_datei(ev["id"], nr)
    with pytest.raises(ValueError):
        app.angebotene_datei("fremd", 0)


def test_card_works_in_a_saved_chat(app):
    [ev] = biete(app, PAKET)
    app.sessions.save("alt-1", project=str(app.root), events=app.bus.log, history=[])
    app.bus.clear()
    with pytest.raises(ValueError):
        app.angebotene_datei(ev["id"], 0)
    assert app.angebotene_datei(ev["id"], "0", "alt-1").name == PAKET


def test_download_and_show(app, monkeypatch):
    [ev] = biete(app, PAKET, "büro/Übersicht 1.csv")
    gezeigt = []
    monkeypatch.setattr(diagnose, "reveal", gezeigt.append)
    httpd = serve(app, 0)
    basis = f"http://127.0.0.1:{httpd.server_address[1]}"

    def hole(pfad, body=None, token=app.token):
        r = urllib.request.Request(basis + pfad, headers={"X-Kern-Token": token},
                                   data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(r, timeout=20) as a:
                return a.status, a.headers, a.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
    try:
        code, kopf, daten = hole(f"/api/angebot?id={ev['id']}&nr=0")
        assert code == 200 and daten == INHALT and kopf["Content-Type"] == "application/octet-stream"
        assert kopf["Content-Disposition"].startswith(f'attachment; filename="{PAKET}"')
        kopf = hole(f"/api/angebot?id={ev['id']}&nr=1")[1]
        assert "filename*=UTF-8''%C3%9Cbersicht%201.csv" in kopf["Content-Disposition"]
        assert hole(f"/api/angebot?id={ev['id']}&nr=0", token="falsch")[0] == 401
        assert hole(f"/api/angebot?id={ev['id']}&nr=7")[0] == 404
        assert hole("/api/angebot/zeigen", {"id": ev["id"], "nr": 0, "sicht": ""})[0] == 200
        assert [p.name for p in gezeigt] == [PAKET]
        (app.root / PAKET).unlink()
        code, _, text = hole("/api/angebot/pruefen", {"id": ev["id"], "nr": 0})
        assert code == 400 and "nicht mehr" in json.loads(text)["error"] and len(gezeigt) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_when_the_tool_is_there(app):
    namen = lambda **kw: {t["function"]["name"] for t in tools.tool_specs({"web_access": "aus", **kw})}  # noqa: E731
    assert "offer_file" in namen() and "offer_file" in namen(work_mode="chat", chat_project=True)
    assert "offer_file" not in namen(unattended=True) | namen(work_mode="chat")
    for text, da in (("Kannst du mir die Datei hier anbieten?", True), ("Was macht diese Funktion?", False)):
        app.settings.update(num_ctx=8192)
        app.agent._turn_text = text
        assert ("offer_file" in {t["function"]["name"] for t in app.agent._tools()}) is da


@pytest.mark.parametrize("name, erzeugt", [
    (PAKET, True), ("dist2/x-1.0.0-py3-none-any.whl", True), ("a-1.2.3-beta.1.tgz", True), ("daten.tgz", False),
    ("src/a-1.2.3.ts", False)])
def test_built_packages_are_no_changes(name, erzeugt):
    """Sonst bekam das reine Bauen einen eigenen Zweig, und das Paket landete im nächsten Commit (28.12.2026)."""
    assert bool(gitchat._ARTIFACT.search(name)) is erzeugt
