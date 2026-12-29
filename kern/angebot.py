"""Dateien aus dem Projekt im Chat anbieten: als Karte mit „Speichern unter …“ und „Im Ordner zeigen“.

Anlass 28.12.2026: AICA hatte ein Paket gebaut. Auf „Kannst du mir die Datei hier anbieten?“ antwortete das Modell, es
könne keine Datei in den Chat legen, und schlug einen lokalen Webserver vor.

Die Karte merkt sich nur Ordner und Pfad. Gespeichert wird immer der Stand beim Klick. Was die Oberfläche anfragt, sind
Kennung und Nummer eines Angebots aus der Unterhaltung, nie ein Pfad.

Selbst gebaute Pakete liegen außerhalb des Projekts (pakete.py). Bei ihnen steht der Ordner an der Datei selbst."""
from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import quote

from . import gitsicher, pakete, sprache

TOOL = "offer_file"
MAX_DATEIEN = 10
# Bei kleinem Gedächtnis gibt es das Werkzeug nur, wenn der Auftrag danach klingt
HINT = re.compile(r"datei|\bfiles?\b|paket|package|anbiet|\boffer|download|herunterlad|runterlad|speicher|\bsave\b|export|"
                  r"\bzip\b|\btgz\b|\bgib\b|\bschick|\bsend\b|installer|installationsdatei", re.I)


def anbieten(project, paths) -> tuple[dict, list[str]]:
    """→ (Ereignis für die Karte, Pfade). ValueError mit einem Grund, den das Modell beheben kann."""
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, (list, tuple)) or not [p for p in paths if str(p).strip()]:
        raise ValueError(sprache.t("Es fehlt der Pfad der Datei."))
    dateien: list[dict] = []
    for path in paths:
        if not str(path).strip():
            continue
        try:
            p = project.resolve(str(path))
            fehlt = None if p.exists() else ValueError(sprache.t("Datei nicht gefunden: {0}", project.rel(p)))
        except ValueError as e:
            fehlt = e
        if fehlt:
            if not (paket := pakete.finden(project.root, str(path))):
                raise fehlt
            if all(d["path"] != str(paket) for d in dateien):
                dateien.append(_paket(paket))
            continue
        rel = project.rel(p)
        if gitsicher.im_git_ordner(rel):
            raise ValueError(sprache.t("Dateien aus dem Ordner .git lassen sich nicht anbieten."))
        if p.is_dir():
            raise ValueError(sprache.t("{0} ist ein Ordner. Anbieten lassen sich nur Dateien, einen Ordner bitte vorher als ZIP packen.", rel))
        if not p.is_file():
            raise ValueError(sprache.t("Datei nicht gefunden: {0}", rel))
        if all(d["path"] != rel for d in dateien):
            dateien.append({"path": rel, "name": p.name, "size": p.stat().st_size})
    if len(dateien) > MAX_DATEIEN:
        raise ValueError(sprache.t("Höchstens {0} Dateien auf einmal. Mehr bitte als ZIP packen.", MAX_DATEIEN))
    return {"type": "angebot", "id": uuid.uuid4().hex[:12], "ordner": str(project.root), "dateien": dateien}, \
        [d["path"] for d in dateien]


def _paket(p: Path) -> dict:
    return {"path": str(p), "name": p.name, "size": p.stat().st_size, "ordner": str(p.parent)}


def karte(root: Path, gebaut: list[Path]) -> dict:
    """Ereignis für Pakete, die gerade in die Ablage gewandert sind."""
    return {"type": "angebot", "id": uuid.uuid4().hex[:12], "ordner": str(root), "dateien": [_paket(p) for p in gebaut]}


def finden(events: list[dict], kennung: str, nr) -> Path:
    """Die angebotene Datei, wie sie jetzt auf der Platte liegt."""
    ev = next((e for e in reversed(events) if e.get("type") == "angebot" and e.get("id") == kennung), None)
    try:
        nr = int(nr)
        d = ev["dateien"][nr] if ev and nr >= 0 else None
    except (IndexError, TypeError, ValueError):
        d = None
    if not d:
        raise ValueError(sprache.t("Dieses Angebot gibt es in der Unterhaltung nicht mehr."))
    root = Path(d.get("ordner") or ev["ordner"]).resolve()
    p = (root / d["path"]).resolve()
    if root not in p.parents:             # inzwischen durch eine Verknüpfung nach draußen ersetzt
        raise ValueError(sprache.t("Pfad liegt außerhalb des Projekts: {0}", d["path"]))
    if not p.is_file():
        raise ValueError(sprache.t("Die Datei gibt es nicht mehr: {0}", d["path"]))
    return p


def startordner() -> str:
    """Ordner, mit dem „Speichern unter“ aufgeht."""
    d = Path.home() / "Downloads"
    return str(d if d.is_dir() else Path.home())


def speichern(quelle: Path, ziel: str) -> str:
    """Kopie an die Stelle legen, die der Nutzer im Dialog gewählt hat."""
    z = Path(ziel)
    try:
        if not (z.exists() and os.path.samefile(quelle, z)):
            shutil.copyfile(quelle, z)
    except OSError as e:
        raise ValueError(sprache.t("Speichern ging nicht: {0}", e)) from None
    return str(z)


def dialog(app, webview, kennung, nr, sicht="") -> dict | None:
    """„Speichern unter“ im eigenen Fenster. None: abgebrochen."""
    try:
        quelle = app.angebotene_datei(str(kennung), nr, str(sicht or ""))
        art = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
        res = webview.windows[0].create_file_dialog(art, directory=startordner(), save_filename=quelle.name)
        ziel = res[0] if isinstance(res, (list, tuple)) and res else res       # je nach Fassung Text oder Liste
        return {"path": speichern(quelle, str(ziel))} if ziel else None
    except ValueError as e:
        return {"error": str(e)}


def kopfzeile(name: str) -> str:
    """Content-Disposition: erzwingt das Herunterladen und behält Umlaute im Namen."""
    einfach = re.sub(r'[^\w .()+-]', "_", name, flags=re.ASCII)
    return f"attachment; filename=\"{einfach}\"; filename*=UTF-8''{quote(name, safe='')}"
