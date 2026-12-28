"""Ein Stück Code in eine eigene Funktion auslagern, ohne Modell und ohne das Verhalten zu ändern.

Python rechnet die App selbst (pyfluss.py): Was das Stück von außen braucht, wird Parameter, was danach noch gebraucht
wird, Rückgabewert. Bei TypeScript und JavaScript macht das der Sprachserver.
Lässt sich das nicht sicher sagen, geschieht nichts und der Grund wird genannt.
"""
from __future__ import annotations

import ast
import keyword
import re
from pathlib import Path

from . import pycheck, sprache
from .pyfluss import FUNKTION, _LISTE, _SCHLEIFE, _VERSUCH, _erklaert, _parameter, eigene, fluss, frei, gebunden


class Geht_nicht(ValueError):
    """Text für das Modell; `kurz` ist die Fassung für den Nutzer."""

    def __init__(self, text: str, kurz: str):
        super().__init__(text)
        self.kurz = kurz


def python(text: str, von: int, bis: int, name: str) -> str:
    """Neuer Inhalt der Datei: Zeilen von–bis stehen in einer Funktion `name`, an ihrer Stelle der Aufruf."""
    if not name.isidentifier() or keyword.iskeyword(name) or name.startswith("__"):
        raise Geht_nicht(f"'{name}' is not a usable function name", sprache.t("„{0}“ ist kein brauchbarer Name", name))
    try:
        baum = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
        raise Geht_nicht("the file has a syntax error", sprache.t("die Datei hat einen Syntaxfehler")) from e
    if re.search(rf"\b{re.escape(name)}\b", text):
        raise Geht_nicht(f"the name '{name}' already appears in this file", sprache.t("„{0}“ gibt es schon", name))
    zeilen = text.split("\n")
    klasse, funktion = _umgebung(baum, von, bis)
    weg, block, i, j = _auswahl(funktion, von, bis)
    stueck = block[i:j]
    erste = min([stueck[0].lineno] + [d.lineno for d in getattr(stueck[0], "decorator_list", [])])
    letzte = stueck[-1].end_lineno
    if isinstance(stueck[0], ast.If) and zeilen[erste - 1].lstrip().startswith("elif"):
        raise Geht_nicht("the lines start at an elif. Start at its if", sprache.t("die Zeilen beginnen mitten in einem if"))
    if zeilen[erste - 1][:stueck[0].col_offset].strip() or not re.match(
            r"\s*(#|$)", zeilen[letzte - 1].encode()[stueck[-1].end_col_offset:].decode()):
        raise Geht_nicht("several statements share one line", sprache.t("mehrere Anweisungen stehen in einer Zeile"))
    while erste > von and zeilen[erste - 2].strip().startswith("#"):
        erste -= 1                                       # der Kommentar darüber gehört dazu, wenn er mit ausgewählt ist
    parameter, zurueck, endet, asynchron = _schnittstelle(funktion, weg, block, i, j)

    args = funktion.args
    selbst = args.args[0].arg if klasse is not None and args.args and not any(
        isinstance(d, ast.Name) and d.id == "staticmethod" for d in funktion.decorator_list) else ""
    methode = bool(selbst) and selbst in parameter
    if methode and selbst in gebunden(funktion.body):
        raise Geht_nicht(f"'{selbst}' is reassigned in this method", sprache.t("„{0}“ wird in der Methode neu belegt", selbst))
    if not methode and any(isinstance(n, ast.Name) and n.id in ("super", "__class__") for s in stueck for n in ast.walk(s)):
        raise Geht_nicht("the code uses super()", sprache.t("der Code benutzt super()"))
    if klasse is not None and not methode and re.search(r"\b__[a-z]\w*(?<!__)\b", "\n".join(zeilen[erste - 1:letzte])):
        raise Geht_nicht("the code uses a private name of the class (__name)", sprache.t("der Code benutzt einen privaten Namen der Klasse"))
    if methode:
        parameter.remove(selbst)

    einheit = " " * max(1, funktion.body[0].col_offset - funktion.col_offset) if funktion.body[0].lineno > funktion.lineno else "    "
    if "\t" in zeilen[funktion.body[0].lineno - 1][:funktion.body[0].col_offset]:
        einheit = "\t"
    aussen = zeilen[funktion.lineno - 1][:funktion.col_offset] if methode else ""
    typen = {p.arg: ast.get_source_segment(text, p.annotation) for p in _parameter(args)
             if p.annotation and p not in (args.vararg, args.kwarg)}
    kopf = ", ".join([selbst] * methode + [p + (f": {typen[p]}" if typen.get(p) and "\n" not in typen[p] else "") for p in parameter])
    klassenweise = methode and any(isinstance(d, ast.Name) and d.id == "classmethod" for d in funktion.decorator_list)
    neu = [aussen + "@classmethod"] * klassenweise + [f"{aussen}{'async ' * asynchron}def {name}({kopf}):"]
    neu += _einruecken(stueck, zeilen, erste, letzte, aussen + einheit)
    if zurueck and not endet:
        neu.append(f"{aussen}{einheit}return {', '.join(zurueck)}")
    ruf = f"{'await ' * asynchron}{selbst + '.' if methode else ''}{name}({', '.join(parameter)})"
    einzug = zeilen[stueck[0].lineno - 1][:stueck[0].col_offset]
    ruf = f"{einzug}return {ruf}" if endet else f"{einzug}{', '.join(zurueck)} = {ruf}" if zurueck else einzug + ruf

    zeilen[erste - 1:letzte] = [ruf]
    if methode:
        ab = funktion.end_lineno - (letzte - erste)
        zeilen[ab:ab] = ["", *neu]
    else:
        ziel = klasse or funktion
        ab = min([ziel.lineno] + [d.lineno for d in ziel.decorator_list]) - 1
        while ab and zeilen[ab - 1].startswith("#") and not re.match(r"#!|#.*coding[:=]|#\s*-{3}", zeilen[ab - 1]):
            ab -= 1
        zeilen[ab:ab] = [*neu, "", ""]
    fertig = "\n".join(zeilen)
    try:
        ast.parse(fertig)
    except SyntaxError as e:
        raise Geht_nicht("the result would not be valid Python", sprache.t("das Ergebnis wäre kein gültiges Python")) from e
    if pycheck.new_undefined_names(text, fertig):
        raise Geht_nicht("the result would use undefined names", sprache.t("danach fehlten Namen"))
    return fertig


def _umgebung(baum: ast.Module, von: int, bis: int):
    """(Klasse oder None, Funktion), in der die Zeilen liegen: oberste Ebene oder Methode einer Klasse dort."""
    for n in baum.body:
        for klasse, f in [(None, n)] if isinstance(n, FUNKTION) else [(n, m) for m in n.body] if isinstance(n, ast.ClassDef) else []:
            if isinstance(f, FUNKTION) and f.body[0].lineno <= bis and von <= f.end_lineno:
                if von <= f.lineno or bis > f.end_lineno:
                    raise Geht_nicht(f"the lines are not completely inside the body of {f.name} (body: lines {f.body[0].lineno}-{f.end_lineno})",
                                     sprache.t("die Zeilen liegen nicht ganz in einer Funktion"))
                return klasse, f
    raise Geht_nicht("the lines are not inside a function or method", sprache.t("die Zeilen liegen nicht ganz in einer Funktion"))


def _auswahl(funktion, von: int, bis: int):
    """(Weg vom Rumpf zum Block, Block, erste, letzte+1): die Anweisungen, die genau in den Zeilen liegen."""
    weg: list[tuple[list, int, str]] = []                # (Block, Stelle der umschließenden Anweisung, Feld darin)
    block = funktion.body
    while True:
        dabei = [k for k, s in enumerate(block) if s.lineno <= bis and s.end_lineno >= von]
        if not dabei:
            raise Geht_nicht("there is no complete statement in these lines", sprache.t("in den Zeilen steht keine ganze Anweisung"))
        ganz = all(block[k].lineno >= von and block[k].end_lineno <= bis for k in dabei)
        if ganz:
            return weg, block, dabei[0], dabei[-1] + 1
        s = block[dabei[0]]
        innen = None
        if len(dabei) == 1 and not isinstance(s, (*FUNKTION, ast.ClassDef)):
            felder = [(f, getattr(s, f)) for f in ("body", "orelse", "finalbody") if isinstance(getattr(s, f, None), list)]
            felder += [(f"handlers{n}", h.body) for n, h in enumerate(getattr(s, "handlers", []))]
            felder += [(f"cases{n}", c.body) for n, c in enumerate(getattr(s, "cases", []))]
            innen = next(((f, b) for f, b in felder if b and b[0].lineno <= bis and b[-1].end_lineno >= von
                          and von > s.lineno and bis <= b[-1].end_lineno and von > b[0].lineno - 1 - _luft(b)), None)
        if innen is None:
            a, b = block[dabei[0]].lineno, block[dabei[-1]].end_lineno
            raise Geht_nicht(f"the lines cut a statement in two. Complete statements would be lines {a}-{b}",
                             sprache.t("die Zeilen teilen eine Anweisung. Ganze Anweisungen wären Zeile {0} bis {1}", a, b))
        weg.append((block, dabei[0], innen[0]))
        block = innen[1]


def _luft(b: list) -> int:
    return 5                                             # Kommentare und Leerzeilen vor der ersten Anweisung dürfen mit ausgewählt sein


def _schnittstelle(funktion, weg, block, i: int, j: int) -> tuple[list[str], list[str], bool, bool]:
    """(Parameter, Rückgabewerte, endet das Stück immer mit return?, braucht es await?)"""
    stueck = block[i:j]
    knoten = eigene(stueck)
    if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in knoten):
        raise Geht_nicht("the code contains yield", sprache.t("der Code enthält yield"))
    if any(isinstance(n, (ast.Global, ast.Nonlocal, ast.Delete)) for n in knoten) \
            or gebunden(stueck) & _erklaert(funktion.body, (ast.Global, ast.Nonlocal)):
        raise Geht_nicht("the code changes global or outer variables, or uses del", sprache.t("der Code ändert globale Variablen oder benutzt del"))
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("locals", "vars", "eval", "exec", "dir")
           for s in funktion.body for n in ast.walk(s)):
        raise Geht_nicht("the function uses locals(), eval() or exec()", sprache.t("die Funktion benutzt locals(), eval() oder exec()"))
    _keine_spruenge(stueck)

    alle = {p.arg for p in _parameter(funktion.args)}
    lokal = (alle | gebunden(funktion.body)) - _erklaert(funktion.body, (ast.Global, ast.Nonlocal))
    vorher, nachher, schleifen, versuch = _drumherum(funktion, weg, block, i, j, alle)
    hier = gebunden(stueck)
    if hier & versuch:
        raise Geht_nicht(f"{', '.join(sorted(hier & versuch))} is also used by the except or finally part around the code",
                         sprache.t("der Fehlerzweig darum herum benutzt dieselben Variablen"))
    ausserhalb = [n for s in funktion.body for n in _tiefe(s, stueck)]
    if hier & set().union(set(), *(frei(n) for n in ausserhalb)):
        raise Geht_nicht("an inner function outside these lines uses a variable that is set here",
                         sprache.t("eine innere Funktion benutzt Variablen von hier"))
    spaeter = gebunden(block[j:]) | set().union(set(), *(gebunden(b[k + 1:]) for b, k, _f in weg), *(gebunden([s]) for s in schleifen))
    innere = [n for s in stueck for n in ast.walk(s) if isinstance(n, (*FUNKTION, ast.Lambda, ast.GeneratorExp))]
    if any((frei(n) - hier) & spaeter for n in innere) or any(isinstance(k, ast.Nonlocal) for n in innere for k in ast.walk(n)):
        raise Geht_nicht("an inner function in these lines uses a variable that changes later",
                         sprache.t("eine innere Funktion benutzt Variablen, die sich später ändern"))

    offen, danach = fluss(stueck, set())
    rueckgabe = any(isinstance(n, ast.Return) for n in knoten)
    am_ende = j == len(block) and all(k == len(b) - 1 and isinstance(b[k], (ast.If, ast.With, ast.AsyncWith)) for b, k, _f in weg)
    endet = rueckgabe and (danach is None or am_ende)
    if rueckgabe and not endet:
        raise Geht_nicht("the code returns only on some paths", sprache.t("der Code endet nur manchmal mit return"))
    zurueck = [] if endet or danach is None else [n for n in _reihenfolge(stueck) if n in hier & nachher & lokal]
    # Nur manchmal belegt: Der alte Wert muss mit hinein, damit er auch wieder herauskommt
    parameter = (offen | {n for n in zurueck if n not in (danach or ())}) & lokal
    if fehlt := sorted(parameter - vorher):
        raise Geht_nicht(f"{', '.join(fehlt)} may not have a value yet at this point", sprache.t("„{0}“ hat hier vielleicht noch keinen Wert", ", ".join(fehlt)))
    reihe = [p.arg for p in _parameter(funktion.args)] + _reihenfolge(funktion.body)
    asynchron = any(isinstance(n, (ast.Await, ast.AsyncFor, ast.AsyncWith)) or isinstance(n, _LISTE) and any(g.is_async for g in n.generators)
                    for n in knoten) or any(isinstance(k, ast.Await) for n in knoten if isinstance(n, _LISTE) for k in ast.walk(n))
    return [n for n in dict.fromkeys(reihe) if n in parameter], zurueck, endet, asynchron


def _drumherum(funktion, weg, block, i, j, alle):
    """(sicher belegt vor dem Stück, danach vielleicht gelesen, umschließende Schleifen, in except/finally gelesen)"""
    belegt, spaeter, schleifen, versuch = set(alle), set(), [], set()
    for b, k, feld in [*weg, (block, i, "")]:
        belegt = fluss(b[:k], belegt)[1] or set()
        s = b[k]
        spaeter |= fluss(b[k + 1:] if feld else b[j:], set())[0]
        if not feld:
            break
        if isinstance(s, _SCHLEIFE):
            schleifen.append(s)
            spaeter |= fluss([s], set())[0] | fluss(s.body, set())[0] | fluss(s.orelse, set())[0]
            belegt |= gebunden(s.target) if feld == "body" and not isinstance(s, ast.While) else set()
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            belegt |= gebunden([x.optional_vars for x in s.items if x.optional_vars])
        elif isinstance(s, _VERSUCH):
            rest = fluss(s.finalbody, set())[0]
            if feld == "body":
                rest |= set().union(set(), *(fluss(h.body, set())[0] for h in s.handlers))
                spaeter |= fluss(s.orelse, set())[0]
            elif feld == "orelse":
                belegt = fluss(s.body, belegt)[1] or set()
            elif feld.startswith("handlers") and s.handlers[int(feld[8:])].name:
                belegt.add(s.handlers[int(feld[8:])].name)
            versuch |= rest if feld != "finalbody" else set()
        elif isinstance(s, ast.Match):
            belegt |= gebunden(s.cases[int(feld[5:])].pattern)
    return belegt, spaeter, schleifen, versuch


def _tiefe(s, ohne: list) -> list:
    """Verschachtelte Funktionen und verzögerte Ausdrücke unter `s`, aber nicht in den Anweisungen `ohne`."""
    out, todo = [], [s]
    while todo:
        n = todo.pop()
        if any(n is o for o in ohne):
            continue
        if isinstance(n, (*FUNKTION, ast.Lambda, ast.ClassDef, ast.GeneratorExp)):
            out.append(n)
        else:
            todo += ast.iter_child_nodes(n)
    return out


def _keine_spruenge(stueck: list) -> None:
    """break/continue dürfen nur Schleifen meinen, die mit ausgelagert werden."""
    todo = [(s, False) for s in stueck]
    while todo:
        n, drin = todo.pop()
        if isinstance(n, (ast.Break, ast.Continue)) and not drin:
            raise Geht_nicht("the code contains break or continue for a loop outside these lines",
                             sprache.t("break oder continue gehört zu einer Schleife außerhalb"))
        if isinstance(n, (*FUNKTION, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(n, _SCHLEIFE):
            todo += [(k, True) for k in n.body] + [(k, drin) for k in n.orelse]
        else:
            todo += [(k, drin) for k in ast.iter_child_nodes(n)]


def _reihenfolge(stmts: list) -> list[str]:
    """Gebundene Namen in der Reihenfolge ihres ersten Auftretens."""
    stellen: dict[str, tuple[int, int]] = {}
    for n in eigene(stmts):
        for name in gebunden(n) if not isinstance(n, ast.stmt) or isinstance(n, (*FUNKTION, ast.ClassDef, ast.Import, ast.ImportFrom)) else ():
            ort = (getattr(n, "lineno", 10**9), getattr(n, "col_offset", 0))
            stellen[name] = min(stellen.get(name, ort), ort)
    return sorted(stellen, key=lambda n: (stellen[n], n))


def _einruecken(stueck: list, zeilen: list[str], erste: int, letzte: int, einzug: str) -> list[str]:
    """Zeilen erste–letzte mit neuem Einzug. Das Innere mehrzeiliger Zeichenketten bleibt, wie es ist."""
    fest: set[int] = set()
    for s in stueck:
        for n in ast.walk(s):
            if isinstance(n, ast.JoinedStr) or isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)):
                fest |= set(range(n.lineno + 1, n.end_lineno + 1))
    alt = stueck[0].col_offset
    out = []
    for nr in range(erste, letzte + 1):
        z = zeilen[nr - 1]
        if nr in fest:
            out.append(z)
        else:
            leer = len(z) - len(z.lstrip())
            out.append(einzug + z[min(alt, leer):] if z.strip() else "")
    return out


# ---------------------------------------------------------------- TypeScript und JavaScript
def typescript(root: Path, rel: str, text: str, von: int, bis: int, name: str, trust: bool) -> str:
    """Wie python(), über den Sprachserver. Die neue Funktion steht auf oberster Ebene oder als Methode in der Klasse."""
    from . import codemod, sprachserver
    if codemod.validate("x_" + name, name) or re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", text):
        raise Geht_nicht(f"the name '{name}' already appears in this file or cannot be used", sprache.t("„{0}“ gibt es schon", name))
    zeilen = text.split("\n")
    while von <= bis and not zeilen[von - 1].strip():
        von += 1
    while bis >= von and not zeilen[bis - 1].strip():
        bis -= 1
    if von > bis or bis > len(zeilen):
        raise Geht_nicht("there is no code in these lines", sprache.t("in den Zeilen steht keine ganze Anweisung"))
    a, b = zeilen[von - 1], zeilen[bis - 1]
    stelle = {"startLine": von, "startOffset": sprachserver.utf16_col(a, len(a) - len(a.lstrip())) + 1,
              "endLine": bis, "endOffset": sprachserver.utf16_col(b, len(b.rstrip())) + 1}
    with sprachserver.ts_umbau(root, rel, text, trust) as frage:
        if frage is None:
            raise Geht_nicht("this needs the TypeScript language server, which is not available here",
                             sprache.t("dafür fehlt der TypeScript-Sprachserver („Werkzeuge einrichten“)"))
        aktionen = [x for r in frage("getApplicableRefactors", stelle) or [] if r.get("name") == "Extract Symbol"
                    for x in r.get("actions") or [] if x.get("name", "").startswith("function_") and not x.get("notApplicableReason")]
        # „inner function“ bringt wenig: Methode der Klasse oder oberste Ebene (Modul, bei Skripten „global scope“)
        gut = [x for x in aktionen if re.search(r"to (?:static )?method in class|in (?:module|global) scope", x.get("description", ""))]
        if not gut:
            raise Geht_nicht("the TypeScript server cannot turn these lines into a function. Pick complete statements without break, "
                             "continue or partial returns", sprache.t("der Sprachserver kann diese Zeilen nicht auslagern"))
        antwort = frage("getEditsForRefactor", {**stelle, "refactor": "Extract Symbol", "action": gut[0]["name"]}) or {}
        neu = sprachserver.ts_aendern({rel: text}, root, antwort.get("edits") or [])
    fertig, vorlaeufig = neu.get(rel, text), "newMethod" if "method" in gut[0]["description"] else "newFunction"
    treffer = [m.group(0) for m in re.finditer(rf"(?<![\w$]){vorlaeufig}(?:_\d+)?(?![\w$])", fertig)]
    alt = {m.group(0) for m in re.finditer(rf"(?<![\w$]){vorlaeufig}(?:_\d+)?(?![\w$])", text)}
    namen = set(treffer) - alt
    if len(neu) != 1 or len(namen) != 1 or treffer.count(vor := namen.pop()) != 2:
        raise Geht_nicht("the TypeScript server returned an unexpected result", sprache.t("der Sprachserver kann diese Zeilen nicht auslagern"))
    return re.sub(rf"(?<![\w$]){re.escape(vor)}(?![\w$])", lambda _m: name, fertig)
