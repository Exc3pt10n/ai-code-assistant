"""CSS prüfen, ohne fremdes Programm: Klammern, vergessene Zeichen, Tippfehler, Werte ohne Wirkung, schlecht lesbare Farben.

Browser überspringen Fehler in CSS stillschweigend. Gemeldet wird nur, was sicher nicht wirkt; die Texte nennen keine anderen Zeilen,
weil die App Meldungen vor und nach einer Änderung am Text wiedererkennt."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .eigenschaften import NAMEN

Fund = tuple[int, str]
# Vorlagen setzen Teile erst später ein, Präprozessoren haben eine eigene Schreibweise
VORLAGE = re.compile(r"\{\{|\{%|<%|<\?|\$\{|@(?:include|mixin|extend|each|function)\b")
_LAENGE = re.compile(r"(?:min-|max-)?(?:width|height)|(?:margin|padding)(?:-(?:top|right|bottom|left))?|top|right|bottom|left|font-size|"
                     r"(?:row-|column-)?gap|border-radius|letter-spacing")
_FARBIG = re.compile(r"(?:.*-)?color|background|background-image|border(?:-\w+)?|outline|box-shadow|text-shadow|fill|stroke")


@dataclass
class Regel:
    kopf: str
    zeile: int
    angaben: list[tuple[str, str, int]] = field(default_factory=list)      # (Eigenschaft klein, Wert, Zeile)
    in_keyframes: bool = False


def _ohne_kommentare(text: str) -> tuple[str, int]:
    """Kommentare durch Leerzeichen ersetzt, Stellen bleiben gleich. Dazu die Stelle eines offenen Kommentars, sonst -1."""
    out, i, n = [], 0, len(text)
    while i < n:
        if (j := (m.start() if (m := _HALT_ROH.search(text, i)) else n)) > i:
            out.append(text[i:j])
            i = j
            continue
        z = text[i]
        if z == "/" and text.startswith("/*", i):
            ende = text.find("*/", i + 2)
            if ende < 0:
                return "".join(out) + re.sub(r"[^\n]", " ", text[i:]), i
            out.append(re.sub(r"[^\n]", " ", text[i:ende + 2]))
            i = ende + 2
        elif z in "\"'":
            j = _nach_text(text, i)
            out.append(text[i:j])
            i = j
        elif m := _URL.match(text, i):
            out.append(m[0])
            i = m.end()
        else:
            out.append(z)
            i += 1
    return "".join(out), -1


_HALT_ROH = re.compile(r"/\*|[\"']|url\(", re.I)              # dazwischen steht nichts, was die Schleifen aufhält
_HALT = re.compile(r"[\"'\\\n(){};]|url\(", re.I)
_URL = re.compile(r"url\(\s*(?![\"'\s])[^)\n]*\)", re.I)


def _nach_text(text: str, i: int) -> int:
    """Stelle hinter der Zeichenkette, die bei i beginnt; eine offene endet vor dem Zeilenende."""
    ende, j, n = text[i], i + 1, len(text)
    while j < n:
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == ende:
            return j + 1
        if text[j] == "\n":
            return j
        j += 1
    return n


def lesen(text: str) -> tuple[list[Regel], list[Fund]]:
    """Alle Regeln, auch geschachtelte, und die Fehler im Aufbau."""
    funde: list[Fund] = []
    text, offen = _ohne_kommentare(text)
    if offen >= 0:
        funde.append((text.count("\n", 0, offen) + 1, "This comment is never closed with */, so everything after it is ignored."))
    regeln: list[Regel] = []
    stapel: list[Regel] = []
    i = anfang = 0
    zeile = 1
    klammern: list[int] = []
    n = len(text)

    def zeile_von(ab: int) -> int:
        teil = text[ab:i]
        return zeile - teil.count("\n") + (len(teil) - len(teil.lstrip()) and teil[:len(teil) - len(teil.lstrip())].count("\n"))

    def angabe(ab: int) -> None:
        roh = text[ab:i].strip()
        if not roh or roh.startswith("@") or not stapel:
            return
        name, punkt, wert = roh.partition(":")
        if not punkt:
            if re.fullmatch(r"[^\n]{1,200}", roh):
                funde.append((zeile_von(ab), f'"{roh[:60]}" is not a declaration: the ":" is missing.'))
            return
        stapel[-1].angaben.append((name.strip().lower(), wert.strip(), zeile_von(ab)))

    while i < n:
        i = m.start() if (m := _HALT.search(text, i)) else n
        if i == n:
            break
        z = text[i]
        if z in "\"'":
            j = _nach_text(text, i)
            if j >= n or text[j - 1] != z or j == i + 1:
                funde.append((zeile, "This string is never closed on its line, so the browser drops the declaration."))
            zeile += text.count("\n", i, j)
            i = j
            continue
        if z == "\\":
            zeile += text.count("\n", i, i + 2)
            i += 2
            continue
        if z in "uU" and (m := _URL.match(text, i)):
            i = m.end()
            continue
        if z == "\n":
            zeile += 1
        elif z == "(":
            klammern.append(zeile)
        elif z == ")":
            if klammern:
                klammern.pop()
        elif z in "{};" and klammern and (z != ";" or not re.search(r"url\([^()]*$", text[anfang:i], re.I)):
            # Eine offene Klammer verschluckt im Browser den Rest; hier geht es nach dem Zeichen normal weiter
            funde.append((klammern[0], 'A "(" is never closed, so the browser ignores what follows.'))
            klammern.clear()
            continue
        elif z == ";" and not klammern:
            angabe(anfang)
            anfang = i + 1
        elif z == "{":
            kopf = text[anfang:i].strip()
            if kopf.startswith("--") and ":" in kopf:          # eigene Eigenschaft mit einem Block als Wert
                tiefe, j = 0, i
                while j < n:
                    tiefe += (text[j] == "{") - (text[j] == "}")
                    j += 1
                    if not tiefe:
                        break
                zeile += text.count("\n", i, j)
                i = j
                continue
            r = Regel(kopf, zeile_von(anfang), in_keyframes=bool(stapel) and bool(re.match(r"@(?:-\w+-)?keyframes", stapel[-1].kopf, re.I)))
            regeln.append(r)
            stapel.append(r)
            anfang = i + 1
        elif z == "}":
            angabe(anfang)
            if stapel:
                stapel.pop()
            else:
                funde.append((zeile, 'This "}" closes nothing; the browser then drops the rule after it.'))
            anfang = i + 1
        i += 1
    if stapel and offen < 0:
        funde.append((stapel[-1].zeile, f'The block "{" ".join(stapel[-1].kopf.split())[:60]}" is never closed: a "}}" is missing.'))
    return regeln, funde


# ---------------------------------------------------------------- Angaben
@lru_cache(maxsize=2000)
def _gemeint(name: str) -> str | None:
    """Bekannte Eigenschaft, die mit einem Tippfehler gemeint sein dürfte."""
    if name in NAMEN or name.startswith("-") or not re.fullmatch(r"[a-z][a-z-]{4,}|colr", name):
        return None
    nah = difflib.get_close_matches(name, NAMEN, 1, 0.82)
    return nah[0] if nah else None


def angabe_pruefen(name: str, wert: str) -> str | None:
    if name.startswith(("--", "$", "@", "&", "*", "_")) or not re.fullmatch(r"-?[a-z][a-z-]*", name):
        return None
    if (gut := _gemeint(name)):
        return f'Unknown property "{name}". Did you mean "{gut}"?'
    if not wert:
        return f'"{name}" has no value.'
    if (m := re.search(r"\n\s*([a-z-]+)\s*:", wert)) and m[1] in NAMEN and "(" not in wert[:m.start()].rsplit(")", 1)[-1]:
        return f'A ";" is missing after "{name}", so neither it nor "{m[1]}" takes effect.'
    blank = re.sub(r"\"[^\"]*\"|'[^']*'|url\([^)]*\)", " ", wert)
    if _FARBIG.fullmatch(name):
        for m in re.finditer(r"#([\w-]+)", blank):
            if not re.fullmatch(r"(?:[0-9a-fA-F]{3,4}){1,2}", m[1]):
                return f'"#{m[1]}" is not a valid color, so "{name}" has no effect.'
    if _LAENGE.fullmatch(name):
        if re.fullmatch(r"-?(?:\d*\.)?\d+(?:\s*!important)?", blank.strip()) and float(blank.split("!")[0]):
            return f'"{name}: {blank.strip()}" has no unit, so the browser ignores it.'
        if m := re.search(r"(?<![\w.-])(\d+(?:\.\d+)?)\s+(px|em|rem|vh|vw|%)(?![\w(-])", blank):
            return f'"{m[0]}" has a space before the unit, so "{name}" has no effect.'
    return None


# ---------------------------------------------------------------- Lesbarkeit
_FARBEN = {"white": "fff", "black": "000", "red": "f00", "yellow": "ff0", "lime": "0f0", "blue": "00f", "cyan": "0ff", "aqua": "0ff",
           "magenta": "f0f", "fuchsia": "f0f", "gray": "808080", "grey": "808080", "silver": "c0c0c0", "navy": "000080", "green": "008000",
           "orange": "ffa500", "maroon": "800000", "teal": "008080", "purple": "800080", "lightgray": "d3d3d3", "lightgrey": "d3d3d3",
           "darkgray": "a9a9a9", "whitesmoke": "f5f5f5", "pink": "ffc0cb", "gold": "ffd700"}


def _farbe(wert: str) -> tuple[int, int, int] | None:
    """Deckende, fest angegebene Farbe."""
    w = re.sub(r"\s*!important\s*$", "", wert.strip().lower())
    w = "#" + _FARBEN[w] if w in _FARBEN else w
    if m := re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", w):
        h = m[1] if len(m[1]) == 6 else "".join(c * 2 for c in m[1])
        return int(h[:2], 16), int(h[2:4], 16), int(h[4:], 16)
    if (m := re.fullmatch(r"rgb\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\s*\)", w)) and all(int(x) < 256 for x in m.groups()):
        return int(m[1]), int(m[2]), int(m[3])
    return None


def _helligkeit(farbe: tuple[int, int, int]) -> float:
    r, g, b = (c / 255 / 12.92 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in farbe)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    hell, dunkel = sorted((_helligkeit(a), _helligkeit(b)), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


MINDESTENS = 3.0        # Darunter ist auch große Schrift schlecht lesbar (WCAG). 4,5 für kleine Schrift träfe viele übliche Knöpfe


def _lesbarkeit(angaben: list[tuple[str, str, int]]) -> Fund | None:
    schrift = grund = None
    for name, wert, zeile in angaben:
        if name == "color":
            schrift = (_farbe(wert), wert.partition("!")[0].strip(), zeile)
        elif name in ("background", "background-color"):
            grund = (_farbe(wert), wert.partition("!")[0].strip())
        elif name == "background-image" and wert != "none" or name == "font-size" and re.match(r"0(?![.\d])", wert):
            return None
    if not schrift or not grund or not schrift[0] or not grund[0] or schrift[0] == grund[0]:       # gleich = Absicht, unsichtbar
        return None
    k = kontrast(schrift[0], grund[0])
    if k >= MINDESTENS:
        return None
    return schrift[2], (f"Accessibility: text {schrift[1]} on {grund[1]} is hard to read (contrast {k:.1f}:1, at least 4.5:1 is needed for normal "
                        "text). If the user chose these colors, keep them and say so.")


# ---------------------------------------------------------------- Ganzes
def fehler(text: str) -> list[Fund]:
    if VORLAGE.search(text):
        return []
    regeln, funde = lesen(text)
    if len(funde) > 5:                      # keine übliche CSS-Datei
        return funde[:1]
    for r in regeln:
        funde += angaben_pruefen(r.angaben, "disabled" not in r.kopf.lower())
    return sorted(funde)


def angaben_pruefen(angaben: list[tuple[str, str, int]], lesbar: bool = True) -> list[Fund]:
    funde = [(zeile, t) for name, wert, zeile in angaben if (t := angabe_pruefen(name, wert))]
    if lesbar and (f := _lesbarkeit(angaben)):
        funde.append(f)
    return funde


def klassen(text: str) -> dict[str, int]:
    """Klassen in den Selektoren → Zeile, an der sie zuerst vorkommen."""
    out: dict[str, int] = {}
    for r in lesen(text)[0]:
        if r.in_keyframes or r.kopf.startswith("@") and not r.kopf.lower().startswith("@scope"):
            continue
        kopf = re.sub(r"\"[^\"]*\"|'[^']*'|\[[^\]]*\]", " ", r.kopf)
        for m in re.finditer(r"\.(-?(?:[a-zA-Z_\u0080-\uffff]|\\.)(?:[\w\u0080-\uffff-]|\\.)*)", kopf):
            out.setdefault(re.sub(r"\\(.)", r"\1", m[1]), r.zeile)
    return out


def verweise(text: str) -> list[tuple[int, str]]:
    """Dateien aus url(…) und @import → (Zeile, Adresse)."""
    text = _ohne_kommentare(text)[0]
    return [(text.count("\n", 0, m.start()) + 1, (m[1] or m[2] or m[3] or m[4] or "").strip()) for m in re.finditer(
        r"url\(\s*(?:\"([^\"\n]*)\"|'([^'\n]*)'|([^\"')\s]+))\s*\)|@import\s+[\"']([^\"'\n]+)[\"']", text, re.I)]
