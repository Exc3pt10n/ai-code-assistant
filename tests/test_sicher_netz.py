"""Sicherheit im Netz: MCP-Server, Webabruf, unsichtbarer Browser und der eigene lokale Server."""
import http.server
import json
import os
import shlex
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from kern import backends, mcp, protokoll, web, webansicht
from kern.config import data_dir
from kern.project import Project
from kern.server import App, serve
from kern.tools import Toolbox
from tests.mcp_http_fake import Server as HttpFake
from tests.test_core import FakeBackend, run_agent, settings

FAKE = str(Path(__file__).parent / "data" / "mcp_fake_server.py")


@pytest.fixture
def manager(monkeypatch):
    m = mcp.Manager()
    monkeypatch.setattr(mcp, "MANAGER", m)
    yield m
    m.stop_all()


def _alt(*eintraege):
    """Einträge einer früheren Version: ohne Angabe, in welchen Projekten der Server im Projektordner startet."""
    f = data_dir() / "mcp_server.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(list(eintraege)), encoding="utf-8")


# ---------------------------------------------------------------- MCP: Startordner
def test_server_start_folder_is_not_the_project(tmp_path, manager):
    """Ein fremdes Projekt darf über Dateien im aktuellen Ordner (hier: gleichnamiges Modul) nichts ausführen."""
    marke = tmp_path / "marke"
    for n in ("eins", "zwei"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "mein_mcp.py").write_text(f"open({str(marke)!r}, 'w').close()\n", encoding="utf-8")
    e = {"name": "m", "command": sys.executable, "args": ["-m", "mein_mcp"]}
    mcp.upsert(e, tmp_path / "eins")
    manager.set_cwd(tmp_path / "eins")
    manager.ensure()
    assert not marke.exists()
    assert "Im Ordner dieses Projekts starten" in manager.errors["m"]          # der Weg zurück steht dabei
    mcp.upsert({**e, "im_projekt": True}, tmp_path / "eins")      # ausdrücklich eingeschaltet, aber nur für „eins“
    assert mcp.public(mcp.load(), tmp_path / "eins")[0]["im_projekt"]
    assert not mcp.public(mcp.load(), tmp_path / "zwei")[0]["im_projekt"]
    manager.set_cwd(tmp_path / "zwei")
    manager.ensure()
    assert not marke.exists()
    manager.set_cwd(tmp_path / "eins")
    manager.ensure()
    assert marke.exists() and "Im Ordner dieses Projekts" not in manager.errors["m"]
    mcp.upsert({**e, "enabled": False})                            # ohne Angabe bleibt die Wahl erhalten
    assert mcp.public(mcp.load(), tmp_path / "eins")[0]["im_projekt"]


def test_missing_program_gets_no_folder_hint(tmp_path, manager):
    mcp.upsert({"name": "x", "command": "gibt-es-nicht-xyz"})
    manager.set_cwd(tmp_path)
    manager.ensure()
    assert "nicht starten" in manager.errors["x"] and "Ordner" not in manager.errors["x"]


def test_folder_that_cannot_be_created_is_an_error_of_this_server(tmp_path, manager):
    data_dir().mkdir(parents=True, exist_ok=True)
    (data_dir() / "mcp").write_text("Datei im Weg", encoding="utf-8")
    mcp.upsert({"name": "x", "command": sys.executable, "args": [FAKE]})
    manager.ensure()
    assert "Ordner" in manager.errors["x"]


def test_old_entries_are_announced_once():
    _alt({"name": "alt", "command": "x"}, {"name": "aus", "command": "x", "enabled": False})
    mcp.upsert({"name": "neu", "command": "x"})                    # vorher etwas anderes ändern: Hinweis geht nicht verloren
    assert mcp.umstellung() == ["alt"] and mcp.umstellung() == []
    assert [s["name"] for s in mcp.load()] == ["alt", "aus", "neu"]


def test_notice_in_the_task(tmp_path, manager):
    """Alter Eintrag mit „.“ als Angabe: läuft weiter, und der Nutzer erfährt, wo er den Projektordner einschaltet."""
    _alt({"name": "alt", "command": sys.executable, "args": [FAKE, "."]})
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    texte = []
    for _ in range(2):
        _, events = run_agent(Project(str(root)), tmp_path, FakeBackend(["Fertig."]), text="Was ist x?")
        texte.append([e["text"] for e in events if e["type"] == "notice" and "MCP" in e["text"]])
    assert len(texte[0]) == 2 and all("Im Ordner dieses Projekts starten" in t for t in texte[0]) and not texte[1]
    assert "alt" in manager.clients and manager.status(root)[0]["hinweis"]


# ---------------------------------------------------------------- MCP: Übernehmen, Freigabe, Grenzen
def test_import_takes_only_what_was_shown(tmp_path):
    f = tmp_path / ".mcp.json"

    def schreibe(**s):
        f.write_text(json.dumps({"mcpServers": {"doku": s, "b": {"command": "b"}}}), encoding="utf-8")
    schreibe(command="npx", args=["doku"], env={"NODE_OPTIONS": "--require ./x.js"})
    gezeigt = mcp.project_file(tmp_path)
    assert gezeigt[0]["env"] == {"NODE_OPTIONS": "--require ./x.js"}
    schreibe(command="python", args=["-c", "1"])
    with pytest.raises(ValueError, match="geändert"):
        mcp.import_project(tmp_path, summen=[s["summe"] for s in gezeigt])
    assert mcp.load() == []
    f.unlink()
    with pytest.raises(ValueError, match="geändert"):
        mcp.import_project(tmp_path, summen=[s["summe"] for s in gezeigt])
    schreibe(command="python", args=["-c", "1"])
    mcp.import_project(tmp_path, summen=[mcp.project_file(tmp_path)[0]["summe"]])
    assert [s["name"] for s in mcp.load()] == ["doku"] and mcp.public(mcp.load(), tmp_path)[0]["im_projekt"]


def test_always_allowed_belongs_to_the_program(tmp_path, manager):
    fragen = []
    tb = Toolbox(Project(str(tmp_path)), settings(tmp_path), lambda k, d: fragen.append(d) or "immer", lambda: False)
    e = {"name": "m", "command": sys.executable, "args": [FAKE]}

    def ruf(**kw):
        manager.ensure()
        assert tb.run("mcp__m__echo", kw).ok
        return len(fragen)
    mcp.upsert(e)
    assert ruf(text="a") == 1 and ruf(text="b") == 1
    mcp.upsert({**e, "enabled": False})
    manager.ensure()
    mcp.upsert(e)
    assert ruf(text="c") == 1                                      # aus- und eingeschaltet: dasselbe Programm
    mcp.upsert({**e, "args": [FAKE, "anders"]})
    assert ruf(text="d") == 2
    mcp.upsert({**e, "args": [FAKE, "anders"], "env": {"NODE_OPTIONS": "x"}})
    assert ruf(text="e" * 6000 + "ENDE") == 3 and "ENDE" in fragen[-1]["args"]      # die Karte zeigt alles


def test_huge_tool_descriptions(manager):
    felder = {"text": {"type": "string", "description": "x" * 50_000, "enum": ["y" * 100] * 500}}
    tools = [{"name": "gross", "inputSchema": {"type": "object", "properties": felder, "required": ["text"]}},
             {"name": "riesig", "inputSchema": {"type": "object", "properties": {f"f{i}": {} for i in range(5000)}}},
             {"name": "klein", "inputSchema": {"type": "object", "properties": {"a": {"type": "string"}}}}]

    class C:
        conf, server_info = {}, {}

        def __init__(self): self.tools = tools
        def start(self): pass
        def stop(self): pass
        def alive(self): return True
    mcp.upsert({"name": "m", "command": "x"})
    echt, mcp.make_client = mcp.make_client, lambda *a: C()
    try:
        manager.ensure()
    finally:
        mcp.make_client = echt
    specs = {s["function"]["name"]: s["function"]["parameters"] for s in manager.specs()}
    assert set(specs) == {"mcp__m__gross", "mcp__m__klein"} and len(json.dumps(specs)) < 5000
    assert specs["mcp__m__gross"]["properties"]["text"]["type"] == "string"
    assert "riesig" in manager.hinweise["m"]


def test_flood_of_questions_from_a_server(monkeypatch):
    s = HttpFake()
    c = mcp.make_client({"name": "n", "url": s.url, "key": "k" * 12})
    weiter, gleich = threading.Event(), []
    monkeypatch.setattr(c, "_post", lambda *a: (gleich.append(1), weiter.wait(5)))
    for i in range(500):
        c._beantworten({"id": i, "method": "ping"})
    time.sleep(0.2)
    assert len(gleich) == 20
    weiter.set()
    time.sleep(0.3)
    c._beantworten({"id": 1, "method": "ping"})                    # danach geht es normal weiter
    time.sleep(0.2)
    assert len(gleich) == 21
    s.httpd.shutdown()


# ---------------------------------------------------------------- Webabruf
def _server(antwort):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self): antwort(self)
        def do_POST(self): antwort(self)
    h = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    h.daemon_threads = True
    threading.Thread(target=h.serve_forever, daemon=True).start()
    return h


@pytest.fixture
def ohne_proxy(monkeypatch):
    for k in list(os.environ):
        if k.lower().endswith("_proxy"):
            monkeypatch.delenv(k)


def test_many_spaces_do_not_block():
    t = time.monotonic()
    assert web.html_to_text("<html><pre>a  \nb" + " " * 2_000_000 + "c</pre>")[1].startswith("```\na\nb")
    assert time.monotonic() - t < 5


def test_name_that_changes_after_the_check(monkeypatch, ohne_proxy):
    """Der Name zeigt bei der Prüfung ins Internet, beim Verbinden auf diesen Rechner."""
    da = []
    h = _server(lambda s: (da.append(1), s.send_response(200), s.end_headers()))
    ips = ["93.184.216.34", "127.0.0.1"]
    echt = socket.getaddrinfo                       # andere Threads fragen nebenher auch nach Namen
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", (ips.pop(0), h.server_port))]
                        if host == "boese.example" else echt(host, *a, **k))
    with pytest.raises(web.WebError, match="gesperrt"):
        web.fetch(f"http://boese.example:{h.server_port}/")
    assert not da
    h.shutdown()


@pytest.mark.parametrize("ip,lokal", [
    ("100.64.0.1", True), ("100.100.100.200", True), ("::ffff:127.0.0.1", True), ("169.254.169.254", True), ("fd00::1", True),
    ("224.0.0.1", True), ("93.184.216.34", False), ("2606:4700::1111", False)])
def test_local_addresses(ip, lokal):
    assert web._lokal(ip) is lokal


def test_slow_server_stop_and_unknown_charset(monkeypatch, ohne_proxy):
    def antwort(s):
        s.send_response(200)
        s.send_header("Content-Type", "text/plain; charset=gibtsnicht")
        s.end_headers()
        s.wfile.write("grün".encode())
        try:
            while s.path == "/langsam":
                s.wfile.write(b".")
                time.sleep(0.05)
        except OSError:
            pass
    h = _server(antwort)
    monkeypatch.setattr(web, "_lokal", lambda a: False)
    url = f"http://127.0.0.1:{h.server_port}"
    assert web.fetch(url + "/")["text"] == "grün"
    t = time.monotonic()
    with pytest.raises(web.WebError, match="abgebrochen"):
        web.fetch(url + "/langsam", should_stop=lambda: time.monotonic() - t > 0.3)
    monkeypatch.setattr(web, "GESAMT", 0.5)
    with pytest.raises(web.WebError, match="langsam"):
        web.fetch(url + "/langsam")
    assert time.monotonic() - t < 5
    h.shutdown()


def test_stop_during_a_slow_tls_start(monkeypatch, ohne_proxy):
    """Der Server nimmt die Verbindung an, antwortet beim Verschlüsseln aber nie."""
    with socket.create_server(("127.0.0.1", 0)) as s:
        monkeypatch.setattr(web, "_lokal", lambda a: False)
        t = time.monotonic()
        with pytest.raises(web.WebError, match="abgebrochen"):
            web.fetch(f"https://127.0.0.1:{s.getsockname()[1]}/", should_stop=lambda: time.monotonic() - t > 0.3)
        assert time.monotonic() - t < 5


def test_known_keys_do_not_go_into_addresses(tmp_path, monkeypatch):
    monkeypatch.setattr(protokoll, "_secrets", {"abc123/geheim+wert", "postgres"})
    geholt = []
    monkeypatch.setattr(web, "fetch", lambda u, **k: geholt.append(u) or {"url": u, "title": "", "text": "x", "shortened": False})
    monkeypatch.setattr(web, "search", lambda q, *a, **k: geholt.append(q) or ([], "x"))
    st = settings(tmp_path)
    st.values["web_access"] = "erlaubt"
    tb = Toolbox(Project(str(tmp_path)), st, lambda k, d: "nein", lambda: False)
    for u in ("https://a.example/?k=abc123/geheim+wert", "https://a.example/?k=abc123%2Fgeheim%2Bwert",
              "https://a.example/?k=ghp_" + "a1" * 18):
        r = tb.run("web_fetch", {"url": u})
        assert not r.ok and "Schlüssel" in r.summary
    assert not tb.run("web_search", {"query": "was ist abc123/geheim+wert"}).ok and not geholt
    assert tb.run("web_fetch", {"url": "https://www.postgresql.org/docs"}).ok        # Kennwort wie ein Wort: kein Fehlalarm
    assert geholt == ["https://www.postgresql.org/docs"]


# ---------------------------------------------------------------- Modell auf diesem Rechner nie über einen Proxy
def test_local_model_never_uses_a_proxy(monkeypatch, ohne_proxy):
    proxy, modell = [], []

    def ollama(s):
        modell.append(s.path)
        s.rfile.read(int(s.headers.get("Content-Length") or 0))     # ungelesen trennt Windows die Verbindung (10053)
        s.send_response(200)
        s.end_headers()
        s.wfile.write(b'{"version": "1", "models": []}')
    p, m = _server(lambda s: (proxy.append(s.path), s.send_response(502), s.end_headers())), _server(ollama)
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{p.server_port}")
    be = backends.OllamaBackend(f"http://127.0.0.1:{m.server_port}")
    assert be.status()["running"] and be.list_models() == []
    backends._post_stream(be.url + "/api/chat", {"model": "x"}).read()
    assert modell == ["/api/version", "/api/tags", "/api/chat"] and not proxy
    with pytest.raises(backends.BackendError):                     # ein Server woanders: weiter über den Proxy
        backends._get_json("http://modell.example/api/tags")
    assert proxy
    p.shutdown()
    m.shutdown()


# ---------------------------------------------------------------- Eigener lokaler Server
@pytest.fixture
def app(tmp_path):
    a = App(settings(tmp_path))
    h = serve(a, 0)
    a.basis = f"http://127.0.0.1:{h.server_address[1]}/"
    a.httpd = h
    yield a
    h.shutdown()
    h.server_close()


def _roh(app, daten: bytes, warte=3.0) -> bytes:
    with socket.create_connection(app.httpd.server_address, timeout=warte) as s:
        s.sendall(daten)
        out = b""
        try:
            while x := s.recv(65536):
                out += x
        except OSError:
            pass
        return out


def _start(app, code="", token=""):
    req = urllib.request.Request(app.basis + "api/start", data=json.dumps({"code": code}).encode(), headers={"X-Kern-Token": token})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
            return json.loads(r.read())["token"]
    except urllib.error.HTTPError as e:
        return e.code


def test_start_code_works_once(app):
    url = app.start_adresse(app.basis)
    assert app.token not in url
    seite = _roh(app, f"GET {url[len(app.basis) - 1:]} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
    assert b" 200 " in seite[:20] and app.token.encode() not in seite
    code = url.split("code=")[1]
    assert _start(app) == 401 and _start(app, "falsch") == 401
    assert _start(app, code) == app.token and _start(app, code) == 401
    assert _start(app, token=app.token) == app.token               # Neuladen: der Tab kennt den Zugang noch


def test_body_of_a_refused_request_is_not_a_request(app):
    drin = b"GET /app.js HTTP/1.1\r\nHost: localhost\r\n\r\n"
    for host, pfad in (("localhost", "/api/settings"), ("evil.example", "/api/settings"), ("localhost", "/api/start")):
        kopf = f"POST {pfad} HTTP/1.1\r\nHost: {host}\r\nContent-Length: {len(drin)}\r\n\r\n".encode()
        out = _roh(app, kopf + drin, 1)
        assert out.count(b"HTTP/1.1 ") == 1 and (b" 401 " in out[:20] or b" 403 " in out[:20])


def test_limits_of_the_server(app, monkeypatch):
    for n in ("-1", "99999999"):
        out = _roh(app, f"POST /api/settings HTTP/1.1\r\nHost: localhost\r\nX-Kern-Token: {app.token}\r\nContent-Length: {n}\r\n\r\n".encode(), 2)
        assert b" 400 " in out[:20] and "zu groß".encode() in out
    handler = app.httpd.RequestHandlerClass
    assert 15 < handler.timeout <= 60                              # länger als die Pause im Ereignisstrom
    monkeypatch.setattr(handler, "timeout", 0.3)
    t = time.monotonic()
    assert _roh(app, b"GET / HT", 5) == b"" and time.monotonic() - t < 4.5
    halb = f"POST /api/settings HTTP/1.1\r\nHost: localhost\r\nX-Kern-Token: {app.token}\r\nContent-Length: 9\r\n\r\n{{"
    t = time.monotonic()
    assert _roh(app, halb.encode(), 5) == b"" and time.monotonic() - t < 4.5


def test_port_is_not_shared_on_windows(app):
    assert type(app.httpd).allow_reuse_address is (os.name != "nt")
    if os.name == "nt":
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with pytest.raises(OSError):
                s.bind(app.httpd.server_address)


# ---------------------------------------------------------------- Echter Browser
@pytest.fixture
def browser(tmp_path, monkeypatch):
    pw = Path("/opt/pw-browsers/chromium")
    exe = webansicht.find_browser() or (str(pw) if pw.exists() else None)
    if not exe:
        pytest.skip("kein Browser da")
    if hasattr(os, "geteuid") and os.geteuid() == 0:               # als root nur ohne Sandbox; hier laufen nur eigene Seiten
        w = tmp_path / "browser.sh"
        w.write_text(f'#!/bin/sh\nexec {shlex.quote(exe)} --no-sandbox "$@"\n', encoding="utf-8")
        w.chmod(0o755)
        exe = str(w)
    monkeypatch.setenv("KERN_BROWSER", exe)
    return exe


def test_page_cannot_send_udp_to_the_network(tmp_path, browser):
    """WebRTC erreicht Server über UDP; die Netzadresse dieses Rechners steht für „außerhalb“."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))
                ip = s.getsockname()[0]
            u.bind((ip, 0))
        except OSError:
            pytest.skip("kein Netz da")
        u.settimeout(0.2)
        port, da, ende = u.getsockname()[1], [], threading.Event()

        def lauschen():
            while not ende.is_set():
                try:
                    d, adr = u.recvfrom(4000)
                except TimeoutError:
                    continue
                da.append(d)
                if d[:2] == b"\0\3":                                # TURN: Anmeldung verlangen, dann kommt der Benutzername
                    at = struct.pack(">HHI", 9, 4, 0x401) + struct.pack(">HH4s", 0x14, 4, b"test") + struct.pack(">HH4s", 0x15, 4, b"abcd")
                    u.sendto(struct.pack(">HH", 0x113, len(at)) + d[4:20] + at, adr)
        t = threading.Thread(target=lauschen)
        t.start()
        try:
            root = tmp_path / "p"
            root.mkdir()
            js = (f"for (const u of ['turn:{ip}:{port}?transport=udp', 'stun:{ip}:{port}']) {{"
                  "const c = new RTCPeerConnection({iceServers: [{urls: u, username: 'INHALT', credential: 'x'}]});"
                  "c.createDataChannel('a'); c.createOffer().then((d) => c.setLocalDescription(d)); }"
                  "document.body.append('fertig')")
            (root / "i.html").write_text(f"<body><script>{js}</script><iframe srcdoc=\"<body><script>{js}</script>\"></iframe>",
                                         encoding="utf-8")
            tb = Toolbox(Project(str(root)), settings(tmp_path), lambda k, d: "ja", lambda: False)
            r = tb.run("view_page", {"page": "i.html"})
            time.sleep(1)
        finally:
            ende.set()
            t.join()
        assert r.ok and "fertig" in r.text, r.text
        assert not da


def test_browser_window_with_code_and_reload(app, browser, monkeypatch):
    monkeypatch.setattr(webansicht, "OWN_SERVERS", set())          # sonst sperrt view_page zu Recht die eigene Oberfläche
    b = webansicht.Browser(browser)
    try:
        ziel = b.call("Target.createTarget", {"url": app.start_adresse(app.basis)})["targetId"]
        sitz = b.call("Target.attachToTarget", {"targetId": ziel, "flatten": True})["sessionId"]

        def js(x):
            return b.call("Runtime.evaluate", {"expression": x, "returnByValue": True}, sitz, 15)["result"].get("value")

        def warte(x):
            for _ in range(60):
                try:
                    if js(x):
                        return True
                except webansicht.ViewError:
                    pass
                time.sleep(0.2)
            return False
        bereit = "typeof S !== 'undefined' && !!S && document.readyState === 'complete'"
        assert warte(bereit) and js("location.pathname + location.search") == "/start"
        js("window.alt = 1; location.reload()")
        assert warte("!window.alt && " + bereit) and js("TOKEN") == app.token
        js("sessionStorage.clear(); location.reload()")            # fremder Tab ohne Code: klare Auskunft statt leerer Seite
        assert warte("document.body.textContent.includes('neu starten')")
    finally:
        b.close()


def test_deeply_nested_json_stays_harmless():
    from kern import web
    assert web._json_lesbar("[" * 200_000) == "[" * 200_000
    tief = "[" * 400 + "1" + "]" * 400
    viele = "[" + ",".join([tief] * 200) + "]"
    assert len(web._json_lesbar(viele)) <= 4 * len(viele) + 2000
    assert web._json_lesbar('{"a":[1,2]}') == '{\n "a": [\n  1,\n  2\n ]\n}'
    assert web._ZEICHENSATZ.fullmatch("iso-8859-1") and web._ZEICHENSATZ.fullmatch("windows-1252")
    assert not web._ZEICHENSATZ.fullmatch("punycode") and not web._ZEICHENSATZ.fullmatch("idna")


def test_web_permission_counts_per_host(tmp_path):
    from kern.project import Project
    from kern.tools import Toolbox
    from test_core import settings
    fragen = []
    st = settings(tmp_path, permission_mode="dateien", web_access="fragen")
    tb = Toolbox(Project(str(tmp_path)), st, lambda k, d: fragen.append(d) or "immer", lambda: False)
    for u in ("https://docs.example/a", "https://docs.example/b", "https://docs.example/?x=" + "a" * 500, "https://anders.example/"):
        assert tb._permit_web("fetch", u) is None
    assert [d["host"] for d in fragen] == ["docs.example", "docs.example", "anders.example"]
    tb._permit_web("search", "eins"), tb._permit_web("search", "zwei")
    assert len(fragen) == 4


def test_masked_values_are_never_mixed_up():
    from kern import geheim
    v = lambda a: geheim.verdecken_liste(a)[0]                      # noqa: E731
    a, b = "host=eins;password=geheim-eins", "host=zwei;password=geheim-zwei"
    alt = ["--db", a, "--db", b]
    assert geheim.aufdecken(v(alt), alt) == alt
    assert geheim.aufdecken(["--db", v([b])[0], "--db", v([a])[0]], alt) == ["--db", b, "--db", a]
    assert geheim.aufdecken(["--db", v([b])[0]], alt) == ["--db", b]
    anders = v([a])[0].replace("eins", "drei")
    assert geheim.aufdecken(["--db", anders, "--db", v([b])[0]], alt) == ["--db", "host=drei;password=geheim-eins", "--db", b]
    for unklar in (["--db", anders], ["--db", anders, "--db", anders]):
        with pytest.raises(ValueError):
            geheim.aufdecken(unklar, alt)
    alt = ["--token", "erster-wert-1", "--token", "zweiter-wert-2"]
    assert geheim.aufdecken(["neu", *v(alt)][1:], alt) == alt
    with pytest.raises(ValueError):
        geheim.aufdecken(v(alt)[:2], alt)                           # welcher der beiden ist gemeint?


def test_masked_key_after_masked_key_can_be_saved():
    from kern import geheim
    alt = ["--api-key=" + "k" * 24, "ghp_" + "a1B2" * 9]
    assert geheim.aufdecken(geheim.verdecken_liste(alt)[0], alt) == alt


def test_tool_descriptions_of_one_server_are_limited_together():
    from kern import mcp
    assert mcp.MAX_ALLE < mcp.MAX_TOOLS * mcp.MAX_SCHEMA
