"""Verhalten vorher und nachher vergleichen: Nach einem Umbau ruft die App die alte und die neue Fassung einer Funktion mit
denselben Eingaben auf (Python).

Nichts vom Projekt wird dafür geladen. Ausgeführt wird nur ein Ausschnitt: die Funktion und was sie braucht. Er entsteht nur,
wenn alles darin von einer Liste harmloser Bausteine stammt (rechnen, Texte, Listen). Liest, schreibt, sendet oder startet die
Funktion etwas, bleibt sie ungeprüft. Zusätzlich gilt der Schreibschutz aus abschottung.py, den es nur unter Windows gibt.

Die Eingaben erzeugt die App: aus Aufrufen im Projekt, aus Grenzwerten im Code und aus dem, was die Funktion mit ihren
Parametern macht. Gleiche Ergebnisse belegen, dass der Umbau dafür nichts geändert hat. Ob das alte Verhalten richtig war, sagen
sie nicht.
"""
from __future__ import annotations

import ast
import builtins
import copy
import importlib
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import time
import types
from dataclasses import dataclass, field
from pathlib import Path

from . import programme, sprache
from .config import data_dir
from .kleinfehler import _bindungen, _ist_test, _Projekt, _voller_name
from .pyfluss import FUNKTION, frei, gebunden

MAX_FUNKTIONEN = 25
MAX_FAELLE = 240                # Eingaben je Funktion
MIN_FAELLE = 5                  # so viele müssen ein brauchbares Ergebnis haben
MAX_ZAHL = 1_000_000            # größere Grenzwerte aus dem Code könnten Speicher und Zeit sprengen
ZEIT = 25                       # Sekunden für alle Funktionen zusammen

MODULE = {"math", "re", "json", "datetime", "decimal", "fractions", "statistics", "itertools", "functools", "collections", "string",
          "textwrap", "unicodedata", "typing", "dataclasses", "enum", "operator", "bisect", "heapq", "copy", "html", "base64",
          "hashlib", "urllib.parse", "numbers", "abc", "calendar", "cmath", "binascii", "difflib"}
_VERBOTEN = {("datetime", "now"), ("datetime", "today"), ("datetime", "utcnow"), ("operator", "attrgetter"), ("operator", "methodcaller"),
             ("typing", "get_type_hints"), ("json", "load"), ("json", "dump"), ("base64", "main"), ("hashlib", "file_digest"),
             ("dataclasses", "make_dataclass"), ("decimal", "setcontext")}
_NIE_ATTRIBUT = {"now", "today", "utcnow", "fromtimestamp", "timestamp", "astimezone", "localtime", "gi_frame", "gi_code", "cr_frame",
                 "f_globals", "f_builtins", "f_locals", "tb_frame", "mro"}
_BUILTINS = {n for n in dir(builtins) if isinstance(getattr(builtins, n), type) and issubclass(getattr(builtins, n), Exception)} | {
    "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes", "callable", "chr", "complex", "dict", "divmod", "enumerate",
    "filter", "float", "format", "frozenset", "hex", "int", "isinstance", "issubclass", "iter", "len", "list", "map", "max", "min",
    "next", "object", "oct", "ord", "pow", "print", "property", "range", "repr", "reversed", "round", "set", "slice", "sorted",
    "staticmethod", "classmethod", "str", "sum", "super", "tuple", "zip", "NotImplemented", "Ellipsis"}


class Unrein(Exception):
    """Diese Funktion lässt sich nicht gefahrlos oder nicht sinnvoll einzeln aufrufen."""


@dataclass
class Ausschnitt:
    """Alles, was eine Funktion braucht, je Datei auf das Nötige gekürzt."""
    texte: dict[str, str] = field(default_factory=dict)         # Datei → gekürzter Quelltext
    folge: list[str] = field(default_factory=list)              # Dateien in Ladereihenfolge
    links: dict[str, list] = field(default_factory=dict)        # Datei → [(Name, andere Datei, Name dort | {Attribut: Name dort})]
    knoten: list = field(default_factory=list)
    kopf: ast.arguments | None = None


# ---------------------------------------------------------------- Was braucht die Funktion, und ist es harmlos?
def _ohne_angaben(n):
    """Kopie ohne Typangaben: Sie stehen oft für Bibliotheken, die zum Rechnen niemand braucht."""
    n = copy.deepcopy(n)
    for k in ast.walk(n):
        if isinstance(k, FUNKTION):
            k.returns = None
        elif isinstance(k, ast.arg):
            k.annotation = None
        elif isinstance(k, ast.AnnAssign):
            k.annotation = ast.Constant("")
        if isinstance(k, (*FUNKTION, ast.ClassDef)) and k.body and isinstance(k.body[0], ast.Expr) \
                and isinstance(k.body[0].value, ast.Constant) and isinstance(k.body[0].value.value, str):
            k.body = k.body[1:] or [ast.Pass()]
    return n


def _harmlos(knoten):
    for n in ast.walk(knoten):
        if isinstance(n, (ast.Global, ast.Import, ast.ImportFrom)):
            raise Unrein(sprache.t("sie ändert globale Variablen oder importiert selbst etwas"))
        if isinstance(n, (ast.Await, ast.AsyncFor, ast.AsyncWith, ast.AsyncFunctionDef)):
            raise Unrein(sprache.t("sie läuft mit async"))
        if isinstance(n, ast.Attribute) and (n.attr.startswith("__") or n.attr in _NIE_ATTRIBUT):
            raise Unrein(sprache.t("sie benutzt {0}", n.attr))
        if isinstance(n, ast.Name) and n.id.startswith("__") and n.id != "__debug__":
            raise Unrein(sprache.t("sie benutzt {0}", n.id))


def _erlaubtes_modul(modul: str, name: str) -> bool:
    """Darf der Ausschnitt `modul.name` benutzen? Module, die ein harmloses Modul selbst geladen hat, zählen nicht dazu."""
    if modul not in MODULE or name.startswith("_") or (modul.split(".")[0], name) in _VERBOTEN:
        return False
    try:
        wert = getattr(importlib.import_module(modul), name)
    except (ImportError, AttributeError):
        return False
    return not isinstance(wert, types.ModuleType)


def _attribute(knoten, name: str) -> set[str] | None:
    """Welche Attribute von `name` benutzt werden; None, wenn der Name auch allein vorkommt."""
    out, davor = set(), set()
    for n in ast.walk(knoten):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == name:
            out.add(n.attr)
            davor.add(id(n.value))
    return None if any(isinstance(n, ast.Name) and n.id == name and id(n) not in davor for n in ast.walk(knoten)) else out


def ausschnitt(p: _Projekt, rel: str, name: str) -> Ausschnitt:
    """Funktion samt allem, was sie braucht. Unrein mit dem Grund, wenn das nicht nur harmlose Dinge sind."""
    out = Ausschnitt()
    teile: dict[str, dict[int, ast.stmt]] = {}              # Datei → Zeile → Anweisung
    importe: dict[str, dict[str, str]] = {}                 # Datei → Name → Importzeile
    links: dict[str, dict] = {}
    fertig: set[tuple[str, str]] = set()
    laedt: dict[str, set[str]] = {}

    def nehmen(datei: str, was: str):
        if (datei, was) in fertig:
            return
        fertig.add((datei, was))
        if len(fertig) > 200:
            raise Unrein(sprache.t("sie hängt an zu viel anderem Code"))
        baum = p.baum(datei)
        if baum is None:
            raise Unrein(sprache.t("{0} hat einen Syntaxfehler", datei))
        teile.setdefault(datei, {}), importe.setdefault(datei, {}), links.setdefault(datei, {}), laedt.setdefault(datei, set())
        stellen = [n for n in baum.body if was in gebunden(n)]
        if len(stellen) != 1:
            raise Unrein(sprache.t("„{0}“ steht nicht genau einmal in {1}", was, datei))
        n = stellen[0]
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            return importieren(datei, was)
        if not isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign)):
            raise Unrein(sprache.t("„{0}“ entsteht in {1} nur unter einer Bedingung", was, datei))
        n = _ohne_angaben(n)
        _harmlos(n)
        teile[datei][n.lineno] = n
        for f in sorted(frei(n) - {was}):
            if any(f in gebunden(k) for k in baum.body):
                b = _bindungen(datei, baum).get(f)
                if b and not b[0].name:
                    modul(datei, f, b[1], n)
                else:
                    nehmen(datei, f)
            elif f not in _BUILTINS:
                raise Unrein(sprache.t("sie benutzt {0}", f))

    def importieren(datei: str, was: str):
        b = _bindungen(datei, p.baum(datei)).get(was)
        if b is None:
            raise Unrein(sprache.t("sie benutzt {0}", was))
        q, voll = b
        ziel = p.datei(datei, voll, q.modul.startswith(".")) if voll else None
        if ziel and any(q.name in gebunden(k) for k in getattr(p.baum(ziel), "body", ())):
            laedt[datei].add(ziel)
            nehmen(ziel, q.name)
            links[datei][was] = (ziel, q.name)
        elif not ziel and not q.modul.startswith(".") and _erlaubtes_modul(q.modul, q.name):
            importe[datei][was] = q.text()
        else:
            raise Unrein(sprache.t("sie benutzt {0}", was))

    def modul(datei: str, was: str, voll: str, knoten):
        attribute = _attribute(knoten, was)
        ziel = p.datei(datei, voll)
        if attribute is None:
            raise Unrein(sprache.t("sie benutzt {0}", was))
        if ziel:
            laedt[datei].add(ziel)
            for a in sorted(attribute):
                nehmen(ziel, a)
            alt = links[datei].get(was, (ziel, {}))[1]
            links[datei][was] = (ziel, {**alt, **{a: a for a in attribute}})
        else:
            for a in sorted(attribute):
                if not _erlaubtes_modul(voll, a):
                    raise Unrein(sprache.t("sie benutzt {0}", f"{was}.{a}"))
            importe[datei][was] = f"import {voll} as {was}"
    nehmen(rel, name)
    fn = next((n for n in p.baum(rel).body if isinstance(n, FUNKTION) and n.name == name), None)
    if fn is None:
        raise Unrein(sprache.t("„{0}“ steht nicht genau einmal in {1}", name, rel))
    out.kopf = fn.args

    def ordnen(datei: str, weg: tuple = ()):
        if datei in weg:
            raise Unrein(sprache.t("ihre Dateien importieren sich im Kreis"))
        for z in sorted(laedt.get(datei, ())):
            ordnen(z, (*weg, datei))
        if datei not in out.folge:
            out.folge.append(datei)
    ordnen(rel)
    for datei in out.folge:
        knoten = [teile[datei][z] for z in sorted(teile[datei])]
        out.knoten += knoten
        out.texte[datei] = "\n".join(["from __future__ import annotations", *sorted(importe[datei].values()), *map(ast.unparse, knoten)]) + "\n"
        out.links[datei] = [(n, *z) for n, z in sorted(links[datei].items())]
    return out


# ---------------------------------------------------------------- Eingaben
_ZAHLEN = [0, 1, 2, -1, 3, 10, 100]
_KOMMA = [0.0, 1.0, 0.5, -1.5, 19.99, 100.0]
_WORTE = ["", "a", "Abc", " x y ", "10", "ä-ß_1", "2024-02-29"]
_TEXT_METHODEN = {"strip", "lower", "upper", "split", "replace", "startswith", "endswith", "encode", "title", "splitlines", "lstrip",
                  "rstrip", "casefold", "isdigit", "isalpha", "partition", "rpartition", "zfill", "capitalize", "removeprefix", "removesuffix", "isupper"}
_DICT_METHODEN = {"items", "keys", "values", "get", "setdefault"}
_ARTEN = {"int": "int", "float": "float", "str": "str", "bool": "bool", "dict": "dict", "Dict": "dict", "Mapping": "dict", "list": "list",
          "List": "list", "Sequence": "list", "Iterable": "list", "tuple": "list", "Tuple": "list", "set": "set", "Set": "set",
          "date": "date", "datetime": "datetime", "Decimal": "Decimal", "bytes": "bytes"}


class _Form:
    """Was über einen Parameter bekannt ist: Arten, Vergleichswerte, Schlüssel und Elemente."""

    def __init__(self):
        self.arten: set[str] = set()
        self.werte: list = []
        self.laengen: set[int] = set()
        self.keys: dict[str, _Form] = {}
        self.teil: _Form | None = None

    def element(self) -> _Form:
        self.teil = self.teil or _Form()
        return self.teil


def _angabe(n, f: _Form):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        try:
            n = ast.parse(n.value, mode="eval").body
        except (SyntaxError, ValueError):
            return
    if isinstance(n, ast.Constant) and n.value is None:
        f.arten.add("None")
    elif isinstance(n, ast.BinOp):
        _angabe(n.left, f), _angabe(n.right, f)
    elif isinstance(n, ast.Subscript):
        kopf = n.value.attr if isinstance(n.value, ast.Attribute) else getattr(n.value, "id", "")
        teile = n.slice.elts if isinstance(n.slice, ast.Tuple) else [n.slice]
        if kopf in ("Optional", "Union"):
            f.arten |= {"None"} if kopf == "Optional" else set()
            for t in teile:
                _angabe(t, f)
        elif art := _ARTEN.get(kopf):
            f.arten.add(art)
            if art in ("list", "set"):
                _angabe(teile[0], f.element())
            elif art == "dict" and len(teile) == 2:
                _angabe(teile[1], f.element())
    elif art := _ARTEN.get(n.attr if isinstance(n, ast.Attribute) else getattr(n, "id", "")):
        f.arten.add(art)


def _wert(n):
    """Fester Wert eines Ausdrucks oder None."""
    try:
        w = ast.literal_eval(n)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    return w


def _beobachten(fn, formen: dict[str, _Form], andere: dict | None = None, tiefe: int = 0):
    """Was die Funktion mit ihren Parametern macht, verrät deren Art. `andere`: Funktionen, an die sie sie weitergeben kann."""
    zu = dict(formen)                                      # Ausdruck (als Text) → Form

    def form(n) -> _Form | None:
        if isinstance(n, ast.Name):
            return zu.get(n.id)
        if isinstance(n, ast.BoolOp):                       # „x.get("posten") or []“
            if (f := form(n.values[0])) and not f.arten and (w := _wert(n.values[-1])) is not None:
                f.arten.add(type(w).__name__)
            return f
        if isinstance(n, ast.Subscript) and (f := form(n.value)):
            k = _wert(n.slice)
            if isinstance(k, str):
                f.arten.add("dict")
                return f.keys.setdefault(k, _Form())
            f.arten |= set() if f.arten else {"list"}
            return f.element()
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and (f := form(n.func.value)):
            if n.func.attr == "get" and n.args and isinstance(k := _wert(n.args[0]), str):
                f.arten.add("dict")
                g = f.keys.setdefault(k, _Form())
                if len(n.args) > 1 and (w := _wert(n.args[1])) is not None:
                    g.werte.append(w)
                return g
            if n.func.attr in ("strip", "lower", "upper", "casefold", "title", "lstrip", "rstrip"):
                return f
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("float", "int", "round", "abs", "sorted", "list", "reversed", "enumerate") and n.args:
            return form(n.args[0])
        return None

    def laufen(ziel, quelle):
        f = form(quelle)
        if f and isinstance(quelle, ast.Call) and getattr(quelle.func, "id", "") == "enumerate" and isinstance(ziel, ast.Tuple) and len(ziel.elts) == 2:
            ziel = ziel.elts[1]
        if f and isinstance(ziel, ast.Name):
            f.arten |= set() if f.arten else {"list"}
            zu.setdefault(ziel.id, f.element())
        elif f and isinstance(ziel, ast.Tuple) and not f.arten:
            f.arten.add("list")
            f.element().arten.add(f"tuple{len(ziel.elts)}")
        elif isinstance(quelle, ast.Call) and isinstance(quelle.func, ast.Attribute) and quelle.func.attr in ("items", "values") \
                and (f := form(quelle.func.value)):
            f.arten.add("dict")
            wert = ziel.elts[-1] if isinstance(ziel, ast.Tuple) else ziel
            if isinstance(wert, ast.Name):
                zu.setdefault(wert.id, f.element())
    for _ in range(2):                                     # zweiter Gang: Namen, die erst später bekannt wurden
        for n in ast.walk(fn):
            if isinstance(n, (ast.For, ast.comprehension)):
                laufen(n.target, n.iter)
            elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and (f := form(n.value)):
                zu.setdefault(n.targets[0].id, f)
            elif isinstance(n, ast.Compare):
                seiten = [n.left, *n.comparators]
                for a, op, b in zip(seiten, n.ops, seiten[1:]):
                    for x, y in ((a, b), (b, a)):
                        if isinstance(x, ast.Call) and getattr(x.func, "id", "") == "len" and x.args and isinstance(w := _wert(y), int):
                            innen = x.args[0]
                            while isinstance(innen, ast.Call) and isinstance(innen.func, ast.Attribute):
                                innen = innen.func.value
                            if f := form(innen):
                                f.laengen |= {k for k in (w - 1, w, w + 1) if 0 <= k <= 5000}
                        if (f := form(x)) and (w := _wert(y)) is not None:
                            werte = list(w) if isinstance(op, (ast.In, ast.NotIn)) and isinstance(w, (list, tuple, set)) else [w]
                            f.werte += [v for v in werte if v not in f.werte]
            elif isinstance(n, ast.BinOp):
                for x, y in ((n.left, n.right), (n.right, n.left)):
                    if (f := form(x)) and not f.arten:
                        w = _wert(y)
                        f.arten |= {"str"} if isinstance(w, str) else {"int", "float"}
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and (f := form(n.func.value)):
                f.arten |= {"zeilen"} if n.func.attr == "splitlines" else set()
                f.arten |= {"str"} if n.func.attr in _TEXT_METHODEN else {"dict"} if n.func.attr in _DICT_METHODEN else set()
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("match", "search", "fullmatch", "sub", "findall", "join") and n.args:
                if f := form(n.args[-1]):
                    f.arten |= {"list"} if n.func.attr == "join" else {"str"}
                    if n.func.attr == "join":
                        f.element().arten.add("str")
            elif isinstance(n, ast.Subscript):
                form(n)
            if isinstance(n, ast.Call) and tiefe < 4 and isinstance(n.func, ast.Name) and (g := (andere or {}).get(n.func.id)) and g is not fn:
                namen = [x.arg for x in [*g.args.posonlyargs, *g.args.args]]
                weiter = {k: f for k, a in zip(namen, n.args) if (f := form(a))} | {k.arg: f for k in n.keywords if k.arg and (f := form(k.value))}
                if weiter:
                    _beobachten(g, weiter, andere, tiefe + 1)


def _nachbarn(w) -> list:
    if isinstance(w, bool) or w is None:
        return [w]
    if isinstance(w, int):
        return [w, w - 1, w + 1] if abs(w) <= MAX_ZAHL else []
    if isinstance(w, float):
        return [w, round(w - 0.01, 6), round(w + 0.01, 6)] if abs(w) <= MAX_ZAHL else []
    return [w]


def _treffer(muster: str) -> list[str]:
    """Kurze Texte, auf die ein regulärer Ausdruck passt: je Alternative einer, dazu knapp daneben."""
    try:
        from re import _parser                              # ab Python 3.11
    except ImportError:
        import sre_parse as _parser

    def eins(teile, wahl: int, tiefe: int = 0) -> str:
        out = ""
        for op, a in teile if tiefe < 30 else ():
            art = str(op)
            if art == "LITERAL":
                out += chr(a)
            elif art == "NOT_LITERAL":
                out += "x" if a != ord("x") else "y"
            elif art == "ANY":
                out += "x"
            elif art == "IN":
                neg = a and str(a[0][0]) == "NEGATE"
                menge = set()
                for o, w in a:
                    menge |= {"LITERAL": lambda w=w: {chr(w)}, "RANGE": lambda w=w: {chr(c) for c in range(w[0], min(w[1], w[0] + 200) + 1)},
                              "CATEGORY": lambda w=w: {"CATEGORY_DIGIT": set("5"), "CATEGORY_SPACE": set(" \n"), "CATEGORY_WORD": set("aZ_7"),
                                                       "CATEGORY_NOT_SPACE": set("a."), "CATEGORY_NOT_WORD": set(" ."), "CATEGORY_NOT_DIGIT": set("a")}.get(str(w), set())
                              }.get(str(o), set)()
                gut = sorted(set("a5 .-_/xZ\n") - menge) if neg else sorted(menge)
                out += gut[wahl % len(gut)] if gut else ""
            elif art == "BRANCH":
                out += eins(a[1][wahl % len(a[1])], wahl // max(1, len(a[1])), tiefe + 1)
            elif art == "SUBPATTERN":
                out += eins(a[-1], wahl, tiefe + 1)
            elif art in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
                out += eins(a[2], wahl, tiefe + 1) * min(max(a[0], 1 if wahl % 2 == 0 else a[0]), 20)
        return out
    try:
        baum = _parser.parse(muster)
        texte = list(dict.fromkeys(eins(baum, i)[:300] for i in range(6)))
    except Exception:  # noqa: BLE001 – kein brauchbares Muster: dann ohne solche Texte
        return []
    return [*texte, *(f"a {t} b" for t in texte[:3]), *(t[:-1] for t in texte[:2])]


def _muster(knoten: list) -> list[str]:
    out = []
    for k in (k for n in knoten for k in ast.walk(n)):
        if isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and getattr(k.func.value, "id", "") == "re" and k.args \
                and isinstance(w := _wert(k.args[0]), str) and w not in out:
            out.append(w)
    return out


def _vorrat(f: _Form, feste: list, tiefe: int = 0) -> list[str]:
    """Werte für diese Form, als Python-Ausdrücke. Die wichtigsten stehen vorn."""
    zahlen = [v for w in [*f.werte, *feste] if isinstance(w, (int, float)) for v in _nachbarn(w)]
    texte = [w for w in [*f.werte, *feste] if isinstance(w, str) and len(w) < 200]
    if any("\n" in t for t in texte) or "zeilen" in f.arten:
        texte.append("a\n b\n\nc")
    out: list = []
    arten = set(f.arten)
    if not arten:
        arten |= {type(w).__name__ for w in f.werte} or ({"str", "list"} if f.laengen else set())
    if f.werte:
        out += [repr(v) for w in f.werte for v in _nachbarn(w)]
    if not arten:
        out += [repr(v) for v in [*zahlen[:12], *_ZAHLEN[:4], 0.5, *texte[:4], "", "Abc", True, None]] + ["[]", "[3, 1, 2]", "['b', 'a']", "{}"]
    if "int" in arten:
        out += [repr(v) for v in [*(z for z in zahlen if isinstance(z, int)), *_ZAHLEN]]
    if "float" in arten:
        out += [repr(v) for v in [*(float(z) for z in zahlen), *_KOMMA]]
    if "str" in arten:
        out += [repr("x" * n) for n in sorted(f.laengen)]
        out += [repr(v) for v in [*texte, *(t.upper() for t in texte[:3]), *_WORTE]]
    if "bool" in arten:
        out += ["True", "False"]
    if "NoneType" in arten or "None" in arten:
        out += ["None"]
    if "bytes" in arten:
        out += ["b''", "b'abc'"]
    if "date" in arten:
        out += [f"datetime.date({d})" for d in ("2024, 2, 29", "2023, 12, 31", "2024, 1, 1", "1999, 6, 15")]
    if "datetime" in arten:
        out += [f"datetime.datetime({d})" for d in ("2024, 2, 29, 23, 59", "2023, 12, 31", "2024, 1, 1, 12, 30, 5")]
    if "Decimal" in arten:
        out += [f"Decimal({str(v)!r})" for v in [*zahlen[:9], 0, 1, "19.99", "-1.5"]]
    if tiefe < 3 and (arten & {"list", "set"} or any(a.startswith("tuple") for a in arten)):
        teil = _vorrat(f.element(), feste, tiefe + 1)
        for a in sorted(a for a in arten if a.startswith("tuple")):
            n = int(a[5:] or 2)
            out += ["(" + ", ".join(teil[(i + j) % len(teil)] for j in range(n)) + ",)" for i in range(4)]
        if arten & {"list", "set"}:
            gruppen = [[], teil[:1], teil[:3], teil[1:3], teil[2:7], [teil[0], teil[0]], teil[-3:]] + [[t] for t in teil[1:8]]
            gruppen += [[teil[i % len(teil)] for i in range(n)] for n in sorted(f.laengen)]
            out += ["[" + ", ".join(g) + "]" if "list" in arten else f"set([{', '.join(g)}])" for g in gruppen]
    if tiefe < 3 and "dict" in arten:
        if f.keys:
            je = {k: _vorrat(g, feste, tiefe + 1) for k, g in f.keys.items()}
            for i in range(max(3, min(16, max(map(len, je.values()))))):
                out.append("{" + ", ".join(f"{k!r}: {v[i % len(v)]}" for k, v in je.items()) + "}")
            for k in je:                                    # ein Schlüssel fehlt
                out.append("{" + ", ".join(f"{x!r}: {v[0]}" for x, v in je.items() if x != k) + "}")
        else:
            teil = _vorrat(f.element(), feste, tiefe + 1)
            out += ["{}", "{" + f"'a': {teil[0]}" + "}", "{" + ", ".join(f"{k!r}: {t}" for k, t in zip("bac", teil[1:4])) + "}"]
    return list(dict.fromkeys(out)) or ["None"]


def _aufrufe(quellen: _Projekt, name: str, kopf: ast.arguments) -> list[tuple[list[str], dict[str, str]]]:
    """Aufrufe im Projekt, deren Angaben alle feste Werte sind, auch aus Tests."""
    out = []
    for rel, text in quellen.quellen.items():
        if name not in text or (baum := quellen.baum(rel)) is None:
            continue
        for n in ast.walk(baum):
            if isinstance(n, ast.Call) and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")) == name:
                try:
                    werte = [repr(ast.literal_eval(a)) for a in n.args]
                    kw = {k.arg: repr(ast.literal_eval(k.value)) for k in n.keywords}
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    continue
                if None not in kw and sum(map(len, werte)) < 5000:
                    out.append((werte, kw))
        if len(out) > 60:
            break
    return out


def eingaben(p: _Projekt, name: str, alt: Ausschnitt, neu: Ausschnitt) -> list[tuple[list[str], dict[str, str]]]:
    """Bis zu MAX_FAELLE Aufrufe (Angaben als Python-Ausdrücke), für denselben Code immer dieselben."""
    a = alt.kopf
    lage, nur_kw = [*a.posonlyargs, *a.args], a.kwonlyargs
    formen = {x.arg: _Form() for x in [*lage, *nur_kw]}
    vorgaben = dict(zip([x.arg for x in reversed(lage)], reversed(a.defaults))) | {
        x.arg: d for x, d in zip(nur_kw, a.kw_defaults) if d is not None}
    for x in [*lage, *nur_kw]:
        if x.annotation is not None:
            _angabe(x.annotation, formen[x.arg])
        if x.arg in vorgaben:
            w = _wert(vorgaben[x.arg])
            if w is None:
                formen[x.arg].arten |= {"None"} if formen[x.arg].arten else set()
            else:
                formen[x.arg].werte.append(w)
    for s in (alt, neu):
        funktionen = {n.name: n for n in s.knoten if isinstance(n, ast.FunctionDef)}
        for n in s.knoten:
            if isinstance(n, ast.FunctionDef) and n.name == name:
                umbenannt = dict(zip([x.arg for x in [*n.args.posonlyargs, *n.args.args]], [x.arg for x in lage]))
                umbenannt |= {x.arg: x.arg for x in n.args.kwonlyargs}
                _beobachten(n, {k: formen[v] for k, v in umbenannt.items() if v in formen}, funktionen)
    muster = list(dict.fromkeys(_muster(alt.knoten) + _muster(neu.knoten)))[:12]
    feste = list(dict.fromkeys(t for m in muster for t in _treffer(m)))[:40]
    for s in (alt, neu):
        for n in s.knoten:
            for k in ast.walk(n):
                if isinstance(k, ast.Constant) and isinstance(k.value, (int, float, str)) and not isinstance(k.value, bool) and k.value not in feste \
                        and k.value not in muster:
                    feste.append(k.value)
    feste = feste[:80]
    if not formen:
        return [([], {})]
    vorrat = {k: _vorrat(f, feste) for k, f in formen.items()}
    namen, out = list(vorrat), []

    def fall(wahl: dict[str, str]):
        out.append(([wahl[x.arg] for x in lage], {x.arg: wahl[x.arg] for x in nur_kw}))
    out += _aufrufe(p, name, a)
    mitte, je = {k: v[0] for k, v in vorrat.items()}, max(12, MAX_FAELLE * 6 // 10 // len(namen))
    for k in namen:                                         # einzeln durch die Werte
        for w in vorrat[k][:je if len(namen) > 1 else MAX_FAELLE]:
            fall({**mitte, k: w})
    rnd = random.Random(name)
    for _ in range(MAX_FAELLE if len(namen) > 1 else 0):    # und durcheinander
        fall({k: rnd.choice(v[:80]) for k, v in vorrat.items()})
    einmalig = {json.dumps(f): f for f in out}
    return list(einmalig.values())[:MAX_FAELLE]


# ---------------------------------------------------------------- Ausführen
_LAEUFER = r'''
import builtins, copy, datetime, importlib, json, math, re, sys, time, types
from decimal import Decimal
auftrag = json.load(open(sys.argv[1], encoding="utf-8"))
erlaubt = set(auftrag["module"])
gedruckt = []

class Zeit(BaseException):
    pass

def holen(name, g=None, l=None, fromlist=(), level=0):
    if level or name not in erlaubt and name != "__future__":
        raise ImportError(name)
    return __import__(name, g, l, fromlist, 0)

def drucken(*a, sep=" ", end="\n", file=None, flush=False):
    gedruckt.append(str(sep if sep is not None else " ").join(map(str, a)) + str(end if end is not None else "\n"))

sicher = {n: getattr(builtins, n) for n in auftrag["builtins"] if hasattr(builtins, n)}
sicher.update(__import__=holen, __build_class__=builtins.__build_class__, print=drucken)

def laden(s, seite):
    raeume = {}
    for rel in s["folge"]:
        raum = raeume[rel] = {"__builtins__": sicher, "__name__": "ausschnitt"}
        for name, ziel, was in s["links"][rel]:
            raum[name] = types.SimpleNamespace(**{k: raeume[ziel][v] for k, v in was.items()}) if isinstance(was, dict) else raeume[ziel][was]
        exec(compile(s["texte"][rel], "%s:%s" % (seite, rel), "exec", dont_inherit=True), raum)
    return raeume

def form(x, tiefe=0):
    if tiefe > 12:
        return "…"
    t = type(x)
    if x is None or t in (bool, int, str, bytes):
        return repr(x)[:4000]
    if t is float:
        return "nan" if x != x else "%.12g" % x + ("" if "." in "%.12g" % x or "e" in "%.12g" % x or math.isinf(x) else ".0")
    if t in (list, tuple):
        return ("[%s]" if t is list else "(%s,)") % ", ".join(form(y, tiefe + 1) for y in x[:2000])
    if t in (set, frozenset):
        return t.__name__ + "{" + ", ".join(sorted(form(y, tiefe + 1) for y in x)) + "}"
    if isinstance(x, dict):
        return ("" if t is dict else t.__name__) + "{" + ", ".join(sorted(form(k, tiefe + 1) + ": " + form(v, tiefe + 1) for k, v in x.items())) + "}"
    if isinstance(x, (types.GeneratorType, map, filter, zip, range, enumerate, reversed)) or t.__name__ in ("dict_keys", "dict_values", "dict_items"):
        out = []
        for y in x:
            out.append(form(y, tiefe + 1))
            if len(out) >= 1000:
                break
        return "folge(" + ", ".join(out) + ")"
    if isinstance(x, BaseException):
        return t.__name__ + repr(x.args)
    if callable(x):
        return "<funktion>"
    if getattr(t, "__module__", "") == "ausschnitt" and hasattr(x, "__dict__"):
        return t.__name__ + form(vars(x), tiefe + 1)
    return t.__name__ + ":" + re.sub(r"0x[0-9a-fA-F]+", "0x", repr(x))[:4000]

RAUM = {"datetime": datetime, "Decimal": Decimal, "set": set, "inf": float("inf"), "nan": float("nan"), "__builtins__": {}}

def einmal(f, fall, seite, zeilen, grenze):
    lage, kw = [eval(a, dict(RAUM)) for a in fall[0]], {k: eval(a, dict(RAUM)) for k, a in fall[1].items()}
    gedruckt.clear()
    vor = form([lage, kw])
    ende = time.perf_counter() + grenze

    def spur(rahmen, was, arg):
        datei = rahmen.f_code.co_filename
        if not datei.startswith(seite + ":"):
            return None
        if was == "line":
            zeilen.add((datei, rahmen.f_lineno))
        if time.perf_counter() > ende:
            raise Zeit
        return spur
    sys.settrace(spur)
    try:
        r = f(*lage, **kw)
        erg = ["ok", form(r)]                                # hier läuft auch ein Generator durch
    except Zeit:
        erg = ["zeit", ""]
    except (MemoryError, RecursionError) as e:
        erg = ["fehler", type(e).__name__, ""]
    except Exception as e:
        erg = ["fehler", type(e).__name__, str(e)[:300]]
    finally:
        sys.settrace(None)
    nach = form([lage, kw])
    return erg, nach, "".join(gedruckt)[:4000], vor != nach

def ausfuehrbar(s, seite):
    out = set()
    def rein(c, datei):
        if c.co_flags & 1:                                   # Funktionen, nicht Modul oder Klassenrumpf
            out.update((datei, z) for _a, _b, z in c.co_lines() if z and z != c.co_firstlineno)
        for k in c.co_consts:
            if isinstance(k, types.CodeType):
                rein(k, datei)
    for rel, t in s["texte"].items():
        rein(compile(t, rel, "exec", dont_inherit=True), "%s:%s" % (seite, rel))
    return out

out = []
for nr, a in enumerate(auftrag["funktionen"]):
    e = {"faelle": [], "zeilen": [0, 0], "neu_offen": []}
    try:
        seiten = []
        for s, seite in ((a["alt"], "alt"), (a["neu"], "neu")):
            seiten.append(laden(s, seite)[s["rel"]][s["name"]] if s else None)
        z1, z2 = set(), set()
        for fall in a["faelle"]:
            x = einmal(seiten[0], fall, "alt", z1, 0.3)
            y = einmal(seiten[1], fall, "neu", z2, 2.0) if seiten[1] else None
            e["faelle"].append([x, y])
        alle = ausfuehrbar(a["neu"], "neu") if a["neu"] else ausfuehrbar(a["alt"], "alt")
        getroffen = alle & (z2 if a["neu"] else z1)
        e["zeilen"] = [len(getroffen), len(alle)]
        texte = (a["neu"] or a["alt"])["texte"]
        e["neu_offen"] = [texte[d.split(":", 1)[1]].split("\n")[z - 1].strip()[:120] for d, z in sorted(alle - getroffen)][:5]
    except Exception as f:
        e["grund"] = "%s: %s" % (type(f).__name__, f)
    out.append(e)
print("\n" + auftrag["marke"] + json.dumps(out))
'''


@dataclass
class Befund:
    name: str
    datei: str
    faelle: int = 0                                         # Eingaben mit brauchbarem Ergebnis
    anders: list[tuple[str, str, str]] = field(default_factory=list)      # (Aufruf, vorher, nachher)
    offen: list[str] = field(default_factory=list)          # Zeilen, die keine Eingabe erreicht hat
    grund: str = ""                                         # nicht verglichen, weil …


def _seite(a: Ausschnitt, rel: str, name: str) -> dict:
    return {"texte": a.texte, "folge": a.folge, "links": a.links, "rel": rel, "name": name}


def _starten(funktionen: list[dict], stopp, schutz_fuer) -> list[dict]:
    """Unpruefbar (aus beweis.py), wenn es hier keinen Schreibschutz gibt oder der Lauf scheitert."""
    from . import beweis, compare
    ordner = data_dir() / "beweis" / secrets.token_hex(4)
    raum = ordner / "vergleich"
    raum.mkdir(parents=True)
    schutz = None
    try:
        marke = secrets.token_hex(8)
        (raum / "lauf.py").write_text(_LAEUFER, encoding="utf-8")
        (raum / "auftrag.json").write_text(json.dumps({"marke": marke, "module": sorted(MODULE), "builtins": sorted(_BUILTINS),
                                                       "funktionen": funktionen}), encoding="utf-8")
        schutz = (schutz_fuer or beweis._abschottung)(raum)
        env = {"PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        env = {**{k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASS", k, re.I) and not k.upper().startswith("PYTHON")}, **env}
        p = schutz.starten([*compare.python_cmd(), "-S", "-E", "lauf.py", "auftrag.json"], env=schutz.umgebung(env, zwischenspeicher=False), cwd=raum)
        aus, ende = programme.Ausgabe(p.stdout), time.perf_counter() + ZEIT
        while True:
            try:
                p.wait(timeout=0.05)
                break
            except subprocess.TimeoutExpired:
                if time.perf_counter() > ende or stopp():
                    programme.kill_tree(p)
                    raise beweis.Unpruefbar(sprache.t("Der Vergleich dauerte zu lange.")) from None
        text = aus.fertig().decode("utf-8", "replace")
        if marke not in text:
            raise beweis.Unpruefbar(sprache.t("Der Vergleich ließ sich nicht ausführen: {0}", text.strip()[-300:]))
        return json.loads(text.split(marke, 1)[1])
    except OSError as e:
        raise beweis.Unpruefbar(sprache.t("Der Vergleich ließ sich nicht ausführen: {0}", e)) from None
    finally:
        if schutz is not None and hasattr(schutz, "entfernen"):
            try:
                schutz.entfernen()
            except Exception:  # noqa: BLE001 – die App holt das beim nächsten Start nach
                pass
        shutil.rmtree(ordner, ignore_errors=True)


def _brauchbar(erg: list) -> bool:
    """Falsche Arten von Eingaben (TypeError, AttributeError) sagen nichts über den Umbau."""
    return erg[0] == "ok" or erg[0] == "fehler" and erg[1] not in ("TypeError", "AttributeError", "MemoryError", "RecursionError")


def _zeigen(erg: list) -> str:
    return erg[1] if erg[0] == "ok" else sprache.t("läuft zu lange") if erg[0] == "zeit" else f"{erg[1]}: {erg[2]}".rstrip(": ")


def _kurz(t: str, n: int = 160) -> str:
    return t if len(t) <= n else t[:n - 1] + "…"


def _aufruf(name: str, fall) -> str:
    return f"{name}({', '.join([*fall[0], *(f'{k}={v}' for k, v in fall[1].items())])})"


def _pflicht(a: ast.arguments) -> tuple[int, int, set[str], set[str]]:
    lage = [*a.posonlyargs, *a.args]
    return (len(lage) - len(a.defaults), 999 if a.vararg else len(lage), {x.arg for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is None},
            {x.arg for x in a.kwonlyargs})


def paare(alt: _Projekt, neu: _Projekt, geaendert: set[str]) -> list[tuple[str, str, str]]:
    """(Name, Datei vorher, Datei nachher) der Funktionen, die der Auftrag berührt haben kann."""
    def oben(p: _Projekt, rel: str) -> set[str]:
        return {n.name for n in getattr(p.baum(rel), "body", ()) if isinstance(n, FUNKTION)} if rel in p.quellen else set()
    dateien = sorted(r for r in geaendert if r.endswith(".py") and not _ist_test(r))
    out = []
    for rel in dateien:
        for name in sorted(oben(alt, rel)):
            ziele = [rel] if name in oben(neu, rel) else [r for r in dateien if name in oben(neu, r) and name not in oben(alt, r)]
            if len(ziele) == 1:
                out.append((name, rel, ziele[0]))
    return out


def vergleichen(vorher: dict[str, str], nachher: dict[str, str], stopp=lambda: False, schutz_fuer=None) -> list[Befund]:
    """Alle Python-Quelltexte des Projekts vor und nach dem Auftrag → ein Befund je Funktion, deren Code sich geändert hat."""
    alt, neu = _Projekt(vorher), _Projekt(nachher)
    out, auftraege, wer = [], [], []
    for name, von, nach in paare(alt, neu, {r for r in vorher.keys() | nachher.keys() if vorher.get(r) != nachher.get(r)}):
        b = Befund(name, nach)
        try:
            b_alt = ausschnitt(alt, von, name)
        except Unrein as e:
            if _gleich(alt, von, neu, nach, name):
                continue
            b.grund = str(e)
            out.append(b)
            continue
        try:
            b_neu = ausschnitt(neu, nach, name)
            if sorted(ast.dump(n) for n in b_alt.knoten) == sorted(ast.dump(n) for n in b_neu.knoten):
                continue                                    # nur verschoben oder gar nicht berührt
            wenig, viel, muss, kann = _pflicht(b_neu.kopf)
            lage, *_, ihre = _pflicht(b_alt.kopf)
            alle = len(b_alt.kopf.posonlyargs + b_alt.kopf.args)
            if b_alt.kopf.vararg or b_alt.kopf.kwarg or not wenig <= alle <= viel or not muss <= ihre or not ihre <= kann:
                raise Unrein(sprache.t("ihre Parameter haben sich geändert oder sind beliebig viele"))
            faelle = eingaben(alt, name, b_alt, b_neu)
        except Unrein as e:
            b.grund = str(e)
            out.append(b)
            continue
        out.append(b)
        if len(auftraege) >= MAX_FUNKTIONEN:
            b.grund = sprache.t("es wären zu viele Funktionen")
            continue
        auftraege.append({"alt": _seite(b_alt, von, name), "neu": _seite(b_neu, nach, name), "faelle": faelle})
        wer.append(b)
    if not auftraege:
        return out
    for b, a, e in zip(wer, auftraege, _starten(auftraege, stopp, schutz_fuer)):
        if e.get("grund"):
            b.grund = _kurz(e["grund"])
            continue
        arten = set()                                       # verschiedene Wirkungen: Ergebnis, veränderte Eingabe, Ausgabe
        for fall, (x, y) in zip(a["faelle"], e["faelle"]):
            if not _brauchbar(x[0]):
                continue
            arten.add((*x[0][:2], x[2], x[1] if x[3] else ""))
            b.faelle += 1
            gleich = x[0][:2] == y[0][:2] and x[1:3] == y[1:3]
            if not gleich:
                vorher_t, nachher_t = _zeigen(x[0]), _zeigen(y[0])
                if vorher_t == nachher_t or x[0][:2] == y[0][:2]:       # Ergebnis gleich, aber Eingabe verändert oder anderes gedruckt
                    vorher_t, nachher_t = (x[1], y[1]) if x[1] != y[1] else (repr(x[2]), repr(y[2]))
                b.anders.append((_kurz(_aufruf(b.name, fall)), _kurz(vorher_t), _kurz(nachher_t)))
        # Kommt immer dasselbe heraus, belegt das nichts: Die Wirkung liegt dann woanders, etwa in einem Zwischenspeicher
        if a["faelle"] != [([], {})] and not b.anders and (b.faelle < MIN_FAELLE or len(arten) < 2):
            b.grund, b.faelle = sprache.t("es fanden sich keine passenden Eingaben"), 0
        elif e["zeilen"][0] < e["zeilen"][1]:
            b.offen = e["neu_offen"]
        b.anders.sort(key=lambda t: len(t[0]))
    return out


def _gleich(alt: _Projekt, von: str, neu: _Projekt, nach: str, name: str) -> bool:
    """Steht die Funktion selbst unverändert da? (Für Funktionen, deren Umfeld sich nicht prüfen lässt.)"""
    def knoten(p, rel):
        return [ast.dump(_ohne_angaben(n)) for n in p.baum(rel).body if isinstance(n, FUNKTION) and n.name == name]
    return knoten(alt, von) == knoten(neu, nach)


# ---------------------------------------------------------------- Ergebnis sagen
def fuers_modell(befunde: list[Befund]) -> str:
    """Rückfrage an das Modell; leer, wenn sich nirgends etwas geändert hat."""
    zeilen = [f"- {b.datei}: {aufruf} returned {vorher} before, now {nachher}" for b in befunde for aufruf, vorher, nachher in b.anders[:3]]
    return "\n".join(zeilen[:12])


def bericht(befunde: list[Befund]) -> str:
    """Ein bis drei Sätze für den Nutzer. Leer, wenn keine geänderte Funktion dabei war."""
    gleich, anders, offen = [b for b in befunde if b.faelle and not b.anders], [b for b in befunde if b.anders], [b for b in befunde if b.grund]
    saetze = []
    if anders:
        a, vorher, nachher = anders[0].anders[0]
        saetze.append(sprache.t("Verhalten geändert bei: {0}. Zum Beispiel ergab {1} vorher {2}, jetzt {3}.",
                                ", ".join(b.name for b in anders[:6]), a, vorher, nachher))
    if gleich:
        saetze.append(sprache.t("Alt gegen neu verglichen: {0} mit zusammen {1} Eingaben, gleiche Ergebnisse.",
                                ", ".join(b.name for b in gleich[:6]) + (" …" if len(gleich) > 6 else ""), sum(b.faelle for b in gleich)))
        if luecken := [b.name for b in gleich if b.offen]:
            saetze.append(sprache.t("Nicht jede Zeile kam dabei zum Zug in: {0}.", ", ".join(luecken[:6])))
    if offen and (gleich or anders):
        saetze.append(sprache.t("Nicht vergleichbar: {0}.", "; ".join(f"{b.name} ({b.grund})" for b in offen[:3]) + (" …" if len(offen) > 3 else "")))
    return " ".join(saetze)


# ---------------------------------------------------------------- Bleibende Tests aus dem heutigen Verhalten
MAX_TESTS = 15


def _fester_wert(t: str) -> bool:
    try:
        ast.literal_eval(t)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False
    return True


def testdatei(quellen: dict[str, str], rel: str, name: str, stopp=lambda: False, schutz_fuer=None) -> tuple[str, str, int]:
    """(Pfad, Inhalt, Zahl der Fälle) einer Testdatei, die festhält, was die Funktion heute liefert. Unrein mit dem Grund."""
    from .kleinfehler import _modulname
    p = _Projekt(quellen)
    a = ausschnitt(p, rel, name)
    faelle = eingaben(p, name, a, a)
    e = _starten([{"alt": _seite(a, rel, name), "neu": None, "faelle": faelle}], stopp, schutz_fuer)[0]
    if e.get("grund"):
        raise Unrein(_kurz(e["grund"]))
    gut, je_ergebnis = [], {}
    for fall, (x, _y) in zip(faelle, e["faelle"]):
        art = x[0]
        text = "".join([*fall[0], *fall[1].values()])
        if x[2] or x[3] or "datetime" in text or "Decimal" in text or len(text) > 300 or "nan" in art[1] or "inf" in art[1]:
            continue
        if art[0] == "ok" and _fester_wert(art[1]) and len(art[1]) < 400 or art[0] == "fehler" and hasattr(builtins, art[1]) and _brauchbar(art):
            je_ergebnis.setdefault(tuple(art[:2]), []).append((fall, art))
    # Vorrang haben Texte und Grenzwerte, die im Code stehen, danach neue Ergebnisse und kurze Aufrufe
    wichtig = {repr(v) for n in a.knoten for k in ast.walk(n) if isinstance(k, ast.Constant) and isinstance(k.value, (int, str)) for v in _nachbarn(k.value)}
    vorrat, gesehen = [t for g in je_ergebnis.values() for t in g], set()

    def merkmale(t) -> set:
        (lage, kw), art = t
        return {(i, w) for i, w in [*enumerate(lage), *kw.items()] if w in wichtig} | {tuple(art[:2])}
    while vorrat and len(gut) < MAX_TESTS:
        t = max(vorrat, key=lambda t: (len(merkmale(t) - gesehen), -len(str(t[0]))))
        vorrat.remove(t)
        gesehen |= merkmale(t)
        gut.append(t)
    if len(je_ergebnis) < 2 or len(gut) < 3:
        raise Unrein(sprache.t("es fanden sich keine passenden Eingaben"))
    ordner = next((d for d in ("tests", "test") if any(r.startswith(d + "/") for r in quellen)), "" if "/" not in rel else "tests")
    stamm = f"test_{Path(rel).stem}_{name}".replace("__", "_")
    ziel = f"{ordner}/{stamm}.py".lstrip("/")
    kopf = ['"""' + sprache.t("Hält fest, was {0} am Tag der Erstellung lieferte. Ob das richtig ist, wurde nicht geprüft.", name), "",
            sprache.t("Erzeugt von AI Code Assistant.") + '"""', "import math", "import unittest", "", f"from {_modulname(rel)} import {name}", "", "",
            f"class {''.join(w.capitalize() for w in name.split('_')) or 'Verhalten'}Test(unittest.TestCase):"]
    werte = [f for f in gut if f[1][0] == "ok"]
    fehler = [f for f in gut if f[1][0] == "fehler"]
    if werte:
        kopf += ["    def test_ergebnisse(self):", "        for ergebnis, erwartet in ("]
        kopf += [f"            (lambda: {_aufruf(name, f)}, {art[1]})," for f, art in werte]
        kopf += ["        ):", "            with self.subTest(erwartet=erwartet):", "                wert = ergebnis()",
                 "                if isinstance(erwartet, float):", "                    self.assertTrue(math.isclose(wert, erwartet, rel_tol=1e-9, abs_tol=1e-12), wert)",
                 "                else:", "                    self.assertEqual(wert, erwartet)"]
    if not any(isinstance(ast.literal_eval(art[1]), float) for _f, art in werte):
        kopf.remove("import math")
        i = next((i for i, z in enumerate(kopf) if "isinstance(erwartet, float)" in z), None)
        if i is not None:
            kopf[i:i + 4] = ["                self.assertEqual(wert, erwartet)"]
    if fehler:
        kopf += [""] * bool(werte) + ["    def test_fehler(self):"]
        for f, art in fehler:
            kopf += [f"        with self.assertRaises({art[1]}):", f"            {_aufruf(name, f)}"]
    kopf += ["", "", 'if __name__ == "__main__":', "    unittest.main()"]
    return ziel, "\n".join(kopf) + "\n", len(gut)
