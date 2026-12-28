"""HTML prüfen, ohne fremdes Programm: Verschachtelung, doppelte ids und Attribute, Barrierefreiheit.

Browser reparieren falsches HTML ohne Meldung, die Seite sieht dann nur anders aus als gedacht. Gemeldet wird, was sicher falsch ist;
Vorlagen (Jinja, PHP, Handlebars …) bleiben außen vor, weil ihr HTML erst mit den Daten entsteht."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from . import css

Fund = tuple[int, str]
VORLAGE = re.compile(r"\{%|<%|<\?(?!xml)|\{\{\s*(?:[#^/<>~-]|(?:if|else|end|range|with|block|define|template|partial)\b)|"
                     r"^\s*@(?:if|foreach|for|section|extends|model|using|yield)\b|\[%|\{(?:if|foreach|block|include)\b[^}\n]*\}", re.M)
LEER = frozenset("area base br col embed hr img input link meta param source track wbr".split())
# Diese End-Tags darf man weglassen
FREIWILLIG = frozenset("html head body li p dt dd option optgroup tr td th thead tbody tfoot colgroup caption rb rt rp rtc".split())
# Ein offener Absatz endet, sobald eines davon beginnt
BLOCK = frozenset("address article aside blockquote center details dialog dir div dl fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 "
                  "header hgroup hr main menu nav ol p pre search section table ul".split())
# Beginnt der Schlüssel, enden offene Geschwister; die Suche hält an der Grenze an
ENDET = {"li": ({"li"}, {"ul", "ol", "menu"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}),
         "option": ({"option"}, {"select", "datalist"}), "optgroup": ({"option", "optgroup"}, {"select"}),
         "tr": ({"tr", "td", "th", "caption", "colgroup"}, {"table"}), "td": ({"td", "th"}, {"tr", "table"}), "th": ({"td", "th"}, {"tr", "table"}),
         "tbody": ({"tbody", "thead", "tr", "td", "th", "caption", "colgroup"}, {"table"}),
         "tfoot": ({"tbody", "thead", "tr", "td", "th"}, {"table"}), "thead": ({"caption", "colgroup"}, {"table"}),
         "body": ({"head"}, {"html"})}
GRENZE = frozenset("button table td th caption template object svg math foreignobject".split())
FREMD = frozenset({"svg", "math"})
_GEBUNDEN = re.compile(r"^(?::|@|\[|\*|v-|x-|ng-|data-bind|data-i18n|data-lang|data-l10n|bind:|t-)")
_SCHRIFTLICH = ("aria-label", "aria-labelledby", "title")


@dataclass
class Element:
    name: str
    zeile: int
    attrs: dict[str, str]
    text: bool = False                      # hat Inhalt, der vorgelesen wird, oder bekommt ihn später
    kinder: bool = False


@dataclass
class Seite:
    ganz: bool = False                      # mit <html> oder doctype, also keine Teilseite
    vorlage: bool = False
    funde: list[Fund] = field(default_factory=list)
    ids: dict[str, int] = field(default_factory=dict)
    namen: set[str] = field(default_factory=set)
    klassen: list[tuple[str, int]] = field(default_factory=list)
    verweise: list[tuple[str, str, str, int]] = field(default_factory=list)       # (Element, Attribut, Adresse, Zeile)
    stile: list[tuple[int, str]] = field(default_factory=list)                   # Inhalt der <style>-Blöcke
    skripte: list[str] = field(default_factory=list)
    basis: bool = False


def _gebunden(attrs: dict[str, str]) -> bool:
    """Setzt ein Framework oder ein Übersetzer den Inhalt ein?"""
    return any(_GEBUNDEN.match(a) for a in attrs)


class _Leser(HTMLParser):
    def __init__(self, s: Seite):
        super().__init__(convert_charrefs=True)
        self.s = s
        self.stapel: list[Element] = []
        self.verziehen: dict[str, int] = {}                 # schon gemeldete Elemente, deren End-Tag noch kommen kann
        self.felder: list[tuple[Element, bool]] = []
        self.fuer: set[str] = set()
        self.vorlagen = 0

    # Aufbau
    def _melden(self, zeile: int, text: str) -> None:
        self.s.funde.append((zeile, text))

    def _fremd(self) -> bool:
        return any(e.name in FREMD for e in self.stapel)

    def _zu(self, e: Element) -> None:
        if e.name == "template":
            self.vorlagen -= 1
        if e.name in ("a", "button"):
            self._beschriftung(e)
        if self.stapel and e.text:
            self.stapel[-1].text = True

    def _offenes_ende(self, name: str) -> None:
        """Was `name` ohne End-Tag beendet."""
        if name in BLOCK:
            for i in range(len(self.stapel) - 1, -1, -1):
                if self.stapel[i].name in GRENZE:
                    break
                if self.stapel[i].name == "p":
                    if all(e.name in FREIWILLIG for e in self.stapel[i + 1:]):
                        while len(self.stapel) > i:
                            self._zu(self.stapel.pop())
                        self.p_beendet = name
                    break
        ziele, grenze = ENDET.get(name, ((), ()))
        for i in range(len(self.stapel) - 1, -1, -1):
            if self.stapel[i].name in grenze or not ziele:
                break
            if self.stapel[i].name in ziele and all(e.name in FREIWILLIG for e in self.stapel[i:]):
                while len(self.stapel) > i:
                    self._zu(self.stapel.pop())

    p_beendet = ""

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, True)

    def _start(self, tag: str, liste, selbst_zu: bool) -> None:
        zeile = self.getpos()[0]
        a: dict[str, str] = {}
        for n, w in liste:
            if n in a and not self.s.vorlage and re.fullmatch(r"[\w:-]+", n):
                self._melden(zeile, f'<{tag}> has the attribute "{n}" twice; browsers ignore the second one.')
            a.setdefault(n, w or "")
        fremd = self._fremd()
        if not fremd:
            if tag == "html":
                self.s.ganz = True
                if not self.s.vorlage and not (a.get("lang") or a.get("xml:lang")) and not _gebunden(a):
                    self._melden(zeile, "Accessibility: <html> has no lang attribute, so screen readers may use the wrong language.")
            self._offenes_ende(tag)
        if self.stapel:
            self.stapel[-1].kinder = True
        e = Element(tag, zeile, a)
        self._merken(e)
        if tag in LEER and not fremd or selbst_zu and (fremd or tag in FREMD):
            self._zu(e)
            return
        if selbst_zu and "-" not in tag and not self.s.vorlage and self.s.ganz:
            self._melden(zeile, f"<{tag} /> does not close the element in HTML; write <{tag}></{tag}>.")
            self._zu(e)
            return
        if selbst_zu:                                        # Teilseite eines Frameworks oder eigenes Element
            self._zu(e)
            return
        if tag == "template":
            self.vorlagen += 1
        self.stapel.append(e)

    def handle_endtag(self, tag):
        zeile = self.getpos()[0]
        if tag in LEER and not self._fremd():
            return
        i = next((i for i in range(len(self.stapel) - 1, -1, -1) if self.stapel[i].name == tag), -1)
        if i < 0:
            if self.verziehen.get(tag):
                self.verziehen[tag] -= 1
            elif tag == "p":
                if self.p_beendet and not self.s.vorlage:
                    self._melden(zeile, f"This </p> closes nothing: <{self.p_beendet}> cannot be inside <p>, the browser ended the paragraph there.")
            elif not self.s.vorlage and (self.s.ganz or self.stapel) and tag not in FREIWILLIG:
                self._melden(zeile, f"</{tag}> has no matching <{tag}>.")
            if tag == "p":
                self.p_beendet = ""
            return
        while len(self.stapel) > i + 1:
            e = self.stapel.pop()
            if e.name not in FREIWILLIG:
                self.verziehen[e.name] = self.verziehen.get(e.name, 0) + 1
                if not self.s.vorlage:
                    self._melden(e.zeile, f"<{e.name}> is still open when </{tag}> comes. Close it before.")
            self._zu(e)
        self._zu(self.stapel.pop())

    def handle_data(self, data):
        oben = self.stapel[-1] if self.stapel else None
        if oben and oben.name == "style":
            self.s.stile.append((self.getpos()[0], data))
        elif oben and oben.name == "script":
            self.s.skripte.append(data)
        elif oben and data.strip():
            oben.text = True

    def ende(self) -> None:
        self.close()
        if self.s.ganz and not self.s.vorlage:
            for e in self.stapel:
                if e.name not in FREIWILLIG:
                    self._melden(e.zeile, f"<{e.name}> is never closed.")
        self.stapel.clear()
        for e, umschlossen in self.felder:
            if not umschlossen and e.attrs.get("id") not in self.fuer:
                self._melden(e.zeile, f"Accessibility: <{e.name}"
                             + (f' name="{e.attrs["name"]}"' if e.attrs.get("name") else f' id="{e.attrs["id"]}"' if e.attrs.get("id") else "")
                             + "> has no label. Use <label for=…> or aria-label; a placeholder is not a label.")

    # Inhalt
    def _merken(self, e: Element) -> None:
        s, a = self.s, e.attrs
        if (i := a.get("id")) and not self.vorlagen:
            if i in s.ids and not s.vorlage and not re.search(r"[{}$<]", i):
                self._melden(e.zeile, f'The id "{i}" is used twice on this page.')
            s.ids.setdefault(i, e.zeile)
        if e.name == "a" and a.get("name"):
            s.namen.add(a["name"])
        if e.name == "base":
            s.basis = True
        for k in a.get("class", "").split():
            s.klassen.append((k, e.zeile))
        for attr in ("href", "src", "poster"):
            if a.get(attr) and e.name != "base":
                s.verweise.append((e.name + (":" + a.get("rel", "").lower() if e.name == "link" else ""), attr, a[attr].strip(), e.zeile))
        if a.get("srcset") and "data:" not in a["srcset"]:
            s.verweise += [(e.name, "srcset", t.split()[0], e.zeile) for t in re.split(r",\s+|(?<=[\dwx]),", a["srcset"]) if t.split()]
        if a.get("style") and not re.search(r"[{}$<]|\[%", a["style"]):
            regeln, _ = css.lesen("x{" + a["style"] + "}")
            for r in regeln:
                s.funde += [(e.zeile, t) for _, t in css.angaben_pruefen(r.angaben)]
        if e.name == "label" and a.get("for"):
            self.fuer.add(a["for"])
        if "id" in a or _gebunden(a):
            e.text = e.text or e.name not in ("a", "button", "img", "input", "svg")      # füllt vielleicht ein Skript
        versteckt = a.get("aria-hidden") == "true" or "hidden" in a or any(x.attrs.get("aria-hidden") == "true" for x in self.stapel)
        if e.name == "img":
            if "alt" not in a and not versteckt and a.get("role") not in ("presentation", "none") and not _gebunden(a) \
                    and not any(a.get(x) for x in _SCHRIFTLICH):
                self._melden(e.zeile, f'Accessibility: <img src="{a.get("src", "")[:80]}"> has no alt text (alt="" if it is only decoration).')
            e.text = bool(a.get("alt")) or _gebunden(a)
        elif e.name in ("svg", "title") and (e.name == "title" and self._fremd() or any(a.get(x) for x in _SCHRIFTLICH)):
            e.text = True
        elif e.name in ("input", "select", "textarea"):
            if a.get("type", "").lower() not in ("hidden", "submit", "button", "reset", "image") and not versteckt and not _gebunden(a) \
                    and not any(a.get(x) for x in _SCHRIFTLICH) and "{" not in a.get("id", ""):
                self.felder.append((e, any(x.name == "label" for x in self.stapel)))
        elif any(a.get(x) for x in _SCHRIFTLICH) and e.name not in ("a", "button"):
            e.text = True

    def _beschriftung(self, e: Element) -> None:
        a = e.attrs
        if e.text or e.name == "a" and not a.get("href") or _gebunden(a) or any(a.get(x) for x in _SCHRIFTLICH) or a.get("aria-hidden") == "true" \
                or "hidden" in a or a.get("tabindex") == "-1" or not e.kinder and ("id" in a or "class" in a) or self.vorlagen or self.s.vorlage:
            return
        wort = "link" if e.name == "a" else "button"
        ziel = f' to "{a["href"][:60]}"' if e.name == "a" else f' with class "{a["class"][:60]}"' if a.get("class") else ""
        self._melden(e.zeile, f"Accessibility: this {wort}{ziel} has no text for screen readers. Add text or aria-label.")


def lesen(text: str) -> Seite:
    s = Seite(vorlage=bool(VORLAGE.search(text)), ganz=bool(re.match(r"\s*(?:<!--.*?-->\s*)*<!doctype\b", text, re.I | re.S)))
    leser = _Leser(s)
    leser.feed(text)
    leser.ende()
    return s


def fehler(text: str) -> list[Fund]:
    if re.search(r"<%|<\?(?!xml)|\[%", text):          # stehen auch mitten in einem Tag und bringen das Lesen durcheinander
        return []
    s = lesen(text)
    for zeile, inhalt in s.stile:
        s.funde += [(zeile + z - 1, t) for z, t in css.fehler(inhalt)]
    return sorted(s.funde)
