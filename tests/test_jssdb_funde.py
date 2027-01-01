"""Funde aus dem ersten JSSDB-Test mit einem echten Modell (31.12.2026): Übersicht ohne Excel-Dateien, Auftrag direkt nach
dem Öffnen eines Projekts, Grenze für lange Skills."""
import threading
import time
from types import SimpleNamespace

import pytest

from kern import plugins, programmpfad, server, skills
from kern.agent import Agent
from kern.project import Project
from kern.tools import Toolbox
from test_chat_projekt import _app
from test_core import FakeBackend, settings
from test_jssdb import MODELL, _schreiben

BINAER = b"PK\x03\x04\x00\x00"


def _datei(root, rel, inhalt=BINAER):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(inhalt)


@pytest.fixture
def ordner(tmp_path):
    root = tmp_path / "projekt"
    _datei(root, "start.py", b"x = 1\n")
    _datei(root, "daten/Artikel.xlsx")
    return root


def _projekt(root):
    p = Project(str(root))
    p.refresh()
    return p


# ---------------------------------------------------------------- Übersicht
def test_overview_names_files_without_text(ordner):
    _datei(ordner, "daten/gross.csv", b"a;b\n" * 300_000)
    _datei(ordner, "daten/~$Artikel.xlsx")
    _datei(ordner, "roh.xyz")
    p = _projekt(ordner)
    karte = p.repo_map(12000)
    assert "Artikel.xlsx" in karte and "gross.csv" in karte and "roh.xyz" in karte and "~$" not in karte
    assert set(p.files) == {"start.py"}


def test_overview_without_such_files_is_unchanged(tmp_path):
    _datei(tmp_path / "p", "a.py", b"x = 1\n")
    assert _projekt(tmp_path / "p").repo_map(12000) == "1 Dateien.\n\n## Weitere Dateien\n./: a.py"


def test_many_images_do_not_crowd_out_data(ordner):
    for i in range(300):
        _datei(ordner, f"bilder/bild-nummer-{i}.png")
    karte = _projekt(ordner).repo_map(3000)
    assert "Artikel.xlsx" in karte and "start.py" in karte and "weitere solche Dateien" in karte and len(karte) < 3200


def test_closed_folders_stay_hidden(tmp_path):
    root = _schreiben(tmp_path / "verkauf", MODELL)
    _datei(root, "datenbank/geheim.xlsx")
    _datei(root, "zugang/liste.pdf")
    _datei(root, "daten/Artikel.xlsx")
    p = _projekt(root)
    assert "daten/Artikel.xlsx" in p.andere and not [f for f in p.andere if f.startswith(("datenbank", "zugang"))]
    karte = p.repo_map(12000)
    assert "geheim.xlsx" not in karte and "liste.pdf" not in karte


def test_search_names_the_file(ordner, tmp_path):
    tb = Toolbox(_projekt(ordner), settings(tmp_path / "s"), lambda *a: "nein", lambda: False)
    assert "daten/Artikel.xlsx" in tb.t_search("artikel").text
    assert "name" not in tb.t_search("gibtesnicht").text


def test_new_data_file_is_noticed(ordner, tmp_path):
    p = _projekt(ordner)
    a = Agent(p, SimpleNamespace(name="ollama"), settings(tmp_path / "s"), lambda e: None)
    a._build_system()
    assert "Artikel.xlsx" in a.system
    _datei(ordner, "daten/Kunden.xlsx")
    _datei(ordner, "logo.png")
    p.refresh()
    assert a._dateien_da() - a._map_files - a._map_daten == {"daten/Kunden.xlsx"}


# ---------------------------------------------------------------- Auftrag direkt nach dem Öffnen
@pytest.fixture
def lahm(monkeypatch):
    """Das Einlesen dauert, bis der Test es freigibt."""
    weiter, echt = threading.Event(), Project.refresh

    def refresh(self):
        weiter.wait(10)
        return echt(self)
    monkeypatch.setattr(Project, "refresh", refresh)
    yield weiter
    weiter.set()


def test_task_waits_until_the_project_is_read(tmp_path, ordner, lahm):
    app = _app(tmp_path / "a", model="m")
    app.warmup = lambda: None
    gelaufen = []
    app._run_turn = lambda text, atts: gelaufen.append((text, app.project.root))
    app.open_project(str(ordner))
    threading.Timer(0.3, lahm.set).start()
    app.einlesen_abwarten()
    app.chat("Hallo")
    for _ in range(100):
        if gelaufen:
            break
        time.sleep(0.02)
    assert gelaufen == [("Hallo", ordner.resolve())]


def test_task_does_not_land_in_another_project(tmp_path, ordner, lahm):
    app = _app(tmp_path / "a", model="m")
    app.warmup = lambda: None
    app.open_project(str(ordner))
    fehler = []

    def warten():
        try:
            app.einlesen_abwarten()
        except ValueError as e:
            fehler.append(str(e))
    t = threading.Thread(target=warten)
    t.start()
    time.sleep(0.2)
    (tmp_path / "zweites").mkdir()
    app.open_project(str(tmp_path / "zweites"))
    t.join(5)
    assert fehler and "andere Unterhaltung" in fehler[0]


def test_waiting_ends(tmp_path, ordner, lahm):
    app = _app(tmp_path / "a", model="m")
    app.warmup = lambda: None
    app.einlesen_abwarten()                        # ohne Projekt gibt es nichts abzuwarten
    app.open_project(str(ordner))
    with pytest.raises(ValueError, match="noch eingelesen"):
        app.einlesen_abwarten(0.1)


def test_chat_request_right_after_opening(tmp_path, ordner, lahm):
    """Über die Schnittstelle, wie im gemeldeten Fall. „Nur lesen“: Die Frage nach den Rechten darf nicht entfallen."""
    import json
    import urllib.request
    app = _app(tmp_path / "a", model="m", work_mode="chat", project_mode="chat")
    app.warmup = lambda: None
    httpd = server.serve(app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def post(pfad, **body):
        r = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{pfad}", json.dumps(body).encode(),
                                   {"X-Kern-Token": app.token, "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=20) as a:
            return json.loads(a.read())
    try:
        post("/api/project", path=str(ordner))
        threading.Timer(0.3, lahm.set).start()
        assert post("/api/chat", text="Ändere start.py: x soll 2 sein.").get("need_access")
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---------------------------------------------------------------- Lange Skills
@pytest.fixture
def lang(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "data_dir", lambda: tmp_path / "daten")
    text = "\n".join(f"## Teil {i}\n" + "\n".join("x" * 79 for _ in range(30)) for i in range(15))
    _datei(tmp_path / "daten", "skills/lang/SKILL.md", f"---\ndescription: d\n---\n{text}\n```\n## kein Titel\n```\n".encode())
    return skills.usable()[0]


def test_long_skill_fits_at_once_in_a_big_memory(lang):
    assert lang["zeichen"] > 32000
    assert "start_line=" not in skills.content(lang, 65536)


def test_small_memory_gets_the_headings_of_the_rest(lang):
    t = skills.content(lang, 8192)
    assert len(t) < 6200 and "Teil 14" in t and "kein Titel" not in t
    zeile = int(t.split(" Teil 14")[0].rsplit("line ", 1)[1])
    assert "## Teil 14" in skills.content(lang, 8192, start=zeile).split("\n")[1]


# ---------------------------------------------------------------- Ordner, in dem nur Daten liegen (Test vom 1.1.2027)
def _vorschlag(root, tmp_path, text="Binde die Datei ein und schlage ein Datenmodell vor", **kw):
    s = settings(tmp_path / "s")
    s.values.update(**kw)
    p = _projekt(root)
    return plugins.neues_projekt(p.root, s, [*p.files, *p.andere], text)


def test_folder_with_data_offers_a_project(tmp_path, monkeypatch):
    root = tmp_path / "p"
    _datei(root, "daten/online_retail_II.xlsx")
    monkeypatch.setattr(programmpfad, "finde", lambda name, *a, **k: None)
    assert not _vorschlag(root, tmp_path)
    monkeypatch.setattr(programmpfad, "finde", lambda name, *a, **k: "/usr/bin/" + name)
    assert "ask_user" in _vorschlag(root, tmp_path)[0] and "jssdb app vorschlag . FILE" in _vorschlag(root, tmp_path)[0]
    assert not _vorschlag(root, tmp_path, work_mode="chat") and not _vorschlag(root, tmp_path, unattended=True)
    assert not _vorschlag(root, tmp_path, plugins_aus=["jssdb"])
    assert not _vorschlag(root, tmp_path, "Lege ein JSSDB-Projekt an")        # dafür gibt es schon eine Regel
    _datei(root, "liesmich.md", b"Daten")
    assert _vorschlag(root, tmp_path)
    _datei(root, "import.py", b"x = 1\n")
    assert not _vorschlag(root, tmp_path)


def test_no_offer_without_data_or_with_a_project(tmp_path, monkeypatch):
    monkeypatch.setattr(programmpfad, "finde", lambda name, *a, **k: "/usr/bin/" + name)
    _datei(tmp_path / "leer", "notiz.md", b"x")
    assert not _vorschlag(tmp_path / "leer", tmp_path)
    assert not _vorschlag(_schreiben(tmp_path / "verkauf", MODELL), tmp_path)


def test_offer_reaches_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr(programmpfad, "finde", lambda name, *a, **k: "/usr/bin/" + name)
    root = tmp_path / "p"
    _datei(root, "daten/umsatz.csv", b"a;b\n1;2\n")
    be = FakeBackend(["Gut.", "Gut."])
    Agent(_projekt(root), be, settings(tmp_path / "s"), lambda e: None).run_turn("Binde die Datei ein und schlage ein Datenmodell vor")
    assert "start a JSSDB project here" in be.seen[0][0][-1]["content"]
