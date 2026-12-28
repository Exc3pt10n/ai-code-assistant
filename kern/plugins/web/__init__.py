"""Web: Webseiten mit HTML und CSS. JavaScript und TypeScript prüft der Kern."""
from __future__ import annotations

import re

from ... import sprache, webansicht
from ..schnittstelle import Lage, Plugin, Werkzeug, funktion
from . import ansicht, css, seiten, verbund

REGEL = ("\nThis project contains web pages (HTML/CSS). After changes the app checks HTML nesting, CSS mistakes, missing files, ids and classes, "
         "and accessibility. Rules:\n"
         "- Reuse the classes, custom properties (--name), breakpoints and file layout that are already there; do not add a framework or load "
         "files from the internet unless the user wants it.\n"
         "- A new page needs a doctype, <html lang>, charset, title and the viewport meta tag. Use semantic elements, a label for every field, "
         "alt for every image, and keep the focus outline visible.\n"
         "- Layouts must work from phone to desktop: flexible widths, grid or flex with wrapping, no fixed pixel widths for containers.")
BREITEN = "\n- After changing the layout, look at the page once with " + ansicht.TOOL + "."


class Web(Plugin):
    id = "web"
    name = "Web (HTML und CSS)"
    werkzeuge = (Werkzeug(ansicht.TOOL, ansicht.ansehen, lambda a: sprache.t("Auf Handy, Tablet und PC ansehen: {0}", a.get("page", "")), fremd=True),)
    alte_fehler = False                     # Ältere Seiten haben oft Dutzende, etwa Bilder ohne Text; auf Wunsch nennt sie die Ansicht

    def beschreibung(self) -> str:
        return sprache.t("Für Webseiten: Projekte mit eigenen HTML- oder CSS-Dateien.")

    def kann(self) -> list[str]:
        return [sprache.t("Fehler in HTML und CSS finden, die Browser stillschweigend übergehen: falsch geschachtelte Elemente, Tippfehler, fehlende Einheiten"),
                sprache.t("Tote Links, fehlende Bilder und Sprungmarken im Projekt melden"),
                sprache.t("CSS-Klassen finden, die nirgends definiert sind oder die keine Seite mehr benutzt"),
                sprache.t("Barrierefreiheit prüfen: Bildtexte, Beschriftungen von Feldern und Knöpfen, lesbare Farben"),
                sprache.t("Eine Seite in den Breiten von Handy, Tablet und PC ansehen und seitliches Scrollen erkennen")]

    def passt(self, root) -> bool:
        return verbund.passt(root)

    def angebot(self, root, settings) -> list[dict]:
        if not webansicht.find_browser():
            return []
        return [funktion(ansicht.TOOL,
                         "Open a page of this project in the browser at phone (390 px), tablet (820 px) and desktop (1280 px) width, in one step. "
                         "Reports sideways scrolling and which elements cause it, and shows the user a screenshot of each. For a file it also lists the mistakes in its HTML and CSS, including old ones. Use it after layout "
                         "changes; for a single width or for clicking use view_page.",
                         {"page": {"type": "string", "description": "HTML file in the project, or an address on this computer such as http://localhost:3000/"}},
                         ["page"])]

    def anweisung(self, lage: Lage) -> str:
        return REGEL + (BREITEN if ansicht.TOOL in lage.werkzeuge else "")

    def dateipruefung(self, root, rel: str, text: str) -> str | None:
        low = rel.lower()
        if not low.endswith(verbund.HTML + verbund.STIL) or re.search(r"[.-]min\.", low):
            return None
        return "HTML" if low.endswith(verbund.HTML) else "CSS"

    def dateifehler(self, rel: str, text: str) -> list[tuple[int, str]]:
        return seiten.fehler(text) if rel.lower().endswith(verbund.HTML) else css.fehler(text)

    def betrifft(self, rel: str) -> bool:
        return verbund.betrifft(rel)

    def befunde(self, root, lies) -> list[tuple[str, int, str]]:
        return verbund.befunde(root, lies)


PLUGIN = Web()
