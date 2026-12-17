import sys

PRUEFUNGEN = []


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko

import sqlite3

EXTRA = """INSERT INTO kunden (id, name, email) VALUES
 (20, 'von der Heide, Anna', NULL), (21, 'Maria Luisa Rossi', NULL), (22, ' Cher ', NULL),
 (23, 'Müller,Hans', NULL), (24, '  Klein ,  Eva  ', NULL), (25, 'Jean-Luc Picard', NULL);"""


def _lies(name):
    with open(name, encoding="utf-8") as f:
        return f.read()


def _db(extra=False):
    db = sqlite3.connect(":memory:")
    db.executescript(_lies("schema.sql"))
    db.executescript(_lies("daten.sql"))
    if extra:
        db.executescript(EXTRA)
    db.executescript(_lies("migration.sql"))
    return db


@pruefung("Spalten vorname und nachname aus den Beispieldaten")
def _():
    db = _db()
    ist = db.execute("SELECT id, vorname, nachname, name FROM kunden ORDER BY id").fetchall()
    soll = [(1, "Anna", "Schmidt", "Anna Schmidt"), (2, "Peter", "Meier", "Meier, Peter"),
            (3, "Lena Marie", "Vogt", "Lena Marie Vogt"), (4, "Jonas", "Becker", "Becker, Jonas"),
            (5, "Sophie", "Wagner", "Sophie Wagner"), (6, "Ayse", "Yilmaz", "Yilmaz, Ayse"),
            (7, "Paul", "Becker", "Paul Becker")]
    assert ist == soll, f"kunden nach der Migration: {ist}"


@pruefung("Migration stimmt auch für andere Namen")
def _():
    db = _db(extra=True)
    ist = db.execute("SELECT vorname, nachname FROM kunden WHERE id >= 20 ORDER BY id").fetchall()
    soll = [("Anna", "von der Heide"), ("Maria Luisa", "Rossi"), ("", "Cher"), ("Hans", "Müller"),
            ("Eva", "Klein"), ("Jean-Luc", "Picard")]
    assert ist == soll, f"vorname/nachname: {ist}, erwartet {soll}"


@pruefung("Sicht kunden_umsatz mit nachname, vorname, umsatz")
def _():
    db = _db()
    cur = db.execute("SELECT * FROM kunden_umsatz")
    spalten = [d[0] for d in cur.description]
    assert spalten == ["nachname", "vorname", "umsatz"], f"Spalten der Sicht: {spalten}"
    zeilen = sorted(cur.fetchall())
    assert ("Wagner", "Sophie", 0) in zeilen, "Kunden ohne Bestellung fehlen oder haben nicht umsatz 0"
    assert ("Schmidt", "Anna", 5700) in zeilen and len(zeilen) == 7, zeilen


@pruefung("top_kunden.sql: Top 3 mit Sortierung bei Gleichstand")
def _():
    db = _db()
    cur = db.execute(_lies("top_kunden.sql"))
    spalten = [d[0] for d in cur.description]
    assert spalten == ["nachname", "vorname", "umsatz"], f"Spalten: {spalten}"
    ist = cur.fetchall()
    soll = [("Meier", "Peter", 9900), ("Becker", "Jonas", 5700), ("Becker", "Paul", 5700)]
    assert ist == soll, f"top_kunden: {ist}, erwartet {soll}"


@pruefung("schema.sql und daten.sql unverändert nutzbar")
def _():
    db = sqlite3.connect(":memory:")
    db.executescript(_lies("schema.sql"))
    db.executescript(_lies("daten.sql"))
    spalten = [r[1] for r in db.execute("PRAGMA table_info(kunden)")]
    assert spalten == ["id", "name", "email"], f"schema.sql sollte unverändert bleiben (kunden: {spalten})"


def main():
    ok, erster = 0, None
    for name, fn in PRUEFUNGEN:
        try:
            fn()
            ok += 1
        except Exception as e:  # noqa: BLE001
            if erster is None:
                erster = f"{name}: {type(e).__name__}: {e}".rstrip(": ")
    print(f"TEILPUNKTE: {ok}/{len(PRUEFUNGEN)}")
    if erster is not None:
        print(f"FEHLER: {erster}"[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


main()
