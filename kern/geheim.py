"""Schlüssel verschlüsselt ablegen (Sprint 14, R3).

GitHub-Zugang und Websuche-Schlüssel standen bisher im Klartext in settings.json. Unter Windows verschlüsselt sie
jetzt die Windows-Datenschutz-API (DPAPI): Nur dein Windows-Konto auf diesem PC kann sie wieder lesen. Eine Kopie
der Datei auf einem anderen PC oder unter einem anderen Konto ist ohne Wert.
Auf anderen Systemen bleibt der Wert lesbar, die Datei ist dann aber nur für dich lesbar (Rechte 600).
"""
from __future__ import annotations

import base64
import re
import sys

PREFIX = "dpapi:"
MASKE = "********"
_ENTROPY = b"AI Code Assistant"
_klartext = False           # Verschlüsseln ist seit dem Start mindestens einmal gescheitert

# Woran sich ein Geheimnis in freien Angaben erkennen lässt: am Namen davor oder an seiner Form
_NAME = r"[\w.-]*(?:passwor[dt]|passwd|pwd|passphrase|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)"
NAME = re.compile(r"(?i)(?:.*[^a-z])?(?:key|auth|credentials?)|.*(?:pass|pwd|secret|token|api_?key)[\w-]*")
_ANGABE = re.compile(rf"(?i)(?<![\w.-])({_NAME}\s*[=:]\s*)(\{{[^}}]*\}}|[^;]+)")
_SCHALTER = re.compile(rf"(?i)-{{1,2}}{_NAME}|--?(?:key|auth|bearer)")
_FORM = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|glpat-[\w-]{20,}|sk-[\w-]{20,}|xox[abprs]-[\w-]{10,}|"
                   r"(?<=bearer )[\w.~+/=-]{8,}|(?<=://)[^/\s:@]+:[^/\s@]+(?=@)", re.IGNORECASE)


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


def umstellen_moeglich() -> bool:
    """Lohnt es sich, im Klartext gespeicherte Angaben früherer Versionen zu verschlüsseln?"""
    return available() and not _klartext


def protect(value: str) -> str:
    """Klartext → gespeicherte Form. Leere Werte und Nicht-Windows bleiben unverändert."""
    if not value or not available() or value.startswith(PREFIX):
        return value
    try:
        return PREFIX + base64.b64encode(_call("CryptProtectData", value.encode("utf-8"))).decode("ascii")
    except Exception:  # noqa: BLE001 – lieber unverschlüsselt speichern als den Schlüssel verlieren, aber es sagen
        global _klartext
        if not _klartext:
            _klartext = True
            from . import protokoll
            protokoll.LOG.warning("Windows konnte einen Schlüssel nicht verschlüsseln, er liegt im Klartext im Datenordner")
        return value


def hinweise() -> list[str]:
    """Für die Oberfläche: sagen, wenn etwas unverschlüsselt gespeichert werden musste."""
    return ["Windows konnte einen Schlüssel oder ein Passwort nicht verschlüsseln. Es liegt jetzt unverschlüsselt im "
            "Datenordner. Starte die App neu und speichere den Zugang noch einmal."] if _klartext else []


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


# ------------------------------------------------------------------------------------------- Freie Angaben
def verdecken(text: str) -> tuple[str, list[str]]:
    """(Text mit ******** statt der Geheimnisse darin, die Geheimnisse) – z. B. „PWD=…“ in weiteren DB-Angaben."""
    if text.startswith(PREFIX):                 # hier nicht zu entschlüsseln
        return MASKE, []
    fund: list[str] = []

    def angabe(m):
        fund.append(m[2].strip("{}"))
        return m[1] + MASKE

    def form(m):
        fund.append(m[0])
        if ":" in m[0]:                         # name:passwort@ – das Passwort auch für sich allein
            fund.append(m[0].split(":", 1)[1])
        return MASKE
    return _FORM.sub(form, _ANGABE.sub(angabe, text)), fund


def verdecken_liste(args: list[str]) -> tuple[list[str], list[str]]:
    """Dasselbe für Programmargumente, auch „--token WERT“ in zwei Teilen."""
    out, fund = [], []
    for i, a in enumerate(args):
        if i and _SCHALTER.fullmatch(args[i - 1]) and a and not a.startswith("-") and a != MASKE:
            out.append(MASKE)
            if not a.startswith(PREFIX):
                fund.append(a)
            continue
        neu, f = verdecken(a)
        out.append(neu)
        fund += f
    return out, fund


def aufdecken(neu: list[str], alt: list[str]) -> list[str]:
    """Die Oberfläche kennt nur ********: beim Speichern die alten Werte wieder einsetzen."""
    werte = {m[1].lower(): m[2] for a in alt if not a.startswith(PREFIX) for m in _ANGABE.finditer(a)}
    verdeckt, benutzt, out = verdecken_liste(alt)[0], set(), []
    for i, a in enumerate(neu):
        a = _ANGABE.sub(lambda m: m[1] + (werte.get(m[1].lower(), m[2]) if m[2].strip() == MASKE else m[2]), a)
        if MASKE in a:
            # sonst muss die ganze Angabe passen, bei „--token ********“ auch der Schalter davor
            j = next((j for j, v in enumerate(verdeckt) if v == a and j not in benutzt
                      and (a != MASKE or i == j == 0 or i and j and neu[i - 1] in (alt[j - 1], verdeckt[j - 1]))), None)
            if j is None:
                raise ValueError("Bitte den verdeckten Wert (********) neu eintragen.")
            benutzt.add(j)
            a = alt[j]
        out.append(a)
    return out


def anmelden(werte: dict[str, str]) -> None:
    """Umgebungswerte (Name → Wert) fürs Protokoll und den Fehlerbericht als geheim merken. Offensichtlich harmlose
    (Adresse, Pfad, Zahl, einfaches Wort) nur, wenn der Name nach einem Geheimnis klingt."""
    from . import protokoll
    for name, wert in werte.items():
        for teil in verdecken(wert)[1]:
            protokoll.add_secret(teil)
        if _HARMLOS.fullmatch(wert) and (not NAME.fullmatch(name) or len(wert) < protokoll.MIN_LEN):
            continue
        protokoll.add_secret(wert)


_HARMLOS = re.compile(r"[a-z]{0,16}|[A-Z]{0,16}|[A-Z]?[a-z]{0,15}|[\d.,:]+|(?:[A-Za-z]:)?[\\/.~].*|https?://[^@\s]*", re.DOTALL)
