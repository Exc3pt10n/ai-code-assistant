"""Sprache der App: Deutsch oder Englisch.

Der deutsche Text im Code ist zugleich der Schlüssel, die Übersetzungen stehen in texte_en.json (Oberfläche: ui/en.json).
Fehlt eine, bleibt der deutsche Text stehen. Werte kommen über Platzhalter hinein: t("Zweig {0} angelegt.", name).
Mehrzahl in der Übersetzung: „{0} {0|file|files}“ wählt nach dem Wert von {0}.

Anweisungen an das Modell gehören nicht hierher. Wo sie eine Antwort in der Sprache des Nutzers verlangen, steht name()."""
from __future__ import annotations

import functools
import json
import locale
import os
import re
from pathlib import Path

SPRACHEN = ("de", "en")
_PLATZ = re.compile(r"\{(\d+)(?:\|([^|{}]*)\|([^{}]*))?\}")
_EINS = re.compile(r"\D*0*1")
_gewaehlt = "auto"


@functools.lru_cache(maxsize=1)
def vom_system() -> str:
    """Deutsch auf einem deutschsprachigen System, sonst Englisch."""
    if os.name == "nt":
        try:
            import ctypes
            return "de" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07 else "en"
        except (AttributeError, OSError):
            pass
    name = next((v for k in ("LC_ALL", "LC_MESSAGES", "LANG") if (v := os.environ.get(k))), "") or locale.getlocale()[0] or ""
    return "de" if name.lower().startswith(("de", "german")) else "en"


def name() -> str:
    """Name der Sprache für Anweisungen an das Modell."""
    return "English" if aktuell() == "en" else "German"


def setzen(wert) -> None:
    """Einstellung „language“ übernehmen: de, en oder auto."""
    global _gewaehlt
    _gewaehlt = wert if wert in SPRACHEN else "auto"


def aktuell() -> str:
    fest = os.environ.get("KERN_SPRACHE", "").strip().lower()       # für Tests und Skripte
    if fest in SPRACHEN:
        return fest
    return _gewaehlt if _gewaehlt in SPRACHEN else vom_system()


@functools.lru_cache(maxsize=1)
def _texte() -> dict:
    return json.loads((Path(__file__).parent / "texte_en.json").read_text(encoding="utf-8"))


def t(text: str, *werte) -> str:
    """Text in der eingestellten Sprache, Werte eingesetzt."""
    if aktuell() == "en":
        text = _texte().get(text, text)
    if not werte:
        return text

    def wert(m):
        v = str(werte[int(m[1])])
        return v if m[2] is None else m[2] if _EINS.fullmatch(v.strip()) else m[3]
    return _PLATZ.sub(wert, text)


def tief(obj, *felder):
    """Kopie einer Tabelle aus dem Code (Listen, Wörterbücher), in der die Texte der genannten Felder übersetzt sind."""
    if isinstance(obj, dict):
        return {k: t(v) if k in felder and isinstance(v, str) else tief(v, *felder) for k, v in obj.items()}
    return [tief(x, *felder) for x in obj] if isinstance(obj, (list, tuple)) else obj


def beginnt(text: str, *anfaenge: str) -> bool:
    """Beginnt der Text mit einem dieser Anfänge? Vergleicht auf Deutsch und Englisch (Sprache mitten im Lauf gewechselt)."""
    return str(text or "").startswith(tuple(x for a in anfaenge for x in (a, _texte().get(a, a))))


def tausend(n: int) -> str:
    """Große Zahl mit Trennzeichen: 24.576 oder 24,576."""
    return f"{n:,}" if aktuell() == "en" else f"{n:,}".replace(",", ".")


def zahl(wert) -> str:
    """Kommazahl in der Schreibweise der Sprache: 1,5 oder 1.5."""
    return str(wert) if aktuell() == "en" else str(wert).replace(".", ",")
