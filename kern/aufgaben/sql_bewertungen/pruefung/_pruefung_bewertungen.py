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
    db.executescript(lies("migration.sql"))
    db.execute("PRAGMA foreign_keys = ON")
    spalten = {r[1].lower(): r for r in db.execute("PRAGMA table_info(bewertungen)")}
    assert spalten, "Tabelle bewertungen fehlt"
    for s in ("id", "kunde_id", "sterne", "kommentar"):
        assert s in spalten, f"Spalte bewertungen.{s} fehlt"
    assert "email" in {r[1].lower() for r in db.execute("PRAGMA table_info(kunden)")}, "Spalte kunden.email fehlt"
    n_kunden = db.execute("SELECT COUNT(*) FROM kunden").fetchone()[0]
    n_best = db.execute("SELECT COUNT(*) FROM bestellungen").fetchone()[0]
    assert (n_kunden, n_best) == (5, 7), f"vorhandene Daten verändert: {n_kunden} Kunden, {n_best} Bestellungen"
    db.execute("INSERT INTO bewertungen (kunde_id, sterne, kommentar) VALUES (1, 5, 'super')")
    db.execute("INSERT INTO bewertungen (kunde_id, sterne) VALUES (2, 1)")
    db.execute("UPDATE kunden SET email = 'anna@example.org' WHERE id = 1")
    for sql, warum in [("INSERT INTO bewertungen (kunde_id, sterne) VALUES (1, 6)", "6 Sterne"),
                       ("INSERT INTO bewertungen (kunde_id, sterne) VALUES (1, 0)", "0 Sterne"),
                       ("INSERT INTO bewertungen (kunde_id, sterne) VALUES (1, NULL)", "Sterne fehlen"),
                       ("INSERT INTO bewertungen (kunde_id, sterne) VALUES (NULL, 3)", "Kunde fehlt"),
                       ("INSERT INTO bewertungen (kunde_id, sterne) VALUES (999, 3)", "unbekannter Kunde")]:
        try:
            db.execute(sql)
        except sqlite3.IntegrityError:
            continue
        raise AssertionError(f"Ungültige Bewertung wurde angenommen ({warum})")
    return 8

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
