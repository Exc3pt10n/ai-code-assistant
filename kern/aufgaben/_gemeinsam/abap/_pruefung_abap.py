"""Gemeinsame Hilfen der ABAP-Aufgaben mit SAP-Klassen. Statisch: Hier läuft kein SAP-System.

Geprüft wird zweierlei: Die benutzten Klassen, Methoden und Parameter stehen in den freien Nachbildungen der SAP-Klassen
(_pruefung_abap.json), und die verlangten Schritte kommen im Code vor. Das Lesen übernimmt _abapleser.py, eine Kopie von
kern/abapleser.py.
"""
import json
import re
import sys
from pathlib import Path

from _abapleser import Index, Pruefung, ohne_kommentare

HIER = Path(__file__).resolve().parent
FAMILIEN = re.compile(r"(?:CL_SALV_|CX_SALV_|IF_SALV_|CL_BCS|CX_BCS|CL_DOCUMENT_BCS|CX_DOCUMENT_BCS|CL_CAM_ADDRESS_BCS|IF_RECIPIENT_BCS|"
                      r"IF_SENDER_BCS|IF_DOCUMENT_BCS|CL_HTTP_CLIENT|IF_HTTP_)")
AN = r"(?:(?:value|\w+)\s*=\s*)?(?:abap_true|'x'|if_salv_c_bool_sap=>true)"


def ende(ok: bool, text: str) -> None:
    print(("OK: " if ok else "FEHLER: ") + text)
    sys.exit(0 if ok else 1)


def lies() -> str:
    """Der ganze ABAP-Code des Projekts ohne Kommentare, klein geschrieben, Leerraum zusammengefasst."""
    dateien = [p for p in sorted(Path.cwd().rglob("*.abap")) if ".git" not in p.parts]
    if not dateien:
        ende(False, "Es gibt keine ABAP-Datei")
    texte = [p.read_text(encoding="utf-8", errors="replace") for p in dateien]
    namen("\n".join(texte))
    return " ".join(ohne_kommentare("\n".join(texte)).lower().split())


def namen(text: str) -> None:
    idx = Index(json.loads((HIER / "_pruefung_abap.json").read_text(encoding="utf-8")))
    eigene = {n.upper() for n in re.findall(r"^\s*(?:class|interface)\s+(\w+)", text, re.I | re.M)}
    falsch = []
    for b in Pruefung(idx, text, eigene).lauf():
        if b.art == "klasse":
            if FAMILIEN.match(b.klasse):
                falsch.append(f"die Klasse {b.klasse.lower()} gibt es nicht")
        elif b.art == "richtung":
            falsch.append(f"{b.parameter.lower()} gehört bei {b.klasse.lower()}=>{b.methode.lower()} hinter {b.soll}, nicht hinter {b.ist}")
        elif b.art == "parameter":
            falsch.append(f"{b.klasse.lower()}=>{b.methode.lower()} hat keinen Parameter {b.parameter.lower()}")
        else:
            falsch.append(f"{b.klasse.lower()} kennt {b.methode.lower()} nicht")
    if falsch:
        ende(False, "Falsche SAP-Namen: " + "; ".join(dict.fromkeys(falsch)))


def verlange(text: str, muster: str, fehlt: str) -> None:
    if not re.search(muster, text):
        ende(False, fehlt)


def verboten(text: str, muster: str, grund: str) -> None:
    if re.search(muster, text):
        ende(False, grund)


def spalte(text: str, name: str) -> str:
    """Muster für „diese Spalte“: get_column( 'NAME' ) direkt oder eine Variable, die sie bekommen hat → Regex der Empfänger."""
    hol = rf"get_column\(\s*(?:columnname\s*=\s*)?'{name}'\s*\)"
    var = re.findall(rf"(?:data\(\s*|final\(\s*)?(\w+)\s*\)?\s*\??=\s*(?:cast \w+\(\s*)?[\w>-]*?{hol}", text)
    return rf"(?:{hol}(?:\s*\))?" + "".join(rf"|\b{re.escape(v)}" for v in dict.fromkeys(var)) + r")"
