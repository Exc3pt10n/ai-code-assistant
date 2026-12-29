"""MCP-Server im Netz über „Streamable HTTP“ (I4). Gleiche Schnittstelle wie mcp.Client für lokale Server.

Jede Nachricht ist ein POST an eine feste Adresse. Der Server antwortet mit JSON oder mit einem Ereignisstrom
(text/event-stream), in dem neben der Antwort auch Zwischenmeldungen und Rückfragen stehen können.

Sicherheit:
- Der Schlüssel geht nur als Kopfzeile „Authorization“ an genau die eingetragene Adresse. Leitet der Server auf einen
  anderen Server weiter, bricht die App ab: Dorthin gehen weder Schlüssel noch Angaben aus dem Aufruf.
- Ohne eingetragenen Schlüssel gilt die Anmeldung im Browser, falls es eine gibt (mcp_oauth.py).
- `http://` ohne Verschlüsselung nur für den eigenen Rechner (localhost).
- Der Schlüssel steht nie in Meldungen; schickt ihn der Server zurück, wird er durch *** ersetzt.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from typing import Callable
from urllib.parse import parse_qsl, urljoin, urlsplit

MAX_ANTWORT = 5_000_000      # Bytes je Antwort
MAX_WEITER = 3               # Weiterleitungen innerhalb desselben Servers (z. B. /mcp → /mcp/)
_GEHEIM_NAME = re.compile(r"key|token|secret|passw|auth|signature|^sig$|^code$", re.I)
_SCHEMA = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,20} \S")


# ------------------------------------------------------------------------------------------- Adresse und Schlüssel
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def echte_adresse(ip: str):
    """Adresse, bei der eine Verbindung wirklich ankommt: In manchen IPv6-Adressen steckt eine IPv4-Adresse."""
    a = ipaddress.ip_address(ip.split("%", 1)[0])
    if a.version == 6:
        n = int(a)
        if a.ipv4_mapped:
            return a.ipv4_mapped
        # NAT64, „::a.b.c.d“ und „::ffff:0:a.b.c.d“; :: und ::1 bleiben, was sie sind
        if a in _NAT64 or n >> 32 in (0, 0xffff0000) and n > 0xffff:
            return ipaddress.IPv4Address(n & 0xffffffff)
    return a


def eigener_rechner(host: str | None) -> bool:
    h = (host or "").lower().rstrip(".")
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def herkunft(url: str) -> tuple[str, str, int]:
    u = urlsplit(url)
    return u.scheme.lower(), (u.hostname or "").lower(), u.port or (443 if u.scheme.lower() == "https" else 80)


def adresse_pruefen(url: str) -> str:
    """Geprüfte Adresse oder ValueError mit verständlichem Grund (ohne die Adresse zu wiederholen)."""
    url = str(url or "").strip().split("#", 1)[0]
    try:
        u = urlsplit(url)
        host, _ = u.hostname, u.port
    except ValueError:
        raise ValueError(sprache.t("Die Adresse ist ungültig.")) from None
    if u.scheme.lower() not in ("http", "https") or not host or re.search(r"[\s\x00-\x1f\\]", url):
        raise ValueError(sprache.t("Bitte eine Adresse angeben, die mit https:// beginnt."))
    if u.username is not None or u.password is not None:
        raise ValueError(sprache.t("Bitte Zugangsdaten nicht in die Adresse schreiben, sondern ins Feld „Schlüssel“."))
    if any(_GEHEIM_NAME.search(k) for k, _ in parse_qsl(u.query, keep_blank_values=True)):
        raise ValueError(sprache.t("In der Adresse steht offenbar ein Schlüssel. Er gehört ins Feld „Schlüssel“ – dort wird er "
                         "geschützt gespeichert."))
    if u.scheme.lower() == "http" and not eigener_rechner(host):
        raise ValueError(sprache.t("http:// ist unverschlüsselt und nur für den eigenen Rechner (localhost) erlaubt. Bitte "
                         "https:// verwenden."))
    return url


def schluessel_pruefen(key: str) -> str:
    key = str(key or "").strip()
    if key.lower().startswith("authorization:"):
        key = key.split(":", 1)[1].strip()
    if len(key) > 8000 or not re.fullmatch(r"[\x20-\x7e]*", key):
        raise ValueError(sprache.t("Der Schlüssel enthält Zeichen, die nicht erlaubt sind (z. B. einen Zeilenumbruch oder Umlaute)."))
    return key


# ------------------------------------------------------------------------------------------- Verbindung
class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                           # 3xx kommt als HTTPError an und wird selbst behandelt


class _Anfrage:
    """Eine laufende HTTP-Anfrage in einem eigenen Faden, die sich von außen trennen lässt."""

    def __init__(self):
        self.sock = None
        self.weg = threading.Event()
        self.fertig = threading.Event()
        self.ergebnis = None
        self.fehler: BaseException | None = None
        self.verbunden: Callable | None = None                # prüft die Verbindung, bevor etwas gesendet wird

    def oeffner(self, url: str):
        a = self

        def merken(conn):
            a.sock = conn.sock
            if a.weg.is_set():
                a.trennen()

        def verbinden(conn):
            """Gegenstelle prüfen, sobald die Leitung steht – noch vor TLS und Inhalt. Ein Proxy löst Namen selbst auf."""
            echt = conn._create_connection

            def neu(*x, **k):
                s = echt(*x, **k)
                try:
                    if a.verbunden and not getattr(conn, "_tunnel_host", None):
                        a.verbunden(s)
                except BaseException:
                    s.close()
                    raise
                return s
            conn._create_connection = neu

        class Http(http.client.HTTPConnection):
            def connect(self):
                verbinden(self)
                super().connect()
                merken(self)

        class Https(http.client.HTTPSConnection):
            def connect(self):
                verbinden(self)
                super().connect()
                merken(self)

        class HttpH(urllib.request.HTTPHandler):
            def http_open(self, req):
                return self.do_open(Http, req)

        class HttpsH(urllib.request.HTTPSHandler):
            def https_open(self, req):
                return self.do_open(Https, req, context=ssl.create_default_context())
        # Der eigene Rechner wird nie über einen Proxy angesprochen – der Schlüssel ginge sonst offen dorthin
        proxy = [urllib.request.ProxyHandler({})] if eigener_rechner(urlsplit(url).hostname) else []
        return urllib.request.build_opener(HttpH, HttpsH, _KeineWeiterleitung, *proxy)

    def trennen(self) -> None:
        self.weg.set()
        s = self.sock
        if s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def ereignisse(zeilen):
    """Ereignisstrom (SSE) → Inhalt der data-Felder je Ereignis. `zeilen`: Bytes-Zeilen."""
    daten: list[str] = []
    for roh in zeilen:
        z = roh.decode("utf-8", "replace").rstrip("\r\n")
        if not z:
            if daten:
                yield "\n".join(daten)
            daten = []
        elif z.startswith("data:"):
            daten.append(z[5:].removeprefix(" "))
    if daten:
        yield "\n".join(daten)


class HttpClient:
    """Ein MCP-Server im Netz. „Läuft“ heißt hier: Anmeldung und Werkzeugliste haben geklappt."""

    def __init__(self, conf: dict, cwd=None):
        self.conf = conf
        self.name = conf["name"]
        self.url = conf["url"]
        self.tools: list[dict] = []
        self.server_info: dict = {}
        self.error = ""
        self.session = ""
        self.version = ""
        self._zugang = None if conf.get("key") else mcp_oauth.Zugang(self.name, self.url)
        self._an = False
        self._next = 0
        self._lock = threading.Lock()                          # neu anmelden
        self._nr = threading.Lock()                            # fortlaufende Nummer
        self._rueckfragen = threading.BoundedSemaphore(20)     # so viele Antworten an den Server gleichzeitig

    # -- Start und Ende
    def start(self, timeout: float | None = None) -> None:
        from . import mcp
        timeout = timeout or mcp.START_TIMEOUT
        if self.conf.get("key_ok") is False:
            raise mcp.McpError(sprache.t("Der Schlüssel für „{0}“ lässt sich hier nicht entschlüsseln – bitte neu eingeben.", self.name))
        try:
            self.url = adresse_pruefen(self.url)              # auch von Hand geänderte Einträge
        except ValueError as e:
            raise mcp.McpError(sprache.t("Server „{0}“: {1}", self.name, e)) from None
        try:
            self._anmelden(timeout)
            self.tools = mcp.list_tools(self, timeout)
            self._an = True
        except mcp.McpError:
            self.stop()
            raise

    def _anmelden(self, timeout: float) -> None:
        from . import __version__, mcp
        self.session = self.version = ""
        info = self._frage("initialize", {"protocolVersion": mcp.PROTOCOL, "capabilities": {},
                                          "clientInfo": {"name": "AI Code Assistant", "version": __version__}}, timeout)
        self.server_info = info.get("serverInfo") if isinstance(info.get("serverInfo"), dict) else {}
        v = str(info.get("protocolVersion") or mcp.PROTOCOL)
        self.version = v if re.fullmatch(r"[\w.-]{1,40}", v) else mcp.PROTOCOL
        try:
            self.notify("notifications/initialized", timeout=timeout)
        except _SitzungWeg:
            raise self._fehler(sprache.t("verwirft die Sitzung sofort wieder.")) from None

    def alive(self) -> bool:
        return self._an

    def stop(self) -> None:
        """Sitzung beim Server abmelden – im Hintergrund, damit niemand auf einen stummen Server wartet."""
        self._an = False
        sitzung, self.session = self.session, ""
        if not sitzung:
            return

        def abmelden():
            try:
                req = urllib.request.Request(self.url, method="DELETE", headers=self._kopf(sitzung))
                _Anfrage().oeffner(self.url).open(req, timeout=3).close()
            except Exception:  # noqa: BLE001 – die Sitzung läuft beim Server sonst von selbst ab
                pass
        try:
            threading.Thread(target=abmelden, daemon=True).start()
        except RuntimeError:                                  # Programm wird gerade beendet
            pass

    # -- Nachrichten
    def _kopf(self, sitzung: str | None = None) -> dict:
        k = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "User-Agent": "AI-Code-Assistant"}
        key = self.conf.get("key") or (self._zugang.token() if self._zugang else "")
        if key:
            k["Authorization"] = key if _SCHEMA.match(key) else "Bearer " + key
        sitzung = self.session if sitzung is None else sitzung
        if sitzung:
            k["Mcp-Session-Id"] = sitzung
        if self.version:
            k["MCP-Protocol-Version"] = self.version
        return k

    def _ohne_schluessel(self, text: str) -> str:
        key = self.conf.get("key") or ""
        for t in sorted({key, key.split(" ", 1)[-1], *(self._zugang.gesehen if self._zugang else ())}, key=len, reverse=True):
            if len(t) >= 6:
                text = text.replace(t, "***").replace(json.dumps(t, ensure_ascii=False)[1:-1], "***")
        return text

    def _fehler(self, text: str):
        from . import mcp
        return mcp.McpError(self._ohne_schluessel(sprache.t("Server „{0}“ {1}", self.name, text)))

    def notify(self, method: str, params: dict | None = None, timeout: float = 10) -> None:
        self._senden({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})}, None, timeout)

    def request(self, method: str, params: dict, timeout: float | None = None,
                should_stop: Callable[[], bool] = lambda: False) -> dict:
        from . import mcp
        timeout = timeout or mcp.CALL_TIMEOUT
        alt = self.session
        try:
            return self._frage(method, params, timeout, should_stop)
        except _SitzungWeg:
            with self._lock:
                if self.session == alt:                       # nicht schon von einem anderen Aufruf erneuert
                    self._anmelden(min(timeout, mcp.START_TIMEOUT))
            try:
                return self._frage(method, params, timeout, should_stop)
            except _SitzungWeg:
                raise self._fehler(sprache.t("verwirft jede Sitzung sofort wieder.")) from None

    def _frage(self, method: str, params: dict, timeout: float, should_stop=lambda: False) -> dict:
        with self._nr:
            self._next += 1
            rid = self._next
        msg = self._senden({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, rid, timeout, should_stop)
        if msg.get("error"):
            e = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
            raise self._fehler(sprache.t("meldet einen Fehler: {0}", str(e.get('message', e))[:1000]))
        r = msg.get("result")
        return r if isinstance(r, dict) else {}

    def _senden(self, msg: dict, rid: int | None, timeout: float, should_stop=lambda: False) -> dict:
        """POST in einem eigenen Faden; hier wird auf Antwort, Zeitlimit oder „Stopp“ gewartet."""
        a = _Anfrage()

        def arbeit():
            try:
                a.ergebnis = self._post(a, msg, rid, timeout)
            except BaseException as e:  # noqa: BLE001 – wird im wartenden Faden weitergegeben
                a.fehler = e
            finally:
                a.fertig.set()
        threading.Thread(target=arbeit, daemon=True).start()
        ende, grund = time.monotonic() + timeout, ""
        while not a.fertig.wait(0.1):
            if should_stop():
                grund = sprache.t("– Aufruf abgebrochen.")
            elif time.monotonic() > ende:
                grund = sprache.t("hat nicht innerhalb von {0} s geantwortet ({1}).", int(timeout), msg.get('method'))
            if grund:
                a.trennen()
                if rid is not None and msg.get("method") != "initialize":
                    self._abbruch_melden(rid)
                raise self._fehler(grund)
        if a.fehler is not None:
            from . import mcp
            if isinstance(a.fehler, (mcp.McpError, _SitzungWeg)):
                raise a.fehler
            raise self._fehler(self._netzfehler(a.fehler)) from None
        return a.ergebnis or {}

    def _abbruch_melden(self, rid: int) -> None:
        """Dem Server sagen, dass niemand mehr auf die Antwort wartet – ohne selbst zu warten."""
        def los():
            try:
                self._post(_Anfrage(), {"jsonrpc": "2.0", "method": "notifications/cancelled",
                                        "params": {"requestId": rid, "reason": "cancelled by the user"}}, None, 5)
            except BaseException:  # noqa: BLE001
                pass
        threading.Thread(target=los, daemon=True).start()

    def _netzfehler(self, e: BaseException) -> str:
        g = getattr(e, "reason", None) or e
        if isinstance(g, ssl.SSLCertVerificationError):
            return sprache.t("hat kein gültiges Zertifikat – die Verbindung wurde nicht aufgebaut.")
        if isinstance(g, socket.gaierror):
            return sprache.t("ist nicht erreichbar: Der Name in der Adresse ist unbekannt (oder es gibt kein Internet).")
        if isinstance(g, (TimeoutError, socket.timeout)):
            return sprache.t("antwortet nicht (Zeitlimit).")
        if isinstance(g, ConnectionRefusedError):
            return sprache.t("ist nicht erreichbar: Unter der Adresse läuft gerade nichts.")
        return sprache.t("ist nicht erreichbar oder antwortet unverständlich ({0}: {1}).", type(g).__name__, str(g)[:200])

    # -- HTTP
    def _post(self, a: _Anfrage, msg: dict, rid: int | None, timeout: float) -> dict:
        url, daten, erneuert = self.url, json.dumps(msg, ensure_ascii=False).encode("utf-8"), False
        if self._zugang:
            self._zugang.vorbereiten()
        for _ in range(MAX_WEITER + 2):
            req = urllib.request.Request(url, data=daten, headers=self._kopf(), method="POST")
            try:
                resp = a.oeffner(url).open(req, timeout=timeout)
            except urllib.error.HTTPError as e:
                with e:
                    if e.code in (301, 302, 307, 308):
                        url = self._weiter(url, e.headers.get("Location") or "")
                        continue
                    if e.code == 401 and self._zugang and not erneuert:      # abgelehntes Token einmal erneuern
                        erneuert = True
                        if self._neues_token(req.get_header("Authorization") or ""):
                            continue
                    raise self._http_fehler(e) from None
            with resp:
                return self._antwort(a, resp, msg, rid, timeout)
        raise self._fehler(sprache.t("leitet immer wieder weiter."))

    def _neues_token(self, kopf: str) -> bool:
        if not kopf:
            return False
        try:
            return bool(self._zugang.erneuern(kopf.removeprefix("Bearer ")))
        except mcp_oauth.AnmeldeFehler as e:
            raise self._fehler(sprache.t("lehnt die Anmeldung ab, und sie lässt sich gerade nicht erneuern: {0}", e)) from None

    def _anmeldung_fehlt(self, e: urllib.error.HTTPError):
        """Meldung, wenn eine (neue) Anmeldung im Browser hilft; sonst None."""
        if not self._zugang:
            return None
        ort = sprache.t("in den Einstellungen unter Erweiterungen → MCP-Server")
        auf = mcp_oauth.bearer(e.headers) or {}
        if e.code == 403 and auf.get("error") == "insufficient_scope" and self._zugang.token():
            self._zugang.rechte_fehlen(auf.get("scope") or "")
            return self._fehler(sprache.t("verlangt dafür weitere Rechte. Klicke {0} auf „Neu anmelden“.", ort))
        if e.code == 401 and self._zugang.abgelaufen():
            return self._fehler(sprache.t("– die Anmeldung ist abgelaufen. Klicke {0} auf „Neu anmelden“.", ort))
        if e.code == 401 and self._zugang.token():
            return self._fehler(sprache.t("lehnt die Anmeldung ab. Klicke {0} auf „Abmelden“ und melde dich neu an.", ort))
        if e.code == 401 and "resource_metadata" in auf:
            return self._fehler(sprache.t("verlangt eine Anmeldung im Browser (OAuth). Klicke {0} auf „Anmelden“.", ort))
        return None

    def _weiter(self, url: str, ziel: str) -> str:
        neu = urljoin(url, ziel)
        try:
            gleich = bool(ziel) and herkunft(neu) == herkunft(url)
        except ValueError:
            gleich = False
        if not gleich:
            host = _host(neu)
            raise self._fehler(sprache.t("leitet auf einen anderen Server weiter ({0}). Dorthin schickt AI Code Assistant weder "
                                 "Schlüssel noch Daten. Wenn du ihm vertraust, trage seine Adresse selbst ein.", host))
        return neu

    def _http_fehler(self, e: urllib.error.HTTPError):
        if e.code == 404 and self.session:
            return _SitzungWeg()
        if e.code in (401, 403):
            anmelden = self._anmeldung_fehlt(e)
            if anmelden:
                return anmelden
            return self._fehler(sprache.t("lehnt den Zugang ab (HTTP {0}). ", e.code) + (
                sprache.t("Bitte den Schlüssel prüfen.") if self.conf.get("key") else sprache.t("Er verlangt einen Schlüssel oder eine Anmeldung.")))
        try:
            text = e.read(3000).decode("utf-8", "replace")
        except OSError:
            text = ""
        try:
            d = json.loads(text)
            text = str((d.get("error") or {}).get("message") or text) if isinstance(d, dict) and isinstance(
                d.get("error"), dict) else text
        except (ValueError, RecursionError):
            pass
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", text)).strip()[:300]
        return self._fehler(sprache.t("antwortet mit HTTP {0}", e.code) + (f": {text}" if text else "") + (
            sprache.t(". Stimmt die Adresse? Sie endet oft auf /mcp.") if e.code in (404, 405) else ""))

    def _antwort(self, a: _Anfrage, resp, msg: dict, rid: int | None, timeout: float) -> dict:
        if msg.get("method") == "initialize":
            s = resp.headers.get("Mcp-Session-Id") or ""
            self.session = s if re.fullmatch(r"[\x21-\x7e]{1,1000}", s) else ""
        if rid is None:
            return {}                                         # Mitteilung: 202 ohne Inhalt
        art = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if art == "text/event-stream":
            for text in ereignisse(self._zeilen(a, resp)):
                treffer = self._verarbeiten(text, rid, timeout)
                if treffer is not None:
                    return treffer
            raise self._fehler(sprache.t("hat die Verbindung beendet, bevor die Antwort da war."))
        if art != "application/json":
            raise self._fehler(sprache.t("antwortet nicht wie ein MCP-Server (Inhalt: {0}). Stimmt die Adresse? Sie endet oft auf /mcp.", art or sprache.t('keiner')))
        roh = resp.read(MAX_ANTWORT + 1)
        if len(roh) > MAX_ANTWORT:
            raise self._fehler(sprache.t("schickt eine zu große Antwort."))
        treffer = self._verarbeiten(roh.decode("utf-8", "replace"), rid, timeout)
        if treffer is None:
            raise self._fehler(sprache.t("hat keine passende Antwort geschickt."))
        return treffer

    def _zeilen(self, a: _Anfrage, resp):
        gesamt = 0
        while not a.weg.is_set():
            z = resp.readline(MAX_ANTWORT + 1)
            if not z:
                return
            gesamt += len(z)
            if gesamt > MAX_ANTWORT:
                raise self._fehler(sprache.t("schickt eine zu große Antwort."))
            yield z

    def _verarbeiten(self, text: str, rid: int, timeout: float) -> dict | None:
        """Eine Nachricht des Servers: die Antwort auf `rid` zurückgeben, Rückfragen beantworten, Rest überspringen."""
        try:
            d = json.loads(self._ohne_schluessel(text))
        except (ValueError, RecursionError):
            return None
        for m in d if isinstance(d, list) else [d]:
            if not isinstance(m, dict):
                continue
            if "method" in m:
                if "id" in m:
                    self._beantworten(m)
            elif m.get("id") == rid or str(m.get("id")) == str(rid) or (m.get("id") is None and "error" in m):
                return m
        return None

    def _beantworten(self, m: dict) -> None:
        from . import mcp
        if not self._rueckfragen.acquire(blocking=False):
            return                                            # Flut von Rückfragen: nicht für jede einen Faden öffnen

        def los():
            try:
                self._post(_Anfrage(), {"jsonrpc": "2.0", "id": m["id"], **mcp.reply_to(str(m["method"]))}, None, 10)
            except BaseException:  # noqa: BLE001
                pass
            finally:
                self._rueckfragen.release()
        threading.Thread(target=los, daemon=True).start()

    # -- Werkzeuge
    def call(self, tool: str, args: dict, timeout: float | None = None,
             should_stop: Callable[[], bool] = lambda: False) -> tuple[str, bool]:
        from . import mcp
        r = self.request("tools/call", {"name": tool, "arguments": args or {}}, timeout, should_stop)
        return mcp.result_text(r), not r.get("isError")


class _SitzungWeg(Exception):
    """Der Server kennt die Sitzung nicht mehr (HTTP 404) – neu anmelden."""


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or "unbekannt"
    except ValueError:
        return "unbekannt"


from . import sprache
from . import mcp_oauth  # noqa: E402 – am Ende, weil mcp_oauth die Helfer von hier benutzt
