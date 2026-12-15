"""Automatische Updates von GitHub.

Ablauf:
1. Prüfen: Versionsnummer in kern/__init__.py auf GitHub (Zweig main) lesen und mit der
   laufenden Version vergleichen.
2. Installieren: Archiv des Zweigs laden und nur die Programmdateien ersetzen. Einstellungen,
   Messdaten (Datenordner des Programms) und die Python-Umgebung (.venv) bleiben unberührt.
   Ist der Programmordner ein Git-Klon, wird stattdessen `git pull --ff-only` ausgeführt.
3. Aktiv wird die neue Version nach einem Neustart (Knopf in der Oberfläche oder nächster Start).

Für private Repositories braucht GitHub einen Zugangsschlüssel (Einstellung `github_token`,
nur Lesezugriff auf Inhalte nötig). Der Schlüssel wird nur an api.github.com geschickt.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from . import __version__

INSTALL_DIR = Path(__file__).resolve().parent.parent
# Diese Pfade gehören dem Nutzer bzw. der lokalen Installation und werden nie angefasst.
KEEP = {".venv", ".git", ".kern-fenster", "__pycache__"}
MAX_ZIP = 50 * 1024 * 1024
UPDATABLE_ROOT_FILES = {"requirements.txt", "AI Code Assistant starten.bat", "start.sh"}


class UpdateError(Exception):
    pass


def parse_version(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def _request(url: str, token: str = "", accept: str = "application/vnd.github+json", timeout: float = 20) -> bytes:
    headers = {"Accept": accept, "User-Agent": "AI-Code-Assistant-Updater", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(MAX_ZIP + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise UpdateError("kein_zugriff") from None
        raise UpdateError(f"GitHub antwortet mit Fehler {e.code}.") from None
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f"GitHub nicht erreichbar ({getattr(e, 'reason', e)}).") from None
    if len(data) > MAX_ZIP:
        raise UpdateError("Update-Archiv ist unerwartet groß.")
    return data


def check(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main") -> dict:
    """Liefert {"current", "latest", "available"}."""
    raw = _request(f"{api}/repos/{repo}/contents/kern/__init__.py?ref={branch}", token,
                   accept="application/vnd.github.raw")
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)', raw.decode("utf-8", "replace"))
    if not m:
        raise UpdateError("Versionsnummer auf GitHub nicht gefunden.")
    latest = m.group(1)
    return {"current": __version__, "latest": latest,
            "available": parse_version(latest) > parse_version(__version__)}


def is_git_checkout(root: Path = INSTALL_DIR) -> bool:
    return (root / ".git").exists()


def install(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main",
            root: Path = INSTALL_DIR) -> dict:
    """Lädt die neue Version und ersetzt die Programmdateien. Gibt {"version", "changed"} zurück."""
    if not (root / "kern" / "__init__.py").exists():
        raise UpdateError(f"Programmordner nicht erkannt: {root}")
    if is_git_checkout(root):
        r = subprocess.run(["git", "pull", "--ff-only", "-q"], cwd=root, capture_output=True, text=True,
                           timeout=120)
        if r.returncode:
            raise UpdateError("git pull fehlgeschlagen: " + (r.stderr or r.stdout).strip()[:300])
        return {"version": _local_version(root), "changed": None}

    data = _request(f"{api}/repos/{repo}/zipball/{branch}", token, timeout=120)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError("Update-Archiv ist beschädigt.") from None
    files: dict[str, bytes] = {}
    for info in zf.infolist():
        if info.is_dir():
            continue
        parts = PurePosixPath(info.filename).parts[1:]        # oberster Ordner: <owner>-<repo>-<sha>/
        if not parts or any(p in ("..", "") or p in KEEP for p in parts) or PurePosixPath(*parts).is_absolute():
            continue
        rel = "/".join(parts)
        # Nur das Programm selbst aktualisieren; Installer, Tests, Anleitung usw. gehören nicht
        # in den Installationsordner (dort liegt z. B. auch die mitgelieferte Python-Laufzeit).
        if rel.startswith("kern/") or rel in UPDATABLE_ROOT_FILES:
            files[rel] = zf.read(info)
    if "kern/__init__.py" not in files or "kern/server.py" not in files:
        raise UpdateError("Update-Archiv enthält kein AI Code Assistant.")
    new_version = re.search(r'__version__\s*=\s*["\']([^"\']+)', files["kern/__init__.py"].decode("utf-8", "replace"))

    old_req = (root / "requirements.txt").read_bytes() if (root / "requirements.txt").exists() else b""
    # Erst alles in einen Zwischenordner schreiben, dann Datei für Datei austauschen.
    stage = root / ".kern-update"
    shutil.rmtree(stage, ignore_errors=True)
    changed = []
    try:
        for rel, content in files.items():
            dest = root / rel
            if dest.exists() and dest.read_bytes() == content:
                continue
            tmp = stage / rel
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(content)
            changed.append(rel)
        for rel in changed:
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            (stage / rel).replace(dest)
        # Veraltete Programmdateien im Paket entfernen (z. B. umbenannte Module)
        for p in (root / "kern").rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = p.relative_to(root).as_posix()
                if rel not in files:
                    p.unlink()
                    changed.append(rel + " (entfernt)")
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    new_req = files.get("requirements.txt", b"")
    if new_req and new_req != old_req and (root / ".venv").exists():
        py = Path(sys.executable)
        if py.name.lower() == "pythonw.exe":
            py = py.with_name("python.exe")
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r",
                        str(root / "requirements.txt")], cwd=root, capture_output=True, timeout=600)
    return {"version": new_version.group(1) if new_version else "?", "changed": changed}


def _local_version(root: Path) -> str:
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)', (root / "kern" / "__init__.py").read_text(encoding="utf-8"))
    return m.group(1) if m else "?"


def restart(project: str | None = None):
    """Startet AI Code Assistant neu (neuer Prozess mit neuem Fenster). Der Aufrufer beendet danach den alten."""
    args = [sys.executable, "-m", "kern"] + sys.argv[1:]
    if project and "--project" not in args:
        args += ["--project", project]
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen(args, cwd=str(INSTALL_DIR), creationflags=flags, close_fds=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                     start_new_session=sys.platform != "win32")
