"""ioBroker: hilft beim Entwickeln von Adaptern. Dabei nur in Projekten, die ein Adapter sind."""
from __future__ import annotations

from ... import linux, sprache
from ..schnittstelle import Befehl, Lage, Plugin, Werkzeug, funktion
from . import antrag, dateien, lauf, vorpruefung, werkzeuge

REGEL = ("\nThis project is an ioBroker adapter. When a version has to be raised or a changelog entry added, call adapter_version once: "
         "it changes package.json, package-lock.json, io-package.json (news in 11 languages) and the README changelog together. "
         "Do not edit these places by hand. Do not start the ioBroker repository checker (adapter_check) on your own, it is slow. "
         "To get the adapter into the official ioBroker repository the user types /precheck (review by the official guide) and /submit "
         "(request for latest or stable). You cannot run these commands; name them instead of doing that by hand.")


class IoBroker(Plugin):
    id = "iobroker"
    name = "ioBroker"
    server_liest = dict.fromkeys(("iobroker", "iob"), (r"status(?: [\w.-]+)?", r"version(?: [\w.-]+)?", r"isrun",
                r"list (?:adapters|instances|hosts|enums|groups|users)(?: [\w.-]+)?", r"state get [\w.-]+", r"logs --lines[= ]\d+(?: [\w.-]+)?"))
    werkzeuge = (
        Werkzeug("adapter_version", werkzeuge.version_eintragen,
                 lambda a: sprache.t("Adapter-Version eintragen: {0}", a.get("version", "")), aendert=True),
        Werkzeug("adapter_check", werkzeuge.repository_pruefen, lambda a: sprache.t("ioBroker-Repository-Checker")),
        Werkzeug(lauf.TOOL, werkzeuge.in_iobroker_starten, lambda a: lauf.label(), testlauf=True),
    )

    befehle = (
        Befehl("precheck", vorpruefung.precheck,
               lambda: sprache.t("Adapter nach der offiziellen ioBroker-Prüfanleitung durchsehen, mit Bericht für das ioBroker-Repository"),
               lambda: sprache.t("[fast = nur frühere Funde] [Objekt-Export.json]")),
        Befehl("submit", antrag.submit,
               lambda: sprache.t("Aufnahme des Adapters in latest oder stable beantragen – veröffentlicht wird erst nach deinem Ja"),
               lambda: sprache.t("[Adresse des Test-Threads im Forum] [trotzdem]")),
    )

    def beschreibung(self) -> str:
        return sprache.t("Für Adapter: Projekte mit einer io-package.json.")

    def kann(self) -> list[str]:
        return [sprache.t("Neue Version samt Neuerungen in elf Sprachen und Changelog in einem Schritt eintragen"),
                sprache.t("Nach jeder Änderung Versionen, Übersetzungen und JSON der Adapter-Dateien prüfen"),
                sprache.t("Auf Wunsch den ioBroker-Repository-Checker starten"),
                sprache.t("Mit /precheck die Vorprüfung für das offizielle ioBroker-Repository machen, mit /submit die Aufnahme beantragen"),
                sprache.t("Den Adapter in einem echten ioBroker starten (braucht das Linux zum Testen)")]

    def passt(self, root) -> bool:
        return dateien.ist_adapter(root)

    def angebot(self, root, settings) -> list[dict]:
        sprachen = dateien.SPRACHEN
        return [
            funktion("adapter_version",
                     "ioBroker adapter: set the new version in package.json, package-lock.json and io-package.json, add the news in all "
                     "languages and the changelog entry in README.md, in one step. Versions used by other open pull requests are avoided. "
                     "If this branch already raised the version, its entry is replaced instead of raising it again.",
                     {"version": {"type": "string", "description": "patch, minor, major or an exact version such as 1.4.0"},
                      "news": {"type": "object", "description": "One short text for users per language, translated by you. Keys: " + ", ".join(sprachen),
                               "properties": {s: {"type": "string"} for s in sprachen}, "required": list(sprachen)},
                      "changelog": {"type": "array", "items": {"type": "string"},
                                    "description": "Optional: lines for the README changelog in English (default: the English news)"}},
                     ["version", "news"]),
            funktion("adapter_check",
                     "ioBroker adapter: run the official ioBroker repository checker for the current branch. It checks what is on GitHub, "
                     "so upload first. It takes minutes: call it only when the user asks for it, never as a routine step after a change or an upload.",
                     {}, [])] + ([lauf.spec()] if linux.an(settings) else [])

    def anweisung(self, lage: Lage) -> str:
        if not lage.werkzeuge:
            return ""
        return REGEL + (lauf.REGEL if lauf.TOOL in lage.werkzeuge else "")

    def hinweis(self, lage: Lage, text: str) -> str:
        """„Prüfe den Adapter in ioBroker“ (28.12.2026): Das Modell hat nur Dateien gelesen, weil Prüfen nichts installieren darf."""
        if not lage.werkzeuge or not lauf.gemeint(text):
            return ""
        return lauf.HINWEIS if lauf.TOOL in lage.werkzeuge else \
            lauf.OHNE_LINUX.format(sprache.t("Einstellungen › Arbeitsweise › Linux zum Testen"))

    def betrifft(self, rel: str) -> bool:
        return dateien.betrifft(rel)

    def befunde(self, root, lies) -> list[tuple[str, int, str]]:
        return dateien.befunde(root, lies)

    def vor_aenderung(self, app, rel: str, vorher: str, nachher: str) -> tuple[str, str] | None:
        """Version von Hand (29.12.2026): Oft beschreibt die CLAUDE.md des Adapters die Handarbeit, die Regel allein reicht dann nicht."""
        if dateien.release_skript(app.root) or not (neu := dateien.von_hand(app.root, rel, vorher, nachher)):
            return None
        gesagt = app.daten.setdefault("version_von_hand", set())
        if (rel, neu) in gesagt:
            return None
        gesagt.add((rel, neu))
        return (f"Not changed: this would enter version {neu} by hand. Call adapter_version once with version, news (all languages) and "
                "changelog. It changes package.json, package-lock.json, io-package.json and README.md together, so drop the other manual "
                "edits for this version too, also if the project's notes describe them step by step. Only if adapter_version cannot do "
                "what the user wants, send this same edit again.", sprache.t("Version bitte mit adapter_version eintragen"))

    def vor_pull_request(self, app, ablaeufe: list[str]) -> tuple[str, str] | None:
        if not dateien.verlangt_version(ablaeufe) or not (fehlt := dateien.version_fehlt(app.root)):
            return None
        basis, offen = fehlt
        return (f"GitHub checks that a pull request raises the version, but the commits of this branch still have {basis} like the main "
                "branch. " + ("The new version is already in the files: commit it with git_commit." if offen else
                              "Call adapter_version (patch, minor or major to match the change), then commit with git_commit."),
                sprache.t("neue Version fehlt"))


PLUGIN = IoBroker()
