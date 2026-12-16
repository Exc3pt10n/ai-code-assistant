import sqlite3
import sys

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


def datenbank():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    db.executescript(DATEN)
    return db


def lies(datei):
    with open(datei, encoding="utf-8") as f:
        text = f.read()
    rest = "\n".join(z for z in text.splitlines() if not z.strip().startswith("--")).strip()
    assert rest, f"{datei} enthält noch keine Abfrage"
    return text


def pruefe():
    db = datenbank()
    text = lies("bericht.sql").strip().rstrip(";").strip()
    assert ";" not in text, "bericht.sql soll genau eine Abfrage enthalten"
    cur = db.execute(text)
    spalten = [d[0].lower() for d in cur.description]
    assert spalten == ["monat", "stadt", "bestellungen", "umsatz"], f"Spalten {spalten}, erwartet monat, stadt, bestellungen, umsatz"
    zeilen = [tuple(z) for z in cur.fetchall()]
    erwartet = [("2026-01", "Hamburg", 1, 180.0), ("2026-01", "Köln", 2, 104.99),
                ("2026-02", "unbekannt", 1, 84.0), ("2026-02", "Hamburg", 1, 20.0)]
    assert zeilen == erwartet, f"Ergebnis {zeilen}, erwartet {erwartet}"
    return 2

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
