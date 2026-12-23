"""Projektindex mit Abhängigkeiten (Sprint 7, V1): wer importiert und ruft wen?

Je Datei wird einmal herausgezogen (und nach Inhalts-Hash gecacht wie die Übersichten):
* Importe – mit Zeile, Ziel (Modul, relativer Pfad, Namensraum/Paket) und den importierten Namen,
* Bezüge auf importierte Namen (Aufruf, Unterklasse, Erzeugung, sonstige Verwendung) mit erster Zeile,
* eigene Deklarationen und Namensraum/Paket.

Daraus entsteht ein Rückwärts-Index „Datei → direkt abhängige Stellen“. Python und JavaScript/TypeScript werden
gründlich ausgewertet (Python über `ast`), C#, Java/Kotlin und Go über einfache Import-Muster.
Die Rückwärts-Kanten werden nur neu berechnet, wenn sich das Projekt geändert hat (Project.version); gelesen
werden dabei nur Dateien, deren Inhalt noch nicht im Cache ist.
"""
from __future__ import annotations

import ast
import json
import os
import re
import time
from bisect import bisect_left
from pathlib import Path

LANGS = {".py": "py", ".pyi": "py",
         ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js", ".mts": "js", ".cts": "js",
         ".cs": "cs", ".java": "java", ".kt": "java", ".kts": "java", ".go": "go"}
JS_EXTS = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts",
           "/index.ts", "/index.tsx", "/index.js", "/index.jsx", "/index.mjs")
MAX_REFS = 400          # Bezüge je Datei (C#/Java: großgeschriebene Namen) – mehr bringt nichts
CACHE_VERSION = 1


def lang_of(rel: str) -> str | None:
    low = rel.lower()
    dot = low.rfind(".")
    return LANGS.get(low[dot:]) if dot >= 0 else None


_RANK = {"calls": 0, "subclasses": 0, "creates": 0, "uses": 1}


def _add_ref(refs: dict, key: str, line: int, kind: str):
    cur = refs.get(key)
    if cur is None:
        if len(refs) < MAX_REFS:
            refs[key] = [line, kind]
    elif (_RANK[kind], line) < (_RANK[cur[1]], cur[0]):
        refs[key] = [line, kind]


# ---------------------------------------------------------------- Python
def _chain(node) -> list[str] | None:
    """a.b.c → ["a", "b", "c"]; None, wenn die Kette nicht bei einem Namen beginnt."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return parts[::-1]
    return None


def _zeilen(text: str):
    """→ Funktion Position → Zeilennummer. Jedes Mal von vorn zu zählen dauert bei tausenden Treffern zu lange."""
    enden = [m.start() for m in re.finditer("\n", text)]
    return lambda pos: bisect_left(enden, pos) + 1


_PY_IMPORT_RE = re.compile(r"^[ \t]*(?:from[ \t]+(\.*)([\w.]*)[ \t]+import[ \t]+\(?([\w \t,*]+)|"
                           r"import[ \t]+([\w.]+)(?:[ \t]+as[ \t]+(\w+))?)",
                           re.M)


def _py_regex(text: str) -> dict:
    """Notbehelf bei Syntaxfehlern: nur Importe."""
    imp, line_of = [], _zeilen(text)
    for m in _PY_IMPORT_RE.finditer(text):
        line = line_of(m.start())
        if m.group(4):
            imp.append([line, m.group(4), 0, [[m.group(5) or m.group(4), "*mod"]]])
        else:
            names = [[n.split(" as ")[-1].strip(), n.split(" as ")[0].strip()]
                     for n in m.group(3).split(",") if n.strip()]
            imp.append([line, m.group(2), len(m.group(1)), names])
    return {"imp": imp, "ref": {}, "dec": [], "ns": ""}


def _py(text: str) -> dict:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return _py_regex(text)
    imp: list = []
    bound: dict[str, str] = {}          # lokaler Name → "from" (Name aus Modul) | "mod" (Modul selbst)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                prefix = a.asname or a.name
                imp.append([node.lineno, a.name, 0, [[prefix, "*mod"]]])
                bound[a.asname or a.name.split(".")[0]] = "mod"
        elif isinstance(node, ast.ImportFrom):
            names = [[a.asname or a.name, a.name] for a in node.names]
            imp.append([node.lineno, node.module or "", node.level or 0, names])
            for local, orig in names:
                if orig != "*":
                    bound[local] = "from"
    dec = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            dec.append(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            dec += [t.id for t in targets if isinstance(t, ast.Name)]
    refs: dict = {}
    if bound:
        def key(ch: list[str]) -> str:
            return ch[0] if bound[ch[0]] == "from" else ".".join(ch[:4])

        def add(ch: list[str], line: int, kind: str):
            _add_ref(refs, key(ch), line, kind)
            if bound[ch[0]] == "from" and len(ch) >= 2:
                # „from paket import modul“ – ob modul ein Modul ist, zeigt erst der Index: modul.Name mitführen
                _add_ref(refs, ".".join(ch[:2]), line, kind if len(ch) == 2 or kind != "calls" else "uses")

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for b in node.bases:
                    ch = _chain(b)
                    if ch and ch[0] in bound:
                        add(ch, b.lineno, "subclasses")
            elif isinstance(node, ast.Call):
                ch = _chain(node.func)
                if ch and ch[0] in bound:
                    # foo() bzw. modul.foo() ist ein Aufruf; Foo.get() nur eine Verwendung von Foo
                    direct = len(ch) == 1 if bound[ch[0]] == "from" else len(ch) >= 2
                    if direct or bound[ch[0]] == "mod":
                        add(ch, node.lineno, "calls" if direct else "uses")
                    else:
                        _add_ref(refs, ch[0], node.lineno, "uses")
                        _add_ref(refs, ".".join(ch[:2]), node.lineno, "calls" if len(ch) == 2 else "uses")
            elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                ch = _chain(node)
                if ch and ch[0] in bound:
                    add(ch, node.lineno, "uses")
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and bound.get(node.id) == "from":
                _add_ref(refs, node.id, node.lineno, "uses")
    return {"imp": imp, "ref": refs, "dec": dec, "ns": ""}


# ---------------------------------------------------------------- JavaScript / TypeScript
# Auch hier gilt: Jedes Muster muss an einer präparierten Datei schnell scheitern (keine sich überlappenden
# Wiederholungen, kein „^\s*“ über viele leere Zeilen, kein „bis irgendwo weiter hinten“ ohne Halt)
_JS_FROM_RE = re.compile(
    r"""^[ \t]*(?:import|export)\s+(?!\s)(?:type\s+(?!\s))?((?:(?!\n[ \t]*(?:im|ex)port\b)[^'";])*?)\bfrom\s*['"]([^'"]+)['"]""", re.M | re.S)
_JS_BARE_RE = re.compile(r"""^[ \t]*import\s*['"]([^'"]+)['"]""", re.M)
_JS_REQ_RE = re.compile(
    r"""(?:\b(?:const|let|var)\s+(\{[^{}]*\}|[A-Za-z_$][\w$]*)\s*=\s*)?\brequire\(\s*['"]([^'"]+)['"]\s*\)""")
_JS_ID = r"[A-Za-z_$][\w$]*"


def _js_names(clause: str) -> list[list[str]]:
    """Importliste → [[lokaler Name, Originalname]]; Originalname "*mod" = ganzes Modul, "default" = Standard."""
    out = []
    clause = clause.strip()
    if not clause or clause == "*" or len(clause) > 20_000:
        return out
    m = re.search(r"\*\s+as\s+(" + _JS_ID + ")", clause)
    if m:
        out.append([m.group(1), "*mod"])
    b = re.search(r"\{([^{}]*)\}", clause)
    if b:
        for part in b.group(1).split(","):
            part = re.sub(r"^\s*type\s+", "", part).strip()
            if not part:
                continue
            seg = re.split(r"\s+as\s+|\s*:\s*", part)       # import {a as b} / require: {a: b}
            orig, local = seg[0].strip(), seg[-1].strip()
            if re.fullmatch(_JS_ID, local) and re.fullmatch(_JS_ID + "|default", orig):
                out.append([local, orig])
    head = re.sub(r"\{[^{}]*\}|\*\s+as\s+" + _JS_ID, "", clause).strip(" ,")
    if re.fullmatch(_JS_ID, head) and head != "type":
        out.append([head, "default"])
    return out


def _js(text: str) -> dict:
    imp, line_of = [], _zeilen(text)
    import_lines: set[int] = set()

    for m in _JS_FROM_RE.finditer(text):
        ln = line_of(m.start(1) if m.group(1) else m.start())
        names = _js_names(m.group(1))
        imp.append([ln, m.group(2), 0, names])
        import_lines.update(range(line_of(m.start()), line_of(m.end()) + 1))
    for m in _JS_BARE_RE.finditer(text):
        imp.append([line_of(m.start()), m.group(1), 0, []])
    for m in _JS_REQ_RE.finditer(text):
        ln = line_of(m.start())
        lhs = (m.group(1) or "").strip()
        if lhs.startswith("{"):
            names = _js_names(lhs)
        elif lhs:
            names = [[lhs, "*mod"]]                         # const x = require('./x') → ganzes Modul
        else:
            names = []
        imp.append([ln, m.group(2), 0, names])
        import_lines.add(ln)
    from .lint import js_exports
    exported, _default, _n = js_exports(text)
    dec = sorted(exported)
    refs: dict = {}
    bound = {local: orig for _l, _s, _lv, names in imp for local, orig in names}
    if bound:
        pat = re.compile(r"(?<![\w$.])(" + "|".join(re.escape(n) for n in sorted(bound, key=len, reverse=True))
                         + r")\b(?:\s*\.\s*(" + _JS_ID + r"))?(\s*\()?")
        for m in pat.finditer(text):
            ln = line_of(m.start())
            if ln in import_lines:
                continue
            local, attr, call = m.group(1), m.group(2), m.group(3)
            before = text[max(0, m.start() - 12):m.start()]
            kind = ("creates" if re.search(r"\bnew\s+$", before) else
                    "subclasses" if re.search(r"\bextends\s+$", before) else
                    "calls" if call else "uses")
            k = f"{local}.{attr}" if bound[local] == "*mod" and attr else local
            _add_ref(refs, k, ln, kind)
    return {"imp": imp, "ref": refs, "dec": dec, "ns": ""}


# ---------------------------------------------------------------- C#, Java/Kotlin (einfache Muster)
_CAP_RE = re.compile(r"(?<![\w.])([A-Z][A-Za-z0-9_]*)\b")
_TYPE_DECL_RE = re.compile(r"\b(?:class|interface|struct|enum|record|object)\s+([A-Z]\w*)")


def _strip_comments(text: str) -> str:
    """Kommentare und Zeichenketten leeren, Zeilen bleiben erhalten (für die Zeilennummern)."""
    return _leeren(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', r'//[^\n]*|"(?:\\.|[^"\\\n])*"', text)


def _leeren(muster: str, ohne_block: str, text: str) -> str:
    """Treffer durch Leerzeichen ersetzen. Hinter dem letzten „*/“ nach keinem Kommentarende mehr suchen: Sonst liefe
    jedes „/*“ einer präparierten Datei bis zum Dateiende."""
    def blank(m: re.Match) -> str:
        return re.sub(r"[^\n]", " ", m.group(0))
    ende = text.rfind("*/")
    ende = text.find("\n", ende) if ende >= 0 else 0
    ende = len(text) if ende < 0 else ende
    return re.sub(muster, blank, text[:ende], flags=re.S) + re.sub(ohne_block, blank, text[ende:], flags=re.S)


def _caps_refs(code: str, own: set[str], import_lines: set[int]) -> dict:
    refs: dict = {}
    for i, line in enumerate(code.split("\n"), 1):
        if i in import_lines or len(line) > 2000:         # so lange Zeilen sind erzeugt, nicht geschrieben
            continue
        for m in _CAP_RE.finditer(line):
            name = m.group(1)
            if name in own:
                continue
            before = line[:m.start()]
            kind = ("creates" if re.search(r"\bnew\s+$", before) else
                    "subclasses" if re.search(r"(\bextends|\bimplements|\bclass\s+\w+.*:)\s*(\w+\s*,\s*)*$", before) else
                    "calls" if re.match(r"\s*[.(]", line[m.end():]) else "uses")
            _add_ref(refs, name, i, kind)
    return refs


def _java(text: str) -> dict:
    code = _strip_comments(text)
    ns = re.search(r"^[ \t]*package\s+([\w.]+)", code, re.M)
    imp, import_lines, line_of = [], set(), _zeilen(code)
    for m in re.finditer(r"^[ \t]*import\s+(?:static\s+)?([\w.]+?)(\.\*)?[ \t]*;?[ \t\r]*$", code, re.M):
        ln = line_of(m.start())
        spec = m.group(1)
        import_lines.add(ln)
        if m.group(2):
            imp.append([ln, spec, 0, [["*", "*"]]])
        else:
            pkg, _, name = spec.rpartition(".")
            imp.append([ln, pkg, 0, [[name, name]]])
    dec = list(dict.fromkeys(_TYPE_DECL_RE.findall(code)))
    return {"imp": imp, "ref": _caps_refs(code, set(dec), import_lines), "dec": dec,
            "ns": ns.group(1) if ns else ""}


def _cs(text: str) -> dict:
    code = _strip_comments(text)
    ns = re.search(r"^[ \t]*namespace\s+([\w.]+)", code, re.M)
    imp, import_lines, line_of = [], set(), _zeilen(code)
    for m in re.finditer(r"^[ \t]*(?:global\s+)?using\s+(?:static\s+)?([\w.]+)\s*;", code, re.M):
        ln = line_of(m.start())
        import_lines.add(ln)
        imp.append([ln, m.group(1), 0, [["*", "*"]]])
    dec = list(dict.fromkeys(_TYPE_DECL_RE.findall(code)))
    return {"imp": imp, "ref": _caps_refs(code, set(dec), import_lines), "dec": dec,
            "ns": ns.group(1) if ns else ""}


# ---------------------------------------------------------------- Go
def _go(text: str) -> dict:
    code = _strip_comments_go(text)
    pkg = re.search(r"^[ \t]*package\s+(\w+)", code, re.M)
    imp, line_of = [], _zeilen(code)
    specs = []
    for m in re.finditer(r"^import\s*\(([^()]*)\)", code, re.M):
        base = line_of(m.start(1))
        for j, line in enumerate(m.group(1).split("\n")):
            mm = re.match(r'\s*([\w.]+\s+)?"([^"]+)"', line)
            if mm:
                specs.append((base + j, mm.group(2), (mm.group(1) or "").strip()))
    for m in re.finditer(r'^import\s+([\w.]+\s+)?"([^"]+)"', code, re.M):
        specs.append((line_of(m.start()), m.group(2), (m.group(1) or "").strip()))
    refs: dict = {}
    for ln, path, alias in specs:
        local = alias or path.rstrip("/").rsplit("/", 1)[-1]
        imp.append([ln, path, 0, [[local, "*mod"]]])
        if local in ("_", "."):
            continue
        for m in re.finditer(r"(?<![\w.])" + re.escape(local) + r"\.([A-Z]\w*)(\s*[({])?", code):
            kind = "calls" if m.group(2) else "uses"
            _add_ref(refs, f"{local}.{m.group(1)}", line_of(m.start()), kind)
    dec = re.findall(r"^func\s+(?:\([^()]*\)\s*)?([A-Z]\w*)", code, re.M)
    dec += re.findall(r"^(?:type|var|const)\s+([A-Z]\w*)", code, re.M)
    return {"imp": imp, "ref": refs, "dec": list(dict.fromkeys(dec)), "ns": pkg.group(1) if pkg else ""}


def _strip_comments_go(text: str) -> str:
    # Zeichenketten bleiben (Importpfade), nur Kommentare raus
    return _leeren(r"//[^\n]*|/\*.*?\*/", r"//[^\n]*", text)


_EXTRACT = {"py": _py, "js": _js, "java": _java, "cs": _cs, "go": _go}


def extract(rel: str, text: str) -> dict | None:
    lang = lang_of(rel)
    if not lang:
        return None
    try:
        d = _EXTRACT[lang](text)
    except (RecursionError, ValueError, MemoryError):
        d = {"imp": [], "ref": {}, "dec": [], "ns": ""}
    d["lang"] = lang
    return d


# ---------------------------------------------------------------- Index
class DepIndex:
    """Rückwärts-Index für ein Projekt. Wird über Project.deps() geholt."""

    def __init__(self, project):
        self.project = project
        self.cache_file = Path(project.cache_dir) / "abhaengigkeiten.json"
        self._cache: dict[str, dict] = {}
        self._dirty = False
        self._version = None
        self.ex: dict[str, dict] = {}                 # rel → Auszug
        self.rev: dict[str, list] = {}                # Ziel → [(Importeur, Zeile, Namen)]
        self.ns_files: dict[tuple, list[str]] = {}    # (Sprache, Namensraum) → Dateien
        self.ns_users: dict[tuple, list] = {}         # (Sprache, Namensraum) → [(Datei, Zeile)]
        self.last_build_ms = 0.0
        self.last_read = 0
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if raw.get("v") == CACHE_VERSION:
                self._cache = raw.get("d") or {}
        except (OSError, ValueError, AttributeError):
            self._cache = {}

    # ---------- Aufbau ----------
    def _save(self):
        if not self._dirty:
            return
        live = {e.digest for e in self.project.files.values()}
        self._cache = {k: v for k, v in self._cache.items() if k in live}
        try:
            tmp = self.cache_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"v": CACHE_VERSION, "d": self._cache}), encoding="utf-8")
            tmp.replace(self.cache_file)
            self._dirty = False
        except OSError:
            pass

    def build(self, force: bool = False):
        """Auszüge holen (Cache oder Datei lesen) und Rückwärts-Kanten berechnen – nur nach Änderungen."""
        p = self.project
        if not force and self._version == p.version and self.ex:
            return
        t0 = time.perf_counter()
        with p.lock:
            entries = [(rel, e.digest) for rel, e in p.files.items() if lang_of(rel)]
            version = p.version
        ex: dict[str, dict] = {}
        read = 0
        for rel, digest in entries:
            d = self._cache.get(digest)
            if d is None:
                try:
                    text = (p.root / rel).read_bytes().decode("utf-8", "replace")
                except OSError:
                    continue
                d = extract(rel, text)
                if d is None:
                    continue
                self._cache[digest] = d
                self._dirty = True
                read += 1
            ex[rel] = d
        self.ex = ex
        self._link()
        self._version = version
        self.last_read = read
        self.last_build_ms = (time.perf_counter() - t0) * 1000
        self._save()

    def _py_modules(self) -> dict[str, str]:
        full: dict[str, str] = {}
        for rel, d in self.ex.items():
            if d["lang"] != "py":
                continue
            parts = rel.rsplit(".", 1)[0].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            if not parts:
                continue
            name = ".".join(parts)
            if name not in full or rel.endswith(".py"):
                full[name] = rel
        out = dict(full)
        short: dict[str, list[str]] = {}
        for name, rel in full.items():
            p = name.split(".")
            for i in range(1, len(p)):
                short.setdefault(".".join(p[i:]), []).append(rel)
        for name, rels in short.items():
            if name not in out and len(set(rels)) == 1:
                out[name] = rels[0]
        return out

    def _link(self):
        rev: dict[str, list] = {}
        ns_files: dict[tuple, list[str]] = {}
        ns_users: dict[tuple, list] = {}
        pymods = self._py_modules()
        fileset = set(self.ex)
        go_dirs: dict[str, str] = {}
        for rel, d in self.ex.items():
            if d["lang"] in ("cs", "java") and d["ns"]:
                ns_files.setdefault((d["lang"], d["ns"]), []).append(rel)
            if d["lang"] == "go":
                go_dirs.setdefault(rel.rsplit("/", 1)[0] if "/" in rel else "", rel)

        def edge(target: str, importer: str, line: int, names):
            if target != importer:
                rev.setdefault(target, []).append((importer, line, names))

        for rel, d in self.ex.items():
            lang = d["lang"]
            folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
            for line, spec, level, names in d["imp"]:
                if lang == "py":
                    if level:
                        pkg = folder.split("/") if folder else []
                        if level > 1:
                            pkg = pkg[:len(pkg) - (level - 1)] if level - 1 <= len(pkg) else []
                        base = ".".join(pkg + ([spec] if spec else []))
                    else:
                        base = spec
                    rest = []
                    for local, orig in names:
                        sub = pymods.get(f"{base}.{orig}" if base else orig) if orig not in ("*", "*mod") else None
                        if sub:                                   # from paket import modul
                            edge(sub, rel, line, [[local, "*mod"]])
                        else:
                            rest.append([local, orig])
                    target = pymods.get(base) if base else None
                    if target and (rest or not names):
                        edge(target, rel, line, rest)
                elif lang == "js":
                    if not spec.startswith("."):
                        continue
                    b = os.path.normpath(os.path.join(folder, spec)).replace("\\", "/")
                    cands = [b + e for e in JS_EXTS]
                    if re.search(r"\.(m|c)?js$", b):              # TypeScript mit ESM-Endung ./x.js → x.ts
                        stem = re.sub(r"\.(m|c)?js$", "", b)
                        cands += [stem + ".ts", stem + ".tsx", stem + ".mts"]
                    hit = next((c for c in cands if c in fileset), None)
                    if hit:
                        edge(hit, rel, line, names)
                elif lang in ("cs", "java"):
                    ns_users.setdefault((lang, spec), []).append((rel, line, names))
                elif lang == "go":
                    for dir_, sample in go_dirs.items():
                        if dir_ and (spec == dir_ or spec.endswith("/" + dir_)):
                            for f in self.ex:
                                if f.endswith(".go") and (f.rsplit("/", 1)[0] if "/" in f else "") == dir_:
                                    edge(f, rel, line, names)
                            break
        self.rev, self.ns_files, self.ns_users = rev, ns_files, ns_users

    # ---------- Abfrage ----------
    def _describe(self, importer: str, line: int, names, target_dec: set[str], only: set[str] | None):
        """(Zeile, Beschreibung) der wichtigsten Verwendung in einer abhängigen Datei, oder None bei only-Filter."""
        refs = self.ex.get(importer, {}).get("ref", {})
        found = []
        for local, orig in names:
            if orig == "*mod":
                for k, (ln, kind) in refs.items():
                    if k.startswith(local + "."):
                        tail = k[len(local) + 1:].split(".")
                        attr = tail[0]
                        if len(tail) > 1 and kind == "calls":
                            kind = "uses"                   # modul.Klasse.methode() → verwendet Klasse
                        if (not only or attr in only) and (not target_dec or attr in target_dec or kind != "uses"):
                            found.append((ln, kind, attr))
            elif orig != "*":
                shown = local if orig == "default" else orig
                if only and shown not in only and local not in only:
                    continue
                r = refs.get(local)
                if r:
                    found.append((r[0], r[1], shown))
        if found:
            found.sort(key=lambda f: (_RANK[f[1]], f[0]))
            first = found[0]
            same = [f[2] for f in found if f[1] == first[1]]
            uniq = list(dict.fromkeys(same))
            return first[0], f"{first[1]} {', '.join(uniq[:3])}" + (" …" if len(uniq) > 3 else "")
        if only:
            return None
        imported = [("default" if o == "default" else o) for _l, o in names if o not in ("*mod",)]
        return line, ("imports " + ", ".join(imported[:3]) + (" …" if len(imported) > 3 else "")
                      if imported else "imports this module")

    def dependents(self, rel: str, only: set[str] | None = None) -> list[tuple[str, int, str]]:
        """Direkt abhängige Stellen: [(Datei, Zeile, Beschreibung)]. only: nur Verwendungen dieser Namen."""
        self.build()
        d = self.ex.get(rel)
        if not d:
            return []
        dec = set(d["dec"])
        out: dict[str, tuple[int, str]] = {}
        for importer, line, names in self.rev.get(rel, []):
            res = self._describe(importer, line, names, dec, only)
            if res and (importer not in out or _better(res, out[importer])):
                out[importer] = res
        if d["lang"] in ("cs", "java") and dec:
            # Namensraum/Paket: using/import des Namensraums oder derselbe Namensraum, und ein eigener Typ kommt vor
            key = (d["lang"], d["ns"])
            cands = [(u, ln, n) for u, ln, n in self.ns_users.get(key, [])]
            cands += [(u, 0, []) for u in self.ns_files.get(key, []) if u != rel]
            want = dec & only if only else dec
            for u, ln, names in cands:
                if u == rel or u in out:
                    continue
                refs = self.ex.get(u, {}).get("ref", {})
                hits = sorted((refs[n][0], refs[n][1], n) for n in want if n in refs)
                if hits:
                    hits.sort(key=lambda h: (_RANK[h[1]], h[0]))
                    shown = list(dict.fromkeys(h[2] for h in hits if h[1] == hits[0][1]))
                    out[u] = (hits[0][0], f"{hits[0][1]} {', '.join(shown[:3])}" + (" …" if len(shown) > 3 else ""))
                else:
                    explicit = [o for _l, o in names if o in want]     # import a.b.C ohne weitere Verwendung
                    if explicit:
                        out[u] = (ln, "imports " + ", ".join(explicit[:3]))
        return sorted(((f, ln, txt) for f, (ln, txt) in out.items()),
                      key=lambda x: (_is_test(x[0]), x[0]))

    def declared(self, rel: str) -> list[str]:
        self.build()
        return list((self.ex.get(rel) or {}).get("dec") or [])


def _better(a: tuple[int, str], b: tuple[int, str]) -> bool:
    ka = 1 if a[1].startswith("imports") else _RANK.get(a[1].split()[0], 1)
    kb = 1 if b[1].startswith("imports") else _RANK.get(b[1].split()[0], 1)
    return ka < kb


def _is_test(rel: str) -> bool:
    from .project import is_test_path
    return is_test_path(rel)


def format_used_by(items: list[tuple[str, int, str]], max_lines: int = 6, title: str = "Used by") -> str:
    """Kurze Liste für das Modell, gedeckelt auf wenige Zeilen."""
    if not items:
        return ""
    shown = items[:max_lines]
    lines = [f"  {f}:{ln} ({txt})" if ln else f"  {f} ({txt})" for f, ln, txt in shown]
    if len(items) > len(shown):
        lines.append(f"  … and {len(items) - len(shown)} more files")
    return f"[{title}:\n" + "\n".join(lines) + "]"


_DEF_RE = r"(?:\bdef|\bclass|\bfunction\*?|\bfunc(?:\s*\([^)]*\))?|\binterface|\bstruct|\btype|\b(?:const|let|var))\s+{name}\b"


def changed_declarations(diff: str, declared: list[str]) -> set[str]:
    """Deklarierte Namen, deren Kopfzeile in einem Diff geändert wurde (z. B. neue Parameter)."""
    removed = [ln[1:] for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
    if not removed:
        return set()
    out = set()
    for name in declared:
        pat = re.compile(_DEF_RE.format(name=re.escape(name)) + r"|^\s*(?:public|private|protected|internal|static|"
                         r"export|async|\s)*[\w<>\[\],.? ]+\s+" + re.escape(name) + r"\s*\(")
        if any(pat.search(ln) for ln in removed):
            out.add(name)
    return out
