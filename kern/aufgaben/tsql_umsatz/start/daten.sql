SET IDENTITY_INSERT dbo.Kunden ON;
INSERT INTO dbo.Kunden (Id, Name, Region) VALUES
 (1, N'Bäckerei Krume', N'Nord'), (2, N'Café Mokka', NULL), (3, N'Hofladen Grün', N'Süd'),
 (4, N'Metzgerei Wolf', N'Nord'), (5, N'Kiosk Eck', NULL);
SET IDENTITY_INSERT dbo.Kunden OFF;
GO
INSERT INTO dbo.Bestellungen (KundeId, Datum, Betrag, Storniert) VALUES
 (1, '2026-01-15', 120.00, 0), (1, '2026-03-02', 80.50, 0), (1, '2025-12-30', 500.00, 0),
 (2, '2026-02-10', 199.99, 0), (2, '2026-05-05', 0.01, 0), (2, '2026-06-01', 300.00, 1),
 (3, '2026-04-20', 200.00, 0), (3, '2027-01-01', 999.00, 0),
 (4, '2026-07-07', 150.00, 0), (4, '2026-08-08', 50.50, 0),
 (5, '2026-09-09', 10.00, 1);
GO
