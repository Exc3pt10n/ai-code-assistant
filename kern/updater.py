"""Automatische Updates von GitHub.

Ablauf:
1. Prüfen: neuestes veröffentlichtes Release auf GitHub lesen und mit der laufenden Version vergleichen.
   Releases entstehen nur, nachdem der Windows-Build mit allen Tests grün war – ein Stand auf `main`, der
   noch geprüft wird (oder durchgefallen ist), wird nie angeboten (Sprint 14, R1).
2. Installieren: Quellarchiv genau dieses Releases laden und nur die Programmdateien ersetzen. Einstellungen,
   Messdaten (Datenordner des Programms) und die Python-Umgebung (.venv) bleiben unberührt. Jede Datei muss zu
   den Prüfsummen passen, die der Bau-Lauf nach bestandenen Tests beigelegt hat, und die Version muss neuer sein.
   Das schützt vor vertauschten oder von Hand angelegten Ständen, nicht vor jemandem, der Releases erstellen darf:
   Dagegen hülfe nur eine Signatur.
   Ist der Programmordner ein Git-Klon, wird stattdessen `git pull --ff-only` ausgeführt.
3. Aktiv wird die neue Version nach einem Neustart (Knopf in der Oberfläche oder nächster Start).

Für private Repositories braucht GitHub einen Zugangsschlüssel (Einstellung `github_token`,
nur Lesezugriff auf Inhalte nötig). Der Schlüssel wird nur an api.github.com geschickt, auch nicht an den
Rechner, zu dem GitHub für das Archiv weiterleitet.
"""
from __future__ import annotations

import hashlib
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

from . import __version__, gitsicher, sprache, umleitung
from .config import ersetzen

INSTALL_DIR = Path(__file__).resolve().parent.parent
# Diese Pfade gehören dem Nutzer bzw. der lokalen Installation und werden nie angefasst.
KEEP = {".venv", ".git", ".kern-fenster", "__pycache__"}
MAX_ZIP = 50 * 1024 * 1024
UPDATABLE_ROOT_FILES = {"requirements.txt", "AI Code Assistant starten.bat", "start.sh", "LICENSE", "THIRD-PARTY-NOTICES.md"}


PRUEFSUMMEN = "SHA256SUMS.txt"           # liegt jedem Release bei, siehe .github/scripts/pruefsummen.py
PRUEFSUMMEN_AB = (0, 27, 3)              # ältere Releases haben noch keine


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
        with umleitung.oeffnen(req, timeout) as r:
            data = r.read(MAX_ZIP + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise UpdateError("kein_zugriff") from None
        raise UpdateError(sprache.t("GitHub antwortet mit Fehler {0}.", e.code)) from None
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(sprache.t("GitHub nicht erreichbar ({0}).", getattr(e, 'reason', e))) from None
    if len(data) > MAX_ZIP:
        raise UpdateError(sprache.t("Update-Archiv ist unerwartet groß."))
    return data


def latest_release(repo: str, token: str = "", api: str = "https://api.github.com") -> tuple[str, str]:
    """(Tag, Version) des neuesten veröffentlichten Releases – Entwürfe und Vorabversionen zählen nicht."""
    try:
        info = json.loads(_request(f"{api}/repos/{repo}/releases/latest", token).decode("utf-8", "replace"))
    except ValueError:
        raise UpdateError(sprache.t("Antwort von GitHub nicht lesbar.")) from None
    tag = str(info.get("tag_name") or "")
    if not re.fullmatch(r"v?\d+(\.\d+){1,3}", tag) or info.get("draft") or info.get("prerelease"):
        raise UpdateError(sprache.t("Keine gültige veröffentlichte Version gefunden."))
    return tag, tag.lstrip("v")


def check(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main") -> dict:
    """Liefert {"current", "latest", "available", "tag"} – nur geprüfte Releases, nie der Stand eines Zweigs."""
    tag, latest = latest_release(repo, token, api)
    return {"current": __version__, "latest": latest, "tag": tag,
            "available": parse_version(latest) > parse_version(__version__)}


def _pruefsummen(repo: str, tag: str, token: str, api: str) -> dict[str, str] | None:
    """Datei → SHA-256 aus dem Release. None: ein älteres Release, das noch keine Prüfsummen hat."""
    try:
        info = json.loads(_request(f"{api}/repos/{repo}/releases/tags/{tag}", token).decode("utf-8", "replace"))
        nr = next((int(a["id"]) for a in info.get("assets") or [] if a.get("name") == PRUEFSUMMEN), None)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError(sprache.t("Antwort von GitHub nicht lesbar.")) from None
    if nr is None:
        if parse_version(tag) < PRUEFSUMMEN_AB:
            return None
        raise UpdateError(sprache.t("Dieser Version liegen keine Prüfsummen bei, sie wird deshalb nicht installiert."))
    text = _request(f"{api}/repos/{repo}/releases/assets/{nr}", token, accept="application/octet-stream").decode("utf-8", "replace")
    return {m[2]: m[1].lower() for m in re.finditer(r"^([0-9a-fA-F]{64}) [ *](.+?)\r?$", text, re.M)}


def _wird_aktualisiert(rel: str) -> bool:
    """Nur das Programm selbst aktualisieren; Installer, Tests, Anleitung usw. gehören nicht in den
    Installationsordner (dort liegt z. B. auch die mitgelieferte Python-Laufzeit)."""
    return rel.startswith("kern/") or rel in UPDATABLE_ROOT_FILES


def is_git_checkout(root: Path = INSTALL_DIR) -> bool:
    return (root / ".git").exists()


def install(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main",
            root: Path = INSTALL_DIR) -> dict:
    """Lädt die neue Version und ersetzt die Programmdateien. Gibt {"version", "changed"} zurück."""
    if not (root / "kern" / "__init__.py").exists():
        raise UpdateError(sprache.t("Programmordner nicht erkannt: {0}", root))
    if is_git_checkout(root):
        # vertraut: der Programmordner selbst, dessen Code läuft ohnehin gerade
        r = gitsicher.run(["pull", "--ff-only", "-q"], root, text=True, timeout=120, vertraut=True)
        if r.returncode:
            raise UpdateError(sprache.t("git pull fehlgeschlagen: ") + (r.stderr or r.stdout).strip()[:300])
        return {"version": _local_version(root), "changed": None}

    tag, release_version = latest_release(repo, token, api)
    installiert = _local_version(root)
    if parse_version(release_version) <= parse_version(installiert):
        raise UpdateError(sprache.t("Version {0} ist nicht neuer als die installierte ({1}).", release_version, installiert))
    data = _request(f"{api}/repos/{repo}/zipball/{tag}", token, timeout=120)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError(sprache.t("Update-Archiv ist beschädigt.")) from None
    files: dict[str, bytes] = {}
    for info in zf.infolist():
        if info.is_dir():
            continue
        parts = PurePosixPath(info.filename).parts[1:]        # oberster Ordner: <owner>-<repo>-<sha>/
        if not parts or any(p in ("..", "") or p in KEEP for p in parts) or PurePosixPath(*parts).is_absolute():
            continue
        rel = "/".join(parts)
        if _wird_aktualisiert(rel):
            files[rel] = zf.read(info)
    if "kern/__init__.py" not in files or "kern/server.py" not in files:
        raise UpdateError(sprache.t("Update-Archiv enthält kein AI Code Assistant."))
    new_version = re.search(r'__version__\s*=\s*["\']([^"\']+)', files["kern/__init__.py"].decode("utf-8", "replace"))
    if not new_version or new_version.group(1) != release_version:
        raise UpdateError(sprache.t("Das Archiv passt nicht zur veröffentlichten Version – Update abgebrochen."))
    summen = _pruefsummen(repo, tag, token, api)
    if summen is not None:
        erwartet = {rel: h for rel, h in summen.items() if _wird_aktualisiert(rel)}
        if erwartet != {rel: hashlib.sha256(inhalt).hexdigest() for rel, inhalt in files.items()}:
            raise UpdateError(sprache.t("Das Archiv passt nicht zu den Prüfsummen der veröffentlichten Version – Update abgebrochen."))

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
                    changed.append(rel + sprache.t(" (entfernt)"))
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
        raise UpdateError(sprache.t("{0} ließ sich nicht austauschen ({1}). Die bisherige Version bleibt.", rels[len(fertig)], e)) from None


# Paketname in requirements.txt → Modulname (sonst: Name mit _ statt -)
IMPORT_NAME = {"pywebview": "webview"}
PYPI = "https://pypi.org/pypi"
# Geprüfte Fassung und SHA-256 des Pakets „py3-none-any“, dieselbe wie in installer/requirements.lock
FESTE_PAKETE = {
    "pywebview": ("6.2.1", "9d07275f53894ab4d5e2e0e996227193e7187dec276d9b624dccbce029216b46"),
    "sqlglot": ("30.39.0", "e64ceb1c7d7dc14958961bc36d307fbf1c645348701eac5287f395a0b2d5b894"),
}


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
    Plattformen (py3-none-any) von PyPI, in der festen Fassung mit der mitgelieferten Prüfsumme (FESTE_PAKETE).
    Liefert {"installed": [...], "failed": {name: grund}}."""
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
            fest, summe = FESTE_PAKETE.get(name.lower(), ("", ""))
            meta = json.loads(fetch(f"{PYPI}/{name}/{fest}/json" if fest else f"{PYPI}/{name}/json"))
            ver = meta["info"]["version"]
            if minimum and parse_version(ver) < parse_version(minimum):
                raise UpdateError(sprache.t("nur Version {0} verfügbar", ver))
            wheel = next((u for u in meta.get("urls", []) if u.get("packagetype") == "bdist_wheel"
                          and u.get("filename", "").endswith("-py3-none-any.whl")), None)
            if not wheel:
                raise UpdateError(sprache.t("kein Paket für alle Plattformen"))
            data = fetch(wheel["url"])
            if hashlib.sha256(data).hexdigest() != (summe or (wheel.get("digests") or {}).get("sha256")):
                raise UpdateError(sprache.t("Prüfsumme stimmt nicht"))
            zf = zipfile.ZipFile(io.BytesIO(data))
            base = site.resolve()
            for info in zf.infolist():
                dest = (site / info.filename).resolve()
                if base not in dest.parents and dest != base:
                    raise UpdateError(sprache.t("ungültiger Pfad im Paket"))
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
