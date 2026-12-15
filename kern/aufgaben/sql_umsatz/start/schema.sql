CREATE TABLE kunden (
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
