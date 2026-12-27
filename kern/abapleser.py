"""ABAP lesen, so weit es für Namen nötig ist: Klassen mit Methoden und Parametern, dazu die Aufrufe in einem Quelltext.

Nur Standardbibliothek und keine Importe aus der App: Der Modellvergleich legt diese Datei neben seine ABAP-Prüfungen
(aufgaben/__init__.py). Gelesen wird mit Mustern, nicht mit einer vollständigen Grammatik. Was nicht eindeutig ist, gilt
als unbekannt und wird nicht gemeldet.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ARTEN = {"CLAS": "class", "INTF": "interface", "TABL": "table or structure", "CDS_STOB": "CDS view", "DTEL": "data element",
         "TTYP": "table type", "DOMA": "domain", "FUNC": "function module", "BADI_DEF": "BAdI", "BDEF": "behavior definition"}


def ohne_kommentare(text: str) -> str:
    """Kommentare leeren, Zeilen und Zeichenketten bleiben."""
    text = re.sub(r"(?m)^\*[^\n]*", "", text)
    return re.sub(r"('(?:''|[^'\n])*'|`(?:``|[^`\n])*`|\|(?:\\.|[^|\\\n])*\|)|\"[^\n]*", lambda m: m.group(1) or "", text)


def _saetze(text: str) -> list[str]:
    """ABAP-Anweisungen ohne Punkt. Zeichenketten sind geleert, Kettensätze (METHODS: a, b) aufgelöst."""
    text = re.sub(r"'(?:''|[^'\n])*'|`(?:``|[^`\n])*`", "''", ohne_kommentare(text))
    out = []
    for s in re.split(r"\.(?=\s|\Z)", text):
        s = " ".join(s.split())
        kopf, punkte, rest = s.partition(":")
        if punkte and re.fullmatch(r"[\w-]+(?: \w+)?\s*", kopf):
            out += [f"{kopf.strip()} {t.strip()}" for t in re.split(r",(?![^(]*\))", rest)]
        else:
            out.append(s)
    return out


_PARAM = re.compile(r"(?:(?:VALUE|REFERENCE)\s*\(\s*!?(\w+)\s*\)|!?([\w/]+))\s+(?:TYPE|LIKE)\s+"
                    r"((?:REF\s+TO\s+|(?:STANDARD\s+|SORTED\s+|HASHED\s+)?TABLE\s+OF\s+(?:REF\s+TO\s+)?)?[\w/~=>\-]+)"
                    r"((?:\s+LENGTH\s+\S+)?\s+(?:OPTIONAL|DEFAULT\s+\S+))?", re.I)
_TEIL = re.compile(r"\b(IMPORTING|EXPORTING|CHANGING|RETURNING|RAISING|EXCEPTIONS)\b", re.I)


def _methode(rest: str, statisch: bool) -> dict:
    """p: Parameter → [Richtung, Typ, wahlfrei], ex: Ausnahmen, s: statisch."""
    m = {"p": {}, "ex": [], **({"s": 1} if statisch else {})}
    teile = _TEIL.split(rest)
    for art, text in zip(teile[1::2], teile[2::2]):
        art = art.upper()
        if art in ("RAISING", "EXCEPTIONS"):
            m["ex"] += [w.upper() for w in re.findall(r"[\w/]+", text) if w.upper() != "RESUMABLE"]
            continue
        for p in _PARAM.finditer(text):
            m["p"][(p.group(1) or p.group(2)).upper()] = [art[0], " ".join(p.group(3).split()).upper(), 1 if p.group(4) else 0]
    return m


def klassen_lesen(text: str) -> dict[str, dict]:
    """Klassen und Interfaces eines Quelltexts: ober, intf, meth, werte (Attribute, Konstanten, Typen). Privates fehlt."""
    out: dict[str, dict] = {}
    k = None
    sichtbar = True
    for s in _saetze(text):
        w = s.upper().split(" ")
        if w[0] == "CLASS" and len(w) > 2 and w[2] == "DEFINITION" and not {"DEFERRED", "LOAD"} & set(w[3:]) and "FRIENDS" not in w[3:5]:
            k = out[w[1]] = {"ober": w[w.index("FROM") + 1] if "INHERITING" in w and "FROM" in w[:-1] else "", "intf": [], "meth": {},
                             "werte": {}}
            sichtbar = False
        elif w[0] == "INTERFACE" and len(w) > 1 and w[1] and (len(w) == 2 or w[2] == "PUBLIC"):
            k = out[w[1]] = {"ober": "", "intf": [], "meth": {}, "werte": {}}
            sichtbar = True
        elif w[0] in ("ENDCLASS", "ENDINTERFACE") or w[:1] == ["CLASS"]:
            k = None
        if k is None:
            continue
        if len(w) == 2 and w[1] == "SECTION":
            sichtbar = w[0] != "PRIVATE"
        elif not sichtbar or len(w) < 2:
            continue
        elif w[0] in ("METHODS", "CLASS-METHODS"):
            k["meth"][w[1]] = _methode(s.split(" ", 2)[2] if len(w) > 2 else "", w[0] != "METHODS")
        elif w[0] == "INTERFACES":
            k["intf"].append(w[1])
        elif w[0] == "ALIASES" and len(w) > 3:
            k["werte"][w[1]] = "ALIAS " + w[3]
        elif w[0] in ("DATA", "CLASS-DATA", "CONSTANTS", "TYPES", "EVENTS", "CLASS-EVENTS"):
            name = w[3] if w[1:3] == ["BEGIN", "OF"] and len(w) > 3 else w[1]
            t = re.search(r"\bTYPE REF TO ([\w/]+)", s, re.I)
            k["werte"].setdefault(re.sub(r"\(.*", "", name), "REF TO " + t.group(1).upper() if t else w[0])
    return out


class Index:
    def __init__(self, d: dict):
        self.namen = {a: set(n.split()) for a, n in d["namen"].items()}
        self.veraltet, self.klassen = d["veraltet"], d["klassen"]
        self.oo = self.namen.get("CLAS", set()) | self.namen.get("INTF", set()) | set(self.klassen)

    def arten(self, name: str) -> list[str]:
        return [ARTEN[a] for a, n in self.namen.items() if name in n]

    def kette(self, name: str) -> list[str] | None:
        """Die Klasse und ihre Oberklassen. None, wenn eine davon nicht nachgebildet ist: Dann ist nichts sicher."""
        out: list[str] = []
        while name:
            if name not in self.klassen or name in out:
                return None
            out.append(name)
            name = self.klassen[name]["ober"]
        return out

    def methoden(self, name: str) -> dict[str, dict] | None:
        kette = self.kette(name)
        if kette is None:
            return None
        out: dict[str, dict] = {}
        offen = []
        for k in kette:
            d = self.klassen[k]
            for m, v in d["meth"].items():
                out.setdefault(m, v)
            offen += d["intf"]
        gesehen: set[str] = set()
        while offen:
            i = offen.pop()
            if i in gesehen:
                continue
            gesehen.add(i)
            if i not in self.klassen:
                return None                         # Methoden dieses Interfaces sind unbekannt
            for m, v in self.klassen[i]["meth"].items():
                out.setdefault(f"{i}~{m}", v)
            offen += self.klassen[i]["intf"]
        for k in kette:
            for a, ziel in self.klassen[k]["werte"].items():
                if ziel.startswith("ALIAS "):
                    out.setdefault(a, out.get(ziel[6:]) or {"p": {}, "ex": [], "offen": 1})
        return out


def werte(idx: Index, name: str) -> dict[str, str]:
    """Attribute, Konstanten, Typen und Ereignisse samt Oberklassen und Interfaces."""
    out: dict[str, str] = {}
    offen, gesehen = [name], set()
    while offen:
        k = offen.pop()
        if k in gesehen or k not in idx.klassen:
            continue
        gesehen.add(k)
        d = idx.klassen[k]
        for w, t in d["werte"].items():
            out.setdefault(w, t)
            out.setdefault(f"{k}~{w}", t)
        offen += [*d["intf"], *([d["ober"]] if d["ober"] else [])]
    return out


RICHTUNG = {"I": "importing", "E": "exporting", "C": "changing", "R": "returning"}


def zeig_methode(name: str, m: dict) -> str:
    text = ("class-method " if m.get("s") else "method ") + name.lower()
    for r, wort in RICHTUNG.items():
        teil = [f"{n.lower()} type {t.lower()}{' optional' if w else ''}" for n, (a, t, w) in m["p"].items() if a == r]
        if teil:
            text += f" {wort} " + ", ".join(teil)
    if m["ex"]:
        text += " raising " + ", ".join(e.lower() for e in m["ex"])
    return text


# ------------------------------------------------------------------------------------------ Aufrufe prüfen
_OO = r"(?:CL|CX|IF)_\w+"
_KLASSE_BENUTZT = re.compile(rf"(?:\bREF\s+TO\s+|\bNEW\s+|\bCAST\s+|\bCATCH\s+(?:BEFORE\s+UNWIND\s+)?|\bINHERITING\s+FROM\s+|"
                             rf"\bRAISE\s+EXCEPTION\s+(?:TYPE\s+|NEW\s+)|^\s*INTERFACES:?\s+)({_OO})\b(?!-)|(?<![\w/>~-])({_OO})(?==>)", re.M)
_DEKL = re.compile(r"(?<![\w/>~-])(?:(?:VALUE|REFERENCE)\s*\(\s*!?(\w+)\s*\)|!?(\w+))\s+TYPE\s+(REF\s+TO\s+)?([\w/=>~-]+)")
_INLINE = re.compile(r"(?:@?(?:FINAL|DATA)\s*\(\s*(\w+)\s*\)|^\s*(\w+))\s*=\s*", re.M)
_INLINE_ALLE = re.compile(r"\b(?:FINAL|DATA|FIELD-SYMBOL)\s*\(\s*(<?\w+>?)\s*\)")
_KOPF = re.compile(rf"(?<![\w/>~<-])(?:(NEW|CAST)\s+({_OO})\s*\(|({_OO})=>(\w+(?:~\w+)?)|(ME->)?(\w+)->(\w+(?:~\w+)?))")
_WEITER = re.compile(r"\s*->\s*(\w+(?:~\w+)?)")
_ABSCHNITT = re.compile(r"(EXPORTING|IMPORTING|CHANGING|RECEIVING|EXCEPTIONS)\b")
_ZUWEISUNG = re.compile(r"(?<![\w/>~-])(\w+)\s*=(?=\s)")
# Was der Aufrufer schreibt → Richtung in der Deklaration
_GEGEN = {"EXPORTING": "I", "IMPORTING": "E", "CHANGING": "C", "RECEIVING": "R"}
_ANLEGEN = re.compile(rf"\bCREATE\s+OBJECT\s+(?:ME->)?(\w+)(?:\s+TYPE\s+({_OO}))?\s+(?=EXPORTING\b)")
_INLINE_REF = re.compile(r"\s*(?:FINAL|DATA)\s*\(\s*(\w+)\s*\)")


def _glatt(text: str) -> str:
    """Großbuchstaben, Kommentare und Inhalte von Zeichenketten geleert. Zeilennummern bleiben."""
    text = ohne_kommentare(text).replace("\r", "")
    return re.sub(r"'(?:''|[^'\n])*'|`(?:``|[^`\n])*`", "''", text).upper()


def _klammer(t: str, i: int) -> int:
    """Stelle der schließenden Klammer zu t[i] == „(“, sonst -1."""
    tiefe = 0
    for j in range(i, min(len(t), i + 20000)):
        if t[j] == "(":
            tiefe += 1
        elif t[j] == ")":
            tiefe -= 1
            if not tiefe:
                return j
    return -1


def _argumente(t: str, a: int, b: int) -> list[tuple[str, str, int, int]]:
    """Übergebene Parameter zwischen a und b: (Abschnitt, Name, Stelle, Ende des Gleichheitszeichens), nur oberste Ebene."""
    flach, tiefe = [], 0
    for c in t[a:b]:
        tiefe += c in "([{"
        flach.append(" " if tiefe and c != "\n" else c)
        tiefe -= c in ")]}"
    text = "".join(flach)
    marken = [(m.start(), m.group(1)) for m in _ABSCHNITT.finditer(text)]
    if not marken and not _ZUWEISUNG.match(text.lstrip()):
        return []                                   # ein Wert ohne Namen
    out = []
    for m in _ZUWEISUNG.finditer(text):
        teil = next((w for s, w in reversed(marken) if s < m.start()), "")
        out.append((teil, m.group(1), a + m.start(), a + m.end()))
    return out


@dataclass(frozen=True)
class Befund:
    art: str                    # klasse, methode, wert (Konstante, Attribut, Typ), parameter oder richtung
    zeile: int
    klasse: str
    methode: str = ""
    parameter: str = ""
    soll: str = ""              # bei „richtung“: das Wort, hinter dem der Parameter stehen muss
    ist: str = ""

    @property
    def name(self) -> str:
        return "=>".join(x for x in (self.klasse, self.methode) if x).lower() + (f":{self.parameter.lower()}" if self.parameter else "")


@dataclass
class _Glied:
    klasse: str | None
    name: str
    meth: dict | None           # Aufbau der Methode, None: unbekannt
    ruf: bool                   # mit Klammer oder CALL METHOD aufgerufen, sonst Attribut
    a: int
    b: int                      # Argumente zwischen a und b
    wo: int
    typ: str | None             # Klasse des Ergebnisses
    ende: int
    statisch: bool = False      # klasse=>name


def _ref(typ: str) -> str | None:
    return typ[7:] if typ.startswith("REF TO ") else None


class Pruefung:
    """Benutzte SAP-Klassen, Methoden und Parameter eines Quelltexts mit dem Index vergleichen."""

    def __init__(self, idx: Index, text: str, eigene: set[str] = frozenset()):
        self.idx, self.t, self.eigene = idx, _glatt(text), eigene
        self.typen: dict[str, str | None] = {}      # Variable → Klasse, None: nicht eindeutig
        self.befunde: list[Befund] = []
        self.rufe: list[tuple[str, str, frozenset]] = []        # erkannte Aufrufe: Klasse, Methode, Parameter
        self._bekannt: dict[str, tuple] = {}

    def lauf(self) -> list[Befund]:
        self._variablen()
        for m in _KLASSE_BENUTZT.finditer(self.t):
            name = m.group(1) or m.group(2)
            if name not in self.idx.oo and name not in self.eigene and name not in self.typen:
                self._melde("klasse", m.start(1) if m.group(1) else m.start(2), name)
        for m in _KOPF.finditer(self.t):
            for g in self._glieder(m):
                self._pruefe(g)
        for m in _ANLEGEN.finditer(self.t):
            klasse = m.group(2) or self.typen.get(m.group(1))
            meth = self._aufbau(klasse)[0].get("CONSTRUCTOR")
            if meth:
                self._parameter(klasse, "CONSTRUCTOR", meth, m.end(), self._satzende(m.end()))
        return self.befunde

    def _melde(self, art: str, stelle: int, klasse: str, methode: str = "", parameter: str = "", soll: str = "", ist: str = ""):
        self.befunde.append(Befund(art, self.t.count("\n", 0, stelle) + 1, klasse, methode, parameter, soll, ist))

    def _aufbau(self, klasse: str | None) -> tuple[dict, dict]:
        """(Methoden, Werte) einer Klasse. Beide leer, wenn sie nicht oder nur teilweise bekannt ist."""
        if not klasse or klasse in self.eigene:
            return {}, {}
        if klasse not in self._bekannt:
            meth = self.idx.methoden(klasse)
            self._bekannt[klasse] = (meth, werte(self.idx, klasse)) if meth else ({}, {})
        return self._bekannt[klasse]

    # ---------------------------------------------------------------- Typen der Variablen
    def _variablen(self) -> None:
        """Hat ein Name an zwei Stellen verschiedene Typen, gilt er als unbekannt."""
        fest: dict[str, set] = {}
        for m in _DEKL.finditer(self.t):
            fest.setdefault(m.group(1) or m.group(2), set()).add(m.group(4) if m.group(3) else None)
        inline: dict[str, int] = {}
        for m in _INLINE_ALLE.finditer(self.t):
            inline[m.group(1)] = inline.get(m.group(1), 0) + 1
        eindeutig = lambda g: next(iter(g)) if len(g) == 1 else None  # noqa: E731
        self.typen = {n: None if n in inline else eindeutig(g) for n, g in fest.items()}
        for _ in range(3):                          # DATA(b) = a->x( ) braucht erst den Typ von a
            gefunden: dict[str, list] = {}
            for name, typ in self._inline():
                gefunden.setdefault(name, []).append(typ)
            neu = {n: eindeutig({*gefunden.get(n, ()), *fest.get(n, ())}) if len(gefunden.get(n, ())) == zahl else None
                   for n, zahl in inline.items()}
            if all(self.typen.get(n) == t for n, t in neu.items()):
                break
            self.typen.update(neu)

    def _inline(self):
        """DATA(x) = … und p = DATA(x) in einem Aufruf: (Name, Klasse)."""
        for m in _INLINE.finditer(self.t):
            k = _KOPF.match(self.t, m.end())
            g = self._glieder(k) if k else []
            if g and g[-1].typ and re.match(r"\s*\.(?=\s|\Z)", self.t[g[-1].ende:g[-1].ende + 200]):
                yield m.group(1), g[-1].typ
        for m in _KOPF.finditer(self.t):
            for g in self._glieder(m):
                for _teil, p, _wo, nach in _argumente(self.t, g.a, g.b) if g.meth else ():
                    d, typ = _INLINE_REF.match(self.t, nach), _ref(g.meth["p"].get(p, ["", ""])[1])
                    if d and typ:
                        yield d.group(1), typ

    # ---------------------------------------------------------------- Aufrufketten
    def _satzende(self, i: int) -> int:
        p = re.compile(r"\.(?=\s|\Z)").search(self.t, i)
        return p.start() if p else len(self.t)

    def _glieder(self, m) -> list[_Glied]:
        """a->b( … )->c( … ) in Glieder zerlegen, so weit die Klassen bekannt sind."""
        art, neu, statisch, smeth, _me, var, vmeth = m.groups()
        out: list[_Glied] = []
        if art:
            j = _klammer(self.t, m.end() - 1)
            if j < 0:
                return []
            meth = self._aufbau(neu)[0].get("CONSTRUCTOR") if art == "NEW" else None
            out.append(_Glied(neu, "CONSTRUCTOR", meth, False, m.end(), j, m.start(2), neu, j + 1))
        else:
            wo = m.start(4) if statisch else m.start(7)
            out.append(self._glied(statisch or self.typen.get(var), smeth or vmeth, wo, m.end(),
                                   bool(re.search(r"\bCALL\s+METHOD\s+\Z", self.t[max(0, m.start() - 40):m.start()]))))
            out[0].statisch = bool(statisch)
        while out[-1].typ and (w := _WEITER.match(self.t, out[-1].ende)):
            out.append(self._glied(out[-1].typ, w.group(1), w.start(1), w.end(), False))
        return out

    def _glied(self, klasse: str | None, name: str, wo: int, i: int, call_method: bool) -> _Glied:
        meth, attribute = self._aufbau(klasse)
        if self.t[i:i + 1] == "(" and (j := _klammer(self.t, i)) > 0:
            a, b, ende, ruf = i + 1, j, j + 1, True
        elif call_method and not _WEITER.match(self.t, i):
            a, b = i, self._satzende(i)
            ende, ruf = b, True
        else:
            return _Glied(klasse, name, None, False, i, i, wo, _ref(attribute.get(name, "")), i)
        m = meth.get(name)
        typ = _ref(next((v[1] for v in m["p"].values() if v[0] == "R"), "")) if m else None
        return _Glied(klasse, name, m, ruf, a, b, wo, typ, ende)

    def _pruefe(self, g: _Glied) -> None:
        if g.meth:
            self._parameter(g.klasse, g.name, g.meth, g.a, g.b)
        elif g.ruf:
            meth, attribute = self._aufbau(g.klasse)
            if meth and g.name not in attribute:
                self._melde("methode", g.wo, g.klasse, g.name)
        elif g.statisch:
            meth, attribute = self._aufbau(g.klasse)
            if attribute and g.name not in attribute and g.name not in meth:
                self._melde("wert", g.wo, g.klasse, g.name)

    def _parameter(self, klasse: str, name: str, meth: dict, a: int, b: int) -> None:
        arg = _argumente(self.t, a, b)
        self.rufe.append((klasse, name, frozenset(p for _t, p, _w, _n in arg)))
        if meth.get("offen"):
            return
        for teil, p, wo, _nach in arg:
            if teil == "EXCEPTIONS":
                continue
            da = meth["p"].get(p)
            if da is None:
                self._melde("parameter", wo, klasse, name, p)
            elif teil and da[0] != _GEGEN[teil]:
                self._melde("richtung", wo, klasse, name, p, next(k for k, v in _GEGEN.items() if v == da[0]), teil)
