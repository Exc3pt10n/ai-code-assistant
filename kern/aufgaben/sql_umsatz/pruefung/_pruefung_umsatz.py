import sqlite3
import sys

SCHEMA = """CREATE TABLE kunden (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    stadt TEXT
);

CREATE TABLE bestellungen (
    id INTEGER PRIMARY KEY,
    kunde_id INTEGER NOT NULL REFERENCES kunden(id),
    artikel TEXT NOT NULL,
    menge INTEGER NOT NULL,
    einzelpreis REAL NOT NULL,
    datum TEXT NOT NULL            -- JJJJ-MM-TT
);
"""
DATEN = """INSERT INTO kunden (id, name, stadt) VALUES
    (1, 'Anna Becker', 'Köln'),
    (2, 'Bernd Schulz', 'Hamburg'),
    (3, 'Clara Wolf', 'München'),
    (4, 'Deniz Kaya', 'Köln'),
    (5, 'Emil Braun', 'Berlin');

INSERT INTO bestellungen (id, kunde_id, artikel, menge, einzelpreis, datum) VALUES
    (1, 1, 'Tastatur', 1, 49.90, '2026-01-10'),
    (2, 1, 'Maus', 2, 19.95, '2026-01-10'),
    (3, 2, 'Monitor', 1, 189.00, '2026-02-03'),
    (4, 3, 'Kabel', 5, 4.99, '2026-02-14'),
    (5, 1, 'Headset', 1, 79.00, '2026-03-01'),
    (6, 3, 'Monitor', 2, 189.00, '2026-03-05'),
    (7, 4, 'Maus', 1, 19.95, '2026-03-20');
"""


def datenbank():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    db.executescript(DATEN)
    return db


def lies(datei):
    with open(datei, encoding="utf-8") as f:
        text = f.read()
    rest = "\n".join(z for z in text.splitlines() if not z.strip().startswith("--")).strip()
    assert rest, f"{datei} enthält noch keine Abfrage"
    return text


def abfrage(db, datei):
    text = lies(datei).strip().rstrip(";").strip()
    assert ";" not in text, f"{datei} soll genau eine Abfrage enthalten"
    cur = db.execute(text)
    spalten = [d[0].lower() for d in cur.description]
    return spalten, cur.fetchall()


def pruefe():
    db = datenbank()
    spalten, zeilen = abfrage(db, "umsatz_je_kunde.sql")
    assert spalten == ["name", "umsatz"], f"Spalten {spalten}, erwartet ['name', 'umsatz']"
    erwartet = [("Clara Wolf", 402.95), ("Bernd Schulz", 189.0), ("Anna Becker", 168.8), ("Deniz Kaya", 19.95)]
    ist = [(n, round(u, 2)) for n, u in zeilen]
    assert ist == erwartet, f"Ergebnis {ist}, erwartet {erwartet}"
    db.execute("INSERT INTO bestellungen VALUES (8, 5, 'Kabel', 3, 0.333, '2026-04-01')")
    _, zeilen = abfrage(db, "umsatz_je_kunde.sql")
    emil = [u for n, u in zeilen if n == "Emil Braun"]
    assert emil and abs(emil[0] - 1.0) < 1e-9, f"Umsatz von Emil Braun sollte gerundet 1.0 sein, ist {emil}"
    return 3

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
