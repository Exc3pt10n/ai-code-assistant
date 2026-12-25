"""Anmeldung im Browser (OAuth) für MCP-Server im Netz (I4).

Ablauf nach der MCP-Spezifikation zur Autorisierung, Fassung 2026-07-28 (modelcontextprotocol.io):
1. Der MCP-Server antwortet mit 401 und nennt in `WWW-Authenticate` seine Angaben (Protected Resource Metadata, RFC 9728).
2. Diese nennen den Anmeldeserver, dessen Metadaten (RFC 8414 oder OpenID) die Adressen zum Anmelden.
3. Client-ID: vom Nutzer eingetragen, sonst dynamische Registrierung (RFC 7591), falls angeboten.
4. Standardbrowser mit PKCE (S256), `state` und `resource`; Rückruf auf 127.0.0.1 mit zufälligem Port.
5. Code gegen Token tauschen; später mit dem Refresh-Token ohne Browser erneuern.

Sicherheit:
- Der Browser öffnet sich nur nach einem Klick auf „Anmelden“ (`starten(..., oberflaeche=True)`), nie von selbst.
- Token liegen verschlüsselt im Datenordner (geheim.py) und gelten nur für genau die Adresse, für die sie ausgestellt
  wurden. Zur Oberfläche gehen nur Zustand und Name des Anmeldeservers.
- Alle Adressen aus Metadaten sind fremde Daten: nur https (http nur für den eigenen Rechner), keine Adressen im
  privaten Netz, wenn der MCP-Server selbst im Internet steht, keine Weiterleitung auf andere Server.
- Texte des Anmeldeservers erscheinen nicht in Meldungen, nur sein kurzer Fehlercode.
"""
from __future__ import annotations

import base64
import hashlib
import html
import http.server
import ipaddress
import json
import os
import re
import secrets
import socket
import socketserver
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

from . import geheim, mcp_http, protokoll, sprache
from .config import data_dir, ersetzen

ZEITLIMIT = 300              # Sekunden für die Anmeldung im Browser
NETZ_ZEIT = 20               # Sekunden je Anfrage an den Anmeldeserver
MAX_ANTWORT = 500_000
RESERVE = 30                 # so viele Sekunden vor Ablauf wird das Token erneuert
RUECKRUF = "/callback"
_TOKEN = re.compile(r"[A-Za-z0-9\-._~+/]+=*")          # RFC 6750; verhindert auch eingeschleuste Kopfzeilen
_SICHTBAR = re.compile(r"[\x20-\x7e]{1,8000}")
_SCOPE = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]{1,200}")
_WEG = ("invalid_grant", "invalid_client", "unauthorized_client")   # Erneuern ist endgültig gescheitert


class AnmeldeFehler(ValueError):
    """Verständliche Meldung für den Nutzer; enthält nie Token, Codes oder Texte des Anmeldeservers."""


# ------------------------------------------------------------------------------------------- Ablage
_ablage = threading.RLock()


def _file() -> Path:
    return data_dir() / "mcp_anmeldung.json"


def _roh() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}


def _schreiben(d: dict) -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".neu")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # von Anfang an nur für diesen Nutzer lesbar
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, indent=1)
    ersetzen(tmp, f)


def _oeffnen(blob: str) -> dict | None:
    """None = nicht lesbar (anderer PC oder anderes Konto)."""
    text, ok = geheim.unprotect(blob)
    try:
        d = json.loads(text) if ok else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        return None
    for g in _geheim(d):
        protokoll.add_secret(g)
    return d


def _geheim(satz: dict) -> list[str]:
    return [str(satz[k]) for k in ("access_token", "refresh_token", "client_secret") if satz.get(k)]


def _satz(name: str, url: str) -> dict:
    """Gespeicherte Angaben zu genau diesem Server; leer, wenn sie zu einer anderen Adresse gehören."""
    with _ablage:
        d = _oeffnen(_roh().get(name) or "")
    return d if d and d.get("url") == url else {}


def _merken(name: str, satz: dict | None) -> None:
    with _ablage:
        d = _roh()
        if satz:
            for g in _geheim(satz):
                protokoll.add_secret(g)
            d[name] = geheim.protect(json.dumps(satz))
        elif d.pop(name, None) is None:
            return
        _schreiben(d)


def geheimnisse() -> list[str]:
    """Alles, was in keinem Bericht stehen darf (diagnose.py)."""
    return [g for blob in _roh().values() for g in _geheim(_oeffnen(blob) or {})]


_NUR_TOKEN = ("access_token", "refresh_token", "ablauf", "abgelaufen", "scope", "scope_fehlt", "rechte", "token_endpoint",
              "revocation_endpoint", "resource", "netz", "angemeldet_bei", "reg_id", "reg_secret", "reg_art")


def _ohne_anmeldung(satz: dict) -> dict:
    """Nur die vom Nutzer eingetragene Client-ID bleibt übrig."""
    rest = {k: v for k, v in satz.items() if k not in _NUR_TOKEN}
    return rest if rest.get("client_id") else {}


def client_pruefen(client_id: str | None, client_secret: str | None) -> None:
    for wert, was in ((client_id, "Client-ID"), (client_secret, "Client-Secret")):
        if str(wert or "").strip() and not _SICHTBAR.fullmatch(str(wert).strip()):
            raise AnmeldeFehler(sprache.t("{0}: Das enthält Zeichen, die nicht erlaubt sind.", was))
    if str(client_secret or "").strip() and not str(client_id or "").strip():
        raise AnmeldeFehler(sprache.t("Zum Client-Secret gehört eine Client-ID."))


def eintragen(name: str, url: str, client_id: str | None, client_secret: str | None) -> None:
    """Client-ID und Client-Secret aus den Einstellungen (geprüft mit client_pruefen). Ohne ID (None) bleibt alles
    unverändert; ein leeres Secret bei gleicher ID auch."""
    if client_id is None:
        return
    with _ablage:
        alt = _satz(name, url)
        cid, sec = str(client_id).strip(), str(client_secret or "").strip()
        if cid == alt.get("client_id", "") and not sec:
            return
        _merken(name, {"url": url, "client_id": cid, "client_secret": sec} if cid else None)
    _widerrufen(alt)


def aufraeumen(server: list[dict]) -> None:
    """Nach jeder Änderung der Serverliste: Anmeldungen löschen, zu denen es keinen Server mehr gibt, dessen Adresse
    sich geändert hat oder der jetzt einen festen Schlüssel benutzt."""
    netz = {s["name"]: s for s in server if s.get("url")}
    weg = []
    with _ablage:
        for name, blob in _roh().items():
            s, d = netz.get(name), _oeffnen(blob)
            if s is None or (d is not None and d.get("url") != s["url"]):
                _merken(name, None)
                weg.append(d or {})
            elif s.get("key") and d and d.get("access_token"):
                _merken(name, _ohne_anmeldung(d))
                weg.append(d)
    for d in weg:
        _widerrufen(d)


# ------------------------------------------------------------------------------------------- Adressen prüfen
def _art(ip: str) -> str:
    """„rechner“ (dieser PC), „gesperrt“ (z. B. 169.254.169.254), „privat“ oder „oeffentlich“."""
    a = ipaddress.ip_address(ip.split("%", 1)[0])
    a = getattr(a, "ipv4_mapped", None) or a
    if a.is_loopback:
        return "rechner"
    if a.is_link_local or a.is_unspecified or a.is_multicast:
        return "gesperrt"
    return "oeffentlich" if a.is_global else "privat"


def _erlaubt(art: str, netz: str) -> bool:
    """Darf ein MCP-Server aus `netz` auf ein Ziel dieser Art verweisen? Ein Server im Internet darf die App nicht
    auf Geräte im Heim- oder Firmennetz ansetzen."""
    return netz == "rechner" or art == "oeffentlich" or (art == "privat" and netz == "privat")


def pruefen(url, netz: str, was: str) -> str:
    """Adresse aus fremden Angaben prüfen; gibt sie unverändert zurück."""
    schlecht = AnmeldeFehler(sprache.t("Der Server nennt eine Adresse, die nicht erlaubt ist ({0}).", was))
    # nur Zeichen, die in einer Adresse vorkommen dürfen: keine Leerzeichen, Anführungszeichen oder Backslashes
    if not isinstance(url, str) or not re.fullmatch(r"[A-Za-z0-9\-._~:/?\[\]@!$&'()*+,;=%]{8,4000}", url):
        raise schlecht
    try:
        u = urlsplit(url)
        host, _ = (u.hostname or "").rstrip("."), u.port
    except ValueError:
        raise schlecht from None
    if u.scheme.lower() not in ("https", "http") or not host or u.username is not None or u.password is not None:
        raise schlecht
    if mcp_http.eigener_rechner(host) or host.endswith(".localhost"):
        art = "rechner"
    else:
        try:
            art = _art(host)
        except ValueError:                                    # ein Name; „2130706433“ oder „0x7f.1“ ist keiner
            if re.fullmatch(r"(0x[0-9a-f]*|\d+)", host.rsplit(".", 1)[-1]):
                raise schlecht from None
            art = "oeffentlich"
    if not _erlaubt(art, netz):
        raise schlecht
    if u.scheme.lower() == "http" and art != "rechner":
        raise AnmeldeFehler(sprache.t("Der Server nennt eine unverschlüsselte Adresse ({0}). Die Anmeldung geht nur über https://.", was))
    return url


# ------------------------------------------------------------------------------------------- Anfragen
class _Antwort:
    def __init__(self, code: int, kopf, roh: bytes, art: str):
        self.code, self.kopf, self.netz = code, kopf, art
        try:
            d = json.loads(roh.decode("utf-8"))
        except (ValueError, RecursionError):
            d = None
        self.daten = d if isinstance(d, dict) else {}


def _holen(url: str, netz: str, was: str, daten: bytes | None = None, kopf: dict | None = None,
           weiter: bool = False, nur_kopf: bool = False) -> _Antwort:
    """Eine Anfrage; Weiterleitungen nur innerhalb desselben Servers und nur, wenn `weiter` gesetzt ist.
    `netz` leer: die vom Nutzer selbst eingetragene Adresse des MCP-Servers."""
    for _ in range(mcp_http.MAX_WEITER + 1):
        if netz:
            pruefen(url, netz, was)
        a, art = mcp_http._Anfrage(), ["oeffentlich"]

        def verbunden(sock):
            art[0] = _art(sock.getpeername()[0])
            if netz and not _erlaubt(art[0], netz):           # Name zeigt auf den eigenen Rechner oder ins private Netz
                raise AnmeldeFehler(sprache.t("Der Server nennt eine Adresse, die nicht erlaubt ist ({0}).", was))
        a.verbunden = verbunden
        req = urllib.request.Request(url, data=daten, method="GET" if daten is None else "POST", headers={
            "Accept": "application/json", "User-Agent": "AI-Code-Assistant", **(kopf or {})})
        uhr = threading.Timer(NETZ_ZEIT, a.trennen)           # auch gegen Server, die tröpfchenweise antworten
        uhr.daemon = True
        uhr.start()
        try:
            try:
                resp = a.oeffner(url).open(req, timeout=NETZ_ZEIT)
            except urllib.error.HTTPError as e:
                resp = e
            with resp:
                code = resp.status if hasattr(resp, "status") else resp.code
                if code in (301, 302, 303, 307, 308) and weiter:
                    neu = urljoin(url, resp.headers.get("Location") or "")
                    if mcp_http.herkunft(neu) != mcp_http.herkunft(url):
                        raise AnmeldeFehler(sprache.t("Die Adresse ({0}) leitet auf einen anderen Server weiter – das ist bei der Anmeldung "
                                              "nicht erlaubt.", was))
                    url = neu
                    continue
                roh = b"" if nur_kopf else resp.read(MAX_ANTWORT + 1)
                if len(roh) > MAX_ANTWORT:
                    raise AnmeldeFehler(sprache.t("Die Antwort ist zu groß ({0}).", was))
                return _Antwort(code, resp.headers, roh, art[0])
        except AnmeldeFehler:
            raise
        except Exception as e:  # noqa: BLE001 – Netzfehler jeder Art; der Text nennt keine Adresse
            g = getattr(e, "reason", None) or e
            raise AnmeldeFehler(sprache.t("{0} ist nicht erreichbar oder antwortet unverständlich ({1}).", was[:1].upper() + was[1:], type(g).__name__)) from None
        finally:
            uhr.cancel()
    raise AnmeldeFehler(sprache.t("Die Adresse ({0}) leitet immer wieder weiter.", was))


def _formular(url: str, netz: str, was: str, felder: dict, client: dict) -> _Antwort:
    """POST an den Anmeldeserver, als dieser Client ausgewiesen. Folgt nie einer Weiterleitung."""
    kopf = {"Content-Type": "application/x-www-form-urlencoded"}
    felder = {**felder, "client_id": client["id"]}
    if client.get("secret"):
        if client.get("art") == "client_secret_post":
            felder["client_secret"] = client["secret"]
        else:
            felder.pop("client_id")
            paar = quote(client["id"], safe="") + ":" + quote(client["secret"], safe="")
            kopf["Authorization"] = "Basic " + base64.b64encode(paar.encode()).decode()
    return _holen(url, netz, was, urlencode(felder).encode(), kopf)


def _code(antwort: _Antwort) -> str:
    """Kurzer Fehlercode des Anmeldeservers. Seine Beschreibung ist freier fremder Text und bleibt draußen."""
    c = antwort.daten.get("error")
    return c if isinstance(c, str) and re.fullmatch(r"[a-z_]{1,40}", c) else f"HTTP {antwort.code}"


# ------------------------------------------------------------------------------------------- Angaben der Server
def bearer(kopf) -> dict | None:
    """Angaben der Bearer-Aufforderung aus allen WWW-Authenticate-Zeilen; None = keine vorhanden."""
    for zeile in (kopf.get_all("WWW-Authenticate") or []) if kopf else []:
        zeile, pos, schema, treffer = zeile[:8000], 0, "", None
        while pos < len(zeile):
            m = re.compile(r"""([\w!#$%&'*+.^`|~-]+)(?:\s*=\s*("(?:[^"\\]|\\.)*"|[^\s,"]+))?""").match(zeile, pos)
            if not m:
                pos += 1
                continue
            pos = m.end()
            if m[2] is None:
                schema = m[1].lower()
                if schema == "bearer" and treffer is None:
                    treffer = {}
            elif schema == "bearer":
                w = m[2]
                treffer.setdefault(m[1].lower(), re.sub(r"\\(.)", r"\1", w[1:-1]) if w[0] == '"' else w)
        if treffer is not None:
            return treffer
    return None


def _scopes(wert) -> list[str]:
    teile = wert.split() if isinstance(wert, str) else wert if isinstance(wert, list) else []
    return list(dict.fromkeys(s for s in teile if isinstance(s, str) and _SCOPE.fullmatch(s)))[:100]


def _wohlbekannt(url: str, art: str) -> str:
    u = urlsplit(url)
    return urlunsplit((u.scheme, u.netloc, f"/.well-known/{art}" + u.path.rstrip("/"), u.query, ""))


def kennung(url: str) -> str:
    """Eindeutige Adresse des MCP-Servers für den Parameter `resource`: klein geschriebener Server, kein „/“ am Ende."""
    u = urlsplit(url)
    return urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path.rstrip("/"), u.query, ""))


def _gehoert(resource, url: str, quelle: str) -> bool:
    """RFC 9728, 3.3: Die Angaben gelten nur, wenn sie genau diese Adresse nennen. Für einen Ordner darüber (oft der ganze
    Server) müssen sie von der Stelle stammen, die für diesen Ordner zuständig ist."""
    if not isinstance(resource, str) or not _SICHTBAR.fullmatch(resource) or "#" in resource:
        return False
    try:
        if mcp_http.herkunft(resource) != mcp_http.herkunft(url):
            return False
    except ValueError:
        return False
    r, u = urlsplit(resource), urlsplit(url)
    if r.username is not None or r.query not in ("", u.query) or ".." in r.path or "%" in r.path and r.path != u.path:
        return False
    if kennung(resource) == kennung(url):
        return True
    return (u.path.rstrip("/") + "/").startswith(r.path.rstrip("/") + "/") and kennung(quelle) == kennung(
        _wohlbekannt(resource, "oauth-protected-resource"))


def _server_angaben(url: str) -> tuple[dict, list[str], str]:
    """(Protected Resource Metadata, Rechte aus der Aufforderung, Netz des Servers)."""
    from . import __version__, mcp
    probe = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": mcp.PROTOCOL, "capabilities": {},
        "clientInfo": {"name": "AI Code Assistant", "version": __version__}}}).encode()
    r = _holen(url, "", sprache.t("der MCP-Server"), probe, {"Content-Type": "application/json",
                                                  "Accept": "application/json, text/event-stream"}, True, True)
    netz = r.netz if r.netz in ("rechner", "privat") else "oeffentlich"
    if mcp_http.eigener_rechner(urlsplit(url).hostname):
        netz = "rechner"
    auf = bearer(r.kopf) or {}
    was = sprache.t("Angaben des MCP-Servers zur Anmeldung")
    if auf.get("resource_metadata"):
        adressen = [auf["resource_metadata"]]
    else:
        art, u = "oauth-protected-resource", urlsplit(url)
        adressen = list(dict.fromkeys([_wohlbekannt(url, art), urlunsplit((u.scheme, u.netloc, "/.well-known/" + art, "", ""))]))
    for adresse in adressen:
        a = _holen(adresse, netz, was, weiter=True)
        if a.code == 200 and a.daten:
            if not _gehoert(a.daten.get("resource"), url, adresse):
                raise AnmeldeFehler(sprache.t("Die Angaben zur Anmeldung gehören zu einer anderen Adresse als der eingetragenen – "
                                    "Anmeldung abgebrochen."))
            return a.daten, _scopes(auf.get("scope")), netz
    if auf.get("resource_metadata"):
        raise AnmeldeFehler(sprache.t("Der Server verweist auf Angaben zur Anmeldung, die es dort nicht gibt."))
    if r.code < 400:
        raise AnmeldeFehler(sprache.t("Dieser Server verlangt keine Anmeldung."))
    # Ältere Server (Fassung 2025-03-26) haben keine eigenen Angaben: Dort ist der MCP-Server selbst der Anmeldeserver
    u = urlsplit(url)
    return {"authorization_servers": [f"{u.scheme.lower()}://{u.netloc.lower()}"]}, _scopes(auf.get("scope")), netz


def _anmeldeserver(issuer: str, netz: str) -> dict | None:
    """Geprüfte Metadaten eines Anmeldeservers; None, wenn er keine anbietet."""
    was = sprache.t("der Anmeldeserver")
    pruefen(issuer, netz, was)
    u = urlsplit(issuer)
    if u.query:
        return None
    adressen = [_wohlbekannt(issuer, "oauth-authorization-server"), _wohlbekannt(issuer, "openid-configuration")]
    if u.path.strip("/"):
        adressen.append(issuer.rstrip("/") + "/.well-known/openid-configuration")
    for adresse in adressen:
        a = _holen(adresse, netz, was, weiter=True)
        if a.code != 200 or not a.daten:
            continue
        m = a.daten
        if m.get("issuer") != issuer:
            raise AnmeldeFehler(sprache.t("Der Anmeldeserver gibt sich unter einem anderen Namen aus – Anmeldung abgebrochen."))
        if "S256" not in (m.get("code_challenge_methods_supported") or []):
            raise AnmeldeFehler(sprache.t("Der Anmeldeserver bietet das sichere Verfahren PKCE (S256) nicht an – Anmeldung abgebrochen."))
        for k in ("authorization_endpoint", "token_endpoint"):
            pruefen(m.get(k), netz, was)
        for k in ("registration_endpoint", "revocation_endpoint"):
            if m.get(k):
                pruefen(m[k], netz, was)
        return m
    return None


def _anmeldeserver_waehlen(angaben: dict, gebunden: str, netz: str) -> dict:
    liste = angaben.get("authorization_servers")
    liste = [x for x in liste if isinstance(x, str)][:5] if isinstance(liste, list) else []
    if gebunden:                                              # die eingetragene Client-ID gilt nur bei diesem
        if gebunden not in liste:
            raise AnmeldeFehler(sprache.t("Der Server nennt jetzt einen anderen Anmeldeserver als bei der Eingabe der Client-ID. "
                                "Wenn das stimmt, trage Client-ID und Client-Secret neu ein."))
        liste = [gebunden]
    fehler = None
    for issuer in liste:
        try:
            m = _anmeldeserver(issuer, netz)
        except AnmeldeFehler as e:
            fehler = fehler or e
            continue
        if m:
            return m
    raise fehler or AnmeldeFehler(sprache.t("Zu diesem Server gibt es keine Angaben, wie man sich anmeldet. Trage einen Schlüssel "
                                  "ein, wenn der Anbieter einen ausgibt."))


def _registrieren(m: dict, netz: str, rueckruf: str, scope: list[str]) -> dict:
    """Dynamische Registrierung (RFC 7591), bei jeder Anmeldung neu: Der Port des Rückrufs ist jedes Mal ein anderer,
    und viele Anbieter vergleichen die Adresse genau."""
    if not m.get("registration_endpoint"):
        raise AnmeldeFehler(sprache.t("Dieser Anbieter braucht eine Client-ID. Lege sie bei ihm an (Rückruf-Adresse "
                              "http://127.0.0.1{0}, der Port wechselt) und trage sie hier über „Bearbeiten“ ein.", RUECKRUF))
    arten = m.get("grant_types_supported")
    grants = ["authorization_code"] + (["refresh_token"] if not isinstance(arten, list) or "refresh_token" in arten else [])
    a = _holen(m["registration_endpoint"], netz, sprache.t("der Anmeldeserver"), json.dumps({
        "client_name": "AI Code Assistant", "application_type": "native", "redirect_uris": [rueckruf],
        "grant_types": grants, "response_types": ["code"], "token_endpoint_auth_method": "none",
        **({"scope": " ".join(scope)} if scope else {})}).encode(), {"Content-Type": "application/json"})
    cid, sec = a.daten.get("client_id"), a.daten.get("client_secret") or ""
    if a.code not in (200, 201) or not isinstance(cid, str) or not _SICHTBAR.fullmatch(cid) \
            or not isinstance(sec, str) or sec and not _SICHTBAR.fullmatch(sec):
        raise AnmeldeFehler(sprache.t("Der Anmeldeserver hat die App nicht zugelassen ({0}).", _code(a)))
    art = a.daten.get("token_endpoint_auth_method")
    if art == "none":
        sec = ""
    protokoll.add_secret(sec)
    return {"id": cid, "secret": sec, "art": art or "client_secret_basic"}


def _token_lesen(a: _Antwort) -> dict:
    """Felder für die Ablage aus einer Token-Antwort."""
    d = a.daten
    if a.code != 200 or "error" in d:
        raise AnmeldeFehler(sprache.t("Der Anmeldeserver hat abgelehnt ({0}).", _code(a)))
    zugang, neu = d.get("access_token"), d.get("refresh_token")
    if not isinstance(zugang, str) or len(zugang) > 20_000 or not _TOKEN.fullmatch(zugang) \
            or str(d.get("token_type")).lower() != "bearer":
        raise AnmeldeFehler(sprache.t("Der Anmeldeserver hat kein brauchbares Token geschickt."))
    out = {"access_token": zugang, "ablauf": 0, "abgelaufen": False}
    try:
        sek = int(d.get("expires_in") or 0)
    except (TypeError, ValueError, OverflowError):
        sek = 0
    if sek > 0:
        out["ablauf"] = time.time() + min(sek, 10 * 365 * 86400)
    if isinstance(neu, str) and _SICHTBAR.fullmatch(neu):
        out["refresh_token"] = neu
    if _scopes(d.get("scope")):
        out["scope"] = _scopes(d.get("scope"))
    for g in _geheim(out):
        protokoll.add_secret(g)
    return out


# ------------------------------------------------------------------------------------------- Rückruf auf 127.0.0.1
_SEITE = """<!doctype html><html lang="%s"><meta charset="utf-8"><title>AI Code Assistant</title>
<body style="font:16px system-ui,sans-serif;max-width:34em;margin:15vh auto;padding:0 1em"><h1 style="font-size:1.4em">%s</h1><p>%s</p>"""


class _Rueckruf(socketserver.ThreadingTCPServer):
    """Nimmt genau eine Antwort mit dem richtigen `state` an. Alles andere wird abgewiesen, ohne die Anmeldung zu stören."""
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, state: str):
        self.state, self.antwort, self.da = state, None, threading.Event()
        self.schloss = threading.Lock()
        super().__init__(("127.0.0.1", 0), _RueckrufSeite)
        self.port = self.server_address[1]
        self.adresse = f"http://127.0.0.1:{self.port}{RUECKRUF}"
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):            # Windows: kein anderes Programm darf denselben Port öffnen
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, *a):                               # abgebrochene Verbindungen; nie Einzelheiten ausgeben
        pass

    def zu(self):
        self.shutdown()
        self.server_close()


class _RueckrufSeite(http.server.BaseHTTPRequestHandler):
    timeout = 10
    server_version, sys_version = "AI-Code-Assistant", ""

    def log_message(self, *a):                                # die Adresse enthält den Code
        pass

    def _seite(self, code: int, titel: str, text: str):
        body = (_SEITE % (sprache.aktuell(), html.escape(titel), html.escape(text))).encode("utf-8")
        self.send_response(code)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                     ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        s: _Rueckruf = self.server
        u = urlsplit(self.path)
        if self.headers.get("Host") != f"127.0.0.1:{s.port}" or u.path != RUECKRUF:
            return self._seite(404, sprache.t("Hier ist nichts"), sprache.t("Diese Adresse gehört zur Anmeldung in AI Code Assistant."))
        try:
            q = parse_qs(u.query, keep_blank_values=True, max_num_fields=30)
        except ValueError:
            q = {}
        ok = all(len(v) == 1 for v in q.values()) and secrets.compare_digest(
            (q.get("state") or [""])[0].encode("utf-8", "replace"), s.state.encode())
        if ok:
            with s.schloss:                                   # nur die erste gültige Antwort zählt
                ok = s.antwort is None
                if ok:
                    s.antwort = {k: v[0] for k, v in q.items()}
        if not ok:
            return self._seite(400, sprache.t("Das passt nicht zur laufenden Anmeldung"),
                               sprache.t("Bitte in AI Code Assistant noch einmal auf „Anmelden“ klicken."))
        try:
            if s.antwort.get("code"):
                self._seite(200, sprache.t("Zurück zu AI Code Assistant"),
                            sprache.t("Die Antwort ist angekommen. Ob die Anmeldung geklappt hat, steht in der App. Du kannst dieses "
                            "Fenster schließen."))
            else:
                self._seite(200, sprache.t("Nicht angemeldet"), sprache.t("Die Anmeldung wurde nicht erteilt. Du kannst dieses Fenster schließen."))
        finally:
            s.da.set()


# ------------------------------------------------------------------------------------------- Ablauf
class Ablauf:
    """Eine laufende Anmeldung. Es gibt immer nur eine."""

    def __init__(self, name: str, url: str, fertig: Callable[[], None] | None):
        self.name, self.url, self.fertig = name, url, fertig
        self.stand, self.host, self.fehler = "laeuft", "", ""
        self.stopp = threading.Event()

    def _weiter(self):
        if self.stopp.is_set():
            raise AnmeldeFehler(sprache.t("Anmeldung abgebrochen."))

    def laufen(self) -> None:
        try:
            self._anmelden()
            protokoll.LOG.info("MCP-Anmeldung bei „%s“: fertig", self.name)
            if self.fertig:
                self.fertig()
            self.stand = "fertig"
        except AnmeldeFehler as e:
            self.fehler, self.stand = str(e), "abgebrochen" if self.stopp.is_set() else "fehler"
            protokoll.LOG.info("MCP-Anmeldung bei „%s“: %s", self.name, e)
        except Exception as e:  # noqa: BLE001 – ohne Ablaufverfolgung: Sie könnte Adressen mit Codes enthalten
            self.fehler, self.stand = sprache.t("Die Anmeldung ist fehlgeschlagen ({0}).", type(e).__name__), "fehler"
            protokoll.LOG.error("MCP-Anmeldung bei „%s“: %s", self.name, type(e).__name__)

    def _anmelden(self) -> None:
        satz = _satz(self.name, self.url)
        angaben, gefordert, netz = _server_angaben(self.url)
        self._weiter()
        eigene = satz.get("client_id") or ""
        m = _anmeldeserver_waehlen(angaben, satz.get("client_issuer", "") if eigene else "", netz)
        self._weiter()
        issuer = m["issuer"]
        scope = gefordert or _scopes(angaben.get("scopes_supported"))
        if satz.get("rechte"):                           # neue Anmeldung wegen fehlender Rechte: alte behalten
            scope = list(dict.fromkeys(_scopes(satz.get("scope")) + scope + _scopes(satz.get("scope_fehlt"))))
        if scope and "offline_access" in _scopes(m.get("scopes_supported")) and "offline_access" not in scope:
            scope.append("offline_access")
        resource = angaben.get("resource") or kennung(self.url)
        geheim_, state = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
        protokoll.add_secret(geheim_)
        protokoll.add_secret(state)
        rueckruf = _Rueckruf(state)
        try:
            if eigene:
                methoden = m.get("token_endpoint_auth_methods_supported")
                nur_post = isinstance(methoden, list) and "client_secret_post" in methoden and "client_secret_basic" not in methoden
                client = {"id": eigene, "secret": satz.get("client_secret", ""),
                          "art": "client_secret_post" if nur_post else "client_secret_basic"}
                self._speichern({**satz, "client_issuer": issuer})
            else:
                client = _registrieren(m, netz, rueckruf.adresse, scope)
            self._weiter()
            felder = {"response_type": "code", "client_id": client["id"], "redirect_uri": rueckruf.adresse, "state": state,
                      "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(geheim_.encode()).digest()).rstrip(b"=").decode(),
                      "code_challenge_method": "S256", "resource": resource, **({"scope": " ".join(scope)} if scope else {}),
                      **({"prompt": "consent"} if "offline_access" in scope else {})}
            u = urlsplit(m["authorization_endpoint"])
            vorher = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k not in felder and k != "scope"]
            ziel = urlunsplit((u.scheme, u.netloc, u.path, urlencode(vorher + list(felder.items()), quote_via=quote), ""))
            self.host = u.hostname or ""
            if not webbrowser.open(ziel):
                raise AnmeldeFehler(sprache.t("Der Browser ließ sich nicht öffnen."))
            ende = time.monotonic() + ZEITLIMIT
            while not rueckruf.da.wait(0.1):
                self._weiter()
                if time.monotonic() > ende:
                    raise AnmeldeFehler(sprache.t("Keine Antwort aus dem Browser innerhalb von {0} Minuten – bitte noch einmal anmelden.", ZEITLIMIT // 60))
        finally:
            rueckruf.zu()
        self._weiter()
        q = rueckruf.antwort
        # RFC 9207: Kommt die Antwort wirklich von dem Anmeldeserver, bei dem wir gefragt haben? Erst danach auswerten.
        if q.get("iss", issuer) != issuer or ("iss" not in q and m.get("authorization_response_iss_parameter_supported") is True):
            raise AnmeldeFehler(sprache.t("Die Antwort kommt nicht vom erwarteten Anmeldeserver – Anmeldung abgebrochen."))
        if q.get("error") or not q.get("code"):
            if q.get("error") == "access_denied":
                raise AnmeldeFehler(sprache.t("Die Anmeldung wurde im Browser abgelehnt."))
            code = q.get("error") or ""
            raise AnmeldeFehler(sprache.t("Der Anmeldeserver hat abgelehnt") + (
                f" ({code})." if re.fullmatch(r"[a-z_]{1,40}", code) else "."))
        protokoll.add_secret(q["code"])
        a = _formular(m["token_endpoint"], netz, sprache.t("der Anmeldeserver"), {
            "grant_type": "authorization_code", "code": q["code"], "redirect_uri": rueckruf.adresse,
            "code_verifier": geheim_, "resource": resource}, client)
        neu = {"url": self.url, "scope": scope, **_token_lesen(a), "token_endpoint": m["token_endpoint"],
               "revocation_endpoint": m.get("revocation_endpoint") or "", "resource": resource, "netz": netz,
               "angemeldet_bei": urlsplit(issuer).hostname or ""}
        if eigene:
            neu.update(client_id=eigene, client_secret=client["secret"], client_issuer=issuer, reg_art=client["art"])
        else:
            neu.update(reg_id=client["id"], reg_secret=client["secret"], reg_art=client["art"])
        try:
            self._speichern(neu)
        except AnmeldeFehler:
            _widerrufen(neu)                                  # niemand will das frische Token mehr
            raise
        _widerrufen(satz)                                     # die vorige Anmeldung ist überholt

    def _speichern(self, satz: dict) -> None:
        """Nur ablegen, wenn die Anmeldung noch gewollt ist und der Server unverändert in der Liste steht."""
        from . import mcp
        with _ablage:
            self._weiter()
            s = next((x for x in mcp.load() if x["name"] == self.name), None)
            if not s or s.get("url") != self.url or s.get("key"):
                raise AnmeldeFehler(sprache.t("Der Eintrag wurde inzwischen geändert – bitte noch einmal anmelden."))
            if satz.get("client_id") and _satz(self.name, self.url).get("client_id") != satz["client_id"]:
                raise AnmeldeFehler(sprache.t("Die Client-ID wurde inzwischen geändert – bitte noch einmal anmelden."))
            _merken(self.name, satz)


_aktiv: Ablauf | None = None
_start = threading.Lock()


def starten(name: str, oberflaeche: bool = False, fertig: Callable[[], None] | None = None) -> Ablauf:
    """Anmeldung im Hintergrund beginnen. `oberflaeche` setzt nur der Klick auf „Anmelden“."""
    from . import mcp
    global _aktiv
    if not oberflaeche:
        raise AnmeldeFehler(sprache.t("Eine Anmeldung im Browser geht nur, wenn du in der App auf „Anmelden“ klickst – nicht aus "
                            "geplanten Aufträgen und nicht ohne Oberfläche."))
    s = next((x for x in mcp.load() if x["name"] == mcp.clean_name(name)), None)
    if not s or not s.get("url"):
        raise AnmeldeFehler(sprache.t("Diesen Server im Netz gibt es nicht mehr."))
    if s.get("key") or s.get("key_ok") is False:
        raise AnmeldeFehler(sprache.t("Für diesen Server ist ein Schlüssel gespeichert. Lösche ihn zuerst über „Bearbeiten“."))
    mcp_http.adresse_pruefen(s["url"])                        # auch von Hand geänderte Einträge
    with _start:
        if _aktiv:
            _aktiv.stopp.set()
        a = _aktiv = Ablauf(s["name"], s["url"], fertig)
    threading.Thread(target=a.laufen, daemon=True, name="MCP-Anmeldung").start()
    return a


def abbrechen(name: str) -> None:
    global _aktiv
    with _ablage, _start:
        if _aktiv and _aktiv.name == name:
            _aktiv.stopp.set()
            _aktiv = None


def abmelden(name: str) -> None:
    """Token löschen und, falls der Anbieter das anbietet, bei ihm ungültig machen. Die eigene Client-ID bleibt."""
    abbrechen(name)
    with _ablage:
        alt = _oeffnen(_roh().get(name) or "")
        _merken(name, _ohne_anmeldung(alt or {}))
    _widerrufen(alt or {})


def _client(satz: dict) -> dict:
    if satz.get("client_id"):
        return {"id": satz["client_id"], "secret": satz.get("client_secret", ""), "art": satz.get("reg_art", "")}
    return {"id": satz.get("reg_id", ""), "secret": satz.get("reg_secret", ""), "art": satz.get("reg_art", "")}


def _widerrufen(satz: dict) -> None:
    """RFC 7009, im Hintergrund und ohne Garantie: Ist der Anbieter nicht erreichbar, läuft das Token dort von selbst ab."""
    ziel = satz.get("revocation_endpoint")
    if not ziel or not (satz.get("refresh_token") or satz.get("access_token")):
        return

    def los():
        for art in ("refresh_token", "access_token"):
            if satz.get(art):
                try:
                    _formular(ziel, satz.get("netz") or "oeffentlich", sprache.t("der Anmeldeserver"),
                              {"token": satz[art], "token_type_hint": art}, _client(satz))
                except Exception:  # noqa: BLE001
                    pass
    try:
        threading.Thread(target=los, daemon=True).start()
    except RuntimeError:                                      # Programm wird gerade beendet
        pass


def oeffentlich(name: str, url: str) -> dict:
    """Zustand für die Oberfläche – nie ein Token oder Secret."""
    with _ablage:
        blob = _roh().get(name)
        d = _oeffnen(blob) if blob else {}
    login = "unlesbar" if d is None else ""
    d = d if d and d.get("url") == url else {}
    if d.get("abgelaufen"):
        login = "abgelaufen"
    elif d.get("access_token"):
        login = "rechte" if d.get("rechte") else "angemeldet"
    a = _aktiv
    lauf = {"stand": a.stand, "host": a.host, "fehler": a.fehler} if a and a.name == name and a.url == url else None
    return {"login": login, "login_bei": d.get("angemeldet_bei", ""), "client_id": d.get("client_id", ""),
            "has_client_secret": bool(d.get("client_secret")), "login_lauf": lauf}


# ------------------------------------------------------------------------------------------- Zugang für mcp_http
_erneuern: dict[str, threading.Lock] = {}


class Zugang:
    """Token für genau einen Server (Name und Adresse). Öffnet nie einen Browser."""

    def __init__(self, name: str, url: str):
        self.name, self.url = name, url
        self.gesehen: set[str] = set()                        # zum Unkenntlichmachen in Antworten

    def token(self) -> str:
        t = _satz(self.name, self.url).get("access_token") or ""
        if t:
            self.gesehen.add(t)
        return t

    def vorbereiten(self) -> None:
        """Vor einer Anfrage: ein ablaufendes Token rechtzeitig erneuern. Scheitert das, entscheidet der Server."""
        d = _satz(self.name, self.url)
        if d.get("access_token") and d.get("refresh_token") and d.get("ablauf") and d["ablauf"] - RESERVE < time.time():
            try:
                self.erneuern(d["access_token"])
            except AnmeldeFehler:
                pass

    def erneuern(self, alt: str) -> str:
        """Der Server hat `alt` abgelehnt (oder es läuft ab): neues Token oder "", wenn eine neue Anmeldung nötig ist."""
        with _ablage:
            schloss = _erneuern.setdefault(self.name, threading.Lock())
        with schloss:                                         # ein Refresh-Token gilt oft nur einmal
            d = _satz(self.name, self.url)
            if d.get("access_token") != alt:
                return self.token()                           # ein anderer Aufruf war schneller
            if not d.get("refresh_token"):
                self._abgelaufen(d)
                return ""
            a = _formular(d["token_endpoint"], d.get("netz") or "oeffentlich", sprache.t("der Anmeldeserver"), {
                "grant_type": "refresh_token", "refresh_token": d["refresh_token"], "resource": d["resource"]}, _client(d))
            if a.code in (400, 401) and _code(a) in _WEG:
                self._abgelaufen(d)
                return ""
            neu = _token_lesen(a)
            self._ersetzen(d, {**d, **neu})
            return self.token()

    def _abgelaufen(self, d: dict) -> None:
        self._ersetzen(d, {**{k: v for k, v in d.items() if k not in ("access_token", "refresh_token")}, "abgelaufen": True})

    def _ersetzen(self, alt: dict, neu: dict) -> None:
        with _ablage:
            if _satz(self.name, self.url).get("access_token") == alt.get("access_token"):   # nicht inzwischen abgemeldet
                _merken(self.name, neu)
                return
        if neu.get("access_token") and neu["access_token"] != alt.get("access_token"):
            _widerrufen(neu)

    def rechte_fehlen(self, scope: str) -> None:
        with _ablage:
            d = _satz(self.name, self.url)
            if d.get("access_token"):
                _merken(self.name, {**d, "rechte": True, "scope_fehlt": _scopes(d.get("scope_fehlt")) + _scopes(scope)})

    def abgelaufen(self) -> bool:
        return bool(_satz(self.name, self.url).get("abgelaufen"))
