"""Befehle von gh lesen. Eigene Datei, damit Rückfrage (guard.py) und Schlüssel (gitsicher.py) sie genau gleich verstehen."""
from __future__ import annotations

import re


def gh_befehl(args: list[str]) -> tuple[str, str | None, bool]:
    """Wörter hinter „gh“ → (Gruppe, Unterbefehl, eindeutig). Der Wert von -R/--repo ist kein Unterbefehl: In „pr -R list -R o/r merge 7“
    heißt er merge. Steht davor ein anderer Schalter, ist nicht sicher, welches Wort zu ihm gehört: eindeutig = False."""
    worte, i = [], 0
    while i < len(args) and len(worte) < 2:
        t = args[i]
        if t in ("-R", "--repo"):
            i += 2
            continue
        if t.startswith("-") and not re.match(r"-R.|--repo=", t):
            return worte[0].lower() if worte else "", None, t in ("-h", "--help", "--version")
        if not t.startswith("-"):
            worte.append(t)
        i += 1
    return worte[0].lower() if worte else "", worte[1].lower() if len(worte) > 1 else None, True


def gh_api_aendert(args: list[str]) -> bool:
    """„gh api“ mit anderer Methode oder mit Inhalt, auch zusammengezogen („-iX DELETE“)."""
    return any(re.match(r"-[A-Za-z]*[XfF]|--(?:method|field|raw-field|input)\b", t) or re.search(r"method-?override", t, re.I) for t in args)
