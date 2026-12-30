"""VSTO: Add-ins für Excel, Word, Outlook und PowerPoint mit den Visual Studio Tools for Office.

Diese Projekte brauchen das alte .NET Framework und das MSBuild aus Visual Studio, `dotnet build` kann sie nicht bauen."""
from __future__ import annotations

import os
from pathlib import Path

from ... import office, sprache
from ..schnittstelle import Lage, Plugin, Pruefung, Werkzeug, funktion
from . import addin, fassung, probe

REGEL = ("\nThis project contains a VSTO add-in for Microsoft Office (.NET Framework, not modern .NET). Rules:\n"
         "- `dotnet build`, `dotnet run` and `dotnet add package` do not work for it. {bauen}\n"
         "- An old-style project file compiles only the files it lists: add every new source file with <Compile Include=\"...\" />, and a "
         "ribbon XML file with <EmbeddedResource Include=\"...\" />.\n"
         "- Keep the target framework. Unless the project sets LangVersion, use C# 7.3 at most: no records, no nullable reference types, "
         "no `using` declarations, no switch expressions, no file-scoped namespaces.\n"
         "- Do not edit *.Designer.cs, *.Designer.vb or *.Designer.xml by hand, and never touch the code region \"VSTO generated code\" "
         "except to attach event handlers in InternalStartup.\n"
         "- Use the Office object model only on the main thread. Do slow work without Office objects in the background and return to the "
         "main thread for the result.\n"
         "- Excel: read and write whole ranges at once with Value2 as object[,] (indexes start at 1), not cell by cell; a single cell "
         "returns a plain value and an empty one null. Restore ScreenUpdating, Calculation and EnableEvents in finally.\n"
         "- Keep objects whose events you handle (Inspectors, Items, Worksheet ...) in a field, otherwise the events stop after garbage "
         "collection. An exception in Startup makes Office disable the add-in: catch and show errors there.\n"
         "- Ribbon XML: every callback must be a public method of the class returned by CreateRibbonExtensibilityObject, with exactly the "
         "documented parameters. A mistake there gives no error, the button simply does nothing.\n"
         "- Put logic that needs no Office objects into its own classes so that it can be tested. {probe}")
PROBE = ("After a change to ThisAddIn, the ribbon or the references, call try_addin once at the end: it builds the add-in and loads it in the real "
         "Office. That only shows that it starts, so say what the user still has to look at.")
OHNE_PROBE = "You cannot start Office here: never claim that the add-in was tried out in Office, say what the user still has to look at."
BAUEN = "The app compiles it with MSBuild from Visual Studio: `{0}`. This only compiles; do not run a full build, which signs and registers the add-in."
VERSION = ("\n- When a version has to be raised or a changelog entry added, call addin_version once: it changes AssemblyInfo, the project files and "
           "CHANGELOG.md together. Do not edit these places by hand, also if the project's notes describe them step by step. Never change "
           "the fourth part of ApplicationVersion, Visual Studio counts it.")
OHNE = ("It needs MSBuild from Visual Studio with the Office development workload, which was not found on this computer, so it cannot be "
        "compiled here. Tell the user that the change was not compiled.")


def _befehl(exe: str, rel: str) -> str:
    return " ".join([f'"{exe}"', '"' + rel.replace("/", os.sep) + '"', *addin.SCHALTER])


class Vsto(Plugin):
    id = "vsto"
    name = "VSTO (Office)"
    werkzeuge = (Werkzeug("addin_version", fassung.version_eintragen,
                          lambda a: sprache.t("Version des Add-ins eintragen: {0}", a.get("version") or "–"), aendert=True),
                 Werkzeug("try_addin", probe.ausprobieren, lambda a: sprache.t("Add-in in Office laden"), testlauf=True, fremd=True))

    def beschreibung(self) -> str:
        return sprache.t("Für Add-ins in Excel, Word, Outlook und PowerPoint, die mit den Visual Studio Tools for Office gebaut sind.")

    def kann(self) -> list[str]:
        return [sprache.t("Mit dem MSBuild aus Visual Studio übersetzen, ohne das Add-in in Office einzutragen (braucht die Office-Entwicklung in Visual Studio)"),
                sprache.t("Neue Dateien erkennen, die in der Projektdatei fehlen und darum nie übersetzt würden"),
                sprache.t("Menüband aus XML prüfen: fehlende oder falsch gebaute Methoden, bei denen ein Knopf sonst still nichts tut"),
                sprache.t("Neue Version an allen Stellen samt Änderungsliste in einem Schritt eintragen"),
                sprache.t("Das Add-in auf Wunsch bauen und in Excel oder Word laden, unsichtbar und mit Rückfrage (Office muss installiert sein)"),
                sprache.t("Dem Modell die Regeln für VSTO nennen, zum Beispiel zu C#-Fassung und Office-Objekten")]

    def passt(self, root) -> bool:
        return bool(addin.vsto_projekte(root))

    def angebot(self, root, settings) -> list[dict]:
        zeilen = {"type": "array", "items": {"type": "string"}}
        proben = [funktion("try_addin",
                           "Office add-in (VSTO): build it completely, start the real Excel or Word invisibly and see whether it loads the add-in. The "
                           "user confirms each run. Shows errors at startup, not whether buttons and dialogs work.",
                           {"project": {"type": "string", "description": "Project file, only needed if there are several add-ins"}}, [])] \
            if addin.msbuild() and any(office.installiert(p) for _, p, _ in probe.ziel(root)) else []
        return proben + [funktion("addin_version",
                         "Office add-in (VSTO): raise the version in AssemblyInfo, ApplicationVersion and the other project files and add the "
                         "entries to CHANGELOG.md, in one step. The version is raised at most once per release: if it was already raised, it "
                         "stays or moves to the higher level.",
                         {"version": {"type": "string", "description": "patch (only fixes), minor (new features), major (users must adapt), an exact "
                                      "version such as 2.1.0, or none for a change users do not notice"},
                          "changes": {"type": "object", "description": "Changelog entries in the language of CHANGELOG.md, written for users",
                                      "properties": {k: zeilen for k in fassung.UEBERSCHRIFT}}}, ["version", "changes"])]

    def anweisung(self, lage: Lage) -> str:
        befehl = self.pruefbefehl(lage.root)
        return REGEL.format(bauen=BAUEN.format(befehl) if befehl else OHNE, probe=PROBE if "try_addin" in lage.werkzeuge else OHNE_PROBE) + (VERSION if "addin_version" in lage.werkzeuge else "")

    def vor_aenderung(self, app, rel: str, vorher: str, nachher: str) -> tuple[str, str] | None:
        if not (neu := fassung.von_hand(app.root, rel, vorher, nachher)) or (rel, neu) in (gesagt := app.daten.setdefault("von_hand", set())):
            return None
        gesagt.add((rel, neu))
        return (f"Not changed: this would enter version {neu} by hand. Call addin_version once, it changes all places and CHANGELOG.md "
                "together. Only if it cannot do what the user wants, send this same edit again.",
                sprache.t("Version bitte mit addin_version eintragen"))

    def pruefbefehl(self, root) -> str | None:
        exe = addin.msbuild()
        return " && ".join(_befehl(exe, p) for p in addin.vsto_projekte(root)[:3]) or None if exe else None

    def pruefprogramm(self, pruefung: Pruefung):
        """Übersetzen führt Schritte aus der Projektdatei aus, darum nur in einem Projekt, dem der Nutzer vertraut."""
        geaendert = [r for r in pruefung.dateien if r.lower().endswith(addin.CODE + addin.PROJEKT)]
        exe = addin.msbuild() if geaendert and pruefung.vertraut else None
        betroffen = [p for p in addin.vsto_projekte(pruefung.root) if exe and any(addin.zustaendig([p], r) for r in geaendert)]
        funde = []
        for p in betroffen[:2]:
            ordner = (Path(pruefung.root) / p).parent
            aus = pruefung.starte([exe, str(Path(pruefung.root) / p), *addin.SCHALTER], 240, konsole=True)
            neu = addin.fehler_lesen(aus) if aus is not None else None
            if neu is None:
                return None
            funde += [(pruefung.rel(os.path.join(ordner, datei)), zeile, regel, text) for datei, zeile, regel, text in neu]
        return ("MSBuild", funde) if betroffen else None

    def betrifft(self, rel: str) -> bool:
        return rel.lower().endswith(addin.CODE + addin.PROJEKT + (".xml",))

    def befunde(self, root, lies) -> list[tuple[str, int, str]]:
        return addin.befunde(root, lies) + fassung.befunde(root, lies)


PLUGIN = Vsto()
