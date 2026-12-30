"""Vorlage des Projekts für Pull-Requests: finden und prüfen, ob eine Beschreibung ihre Abschnitte enthält.

GitHub setzt die Vorlage nur im Browser ein, über die API nicht. Gesehen 30.12.2026 (crewzee): Der Pull-Request ging ohne den
Abschnitt auf, den das Projekt darin verlangt."""
from __future__ import annotations

import re
from pathlib import Path

ORTE = (".github", "", "docs")               # in dieser Reihenfolge sucht auch GitHub
NAMEN = {"pull_request_template.md", "pull_request_template.txt", "pull_request_template"}
MAX = 20_000                                 # Zeichen; länger ist keine Vorlage mehr


def finden(root) -> tuple[str, str] | None:
    """→ (Pfad im Projekt, Text) oder None. Ein Ordner mit mehreren Vorlagen zählt nicht: Dort wählt auch GitHub keine aus."""
    root = Path(root).resolve()
    for ort in ORTE:
        try:
            for p in sorted((root / ort).iterdir()):
                if p.name.lower() in NAMEN and p.is_file() and p.resolve().is_relative_to(root):
                    text = p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").strip()
                    if text and len(text) <= MAX:
                        return p.relative_to(root).as_posix(), text
        except OSError:
            continue
    return None


def _zeilen(text: str) -> list[str]:
    """Sichtbare Zeilen: ohne HTML-Kommentare und ohne Codeblöcke."""
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", text.replace("\r\n", "\n"), flags=re.S)
    out, zaun = [], ""
    for z in text.split("\n"):
        m = re.match(r" {0,3}(`{3,}|~{3,})", z)
        if zaun:
            if m and m[1].startswith(zaun):
                zaun = ""
        elif m:
            zaun = m[1]
        elif z.strip():
            out.append(z.strip())
    return out


def _kern(zeile: str) -> str:
    return " ".join(re.findall(r"\w+", zeile.lower()))


def fehlende(vorlage: str, text: str) -> list[str]:
    """Überschriften der Vorlage, die in der Beschreibung fehlen. Hat sie keine, zählt ihre erste Zeile, wenn gar keine vorkommt."""
    def koepfe(t: str) -> list[str]:
        return [m[1] for z in _zeilen(t) if (m := re.match(r"#{1,6}\s+(.*?)\s*#*$", z)) and _kern(m[1])]
    da = {_kern(k) for k in koepfe(text)}
    if soll := koepfe(vorlage):
        return [k for k in dict.fromkeys(soll) if _kern(k) not in da]
    zeilen, hier = [z for z in _zeilen(vorlage) if _kern(z)], {_kern(z) for z in _zeilen(text)}
    return [] if not zeilen or any(_kern(z) in hier for z in zeilen) else zeilen[:1]
