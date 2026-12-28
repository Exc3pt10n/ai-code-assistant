"""ABAP-Unit lokal ausführen (Sprint 12, A1) – ohne SAP-System.

Der Transpiler von abaplint übersetzt ABAP nach JavaScript; Node führt die Testklassen aus. Die nötigen
Bausteine (npm-Pakete @abaplint/transpiler-cli und @abaplint/runtime, die Open-Source-Bibliothek open-abap-core)
lädt die App einmal in ihren Datenordner – nur nach Zustimmung des Nutzers (Einstellungen → Programmiersprachen).

Grenzen, ehrlich: open-abap bildet nur einen Teil des SAP-Standards nach (keine Datenbanktabellen des Systems,
keine Funktionsbausteine aus dem SAP-Standard). Reine Logik in Klassen lässt sich gut prüfen.

Die Datei läuft auch als eigenes Programm, denn sie ist der Testbefehl:
    python abapunit.py --tools <Werkzeugordner>
im Projektordner. Exit-Code 0 = alle Tests bestanden, 1 = Test fehlgeschlagen, 2 = Übersetzung gescheitert,
3 = ABAP-Unit nicht eingerichtet.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import uuid
import zipfile
from pathlib import Path

if __package__:
    from ... import sprache
else:                                        # als Testbefehl gestartet: Das Paket liegt drei Ordner höher
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from kern import sprache

VERSION = "2.15.3"                                           # @abaplint/transpiler-cli und @abaplint/runtime
OAC_REPO = "https://github.com/open-abap/open-abap-core"
OAC_COMMIT = "7aae1a13d7ab1b8f36be7fa342bf1c623303bde5"      # fester Stand – gleiche Ergebnisse auf jedem PC
OAC_ZIP = f"https://codeload.github.com/open-abap/open-abap-core/zip/{OAC_COMMIT}"
OAC_SHA256 = "d7d636a005165f9e57484ca37cdfdbe6b3bac4c319e83629ea30dd21f26e0ffc"      # Prüfsumme über den Inhalt, siehe _inhalt_sha256
SKIP_DIRS = {".git", "node_modules", ".selbsttest", "__pycache__", "bin", "obj", "vendor"}
TIMEOUT = 300


def tools_dir() -> Path:
    """Werkzeugordner im Datenordner der App (nur aus der App heraus aufrufen)."""
    from ...config import data_dir
    return data_dir() / "werkzeuge" / "abap-unit"


def ready() -> bool:
    """ABAP-Unit eingerichtet und Node vorhanden?"""
    try:
        st = status(tools_dir())
    except Exception:
        return False
    return st["installed"] and st["node"]


def _node() -> str | None:
    return shutil.which("node")


def _npm() -> str | None:
    return shutil.which("npm") or shutil.which("npm.cmd")


def _git_da() -> bool:
    try:
        from ...gitsicher import verfuegbar
    except ImportError:                      # als eigenes Programm gestartet (siehe command): wird dort nicht gebraucht
        return False
    return verfuegbar()


def _cli(tools: Path) -> Path:
    return tools / "node_modules" / "@abaplint" / "transpiler-cli" / "abap_transpile"


def _lib(tools: Path) -> Path:
    return tools / "open-abap-core"


def status(tools: Path) -> dict:
    tools = Path(tools)
    return {"node": bool(_node()), "npm": bool(_npm()),
            "installed": _cli(tools).exists() and (tools / "node_modules" / "@abaplint" / "runtime").exists(),
            "library": (_lib(tools) / "src").is_dir() or _git_da()}


def has_tests(root: Path) -> bool:
    """Gibt es im Projekt ABAP-Unit-Testklassen?"""
    for p in _abap_files(Path(root)):
        if p.name.lower().endswith(".testclasses.abap"):
            return True
        if p.suffix.lower() == ".abap":
            try:
                if re.search(r"\bFOR\s+TESTING\b", p.read_text(encoding="utf-8", errors="replace"), re.I):
                    return True
            except OSError:
                continue
    return False


def _abap_files(root: Path):
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if f.lower().endswith((".abap", ".xml")):
                yield Path(dirpath) / f


def install(tools: Path, log=print) -> tuple[bool, str]:
    """npm-Pakete und open-abap-core in den Werkzeugordner laden. Liefert (ok, Meldung)."""
    tools = Path(tools)
    if not _node() or not _npm():
        return False, sprache.t("Node.js (mit npm) fehlt. Installieren: {0} – danach die App neu starten.", 
                                 "winget install OpenJS.NodeJS.LTS" if os.name == "nt" else "https://nodejs.org/en/download")
    tools.mkdir(parents=True, exist_ok=True)
    if not (tools / "package.json").exists():
        (tools / "package.json").write_text('{"name": "aica-abap-unit", "private": true}\n', encoding="utf-8")
    log(sprache.t("Lade den ABAP-Transpiler (npm) …"))
    r = subprocess.run([_npm(), "install", "--no-audit", "--no-fund", "--loglevel=error", "--ignore-scripts",
                        f"@abaplint/transpiler-cli@{VERSION}", f"@abaplint/runtime@{VERSION}"],
                       cwd=tools, capture_output=True, text=True, timeout=TIMEOUT,
                       shell=os.name == "nt")
    if r.returncode != 0 or not _cli(tools).exists():
        return False, sprache.t("npm install ist fehlgeschlagen: ") + (r.stderr or r.stdout).strip()[-600:]
    if not (_lib(tools) / "src").is_dir():
        log(sprache.t("Lade die Bibliothek open-abap-core …"))
        try:
            with urllib.request.urlopen(OAC_ZIP, timeout=120) as resp:
                data = resp.read()
            if _inhalt_sha256(data) != OAC_SHA256:
                return False, sprache.t("Die Prüfsumme von open-abap-core stimmt nicht – Download verworfen.")
            _extract(data, _lib(tools))
        except (OSError, zipfile.BadZipFile, ValueError) as e:
            if not _git_da():
                return False, sprache.t("open-abap-core ließ sich nicht laden ({0}).", e)
            log(sprache.t("Download nicht möglich – der Transpiler holt die Bibliothek beim ersten Lauf mit git."))
    return True, sprache.t("ABAP-Unit ist eingerichtet.")


def _inhalt_sha256(data: bytes) -> str:
    """Prüfsumme über Namen und Inhalt aller Dateien. Das Archiv selbst packt GitHub bei Bedarf neu, seine Prüfsumme
    kann sich deshalb ändern."""
    h = hashlib.sha256()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in sorted(z.infolist(), key=lambda i: i.filename):
            if not info.is_dir():
                h.update(f"{info.filename}\n{hashlib.sha256(z.read(info)).hexdigest()}\n".encode())
    return h.hexdigest()


def _extract(data: bytes, dest: Path):
    """GitHub-Zip entpacken (oberster Ordner entfällt), nur Pfade innerhalb von dest."""
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            parts = Path(info.filename).parts[1:]
            if not parts or info.is_dir() or ".." in parts or Path(info.filename).is_absolute():
                continue
            target = tmp.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
    if not (tmp / "src").is_dir():
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError(sprache.t("unerwarteter Inhalt im Archiv"))
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)


_GLOBAL_TEST = re.compile(r"^\s*CLASS\s+(\w+)\s+DEFINITION\b[^.]*\bFOR\s+TESTING\b[^.]*\.", re.I | re.M)
OWNER = "zcl_aica_globaltests"


def _globals_to_local(src: Path) -> dict[str, str]:
    """Globale Testklassen (FOR TESTING im Hauptteil der Klasse) führt der Transpiler nicht aus. In der Arbeitskopie
    werden sie zu lokalen Testklassen einer Hilfsklasse. Gibt {lokaler Name: Originalname} zurück."""
    names, parts = {}, []
    for p in sorted(src.rglob("*.clas.abap")):
        text = p.read_text(encoding="utf-8", errors="replace")
        m = _GLOBAL_TEST.search(text)
        if not m or not re.search(r"\bPUBLIC\b", m.group(0), re.I):
            continue
        orig = m.group(1)
        local = f"lt_g{len(names) + 1}"
        head = re.sub(r"\s+CREATE\s+(PUBLIC|PROTECTED|PRIVATE)\b|\s+PUBLIC\b", "", m.group(0), flags=re.I)
        text = text[:m.start()] + head + text[m.end():]
        text = re.sub(rf"\b{re.escape(orig)}\b", local, text, flags=re.I)
        parts.append(text)
        names[local.upper()] = orig.upper()
        p.unlink()
        xml = p.with_name(p.name[:-len(".abap")] + ".xml")
        if xml.exists():
            xml.unlink()
    if parts:
        (src / f"{OWNER}.clas.abap").write_text(
            f"CLASS {OWNER} DEFINITION PUBLIC FINAL CREATE PUBLIC.\nENDCLASS.\n"
            f"CLASS {OWNER} IMPLEMENTATION.\nENDCLASS.\n", encoding="utf-8")
        (src / f"{OWNER}.clas.testclasses.abap").write_text("\n".join(parts), encoding="utf-8")
    return names


def run(root: Path, tools: Path, timeout: int = TIMEOUT) -> tuple[int, str]:
    """ABAP-Unit-Tests des Projekts ausführen. Liefert (Exit-Code, lesbare Ausgabe)."""
    root, tools = Path(root).resolve(), Path(tools)
    if not status(tools)["installed"] or not _node():
        return 3, (sprache.t("ABAP-Unit ist noch nicht eingerichtet: Einstellungen → Programmiersprachen → ABAP → „ABAP-Unit einrichten“. "
                   "Bis dahin prüft AI Code Assistant ABAP nur statisch."))
    work = tools / "work" / uuid.uuid4().hex[:8]          # unter tools: Node findet dort node_modules
    try:
        n = 0
        for p in _abap_files(root):
            target = work / "src" / p.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, target)
            n += 1
        if not n:
            return 0, sprache.t("Keine ABAP-Dateien gefunden.")
        renamed = _globals_to_local(work / "src")
        # Der Transpiler hängt „folder“ an seinen Arbeitsordner an: Ein ganzer Pfad liefe ins Leere (gesehen 28.12.2026)
        lib = ({"folder": os.path.relpath(_lib(tools), work).replace(os.sep, "/"), "files": "/src/**"} if (_lib(tools) / "src").is_dir()
               else {"url": OAC_REPO, "ref": OAC_COMMIT})
        cfg = {"input_folder": "src", "input_filter": [], "output_folder": "out", "libs": [lib],
               "write_unit_tests": True, "write_source_map": False,
               "options": {"ignoreSyntaxCheck": False, "addFilenames": True, "addCommonJS": True,
                           "unknownTypes": "runtimeError"}}
        (work / "abap_transpile.json").write_text(json.dumps(cfg), encoding="utf-8")
        t = subprocess.run([_node(), str(_cli(tools)), "abap_transpile.json"], cwd=work, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
        runner = work / "out" / "_unit_open.mjs"
        if t.returncode != 0 or not runner.exists():
            return 2, _explain(sprache.t("Übersetzung nach JavaScript gescheitert:\n") + _tail((t.stdout or "") + (t.stderr or "")))
        u = subprocess.run([_node(), str(runner)], cwd=work, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        out = work / "out" / "output.json"
        if not out.exists():
            return 1, _explain(sprache.t("ABAP-Unit lief nicht durch:\n") + _tail((u.stdout or "") + (u.stderr or "")))
        return _report(json.loads(out.read_text(encoding="utf-8") or "[]"), renamed)
    except subprocess.TimeoutExpired:
        return 1, sprache.t("ABAP-Unit nach {0} s abgebrochen – Endlosschleife?", timeout)
    finally:
        shutil.rmtree(work, ignore_errors=True)


_MISSING = re.compile(r"Void type:\s*(\w+)|(\w+) not found|Unknown (?:class|type|interface)\s*:?\s*\"?(\w+)", re.I)


def _explain(text: str) -> str:
    """Fehlende Standardklassen verständlich erklären (die lokale Nachbildung kennt nicht den ganzen SAP-Standard)."""
    names = []
    for m in _MISSING.finditer(text):
        n = next(g for g in m.groups() if g).upper()
        if n not in names and re.match(r"^(CL_|IF_|CX_|/)", n):
            names.append(n)
    if not names:
        return text
    return (text + sprache.t("\n\nHinweis: {0} gibt es in der lokalen Nachbildung (open-abap) nicht. Tests, die das "
                     "brauchen, laufen nur im SAP-System. Ausweg für lokale Tests: den Zugriff hinter ein "
                     "Interface legen und im Test durch ein Test-Double ersetzen.", ', '.join(names[:5])))


_NOISE = re.compile(r"^\s*(at |Transpiler CLI|Using config|\d+ files (added|skipped)|Building|Clone:|commit:)")


def _tail(text: str, n: int = 30) -> str:
    lines = [l for l in text.splitlines() if l.strip() and not _NOISE.match(l)]
    return "\n".join(lines[-n:])


def _report(results: list, renamed: dict[str, str] | None = None) -> tuple[int, str]:
    if not results:
        return 0, sprache.t("Keine ABAP-Unit-Testmethoden gefunden (Testklassen mit FOR TESTING).")
    lines, bad = [], 0
    renamed = renamed or {}
    for r in results:
        tc = r.get("testclass_name", "").strip()
        if tc.upper() in renamed:                      # globale Testklasse: unter ihrem echten Namen melden
            name = f"{renamed[tc.upper()]}->{r.get('method_name', '').strip()}"
        else:
            name = f"{r.get('class_name', '').strip()} → {tc}->{r.get('method_name', '').strip()}"
        if r.get("status") == "SUCCESS":
            lines.append(f"OK    {name}")
        else:
            bad += 1
            msg = r.get("message") or r.get("status") or sprache.t("fehlgeschlagen")
            lines.append(f"FEHLT {name} – {msg}")
    lines.append(f"{len(results) - bad} von {len(results)} ABAP-Unit-Tests bestanden")
    return (1 if bad else 0), "\n".join(lines)


def command(tools: Path) -> str:
    """Testbefehl für ABAP-Projekte (läuft im Projektordner)."""
    exe = Path(sys.executable)
    if exe.name.lower() != "python.exe" and exe.with_name("python.exe").exists():
        exe = exe.with_name("python.exe")          # pythonw (App) hat keine Ausgabe
    return f'"{exe}" "{Path(__file__).resolve()}" --tools "{Path(tools).resolve()}"'


if __name__ == "__main__":
    args = sys.argv[1:]
    tools_dir = Path(args[args.index("--tools") + 1]) if "--tools" in args else Path.cwd() / ".abap-unit"
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    code, text = run(Path.cwd(), tools_dir)
    print(text)
    sys.exit(code)
