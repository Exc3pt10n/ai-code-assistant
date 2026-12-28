"""ABAP: Regeln für das Modell, Syntaxprüfung mit abaplint und der Selbsttest mit ABAP-Unit."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from ... import sprache
from ..schnittstelle import Pruefung, Testwerk
from . import abapunit

# ---------------------------------------------------------------- Regeln
_THEMA = re.compile(r"\b(abap|alv|sap)\b", re.IGNORECASE)
KLASSENREGELN = """ABAP rules for classes (abapGit files; the code must compile in a real SAP system):
- zcl_x.clas.abap holds exactly the global class: CLASS zcl_x DEFINITION PUBLIC ... ENDCLASS. CLASS zcl_x IMPLEMENTATION ... ENDCLASS. No REPORT, no START-OF-SELECTION.
- ABAP Unit tests for zcl_x go into zcl_x.clas.testclasses.abap as local classes: CLASS ltcl_x DEFINITION FINAL FOR TESTING DURATION SHORT RISK LEVEL HARMLESS. Never create a new zcl_x_test.clas.abap for them.
- Tests: cl_abap_unit_assert=>assert_equals( act = ... exp = ... ), cl_abap_unit_assert=>fail( ). Cover the limits (just below, exactly at, above) and the error case.
- Invalid input: raise a fitting existing exception (e.g. cx_parameter_invalid_range) or the project's own exception class, and declare it in the method signature with RAISING.
- Only real SAP APIs. Strings: templates |Text { lv_var }| or &&. Boolean: abap_bool, xsdbool( )."""
REPORTREGELN = """ABAP rules (the code must compile in a real SAP system; prefer short, correct code over long code):
- REPORT statement first, then PARAMETERS / SELECT-OPTIONS, then local classes (CLASS lcl_app DEFINITION ... ENDCLASS, CLASS lcl_app IMPLEMENTATION ... ENDCLASS), then START-OF-SELECTION. NEW lcl_app( )->run( ).
- Only real SAP APIs. ALV: cl_salv_table=>factory( IMPORTING r_salv_table = DATA(lo_alv) CHANGING t_table = <lt_data> ); filter/sort/export via lo_alv->get_functions( )->set_all( abap_true ); lo_alv->display( ). Catch cx_salv_msg. Never invent classes such as CL_ABAP_ALV_*.
- Any table at runtime: CREATE DATA lr_data TYPE STANDARD TABLE OF (p_tab). ASSIGN lr_data->* TO <lt_data>. SELECT * FROM (p_tab) WHERE (p_where) INTO TABLE @<lt_data> UP TO @p_max ROWS. Catch cx_sy_dynamic_osql_error. Check existence in DD02L and authority with function VIEW_AUTHORITY_CHECK.
- Strings: templates |Text { lv_var }| or &&, never ||. DATA initial values with VALUE (DEFAULT only for PARAMETERS). Boolean: abap_bool, xsdbool( ).
- Selection screen blocks: SELECTION-SCREEN BEGIN OF BLOCK b1 WITH FRAME TITLE TEXT-001. ... SELECTION-SCREEN END OF BLOCK b1.
- MESSAGE ID sy-msgid TYPE sy-msgty NUMBER sy-msgno WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4. No FORM/PERFORM inside classes. One program per file."""


def auftragsregeln(dateien: list[str], text: str) -> str:
    """Auch in Projekten ohne ABAP, wenn der Auftrag davon spricht."""
    abap = [d.lower() for d in dateien if d.lower().endswith(".abap")]
    if not abap and not _THEMA.search(text):
        return ""
    # Klassen-Projekt (abapGit: *.clas.abap) bekommt Klassen-Regeln, sonst die Report-Regeln
    klassen = any(re.search(r"\.(clas|intf)(\.\w+)?\.abap$", p) for p in abap)
    reports = any(re.search(r"\.prog\.abap$", p) or not re.search(r"\.\w+\.abap$", p) for p in abap)
    if klassen and not reports:
        return KLASSENREGELN
    return REPORTREGELN + ("\n\n" + KLASSENREGELN if klassen else "")


def ausfuehrbar() -> str:
    """Für die Systemanweisung: Was geht hier ohne SAP-System?"""
    if abapunit.ready():
        return (" ABAP-Unit tests run locally (abaplint transpiler with open-abap, no SAP system): test classes "
                "go into <class>.clas.testclasses.abap; SAP tables and standard function modules are not "
                "available there.")
    return (" ABAP cannot run here (no SAP system); AI Code Assistant checks syntax offline, so write code "
            "that activates without errors.")


# ---------------------------------------------------------------- Prüfungen
_CONFIG = {
    "global": {"files": "/src/**/*.*", "skipGeneratedGatewayClasses": True, "skipGeneratedPersistentClasses": True},
    # Unbekannte Z-Objekte stehen meist nur im SAP-System, nicht im Ordner – nur lokale Namen gelten als Fehler
    "syntax": {"version": "v757", "errorNamespace": "^(LCL_|LIF_|LTCL_|LTH_)"},
    "rules": {"parser_error": True, "check_syntax": True},
}
_ARTEN = [(re.compile(r"^\s*class\s+(\w+)\s+definition\b(?![^.]*\b(?:local\s+friends|deferred|load)\b)", re.I | re.M),
               "clas"),
              (re.compile(r"^\s*interface\s+(\w+)\s*(?:public)?\s*\.", re.I | re.M), "intf"),
              (re.compile(r"^\s*(?:report|program)\s+(\w+)", re.I | re.M), "prog"),
              (re.compile(r"^\s*function-pool\s+(\w+)", re.I | re.M), "fugr")]


def dateiname(rel: str, text: str) -> str:
    """Dateiname im abapGit-Format, wie abaplint ihn erwartet (zcl_x.clas.abap, zreport.prog.abap …)."""
    base = os.path.basename(rel).lower()
    if re.search(r"\.(clas|prog|intf|fugr|ddls|tabl|dtel|doma|ttyp|enho|xslt|ssst)(\.[\w.]+)?\.abap$", base):
        return base
    for rx, kind in _ARTEN:
        m = rx.search(text or "")
        if m:
            return f"{m.group(1).lower().replace('/', '#')}.{kind}.abap"
    return re.sub(r"\W", "_", base.rsplit(".", 1)[0]) + ".prog.abap"


def syntax(pruefung: Pruefung, texte: dict[str, str]) -> tuple[str, list[tuple[str, int, str, str]]] | None:
    """Mit abaplint prüfen (offline): Syntaxfehler und unbekannte lokale Namen."""
    meine = {r: t for r, t in texte.items() if r.lower().endswith(".abap")}
    exe = pruefung.programm("abaplint") if meine else None
    if not exe:
        return None
    # Andere ABAP-Dateien des Projekts mitgeben, damit Verweise zwischen ihnen bekannt sind
    alle = {**pruefung.uebrige((".abap",), 300), **meine}
    with tempfile.TemporaryDirectory(prefix="aica-abap-") as td:
        src = Path(td) / "src"
        src.mkdir()
        herkunft = {}
        for rel, text in alle.items():
            name = dateiname(rel, text)
            if name not in herkunft:
                (src / name).write_text(text, encoding="utf-8")
                herkunft[name] = rel
        (Path(td) / "abaplint.json").write_text(json.dumps(_CONFIG), encoding="utf-8")
        aus = pruefung.starte([exe, "abaplint.json", "-f", "json"], 120, Path(td))
    try:
        daten = json.loads(aus[aus.index("["):aus.rindex("]") + 1]) if aus else None
    except ValueError:
        return None
    if daten is None:
        return None
    return "abaplint", [(rel, int((d.get("start") or {}).get("row") or 1), str(d.get("key") or ""), " ".join(str(d.get("description") or "").split()))
                        for d in daten if (rel := herkunft.get(os.path.basename(str(d.get("file") or "")))) in meine]


def dateinamen(pruefung: Pruefung, texte: dict[str, str]) -> tuple[str, list[tuple[str, int, str, str]]] | None:
    """abapGit-Dateinamen prüfen (ohne Werkzeug): zcl_x.clas.abap muss die globale Klasse zcl_x enthalten.
    Häufiger Fehler: lokale Testklassen in einer neuen Datei zcl_x_test.clas.abap statt zcl_x.clas.testclasses.abap."""
    funde, dabei = [], False
    for rel, text in texte.items():
        base = os.path.basename(rel).lower()
        m = re.fullmatch(r"([\w#]+)\.(clas|intf)\.abap", base)
        if not m:
            continue
        dabei = True
        name = m.group(1).replace("#", "/")
        kind = "CLASS" if m.group(2) == "clas" else "INTERFACE"
        if re.search(rf"^\s*{kind}\s+{re.escape(name)}\s+(DEFINITION\b|PUBLIC\b)", text, re.I | re.M):
            continue
        hint = ""
        if kind == "CLASS" and re.search(r"\bFOR\s+TESTING\b", text, re.I):
            main = re.sub(r"_?tests?$", "", m.group(1))
            hint = (f" Local test classes (FOR TESTING) belong in {main}.clas.testclasses.abap, next to "
                    f"{main}.clas.abap – move them there and delete {base}.")
        funde.append((rel, 1, "", f"The file name {base} means the global {kind.lower()} {name.upper()}, but the file "
                                  f"has no `{kind} {name} DEFINITION PUBLIC`." + hint))
    return (sprache.t("ABAP-Dateien"), funde) if dabei else None


# ---------------------------------------------------------------- ABAP-Unit
MARKE = '"! >>> PRUEFUNGEN HIER <<<'


def testziel(root: Path, changed: list[str]) -> tuple[str, str] | None:
    """(Klassenname, Datei der lokalen Testklassen) für die erste geänderte ABAP-Klasse ohne Testklassen."""
    for rel in changed:
        low = rel.lower()
        if low.endswith(".clas.abap"):
            name = rel.replace("\\", "/").rsplit("/", 1)[-1][:-len(".clas.abap")]
            test = rel[:-len(".abap")] + ".testclasses.abap"
            if not (Path(root) / test).exists():
                return name, test
    return None


def geruest_text(cls: str) -> str:
    return (f'"! Selbsttest – Gerüst von AI Code Assistant für {cls} (wird nach dem Auftrag gelöscht).\n'
            "CLASS ltcl_selbsttest DEFINITION FINAL FOR TESTING DURATION SHORT RISK LEVEL HARMLESS.\n"
            "  PRIVATE SECTION.\n"
            f"    {MARKE}\n"
            "ENDCLASS.\n\n"
            "CLASS ltcl_selbsttest IMPLEMENTATION.\n"
            "ENDCLASS.\n")


_AUFTRAG = ("[This ABAP class has no unit tests, so your change is not verified yet. AI Code Assistant has created "
               "the local test class file {name} for {cls} – it runs here with ABAP-Unit (abaplint transpiler, no SAP "
               "system). Write it completely with write_file: keep CLASS ltcl_selbsttest DEFINITION FINAL FOR TESTING "
               "DURATION SHORT RISK LEVEL HARMLESS; declare ONE test method per rule of the task in the PRIVATE "
               "SECTION (`METHODS regel_1 FOR TESTING.`) and implement each in the IMPLEMENTATION part with "
               "`cl_abap_unit_assert=>assert_equals( act = {cls}=>method( ... ) exp = ... msg = 'Regel 1: …' ).` "
               "(one method per rule: a failing assertion stops its method). Work out the expected values by hand "
               "from the task text, never copy them from your own code; include edge cases. Only standard ABAP "
               "statements – no SAP tables or function modules. Then run `{cmd}` with run_command. If a test fails, "
               "fix the program code (only change an expectation if it contradicts the task) and run it again until "
               "everything passes. Do not delete the file – AI Code Assistant removes it afterwards.]")


def _geruest(root: Path, geaendert: list[str]) -> tuple[str, str, str] | None:
    ziel = testziel(Path(root), geaendert)
    if not ziel:
        return None
    klasse, datei = ziel
    return datei, geruest_text(klasse), _AUFTRAG.format(name=datei, cls=klasse, cmd=_befehl())


def _befehl() -> str:
    return abapunit.command(abapunit.tools_dir())


TESTWERK = Testwerk(
    sprache="abap", endung=".abap", programm="abapunit.py", bereit=lambda: abapunit.ready(), hat_tests=lambda root: abapunit.has_tests(root),
    befehl=_befehl, testdatei=".testclasses.abap", quelle=".clas.abap", marke=MARKE, regelzeichen='" R', geruest=_geruest,
    ohne_geruest="[This ABAP class has no unit tests, so your change is not verified yet. Write local test classes in "
            "<class>.clas.testclasses.abap (CLASS ltcl_selbsttest DEFINITION FINAL FOR TESTING DURATION SHORT RISK "
            "LEVEL HARMLESS, one test method per rule, cl_abap_unit_assert=>assert_equals)",
    ausfuehren="ABAP-Unit (Strg+Umsch+F10 in Eclipse/ADT)",
    bleibend=lambda namen: sprache.t("Schreibe ABAP-Unit-Tests in {0}: eine Testmethode je Regel, mit "
                                     "cl_abap_unit_assert=>assert_equals und konkreten Beispielen, auch Grenzfällen. Ändere den "
                                     "Programmcode nicht, nur die Testklassen. Führe die Tests danach aus.", namen),
    schon_da=lambda: sprache.t("Alle ABAP-Klassen haben schon Testklassen."))
