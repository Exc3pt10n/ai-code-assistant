"""Welche Namen liest und bindet ein Stück Python-Code? Grundlage für das Auslagern (auslagern.py) und Verschieben
(verschieben.py) von Code.

Bewusst vorsichtig: Ob eine Variable nach einem Block sicher belegt ist, wird im Zweifel verneint.
"""
from __future__ import annotations

import ast

FUNKTION = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCHLEIFE = (ast.For, ast.AsyncFor, ast.While)
_LISTE = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_VERSUCH = tuple(getattr(ast, n) for n in ("Try", "TryStar") if hasattr(ast, n))


def _parameter(a: ast.arguments) -> list[ast.arg]:
    return [*a.posonlyargs, *a.args, *([a.vararg] if a.vararg else []), *a.kwonlyargs, *([a.kwarg] if a.kwarg else [])]


def eigene(node) -> list:
    """Alle Knoten dieses Gültigkeitsbereichs, ohne das Innere verschachtelter Funktionen, Klassen und Listenausdrücke."""
    out, todo = [], list(node) if isinstance(node, list) else [node]
    while todo:
        n = todo.pop()
        out.append(n)
        if not isinstance(n, (*FUNKTION, ast.ClassDef, ast.Lambda, *_LISTE)):
            todo += ast.iter_child_nodes(n)
    return out


def gebunden(node) -> set[str]:
    """Namen, die hier einen Wert bekommen: Zuweisung, Schleife, with, except, import, def, class, match, :=."""
    out: set[str] = set()
    for n in eigene(node):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            out.add(n.id)
        elif isinstance(n, (*FUNKTION, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out |= {a.asname or a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:
            out.add(n.name)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            out.add(n.rest)
        elif isinstance(n, _LISTE):                 # nur „:=“ wirkt aus einem Listenausdruck nach außen
            out |= {k.target.id for k in ast.walk(n) if isinstance(k, ast.NamedExpr)}
    return out


def _erklaert(node, art) -> set[str]:
    return {name for n in eigene(node) if isinstance(n, art) for name in n.names}


def frei(node) -> set[str]:
    """Namen, die ein Knoten von außen braucht (auch in verschachtelten Funktionen)."""
    if node is None:
        return set()
    if isinstance(node, list):
        return set().union(*map(frei, node)) if node else set()
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Load) else set()
    if isinstance(node, (*FUNKTION, ast.Lambda)):
        a = node.args
        kopf = frei([*a.defaults, *[d for d in a.kw_defaults if d], *[p.annotation for p in _parameter(a) if p.annotation]])
        if isinstance(node, ast.Lambda):
            return kopf | frei(node.body) - {p.arg for p in _parameter(a)}
        kopf |= frei(node.decorator_list) | frei(node.returns)
        lokal = ({p.arg for p in _parameter(a)} | gebunden(node.body)) - _erklaert(node.body, (ast.Nonlocal, ast.Global))
        return kopf | (frei(node.body) | _erklaert(node.body, ast.Nonlocal)) - lokal
    if isinstance(node, ast.ClassDef):
        return frei([*node.bases, *node.keywords, *node.decorator_list]) | frei(node.body) - gebunden(node.body) | \
            {n for k in node.body if isinstance(k, FUNKTION) for n in frei(k)}
    if isinstance(node, _LISTE):
        ziele = set().union(*(gebunden(g.target) for g in node.generators))
        innen = set().union(*(frei(k) for k in ast.iter_child_nodes(node)))
        return innen - ziele | frei(node.generators[0].iter)
    return set().union(*(frei(k) for k in ast.iter_child_nodes(node)), set())


def _einfach(s: ast.stmt) -> tuple[set[str], set[str]]:
    """(gelesen, sicher gebunden) einer Anweisung ohne eigenen Block."""
    lesen = frei(s)
    if isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name):
        lesen.add(s.target.id)
    bind = gebunden(s)
    if isinstance(s, ast.AnnAssign) and s.value is None:
        bind = set()
    return lesen, bind - {k.target.id for k in ast.walk(s) if isinstance(k, ast.NamedExpr)}


def fluss(anweisungen: list, belegt: set[str]) -> tuple[set[str], set[str] | None]:
    """(gelesen, bevor sicher belegt; danach sicher belegt). None statt der zweiten Menge: Hinter dem Block geht es nie
    weiter (return, raise, break, continue auf jedem Weg)."""
    offen: set[str] = set()
    ist: set[str] | None = set(belegt)

    def zweig(stmts: list, start: set[str]) -> set[str] | None:
        lesen, danach = fluss(stmts, start)
        offen.update(lesen)
        return danach

    def treffen(wege: list) -> set[str] | None:
        offene = [w for w in wege if w is not None]
        return set.intersection(*offene) if offene else None
    for s in anweisungen:
        if ist is None:                                 # unerreichbar, aber der Name steht da
            ist = set()
        if isinstance(s, ast.If):
            offen |= frei(s.test) - ist
            ist = treffen([zweig(s.body, ist), zweig(s.orelse, ist)])
        elif isinstance(s, _SCHLEIFE):
            kopf = s.test if isinstance(s, ast.While) else s.iter
            offen |= frei(kopf) - ist
            zweig(s.body, ist | (set() if isinstance(s, ast.While) else gebunden(s.target)))
            zweig(s.orelse, ist)
            offen |= set() if isinstance(s, ast.While) else frei(s.target) - ist
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            for i in s.items:
                offen |= frei(i.context_expr) - ist
                ist = ist | (gebunden(i.optional_vars) if i.optional_vars else set())
            schluckt = any(isinstance(n, (ast.Name, ast.Attribute)) and "suppress" in (getattr(n, "id", "") or getattr(n, "attr", ""))
                           for i in s.items for n in ast.walk(i.context_expr))
            innen = zweig(s.body, ist)
            ist = ist if schluckt else innen
        elif isinstance(s, _VERSUCH):
            vorher = ist
            gut = zweig(s.body, vorher)
            if gut is not None:
                gut = zweig(s.orelse, gut)
            wege = [gut]
            for h in s.handlers:
                offen |= frei(h.type) - vorher
                nach = zweig(h.body, vorher | ({h.name} if h.name else set()))
                wege.append(nach - {h.name} if nach is not None else None)
            ist = treffen(wege)
            if s.finalbody:
                ende = zweig(s.finalbody, vorher)
                ist = None if ende is None or ist is None else ist | ende
        elif isinstance(s, ast.Match):
            offen |= frei(s.subject) - ist
            wege, alles = [], False
            for c in s.cases:
                start = ist | gebunden(c.pattern)
                offen |= (frei(c.pattern) | frei(c.guard)) - start
                wege.append(zweig(c.body, start))
                alles = alles or c.guard is None and isinstance(c.pattern, ast.MatchAs) and c.pattern.pattern is None
            ist = treffen(wege + ([] if alles else [ist]))
        else:
            lesen, bind = _einfach(s)
            offen |= lesen - ist
            ist = None if isinstance(s, (ast.Return, ast.Raise, ast.Break, ast.Continue)) else ist | bind
    return offen, ist
