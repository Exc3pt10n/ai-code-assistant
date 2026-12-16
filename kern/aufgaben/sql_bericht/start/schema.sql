CREATE TABLE kunden (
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
