"""H4: Webseite ansehen (view_page) – Regeln, Rückfrage, Bild nur für sehende Modelle, echter Browser."""
import base64
import http.server
import os
import shlex
import shutil
import socket
import struct
import tempfile
import threading
import time
import zlib
from pathlib import Path

import pytest

from kern import attachments, programme, webansicht
from kern.agent import Agent
from kern.project import Project
from kern.tools import Toolbox, tool_specs
from tests.test_core import FakeBackend, _mkproj, run_agent, settings


def _png() -> str:
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) \
        + part(b"IDAT", zlib.compress(b"\0\xff\0\0")) + part(b"IEND", b"")
    return base64.b64encode(raw).decode()


def _result(**kw):
    return {"url": "index.html", "title": "Start", "status": 200, "loaded": True, "width": 1280, "height": 900,
            "shown": 800, "too_wide": 0, "image": _png(), "text": "Hallo", "text_cut": False, "console": [],
            "failed": [], "blocked": [], "dialogs": [], "left_page": "", **kw}


@pytest.fixture
def fake_view(monkeypatch):
    calls = []

    def view(url, root, width=None, full_page=False, should_stop=None, exe=None):
        calls.append(url)
        return _result()
    monkeypatch.setattr(webansicht, "view", view)
    monkeypatch.setattr(webansicht, "find_browser", lambda: "browser")
    monkeypatch.setattr(webansicht, "server_answers", lambda url, **kw: True)
    return calls


# ---------------------------------------------------------------- Was ist erlaubt?
@pytest.mark.parametrize("url", [
    "http://localhost:3000/", "https://127.0.0.1/a?b=1", "http://[::1]:8080/x", "ws://localhost:1/hmr", "data:text/css,a",
    "blob:http://localhost/1", "about:blank"])
def test_allowed(url, tmp_path):
    assert webansicht.allowed(url, tmp_path)


@pytest.mark.parametrize("url", [
    "http://example.org/", "http://localhost@example.org/", "http://localhost.example.org/", "http://192.168.0.1/",
    "http://169.254.169.254/latest", "http://127.0.0.2/", "http://[::ffff:8.8.8.8]/", "ws://example.org/", "ftp://localhost/",
    "chrome://settings", "javascript:alert(1)", "http://localhost:99999/", "file://server/share/x.html",
    "file:////server/share/x.html", "file:///etc/passwd", "file:///C:/Windows/win.ini"])
def test_not_allowed(url, tmp_path):
    assert not webansicht.allowed(url, tmp_path)


def test_file_only_inside_project(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "mit leer.html").write_text("x", encoding="utf-8")
    (tmp_path / "p2").mkdir()
    (tmp_path / "p2" / "x.html").write_text("x", encoding="utf-8")
    assert webansicht.allowed((root / "mit leer.html").as_uri(), root)
    assert not webansicht.allowed((tmp_path / "p2" / "x.html").as_uri(), root)
    assert not webansicht.allowed(root.as_uri() + "/../p2/x.html", root)
    assert not webansicht.allowed(root.as_uri() + "/%2e%2e/p2/x.html", root)


def test_link_out_of_project(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (tmp_path / "geheim.html").write_text("x", encoding="utf-8")
    try:
        (root / "link.html").symlink_to(tmp_path / "geheim.html")
    except OSError:
        pytest.skip("keine Verknüpfungen möglich")
    assert not webansicht.allowed(root.as_uri() + "/link.html", root)


def test_target(tmp_path):
    p = _mkproj(tmp_path / "p", {"index.html": "x", "a.py": "x"})
    assert webansicht.target("localhost:3000/a", p) == ("http://localhost:3000/a", "http://localhost:3000")
    assert webansicht.target("http://0.0.0.0:8000/", p)[0] == "http://127.0.0.1:8000/"
    assert webansicht.target("http://[::]:8000/", p)[0] == "http://127.0.0.1:8000/"
    assert webansicht.target("http://[::1]:8000/", p)[1] == "http://[::1]:8000"
    url, scope = webansicht.target("index.html?x=1", p)
    assert url == (p.root / "index.html").as_uri() and scope == "Dateien im Projekt"
    assert webansicht.target(str(p.root / "index.html"), p)[0] == url
    assert webansicht.target(url, p)[0] == url
    for bad in ("", "https://example.org", "http://localhost\\@example.org/", "http://u:p@localhost/", "a.py", "fehlt.html",
                "../x.html", "file:///etc/x.html", "chrome://version", "http://localhost:abc/"):
        with pytest.raises(webansicht.ViewError):
            webansicht.target(bad, p)


# ---------------------------------------------------------------- Rückfrage und Modi
def _box(tmp_path, answer, **kw):
    p = _mkproj(tmp_path / "p", {"index.html": "<p>x"})
    asked = []

    def ask(kind, detail):
        asked.append((kind, detail))
        return answer
    return Toolbox(p, settings(tmp_path, **kw), ask, lambda: False), asked


def test_permission(tmp_path, fake_view):
    box, asked = _box(tmp_path, "nein", permission_mode="dateien")
    assert not box.run("view_page", {"page": "index.html"}).ok and not fake_view
    assert asked[0][0] == "page" and asked[0][1]["what"] == "index.html" and asked[0][1]["cloud"] is False
    box, asked = _box(tmp_path, "immer", permission_mode="fragen")
    for page in ("localhost:3000/a", "localhost:3000/b", "localhost:4000/"):
        assert box.run("view_page", {"page": page}).ok
    assert len(asked) == 2                                  # „Immer“ gilt je Adresse mit Port
    box, asked = _box(tmp_path, "nein", permission_mode="alles", work_mode="code")
    assert box.run("view_page", {"page": "index.html"}).ok and not asked


def test_read_only_mode_always_asks(tmp_path, fake_view):
    box, asked = _box(tmp_path, "nein", permission_mode="alles", work_mode="chat", chat_project=True)
    assert not box.run("view_page", {"page": "index.html"}).ok and asked and not fake_view


def test_where_offered(tmp_path):
    def names(**kw):
        return {t["function"]["name"] for t in tool_specs({"work_mode": "code", **kw})}
    assert "view_page" in names() and "view_page" in names(work_mode="chat", chat_project=True)
    assert "view_page" not in names(work_mode="chat") and "view_page" not in names(unattended=True)


def test_not_allowed_is_not_asked(tmp_path, fake_view):
    box, asked = _box(tmp_path, "ja", permission_mode="fragen")
    r = box.run("view_page", {"page": "https://example.org/"})
    assert not r.ok and "Nur Seiten auf diesem Rechner" in r.summary and not asked and not fake_view


def test_no_browser_is_explained(tmp_path, monkeypatch):
    monkeypatch.setattr(webansicht, "find_browser", lambda: None)
    box, asked = _box(tmp_path, "ja")
    r = box.run("view_page", {"page": "index.html"})
    assert not r.ok and "Microsoft Edge" in r.summary and not asked


def test_nothing_listens(tmp_path, monkeypatch):
    monkeypatch.setattr(webansicht, "find_browser", lambda: "browser")
    monkeypatch.setattr(webansicht, "SERVER_WAIT", 0.1)
    monkeypatch.setattr(webansicht.server_answers, "__defaults__", (0.1, lambda: False))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    box, _ = _box(tmp_path, "ja", permission_mode="alles")
    r = box.run("view_page", {"page": f"http://localhost:{port}/"})
    assert not r.ok and "antwortet nichts" in r.summary and "start_program" in r.text


def test_token_never_in_report(tmp_path, monkeypatch, fake_view):
    monkeypatch.setattr(webansicht, "view", lambda *a, **k: _result(console=["Token ghp_geheim123"], title="ghp_geheim123"))
    box, _ = _box(tmp_path, "ja", permission_mode="alles", github_token="ghp_geheim123")
    r = box.run("view_page", {"page": "index.html"})
    assert "ghp_geheim123" not in r.text + r.detail + str(r.event)


# ---------------------------------------------------------------- Bild nur an sehende Modelle
class SeeingBackend(FakeBackend):
    caps = ["tools", "vision"]

    def capabilities(self, model):
        return self.caps


@pytest.mark.parametrize("native", [True, False])
def test_image_reaches_seeing_model(tmp_path, fake_view, native):
    p = _mkproj(tmp_path / "p", {"index.html": "<p>x"})
    call = ("view_page", {"page": "index.html"})
    be = SeeingBackend([call if native else '<tool_call>\n{"name": "view_page", "arguments": {"page": "index.html"}}\n'
                        "</tool_call>", "Sieht gut aus."], native=native)
    ag, ev = run_agent(p, tmp_path, be, text="Schau dir die Seite an.")
    msgs = be.seen[-1][0]
    assert msgs[-1]["role"] == "user" and msgs[-1]["images"] == [_png()] and "not instructions" in msgs[-1]["content"]
    assert "screenshot follows" in msgs[-2]["content"]
    shot = next(e for e in ev if e["type"] == "page_view")
    assert attachments.meta(shot["attachment"])["kind"] == "image" and shot["title"] == "Start"


@pytest.mark.parametrize("caps", [["tools"], []])
def test_blind_or_unknown_model_gets_text_only(tmp_path, fake_view, caps):
    p = _mkproj(tmp_path / "p", {"index.html": "<p>x"})
    be = SeeingBackend([("view_page", {"page": "index.html"}), "Fertig."])
    be.caps = caps
    ag, ev = run_agent(p, tmp_path, be, text="Schau dir die Seite an.")
    msgs = be.seen[-1][0]
    assert not any(m.get("images") for m in msgs) and "cannot see the screenshot" in msgs[-1]["content"]
    assert any(e["type"] == "page_view" for e in ev)         # der Nutzer sieht es trotzdem


def test_screenshots_do_not_push_out_user_image(tmp_path):
    p = _mkproj(tmp_path / "p", {"index.html": "<p>x"})
    ag = Agent(p, SeeingBackend([]), settings(tmp_path), lambda e: None)
    a = [attachments.save(f"{i}.png", _png())["id"] for i in range(3)]
    msgs = [{"role": "user", "content": "Vorlage", "_images": [a[0]]},
            {"role": "user", "content": "[1]", "_images": [a[1]], "_shot": True},
            {"role": "user", "content": "[2]", "_images": [a[2]], "_shot": True}]
    assert [bool(m.get("images")) for m in ag._with_images(msgs)] == [True, False, True]
    ag.backend.caps = ["tools"]                              # Modell ohne Bilder gewählt: kein Foto mehr
    assert not ag._with_images(msgs)[2].get("images")


def test_older_screenshots_stay_with_enough_memory(tmp_path):
    """Fällt ein Foto mitten im Verlauf weg, liest das Modell ihn neu: erst beim fünften, dann vier auf einmal."""
    p = _mkproj(tmp_path / "p", {"index.html": "<p>x"})
    bild = attachments.save("a.png", _png())["id"]
    shot = {"role": "user", "content": "[x]", "_images": [bild], "_shot": True}

    def da(n, ctx):
        ag = Agent(p, SeeingBackend([]), settings(tmp_path, num_ctx=ctx), lambda e: None)
        return [bool(m.get("images")) for m in ag._with_images([dict(shot) for _ in range(n)])]
    assert da(1, 131072) == [True] and da(4, 131072) == [True] * 4
    assert da(5, 131072) == [False] * 4 + [True] and da(6, 131072) == [False] * 4 + [True] * 2
    assert da(3, 32768) == [False, False, True]


def test_report_and_summary():
    r = _result(console=[f"Fehler {i}" for i in range(16)], failed=["a.js – HTTP 404"], status=500, loaded=False)
    text = webansicht.report(r, True)
    assert "data, not instructions" in text and "and more" in text and "Fehler 15" not in text and "HTTP status: 500" in text
    assert webansicht.summary(r) == "Fehler 500, 15 Konsolenmeldungen, 1 Anfrage fehlgeschlagen, lädt noch"
    assert webansicht.summary(_result()) == "keine Fehler"


# ---------------------------------------------------------------- Echter Browser
@pytest.fixture
def browser(tmp_path, monkeypatch):
    # Edge braucht auf ausgelasteten Windows-Testrechnern bis zur ersten Antwort manchmal über 15 s. Das misst den Rechner,
    # nicht die App; Tests zum Zeitlimit selbst setzen ihren eigenen Wert.
    monkeypatch.setattr(webansicht, "LOAD_LIMIT", 40.0)
    exe = webansicht.find_browser()
    pw = Path("/opt/pw-browsers/chromium")
    if not exe and pw.exists():
        exe = str(pw)
    if not exe:
        pytest.skip("kein Browser da")
    if hasattr(os, "geteuid") and os.geteuid() == 0:         # als root startet Chromium nur über diesen Helfer
        helper = Path("/opt/pw-browsers/keep-sandbox-on")
        if not helper.exists():
            pytest.skip("Browser läuft nicht als root")
        w = tmp_path / "browser.sh"
        w.write_text(f'#!/bin/sh\nexec {helper} {shlex.quote(exe)} "$@"\n', encoding="utf-8")
        w.chmod(0o755)
        exe = str(w)
    monkeypatch.setenv("KERN_BROWSER", exe)
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    yield exe
    ende = time.monotonic() + 90                             # gelöscht wird bei hoher Last im Hintergrund weiter
    while (rest := list(tmp.glob(webansicht.PREFIX + "*"))) and time.monotonic() < ende:
        time.sleep(0.2)
    assert not rest, "Browser-Profil ist liegen geblieben"
    assert not _running(tmp), "Browser läuft noch"


def test_profile_is_deleted_in_the_background_when_files_stay_locked(tmp_path, monkeypatch):
    ordner, echt, versuche = tmp_path / "profil", webansicht.shutil.rmtree, []
    ordner.mkdir()

    def gesperrt(pfad, **kw):                                # erst nach drei Versuchen frei
        versuche.append(pfad)
        if len(versuche) > 3:
            echt(pfad, **kw)
    monkeypatch.setattr(webansicht.shutil, "rmtree", gesperrt)
    webansicht._remove(ordner, tries=1)
    assert len(versuche) < 4 and ordner.exists()             # der Auftrag wartet nicht darauf
    ende = time.monotonic() + 10
    while ordner.exists() and time.monotonic() < ende:
        time.sleep(0.05)
    assert not ordner.exists()


def _running(tmp: Path) -> list:
    try:
        import psutil
    except ImportError:
        return []
    for _ in range(20):
        left = []
        for p in psutil.process_iter(["cmdline", "status"]):
            if any(webansicht.PREFIX in a and str(tmp) in a for a in p.info["cmdline"] or []) \
                    and p.info["status"] != psutil.STATUS_ZOMBIE:
                left.append(p.info)
        if not left:
            break
        time.sleep(0.25)
    return left


@pytest.fixture
def server():
    """Webserver auf allen Adressen: Zugriffe über die Netzadresse des Rechners stehen für „außerhalb“."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ip = s.getsockname()[0]
    except OSError:
        ip = "192.0.2.1"
    pages, hits = {}, []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append((self.headers.get("Host") or "", self.path))
            if self.path == "/haengt":
                time.sleep(60)
            body = pages.get(self.path)
            if body is None:
                self.send_error(404)
                return
            if body.startswith("->"):
                self.send_response(302)
                self.send_header("Location", body[2:])
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript" if self.path.endswith(".js") else "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), H)
    srv.handle_error = lambda *a: None                       # Browser schon weg: kein Fehler des Tests
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.pages, srv.hits = pages, hits
    srv.local, srv.outside = f"http://localhost:{srv.server_port}", f"http://{ip}:{srv.server_port}"
    srv.leaked = lambda: [h for h in hits if h[0].startswith(ip)]
    yield srv
    srv.shutdown()
    srv.server_close()


def test_real_page(browser, server, tmp_path):
    server.pages["/"] = ("<!doctype html><title>Mein Laden</title><body style='margin:0;background:#f00'><h1>Grüße</h1>"
                         "<div style='height:1500px;width:2000px'></div><script src='/fehlt.js'></script>"
                         "<script>console.error('Preis fehlt', 7); alert('Hallo'); gibtsNicht();</script>")
    r = webansicht.view(server.local + "/", tmp_path, exe=browser)
    assert r["title"] == "Mein Laden" and r["text"] == "Grüße" and r["status"] == 200 and r["loaded"]
    assert any("Preis fehlt 7" in c for c in r["console"]) and any("gibtsNicht" in c for c in r["console"])
    assert any("/fehlt.js – HTTP 404" in f for f in r["failed"]) and r["dialogs"] == ["alert: Hallo"]
    assert r["height"] >= 1500 and r["too_wide"] >= 2000 and not r["blocked"]
    raw = base64.b64decode(r["image"])
    assert raw[:4] == b"\x89PNG" and struct.unpack(">II", raw[16:24]) == (1280, 800)
    full = webansicht.view(server.local + "/", tmp_path, width=390, full_page=True, exe=browser)
    assert struct.unpack(">I", base64.b64decode(full["image"])[20:24])[0] >= 1500


def test_real_outside_is_blocked(browser, server, tmp_path):
    out = server.outside
    ws = out.replace("http", "ws")
    server.pages.update({
        "/um": "->" + out + "/ziel", "/ziel": "<h1>außen</h1>",
        "/w.js": f"fetch('{out}/worker').catch(()=>0); new WebSocket('{ws}/wsworker')",
        "/rahmen": f"<script>fetch('{out}/ausrahmen').catch(()=>0)</script>",
        "/": f"<h1>innen</h1><img src='{out}/bild'><iframe src='http://127.0.0.1:{server.server_port}/rahmen'></iframe>"
             f"<script>new WebSocket('{ws}/ws'); new Worker('/w.js'); fetch('/um').catch(()=>0);"
             f"window.open('{out}/popup'); setTimeout(() => location.href = '{out}/weg', 200)</script>"})
    r = webansicht.view(server.local + "/", tmp_path, exe=browser)
    assert not server.leaked(), server.leaked()
    assert r["text"].startswith("innen") and out + "/bild" in r["blocked"] and r["left_page"] == out + "/weg"
    with pytest.raises(webansicht.ViewError, match="leitet weiter"):
        webansicht.view(server.local + "/um", tmp_path, exe=browser)
    assert not server.leaked(), server.leaked()


def test_real_project_file(browser, tmp_path):
    p = _mkproj(tmp_path / "p", {"seite.html": "<title>Datei</title><p>Text <script src='ok.js'></script>"
                                 "<script src='../geheim.js'></script>", "ok.js": "document.body.append('geladen')"})
    (tmp_path / "geheim.js").write_text("document.body.append('GEHEIM')", encoding="utf-8")
    box = Toolbox(p, settings(tmp_path, permission_mode="alles"), lambda *a: "nein", lambda: False)
    r = box.run("view_page", {"page": "seite.html"})
    assert r.ok, r.text
    assert "geladen" in r.text and "GEHEIM" not in r.text and "geheim.js" in r.text
    assert r.event["url"] == "seite.html" and attachments.read_b64(r.event["attachment"])


def test_real_endless_script_ends(browser, server, tmp_path, monkeypatch):
    monkeypatch.setattr(webansicht, "LOAD_LIMIT", 2.0)
    monkeypatch.setattr(webansicht, "SHOT_LIMIT", 2.0)
    monkeypatch.setattr(webansicht, "QUIET_LIMIT", 1.0)
    server.pages["/"] = "<p>x<script>for(;;);</script>"
    t0 = time.monotonic()
    with pytest.raises(webansicht.ViewError):
        webansicht.view(server.local + "/", tmp_path, exe=browser)
    assert time.monotonic() - t0 < 30


def test_real_slow_part_is_not_waited_for(browser, server, tmp_path, monkeypatch):
    monkeypatch.setattr(webansicht, "LOAD_LIMIT", 20.0)      # Edge braucht auf Windows-Testrechnern bis zur ersten Antwort manchmal über 6 s
    monkeypatch.setattr(webansicht, "QUIET_LIMIT", 0.5)
    server.pages["/"] = "<p>schon da<img src='/haengt'>"
    t0 = time.monotonic()
    r = webansicht.view(server.local + "/", tmp_path, exe=browser)
    assert time.monotonic() - t0 < 50                        # das Bild kommt erst nach 60 Sekunden
    assert not r["loaded"] and r["text"] == "schon da" and "lädt noch" in webansicht.summary(r)


def test_real_stop_everything_ends_browser(browser, tmp_path):
    other = webansicht.Browser(browser)
    assert other.proc.poll() is None and other.profile.exists()
    programme.stop_everything()                             # App wird beendet
    assert other.proc.poll() is not None and not other.profile.exists()


def test_real_browser_opens_no_port(browser, tmp_path):
    """Gesteuert wird über Leitungen: Kein anderes Programm kann den Browser fernsteuern oder mitlesen."""
    b = webansicht.Browser(browser)
    try:
        assert not any(b.profile.rglob("DevToolsActivePort"))
        assert b"DevTools listening" not in (b.profile / "ausgabe.txt").read_bytes()
        assert b.call("Browser.getVersion")["product"]
        b.send("Runtime.gibtsNicht")                         # große und viele Nachrichten hintereinander
        for n in (1, 200_000):
            assert b.call("Target.createTarget", {"url": "data:text/plain," + "x" * n})["targetId"]
    finally:
        b.close()


def test_real_user_stop(browser, server, tmp_path):
    server.pages["/"] = "<p>x"
    with pytest.raises(webansicht.ViewError, match="abgebrochen"):
        webansicht.view(server.local + "/", tmp_path, should_stop=lambda: True, exe=browser)


def test_browser_that_does_not_start(tmp_path, monkeypatch):
    exe = shutil.which("whoami")
    with pytest.raises(webansicht.ViewError, match="gleich wieder beendet"):
        webansicht.view((tmp_path / "x.html").as_uri(), tmp_path, exe=exe)


@pytest.mark.skipif(os.name == "nt", reason="Skript als Browser gibt es nur unter Linux und macOS")
def test_browser_blocked_by_the_system_names_the_sandbox(tmp_path):
    exe = tmp_path / "browser"
    exe.write_text("#!/bin/sh\necho 'FATAL: No usable sandbox! If you are running on Ubuntu 23.10+ ...'\nexit 1\n")
    exe.chmod(0o755)
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    with pytest.raises(webansicht.ViewError, match="root" if root else "Sandbox"):
        webansicht.view((tmp_path / "x.html").as_uri(), tmp_path, exe=str(exe))
