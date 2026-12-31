"""Projektwissen: Dateiliste, Inhalts-Hashes, gebackene Übersichten.

Prinzip „einmal verstehen, nur Änderungen nachziehen“:
* Beim Öffnen wird jede Datei einmal gelesen und ihre Übersicht berechnet.
* Danach wird bei jeder Anfrage nur geprüft, ob sich Größe/Änderungszeit
  geändert haben. Nur dann wird neu gehasht; nur bei neuem Inhalt wird die
  Übersicht neu berechnet.
* Übersichten liegen nach Inhalts-Hash in einem Cache auf der Platte und
  überleben Neustarts.
"""
from __future__ import annotations

import hashlib
import json
import ntpath
import os
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import gitsicher, sperre, sprache
from .config import data_dir
from .outline import outline, render_outline

IGNORE_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", ".env",
    "dist", "build", "target", "out", "bin", "obj", ".idea", ".vscode", ".gradle", ".next",
    ".nuxt", ".cache", ".pytest_cache", ".mypy_cache", ".tox", "coverage", ".kern", "vendor",
    "Pods", ".dart_tool", ".terraform",
}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".pdf", ".zip", ".gz", ".tar",
    ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".lib", ".class", ".jar",
    ".pyc", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".wav", ".mov", ".avi",
    ".sqlite", ".db", ".bin", ".gguf", ".safetensors", ".pt", ".onnx", ".lock", ".min.js",
}
# Dateien ohne Text, nach denen am ehesten gefragt wird: in der Übersicht vor Bildern, Schriften und Programmen
DATEN_EXT = (
    ".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".csv", ".tsv", ".parquet", ".json", ".xml", ".db", ".sqlite", ".duckdb",
    ".accdb", ".mdb", ".pdf", ".docx", ".doc", ".odt", ".pptx", ".ppt", ".odp",
)
MAX_FILE_BYTES = 1_000_000
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass
class FileEntry:
    path: str          # relativ, mit "/"
    size: int
    mtime: float
    digest: str = ""
    lines: int = 0
    outline: list | None = None


def _hash_bytes(b: bytes) -> str:
    return hashlib.blake2b(b, digest_size=12).hexdigest()


def is_probably_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


_LAUFWERK_RELATIV = re.compile(r"[A-Za-z]:(?!\\)")            # „C:x“ hängt vom Arbeitsordner des Laufwerks ab
_GERAET = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9¹²³])[ .:]*", re.I)
_WINDOWS = os.name == "nt"


def netzpfad(pfad, root=None) -> bool:
    """Netz- oder Gerätepfad (\\\\rechner\\freigabe, \\\\?\\…, \\\\.\\…, mit \\ oder /), der nicht im Projekt root liegt?

    Rein textlich: Schon das Nachsehen, ob es so einen Pfad gibt, würde unter Windows die Anmeldung an den fremden
    Rechner schicken. Deshalb vor jedem Zugriff auf einen Pfad fragen, der vom Modell oder aus dem Projekt kommt."""
    p = str(pfad).strip().strip("\"'").replace("/", "\\")
    if not p.startswith(("\\\\", "\\??\\")):
        return False
    if root is None:
        return True
    p, r = (ntpath.normcase(ntpath.normpath(x)) for x in (p, str(root)))
    return p != r and not p.startswith(r.rstrip("\\") + "\\")


def braucht_visual_studio(csproj: str) -> bool:
    """Projektdatei, an der `dotnet build` immer scheitert: Office-Add-ins (MSB4019) und COM-Verweise (MSB4803)."""
    return bool(re.search(r"OfficeTools|VSTO|<COMReference\b", csproj))


class Project:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(sprache.t("Ordner nicht gefunden: {0}", root))
        self.files: dict[str, FileEntry] = {}
        self.lock = threading.RLock()
        key = _hash_bytes(str(self.root).encode())
        self.cache_dir = data_dir() / "cache" / key
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._outline_cache: dict[str, list] = {}
        self._load_cache()
        self.is_git = (self.root / ".git").exists()
        self.indexed = False
        self.mappen: list[str] = []       # Excel-Dateien: nicht im Index (kein Text), aber für read_excel
        self.andere: list[str] = []       # vorhanden, aber nicht im Index (kein Text oder zu groß): nur der Name ist bekannt
        self.last_index_ms = 0.0
        self.version = 0  # steigt bei jeder inhaltlichen Änderung
        self._deps = None  # Abhängigkeits-Index (V1), erst bei Bedarf
        self.quelle = None        # getrennte Kopie: der echte Projektordner (setzt der Agent)
        self.plugins_aus = frozenset  # () → ausgeschaltete Plugins; der Agent setzt hier die Einstellung ein

    # ---------- Cache ----------
    def _load_cache(self):
        f = self.cache_dir / "outlines.json"
        if f.exists():
            try:
                self._outline_cache = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._outline_cache = {}
        f = self.cache_dir / "files.json"
        if f.exists():
            try:
                for p, e in json.loads(f.read_text(encoding="utf-8")).items():
                    self.files[p] = FileEntry(p, e["size"], e["mtime"], e["digest"], e.get("lines", 0),
                                              self._outline_cache.get(e["digest"]))
            except (OSError, ValueError, KeyError):
                self.files = {}

    def save_cache(self):
        with self.lock:
            live = {e.digest for e in self.files.values()}
            self._outline_cache = {k: v for k, v in self._outline_cache.items() if k in live}
            files = {p: {"size": e.size, "mtime": e.mtime, "digest": e.digest, "lines": e.lines}
                     for p, e in self.files.items()}
        for name, obj in (("outlines.json", self._outline_cache), ("files.json", files)):
            tmp = self.cache_dir / (name + ".tmp")
            tmp.write_text(json.dumps(obj), encoding="utf-8")
            tmp.replace(self.cache_dir / name)

    # ---------- Dateiliste ----------
    def _list_paths(self) -> list[str]:
        if self.is_git:
            try:
                out = gitsicher.run(["ls-files", "-co", "--exclude-standard", "-z"], self.root, timeout=30)
                if out.returncode == 0:
                    paths = [p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]
                    return [p for p in paths if not any(part in IGNORE_DIRS for part in p.split("/")[:-1])]
            except (OSError, subprocess.SubprocessError):
                pass
        res = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")]
            rel = os.path.relpath(dirpath, self.root)
            for fn in filenames:
                p = fn if rel == "." else f"{rel}/{fn}"
                res.append(p.replace(os.sep, "/"))
            if len(res) > 200_000:
                break
        return res

    def _wanted(self, rel: str) -> bool:
        low = rel.lower()
        if any(low.endswith(ext) for ext in BINARY_EXT):
            return False
        return True

    def refresh(self) -> dict:
        """Gleicht den Index mit der Platte ab. Billig, wenn sich nichts geändert hat."""
        t0 = time.perf_counter()
        changed = added = removed = 0
        anders: list[str] = []
        alle = sperre.ohne(self.root, self._list_paths())
        self.mappen = sorted((p for p in alle if p.lower().endswith((".xlsx", ".xlsm"))
                              and not p.rsplit("/", 1)[-1].startswith("~$")), key=lambda p: (p.count("/"), p))[:200]
        seen = set()
        innen: dict[str, bool] = {}
        andere: list[str] = []
        with self.lock:
            for rel in alle:
                full = self.root / rel
                try:
                    if not self._innen(rel, innen):          # Verknüpfung nach draußen: gehört nicht zum Projekt
                        continue
                    st = full.stat()
                except (OSError, RuntimeError):
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                if not self._wanted(rel) or st.st_size > MAX_FILE_BYTES:
                    andere.append(rel)
                    continue
                seen.add(rel)
                e = self.files.get(rel)
                if e and e.size == st.st_size and e.mtime == st.st_mtime and e.outline is not None:
                    continue
                try:
                    data = full.read_bytes()
                except OSError:
                    continue
                if is_probably_binary(data):
                    andere.append(rel)
                    continue
                digest = _hash_bytes(data)
                if e and e.digest == digest and e.outline is not None:
                    e.size, e.mtime = st.st_size, st.st_mtime
                    anders.append(rel)       # zwischendurch vielleicht anders: ein Sprachserver kennt dann den falschen Stand
                    continue
                text = data.decode("utf-8", "replace")
                ol = self._outline_cache.get(digest)
                if ol is None:
                    try:
                        ol = [list(x) for x in outline(rel, text)]
                    except Exception:  # noqa: BLE001 – eine sonderbare Datei darf nie das ganze Projekt sperren
                        ol = []
                    self._outline_cache[digest] = ol
                self.files[rel] = FileEntry(rel, st.st_size, st.st_mtime, digest, text.count("\n") + 1, ol)
                anders.append(rel)
                if e:
                    changed += 1
                else:
                    added += 1
            self.andere = sorted(p for p in andere if (n := p.rsplit("/", 1)[-1].lower()) != "thumbs.db"
                                 and not n.startswith((".", "~$")))
            for rel in list(self.files):
                if rel not in seen:
                    del self.files[rel]
                    anders.append(rel)
                    removed += 1
            if changed or added or removed:
                self.version += 1
        self.indexed = True
        self.last_index_ms = (time.perf_counter() - t0) * 1000
        if anders:
            from . import sprachserver       # lädt selbst dieses Modul
            sprachserver.nachziehen(self.root, anders)
        if changed or added or removed:
            try:
                self.save_cache()
            except OSError:
                pass
        return {"files": len(self.files), "changed": changed, "added": added,
                "removed": removed, "ms": round(self.last_index_ms)}

    # ---------- Zugriff ----------
    def resolve(self, rel: str) -> Path:
        rel = rel.strip().replace("\\", "/")
        while rel.startswith("./"):
            rel = rel[2:]
        if rel in (".", ""):
            rel = ""
        # Modelle setzen oft den Projektordner davor („js_lru/speicher.js“ im Projekt js_lru). Gibt es
        # keinen Unterordner dieses Namens, ist der Projektordner selbst gemeint.
        first, sep, rest = rel.partition("/")
        if sep and rest and first.lower() == self.root.name.lower() and not (self.root / first).exists():
            rel = rest
        text = rel.replace("/", "\\")
        if netzpfad(rel, self.root) or _WINDOWS and (
                _LAUFWERK_RELATIV.match(text) or any(_GERAET.fullmatch(t) for t in text.split("\\"))):
            raise ValueError(sprache.t("Pfad liegt außerhalb des Projekts: {0}", rel))
        if not self._innen(rel, {}):
            raise ValueError(sprache.t("Pfad liegt außerhalb des Projekts: {0}", rel))
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError(sprache.t("Pfad liegt außerhalb des Projekts: {0}", rel))
        if sperre.gesperrt(self.root, rel) or sperre.ordner_von(p):      # auch über eine Verknüpfung
            raise ValueError(sperre.meldung())
        return p

    def _innen(self, rel: str, bekannt: dict[str, bool], tiefe: int = 0) -> bool:
        """Bleibt dieser Pfad im Projekt, auch wenn Verknüpfungen darin vorkommen? Folgt ihnen Schritt für Schritt, damit
        ein Ziel im Netz gar nicht erst angefasst wird. bekannt: Ergebnisse je Ordner. """
        try:
            rel = os.path.relpath(rel, self.root) if os.path.isabs(rel) else rel
        except ValueError:                                       # anderes Laufwerk: prüft resolve
            return True
        teil = ""
        for name in os.path.normpath(rel).replace(os.sep, "/").split("/"):
            teil = f"{teil}/{name}" if teil else name
            if name == "..":
                return True                                      # verlässt den Ordner: lehnt resolve ab
            if teil not in bekannt:
                p = self.root / teil
                try:
                    st = os.lstat(p)
                except OSError:                                  # gibt es (noch) nicht
                    return True
                link = stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == 0xA0000003      # Junction
                bekannt[teil] = not link or self._ziel_innen(p, bekannt, tiefe)
            if not bekannt[teil]:
                return False
        return True

    def _ziel_innen(self, link: Path, bekannt: dict[str, bool], tiefe: int) -> bool:
        try:
            ziel = os.readlink(link)
        except (OSError, ValueError):
            return False
        ziel = re.sub(r"^\\\\\?\\(?=[A-Za-z]:)", "", ziel)               # Windows liest „\\?\C:\…“
        if tiefe > 20 or netzpfad(ziel, self.root):
            return False
        voll = os.path.normpath(os.path.join(link.parent, ziel))
        try:
            rel = os.path.relpath(voll, self.root)
        except ValueError:                                       # anderes Laufwerk
            return False
        if rel != ".." and not rel.startswith(".." + os.sep):
            return self._innen(rel.replace(os.sep, "/"), bekannt, tiefe + 1)
        p = Path(voll).resolve()                                 # anders geschriebener Weg ins Projekt?
        return p == self.root or self.root in p.parents

    def resolve_schreiben(self, rel: str) -> Path:
        """Wie resolve, für alles, was Dateien anlegt, ändert, verschiebt oder löscht: nie im Ordner .git (auch nicht in
        einem Unterprojekt). Dort legte ein Eintrag fest, welche Programme git startet."""
        p = self.resolve(rel)
        if gitsicher.im_git_ordner(rel) or gitsicher.im_git_ordner(p.relative_to(self.root)):
            raise ValueError(sprache.t("Der Ordner .git ist gesperrt: Dateien darin ändert nur git selbst. (.git is off limits for the file "
                             "tools. If the user wants a git setting changed, use run_command with git config.)"))
        self._loesen(p)
        return p

    @staticmethod
    def _loesen(p: Path) -> None:
        """Harte Verknüpfung trennen: Die Datei könnte auch unter einem Namen außerhalb des Projekts stehen und würde dort
        mit geändert. Danach gehört der Inhalt nur noch diesem Eintrag."""
        try:
            st = os.lstat(p)
            if st.st_nlink < 2 or not stat.S_ISREG(st.st_mode):
                return
            fd, tmp = tempfile.mkstemp(prefix=".aica-", dir=p.parent)
        except OSError:
            return
        os.close(fd)
        try:
            shutil.copy2(p, tmp)
            os.replace(tmp, p)
        except OSError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise ValueError(sprache.t("Die Datei hat einen zweiten Namen (harte Verknüpfung) und ließ sich davon nicht trennen: {0}", e)) from None

    def rel(self, p: Path) -> str:
        return p.resolve().relative_to(self.root).as_posix()

    def outline_text(self, rel: str) -> str:
        e = self.files.get(rel)
        if not e or not e.outline:
            return ""
        return render_outline([tuple(x) for x in e.outline])

    def outline_range(self, rel: str, start: int, end: int, limit: int = 0) -> str:
        """Gliederung nur für einen Zeilenbereich, auf Wunsch gekappt (ganze Zeilen)."""
        e = self.files.get(rel)
        text = render_outline([tuple(x) for x in (e.outline if e else None) or [] if start <= x[0] <= end])
        if limit and len(text) > limit:
            text = text[:limit].rsplit("\n", 1)[0] + "\n  …"
        return text

    def _csproj_text(self, rel: str) -> str:
        try:
            return (self.root / rel).read_text(encoding="utf-8-sig", errors="replace")[:20000]
        except OSError:
            return ""

    def _dotnet_buildable(self) -> bool:
        """Nur SDK-Projekte lassen sich mit `dotnet build` bauen. Alte Projekte (.NET Framework, VSTO/Office-Add-ins)
        brauchen MSBuild aus Visual Studio – `dotnet build` scheitert dort immer."""
        projs = [p for p in self.files if p.endswith(".csproj")]
        return bool(projs) and all(self._dotnet_sdk(p) for p in projs)

    def _dotnet_sdk(self, rel: str) -> bool:
        text = self._csproj_text(rel)
        return bool(re.search(r"<Project[^>]*\bSdk=", text)) and not braucht_visual_studio(text)

    def _dotnet_test_projects(self) -> list[str]:
        """Testprojekte, die sich einzeln mit `dotnet test` starten lassen, obwohl daneben ein altes Projekt liegt: sie
        und alles, worauf sie verweisen, sind SDK-Projekte. Gesehen 24.12.2026: Neben einem Excel-Add-in liegen Kern und
        Tests als SDK-Projekte. Die App hielt das für ein Projekt ohne Tests und verlangte einen Selbsttest."""
        def baubar(rel: str, gesehen: set[str]) -> bool:
            if rel in gesehen:
                return True
            gesehen.add(rel)
            if not self._dotnet_sdk(rel):
                return False
            refs = re.findall(r"<ProjectReference[^>]*\bInclude=\"([^\"]+)\"", self._csproj_text(rel))
            return all(baubar(posixpath.normpath(posixpath.join(posixpath.dirname(rel), r.replace("\\", "/"))), gesehen)
                       for r in refs)
        return sorted(p for p in self.files if p.endswith(".csproj") and self._is_dotnet_test(p) and baubar(p, set()))

    def _dotnet_cmd(self, verb: str, extra: str = "") -> str:
        """`dotnet test`/`dotnet build` findet ohne Ziel nur eine Projektmappe oder ein Projekt direkt im Ordner.
        Liegen die Projekte in Unterordnern (gesehen 18.12.2026: Rechner/ und Rechner.Tests/), braucht es das Ziel
        ausdrücklich – sonst MSB1003 und die Ergebniskarte zeigt Rot, obwohl alles stimmt."""
        from .testbefehl import UNSICHER
        top = sorted(p.name for p in self.root.iterdir()
                     if p.is_file() and p.suffix.lower() in (".sln", ".slnx") and not UNSICHER.search(p.name)) if self.root.is_dir() else []
        root_proj = [p for p in self.files if "/" not in p and p.endswith(".csproj")]
        if len(top) == 1 or (not top and len(root_proj) == 1):
            return f"dotnet {verb}{extra}"
        if top:                                    # mehrere Projektmappen: dotnet bräuchte eine Auswahl
            return f'dotnet {verb} "{top[0]}"{extra}'
        projs = sorted(p for p in self.files if p.endswith(".csproj") and not UNSICHER.search(p))
        if verb == "test":
            projs = [p for p in projs if self._is_dotnet_test(p)]
        if not projs:
            return f"dotnet {verb}{extra}"
        return " && ".join(f'dotnet {verb} "{p}"{extra}' for p in projs)

    def _is_dotnet_test(self, rel: str) -> bool:
        return bool(re.search(r"test", rel.rsplit("/", 1)[-1], re.I)) or bool(re.search(
            r"Microsoft\.NET\.Test\.Sdk|xunit|nunit|MSTest", self._csproj_text(rel), re.I))

    def _has(self, *names: str) -> bool:
        return any((self.root / n).exists() for n in names)

    def _gradle(self) -> str:
        if (self.root / ("gradlew.bat" if os.name == "nt" else "gradlew")).exists():
            return "gradlew" if os.name == "nt" else "./gradlew"
        return "gradle"

    def _maven(self) -> str:
        if (self.root / ("mvnw.cmd" if os.name == "nt" else "mvnw")).exists():
            return "mvnw" if os.name == "nt" else "./mvnw"
        return "mvn"

    def _package_json(self) -> dict | None:
        try:
            return json.loads((self.root / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def detect_test_command(self, erkannt: bool = False) -> str | None:
        """erkannt: nur was die App selbst findet, ohne den vom Nutzer festgelegten Befehl."""
        from . import testbefehl
        if not erkannt and (eigener := testbefehl.eigener(self.quelle or self.root)):
            return eigener
        base = self._detect_test_base()
        teile = testbefehl.tests_in_unterordnern(self.root, self.files, self._rust_has_tests, bool(base))
        base = " && ".join(([base] if base else []) + teile) or None
        from . import pruefungen                       # bleibende Prüfungen (Sprint 12, T1/T2) laufen mit
        extra = pruefungen.command(self.root)
        return f"{base} && {extra}" if base and extra else base or extra

    def _detect_test_base(self) -> str | None:
        r = self.root
        pkg = self._package_json()
        if pkg is not None:
            script = (pkg.get("scripts") or {}).get("test", "")
            # npm init legt "echo \"Error: no test specified\" && exit 1" an – das ist kein Test
            if script and "no test specified" not in script:
                return "npm test"
            if any(re.search(r"\.(test|spec)\.(c|m)?js$", p) or re.search(r"(^|/)test/[^/]+\.(c|m)?js$", p)
                   for p in self.files):
                return "node --test"
        # Nur echte Tests zählen: „cargo test“ ohne einen einzigen #[test] ist grün, prüft aber nichts (Sprint 9, C4)
        if self._has("Cargo.toml") and self._rust_has_tests():
            return "cargo test"
        if self._has("go.mod") and any(p.endswith("_test.go") for p in self.files):
            return "go test ./..."
        from . import cmake
        if mit_ctest := cmake.testen(r, self.files):
            return mit_ctest
        java_tests = any(re.search(r"(^|/)src/test/", p) for p in self.files)
        if self._has("pom.xml") and java_tests:
            return f"{self._maven()} -q test"
        if self._has("build.gradle", "build.gradle.kts") and java_tests:
            return f"{self._gradle()} test"
        from . import plugins
        if vom_plugin := plugins.testbefehl(r, self.files, self.plugins_aus()):
            return vom_plugin
        if self._dotnet_buildable() and any(self._is_dotnet_test(p) for p in self.files if p.endswith(".csproj")):
            return self._dotnet_cmd("test")
        if einzeln := self._dotnet_test_projects():
            return " && ".join(f'dotnet test "{p}"' for p in einzeln)
        if self._has("composer.json") or self._has("phpunit.xml", "phpunit.xml.dist"):
            try:
                comp = json.loads((r / "composer.json").read_text(encoding="utf-8")) if self._has("composer.json") else {}
            except (OSError, ValueError):
                comp = {}
            if "test" in (comp.get("scripts") or {}):
                return "composer test"
            if self._has("phpunit.xml", "phpunit.xml.dist") or any(p.endswith("Test.php") for p in self.files):
                return str(Path("vendor/bin/phpunit")) if self._has("vendor/bin/phpunit") else "phpunit"
        py_tests = [p for p in self.files if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", p)]
        if (r / "pytest.ini").exists() or (r / "conftest.py").exists():
            return "python -m pytest -q"
        if py_tests:
            # Reine unittest-Tests laufen ohne zusätzliches Paket – pytest ist oft nicht installiert
            uses_unittest = False
            for p in py_tests[:20]:
                try:
                    src = (r / p).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if re.search(r"^[ \t]*(import pytest|from pytest\b)|@pytest\.", src, re.MULTILINE):
                    return "python -m pytest -q"
                if not re.search(r"^[ \t]*(import unittest|from unittest\b)", src, re.MULTILINE):
                    return "python -m pytest -q"     # einfache assert-Tests brauchen pytest
                uses_unittest = True
            if uses_unittest:
                return "python -m unittest"
            return "python -m pytest -q"
        return None

    def _rust_has_tests(self, ordner: str = "") -> bool:
        vor = f"{ordner}/" if ordner else ""
        if any(p.startswith(vor + "tests/") and p.endswith(".rs") for p in self.files):
            return True
        for p in [p for p in self.files if p.startswith(vor) and p.endswith(".rs")][:200]:
            try:
                if "#[test]" in (self.root / p).read_text(encoding="utf-8", errors="replace"):
                    return True
            except OSError:
                continue
        return False

    def detect_check_command(self, settings=None) -> str | None:
        """Übersetzen ohne Tests – die Selbstprüfung für Projekte ohne Tests (findet Syntax- und Typfehler).
        settings: sagen, welche Plugins ausgeschaltet sind."""
        if self._has("tsconfig.json"):
            return "npx --no-install tsc --noEmit"
        if self._has("Cargo.toml"):
            return "cargo check -q"
        if self._has("go.mod"):
            return "go vet ./..."
        if self._has("pom.xml"):
            return f"{self._maven()} -q compile"
        if self._has("build.gradle", "build.gradle.kts"):
            return f"{self._gradle()} classes"
        if self._dotnet_buildable():
            return self._dotnet_cmd("build", " -nologo -v q")
        from . import plugins                          # erst hier: Die Plugins laden Teile des Kerns
        if befehl := plugins.pruefbefehl(self.root, settings if settings is not None else {}):
            return befehl
        from . import cmake, testbefehl
        if befehl := cmake.bauen(self.root, self.files):
            return befehl
        if teile := testbefehl.pruefen_in_unterordnern(self.files):
            return " && ".join(teile)
        if any(p.endswith(".py") for p in self.files):
            return 'python -m compileall -q -x "(venv|node_modules|\\.git)" .'
        return None

    def verify_command(self, settings=None) -> tuple[str, str] | None:
        """(Befehl, Art) für die Selbstprüfung nach Änderungen: Tests, sonst Übersetzen."""
        t = self.detect_test_command()
        if t:
            return t, "tests"
        c = self.detect_check_command(settings)
        return (c, "build") if c else None

    def related_sources(self, test_paths: list[str], limit: int = 6) -> list[str]:
        """Programmdateien, die die angegebenen Testdateien prüfen – sprachübergreifend.

        Python: Importe. JavaScript/TypeScript: relative import/require. Alle Sprachen: gleicher Name ohne
        Test-Kennzeichen (FooTest.java → Foo.java, foo_test.go → foo.go, foo.test.ts → foo.ts). Go: das Paket
        im selben Ordner. Rust: Integrationstests prüfen src/lib.rs."""
        files = self.files
        fileset = set(files)
        out: list[str] = []

        def add(p: str):
            if p in fileset and p not in out and p not in test_paths and not is_test_path(p):
                out.append(p)

        stems: dict[str, list[str]] = {}
        for p in files:
            stems.setdefault(Path(p).stem.split(".")[0].lower(), []).append(p)
        for t in test_paths:
            try:
                src = (self.root / t).read_text(encoding="utf-8", errors="replace")
            except OSError:
                src = ""
            folder = t.rsplit("/", 1)[0] if "/" in t else ""
            ext = Path(t).suffix
            if ext == ".py":
                for m in re.finditer(r"^[ \t]*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", src, re.MULTILINE):
                    mod = (m.group(1) or m.group(2)).replace(".", "/")
                    for cand in (mod + ".py", mod + "/__init__.py"):
                        add(cand)
            if ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
                for m in re.finditer(r"""(?:\bfrom\s+|\brequire\(\s*|\bimport\(\s*|^\s*import\s+)['"](\.{1,2}/[^'"]+)['"]""",
                                     src, re.MULTILINE):
                    base = os.path.normpath(os.path.join(folder, m.group(1))).replace("\\", "/")
                    for e in ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.js"):
                        if base + e in fileset:
                            add(base + e)
                            break
            if ext == ".rs" and t.startswith("tests/"):
                add("src/lib.rs")
                add("src/main.rs")
            if ext == ".go":
                for p in files:
                    if p.endswith(".go") and (p.rsplit("/", 1)[0] if "/" in p else "") == folder:
                        add(p)
            base = test_base_name(t)
            if base:
                same = [p for p in stems.get(base.lower(), []) if Path(p).suffix == ext] or stems.get(base.lower(), [])
                for p in same:
                    add(p)
        return out[:limit]

    # ---------- Detailstufen-Karte (F1) ----------
    def repo_map(self, budget_chars: int, focus_terms: list[str] | None = None,
                 boost: set[str] | None = None) -> str:
        """Projektkarte unter einem festen Zeichenbudget.

        Wichtige Dateien bekommen ihre Übersicht, der Rest nur den Pfad
        (gruppiert nach Ordner). Ohne focus_terms ist das Ergebnis stabil,
        solange sich das Projekt nicht ändert (wichtig für den Prompt-Cache).
        """
        with self.lock:
            entries = list(self.files.values())
        terms = [t.lower() for t in (focus_terms or []) if len(t) >= 3]
        boost = boost or set()

        def score(e: FileEntry) -> float:
            s = 0.0
            low = e.path.lower()
            depth = low.count("/")
            s += max(0, 3 - depth) * 0.5
            if e.outline:
                s += min(len(e.outline), 30) / 10
            name = low.rsplit("/", 1)[-1]
            if name.startswith(("readme", "main", "app", "index", "__init__", "server", "lib")):
                s += 1.5
            if "test" in low:
                s -= 0.5
            for t in terms:
                if t in low:
                    s += 6
                if e.outline and any(t in str(x[1]).lower() for x in e.outline):
                    s += 3
            if e.path in boost:
                s += 10
            return s

        ranked = sorted(entries, key=lambda e: (-score(e), e.path))
        namen = self._nur_namen(terms, int(budget_chars * 0.15))
        budget_chars -= len(namen)
        head = f"{len(entries)} Dateien" + (f", dazu {len(self.andere)} ohne lesbaren Text" if namen else "") + ".\n"
        out = [head]
        used = len(head)
        detailed = set()
        for e in ranked:
            if not e.outline:
                continue
            block = f"\n## {e.path} ({e.lines} Zeilen)\n{render_outline([tuple(x) for x in e.outline[:40]])}\n"
            if len(e.outline) > 40:
                block += f"      … {len(e.outline) - 40} weitere Einträge\n"
            if used + len(block) > budget_chars * 0.8:
                continue
            out.append(block)
            used += len(block)
            detailed.add(e.path)
        rest = sorted(e.path for e in entries if e.path not in detailed)
        if rest:
            groups: dict[str, list[str]] = {}
            for p in rest:
                d, _, f = p.rpartition("/")
                groups.setdefault(d or ".", []).append(f)
            lines = ["\n## Weitere Dateien"]
            for d, fs in sorted(groups.items()):
                line = f"{d}/: " + ", ".join(fs[:25]) + (f", … (+{len(fs) - 25})" if len(fs) > 25 else "")
                if used + len(line) > budget_chars:
                    lines.append(f"… und {len(rest)} Dateien in weiteren Ordnern (mit search finden)")
                    break
                lines.append(line)
                used += len(line) + 1
            out.append("\n".join(lines))
        return "".join(out) + namen

    def _nur_namen(self, terms: list[str], budget: int) -> str:
        """Dateien, die es gibt, die sich aber nicht als Text zeigen lassen. Gesehen 31.12.2026: Ohne ihre Namen hielt
        ein Modell eine vorhandene Excel-Datei für nicht vorhanden."""
        if not self.andere:
            return ""
        reihe = sorted(self.andere, key=lambda p: (not any(t in p.lower() for t in terms),
                                                   not p.lower().endswith(DATEN_EXT), p.count("/"), p))
        groups: dict[str, list[str]] = {}
        used = n = 0
        for p in reihe:
            d, _, f = p.rpartition("/")
            kosten = len(f) + 2 + (0 if (d or ".") in groups else len(d) + 4)
            if used + kosten > budget and n:
                break
            groups.setdefault(d or ".", []).append(f)
            used += kosten
            n += 1
        lines = ["\n\n## Vorhanden, aber kein lesbarer Text oder zu groß (nur Namen)"]
        lines += [f"{d}/: " + ", ".join(fs) for d, fs in groups.items()]
        if n < len(reihe):
            lines.append(f"… und {len(reihe) - n} weitere solche Dateien")
        return "\n".join(lines)

    def deps(self):
        """Abhängigkeits-Index (wer importiert/ruft wen) – beim ersten Zugriff aufgebaut, danach nur nachgezogen."""
        if self._deps is None:
            from .abhaengigkeiten import DepIndex
            self._deps = DepIndex(self)
        return self._deps

    def used_by(self, rel: str, only: set[str] | None = None) -> list[tuple[str, int, str]]:
        """Direkt abhängige Stellen einer Datei: [(Datei, Zeile, Beschreibung)]. Nie ein Fehler nach außen."""
        try:
            return self.deps().dependents(rel, only)
        except Exception:  # noqa: BLE001 – Zusatzinformation, darf das Lesen nie stören
            return []

    def find_symbol(self, name: str, limit: int = 30, ignore_case: bool | None = None) -> list[tuple[str, int, str]]:
        """Sucht Deklarationen in den gebackenen Übersichten (ohne Dateien zu lesen)."""
        if ignore_case is None:
            ignore_case = name.islower()
        pat = re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE if ignore_case else 0)
        hits = []
        with self.lock:
            for e in self.files.values():
                for ln, txt in e.outline or []:
                    if pat.search(txt):
                        hits.append((e.path, ln, txt.strip()))
        hits.sort(key=lambda h: (0 if re.search(r"\b(def|class|fn|func|function|struct|interface|type)\s+" + re.escape(name) + r"\b", h[2]) else 1, h[0]))
        return hits[:limit]


# ---------------------------------------------------------------- Git-Stand fürs Umgebungsfeld
_GIT_CACHE: dict[str, tuple[float, dict | None]] = {}


def git_info(root: Path) -> dict | None:
    """Zweig und Zahl der offenen Änderungen; höchstens alle 5 s neu (git status kann dauern)."""
    import time as _t
    key = str(root)
    hit = _GIT_CACHE.get(key)
    if hit and _t.time() - hit[0] < 5:
        return hit[1]
    info = None
    if (Path(root) / ".git").exists():
        try:
            br = gitsicher.run(["rev-parse", "--abbrev-ref", "HEAD"], root, text=True, timeout=5)
            if br.gesperrt:                      # dem Ordner noch nicht vertraut: wie ein Projekt ohne Git
                _GIT_CACHE[key] = (_t.time(), None)
                return None
            br = br.stdout.strip()
            st = gitsicher.run(["status", "--porcelain"], root, text=True, timeout=10).stdout
            lines = [x for x in st.splitlines() if x.strip()]
            info = {"branch": br or None, "changed": len(lines),
                    "files": [x[3:] for x in lines[:12]], "remote": None, "github": None,
                    "ahead": None, "behind": None}
            lg = gitsicher.run(["log", "-1", "--format=%h%x00%ct%x00%s"], root, text=True, timeout=5)
            if lg.returncode == 0 and lg.stdout.count("\0") == 2:
                h, t, subj = lg.stdout.strip().split("\0")
                info["last"] = {"hash": h, "time": int(t), "subject": subj[:200]}
            rm = gitsicher.run(["remote", "get-url", "origin"], root, text=True, timeout=5)
            if rm.returncode == 0 and rm.stdout.strip():
                url = rm.stdout.strip()
                info["remote"] = _strip_credentials(url)
                m = re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
                info["github"] = m.group(1) if m else None
                if m:                                              # Fork: Pull-Requests liegen meist im Original
                    up = gitsicher.run(["remote", "get-url", "upstream"], root, text=True, timeout=5)
                    info["upstream"] = up.returncode == 0 and up.stdout.strip() not in ("", url)
                push = gitsicher.push_anzeige(Path(root), br)      # lädt es woandershin hoch, als es abruft?
                info["push"] = push["ziele"] if push["anders"] else []
                ab = gitsicher.run(["rev-list", "--left-right", "--count", "HEAD...@{upstream}"], root, text=True, timeout=5)
                if ab.returncode == 0 and len(ab.stdout.split()) == 2:
                    info["ahead"], info["behind"] = (int(x) for x in ab.stdout.split())
                from .github import default_branch     # spät importiert (github importiert project)
                info["default_branch"] = default_branch(Path(root))
        except (OSError, subprocess.SubprocessError):
            info = None
    _GIT_CACHE[key] = (_t.time(), info)
    return info


_KARTE_CACHE: dict[str, tuple[float, dict | None]] = {}


def git_karte(root: Path) -> dict | None:
    """Einträge in den Git-Einstellungen des Projekts, denen der Nutzer erst zustimmen muss (höchstens alle 5 s neu)."""
    key = str(root)
    hit = _KARTE_CACHE.get(key)
    if hit and time.time() - hit[0] < 5:
        return hit[1]
    try:
        k = gitsicher.karte(root)
    except (OSError, subprocess.SubprocessError):
        k = None
    _KARTE_CACHE[key] = (time.time(), k)
    return k


def git_info_reset(root: Path) -> None:
    _GIT_CACHE.pop(str(root), None)
    _KARTE_CACHE.pop(str(root), None)


def _strip_credentials(url: str) -> str:
    """Zugangsdaten in einer Remote-Adresse (https://user:token@…) nie anzeigen."""
    return re.sub(r"^(https?://)[^/@]+@", r"\1", url)


# ---------------------------------------------------------------- Testdateien erkennen
_TEST_NAME = re.compile(r"(^test_|_test\.|\.test\.|\.spec\.|^tests?\.|_tests?\.|^conftest\.py$)", re.IGNORECASE)
_TEST_CAMEL = re.compile(r"[a-z0-9](Tests?|Spec|IT)\.\w+$")


def is_test_path(rel: str) -> bool:
    """Testdatei? Für alle gängigen Sprachen (test_x.py, x_test.go, x.test.ts, FooTest.java, FooTests.cs …).
    Groß-/Kleinschreibung zählt bei FooTest, damit latest.py oder contest.js nicht als Test gelten."""
    rel = rel.replace("\\", "/")
    name = rel.rsplit("/", 1)[-1]
    if _TEST_NAME.search(name) or _TEST_CAMEL.search(name):
        return True
    low = "/" + rel.lower()
    return any(d in low for d in ("/tests/", "/test/", "/__tests__/", "/spec/"))


def test_base_name(rel: str) -> str | None:
    """Name der geprüften Datei ohne Test-Kennzeichen: FooTest.java → Foo, test_foo.py → foo."""
    name = rel.replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.split(".")[0]
    for pat in (r"^test_(.+)$", r"^(.+?)_tests?$", r"^(.+?)(?:Tests?|Spec|IT)$"):
        m = re.match(pat, stem)
        if m:
            return m.group(1)
    if re.search(r"\.(test|spec)\.", name):
        return stem
    return None


_FAIL_PATTERNS = [
    re.compile(r"^(?:FAIL|ERROR|FAILED)[: ]+(\S+)", re.MULTILINE),          # Python unittest / pytest
    re.compile(r"^\s*--- FAIL: (\S+)", re.MULTILINE),                         # Go
    re.compile(r"^test (\S+) \.\.\. FAILED", re.MULTILINE),                   # Rust
    re.compile(r"^\s*(?:●|✕|×)\s+(.+?)\s*$", re.MULTILINE),                   # Jest / Vitest
    re.compile(r"^not ok \d+ - (.+?)\s*$", re.MULTILINE),                      # node --test (TAP)
    re.compile(r"^\s*\u2716 (.+?) \(\d", re.MULTILINE),                         # node --test (spec)
    re.compile(r"^\s*(?:Failed|Fehler|Fehlerhaft) (\S.*?) \[[^\]\n]*\]\s*$", re.MULTILINE),     # dotnet test (Windows: deutsch)
    re.compile(r"^\[xUnit\.net [\d:.]+\]\s+(\S.*?) \[FAIL\]", re.MULTILINE),               # dotnet test (xUnit)
    re.compile(r"^\[ERROR\]\s+(\w[\w.$]*[.#]\w+)(?::\d+)?", re.MULTILINE),     # Maven Surefire
    re.compile(r"^\d+\) (\S+::\S+)", re.MULTILINE),                            # PHPUnit
]


_NETZFEHLER = re.compile(
    r"status(?: ?code)?:? (?:429|502|503|504)\b|\b(?:HTTP|Error:?) (?:429|502|503|504)\b|\b(?:ECONNRESET|ECONNABORTED|ETIMEDOUT|ENOTFOUND|EAI_AGAIN|"
    r"ENETUNREACH|EHOSTUNREACH|UND_ERR_CONNECT_TIMEOUT)\b|too many requests|rate limit exceeded|socket hang up|"
    r"temporary failure in name resolution|getaddrinfo failed|NameResolutionError", re.I)


def netzfehler(ausgabe: str) -> str:
    """Erste Zeile, die nach einer Störung im Internet aussieht, sonst „“. Ob die Tests nur daran scheitern, sagt das nicht."""
    m = _NETZFEHLER.search(ausgabe)
    if not m:
        return ""
    return ausgabe[ausgabe.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0].strip()[:200]


def failing_tests(output: str, limit: int = 4) -> list[str]:
    """Namen fehlschlagender Tests aus der Ausgabe gängiger Testwerkzeuge."""
    names: list[str] = []
    for pat in _FAIL_PATTERNS:
        for m in pat.finditer(output):
            n = m.group(1).strip()
            if n and n not in names and not n.startswith(("Tests", "Test Suites")):
                names.append(n)
    return names[:limit]
