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
            name, gleich, _wert = w.partition("=")          # „--ja=CODE“ wie „--ja CODE“
            schalter.add(name)
            i += not gleich and name in _MIT_WERT
        else:
            frei.append(w)
        i += 1
    return frei, schalter


# Was der Nutzer unter Einstellungen › Plugins ohne Rückfrage erlauben kann (Wunsch von Sebastian, 1.1.2027)
STUFEN = VERLANGT, START, LADEN, SERVER = "verlangt", "start", "laden", "server"


def _einstellbar(art: str, grund: str) -> tuple[str, str]:
    return art, grund + " " + sprache.t("(einstellbar unter Einstellungen › Plugins)")


def regel(teil: str, settings, stufe: str = VERLANGT) -> tuple[str, str] | None:
    """stufe: VERLANGT lässt nur einen Start ohne Frage zu, den der Nutzer im Auftrag verlangt hat, START jeden auf diesem PC, LADEN auch
    einen Lauf und SERVER auch Testdaten und Server.
    An einen Server geht dann trotzdem nichts ohne Frage, solange Texte von anderen im Chat stehen: Darin könnte seine Adresse stehen."""
    funde = []
    server = "fremd" if stufe == SERVER else "fragen"
    for m in _AUFRUF.finditer(teil):
        frei, schalter = _angaben(m[1])
        if not frei:
            continue
        if frei[0] != "app":
            if "--data" in schalter:
                funde.append(("fragen", sprache.t("greift direkt auf eine Datenbank von JSSDB zu")))
            continue
        neu = None
        befehl, rest = (frei[1] if len(frei) > 1 else ""), frei[2:]
        if befehl in _ZUGANG or befehl == "quelle" and (len(rest) != 2 or "--loeschen" in schalter):
            return "sperren", sprache.t("Zugänge zu JSSDB richtet nur der Nutzer selbst ein")
        if befehl == "ausfuehren":
            if stufe in (VERLANGT, START):
                neu = _einstellbar("fragen", sprache.t("lädt Daten und ändert die gespeicherten Tabellen in JSSDB"))
        elif befehl == "starten":
            grund = sprache.t("startet die Seite von JSSDB, über die sich Daten laden und Planwerte ändern lassen")
            if len(rest) > 1 or not schalter <= {"--port"}:          # für andere Rechner oder mit einer anderen Datenbank
                neu = ("fragen", grund)
            elif stufe == VERLANGT:
                neu = _einstellbar("verlangt", grund)
        elif befehl == "ausliefern":
            neu = _einstellbar(server, sprache.t("bringt das Modell und Dateien mit Daten auf einen Server von JSSDB") if "--lieferung" in schalter else
                               sprache.t("bringt das Modell auf einen Server von JSSDB"))
        elif befehl == "hochladen":
            neu = _einstellbar(server, sprache.t("schickt eine Datei mit Daten an einen Server von JSSDB und kann dort Daten ändern"))
        elif befehl == "testdaten" and "--loeschen" in schalter:
            if stufe != SERVER:
                neu = _einstellbar("fragen", sprache.t("löscht die Testdaten in diesem JSSDB-Projekt"))
        elif befehl == "testdaten" and (len(rest) > 1 or "--ja" in schalter):
            neu = _einstellbar(server, sprache.t("holt Testdaten von einem Server von JSSDB und kann damit Daten in diesem Projekt ersetzen"))
        elif befehl in ("sichern", "wiederherstellen"):
            neu = ("fragen", sprache.t("kopiert die ganze Datenbank mit allen Zugängen"))
        elif befehl == "einrichten":
            neu = ("fragen", sprache.t("zeigt, welche Zugänge auf diesem Rechner eingerichtet sind"))
        elif befehl == "quelle" or befehl == "vorschlag" and "--quelle" in schalter:
            neu = ("fragen", sprache.t("fragt eine deiner Datenbanken nach ihren Tabellen"))
        elif befehl == "mcp" and "--rollen" in schalter or (befehl == "bericht" or befehl == "laeufe" and len(rest) > 1) and nach_aussen(settings):
            neu = ("fragen", sprache.t("zeigt dem Modell echte Daten, und es läuft nicht auf deinem PC") if nach_aussen(settings) else
                          sprache.t("zeigt dem Modell echte Daten"))
        elif befehl not in _HARMLOS:
            neu = ("fragen", sprache.t("ist ein Befehl von JSSDB, den AICA nicht kennt"))
        if neu:
            funde.append(neu)
    return next((f for f in funde if f[0] == "fragen"), funde[0] if funde else None)
