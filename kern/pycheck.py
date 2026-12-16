"""Schnelle Python-Prüfung ohne Zusatzpakete: Namen, die benutzt, aber nirgends definiert oder importiert sind.

`python -m compileall` findet nur Syntaxfehler. Der häufigste Fehler kleiner Modelle – eine Klasse aus einer
anderen Datei benutzen, aber den Import vergessen – fällt erst beim Ausführen auf (NameError). Diese Prüfung
findet ihn sofort, über die Symboltabellen von Python selbst.
"""
from __future__ import annotations

import ast
import builtins
import symtable

_MODULE_NAMES = {"__name__", "__file__", "__doc__", "__builtins__", "__spec__", "__loader__", "__package__",
                 "__path__", "__annotations__", "__dict__", "__debug__", "__class__", "__qualname__", "__module__"}
_BUILTINS = set(dir(builtins)) | _MODULE_NAMES | {"WindowsError", "reveal_type"}


def undefined_names(src: str) -> dict[str, int]:
    """{Name: erste Zeile} der Namen, die nie gebunden werden. Leer bei Syntaxfehlern oder `import *`."""
    try:
        tree = ast.parse(src)
        top = symtable.symtable(src, "<check>", "exec")
    except (SyntaxError, ValueError):
        return {}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names):
            return {}
    bound = {s.get_name() for s in top.get_symbols()
             if s.is_assigned() or s.is_imported() or s.is_namespace() or s.is_parameter()}
    used: set[str] = set()
    todo = [top]
    while todo:
        t = todo.pop()
        todo.extend(t.get_children())
        for s in t.get_symbols():
            if t is not top and s.is_declared_global() and s.is_assigned():
                bound.add(s.get_name())               # `global x` + Zuweisung in einer Funktion
            if not s.is_referenced():
                continue
            if t is top or s.is_global():
                used.add(s.get_name())
    missing = used - bound - _BUILTINS
    if not missing:
        return {}
    lines: dict[str, int] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in missing and isinstance(n.ctx, ast.Load):
            lines[n.id] = min(lines.get(n.id, n.lineno), n.lineno)
    return {k: lines.get(k, 0) for k in sorted(missing)}


def new_undefined_names(old: str | None, new: str) -> dict[str, int]:
    """Nur die Namen, die durch die Änderung neu undefiniert sind (alte Altlasten nicht melden)."""
    after = undefined_names(new)
    if not after or old is None:
        return after
    before = undefined_names(old)
    return {k: v for k, v in after.items() if k not in before}
