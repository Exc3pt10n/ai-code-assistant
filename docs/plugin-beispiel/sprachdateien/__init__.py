"""Beispiel-Plugin: Übersetzungen in JSON-Dateien, etwa locales/de.json und locales/en.json.

Es zeigt die drei häufigsten Anschlüsse: eine Prüfung über mehrere Dateien, eine Regel für das Modell und ein Werkzeug. AICA lädt es
nicht. Zum Ausprobieren den Ordner nach kern/plugins/ kopieren und in kern/plugins/__init__.py bei ORDNER eintragen."""
from __future__ import annotations

import json
from pathlib import Path

from ... import sprache
from ..schnittstelle import App, Lage, Plugin, Werkzeug, ergebnis, funktion, lies_datei

ORDNER = ("locales", "i18n", "lang")
TOOL = "translation_gaps"


# ---------------------------------------------------------------- Dateien lesen
def dateien(root) -> list[str]:
    """Sprachdateien als Pfade im Projekt; leer, wenn es nur eine Sprache gibt."""
    for name in ORDNER:
        gefunden = sorted(p.relative_to(root).as_posix() for p in Path(root, name).glob("*.json"))
        if len(gefunden) > 1:
            return gefunden
    return []


def schluessel(text: str | None) -> set[str] | None:
    """{"a": {"b": "x"}} → {"a.b"}; None = kein lesbares JSON, das meldet schon die App."""
    try:
        daten = json.loads(text or "")
    except ValueError:
        return None

    def sammeln(wert, davor: str) -> set[str]:
        if not isinstance(wert, dict):
            return {davor}
        return {k for name, w in wert.items() for k in sammeln(w, f"{davor}.{name}" if davor else name)}
    return sammeln(daten, "") if isinstance(daten, dict) else None


def luecken(root, lies) -> dict[str, list[str]]:
    """Je Datei die Schlüssel, die es in einer anderen Sprache gibt."""
    je = {rel: k for rel in dateien(root) if (k := schluessel(lies(rel))) is not None}
    alle = set().union(*je.values()) if je else set()
    return {rel: sorted(alle - k) for rel, k in je.items() if alle - k}


# ---------------------------------------------------------------- Werkzeug
def luecken_nennen(app: App):
    """Werkzeuge bekommen als ersten Wert die App, danach die Angaben des Modells."""
    funde = luecken(app.root, lambda rel: lies_datei(app.root, rel))
    if not funde:
        return ergebnis("All languages have the same keys.", sprache.t("nichts fehlt"))
    text = "\n".join(f"{rel}: missing {', '.join(k)}" for rel, k in funde.items())
    return ergebnis(text, sprache.t("{0} Übersetzungen fehlen", sum(map(len, funde.values()))), detail=text)


# ---------------------------------------------------------------- Plugin
class Sprachdateien(Plugin):
    id = "sprachdateien"
    name = "JSON-Übersetzungen"
    werkzeuge = (Werkzeug(TOOL, luecken_nennen, lambda angaben: sprache.t("Fehlende Übersetzungen suchen")),)

    def beschreibung(self) -> str:
        return sprache.t("Für Projekte mit Übersetzungen in JSON-Dateien.")

    def kann(self) -> list[str]:
        return [sprache.t("Melden, wenn ein neuer Text nicht in allen Sprachen steht")]

    def passt(self, root) -> bool:
        return bool(dateien(root))

    def angebot(self, root, settings) -> list[dict]:
        return [funktion(TOOL, "List keys that exist in one language file of this project but not in the others.", {}, [])]

    def anweisung(self, lage: Lage) -> str:
        return ("\nTexts of this project are in JSON files, one per language: " + ", ".join(dateien(lage.root)[:12])
                + ". When you add, rename or remove a text, do it in every language.")

    def betrifft(self, rel: str) -> bool:
        return rel.lower().endswith(".json")

    def befunde(self, root, lies) -> list[tuple[str, int, str]]:
        return [(rel, 1, f'The text "{k}" is missing here, but another language has it.') for rel, fehlt in luecken(root, lies).items() for k in fehlt]


PLUGIN = Sprachdateien()
