"""Schlüssel verschlüsselt ablegen (Sprint 14, R3).

GitHub-Zugang und Websuche-Schlüssel standen bisher im Klartext in settings.json. Unter Windows verschlüsselt sie
jetzt die Windows-Datenschutz-API (DPAPI): Nur dein Windows-Konto auf diesem PC kann sie wieder lesen. Eine Kopie
der Datei auf einem anderen PC oder unter einem anderen Konto ist ohne Wert.
Auf anderen Systemen bleibt der Wert lesbar, die Datei ist dann aber nur für dich lesbar (Rechte 600).
"""
from __future__ import annotations

import base64
import sys

PREFIX = "dpapi:"
_ENTROPY = b"AI Code Assistant"


def available() -> bool:
    return sys.platform == "win32"


def _blob(data: bytes):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    return BLOB, BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _call(fn_name: str, data: bytes) -> bytes:
    import ctypes
    BLOB, inp, _keep = _blob(data)
    _, ent, _keep2 = _blob(_ENTROPY)
    out = BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    fn = getattr(crypt32, fn_name)
    # 0x1 = CRYPTPROTECT_UI_FORBIDDEN: nie ein Dialogfenster
    ok = fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))
    if not ok:
        raise OSError(f"{fn_name} fehlgeschlagen")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(value: str) -> str:
    """Klartext → gespeicherte Form. Leere Werte und Nicht-Windows bleiben unverändert."""
    if not value or not available() or value.startswith(PREFIX):
        return value
    try:
        return PREFIX + base64.b64encode(_call("CryptProtectData", value.encode("utf-8"))).decode("ascii")
    except Exception:  # noqa: BLE001 – lieber unverschlüsselt speichern als den Schlüssel verlieren
        return value


def unprotect(value: str) -> tuple[str, bool]:
    """Gespeicherte Form → Klartext. Zweiter Wert False: ließ sich nicht entschlüsseln (anderer PC/anderes Konto)."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value, True
    if not available():
        return "", False
    try:
        return _call("CryptUnprotectData", base64.b64decode(value[len(PREFIX):])).decode("utf-8"), True
    except Exception:  # noqa: BLE001
        return "", False
