"""Namen für die Git-Zweige, die AI Code Assistant selbst anlegt: `calm-river-refactoring`.

Zwei neutrale englische Wörter machen den Namen eindeutig und merkbar, dahinter steht ein Thema aus einer festen Liste. Aus dem
Auftragstext kommt kein Wort in den Zweignamen: Er wird mit hochgeladen und soll nichts verraten."""
from __future__ import annotations

import random
import re
from collections.abc import Callable

EIGENSCHAFT = ("calm", "bright", "swift", "quiet", "clear", "gentle", "steady", "warm", "fresh", "golden", "silver", "green")
DING = ("river", "maple", "harbor", "meadow", "forest", "island", "valley", "canyon", "lagoon", "summit",
        "comet", "lantern", "compass", "anchor", "bridge", "beacon", "pebble", "breeze", "sunrise", "orchard")
THEMEN = (
    ("refactoring", r"refa[ck]tor|umbau|aufr(?:ä|ae)um|umstruktur|vereinfach|bereinig|clean ?up|restructur|simplif"),
    ("types", r"typfehler|typpr(?:ü|ue)f|typisier|type (?:error|check|hint)|\btsc\b|\bTS\d{4}\b"),
    ("fix", r"fehler|\bbugs?\b|behebe|\bfix|abst(?:u|ü|ue)rz|kaputt|repar|\berrors?\b|\bcrash|\bbroken\b"),
    ("tests", r"\b(?:unit-?)?tests?\b|testf(?:ä|ae)ll"),
    ("docs", r"\bdoku|readme|kommentar|changelog|anleitung|\bdocs?\b|documentation|\bcomments?\b"),
    ("security", r"sicherheit|security|l(?:ü|ue)cke|vulnerab"),
    ("performance", r"schneller|performance|langsam|beschleunig|optimier|\bfaster\b|\bslow|speed up|optimi[sz]e"),
    ("ui", r"oberfl(?:ä|ae)che|design|layout|\bui\b|\bcss\b"),
    ("deps", r"abh(?:ä|ae)ngigkeit|dependenc|paket|\bupdate\b|aktualisier|\bpackages?\b|upgrade"),
    ("data", r"datenbank|\bsql\b|tabelle|migration|database"),
    ("feature", r"\bneue?[nrs]?\b|erstell|erzeug|erg(?:ä|ae)nz|hinzuf(?:ü|ue)g|einbau|implementier|\badd\b|\bcreate|\bimplement|\bnew\b"))


def thema(text: str) -> str:
    return next((name for name, muster in THEMEN if re.search(muster, text or "", re.I)), "")


def neu(text: str = "", belegt: Callable[[str], bool] = lambda name: False) -> str:
    """Zufälliger freier Name (ohne Präfix). belegt: gibt es den Zweig schon?"""
    ende = f"-{t}" if (t := thema(text)) else ""
    paare = [f"{e}-{d}{ende}" for e in EIGENSCHAFT for d in DING]
    random.shuffle(paare)
    frei = next((p for p in paare if not belegt(p)), None)
    if frei:
        return frei
    k = 2
    while belegt(f"{paare[0]}-{k}"):
        k += 1
    return f"{paare[0]}-{k}"
