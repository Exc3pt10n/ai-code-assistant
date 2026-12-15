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
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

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


class Project:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"Ordner nicht gefunden: {root}")
        self.files: dict[str, FileEntry] = {}
        self.lock = threading.RLock()
        key = _hash_bytes(str(self.root).encode())
        self.cache_dir = data_dir() / "cache" / key
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._outline_cache: dict[str, list] = {}
        self._load_cache()
        self.is_git = (self.root / ".git").exists()
        self.indexed = False
        self.last_index_ms = 0.0
        self.version = 0  # steigt bei jeder inhaltlichen Änderung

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
                out = subprocess.run(
                    ["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=self.root,
                    capture_output=True, timeout=30, creationflags=NO_WINDOW)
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
        paths = [p for p in self._list_paths() if self._wanted(p)]
        seen = set()
        with self.lock:
            for rel in paths:
                full = self.root / rel
                try:
                    st = full.stat()
                except OSError:
                    continue
                if st.st_size > MAX_FILE_BYTES or not full.is_file():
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
                    continue
                digest = _hash_bytes(data)
                if e and e.digest == digest and e.outline is not None:
                    e.size, e.mtime = st.st_size, st.st_mtime
                    continue
                text = data.decode("utf-8", "replace")
                ol = self._outline_cache.get(digest)
                if ol is None:
                    ol = [list(x) for x in outline(rel, text)]
                    self._outline_cache[digest] = ol
                self.files[rel] = FileEntry(rel, st.st_size, st.st_mtime, digest, text.count("\n") + 1, ol)
                if e:
                    changed += 1
                else:
                    added += 1
            for rel in list(self.files):
                if rel not in seen:
                    del self.files[rel]
                    removed += 1
            if changed or added or removed:
                self.version += 1
        self.indexed = True
        self.last_index_ms = (time.perf_counter() - t0) * 1000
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
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError(f"Pfad liegt außerhalb des Projekts: {rel}")
        return p

    def rel(self, p: Path) -> str:
        return p.resolve().relative_to(self.root).as_posix()

    def outline_text(self, rel: str) -> str:
        e = self.files.get(rel)
        if not e or not e.outline:
            return ""
        return render_outline([tuple(x) for x in e.outline])

    def detect_test_command(self) -> str | None:
        r = self.root
        if (r / "package.json").exists():
            try:
                pkg = json.loads((r / "package.json").read_text(encoding="utf-8"))
                if "test" in (pkg.get("scripts") or {}):
                    return "npm test"
            except (OSError, ValueError):
                pass
        if (r / "Cargo.toml").exists():
            return "cargo test"
        if (r / "go.mod").exists():
            return "go test ./..."
        if (r / "pom.xml").exists():
            return "mvn -q test"
        if (r / "build.gradle").exists() or (r / "build.gradle.kts").exists():
            return "gradlew test" if os.name == "nt" else "./gradlew test"
        if any(p.endswith((".sln", ".csproj")) for p in self.files):
            return "dotnet test"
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
                if re.search(r"^\s*(import pytest|from pytest\b)|@pytest\.", src, re.MULTILINE):
                    return "python -m pytest -q"
                if not re.search(r"^\s*(import unittest|from unittest\b)", src, re.MULTILINE):
                    return "python -m pytest -q"     # einfache assert-Tests brauchen pytest
                uses_unittest = True
            if uses_unittest:
                return "python -m unittest"
            return "python -m pytest -q"
        return None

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
        head = f"{len(entries)} Dateien.\n"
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
        return "".join(out)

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
            br = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=root, capture_output=True,
                                text=True, timeout=5, creationflags=NO_WINDOW).stdout.strip()
            st = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True,
                                text=True, timeout=10, creationflags=NO_WINDOW).stdout
            lines = [x for x in st.splitlines() if x.strip()]
            info = {"branch": br or None, "changed": len(lines),
                    "files": [x[3:] for x in lines[:12]], "remote": None, "github": None,
                    "ahead": None, "behind": None}
            rm = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True,
                                text=True, timeout=5, creationflags=NO_WINDOW)
            if rm.returncode == 0 and rm.stdout.strip():
                url = rm.stdout.strip()
                info["remote"] = _strip_credentials(url)
                m = re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
                info["github"] = m.group(1) if m else None
                ab = subprocess.run(["git", "rev-list", "--left-right", "--count", "HEAD...@{upstream}"], cwd=root,
                                    capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
                if ab.returncode == 0 and len(ab.stdout.split()) == 2:
                    info["ahead"], info["behind"] = (int(x) for x in ab.stdout.split())
                from .github import default_branch     # spät importiert (github importiert project)
                info["default_branch"] = default_branch(Path(root))
        except (OSError, subprocess.SubprocessError):
            info = None
    _GIT_CACHE[key] = (_t.time(), info)
    return info


def git_info_reset(root: Path) -> None:
    _GIT_CACHE.pop(str(root), None)


def _strip_credentials(url: str) -> str:
    """Zugangsdaten in einer Remote-Adresse (https://user:token@…) nie anzeigen."""
    return re.sub(r"^(https?://)[^/@]+@", r"\1", url)

