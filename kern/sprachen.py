"""Übersicht „Sprachen“ (Sprint 11, E2): Was prüft AI Code Assistant pro Sprache, und welche Werkzeuge fehlen?

Die App prüft Code nur mit Werkzeugen, die auf dem Rechner installiert sind. Diese Übersicht zeigt ehrlich, was
davon gefunden wurde, und wie man Fehlendes nachinstalliert.
"""
from __future__ import annotations

import shutil

from . import abapunit, sprachserver

# Werkzeug → (Anzeigename, Installationsbefehl oder Hinweis)
TOOLS = {
    "python": ("Python", "https://www.python.org/downloads/ (beim Installieren „Add to PATH“ ankreuzen)"),
    "node": ("Node.js", "winget install OpenJS.NodeJS.LTS"),
    "dotnet": (".NET SDK", "winget install Microsoft.DotNet.SDK.10"),
    "php": ("PHP", "https://windows.php.net/download/ (Ordner mit php.exe zum Suchpfad hinzufügen)"),
    "abaplint": ("abaplint", "npm i -g @abaplint/cli"),
    "pyright": ("pyright (Sprachserver)", "npm i -g pyright"),
    "typescript-language-server": ("TypeScript-Sprachserver", "npm i -g typescript-language-server typescript@5"),
    "csharp-ls": ("csharp-ls (Sprachserver)", "dotnet tool install -g csharp-ls"),
    "intelephense": ("intelephense (Sprachserver)", "npm i -g intelephense"),
}


def _has(name: str) -> bool:
    if name == "python":
        from .werkzeuge import real_python
        return bool(real_python() or shutil.which("py"))
    if name == "pyright":
        return bool(shutil.which("pyright-langserver") or shutil.which("basedpyright-langserver"))
    if name == "intelephense":
        return bool(shutil.which("intelephense") or shutil.which("phpactor"))
    return bool(shutil.which(name))


def _sqlglot() -> bool:
    try:
        import sqlglot  # noqa: F401
        return True
    except ImportError:
        return False


def overview() -> dict:
    """Je Sprache: was geprüft wird (✓ vorhanden / – fehlt) und welche Werkzeuge nachinstalliert werden können."""
    have = {t: _has(t) for t in TOOLS}
    lsp_on = sprachserver.enabled()
    from . import datenbank
    types = {e["type"] for e in datenbank.enabled()}
    db, hana = bool(types), "hana" in types

    def item(text, ok, tool=None):
        return {"text": text, "ok": bool(ok), "tool": tool}

    langs = [
        {"name": "Python", "items": [
            item("Programme und Tests ausführen", have["python"], "python"),
            item("Selbsttest, wenn es keine Tests gibt", have["python"], "python"),
            item("Falsche Aufrufe und gelöschte Funktionen finden", True),
            item("Typfehler (Sprachserver)", lsp_on and have["pyright"], "pyright")]},
        {"name": "JavaScript / TypeScript", "items": [
            item("Programme und Tests ausführen", have["node"], "node"),
            item("Selbsttest, wenn es keine Tests gibt", have["node"], "node"),
            item("Syntaxprüfung und gelöschte Exporte", have["node"], "node"),
            item("Typfehler (Sprachserver)", lsp_on and have["typescript-language-server"],
                 "typescript-language-server")]},
        {"name": "C#", "items": [
            item("Übersetzen und Tests ausführen", have["dotnet"], "dotnet"),
            item("Selbsttest im versteckten Hilfsprojekt", have["dotnet"], "dotnet"),
            item("Gelöschte öffentliche Methoden und Klassen finden", True),
            item("Typfehler (Sprachserver)", lsp_on and have["csharp-ls"], "csharp-ls")]},
        {"name": "PHP", "items": [
            item("Skripte und Tests ausführen", have["php"], "php"),
            item("Selbsttest, auch für Seiten (eingebauter Webserver)", have["php"], "php"),
            item("Syntaxprüfung (php -l)", have["php"], "php"),
            item("Gelöschte Funktionen und Methoden finden", True),
            item("Typfehler und unbekannte Funktionen (Sprachserver)", lsp_on and have["intelephense"],
                 "intelephense")]},
        {"name": "SQL", "items": [
            item("Dialekt erkennen (SQLite, T-SQL, MySQL, PostgreSQL, Oracle, HANA)", True),
            item("Syntaxprüfung im erkannten Dialekt", _sqlglot()),
            item("Selbsttest für SQLite / portables SQL", True),
            item("Abfragen in deiner Datenbank ausführen (Einstellungen → Erweiterungen)", db)]},
        {"name": "SQLScript (SAP HANA)", "items": [
            item("Blöcke und deklarierte Variablen prüfen", True),
            item("SELECT-Abfragen in deiner HANA-Datenbank ausführen (Einstellungen → Erweiterungen)", hana),
            item("Prozeduren ausführen – nur im HANA-System", False)]},
        {"name": "ABAP", "items": [
            item("Syntaxprüfung offline (abaplint)", have["abaplint"] and have["node"], "abaplint"),
            item("ABAP-Unit lokal ausführen (Transpiler, ohne SAP-System)", abapunit.ready(), "abap-unit"),
            item("Selbsttest für ABAP-Klassen (Testklasse wird danach gelöscht)", abapunit.ready(), "abap-unit"),
            item("SAP-Tabellen und Funktionsbausteine – nur im SAP-System", False)],
         "action": None if abapunit.ready() else {
             "id": "abapunit", "label": "ABAP-Unit einrichten",
             "help": "Lädt einmalig den Transpiler von abaplint (npm) und die Open-Source-Bibliothek open-abap-core "
                     "von GitHub (zusammen etwa 20 MB) in den Datenordner der App. Braucht Node.js."
                     + ("" if have["node"] else " Node.js fehlt noch – zuerst installieren.")}},
    ]
    missing = []
    for lang in langs:
        for it in lang["items"]:
            t = it["tool"]
            if t and t in TOOLS and not it["ok"] and not have.get(t, True) and t not in [m["tool"] for m in missing]:
                missing.append({"tool": t, "name": TOOLS[t][0], "install": TOOLS[t][1]})
    if any(m["tool"] == "abaplint" for m in missing) and not have["node"] and \
            not any(m["tool"] == "node" for m in missing):
        missing.insert(0, {"tool": "node", "name": TOOLS["node"][0], "install": TOOLS["node"][1]})
    return {"languages": langs, "missing": missing, "lsp": lsp_on}
