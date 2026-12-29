"""Anmeldedaten für Websites und Schnittstellen: sicher speichern und damit anfragen, ohne dass das Modell sie sieht.

Der Nutzer trägt Adresse, Benutzer und Passwort (oder Schlüssel) einmal in den Einstellungen ein. Das Modell kennt davon nur
Name, Adresse und Art. Es nennt den Namen, und die App setzt die Anmeldung selbst in die Anfrage ein.

Sicherheit:
- Passwörter liegen im Datenordner, unter Windows mit DPAPI verschlüsselt (geheim.py). Geht das dort nicht, wird nicht gespeichert.
- Eine Anmeldung geht nur an die eingetragene Adresse. Weiterleitungen folgt die App nur beim Abrufen und nur auf demselben Server.
- `http://` ohne Verschlüsselung nur für den eigenen Rechner. Dort antwortet nur, was wirklich hier läuft.
- Schickt der Server das Passwort zurück, wird es ersetzt, bevor das Modell die Antwort bekommt.
- Vor jeder Anfrage wird gefragt (tools.py); „immer erlauben“ gibt es nur für das Abrufen.
"""
from __future__ import annotations

import base64
import functools
import html
import http.client
import json
import mimetypes
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import geheim, mcp_http, protokoll, sprache, web
from .config import data_dir, privat_schreiben

TOOL = "login_request"
ZEITLIMIT = 30
MAX_TEXT = 12000               # Zeichen einer Antwort, die ans Modell gehen
MAX_WEITER = 3
MAX_DATEI = 25 * 2**20
MIN_VERBERGEN = 4              # kürzere Passwörter kämen in jedem Text vor
LESEN = ("GET", "HEAD")
METHODEN = LESEN + ("POST", "PUT", "PATCH", "DELETE")

ARTEN = {
    "wordpress": {"label": "WordPress (Anwendungspasswort)", "modell": "WordPress REST API"},
    "basic": {"label": "Benutzer und Passwort", "modell": "HTTP API, user and password"},
    "token": {"label": "Zugangsschlüssel (Bearer)", "modell": "HTTP API, access token"},
    "kopfzeile": {"label": "Schlüssel in eigener Kopfzeile", "modell": "HTTP API, key header"},
}
FELDER = ("name", "type", "url", "user", "header", "enabled")
_KOPFNAME = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,60}")
_KOPF_GESPERRT = {"host", "connection", "content-length", "content-type", "transfer-encoding", "upgrade", "te", "expect"}

_lock = threading.RLock()
_bekannt: set[str] = set()     # Formen aller gespeicherten Passwörter, für `verbergen`


class ZugangFehler(Exception):
    """Verständliche Meldung für Oberfläche und Modell."""


# ------------------------------------------------------------------------------------------- Speichern
def _file() -> Path:
    return data_dir() / "zugaenge.json"


def clean_name(name) -> str:
    return re.sub(r"[^\w.-]", "_", str(name or "").strip())[:40].strip("_")


def _norm(e: dict) -> dict:
    art = str(e.get("type") or "")
    if art not in ARTEN:
        raise ValueError(sprache.t("Bitte die Art der Anmeldung wählen."))
    out = {k: str(e.get(k) or "").strip() for k in ("url", "user", "header")}
    out.update(name=clean_name(e.get("name")), type=art, password=str(e.get("password") or ""), enabled=e.get("enabled", True) is not False)
    if art not in ("wordpress", "basic"):
        out["user"] = ""
    if art != "kopfzeile":
        out["header"] = ""
    return out


def _roh() -> list[dict]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        d = []
    except (OSError, ValueError) as e:              # nicht überschreiben, was gerade nur nicht lesbar ist
        raise ZugangFehler(sprache.t("Die gespeicherten Anmeldedaten lassen sich nicht lesen: {0}", _file())) from e
    return [e for e in d if isinstance(e, dict)] if isinstance(d, list) else []


def _schreiben(d: list[dict]) -> None:
    privat_schreiben(_file(), json.dumps(d, indent=1, ensure_ascii=False))


def _kerne(e: dict) -> set[str]:
    """Das Passwort selbst und was daraus für die Anmeldung wird, jeweils unverschlüsselt geschrieben."""
    p = e["password"]
    if len(p) < MIN_VERBERGEN:
        return set()
    out = {p, base64.b64encode(p.encode()).decode()}
    if e["type"] in ("token", "kopfzeile") and mcp_http._SCHEMA.match(p) and len(teile := p.split(None, 1)) == 2:
        out.add(teile[1].strip())                   # „Bearer abc“ ist eingetragen, die Seite zeigt nur „abc“
        if teile[0].lower() == "basic":
            try:
                paar = base64.b64decode(teile[1].strip(), validate=True).decode("utf-8")
                out |= {paar, paar.partition(":")[2]}
            except ValueError:
                pass
    if e["type"] == "wordpress":                    # WordPress ignoriert die Leerzeichen darin
        out.add("".join(p.split()))
    if e["user"]:
        out |= {base64.b64encode(f"{e['user']}:{x}".encode()).decode() for x in (p, "".join(p.split()))}
    return {x for x in out if len(x) >= MIN_VERBERGEN}


def _formen(e: dict) -> set[str]:
    """Übliche Schreibweisen, für den schnellen Vergleich in Ausgaben, Protokoll und Adressen."""
    out = _kerne(e)
    for x in list(out):
        prozent = urllib.parse.quote(x, safe="")
        out |= {prozent, urllib.parse.quote_plus(x), re.sub(r"%..", lambda m: m[0].lower(), prozent), x.replace("/", "\\/"),
                html.escape(x), html.escape(x, quote=False)}
    return out | {json.dumps(x, ensure_ascii=a)[1:-1] for x in out for a in (True, False)}


_NAMEN = {"&": "amp", "<": "lt", ">": "gt", '"': "quot", "'": "apos"}


@functools.lru_cache(maxsize=64)
def _suchmuster(kerne: frozenset[str]) -> re.Pattern:
    """Findet das Passwort auch, wenn einzelne Zeichen anders geschrieben sind: \\/ und \\u0026 aus JSON, &amp; aus HTML, %2f aus Adressen."""
    def zeichen(c: str) -> str:
        if c.isascii() and c.isalnum():             # diese schreibt niemand um
            return c
        n, varianten = ord(c), [re.escape(c), rf"\\{{1,7}}{re.escape(c)}"]
        utf16 = c.encode("utf-16-be").hex()
        varianten.append("".join(rf"\\{{1,7}}u(?i:{utf16[i:i + 4]})" for i in range(0, len(utf16), 4)))
        varianten.append("".join(rf"%(?:25)?(?i:{b:02x})" for b in c.encode()))
        varianten.append(rf"&(?:amp;)?#(?:0*{n}|[xX]0*(?i:{n:x}));")
        if c in _NAMEN:
            varianten.append(rf"&(?:amp;)?{_NAMEN[c]};")
        if c == " ":
            varianten.append(r"\+")
        return "(?:" + "|".join(sorted(varianten, key=len, reverse=True)) + ")"
    return re.compile("|".join("".join(map(zeichen, k)) for k in sorted(kerne, key=len, reverse=True)) or r"(?!)")


def _anmelden(e: dict) -> None:
    formen = _formen(e)
    _bekannt.update(formen)
    for f in formen or {e["password"]}:
        protokoll.add_secret(f)


def load() -> list[dict]:
    """Alle Anmeldungen mit entschlüsseltem Passwort. password_ok False: auf diesem PC nicht zu entschlüsseln."""
    out = []
    for roh in _roh():
        try:
            e = _norm(roh)
        except ValueError:
            continue
        e["password"], e["password_ok"] = geheim.unprotect(e["password"])
        _anmelden(e)
        out.append(e)
    return out


def public() -> list[dict]:
    """Für die Oberfläche: nie das Passwort, nur ob eins gespeichert ist."""
    return [{**{k: e[k] for k in FELDER}, "label": sprache.t(ARTEN[e["type"]]["label"]), "has_password": bool(e["password"]),
             "password_ok": e["password_ok"]} for e in load()]


def prepare(entry: dict) -> dict:
    """Eingabe aus der Oberfläche prüfen. Leeres Passwort = gespeichertes behalten, aber nur für denselben Server und Benutzer,
    sonst ginge es an jemand anderen."""
    new = _norm(entry)
    if not new["name"]:
        raise ValueError(sprache.t("Bitte einen Namen angeben, z. B. mein_blog."))
    new["url"] = mcp_http.adresse_pruefen(new["url"]).split("?", 1)[0].rstrip("/")
    if new["type"] == "wordpress":                  # aus der Adresszeile kopiert
        new["url"] = re.sub(r"/(?:wp-admin|wp-login\.php|wp-json)(?:/.*)?$", "", new["url"])
    old = next((e for e in load() if e["name"] == clean_name(entry.get("old_name") or new["name"])), None)
    if not new["password"] and old and all(old[k] == new[k] for k in ("type", "user", "header")) \
            and mcp_http.herkunft(old["url"]) == mcp_http.herkunft(new["url"]):
        new["password"] = old["password"]
    if new["type"] in ("wordpress", "basic"):
        if not new["user"] or ":" in new["user"]:
            raise ValueError(sprache.t("Bitte den Benutzer angeben (ohne Doppelpunkt)."))
        if re.search(r"[\x00-\x1f\x7f]", new["user"] + new["password"]):
            raise ValueError(sprache.t("Benutzer und Passwort dürfen keinen Zeilenumbruch enthalten."))
    else:
        new["password"] = mcp_http.schluessel_pruefen(new["password"])
    if new["type"] == "kopfzeile" and (not _KOPFNAME.fullmatch(new["header"]) or new["header"].lower() in _KOPF_GESPERRT):
        raise ValueError(sprache.t("Bitte den Namen der Kopfzeile angeben, z. B. X-API-Key."))
    if not new["password"]:
        raise ValueError(sprache.t("Bitte das Passwort oder den Schlüssel eingeben."))
    new["password_ok"] = True
    return new


def _fertig(e: dict) -> dict:
    return {**{k: e[k] for k in FELDER}, "password": geheim.protect(e["password"], klartext_ok=False)}


def upsert(entry: dict) -> dict:
    with _lock:
        new = prepare(entry)
        old_name = clean_name(entry.get("old_name") or new["name"])
        d = _roh()
        if old_name != new["name"] and any(clean_name(e.get("name")) == new["name"] for e in d):
            raise ValueError(sprache.t("Es gibt schon eine Anmeldung mit dem Namen „{0}“.", new["name"]))
        d = [e for e in d if clean_name(e.get("name")) not in (old_name, new["name"])] + [_fertig(new)]
        _anmelden(new)
        _schreiben(d)
    return new


def set_enabled(name: str, on: bool) -> None:
    with _lock:
        d = _roh()
        for e in d:
            if clean_name(e.get("name")) == name:
                e["enabled"] = bool(on)
        _schreiben(d)


def remove(name: str) -> None:
    with _lock:
        _schreiben([e for e in _roh() if clean_name(e.get("name")) != name])


def verbergen(text: str) -> str:
    """Gespeicherte Passwörter in Ausgaben unkenntlich machen. Kurze und solche, die auch ein gewöhnliches Wort sein können, bleiben:
    Mit dem Passwort „wordpress“ wäre sonst jede Ausgabe unleserlich."""
    for f in sorted(_bekannt, key=len, reverse=True):
        if len(f) >= 20 or len(f) >= protokoll.MIN_LEN and re.search(r"\d", f) and re.search(r"[^\W\d]", f):
            text = text.replace(f, "***")
    return text


# ------------------------------------------------------------------------------------------- Anfragen
def enabled(internet: bool = True) -> list[dict]:
    """internet False: Der Internetzugriff ist ausgeschaltet, dann bleiben nur Anmeldungen auf dem eigenen Rechner."""
    return [e for e in load() if e["enabled"] and (internet or mcp_http.eigener_rechner(urllib.parse.urlsplit(e["url"]).hostname))]


def find(name: str = "", internet: bool = True) -> dict:
    have = enabled(internet)
    if not have:
        raise ZugangFehler("no login is available (the user can add one in the settings under Erweiterungen → Anmeldedaten)")
    hit = next((e for e in have if e["name"].lower() == str(name or "").strip().lower()), None) or (have[0] if not name and len(have) == 1 else None)
    if not hit:
        raise ZugangFehler(f"unknown login '{name}'. Available: " + ", ".join(e["name"] for e in have))
    return _lesbar(hit)


def gespeichert(name: str) -> dict:
    """Für den Test in den Einstellungen, auch wenn die Anmeldung ausgeschaltet ist."""
    hit = next((e for e in load() if e["name"] == name), None)
    if not hit:
        raise ZugangFehler(sprache.t("Diese Anmeldung gibt es nicht mehr."))
    return _lesbar(hit)


def _lesbar(hit: dict) -> dict:
    if not hit["password_ok"]:
        raise ZugangFehler(sprache.t("Das Passwort für „{0}“ lässt sich hier nicht entschlüsseln – bitte in den Einstellungen neu eingeben.", hit["name"]))
    return hit


def methode(m) -> str:
    m = str(m or "GET").strip().upper()
    if m not in METHODEN:
        raise ZugangFehler("method must be one of " + ", ".join(METHODEN))
    return m


def adresse(e: dict, path: str) -> str:
    """Angabe des Modells → volle Adresse unterhalb der eingetragenen. Alles andere bekommt die Anmeldung nicht."""
    basis, path = e["url"].rstrip("/"), str(path or "").strip()
    if re.match(r"(?i)[a-z][a-z0-9+.-]*:", path) or path.startswith("//"):
        try:
            gleich = mcp_http.herkunft(path) == mcp_http.herkunft(basis)
        except ValueError:
            gleich = False
        teile = urllib.parse.urlsplit(path) if gleich else None
        vor = urllib.parse.urlsplit(basis).path
        if teile is None or teile.username is not None or vor and not (teile.path + "/").startswith(vor + "/"):
            raise ZugangFehler(f"the login '{e['name']}' is only valid for {basis}. Give a path below it.")
        path = (teile.path or "/") + (f"?{teile.query}" if teile.query else "")
    path = path.split("#", 1)[0]
    if re.search(r"[\x00-\x1f\x7f\\]", path):
        raise ZugangFehler("the path contains characters that are not allowed")
    weg, frage, query = path.partition("?")
    vor = urllib.parse.urlsplit(basis).path
    if vor and (weg == vor or weg.startswith(vor + "/")):
        weg = weg[len(vor):]
    weg = "/" + weg.lstrip("/")
    klar = weg
    for _ in range(3):                              # auch doppelt verschlüsselt: %252e
        klar = urllib.parse.unquote(klar)
    if ".." in re.split(r"[/\\;]", klar):
        raise ZugangFehler("the path must not contain '..'")
    # PHP-Programme wie WordPress machen aus GET mit „_method=DELETE“ ein Löschen, und aus „.method“ wird dort „_method“
    for k, _v in urllib.parse.parse_qsl(query.replace(";", "&"), keep_blank_values=True):
        if re.sub(r"[^a-z]+", "_", k.strip().lower()).startswith("_method"):
            raise ZugangFehler("'_method' is not allowed in the address. Use the argument method.")
    sicher = "/%:@!$&'()*+,;=~-._"
    return basis + urllib.parse.quote(weg, safe=sicher) + (("?" + urllib.parse.quote(query, safe=sicher + "?[]")) if frage else "")


def koerper(body) -> tuple[bytes | None, str, str]:
    """→ (Bytes, Inhaltsart, Text für die Rückfrage)"""
    try:
        return _koerper(body)
    except RecursionError:
        raise ZugangFehler("body is nested too deeply") from None


def _koerper(body) -> tuple[bytes | None, str, str]:
    if body is None or body == "":
        return None, "", ""
    if isinstance(body, str):
        try:
            d = json.loads(body)
        except ValueError:
            d = None
        if not isinstance(d, (dict, list)):
            art = "application/x-www-form-urlencoded" if re.fullmatch(r"[\w.\[\]%-]+=\S*", body) else "text/plain; charset=utf-8"
            return body.encode("utf-8"), art, body
        body = d
    return json.dumps(body, ensure_ascii=False).encode("utf-8"), "application/json", json.dumps(body, ensure_ascii=False, indent=1)


# Nicht der Registrierung von Windows überlassen: Dort kann ein anderes Programm die Art geändert haben
_DATEIARTEN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif",
               ".svg": "image/svg+xml", ".pdf": "application/pdf", ".zip": "application/zip", ".mp4": "video/mp4", ".webm": "video/webm"}


def dateikopf(name: str) -> dict:
    """Kopfzeilen, mit denen eine Datei als Inhalt der Anfrage hochgeht. Der Name ohne Umlaute und Sonderzeichen: Er wird Teil der Adresse."""
    p = Path(name)
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue")):
        name = unicodedata.normalize("NFC", name).replace(a, b)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()).strip("-.") or "datei"
    return {"Content-Type": _DATEIARTEN.get(p.suffix.lower()) or mimetypes.guess_type(p.name)[0] or "application/octet-stream",
            "Content-Disposition": f'attachment; filename="{name}"'}


def _kopf(e: dict) -> dict:
    p = e["password"]
    if e["type"] in ("wordpress", "basic"):
        return {"Authorization": "Basic " + base64.b64encode(f"{e['user']}:{p}".encode()).decode()}
    if e["type"] == "kopfzeile":
        return {e["header"]: p}
    return {"Authorization": p if mcp_http._SCHEMA.match(p) else "Bearer " + p}


def _nur_hier(sock) -> None:
    if not mcp_http.eigener_rechner(sock.getpeername()[0]):
        raise ZugangFehler(sprache.t("Die Adresse zeigt nicht auf diesen Rechner."))


def _netzfehler(e: BaseException) -> str:
    g = getattr(e, "reason", None) or e
    if isinstance(g, ssl.SSLCertVerificationError):
        return sprache.t("Der Server hat kein gültiges Zertifikat. Es wurde nichts gesendet.")
    if isinstance(g, socket.gaierror):
        return sprache.t("Der Name in der Adresse ist unbekannt, oder es gibt kein Internet.")
    if isinstance(g, (TimeoutError, socket.timeout)):
        return sprache.t("Der Server antwortet nicht (Zeitlimit).")
    if isinstance(g, ConnectionRefusedError):
        return sprache.t("Unter der Adresse läuft gerade nichts.")
    return sprache.t("Der Server ist nicht erreichbar oder antwortet unverständlich ({0}).", type(g).__name__)


def _herkunft(url: str) -> tuple | None:
    try:
        return mcp_http.herkunft(url)
    except ValueError:
        return None


# Bei manchen Programmen ändert schon das Abrufen etwas: /admin.php?action=delete&id=7
_TUT = re.compile(r"delet|remov|destroy|purge|trash|revoke|uninstall|(?:de)?activat|reboot|restart|shutdown|logout|method|"
                  r"(?<![a-z])(?:action|do|cmd|command|exec|execute|run|drop|clear|reset|set|update|create|add|edit|save|write|send|start|stop|toggle|"
                  r"enable|disable|install|approve|publish|loeschen|löschen|entfernen|aendern|ändern|speichern)(?![a-z])", re.I)


def ist_wp_rest(e: dict, url: str) -> bool:
    """Schnittstelle von WordPress: Dort ändert ein Abruf nichts."""
    return e["type"] == "wordpress" and re.match(r"/wp-json(?:/|$)|/?\?rest_route=", url[len(e["url"].rstrip("/")):]) is not None


def heikel(e: dict, url: str) -> bool:
    """Klingt die Adresse danach, dass schon das Abrufen etwas ändert? Dann fragt die App jedes Mal."""
    u = urllib.parse.urlsplit(url)
    paare = urllib.parse.parse_qsl(u.query.replace(";", "&"), keep_blank_values=True)
    if ist_wp_rest(e, url):                         # „?search=delete“ ist dort nur ein Suchwort
        return any(re.search(r"method|^action$", k, re.I) for k, _ in paare)
    basis = urllib.parse.urlsplit(e["url"]).path.rstrip("/")
    return any(_TUT.search(t) for t in (urllib.parse.unquote(u.path[len(basis):]), *(x for p in paare for x in p)))


def freigabe(e: dict, url: str) -> tuple[str, str, str]:
    """Worauf sich „immer erlauben“ bezieht: bei WordPress die ganze Schnittstelle, sonst nur dieser Pfad."""
    return e["name"], e["url"], "" if ist_wp_rest(e, url) else urllib.parse.urlsplit(url).path


def _holen(a, e: dict, url: str, method: str, daten: bytes | None, inhalt: dict, frist: int) -> dict:
    from . import webansicht
    if not url.lower().startswith("https://") and not mcp_http.eigener_rechner(urllib.parse.urlsplit(url).hostname):
        raise ZugangFehler(sprache.t("Ohne https schickt die App die Anmeldung nur an den eigenen Rechner."))
    for _ in range(MAX_WEITER + 1):
        u = urllib.parse.urlsplit(url)
        if mcp_http.eigener_rechner(u.hostname):
            if (u.port or (443 if u.scheme == "https" else 80)) in webansicht.own_ports():
                raise ZugangFehler(sprache.t("Das ist AI Code Assistant selbst – die eigene Oberfläche ist hier gesperrt."))
            a.verbunden = _nur_hier
        req = urllib.request.Request(url, data=daten, method=method, headers={
            "User-Agent": "AI-Code-Assistant", "Accept": "application/json, text/*;q=0.8, */*;q=0.5", "Accept-Encoding": "identity",
            **(inhalt if daten is not None else {}), **_kopf(e)})
        try:
            resp = a.oeffner(url).open(req, timeout=frist)
        except urllib.error.HTTPError as f:
            resp = f
        with resp:
            code = resp.status if resp.status is not None else 0
            if code in (301, 302, 303, 307, 308):
                ziel = urllib.parse.urljoin(url, resp.headers.get("Location") or "")
                gleich = _herkunft(ziel) == mcp_http.herkunft(url)
                if gleich and method in LESEN:
                    neu = adresse(e, ziel)          # dieselben Grenzen wie für die erste Adresse
                    if heikel(e, neu) and not heikel(e, url):
                        raise ZugangFehler("the server redirects to an address that may change something. It was not opened.")
                    url = neu
                    continue
                raise ZugangFehler(sprache.t("Der Server leitet weiter nach {0}. Dorthin schickt die App die Anmeldung nicht. Stimmt die eingetragene "
                                             "Adresse, auch mit oder ohne „www“?", _ohne_passwort(re.sub(r"(?<=//)[^/]*@", "", ziel.split("?")[0].split("#")[0])[:300], e)))
            return {"status": code, "type": resp.headers.get("Content-Type") or "", "raw": resp.read(web.MAX_BYTES), "url": url,
                    "header": {k: resp.headers[k] for k in ("X-WP-Total", "X-WP-TotalPages", "Link", "Retry-After") if resp.headers.get(k)}}
    raise ZugangFehler(sprache.t("Der Server leitet immer wieder weiter."))


def anfragen(e: dict, method: str, url: str, body=None, stop=lambda: False, datei: tuple[str, bytes] | None = None) -> dict:
    """Anfrage mit Anmeldung → {status, text, header, url}. datei: (Name, Inhalt) statt body. Endet bei „Stopp“ und nach ZEITLIMIT, bei
    großen Dateien später."""
    if datei:
        daten, inhalt, frist = datei[1], dateikopf(datei[0]), ZEITLIMIT + len(datei[1]) // 100_000
    else:
        daten, art, _ = koerper(body)
        inhalt, frist = {"Content-Type": art}, ZEITLIMIT
    a, aus = mcp_http._Anfrage(), []

    def arbeit():
        try:
            aus.append(_holen(a, e, url, method, daten, inhalt, frist))
        except BaseException as f:  # noqa: BLE001 – kommt unten beim Aufrufer an
            aus.append(f)
        a.fertig.set()
    threading.Thread(target=arbeit, daemon=True).start()
    ende = time.monotonic() + frist
    while not a.fertig.wait(0.05):
        if stop() or time.monotonic() > ende:
            a.trennen()
            raise ZugangFehler(sprache.t("abgebrochen") if stop() else sprache.t("Der Server antwortet nicht (Zeitlimit)."))
    r = aus[0]
    if isinstance(r, ZugangFehler):
        raise r
    if isinstance(r, (OSError, http.client.HTTPException, ValueError)):
        raise ZugangFehler(_netzfehler(r)) from None
    if isinstance(r, BaseException):
        raise r
    if e["type"] == "wordpress" and "/wp-json" in url and "json" not in r["type"].lower():     # Seite ohne „schöne“ Adressen
        return {**r, "header": {}, "text": "This site does not answer JSON under /wp-json. Use /?rest_route=/wp/v2/… instead, with further values after &."}
    return {**r, "url": _ohne_passwort(r["url"], e), "text": _ohne_passwort(_als_text(r["raw"], r["type"], e), e), "header": {k: _ohne_passwort(v, e) for k, v in r["header"].items()}}


def datei_text(roh: bytes) -> str | None:
    """Inhalt einer Datei als Text für die Rückfrage, None = kein Text. Auch UTF-16 und die alte Windows-Kodierung."""
    if roh.startswith((b"\xff\xfe", b"\xfe\xff")):
        art = "utf-16"
    elif len(roh) > 3 and not len(roh) % 2 and (b"\0" in (roh[:1], roh[1:2])):
        art = "utf-16-be" if roh[:1] == b"\0" else "utf-16-le"
    else:
        art = "utf-8"
    for a in (art, "cp1252"):
        try:
            text = roh.decode(a)
        except UnicodeDecodeError:
            continue
        if not re.search(r"[\x00-\x08\x0e-\x1a\x1c-\x1f]", text):
            return text
    return None


def _als_text(roh: bytes, art: str, e: dict) -> str:
    art = art.lower()
    if roh and not re.search(r"json|text/|xml|javascript|urlencoded", art) and (art or b"\0" in roh):
        return f"[{len(roh)} bytes, {art or 'binary'}]"
    # vor dem Umwandeln verdecken: Danach können Teile des Passworts fehlen, und der Rest wäre nicht mehr zu erkennen
    text = _ohne_passwort(roh.decode("utf-8", errors="replace"), e)
    if len(roh) >= web.MAX_BYTES:                   # an der Grenze kann ein halbes Passwort stehen
        text = text[:-12 * max(map(len, _kerne(e)), default=1)]
    if "html" in art:
        titel, text = web.html_to_text(text)
        return f"{titel}\n\n{text}".strip()
    return web._json_lesbar(text) if "json" in art else text


def _ohne_passwort(text: str, e: dict) -> str:
    return _suchmuster(frozenset(_kerne(e))).sub("***", text)


def test(e: dict) -> str:
    """Anmeldung prüfen, ohne etwas zu ändern. Text für die Oberfläche oder ZugangFehler."""
    if e["type"] == "wordpress":
        return _test_wordpress(e)
    r = anfragen(e, "GET", e["url"])
    if r["status"] in (401, 403):
        raise ZugangFehler(sprache.t("Der Server lehnt die Anmeldung ab (Fehler {0}).", r["status"]))
    if r["status"] >= 400:
        return sprache.t("Der Server antwortet, unter dieser Adresse aber mit Fehler {0}. Ob die Anmeldung stimmt, zeigt sich erst bei einer Anfrage.", r["status"])
    return sprache.t("Der Server antwortet und lehnt die Anmeldung nicht ab.")


def _test_wordpress(e: dict) -> str:
    for weg in ("/wp-json/wp/v2/users/me?context=edit", "/?rest_route=/wp/v2/users/me&context=edit"):    # das zweite ohne „schöne“ Adressen
        r = anfragen(e, "GET", e["url"] + weg)
        try:
            d = json.loads(r["raw"].decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(d, dict) or not ("code" in d or "id" in d):
            continue
        if r["status"] == 200:
            rollen = ", ".join(str(x) for x in d.get("roles") or [])
            return sprache.t("Angemeldet als {0}", _ohne_passwort(str(d.get("name") or e["user"]), e)) + (f" ({rollen})" if rollen else "")
        if d.get("code") in ("incorrect_password", "invalid_username", "invalid_email", "application_passwords_disabled",
                             "application_passwords_disabled_for_user"):
            raise ZugangFehler(sprache.t("WordPress lehnt die Anmeldung ab. Gebraucht wird ein Anwendungspasswort aus deinem WordPress-Profil, nicht "
                                         "dein normales Passwort."))
        if d.get("code") == "rest_not_logged_in":
            raise ZugangFehler(sprache.t("WordPress erkennt die Anmeldung nicht. Meist stimmt der Benutzer oder das Anwendungspasswort nicht, dein normales "
                                         "Passwort geht hier nicht. Sonst erlaubt die Seite keine Anwendungspasswörter (sie brauchen https), oder der "
                                         "Webserver gibt die Kopfzeile „Authorization“ nicht weiter."))
        raise ZugangFehler(sprache.t("WordPress meldet: {0}", _ohne_passwort(str(d.get("message") or d.get("code") or r["status"]), e)[:300]))
    raise ZugangFehler(sprache.t("Unter dieser Adresse antwortet keine WordPress-Schnittstelle (REST-API)."))


# ------------------------------------------------------------------------------------------- Werkzeug
def label(a: dict) -> str:
    return sprache.t("Anfrage mit Anmeldung „{0}“: {1} {2}", a.get("login") or "", str(a.get("method") or "GET").upper(), str(a.get("path") or "")[:120])


def specs(settings) -> list[dict]:
    """Werkzeugbeschreibung, nur wenn eine Anmeldung eingetragen und eingeschaltet ist."""
    try:
        have = enabled((settings.get("web_access") or "fragen") != "aus")
    except ZugangFehler:
        return []
    if not have:
        return []
    lesen = settings.get("work_mode") == "chat"
    names = ", ".join(f"'{e['name']}' ({ARTEN[e['type']]['modell']}, {e['url']})" for e in have)
    wp = " WordPress: paths start with /wp-json/wp/v2/, e.g. posts, pages, media, plugins, settings. Add _fields=id,title,status and per_page to keep answers short. " \
         "Create posts with status draft unless the user wants them published. " + (
        "" if lesen else "Upload a picture: POST /wp-json/wp/v2/media?_fields=id,source_url&alt_text=… with file.") if any(e["type"] == "wordpress" for e in have) else ""
    props = {"login": {"type": "string", "description": f"One of: {names}"},
             "path": {"type": "string", "description": "Path below the address of the login, with query"},
             **({} if lesen else {"method": {"type": "string", "enum": list(METHODEN), "description": "Default GET"},
                                  "body": {"type": "object", "description": "JSON to send with POST, PUT, PATCH or DELETE"},
                                  "file": {"type": "string", "description": "Instead of body: file to upload, a path in the project or the name of a picture attached to the chat"}})}
    return [{"type": "function", "function": {
        "name": TOOL, "description": "Send a request to a website or API with a login the user has saved. The app adds the password itself: never ask for "
        f"it and never look for it. Logins: {names}." + ("" if lesen else " Every change is shown to the user first.") + wp,
        "parameters": {"type": "object", "properties": props, "required": ["path"] if len(have) == 1 else ["login", "path"]}}}]
