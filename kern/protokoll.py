"""Fehlerprotokoll (Sprint 14, R2).

Das App-Fenster hat keine Konsole – ein Fehler in einem Hintergrund-Thread oder im lokalen Server verschwand bisher
spurlos. Jetzt landet er mit Ablauf (Traceback) in <Datenordner>/logs/app.log: rotierend, höchstens 4 × 1 MB.
Schlüssel und Passwörter, die die App kennt, werden vor dem Schreiben unkenntlich gemacht. Das Protokoll bleibt auf diesem PC; es
kommt nur in ein Diagnosepaket, das du selbst anlegst.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import re
import secrets
import sys
import threading
from pathlib import Path

LOG = logging.getLogger("kern")
_TOKEN = re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")
# Zugangsdaten in einer Adresse: http://name:passwort@rechner
_URL_LOGIN = re.compile(r"""(?<=://)(?:[^/\s:@"'<>]{0,200}:[^/\s@"'<>]{1,200}|[^/\s:@"'<>]{16,200})@""")
MIN_LEN = 8                 # Kürzeres nicht ersetzen: sonst würden auch gewöhnliche Wörter unleserlich
_secrets: set[str] = set()
_kurz: set[str] = set()
_ready = False


def add_secret(value: str):
    """Einen Schlüssel merken, der im Protokoll nie im Klartext stehen darf."""
    if not value:
        return
    if len(value) < MIN_LEN:
        _kurz.add(value)
        return
    form = value
    for _ in range(3):          # auch so, wie er in JSON (und JSON in JSON) steht: aus \ wird dort \\
        _secrets.add(form)
        _secrets.add(json.dumps(form, ensure_ascii=False)[1:-1])
        form = json.dumps(form)[1:-1]


def kurze() -> int:
    """Wie viele bekannte Passwörter sind zu kurz, um sie überall zu ersetzen?"""
    return len(_kurz)


def redact(text: str) -> str:
    text = _URL_LOGIN.sub("***@", _TOKEN.sub("***", text))
    for s in sorted(_secrets, key=len, reverse=True):       # lange zuerst: einer kann Teil eines anderen sein
        text = text.replace(s, "***")
    return text


class _Redact(logging.Filter):
    def filter(self, record):
        record.msg = redact(record.getMessage())
        record.args = ()
        if record.exc_info:
            import traceback
            record.exc_text = redact("".join(traceback.format_exception(*record.exc_info)))
            record.exc_info = None
        return True


def log_dir() -> Path:
    from .config import data_dir
    return data_dir() / "logs"


def log_file() -> Path:
    return log_dir() / "app.log"


class _Privat(logging.handlers.RotatingFileHandler):
    """Protokoll, das nur dieser Benutzer lesen darf – auch in einem selbst gewählten Datenordner."""

    def _open(self):
        os.close(os.open(self.baseFilename, os.O_WRONLY | os.O_CREAT, 0o600))
        try:
            os.chmod(self.baseFilename, 0o600)               # angelegt von einer älteren Version
        except OSError:
            pass
        return super()._open()


def setup(path: Path | None = None) -> Path:
    """Protokoll einrichten und unbehandelte Fehler aus allen Threads abfangen (einmal je Prozess)."""
    global _ready
    path = path or log_file()
    if _ready:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    h = _Privat(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s"))
    h.addFilter(_Redact())
    LOG.addHandler(h)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False

    def hook(t, v, tb):
        if issubclass(t, KeyboardInterrupt):
            return sys.__excepthook__(t, v, tb)
        LOG.critical("Unbehandelter Fehler", exc_info=(t, v, tb))

    def thread_hook(a):
        if a.exc_type is SystemExit:
            return
        LOG.error("Unbehandelter Fehler im Thread %s", getattr(a.thread, "name", "?"),
                  exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    sys.excepthook = hook
    threading.excepthook = thread_hook
    _ready = True
    return path


def error(message: str, exc: BaseException | None = None) -> str:
    """Fehler mit kurzer Nummer festhalten; die Nummer zeigt die Oberfläche, damit man ihn im Protokoll findet."""
    ref = secrets.token_hex(3)
    LOG.error("[%s] %s", ref, message, exc_info=(type(exc), exc, exc.__traceback__) if exc else None)
    return ref


def tail(lines: int = 400) -> str:
    """Letzte Zeilen des Protokolls (für das Diagnosepaket), bereits ohne Schlüssel."""
    for h in LOG.handlers:
        try:
            h.flush()
        except Exception:  # noqa: BLE001
            pass
    try:
        text = log_file().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return redact("\n".join(text.splitlines()[-lines:]))
