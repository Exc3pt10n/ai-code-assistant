-- Alle Kunden mit der Anzahl ihrer Bestellungen
SELECT k.name, COUNT(*) AS anzahl
FROM kunden k
JOIN bestellungen b ON b.kunde_id = k.id
GROUP BY k.id
ORDER BY k.name;
