"""Fremde GitHub-Projekte zum Lesen holen (Sprint 16, D2).

Steht im freien Chat ein Link zu einem GitHub-Projekt, kann das Modell es mit `open_repository` herunterladen
(flach, nur der aktuelle Stand) und danach mit den normalen Lese-Werkzeugen durchsuchen – statt Dateien Seite
für Seite über das Internet zu holen (gesehen 19.12.2026: Keba-Adapter, 41 Schritte ohne Antwort).
Die Kopie liegt im Datenordner unter `fremde-projekte/<besitzer>__<name>` und wird nie verändert.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .config import data_dir

URL_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com[/:]([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)"
                    r"(?:\.git)?(?=$|[/#?\s])", re.IGNORECASE)
MAX_KB = 300_000            # größere Projekte nicht herunterladen (GitHub gibt die Größe in KB an)
TIMEOUT = 300


class RepoError(Exception):
    pass


def parse(url: str) -> tuple[str, str] | None:
    m = URL_RE.search(str(url or "").strip())
    if not m:
        return None
    owner, name = m.group(1), m.group(2)
    if name.lower() in ("settings", "orgs") or owner.lower() in ("orgs", "settings", "marketplace", "topics"):
        return None
    return owner, name


def target(owner: str, name: str) -> Path:
    return data_dir() / "fremde-projekte" / f"{owner}__{name}"


def info(owner: str, name: str) -> dict:
    """Größe und Sichtbarkeit über die GitHub-API; leer, wenn die Abfrage nicht klappt (z. B. Ratenlimit)."""
    from . import web
    try:
        page = web.fetch(f"https://api.github.com/repos/{owner}/{name}", max_chars=200_000)
        d = json.loads(page["text"])
        return {"size_kb": int(d.get("size") or 0), "private": bool(d.get("private")),
                "full_name": d.get("full_name") or f"{owner}/{name}", "description": d.get("description") or ""}
    except Exception:  # noqa: BLE001
        return {}


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    return subprocess.run(["git", *args], cwd=str(cwd), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=TIMEOUT, **kw)


def fetch_into(owner: str, name: str, dest: Path) -> int:
    """E2: flach in einen (leeren) Projektordner klonen. Vorhandenes bleibt, nichts wird überschrieben.
    Liefert die Zahl der Einträge, die neu im Ordner liegen."""
    if not shutil.which("git"):
        raise RepoError("Git ist nicht installiert – Einstellungen › Sprachen › Werkzeuge einrichten.")
    dest = Path(dest)
    tmp = dest.parent / f".aica-klon-{name}"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        r = _git(["clone", "--depth", "1", "--single-branch", "-q", f"https://github.com/{owner}/{name}.git",
                  str(tmp)], dest.parent)
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        raise RepoError(f"Herunterladen dauerte länger als {TIMEOUT} Sekunden.") from None
    if r.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        err = (r.stderr or r.stdout).strip()
        if re.search(r"not found|could not read Username|Authentication", err, re.I):
            raise RepoError("Das Repository gibt es nicht oder es ist privat.")
        raise RepoError("git clone fehlgeschlagen: " + err[-400:])
    moved = 0
    try:
        for item in tmp.iterdir():
            if not (dest / item.name).exists():
                shutil.move(str(item), str(dest / item.name))
                moved += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return moved


def fetch(owner: str, name: str) -> Path:
    """Flach klonen oder eine vorhandene Kopie auf den neuesten Stand bringen."""
    if not shutil.which("git"):
        raise RepoError("Git ist nicht installiert (https://git-scm.com/download/win).")
    dest = target(owner, name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{owner}/{name}.git"
    try:
        if (dest / ".git").exists():
            r = _git(["fetch", "--depth", "1", "-q", "origin", "HEAD"], dest)
            if r.returncode == 0:
                _git(["reset", "-q", "--hard", "FETCH_HEAD"], dest)
            return dest                     # ohne Netz: vorhandenen Stand lesen
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        r = _git(["clone", "--depth", "1", "--single-branch", "-q", url, str(dest)], dest.parent)
    except subprocess.TimeoutExpired:
        shutil.rmtree(dest, ignore_errors=True)
        raise RepoError(f"Herunterladen dauerte länger als {TIMEOUT} Sekunden.") from None
    if r.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        err = (r.stderr or r.stdout).strip()
        if re.search(r"not found|could not read Username|Authentication", err, re.I):
            raise RepoError("Das Repository gibt es nicht oder es ist privat.")
        raise RepoError("git clone fehlgeschlagen: " + err[-400:])
    return dest
