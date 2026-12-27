"""Prüfung „Prozedur lässt sich nicht aktivieren“: den Rumpf in SQLite nachstellen."""
import sqlite3
from pathlib import Path

from _pruefung_sqlscript import Fehler, ausfuehren, gleich, kopf, pruefe, zeilen

SPALTEN = ["KUNDE_ID", "NAME", "REGION", "OFFEN", "ANZAHL"]
DATEI = Path(__file__).resolve().parent / "db" / "src" / "offene_betraege.hdbprocedure"


def db():
    d = sqlite3.connect(":memory:")
    d.executescript("""
CREATE TABLE KUNDEN (ID INTEGER, NAME TEXT, REGION TEXT);
CREATE TABLE BESTELLUNGEN (ID INTEGER, KUNDE_ID INTEGER, DATUM TEXT, BETRAG REAL, STATUS TEXT);
INSERT INTO KUNDEN VALUES (1,'Krume','Nord'),(2,'Wolf',NULL),(3,'Mokka','Sued');
INSERT INTO BESTELLUNGEN VALUES
 (1,1,'2026-06-20',100.0,'OFFEN'),(2,1,'2026-05-31',50.5,'OFFEN'),(3,2,'2026-01-05',300.0,'OFFEN'),
 (4,2,'2026-01-06',999.0,'BEZAHLT'),(5,3,'2026-06-29',80.0,'OFFEN');
""")
    return d


def lauf(tage, stichtag="2026-06-30"):
    ein, aus, rumpf, _ = kopf(DATEI.read_text(encoding="utf-8"), "PROCEDURE")
    gleich((ein, aus), (["iv_stichtag", "iv_tage"], ["et_offen", "ev_summe"]))
    erg = ausfuehren(rumpf, db(), {"iv_stichtag": stichtag, "iv_tage": tage}, aus)
    summe = erg.get("ev_summe")
    return sorted(zeilen(erg.get("et_offen"), SPALTEN, "ET_OFFEN")), None if summe is None else round(summe, 2)


KRUME, WOLF = (1, "Krume", "Nord", 50.5, 1), (2, "Wolf", "unbekannt", 300.0, 1)
pruefe([
    ("Prozedur läuft", lambda: lauf(60)),
    ("mindestens 60 Tage alt", lambda: gleich(lauf(60), ([WOLF], 300.0))),
    ("genau 30 Tage alt zählt mit", lambda: gleich(lauf(30), ([KRUME, WOLF], 350.5))),
    ("negative Tage gelten als 30", lambda: gleich(lauf(-5), ([KRUME, WOLF], 350.5))),
    ("NULL gilt als 30", lambda: gleich(lauf(None), ([KRUME, WOLF], 350.5))),
    ("0 Tage", lambda: gleich(lauf(0), ([(1, "Krume", "Nord", 150.5, 2), WOLF, (3, "Mokka", "Sued", 80.0, 1)], 530.5))),
    ("ohne Treffer ist die Summe 0", lambda: gleich(lauf(5000), ([], 0))),
])
