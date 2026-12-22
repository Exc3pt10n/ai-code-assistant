"""A3: Aufgaben-Warteschlange – Aufträge laufen nacheinander, in Git-Projekten jeder auf einem eigenen Zweig.

Es wird nichts hochgeladen: Zweige und Commits bleiben lokal. Nach jedem Auftrag geht es zurück auf den
Ausgangszweig, so beginnt jeder Auftrag vom selben Stand und lässt sich einzeln prüfen und zusammenführen.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

from .project import NO_WINDOW

FALLBACK_NAME = "AI Code Assistant"
FALLBACK_MAIL = "ai-code-assistant@localhost"


def _git(root: Path, *args: str, timeout: int = 60) -> tuple[int, str]:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat", LC_ALL="C.UTF-8")
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(k, None)
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=false",
                            "-c", f"safe.directory={Path(root).resolve().as_posix()}", "--no-pager", *args],
                           cwd=str(root), env=env, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def slug(text: str, n: int = 32) -> str:
    t = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return (t[:n].rstrip("-") or "auftrag")


def title(text: str) -> str:
    first = (text or "").strip().splitlines()[0] if (text or "").strip() else "Auftrag"
    return first[:80] + ("…" if len(first) > 80 else "")


def branch_ready(root: Path) -> tuple[str | None, str]:
    """(Ausgangszweig, Grund). Ausgangszweig None: ohne eigenen Zweig arbeiten, Grund sagt warum."""
    root = Path(root)
    if not (root / ".git").exists():
        return None, "kein Git-Projekt"
    code, head = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if code or not head or head == "HEAD":
        return None, "kein Zweig ausgecheckt (oder noch kein Commit)"
    code, st = _git(root, "status", "--porcelain")
    if code:
        return None, "Git-Status nicht lesbar"
    if st.strip():
        return None, "es gibt ungespeicherte Änderungen im Projekt"
    return head, ""


def start(root: Path, base: str, text: str, nr: int) -> tuple[str | None, str]:
    """Neuen Zweig vom Ausgangszweig anlegen und auschecken: (Zweigname, Fehler)."""
    root = Path(root)
    name = f"aufgabe/{time.strftime('%Y%m%d-%H%M')}-{nr}-{slug(text)}"
    code, out = _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}")
    k = 2
    base_name = name
    while code == 0:                       # Name schon vergeben
        name = f"{base_name}-{k}"
        k += 1
        code, out = _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}")
    code, out = _git(root, "switch", "-c", name, base)
    if code:
        return None, out[-300:]
    return name, ""


def finish(root: Path, base: str, branch: str, text: str) -> tuple[str | None, str]:
    """Änderungen auf dem Auftragszweig festhalten und zurück zum Ausgangszweig: (Commit, Fehler)."""
    root = Path(root)
    commit = None
    _git(root, "add", "-A")
    code, st = _git(root, "status", "--porcelain")
    if not code and st.strip():
        who = []
        if _git(root, "config", "user.name")[0] or _git(root, "config", "user.email")[0]:
            who = ["-c", f"user.name={FALLBACK_NAME}", "-c", f"user.email={FALLBACK_MAIL}"]
        code, out = _git(root, *who, "commit", "-q", "--no-verify", "-m", f"Auftrag: {title(text)}\n\n{text[:4000]}")
        if code:
            return None, "Commit fehlgeschlagen: " + out[-300:]
        commit = _git(root, "rev-parse", "--short", "HEAD")[1] or None
    else:                                           # nichts mehr offen: hat das Modell selbst committet?
        code, n = _git(root, "rev-list", "--count", f"{base}..{branch}")
        if code:
            return None, "Der Zweig ließ sich nicht prüfen: " + n[-300:]
        if n != "0":
            commit = _git(root, "rev-parse", "--short", branch)[1] or None
    code, out = _git(root, "switch", base)
    if code:
        return commit, f"Zurück auf {base} fehlgeschlagen: " + out[-300:]
    if commit is None:
        _git(root, "branch", "-D", branch)          # nichts geändert: leeren Zweig nicht liegen lassen
    return commit, ""
