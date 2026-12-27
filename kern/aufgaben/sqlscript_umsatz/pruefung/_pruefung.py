"""Prüfung „Umsatz je Kunde“: Kopf der Prozedur lesen und den Rumpf in SQLite nachstellen."""
import sqlite3
from pathlib import Path

from _pruefung_sqlscript import Fehler, ausfuehren, gleich, kopf, pruefe, zeilen

SPALTEN = ["KUNDE_ID", "NAME", "REGION", "UMSATZ", "RANG"]
DATEI = Path(__file__).resolve().parent / "db" / "src" / "umsatz_je_kunde.hdbprocedure"


def db():
    d = sqlite3.connect(":memory:")
    d.executescript("""
CREATE TABLE KUNDEN (ID INTEGER, NAME TEXT, REGION TEXT);
CREATE TABLE BESTELLUNGEN (ID INTEGER, KUNDE_ID INTEGER, DATUM TEXT, BETRAG REAL, STATUS TEXT);
INSERT INTO KUNDEN VALUES (1,'Krume','Nord'),(2,'Wolf',NULL),(3,'Mokka','Sued'),(4,'Leer','Nord'),(5,'Alt','Sued');
INSERT INTO BESTELLUNGEN VALUES
 (1,1,'2026-01-01',100.0,'OFFEN'),(2,1,'2026-12-31',50.5,'BEZAHLT'),(3,2,'2026-05-05',300.0,'BEZAHLT'),
 (4,2,'2026-05-06',999.0,'STORNO'),(5,3,'2025-12-31',80.0,'BEZAHLT'),(6,3,'2026-07-01',150.5,'OFFEN'),
 (7,5,'2024-02-02',40.0,'BEZAHLT'),(8,4,'2026-03-03',70.0,'STORNO');
""")
    return d


def lauf(jahr, mindestens, zusatz=""):
    ein, aus, rumpf, _ = kopf(DATEI.read_text(encoding="utf-8"), "PROCEDURE")
    d = db()
    d.executescript(zusatz)
    erg = ausfuehren(rumpf, d, {"iv_jahr": jahr, "iv_mindestumsatz": mindestens}, aus)
    return sorted(zeilen(erg.get("et_umsatz"), SPALTEN, "ET_UMSATZ"), key=lambda z: z[0])


def kopf_stimmt():
    if not DATEI.is_file():
        raise Fehler("Datei db/src/umsatz_je_kunde.hdbprocedure fehlt")
    ein, aus, _, text = kopf(DATEI.read_text(encoding="utf-8"), "PROCEDURE")
    gleich((ein, aus), (["iv_jahr", "iv_mindestumsatz"], ["et_umsatz"]))
    for teil in ("LANGUAGE SQLSCRIPT", "SQL SECURITY INVOKER", "READS SQL DATA"):
        if teil not in text:
            raise Fehler(f"{teil} fehlt")


pruefe([
    ("Kopf der Prozedur", kopf_stimmt),
    ("Umsatz 2026", lambda: gleich(lauf(2026, 0.01), [(1, "Krume", "Nord", 150.5, 2), (2, "Wolf", "unbekannt", 300.0, 1),
                                                     (3, "Mokka", "Sued", 150.5, 2)])),
    ("Mindestumsatz genau erreicht", lambda: gleich(lauf(2026, 300), [(2, "Wolf", "unbekannt", 300.0, 1)])),
    ("Lücke nach gleichem Rang", lambda: gleich(
        [z[4] for z in lauf(2026, 1, "INSERT INTO BESTELLUNGEN VALUES (9,5,'2026-02-02',10.0,'OFFEN');")], [2, 1, 2, 4])),
    ("Jahr ohne Bestellungen", lambda: gleich(lauf(2020, 0.01), [])),
])
