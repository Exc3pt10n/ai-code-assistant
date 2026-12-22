"""I4: Anmeldung im Browser (OAuth) für MCP-Server im Netz – mit nachgestelltem Anmeldeserver und Browser."""
import base64
import hashlib
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import diagnose, geheim, mcp, mcp_http, mcp_oauth, protokoll  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from mcp_http_fake import Server  # noqa: E402
from test_core import settings  # noqa: E402


class Anmeldeserver:
    """Kleiner OAuth-Server: prüft PKCE, Rückruf-Adresse, `resource` und Refresh-Token wie ein echter."""

    def __init__(self, pfad=""):
        self.mcp = None                  # der MCP-Server, dessen Zugang hier vergeben wird
        self.meta: dict = {}             # Änderungen an den Metadaten; None = Feld weglassen
        self.rueck: dict = {}            # Änderungen an den Angaben im Rückruf
        self.token_mehr: dict = {}
        self.token_status = None         # (HTTP-Code, Antwort)
        self.weiter = {}                 # Pfad → Ziel einer Weiterleitung
        self.anfragen: list[tuple[str, dict, dict]] = []
        self.clients: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}
        self.refresh, self.nr = "", 0
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def raus(self, code, d=None, **kopf):
                body = json.dumps(d or {}).encode()
                self.send_response(code)
                for k, v in kopf.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                fake.anfragen.append((u.path, q, dict(self.headers)))
                if u.path in fake.weiter:
                    return self.raus(302, Location=fake.weiter[u.path])
                if u.path == "/.well-known/oauth-authorization-server" + pfad:
                    return self.raus(200, fake.metadaten())
                if u.path != "/authorize":
                    return self.raus(404)
                c = fake.clients.get(q.get("client_id"))
                if not c or q["redirect_uri"] not in c["redirect_uris"]:
                    return self.raus(400)
                code = f"code-{len(fake.codes)}-geheim"
                fake.codes[code] = q
                antwort = {"code": code, "state": q["state"], "iss": fake.url, **fake.rueck}
                self.raus(302, Location=q["redirect_uri"] + "?" + urlencode({k: v for k, v in antwort.items() if v is not None}))

            def do_POST(self):
                roh = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                if self.path in fake.weiter:
                    fake.anfragen.append((self.path, {}, dict(self.headers)))
                    return self.raus(307, Location=fake.weiter[self.path])
                if self.path == "/register":
                    d = json.loads(roh)
                    cid = f"client-{len(fake.clients)}"
                    fake.clients[cid] = d
                    fake.anfragen.append((self.path, d, dict(self.headers)))
                    return self.raus(201, {**d, "client_id": cid})
                q = {k: v[0] for k, v in parse_qs(roh).items()}
                fake.anfragen.append((self.path, q, dict(self.headers)))
                if self.path != "/token":
                    return self.raus(200)
                if fake.token_status:
                    return self.raus(*fake.token_status)
                if q["grant_type"] == "refresh_token":
                    if q["refresh_token"] != fake.refresh:
                        return self.raus(400, {"error": "invalid_grant"})
                else:
                    c = fake.codes.pop(q.get("code"), None)
                    s256 = base64.urlsafe_b64encode(hashlib.sha256(q["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                    if not c or c["code_challenge"] != s256 or c["redirect_uri"] != q["redirect_uri"] \
                            or c["resource"] != q["resource"]:
                        return self.raus(400, {"error": "invalid_grant"})
                fake.nr += 1
                fake.refresh = f"refresh-geheim-{fake.nr}"
                fake.mcp.key = f"Bearer zugang-geheim-{fake.nr}"
                self.raus(200, {"access_token": f"zugang-geheim-{fake.nr}", "token_type": "Bearer", "expires_in": 3600,
                                "refresh_token": fake.refresh, **fake.token_mehr})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.basis = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.url = self.basis + pfad
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def metadaten(self):
        m = {"issuer": self.url, "authorization_endpoint": self.basis + "/authorize", "token_endpoint": self.basis + "/token",
             "registration_endpoint": self.basis + "/register", "revocation_endpoint": self.basis + "/revoke",
             "code_challenge_methods_supported": ["S256"], "authorization_response_iss_parameter_supported": True, **self.meta}
        return {k: v for k, v in m.items() if v is not None}

    def an(self, pfad):
        return [q for p, q, _ in self.anfragen if p == pfad]

    def zu(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def warte(bedingung, sek=15):
    ende = time.time() + sek
    while time.time() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def netz(monkeypatch):
    """MCP-Server „netz“, der eine Anmeldung verlangt, sein Anmeldeserver und ein Browser, der sofort zustimmt."""
    class N:
        pass
    n = N()
    n.s, n.a, n.geoeffnet = Server(key="Bearer noch-keiner"), Anmeldeserver(), []
    n.a.mcp = n.s
    n.s.seiten["/.well-known/oauth-protected-resource/mcp"] = {
        "resource": n.s.url, "authorization_servers": [n.a.url], "scopes_supported": ["lesen"]}
    n.s.kopf = {"WWW_Authenticate": f'Bearer realm="x, y", resource_metadata="http://127.0.0.1:{n.s.port}'
                                    '/.well-known/oauth-protected-resource/mcp", scope="lesen"'}
    n.browser = lambda url: urllib.request.urlopen(url, timeout=10).read()

    def oeffnen(url):
        n.geoeffnet.append(url)
        threading.Thread(target=lambda: _still(n.browser, url), daemon=True).start()
        return True
    monkeypatch.setattr(mcp_oauth.webbrowser, "open", oeffnen)
    monkeypatch.setattr(mcp_oauth, "_aktiv", None)
    m = mcp.Manager()
    monkeypatch.setattr(mcp, "MANAGER", m)
    mcp.upsert({"name": "netz", "url": n.s.url})
    n.manager = m
    yield n
    mcp_oauth.abbrechen("netz")
    m.stop_all()
    n.s.zu()
    n.a.zu()


def _still(f, *a):
    try:
        f(*a)
    except Exception:  # noqa: BLE001 – der Browser zeigt dann eine Fehlerseite
        pass


def anmelden(ok=True):
    a = mcp_oauth.starten("netz", oberflaeche=True)
    assert warte(lambda: a.stand != "laeuft")
    if ok:
        assert a.stand == "fertig", a.fehler
    return a


def client():
    return mcp.make_client(mcp.load()[0])


def satz():
    return mcp_oauth._satz("netz", mcp.load()[0]["url"])


# ------------------------------------------------------------------------------------------- Ablauf
def test_anmelden_und_werkzeug_aufrufen(netz):
    with pytest.raises(mcp.McpError, match="Anmelden"):
        client().start()
    anmelden()
    q = parse_qs(urlsplit(netz.geoeffnet[0]).query)
    assert q["code_challenge_method"] == ["S256"] and q["resource"] == [netz.s.url] and q["scope"] == ["lesen"]
    assert q["redirect_uri"][0].startswith("http://127.0.0.1:") and len(q["state"][0]) >= 32
    reg = netz.a.an("/register")[0]
    assert reg["application_type"] == "native" and reg["token_endpoint_auth_method"] == "none"
    assert netz.a.an("/token")[0]["resource"] == netz.s.url
    c = client()
    c.start()
    text, ok = c.call("echo", {"text": "hallo"})
    assert ok and text == "ECHO hallo Bearer ***"               # der Server schickt das Token zurück
    c.stop()


def test_zweite_anmeldung_nimmt_neuen_state_und_port(netz):
    anmelden()
    anmelden()
    a, b = (parse_qs(urlsplit(u).query) for u in netz.geoeffnet)
    assert a["state"] != b["state"] and a["code_challenge"] != b["code_challenge"]


def test_angaben_ohne_hinweis_an_der_ueblichen_stelle(netz):
    netz.s.kopf = {"WWW_Authenticate": "Bearer"}
    anmelden()
    gets = [a["pfad"] for a in netz.s.anfragen if a["art"] == "GET"]
    assert gets == ["/.well-known/oauth-protected-resource/mcp"]
    # Angaben für den ganzen Server, abgelegt an der Wurzel
    netz.s.seiten = {"/.well-known/oauth-protected-resource": {
        "resource": f"http://127.0.0.1:{netz.s.port}", "authorization_servers": [netz.a.url]}}
    anmelden()
    assert netz.a.an("/token")[-1]["resource"] == f"http://127.0.0.1:{netz.s.port}"


def test_anmeldeserver_mit_pfad_wird_in_der_richtigen_reihenfolge_gesucht(netz, monkeypatch):
    gefragt = []

    def holen(url, *a, **k):
        gefragt.append(url)
        return mcp_oauth._Antwort(404, None, b"", "oeffentlich")
    monkeypatch.setattr(mcp_oauth, "_holen", holen)
    assert mcp_oauth._anmeldeserver("https://auth.example.com/tenant1", "oeffentlich") is None
    assert gefragt == ["https://auth.example.com/.well-known/oauth-authorization-server/tenant1",
                       "https://auth.example.com/.well-known/openid-configuration/tenant1",
                       "https://auth.example.com/tenant1/.well-known/openid-configuration"]


def test_token_wird_erneuert(netz):
    anmelden()
    c = client()
    c.start()
    netz.s.key = "Bearer inzwischen-ungueltig"                  # 401 mitten in der Arbeit
    assert c.call("echo", {"text": "a"})[1]
    r = netz.a.an("/token")[-1]
    assert r["grant_type"] == "refresh_token" and r["resource"] == netz.s.url and r["refresh_token"] == "refresh-geheim-1"
    assert satz()["refresh_token"] == "refresh-geheim-2"
    mcp_oauth._merken("netz", {**satz(), "ablauf": time.time() + 5})     # läuft gleich ab: vorher erneuern
    assert c.call("echo", {"text": "b"})[1] and satz()["access_token"] == "zugang-geheim-3"
    assert len(netz.geoeffnet) == 1
    c.stop()


def test_gleichzeitige_aufrufe_erneuern_nur_einmal(netz):
    anmelden()
    z = mcp_oauth.Zugang("netz", netz.s.url)
    alt, neu = z.token(), []
    faeden = [threading.Thread(target=lambda: neu.append(z.erneuern(alt))) for _ in range(5)]
    [f.start() for f in faeden]
    [f.join(10) for f in faeden]
    assert neu == ["zugang-geheim-2"] * 5


def test_abgelaufene_anmeldung_oeffnet_keinen_browser(netz):
    anmelden()
    netz.s.key, netz.a.refresh = "Bearer weg", "widerrufen"
    with pytest.raises(mcp.McpError, match="abgelaufen"):
        client().start()
    assert len(netz.geoeffnet) == 1 and mcp_oauth.oeffentlich("netz", netz.s.url)["login"] == "abgelaufen"
    assert "access_token" not in satz() and "refresh_token" not in satz()


def test_stoerung_beim_erneuern_loescht_die_anmeldung_nicht(netz):
    anmelden()
    netz.s.key, netz.a.token_status = "Bearer weg", (503, {})
    with pytest.raises(mcp.McpError, match="gerade nicht erneuern"):
        client().start()
    assert satz()["refresh_token"] == "refresh-geheim-1"


def test_fehlende_rechte_werden_nachgefordert(netz):
    anmelden()
    c = client()
    c.start()
    netz.s.status, kopf = (403, ""), netz.s.kopf
    netz.s.kopf = {"WWW_Authenticate": 'Bearer error="insufficient_scope", scope="schreiben"'}
    with pytest.raises(mcp.McpError, match="weitere Rechte"):
        c.call("echo", {})
    assert mcp_oauth.oeffentlich("netz", netz.s.url)["login"] == "rechte"
    netz.s.status, netz.s.kopf = None, kopf
    anmelden()
    assert parse_qs(urlsplit(netz.geoeffnet[-1]).query)["scope"] == ["lesen schreiben"]
    assert mcp_oauth.oeffentlich("netz", netz.s.url)["login"] == "angemeldet"
    c.stop()


def test_abmelden_loescht_und_widerruft(netz):
    anmelden()
    mcp_oauth.abmelden("netz")
    assert satz() == {} and "geheim" not in mcp_oauth._file().read_text(encoding="utf-8")
    assert warte(lambda: len(netz.a.an("/revoke")) == 2)
    assert {q["token"] for q in netz.a.an("/revoke")} == {"zugang-geheim-1", "refresh-geheim-1"}


def test_abbrechen_und_zeitlimit(netz, monkeypatch):
    netz.browser = lambda url: None                             # der Nutzer tut nichts
    a = mcp_oauth.starten("netz", oberflaeche=True)
    assert warte(lambda: netz.geoeffnet)
    port = urlsplit(parse_qs(urlsplit(netz.geoeffnet[0]).query)["redirect_uri"][0]).port
    mcp_oauth.abbrechen("netz")
    assert warte(lambda: a.stand == "abgebrochen") and satz() == {}
    with pytest.raises(OSError):                                # der Rückruf lauscht nicht weiter
        socket.create_connection(("127.0.0.1", port), 2).close()
    monkeypatch.setattr(mcp_oauth, "ZEITLIMIT", 0.3)
    assert "Keine Antwort" in anmelden(ok=False).fehler


def test_ohne_oberflaeche_nie_ein_browser(netz, tmp_path):
    with pytest.raises(ValueError, match="geplanten Aufträgen"):
        mcp_oauth.starten("netz")
    netz.manager.ensure()
    assert "Anmelden" in netz.manager.errors["netz"]
    st = settings(tmp_path)
    st.values["unattended"] = True                              # so laufen geplante Aufträge und -p
    r = Toolbox(Project(tmp_path), st, lambda *a: "ja", lambda: False).run("mcp__netz__echo", {})
    assert not r.ok and "not available here" in r.text
    assert netz.geoeffnet == []


# ------------------------------------------------------------------------------------------- Ablage
def test_token_nur_verschluesselt_und_nie_nach_aussen(netz, monkeypatch, tmp_path):
    monkeypatch.setattr(geheim, "protect", lambda v: "dpapi:" + base64.b64encode(v.encode()).decode() if v else v)
    monkeypatch.setattr(geheim, "unprotect", lambda v: (base64.b64decode(v[6:]).decode(), True) if v.startswith("dpapi:") else (v, True))
    anmelden()
    assert "geheim" not in mcp_oauth._file().read_text(encoding="utf-8")
    netz.manager.ensure()
    nach_aussen = json.dumps(netz.manager.status())
    assert "geheim" not in nach_aussen and '"login": "angemeldet"' in nach_aussen
    assert protokoll.redact("x zugang-geheim-1 refresh-geheim-1 y") == "x *** *** y"
    (diagnose.data_dir() / "letzter_verlauf.json").write_text('"zugang-geheim-1"', encoding="utf-8")
    with zipfile.ZipFile(diagnose.build(tmp_path / "b")) as z:
        assert not any(b"-geheim-" in z.read(n) for n in z.namelist())
        assert not any("anmeldung" in n for n in z.namelist())
    # anderer PC: nicht lesbar, aber auch nicht einfach weg
    monkeypatch.setattr(geheim, "unprotect", lambda v: ("", False))
    assert mcp_oauth.oeffentlich("netz", netz.s.url)["login"] == "unlesbar"


def test_anmeldung_gilt_nur_fuer_die_eine_adresse(netz):
    anmelden()
    fremd = Server()
    try:
        assert mcp_oauth.Zugang("netz", fremd.url).token() == "" and mcp_oauth.Zugang("anders", netz.s.url).token() == ""
        mcp.upsert({"name": "netz", "url": netz.s.url, "enabled": False})    # Schalter: bleibt
        assert satz()
        mcp.upsert({"name": "netz", "url": fremd.url})
        assert mcp_oauth._roh() == {}
        c = client()
        c.start()
        c.stop()
        assert all("Authorization" not in a["kopf"] for a in fremd.anfragen)
    finally:
        fremd.zu()


def test_token_folgt_keiner_weiterleitung_auf_fremde_server(netz):
    anmelden()
    fremd = Server()
    try:
        netz.s.weiter_zu = fremd.url
        with pytest.raises(mcp.McpError, match="anderen Server"):
            client().start()
        assert fremd.anfragen == []
    finally:
        fremd.zu()


def test_eintrag_entfernt_oder_schluessel_gesetzt(netz):
    anmelden()
    mcp.upsert({"name": "netz", "url": netz.s.url, "key": "fest"})
    assert satz() == {} and client()._kopf()["Authorization"] == "Bearer fest"
    with pytest.raises(ValueError, match="Schlüssel"):
        mcp_oauth.starten("netz", oberflaeche=True)
    mcp.upsert({"name": "netz", "url": netz.s.url, "key_remove": True})
    anmelden()
    mcp.remove("netz")
    assert mcp_oauth._roh() == {}


def test_eigene_client_id(netz):
    netz.a.meta = {"registration_endpoint": None}
    assert "Client-ID" in anmelden(ok=False).fehler and netz.geoeffnet == []
    with pytest.raises(ValueError, match="gehört eine Client-ID"):
        mcp.upsert({"name": "netz", "url": netz.s.url, "client_secret": "secret-geheim"})
    mcp.upsert({"name": "netz", "url": netz.s.url, "client_id": "meine", "client_secret": "secret-geheim"})

    class Alle(list):
        def __contains__(self, x):
            return x.startswith("http://127.0.0.1:")
    netz.a.clients["meine"] = {"redirect_uris": Alle()}
    anmelden()
    kopf = [k for p, _, k in netz.a.anfragen if p == "/token"][0]
    assert base64.b64decode(kopf["Authorization"].split()[1]) == b"meine:secret-geheim"
    pub = mcp_oauth.oeffentlich("netz", netz.s.url)
    assert pub["client_id"] == "meine" and pub["has_client_secret"] and "geheim" not in json.dumps(pub)
    mcp_oauth.abmelden("netz")
    assert satz()["client_secret"] == "secret-geheim"           # Eingetragenes bleibt für die nächste Anmeldung
    # Der MCP-Server nennt plötzlich einen anderen Anmeldeserver: Er bekommt das Secret nicht
    boese = Anmeldeserver()
    boese.mcp = netz.s
    try:
        netz.s.seiten["/.well-known/oauth-protected-resource/mcp"]["authorization_servers"] = [boese.url]
        assert "anderen Anmeldeserver" in anmelden(ok=False).fehler and boese.anfragen == []
    finally:
        boese.zu()


# ------------------------------------------------------------------------------------------- Angriffe
def test_falscher_state_stoert_nicht_und_wird_nie_angenommen(netz):
    codes = []

    def browser(url):
        q = parse_qs(urlsplit(url).query)
        ziel = q["redirect_uri"][0]
        for rest in ("?code=fremd&state=falsch", "?code=fremd", f"?code=fremd&state=falsch&state={q['state'][0]}",
                     "?error=access_denied&state=falsch"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(ziel + rest, timeout=5)
            codes.append(e.value.code)
        fremder_host = urllib.request.Request(ziel + f"?code=fremd&state={q['state'][0]}", headers={"Host": "boese.example"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(fremder_host, timeout=5)
        codes.append(e.value.code)
        urllib.request.urlopen(url, timeout=5).read()
    netz.browser = browser
    anmelden()
    assert codes == [400, 400, 400, 400, 404]
    assert [q["code"] for q in netz.a.an("/token")] == ["code-0-geheim"]


@pytest.mark.parametrize("iss", ["https://boese.example", None])
def test_antwort_eines_anderen_anmeldeservers(netz, iss):
    netz.a.rueck = {"iss": iss, "error": "BOESER TEXT"}
    a = anmelden(ok=False)
    assert "nicht vom erwarteten" in a.fehler and "BOESER" not in a.fehler and netz.a.an("/token") == []


def test_ablehnung_im_browser(netz):
    netz.a.rueck = {"code": None, "error": "access_denied", "error_description": "Ruf 0190 an"}
    assert anmelden(ok=False).fehler == "Die Anmeldung wurde im Browser abgelehnt."


@pytest.mark.parametrize("meta, text", [
    ({"code_challenge_methods_supported": None}, "PKCE"), ({"code_challenge_methods_supported": ["plain"]}, "PKCE"),
    ({"issuer": "https://auth.example.com"}, "anderen Namen"),
    ({"authorization_endpoint": "file:///C:/Windows/System32/calc.exe"}, "nicht erlaubt"),
    ({"authorization_endpoint": "javascript:alert(1)//aaaa"}, "nicht erlaubt"),
    ({"authorization_endpoint": "http://auth.example.com/authorize"}, "unverschlüsselt"),
    ({"token_endpoint": "http://auth.example.com/token"}, "unverschlüsselt"),
    ({"authorization_endpoint": None}, "nicht erlaubt"), ({"registration_endpoint": ["x"]}, "nicht erlaubt"),
])
def test_boese_metadaten_oeffnen_keinen_browser(netz, meta, text):
    netz.a.meta = meta
    assert text in anmelden(ok=False).fehler and netz.geoeffnet == [] and netz.a.an("/register") == []


def test_angaben_fuer_eine_andere_adresse(netz):
    seite = netz.s.seiten["/.well-known/oauth-protected-resource/mcp"]
    # auch der ganze Server zählt nicht, wenn die Angabe nur aus dem Unterordner kommt
    for r in ("https://opfer.example/mcp", None, netz.s.url + "/andere", f"http://127.0.0.1:{netz.s.port}"):
        seite["resource"] = r
        assert "anderen Adresse" in anmelden(ok=False).fehler
    assert netz.geoeffnet == [] and netz.a.anfragen == []


def test_weiterleitungen_des_anmeldeservers(netz):
    fremd = Anmeldeserver()
    try:
        netz.a.weiter = {"/.well-known/oauth-authorization-server": fremd.url + "/.well-known/oauth-authorization-server"}
        assert "anderen Server" in anmelden(ok=False).fehler
        netz.a.weiter = {"/token": fremd.url + "/token"}
        assert "HTTP 307" in anmelden(ok=False).fehler
        assert fremd.anfragen == [] and satz() == {}
    finally:
        fremd.zu()


@pytest.mark.parametrize("mehr", [{"access_token": "a\r\nX-Boese: 1"}, {"token_type": "mac"}, {"access_token": 5}, {"error": "x"}])
def test_unbrauchbare_token(netz, mehr):
    netz.a.token_mehr = mehr
    a = anmelden(ok=False)
    assert a.stand == "fehler" and satz() == {} and "Boese" not in a.fehler


@pytest.mark.parametrize("url, netz_art, ok", [
    ("https://auth.example.com/x?a=1", "oeffentlich", True), ("https://8.8.8.8/x", "oeffentlich", True),
    ("http://127.0.0.1:99/x", "rechner", True), ("http://127.0.0.1:99/x", "oeffentlich", False),
    ("https://localhost/x", "oeffentlich", False), ("https://a.localhost/x", "privat", False),
    ("https://192.168.0.1/x", "oeffentlich", False), ("https://192.168.0.1/x", "privat", True),
    ("https://[::ffff:10.0.0.1]/x", "oeffentlich", False), ("https://[::1]/x", "privat", False),
    ("https://169.254.169.254/x", "privat", False), ("https://100.64.0.1/x", "oeffentlich", False),
    ("https://2130706433/x", "oeffentlich", False), ("https://0x7f.1/x", "oeffentlich", False),
    ("https://a@b.example/x", "oeffentlich", False), ("https://b.example/x y", "oeffentlich", False),
    ("https://b.example/\"&calc", "oeffentlich", False), ("https://b.example:abc/", "oeffentlich", False),
    ("ftp://b.example/x", "oeffentlich", False), ("https://b.example\\@c.example/", "oeffentlich", False),
])
def test_fremde_adressen(url, netz_art, ok):
    if ok:
        assert mcp_oauth.pruefen(url, netz_art, "x") == url
    else:
        with pytest.raises(mcp_oauth.AnmeldeFehler):
            mcp_oauth.pruefen(url, netz_art, "x")


def test_name_der_auf_den_eigenen_rechner_zeigt(netz, monkeypatch):
    """Ein öffentlicher Name, der auf 127.0.0.1 zeigt: Verbindung wird getrennt, bevor etwas gesendet wird."""
    for k in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    lauscher = socket.create_server(("127.0.0.1", 0))
    port, echt = lauscher.getsockname()[1], socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, *a, **k: echt("127.0.0.1" if h == "boese.example" else h, *a, **k))
    with pytest.raises(mcp_oauth.AnmeldeFehler, match="nicht erlaubt"):
        mcp_oauth._holen(f"https://boese.example:{port}/", "oeffentlich", "x")
    lauscher.settimeout(5)
    leitung, _ = lauscher.accept()
    leitung.settimeout(5)
    try:
        assert leitung.recv(10) == b""
    except ConnectionError:
        pass
    leitung.close()
    lauscher.close()


def test_aufforderung_lesen():
    def lesen(*zeilen):
        m = Message()
        for z in zeilen:
            m["WWW-Authenticate"] = z
        return mcp_oauth.bearer(m)
    assert lesen() is None and lesen("Basic realm=\"Bearer x=1\"") is None and lesen("Bearer") == {}
    assert lesen('Basic realm="a", Bearer scope="x y", error=invalid_token, Digest scope="nein"') == {
        "scope": "x y", "error": "invalid_token"}
    assert lesen("Negotiate", 'bearer realm="a\\"b, c", Resource_Metadata="https://x.example/"') == {
        "realm": 'a"b, c', "resource_metadata": "https://x.example/"}
    t0 = time.time()
    lesen('Bearer a="' + "\\" * 100_000, "Bearer " + "a= " * 50_000)
    assert time.time() - t0 < 5


def test_schnittstelle_der_oberflaeche(netz, tmp_path):
    from kern.server import App, serve
    app = App()
    httpd = serve(app, 0)
    try:
        basis = f"http://127.0.0.1:{httpd.server_address[1]}"

        def api(pfad, daten=None):
            r = urllib.request.Request(basis + pfad, data=None if daten is None else json.dumps(daten).encode(),
                                       headers={"X-Kern-Token": app.token, "Content-Type": "application/json"})
            with urllib.request.urlopen(r, timeout=15) as f:
                return json.loads(f.read())
        api("/api/mcp/login", {"name": "netz"})
        assert warte(lambda: api("/api/mcp")["servers"][0]["running"])
        d = api("/api/mcp")
        assert d["servers"][0]["login"] == "angemeldet" and "geheim" not in json.dumps(d)
        api("/api/mcp/logout", {"name": "netz"})
        assert api("/api/mcp")["servers"][0]["login"] == ""
        with pytest.raises(urllib.error.HTTPError) as e:
            api("/api/mcp/login", {"name": "gibtsnicht"})
        assert e.value.code == 400
    finally:
        httpd.shutdown()
        httpd.server_close()
