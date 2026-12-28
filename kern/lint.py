"""Linter und Typprüfer nach Änderungen (Sprint 5, P1).

Grundsätze:
* Nur Werkzeuge, die im Projekt (.venv, node_modules) oder auf dem PC schon vorhanden sind – nichts wird installiert.
  Programme aus dem Projektordner nur mit trust_project (Modus „Alles automatisch“): Ein fremdes Projekt könnte
  dort ein falsches ruff/tsc mitbringen, das sonst ohne Rückfrage liefe.
  Dasselbe gilt für Prüfer, die Code des Projekts ausführen (cargo check: build.rs und Makros; mypy: Erweiterungen aus
  den Einstellungen): cargo läuft nur mit Vertrauen oder dauerhafter Freigabe des Befehls, mypy sonst ohne Erweiterungen.
  Ohne Werkzeug verhält sich die App wie bisher.
* Nur **neue** Probleme zählen: Alte Warnungen im Projekt sind nicht Sache des Auftrags.
  - Werkzeuge, die einzelne Dateien prüfen (ruff, node --check), prüfen den alten Inhalt zum Vergleich mit.
  - Werkzeuge, die das ganze Projekt prüfen (tsc, eslint, mypy, go vet, cargo check), zählen nur Meldungen
    in Zeilen, die in diesem Auftrag geändert wurden.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import sprache
from .project import netzpfad

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT = 90          # Sekunden je Werkzeug
MAX_ISSUES = 20       # mehr hilft dem Modell nicht
MAX_BEHEBEN = 500     # so viele sieht sich die App an, wenn sie Kleinigkeiten selbst behebt

# Ohne eigene ruff-Einstellung im Projekt: nur Regeln, die fast sicher Fehler sind (Syntax, undefinierte Namen,
# doppelte Definitionen, Vergleiche mit Literalen) – keine Stilregeln
RUFF_BUGS = "E9,F63,F7,F82,F811"


@dataclass(frozen=True)
class Issue:
    tool: str
    path: str
    line: int
    code: str
    msg: str
    fix: tuple[tuple[int, int, str], ...] = field(default=(), compare=False)   # Korrektur des Prüfers: (von, bis, neuer Text)

    def text(self) -> str:
        return f"{self.path}:{self.line}: {self.code + ' ' if self.code else ''}{self.msg}"


# ---------------------------------------------------------------- Hilfen
def _exe(root: Path, name: str, trust_project: bool = False) -> str | None:
    """Werkzeug suchen: erst im Projekt (.venv, venv, node_modules/.bin) – nur mit trust_project –, dann im
    Suchpfad."""
    if not trust_project:
        return shutil.which(name)
    win = os.name == "nt"
    cands = []
    for venv in (".venv", "venv", "env"):
        cands.append(root / venv / ("Scripts" if win else "bin") / (name + (".exe" if win else "")))
    cands.append(root / "node_modules" / ".bin" / (name + (".cmd" if win else "")))
    for c in cands:
        if c.is_file():
            return str(c)
    return shutil.which(name)


def _run(cmd: list[str], cwd: Path, stdin: str | None = None, timeout: int = TIMEOUT) -> str | None:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), input=stdin, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")


def ausgabe(cmd: list[str], cwd: Path, stdin: str, timeout: int = TIMEOUT) -> str | None:
    """Standardausgabe eines Formatierers (Zeilenenden \\n); None, wenn er nicht läuft oder einen Fehler meldet."""
    try:
        r = subprocess.run(cmd, cwd=str(cwd), input=stdin.encode("utf-8"), capture_output=True, timeout=timeout,
                           creationflags=NO_WINDOW)
        return r.stdout.decode("utf-8").replace("\r\n", "\n") if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _rel(root: Path, p: str) -> str:
    p = p.strip().replace("\\", "/")
    try:
        q = Path(p)
        if netzpfad(p, root):
            return p
        if q.is_absolute():
            return q.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return p
    return p[2:] if p.startswith("./") else p


def changed_lines(old: str | None, new: str) -> set[int] | None:
    """Zeilennummern (ab 1) im neuen Text, die geändert oder neu sind. None = ganze Datei neu."""
    if old is None:
        return None
    a, b = old.splitlines(), new.splitlines()
    out: set[int] = set()
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            out.update(range(j1 + 1, j2 + 1))
        elif tag == "delete":
            out.update((j1, j1 + 1))          # gelöschte Zeilen: die Nachbarn können jetzt falsch sein
    return out


def _in_changes(issue: Issue, lines: dict[str, set[int] | None]) -> bool:
    if issue.path not in lines:
        return False
    ch = lines[issue.path]
    return ch is None or issue.line in ch


def _new_only(after: list[Issue], before: list[Issue]) -> list[Issue]:
    """Meldungen, die vorher nicht da waren (gleiche Datei, Regel und Text; Zeilen dürfen sich verschieben)."""
    left = Counter((i.path, i.code, i.msg) for i in before)
    out = []
    for i in after:
        k = (i.path, i.code, i.msg)
        if left[k]:
            left[k] -= 1
        else:
            out.append(i)
    return out


# ---------------------------------------------------------------- Python
def _ruff_config(root: Path) -> bool:
    if (root / "ruff.toml").is_file() or (root / ".ruff.toml").is_file():
        return True
    try:
        return "[tool.ruff" in (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _ruff_fix(d: dict, text: str) -> tuple[tuple[int, int, str], ...]:
    """Sichere Korrektur einer ruff-Meldung als Stellen im Text (ruff zählt Zeilen und Zeichen ab 1)."""
    fix = d.get("fix") or {}
    if fix.get("applicability") != "safe":
        return ()
    anfang = [0]
    for z in text.split("\n"):
        anfang.append(anfang[-1] + len(z) + 1)
    try:
        return tuple((*(min(anfang[e[k]["row"] - 1] + e[k]["column"] - 1, len(text)) for k in ("location", "end_location")),
                      e["content"]) for e in fix["edits"])
    except (KeyError, IndexError, TypeError):
        return ()


def _ruff_one(exe: str, root: Path, rel: str, text: str, own: bool) -> list[Issue] | None:
    cmd = [exe, "check", "--output-format", "json", "--no-cache", "--exit-zero", "--stdin-filename", rel]
    if not own:
        cmd += ["--isolated", "--select", RUFF_BUGS]
    out = _run(cmd + ["-"], root, stdin=text)
    if out is None:
        return None
    try:
        data = json.loads(out[out.index("["):out.rindex("]") + 1])
    except ValueError:
        return None
    return [Issue("ruff", rel, int((d.get("location") or {}).get("row") or 0), d.get("code") or "",
                  " ".join(str(d.get("message") or "").split()), _ruff_fix(d, text)) for d in data]


def lint_ruff(root: Path, changes: dict, trust_project: bool = False) -> tuple[str, list[Issue]] | None:
    files = [r for r in changes if r.endswith(".py") and changes[r][1] is not None]
    exe = _exe(root, "ruff", trust_project) if files else None
    if not exe:
        return None
    own = _ruff_config(root)
    new: list[Issue] = []
    for rel in files:
        old, text = changes[rel]
        after = _ruff_one(exe, root, rel, text, own)
        if after is None:
            return None
        before = _ruff_one(exe, root, rel, old, own) or [] if old is not None else []
        new += _new_only(after, before)
    return "ruff", new


_HINWEIS_MYPY = ("mypy lief nicht mit: Die Einstellungen dieses Projekts laden eigene Erweiterungen, also Code aus dem Projekt. "
                 "Erlauben: den Befehl „mypy .“ einmal mit „Immer erlauben“ bestätigen – oder „Alles ohne Nachfrage“.")
_HINWEIS_CARGO = ("cargo check lief nicht von selbst mit: Dabei wird Code aus dem Projekt ausgeführt (build.rs, Makros). "
                  "Erlauben: den Befehl „cargo check“ einmal mit „Immer erlauben“ bestätigen – oder „Alles ohne Nachfrage“.")
_MYPY_RE = re.compile(r"^(.+?\.pyi?):(\d+):(?:\d+:)? error: (.*?)(?:\s+\[([\w-]+)\])?$")


def _mypy_config(root: Path) -> bool:
    if (root / "mypy.ini").is_file() or (root / ".mypy.ini").is_file():
        return True
    for f, key in (("pyproject.toml", "[tool.mypy"), ("setup.cfg", "[mypy")):
        try:
            if key in (root / f).read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            pass
    return False


# Diese Erweiterungen sind Teil installierter Pakete und führen keinen Code des Projekts aus (das Django-Plugin z. B. schon)
_MYPY_PLUGINS_OK = {"pydantic.mypy", "pydantic.v1.mypy", "numpy.typing.mypy_plugin"}
_MYPY_TEXT = {"python_version", "platform", "follow_imports", "enable_error_code", "disable_error_code", "always_true",
              "always_false", "untyped_calls_exclude", "mypy_path"}
_MYPY_NIE = {"plugins", "python_executable", "custom_typeshed_dir", "custom_typing_module", "cache_dir", "pdb", "files",
             "modules", "packages", "junit_xml", "raise_exceptions", "quickstart_file"}


def _mypy_abschnitte(root: Path) -> dict[str, dict[str, str]]:
    """mypy-Einstellungen des Projekts als Text: {"mypy": {…}, "mypy-paket.*": {…}} – aus der Datei, die mypy nähme."""
    import configparser
    try:
        import tomllib
    except ImportError:                    # Python 3.10
        tomllib = None

    def text(v) -> str:
        return ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)
    for name in ("mypy.ini", ".mypy.ini", "pyproject.toml", "setup.cfg"):
        try:
            roh = (root / name).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        out: dict[str, dict[str, str]] = {}
        if name.endswith(".toml"):
            if tomllib is None:
                continue
            try:
                m = tomllib.loads(roh).get("tool", {}).get("mypy")
            except (ValueError, AttributeError):
                continue
            if not isinstance(m, dict):
                continue
            out["mypy"] = {k: text(v) for k, v in m.items() if k != "overrides"}
            for o in m.get("overrides") if isinstance(m.get("overrides"), list) else []:
                mods = o.get("module") if isinstance(o, dict) else None
                for mod in mods if isinstance(mods, list) else [mods] if mods else []:
                    out.setdefault(f"mypy-{mod}", {}).update({k: text(v) for k, v in o.items() if k != "module"})
        else:
            cp = configparser.RawConfigParser(strict=False)
            try:
                cp.read_string(roh)
            except configparser.Error:
                continue
            out = {s: dict(cp.items(s)) for s in cp.sections() if s == "mypy" or s.startswith("mypy-")}
        if out:
            return out
    return {}


def _mypy_ohne_erweiterungen(root: Path) -> str | None:
    """Einstellungen des Projekts ohne alles, was Programme lädt, startet oder anderswo Dateien schreibt. None, wenn das
    Projekt eigene Erweiterungen braucht: ohne sie meldet mypy dort Fehler, die keine sind."""
    zeilen = []
    for name, werte in _mypy_abschnitte(root).items():
        if not re.fullmatch(r"mypy(-[\w.*,\- ]+)?", name):
            continue
        plugins = [x for x in re.split(r"[,\s]+", werte.get("plugins") or "") if x]
        if set(plugins) - _MYPY_PLUGINS_OK:
            return None
        zeilen.append(f"[{name}]")
        if plugins:
            zeilen.append("plugins = " + ", ".join(plugins))
        for k, v in werte.items():
            if not re.fullmatch(r"\w+", k) or k in _MYPY_NIE or k.endswith("_report"):
                continue
            if k in _MYPY_TEXT:
                teile = [x for x in re.split(r"[,\s]+", v) if x]
                if k == "mypy_path":            # nur Ordner innerhalb des Projekts
                    teile = [x.removeprefix("$MYPY_CONFIG_FILE_DIR/") for x in re.split(r"[,:;\s]+", v)]
                    teile = [x for x in teile if x and not re.search(r"^[/\\~]|\$|\.\.", x)]
                if teile:
                    zeilen.append(f"{k} = {', '.join(teile)}")
            elif v.strip().lower() in ("true", "false", "yes", "no", "on", "off", "1", "0"):
                zeilen.append(f"{k} = {v.strip()}")
    return "\n".join(zeilen or ["[mypy]"]) + "\n"


def lint_mypy(root: Path, changes: dict, lines: dict, trust_project: bool = False,
              hinweise: list[str] | None = None) -> tuple[str, list[Issue]] | None:
    files = [r for r in changes if r.endswith(".py") and changes[r][1] is not None]
    exe = _exe(root, "mypy", trust_project) if files and _mypy_config(root) else None
    if not exe:
        return None
    cmd = [exe, "--no-error-summary", "--no-color-output", "--hide-error-context"]
    if trust_project:
        out = _run(cmd + files, root)
    else:
        cfg = _mypy_ohne_erweiterungen(root)
        if cfg is None:
            if hinweise is not None:
                hinweise.append(sprache.t(_HINWEIS_MYPY))
            return None
        with tempfile.TemporaryDirectory(prefix="aica-lint-") as td:
            (Path(td) / "mypy.ini").write_text(cfg, encoding="utf-8")
            out = _run(cmd + ["--config-file", str(Path(td) / "mypy.ini"), "--"] + files, root)
    if out is None:
        return None
    issues = []
    for ln in out.splitlines():
        m = _MYPY_RE.match(ln.strip())
        if m:
            issues.append(Issue("mypy", _rel(root, m.group(1)), int(m.group(2)), m.group(4) or "", m.group(3)))
    return "mypy", [i for i in issues if _in_changes(i, lines)]


# ---------------------------------------------------------------- JavaScript / TypeScript
_JS_EXT = (".js", ".mjs", ".cjs")
_NODE_LOC_RE = re.compile(r":(\d+)\s*$")
_NODE_ERR_RE = re.compile(r"^(\w*Error): (.*)$")


def _node_check(exe: str, path: Path, rel: str) -> list[Issue] | None:
    out = _run([exe, "--check", str(path)], path.parent)
    if out is None:
        return None
    lines = out.splitlines()
    err = next((m for m in (_NODE_ERR_RE.match(l.strip()) for l in lines) if m), None)
    if not err:
        return []
    loc = next((m for m in (_NODE_LOC_RE.search(l) for l in lines if str(path.name) in l) if m), None)
    return [Issue("node", rel, int(loc.group(1)) if loc else 0, err.group(1), err.group(2))]


def lint_node(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    files = [r for r in changes if r.endswith(_JS_EXT) and changes[r][1] is not None]
    exe = shutil.which("node") if files else None
    if not exe:
        return None
    new: list[Issue] = []
    with tempfile.TemporaryDirectory(prefix="aica-lint-") as td:
        for rel in files:
            old, _text = changes[rel]
            after = _node_check(exe, root / rel, rel)
            if after is None:
                return None
            before: list[Issue] = []
            if old is not None:
                tmp = Path(td) / Path(rel).name
                tmp.write_text(old, encoding="utf-8")
                before = _node_check(exe, tmp, rel) or []
            new += _new_only(after, before)
    return "node --check", new


_PHP_LINT_RE = re.compile(r"(?:PHP )?(Parse error|Fatal error):\s*(.*?) in .*? on line (\d+)")


def _php_check(exe: str, text: str, rel: str) -> list[Issue] | None:
    out = _run([exe, "-n", "-l", "-d", "display_errors=1"], Path(tempfile.gettempdir()), stdin=text)
    if out is None:
        return None
    found = []
    for m in _PHP_LINT_RE.finditer(out):
        found.append(Issue("php -l", rel, int(m.group(3)), "", f"{m.group(1)}: {' '.join(m.group(2).split())}"))
    return found


def lint_zeilenenden(changes: dict) -> tuple[str, list[Issue]] | None:
    """Skripte, die „\\r\\n“ im Textmodus noch einmal umwandeln, hinterlassen „\\r\\r\\n“: Editoren zeigen dann nach jeder
    Zeile eine leere. Tests merken das nicht (gesehen 23.12.2026: main.js mit 1.057 solchen Zeilen)."""
    neu = [Issue("Zeilenenden", rel, new[:new.index("\r\r\n")].count("\n") + 1, "",
                 f"{new.count(chr(13) * 2 + chr(10))} lines end with \\r\\r\\n (a script converted the line endings twice). "
                 "Repair the file in binary mode: replace b'\\r\\r\\n' with b'\\r\\n'.")
           for rel, (old, new) in changes.items() if new and "\r\r\n" in new and "\r\r\n" not in (old or "")]
    return ("Zeilenenden", neu) if neu else None


def lint_iobroker(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    """ioBroker-Adapter: Versionen, News, Sprachen und Changelog passen noch zusammen?"""
    from . import iobroker
    if not any(iobroker.betrifft(rel) for rel in changes) or not iobroker.ist_adapter(root):
        return None

    def stand(i: int) -> list[Issue]:
        def lies(rel: str) -> str | None:
            text = changes[rel][i] if rel in changes else iobroker._lies(root, rel)
            return text.replace("\r\n", "\n").removeprefix("\ufeff") if text is not None else None
        return [Issue("ioBroker", rel, zeile, "", text) for rel, zeile, text in iobroker.befunde(root, lies)]
    return "ioBroker", _new_only(stand(1), stand(0))


def lint_php(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    """Syntaxprüfung jeder geänderten PHP-Datei mit `php -l` (Sprint 9, C3)."""
    files = [r for r in changes if r.lower().endswith(".php") and changes[r][1] is not None]
    exe = shutil.which("php") if files else None
    if not exe:
        return None
    new: list[Issue] = []
    for rel in files:
        old, text = changes[rel]
        after = _php_check(exe, text, rel)
        if after is None:
            return None
        before = _php_check(exe, old, rel) or [] if old is not None else []
        new += _new_only(after, before)
    return "php -l", new


_CS_ERR = re.compile(r"^(.+?)\((\d+),\d+\): error (CS\d+): (.*?)(?:\s+\[[^\]]*\])?\s*$", re.MULTILINE)
# Fehler in anderen Dateien, die typisch von einer geänderten Schnittstelle kommen (entfernt, umbenannt, Parameter)
_CS_API = {"CS0103", "CS0117", "CS1061", "CS0246", "CS0234", "CS1501", "CS7036", "CS1503", "CS0122", "CS0619"}


def lint_dotnet(root: Path, changes: dict, trust_project: bool = False) -> tuple[str, list[Issue]] | None:
    """C#: Übersetzungsfehler aus `dotnet build` (Sprint 9, C3). Nur im Modus „Alles automatisch“ – ein Build führt
    Schritte aus der Projektdatei aus."""
    from .selbsttest import _cs_project
    files = [r for r in changes if r.lower().endswith(".cs") and changes[r][1] is not None and not _is_selftest(r)]
    exe = shutil.which("dotnet") if files and trust_project else None
    if not exe:
        return None
    projects = []
    for rel in files:
        proj = _cs_project(root, rel)
        if proj and proj not in projects:
            projects.append(proj)
    if not projects:
        return None
    issues, seen = [], set()
    for proj in projects[:2]:
        out = _run([exe, "build", str(proj), "-nologo", "-v", "q", "-clp:NoSummary"], proj.parent, timeout=240)
        if out is None:
            return None
        for m in _CS_ERR.finditer(out):
            rel = _rel(root, m.group(1))
            if not os.path.isabs(m.group(1)):
                rel = _rel(root, str(proj.parent / m.group(1)))
            key = (rel, m.group(2), m.group(3))
            if key in seen:
                continue
            seen.add(key)
            if rel in changes or m.group(3) in _CS_API:
                issues.append(Issue("dotnet build", rel, int(m.group(2)), m.group(3), " ".join(m.group(4).split())))
    return "dotnet build", issues


def lint_sql(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    """SQL-Syntax im erkannten Dialekt (sqlglot) bzw. SQLScript-Prüfung für HANA, auch in AMDP-Methoden
    von ABAP-Klassen (Sprint 10, D2).
    Nur neue Fehler – der Parser kennt nicht jede Besonderheit, alter Code soll keinen Alarm auslösen."""
    from . import sqldialekt, sqlscript
    files = [r for r in changes if changes[r][1] is not None and not _is_selftest(r)
             and (sqldialekt.is_sql_file(r) or r.lower().endswith(".abap") and sqlscript.ist_amdp(changes[r][1]))]
    if not files:
        return None
    proj = None
    names, new = [], []
    for rel in files:
        old, text = changes[rel]
        d = "hana" if rel.lower().endswith(".abap") else sqldialekt.detect(text, rel)
        if d is None:
            if proj is None:
                proj = sqldialekt.project_dialect(root, list(_sources(root, (".sql",) + sqldialekt.HANA_EXT, 80))
                                                  + [r for r in os.listdir(root) if r.endswith((".db", ".sqlite"))]) \
                    or ""
            d = proj or None
        res = sqldialekt.check(text, d)
        if res is None:
            continue
        tool, errs = res
        if tool not in names:
            names.append(tool)
        after = [Issue(tool, rel, ln, "", msg) for ln, msg in errs]
        before = []
        if old is not None and after:
            b = sqldialekt.check(old, d)
            before = [Issue(tool, rel, ln, "", msg) for ln, msg in (b[1] if b else [])]
        new += _new_only(after, before)
    return (", ".join(names), new) if names else None


def vorher_schon(root: Path, changes: dict) -> list[Issue]:
    """Fehler in geänderten SQLScript-Dateien, die schon vor dem Auftrag da waren und noch da sind.

    `check` nennt nur neue Fehler. Sollte das Modell eine kaputte Prozedur reparieren, hieß es darum „keine neuen Probleme“,
    obwohl ISNULL() noch darin stand (27.12.2026). Nur für die eigene SQLScript-Prüfung, sie meldet selten zu Unrecht."""
    from . import sqldialekt, sqlscript
    out = []
    for rel, (old, new) in changes.items():
        if old is None or new is None or _is_selftest(rel):
            continue
        if rel.lower().endswith(".abap"):
            if not sqlscript.ist_amdp(new):
                continue
        elif not sqldialekt.is_sql_file(rel) or sqldialekt.detect(new, rel) != "hana":
            continue
        res = sqldialekt.check(new, "hana")
        out += [Issue(res[0], rel, ln, "", msg) for ln, msg in res[1]] if res else []
    return out[:MAX_ISSUES]


_ABAP_CONFIG = {
    "global": {"files": "/src/**/*.*", "skipGeneratedGatewayClasses": True, "skipGeneratedPersistentClasses": True},
    # Unbekannte Z-Objekte stehen meist nur im SAP-System, nicht im Ordner – nur lokale Namen gelten als Fehler
    "syntax": {"version": "v757", "errorNamespace": "^(LCL_|LIF_|LTCL_|LTH_)"},
    "rules": {"parser_error": True, "check_syntax": True},
}
_ABAP_KIND = [(re.compile(r"^\s*class\s+(\w+)\s+definition\b(?![^.]*\b(?:local\s+friends|deferred|load)\b)", re.I | re.M),
               "clas"),
              (re.compile(r"^\s*interface\s+(\w+)\s*(?:public)?\s*\.", re.I | re.M), "intf"),
              (re.compile(r"^\s*(?:report|program)\s+(\w+)", re.I | re.M), "prog"),
              (re.compile(r"^\s*function-pool\s+(\w+)", re.I | re.M), "fugr")]


def _abap_name(rel: str, text: str) -> str:
    """Dateiname im abapGit-Format, wie abaplint ihn erwartet (zcl_x.clas.abap, zreport.prog.abap …)."""
    base = os.path.basename(rel).lower()
    if re.search(r"\.(clas|prog|intf|fugr|ddls|tabl|dtel|doma|ttyp|enho|xslt|ssst)(\.[\w.]+)?\.abap$", base):
        return base
    for rx, kind in _ABAP_KIND:
        m = rx.search(text or "")
        if m:
            return f"{m.group(1).lower().replace('/', '#')}.{kind}.abap"
    return re.sub(r"\W", "_", base.rsplit(".", 1)[0]) + ".prog.abap"


_STR = r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\]|\\.)*\""
_COMMENT_RE = {
    "php": re.compile(_STR + r"|(/\*.*?\*/|//[^\n]*|#(?!\[)[^\n]*)", re.S),
    "cs": re.compile(_STR + r"|(/\*.*?\*/|//[^\n]*)", re.S),
}


def _strip_comments(lang: str, text: str) -> str:
    """Kommentare entfernen; Zeichenketten bleiben stehen (ein „//“ in einer URL ist kein Kommentar),
    Zeilenumbrüche auch."""
    rx = _COMMENT_RE.get(lang)
    if not rx:
        return text
    return rx.sub(lambda m: "\n" * m.group(1).count("\n") if m.group(1) is not None else m.group(0), text)


def lint_abap_files(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    """abapGit-Dateinamen prüfen (ohne Werkzeug): zcl_x.clas.abap muss die globale Klasse zcl_x enthalten.
    Häufiger Fehler: lokale Testklassen in einer neuen Datei zcl_x_test.clas.abap statt zcl_x.clas.testclasses.abap."""
    issues = []
    ran = False
    for rel, (old, new) in changes.items():
        base = os.path.basename(rel).lower()
        m = re.fullmatch(r"([\w#]+)\.(clas|intf)\.abap", base)
        if not m or new is None:
            continue
        ran = True
        name = m.group(1).replace("#", "/")
        kind = "CLASS" if m.group(2) == "clas" else "INTERFACE"
        if re.search(rf"^\s*{kind}\s+{re.escape(name)}\s+(DEFINITION\b|PUBLIC\b)", new, re.I | re.M):
            continue
        hint = ""
        if kind == "CLASS" and re.search(r"\bFOR\s+TESTING\b", new, re.I):
            main = re.sub(r"_?tests?$", "", m.group(1))
            hint = (f" Local test classes (FOR TESTING) belong in {main}.clas.testclasses.abap, next to "
                    f"{main}.clas.abap – move them there and delete {base}.")
        issues.append(Issue(sprache.t("ABAP-Dateien"), rel, 1, "",
                            f"The file name {base} means the global {kind.lower()} {name.upper()}, but the file "
                            f"has no `{kind} {name} DEFINITION PUBLIC`." + hint))
    return (sprache.t("ABAP-Dateien"), issues) if ran else None


def lint_abap(root: Path, changes: dict, trust_project: bool = False) -> tuple[str, list[Issue]] | None:
    """ABAP mit abaplint prüfen (offline, Sprint 10, D3): Syntaxfehler und unbekannte lokale Namen."""
    files = [r for r in changes if r.lower().endswith(".abap") and changes[r][1] is not None]
    exe = _exe(root, "abaplint", trust_project) if files else None
    if not exe:
        return None

    def run(texts: dict[str, str]) -> list[Issue] | None:
        with tempfile.TemporaryDirectory(prefix="aica-abap-") as td:
            src = Path(td) / "src"
            src.mkdir()
            back = {}
            for rel, text in texts.items():
                name = _abap_name(rel, text)
                if name in back:
                    continue
                (src / name).write_text(text, encoding="utf-8")
                back[name] = rel
            (Path(td) / "abaplint.json").write_text(json.dumps(_ABAP_CONFIG), encoding="utf-8")
            out = _run([exe, "abaplint.json", "-f", "json"], Path(td), timeout=120)
        if out is None or "[" not in out:
            return None
        try:
            data = json.loads(out[out.index("["):out.rindex("]") + 1])
        except ValueError:
            return None
        found = []
        for d in data:
            rel = back.get(os.path.basename(str(d.get("file") or "")))
            if rel in files:
                found.append(Issue("abaplint", rel, int((d.get("start") or {}).get("row") or 1), str(d.get("key") or ""),
                                   " ".join(str(d.get("description") or "").split())))
        return found

    # Andere ABAP-Dateien des Projekts mitgeben, damit Verweise zwischen ihnen bekannt sind
    others = {r: t for r, t in _sources(root, (".abap",), 300).items() if r not in changes}
    after = run({**others, **{r: changes[r][1] for r in files}})
    if after is None:
        return None
    before: list[Issue] = []
    if after:
        olds = {r: changes[r][0] for r in files if changes[r][0] is not None}
        if olds:
            before = run({**others, **olds}) or []
    return "abaplint", _new_only(after, before)


_TSC_RE = re.compile(r"^(.+?)\((\d+),\d+\): error (TS\d+): (.*)$")


_TSC_JS = (".js", ".mjs", ".cjs", ".jsx")


def _tsc_projekt(root: Path, changes: dict) -> str | None:
    """Einstellungsdatei, mit der tsc die geänderten Dateien prüft. JavaScript nur, wenn das Projekt es selbst so prüft:
    mit einem npm-Skript („tsc --noEmit -p tsconfig.check.json“) oder „checkJs“. Gesehen 23.12.2026: Ein Umbau brachte
    einen neuen Typfehler in main.js, und niemand bemerkte ihn."""
    if any(r.endswith((".ts", ".tsx", ".mts", ".cts")) for r in changes) and (root / "tsconfig.json").is_file():
        return "."
    if not any(r.endswith(_TSC_JS) for r in changes):
        return None

    def lies(name: str) -> str:
        try:
            return (root / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    try:
        skripte = json.loads(lies("package.json") or "{}").get("scripts") or {}
        befehle = [str(v) for v in skripte.values()] if isinstance(skripte, dict) else []
    except (ValueError, AttributeError):
        befehle = []
    for b in befehle:
        m = re.search(r"(?:^|[\s&|;/\\])tsc\b[^&|;]*?\s(?:-p|--project)[\s=]+[\"']?([\w.-]+(?:/[\w.-]+)*\.json)\b", b)
        if m and ".." not in m.group(1).split("/") and (root / m.group(1)).is_file():
            return m.group(1)
    return "." if re.search(r'"checkJs"\s*:\s*true', lies("tsconfig.json")) else None


def lint_tsc(root: Path, changes: dict, lines: dict, trust_project: bool = False) -> tuple[str, list[Issue]] | None:
    projekt = _tsc_projekt(root, changes)
    exe = _exe(root, "tsc", trust_project) if projekt else None
    if not exe:
        return None
    # Trotz --noEmit schreibt tsc Zwischenstand und Messdaten dorthin, wo tsconfig.json es will – auch außerhalb
    nur_lesen = [] if trust_project else ["--incremental", "false", "--composite", "false", "--tsBuildInfoFile", "null",
                                          "--generateTrace", "null"]
    out = _run([exe, "--noEmit", "--pretty", "false", "-p", projekt, *nur_lesen], root, timeout=TIMEOUT * 2)
    if out is None:
        return None
    issues = [Issue("tsc", _rel(root, m.group(1)), int(m.group(2)), m.group(3), m.group(4))
              for m in (_TSC_RE.match(l.strip()) for l in out.splitlines()) if m]
    return "tsc", [i for i in issues if _in_changes(i, lines)]


_ESLINT_CONF = ("eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts", ".eslintrc",
                ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json", ".eslintrc.yml", ".eslintrc.yaml")


_ZEILENENDE_RE = re.compile(r"^(?:Delete|Insert) `(?:␍|\\r)+`$")


def _altes_zeilenende(issue: Issue, changes: dict) -> bool:
    """Bemängelt wird nur das Zeilenende, und die Datei hatte es schon vorher (Git legt sie unter Windows oft mit
    CRLF ab). Gesehen 22.12.2026: Das Modell stellte daraufhin alle 3.418 Zeilen einer Datei um."""
    if issue.code != "linebreak-style" and not _ZEILENENDE_RE.match(issue.msg):
        return False
    old, new = changes.get(issue.path) or (None, None)
    return bool(old and new) and ("\r\n" in old) == ("\r\n" in new)


def _eslint_fix(m: dict, text: str) -> tuple[tuple[int, int, str], ...]:
    """Korrektur einer eslint-Meldung. eslint zählt UTF-16-Einheiten; mit Zeichen außerhalb davon wird nichts übernommen."""
    fix = m.get("fix")
    try:
        if not fix or text.startswith("\ufeff") or any(ord(c) > 0xFFFF for c in text):
            return ()
        a, b = fix["range"]
        return ((int(a), int(b), str(fix["text"])),)
    except (KeyError, TypeError, ValueError):
        return ()


def lint_eslint(root: Path, changes: dict, lines: dict, trust_project: bool = False) -> tuple[str, list[Issue]] | None:
    files = [r for r in changes if r.endswith(_JS_EXT + (".ts", ".tsx", ".jsx")) and changes[r][1] is not None]
    if not trust_project or not files or not any((root / c).is_file() for c in _ESLINT_CONF):
        return None      # eslint gibt es nur im Projekt – ohne Vertrauen in das Projekt nicht starten
    exe = str(root / "node_modules" / ".bin" / ("eslint.cmd" if os.name == "nt" else "eslint"))
    if not Path(exe).is_file():
        return None      # nur das Projekt-eigene eslint: ein fremdes passt selten zur Konfiguration
    out = _run([exe, "--format", "json"] + files, root, timeout=TIMEOUT * 2)
    if out is None:
        return None
    try:
        data = json.loads(out[out.index("["):out.rindex("]") + 1])
    except ValueError:
        return None
    issues = [Issue("eslint", rel := _rel(root, f.get("filePath") or ""), int(m.get("line") or 0), m.get("ruleId") or "",
                    " ".join(str(m.get("message") or "").split()), _eslint_fix(m, (changes.get(rel) or ("", ""))[1] or ""))
              for f in data for m in f.get("messages") or [] if m.get("severity") == 2]
    return "eslint", [i for i in issues if _in_changes(i, lines) and not _altes_zeilenende(i, changes)]


def lint_ui5(root: Path, changes: dict, lines: dict, trust_project: bool = False) -> tuple[str, list[Issue]] | None:
    """UI5-Linter von SAP: veraltete Aufrufe und globale Zugriffe. Nur wenn das Projekt ihn selbst mitbringt: Er installiert
    @sapui5/types mit, und dessen Lizenz (SAP Developer License) soll die App niemandem ungefragt auf den PC holen."""
    from . import ui5
    files = [r for r in changes if r.lower().endswith(ui5.ENDUNGEN) and changes[r][1] is not None]
    exe = root / "node_modules" / ".bin" / ("ui5lint.cmd" if os.name == "nt" else "ui5lint")
    if not trust_project or not files or not exe.is_file():
        return None
    out = _run([str(exe), "--format", "json", *files], root, timeout=TIMEOUT * 2)
    if out is None:
        return None
    try:
        data = json.loads(out[out.index("["):out.rindex("]") + 1])
    except ValueError:
        return None
    issues = [Issue("ui5lint", _rel(root, f.get("filePath") or ""), int(m.get("line") or 0), m.get("ruleId") or "",
                    " ".join(str(m.get("message") or "").split()))
              for f in data for m in f.get("messages") or [] if m.get("severity") == 2]
    return "ui5lint", [i for i in issues if _in_changes(i, lines)]


# ---------------------------------------------------------------- Go / Rust
_GO_RE = re.compile(r"^(?:vet: )?(?:\./)?(.+?\.go):(\d+)(?::\d+)?: (.*)$")


def lint_go(root: Path, changes: dict, lines: dict) -> tuple[str, list[Issue]] | None:
    if not any(r.endswith(".go") for r in changes) or not (root / "go.mod").is_file():
        return None
    exe = shutil.which("go")
    if not exe:
        return None
    out = _run([exe, "vet", "./..."], root, timeout=TIMEOUT * 2)
    if out is None:
        return None
    issues = [Issue("go vet", _rel(root, m.group(1)), int(m.group(2)), "", m.group(3))
              for m in (_GO_RE.match(l.strip()) for l in out.splitlines()) if m]
    return "go vet", [i for i in issues if _in_changes(i, lines)]


_CARGO_RE = re.compile(r"^(.+?\.rs):(\d+):\d+: error(?:\[(\w+)\])?: (.*)$")


def lint_cargo(root: Path, changes: dict, lines: dict, trust_project: bool = False,
               hinweise: list[str] | None = None) -> tuple[str, list[Issue]] | None:
    """Nur mit Vertrauen: cargo führt build.rs, Makros und Programme aus .cargo/config.toml aus."""
    if not any(r.endswith(".rs") for r in changes) or not (root / "Cargo.toml").is_file():
        return None
    exe = shutil.which("cargo")
    if not exe:
        return None
    if not trust_project:
        if hinweise is not None:
            hinweise.append(sprache.t(_HINWEIS_CARGO))
        return None
    out = _run([exe, "check", "--message-format", "short", "--quiet"], root, timeout=TIMEOUT * 3)
    if out is None:
        return None
    issues = [Issue("cargo check", _rel(root, m.group(1)), int(m.group(2)), m.group(3) or "", m.group(4))
              for m in (_CARGO_RE.match(l.strip()) for l in out.splitlines()) if m]
    return "cargo check", [i for i in issues if _in_changes(i, lines)]


# ---------------------------------------------------------------- Aufrufe (eingebaut, ohne Installation)
_SKIP_DIRS = {".git", ".hg", ".svn", "venv", ".venv", "env", "node_modules", "__pycache__", "site-packages", "build",
              "dist", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
MAX_PY_FILES = 2000


def _is_selftest(rel: str) -> bool:
    return os.path.basename(rel.replace("\\", "/")).startswith("_selbsttest")


def _sources(root: Path, exts: tuple[str, ...], limit: int = MAX_PY_FILES) -> dict[str, str]:
    """Quelltexte mit diesen Endungen (ohne Abhängigkeiten, Build-Ordner und Selbsttest)."""
    out: dict[str, str] = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and d not in ("bin", "obj", "vendor")
                   and not d.startswith(".")]
        for f in files:
            if not f.lower().endswith(exts) or _is_selftest(f):
                continue
            p = Path(dirpath) / f
            try:
                if p.stat().st_size > 500_000:
                    continue
                out[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if len(out) >= limit:
                return out
    return out


_PHP_FUNC = re.compile(r"^[ \t]*((?:(?:public|protected|private|static|final|abstract)\s+)*)function\s+&?(\w+)",
                       re.MULTILINE | re.IGNORECASE)
_PHP_TYPE = re.compile(r"^[ \t]*(?:(?:abstract|final|readonly)\s+)*(?:class|interface|trait|enum)\s+(\w+)",
                       re.MULTILINE | re.IGNORECASE)
_CS_TYPE = re.compile(r"^[ \t]*public\s+(?:(?:static|sealed|abstract|partial|readonly)\s+)*"
                      r"(?:class|interface|struct|record|enum)\s+(\w+)", re.MULTILINE)
_CS_MEMBER = re.compile(r"^[ \t]*public\s+(?:(?:static|virtual|override|async|abstract|sealed|new|extern|unsafe)\s+)*"
                        r"[\w<>\[\],.?]+(?:\s*<[^>]*>)?\s+(\w+)\s*(?:\(|\{|=>)", re.MULTILINE)


def public_names(lang: str, text: str) -> set[str]:
    """Von außen nutzbare Namen einer PHP- oder C#-Datei (Funktionen, öffentliche Methoden, Klassen)."""
    text = re.sub(r"/\*.*?\*/", " ", text or "", flags=re.S)
    text = re.sub(r"(?m)//.*$", "", text)
    if lang == "php":
        names = {m.group(2) for m in _PHP_FUNC.finditer(text)
                 if not re.search(r"private|protected", m.group(1), re.I) and not m.group(2).startswith("__")}
        return names | set(_PHP_TYPE.findall(text))
    if lang == "cs":
        return set(_CS_TYPE.findall(text)) | {n for n in _CS_MEMBER.findall(text)
                                              if n not in ("get", "set", "operator", "implicit", "explicit")}
    return set()


def _py_sources(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if not f.endswith(".py"):
                continue
            p = Path(dirpath) / f
            try:
                if p.stat().st_size > 500_000:
                    continue
                out[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if len(out) >= MAX_PY_FILES:
                return out
    return out


def _module_names(rels) -> dict[str, str]:
    """Modulname → Datei. Neben dem vollen Pfad (a.b.c) auch kurze Namen (b.c, c), wenn sie eindeutig sind –
    Skripte im selben Ordner importieren sich meist nur mit dem Dateinamen."""
    full: dict[str, str] = {}
    for rel in rels:
        parts = rel[:-3].split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            full[".".join(parts)] = rel
    out = dict(full)
    short: dict[str, list[str]] = {}
    for name, rel in full.items():
        p = name.split(".")
        for i in range(1, len(p)):
            short.setdefault(".".join(p[i:]), []).append(rel)
    for name, rels_ in short.items():
        if name not in out and len(rels_) == 1:
            out[name] = rels_[0]
    return out


def lint_calls(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    """Falsche Aufrufe eigener Funktionen (Anzahl/Namen der Argumente) und vergessene Untermodule
    (tk.filedialog ohne Import) – in geänderten Dateien und in Dateien, die geänderte Module benutzen."""
    from . import pycheck
    changed_py = [r for r in changes if r.endswith(".py")]
    if not changed_py:
        return None
    now = _py_sources(root)
    before = dict(now)
    for rel in changed_py:
        old, new = changes[rel]
        if new is not None:
            now[rel] = new
        else:
            now.pop(rel, None)
        if old is None:
            before.pop(rel, None)
        else:
            before[rel] = old
    sig_cache: dict[str, dict] = {}

    def table(srcs: dict[str, str]) -> dict[str, dict]:
        mods = {}
        for name, rel in _module_names(srcs).items():
            src = srcs[rel]
            if src not in sig_cache:
                sig_cache[src] = pycheck.module_signatures(src)
            mods[name] = sig_cache[src]
        return mods

    stems = {Path(r).stem for r in changed_py} - {"__init__"}
    relevant = [r for r in now if r in changes or any(s in now[r] for s in stems)]
    t_now, t_before = table(now), table(before)
    new: list[Issue] = []
    for rel in relevant:
        after = [Issue(sprache.t("Aufrufe"), rel, ln, "", msg) for ln, msg in pycheck.call_problems(now[rel], t_now)]
        old = [Issue(sprache.t("Aufrufe"), rel, ln, "", msg) for ln, msg in pycheck.call_problems(before[rel], t_before)] \
            if rel in before else []
        new += _new_only(after, old)
        if rel in changes:
            # Neu undefinierte Namen (vergessener Import): fällt sonst erst beim Ausführen als NameError auf –
            # und ein Selbsttest zeigt dann oft nur „Regel nicht erfüllt“ ohne den Grund
            for name, ln in pycheck.new_undefined_names(before.get(rel), now[rel]).items():
                new.append(Issue(sprache.t("Aufrufe"), rel, ln, "",
                                 f"name '{name}' is not defined (NameError when this line runs) – missing import?"))
    return sprache.t("Aufrufe"), new


# ---------------------------------------------------------------- Einstieg
# ---------------------------------------------------------------- Schnittstelle (eingebaut)
_CJS_OBJ_RE = re.compile(r"^[ \t]*module\.exports\s*=\s*\{((?:(?!\n[ \t]*module\.exports)[^}])*)\}", re.M)
_CJS_ONE_RE = re.compile(r"^[ \t]*module\.exports\s*=\s*(?!\{)([A-Za-z_$][\w$]*)[ \t]*;?[ \t\r]*$", re.M)
_CJS_PROP_RE = re.compile(r"^[ \t]*(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=", re.M)
_ESM_DECL_RE = re.compile(r"^[ \t]*export\s+(default\s+)?(?:async\s+)?(?:class|function\*?|const|let|var)\s+([A-Za-z_$][\w$]*)", re.M)
_ESM_LIST_RE = re.compile(r"^[ \t]*export\s*\{((?:(?!\n[ \t]*export\b)[^}])*)\}", re.M)
_ESM_DEFAULT_RE = re.compile(r"^[ \t]*export\s+default\b", re.M)


def js_exports(text: str) -> tuple[set[str], str | None, int]:
    """Exportierte Namen einer JS-Datei, die Art des Exports (obj/one/esm) und die Zeile der Exportanweisung."""
    names, kind, line = set(), None, 0
    for m in _CJS_OBJ_RE.finditer(text):
        kind, line = "obj", text.count("\n", 0, m.start()) + 1
        for part in m.group(1).split(","):
            key = part.split(":")[0].strip().lstrip("...").strip()
            if re.fullmatch(r"[A-Za-z_$][\w$]*", key or ""):
                names.add(key)
    for m in _CJS_ONE_RE.finditer(text):
        kind, line = "one", text.count("\n", 0, m.start()) + 1
        names.add("=" + m.group(1))
    for m in _CJS_PROP_RE.finditer(text):
        kind = kind or "obj"
        names.add(m.group(1))
    for m in _ESM_DECL_RE.finditer(text):
        kind = "esm"
        names.add("default" if m.group(1) else m.group(2))
    for m in _ESM_LIST_RE.finditer(text):
        kind = "esm"
        for part in m.group(1).split(","):
            bits = part.strip().split(" as ")
            if bits[-1].strip():
                names.add(bits[-1].strip())
    if _ESM_DEFAULT_RE.search(text):
        kind = "esm"
        names.add("default")
    return names, kind, line


def py_public(text: str) -> dict[str, int] | None:
    """Öffentliche Funktionen und Klassen auf oberster Ebene (Name → Zeile); None bei Syntaxfehler."""
    import ast
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    return {n.name: n.lineno for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not n.name.startswith("_")}


def _js_entry(root: Path, rel: str) -> bool:
    """Programmeinstieg statt Bibliothek: `main` in package.json oder ein typischer Startdateiname."""
    stem = os.path.basename(rel).rsplit(".", 1)[0].lower()
    if stem in ("main", "app", "server", "cli", "start"):
        return True
    try:
        pkg = json.loads((Path(root) / "package.json").read_text(encoding="utf-8"))
        main = str(pkg.get("main") or "").lstrip("./")
    except (OSError, ValueError, AttributeError):
        return False
    return bool(main) and main.replace("\\", "/") == rel.replace("\\", "/")


def _js_importers(root: Path, rel: str, changes: dict) -> list[str]:
    """Andere JS/TS-Dateien, die `rel` per require/import laden (Pfad endet auf den Dateinamen, mit oder ohne Endung)."""
    ext = _JS_EXT + (".ts", ".tsx", ".jsx")
    others = {r: t for r, t in _sources(root, ext).items() if r != rel}
    for r, (_o, n) in changes.items():
        if r != rel and n is not None and r.lower().endswith(ext) and not _is_selftest(r):
            others[r] = n
    base = os.path.basename(rel)
    stem = base.rsplit(".", 1)[0]
    names = {base, stem}
    if stem == "index" and os.path.dirname(rel):           # require('./lib') lädt lib/index.js
        names.add(os.path.basename(os.path.dirname(rel)))
    alt = "|".join(re.escape(n) for n in sorted(names))
    pat = re.compile(r"""(?:require\s*\(|from\s|import\s*\(?)\s*['"](?:[^'"]*/)?(?:""" + alt + r""")['"]""")
    return sorted(r for r, t in others.items() if pat.search(t))


def _ohne_saetze(text: str) -> str:
    """Texte wie "mit rabatt" weglassen. Ein Name, der allein in Anführungszeichen steht, bleibt: Er kann ein Aufruf sein."""
    return re.sub(r"""'[^'\n]*'|"[^"\n]*\"""", lambda m: '""' if re.search(r"\s", m[0]) else m[0], text)


def _py_benutzt(text: str, rel: str, name: str) -> bool:
    """Holt diese Datei `name` noch aus der Datei `rel`? Gleichlautende Texte, Kommentare und Namen aus anderen Modulen zählen
    nicht. Gesehen 28.12.2026: Nach einer richtigen Umbenennung hielt der Text "mit rabatt" das Modell vier Runden auf."""
    import ast
    try:
        baum = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return bool(re.search(rf"\b{re.escape(name)}\b", text))
    teile = rel[:-3].split("/")
    paket = teile[-1] == "__init__"
    modul = teile[-2] if paket and len(teile) > 1 else teile[-1]
    module, stern, knoten = {modul}, False, list(ast.walk(baum))
    for n in knoten:
        if isinstance(n, ast.ImportFrom):
            davon = (n.module or "").split(".")[-1] == modul or paket and not n.module
            for a in n.names:
                if davon and a.name == name:
                    return True
                stern = stern or davon and a.name == "*"
                if a.name == modul:
                    module.add(a.asname or a.name)
        elif isinstance(n, ast.Import):
            module |= {a.asname for a in n.names if a.asname and a.name.split(".")[-1] == modul}
    for n in knoten:
        if isinstance(n, ast.Attribute) and n.attr == name and (
                getattr(n.value, "id", None) in module or getattr(n.value, "attr", None) == modul):
            return True
        if stern and isinstance(n, ast.Name) and n.id == name:
            return True
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search(rf"\b{re.escape(modul)}[.:]{re.escape(name)}\b", n.value):
            return True                      # mock.patch("shop.preise.rabatt")
    return False


def _js_umgezogen(changes: dict, rel: str, name: str) -> bool:
    """Bietet eine andere geänderte Datei den Namen neu an?"""
    return any(r != rel and n is not None and r.lower().endswith(_JS_EXT + (".ts", ".tsx", ".jsx")) and not _is_selftest(r)
               and name in js_exports(n)[0] and name not in js_exports(o or "")[0] for r, (o, n) in changes.items())


def _js_holt(text: str, rel: str, name: str) -> bool:
    """`import { name } from "…/rel"` oder das Gleiche mit require oder export."""
    stamm = os.path.basename(rel).rsplit(".", 1)[0]
    if stamm == "index" and os.path.dirname(rel):
        stamm = os.path.basename(os.path.dirname(rel))
    pfad = rf"""['"](?:[^'"\n]*/)?{re.escape(stamm)}(?:\.\w+)?['"]"""
    return any(re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", m[1] or m[2]) for m in re.finditer(
        rf"(?:import|export)\b([^;'\"]*?)\bfrom\s*{pfad}|(?:const|let|var)\s*(\{{[^}}]*\}})\s*=\s*require\s*\(\s*{pfad}", text))


def lint_exports(root: Path, changes: dict) -> tuple[str, list[Issue]] | None:
    """Fallen Namen weg, die eine Datei vorher angeboten hat, oder ändert sich die Form des Exports, bricht jeder
    Aufrufer – auch wenn der Code in der Datei selbst stimmt (gesehen: `module.exports = { Verteiler }` wurde zu
    `module.exports = Verteiler`)."""
    from .agent import is_selftest_name
    issues, ran = [], False
    keep = " Restore it, unless the task explicitly asks for this change."
    for rel, (old, new) in changes.items():
        if old is None or new is None or is_selftest_name(os.path.basename(rel)):
            continue
        low = rel.lower()
        if low.endswith(_JS_EXT + (".ts", ".tsx", ".jsx")):
            ran = True
            o_names, o_kind, _ = js_exports(old)
            n_names, n_kind, n_line = js_exports(new)
            if not o_kind:
                continue
            # Lädt keine andere Datei im Projekt dieses Modul, ist ein Umbau meist gewollt (gesehen: ein ioBroker-
            # Einstiegsskript sollte alte Exporte „wiederherstellen“, die niemand nutzt). Dann: weggefallene Namen
            # nicht melden; einen Formwechsel nur bei Modulen, die kein Programmeinstieg sind (Messaufgabe: eine
            # versteckte Prüfung lud `const { Verteiler } = require(...)`).
            report_names = True
            if not _js_importers(root, rel, changes):
                if _js_entry(root, rel):
                    continue
                report_names = False
            if o_kind == "obj" and n_kind == "one":
                one = next((x[1:] for x in n_names if x.startswith("=")), "?")
                was = ", ".join(sorted(x for x in o_names if not x.startswith("=")))
                issues.append(Issue(sprache.t("Schnittstelle"), rel, n_line or 1, "",
                                    f"export changed: before `module.exports = {{ {was} }}`, now `module.exports = "
                                    f"{one}`. Code that does `const {{ {was} }} = require(...)` breaks." + keep))
                continue
            gone = sorted(x for x in o_names - n_names if not x.startswith("="))
            if o_kind == "one" and n_kind == "obj":
                gone = [x[1:] for x in o_names if x.startswith("=")]
                issues.append(Issue(sprache.t("Schnittstelle"), rel, n_line or 1, "",
                                    f"export changed: before `module.exports = {gone[0]}`, now an object. Code that "
                                    f"does `const {gone[0]} = require(...)` breaks." + keep))
                continue
            if gone and report_names:
                # Nur Namen melden, die eine andere Datei noch benutzt – nach einer Umbenennung im ganzen Projekt
                # (gesehen 18.12.2026: rename_symbol berechneNetto → nettoAusBrutto) ist nichts kaputt
                others = {r: t for r, t in _sources(root, _JS_EXT + (".ts", ".tsx", ".jsx")).items() if r != rel}
                for r, (o2, n2) in changes.items():
                    if r != rel and n2 is not None and r.lower().endswith(_JS_EXT + (".ts", ".tsx", ".jsx")) \
                            and not _is_selftest(r):
                        others[r] = n2
                others = {r: _ohne_saetze(_strip_comments("cs", t)) for r, t in others.items()}    # //- und /* */-Kommentare
                gone = [x for x in gone if any(_js_holt(t, rel, x) if _js_umgezogen(changes, rel, x) else
                                               re.search(r"\b" + re.escape(x) + r"\b", t) for t in others.values())]
            for name in gone if report_names else ():
                issues.append(Issue(sprache.t("Schnittstelle"), rel, n_line or 1, "",
                                    f"`{name}` was exported before and is no longer exported – callers break." + keep))
        elif low.endswith(".py") and not os.path.basename(low).startswith("test"):
            ran = True
            before, after = py_public(old), py_public(new)
            if before is None or after is None:
                continue
            gone = sorted(set(before) - set(after))
            if not gone:
                continue
            # Nur melden, wenn der Name woanders im Projekt noch benutzt wird (sonst: bewusst entfernt/umbenannt)
            # das Selbsttest-Gerüst der App zählt nicht als Nutzer (es hat eigene Hilfen wie wirft/pruefe)
            others = {r: t for r, t in _py_sources(root).items()
                      if r.replace("\\", "/") != rel and not _is_selftest(r)}
            for r, (o2, n2) in changes.items():
                if r != rel and n2 is not None and r.endswith(".py") and not _is_selftest(r):
                    others[r] = n2
            for name in gone:
                if not any(_py_benutzt(t, rel, name) for t in others.values()):
                    continue
                issues.append(Issue(sprache.t("Schnittstelle"), rel, 1, "",
                                    f"`{name}` (function/class) existed before and is gone now – imports and calls "
                                    "of it break." + keep))
        elif low.endswith((".php", ".cs")):
            ran = True
            lang = "php" if low.endswith(".php") else "cs"
            gone = sorted(public_names(lang, old) - public_names(lang, new))
            if not gone:
                continue
            ext = (".php",) if lang == "php" else (".cs", ".cshtml", ".razor")
            others = {r: t for r, t in _sources(root, ext).items() if r != rel}
            for r, (o2, n2) in changes.items():
                if r != rel and n2 is not None and r.lower().endswith(ext) and not _is_selftest(r):
                    others[r] = n2
            # Ein Kommentar wie „// brutto() wurde entfernt“ ist keine Verwendung
            others = {r: _ohne_saetze(_strip_comments(lang, t)) for r, t in others.items()}
            for name in gone:
                pat = re.compile(r"\b" + re.escape(name) + r"\b")
                users = sorted(r for r, t in others.items() if pat.search(t))
                if not users:
                    continue
                kind = "function/method/class" if lang == "php" else "public type/member"
                issues.append(Issue(sprache.t("Schnittstelle"), rel, 1, "",
                                    f"`{name}` ({kind}) existed before and is gone now – it is still used in "
                                    f"{', '.join(users[:3])}." + keep))
    return (sprache.t("Schnittstelle"), issues) if ran else None


def lint_lsp(root: Path, changes: dict, lines: dict, trust_project: bool = False,
             vertraut: tuple[str, ...] = ()) -> tuple[str, list[Issue]] | None:
    """Typfehler vom Sprachserver (V2), falls einer installiert ist – nur neue Fehler in geänderten Zeilen."""
    from . import sprachserver
    if not sprachserver.enabled():
        return None
    used, found = sprachserver.type_errors(root, changes, lines, trust_project=trust_project, vertraut=vertraut)
    if not used:
        return None
    return (sprache.t("Sprachserver {0}", ', '.join(used)),
            [Issue(sprache.t("Sprachserver"), rel, ln, code, msg) for rel, ln, code, msg in found])


def check(root: Path, changes: dict[str, tuple[str | None, str | None]],
          lsp: bool = False, trust_project: bool = False, erlaubt: frozenset[str] | set[str] = frozenset(),
          hinweise: list[str] | None = None, hoechstens: int = MAX_ISSUES) -> tuple[list[str], list[Issue]]:
    """Geänderte Dateien prüfen. changes: Pfad → (alter Inhalt oder None, neuer Inhalt oder None = gelöscht).
    lsp: zusätzlich einen installierten Sprachserver nach Typfehlern fragen.
    trust_project: Werkzeuge aus dem Projektordner (.venv, node_modules/.bin) dürfen laufen – nur im Modus
    „Alles automatisch“; sonst nur Werkzeuge aus dem Suchpfad.
    erlaubt: „cargo“, „mypy“, „dotnet“, wenn der Nutzer diesen Befehl für das Projekt dauerhaft freigegeben hat.
    hinweise: nimmt auf, was für den Nutzer wichtig ist (Prüfer ohne Freigabe ausgelassen).

    Liefert (benutzte Werkzeuge, neue Probleme). Keine Werkzeuge → ([], [])."""
    root = Path(root)
    changes = {k.replace("\\", "/"): v for k, v in changes.items()}
    lines = {rel: changed_lines(old, new) for rel, (old, new) in changes.items() if new is not None}
    used, issues = [], []
    t = trust_project
    for res in (lint_zeilenenden(changes), lint_iobroker(root, changes), lint_exports(root, changes), lint_calls(root, changes), lint_ruff(root, changes, t),
                lint_mypy(root, changes, lines, t or "mypy" in erlaubt, hinweise), lint_node(root, changes),
                lint_tsc(root, changes, lines, t), lint_eslint(root, changes, lines, t), lint_ui5(root, changes, lines, t),
                lint_go(root, changes, lines), lint_cargo(root, changes, lines, t or "cargo" in erlaubt, hinweise),
                lint_php(root, changes),
                lint_dotnet(root, changes, t), lint_sql(root, changes), lint_abap(root, changes, t), lint_abap_files(root, changes),
                lint_lsp(root, changes, lines, t, ("cs",) if "dotnet" in erlaubt else ()) if lsp else None):
        if res is None:
            continue
        name, found = res
        used.append(name)
        issues += found
    ruff_names = {(i.path, i.line) for i in issues if i.code == "F821"}
    seen, uniq = set(), []
    for i in issues:
        if i.tool == sprache.t("Aufrufe") and "is not defined (NameError" in i.msg and (i.path, i.line) in ruff_names:
            continue                     # ruff meldet dasselbe schon
        k = (i.path, i.line, i.msg)
        if k not in seen:
            seen.add(k)
            uniq.append(i)
    return used, uniq[:hoechstens]
