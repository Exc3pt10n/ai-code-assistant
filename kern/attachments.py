"""Anhänge im Chat: Screenshots und Dateien.

Gespeichert wird lokal im Datenordner (anhaenge/<id>/<name>), nie im Projekt. Textdateien gehen als Text an das
Modell, Bilder nur an Modelle mit Bilderkennung, alles andere wird nur benannt.
"""
from __future__ import annotations

import base64
import mimetypes
import re
import secrets
import shutil
import time
from pathlib import Path

from . import sprache
from .config import data_dir

MAX_BYTES = 10 * 1024 * 1024
MAX_TEXT_BYTES = 512 * 1024
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
KEEP_DAYS = 60
_ID = re.compile(r"^[a-f0-9]{16}$")


def root() -> Path:
    return data_dir() / "anhaenge"


def _safe_name(name: str) -> str:
    name = Path(str(name).replace("\\", "/")).name.strip() or "anhang"
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)[:120]
    return name if name not in (".", "..") else "anhang"


def _kind(name: str, data: bytes) -> str:
    ext = Path(name).suffix.lower()
    if ext in IMAGE_EXT or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
        return "image"
    if ext == ".pdf" or data[:5] == b"%PDF-":
        return "pdf"
    if ext in (".xlsx", ".xlsm"):
        return "excel"
    if len(data) <= MAX_TEXT_BYTES and b"\x00" not in data[:8192]:
        try:
            data.decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            try:
                data.decode("cp1252")
                return "text"
            except UnicodeDecodeError:
                pass
    return "binary"


def save(name: str, data_b64: str) -> dict:
    try:
        data = base64.b64decode(data_b64.split(",", 1)[-1] if data_b64.startswith("data:") else data_b64,
                                validate=False)
    except (ValueError, TypeError) as e:
        raise ValueError(sprache.t("Anhang konnte nicht gelesen werden")) from e
    if not data:
        raise ValueError(sprache.t("Die Datei ist leer."))
    if len(data) > MAX_BYTES:
        raise ValueError(sprache.t("Die Datei ist zu groß (höchstens {0} MB).", MAX_BYTES // 2**20))
    name = _safe_name(name)
    aid = secrets.token_hex(8)
    folder = root() / aid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    _cleanup()
    return meta(aid)


def path(aid: str) -> Path | None:
    if not _ID.match(str(aid or "")):
        return None
    folder = root() / aid
    if not folder.is_dir():
        return None
    files = [p for p in folder.iterdir() if p.is_file()]
    return files[0] if files else None


def meta(aid: str) -> dict | None:
    p = path(aid)
    if not p:
        return None
    data = p.read_bytes()
    return {"id": aid, "name": p.name, "size": len(data), "kind": _kind(p.name, data),
            "mime": mimetypes.guess_type(p.name)[0] or "application/octet-stream"}


def read_b64(aid: str) -> str | None:
    p = path(aid)
    return base64.b64encode(p.read_bytes()).decode("ascii") if p else None


def read_text(aid: str) -> str:
    p = path(aid)
    if not p:
        return ""
    data = p.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _cleanup():
    """Alte Anhänge entfernen (älter als KEEP_DAYS Tage), damit der Datenordner nicht wächst."""
    limit = time.time() - KEEP_DAYS * 86400
    try:
        for d in root().iterdir():
            if d.is_dir() and _ID.match(d.name) and d.stat().st_mtime < limit:
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass
