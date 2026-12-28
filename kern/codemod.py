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

from . import sprache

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


# Beginnt hier in JavaScript ein regulärer Ausdruck (und keine Division)? Er steht nach einem Operator oder Schlüsselwort.
_VOR_REGEX = re.compile(r"(?:^|[(,=:\[!&|?{};+\-*%~^<>\n]|\b(?:return|typeof|case|in|of|delete|void|throw|new|else|do|yield|await))[ \t]*$")
_REGEX_LIT = re.compile(r"/(?![/*])(?:[^\\/\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*")
JS_ART = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte"}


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
        elif c == "/" and ext in JS_ART and _VOR_REGEX.search(text, max(0, i - 40), i):
            m = _REGEX_LIT.match(text, i)
            if m:
                skip_to = m.end()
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
        return sprache.t("„{0}“ ist kein gültiger Bezeichner", old)
    if not IDENT.match(new or ""):
        return sprache.t("„{0}“ ist kein gültiger Bezeichner", new)
    if old == new:
        return sprache.t("alter und neuer Name sind gleich")
    if re.fullmatch(r"__\w+__", old):
        return sprache.t("„{0}“ hat in Python eine feste Bedeutung", old)
    if keyword.iskeyword(new) or new in {"class", "function", "return", "var", "let", "const", "new", "this",
                                         "func", "fn", "type", "struct", "interface", "public", "private"}:
        return sprache.t("„{0}“ ist ein reserviertes Wort", new)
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


# ---------------------------------------------------------------- Datei verschieben
JS_EXT = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
_JS_SPEC = re.compile(r"""((?:\bfrom|\bimport|\brequire\s*\(|\bimport\s*\(|\bexport\s[^'"\n;]*?\bfrom)\s*)(['"])(\.{1,2}/[^'"\n]*)\2""")
_PY_FROM = re.compile(r"^([ \t]*from[ \t]+)(\.*[\w.]*)([ \t]+import[ \t]+)(.*)$", re.M)
_PY_IMPORT = re.compile(r"^([ \t]*import[ \t]+)([\w.]+(?:[ \t]+as[ \t]+\w+)?(?:[ \t]*,[ \t]*[\w.]+(?:[ \t]+as[ \t]+\w+)?)*)[ \t]*$", re.M)


@dataclass
class MovePlan:
    src: str
    dst: str
    content: str                    # Inhalt der verschobenen Datei (mit angepassten Importen)
    files: list[FileRename]         # andere Dateien, deren Importe angepasst werden
    created: list[str] = field(default_factory=list)   # z. B. __init__.py im Zielordner
    notes: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(f.count for f in self.files)


def _norm_rel(rel: str) -> str:
    parts = []
    for p in rel.replace("\\", "/").split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            if not parts:
                raise ValueError(sprache.t("Pfad außerhalb des Projekts"))
            parts.pop()
        else:
            parts.append(p)
    return "/".join(parts)


def py_module(rel: str, src_root: str = "") -> str | None:
    if not rel.endswith((".py", ".pyw")):
        return None
    p = rel.rsplit(".", 1)[0]
    if src_root and p.startswith(src_root + "/"):
        p = p[len(src_root) + 1:]
    parts = p.split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts or not all(IDENT.match(x) and "$" not in x for x in parts):
        return None
    return ".".join(parts)


def _py_package(rel: str, src_root: str) -> list[str]:
    mod = py_module(rel, src_root) or ""
    parts = mod.split(".") if mod else []
    return parts if rel.endswith("__init__.py") else parts[:-1]


def _py_resolve(spec: str, pkg: list[str]) -> str | None:
    dots = len(spec) - len(spec.lstrip("."))
    rest = spec[dots:]
    if not dots:
        return rest or None
    if dots - 1 > len(pkg):
        return None
    base = pkg[:len(pkg) - (dots - 1)]
    return ".".join(base + ([rest] if rest else [])) or None


def _py_spec(target: str, pkg: list[str], relative: bool) -> str:
    if not relative:
        return target
    t = target.split(".")
    common = 0
    while common < min(len(t), len(pkg)) and t[common] == pkg[common]:
        common += 1
    if common == 0 and pkg:
        return target                              # kein gemeinsames Paket: absolut schreiben
    return "." * (len(pkg) - common + 1) + ".".join(t[common:])


def _js_target(spec: str, importer: str, existing: set[str]) -> str | None:
    base = importer.rsplit("/", 1)[0] if "/" in importer else ""
    try:
        p = _norm_rel((base + "/" if base else "") + spec)
    except ValueError:
        return None
    for cand in [p] + [p + e for e in JS_EXT] + [p + "/index" + e for e in JS_EXT]:
        if cand in existing:
            return cand
    return None


def _js_spec(target: str, importer: str, old_spec: str) -> str:
    base = importer.rsplit("/", 1)[0].split("/") if "/" in importer else []
    t = target.split("/")
    common = 0
    while common < min(len(base), len(t) - 1) and base[common] == t[common]:
        common += 1
    rel = "../" * (len(base) - common) + "/".join(t[common:])
    if not rel.startswith("."):
        rel = "./" + rel
    last = old_spec.rsplit("/", 1)[-1]
    if not any(last.endswith(e) for e in JS_EXT + (".json",)):      # ohne Endung geschrieben → ohne lassen
        for e in JS_EXT:
            if rel.endswith(e):
                rel = rel[: -len(e)]
                break
        if rel.endswith("/index"):
            rel = rel[: -len("/index")] or "."
    return rel


def plan_move(files, src: str, dst: str, read) -> MovePlan:
    """Datei src nach dst verschieben und Importe in Python und JavaScript/TypeScript anpassen.

    read(rel) liefert den Text einer Datei. Wirft ValueError bei unklaren Fällen."""
    files = [f.replace("\\", "/") for f in files]
    existing = set(files)
    to_dir = dst.replace("\\", "/").endswith("/")
    src, dst = _norm_rel(src), _norm_rel(dst)
    if src not in existing:
        raise ValueError(sprache.t("{0} gibt es nicht", src))
    if to_dir or ("." not in dst.rsplit("/", 1)[-1] and "." in src.rsplit("/", 1)[-1]
                             and any(f.startswith(dst + "/") for f in files)):
        dst = dst.rstrip("/") + "/" + src.rsplit("/", 1)[-1]          # Ziel ist ein Ordner
    if dst == src:
        raise ValueError(sprache.t("Quelle und Ziel sind gleich"))
    if dst in existing:
        raise ValueError(sprache.t("{0} gibt es schon", dst))
    src_ext, dst_ext = "." + src.rsplit(".", 1)[-1].lower(), "." + dst.rsplit(".", 1)[-1].lower()
    src_root = "src" if any(f.startswith("src/") and f.endswith(".py") for f in files) and \
        not any(f.endswith(".py") and "/" not in f for f in files) else ""
    plan = MovePlan(src, dst, read(src), [])
    after_move = (existing - {src}) | {dst}
    moved: dict[str, str] = {}

    if src_ext in (".py", ".pyw"):
        old_mod, new_mod = py_module(src, src_root), py_module(dst, src_root)
        if not old_mod or not new_mod or dst_ext not in (".py", ".pyw"):
            raise ValueError(sprache.t("Ziel ist kein gültiger Python-Modulpfad (nur Buchstaben, Ziffern, _)"))
        old_name, new_name = old_mod.rsplit(".", 1)[-1], new_mod.rsplit(".", 1)[-1]
        old_parent = old_mod.rsplit(".", 1)[0] if "." in old_mod else ""
        mods = {py_module(f, src_root): f for f in files if f.endswith(".py")}

        def fix_py(text: str, rel_old: str, rel_new: str) -> tuple[str, int, list[int]]:
            pkg_old, pkg_new = _py_package(rel_old, src_root), _py_package(rel_new, src_root)
            count, lines = 0, []

            def from_sub(m):
                nonlocal count
                lead, spec, imp, names = m.groups()
                target = _py_resolve(spec, pkg_old)
                relative = spec.startswith(".")
                if target is None:
                    return m.group(0)
                if target == old_mod:
                    new_spec = _py_spec(new_mod, pkg_new, relative)
                elif rel_old == src and relative:
                    new_spec = _py_spec(target, pkg_new, True)          # eigene relative Importe der Datei
                else:
                    new_spec = spec
                    plain = names.strip().strip("()").strip()
                    items = [x.strip() for x in plain.split(",") if x.strip()]
                    if target == old_parent and any(x.split()[0] == old_name for x in items):
                        if len(items) != 1:
                            plan.notes.append(sprache.t("{0}: „{1}“ bitte von Hand prüfen", rel_new, m.group(0).strip()))
                            return m.group(0)
                        alias = items[0].split()[-1] if " as " in items[0] else old_name
                        parent = new_mod.rsplit(".", 1)[0] if "." in new_mod else ""
                        if not parent:
                            line = f"{lead.replace('from', 'import', 1)}{new_name}" + \
                                   (f" as {alias}" if alias != new_name else "")
                        else:
                            line = f"{lead}{_py_spec(parent, pkg_new, relative)}{imp}{new_name}" + \
                                   (f" as {alias}" if alias != new_name else "")
                        count += 1
                        lines.append(text.count("\n", 0, m.start()) + 1)
                        return line
                if new_spec == spec:
                    return m.group(0)
                count += 1
                lines.append(text.count("\n", 0, m.start()) + 1)
                return lead + new_spec + imp + names

            text = _PY_FROM.sub(from_sub, text)

            def imp_sub(m):
                nonlocal count, text_extra
                lead, body = m.groups()
                parts = [x.strip() for x in body.split(",")]
                changed = False
                for i, x in enumerate(parts):
                    mod, _, alias = x.partition(" as ")
                    mod = mod.strip()
                    if mod == old_mod:
                        parts[i] = new_mod + (f" as {alias.strip()}" if alias else "")
                        changed = True
                        if not alias:
                            text_extra.append((old_mod, new_mod))
                if not changed:
                    return m.group(0)
                count += 1
                lines.append(text.count("\n", 0, m.start()) + 1)
                return lead + ", ".join(parts)
            text_extra: list[tuple[str, str]] = []
            text = _PY_IMPORT.sub(imp_sub, text)
            for a, b in text_extra:          # Verwendungen wie paket.modul.funktion(...)
                text = re.sub(r"(?<![\w.])" + re.escape(a) + r"(?=\.)", b, text)
            return text, count, lines

        for f in files:
            if not f.endswith((".py", ".pyw")):
                continue
            try:
                before = read(f)
            except (OSError, ValueError):
                continue
            after, n, ln = fix_py(before, f, dst if f == src else f)
            if f == src:
                plan.content = after
            elif n:
                plan.files.append(FileRename(f, before, after, n, ln))
        # Zielordner als Paket, wenn der Quellordner eins war
        d = dst.rsplit("/", 1)[0] if "/" in dst else ""
        s = src.rsplit("/", 1)[0] if "/" in src else ""
        if d and d != s and (not s or (s + "/__init__.py") in existing) and (d + "/__init__.py") not in existing \
                and d != src_root:
            plan.created.append(d + "/__init__.py")
        _ = mods
    elif src_ext in JS_EXT:
        for f in files:
            if not f.endswith(JS_EXT + (".vue", ".svelte")):
                continue
            try:
                before = read(f)
            except (OSError, ValueError):
                continue
            new_loc = dst if f == src else f
            count, lines = 0, []

            def js_sub(m, f=f, new_loc=new_loc):
                nonlocal count
                lead, q, spec = m.groups()
                target = _js_target(spec, f, existing)
                if target is None:
                    return m.group(0)
                if target == src:
                    new_spec = _js_spec(dst, new_loc, spec)
                elif f == src:
                    new_spec = _js_spec(target, new_loc, spec)
                else:
                    return m.group(0)
                if new_spec == spec:
                    return m.group(0)
                count += 1
                lines.append(before.count("\n", 0, m.start()) + 1)
                return f"{lead}{q}{new_spec}{q}"
            after = _JS_SPEC.sub(js_sub, before)
            if f == src:
                plan.content = after
            elif count:
                plan.files.append(FileRename(f, before, after, count, lines))
    else:
        plan.notes.append(sprache.t("Verweise in dieser Dateiart werden nicht automatisch angepasst"))
    _ = (after_move, moved)
    return plan


_MOVE_DE = re.compile(r"^\s*(?:bitte\s+)?(?:verschiebe|verschieb|bewege)\s+(?:die\s+datei\s+)?[`\"„]?([\w./\\-]+\.\w+)[`\"“]?"
                      r"\s+(?:nach|in\s+(?:den\s+ordner\s+)?)\s*[`\"„]?([\w./\\-]+)[`\"“]?\s*(?:bitte)?[.!]?\s*$", re.I)
_MOVE_EN = re.compile(r"^\s*(?:please\s+)?move\s+(?:the\s+file\s+)?[`\"]?([\w./\\-]+\.\w+)[`\"]?\s+(?:to|into)\s+"
                      r"[`\"]?([\w./\\-]+)[`\"]?\s*(?:please)?[.!]?\s*$", re.I)


def parse_move_request(text: str) -> tuple[str, str] | None:
    """„Verschiebe utils.py nach lib/utils.py“ → ("utils.py", "lib/utils.py")."""
    t = text.strip()
    if len(t) > 200 or "\n" in t:
        return None
    for rx in (_MOVE_DE, _MOVE_EN):
        m = rx.match(t)
        if m:
            return m.group(1).replace("\\", "/"), m.group(2).replace("\\", "/")
    return None


_DATEI = r"[`\"„]?([\w./\\-]+\.\w+)[`\"“]?"
_NAME = r"[`\"„]?([A-Za-z_$][\w$]*)(?:\(\))?[`\"“]?"
_ART_DE, _ART_EN = r"(?:die\s+(?:funktion|klasse|konstante)|(?:funktion|klasse|konstante))", r"(?:the\s+)?(?:function|class|constant)"
_SYM_DE = re.compile(rf"^\s*(?:bitte\s+)?(?:verschiebe|verschieb|bewege)\s+(?:{_ART_DE}\s+)?{_NAME}(?:\s+(?:aus|von)\s+{_DATEI})?\s+(?:nach|in)\s+"
                     rf"(?:die\s+datei\s+)?{_DATEI}\s*(?:bitte)?[.!]?\s*$", re.I)
_SYM_EN = re.compile(rf"^\s*(?:please\s+)?move\s+(?:{_ART_EN}\s+)?{_NAME}(?:\s+(?:from|out\s+of)\s+{_DATEI})?\s+(?:to|into)\s+"
                     rf"(?:the\s+file\s+)?{_DATEI}\s*(?:please)?[.!]?\s*$", re.I)
_AUS_DE = re.compile(rf"^\s*(?:bitte\s+)?lager[e]?\s+(?:die\s+)?zeilen?\s+(\d+)\s*(?:-|–|bis)\s*(\d+)\s+(?:in|aus|von)\s+{_DATEI}\s+in\s+"
                     rf"(?:(?:eine|die)\s+)?(?:(?:neue|eigene)\s+)?funktion\s+{_NAME}\s+aus\s*(?:bitte)?[.!]?\s*$", re.I)
_AUS_EN = re.compile(rf"^\s*(?:please\s+)?extract\s+lines?\s+(\d+)\s*(?:-|–|to)\s*(\d+)\s+(?:of|in|from)\s+{_DATEI}\s+(?:to|into)\s+"
                     rf"(?:(?:a|the)\s+)?(?:new\s+)?function\s+{_NAME}\s*(?:please)?[.!]?\s*$", re.I)


def parse_umbau_request(text: str) -> tuple[str, dict] | None:
    """„Verschiebe die Funktion preis aus a.py nach b.py“ oder „Lagere die Zeilen 10-20 in a.py in die Funktion f aus“ →
    (Werkzeug, Angaben)."""
    t = text.strip()
    if len(t) > 200 or "\n" in t:
        return None
    if m := _SYM_DE.match(t) or _SYM_EN.match(t):
        name, von, nach = m.groups()
        return "move_symbol", {"name": name, "target": nach.replace("\\", "/"), **({"path": von.replace("\\", "/")} if von else {})}
    if m := _AUS_DE.match(t) or _AUS_EN.match(t):
        return "extract_function", {"path": m.group(3).replace("\\", "/"), "start_line": int(m.group(1)), "end_line": int(m.group(2)),
                                    "new_name": m.group(4)}
    return None


# ---------------------------------------------------------------- Parameter umbenennen (Python)
_PY_DEF = re.compile(r"^([ \t]*)(?:async[ \t]+)?def[ \t]+(\w+)[ \t]*\(", re.M)


def _py_tokens(text: str):
    try:
        return list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None


def _line_offsets(text: str) -> list[int]:
    offs, pos = [0], 0
    for ln in text.split("\n"):
        pos += len(ln) + 1
        offs.append(pos)
    return offs


def _def_span(text: str, m: re.Match) -> tuple[int, int]:
    """Zeichenbereich einer def-Definition (Kopf + Rumpf), nach Einrückung."""
    lines = text.split("\n")
    offs = _line_offsets(text)
    first = text.count("\n", 0, m.start())
    ind = len(m.group(1).expandtabs())
    # Kopf kann mehrzeilig sein: bis zur Zeile, die mit ':' (außerhalb von Klammern) endet
    depth, i = 0, first
    while i < len(lines):
        for ch in lines[i]:
            depth += ch in "([{"
            depth -= ch in ")]}"
        if depth <= 0 and lines[i].rstrip().endswith(":"):
            break
        if depth <= 0 and ":" in lines[i] and i > first:
            break
        i += 1
    j = i + 1
    while j < len(lines):
        ln = lines[j]
        if ln.strip() and not ln.lstrip().startswith("#") and len(ln.expandtabs()) - len(ln.lstrip().expandtabs()) <= ind:
            break
        j += 1
    while j > i + 1 and not lines[j - 1].strip():
        j -= 1
    return offs[first], offs[min(j, len(lines))] - (1 if j < len(lines) else 0)


@dataclass
class ParamPlan:
    function: str
    old: str
    new: str
    def_path: str
    files: list[FileRename]

    @property
    def total(self) -> int:
        return sum(f.count for f in self.files)


def plan_rename_param(files, function: str, old: str, new: str, read, path: str = "") -> ParamPlan:
    """Parameter old der Python-Funktion function in new umbenennen: im Kopf, im Rumpf und als
    Schlüsselwort-Argument (old=…) an allen Aufrufstellen im Projekt."""
    for n in (function, old, new):
        if not IDENT.match(n or "") or "$" in n or keyword.iskeyword(n):
            raise ValueError(sprache.t("„{0}“ ist kein gültiger Name", n))
    if old == new:
        raise ValueError(sprache.t("alter und neuer Name sind gleich"))
    pyfiles = [f.replace("\\", "/") for f in files if f.endswith((".py", ".pyw"))]
    texts: dict[str, str] = {}
    defs = []
    for f in pyfiles:
        try:
            texts[f] = read(f)
        except (OSError, ValueError):
            continue
        for m in _PY_DEF.finditer(texts[f]):
            if m.group(2) == function and (not path or f == path or f.startswith(path.rstrip("/") + "/")):
                defs.append((f, m))
    if not defs:
        raise ValueError(sprache.t("keine Python-Funktion „{0}“ gefunden", function))
    if len(defs) > 1:                     # gleiche Namen (z. B. Funktion und Methode): die mit dem Parameter
        def head(f, m):
            t = texts[f]
            depth, i = 0, m.end() - 1
            while i < len(t):
                depth += t[i] == "("
                depth -= t[i] == ")"
                if depth == 0:
                    break
                i += 1
            return t[m.end():i]
        with_param = [d for d in defs if re.search(r"(?<![\w.])" + re.escape(old) + r"(?!\w)", head(*d))]
        if with_param:
            defs = with_param
    if len(defs) > 1:
        raise ValueError(sprache.t("„{0}“ ist mehrfach definiert ({1}) – Datei angeben", function, ', '.join(sorted({d[0] for d in defs}))))
    def_path, m = defs[0]
    text = texts[def_path]
    start, end = _def_span(text, m)
    span = text[start:end]
    toks = _py_tokens(span + "\n")
    if toks is None:
        raise ValueError(sprache.t("{0} lässt sich nicht lesen (Syntaxfehler?)", def_path))
    names = {t.string for t in toks if t.type == tokenize.NAME}
    if new in names:
        raise ValueError(sprache.t("„{0}“ kommt in {1} schon vor", new, function))
    # Kopf: Parameter umbenennen; Rumpf: Verwendungen (nicht obj.old, nicht old= in fremden Aufrufen)
    offs = _line_offsets(span + "\n")
    edits: list[tuple[int, int]] = []           # (Position im span, Zeile)
    depth, in_head, found_param = 0, True, False
    sig = [t for t in toks if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT,
                                             tokenize.INDENT, tokenize.DEDENT)]
    for k, t in enumerate(sig):
        prev = sig[k - 1].string if k else ""
        nxt = sig[k + 1].string if k + 1 < len(sig) else ""
        if t.type == tokenize.OP:
            if t.string in "([{":
                depth += 1
            elif t.string in ")]}":
                depth -= 1
            elif t.string == ":" and depth == 0 and in_head:
                in_head = False
            continue
        if t.type != tokenize.NAME or t.string != old:
            continue
        pos = offs[t.start[0] - 1] + t.start[1]
        if in_head:
            if depth == 1 and prev in ("(", ",", "*", "**"):
                edits.append((pos, t.start[0]))
                found_param = True
            continue
        if prev == ".":
            continue
        if nxt == "=" and depth > 0 and prev in ("(", ","):
            continue                                # Schlüsselwort-Argument eines anderen Aufrufs
        edits.append((pos, t.start[0]))
    if not found_param:
        raise ValueError(sprache.t("„{0}“ hat keinen Parameter „{1}“", function, old))
    first_line = text.count("\n", 0, start)
    new_span = span
    for pos, _ in sorted(edits, reverse=True):
        new_span = new_span[:pos] + new + new_span[pos + len(old):]
    results: dict[str, list] = {def_path: [text[:start] + new_span + text[end:], len(edits),
                                           [first_line + ln for _, ln in edits]]}

    # Aufrufstellen: function(… old=…) bzw. obj.function(… old=…)
    for f, t0 in texts.items():
        cur = results[f][0] if f in results else t0
        toks = _py_tokens(cur)
        if toks is None:
            continue
        offs = _line_offsets(cur)
        sig = [t for t in toks if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT)]
        hits = []
        for k, t in enumerate(sig):
            if not (t.type == tokenize.NAME and t.string == function and k + 1 < len(sig)
                    and sig[k + 1].string == "(" and (k == 0 or sig[k - 1].string != "def")):
                continue
            depth = 0
            for q in range(k + 1, len(sig)):
                s = sig[q].string
                if s in "([{" and sig[q].type == tokenize.OP:
                    depth += 1
                elif s in ")]}" and sig[q].type == tokenize.OP:
                    depth -= 1
                    if depth == 0:
                        break
                elif depth == 1 and sig[q].type == tokenize.NAME and s == old and q + 1 < len(sig) \
                        and sig[q + 1].string == "=" and sig[q - 1].string in ("(", ","):
                    hits.append((offs[sig[q].start[0] - 1] + sig[q].start[1], sig[q].start[0]))
        if not hits:
            continue
        for pos, _ in sorted(hits, reverse=True):
            cur = cur[:pos] + new + cur[pos + len(old):]
        if f in results:
            results[f][0] = cur
            results[f][1] += len(hits)
            results[f][2] += [ln for _, ln in hits]
        else:
            results[f] = [cur, len(hits), [ln for _, ln in hits]]
    out = [FileRename(f, texts[f], r[0], r[1], sorted(set(r[2]))) for f, r in results.items() if r[0] != texts[f]]
    return ParamPlan(function, old, new, def_path, out)


_PARAM_DE = [
    re.compile(r"^\s*(?:bitte\s+)?benenne\s+(?:den\s+)?parameter\s+[`\"„]?(\w+)[`\"“]?\s+(?:der|in\s+der|von\s+der)\s+"
               r"(?:funktion|methode)\s+[`\"„]?(\w+)[`\"“]?(?:\(\))?\s+in\s+[`\"„]?(\w+)[`\"“]?\s+um\s*[.!]?\s*$", re.I),
    re.compile(r"^\s*(?:bitte\s+)?benenne\s+in\s+(?:der\s+)?(?:funktion|methode)\s+[`\"„]?(\w+)[`\"“]?(?:\(\))?\s+"
               r"(?:den\s+)?parameter\s+[`\"„]?(\w+)[`\"“]?\s+in\s+[`\"„]?(\w+)[`\"“]?\s+um\s*[.!]?\s*$", re.I),
]
_PARAM_EN = re.compile(r"^\s*(?:please\s+)?rename\s+(?:the\s+)?parameter\s+[`\"]?(\w+)[`\"]?\s+(?:of|in)\s+"
                       r"(?:the\s+)?(?:function\s+|method\s+)?[`\"]?(\w+)[`\"]?(?:\(\))?\s+to\s+[`\"]?(\w+)[`\"]?\s*[.!]?\s*$", re.I)


def parse_param_request(text: str) -> tuple[str, str, str] | None:
    """→ (Funktion, alter Parameter, neuer Parameter) oder None."""
    t = text.strip()
    if len(t) > 200 or "\n" in t:
        return None
    m = _PARAM_DE[0].match(t)
    if m:
        return m.group(2), m.group(1), m.group(3)
    m = _PARAM_DE[1].match(t)
    if m:
        return m.group(1), m.group(2), m.group(3)
    m = _PARAM_EN.match(t)
    if m:
        return m.group(2), m.group(1), m.group(3)
    return None
