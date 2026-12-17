# Kundendatenbank (SQLite)

- `schema.sql` – Tabellen `kunden`, `bestellungen` und die Sicht `kunden_umsatz`
- `daten.sql` – Beispieldaten
- `migration.sql` – wird nach `schema.sql` und `daten.sql` ausgeführt
- `top_kunden.sql` – Abfrage: die drei umsatzstärksten Kunden

Ausprobieren ohne sqlite3-Programm, z. B. mit Python:

```python
import sqlite3
db = sqlite3.connect(":memory:")
for f in ("schema.sql", "daten.sql", "migration.sql"):
    db.executescript(open(f, encoding="utf-8").read())
print(db.execute(open("top_kunden.sql", encoding="utf-8").read()).fetchall())
```
