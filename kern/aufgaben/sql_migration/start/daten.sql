INSERT INTO kunden (id, name, email) VALUES
 (1, 'Anna Schmidt', 'anna@example.org'),
 (2, 'Meier, Peter', 'peter@example.org'),
 (3, 'Lena Marie Vogt', 'lena@example.org'),
 (4, 'Becker, Jonas', NULL),
 (5, 'Sophie Wagner', 'sophie@example.org'),
 (6, 'Yilmaz, Ayse', 'ayse@example.org'),
 (7, 'Paul Becker', NULL);

INSERT INTO bestellungen (kunde_id, datum, betrag_cent) VALUES
 (1, '2026-01-04', 4500), (1, '2026-02-11', 1200),
 (2, '2026-01-20', 9900),
 (3, '2026-03-02', 2500), (3, '2026-03-09', 3200),
 (4, '2026-02-14', 5700),
 (6, '2026-01-30', 1500),
 (7, '2026-02-01', 5700);
