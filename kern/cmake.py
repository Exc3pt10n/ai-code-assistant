"""C und C++ mit CMake: bauen, mit ctest testen und nach einer Änderung nur die betroffenen Dateien prüfen.

Einen Build-Ordner, den es schon gibt, nimmt die App weiter, samt Generator, Compiler und Schaltern. Fehlt er, legt sie `build` an, aber
nur, wenn git ihn übersieht; sonst landete er im nächsten Commit."""
from __future__ import annotations

import fnmatch
import functools
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from .programmpfad import finde
from .testbefehl import UNSICHER

CODE = (".c", ".cc", ".cpp", ".cxx")
KOPF = (".h", ".hh", ".hpp", ".hxx", ".inl")
_TESTS = re.compile(r"^\s*(?:enable_testing\s*\(|add_test\s*\(|include\s*\(\s*CTest\s*\)|(?:gtest|catch|doctest)_discover_tests\s*\()", re.M | re.I)
_COMPILER = re.compile(r"(?:^|[\s\"/\\])((?:[\w.]+-)*(?:clang-cl|clang\+\+|clang|g\+\+|gcc|c\+\+|cc|cl)(?:-\d+)?)(?:\.exe)?\"?(?=\s)", re.I)
_FEHLER = re.compile(r"^(.+?)(?::(\d+)(?::\d+)?|\((\d+)(?:,\d+)?\))\s*: (?:fatal )?error ?(C\d+)?: (.*)$", re.M)
MAX_DATEIEN = 4
GROSS = 150                     # so große Projekte baut die App nicht von selbst zum ersten Mal: Das dauert lange und lädt oft viel
FOLGE = " (seen while checking the changed header {0})"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@functools.lru_cache(maxsize=1)
def _visual_studio() -> str | None:
    """bin-Ordner des CMake, das Visual Studio mitbringt. Es steht dort nicht im Suchpfad."""
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
    if os.name != "nt" or not vswhere.is_file():
        return None
    try:
        r = subprocess.run([str(vswhere), "-latest", "-products", "*", "-property", "installationPath"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    d = Path((r.stdout.strip().splitlines() or [""])[0]) / "Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin"
    return str(d) if (d / "cmake.exe").is_file() else None


def programm(name: str) -> str:
    """Aufruf von cmake oder ctest. Ist keins da, der bloße Name: Dann sagt die App, was fehlt."""
    if not shutil.which(name) and (d := _visual_studio()):
        return f'"{Path(d) / (name + ".exe")}"'
    return name


def _cache(ordner: Path) -> dict[str, str]:
    try:
        text = (ordner / "CMakeCache.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return dict(re.findall(r"^([\w.-]+):\w+=(.*)$", text, re.M))


def _build_ordner(root: Path) -> list[Path]:
    """Ordner mit CMakeCache.txt, höchstens drei Ebenen tief (build, out/build/x64-Debug, build/obj/teil)."""
    out = []
    for oben in ("build*", "cmake-build*", "out", "_build"):
        for d in root.glob(oben):
            if d.is_dir():
                out += [p.parent for m in ("CMakeCache.txt", "*/CMakeCache.txt", "*/*/CMakeCache.txt") for p in d.glob(m)]
    return out


def ordner(root: Path) -> tuple[Path, dict[str, str]] | None:
    """Eingerichteter Build-Ordner dieses Projekts: „build“, sonst der zuletzt benutzte."""
    passend = []
    for d in _build_ordner(root):
        if UNSICHER.search(d.relative_to(root).as_posix()):
            continue
        c = _cache(d)
        try:
            if os.path.samefile(c.get("CMAKE_HOME_DIRECTORY", ""), root):
                passend.append((d.name == "build", (d / "CMakeCache.txt").stat().st_mtime, d, c))
        except OSError:
            continue
    return max(passend, key=lambda x: x[:2])[2:] if passend else None


def _uebersieht_git(root: Path) -> bool:
    if not (root / ".git").exists():
        return True
    try:
        zeilen = (root / ".gitignore").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    return any(fnmatch.fnmatch("build", z.strip().strip("/").removeprefix("**/")) for z in zeilen if z.strip() and z[0] not in "#!")


def _q(s: str) -> str:
    return f'"{s}"' if re.search(r"[^\w./-]", s) else s


def bauen(root: Path, files=()) -> str | None:
    """Befehl, der das Projekt baut, None ohne CMake-Projekt im Hauptordner oder ohne Platz für den Build."""
    root = Path(root)
    if not (root / "CMakeLists.txt").is_file():
        return None
    cmake, da = programm("cmake"), ordner(root)
    if da:
        return f"{cmake} --build {_q(da[0].relative_to(root).as_posix())}{_konfiguration(da[1], '--config')} --parallel"
    if not _uebersieht_git(root) or sum(p.lower().endswith(CODE) for p in files) > GROSS:
        return None
    return f"{cmake} -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON && {cmake} --build build{_konfiguration({}, '--config')} --parallel"


def _konfiguration(cache: dict[str, str], schalter: str) -> str:
    """Generatoren wie Visual Studio haben Debug und Release in einem Ordner; ohne Angabe fände ctest nichts."""
    arten = cache.get("CMAKE_CONFIGURATION_TYPES", "").split(";") if cache else (["Debug"] if os.name == "nt" else [""])
    return f" {schalter} {'Debug' if 'Debug' in arten else arten[0]}" if arten[0] else ""


def testen(root: Path, files) -> str | None:
    root = Path(root)
    if not (root / "CMakeLists.txt").is_file():
        return None
    listen = [p for p in files if p.rsplit("/", 1)[-1] == "CMakeLists.txt" and not re.search(r"(?:^|/)(?:third_party|external|vendor|extern|deps)/", p)]

    def lies(rel: str) -> str:
        try:
            return (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    if not any(_TESTS.search(lies(p)) for p in ["CMakeLists.txt", *listen[:60]]) or not (bau := bauen(root, files)):
        return None
    da = ordner(root)
    wo = _q(da[0].relative_to(root).as_posix()) if da else "build"
    return f"{bau} && {programm('ctest')} --test-dir {wo}{_konfiguration(da[1] if da else {}, '-C')} --output-on-failure"


# ---------------------------------------------------------------- Einzelne Dateien prüfen
def _befehle(root: Path) -> list[dict]:
    """Einträge aus compile_commands.json der Build-Ordner; ninja nennt sie auch ohne die Datei."""
    out = []
    for d in sorted(set(_build_ordner(root)), key=lambda p: (p.name != "build", str(p)))[:6]:
        try:
            liste = json.loads((d / "compile_commands.json").read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            if not (d / "build.ninja").is_file() or not (ninja := finde("ninja", root)):
                continue
            try:
                r = subprocess.run([ninja, "-C", str(d), "-t", "compdb"], capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=30, creationflags=NO_WINDOW)
                liste = json.loads(r.stdout[r.stdout.find("["):])
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
        for e in liste if isinstance(liste, list) else ():
            if isinstance(e, dict) and str(e.get("file", "")).lower().endswith(CODE):
                befehl = e.get("command") or (subprocess.list2cmdline if os.name == "nt" else shlex.join)(map(str, e.get("arguments") or []))
                datei = os.path.normpath(os.path.join(str(e.get("directory") or d), str(e["file"])))
                if befehl:
                    out.append({"ordner": str(e.get("directory") or d), "datei": datei, "befehl": befehl})
    return out


def _nur_pruefen(befehl: str, alt: str, neu: str) -> str | None:
    """Denselben Aufruf ohne Ausgabe. alt → neu: Schalter einer Nachbardatei für eine neue Datei."""
    m = _COMPILER.search(befehl.split(" -", 1)[0] + " ") or _COMPILER.search(befehl)
    if not m:
        return None
    msvc = m[1].lower().rsplit("-", 1)[0] == "clang" and "clang-cl" in m[1].lower() or re.fullmatch(r"cl", m[1], re.I) is not None
    if re.fullmatch(r"cl", m[1], re.I) and not os.environ.get("INCLUDE"):
        return None                                     # ohne Eingabeaufforderung von Visual Studio findet cl nicht einmal <string>
    # sccache und ccache davor weglassen
    anfang = befehl.rfind('"', 0, m.start(1)) if befehl[:m.start(1)].count('"') % 2 else befehl.rfind(" ", 0, m.start(1)) + 1
    b = befehl[anfang:]
    b = re.sub(r"\s(?:-o|-MF|-MT|-MQ)\s*(?:\"[^\"]*\"|\S+)|\s-(?:c|MD|MMD|MP)(?=\s)", " ", b) if not msvc else \
        re.sub(r"\s[-/](?:Fo|Fd|Fp)\s*(?:\"[^\"]*\"|\S+)|\s[-/](?:c|FS|showIncludes)(?=\s)", " ", b)
    if alt != neu:
        stelle = max(b.rfind(alt), b.rfind(alt.replace("\\", "/")))
        if stelle < 0:
            return None
        b = b[:stelle] + neu + b[stelle + len(alt):]
    return b + (" /Zs" if msvc else " -fsyntax-only")


def _einheiten(root: Path, rel: str, befehle: list[dict]) -> list[tuple[dict, str]]:
    """(Eintrag, zu prüfende Datei): die Datei selbst, eine Nachbardatei als Vorlage oder Dateien, die einen Kopf einbinden."""
    voll = os.path.normpath(str(root / rel))
    gleich = {os.path.normcase(b["datei"]): b for b in reversed(befehle)}
    if rel.lower().endswith(CODE):
        if b := gleich.get(os.path.normcase(voll)):
            return [(b, voll)]
        nah = next((b for b in befehle if os.path.dirname(b["datei"]) == os.path.dirname(voll)
                    and os.path.splitext(b["datei"])[1] == os.path.splitext(voll)[1]), None)
        return [(nah, voll)] if nah else []
    muster = re.compile(r'^\s*#\s*include\s*["<](?:[^">]*/)?' + re.escape(rel.rsplit("/", 1)[-1]) + '[">]', re.M)
    out = []
    for b in gleich.values():
        try:
            if muster.search(Path(b["datei"]).read_text(encoding="utf-8", errors="replace")):
                out.append((b, b["datei"]))
        except OSError:
            continue
        if len(out) == 2:
            break
    return out


def pruefen(root: Path, dateien: list[str], frist: int = 90) -> list[tuple[str, int, str, str]] | None:
    """(Datei, Zeile, Regel, Text) je Fehler des Compilers; None, wenn sich nichts prüfen ließ. Startet, was im Build-Ordner steht: nur
    für Projekte, denen der Nutzer vertraut."""
    root = Path(root)
    dateien = [r for r in dateien if r.lower().endswith(CODE + KOPF)]
    befehle = _befehle(root) if dateien else []
    funde, folgen, lief, gesehen = [], [], False, set()
    for rel in dateien:
        for b, datei in _einheiten(root, rel, befehle):
            if datei in gesehen or len(gesehen) >= MAX_DATEIEN or not (cmd := _nur_pruefen(b["befehl"], b["datei"], datei)):
                continue
            gesehen.add(datei)
            try:
                r = subprocess.run(cmd if os.name == "nt" else shlex.split(cmd), cwd=b["ordner"], stdin=subprocess.DEVNULL, capture_output=True,
                                   timeout=frist, creationflags=NO_WINDOW, env={**os.environ, "LC_ALL": "C"})
            except (OSError, subprocess.SubprocessError, ValueError):
                continue
            lief = True
            for m in _FEHLER.finditer((r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").replace("\r\n", "\n")):
                pfad = os.path.normpath(os.path.join(b["ordner"], m[1].strip()))
                try:
                    wo = Path(pfad).resolve().relative_to(root.resolve()).as_posix()
                except (ValueError, OSError):
                    continue
                f = (wo, int(m[2] or m[3]), m[4] or "", m[5].strip()[:300])
                if not rel.lower().endswith(KOPF) or wo in dateien:
                    funde.append(f)
                elif not re.search(r"No such file|file not found|Cannot open include", f[3], re.I):
                    # Ein Fehler im Kopf zeigt sich oft erst dort, wo er eingebunden ist. Fehlt eine Datei, ist nur noch nicht gebaut.
                    folgen.append((*f[:3], f[3] + FOLGE.format(rel)))
    return list(dict.fromkeys(funde + folgen[:2])) if lief else None
