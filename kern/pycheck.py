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
    except (SyntaxError, ValueError, RecursionError, MemoryError):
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


# ---------------------------------------------------------------- Aufrufe und Untermodule (Sprint 5, P1b)
# Untermodule, die beim Import des Pakets NICHT mitgeladen werden: `import tkinter as tk; tk.filedialog` → Fehler
LAZY_SUBMODULES = {
    "tkinter": {"filedialog", "messagebox", "simpledialog", "colorchooser", "font", "ttk", "scrolledtext",
                "commondialog", "dnd", "tix"},
    "xml": {"etree", "dom", "sax", "parsers"},
    "xml.etree": {"ElementTree", "cElementTree", "ElementInclude", "ElementPath"},
    "urllib": {"request", "parse", "error", "response", "robotparser"},
    "email": {"mime", "headerregistry", "contentmanager", "generator", "policy"},
    "concurrent": {"futures"},
    "importlib": {"util", "resources", "metadata", "machinery", "abc"},
    "logging": {"handlers", "config"},
    "http": {"client", "server", "cookies", "cookiejar"},
    "multiprocessing": {"pool", "shared_memory", "managers"},
    "unittest": {"mock"},
    "ctypes": {"wintypes", "util"},
}


class Sig:
    """Aufruf-Signatur einer Funktion (ohne self/cls bei Klassen)."""
    __slots__ = ("pos", "required", "varargs", "kwonly", "kwonly_req", "varkw")

    def __init__(self, a: ast.arguments, skip_first: bool = False):
        pos = [x.arg for x in (a.posonlyargs + a.args)]
        defaults = len(a.defaults)
        if skip_first and pos:
            pos = pos[1:]
        self.pos = pos
        self.required = pos[:len(pos) - defaults] if defaults else list(pos)
        self.varargs = a.vararg is not None
        self.kwonly = [x.arg for x in a.kwonlyargs]
        self.kwonly_req = [x.arg for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is None]
        self.varkw = a.kwarg is not None
        # nur positional erlaubte Parameter dürfen nicht per Name übergeben werden – selten, hier ignoriert


def module_signatures(src: str) -> dict[str, Sig]:
    """Top-Level-Funktionen und Klassen-Konstruktoren eines Moduls. Doppelt definierte oder dekorierte Namen fehlen
    (Dekoratoren können die Signatur ändern)."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {}
    out: dict[str, Sig] = {}
    seen: dict[str, int] = {}
    for n in tree.body:
        name = getattr(n, "name", None)
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if isinstance(t, ast.Name):
                    seen[t.id] = seen.get(t.id, 0) + 2        # neu zugewiesen – Signatur unsicher
        if not name:
            continue
        seen[name] = seen.get(name, 0) + 1
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.decorator_list:
            out[name] = Sig(n.args)
        elif isinstance(n, ast.ClassDef) and not n.decorator_list and not n.bases and not n.keywords:
            init = next((b for b in n.body if isinstance(b, ast.FunctionDef) and b.name == "__init__"), None)
            special = any(isinstance(b, ast.FunctionDef) and b.name in ("__new__", "__call__") for b in n.body)
            if init and not init.decorator_list and not special:
                out[name] = Sig(init.args, skip_first=True)
    return {k: v for k, v in out.items() if seen.get(k) == 1}


def _call_problem(sig: Sig, call: ast.Call, shown: str) -> str | None:
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None                                   # *args/**kwargs beim Aufruf: Anzahl unbekannt
    npos = len(call.args)
    kw = [k.arg for k in call.keywords]
    if npos > len(sig.pos) and not sig.varargs:
        return (f"{shown}() takes {len(sig.pos)} positional argument{'s' if len(sig.pos) != 1 else ''} "
                f"but {npos} {'were' if npos != 1 else 'was'} given")
    if not sig.varkw:
        bad = [k for k in kw if k not in sig.pos[npos:] and k not in sig.kwonly]
        if bad:
            return f"{shown}() got an unexpected keyword argument '{bad[0]}'"
    missing = [p for p in sig.required[npos:] if p not in kw] + [p for p in sig.kwonly_req if p not in kw]
    if missing:
        return f"{shown}() missing required argument{'s' if len(missing) > 1 else ''}: " + \
            ", ".join(f"'{m}'" for m in missing)
    return None


def call_problems(src: str, modules: dict[str, dict[str, Sig]]) -> list[tuple[int, str]]:
    """Falsche Aufrufe von Projekt-Funktionen und nicht importierte Untermodule in einer Datei.

    modules: Modulname → Signaturen (aus module_signatures), für die Projektdateien."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    own = module_signatures(src)
    names: dict[str, tuple[Sig, str]] = {k: (v, k) for k, v in own.items()}   # Name → (Signatur, Anzeige)
    mod_alias: dict[str, str] = {}          # lokaler Name → Projektmodul
    std_alias: dict[str, str] = {}          # lokaler Name → Paket mit nachzuladenden Untermodulen
    loaded: set[str] = set()                # ausdrücklich importierte Module (inkl. Untermodule)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                loaded.add(a.name)
                parts = a.name.split(".")
                loaded.update(".".join(parts[:i]) for i in range(1, len(parts)))
                local = a.asname or parts[0]
                target = a.name if a.asname else parts[0]
                if target in modules:
                    mod_alias[local] = target
                if target in LAZY_SUBMODULES:
                    std_alias[local] = target
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            loaded.add(n.module)
            for a in n.names:
                loaded.add(f"{n.module}.{a.name}")
                sig = modules.get(n.module, {}).get(a.name)
                if sig and (a.asname or a.name) not in own:
                    names[a.asname or a.name] = (sig, a.name)
                if f"{n.module}.{a.name}" in modules:
                    mod_alias[a.asname or a.name] = f"{n.module}.{a.name}"
    # Namen, die im Modul anders gebunden werden (Parameter, Zuweisungen), nicht prüfen
    rebound = {t.id for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For,
                                                                 ast.With, ast.comprehension))
               for t in ast.walk(n) if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)}
    rebound |= {a.arg for n in ast.walk(tree) if isinstance(n, ast.arguments)
                for a in (n.posonlyargs + n.args + n.kwonlyargs)}
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            hit = None
            if isinstance(f, ast.Name) and f.id in names and f.id not in rebound:
                hit = names[f.id]
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in mod_alias \
                    and f.value.id not in rebound:
                sig = modules[mod_alias[f.value.id]].get(f.attr)
                if sig:
                    hit = (sig, f"{f.value.id}.{f.attr}")
            if hit:
                msg = _call_problem(hit[0], n, hit[1])
                if msg:
                    out.append((n.lineno, msg))
        elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in std_alias:
            pkg = std_alias[n.value.id]
            if n.attr in LAZY_SUBMODULES[pkg] and f"{pkg}.{n.attr}" not in loaded:
                out.append((n.lineno, f"module '{pkg}.{n.attr}' is used as {n.value.id}.{n.attr} but never "
                                      f"imported (add `from {pkg} import {n.attr}`)"))
    seen, uniq = set(), []
    for line, msg in sorted(out):
        if (line, msg) not in seen:
            seen.add((line, msg))
            uniq.append((line, msg))
    return uniq
