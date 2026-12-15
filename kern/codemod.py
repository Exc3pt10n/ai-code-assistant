"""Feste Werkzeuge für mechanische Änderungen (Konzept: „deterministische Werkzeuge statt Netz“).

rename_symbol benennt einen Bezeichner im ganzen Projekt um – in einem Durchgang, ohne dass das Modell jede
Stelle einzeln schreibt. Es arbeitet auf Token-Ebene: Texte in Anführungszeichen und Kommentare bleiben
unverändert, Teilwörter (``user`` in ``username``) auch.
"""
from __future__ import annotations

import io
import keyword
import re
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

IDENT = re.compile(r"^[A-Za-z_$][\w$]*$")

CODE_EXT = {
    ".py", ".pyw", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte", ".java", ".kt", ".kts",
    ".scala", ".groovy", ".cs", ".go", ".rs", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".m", ".mm",
    ".swift", ".php", ".rb", ".lua", ".dart", ".abap", ".ps1", ".psm1", ".sh", ".bash", ".sql",
}
# Sprachen mit 'x' als Zeichen-Literal statt Text (dort darf ' keine langen Bereiche verschlucken, z. B. Rust-Lifetimes)
CHAR_QUOTE = {".java", ".kt", ".kts", ".scala", ".groovy", ".cs", ".go", ".rs", ".c", ".h", ".cc", ".cpp", ".cxx",
              ".hpp", ".hh", ".m", ".mm", ".swift", ".dart"}
HASH_COMMENT = {".py", ".pyw", ".rb", ".sh", ".bash", ".ps1", ".psm1", ".php"}
DASH_COMMENT = {".sql", ".lua"}
BACKTICK_STR = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte", ".go", ".kt", ".kts"}

_CHAR_LIT = re.compile(r"'(?:\\.[^']{0,6}|[^'\\\n])'")


@dataclass
class FileRename:
    path: str
    before: str
    after: str
    count: int
    lines: list[int] = field(default_factory=list)


@dataclass
class RenamePlan:
    old: str
    new: str
    files: list[FileRename]
    collisions: list[str]          # Dateien, in denen der neue Name schon vorkommt

    @property
    def total(self) -> int:
        return sum(f.count for f in self.files)


def _word_hits(text: str, name: str, start: int, end: int) -> list[int]:
    out = []
    pat = re.compile(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])")
    for m in pat.finditer(text, start, end):
        out.append(m.start())
    return out


def _generic_spans(text: str, ext: str) -> list[tuple[int, int]]:
    """Code-Bereiche (ohne Texte und Kommentare) für C-ähnliche und Skriptsprachen."""
    spans, i, n, code_start = [], 0, len(text), 0
    quotes = "\"`" if ext in BACKTICK_STR else "\""
    if ext not in CHAR_QUOTE:
        quotes += "'"
    while i < n:
        c = text[i]
        two = text[i:i + 2]
        skip_to = None
        if two == "//" and ext not in HASH_COMMENT - {".php"} and ext != ".sql":
            j = text.find("\n", i)
            skip_to = n if j < 0 else j
        elif two == "/*":
            j = text.find("*/", i + 2)
            skip_to = n if j < 0 else j + 2
        elif c == "#" and ext in HASH_COMMENT:
            j = text.find("\n", i)
            skip_to = n if j < 0 else j
        elif two == "--" and ext in DASH_COMMENT:
            j = text.find("\n", i)
            skip_to = n if j < 0 else j
        elif c == "'" and ext in CHAR_QUOTE:
            m = _CHAR_LIT.match(text, i)
            if m:
                skip_to = m.end()
        elif c in quotes:
            j = i + 1
            inner: list[tuple[int, int]] = []     # ${ … } in JavaScript-Template-Texten ist Code
            while j < n and text[j] != c:
                if text[j] == "\\":
                    j += 1
                elif text[j] == "\n" and c != "`":
                    break                       # nicht abgeschlossener Text: nur bis Zeilenende
                elif c == "`" and ext != ".go" and text.startswith("${", j):
                    depth, k = 1, j + 2
                    while k < n and depth:
                        depth += {"{": 1, "}": -1}.get(text[k], 0)
                        k += 1
                    inner.append((j + 2, k - 1))
                    j = k - 1
                j += 1
            skip_to = min(j + 1, n)
            if inner:
                if i > code_start:
                    spans.append((code_start, i))
                spans.extend(inner)
                i = code_start = skip_to
                continue
        if skip_to is not None:
            if i > code_start:
                spans.append((code_start, i))
            i = code_start = skip_to
            continue
        i += 1
    if code_start < n:
        spans.append((code_start, n))
    return spans


def _python_hits(text: str, name: str) -> list[int] | None:
    """Fundstellen als NAME-Token (inkl. Attributen wie obj.name). None, wenn der Code nicht tokenisierbar ist."""
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    starts = [0]
    for line in text.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    out = []
    for t in toks:
        if t.type == tokenize.NAME and t.string == name:
            out.append(starts[t.start[0] - 1] + t.start[1])
    return out


def find_hits(text: str, name: str, ext: str) -> list[int]:
    if name not in text:
        return []
    if ext in (".py", ".pyw"):
        hits = _python_hits(text, name)
        if hits is not None:
            return hits
    hits = []
    for a, b in _generic_spans(text, ext):
        hits.extend(_word_hits(text, name, a, b))
    return hits


def validate(old: str, new: str) -> str | None:
    if not IDENT.match(old or ""):
        return f"„{old}“ ist kein gültiger Bezeichner"
    if not IDENT.match(new or ""):
        return f"„{new}“ ist kein gültiger Bezeichner"
    if old == new:
        return "alter und neuer Name sind gleich"
    if keyword.iskeyword(new) or new in {"class", "function", "return", "var", "let", "const", "new", "this",
                                         "func", "fn", "type", "struct", "interface", "public", "private"}:
        return f"„{new}“ ist ein reserviertes Wort"
    return None


def plan_rename(root: Path, files, old: str, new: str, scope: str = "",
                read=lambda p: p.read_text(encoding="utf-8")) -> RenamePlan:
    """Alle Änderungen berechnen, ohne zu schreiben."""
    scope = scope.strip().strip("/").replace("\\", "/")
    out, collisions = [], []
    for rel in files:
        ext = Path(rel).suffix.lower()
        if ext not in CODE_EXT:
            continue
        if scope and rel != scope and not rel.startswith(scope + "/"):
            continue
        try:
            text = read(root / rel)
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if old not in text:
            continue
        hits = find_hits(text, old, ext)
        if not hits:
            continue
        if find_hits(text, new, ext):
            collisions.append(rel)
        parts, last = [], 0
        for h in hits:
            parts.append(text[last:h])
            parts.append(new)
            last = h + len(old)
        parts.append(text[last:])
        after = "".join(parts)
        lines = sorted({text.count("\n", 0, h) + 1 for h in hits})
        out.append(FileRename(rel, text, after, len(hits), lines))
    return RenamePlan(old, new, out, collisions)


# ---------------------------------------------------------------- Auftrag direkt erkennen
_Q = r"[\"'`„“”‚‘’»«]?"
_RENAME_DE = re.compile(
    r"^\s*(?:bitte\s+)?(?:benenne|nenne)\s+(?:bitte\s+)?(?:(?:die|den|das)\s+)?"
    r"(?:funktion|methode|klasse|variable|konstante|feld|eigenschaft|property|typ|bezeichner|symbol)?\s*"
    + _Q + r"([A-Za-z_$][\w$]*)" + _Q + r"\s+(?:(?:im\s+ganzen\s+projekt|überall)\s+)?(?:in|zu|nach)\s+"
    + _Q + r"([A-Za-z_$][\w$]*)" + _Q + r"\s+um"
    r"(?:\s*(?:,|und)\s*(?:passe\s+)?(?:alle\s+)?(?:aufrufe|aufrufer|verwendungen|stellen|referenzen)"
    r"(?:\s+an|\s+mit)?)?\s*(?:bitte)?\s*[.!]?\s*$", re.IGNORECASE)
_RENAME_EN = re.compile(
    r"^\s*(?:please\s+)?rename\s+(?:the\s+)?(?:function|method|class|variable|constant|field|property|type|symbol)?\s*"
    + _Q + r"([A-Za-z_$][\w$]*)" + _Q + r"\s+(?:to|into)\s+" + _Q + r"([A-Za-z_$][\w$]*)" + _Q +
    r"(?:\s+everywhere)?(?:\s*(?:,|and)\s*update\s+(?:all\s+)?(?:callers|usages|references))?\s*(?:please)?\s*[.!]?\s*$",
    re.IGNORECASE)


def parse_rename_request(text: str) -> tuple[str, str] | None:
    """„Benenne hinzufuegen in position_hinzufuegen um“ → ("hinzufuegen", "position_hinzufuegen").
    Nur bei einem reinen Umbenennen-Auftrag – alles andere bleibt beim Modell."""
    t = text.strip()
    if len(t) > 200 or "\n" in t:
        return None
    for rx in (_RENAME_DE, _RENAME_EN):
        m = rx.match(t)
        if m:
            old, new = m.group(1), m.group(2)
            if old.lower() in {"die", "den", "das", "the", "funktion", "methode", "function", "method"}:
                return None
            return old, new
    return None
