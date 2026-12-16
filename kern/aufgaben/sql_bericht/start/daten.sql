INSERT INTO kunden VALUES (1, 'Anna', 'Köln'), (2, 'Bernd', 'Hamburg'), (3, 'Clara', NULL), (4, 'Deniz', 'Köln');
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
