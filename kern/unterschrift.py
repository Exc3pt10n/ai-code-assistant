"""Unterschrift für Updates (Ed25519, RFC 8032) in reinem Python.

Der Herausgeber unterschreibt jede Version auf seinem eigenen Rechner (`freigeben.py`). Der Updater prüft die
Unterschrift gegen die hier fest hinterlegten öffentlichen Schlüssel. Der private Schlüssel liegt weder im Repository
noch bei GitHub.

Wäre `OEFFENTLICH` leer, zählten allein die Prüfsummen. Mehrere Einträge sind
erlaubt, damit sich ein Schlüssel wechseln lässt: erst den neuen dazu, eine Version später den alten weg.

Die Rechnung läuft nicht in gleichbleibender Zeit. Für Unterschriften am eigenen Rechner spielt das keine Rolle, für
einen Dienst im Netz wäre das Modul ungeeignet.
"""
from __future__ import annotations

import hashlib
import json
import re

# Öffentliche Schlüssel des Herausgebers, je 64 Hex-Zeichen
OEFFENTLICH: tuple[str, ...] = (
    "815e322b4dcc1275b4320d4c8f9ebe8c8f46448e97d5c6fde4fed6f7957e2c2b",       # seit 0.30.56
)
DATEI = "SHA256SUMS.txt.sig"             # liegt dem Release neben SHA256SUMS.txt bei

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, -1, _P) % _P
_WURZEL = pow(2, (_P - 1) // 4, _P)


def _x(y: int, vorzeichen: int) -> int | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, -1, _P) % _P
    if not x2:
        return None if vorzeichen else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _WURZEL % _P
    if (x * x - x2) % _P:
        return None
    return _P - x if x & 1 != vorzeichen else x


# Punkte als (X, Y, Z, T) mit x = X/Z, y = Y/Z, x*y = T/Z
def _plus(p, q):
    a, b = (p[1] - p[0]) * (q[1] - q[0]) % _P, (p[1] + p[0]) * (q[1] + q[0]) % _P
    c, d = 2 * p[3] * q[3] * _D % _P, 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _mal(s: int, p):
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _plus(q, p)
        p, s = _plus(p, p), s >> 1
    return q


def _gleich(p, q) -> bool:
    return not ((p[0] * q[2] - q[0] * p[2]) % _P or (p[1] * q[2] - q[1] * p[2]) % _P)


_BY = 4 * pow(5, -1, _P) % _P
_BX = _x(_BY, 0)
_B = (_BX, _BY, 1, _BX * _BY % _P)


def _packen(p) -> bytes:
    z = pow(p[2], -1, _P)
    return ((p[1] * z % _P) | ((p[0] * z % _P & 1) << 255)).to_bytes(32, "little")


def _entpacken(b: bytes):
    y = int.from_bytes(b, "little")
    y, vorzeichen = y & ((1 << 255) - 1), y >> 255
    x = _x(y, vorzeichen)
    return None if x is None else (x, y, 1, x * y % _P)


def _zahl(*teile: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(teile)).digest(), "little") % _L


def _teile(privat: bytes) -> tuple[int, bytes]:
    if len(privat) != 32:
        raise ValueError("privater Schlüssel: 32 Bytes erwartet")
    h = hashlib.sha512(privat).digest()
    return (int.from_bytes(h[:32], "little") & ((1 << 254) - 8)) | (1 << 254), h[32:]


def oeffentlich(privat: bytes) -> bytes:
    return _packen(_mal(_teile(privat)[0], _B))


def unterschreiben(privat: bytes, inhalt: bytes) -> bytes:
    a, vorsatz = _teile(privat)
    r = _zahl(vorsatz, inhalt)
    rb = _packen(_mal(r, _B))
    return rb + ((r + _zahl(rb, oeffentlich(privat), inhalt) * a) % _L).to_bytes(32, "little")


def pruefen(schluessel: bytes, inhalt: bytes, unterschrift: bytes) -> bool:
    if len(schluessel) != 32 or len(unterschrift) != 64:
        return False
    a, r, s = _entpacken(schluessel), _entpacken(unterschrift[:32]), int.from_bytes(unterschrift[32:], "little")
    if a is None or r is None or s >= _L:
        return False
    return _gleich(_mal(s, _B), _plus(r, _mal(_zahl(unterschrift[:32], schluessel, inhalt), a)))


# ------------------------------------------------------------------------------------------------ Freigabe einer Version
def _inhalt(version: str, commit: str, summen: bytes) -> bytes:
    """Was unterschrieben wird: Version, Commit und über die Prüfsummen jede Datei des Release."""
    return f"AI Code Assistant Update 1\n{version}\n{commit}\n{hashlib.sha256(summen).hexdigest()}\n".encode("ascii")


def freigabe(privat: bytes, version: str, commit: str, summen: bytes) -> dict:
    return {"version": version, "commit": commit, "unterschrift": unterschreiben(privat, _inhalt(version, commit, summen)).hex()}


def freigegeben(daten: bytes, version: str, summen: bytes) -> str | None:
    """Der freigegebene Commit, wenn die Unterschrift zu Version, Prüfsummen und einem hinterlegten Schlüssel passt."""
    try:
        d = json.loads(daten.decode("utf-8"))
        commit, unterschrift = d["commit"], bytes.fromhex(d["unterschrift"])
        if d["version"] != version or not re.fullmatch(r"[0-9a-f]{40}", commit):
            return None
        inhalt = _inhalt(version, commit, summen)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return commit if any(pruefen(bytes.fromhex(k), inhalt, unterschrift) for k in OEFFENTLICH) else None
