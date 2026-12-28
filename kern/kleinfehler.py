"""Kleine, eindeutige Fehler nach einer Änderung selbst beheben, statt das Modell dafür eine Runde drehen zu lassen.

Drei Arten:
* fehlender Import mit genau einer möglichen Quelle (Python; TypeScript und JavaScript über den Sprachserver),
* Import, den erst diese Änderung überflüssig gemacht hat (Python),
* Format nach den Regeln des Projekts (ruff, black, prettier, eslint).

Grundsatz: Im Zweifel geschieht nichts, dann meldet der Prüfer den Fehler wie bisher dem Modell. Dieses Modul schreibt keine
Datei. Es liefert neue Inhalte; der Agent schreibt sie, prüft noch einmal und nimmt sie zurück, wenn etwas Neues rot wird.
"""
from __future__ import annotations

import ast
import builtins
import importlib
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import lint, pycheck, sprache


@dataclass(frozen=True)
class Quelle:
    """`from modul import name as als`; ohne name: `import modul as als`."""
    modul: str
    name: str = ""
    als: str = ""

    def text(self) -> str:
        kopf = f"from {self.modul} import {self.name}" if self.name else f"import {self.modul}"
        return kopf + (f" as {self.als}" if self.als else "")


@dataclass
class Plan:
    texte: dict[str, str]                  # Pfad → neuer Inhalt
    was: list[tuple[str, str]]             # (Pfad, Beschreibung für den Nutzer)

    def __bool__(self) -> bool:
        return bool(self.texte)


# ---------------------------------------------------------------- Python: fehlender Import
# Namen, die in Python-Code so gut wie immer aus genau diesem Modul der Standardbibliothek kommen
_STD_NAMEN = {
    "pathlib": "Path PurePath PurePosixPath PureWindowsPath",
    "dataclasses": "dataclass asdict",
    "collections": "defaultdict OrderedDict deque namedtuple Counter ChainMap",
    "functools": "partial lru_cache wraps reduce cached_property singledispatch",
    "enum": "Enum IntEnum StrEnum IntFlag",
    "abc": "ABC abstractmethod",
    "decimal": "Decimal ROUND_HALF_UP ROUND_HALF_EVEN ROUND_DOWN ROUND_UP InvalidOperation",
    "fractions": "Fraction",
    "typing": "Any Optional Union Literal TypeVar Protocol NamedTuple TypedDict ClassVar",
    "contextlib": "contextmanager",
    "datetime": "timedelta",
    "io": "StringIO BytesIO",
    "concurrent.futures": "ThreadPoolExecutor ProcessPoolExecutor",
    "textwrap": "dedent",
}
_STD_QUELLE = {n: Quelle(m, n) for m, namen in _STD_NAMEN.items() for n in namen.split()}
# Module, die man als `modul.etwas` benutzt. Das Modul wird hier geladen, um „etwas“ zu prüfen: nur harmlose aufnehmen.
_STD_MODULE = set("argparse ast base64 bisect calendar collections contextlib copy csv dataclasses datetime decimal difflib enum "
                  "functools getpass glob hashlib heapq html importlib inspect io itertools json logging math mimetypes operator os "
                  "pathlib pickle platform queue random re secrets shlex shutil signal socket sqlite3 statistics string struct "
                  "subprocess sys tempfile textwrap threading time traceback typing unicodedata uuid warnings zipfile zlib".split())
_DATETIME_KLASSE = {"now", "today", "utcnow", "strptime", "fromisoformat", "fromtimestamp", "combine"}


def _baum(text: str) -> ast.Module | None:
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _ist_test(rel: str) -> bool:
    teile = PurePosixPath(rel).parts
    return teile[-1].startswith("test_") or teile[-1].endswith("_test.py") or teile[-1] == "conftest.py" or "tests" in teile[:-1]


def _importe(baum: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Importe auf oberster Ebene, ohne die in try/if."""
    return [n for n in baum.body if isinstance(n, (ast.Import, ast.ImportFrom))]


def _modulname(rel: str) -> str:
    teile = rel[:-3].split("/")
    return ".".join(teile[:-1] if teile[-1] == "__init__" else teile)


def _voller_name(rel: str, n: ast.ImportFrom) -> str | None:
    """Modul eines `from … import`, relative Angaben aufgelöst zum vollen Namen."""
    if not n.level:
        return n.module or ""
    ordner = rel.split("/")[:-1]
    if n.level - 1 > len(ordner):
        return None
    basis = ordner[:len(ordner) - (n.level - 1)]
    return ".".join(basis + ([n.module] if n.module else []))


class _Projekt:
    """Python-Dateien des Projekts: wer definiert was, wer importiert wen."""

    def __init__(self, quellen: dict[str, str]):
        self.quellen = quellen
        self.module = lint._module_names(quellen)
        self._baeume: dict[str, ast.Module | None] = {}

    def baum(self, rel: str) -> ast.Module | None:
        if rel not in self._baeume:
            self._baeume[rel] = _baum(self.quellen[rel])
        return self._baeume[rel]

    def definiert(self, rel: str) -> dict[str, str]:
        """Name → „funktion“, „klasse“ oder „konstante“ (nur Großschreibung) auf oberster Ebene."""
        out: dict[str, str] = {}
        for n in getattr(self.baum(rel), "body", ()):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[n.name] = "funktion"
            elif isinstance(n, ast.ClassDef):
                out[n.name] = "klasse"
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                for z in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    if isinstance(z, ast.Name) and z.id.isupper():
                        out[z.id] = "konstante"
        return out

    def datei(self, rel: str, modul: str, relativ: bool = False) -> str | None:
        """Projektdatei zu einem Modulnamen, so wie `rel` ihn schreibt (auch der bloße Name einer Nachbardatei)."""
        ordner = "/".join(rel.split("/")[:-1])
        nachbar = (ordner + "/" if ordner else "") + modul.replace(".", "/")
        for kand in ([] if relativ else [nachbar + ".py", nachbar + "/__init__.py"]):
            if kand in self.quellen:
                return kand
        return self.module.get(modul)

    def laedt(self, rel: str) -> set[str]:
        """Projektdateien, die `rel` beim Laden importiert (alles außerhalb von Funktionen)."""
        out: set[str] = set()
        todo = list(getattr(self.baum(rel), "body", ()))
        while todo:
            n = todo.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(n, ast.Import):
                out |= {f for a in n.names if (f := self.datei(rel, a.name))}
            elif isinstance(n, ast.ImportFrom):
                modul = _voller_name(rel, n)
                if modul is None:
                    continue
                namen = [modul] + [f"{modul}.{a.name}" if modul else a.name for a in n.names]
                out |= {f for m in namen if m and (f := self.datei(rel, m, bool(n.level)))}
            else:
                todo += [k for k in ast.iter_child_nodes(n) if isinstance(k, (ast.stmt, ast.ExceptHandler))]
        return out

    def erreicht(self, von: str, ziel: str) -> bool:
        """Lädt `von` direkt oder über andere Dateien `ziel`? Dann gäbe ein Import in Gegenrichtung einen Kreis."""
        gesehen, todo = {von}, [von]
        while todo:
            for f in self.laedt(todo.pop()):
                if f == ziel:
                    return True
                if f not in gesehen:
                    gesehen.add(f)
                    todo.append(f)
        return False


def _bindungen(rel: str, baum: ast.Module) -> dict[str, tuple[Quelle, str]]:
    """Gebundener Name → (Import wie geschrieben, voller Modulname) für die Importe auf oberster Ebene."""
    out: dict[str, tuple[Quelle, str]] = {}
    for n in _importe(baum):
        for a in n.names:
            if isinstance(n, ast.Import):
                if a.asname or "." not in a.name:
                    out[a.asname or a.name] = (Quelle(a.name, "", a.asname or ""), a.name)
            elif a.name != "*" and n.module != "__future__":
                out[a.asname or a.name] = (Quelle("." * n.level + (n.module or ""), a.name, a.asname or ""),
                                           _voller_name(rel, n) or "")
    return out


def _nutzung(baum: ast.Module, name: str) -> tuple[bool, set[str], bool]:
    """(immer als name.attr benutzt?, diese Attribute, irgendwo aufgerufen?)"""
    attribute, alle, aufruf = set(), 0, False
    for n in ast.walk(baum):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == name:
            attribute.add(n.attr)
            alle -= 1
        if isinstance(n, ast.Name) and n.id == name:
            alle += 1
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name:
            aufruf = True
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and any(
                isinstance(d, ast.Name) and d.id == name for d in n.decorator_list):
            aufruf = True
    return bool(attribute) and alle == 0, attribute, aufruf


def _selbst_gebunden(baum: ast.Module, name: str) -> bool:
    """Kommt der Name in der Datei auch als Variable oder Parameter vor? Dann fehlt eher ein Wert als ein Import."""
    return any(isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Load)
               or isinstance(n, ast.arg) and n.arg == name for n in ast.walk(baum))


def _std_quelle(name: str, nur_attribute: bool, attribute: set[str]) -> Quelle | None:
    if name in _STD_QUELLE:
        return _STD_QUELLE[name]
    if not nur_attribute or name not in _STD_MODULE:
        return None
    if name == "datetime" and attribute <= _DATETIME_KLASSE:
        return Quelle("datetime", "datetime")
    modul = importlib.import_module(name)
    return Quelle(name) if all(hasattr(modul, a) for a in attribute) else None


def _schreibweise(p: _Projekt, rel: str, ziel: str, name: str) -> Quelle | None:
    """Wie importiert man `name` aus der Datei `ziel` hier? So, wie es das Projekt an dieser Stelle schon tut."""
    ordner = rel.split("/")[:-1]
    voll = _modulname(ziel)

    def stil(datei: str) -> tuple[set[str], bool, bool]:
        genau, relativ, ganz = set(), False, False
        baum = p.baum(datei)
        for n in _importe(baum) if baum else ():
            if not isinstance(n, ast.ImportFrom):
                continue
            modul = _voller_name(datei, n)
            f = p.datei(datei, modul, bool(n.level)) if modul is not None else None
            if n.level:
                relativ = True
            elif f and modul == _modulname(f) and "." in modul:
                ganz = True
            if f == ziel:
                genau.add("." * n.level + (n.module or ""))
        return genau, relativ, ganz
    nachbarn = [r for r in p.quellen if r != rel and r.split("/")[:-1] == ordner]
    genau, relativ, ganz = stil(rel)
    for r in nachbarn if not genau else ():
        g, r2, g2 = stil(r)
        genau, relativ, ganz = genau | g, relativ or r2, ganz or g2
    if genau:
        return Quelle(genau.pop(), name) if len(genau) == 1 else None
    if relativ and ganz:
        return None
    paket = "/".join([*ordner, "__init__.py"]) in p.quellen
    if relativ and ordner:
        teile = voll.split(".") if voll else []
        gleich = 0
        while gleich < min(len(ordner), len(teile)) and ordner[gleich] == teile[gleich]:
            gleich += 1
        return Quelle("." * (len(ordner) - gleich + 1) + ".".join(teile[gleich:]), name) if gleich else None
    if ganz or not ordner:
        return Quelle(voll, name) if voll else None
    if not paket and ziel.split("/")[:-1] == ordner:
        return Quelle(PurePosixPath(ziel).stem, name)
    return None


def _projektmodul(p: _Projekt, rel: str, name: str, attribute: set[str]) -> Quelle | None:
    """`from . import modul`, geschrieben wie in den Nachbardateien, wenn das Modul alle benutzten Namen hat."""
    ordner, schreibweisen, ziel = rel.split("/")[:-1], set(), None
    for datei in p.quellen:
        if datei == rel or datei.split("/")[:-1] != ordner or (b := p.baum(datei)) is None or name not in (fund := _bindungen(datei, b)):
            continue
        q, voll = fund[name]
        ziel = p.datei(datei, f"{voll}.{q.name}" if q.name else voll, q.modul.startswith("."))
        schreibweisen.add(q)
    if ziel is None or len(schreibweisen) != 1 or ziel == rel or p.erreicht(ziel, rel) or (b := p.baum(ziel)) is None:
        return None
    hat = set(_bindungen(ziel, b)) | {n.name for n in b.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))} \
        | {n.id for n in ast.walk(b) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    return schreibweisen.pop() if attribute <= hat else None


def quelle_finden(p: _Projekt, rel: str, name: str, alt: str | None) -> Quelle | None:
    """Der eine Import, der `name` in `rel` erklärt, oder None (keiner, mehrere, unsicher)."""
    baum = p.baum(rel)
    if baum is None or name.startswith("_") or name == "main" or _selbst_gebunden(baum, name):
        return None
    nur_attribute, attribute, aufruf = _nutzung(baum, name)
    # Die Datei hatte den Import vor der Änderung selbst: dann ist er nur verloren gegangen
    if alt is not None and (alter := _baum(alt)) is not None and name in (frueher := _bindungen(rel, alter)):
        q, voll = frueher[name]
        datei = p.datei(rel, voll, q.modul.startswith("."))
        if datei is None:
            im_projekt = voll.split(".")[0] in {m.split(".")[0] for m in p.module}
            return None if im_projekt or q.modul.startswith(".") else q
        if datei == rel or q.name and q.name not in p.definiert(datei) and not p.datei(rel, f"{voll}.{q.name}"):
            return None
        return None if p.erreicht(datei, rel) else q
    ziele = []
    for datei in p.quellen:
        art = p.definiert(datei).get(name) if datei != rel and re.search(rf"\b{re.escape(name)}\b", p.quellen[datei]) \
            and not _ist_test(datei) else None
        if art == "funktion" and not aufruf:
            return None                        # wahrscheinlich ist eine Variable gemeint, die zufällig so heißt
        if art:
            ziele.append(datei)
    std = _std_quelle(name, nur_attribute, attribute)
    vorbilder: set[tuple[str, str, str]] = set()
    for datei, text in p.quellen.items():
        if datei == rel or not re.search(rf"import\b.*\b{re.escape(name)}\b|^\s+{re.escape(name)}\b", text, re.M):
            continue
        if (b := p.baum(datei)) is not None and (fund := _bindungen(datei, b).get(name)):
            q, voll = fund
            vorbilder.add((p.datei(datei, voll, q.modul.startswith(".")) or voll, q.name, q.als))
    if ziele:
        if len(ziele) > 1 or std or vorbilder - {(ziele[0], name, "")} or p.erreicht(ziele[0], rel):
            return None
        return _schreibweise(p, rel, ziele[0], name)
    if len(vorbilder) > 1:
        return None
    if vorbilder and not std and nur_attribute and (q := _projektmodul(p, rel, name, attribute)):
        return q
    if vorbilder:
        modul, original, als = vorbilder.pop()
        q = Quelle(modul, original, als)
        if modul in p.quellen or std and std != q or not (nur_attribute or aufruf or name[:1].isupper()):
            return None
        return q
    return None if name in p.module else std


def _zeilenweise(n: ast.stmt, zeilen: list[str]) -> bool:
    """Steht die Anweisung allein auf ihren Zeilen, ohne Kommentar und ohne Semikolon?"""
    stueck = zeilen[n.lineno - 1:n.end_lineno]
    return n.col_offset == 0 and not any(z in s for s in stueck for z in "#;\\")


def import_einfuegen(p: _Projekt, rel: str, text: str, q: Quelle, benutzt_ab: int) -> str | None:
    """Text mit dem Import; None, wenn keine sichere Stelle dafür zu finden ist. benutzt_ab: erste Zeile mit dem Namen."""
    baum = _baum(text)
    if baum is None or not baum.body:
        return None
    zeilen = text.split("\n")
    alle = _importe(baum)
    if q.name:
        for n in alle:
            if not isinstance(n, ast.ImportFrom) or "." * n.level + (n.module or "") != q.modul \
                    or not _zeilenweise(n, zeilen) or n.end_lineno >= benutzt_ab:
                continue
            stueck = q.name + (f" as {q.als}" if q.als else "")
            if n.lineno == n.end_lineno:
                zeile = zeilen[n.lineno - 1].rstrip()
                neu = zeile[:-1].rstrip().rstrip(",") + f", {stueck})" if zeile.endswith(")") else f"{zeile}, {stueck}"
                if len(neu) <= max(100, max(map(len, zeilen))):
                    zeilen[n.lineno - 1] = neu
                    return "\n".join(zeilen)
            elif zeilen[n.end_lineno - 1].strip() == ")":
                davor = zeilen[n.end_lineno - 2]
                if n.end_lineno - 1 > n.lineno and davor.strip():
                    zeilen[n.end_lineno - 2] = davor.rstrip().rstrip(",") + ","
                    zeilen.insert(n.end_lineno - 1, davor[:len(davor) - len(davor.lstrip())] + stueck + ",")
                    return "\n".join(zeilen)
    erste = 1 if ast.get_docstring(baum, clean=False) is not None else 0
    block = None
    for n in baum.body[erste:]:
        if not isinstance(n, (ast.Import, ast.ImportFrom)):
            break
        block = n
    modul = q.modul.lstrip(".")
    if q.modul.startswith(".") or p.datei(rel, modul):
        # Projektmodule stehen manchmal erst hinter `sys.path.insert(…)`: dort einreihen
        eigene = [n for n in alle if isinstance(n, ast.ImportFrom) and (n.level or p.datei(rel, n.module or ""))
                  or isinstance(n, ast.Import) and any(p.datei(rel, a.name) for a in n.names)]
        if eigene:
            block = eigene[-1]
        elif alle and re.search(r"^sys\.path\b", text, re.M):
            return None
    if block is not None:
        if block.end_lineno >= benutzt_ab:
            return None
        zeilen.insert(block.end_lineno, q.text())
        return "\n".join(zeilen)
    if len(baum.body) <= erste:
        return None
    naechste = baum.body[erste]
    leer = 2 if isinstance(naechste, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else 1
    if erste:
        ab = baum.body[0].end_lineno
        while ab < len(zeilen) and not zeilen[ab].strip():
            ab += 1
        zeilen[baum.body[0].end_lineno:ab] = ["", q.text()] + [""] * leer
    else:
        ab = min([naechste.lineno] + [d.lineno for d in getattr(naechste, "decorator_list", [])]) - 1
        while ab and zeilen[ab - 1].lstrip().startswith("#") and not re.match(r"#!|#.*coding[:=]", zeilen[ab - 1]):
            ab -= 1                            # der Kommentar über einer Funktion bleibt bei ihr
        zeilen[ab:ab] = [q.text()] + [""] * leer
    return "\n".join(zeilen)


# ---------------------------------------------------------------- Python: überflüssig gewordener Import
_NEBENWIRKUNG = {"readline", "rlcompleter", "antigravity", "this", "__future__"}
_HARMLOSE_BASEN = {n for n in dir(builtins) if isinstance(getattr(builtins, n), type)} | {
    "ABC", "Enum", "IntEnum", "StrEnum", "NamedTuple", "Protocol", "TypedDict"}


def _nur_definitionen(p: _Projekt, rel: str) -> bool:
    """Bewirkt das Laden dieser Datei nichts außer Definitionen? Nur dann darf ihr Import wegfallen."""
    baum = p.baum(rel)
    if baum is None or rel.endswith("__init__.py"):
        return False
    for n in baum.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            namen = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
            if getattr(n, "level", 0) or any(not _standard(p, rel, m) for m in namen):
                return False
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if n.decorator_list:
                return False
        elif isinstance(n, ast.ClassDef):
            if n.keywords or any(not (isinstance(b, ast.Name) and b.id in _HARMLOSE_BASEN) for b in n.bases) \
                    or any(not (isinstance(d, ast.Name) and d.id == "dataclass") for d in n.decorator_list):
                return False
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            if any(isinstance(k, (ast.Call, ast.Attribute, ast.Subscript)) for k in ast.walk(n.value or ast.Constant(None))):
                return False
        elif not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
            return False
    return True


def _standard(p: _Projekt, rel: str, modul: str) -> bool:
    kopf = modul.split(".")[0]
    return kopf in sys.stdlib_module_names and kopf not in _NEBENWIRKUNG and p.datei(rel, modul) is None


def _woanders_gebraucht(p: _Projekt, rel: str, name: str) -> bool:
    """Holt sich eine andere Datei den Namen aus dieser (`from a import os`, `a.os`, `patch("a.os")`)?"""
    stamm = PurePosixPath(rel).stem
    for datei, text in p.quellen.items():
        if datei == rel or not re.search(rf"\b{re.escape(stamm)}\b", text):
            continue
        baum = p.baum(datei)
        if baum is None:
            return True
        aliase = {stamm}
        for n in ast.walk(baum):
            if isinstance(n, ast.ImportFrom):
                if (n.module or "").split(".")[-1] == stamm and any(a.name in (name, "*") for a in n.names):
                    return True
                aliase |= {a.asname for a in n.names if a.name == stamm and a.asname}
            elif isinstance(n, ast.Import):
                aliase |= {a.asname for a in n.names if a.name.split(".")[-1] == stamm and a.asname}
        wer = "|".join(map(re.escape, aliase))
        if re.search(rf"\b(?:{wer})(?:\.|\s*,\s*[\"']){re.escape(name)}\b", text):
            return True
    return False


def _nur_im_import(text: str, name: str, n: ast.stmt) -> bool:
    """Steht der Name außerhalb seines Imports nirgends, auch nicht in Texten und Kommentaren?"""
    zeilen = text.split("\n")
    rest = "\n".join(zeilen[:n.lineno - 1] + zeilen[n.end_lineno:])
    return not re.search(rf"\b{re.escape(name)}\b", rest)


def ueberfluessige(p: _Projekt, rel: str, alt: str | None, neu: str) -> tuple[str, list[str]]:
    """(Text ohne die Importe, die erst durch diese Änderung unbenutzt sind, ihre Namen)."""
    weg: list[str] = []
    if PurePosixPath(rel).name in ("__init__.py", "conftest.py"):
        return neu, weg
    baum, alter = _baum(neu), _baum(alt) if alt is not None else None
    if baum is None or alt is not None and alter is None:
        return neu, weg
    vorher = {a.asname or a.name: n for n in _importe(alter) for a in n.names} if alter else {}
    zeilen = neu.split("\n")
    for n in reversed(_importe(baum)):
        if not _zeilenweise(n, zeilen) or getattr(n, "module", "") == "__future__":
            continue
        raus = []
        for a in n.names:
            name = a.asname or a.name
            if a.name == "*" or "." in name or a.asname == a.name or not _nur_im_import(neu, name, n):
                continue
            if name in vorher and _nur_im_import(alt, name, vorher[name]):
                continue                       # war schon vorher unbenutzt: nicht Sache des Auftrags
            if isinstance(n, ast.Import):
                harmlos = _standard(p, rel, a.name)
            else:
                voll = _voller_name(rel, n) or ""
                datei = p.datei(rel, voll, bool(n.level))
                harmlos = not n.level and _standard(p, rel, voll) or bool(
                    datei and a.name in p.definiert(datei) and _nur_definitionen(p, datei))
            if harmlos and not _woanders_gebraucht(p, rel, name):
                raus.append(a)
        if not raus:
            continue
        bleibt = [a for a in n.names if a not in raus]
        if not bleibt:
            if len(baum.body) == 1:
                continue
            del zeilen[n.lineno - 1:n.end_lineno]
        elif n.lineno == n.end_lineno:
            zeile = zeilen[n.lineno - 1]
            kopf = zeile[:re.search(r"\bimport\b", zeile).end()]
            liste = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in bleibt)
            zeilen[n.lineno - 1] = f"{kopf} ({liste})" if zeile.rstrip().endswith(")") else f"{kopf} {liste}"
        else:
            je_zeile = [a.lineno for a in n.names]
            if len(set(je_zeile)) < len(je_zeile) or n.lineno in je_zeile or n.end_lineno in je_zeile:
                continue
            for a in reversed(raus):
                del zeilen[a.lineno - 1]
        weg += [a.asname or a.name for a in raus]
    return "\n".join(zeilen), weg[::-1]


def python(root: Path, changes: dict, aufraeumen: bool) -> Plan:
    """Importe in den geänderten Python-Dateien ergänzen und (aufraeumen) überflüssig gewordene entfernen."""
    plan = Plan({}, [])
    dateien = [r for r, (_a, n) in changes.items() if r.endswith(".py") and n is not None]
    if not dateien:
        return plan
    quellen = lint._py_sources(root)
    quellen.update({r: changes[r][1].replace("\r\n", "\n") for r in dateien})
    p = _Projekt(quellen)
    for rel in dateien:
        alt, text = changes[rel][0], quellen[rel]
        alt = alt.replace("\r\n", "\n") if alt is not None else None
        for name in pycheck.new_undefined_names(alt, text):
            q = quelle_finden(p, rel, name, alt)
            ab = pycheck.undefined_names(text).get(name, 0)
            neu = import_einfuegen(p, rel, text, q, ab) if q and ab else None
            if neu is None or name in pycheck.undefined_names(neu) or _baum(neu) is None:
                continue
            text = neu
            plan.was.append((rel, sprache.t("Import ergänzt: {0}", q.text())))
        if aufraeumen:
            text, weg = ueberfluessige(p, rel, alt, text)
            if weg:
                plan.was.append((rel, sprache.t("unbenutzten Import entfernt: {0}", ", ".join(weg))))
        if text != quellen[rel]:
            plan.texte[rel] = text
    return plan


# ---------------------------------------------------------------- TypeScript und JavaScript: fehlender Import
_TS_FEHLT = re.compile(r"Cannot find name '([A-Za-z_$][\w$]*)'\.|^'([A-Za-z_$][\w$]*)' is not defined\.?$")


def typescript(root: Path, changes: dict, issues: list[lint.Issue], trust: bool) -> Plan:
    """Fehlende Importe, für die der Sprachserver genau einen Vorschlag hat."""
    from . import sprachserver
    plan = Plan({}, [])
    offen: dict[str, dict[str, int]] = {}
    for i in issues:
        m = _TS_FEHLT.search(i.msg)
        if m and i.path in changes and i.code.removeprefix("TS") in ("2304", "no-undef"):
            offen.setdefault(i.path, {}).setdefault(m.group(1) or m.group(2), i.line)
    for rel, namen in offen.items():
        text = changes[rel][1]
        for name in sorted(namen):
            stellen = [(z, m) for z, zeile in enumerate(text.split("\n"))
                       for m in re.finditer(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", zeile)]
            if not name[:1].isupper() and not any(m.string[m.end():].lstrip()[:1] in ("(", "<", ".") for _z, m in stellen):
                continue                       # wohl eine vergessene Variable, kein Import
            neu, woher = sprachserver.import_vorschlag(root, rel, text, name, trust)
            if neu:
                text = neu
                plan.was.append((rel, sprache.t("Import ergänzt: {0}", f"{name} ({woher})")))
        if text != changes[rel][1]:
            plan.texte[rel] = text
    return plan


# ---------------------------------------------------------------- Format
_ESLINT_FORMAT = set(
    "array-bracket-newline array-bracket-spacing array-element-newline arrow-parens arrow-spacing block-spacing brace-style "
    "comma-dangle comma-spacing comma-style computed-property-spacing dot-location eol-last func-call-spacing "
    "function-call-argument-newline function-paren-newline generator-star-spacing implicit-arrow-linebreak indent "
    "jsx-quotes key-spacing keyword-spacing lines-around-comment lines-between-class-members member-delimiter-style "
    "multiline-ternary newline-per-chained-call no-extra-semi no-multi-spaces no-multiple-empty-lines no-tabs "
    "no-trailing-spaces no-whitespace-before-property object-curly-newline object-curly-spacing object-property-newline "
    "operator-linebreak padded-blocks padding-line-between-statements quote-props quotes rest-spread-spacing semi "
    "semi-spacing semi-style space-before-blocks space-before-function-paren space-in-parens space-infix-ops "
    "space-unary-ops spaced-comment switch-colon-spacing template-curly-spacing template-tag-spacing "
    "type-annotation-spacing yield-star-spacing".split())
_RUFF_FORMAT = re.compile(r"^(?:W[1-6]|E[1-3]\d\d|I00|Q00|COM8)")


def ist_format(issue: lint.Issue) -> bool:
    if issue.tool == "ruff":
        return bool(_RUFF_FORMAT.match(issue.code))
    if issue.tool != "eslint":
        return False
    paket, _, regel = issue.code.rpartition("/")
    return paket == "prettier" or regel in _ESLINT_FORMAT and (
        not paket or paket == "@typescript-eslint" or paket.startswith("@stylistic"))


def _einsetzen(text: str, fixes: list[tuple[int, int, str]]) -> tuple[str, int]:
    """Ersetzungen von hinten nach vorn; überlappende bleiben für den nächsten Durchgang liegen."""
    grenze, n = len(text) + 1, 0
    for a, b, neu in sorted(set(fixes), reverse=True):
        if 0 <= a <= b <= len(text) and b < grenze:
            text, grenze, n = text[:a] + neu + text[b:], a, n + 1
    return text, n


def _gleich_gemeint(rel: str, vorher: str, nachher: str) -> bool:
    """Python: Ein Formatierer darf nur das Aussehen und die Reihenfolge der Importe ändern. Andere Sprachen prüft danach
    der Prüflauf."""
    if not rel.endswith((".py", ".pyi")):
        return True

    def kern(text: str):
        if (baum := _baum(text)) is None:
            return None
        importe = sorted((getattr(n, "level", 0), getattr(n, "module", "") or "", a.name, a.asname or "", isinstance(n, ast.Import))
                         for n in _importe(baum) for a in n.names)
        return importe, [ast.dump(n) for n in baum.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    a = kern(vorher)
    return a is not None and a == kern(nachher)


def meldungen_beheben(changes: dict, issues: list[lint.Issue]) -> Plan:
    """Neue Formatmeldungen, zu denen der Prüfer selbst die Korrektur mitliefert."""
    plan = Plan({}, [])
    je_datei: dict[str, list[lint.Issue]] = {}
    for i in issues:
        if i.fix and ist_format(i) and i.path in changes:
            je_datei.setdefault(i.path, []).append(i)
    for rel, liste in je_datei.items():
        text = changes[rel][1]
        neu, n = _einsetzen(text, [f for i in liste for f in i.fix])
        if n and neu != text and _gleich_gemeint(rel, text, neu):
            plan.texte[rel] = neu
            plan.was.append((rel, sprache.t("Format korrigiert ({0})", liste[0].tool)))
    return plan


def _pyproject(root: Path, abschnitt: str) -> bool:
    try:
        return f"[{abschnitt}" in (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _prettier_eingerichtet(root: Path) -> bool:
    if any(root.glob(".prettierrc*")) or any(root.glob("prettier.config.*")):
        return True
    try:
        return "prettier" in json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False


def _formatierer(root: Path, rel: str, trust: bool) -> tuple[str, list[str], bool] | None:
    """(Name, Befehl für Text über die Standardeingabe, gilt auch für neue Dateien?) nach den Einstellungen des Projekts."""
    if rel.endswith((".py", ".pyi")):
        if _pyproject(root, "tool.black") and (exe := lint._exe(root, "black", trust)):
            return "black", [exe, "-q", "--stdin-filename", rel, "-"], True
        if lint._ruff_config(root) and (exe := lint._exe(root, "ruff", trust)):
            return "ruff format", [exe, "format", "--no-cache", "--stdin-filename", rel, "-"], _pyproject(root, "tool.ruff.format")
    elif rel.endswith((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")) and trust and _prettier_eingerichtet(root):
        # prettier kommt aus dem Projektordner und lädt dessen Einstellungen als Programm: nur mit Vertrauen
        exe = root / "node_modules" / ".bin" / ("prettier.cmd" if os.name == "nt" else "prettier")
        if exe.is_file():
            return "prettier", [str(exe), "--stdin-filepath", rel], True
    return None


def formatieren(root: Path, changes: dict, trust: bool) -> Plan:
    """Dateien, die vor der Änderung nach den Regeln des Projekts formatiert waren, wieder so formatieren."""
    plan = Plan({}, [])
    for rel, (alt, neu) in changes.items():
        if neu is None or not (f := _formatierer(root, rel, trust)):
            continue
        name, befehl, auch_neue = f

        def lauf(text: str) -> str | None:
            return lint.ausgabe(befehl, root, text.replace("\r\n", "\n"))
        if alt is None and not auch_neue or alt is not None and lauf(alt) != alt.replace("\r\n", "\n"):
            continue
        text = neu.replace("\r\n", "\n")
        fertig = lauf(neu)
        if fertig and fertig != text and _gleich_gemeint(rel, text, fertig):
            plan.texte[rel] = fertig
            plan.was.append((rel, sprache.t("Format korrigiert ({0})", name)))
    return plan
