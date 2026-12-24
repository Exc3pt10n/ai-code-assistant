"""Speichersparmodus für Ollama (Windows): halb so großer Zwischenspeicher (KV-Cache).

Ollama liest dafür zwei Umgebungsvariablen beim Start. Mit q8_0 statt 16 Bit braucht der
Zwischenspeicher die Hälfte – auf einer 8-GB-Grafikkarte passt dann etwa doppelt so viel Kontext.
Der Qualitätsverlust gilt als sehr gering. Gesetzt wird nur für den eigenen Windows-Benutzer
(HKCU\\Environment), danach wird Ollama neu gestartet.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from . import sprache

VARS = {"OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _read_user_env() -> dict[str, str]:
    if os.name != "nt":
        return {k: os.environ.get(k, "") for k in VARS}
    import winreg
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            for k in VARS:
                try:
                    out[k] = str(winreg.QueryValueEx(key, k)[0])
                except OSError:
                    out[k] = ""
    except OSError:
        out = {k: "" for k in VARS}
    return out


def effective(log: Path | None = None) -> bool | None:
    """Nutzt der laufende Ollama-Server die Einstellungen wirklich? Liest Ollamas eigenes Protokoll
    (beim Start schreibt Ollama dort seine Einstellungen). None = nicht feststellbar."""
    if log is None:
        base = os.environ.get("LOCALAPPDATA")
        if os.name != "nt" or not base:
            return None
        log = Path(base) / "Ollama" / "server.log"
    try:   # Anfang (neue Datei je Start) und Ende (falls Ollama anhängt) lesen
        with open(log, "rb") as f:
            head = f.read(300_000)
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(len(head), size - 300_000))
            text = (head + b"\n" + f.read()).decode("utf-8", "replace")
    except OSError:
        return None
    i = text.rfind("server config")
    if i < 0:
        return None
    end = text.find("\n", i)
    line = text[i:end if end > 0 else None]
    if "OLLAMA_KV_CACHE_TYPE" not in line:     # unbekanntes Format: lieber nichts behaupten
        return None
    return "OLLAMA_KV_CACHE_TYPE:q8_0" in line and "OLLAMA_FLASH_ATTENTION:true" in line


def status() -> dict:
    cur = _read_user_env()
    return {"supported": os.name == "nt", "active": all(cur.get(k) == v for k, v in VARS.items()),
            "effective": effective(), "values": cur}


def _ollama_app() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    for p in (Path(base) / "Programs" / "Ollama" / "ollama app.exe", Path(base) / "Programs" / "Ollama" / "ollama.exe"):
        if p.exists():
            return p
    return None


def enable() -> str:
    """Setzt die Variablen für den Benutzer und startet Ollama neu. Gibt eine Meldung zurück."""
    if os.name != "nt":
        raise ValueError(sprache.t("Nur unter Windows automatisch möglich. Sonst die Variablen ")
                         + ", ".join(f"{k}={v}" for k, v in VARS.items()) + sprache.t(" für Ollama setzen."))
    import ctypes
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        for k, v in VARS.items():
            winreg.SetValueEx(key, k, 0, winreg.REG_SZ, v)
    try:   # anderen Programmen Bescheid geben, dass sich die Umgebung geändert hat
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, None)
    except Exception:  # noqa: BLE001
        pass
    from . import programmpfad
    app = _ollama_app()
    for exe in ("ollama app.exe", "ollama.exe"):
        subprocess.run([programmpfad.programm("taskkill"), "/IM", exe, "/F"], capture_output=True, creationflags=NO_WINDOW)
    time.sleep(2)
    if app is None:
        return (sprache.t("Speichersparmodus eingerichtet. Bitte Ollama jetzt einmal selbst starten "
                "(Startmenü → Ollama), damit er wirkt."))
    env = {**os.environ, **VARS}
    subprocess.Popen([str(app)] if app.name == "ollama app.exe" else [str(app), "serve"], env=env,
                     creationflags=NO_WINDOW | 0x00000008, close_fds=True)   # DETACHED_PROCESS
    return (sprache.t("Speichersparmodus eingerichtet, Ollama wird neu gestartet. Steht danach „nutzt ihn noch nicht“, "
            "Ollama bitte einmal von Hand beenden und neu öffnen."))
