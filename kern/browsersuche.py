"""Lokale Websuche über ein unsichtbares Browserfenster (Edge-Engine/WebView2 unter Windows).

Ablauf: Suchseite der gewählten Suchmaschine im versteckten Fenster laden, die Treffer aus der fertig
geladenen Seite lesen, Weiterleitungs-Links auflösen. Erscheint ein „Bist du ein Mensch?“-Test oder eine
Cookie-Abfrage, wird das Fenster sichtbar, bis du sie erledigt hast; danach verschwindet es wieder.

Kein Schlüssel, keine Kosten. Die Suchmaschinen sehen eine normale Browser-Suche mit eigenem Profil
(Cookies bleiben erhalten, damit die Cookie-Abfrage nur einmal kommt). Ins Internet gehen nur Suchbegriffe.

Das Fenster selbst stellt __main__.py bereit (pywebview); dieses Modul kennt nur eine kleine Schnittstelle
mit load(url), eval(js) -> str, show(), hide(). Dadurch lässt sich alles ohne echtes Fenster testen.
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import urllib.parse

from . import sprache

ENGINES = {
    "bing": {"name": "Bing", "url": "https://www.bing.com/search?q={q}", "deutsch": "&setlang=de"},
    "google": {"name": "Google", "url": "https://www.google.com/search?q={q}", "deutsch": "&hl=de"},
    "duckduckgo": {"name": "DuckDuckGo", "url": "https://duckduckgo.com/?q={q}", "deutsch": "&kl=de-de"},
    "ecosia": {"name": "Ecosia", "url": "https://www.ecosia.org/search?q={q}"},
}
DEFAULT_ENGINE = "bing"

# Liest die Treffer aus der geladenen Seite. Erst die bekannten Bausteine der vier Suchmaschinen, sonst
# allgemein: Überschriften (h2/h3) mit Link auf eine fremde Seite.
EXTRACT_JS = r"""(() => {
  const host = location.hostname.replace(/^www\./, "");
  const txt = (e) => (e ? (e.innerText || e.textContent || "") : "").replace(/\s+/g, " ").trim();
  const out = [], seen = new Set();
  const add = (a, title, snip) => {
    if (!a || !a.href || !/^https?:/.test(a.href) || seen.has(a.href)) return;
    title = (title || txt(a)).slice(0, 200);
    if (!title) return;
    seen.add(a.href);
    out.push({ title, url: a.href, snippet: snip.slice(0, 400) });
  };
  const rules = [
    ["#b_results > li.b_algo", "h2 a", ".b_caption p, .b_lineclamp2, .b_lineclamp3, .b_lineclamp4, .b_algoSlug, p"],
    ["#rso div.MjjYud, #search div.g", "a:has(h3)", ".VwiC3b, [data-sncf], .IsZvec"],
    ["article[data-testid=result]", "a[data-testid=result-title-a]", "[data-result=snippet]"],
    ["[data-test-id=mainline-result-web], .result.web-result", "a.result__link, a[data-test-id=result-link], a.result-title",
     "[data-test-id=web-result-description], .result__description, .result-snippet"],
  ];
  for (const [box, link, snip] of rules) {
    for (const b of document.querySelectorAll(box)) {
      const a = b.querySelector(link);
      const h = a && a.querySelector("h2, h3");
      add(a, txt(h) || txt(a), txt(b.querySelector(snip)));
    }
  }
  if (!out.length) {
    for (const h of document.querySelectorAll("main h2, main h3, #main h2, #main h3, body h2, body h3")) {
      const a = h.closest("a") || h.querySelector("a");
      if (!a || !a.hostname || a.hostname.replace(/^www\./, "").endsWith(host)) continue;
      const box = a.closest("li, article") || (a.parentElement && a.parentElement.parentElement);
      const t = txt(h);
      add(a, t, box ? txt(box).replace(t, "").trim() : "");
    }
  }
  const body = (document.body ? (document.body.innerText || "") : "").slice(0, 4000).toLowerCase();
  const blocked = /\/sorry\/|captcha|\/challenge|\/home-error\//.test(location.href)
    || !!document.querySelector("#captcha-form, #b_captcha, iframe[src*=captcha], iframe[src*=challenge], #challenge-form, .anomaly-modal__modal")
    || /(unusual traffic|ungewöhnlichen datenverkehr|are you a human|bist du ein mensch|sind sie ein mensch|verify you are human|bestätige, dass du ein mensch|bestätigen sie, dass sie ein mensch|select all squares|one last step)/.test(body);
  const consent = /(^|\.)consent\.|\/consent/.test(location.href);
  return JSON.stringify({ blocked, consent, ready: document.readyState, url: location.href, results: out });
})()"""



def _engine_host(host: str) -> bool:
    host = host.lower()
    return host.endswith(("bing.com", "duckduckgo.com", "ecosia.org", "msn.com")) \
        or host.startswith("google.") or ".google." in host


class BrowserSearchError(Exception):
    pass


def search_url(engine: str, query: str) -> str:
    e = ENGINES.get(engine) or ENGINES[DEFAULT_ENGINE]
    # Auf Deutsch deutsche Treffer bevorzugen; sonst entscheidet die Suchmaschine nach der Sprache des Systems
    return e["url"].format(q=urllib.parse.quote_plus(query)) + (e.get("deutsch", "") if sprache.aktuell() == "de" else "")


def resolve_link(url: str) -> str:
    """Weiterleitungs-Links der Suchmaschinen in die eigentliche Adresse auflösen."""
    try:
        p = urllib.parse.urlsplit(url)
        qs = urllib.parse.parse_qs(p.query)
        host = p.hostname or ""
        if host.endswith("bing.com") and p.path.startswith("/ck/") and qs.get("u"):
            u = qs["u"][0]
            if u.startswith("a1"):
                u = u[2:]
                return base64.urlsafe_b64decode(u + "=" * (-len(u) % 4)).decode("utf-8", errors="replace")
        if host.startswith("www.google.") or host.startswith("google."):
            if p.path == "/url":
                return (qs.get("q") or qs.get("url") or [url])[0]
        if host.endswith("duckduckgo.com") and p.path.startswith("/l/") and qs.get("uddg"):
            return qs["uddg"][0]
    except Exception:  # noqa: BLE001 – kaputter Link → unverändert
        pass
    return url


def normalize(raw: list[dict], n: int = 6) -> list[dict]:
    """Treffer bereinigen: Weiterleitungen auflösen, Links der Suchmaschine selbst und Doppelte entfernen."""
    out, seen = [], set()
    for r in raw or []:
        url = resolve_link(str(r.get("url", "")))
        if not url.startswith(("http://", "https://")):
            continue
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        if _engine_host(host):
            continue
        key = url.rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        title = " ".join(str(r.get("title", "")).split())[:200]
        snippet = " ".join(str(r.get("snippet", "")).split())
        if snippet.startswith(title):
            snippet = snippet[len(title):].strip()
        snippet = re.sub(r"\s*(Mehr lesen|Weiterlesen|Read more)$", "", snippet)
        out.append({"title": title or url, "url": url, "snippet": snippet[:400]})
        if len(out) >= n:
            break
    return out


class BrowserSearch:
    """Sucht über ein Browserfenster. window: Objekt mit load(url) -> bool (geladen), eval(js) -> str|None,
    show(), hide(). notify(text): Hinweis an die Oberfläche (z. B. „Bitte im Suchfenster bestätigen“)."""

    def __init__(self, window, notify=None, load_timeout: float = 20, result_wait: float = 8,
                 human_wait: float = 180, poll: float = 0.5):
        self.window = window
        self.notify = notify or (lambda text: None)
        self.load_timeout = load_timeout
        self.result_wait = result_wait
        self.human_wait = human_wait
        self.poll = poll
        self.lock = threading.Lock()

    def _read(self) -> dict:
        try:
            raw = self.window.eval(EXTRACT_JS)
        except Exception as e:  # noqa: BLE001 – Fenster zu/abgestürzt
            raise BrowserSearchError(sprache.t("Suchfenster antwortet nicht ({0})", e)) from e
        if isinstance(raw, dict):
            return raw
        try:
            return json.loads(raw or "{}")
        except (TypeError, ValueError):
            return {}

    def search(self, query: str, n: int = 6, engine: str = DEFAULT_ENGINE,
               should_stop=lambda: False) -> list[dict]:
        name = (ENGINES.get(engine) or ENGINES[DEFAULT_ENGINE])["name"]
        with self.lock:
            if not self.window.load(search_url(engine, query), self.load_timeout):
                raise BrowserSearchError(sprache.t("{0} hat nicht rechtzeitig geantwortet", name))
            end = time.time() + self.result_wait
            state = {}
            while True:
                state = self._read()
                res = normalize(state.get("results") or [], n)
                if res:
                    return res
                if state.get("blocked") or state.get("consent") or time.time() > end or should_stop():
                    break
                time.sleep(self.poll)
            if not (state.get("blocked") or state.get("consent")):
                return []                                   # Seite geladen, aber nichts gefunden
            # Mensch gefragt: Fenster zeigen und warten, bis Treffer da sind
            what = sprache.t("eine Cookie-Abfrage") if state.get("consent") and not state.get("blocked") else \
                sprache.t("eine Prüfung „Bist du ein Mensch?“")
            self.notify(sprache.t("{0} zeigt {1}. Bitte im Fenster „Websuche“ bestätigen – danach geht es automatisch weiter.", name, what))
            self.window.show()
            try:
                end = time.time() + self.human_wait
                while time.time() < end and not should_stop():
                    time.sleep(max(self.poll, 1.0))
                    state = self._read()
                    res = normalize(state.get("results") or [], n)
                    if res:
                        return res
                    if not (state.get("blocked") or state.get("consent")) and state.get("ready") == "complete":
                        # Abfrage erledigt, aber auf einer anderen Seite gelandet → Suche neu laden
                        self.window.load(search_url(engine, query), self.load_timeout)
            finally:
                self.window.hide()
            raise BrowserSearchError(sprache.t("{0}: Prüfung nicht bestätigt – Suche abgebrochen", name))


class WebviewWindow:
    """Das Suchfenster mit pywebview (unter Windows: Edge WebView2). Wird beim ersten Suchen angelegt."""

    TITLE = "Websuche – AI Code Assistant"

    def __init__(self, webview):
        self.webview = webview
        self.win = None
        self.loaded = threading.Event()
        self.quitting = False

    def _on_loaded(self, *_):
        self.loaded.set()

    def _on_closing(self, *_):
        if self.quitting:
            return True
        try:                                                # Schließen per X → nur verstecken
            self.win.hide()
        except Exception:  # noqa: BLE001
            pass
        return False

    def load(self, url: str, timeout: float) -> bool:
        self.loaded.clear()
        if self.win is None:
            self.win = self.webview.create_window(self.TITLE, url, hidden=True, width=1000, height=760)
            self.win.events.loaded += self._on_loaded
            self.win.events.closing += self._on_closing
        else:
            self.win.load_url(url)
        return self.loaded.wait(timeout)

    def eval(self, js: str):
        return self.win.evaluate_js(js)

    def show(self):
        self.win.show()
        try:
            self.win.restore()
        except Exception:  # noqa: BLE001
            pass

    def hide(self):
        self.win.hide()

    def close(self):
        self.quitting = True
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:  # noqa: BLE001
                pass
