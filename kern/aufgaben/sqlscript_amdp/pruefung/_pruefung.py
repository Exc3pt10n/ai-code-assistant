"""Prüfung „AMDP: überfällige Rechnungen“: Regeln für AMDP prüfen und den Rumpf in SQLite nachstellen."""
import re
import sqlite3
from pathlib import Path

from _pruefung_sqlscript import Fehler, ausfuehren, gleich, pruefe, zeilen, zerlegen

DATEI = Path(__file__).resolve().parent / "src" / "zcl_rechnungen_amdp.clas.abap"
TEXT = DATEI.read_text(encoding="utf-8") if DATEI.is_file() else ""


def methode(name):
    m = re.search(r"^\s*METHOD\s+" + name + r"\s+BY\s+DATABASE\s+PROCEDURE\s+FOR\s+HDB\s+LANGUAGE\s+SQLSCRIPT\b([^.]*)\."
                  r"(.*?)^\s*ENDMETHOD", TEXT, re.I | re.S | re.M)
    if not m:
        raise Fehler(f"METHOD {name} BY DATABASE PROCEDURE FOR HDB LANGUAGE SQLSCRIPT fehlt")
    u = re.search(r"\bUSING\b(.*)", m.group(1), re.I | re.S)
    return m.group(1), {n.lower() for n in (u.group(1).split() if u else [])}, zerlegen(m.group(2), abap=True)


def lauf(name, ausgabe, spalten, **eingaben):
    _, using, rumpf = methode(name)
    d = sqlite3.connect(":memory:")
    d.executescript("""
CREATE TABLE ZRECHNUNGEN (MANDT TEXT, NUMMER TEXT, KUNDE TEXT, BETRAG REAL, FAELLIG_AM TEXT, BEZAHLT TEXT);
CREATE TABLE ZKUNDEN (MANDT TEXT, KUNDE TEXT, NAME TEXT);
INSERT INTO ZKUNDEN VALUES ('100','K1','Krume'),('100','K2','Wolf'),('200','K1','Fremd'),('200','K3','Fremd');
INSERT INTO ZRECHNUNGEN VALUES ('100','1','K1',100.0,'20260101',''),('100','2','K1',50.5,'20260629',''),
 ('100','3','K1',70.0,'20260630',''),('100','4','K2',30.0,'20260101','X'),('100','5','K3',20.0,'20251231',''),
 ('200','6','K1',999.0,'20260101','');
""")
    erg = ausfuehren(rumpf, d, eingaben, [ausgabe], using)
    return sorted(zeilen(erg.get(ausgabe), spalten, ausgabe))


def deklaration():
    kopf = re.sub(r'(?m)^\*[^\n]*|"[^\n]*', "", TEXT)
    teil = re.split(r"(?im)^\s*CLASS\s+\S+\s+IMPLEMENTATION", kopf)[0]
    oeffentlich = re.split(r"(?i)\b(?:PROTECTED|PRIVATE)\s+SECTION", teil)[0]
    if not re.search(r"\bif_amdp_marker_hdb\b", teil, re.I):
        raise Fehler("INTERFACES if_amdp_marker_hdb fehlt")
    m = re.search(r"\bueberfaellig\b([^.]*)\.", oeffentlich, re.I)
    if not m:
        raise Fehler("Methode UEBERFAELLIG ist nicht öffentlich deklariert")
    for p in ("iv_mandt", "iv_stichtag", "et_faellig"):
        if not re.search(r"\bVALUE\s*\(\s*" + p + r"\s*\)", m.group(1), re.I):
            raise Fehler(f"Parameter VALUE({p}) fehlt")


def nur_lesen():
    if not re.search(r"\bOPTIONS\s+READ-ONLY\b", methode("ueberfaellig")[0], re.I):
        raise Fehler("OPTIONS READ-ONLY fehlt")


FAELLIG = ["KUNDE", "NAME", "BETRAG", "ANZAHL"]
pruefe([
    ("Deklaration", deklaration),
    ("nur lesend", nur_lesen),
    ("überfällige Rechnungen", lambda: gleich(
        lauf("ueberfaellig", "et_faellig", FAELLIG, iv_mandt="100", iv_stichtag="20260630"),
        [("K1", "Krume", 150.5, 2), ("K3", "", 20.0, 1)])),
    ("nichts überfällig", lambda: gleich(
        lauf("ueberfaellig", "et_faellig", FAELLIG, iv_mandt="100", iv_stichtag="20200101"), [])),
    ("OFFENE unverändert", lambda: gleich(
        lauf("offene", "et_offen", ["KUNDE", "BETRAG"], iv_mandt="100"), [("K1", 220.5), ("K3", 20.0)])),
])
