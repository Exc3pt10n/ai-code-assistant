"""Anmeldedaten: Speichern, Grenzen der Anfragen, Rückfrage. Das Modell darf das Passwort nie sehen."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kern import geheim, protokoll, zugaenge as z
from kern.project import Project
from kern.tools import Toolbox
from tests.test_core import settings

PW = "abcd EFGH 1234 ijkl MNOP 5678"


class Seite:
    """Nachgestellte Website, merkt sich jede Anfrage."""

    def __init__(self):
        self.anfragen, self.antworten = [], {}
        seite = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _alles(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seite.anfragen.append({"art": self.command, "pfad": self.path, "kopf": dict(self.headers), "body": body})
                code, kopf, text = seite.antworten.get(self.path.split("?")[0], (200, {}, '{"ok": true}'))
                self.send_response(code)
                for k, v in {"Content-Type": "application/json", **kopf}.items():
                    self.send_header(k, v)
                roh = text.encode()
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(roh)
            do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = _alles
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def seite():
    s = Seite()
    yield s
    s.server.shutdown()
    s.server.server_close()


@pytest.fixture(autouse=True)
def _sauber(monkeypatch):
    monkeypatch.setattr(protokoll, "_secrets", set())
    monkeypatch.setattr(z, "_bekannt", set())


def _eintrag(url, **mehr):
    return z.upsert({"name": "blog", "type": "wordpress", "url": url, "user": "anna", "password": PW, **mehr})


def _box(tmp_path, antwort="ja", **werte):
    p = tmp_path / "p"
    p.mkdir(exist_ok=True)
    fragen = []
    s = settings(tmp_path)
    s.values.update(werte)
    box = Toolbox(Project(p), s, lambda art, d: fragen.append((art, d)) or antwort, lambda: False)
    return box, fragen


# ---------------------------------------------------------------- Speichern
def test_passwort_kommt_nie_zur_oberflaeche():
    _eintrag("https://example.com/wp-admin/profile.php")
    p = z.public()
    assert p[0]["url"] == "https://example.com" and p[0]["has_password"] and "1234" not in json.dumps(p)


def test_verschluesselt_und_sonst_gar_nicht(monkeypatch):
    monkeypatch.setattr(geheim, "available", lambda: True)
    monkeypatch.setattr(geheim, "_call", lambda name, d: d[::-1])
    _eintrag("https://example.com")
    assert "1234" not in z._file().read_text(encoding="utf-8") and z.load()[0]["password"] == PW

    def kaputt(name, d):
        raise OSError("geht nicht")
    monkeypatch.setattr(geheim, "_call", kaputt)
    with pytest.raises(ValueError, match="nicht gespeichert"):
        _eintrag("https://example.com", name="zwei")
    assert "1234" not in z._file().read_text(encoding="utf-8")
    assert z.public()[0]["password_ok"] is False
    z.set_enabled("blog", False)                    # auf einem anderen PC: der verschlüsselte Wert bleibt erhalten
    monkeypatch.setattr(geheim, "_call", lambda name, d: d[::-1])
    assert z.load()[0]["password"] == PW


def test_gespeichertes_passwort_nur_fuer_denselben_server_und_benutzer():
    _eintrag("https://example.com")
    assert _eintrag("https://example.com/blog", password="", old_name="blog")["password"] == PW
    for anders in ({"url": "https://boese.example"}, {"user": "bert"}, {"type": "basic"}):
        with pytest.raises(ValueError):
            z.upsert({"name": "blog", "type": "wordpress", "url": "https://example.com", "user": "anna", "password": "", **anders})


@pytest.mark.parametrize("anders", [
    {"url": "http://example.com"}, {"url": "https://a:b@example.com"}, {"url": "ftp://example.com"}, {"name": " "}, {"user": "a:b"},
    {"user": ""}, {"password": ""}, {"password": "a\nb"}, {"type": "x"}, {"type": "kopfzeile", "header": "Host"},
    {"type": "kopfzeile", "header": "X-A: b"}, {"type": "token", "password": "a\r\nX: y"}])
def test_unzulaessige_eingaben(anders):
    with pytest.raises(ValueError):
        _eintrag(**{"url": "https://example.com", **anders})
    assert z.load() == []


def test_unlesbare_datei_wird_nicht_ueberschrieben():
    z._file().parent.mkdir(parents=True, exist_ok=True)
    z._file().write_text("{kaputt", encoding="utf-8")
    with pytest.raises(z.ZugangFehler):
        _eintrag("https://example.com")
    assert z._file().read_text(encoding="utf-8") == "{kaputt" and z.specs({}) == []


# ---------------------------------------------------------------- Adresse
E = {"name": "blog", "url": "https://example.com/blog"}


@pytest.mark.parametrize("path,ziel", [
    ("/wp-json/wp/v2/posts?status=draft&_fields=id,title", "https://example.com/blog/wp-json/wp/v2/posts?status=draft&_fields=id,title"),
    ("wp-json", "https://example.com/blog/wp-json"), ("/blog/wp-json", "https://example.com/blog/wp-json"),
    ("https://example.com/blog/x", "https://example.com/blog/x"), ("", "https://example.com/blog/"),
    ("/suche?q=grün &x[]=1", "https://example.com/blog/suche?q=gr%C3%BCn%20&x[]=1")])
def test_adresse_bleibt_unter_der_eingetragenen(path, ziel):
    assert z.adresse(E, path) == ziel


@pytest.mark.parametrize("path", [
    "https://boese.example/x", "https://example.com/admin", "https://example.com/blogger", "http://example.com/blog/x", "//boese.example/x", "https://example.com:444/x", "https://a@example.com/x", "/../admin",
    "/a/%2e%2e/b", "/a/%252e%252e/b", "/a\\..\\b", "/a\r\nX: y", "/x?_method=DELETE", "/x?a=1&%5fmethod=DELETE", "/x?.method=DELETE",
    "/x?_method[]=DELETE", "/x?%20_method=PUT", "javascript:alert(1)", "file:///etc/passwd"])
def test_andere_adressen_bekommen_die_anmeldung_nicht(path):
    with pytest.raises(z.ZugangFehler):
        z.adresse(E, path)


# ---------------------------------------------------------------- Anfragen
def test_anmeldung_je_art(seite):
    for art, mehr, kopf, wert in (("wordpress", {}, "Authorization", "Basic " + base64.b64encode(f"anna:{PW}".encode()).decode()),
                                  ("token", {}, "Authorization", "Bearer schluessel-123"), ("kopfzeile", {"header": "X-API-Key"}, "X-API-Key", "schluessel-123")):
        e = _eintrag(seite.url, type=art, name=art, **mehr, **({} if art == "wordpress" else {"password": "schluessel-123"}))
        z.anfragen(e, "GET", seite.url + "/x")
        assert {k.lower(): v for k, v in seite.anfragen[-1]["kopf"].items()}[kopf.lower()] == wert


def test_weiterleitung_nimmt_die_anmeldung_nicht_mit(seite):
    fremd = Seite()
    try:
        e = _eintrag(seite.url)
        seite.antworten = {"/weg": (302, {"Location": fremd.url + "/x?token=1"}, ""), "/hier": (301, {"Location": "/da"}, ""), "/kreis": (302, {"Location": "/kreis"}, "")}
        with pytest.raises(z.ZugangFehler, match="leitet weiter"):
            z.anfragen(e, "GET", seite.url + "/weg")
        assert not fremd.anfragen
        assert z.anfragen(e, "GET", seite.url + "/hier")["url"].endswith("/da")
        with pytest.raises(z.ZugangFehler):
            z.anfragen(e, "GET", seite.url + "/kreis")
        with pytest.raises(z.ZugangFehler):                     # ändernde Anfragen nie wiederholen
            z.anfragen(e, "POST", seite.url + "/hier", {"a": 1})
    finally:
        fremd.server.shutdown()
        fremd.server.server_close()


def test_passwort_in_der_antwort_wird_ersetzt(seite):
    e = _eintrag(seite.url)
    basic = base64.b64encode(f"anna:{PW}".encode()).decode()
    seite.antworten["/echo"] = (200, {"Link": PW}, json.dumps({"a": PW, "b": basic, "c": PW.replace(" ", "")}))
    r = z.anfragen(e, "GET", seite.url + "/echo")
    assert json.loads(r["text"]) == {"a": "***", "b": "***", "c": "***"} and r["header"]["Link"] == "***"


def test_wordpress_pruefen(seite):
    e = _eintrag(seite.url)
    weg = "/wp-json/wp/v2/users/me"
    seite.antworten[weg] = (200, {}, '{"id": 1, "name": "Anna", "roles": ["editor"]}')
    assert z.test(e) == "Angemeldet als Anna (editor)"
    seite.antworten[weg] = (401, {}, '{"code": "incorrect_password", "message": "x"}')
    with pytest.raises(z.ZugangFehler, match="Anwendungspasswort"):
        z.test(e)
    seite.antworten[weg] = (401, {}, '{"code": "rest_not_logged_in"}')
    with pytest.raises(z.ZugangFehler, match="Authorization"):
        z.test(e)
    seite.antworten = {weg: (404, {"Content-Type": "text/html"}, "<h1>nix</h1>"), "/": (200, {}, '{"id": 1, "name": "Anna"}')}
    assert z.test(e) == "Angemeldet als Anna"
    assert "rest_route" in z.anfragen(e, "GET", seite.url + weg)["text"]


# ---------------------------------------------------------------- Werkzeug
def test_ohne_anmeldung_kein_werkzeug(tmp_path):
    assert z.specs({}) == []
    _eintrag("https://example.com")
    text = json.dumps(z.specs({}))
    assert "blog" in text and "https://example.com" in text and "1234" not in text
    assert "anna" not in text
    assert "body" not in z.specs({"work_mode": "chat"})[0]["function"]["parameters"]["properties"]
    assert z.specs({"web_access": "aus"}) == []
    z.set_enabled("blog", False)
    assert z.specs({}) == []


def test_abrufen_einmal_erlaubt_aendern_fragt_immer(seite, tmp_path):
    _eintrag(seite.url)
    box, fragen = _box(tmp_path, "immer")
    assert box.run("login_request", {"path": "/wp-json/a"}).ok and box.run("login_request", {"path": "/wp-json/b"}).ok
    assert len(fragen) == 1 and fragen[0][1]["immer"]
    for _ in range(2):
        r = box.run("login_request", {"path": "/a", "method": "post", "body": {"title": "Grüße"}})
        assert r.ok, r.text
    assert len(fragen) == 3 and not fragen[-1][1]["immer"] and "Grüße" in fragen[-1][1]["body"]
    assert json.loads(seite.anfragen[-1]["body"]) == {"title": "Grüße"}
    assert "1234" not in repr(fragen)
    _eintrag(seite.url + "/anders")                 # andere Adresse: neu fragen
    box.run("login_request", {"path": "/wp-json/a"})
    assert len(fragen) == 4


def test_nein_nur_lesen_und_ohne_zuschauer_sendet_nichts(seite, tmp_path):
    _eintrag(seite.url)
    assert not _box(tmp_path, "nein")[0].run("login_request", {"path": "/a"}).ok
    lesen, fragen = _box(tmp_path, work_mode="chat")
    assert not lesen.run("login_request", {"path": "/a", "method": "DELETE"}).ok and not fragen
    allein, fragen = _box(tmp_path, unattended=True)
    assert not allein.run("login_request", {"path": "/a"}).ok and not fragen
    for falsch in ({"path": "/a", "method": "TRACE"}, {"path": "/a", "body": {"x": 1}}, {"path": "https://boese.example"},
                   {"path": "/a?p=" + PW.replace(" ", "%20")}, {"path": "/a", "method": "POST", "body": {"x": PW}}):
        box, fragen = _box(tmp_path)
        assert not box.run("login_request", falsch).ok and not fragen
    assert not seite.anfragen


def test_fehler_des_servers_kommt_beim_modell_an(seite, tmp_path):
    _eintrag(seite.url)
    seite.antworten["/a"] = (403, {}, '{"code": "rest_forbidden"}')
    r = _box(tmp_path)[0].run("login_request", {"path": "/a"})
    assert not r.ok and "rest_forbidden" in r.text and "HTTP 403" in r.text


def test_eigene_oberflaeche_ist_gesperrt(seite, tmp_path, monkeypatch):
    from kern import webansicht
    monkeypatch.setattr(webansicht, "own_ports", lambda: {seite.server.server_port})
    _eintrag(seite.url)
    assert not _box(tmp_path)[0].run("login_request", {"path": "/a"}).ok and not seite.anfragen


def test_ausgabe_eines_befehls_verraet_das_passwort_nicht(tmp_path):
    _eintrag("https://example.com")
    box, _ = _box(tmp_path)
    assert "1234" not in box._hide_token(z._file().read_text(encoding="utf-8") + PW)
    z.upsert({"name": "zwei", "type": "basic", "url": "https://b.example", "user": "u", "password": "wordpress"})
    assert box._hide_token("wordpress ist kein Geheimnis") == "wordpress ist kein Geheimnis"


# ---------------------------------------------------------------- Ganze App
@pytest.fixture
def app(tmp_path):
    from kern.server import App
    from tests.test_core import FakeBackend
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.py").write_text("x = 1\n", encoding="utf-8")
    a = App(settings(tmp_path, permission_mode="alles", selftest=False, rule_review=False, num_ctx=32768))
    a.project = Project(str(tmp_path / "p"))
    a.project.refresh()
    a.backend = FakeBackend([])
    a.backend.status = lambda: {"running": False}
    a.agent = a._make_agent(a.project)
    return a


def test_auftrag_auf_der_website_draengt_nicht_auf_code(app, seite):
    """Gesehen 29.12.2026: Nach dem Entwurf im Blog verlangte die App „You did not write any code“, und das Modell änderte das Projekt."""
    _eintrag(seite.url)
    app.agent.toolbox.ask = lambda art, d: "ja"
    app.backend.script[:] = [("login_request", {"path": "/wp-json/wp/v2/posts", "method": "POST", "body": {"title": "Neu", "status": "draft"}}),
                             "Der Entwurf steht im Blog.", ("write_file", {"path": "neu.py", "content": "x"}), "Fertig."]
    app.agent.run_turn("Schreib einen Entwurf in mein Blog")
    assert seite.anfragen and not (app.project.root / "neu.py").exists()
    assert "1234" not in json.dumps(app.bus.log, ensure_ascii=False) + json.dumps(app.agent.history, ensure_ascii=False)


def test_einstellungen_ueber_den_server(app, seite):
    import urllib.error
    import urllib.request

    from kern.server import serve
    srv = serve(app, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def ruf(pfad, daten=None):
        r = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{pfad}", headers={"X-Kern-Token": app.token, "Content-Type": "application/json"},
                                   data=None if daten is None else json.dumps(daten).encode())
        try:
            with urllib.request.urlopen(r, timeout=20) as a:
                return a.read().decode()
        except urllib.error.HTTPError as e:
            return e.read().decode()
    try:
        eintrag = {"name": "api", "type": "basic", "url": seite.url, "user": "anna", "password": PW}
        r = json.loads(ruf("/api/logins/save", eintrag))
        assert r["works"] and r["name"] == "api"
        assert json.loads(ruf("/api/logins/test", {"name": "api"}))["works"]
        ruf("/api/logins/enable", {"name": "api", "enabled": False})
        liste = ruf("/api/logins")
        assert json.loads(liste)["logins"][0]["enabled"] is False and "1234" not in liste
        assert "Benutzer" in ruf("/api/logins/save", {**eintrag, "user": ""})
        ruf("/api/logins/remove", {"name": "api"})
        assert json.loads(ruf("/api/logins"))["logins"] == []
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- Verdecken in jeder Schreibweise
@pytest.mark.parametrize("art, eingetragen, zurueck", [
    ("token", "Bearer tok_1234567890abcdef", "tok_1234567890abcdef"), ("kopfzeile", "Token tok_1234567890abcdef", "tok_1234567890abcdef"),
    ("token", "Basic " + base64.b64encode(b"anna:Geheim1234").decode(), "Geheim1234")])
def test_schluessel_ohne_sein_schema_wird_verdeckt(seite, art, eingetragen, zurueck):
    seite.antworten["/x"] = (200, {}, json.dumps({"token": zurueck}))
    e = _eintrag(seite.url, type=art, password=eingetragen, header="X-Key" if art == "kopfzeile" else "")
    assert zurueck not in z.anfragen(e, "GET", seite.url + "/x")["text"]
    assert zurueck not in z.verbergen(f"a {zurueck} b") and zurueck not in protokoll.redact(f"a {zurueck} b")


@pytest.mark.parametrize("art, geschrieben", [
    ("application/json", r'{"log": "{\"pw\": \"Geheim12\\/ab&9<z\"}"}'), ("text/plain", r'{"pw": "Geheim12\/ab&9<z"}'),
    ("application/json", '{"rendered": "Geheim12/ab&amp;9&lt;z"}'), ("application/xml", "<a>Geheim12/ab&#38;9&#x3C;z</a>"),
    ("text/html", "<p>Geheim12/ab&9<z</p>"), ("text/plain", r'{"pw": "Geheim12/ab\u00269\u003Cz"}'), ("text/plain", "?k=Geheim12%2fab%269%3cz")])
def test_andere_schreibweisen_werden_verdeckt(seite, art, geschrieben):
    seite.antworten["/x"] = (200, {"Content-Type": art}, geschrieben)
    e = _eintrag(seite.url, type="basic", password="Geheim12/ab&9<z")
    text = z.anfragen(e, "GET", seite.url + "/x")["text"]
    assert "Geheim12" not in text and "***" in text


def test_halbes_passwort_an_der_groessengrenze(seite, monkeypatch):
    from kern import web
    monkeypatch.setattr(web, "MAX_BYTES", 500)
    seite.antworten["/x"] = (200, {"Content-Type": "text/plain"}, "x" * 490 + "Geheim1234")
    e = _eintrag(seite.url, type="basic", password="Geheim1234567")
    assert "Geheim" not in z.anfragen(e, "GET", seite.url + "/x")["text"]


# ---------------------------------------------------------------- Weiterleitungen und Dauerfreigabe
@pytest.mark.parametrize("ziel", ["/kunde-b/x", "/kunde-a/x?_method=DELETE", "/kunde-a/admin.php?action=delete&id=1"])
def test_weiterleitung_bleibt_in_den_grenzen(seite, ziel):
    seite.antworten["/kunde-a/los"] = (302, {"Location": ziel}, "")
    e = _eintrag(seite.url + "/kunde-a", type="basic")
    with pytest.raises(z.ZugangFehler):
        z.anfragen(e, "GET", seite.url + "/kunde-a/los")
    assert [a["pfad"] for a in seite.anfragen] == ["/kunde-a/los"]


def test_passwort_in_der_weiterleitung(seite):
    e = _eintrag(seite.url, type="basic", password="Geheim1234")
    seite.antworten["/a"] = (302, {"Location": "https://anna:Geheim1234@neu.example/Geheim1234"}, "")
    seite.antworten["/b"] = (302, {"Location": "/s?key=Geheim1234"}, "")
    with pytest.raises(z.ZugangFehler) as f:
        z.anfragen(e, "GET", seite.url + "/a")
    assert "Geheim1234" not in str(f.value) and "neu.example" in str(f.value)
    assert "Geheim1234" not in z.anfragen(e, "GET", seite.url + "/b")["url"]


def test_immer_erlauben_gilt_nur_fuer_den_pfad_und_nie_fuer_heikles(seite, tmp_path):
    _eintrag(seite.url, type="basic")
    box, fragen = _box(tmp_path, "immer")
    for pfad in ("/lesen", "/lesen?seite=2", "/anderes"):
        assert box.run("login_request", {"path": pfad}).ok
    assert len(fragen) == 2
    for pfad in ("/admin.php?action=delete&id=7", "/api/chat.delete?ts=1", "/x?X-HTTP-Method-Override=DELETE", "/api/deleteUser/7", "/x?do=reset"):
        for _ in range(2):
            fragen.clear()
            box.run("login_request", {"path": pfad})
            assert len(fragen) == 1 and not fragen[0][1]["immer"] and fragen[0][1]["heikel"], pfad


def test_immer_erlauben_bei_wordpress_gilt_fuer_die_schnittstelle(seite, tmp_path):
    _eintrag(seite.url)
    box, fragen = _box(tmp_path, "immer")
    for pfad in ("/wp-json/wp/v2/posts", "/wp-json/wp/v2/pages/3", "/?rest_route=/wp/v2/pages", "/wp-json/wp/v2/posts?search=delete"):
        box.run("login_request", {"path": pfad})
    assert len(fragen) == 1
    box.run("login_request", {"path": "/wp-admin/plugins.php"})
    assert len(fragen) == 2


def test_http_nur_auf_dem_eigenen_rechner_auch_wenn_es_so_gespeichert_ist():
    e = {"name": "a", "type": "basic", "url": "http://example.com", "user": "u", "password": "Geheim1234", "header": "", "enabled": True}
    with pytest.raises(z.ZugangFehler, match="https"):
        z.anfragen(e, "GET", "http://example.com/x")


def test_tief_verschachtelter_inhalt():
    with pytest.raises(z.ZugangFehler):
        z.koerper("[" * 200000 + "]" * 200000)
