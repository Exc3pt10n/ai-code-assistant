"""Diagnosepaket: alle Verläufe und Messwerte in einer ZIP-Datei – ohne Schlüssel.

Statt einzelne Dateien aus dem Datenordner herauszusuchen, legt ein Knopf ein Paket an, das man weitergeben
kann. Schlüssel (GitHub, Websuche) werden aus den Einstellungen entfernt und in allen Dateien unkenntlich
gemacht. Dateipfade und Code aus den eigenen Projekten bleiben enthalten – darauf weist die Oberfläche hin.
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import __version__
from .config import data_dir

SECRET_KEY = re.compile(r"token|key|secret|password|passwort", re.I)
MAX_CMP_FILES = 80
MAX_BYTES = 25 * 1024 * 1024
_TOKEN_LIKE = re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")


def _tail(path: Path, lines: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:]) + "\n"


def _clean_settings(values: dict) -> tuple[dict, list[str]]:
    out, secrets = {}, []
    for k, v in values.items():
        if SECRET_KEY.search(k) and isinstance(v, str):
            if v:
                secrets.append(v)
            out[k] = "***" if v else ""
        else:
            out[k] = v
    return out, secrets


def _redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if len(s) >= 6:
            text = text.replace(s, "***")
    return _TOKEN_LIKE.sub("***", text)


def target_dir() -> Path:
    dl = Path.home() / "Downloads"
    if dl.is_dir() and os.access(dl, os.W_OK):
        return dl
    d = data_dir() / "berichte"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build(dest: Path | None = None, extra: dict | None = None) -> Path:
    """Legt das Paket an und gibt seinen Pfad zurück."""
    base = data_dir()
    dest = dest or target_dir()
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / time.strftime("AI-Code-Assistant-Bericht-%Y%m%d-%H%M%S.zip")
    try:
        settings = json.loads((base / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    clean, secrets = _clean_settings(settings if isinstance(settings, dict) else {})
    from . import mcp_oauth
    secrets += mcp_oauth.geheimnisse()                         # Token der MCP-Anmeldungen, falls sie doch wo auftauchen
    info = {"version": __version__, "zeit": time.strftime("%Y-%m-%d %H:%M:%S"),
            "system": platform.platform(), "python": sys.version.split()[0], **(extra or {})}
    try:
        from . import hardware
        info["hardware"] = hardware.detect()
    except Exception as e:  # noqa: BLE001 – Bericht soll trotzdem entstehen
        info["hardware"] = f"nicht ermittelbar: {e}"
    files: list[tuple[str, str]] = [
        ("info.json", json.dumps(info, ensure_ascii=False, indent=1, default=str)),
        ("einstellungen.json", json.dumps(clean, ensure_ascii=False, indent=1)),
    ]
    for name in ("letzter_verlauf.json", "fehler_verlauf.json", "gedaechtnis_messwerte.json"):
        p = base / name
        if p.is_file():
            files.append((name, p.read_text(encoding="utf-8", errors="replace")))
    for name, lines in (("messungen.jsonl", 300), ("modellvergleich.jsonl", 30)):
        p = base / name
        if p.is_file():
            files.append((name, _tail(p, lines)))
    try:
        from . import protokoll
        log = protokoll.tail(2000)
        if log:
            files.append(("fehlerprotokoll.log", log))
    except Exception:  # noqa: BLE001 – Bericht soll trotzdem entstehen
        pass
    cmp_dir = base / "modellvergleich"
    if cmp_dir.is_dir():
        logs = sorted(cmp_dir.rglob("*_verlauf.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in logs[:MAX_CMP_FILES]:
            files.append(("modellvergleich/" + f.relative_to(cmp_dir).as_posix(),
                          f.read_text(encoding="utf-8", errors="replace")))
    total = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files:
            data = _redact(text, secrets).encode("utf-8")
            if total + len(data) > MAX_BYTES:
                break
            total += len(data)
            z.writestr(name, data)
    return path


def reveal(path: Path) -> None:
    """Datei im Explorer markieren (Windows), sonst Ordner öffnen, wenn möglich."""
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
    except OSError:
        pass
