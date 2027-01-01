"""Welche Befehle von jssdb immer eine Rückfrage brauchen und welche nur der Nutzer selbst eingibt."""
from __future__ import annotations

import re

from ... import geheimdateien, sprache

_AUFRUF = re.compile(r"\bjssdb(?:\.exe)?[\"']?[\s\"',]+(?:--\s+)?([^;&|\n]*)", re.I)
_MIT_WERT = {"--data", "--name", "--blatt", "--quelle", "--port", "--rollen", "--nutzer", "--ca", "--ja", "--sicherungen", "--adresse",
             "--zertifikat", "--schluessel", "--an", "--von", "--bereich", "--tabelle", "--stichtag", "--lieferung"}
# Diese Befehle richten Zugänge ein oder zeigen, was im Ordner zugang steht
_ZUGANG = {"nutzer", "nachricht", "anmeldung", "protokoll"}
# Ändern keine Daten und zeigen keine Zugänge. Alles andere fragt, auch Befehle, die es erst in einer neueren Fassung gibt
_HARMLOS = {"", "pruefen", "katalog", "suche", "verwendung", "vorschlag", "vorschau", "anleitung", "laeufe", "bericht", "mcp", "testdaten"}


def nach_aussen(settings) -> bool:
    """Verlässt das, was das gewählte Modell liest, den PC?"""
    url = settings.get("openai_url") if settings.get("backend") == "openai" else settings.get("ollama_url")
    return geheimdateien.geht_nach_aussen(settings.get("model"), url or "")


def _angaben(text: str) -> tuple[list[str], set[str]]:
    """(Angaben ohne Schalter, Schalter)"""
    frei, schalter, woerter = [], set(), [w for w in re.split(r"[\s\"',()\[\]]+", text) if w]
    i = 0
    while i < len(woerter):
        w = woerter[i]
        if w.startswith("--"):
            schalter.add(w)
            i += w in _MIT_WERT
        else:
            frei.append(w)
        i += 1
    return frei, schalter


def regel(teil: str, settings) -> tuple[str, str] | None:
    out = None
    for m in _AUFRUF.finditer(teil):
        out = out and out[:2]                        # mehrere Aufrufe: kein einfacher Start mehr
        frei, schalter = _angaben(m[1])
        if not frei:
            continue
        if frei[0] != "app":
            if "--data" in schalter:
                out = out or ("fragen", sprache.t("greift direkt auf eine Datenbank von JSSDB zu"))
            continue
        befehl, rest = (frei[1] if len(frei) > 1 else ""), frei[2:]
        if befehl in _ZUGANG or befehl == "quelle" and (len(rest) != 2 or "--loeschen" in schalter):
            return "sperren", sprache.t("Zugänge zu JSSDB richtet nur der Nutzer selbst ein")
        if befehl == "ausfuehren":
            out = out or ("fragen", sprache.t("lädt Daten und ändert die gespeicherten Tabellen in JSSDB"))
        elif befehl == "starten":
            start = ("fragen", sprache.t("startet die Seite von JSSDB, über die sich Daten laden und Planwerte ändern lassen"))
            # Nur auf diesem PC und ohne weitere Angaben: Dann reicht es, wenn der Nutzer den Start im Auftrag verlangt hat
            out = out or ((*start, "start") if len(rest) <= 1 and schalter <= {"--port"} else start)
        elif befehl == "ausliefern":
            out = out or ("fragen", sprache.t("bringt das Modell und Dateien mit Daten auf einen Server von JSSDB") if "--lieferung" in schalter else
                          sprache.t("bringt das Modell auf einen Server von JSSDB"))
        elif befehl == "hochladen":
            out = out or ("fragen", sprache.t("schickt eine Datei mit Daten an einen Server von JSSDB und kann dort Daten ändern"))
        elif befehl == "testdaten" and "--loeschen" in schalter:
            out = out or ("fragen", sprache.t("löscht die Testdaten in diesem JSSDB-Projekt"))
        elif befehl == "testdaten" and (len(rest) > 1 or "--ja" in schalter):
            out = out or ("fragen", sprache.t("holt Testdaten von einem Server von JSSDB und kann damit Daten in diesem Projekt ersetzen"))
        elif befehl in ("sichern", "wiederherstellen"):
            out = out or ("fragen", sprache.t("kopiert die ganze Datenbank mit allen Zugängen"))
        elif befehl == "einrichten":
            out = out or ("fragen", sprache.t("zeigt, welche Zugänge auf diesem Rechner eingerichtet sind"))
        elif befehl == "quelle" or befehl == "vorschlag" and "--quelle" in schalter:
            out = out or ("fragen", sprache.t("fragt eine deiner Datenbanken nach ihren Tabellen"))
        elif befehl == "mcp" and "--rollen" in schalter or (befehl == "bericht" or befehl == "laeufe" and len(rest) > 1) and nach_aussen(settings):
            out = out or ("fragen", sprache.t("zeigt dem Modell echte Daten, und es läuft nicht auf deinem PC") if nach_aussen(settings) else
                          sprache.t("zeigt dem Modell echte Daten"))
        elif befehl not in _HARMLOS:
            out = out or ("fragen", sprache.t("ist ein Befehl von JSSDB, den AICA nicht kennt"))
    return out
