"""Diagnosepaket: alle Verläufe und Messwerte in einer ZIP-Datei – ohne Schlüssel.

Statt einzelne Dateien aus dem Datenordner herauszusuchen, legt ein Knopf ein Paket an, das man weitergeben
kann. Schlüssel und Passwörter, die die App kennt (GitHub, Websuche, Datenbanken, MCP-Server), werden in allen
Dateien unkenntlich gemacht. Sehr kurze lassen sich nicht zuverlässig ersetzen – dann steht ein Hinweis im Bericht. Dateipfade und Code aus den eigenen Projekten bleiben enthalten – darauf weist die Oberfläche hin.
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

from . import __version__, geheim, programmpfad, protokoll, sprache
from .config import data_dir

SECRET_KEY = re.compile(r"token|key|secret|password|passwort", re.I)
MAX_CMP_FILES = 80
MAX_BYTES = 25 * 1024 * 1024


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
                secrets.append(geheim.unprotect(v)[0])      # unter Windows steht hier nur die verschlüsselte Form
            out[k] = "***" if v else ""
        else:
            out[k] = v
    return out, secrets


def _redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if len(s) >= 6:
            text = text.replace(s, "***")
    return protokoll.redact(text)


def target_dir() -> Path:
    dl = Path.home() / "Downloads"
    if dl.is_dir() and os.access(dl, os.W_OK):
        return dl
    d = data_dir() / "berichte"
    d.mkdir(parents=True, exist_ok=True)
    return d


def hinweis() -> str:
    """Was der Bericht nicht leisten kann (nach `build`)."""
    n = protokoll.kurze()
    return "" if not n else (sprache.t("{0} gespeicherte Passwörter sind", n) if n > 1 else sprache.t("Ein gespeichertes Passwort ist")) + \
        sprache.t(" kürzer als {0} Zeichen und wird im Bericht nicht ersetzt. Bitte vor dem Weitergeben "
          "nachsehen.", protokoll.MIN_LEN)


def build(dest: Path | None = None, extra: dict | None = None, laufend: dict | None = None) -> Path:
    """Legt das Paket an und gibt seinen Pfad zurück. laufend: Zwischenstand eines Auftrags, der noch arbeitet."""
    base = data_dir()
    dest = dest or target_dir()
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / time.strftime("AI-Code-Assistant-Bericht-%Y%m%d-%H%M%S.zip")
    try:
        settings = json.loads((base / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    clean, secrets = _clean_settings(settings if isinstance(settings, dict) else {})
    from . import datenbank, mcp, mcp_oauth
    secrets += mcp_oauth.geheimnisse()                         # Token der MCP-Anmeldungen, falls sie doch wo auftauchen
    for laden in (datenbank.load, mcp.load):                   # meldet ihre Passwörter und Schlüssel beim Protokoll an
        try:
            laden()
        except Exception as e:  # noqa: BLE001 – Bericht soll trotzdem entstehen
            protokoll.error("Fehlerbericht: Zugangsdaten lesen", e)
    for s in secrets:
        protokoll.add_secret(s)
    info = {"version": __version__, "zeit": time.strftime("%Y-%m-%d %H:%M:%S"),
            "system": platform.platform(), "python": sys.version.split()[0], **(extra or {})}
    if hinweis():
        info["hinweis"] = hinweis()
    try:
        from . import hardware
        info["hardware"] = hardware.detect()
    except Exception as e:  # noqa: BLE001 – Bericht soll trotzdem entstehen
        info["hardware"] = sprache.t("nicht ermittelbar: {0}", e)
    files: list[tuple[str, str]] = [
        ("info.json", json.dumps(info, ensure_ascii=False, indent=1, default=str)),
        ("einstellungen.json", json.dumps(clean, ensure_ascii=False, indent=1)),
    ]
    if laufend:
        files.append(("laufender_auftrag.json", json.dumps(laufend, ensure_ascii=False, indent=1, default=str)))
    for name in ("letzter_verlauf.json", "fehler_verlauf.json", "gedaechtnis_messwerte.json"):
        p = base / name
        if p.is_file():
            files.append((name, p.read_text(encoding="utf-8", errors="replace")))
    for name, lines in (("messungen.jsonl", 300), ("modellvergleich.jsonl", 30)):
        p = base / name
        if p.is_file():
            files.append((name, _tail(p, lines)))
    try:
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
            subprocess.Popen([programmpfad.programm("explorer"), "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
    except OSError:
        pass
