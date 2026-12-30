"""Beschreibung eines vorhandenen Pull-Requests ändern: aus dem alten Text und dem Wunsch des Modells den neuen machen.

Gefragt und gesendet wird in Toolbox.t_edit_pull_request."""
from __future__ import annotations

import re

from . import fremdtext, herkunft

MAX = 65_536                                 # Grenze von GitHub
ARTEN = ("append", "replace", "whole")
_HINWEIS = re.compile(r"(?:^|\n+)---\n[^\n]*" + re.escape(herkunft.REPO) + r"[^\n]*\s*$")


class Fehler(Exception):
    """Meldung für das Modell."""


def glatt(text) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def _ohne_rand(text: str) -> str:
    """github_issue zeigt jede Zeile mit „| “ davor, manche Modelle schreiben das mit ab."""
    zeilen = text.split("\n")
    return "\n".join(z[2:] for z in zeilen) if all(z == "|" or z.startswith("| ") for z in zeilen) else text


def neu(alt: str, art: str, text: str, stelle: str = "") -> str:
    """→ neuer Text. Der Hinweis auf AICA am Ende (herkunft.py) bleibt immer stehen."""
    alt, text = glatt(alt), glatt(text).strip("\n")
    m = _HINWEIS.search(alt)
    rumpf, ende = (alt[:m.start()], alt[m.start():].strip("\n")) if m else (alt, "")
    if art == "append":
        if text.strip() in rumpf:
            return alt
        rumpf = f"{rumpf.rstrip()}\n\n{text}" if rumpf.strip() else text
    elif art == "whole":
        rumpf = text
        if ende and herkunft.REPO in text:
            ende = ""
    else:
        stelle = glatt(stelle).strip("\n")
        if not stelle.strip():
            raise Fehler("mode replace needs `old_text`, the exact passage to replace")
        treffer = next((s for s in dict.fromkeys((stelle, _ohne_rand(stelle), fremdtext.echt(_ohne_rand(stelle)))) if s in rumpf), None)
        if treffer is None:
            raise Fehler("`old_text` is not in the description. Read the pull request again with github_issue and copy the passage exactly, "
                         "without the \"| \" at the start of each line")
        if rumpf.count(treffer) > 1:
            raise Fehler("`old_text` occurs more than once in the description. Copy more lines around it")
        rumpf = rumpf.replace(treffer, text)
    return f"{rumpf.rstrip()}\n\n{ende}" if ende and rumpf.strip() else ende or rumpf.rstrip()
