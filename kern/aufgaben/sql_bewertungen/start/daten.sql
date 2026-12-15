INSERT INTO kunden (id, name, stadt) VALUES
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
