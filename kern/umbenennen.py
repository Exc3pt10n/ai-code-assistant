"""Umbenennen nach Bedeutung: nur der gemeinte Bezeichner, nicht jeder mit demselben Namen.

Gesehen 28.12.2026 am eigenen Code: Es gibt vier Funktionen namens check. rename_symbol hätte 212 Stellen in 53 Dateien
geändert, gemeint waren 36 in 8. Darum gilt jetzt:

1. Welche Deklaration ist gemeint? Gibt es mehrere, wird nichts geändert, sondern gefragt.
2. Wo ein Sprachserver läuft (Python, JavaScript/TypeScript), nennt er die Stellen. Jede übrige Stelle mit demselben Namen
   wird einzeln nachgeschlagen: Sie gehört zum Bezeichner, zu etwas anderem oder bleibt unklar.
3. Ohne Sprachserver geht es nach dem Namen, aber nur, wenn er im Projekt genau einmal deklariert ist.

Was unklar bleibt oder in Anführungszeichen steht, wird genannt statt geändert. Ausnahme: Rückruf-Namen in PHP
(add_action('init', 'mein_start')) gehören eindeutig zur Funktion und wandern mit."""
from __future__ import annotations

import ast
import bisect
import builtins
import importlib
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .codemod import CODE_EXT, FileRename, RenamePlan, _generic_spans, find_hits

FAMILIE = {**dict.fromkeys((".py", ".pyw", ".pyi"), "py"),
           **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte"), "js"),
           **dict.fromkeys((".java", ".kt", ".kts", ".scala", ".groovy"), "java"),
           **dict.fromkeys((".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".m", ".mm"), "c"),
           **dict.fromkeys((".sh", ".bash"), "sh"), **dict.fromkeys((".ps1", ".psm1"), "ps")}
SERVER_SPRACHE = {"py": "py", "js": "ts", ".cs": "cs", ".go": "go", ".rs": "rs"}
MAX_SERVER_DATEIEN = 300      # so viele Dateien mit dem Namen bekommt der Sprachserver höchstens geöffnet
MAX_NACHSCHLAGEN = 400        # so viele übrige Stellen werden einzeln nachgeschlagen
MAX_SEKUNDEN = 60

# Methoden, die auch eingebaute Typen haben: x.get(…) ohne erkennbaren Typ kann ein Wörterbuch meinen
_EINGEBAUT = {n for t in (str, bytes, list, dict, set, tuple, int, float, BaseException, Path, re.Pattern, re.Match,
                          threading.Thread, type(open)) for n in dir(t)} | set(
    "read readline readlines write writelines close flush seek name mode run start stop cancel result send receive connect "
    "commit rollback execute fetchone fetchall cursor push pop shift unshift splice slice concat map filter reduce forEach "
    "find findIndex indexOf includes some every sort reverse join length keys values entries has get set add delete clear "
    "size then catch finally apply call bind toString valueOf trim split replace match test exec on off once emit "
    "addEventListener removeEventListener append remove contains matches status data type id value text json body headers "
    "url path message stack code error first last next prev reset open save load update create Add Remove Clear Contains "
    "Count ToString Equals Get Set Dispose Close Open Save length equals hashCode put".split())


@dataclass(frozen=True)
class Deklaration:
    rel: str
    pos: int
    zeile: int
    text: str
    art: str            # funktion, methode, klasse, variable, parameter, eigenschaft, import
    gruppe: tuple = ()  # gleiche Gruppe = derselbe Bezeichner


@dataclass
class Ergebnis:
    plan: RenamePlan | None = None
    grund: str = ""                                                  # keine, mehrdeutig, vergeben, ohne_server, bibliothek
    deklarationen: list[Deklaration] = field(default_factory=list)   # bei „mehrdeutig“: die möglichen
    offen: list[tuple[str, int, str]] = field(default_factory=list)     # gleicher Name, Zugehörigkeit unklar
    andere: int = 0                                                  # gleicher Name, gehört sicher zu etwas anderem
    texte: list[tuple[str, int, str]] = field(default_factory=list)     # in Anführungszeichen
    sprachen: list[str] = field(default_factory=list)                # Dateien in anderen Sprachen mit demselben Namen
    bibliothek: str = ""                                             # Oberklasse, deren Methode (vielleicht) überschrieben wird
    server: str = ""


def familie(rel: str) -> str:
    ext = Path(rel).suffix.lower()
    return FAMILIE.get(ext, ext)


class _Text:
    """Ein Dateitext mit schnellem Wechsel zwischen Zeichenstelle und Zeile."""

    def __init__(self, text: str):
        self.text = text
        self.start = [0] + [m.end() for m in re.finditer("\n", text)]

    def zeile(self, pos: int) -> int:
        return bisect.bisect_right(self.start, pos)

    def inhalt(self, zeile: int) -> str:
        a = self.start[zeile - 1]
        b = self.text.find("\n", a)
        return self.text[a:b if b >= 0 else len(self.text)]

    def lsp(self, pos: int) -> tuple[int, int]:
        z = self.zeile(pos)
        return z - 1, len(self.text[self.start[z - 1]:pos].encode("utf-16-le", "surrogatepass")) // 2

    def pos(self, zeile0: int, spalte16: int) -> int:
        if not 0 <= zeile0 < len(self.start):
            return -1
        roh = self.inhalt(zeile0 + 1).encode("utf-16-le", "surrogatepass")[:spalte16 * 2]
        return self.start[zeile0] + len(roh.decode("utf-16-le", "surrogatepass"))


# ---------------------------------------------------------------- Deklarationen
def _py_dekl(rel: str, t: _Text, name: str, module: set[str]) -> list[Deklaration] | None:
    try:
        baum = ast.parse(t.text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    aus: list[Deklaration] = []
    zeilen = t.text.split("\n")
    wort = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)")

    def dazu(node, art, gruppe, ab: int | None = None):
        z = node.lineno
        spalte = len(zeilen[z - 1].encode("utf-8")[:node.col_offset].decode("utf-8", "replace")) if ab is None else ab
        # Bei def/class/import steht der Name hinter dem Schlüsselwort, notfalls in einer der nächsten Zeilen
        for zz in range(z, min(z + 40, len(zeilen) + 1)):
            m = wort.search(zeilen[zz - 1], spalte if zz == z else 0)
            if m:
                aus.append(Deklaration(rel, t.start[zz - 1] + m.start(), zz, zeilen[zz - 1].strip()[:160], art,
                                       (rel,) + gruppe))
                return

    def besuch(node, bereich: tuple, klasse: tuple | None, fremd: dict):
        """bereich: Kennung des umgebenden Blocks, klasse: umgebende Klasse, fremd: Namen per global/nonlocal."""
        for kind in ast.iter_child_nodes(node):
            in_klasse = klasse is not None and bereich == klasse
            if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                innen = bereich + (("f", kind.lineno, kind.col_offset),)
                if not isinstance(kind, ast.Lambda):
                    if kind.name == name:
                        dazu(kind, "methode" if in_klasse else "funktion", bereich)
                    for d in kind.decorator_list:
                        besuch(ast.Expr(d), bereich, klasse, fremd)
                a = kind.args
                for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]:
                    if arg.arg == name:
                        dazu(arg, "parameter", innen)
                neu = {}
                for n in ast.walk(kind):
                    if isinstance(n, ast.Global) and name in n.names:
                        neu[name] = ()
                    elif isinstance(n, ast.Nonlocal) and name in n.names:
                        neu[name] = bereich
                besuch(kind, innen, klasse, neu)
            elif isinstance(kind, ast.ClassDef):
                if kind.name == name:
                    dazu(kind, "klasse", bereich)
                k = bereich + (("k", kind.lineno),)
                besuch(kind, k, k, {})
            else:
                if isinstance(kind, ast.Name) and kind.id == name and isinstance(kind.ctx, ast.Store):
                    dazu(kind, "eigenschaft" if in_klasse else "lokal" if bereich and name not in fremd else "variable",
                         fremd.get(name, bereich))
                elif isinstance(kind, ast.ExceptHandler) and kind.name == name:
                    dazu(kind, "lokal", bereich)
                elif isinstance(kind, ast.Attribute) and kind.attr == name and isinstance(kind.ctx, ast.Store) \
                        and isinstance(kind.value, ast.Name) and kind.value.id in ("self", "cls") and klasse:
                    dazu(kind, "eigenschaft", klasse,
                         len(zeilen[kind.end_lineno - 1].encode("utf-8")[:max(0, kind.end_col_offset - len(name.encode("utf-8")))]
                             .decode("utf-8", "replace")) if kind.end_lineno == kind.lineno else None)
                elif isinstance(kind, (ast.Import, ast.ImportFrom)):
                    quelle = getattr(kind, "module", None) or ""
                    for al in kind.names:
                        gebunden = al.asname or al.name.split(".")[0]
                        if gebunden != name:
                            continue
                        eigen = getattr(kind, "level", 0) or (quelle or al.name).split(".")[0] in module
                        if not eigen or al.asname and al.asname != al.name:
                            dazu(kind, "import", ("import", bereich))
                besuch(kind, bereich, klasse, fremd)
    besuch(baum, (), None, {})
    return aus


_JS_WORT = re.compile(r"(?:^|[\s;({,=:])(?:function\s*\*?|class|interface|type|enum|namespace|const|let|var)\s+$")
_JS_VORSATZ = re.compile(r"^\s*(?:(?:export|default|public|private|protected|static|readonly|abstract|override|async|declare|get|"
                         r"set)\s+)*[*#]?\s*$")
_JS_METHODE = re.compile(r"\s*(?:<[^<>()]*>)?\([^;{}]*?\)\s*(?::[^{;=]+)?\{")
_JS_KEINE = re.compile(r"\b(?:if|for|while|switch|catch|return|await|typeof|new|with)\s*$")
_WORT = re.compile(r"(?:^|[\s;({,])(?:class|interface|enum|record|struct|union|trait|type|fn|func|fun|def|function|const|static|let|"
                   r"let\s+mut|var|val|mod|module|delegate|namespace|object|sub|filter|protocol|extension|typedef|local|define|"
                   r"macro_rules!)\s*&?\s+$", re.I)
_TYP = re.compile(r"(?:^|[\s(,;<])([A-Za-z_][\w.:]*(?:\s*<[^;(){}]*>)?(?:\[[\],\s]*\])*\??)(?:\s+|\s*[*&]+\s*)$")
_KEIN_TYP = set("return new else await throw case in is as not and or yield goto delete sizeof typeof using import package if "
                "while out ref params instanceof extends implements where select from throws default co_return defer go".split())
_SQL_WORT = re.compile(r"\b(?:table|view|procedure|proc|function|trigger|type|index|sequence|schema|exists|with|declare|as)\s+"
                       r"(?:[\w\"\[\]`]+\.)*[\"\[`]?$", re.I)
_SQL_SPALTE = re.compile(r"[\"\]`]?\s+(?:n?(?:var)?char|varchar2|n?text|clob|(?:big|small|tiny)?int(?:eger)?|decimal|numeric|"
                         r"number|float|real|double|date|time|timestamp|datetime2?|bit|bool(?:ean)?|blob|money|uuid|json|serial|"
                         r"uniqueidentifier|varbinary)\b", re.I)
_ABAP_WORT = re.compile(r"\b(?:class|form|function|report|interface|methods|class-methods|data|class-data|types|constants|"
                        r"parameters|select-options|method)\s*:?\s+$", re.I)


def _bis_klammer(text: str, i: int, tiefe: int = 1, hoechstens: int = 3000) -> int:
    """Stelle hinter der schließenden Klammer; i steht innerhalb. -1, wenn sie fehlt."""
    for j in range(i, min(len(text), i + hoechstens)):
        tiefe += {"(": 1, ")": -1}.get(text[j], 0)
        if tiefe == 0:
            return j + 1
    return -1


def _js_art(text: str, pos: int, name: str) -> str | None:
    anfang = text.rfind("\n", 0, pos) + 1
    vor, nach = text[anfang:pos], text[pos + len(name):pos + len(name) + 3000]
    if _JS_WORT.search(vor):
        if re.match(r"\s*=\s*(?:await\s+)?(?:require|import)\s*\(\s*['\"]\.", nach):
            return None                                   # const preis = require('./preis'): derselbe Bezeichner
        if re.match(r"\s*=\s*(?:await\s+)?(?:require|import)\s*\(", nach):
            return "import"
        return "klasse" if re.search(r"(?:class|interface|type|enum)\s+$", vor) else \
            "funktion" if re.search(r"function\s*\*?\s+$", vor) else "variable"
    kopf = text[max(0, pos - 2000):pos]
    m = re.search(r"\bimport\s+(?:type\s+)?[^;'\"()]*$", kopf)
    if m:
        ziel = re.match(r"[^;'\"]*['\"]([^'\"]*)", nach)
        return None if not ziel or ziel[1].startswith((".", "@/", "~/", "#")) else "import"
    m = re.search(r"\b(?:const|let|var)\s*[{\[][^=;()]*$", kopf)
    if m and not re.match(r"\s*:", nach):
        ziel = re.match(r"[^=;]*=\s*([^;\n]*)", nach)
        w = ziel[1] if ziel else ""
        if re.match(r"(?:await\s+)?(?:require|import)\s*\(\s*['\"]\.", w):
            return None
        return "import" if re.match(r"(?:await\s+)?(?:require|import)\s*\(", w) else "variable"
    if (_JS_VORSATZ.match(vor) or re.search(r"[{};]\s*(?:(?:static|async|get|set)\s+)*[*#]?$", vor)) and _JS_METHODE.match(nach) and not re.match(r"(?:if|for|while|switch|catch)$", name):
        return "methode"
    if re.match(r"\s*\??:(?!:)", nach) and (re.search(r"[{,(]\s*$", kopf) or _JS_VORSATZ.match(vor)) and "?" not in vor:
        return None if re.match(r"\s*:\s*" + re.escape(name) + r"\s*[,}\n]", nach) else "eigenschaft"
    if re.match(r"\s*=(?!=|>)", nach) and re.search(r"(?:static|private|public|protected|readonly|#)\s*$", vor):
        return "eigenschaft"
    if re.match(r"\s*=>", nach):
        return "parameter"
    # Parameter: steht in einer Klammer, auf die { oder => folgt
    tiefe = 0
    for j in range(pos - 1, max(-1, pos - 1500), -1):
        c = text[j]
        if c == ")":
            tiefe += 1
        elif c == "(":
            if tiefe:
                tiefe -= 1
                continue
            ende = _bis_klammer(text, pos)
            davor = text[max(0, j - 80):j]
            if ende > 0 and re.match(r"\s*(?::[^{;=()]+)?(?:=>|\{)", text[ende:ende + 200]) and not _JS_KEINE.search(davor) \
                    and re.search(r"[(,{\[]\s*(?:\.\.\.)?$", text[max(0, pos - 200):pos]):
                return "parameter"
            return None
        elif c in ";":
            return None
    return None


def _art(fam: str, text: str, pos: int, name: str) -> str | None:
    """Ist die Fundstelle eine Deklaration? Muster je Sprache; im Zweifel eher ja, dann wird nachgefragt."""
    if fam == "js":
        return _js_art(text, pos, name)
    anfang = text.rfind("\n", 0, pos) + 1
    vor, nach = text[anfang:pos], text[pos + len(name):pos + len(name) + 400]
    if fam == ".php":
        m = re.search(r"\b(function\s*&?|class|interface|trait|enum|const)\s*$", vor, re.I)
        return None if not m else "funktion" if m[1].lower().startswith("function") else "klasse"
    if fam == ".sql":
        if _SQL_WORT.search(vor):
            return "klasse"
        return "eigenschaft" if re.search(r"(?:^|[(,])\s*[\"\[`]?$", vor) and _SQL_SPALTE.match(nach) else None
    if fam == ".abap":
        return "funktion" if _ABAP_WORT.search(vor) else None
    if _WORT.search(vor):
        return "funktion" if re.search(r"(?:fn|func|fun|def|function|sub|filter)\s+$", vor) else "klasse"
    if fam in (".rb", ".lua", "sh", "ps"):
        if fam == "sh" and re.match(r"\s*\(\)", nach) and not vor.strip():
            return "funktion"
        return "variable" if re.match(r"\s*=(?!=)", nach) and re.fullmatch(r"\s*\$?@{0,2}", vor) else None
    if fam == ".go":
        if re.search(r"\bfunc\s*\([^)]*\)\s*$", vor):
            return "methode"
        return "variable" if re.match(r"(?:\s*,\s*\w+)*\s*:=", nach) else None
    m = _TYP.search(vor)
    if m and m[1].split("<")[0].split(".")[-1] not in _KEIN_TYP and re.match(r"\s*(?:\(|=(?!=)|;|,|\)|\{|:|\[|$)", nach):
        return "methode" if re.match(r"\s*\(", nach) else "parameter" if re.match(r"\s*[,)]", nach) else "variable"
    return None


def deklarationen(texte: dict[str, _Text], treffer: dict[str, list[int]], name: str, fam: str,
                  module: set[str]) -> list[Deklaration]:
    aus: list[Deklaration] = []
    for rel, stellen in treffer.items():
        if not stellen:
            continue
        t = texte[rel]
        if fam == "py":
            gefunden = _py_dekl(rel, t, name, module)
            if gefunden is not None:
                aus += gefunden
                continue
        for pos in stellen:
            if fam == "py":                                 # nicht lesbar (Syntaxfehler): nur die klaren Fälle
                art = "funktion" if re.search(r"\b(?:def|class)\s+$", t.text[max(0, pos - 40):pos]) else None
            elif fam == ".php" and name.startswith("$"):
                art = "variable"
            else:
                art = _art(fam, t.text, pos, name)
            if art:
                z = t.zeile(pos)
                gruppe = (rel, _php_funktion(t.text, pos)) if name.startswith("$") and fam == ".php" else (rel, pos)
                aus.append(Deklaration(rel, pos, z, t.inhalt(z).strip()[:160], art, gruppe))
    if fam == "c":                                          # Prototyp und Definition sind derselbe Bezeichner
        def nur_kopf(d):
            m = re.match(r"[^;{]*[;{]", texte[d.rel].text[d.pos:d.pos + 2000])
            return bool(m) and m[0].endswith(";") and d.art == "methode"
        if any(not nur_kopf(d) for d in aus):
            aus = [d for d in aus if not nur_kopf(d)]
    if fam == ".abap":                                      # DEFINITION/IMPLEMENTATION, METHODS/METHOD
        def umsetzung(d):
            zeile = d.text.lower()
            return bool(re.match(r"method\s", zeile) or re.search(r"\bimplementation\b", zeile))
        if any(not umsetzung(d) for d in aus):
            aus = [d for d in aus if not umsetzung(d)]
    return aus


def _php_funktion(text: str, pos: int) -> int:
    """Anfang der umgebenden Funktion, 0 = außerhalb. Eine Eigenschaft (public $x) zählt als eigener Bereich."""
    maske, letzte = _maske(text, ".php"), 0
    for m in re.finditer(r"\bfunction\b[^{;]*\{", maske):
        if m.start() > pos:
            break
        ende, tiefe = m.end(), 1
        while ende < len(maske) and tiefe:
            tiefe += {"{": 1, "}": -1}.get(maske[ende], 0)
            ende += 1
        if pos < ende:
            letzte = m.start() + 1
    return letzte


# ---------------------------------------------------------------- Texte in Anführungszeichen
def _maske(text: str, ext: str) -> str:
    """Text gleicher Länge, in dem Zeichenketten und Kommentare Leerzeichen sind (Zeilenumbrüche bleiben)."""
    aus, ende = [], 0
    for a, b in _generic_spans(text, ext):
        aus.append(re.sub(r"[^\n]", " ", text[ende:a]))
        aus.append(text[a:b])
        ende = b
    aus.append(re.sub(r"[^\n]", " ", text[ende:]))
    return "".join(aus)


def in_texten(text: str, name: str, ext: str) -> list[int]:
    """Stellen, an denen der Name allein in Anführungszeichen steht (nicht in Kommentaren)."""
    if name not in text:
        return []
    code, i = _generic_spans(text, ext), 0
    aus = []
    for m in re.finditer(r"""(['"])""" + re.escape(name) + r"\1", text):
        while i < len(code) and code[i][1] <= m.start():
            i += 1
        # Eine Zeichenkette beginnt genau dort, wo ein Code-Bereich endet (oder am Dateianfang)
        davor = i > 0 and code[i - 1][1] == m.start() or m.start() == 0
        if davor or i and code[i - 1][1] <= m.start() and not text[code[i - 1][1]:m.start()].strip():
            aus.append(m.start() + 1)
    return aus


# Funktion → an welcher Stelle (ab 0) der Name einer Funktion erwartet wird
PHP_RUECKRUF = {**dict.fromkeys("add_action add_filter remove_action remove_filter has_action has_filter add_shortcode "
                                "register_activation_hook register_deactivation_hook register_uninstall_hook array_filter "
                                "array_walk array_reduce usort uasort uksort preg_replace_callback".split(), 1),
                **dict.fromkeys("call_user_func call_user_func_array array_map function_exists is_callable ob_start "
                                "spl_autoload_register register_shutdown_function set_error_handler "
                                "set_exception_handler".split(), 0),
                **dict.fromkeys("add_settings_section add_settings_field add_meta_box".split(), 2),
                **dict.fromkeys("add_menu_page add_options_page add_theme_page add_management_page".split(), 4),
                "add_submenu_page": 5}


def _php_rueckruf(maske: str, text: str, pos: int, methode: bool) -> bool:
    """Meint 'name' an dieser Stelle sicher die Funktion (add_action('init', 'name')) bzw. Methode ([$this, 'name'])?"""
    if methode:
        return bool(re.search(r"(?:\[|\barray\s*\()\s*(?:\$this|(?:self|static)::class|__CLASS__)\s*,\s*['\"]$",
                              text[max(0, pos - 120):pos], re.I))
    stelle = tiefe = 0
    for j in range(pos - 2, max(-1, pos - 4000), -1):
        c = maske[j]
        if c in ")]}":
            tiefe += 1
        elif c in "([{":
            if tiefe:
                tiefe -= 1
                continue
            m = re.search(r"(?<![\w>:$])\\?(\w+)\s*$", maske[max(0, j - 80):j])
            return c == "(" and bool(m) and PHP_RUECKRUF.get(m[1].lower()) == stelle
        elif c == "," and not tiefe:
            stelle += 1
        elif c == ";" and not tiefe:
            return False
    return False


def _php_in_klasse(maske: str, pos: int) -> bool:
    for m in re.finditer(r"\b(?:class|trait|interface|enum)\s+\w+[^{;]*\{", maske):
        if m.end() > pos:
            break
        ende, tiefe = m.end(), 1
        while ende < len(maske) and tiefe:
            tiefe += {"{": 1, "}": -1}.get(maske[ende], 0)
            ende += 1
        if pos < ende:
            return True
    return False


# ---------------------------------------------------------------- Sprachserver
class _Server:
    def __init__(self, client, texte: dict[str, _Text], schluss: float):
        self.c, self.texte, self.schluss = client, texte, schluss
        for rel, t in texte.items():
            client.sync(rel, t.text)

    def _frist(self) -> float:
        rest = self.schluss - time.monotonic()
        if rest <= 0:
            from .sprachserver import LspError
            raise LspError("Zeit abgelaufen")
        return min(20.0, rest)

    def _stelle(self, rel: str, pos: int) -> dict:
        uri, _ = self.c.sync(rel, self.texte[rel].text)
        z, s = self.texte[rel].lsp(pos)
        return {"textDocument": {"uri": uri}, "position": {"line": z, "character": s}}

    def umbenennen(self, d: Deklaration, neu: str) -> dict[tuple[str, int], str] | None:
        """{(Datei, Stelle): neuer Text}. None = der Server kann diese Stelle nicht umbenennen."""
        antwort = self.c.request("textDocument/rename", {**self._stelle(d.rel, d.pos), "newName": neu}, self._frist())
        if not antwort:
            return None
        paare = [(u, e) for u, es in (antwort.get("changes") or {}).items() for e in es]
        for dok in antwort.get("documentChanges") or []:
            if "textDocument" not in dok:
                return None                                 # Datei umbenennen/anlegen: nicht vorgesehen
            paare += [(dok["textDocument"]["uri"], e) for e in dok.get("edits") or []]
        aus = {}
        for uri, e in paare:
            rel = self.c._rel(uri)
            t = self.texte.get(rel or "")
            if t is None:
                return None                                 # Stelle außerhalb des Projekts oder ausgeschlossene Datei
            a, b = (t.pos(e["range"][k]["line"], e["range"][k]["character"]) for k in ("start", "end"))
            aus[(rel, a)] = (t.text[a:b], e.get("newText", ""))
        return aus

    def ziel(self, rel: str, pos: int) -> set[tuple[str, int]]:
        """Wo ist definiert, was hier steht? Leer = unbekannt. Außerhalb des Projekts: ("", 0)."""
        res = self.c.request("textDocument/definition", self._stelle(rel, pos), self._frist())
        aus = set()
        for loc in [res] if isinstance(res, dict) else res or []:
            r = self.c._rel(loc.get("uri") or loc.get("targetUri") or "")
            rng = loc.get("targetSelectionRange") or loc.get("range") or {}
            t = self.texte.get(r or "")
            aus.add((r, t.pos(rng["start"]["line"], rng["start"]["character"])) if t and rng else ("", 0))
        return aus


_JS_FREMD = set("JSON Math Object Array String Number Promise Reflect Symbol Date console document window process Buffer Intl "
                "localStorage sessionStorage navigator location performance jQuery $ _".split())


def _empfaenger(t: _Text, pos: int, fam: str, d: Deklaration, dateien: set[str], rel: str) -> bool | None:
    """Bei modul.name entscheidet der Import von „modul“: True = die gemeinte Datei, False = etwas anderes, None = unbekannt.

    Gesehen 28.12.2026: pyright kannte hooks.parse(…) in einer sehr langen Funktion nicht, obwohl die Datei hooks importiert."""
    m = re.search(r"(?<![\w$.\])])([A-Za-z_$][\w$]*)\s*\.\s*$", t.text[max(0, pos - 120):pos])
    if not m or m[1] in ("self", "cls", "this", "super"):
        return None
    wer = m[1]
    if fam == "js":
        if wer in _JS_FREMD:
            return False
        m = re.search(r"(?:\bimport\s+(?:\*\s*as\s+)?" + re.escape(wer) + r"\s+from|\b(?:const|let|var)\s+" + re.escape(wer) +
                      r"\s*=\s*require\s*\()\s*['\"]([^'\"]+)", t.text)
        return None if not m or m[1].startswith((".", "@/", "~/", "#")) else False
    if fam != "py":
        return None
    ordner = Path(rel).parent
    ziele: set[str | None] = set()
    zeile = t.zeile(pos)

    def sichtbar(node):                                     # was in anderen Funktionen steht, gilt hier nicht
        for n in ast.iter_child_nodes(node):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and not n.lineno <= zeile <= n.end_lineno:
                continue
            yield n
            yield from sichtbar(n)
    for n in sichtbar(_baum(t.text)):
        if isinstance(n, ast.Import):
            for a in n.names:
                if (a.asname or a.name) == wer:
                    ziele.add(_modul_datei(a.name.split("."), None, dateien, ordner))
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                if (a.asname or a.name) == wer:
                    teile = (n.module or "").split(".") if n.module else []
                    basis = None
                    if n.level:
                        basis = ordner
                        for _ in range(n.level - 1):
                            basis = basis.parent
                    datei = _modul_datei([*teile, a.name], basis, dateien, ordner)
                    # from m import X, und m gehört zum Projekt: X ist etwas aus m, kein Modul → unbekannt
                    if datei is None and _modul_datei(teile, basis, dateien, ordner):
                        return None
                    ziele.add(datei)
        elif isinstance(n, (ast.Name, ast.arg)) and (n.id if isinstance(n, ast.Name) else n.arg) == wer \
                and not isinstance(getattr(n, "ctx", None), ast.Load):
            return None                                     # der Name wird hier auch anders belegt
    if len(ziele) != 1:
        return None
    ziel = ziele.pop()
    if ziel == "?":
        return None
    if ziel is None:
        return False
    return ziel == d.rel and len(d.gruppe) == 1             # nur was direkt im Modul steht


def _baum(text: str):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return ast.Module([], [])


def _modul_datei(teile: list[str], basis: Path | None, dateien: set[str], neben: Path = Path()) -> str | None:
    """Projektdatei zu einem Modulpfad. None = gehört nicht zum Projekt, "?" = könnte eine Datei in einem Unterordner sein."""
    if not teile and basis is None:
        return None
    pfad = "/".join(teile)
    for endung in (".py", "/__init__.py"):
        if basis is not None:
            kand = (basis / (pfad + endung)).as_posix() if pfad else (basis / "__init__.py").as_posix()
            if kand in dateien:
                return kand
        else:
            for kand in (pfad + endung, "src/" + pfad + endung, (neben / (pfad + endung)).as_posix()):
                if kand in dateien:
                    return kand
    if basis is None and any(f.endswith(("/" + pfad + ".py", "/" + pfad + "/__init__.py")) for f in dateien):
        return "?"
    return None


def _klassen(texte: dict[str, _Text], dateien) -> dict[tuple, tuple[str, dict[str, str]]]:
    """(Datei, Zeile) → (Klassenname, {Name der Oberklasse: wie sie im Code steht})"""
    aus = {}
    for rel in dateien:
        for n in ast.walk(_baum(texte[rel].text)):
            if isinstance(n, ast.ClassDef):
                aus[(rel, n.lineno)] = (n.name, {(b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "")): ast.unparse(b)
                                                 for b in n.bases})
    return aus


def _klasse(klassen, d: Deklaration):
    return next((klassen.get((d.rel, g[1])) for g in reversed(d.gruppe[1:]) if g and g[0] == "k"), None)


def _verwandt(texte: dict[str, _Text], gemeint: list[Deklaration], alle: list[Deklaration], projekt: set[str]) -> list[Deklaration]:
    """Python: dieselbe Methode in Ober- und Unterklassen. Wer nur eine davon umbenennt, zerlegt die Vererbung.
    projekt: Klassennamen des Projekts. Eine gemeinsame Oberklasse aus einer Bibliothek verbindet nicht."""
    if not gemeint or gemeint[0].art not in ("methode", "eigenschaft"):
        return gemeint
    klassen = _klassen(texte, {d.rel for d in alle})
    dabei = list(gemeint)
    neu = True
    while neu:
        neu = False
        for d in alle:
            k = _klasse(klassen, d)
            if d in dabei or not k:
                continue
            if any(g and (g[0] in k[1] or k[0] in g[1] or set(g[1]) & set(k[1]) & projekt)
                   for g in (_klasse(klassen, x) for x in dabei)):
                dabei.append(d)
                neu = True
    return dabei


def _bibliothek(texte: dict[str, _Text], gemeint: list[Deklaration], name: str, projekt: set[str]) -> tuple[str, str]:
    """Python: Überschreibt die Methode eine aus einer Bibliothek? (sicher überschriebene Klasse, vielleicht überschriebene)

    Gesehen 28.12.2026 in der Gegenprobe: handle_starttag einer HTMLParser-Klasse umbenannt, danach blieb jede Seite leer."""
    if gemeint[0].art != "methode":
        return "", ""
    klassen = _klassen(texte, {d.rel for d in gemeint})
    vielleicht = ""
    for d in gemeint:
        for kurz, voll in (_klasse(klassen, d) or ("", {}))[1].items():
            if kurz in projekt or kurz in ("object", "ABC", "Generic", "Protocol", "NamedTuple", "TypedDict", "Enum", ""):
                continue
            kl = getattr(builtins, voll, None)
            for n in ast.walk(_baum(texte[d.rel].text)):
                if isinstance(n, ast.Import):
                    paare = [((a.asname or a.name) + ".", a.name, "") for a in n.names]
                elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                    paare = [(a.asname or a.name, n.module, a.name) for a in n.names]
                else:
                    continue
                for gebunden, modul, was in paare:
                    rest = voll[len(gebunden):] if voll.startswith(gebunden) and not was else was if voll == gebunden else ""
                    if rest and "." not in rest and modul.split(".")[0] in sys.stdlib_module_names \
                            and modul.split(".")[0] not in ("antigravity", "this", "idlelib"):       # öffnen beim Laden Fenster
                        try:
                            kl = getattr(importlib.import_module(modul), rest, None)
                        except Exception:  # noqa: BLE001 – auf diesem System nicht vorhanden
                            kl = None
            if kl is not None:
                if hasattr(kl, name):
                    return voll, ""
            else:
                vielleicht = voll
    return "", vielleicht


# ---------------------------------------------------------------- Planen
def planen(root: Path, files, alt: str, neu: str, read, pfad: str = "", zeile: int | None = None, alle: bool = False,
           server=lambda lang: None) -> Ergebnis:
    """Alle Änderungen berechnen, ohne zu schreiben. pfad/zeile: wo der gemeinte Bezeichner deklariert ist. alle: jeder
    Bezeichner mit diesem Namen ist gemeint (in pfad, sonst im ganzen Projekt). read(rel) liefert den Text mit \\n."""
    pfad = pfad.strip().strip("/").replace("\\", "/")
    texte: dict[str, _Text] = {}
    treffer: dict[str, list[int]] = {}
    for rel in files:
        ext = Path(rel).suffix.lower()
        if ext not in CODE_EXT and ext not in FAMILIE:
            continue
        try:
            text = read(rel)
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if alt in text:
            texte[rel] = _Text(text)
            treffer[rel] = find_hits(text, alt, ".py" if ext == ".pyi" else ext)

    def im_pfad(rel):
        return not pfad or rel == pfad or rel.startswith(pfad + "/")
    if alle:
        teil = {rel: st for rel, st in treffer.items() if im_pfad(rel) and st}
        return _fertig(alt, neu, texte, {(r, p): neu for r, st in teil.items() for p in st}, Ergebnis()) if teil else \
            Ergebnis(grund="keine")

    projekt: set[str] = set()                                # Klassen des Projekts, auch aus Dateien ohne den Namen

    def klassennamen():
        for rel in files if not projekt else ():
            if familie(rel) == "py":
                try:
                    projekt.update(re.findall(r"^\s*class\s+(\w+)", texte[rel].text if rel in texte else read(rel), re.M))
                except (OSError, UnicodeDecodeError, ValueError):
                    continue
        return projekt
    module = {t for f in files for t in (Path(f).stem, *Path(f).parts[:-1]) if f.endswith((".py", ".pyw"))}
    dekl: list[Deklaration] = []
    for fam in sorted({familie(r) for r, st in treffer.items() if st}):
        dekl += deklarationen(texte, {r: st for r, st in treffer.items() if familie(r) == fam}, alt, fam, module)
    eigene = [d for d in dekl if d.art != "import"]
    wahl = [d for d in eigene if im_pfad(d.rel)]
    if zeile:
        genau = [d for d in wahl if d.zeile == zeile]
        if not genau and pfad in texte:                 # Deklaration nicht erkannt, aber ausdrücklich angegeben
            t = texte[pfad]
            genau = [Deklaration(pfad, p, zeile, t.inhalt(zeile).strip()[:160], "variable", (pfad, p))
                     for p in treffer[pfad] if t.zeile(p) == zeile][:1]
            dekl += genau
            eigene += genau
        wahl = genau or wahl
    if not wahl:
        return Ergebnis(grund="keine", deklarationen=eigene)
    gruppen = list(dict.fromkeys(d.gruppe for d in wahl))
    if len(gruppen) > 1:
        erste = [next(d for d in wahl if d.gruppe == g) for g in gruppen]
        # Oberklasse und ihre Unterklassen zusammen sind ein Bezeichner
        if any(familie(d.rel) != "py" for d in erste) or len(_verwandt(texte, erste[:1], erste, klassennamen())) < len(erste):
            return Ergebnis(grund="mehrdeutig", deklarationen=erste)
    fam = familie(wahl[0].rel)
    gemeint = [d for d in eigene if d.gruppe in gruppen]
    if fam == "py":
        gemeint = _verwandt(texte, gemeint, [d for d in eigene if familie(d.rel) == "py"], klassennamen())
        sicher, vielleicht = _bibliothek(texte, gemeint, alt, klassennamen())
        if sicher:
            return Ergebnis(grund="bibliothek", deklarationen=gemeint, bibliothek=sicher)
    gem_gruppen = {d.gruppe for d in gemeint}
    fremde = [d for d in dekl if d.gruppe not in gem_gruppen and familie(d.rel) == fam]
    f_texte = {r: t for r, t in texte.items() if familie(r) == fam}
    stellen = [(r, p) for r in f_texte for p in treffer[r]]
    # Lokale Namen und Parameter sind über obj.name nicht erreichbar
    nur_innen = gemeint[0].art in ("parameter", "lokal")

    def mit_punkt(r, p):
        return bool(re.search(r"(?:\.|->|::)\s*$", f_texte[r].text[max(0, p - 20):p]))
    e = Ergebnis(bibliothek=vielleicht if fam == "py" else "")
    aend: dict[tuple[str, int], str] | None = None
    unklar: list[tuple[str, int]] = []
    fremd_pos = {(d.rel, d.pos) for d in fremde}
    e.andere += sum(x in fremd_pos for x in stellen)
    stellen = [x for x in stellen if x not in fremd_pos]
    client = server(SERVER_SPRACHE.get(fam, "")) if len(f_texte) <= MAX_SERVER_DATEIEN and SERVER_SPRACHE.get(fam) else None
    if client is not None and (client.capabilities or {}).get("renameProvider"):
        aend, unklar = _mit_server(client, f_texte, stellen, gemeint, neu, e)
    if aend is None:
        if fremde:
            return Ergebnis(grund="ohne_server", deklarationen=gemeint[:1] + fremde)
        aend, unklar = {}, list(stellen)
    dateien = {str(f).replace("\\", "/") for f in files}
    for r, p in unklar:
        innen = mit_punkt(r, p)
        modul = _empfaenger(f_texte[r], p, fam, gemeint[0], dateien, r) if innen else None
        if modul is not None:
            if modul:
                aend[(r, p)] = neu
            else:
                e.andere += 1
            continue
        if nur_innen and innen or fam == "py" and gemeint[0].art in ("funktion", "methode", "klasse", "variable") \
                and re.search(r"[(,]\s*$", f_texte[r].text[max(0, p - 200):p]) \
                and re.match(r"\s*=(?!=)", f_texte[r].text[p + len(alt):p + len(alt) + 20]):      # f(name=…) meint einen Parameter
            e.andere += 1
        elif fremde or innen and alt in _EINGEBAUT and not _eigener_empfaenger(f_texte[r].text, p):
            e.offen.append((r, p))
        else:
            aend[(r, p)] = neu
    # Der Name in Anführungszeichen
    for r, t in f_texte.items():
        ext = Path(r).suffix.lower()
        maske = None
        for p in in_texten(t.text, alt, ext):
            if fam == ".php":
                maske = maske or _maske(t.text, ext)
                d = gemeint[0]
                methode = d.art == "funktion" and _php_in_klasse(_maske(f_texte[d.rel].text, ext), d.pos)
                if d.art == "funktion" and _php_rueckruf(maske, t.text, p, methode) and (not methode or r == d.rel):
                    aend[(r, p)] = neu
                    continue
            e.texte.append((r, p))
    if not nur_innen:
        e.sprachen = sorted(r for r in texte if familie(r) != fam and treffer[r])
    return _fertig(alt, neu, texte, aend, e)


def _eigener_empfaenger(text: str, pos: int) -> bool:
    return bool(re.search(r"\b(?:self|cls|this)\s*(?:\.|->|::)\s*$|\$this->\s*$", text[max(0, pos - 30):pos]))


def _mit_server(client, texte, stellen, gemeint, neu, e: Ergebnis):
    """(Änderungen, unklare Stellen) oder (None, []), wenn der Server nicht hilft."""
    from .sprachserver import LspError
    try:
        s = _Server(client, texte, time.monotonic() + MAX_SEKUNDEN)
        client.wait_ready(5.0)
        aend: dict[tuple[str, int], str] = {}
        namen = set(stellen)
        for d in gemeint if gemeint[0].art in ("methode", "eigenschaft") else gemeint[:1]:
            if (d.rel, d.pos) in aend:
                continue
            teil = s.umbenennen(d, neu)
            if teil is None:
                return None, []
            for k, (vorher, nachher) in teil.items():
                if k in namen and vorher and (k[0], k[1]) not in aend:
                    aend[k] = nachher
        if (gemeint[0].rel, gemeint[0].pos) not in aend:
            return None, []
        unklar: list[tuple[str, int]] = []
        offen = [x for x in stellen if x not in aend]
        # Zwei Runden: Eine Stelle kann auf eine andere zeigen, die selbst erst in der ersten Runde dazukommt
        for runde in range(2):
            noch = []
            for i, (r, p) in enumerate(offen):
                ziele = s.ziel(r, p) - {(r, p)} if i < MAX_NACHSCHLAGEN else set()
                if not ziele:
                    unklar.append((r, p))
                elif ziele <= set(aend):
                    aend[(r, p)] = neu
                elif ziele & set(aend):
                    e.offen.append((r, p))
                else:
                    noch.append((r, p))
            offen = noch
        e.andere += len(offen)
        e.server = Path(client.cmd[0]).stem
        return aend, unklar
    except (LspError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None, []


def _fertig(alt: str, neu: str, texte: dict[str, _Text], aend: dict[tuple[str, int], str], e: Ergebnis) -> Ergebnis:
    je: dict[str, list[tuple[int, str]]] = {}
    for (rel, pos), wert in aend.items():
        je.setdefault(rel, []).append((pos, wert))
    dateien, vergeben = [], []
    for rel, liste in je.items():
        t = texte[rel]
        ext = Path(rel).suffix.lower()
        if find_hits(t.text, neu, ".py" if ext == ".pyi" else ext):
            vergeben.append(rel)
        teile, ende = [], 0
        for pos, wert in sorted(liste):
            teile += [t.text[ende:pos], wert]
            ende = pos + len(alt)
        teile.append(t.text[ende:])
        dateien.append(FileRename(rel, t.text, "".join(teile), len(liste), sorted({t.zeile(p) for p, _ in liste})))
    dateien.sort(key=lambda f: f.path)
    e.plan = RenamePlan(alt, neu, dateien, sorted(vergeben))
    if vergeben:
        e.grund = "vergeben"

    def lesbar(paare):
        aus = {(r, t.zeile(p)): t.inhalt(t.zeile(p)).strip()[:160] for r, p in paare for t in (texte[r],)}
        return [(r, z, txt) for (r, z), txt in sorted(aus.items())]
    e.offen, e.texte = lesbar(e.offen), lesbar(e.texte)
    return e


# ---------------------------------------------------------------- Von Hand umbenannt
_KOPF = re.compile(r"^[ \t]*(?:export\s+|default\s+|public\s+|private\s+|protected\s+|static\s+|abstract\s+|async\s+)*"
                   r"(?:def|class|function|interface)\s+([A-Za-z_$][\w$]*)", re.M)


def von_hand(rel: str, vorher: str, nachher: str) -> tuple[str, str] | None:
    """Hat diese Änderung genau eine Funktion oder Klasse umbenannt? → (alt, neu)"""
    a, b = _KOPF.findall(vorher), _KOPF.findall(nachher)
    weg, dazu = [x for x in a if x not in b], [x for x in b if x not in a]
    if len(set(weg)) != 1 or len(set(dazu)) != 1 or len(a) != len(b) or a.index(weg[0]) != b.index(dazu[0]) \
            or a.count(weg[0]) != 1:
        return None
    ext = Path(rel).suffix.lower()
    return None if find_hits(vorher, dazu[0], ext) else (weg[0], dazu[0])
