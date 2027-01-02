"""Woran man ein Projekt der Datenbank JSSDB erkennt, und sein Modell prüfen.

Ein Projekt ist ein Ordner mit YAML- und SQL-Dateien (Format: docs/platform.md im Repository von JSSDB). Es kann der geöffnete Ordner
selbst sein oder bis zu zwei Ebenen darunter liegen."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from ...project import IGNORE_DIRS
from ..schnittstelle import Pruefung

GESPERRT = ("zugang", "datenbank")
# Stand des Modells und Protokoll der Änderungen: Darin stehen Modelltexte und der Name des Kontos auf diesem PC, keine Geheimnisse
OFFENE_WERTE = ("modell.json", "protokoll.jsonl")
ZUGANG = ("nutzer.yaml", "quellen.yaml", "nachrichten.yaml", "anmeldung.yaml", "anmeldung-geheimnis.yaml", "personen.yaml", "testdaten.schluessel",
          *OFFENE_WERTE)
ANLEITUNG = ".agents/skills/jssdb-modell/SKILL.md"
# Ordner → erster Schlüssel seiner Dateien
TEILE = {"merkmale": "merkmal", "tabellen": "tabelle", "sichten": "sicht", "hierarchien": "hierarchie", "berichte": "bericht",
         "planungen": "planung", "funktionen": "funktion", "rollen": "rolle", "uebersichten": "uebersicht", "strukturen": "struktur",
         "kurse": "kurse", "bereiche": "bereich"}
OHNE_SCHLUESSEL = ("umrechnungen", "abfragen")
EINZELN = ("zeitplan.yaml", "testdaten.yaml")           # direkt im Projektordner
DATEN = {".csv", ".xlsx", ".parquet"}                     # was `jssdb app vorschlag` einliest
BEILAGEN = {".txt", ".md", ".pdf", ".docx"}
MAX_DATEIEN, MAX_ORDNER = 3000, 300
_MELDUNG = re.compile(r"^([^\s:][^:\n]*\.(?:yaml|sql)):(\d+): (.+)$", re.M)


def _hat_teil(ordner: Path, name: str) -> bool:
    try:
        dateien = [e for e in os.scandir(ordner / name) if e.name.endswith(".yaml")][:5]
        return any(re.search(rf"^{TEILE[name]}\s*:", Path(e.path).read_text(encoding="utf-8-sig", errors="replace")[:4000], re.M) for e in dateien)
    except OSError:
        return False


def ist_projekt(ordner: Path) -> bool:
    return (ordner / ANLEITUNG).is_file() or _hat_teil(ordner, "tabellen") or _hat_teil(ordner, "merkmale")


def ist_geschuetzt(ordner: Path) -> bool:
    """Auch ohne Modelldateien: Schon die Datei mit den Nutzern oder die Datenbank selbst genügt."""
    return ist_projekt(ordner) or any((ordner / d).is_file() for d in (f"zugang/{z}" for z in ZUGANG)) \
        or (ordner / "datenbank" / "MANIFEST").is_file() or any(_hat_teil(ordner, t) for t in TEILE)


def projekte(root: Path) -> list[Path]:
    """Projekte im geöffneten Ordner. Sobald eines gefunden ist, wird darin nicht weitergesucht."""
    out, offen, n = [], [(Path(root), 0)], 0
    while offen and n < MAX_ORDNER:
        ordner, tiefe = offen.pop(0)
        n += 1
        if ist_projekt(ordner):
            out.append(ordner)
        elif tiefe < 2:
            try:
                offen += [(Path(e.path), tiefe + 1) for e in sorted(os.scandir(ordner), key=lambda e: e.name)
                          if e.is_dir(follow_symlinks=False) and e.name not in IGNORE_DIRS and not e.name.startswith(".")]
            except OSError:
                pass
    return out


def wort(pfad: str) -> str:
    """Pfad als Angabe für einen Befehl: Ein Ordner namens „--neu“ darf nicht als Schalter gelten."""
    return "./" + pfad if pfad.startswith("-") else pfad


def nur_daten(dateien: list[str]) -> bool:
    """Liegen hier Dateien, die JSSDB einlesen kann, und sonst höchstens Texte dazu?"""
    endungen = {Path(d).suffix.lower() for d in dateien if not any(t.startswith(".") for t in d.split("/"))}
    return bool(endungen & DATEN) and endungen <= DATEN | BEILAGEN


def ist_modelldatei(rel: str) -> bool:
    teile = rel.replace("\\", "/").split("/")
    return teile[-1] in EINZELN or len(teile) > 1 and teile[-2] in (*TEILE, *OHNE_SCHLUESSEL) and teile[-1].endswith((".yaml", ".sql"))


def _modelldateien(projekt: Path) -> list[str]:
    out = [f"{o}/{e.name}" for o in (*TEILE, *OHNE_SCHLUESSEL) if (projekt / o).is_dir()
           for e in os.scandir(projekt / o) if e.name.endswith((".yaml", ".sql"))]
    return sorted([*out, *(n for n in EINZELN if (projekt / n).is_file())])


def befunde(root: Path, lies) -> list[tuple[str, int, str]]:
    """`jssdb app pruefen` mit einer Kopie der Modelldateien, wie `lies` sie sieht: So lässt sich auch der Stand vor der Änderung prüfen.
    Daten braucht der Befehl nicht, und Zugangsdaten und Datenbank kommen nicht in die Kopie."""
    root = Path(root)
    lauf = Pruefung(root, (), False)
    if not (jssdb := lauf.programm("jssdb")):
        return []
    out = []
    for projekt in projekte(root):
        davor = "" if projekt == root else projekt.relative_to(root).as_posix() + "/"
        geaendert = [r.removeprefix(davor) for r in lies.geaendert if r.startswith(davor)]
        namen = {n for n in {*_modelldateien(projekt), *geaendert} if ist_modelldatei(n) and n.count("/") <= 1}
        if len(namen) > MAX_DATEIEN or not any(ist_modelldatei(g) for g in geaendert):
            continue
        with tempfile.TemporaryDirectory(prefix="aica-jssdb-") as tmp:
            for n in namen:
                if (text := lies(davor + n)) is not None:
                    ziel = Path(tmp) / n
                    ziel.parent.mkdir(exist_ok=True)
                    ziel.write_text(text, encoding="utf-8", newline="\n")
            aus = lauf.starte([jssdb, "app", "pruefen", tmp], 30, Path(tmp)) or ""
        # Der Text nennt keine anderen Zeilen: Sonst gälte er nach dem Verschieben als neu
        out += [(davor + d.replace("\\", "/"), int(z), t.strip()) for d, z, t in _MELDUNG.findall(aus.replace("\r\n", "\n"))]
    return out
