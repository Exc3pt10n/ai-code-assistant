"""Automatische Updates von GitHub.

Ablauf:
1. Prüfen: neuestes veröffentlichtes Release auf GitHub lesen und mit der laufenden Version vergleichen.
   Releases entstehen nur, nachdem der Windows-Build mit allen Tests grün war – ein Stand auf `main`, der
   noch geprüft wird (oder durchgefallen ist), wird nie angeboten (Sprint 14, R1).
2. Installieren: Quellarchiv genau dieses Releases laden und nur die Programmdateien ersetzen. Einstellungen,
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

from . import __version__, gitsicher
from .config import ersetzen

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


def latest_release(repo: str, token: str = "", api: str = "https://api.github.com") -> tuple[str, str]:
    """(Tag, Version) des neuesten veröffentlichten Releases – Entwürfe und Vorabversionen zählen nicht."""
    try:
        info = json.loads(_request(f"{api}/repos/{repo}/releases/latest", token).decode("utf-8", "replace"))
    except ValueError:
        raise UpdateError("Antwort von GitHub nicht lesbar.") from None
    tag = str(info.get("tag_name") or "")
    if not re.fullmatch(r"v?\d+(\.\d+){1,3}", tag) or info.get("draft") or info.get("prerelease"):
        raise UpdateError("Keine gültige veröffentlichte Version gefunden.")
    return tag, tag.lstrip("v")


def check(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main") -> dict:
    """Liefert {"current", "latest", "available", "tag"} – nur geprüfte Releases, nie der Stand eines Zweigs."""
    tag, latest = latest_release(repo, token, api)
    return {"current": __version__, "latest": latest, "tag": tag,
            "available": parse_version(latest) > parse_version(__version__)}


def is_git_checkout(root: Path = INSTALL_DIR) -> bool:
    return (root / ".git").exists()


def install(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main",
            root: Path = INSTALL_DIR) -> dict:
    """Lädt die neue Version und ersetzt die Programmdateien. Gibt {"version", "changed"} zurück."""
    if not (root / "kern" / "__init__.py").exists():
        raise UpdateError(f"Programmordner nicht erkannt: {root}")
    if is_git_checkout(root):
        # vertraut: der Programmordner selbst, dessen Code läuft ohnehin gerade
        r = gitsicher.run(["pull", "--ff-only", "-q"], root, text=True, timeout=120, vertraut=True)
        if r.returncode:
            raise UpdateError("git pull fehlgeschlagen: " + (r.stderr or r.stdout).strip()[:300])
        return {"version": _local_version(root), "changed": None}

    tag, release_version = latest_release(repo, token, api)
    data = _request(f"{api}/repos/{repo}/zipball/{tag}", token, timeout=120)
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
    if not new_version or new_version.group(1) != release_version:
        raise UpdateError("Das Archiv passt nicht zur veröffentlichten Version – Update abgebrochen.")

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
        _austauschen(root, stage, changed)
        # Veraltete Programmdateien im Paket entfernen (z. B. umbenannte Module)
        for p in (root / "kern").rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = p.relative_to(root).as_posix()
                if rel not in files:
                    try:
                        p.unlink()
                    except OSError:                       # gerade gesperrt: stört nicht, nächstes Update räumt auf
                        continue
                    changed.append(rel + " (entfernt)")
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    try:
        ensure_packages(root)        # mitgeliefertes Python: neue reine Python-Pakete nachladen
    except Exception:                # noqa: BLE001 – ein fehlendes Zusatzpaket darf das Update nicht stoppen
        pass
    new_req = files.get("requirements.txt", b"")
    if new_req and new_req != old_req and (root / ".venv").exists():
        py = Path(sys.executable)
        if py.name.lower() == "pythonw.exe":
            py = py.with_name("python.exe")
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r",
                        str(root / "requirements.txt")], cwd=root, capture_output=True, timeout=600)
    return {"version": new_version.group(1) if new_version else "?", "changed": changed}


def _austauschen(root: Path, stage: Path, rels: list[str]) -> None:
    """Neue Dateien an ihren Platz setzen. Klappt eine nicht (gesperrt, kein Platz), kommen alle alten zurück –
    halb alt, halb neu startet das Programm womöglich nicht mehr."""
    alt = stage / ".alt"
    for rel in rels:
        if (root / rel).exists():
            (alt / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, alt / rel)
    fertig = []
    try:
        for rel in rels:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            ersetzen(stage / rel, root / rel)
            fertig.append(rel)
    except OSError as e:
        for rel in fertig:
            if (alt / rel).exists():
                ersetzen(alt / rel, root / rel)
            else:
                (root / rel).unlink(missing_ok=True)
        raise UpdateError(f"{rels[len(fertig)]} ließ sich nicht austauschen ({e}). Die bisherige Version bleibt.") from None


# Paketname in requirements.txt → Modulname (sonst: Name mit _ statt -)
IMPORT_NAME = {"pywebview": "webview"}
PYPI = "https://pypi.org/pypi"


def _embedded_site_packages() -> Path | None:
    """site-packages des mitgelieferten Python (Installer: python*._pth neben python.exe), sonst None."""
    exe_dir = Path(sys.executable).resolve().parent
    if not list(exe_dir.glob("python*._pth")):
        return None
    sp = exe_dir / "Lib" / "site-packages"
    return sp if sp.is_dir() else None


def _requirements(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        m = re.match(r"([A-Za-z0-9_.-]+)\s*(?:>=\s*([\w.]+))?\s*$", line)
        if m:
            out.append((m.group(1), m.group(2) or ""))
    return out


def ensure_packages(root: Path = INSTALL_DIR, site: Path | None = None, fetch=None) -> dict:
    """Fehlende reine Python-Pakete aus requirements.txt nachladen – nur im mitgelieferten Python des Installers.
    Dort gibt es kein pip, und ein Update aus der App ersetzt nur den Programmcode: Ohne diesen Schritt käme ein
    neu hinzugekommenes Paket (z. B. sqlglot für die SQL-Prüfung) nie an. Geladen wird nur ein Wheel für alle
    Plattformen (py3-none-any) von PyPI, geprüft mit der SHA-256-Prüfsumme aus PyPI.
    Liefert {"installed": [...], "failed": {name: grund}}."""
    import hashlib
    import importlib
    import importlib.util
    site = site or _embedded_site_packages()
    res: dict = {"installed": [], "failed": {}}
    req = root / "requirements.txt"
    if site is None or not req.exists():
        return res
    fetch = fetch or (lambda url: _request(url, accept="application/json", timeout=60))
    for name, minimum in _requirements(req.read_text(encoding="utf-8", errors="replace")):
        mod = IMPORT_NAME.get(name.lower(), name.replace("-", "_"))
        try:
            if importlib.util.find_spec(mod) is not None:
                continue
        except (ImportError, ValueError):
            pass
        try:
            meta = json.loads(fetch(f"{PYPI}/{name}/json"))
            ver = meta["info"]["version"]
            if minimum and parse_version(ver) < parse_version(minimum):
                raise UpdateError(f"nur Version {ver} verfügbar")
            wheel = next((u for u in meta.get("urls", []) if u.get("packagetype") == "bdist_wheel"
                          and u.get("filename", "").endswith("-py3-none-any.whl")), None)
            if not wheel:
                raise UpdateError("kein Paket für alle Plattformen")
            data = fetch(wheel["url"])
            if hashlib.sha256(data).hexdigest() != (wheel.get("digests") or {}).get("sha256"):
                raise UpdateError("Prüfsumme stimmt nicht")
            zf = zipfile.ZipFile(io.BytesIO(data))
            base = site.resolve()
            for info in zf.infolist():
                dest = (site / info.filename).resolve()
                if base not in dest.parents and dest != base:
                    raise UpdateError("ungültiger Pfad im Paket")
            zf.extractall(site)
            importlib.invalidate_caches()
            res["installed"].append(f"{name} {ver}")
        except (UpdateError, KeyError, ValueError, zipfile.BadZipFile, OSError) as e:
            res["failed"][name] = str(e)
    return res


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
