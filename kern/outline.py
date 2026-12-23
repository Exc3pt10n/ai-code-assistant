"""Übersichten (Detailstufe „Überschriften“) für Quelldateien.

Eine Übersicht enthält nur die Deklarationen einer Datei (Klassen,
Funktionen, Typen) mit Zeilennummern – typischerweise 5–15 % der Token
der vollen Datei. Sie wird pro Dateiinhalt einmal berechnet und gecacht.
"""
from __future__ import annotations

import ast
import re

# Sprachfamilien nach Dateiendung
LANG = {
    ".py": "python", ".pyi": "python",
    ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js", ".vue": "js", ".svelte": "js",
    ".java": "java", ".kt": "java", ".kts": "java", ".scala": "java", ".cs": "java", ".dart": "java", ".swift": "java",
    ".go": "go",
    ".rs": "rust",
    ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".cxx": "c", ".hpp": "c", ".hh": "c",
    ".php": "php", ".rb": "ruby", ".lua": "lua", ".sh": "shell", ".bash": "shell",
    ".vba": "vb", ".bas": "vb", ".cls": "vb", ".frm": "vb", ".vbs": "vb", ".vb": "vb",
    ".ps1": "powershell", ".psm1": "powershell",
    ".abap": "abap",
    ".sql": "sql", ".hdbprocedure": "sql", ".hdbfunction": "sql", ".hdbtablefunction": "sql", ".hdbview": "sql",
    ".hdbtable": "sql",
}

# Jedes Muster muss in linearer Zeit scheitern: keine Wiederholung, deren Teile dasselbe (z. B. Leerraum) aufnehmen
# können – sonst rechnet Python an einer einzigen Zeile minutenlang und hält die ganze App an.
_PATTERNS = {
    "js": [
        r"^\s*(export\s+)?(default\s+)?(async\s+)?function\b[\s*]*(\w+\s*)?\(",
        r"^\s*(export\s+)?(default\s+)?(abstract\s+)?class\s+\w+",
        r"^\s*(export\s+)?(interface|type|enum)\s+\w+",
        r"^\s*(export\s+)?(const|let|var)\s+\w+\s*(:[^=]+)?=\s*(async\s*)?(\([^)]*\)|\w+)\s*=>",
        r"^\s{2,4}(public\s+|private\s+|protected\s+|static\s+|async\s+|get\s+|set\s+)*(?!if\b|for\b|while\b|switch\b|return\b|catch\b)\w+\s*\([^)]*\)\s*(:[^{]+)?\{\s*$",
    ],
    "java": [
        r"^\s*((public|private|protected|internal|static|final|abstract|sealed|open|data|override|async|partial)\s+)*(class|interface|enum|record|struct|object|fun|func|extension|protocol)\s+\w+",
        r"^((?=\s* )\s{3,}|(?=\s|public|private|protected|internal|static|final|abstract|override|virtual|async|synchronized)"
        r"[\w<>\[\],.?\s]*[\w<>\[\],.?]\s+)\w+\s*\([^;]*$",
    ],
    "go": [r"^func\s", r"^type\s+\w+", r"^(var|const)\s+\w+"],
    "rust": [r"^\s*(pub(\([^)]*\))?\s+)?(async\s+)?(unsafe\s+)?(fn|struct|enum|trait|impl|mod|type|const|static|macro_rules!)\b"],
    "c": [
        r"^(static\s+|inline\s+|extern\s+|virtual\s+|const\s+|unsigned\s+|struct\s+)*[A-Za-z_]([\w:<>,*& ]*[\w:<>,*&])?\s+[*&]?[A-Za-z_][\w:~]*\s*\([^;]*$",
        r"^\s*(typedef\s+)?(struct|class|enum|union|namespace)\s+\w+",
        r"^#define\s+\w+\(",
    ],
    "php": [r"^\s*(abstract\s+|final\s+)?(class|interface|trait)\s+\w+", r"^\s*((public|private|protected|static)\s+)*function\s+\w+"],
    "ruby": [r"^\s*(class|module|def)\s+"],
    "lua": [r"^\s*(local\s+)?function\s+"],
    "shell": [r"^\s*(function\s+)?\w+\s*\(\)\s*\{"],
    "vb": [r"(?i)^\s*((Public|Private|Friend)\s+)?(Static\s+)?(Sub|Function|Property\s+(Get|Let|Set))\s+\w+",
           r"(?i)^\s*((Public|Private)\s+)?(Type|Enum|Class|Module)\s+\w+"],
    "powershell": [r"(?i)^\s*(function|filter|class)\s+[\w-]+"],
    "sql": [r"(?i)^\s*(CREATE\s+(OR\s+(REPLACE|ALTER)\s+)?)?(COLUMN\s+|ROW\s+|GLOBAL\s+TEMPORARY\s+)?"
            r"(PROCEDURE|PROC|FUNCTION|VIEW|TABLE|TRIGGER|TYPE|PACKAGE(\s+BODY)?)\s+(IF\s+NOT\s+EXISTS\s+)?[\w\".\[\]`]+"],
    "abap": [r"(?i)^\s*(REPORT|PROGRAM|FUNCTION-POOL|FORM|METHOD|FUNCTION|MODULE)\s+[\w/]+",
             r"(?i)^\s*CLASS\s+[\w/]+\s+(DEFINITION|IMPLEMENTATION)"],
}
_COMPILED = {k: [re.compile(p) for p in v] for k, v in _PATTERNS.items()}

MAX_ENTRIES = 120


def outline(path: str, text: str) -> list[tuple[int, str]]:
    """Liefert [(zeilennummer, deklarationszeile)]."""
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    lang = LANG.get(ext)
    if lang == "python":
        res = _python_outline(text)
        if res is not None:
            return res[:MAX_ENTRIES]
    if lang in _COMPILED:
        return _regex_outline(text, _COMPILED[lang])[:MAX_ENTRIES]
    if ext in (".md", ".rst", ".txt"):
        return [(i + 1, line.rstrip()) for i, line in enumerate(text.splitlines())
                if line.startswith("#")][:40]
    return []


def _regex_outline(text: str, pats) -> list[tuple[int, str]]:
    out = []
    for i, line in enumerate(text.splitlines()):
        if len(line) > 300:
            continue
        for p in pats:
            if p.search(line):
                out.append((i + 1, line.rstrip().rstrip("{").rstrip()))
                break
    return out


def _python_outline(text: str) -> list[tuple[int, str]] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):      # die letzten zwei: zu tief verschachtelt
        return None
    lines = text.splitlines()
    out: list[tuple[int, str]] = []

    def header(node) -> str:
        # Kopfzeile(n) bis zum Doppelpunkt, auf eine Zeile gefaltet
        start = node.lineno - 1
        end = min(start + 6, len(lines))
        buf = []
        for j in range(start, end):
            buf.append(lines[j].strip())
            if lines[j].rstrip().endswith(":"):
                break
        s = " ".join(buf)
        indent = len(lines[start]) - len(lines[start].lstrip())
        doc = ast.get_docstring(node)
        if doc:
            first = doc.strip().splitlines()[0][:100]
            s += f'    ⟨doc: {first}⟩'
        return " " * indent + s

    def visit(body, depth):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.append((node.lineno, header(node)))
                if isinstance(node, ast.ClassDef) and depth < 2:
                    visit(node.body, depth + 1)
            elif depth == 0 and isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
                if any(n.isupper() or n.startswith("__") for n in names):
                    out.append((node.lineno, lines[node.lineno - 1].strip()[:120]))
            elif depth == 0 and isinstance(node, ast.If):
                # if __name__ == "__main__" etc. nicht ausklappen
                pass
    visit(tree.body, 0)
    return out


def render_outline(entries: list[tuple[int, str]]) -> str:
    return "\n".join(f"{ln:>5}: {txt}" for ln, txt in entries)
