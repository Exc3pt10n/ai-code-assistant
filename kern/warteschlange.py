"""A3: Aufgaben-Warteschlange – Aufträge laufen nacheinander, in Git-Projekten jeder auf einem eigenen Zweig.

Es wird nichts hochgeladen: Zweige und Commits bleiben lokal. Nach jedem Auftrag geht es zurück auf den
Ausgangszweig, so beginnt jeder Auftrag vom selben Stand und lässt sich einzeln prüfen und zusammenführen.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from . import github, gitsicher, herkunft, sprache, zweigname

FALLBACK_NAME = "AI Code Assistant"
FALLBACK_MAIL = "ai-code-assistant@localhost"


def _git(root: Path, *args: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = gitsicher.run(["-c", "core.quotepath=false", "--no-pager", *args], root, timeout=timeout,
                          umgebung={"GIT_PAGER": "cat", "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def title(text: str) -> str:
    first = (text or "").strip().splitlines()[0] if (text or "").strip() else sprache.t("Auftrag")
    return first[:80] + ("…" if len(first) > 80 else "")


def branch_ready(root: Path) -> tuple[str | None, str]:
    """(Ausgangszweig, Grund). Ausgangszweig None: ohne eigenen Zweig arbeiten, Grund sagt warum."""
    root = Path(root)
    if not (root / ".git").exists():
        return None, sprache.t("kein Git-Projekt")
    code, head = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if code or not head or head == "HEAD":
        return None, sprache.t("kein Zweig ausgecheckt (oder noch kein Commit)")
    code, st = _git(root, "status", "--porcelain")
    if code:
        return None, sprache.t("Git-Status nicht lesbar")
    if st.strip():
        return None, sprache.t("es gibt ungespeicherte Änderungen im Projekt")
    return head, ""


def start(root: Path, base: str, text: str, nr: int) -> tuple[str | None, str]:
    """Neuen Zweig vom Ausgangszweig anlegen und auschecken: (Zweigname, Fehler)."""
    root = Path(root)
    name = f"task/{time.strftime('%Y%m%d-%H%M')}-{nr}-{zweigname.neu(text)}"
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


def finish(root: Path, base: str, branch: str, text: str, modelle=None) -> tuple[str | None, str]:
    """Änderungen auf dem Auftragszweig festhalten und zurück zum Ausgangszweig: (Commit, Fehler)."""
    root = Path(root)
    commit = None
    _git(root, "add", "-A")
    github.entmerken(root, lambda args: _git(root, *args)[1])
    code, st = _git(root, "diff", "--cached", "--name-only")
    if not code and st.strip():
        who = []
        if _git(root, "config", "user.name")[0] or _git(root, "config", "user.email")[0]:
            who = ["-c", f"user.name={FALLBACK_NAME}", "-c", f"user.email={FALLBACK_MAIL}"]
        nachricht = sprache.t("Auftrag: {0}\n\n{1}", title(text), text[:4000])
        if modelle is not None:                     # Hinweis auf App und KI-Modell (Einstellung „herkunft“)
            nachricht = herkunft.unter_commit(nachricht, modelle)
        code, out = _git(root, *who, "commit", "-q", "--no-verify", "-m", nachricht)
        if code:
            return None, sprache.t("Commit fehlgeschlagen: ") + out[-300:]
        commit = _git(root, "rev-parse", "--short", "HEAD")[1] or None
    else:                                           # nichts mehr offen: hat das Modell selbst committet?
        code, n = _git(root, "rev-list", "--count", f"{base}..{branch}")
        if code:
            return None, sprache.t("Der Zweig ließ sich nicht prüfen: ") + n[-300:]
        if n != "0":
            commit = _git(root, "rev-parse", "--short", branch)[1] or None
    code, out = _git(root, "switch", base)
    if code:
        return commit, sprache.t("Zurück auf {0} fehlgeschlagen: ", base) + out[-300:]
    if commit is None:
        _git(root, "branch", "-D", branch)          # nichts geändert: leeren Zweig nicht liegen lassen
    return commit, ""
