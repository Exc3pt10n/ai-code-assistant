import sqlite3
import sys

PRUEFUNGEN = []


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko

SCHEMA = """CREATE TABLE kunden (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    stadt TEXT                      -- darf fehlen
);

CREATE TABLE bestellungen (
    id INTEGER PRIMARY KEY,
    kunde_id INTEGER NOT NULL REFERENCES kunden(id),
    datum TEXT NOT NULL,            -- JJJJ-MM-TT
    status TEXT NOT NULL,           -- 'offen', 'geliefert', 'storniert'
    rabatt_prozent REAL NOT NULL DEFAULT 0
);

CREATE TABLE positionen (
    id INTEGER PRIMARY KEY,
    bestellung_id INTEGER NOT NULL REFERENCES bestellungen(id),
    artikel TEXT NOT NULL,
    menge INTEGER NOT NULL,
    einzelpreis REAL NOT NULL
);
"""
DATEN = """INSERT INTO kunden VALUES (1, 'Anna', 'Köln'), (2, 'Bernd', 'Hamburg'), (3, 'Clara', NULL), (4, 'Deniz', 'Köln');
INSERT INTO bestellungen VALUES
    (1, 1, '2026-01-05', 'geliefert', 0),
    (2, 2, '2026-01-20', 'geliefert', 10),
    (3, 4, '2026-01-28', 'offen', 0),
    (4, 3, '2026-02-02', 'geliefert', 0),
    (5, 1, '2026-02-15', 'storniert', 0),
    (6, 2, '2026-02-27', 'geliefert', 0),
    (7, 1, '2025-12-30', 'geliefert', 0);
INSERT INTO positionen (bestellung_id, artikel, menge, einzelpreis) VALUES
    (1, 'Maus', 2, 20.00), (1, 'Kabel', 3, 5.00),
    (2, 'Monitor', 1, 200.00),
    (3, 'Tastatur', 1, 49.99),
    (4, 'Headset', 1, 79.00), (4, 'Kabel', 1, 5.00),
    (5, 'Monitor', 1, 200.00),
    (6, 'Maus', 1, 20.00),
    (7, 'Monitor', 2, 200.00);
"""

ERWARTET = [("2026-01", "Hamburg", 1, 180.0), ("2026-01", "Köln", 2, 104.99),
            ("2026-02", "unbekannt", 1, 84.0), ("2026-02", "Hamburg", 1, 20.0)]


def _abfrage():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    db.executescript(DATEN)
    with open("bericht.sql", encoding="utf-8") as f:
        text = f.read()
    rest = "\n".join(z for z in text.splitlines() if not z.strip().startswith("--")).strip()
    assert rest, "bericht.sql enthält noch keine Abfrage"
    text = text.strip().rstrip(";").strip()
    assert ";" not in text, "bericht.sql soll genau eine Abfrage enthalten"
    cur = db.execute(text)
    return [d[0].lower() for d in cur.description], [tuple(z) for z in cur.fetchall()]


@pruefung("Spalten monat, stadt, bestellungen, umsatz")
def _():
    spalten, _z = _abfrage()
    assert spalten == ["monat", "stadt", "bestellungen", "umsatz"], f"Spalten {spalten}"


@pruefung("richtige Monate und Städte (ohne Stornos, nur 2026, 'unbekannt')")
def _():
    _s, z = _abfrage()
    assert sorted((r[0], r[1]) for r in z) == sorted((r[0], r[1]) for r in ERWARTET), \
        f"Gruppen {sorted((r[0], r[1]) for r in z)}"


@pruefung("Anzahl Bestellungen je Gruppe")
def _():
    _s, z = _abfrage()
    ist = {(r[0], r[1]): r[2] for r in z}
    soll = {(r[0], r[1]): r[2] for r in ERWARTET}
    assert ist == soll, f"Anzahl {ist}, erwartet {soll}"


@pruefung("Umsatz mit Rabatt, gerundet")
def _():
    _s, z = _abfrage()
    ist = {(r[0], r[1]): r[3] for r in z}
    soll = {(r[0], r[1]): r[3] for r in ERWARTET}
    assert ist == soll, f"Umsatz {ist}, erwartet {soll}"


@pruefung("Sortierung nach Monat, dann Umsatz absteigend")
def _():
    _s, z = _abfrage()
    assert [(r[0], r[1]) for r in z] == [(r[0], r[1]) for r in ERWARTET], f"Reihenfolge {[(r[0], r[1]) for r in z]}"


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
