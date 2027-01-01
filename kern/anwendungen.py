"""Anwendungen, die ein Plugin zum offenen Projekt kennt, etwa das Dashboard einer Datenbank: öffnen und beenden per Schaltfläche.

Sie laufen als Programm im Hintergrund (programme.py). Hat das Modell die Anwendung schon gestartet, öffnet die Schaltfläche diese."""
from __future__ import annotations

import os
import shlex
import subprocess
import threading
import time
from pathlib import Path

from . import plugins, programme, sprache

WARTEN = 30.0                  # so lange darf ein Start dauern, bis die Adresse da ist
_START = threading.Lock()      # zwei Klicks kurz nacheinander starten nur einmal


def _zeile(argv: list[str]) -> str:
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def _programm(anwendung, manager) -> "programme.Program | None":
    return next((p for p in manager.running() if anwendung.gehoert(p.command)), None)


def liste(root, settings, manager) -> list[dict]:
    """Für die Oberfläche: was es gibt und ob es läuft."""
    out = []
    for a in plugins.anwendungen(root, settings):
        p = _programm(a, manager)
        out.append({"id": a.id, "name": a.name, "knopf": a.knopf, "key": p.key if p else "", "adresse": p.adresse if p else ""})
    return out


def oeffnen(kennung: str, root, settings, manager) -> str:
    """Adresse der Anwendung; startet sie, wenn sie nicht läuft. ValueError mit übersetztem Grund, wenn es nicht geht."""
    a = next((a for a in plugins.anwendungen(root, settings) if a.id == kennung), None)
    if a is None:
        raise ValueError(sprache.t("Diese Anwendung gibt es im offenen Projekt nicht mehr."))
    with _START:
        p = _programm(a, manager)
        if p is None:
            if len(manager.running()) >= programme.MAX_PROGRAMS:
                raise ValueError(sprache.t("Es laufen schon {0} Programme. Beende erst eines unter „Hintergrund“.", programme.MAX_PROGRAMS))
            try:
                argv = a.befehl()
                p = manager.start(_zeile([Path(argv[0]).stem, *argv[1:]]), argv, Path(root), {**os.environ, "NO_COLOR": "1"}, nutzer=True)
            except (plugins.Abbruch, OSError) as e:
                raise ValueError(str(e)) from None
        ende = time.monotonic() + WARTEN
        while p.running and not p.adresse and time.monotonic() < ende:
            time.sleep(0.05)
        if not p.running:
            p.done.wait(2)
            manager.programs.pop(p.id, None)
            if not p.stopped_by:
                raise ValueError(sprache.t("{0} ließ sich nicht starten: {1}", a.name, a.fehler(p.tail(8)) or sprache.t("Exit {0}", p.code)))
            raise ValueError(sprache.t("Dieses Programm läuft nicht mehr."))
        if not p.adresse:
            raise ValueError(sprache.t("{0} läuft, hat aber noch keine Adresse genannt. Versuch es gleich noch einmal.", a.name))
        return p.adresse
