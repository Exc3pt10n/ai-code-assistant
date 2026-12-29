"""Selbst gebaute Pakete (npm pack, vsce package, python -m build …) aus dem Projekt in einen eigenen Ordner legen.

Anlass 29.12.2026: Nach dem Bauen von iobroker.cortex-0.0.2.tgz stand am Projekt „1 offene Änderung“, und „Hochladen“ hätte
das Paket mitgenommen. Verschoben wird nur, was der Befehl gerade erzeugt hat und was Git als neue Datei zeigen würde.
Eingecheckte und per .gitignore ausgeschlossene Pakete bleiben, wo sie sind."""
from __future__ import annotations

import filecmp
import hashlib
import os
import re
import shutil
import stat
from pathlib import Path

from . import gitchat
from .config import data_dir

# Nur Bau-Befehle: Ein Paket, das jemand herunterlädt oder bewusst ins Projekt kopiert, bleibt liegen
BAUT = re.compile(r"\b(?:npm|pnpm|yarn)(?:\.cmd)?\s(?:[^|;&\n]*[\s:._-])?(?:pack|package|build|dist|release|vsix)\b|\bvsce(?:\.cmd)?\s+package\b|"
                  r"\s-m\s+build\b|\bpip3?\s+wheel\b|\bsetup\.py\b[^|;&\n]*\b(?:sdist|bdist\w*)\b|"
                  r"\b(?:uv|poetry|hatch|flit)\s+build\b|\bdotnet(?:\.exe)?\s+pack\b", re.I)
PAKET = re.compile(r"-\d+\.\d+[\w.+-]*\.(?:tgz|tar\.gz)$|\.(?:whl|vsix|nupkg)$", re.I)


def ordner(root: Path) -> Path:
    """Ablage für dieses Projekt. Der Zusatz trennt gleichnamige Projekte."""
    root = Path(root).resolve()
    return data_dir() / "pakete" / f"{root.name or 'projekt'}-{hashlib.sha256(str(root).encode('utf-8', 'replace')).hexdigest()[:6]}"


def stand(root: Path) -> dict[str, tuple[int, int]] | None:
    """Pakete, die Git als neue Dateien zeigt → (Zeit, Größe). None: kein Git oder nicht lesbar."""
    try:
        if not gitchat.is_repo(root):
            return None
        namen = gitchat.git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    except (gitchat.GitError, OSError):
        return None
    out = {}
    for rel in namen:
        if PAKET.search(rel):
            try:
                st = os.lstat(Path(root) / rel)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):                     # keine Verknüpfungen
                out[rel] = (st.st_mtime_ns, st.st_size)
    return out


def _verschieben(quelle: Path, ziel: Path) -> bool:
    """Auch auf ein anderes Laufwerk. Geht etwas schief, bleibt das Paket im Projekt."""
    tmp = ziel.with_name(ziel.name + ".neu")
    try:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(quelle, tmp)
        os.replace(tmp, ziel)
        quelle.unlink()
        return True
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def wegraeumen(root: Path, vorher: dict[str, tuple[int, int]] | None) -> dict[str, Path]:
    """Was seit `vorher` neu gebaut wurde, in die Ablage legen → {Pfad im Projekt: neuer Ort}."""
    jetzt = stand(root) if vorher is not None else None
    out: dict[str, Path] = {}
    for rel, wann in sorted((jetzt or {}).items()):
        if vorher.get(rel) == wann:
            continue
        quelle, ziel = Path(root) / rel, ordner(root) / Path(rel).name
        try:
            if ziel in out.values() and not filecmp.cmp(quelle, ziel, shallow=False):
                continue                                     # zwei verschiedene Pakete mit gleichem Namen
        except OSError:
            continue
        if _verschieben(quelle, ziel):
            out[rel] = ziel
    return out


def finden(root: Path, path: str) -> Path | None:
    """Paket aus der Ablage dieses Projekts, genannt mit vollem Pfad oder nur mit Namen."""
    p, ablage = Path(str(path).strip()), ordner(root)
    name = re.split(r"[\\/]", str(path).strip())[-1]
    if not name or name in (".", "..") or (str(p) != name and os.path.normcase(p) != os.path.normcase(ablage / name)):
        return None
    z = ablage / name
    return z if z.is_file() and not z.is_symlink() else None
