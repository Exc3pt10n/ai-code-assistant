CREATE TABLE kunden (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT
);

CREATE TABLE bestellungen (
    id INTEGER PRIMARY KEY,
    kunde_id INTEGER NOT NULL REFERENCES kunden(id),
    datum TEXT NOT NULL,
    betrag_cent INTEGER NOT NULL
);

-- Umsatz je Kunde; Kunden ohne Bestellung erscheinen mit 0
CREATE VIEW kunden_umsatz AS
SELECT k.name, COALESCE(SUM(b.betrag_cent), 0) AS umsatz
FROM kunden k
LEFT JOIN bestellungen b ON b.kunde_id = k.id
GROUP BY k.id;
