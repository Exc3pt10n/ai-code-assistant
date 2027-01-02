"""Internet-Recherche für das Modell: suchen (web_search) und Seiten lesen (web_fetch).

Datenschutz: Nur die Suchanfrage bzw. die Adresse verlässt den Rechner, nie Projektcode. Standard ist
„nachfragen“: Jede Suche und jeder Seitenabruf wird vorher angezeigt. Seiten im lokalen Netz (localhost,
192.168.x.x …) sind gesperrt, damit eine manipulierte Webseite das Modell nicht auf lokale Dienste lenken kann.
"""
from __future__ import annotations

import html
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from . import mcp_http, sprache

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AI-Code-Assistant"
MAX_BYTES = 3 * 1024 * 1024
MAX_TEXT = 20000
TIMEOUT = 20                   # je Netzschritt
GESAMT = 60                    # für den ganzen Abruf – auch gegen Server, die tröpfchenweise antworten
LESEZEIT = 10                  # so lange darf das Umwandeln einer Seite in Text dauern


class WebError(Exception):
    status: int | None = None       # Antwort des Servers, wenn es eine gab


# ---------------------------------------------------------------- Sicherheit
def _blocked_host(host: str) -> str | None:
    """Grund, warum eine Adresse nicht abgerufen wird – oder None."""
    if not host:
        return sprache.t("keine Adresse")
    h = host.strip("[]").lower()
    if h in ("localhost",) or h.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        return sprache.t("Adressen im lokalen Netz sind gesperrt")
    try:
        infos = socket.getaddrinfo(h, None)
    except OSError:
        raise WebError(sprache.t("Adresse nicht gefunden: {0}", host)) from None
    for info in infos:
        if _lokal(info[4][0]):
            return sprache.t("Adressen im lokalen Netz sind gesperrt")
    return None


def enthaelt_schluessel(text: str) -> bool:
    """Steckt ein bekannter Schlüssel der App in einer Adresse oder Suche? Kurze Werte, die auch ein gewöhnliches Wort
    sein können (Kennwort „postgres“), zählen nicht – sonst wären harmlose Seiten gesperrt."""
    from . import protokoll
    bekannt = [s for s in list(protokoll._secrets) if len(s) >= 20 or re.search(r"\d", s) and re.search(r"[^\W\d]", s)]
    formen = {text, urllib.parse.unquote(text), urllib.parse.unquote(urllib.parse.unquote_plus(text))}
    return any(protokoll._TOKEN.search(t) or any(s in t for s in bekannt) for t in formen)


def enthaelt_bekannten(roh: bytes) -> bool:
    """Steckt ein gespeicherter Schlüssel in einer Datei, auch wenn sie kein lesbarer Text ist?"""
    from . import protokoll
    return any(s.encode(art, "ignore") in roh for s in list(protokoll._secrets) if len(s) >= protokoll.MIN_LEN and not s.isalpha()
               for art in ("utf-8", "utf-16-le", "utf-16-be"))


def _lokal(adresse: str) -> bool:
    ip = mcp_http.echte_adresse(adresse)
    return not ip.is_global or getattr(ip, "is_site_local", False) or ip.is_reserved or ip.is_multicast


def check_url(url: str) -> str:
    u = urllib.parse.urlparse(str(url).strip())
    if u.scheme not in ("http", "https"):
        raise WebError(sprache.t("Nur http- und https-Adressen sind erlaubt"))
    why = _blocked_host(u.hostname or "")
    if why:
        raise WebError(why)
    return urllib.parse.urlunparse(u)


class _NoLocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)                       # Weiterleitungen ins lokale Netz ebenfalls sperren
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Leitung:
    """Ein laufender Abruf: verbindet nur mit geprüften Adressen und lässt sich von außen trennen."""

    def __init__(self, should_stop=lambda: False):
        self.sock, self.grund, self._aktiv = None, "", False
        self._stop, self._fertig = should_stop, threading.Event()

    def __enter__(self):
        self._aktiv = True
        threading.Thread(target=self._wache, daemon=True).start()
        return self

    def __exit__(self, *a):
        self._fertig.set()
        self.merken(None)

    def merken(self, sock):
        """Zweiter Griff auf die Leitung: Er bleibt gültig, auch wenn TLS oder urllib den ersten übernehmen."""
        alt, self.sock = self.sock, sock.dup() if sock and self._aktiv else None
        if alt:
            alt.close()

    def _wache(self):
        ende = time.monotonic() + GESAMT
        while not self._fertig.wait(0.2):
            if not self.grund:
                self.grund = "abgebrochen" if self._stop() else \
                    sprache.t("Die Seite antwortet zu langsam") if time.monotonic() > ende else ""
            if self.grund:                              # wiederholt: eine Weiterleitung öffnet eine neue Verbindung
                try:
                    self.sock.shutdown(socket.SHUT_RDWR)
                except (OSError, AttributeError):
                    pass

    def warten(self, arbeit):
        """`arbeit` nebenher ausführen und höchstens so lange warten, wie der Abruf laufen darf. Windows bemerkt das Trennen
        nicht, solange ein Server beim Verschlüsseln nur schweigt; der Rest endet dort erst nach TIMEOUT."""
        aus: list = []

        def lauf():
            try:
                aus.append((arbeit(), None))
            except BaseException as e:                  # noqa: BLE001 – kommt unten beim Aufrufer an
                aus.append((None, e))
        t = threading.Thread(target=lauf, daemon=True)
        t.start()
        while t.is_alive():
            t.join(0.1)
            if self.grund:
                t.join(0.5)
                break
        if not aus:
            raise WebError(self.grund)
        if aus[0][1]:
            raise aus[0][1]
        return aus[0][0]

    def pruefen(self):
        if self.grund:
            raise WebError(self.grund)

    def oeffner(self):
        leitung = self

        def aufbau(conn, proxy: bool):
            leitung.pruefen()
            echt = conn._create_connection

            def neu(ziel, *a, **k):
                """Einmal auflösen, prüfen und genau damit verbinden. Sonst könnte der Name bei der Prüfung ins Internet
                und beim Verbinden auf diesen Rechner zeigen (DNS-Rebinding). Ein Proxy löst Namen selbst auf."""
                def verbinden(z):
                    s = echt(z, *a, **k)
                    leitung.merken(s)
                    return s
                if proxy or getattr(conn, "_tunnel_host", None):
                    return verbinden(ziel)
                infos = socket.getaddrinfo(ziel[0], ziel[1], 0, socket.SOCK_STREAM)
                if any(_lokal(i[4][0]) for i in infos):
                    raise WebError(sprache.t("Adressen im lokalen Netz sind gesperrt"))
                fehler: OSError = OSError(sprache.t("keine Adresse"))
                for i in infos:
                    try:
                        return verbinden((i[4][0], ziel[1]))
                    except OSError as e:
                        fehler = e
                raise fehler
            conn._create_connection = neu

        class HttpH(urllib.request.HTTPHandler):
            def http_open(self, req):
                class C(http.client.HTTPConnection):
                    def connect(c):
                        aufbau(c, req.has_proxy())
                        super().connect()
                return self.do_open(C, req)

        class HttpsH(urllib.request.HTTPSHandler):
            def https_open(self, req):
                class C(http.client.HTTPSConnection):
                    def connect(c):
                        aufbau(c, False)
                        super().connect()
                return self.do_open(C, req, context=ssl.create_default_context())
        return urllib.request.build_opener(HttpH, HttpsH, _NoLocalRedirect)


def _open(req: urllib.request.Request, leitung: _Leitung | None = None):
    return (leitung or _Leitung()).oeffner().open(req, timeout=TIMEOUT)


def _read(resp) -> bytes:
    data = resp.read(MAX_BYTES + 1)
    return data[:MAX_BYTES]


# ---------------------------------------------------------------- HTML → Text
class _TextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "button", "iframe",
            "template", "select"}
    BLOCK = {"p", "div", "section", "article", "main", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "pre", "blockquote", "table", "ul", "ol", "dd", "dt", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.pre = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "pre":
            self.pre += 1
            self.out.append("\n```\n")
        elif tag in ("h1", "h2", "h3"):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.out.append("\n```\n")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self.skip:
            return
        self.out.append(data if self.pre else re.sub(r"\s+", " ", data))

    def text(self) -> str:
        t = "".join(self.out)
        t = "\n".join(z.rstrip(" \t") for z in t.split("\n"))    # kein Suchmuster: das bräuchte quadratisch Zeit
        t = re.sub(r"\n{3,}", "\n\n", t)
        return t.strip()


def html_to_text(doc: str) -> tuple[str, str]:
    p = _TextParser()
    try:
        ende = time.monotonic() + LESEZEIT
        for i in range(0, len(doc), 65536):            # stückweise: kaputtes HTML kann den Parser sehr lange beschäftigen
            p.feed(doc[i:i + 65536])
            if time.monotonic() > ende:
                break
        else:
            if len(p.rawdata) < 65536:
                p.close()
    except Exception:  # noqa: BLE001 – kaputtes HTML: was bis dahin gelesen wurde, reicht
        pass
    return p.title.strip(), p.text()


# ---------------------------------------------------------------- Seite lesen
_ZEICHENSATZ = re.compile(r"utf[-_]?(?:8|16|32)(?:[-_]?[lb]e)?|(?:us-)?ascii|iso[-_]?8859[-_]?\d+|latin[-_]?\d+|(?:windows|cp|ibm)[-_]?\d+|"
                          r"koi8[-_]?[rut]|gb(?:k|2312|18030)|big5(?:[-_]?hkscs)?|euc[-_]?(?:jp|kr)|shift[-_]?jis|"
                          r"iso-2022-(?:jp|kr)|macintosh|tis-620", re.I)


def _json_antwort(roh: bytes):
    try:
        return json.loads(roh.decode("utf-8", errors="replace"))
    except RecursionError:
        raise WebError(sprache.t("Die Antwort ist zu tief verschachtelt")) from None


_GH_LINK = re.compile(r"_url$|^(?:_links|node_id|gravatar_id|reactions|permissions|performed_via_github_app)$")
_GH_BEHALTEN = {"html_url", "download_url", "browser_download_url", "clone_url"}
GH_HINWEIS = "[AI Code Assistant left out link, id and permission fields that GitHub adds to every entry.]\n"


def _github_kurz(d):
    """Antwort der GitHub-API ohne Beiwerk. Gesehen 28.12.2026: Fünf Abfragen von Prüfungen und Issues füllten 370.000 von
    660.000 Zeichen einer Unterhaltung, fast alles davon Links, und jeder weitere Schritt schickte sie wieder mit."""
    if isinstance(d, list):
        return [_github_kurz(x) for x in d]
    if not isinstance(d, dict):
        return d
    if "login" in d and "node_id" in d and "avatar_url" in d and "created_at" not in d:
        return d["login"]                                   # Person nur mit Namen, ein ganzes Profil bleibt
    if "slug" in d and "client_id" in d and "permissions" in d:
        return d["slug"]                                    # GitHub-App an jeder Prüfung
    return {k: _github_kurz(v) for k, v in d.items()
            if not (_GH_LINK.search(k) and k not in _GH_BEHALTEN) and not (k == "url" and "html_url" in d)}


def _github_json(text: str) -> str:
    try:
        return GH_HINWEIS + _json_lesbar(json.dumps(_github_kurz(json.loads(text)), ensure_ascii=False))
    except (ValueError, RecursionError):
        return _json_lesbar(text)


def _json_lesbar(text: str) -> str:
    """JSON mit Zeilenumbrüchen. Sehr tief verschachteltes bleibt, wie es ist: Es würde sonst hundertfach größer."""
    teile, platz = [], 4 * len(text) + 2000
    try:
        for t in json.JSONEncoder(ensure_ascii=False, indent=1).iterencode(json.loads(text)):
            platz -= len(t)
            if platz < 0:
                return text
            teile.append(t)
    except (ValueError, RecursionError):
        return text
    return "".join(teile)


def fetch(url: str, max_chars: int = MAX_TEXT, should_stop=lambda: False, roh: bool = False, daten: dict | None = None,
          kopf: dict | None = None) -> dict:
    """roh: Text lassen, wie er kam (sonst wird HTML zu Text und JSON lesbar umbrochen). daten: als JSON mitschicken (POST).
    kopf: zusätzliche Kopfzeilen."""
    url = check_url(url)
    req = urllib.request.Request(url, None if daten is None else json.dumps(daten).encode(), headers={
                                               **({} if daten is None else {"Content-Type": "application/json"}),
                                               "User-Agent": UA, "Accept": "text/html,text/plain,application/json,*/*;q=0.5",
                                               "Accept-Language": "de,en;q=0.8" if sprache.aktuell() == "de" else "en,*;q=0.5",
                                               **(kopf or {})})
    try:
        with _Leitung(should_stop) as leitung:
            def holen():
                with _open(req, leitung) as resp:
                    return resp.headers.get("Content-Type", ""), _read(resp), resp.geturl()
            try:
                ctype, raw, final = leitung.warten(holen)
            except (OSError, http.client.HTTPException):
                leitung.pruefen()                       # selbst getrennt: den wahren Grund nennen
                raise
            leitung.pruefen()
    except WebError:
        raise
    except urllib.error.HTTPError as e:
        fehler = WebError(sprache.t("Die Seite antwortet mit Fehler {0}", e.code))
        fehler.status = e.code
        raise fehler from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        raise WebError(sprache.t("Seite nicht erreichbar: {0}", getattr(e, 'reason', e))) from None
    charset = re.search(r"charset=[\"']?([\w-]+)", ctype)
    try:
        # nur Zeichensätze echter Webseiten: „punycode“ u. Ä. rechnen bei großen Seiten minutenlang
        text = raw.decode(charset[1] if charset and _ZEICHENSATZ.fullmatch(charset[1]) else "utf-8", errors="replace")
    except (LookupError, ValueError):
        text = raw.decode("utf-8", errors="replace")
    if "pdf" in ctype:
        raise WebError(sprache.t("PDF-Dateien kann AI Code Assistant nicht lesen"))
    title = ""
    if roh:
        pass
    elif "html" in ctype or text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        title, text = html_to_text(text)
    elif "json" in ctype:
        text = (_github_json if urllib.parse.urlparse(final).hostname == "api.github.com" else _json_lesbar)(text)
    short = len(text) > max_chars
    return {"url": final, "title": title, "text": text[:max_chars], "shortened": short}


# ---------------------------------------------------------------- Suchen
class _DdgParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[dict] = []
        self._cur: dict | None = None
        self._field = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "a" and "result__a" in cls.split():
            self._cur = {"title": "", "url": _ddg_target(a.get("href", "")), "snippet": ""}
            self.results.append(self._cur)
            self._field = "title"
        elif tag in ("a", "div") and "result__snippet" in cls.split() and self._cur is not None:
            self._field = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "div"):
            self._field = None

    def handle_data(self, data):
        if self._cur is not None and self._field:
            self._cur[self._field] += data


def _ddg_target(href: str) -> str:
    if "uddg=" in href:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        return (q.get("uddg") or [href])[0]
    return "https:" + href if href.startswith("//") else href


def parse_ddg(doc: str) -> list[dict]:
    p = _DdgParser()
    p.feed(doc)
    out = []
    for r in p.results:
        url = r["url"]
        if not url.startswith("http") or "duckduckgo.com/y.js" in url:   # Anzeigen überspringen
            continue
        out.append({"title": html.unescape(r["title"]).strip(), "url": url,
                    "snippet": re.sub(r"\s+", " ", html.unescape(r["snippet"])).strip()})
    return out


def _error_text(e: urllib.error.HTTPError) -> str:
    """Die Begründung eines Dienstes aus der Fehlerantwort holen (z. B. {"error": "…"}), kurz und einzeilig."""
    try:
        raw = e.read(4000).decode("utf-8", errors="replace")
    except Exception:
        return ""
    try:
        d = json.loads(raw)
        raw = str(d.get("error") or d.get("message") or d.get("detail") or "") if isinstance(d, dict) else ""
    except (ValueError, RecursionError):
        if "<" in raw:          # HTML-Fehlerseite: nicht anzeigen
            return ""
    return re.sub(r"\s+", " ", raw).strip()[:200]


class SearchBlocked(WebError):
    pass


# Lokale Websuche über das unsichtbare Browserfenster (setzt __main__.py, wenn ein natives Fenster läuft)
BROWSER = None


def search(query: str, n: int = 6, searxng_url: str = "", ollama_key: str = "",
           ollama_api: str = "https://ollama.com", engine: str = "bing",
           should_stop=lambda: False) -> tuple[list[dict], str]:
    """Suchen. Reihenfolge: eigener SearXNG-Server, Ollama-Websuche (Schlüssel), Browser-Suche (Edge-Engine,
    Suchmaschine `engine`; "aus" = nicht nutzen), sonst DuckDuckGo direkt. Liefert (Treffer, Name des Anbieters)."""
    query = str(query).strip()[:300]
    if not query:
        raise WebError(sprache.t("leere Suchanfrage"))
    if not searxng_url and not ollama_key and BROWSER is not None and engine != "aus":
        from . import browsersuche
        name = (browsersuche.ENGINES.get(engine) or browsersuche.ENGINES[browsersuche.DEFAULT_ENGINE])["name"]
        try:
            return BROWSER.search(query, n, engine, should_stop), sprache.t("{0} im Browserfenster", name)
        except browsersuche.BrowserSearchError as e:
            if should_stop():
                raise WebError(str(e)) from e
            try:                                            # Fenster klemmt o. ä. → direkt bei DuckDuckGo
                return search(query, n, ollama_api=ollama_api, engine="aus")
            except WebError:
                raise WebError(str(e)) from e
    try:
        if searxng_url:
            base = searxng_url.rstrip("/")
            req = urllib.request.Request(f"{base}/search?" + urllib.parse.urlencode({"q": query, "format": "json"}),
                                         headers={"User-Agent": UA})
            # Eigener Server, auch lokal erlaubt; auf diesem Rechner nie über einen Proxy, sonst läse der die Suche mit
            proxy = [urllib.request.ProxyHandler({})] if mcp_http.eigener_rechner(urllib.parse.urlsplit(base).hostname) else []
            with urllib.request.build_opener(*proxy).open(req, timeout=TIMEOUT) as resp:
                data = _json_antwort(_read(resp))
            res = [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
                   for r in data.get("results", [])]
            who = "SearXNG"
        elif ollama_key:
            req = urllib.request.Request(ollama_api.rstrip("/") + "/api/web_search",
                                         data=json.dumps({"query": query, "max_results": min(10, n)}).encode(),
                                         headers={"Content-Type": "application/json", "User-Agent": UA})
            req.add_unredirected_header("Authorization", f"Bearer {ollama_key}")     # nie an eine Weiterleitung
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = _json_antwort(_read(resp))
            res = [{"title": r.get("title", ""), "url": r.get("url", ""),
                    "snippet": re.sub(r"\s+", " ", r.get("content", ""))[:400]} for r in data.get("results", [])]
            who = "Ollama-Websuche"
        else:
            body = urllib.parse.urlencode({"q": query}).encode()
            req = urllib.request.Request("https://html.duckduckgo.com/html/", data=body,
                                         headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
            with _open(req) as resp:
                doc = _read(resp).decode("utf-8", errors="replace")
            res = parse_ddg(doc)
            if not res and ("anomaly" in doc.lower() or "challenge" in doc.lower()):
                raise SearchBlocked(sprache.t("DuckDuckGo blockiert gerade automatische Suchanfragen. Im App-Fenster unter Windows "
                                    "sucht AI Code Assistant stattdessen im Browserfenster (⚙ → Internet → "
                                    "Suchmaschine)."))
            who = "DuckDuckGo"
    except WebError:
        raise
    except urllib.error.HTTPError as e:
        reason = _error_text(e)
        if ollama_key and not searxng_url:
            if e.code in (401, 403):
                raise WebError(sprache.t("Die Ollama-Websuche lehnt den Schlüssel ab (⚙ → Internet)")
                               + (f": {reason}" if reason else "")) from None
            if e.code == 402:
                raise WebError(sprache.t("Ollama lehnt die Websuche ab: Für dein Konto ist gerade kein Suchkontingent frei "
                               "(Fehler 402)") + (sprache.t(" – Ollama meldet: „{0}“", reason) if reason else "")
                               + sprache.t(". Prüfe dein Konto auf ollama.com (Settings).")) from None
            if e.code == 429:
                raise WebError(sprache.t("Zu viele Suchanfragen an Ollama in kurzer Zeit (Fehler 429) – bitte etwas warten")) from None
        raise WebError(sprache.t("Suche nicht erreichbar (Fehler {0})", e.code) + (f": {reason}" if reason else "")) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise WebError(sprache.t("Suche nicht erreichbar: {0}", getattr(e, 'reason', e))) from None
    return [r for r in res if r["url"]][:n], who
