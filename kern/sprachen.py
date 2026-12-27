"""Übersicht „Sprachen“ (Sprint 11, E2): Was prüft AI Code Assistant pro Sprache, und welche Werkzeuge fehlen?

Die App prüft Code nur mit Werkzeugen, die auf dem Rechner installiert sind. Diese Übersicht zeigt ehrlich, was
davon gefunden wurde, und wie man Fehlendes nachinstalliert.
"""
from __future__ import annotations

import os
import shutil

from . import abapunit, sprache, sprachserver

# Werkzeug → (Anzeigename, Installationsbefehl oder Hinweis)
TOOLS = {
    "python": ("Python", "https://www.python.org/downloads/ (beim Installieren „Add to PATH“ ankreuzen)"),
    "node": ("Node.js", "winget install OpenJS.NodeJS.LTS"),
    "dotnet": (".NET SDK", "winget install Microsoft.DotNet.SDK.10"),
    "php": ("PHP", "https://windows.php.net/download/ (Ordner mit php.exe zum Suchpfad hinzufügen)"),
    "java": ("Java (JDK)", "winget install EclipseAdoptium.Temurin.21.JDK"),
    "go": ("Go", "winget install GoLang.Go"),
    "cargo": ("Rust", "winget install Rustlang.Rustup"),
    "abaplint": ("abaplint", "npm i -g @abaplint/cli"),
    "pyright": ("pyright (Sprachserver)", "npm i -g pyright"),
    "typescript-language-server": ("TypeScript-Sprachserver", "npm i -g typescript-language-server typescript@5"),
    "csharp-ls": ("csharp-ls (Sprachserver)", "dotnet tool install -g csharp-ls"),
    "intelephense": ("intelephense (Sprachserver)", "npm i -g intelephense"),
    "gopls": ("gopls (Sprachserver)", "go install golang.org/x/tools/gopls@latest"),
}
if os.name != "nt":
    TOOLS.update({
        "python": ("Python", "https://www.python.org/downloads/"),
        "node": ("Node.js", "https://nodejs.org/en/download"),
        "dotnet": (".NET SDK", "https://learn.microsoft.com/dotnet/core/install/"),
        "php": ("PHP", "https://www.php.net/downloads"),
        "java": ("Java (JDK)", "https://adoptium.net/temurin/releases/"),
        "go": ("Go", "https://go.dev/doc/install"),
        "cargo": ("Rust", "https://rustup.rs/"),
    })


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

    from .nachschlagen import vorhanden
    langs = [
        {"name": "Python", "items": [
            item(sprache.t("Programme und Tests ausführen"), have["python"], "python"),
            item(sprache.t("Selbsttest, wenn es keine Tests gibt"), have["python"], "python"),
            item(sprache.t("Falsche Aufrufe und gelöschte Funktionen finden"), True),
            item(sprache.t("Typfehler (Sprachserver)"), lsp_on and have["pyright"], "pyright")]},
        {"name": "JavaScript / TypeScript", "items": [
            item(sprache.t("Programme und Tests ausführen"), have["node"], "node"),
            item(sprache.t("Selbsttest, wenn es keine Tests gibt"), have["node"], "node"),
            item(sprache.t("Syntaxprüfung und gelöschte Exporte"), have["node"], "node"),
            item(sprache.t("Typfehler (Sprachserver)"), lsp_on and have["typescript-language-server"],
                 "typescript-language-server")]},
        {"name": "UI5", "items": [
            item(sprache.t("XML-Views und Controller auf erfundene Controls, Eigenschaften und Ereignisse prüfen (OpenUI5 zum Nachschlagen)"),
                 vorhanden("openui5"))]},
        {"name": "Java", "items": [
            item(sprache.t("Übersetzen und Tests ausführen (Maven oder Gradle)"), have["java"], "java")]},
        {"name": "C#", "items": [
            item(sprache.t("Übersetzen und Tests ausführen"), have["dotnet"], "dotnet"),
            item(sprache.t("Selbsttest im versteckten Hilfsprojekt"), have["dotnet"], "dotnet"),
            item(sprache.t("Gelöschte öffentliche Methoden und Klassen finden"), True),
            item(sprache.t("Typfehler (Sprachserver)"), lsp_on and have["csharp-ls"], "csharp-ls")]},
        {"name": "Go", "items": [
            item(sprache.t("Programme und Tests ausführen"), have["go"], "go"),
            item(sprache.t("Prüfung nach Änderungen (go vet)"), have["go"], "go"),
            item(sprache.t("Typfehler (Sprachserver)"), lsp_on and have["gopls"], "gopls")]},
        {"name": "Rust", "items": [
            item(sprache.t("Programme und Tests ausführen"), have["cargo"], "cargo"),
            item(sprache.t("Prüfung nach Änderungen (cargo check, erst nach deiner Freigabe)"), have["cargo"], "cargo")]},
        {"name": "PHP", "items": [
            item(sprache.t("Skripte und Tests ausführen"), have["php"], "php"),
            item(sprache.t("Selbsttest, auch für Seiten (eingebauter Webserver)"), have["php"], "php"),
            item(sprache.t("Syntaxprüfung (php -l)"), have["php"], "php"),
            item(sprache.t("Gelöschte Funktionen und Methoden finden"), True),
            item(sprache.t("Typfehler und unbekannte Funktionen (Sprachserver)"), lsp_on and have["intelephense"],
                 "intelephense")]},
        {"name": "SQL", "items": [
            item(sprache.t("Dialekt erkennen (SQLite, T-SQL, MySQL, PostgreSQL, Oracle, HANA)"), True),
            item(sprache.t("Syntaxprüfung im erkannten Dialekt"), _sqlglot()),
            item(sprache.t("Selbsttest für SQLite / portables SQL"), True),
            item(sprache.t("Abfragen in deiner Datenbank ausführen (Einstellungen → Erweiterungen)"), db)]},
        {"name": "SQLScript (SAP HANA)", "items": [
            item(sprache.t("Syntax, Klammern und Variablen prüfen, auch in AMDP-Methoden"), True),
            item(sprache.t("SELECT-Abfragen in deiner HANA-Datenbank ausführen (Einstellungen → Erweiterungen)"), hana),
            item(sprache.t("Prozeduren ausführen – nur im HANA-System"), False)]},
        {"name": "ABAP", "items": [
            item(sprache.t("Syntaxprüfung offline (abaplint)"), have["abaplint"] and have["node"], "abaplint"),
            item(sprache.t("ABAP-Unit lokal ausführen (Transpiler, ohne SAP-System)"), abapunit.ready(), "abap-unit"),
            item(sprache.t("Selbsttest für ABAP-Klassen (Testklasse wird danach gelöscht)"), abapunit.ready(), "abap-unit"),
            item(sprache.t("Hinweise auf unbekannte SAP-Klassen, Methoden und Parameter (SAP-Standard zum Nachschlagen)"), vorhanden("sap-abap")),
            item(sprache.t("SAP-Tabellen und Funktionsbausteine – nur im SAP-System"), False)],
         "action": None if abapunit.ready() else {
             "id": "abapunit", "label": sprache.t("ABAP-Unit einrichten"),
             "help": sprache.t("Lädt einmalig den Transpiler von abaplint (npm) und die Open-Source-Bibliothek open-abap-core "
                     "von GitHub (zusammen etwa 20 MB) in den Datenordner der App. Braucht Node.js.")
                     + ("" if have["node"] else sprache.t(" Node.js fehlt noch – zuerst installieren."))}},
    ]
    missing = []
    for lang in langs:
        for it in lang["items"]:
            t = it["tool"]
            if t and t in TOOLS and not it["ok"] and not have.get(t, True) and t not in [m["tool"] for m in missing]:
                missing.append({"tool": t, "name": sprache.t(TOOLS[t][0]), "install": sprache.t(TOOLS[t][1])})
    if any(m["tool"] == "abaplint" for m in missing) and not have["node"] and \
            not any(m["tool"] == "node" for m in missing):
        missing.insert(0, {"tool": "node", "name": TOOLS["node"][0], "install": TOOLS["node"][1]})
    return {"languages": langs, "missing": missing, "lsp": lsp_on}
