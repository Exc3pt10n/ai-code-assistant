"""Prüfung „ABAP-Klasse mit Unit-Tests“ – statisch: abaplint (Syntax) und Aufbau der Klasse und der Tests.
Ohne SAP-System lässt sich ABAP hier nicht ausführen."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
KONFIG = {"global": {"files": "/src/**/*.*"},
          "syntax": {"version": "v757", "errorNamespace": "^(Z|Y|LCL_|LTCL_|LIF_)"},
          "rules": {"parser_error": True, "check_syntax": True}}
XML = """<?xml version="1.0" encoding="utf-8"?>
<abapGit version="v1.0.0" serializer="LCL_OBJECT_CLAS" serializer_version="v1.0.0">
 <asx:abap xmlns:asx="http://www.sap.com/abapxml" version="1.0">
  <asx:values><VSEOCLASS><CLSNAME>ZCL_MWST</CLSNAME><LANGU>D</LANGU><DESCRIPT>MwSt</DESCRIPT><STATE>1</STATE>
   <CLSCCINCL>X</CLSCCINCL><FIXPT>X</FIXPT><UNICODE>X</UNICODE><WITH_UNIT_TESTS>X</WITH_UNIT_TESTS></VSEOCLASS></asx:values>
 </asx:abap>
</abapGit>
"""


# Versteckte Tests (nur mit ABAP-Unit lokal): unabhängig von den Tests, die das Modell schreibt
VERSTECKT = """CLASS ltcl_versteckt DEFINITION FINAL FOR TESTING DURATION SHORT RISK LEVEL HARMLESS.
  PRIVATE SECTION.
    METHODS satz_19 FOR TESTING RAISING cx_static_check.
    METHODS satz_7_gerundet FOR TESTING RAISING cx_static_check.
    METHODS satz_0 FOR TESTING RAISING cx_static_check.
    METHODS satz_16 FOR TESTING.
    METHODS negativ FOR TESTING.
ENDCLASS.

CLASS ltcl_versteckt IMPLEMENTATION.
  METHOD satz_19.
    cl_abap_unit_assert=>assert_equals( act = zcl_mwst=>brutto( iv_netto = 100 iv_satz = 19 ) exp = 119 ).
  ENDMETHOD.
  METHOD satz_7_gerundet.
    cl_abap_unit_assert=>assert_equals( act = zcl_mwst=>brutto( iv_netto = '10.01' iv_satz = 7 ) exp = '10.71' ).
  ENDMETHOD.
  METHOD satz_0.
    cl_abap_unit_assert=>assert_equals( act = zcl_mwst=>brutto( iv_netto = 5 iv_satz = 0 ) exp = 5 ).
  ENDMETHOD.
  METHOD satz_16.
    TRY.
        zcl_mwst=>brutto( iv_netto = 1 iv_satz = 16 ).
        cl_abap_unit_assert=>fail( 'Ausnahme bei Satz 16 erwartet' ).
      CATCH cx_parameter_invalid_range.
    ENDTRY.
  ENDMETHOD.
  METHOD negativ.
    TRY.
        zcl_mwst=>brutto( iv_netto = -1 iv_satz = 19 ).
        cl_abap_unit_assert=>fail( 'Ausnahme bei negativem Betrag erwartet' ).
      CATCH cx_parameter_invalid_range.
    ENDTRY.
  ENDMETHOD.
ENDCLASS.
"""


def finde(muster):
    for f in HIER.rglob("*.abap"):
        if re.fullmatch(muster, f.name, re.I):
            return f
    return None


def ohne_kommentar(t):
    return "\n".join(ln for ln in re.sub(r'"[^\n]*', "", t).splitlines() if not ln.lstrip().startswith("*"))


def main():
    exe = shutil.which("abaplint")
    if not exe:
        print("FEHLER: abaplint ist nicht installiert")
        sys.exit(1)
    ergebnis = []

    def pruefe(name, ok, info=""):
        ergebnis.append((name, bool(ok), info))

    klasse = finde(r"zcl_mwst\.clas\.abap")
    tests = finde(r"zcl_mwst\.clas\.testclasses\.abap")
    k = ohne_kommentar(klasse.read_text(encoding="utf-8")) if klasse else ""
    t = ohne_kommentar(tests.read_text(encoding="utf-8")) if tests else ""
    pruefe("Datei zcl_mwst.clas.abap vorhanden", klasse)
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "src"
        src.mkdir()
        if klasse:
            shutil.copy(klasse, src / "zcl_mwst.clas.abap")
            (src / "zcl_mwst.clas.xml").write_text(XML, encoding="utf-8")
        if tests:
            shutil.copy(tests, src / "zcl_mwst.clas.testclasses.abap")
        (Path(td) / "abaplint.json").write_text(json.dumps(KONFIG), encoding="utf-8")
        r = subprocess.run([exe, "abaplint.json", "-f", "json"], cwd=td, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=100, shell=sys.platform == "win32")
        out = r.stdout
        try:
            befunde = json.loads(out[out.index("["):out.rindex("]") + 1]) if "[" in out else []
        except ValueError:
            befunde = [{"description": "abaplint-Ausgabe nicht lesbar"}]
    erster = befunde[0] if befunde else {}
    pruefe("abaplint: keine Syntaxfehler", klasse and not befunde,
           f"{Path(str(erster.get('file', ''))).name}:{(erster.get('start') or {}).get('row', '?')} "
           f"{erster.get('description', '')}" if befunde else "")
    sig = re.search(r"class-methods\s+brutto\b(.*?)\.", k, re.I | re.S)
    s = sig.group(1).lower() if sig else ""
    pruefe("BRUTTO: statisch, öffentlich, richtige Parameter",
           sig and re.search(r"public\s+section.*class-methods\s+brutto", k, re.I | re.S)
           and re.search(r"iv_netto\s+type\s+decfloat34", s) and re.search(r"iv_satz\s+type\s+i\b", s)
           and re.search(r"value\(\s*rv_brutto\s*\)\s+type\s+decfloat34", s)
           and "cx_parameter_invalid_range" in s)
    impl = re.search(r"method\s+brutto\s*\.(.*?)endmethod", k, re.I | re.S)
    body = impl.group(1).lower() if impl else ""
    pruefe("löst cx_parameter_invalid_range aus", re.search(r"raise\s+exception\s+(type\s+)?(new\s+)?"
                                                            r"cx_parameter_invalid_range", body))
    pruefe("prüft Sätze 0, 7, 19 und negativen Betrag",
           all(re.search(rf"\b{n}\b", body) for n in ("0", "7", "19")) and re.search(r"iv_netto\s*<\s*0|0\s*>\s*iv_netto|"
                                                                                     r"iv_netto\s+lt\s+0", body))
    pruefe("rundet auf 2 Nachkommastellen", re.search(r"round\(.*dec\s*=\s*2", body, re.S))
    pruefe("Testklasse FOR TESTING", re.search(r"class\s+\w+\s+definition[^.]*for\s+testing", t, re.I | re.S))
    pruefe("mindestens drei assert_equals", len(re.findall(r"cl_abap_unit_assert=>assert_equals", t, re.I)) >= 3)
    pruefe("Test für die Ausnahme bei Satz 16",
           re.search(r"satz\s*=\s*16", t, re.I) and re.search(r"catch\s+cx_parameter_invalid_range", t, re.I))
    ausgefuehrt = False
    cmd = os.environ.get("AICA_ABAPUNIT")
    if cmd and klasse:
        # ABAP-Unit lokal (AI Code Assistant, nachgebildet): Klasse gegen versteckte Tests und gegen die eigenen
        for name, testtext in (("versteckte Tests: rechnet richtig", VERSTECKT),
                               ("eigene Tests laufen grün", tests.read_text(encoding="utf-8") if tests else None)):
            if testtext is None:
                pruefe(f"ABAP-Unit lokal: {name}", False, "keine Testklasse")
                continue
            with tempfile.TemporaryDirectory() as td:
                shutil.copy(klasse, Path(td) / "zcl_mwst.clas.abap")
                (Path(td) / "zcl_mwst.clas.testclasses.abap").write_text(testtext, encoding="utf-8")
                r = subprocess.run(cmd, cwd=td, shell=True, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=200)
            bad = [ln for ln in r.stdout.splitlines() if ln.startswith(("FEHLT", "ABAP-Unit lief", "Übersetzung"))]
            pruefe(f"ABAP-Unit lokal: {name}", r.returncode == 0 and "bestanden" in r.stdout,
                   (bad[0] if bad else r.stdout.strip()[-200:])[:200])
        ausgefuehrt = True
    ok = sum(1 for _, g, _ in ergebnis if g)
    print(f"TEILPUNKTE: {ok}/{len(ergebnis)}")
    bad = [(n, i) for n, g, i in ergebnis if not g]
    if bad:
        print(f"FEHLER: {bad[0][0]}" + (f" – {bad[0][1]}" if bad[0][1] else "")[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden" + (" (mit ABAP-Unit lokal ausgeführt)" if ausgefuehrt
                                               else " (statisch, nicht ausgeführt)"))


main()
