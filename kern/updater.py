"""Automatische Updates von GitHub.

Ablauf:
1. Prüfen: neuestes veröffentlichtes Release auf GitHub lesen und mit der laufenden Version vergleichen.
   Releases entstehen nur, nachdem der Windows-Build mit allen Tests grün war – ein Stand auf `main`, der
   noch geprüft wird (oder durchgefallen ist), wird nie angeboten (Sprint 14, R1).
2. Installieren: Quellarchiv genau dieses Releases laden und nur die Programmdateien ersetzen. Einstellungen,
   Messdaten (Datenordner des Programms) und die Python-Umgebung (.venv) bleiben unberührt. Jede Datei muss zu
   den Prüfsummen passen, die der Bau-Lauf nach bestandenen Tests beigelegt hat, und die Version muss neuer sein.
   Ist in `unterschrift.py` ein Schlüssel des Herausgebers hinterlegt, muss dem Release außerdem seine Unterschrift
   beiliegen. Dann reicht es nicht, Releases erstellen zu dürfen.
   Ist der Programmordner ein Git-Klon, wird stattdessen `git pull --ff-only` ausgeführt, mit hinterlegtem Schlüssel
   nur bis zu dem unterschriebenen Commit.
   Braucht die neue Version ein neueres Python oder neuere Pakete als die Installation hat (`laufzeit.json`), genügt der
   Tausch der Programmdateien nicht. Dann bleibt alles, wie es ist, und die App bietet das Installationsprogramm an:
   `installer_laden` prüft Unterschrift und Prüfsumme, `installer_starten` startet es, und die App beendet sich. Es wartet
   darauf, stellt bei einem Fehler die alte Fassung wieder her und startet die App neu (installer/setup.iss).
3. Aktiv wird die neue Version nach einem Neustart (Knopf in der Oberfläche oder nächster Start).

Für private Repositories braucht GitHub einen Zugangsschlüssel (Einstellung `github_token`,
nur Lesezugriff auf Inhalte nötig). Der Schlüssel wird nur an api.github.com geschickt, auch nicht an den
Rechner, zu dem GitHub für das Archiv weiterleitet.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from . import __version__, gitsicher, sprache, umleitung, unterschrift
from .config import data_dir, ersetzen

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
            if token:                            # abgelaufener Schlüssel: Öffentliche Repositorys gehen auch ohne
                return _request(url, "", accept, timeout)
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
    return {"current": __version__, "latest": latest, "tag": tag, "fehlt": fehlt() if latest == __version__ else [],
            "available": parse_version(latest) > parse_version(__version__)}


def summen_lesen(daten: bytes) -> dict[str, str]:
    """Datei → SHA-256 aus dem Inhalt von SHA256SUMS.txt."""
    text = daten.decode("utf-8", "replace")
    return {m[2]: m[1].lower() for m in re.finditer(r"^([0-9a-fA-F]{64}) [ *](.+?)\r?$", text, re.M)}


def summen_passen(summen: dict[str, str], dateien: dict[str, bytes]) -> bool:
    """Genau dieselben Programmdateien mit genau diesem Inhalt."""
    return {rel: h for rel, h in summen.items() if _wird_aktualisiert(rel)} == \
        {rel: hashlib.sha256(inhalt).hexdigest() for rel, inhalt in dateien.items()}


def _anhang(repo: str, tag: str, name: str, token: str, api: str, timeout: float = 20) -> bytes | None:
    info = json.loads(_request(f"{api}/repos/{repo}/releases/tags/{tag}", token).decode("utf-8", "replace"))
    nr = next((int(a["id"]) for a in info.get("assets") or [] if a.get("name") == name), None)
    return None if nr is None else _request(f"{api}/repos/{repo}/releases/assets/{nr}", token, "application/octet-stream", timeout)


def _pruefsummen(repo: str, tag: str, token: str, api: str) -> tuple[dict[str, str] | None, str | None]:
    """(Datei → SHA-256 aus dem Release, freigegebener Commit). Summen None: ein älteres Release, das noch keine hat.
    Commit None: AICA kennt keinen Schlüssel. Fehlt die Unterschrift oder passt sie nicht, bricht das Update ab."""
    def anhang(name: str) -> bytes | None:
        return _anhang(repo, tag, name, token, api)
    try:
        daten = anhang(PRUEFSUMMEN)
        beleg = anhang(unterschrift.DATEI) if unterschrift.OEFFENTLICH else None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError(sprache.t("Antwort von GitHub nicht lesbar.")) from None
    if daten is None:
        if parse_version(tag) < PRUEFSUMMEN_AB and not unterschrift.OEFFENTLICH:
            return None, None
        raise UpdateError(sprache.t("Dieser Version liegen keine Prüfsummen bei, sie wird deshalb nicht installiert."))
    commit = None
    if unterschrift.OEFFENTLICH:
        commit = unterschrift.freigegeben(beleg or b"", tag.lstrip("v"), daten)
        if not commit:
            raise UpdateError(sprache.t("Diese Version ist nicht vom Herausgeber unterschrieben, sie wird deshalb nicht installiert."))
    return summen_lesen(daten), commit


def programmdateien(archiv: bytes) -> dict[str, bytes]:
    """Die Dateien aus einem Quellarchiv von GitHub, die das Update ersetzt."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(archiv))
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
    return files


def version_in(dateien: dict[str, bytes]) -> str | None:
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)', dateien["kern/__init__.py"].decode("utf-8", "replace"))
    return m.group(1) if m else None


def _wird_aktualisiert(rel: str) -> bool:
    """Nur das Programm selbst aktualisieren; Installer, Tests, Anleitung usw. gehören nicht in den
    Installationsordner (dort liegt z. B. auch die mitgelieferte Python-Laufzeit)."""
    return rel.startswith("kern/") or rel in UPDATABLE_ROOT_FILES


def is_git_checkout(root: Path = INSTALL_DIR) -> bool:
    return (root / ".git").exists()


def install(repo: str, token: str = "", api: str = "https://api.github.com", branch: str = "main",
            root: Path = INSTALL_DIR) -> dict:
    """Lädt die neue Version und ersetzt die Programmdateien. Gibt {"version", "changed"} zurück, oder {"version", "fehlt"},
    wenn sie das Installationsprogramm braucht. Dann hat sich nichts geändert."""
    if not (root / "kern" / "__init__.py").exists():
        raise UpdateError(sprache.t("Programmordner nicht erkannt: {0}", root))
    if is_git_checkout(root):
        # vertraut: der Programmordner selbst, dessen Code läuft ohnehin gerade
        schritte = [["pull", "--ff-only", "-q"]]
        if unterschrift.OEFFENTLICH:
            tag, _ = latest_release(repo, token, api)
            _, commit = _pruefsummen(repo, tag, token, api)
            schritte = [["fetch", "-q", "origin", commit], ["merge", "--ff-only", "-q", commit]]
        for schritt in schritte:
            r = gitsicher.run(schritt, root, text=True, timeout=120, vertraut=True)
            if r.returncode:
                raise UpdateError(sprache.t("git pull fehlgeschlagen: ") + (r.stderr or r.stdout).strip()[:300])
        return {"version": _local_version(root), "changed": None}

    tag, release_version = latest_release(repo, token, api)
    installiert = _local_version(root)
    if parse_version(release_version) <= parse_version(installiert):
        raise UpdateError(sprache.t("Version {0} ist nicht neuer als die installierte ({1}).", release_version, installiert))
    data = _request(f"{api}/repos/{repo}/zipball/{tag}", token, timeout=120)
    files = programmdateien(data)
    if version_in(files) != release_version:
        raise UpdateError(sprache.t("Das Archiv passt nicht zur veröffentlichten Version – Update abgebrochen."))
    summen, _ = _pruefsummen(repo, tag, token, api)
    if summen is not None and not summen_passen(summen, files):
        raise UpdateError(sprache.t("Das Archiv passt nicht zu den Prüfsummen der veröffentlichten Version – Update abgebrochen."))

    laufzeit = laufzeit_lesen(files.get(LAUFZEIT, b""))
    if offen := fehlt(laufzeit):
        return {"version": release_version, "fehlt": offen}
    if grund := system_python_zu_alt(laufzeit):
        raise UpdateError(grund)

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
    # Eine .venv bleibt, wie sie ist: Pakete kommen dort nur beim Einrichten dazu, mit Prüfsummen (installer/*.lock)
    return {"version": release_version, "changed": changed}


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


# ------------------------------------------------------------------------------------------------ Python und Pakete
# Was diese Version braucht: mitgeliefertes Python und Pakete unter Windows, dazu das älteste Python, mit dem der Quellcode
# läuft (Linux). Die Datei schreibt .github/scripts/bausteine.py aus installer/build.ps1 und installer/requirements.lock.
LAUFZEIT = "kern/laufzeit.json"


def laufzeit_lesen(roh: bytes) -> dict:
    """Inhalt von laufzeit.json; {} bei älteren Versionen ohne diese Datei."""
    try:
        d = json.loads(roh.decode("utf-8")) if roh else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) and isinstance(d.get("pakete", {}), dict) else {}


def _hiesige_laufzeit() -> dict:
    try:
        return laufzeit_lesen((INSTALL_DIR / LAUFZEIT).read_bytes())
    except OSError:
        return {}


def _paketname(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def fehlt(laufzeit: dict | None = None, site: Path | None = None, version: tuple | None = None) -> list[str]:
    """Was der Installation zu dieser Laufzeit fehlt oder zu alt ist, etwa ["Python 3.14.12"]. Ohne Angabe: zur laufenden Version.
    Nur für das mitgelieferte Python, ein eigenes Python oder eine .venv pflegt der Nutzer."""
    import importlib.metadata
    site = site or _embedded_site_packages()
    laufzeit = _hiesige_laufzeit() if laufzeit is None else laufzeit
    if site is None or not laufzeit:
        return []
    out = []
    if parse_version(laufzeit.get("python", "")) > tuple(version or sys.version_info[:3]):
        out.append(f"Python {laufzeit['python']}")
    da: dict[str, tuple[int, ...]] = {}
    for d in importlib.metadata.distributions(path=[str(site)]):
        if d.metadata["Name"]:
            n = _paketname(d.metadata["Name"])
            da[n] = max(da.get(n, (0,)), parse_version(d.version))
    return out + [f"{n} {v}" for n, v in laufzeit.get("pakete", {}).items() if da.get(_paketname(n), (0,)) < parse_version(v)]


def system_python_zu_alt(laufzeit: dict, version: tuple | None = None) -> str:
    """Hinweis, wenn die neue Version auf dem eigenen Python des Rechners nicht mehr liefe, sonst ""."""
    version = tuple(version or sys.version_info[:3])
    mindestens = str(laufzeit.get("mindestens") or "")
    if parse_version(mindestens) <= version:
        return ""
    return sprache.t("Die neue Version braucht Python {0} oder neuer, hier läuft {1}. Python kommt vom System, aktualisiere es dort. "
                     "Bis dahin bleibt die bisherige Version.", mindestens, ".".join(map(str, version)))


# ------------------------------------------------------------------------------------------------ Installationsprogramm
def _ablage() -> Path:
    return data_dir() / "update"


def installer_laden(repo: str, version: str, token: str = "", api: str = "https://api.github.com") -> Path:
    """Installationsprogramm dieser Version laden. Ohne gültige Unterschrift und passende Prüfsumme liegt danach nichts da."""
    tag, neueste = latest_release(repo, token, api)
    if neueste != version or parse_version(version) < parse_version(__version__):
        raise UpdateError(sprache.t("Inzwischen gibt es eine andere Version. Bitte suche noch einmal nach Updates."))
    summen, _ = _pruefsummen(repo, tag, token, api)
    name = f"AI-Code-Assistant-Setup-{version}.exe"
    try:
        daten = _anhang(repo, tag, name, token, api, timeout=120)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError(sprache.t("Antwort von GitHub nicht lesbar.")) from None
    if daten is None:
        raise UpdateError(sprache.t("Dieser Version liegt kein Installationsprogramm bei."))
    if hashlib.sha256(daten).hexdigest() != (summen or {}).get(name):
        raise UpdateError(sprache.t("Das Installationsprogramm passt nicht zu seiner Prüfsumme und wird nicht gestartet."))
    ordner = _ablage()
    shutil.rmtree(ordner, ignore_errors=True)
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / name).write_bytes(daten)
    return ordner / name


def installer_starten(setup: Path, version: str, project: str | None = None, root: Path = INSTALL_DIR) -> None:
    """Startet das geprüfte Installationsprogramm. Der Aufrufer beendet danach die App, darauf wartet es."""
    (setup.parent / "versuch.json").write_text(json.dumps({"version": version, "project": project}), encoding="utf-8")
    args = [str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCLOSEAPPLICATIONS", f"/DIR={root}",
            f"/LOG={setup.parent / 'installation.log'}", f"/WARTEN={os.getpid()}", "/NEUSTART=1"]
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    # Arbeitsordner außerhalb der Installation, sonst ließe sie sich nicht austauschen
    subprocess.Popen(args, cwd=str(setup.parent), creationflags=flags, close_fds=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)


def installer_ergebnis() -> dict:
    """Nach einem Neustart durch das Installationsprogramm: {"project", "fehler"}, sonst {}. Räumt bei Erfolg auf."""
    ordner = _ablage()
    try:
        d = json.loads((ordner / "versuch.json").read_text(encoding="utf-8"))
        version, project = str(d["version"]), d.get("project")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    (ordner / "versuch.json").unlink(missing_ok=True)
    if version == __version__ and not fehlt():
        shutil.rmtree(ordner, ignore_errors=True)
        return {"project": project, "fehler": ""}
    return {"project": project, "fehler": sprache.t(
        "Version {0} ließ sich nicht einrichten, die bisherige läuft weiter. Schließe andere Fenster der App und versuche es noch "
        "einmal. Das Protokoll liegt in {1}.", version, ordner / "installation.log")}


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
            if name.lower() not in FESTE_PAKETE:         # gleich nach einem Update kennt die alte App neue Pakete noch nicht
                raise UpdateError(sprache.t("keine geprüfte Fassung bekannt"))
            fest, summe = FESTE_PAKETE[name.lower()]
            meta = json.loads(fetch(f"{PYPI}/{name}/{fest}/json"))
            ver = meta["info"]["version"]
            if minimum and parse_version(ver) < parse_version(minimum):
                raise UpdateError(sprache.t("nur Version {0} verfügbar", ver))
            wheel = next((u for u in meta.get("urls", []) if u.get("packagetype") == "bdist_wheel"
                          and u.get("filename", "").endswith("-py3-none-any.whl")), None)
            if not wheel:
                raise UpdateError(sprache.t("kein Paket für alle Plattformen"))
            data = fetch(wheel["url"])
            if hashlib.sha256(data).hexdigest() != summe:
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
