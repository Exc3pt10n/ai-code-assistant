"""Modelle von Ollama durchsuchen, mit denselben Filtern und Sortierungen wie auf ollama.com/search.

Eine Schnittstelle für diese Liste bietet Ollama nicht an, deshalb liest die App die Suchseite. Reihenfolge, Filter und
Texte kommen unverändert von dort; AI Code Assistant bewertet und empfiehlt nichts. Ollama erfährt dabei nur die
Suche und die Filter, nichts über Projekte oder den Rechner. Ändert sich der Aufbau der Seite, meldet das der Lauf
„Modellliste von Ollama“ auf GitHub (tests/test_modellsuche_echt.py).
"""
from __future__ import annotations

import re
import threading
import time
import urllib.parse
from html.parser import HTMLParser

from . import sprache, web
from .backends import is_cloud_model

SEITE = "https://ollama.com"
WO = ("", "local", "cloud")
FAEHIGKEITEN = ("tools", "thinking", "vision", "embedding", "decision")
SORTIERUNG = ("popular", "newest", "name", "price", "context")      # Ollamas Reihenfolge, das Erste ist auch dort der Standard
GROESSEN = ("", "8", "16", "32", "64", "over64")                    # GB Download
VERBRAUCH = {"low": 1, "medium": 2, "high": 3, "extra high": 4}
NAME = re.compile(r"[A-Za-z0-9][\w.-]*(?:/[A-Za-z0-9][\w.-]*)?")
# HX-Request: Ollama schickt nur die Liste statt der ganzen Seite, und nur so gibt es die Seiten ab 2.
# Accept: Wer auch JSON annimmt, bekommt bei den Fassungen nur Namen, ohne Größe und Kontext.
KOPF = {"HX-Request": "true", "Accept": "text/html"}
HALTBAR = 600           # Sekunden, damit Zurückschalten zwischen Filtern nicht jedes Mal neu lädt
MERKEN = 100

_lock = threading.Lock()
_merk: dict[str, tuple[float, object]] = {}
_MONATE = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September",
                                       "October", "November", "December"), 1)}


def _datum(text: str) -> str:
    m = re.fullmatch(r"Updated (\w+) (\d{1,2}), (\d{4})", text)
    return f"{m[3]}-{_MONATE[m[1]]:02}-{int(m[2]):02}" if m and m[1] in _MONATE else ""


class _Seite(HTMLParser):
    """Gemeinsames: Text je Element sammeln. „titel“ ist der nächste title rundherum."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.offen: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("span", "p", "h2", "div"):
            self.offen.append((tag, a.get("title", "")))
        self.start(tag, a)

    def handle_endtag(self, tag):
        # Die Seite schließt manche Elemente doppelt: nur schließen, was offen ist
        for i in range(len(self.offen) - 1, -1, -1):
            if self.offen[i][0] == tag:
                del self.offen[i:]
                break
        self.ende(tag)

    def handle_data(self, data):
        text = re.sub(r"\s+", " ", data).strip()
        if text:
            self.text(text, self.offen[-1][0] if self.offen else "", next((t for _, t in reversed(self.offen) if t), ""))


class _Liste(_Seite):
    def __init__(self):
        super().__init__()
        self.modelle: list[dict] = []
        self.weiter = self.erkannt = False
        self.m: dict | None = None

    def start(self, tag, a):
        if "data-result-count" in a:
            self.erkannt = True
        if tag == "li" and "page=" in a.get("hx-get", ""):
            self.weiter = True
        pfad = re.fullmatch(r"/(?:library/)?(.+)", a.get("href", "")) if tag == "a" else None
        if pfad and NAME.fullmatch(pfad[1]):
            self.m = {"name": pfad[1], "text": "", "faehigkeiten": [], "cloud": False, "stand": "", "downloads": None,
                      "varianten": None, "kontext": "", "verbrauch": 0, "groessen": []}
            self.echt = self.nach_text = False   # erst mit Überschrift ist es ein Modell und kein Link im Seitenkopf
        elif self.m and tag == "h2":
            self.echt = True
        elif self.m and tag == "p":
            self.nach_text = True
        elif self.m and (titel := a.get("title", "")):
            if titel.startswith("Updated "):
                self.m["stand"] = _datum(titel)
            elif d := re.fullmatch(r"([\d,]+) downloads?", titel):
                self.m["downloads"] = int(d[1].replace(",", ""))
            elif v := re.fullmatch(r"(.+) usage", titel, re.I):
                self.m["verbrauch"] = VERBRAUCH.get(v[1].lower(), 0)

    def ende(self, tag):
        if tag == "a" and self.m:
            if self.echt:
                self.modelle.append(self.m)
            self.m = None

    def text(self, text, tag, titel):
        m = self.m
        if not m or not self.echt or tag == "h2":
            return
        if tag == "p":
            m["text"] = (m["text"] + " " + text).strip()[:600]
        elif titel == "Context window":
            m["kontext"] = text[:12]
        elif titel or tag != "span":
            return
        elif v := re.fullmatch(r"(\d+) tags?", text):
            m["varianten"] = int(v[1])
        elif not self.nach_text:                    # vor der Beschreibung stehen die Fähigkeiten, danach die Größen
            if text == "cloud":
                m["cloud"] = True
            else:
                m["faehigkeiten"].append(text[:30])
        else:
            m["groessen"].append(text[:30])


class _Varianten(_Seite):
    def __init__(self, modell: str):
        super().__init__()
        self.modell, self.liste, self.v, self.p = modell, [], None, 0

    def start(self, tag, a):
        if tag == "input" and a.get("value", "").startswith(self.modell + ":") and "command" in a.get("class", "").split():
            name = a["value"]
            self.v, self.p = {"name": name, "gb": None, "gb_ab": None, "kontext": "", "cloud": is_cloud_model(name)}, 0
            if re.fullmatch(r"[\w./:-]+", name) and name not in {x["name"] for x in self.liste}:
                self.liste.append(self.v)
        elif tag == "p" and self.v:
            self.p += 1                          # erste Spalte: Größe (bei Cloud-Modellen Balken), zweite: Kontext

    def ende(self, tag):
        pass

    def text(self, text, tag, titel):
        if tag != "p" or not self.v:
            return
        if self.p == 1:
            gb = [round(float(z) * {"KB": 1e-6, "MB": 1e-3, "GB": 1, "TB": 1e3}[e], 2) for z, e in re.findall(r"([\d.]+)\s*([KMGT]B)", text)]
            if gb:                               # je nach Rechner lädt Ollama eine andere Fassung: „6.6GB - 9.5GB“
                self.v.update(gb=max(gb), gb_ab=min(gb))
        elif self.p == 2:
            self.v["kontext"] = text[:12]


def liste_lesen(html: str) -> dict:
    p = _Liste()
    p.feed(html)
    return {"modelle": p.modelle, "weiter": p.weiter, "erkannt": p.erkannt or bool(p.modelle)}


def varianten_lesen(html: str, modell: str) -> list[dict]:
    p = _Varianten(modell)
    p.feed(html)
    return p.liste


def _holen(pfad: str, lesen):
    with _lock:
        bis, alt = _merk.get(pfad, (0.0, None))
    if time.monotonic() < bis:
        return alt
    erg = lesen(web.fetch(SEITE + pfad, web.MAX_BYTES, roh=True, kopf=KOPF)["text"])
    with _lock:
        if len(_merk) >= MERKEN:
            _merk.clear()
        _merk[pfad] = (time.monotonic() + HALTBAR, erg)
    return erg


def _unbekannt() -> web.WebError:
    return web.WebError(sprache.t("Ollama hat den Aufbau der Modellseite geändert, die Liste lässt sich nicht lesen."))


def suchen(q: str = "", wo: str = "", faehigkeiten=(), sortierung: str = "popular", groesse: str = "", seite: int = 1) -> dict:
    """{"modelle": […], "weiter": bool}. Unbekannte Werte zählen wie nicht gewählt."""
    wo, groesse = wo if wo in WO else "", groesse if groesse in GROESSEN and wo != "cloud" else ""
    werte = [("q", str(q).strip()[:100]), ("c", wo), *(("c", f) for f in FAEHIGKEITEN if f in faehigkeiten),
             ("o", sortierung if sortierung in SORTIERUNG else SORTIERUNG[0]), ("s", groesse),
             ("page", str(seite) if seite > 1 else "")]

    def lesen(html):
        d = liste_lesen(html)
        if not d["erkannt"] and seite <= 1:      # eine leere Folgeseite ist einfach das Ende
            raise _unbekannt()
        return {"modelle": d["modelle"], "weiter": d["weiter"]}
    return _holen("/search?" + urllib.parse.urlencode([w for w in werte if w[1]]), lesen)


def varianten(modell: str) -> list[dict]:
    """Was sich von einem Modell laden lässt: [{"name", "gb", "gb_ab", "kontext", "cloud"}] in Ollamas Reihenfolge."""
    if not NAME.fullmatch(modell):
        raise web.WebError(sprache.t("Ungültiger Modellname."))

    def lesen(html):
        v = varianten_lesen(html, modell)
        if not v:
            raise _unbekannt()
        return v
    return _holen(f"/{modell}/tags" if "/" in modell else f"/library/{modell}/tags", lesen)
