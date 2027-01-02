"""Die Seite von JSSDB (`jssdb app starten`) mit Übersichten, Berichten und Planungen, als Anwendung zum Öffnen und Beenden."""
from __future__ import annotations

import os
import re
import shlex
import socket
from pathlib import Path

from ... import programmpfad, sprache
from ..schnittstelle import Abbruch, Anwendung
from . import modellordner

PORT = 4080                    # Vorgabe von JSSDB
OFFEN = "database is open elsewhere"


def _ordner(befehl: str) -> str | None:
    """Projekt aus „jssdb app starten PROJEKT“, None = ein anderer Befehl."""
    try:
        worte = [w.strip("\"'") for w in shlex.split(befehl, posix=os.name != "nt")]
    except ValueError:
        return None
    for i, w in enumerate(worte):
        if re.split(r"[\\/]", w)[-1].lower() in ("jssdb", "jssdb.exe") and worte[i + 1:i + 3] == ["app", "starten"]:
            return worte[i + 3] if len(worte) > i + 3 else ""
    return None


def _port_frei() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
            return False
    except OSError:
        return True


def _fehler(ausgabe: str) -> str:
    if OFFEN in ausgabe:
        return sprache.t("Die Datenbank ist schon woanders geöffnet. Läuft JSSDB noch in einem anderen Fenster, oder lädt es gerade Daten?")
    return ausgabe.strip()


def anwendungen(root: Path) -> list[Anwendung]:
    projekte = modellordner.projekte(root)

    def eine(p: Path) -> Anwendung:
        ort = p.relative_to(root).as_posix()

        def befehl() -> list[str]:
            if not (exe := programmpfad.finde("jssdb", root)):
                raise Abbruch(sprache.t("Das Programm jssdb wurde nicht gefunden. Ist es installiert und im Suchpfad?"))
            return [exe, "app", "starten", modellordner.wort(ort), *([] if _port_frei() else ["--port", "0"])]      # 0: JSSDB nimmt einen freien

        def gehoert(text: str) -> bool:
            o = _ordner(text)
            return o is not None and (len(projekte) == 1 or os.path.realpath(root / o) == os.path.realpath(p))
        return Anwendung(ort, "JSSDB" if len(projekte) == 1 else f"JSSDB · {ort}", sprache.t("Dashboard öffnen"), befehl, gehoert, _fehler)
    return [eine(p) for p in projekte]
