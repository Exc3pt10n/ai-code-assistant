"""Sicherungspunkt vor jeder Aufgabe.

„Rückgängig“ in der Änderungskarte deckt nur Dateien ab, die das Modell selbst geschrieben hat.
Befehle (Tests, Formatierer, Skripte, git …) können aber ebenfalls Dateien verändern oder löschen.
Deshalb hält AI Code Assistant vor jeder Aufgabe den Stand aller Projektdateien fest – in einem
eigenen, versteckten Git-Speicher im Datenordner. Das Projekt (und ein eventuell vorhandenes
eigenes .git) wird dabei nicht angefasst.

Git speichert nur, was sich geändert hat; ein Sicherungspunkt kostet nach dem ersten Mal meist
nur Millisekunden. Dateien, die per .gitignore ausgeschlossen sind, und typische Bau-/Paketordner
werden nicht gesichert und beim Wiederherstellen auch nicht angefasst.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from .config import data_dir

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEEP = 120                    # (zwei je Auftrag: davor und danach) so viele Sicherungspunkte je Projekt behalten
MAX_FILES = 20000             # größere Projekte: kein Sicherungspunkt (würde zu lange dauern)
EXCLUDE = """.git/
node_modules/
.venv/
venv/
env/
__pycache__/
*.pyc
.pytest_cache/
.mypy_cache/
.tox/
dist/
build/
target/
bin/
obj/
.gradle/
.idea/
.vs/
*.log
"""
FEHLT = "nicht gesichert: "   # letzte Zeile im Sicherungspunkt: Dateien, die sich damals nicht lesen ließen
LOCK_ALT = 300                # so viele Sekunden alt ist eine Sperrdatei von git nur noch ein Rest
_LOCK = threading.Lock()
_SHA = re.compile(r"^[0-9a-f]{40}$")


class CheckpointError(Exception):
    pass


def _store(root: Path) -> Path:
    key = hashlib.sha1(str(Path(root).resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return data_dir() / "sicherungspunkte" / key


def _git(root: Path, *args: str, timeout: int = 120, check: bool = True) -> str:
    store = _store(root)
    env = dict(os.environ, GIT_DIR=str(store), GIT_WORK_TREE=str(Path(root).resolve()),
               GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_NAME="AI Code Assistant", GIT_AUTHOR_EMAIL="kern@localhost",
               GIT_COMMITTER_NAME="AI Code Assistant", GIT_COMMITTER_EMAIL="kern@localhost")
    for k in ("GIT_INDEX_FILE", "GIT_CONFIG_COUNT"):
        env.pop(k, None)
    try:
        r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.quotepath=false",
                            "-c", "core.longpaths=true", *args], cwd=str(root), env=env,
                           capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        raise CheckpointError(str(e)) from None
    if check and r.returncode:
        raise CheckpointError((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-400:])
    return r.stdout.decode("utf-8", "replace")


def _ensure(root: Path) -> None:
    store = _store(root)
    if not (store / "HEAD").exists():
        store.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", str(store)], capture_output=True, timeout=30,
                       creationflags=NO_WINDOW, check=True)
        _git(root, "config", "core.bare", "false")
        _git(root, "config", "gc.auto", "256")
    exclude = store / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    if not exclude.exists() or exclude.read_text(encoding="utf-8") != EXCLUDE:
        exclude.write_text(EXCLUDE, encoding="utf-8")


def _snapshot(root: Path) -> list[str]:
    """Jetzigen Stand vormerken. → Dateien und Ordner („teil/“), die sich nicht erfassen ließen (gesperrt …)."""
    lock = _store(root) / "index.lock"
    try:
        if time.time() - lock.stat().st_mtime > LOCK_ALT:     # Rest eines Absturzes – sonst ginge es nie wieder
            lock.unlink()
    except OSError:
        pass
    add = ["add", "-A", "--ignore-errors", "--", "."]
    try:
        _git(root, *add)
        return []
    except CheckpointError:
        pass
    # Ein Unterordner mit leerem Git-Projekt bricht „add“ ganz ab: ohne ihn noch einmal
    leer = [f for f in _git(root, "ls-files", "-o", "--exclude-standard", "-z").split("\0") if f.endswith("/")]
    if leer:
        _git(root, *add, *(":(exclude,literal)" + f for f in leer), check=False)
    return sorted({f for f in _git(root, "ls-files", "-o", "-m", "--exclude-standard", "-z").split("\0") if f})


def _unsaved(root: Path, cp: str) -> set[str]:
    """Was dieser Sicherungspunkt nicht enthält, obwohl es da war – darf beim Wiederherstellen nicht verschwinden."""
    last = _git(root, "log", "-1", "--format=%B", cp).strip().rsplit("\n", 1)[-1]
    out = set()
    if last.startswith(FEHLT):
        try:
            out = {str(f) for f in json.loads(last[len(FEHLT):])}
        except (ValueError, TypeError):
            pass
    for line in _git(root, "ls-tree", "-r", "-z", cp).split("\0"):
        if line.startswith("160000 "):               # eigenes Git-Projekt im Unterordner: Inhalt nicht gesichert
            out.add(line.split("\t", 1)[1] + "/")
    return out


def create(root: Path, label: str = "") -> str | None:
    """Sicherungspunkt anlegen; liefert seine Kennung oder None (kein git, Projekt zu groß …)."""
    root = Path(root)
    with _LOCK:
        try:
            _ensure(root)
            n = int(_git(root, "rev-list", "--count", "--all", check=False).strip() or 0)
            if n == 0:   # erster Lauf: erst grob prüfen, ob das Projekt nicht riesig ist
                count = len(_git(root, "ls-files", "-o", "--exclude-standard", "-z", timeout=60).split("\0"))
                if count > MAX_FILES:
                    return None
            fehlt = _snapshot(root)
            if len(fehlt) > 200:
                return None
            tree = _git(root, "write-tree").strip()
            commit = _git(root, "commit-tree", tree, "-m", (label or "Sicherungspunkt")
                          + ("\n\n" + FEHLT + json.dumps(fehlt) if fehlt else "")).strip()
            _git(root, "update-ref", f"refs/kern/{commit}", commit)
            _prune(root)
            return commit
        except (CheckpointError, OSError, ValueError, subprocess.SubprocessError):
            return None


def _prune(root: Path) -> None:
    refs = _git(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname)", "refs/kern/").split()
    for ref in refs[KEEP:]:
        _git(root, "update-ref", "-d", ref, check=False)


def changed(root: Path, cp: str) -> list[str]:
    """Dateien, die sich seit dem Sicherungspunkt verändert haben (geändert, neu oder gelöscht)."""
    if not _SHA.match(cp or ""):
        return []
    root = Path(root)
    with _LOCK:
        try:
            _snapshot(root)
            out = _git(root, "diff", "--cached", "--name-only", "--no-renames", "-z", cp)
        except CheckpointError:
            return []
    return [f for f in out.split("\0") if f]


def diff(root: Path, a: str, b: str | None) -> set[str]:
    """Dateien, die sich zwischen zwei Sicherungspunkten unterscheiden; b=None: der jetzige Stand."""
    if not _SHA.match(a or "") or (b is not None and not _SHA.match(b)):
        raise CheckpointError("Ungültiger Sicherungspunkt.")
    root = Path(root)
    with _LOCK:
        for cp in (a, b):
            try:
                if cp:
                    _git(root, "cat-file", "-e", cp + "^{commit}")
            except CheckpointError:
                raise CheckpointError("Dieser Sicherungspunkt ist nicht mehr vorhanden.") from None
        if b is None:
            _snapshot(root)
        out = _git(root, "diff", *(["--cached"] if b is None else []), "--name-only", "--no-renames", "-z", a, *([b] if b else []))
    return {f for f in out.split("\0") if f}


def restore(root: Path, cp: str, only: set[str] | None = None) -> list[str]:
    """Projektdateien auf den Stand des Sicherungspunkts zurücksetzen (only: nur diese). Liefert die betroffenen Dateien."""
    if not _SHA.match(cp or ""):
        raise CheckpointError("Ungültiger Sicherungspunkt.")
    root = Path(root)
    with _LOCK:
        try:
            _git(root, "cat-file", "-e", cp + "^{commit}")
        except CheckpointError:
            raise CheckpointError("Dieser Sicherungspunkt ist nicht mehr vorhanden.") from None
        _snapshot(root)
        files = [f for f in _git(root, "diff", "--cached", "--name-only", "--no-renames", "-z", cp).split("\0")
                 if f and (only is None or f in only)]
        fehlt = _unsaved(root, cp)
        files = [f for f in files if f not in fehlt and not any(f.startswith(d) or f + "/" == d for d in fehlt if d.endswith("/"))]
        if not files:
            return []
        in_cp = set(f for f in _git(root, "ls-tree", "-r", "--name-only", "-z", cp).split("\0") if f)
        # erst wiederherstellen, was es damals gab …
        restore_list = [f for f in files if f in in_cp]
        if restore_list:
            _git(root, "read-tree", cp)
            for i in range(0, len(restore_list), 200):
                _git(root, "checkout-index", "-f", "--", *restore_list[i:i + 200])
        # … dann entfernen, was erst danach entstanden ist
        for f in files:
            if f in in_cp:
                continue
            p = (root / f).resolve()
            if root.resolve() in p.parents and p.is_file():
                try:
                    p.unlink()
                    d = p.parent           # leer gewordene, neu entstandene Ordner mit aufräumen
                    while d != root.resolve() and root.resolve() in d.parents and not any(d.iterdir()):
                        d.rmdir()
                        d = d.parent
                except OSError:
                    pass
        _git(root, "read-tree", cp)
        return files
