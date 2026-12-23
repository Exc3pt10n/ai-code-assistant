"""Namen für die Git-Zweige, die AI Code Assistant selbst anlegt: `samt-toccata-refactoring`.

Eine versteckte Signatur des Herstellers: Der erste Teil ist weich („Soft“), der zweite spielt auf Sebastian (Bach; der Heilige
mit den Pfeilen) oder Jansen (Theos Strandbeesten, Zacharias’ Mikroskop) an. Der Name selbst steht nie darin, deshalb kommt aus
dem Auftragstext kein Wort in den Zweignamen, nur ein Thema aus einer festen Liste."""
from __future__ import annotations

import random
import re
from collections.abc import Callable

WEICH = ("samt", "daunen", "watte", "seiden", "kaschmir", "pluesch", "feder", "wolken", "flausch", "velours", "mohair", "moos")
ANSPIELUNG = (
    # Johann Sebastian Bach
    "fuge", "toccata", "kantate", "orgel", "praeludium", "kontrapunkt", "thomaner", "generalbass", "partita", "choral",
    # der heilige Sebastian, Patron der Bogenschützen
    "pfeil", "bogen", "koecher", "sehne", "zielscheibe", "armbrust",
    # Theo Jansen und Zacharias Janssen
    "strandbeest", "windlaeufer", "mikroskop", "okular")
NIE = re.compile(r"sebast|sebas|basti|jan|soft|exc3pt", re.I)
THEMEN = (
    ("refactoring", r"refa[ck]tor|umbau|aufr(?:ä|ae)um|umstruktur|vereinfach|bereinig"),
    ("typen", r"typfehler|typpr(?:ü|ue)f|typisier|\btsc\b|\bTS\d{4}\b"),
    ("fehler", r"fehler|\bbugs?\b|behebe|\bfix|abst(?:u|ü|ue)rz|kaputt|repar"),
    ("tests", r"\b(?:unit-?)?tests?\b|testf(?:ä|ae)ll"),
    ("doku", r"\bdoku|readme|kommentar|changelog|anleitung"),
    ("sicherheit", r"sicherheit|security|l(?:ü|ue)cke"),
    ("tempo", r"schneller|performance|langsam|beschleunig|optimier"),
    ("oberflaeche", r"oberfl(?:ä|ae)che|design|layout|\bui\b|\bcss\b"),
    ("pakete", r"abh(?:ä|ae)ngigkeit|dependenc|paket|\bupdate\b|aktualisier"),
    ("daten", r"datenbank|\bsql\b|tabelle|migration"),
    ("neu", r"\bneue?[nrs]?\b|erstell|erzeug|erg(?:ä|ae)nz|hinzuf(?:ü|ue)g|einbau|implementier"))


def thema(text: str) -> str:
    return next((name for name, muster in THEMEN if re.search(muster, text or "", re.I)), "")


def neu(text: str = "", belegt: Callable[[str], bool] = lambda name: False) -> str:
    """Zufälliger freier Name (ohne Präfix). belegt: gibt es den Zweig schon?"""
    ende = f"-{t}" if (t := thema(text)) else ""
    paare = [f"{w}-{a}{ende}" for w in WEICH for a in ANSPIELUNG]
    random.shuffle(paare)
    frei = next((p for p in paare if not belegt(p)), None)
    if frei:
        return frei
    k = 2
    while belegt(f"{paare[0]}-{k}"):
        k += 1
    return f"{paare[0]}-{k}"
