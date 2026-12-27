"""Prüfung „Lagerbestand als Tabellenfunktion“: den Rumpf in SQLite nachstellen."""
import sqlite3
from pathlib import Path

from _pruefung_sqlscript import Fehler, ausfuehren, gleich, kopf, pruefe, zeilen

SPALTEN = ["TAG", "ZUGANG", "ABGANG", "BESTAND"]
DATEI = Path(__file__).resolve().parent / "db" / "src" / "bestandsverlauf.hdbfunction"


def lauf(artikel, von, bis):
    ein, _aus, rumpf, _ = kopf(DATEI.read_text(encoding="utf-8"), "FUNCTION")
    d = sqlite3.connect(":memory:")
    d.executescript("""
CREATE TABLE LAGERBEWEGUNGEN (ID INTEGER, ARTIKEL TEXT, TAG TEXT, ART TEXT, MENGE INTEGER);
INSERT INTO LAGERBEWEGUNGEN VALUES (1,'S1','2026-01-01','Z',100),(2,'S1','2026-01-05','A',30),(3,'S1','2026-01-05','Z',5),
 (4,'S1','2026-01-05','A',10),(5,'S1','2026-01-09','A',65),(6,'S2','2026-01-05','Z',7),(7,'S1','2026-02-01','Z',50);
""")
    erg = ausfuehren(rumpf, d, {"iv_artikel": artikel, "iv_von": von, "iv_bis": bis})
    return sorted(zeilen(erg["RETURN"], SPALTEN, "RETURN"))


def kopf_stimmt():
    if not DATEI.is_file():
        raise Fehler("Datei db/src/bestandsverlauf.hdbfunction fehlt")
    ein, _aus, _, text = kopf(DATEI.read_text(encoding="utf-8"), "FUNCTION")
    gleich(ein[:3], ["iv_artikel", "iv_von", "iv_bis"])
    for teil in ("RETURNS TABLE", "LANGUAGE SQLSCRIPT", "SQL SECURITY INVOKER"):
        if teil not in text:
            raise Fehler(f"{teil} fehlt")


pruefe([
    ("Kopf der Funktion", kopf_stimmt),
    ("ganzer Januar", lambda: gleich(lauf("S1", "2026-01-01", "2026-01-31"), [
        ("2026-01-01", 100, 0, 100), ("2026-01-05", 5, 40, 65), ("2026-01-09", 0, 65, 0)])),
    ("Bestand vor dem Zeitraum zählt mit", lambda: gleich(lauf("S1", "2026-01-05", "2026-01-05"), [
        ("2026-01-05", 5, 40, 65)])),
    ("anderer Artikel", lambda: gleich(lauf("S2", "2026-01-01", "2026-12-31"), [("2026-01-05", 7, 0, 7)])),
    ("Zeitraum ohne Bewegung", lambda: gleich(lauf("S1", "2026-01-06", "2026-01-08"), [])),
])
