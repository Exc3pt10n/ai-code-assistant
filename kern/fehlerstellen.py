"""Fehlermeldung → Stelle (Sprint 5, P4).

Eingefügte Fehlermeldungen (Stacktraces, Compilerfehler) werden ohne Modell gelesen: Datei und Zeile im Projekt
werden gesucht, und der Code an dieser Stelle geht direkt mit an das Modell. Das spart kleinen Modellen mehrere
Suchschritte und verhindert, dass sie an der falschen Stelle ändern.
"""
from __future__ import annotations

import re

from . import fremdtext
from .tools import decode_text

_EXT = r"(?:py|pyw|js|mjs|cjs|jsx|ts|tsx|cs|vb|java|kt|go|rs|php|rb|c|cc|cpp|h|hpp|swift|sql|abap|ps1)"
# (Muster, innerste Stelle zuerst?) – bei Python steht die eigentliche Fehlerstelle unten im Stacktrace
FRAME_PATTERNS: list[tuple[re.Pattern, bool]] = [
    (re.compile(r'File "(?P<path>[^"]+)", line (?P<line>\d+)'), False),                       # Python
    (re.compile(r"\bat (?:[^\n(]*?\()?(?P<path>(?:[A-Za-z]:)?[^\s():]+\.(?:js|mjs|cjs|jsx|ts|tsx)):(?P<line>\d+)"
                r"(?::\d+)?\)?"), True),                                                         # Node/JS
    (re.compile(r"\bin (?P<path>(?:[A-Za-z]:)?[^\s:]+\.(?:cs|vb)):(?:line|Zeile) (?P<line>\d+)"), True),  # .NET
    (re.compile(r"\bat [\w.$<>]+\((?P<path>[\w$]+\.(?:java|kt)):(?P<line>\d+)\)"), True),       # Java/Kotlin
    (re.compile(r"(?:-->\s*|panicked at '?)(?P<path>[^\s:'\"]+\.rs):(?P<line>\d+)"), True),      # Rust
    (re.compile(r"(?P<path>(?:[A-Za-z]:)?[^\s(\"']+\." + _EXT + r")\((?P<line>\d+),\d+\)"), True),  # MSBuild/tsc
    (re.compile(r"(?P<path>(?:[A-Za-z]:)?[\w./\\-]+\." + _EXT + r"):(?P<line>\d+)"), True),    # allgemein: datei:zeile
]
_FOREIGN = re.compile(r"site-packages|dist-packages|node_modules|<frozen|<string>|<stdin>|[\\/]lib[\\/]python\d|"
                      r"[\\/]Python\d+[\\/]Lib[\\/]|^internal[\\/]|^node:|[\\/]rustc[\\/]|[\\/]go[\\/]src[\\/]",
                      re.IGNORECASE)
MAX_LOCATIONS = 3
CONTEXT_LINES = 6


def _resolve(raw: str, files: list[str]) -> str | None:
    """Pfad aus der Fehlermeldung → Datei im Projekt (gleicher Name, längste übereinstimmende Endung)."""
    p = raw.replace("\\", "/").strip()
    if _FOREIGN.search(raw) or not p:
        return None
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not parts:
        return None
    best, best_score, tie = None, 0, False
    for f in files:
        fp = f.split("/")
        if fp[-1].lower() != parts[-1].lower():
            continue
        score = 0
        for a, b in zip(reversed(fp), reversed(parts)):
            if a.lower() != b.lower():
                break
            score += 1
        if score > best_score:
            best, best_score, tie = f, score, False
        elif score == best_score:
            tie = True
    return None if tie else best


def find(text: str, files: list[str]) -> list[tuple[str, int]]:
    """Stellen (Datei, Zeile) im Projekt, die in einer Fehlermeldung vorkommen – die wichtigste zuerst."""
    if not text or not files:
        return []
    found: list[tuple[int, str, int]] = []      # (Rang, Datei, Zeile)
    taken: set[tuple[int, int]] = set()         # Textstellen, die ein genaueres Muster schon erkannt hat
    for pi, (pat, innermost_first) in enumerate(FRAME_PATTERNS):
        hits = list(pat.finditer(text))
        for k, m in enumerate(hits):
            span = m.span("path")
            if any(a <= span[0] < b for a, b in taken):
                continue
            taken.add(m.span())
            rel = _resolve(m.group("path"), files)
            if not rel:
                continue
            order = k if innermost_first else len(hits) - k
            found.append((pi * 1000 + order, rel, int(m.group("line"))))
    out: list[tuple[str, int]] = []
    for _rank, rel, line in sorted(found):
        if (rel, line) not in out and line > 0:
            out.append((rel, line))
        if len(out) == MAX_LOCATIONS:
            break
    return out


def snippet(project, rel: str, line: int, ctx: int = CONTEXT_LINES) -> str | None:
    """Code um die Zeile herum, mit Zeilennummern; die Fehlerzeile ist mit » markiert."""
    try:
        lines = decode_text(project.resolve(rel).read_bytes())[0].splitlines()
    except (OSError, ValueError):
        return None
    if not 1 <= line <= len(lines):
        return None
    a, b = max(1, line - ctx), min(len(lines), line + ctx)
    w = len(str(b))
    return "\n".join(f"{'»' if i == line else ' '} {i:>{w}}  {lines[i - 1]}" for i in range(a, b + 1))


def context_block(project, text: str) -> tuple[str, list[dict]]:
    """Text für das Modell und Einträge für die Oberfläche. Leer, wenn keine Projektstelle gefunden wurde."""
    items = []
    for rel, line in find(text, list(project.files)):
        snip = snippet(project, rel, line)
        if snip:
            items.append({"path": rel, "line": line, "snippet": snip})
    if not items:
        return "", []
    z = fremdtext.zaun("\n".join(it["snippet"] for it in items))
    body = "\n".join(f"{it['path']}:{it['line']}\n{z}\n{it['snippet']}\n{z}" for it in items)
    return ("\n\n[AI Code Assistant found these places from the error message in the project "
            "(» marks the reported line). Start there:\n" + body + "]"), items
