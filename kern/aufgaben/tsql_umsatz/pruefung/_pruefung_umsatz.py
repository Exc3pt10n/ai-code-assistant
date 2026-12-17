"""Prüfung „Umsatzbericht für SQL Server“: Ohne SQL Server wird die Abfrage mit sqlglot nach SQLite übersetzt und
auf denselben Daten ausgeführt. Geprüft werden außerdem T-SQL-Syntax und TOP statt LIMIT."""
import re
import sqlite3
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
ERWARTET = [("Bäckerei Krume", "Nord", 200.5), ("Metzgerei Wolf", "Nord", 200.5), ("Café Mokka", "unbekannt", 200.0)]


def nach_sqlite(text):
    import sqlglot
    from sqlglot import exp
    text = re.sub(r"(?im)^\s*go\s*;?\s*$", ";", text)
    text = re.sub(r"(?im)^\s*set\s+identity_insert\b[^;\n]*;?", "", text)
    out = []
    for tree in sqlglot.parse(text, read="tsql"):
        if tree is None:
            continue

        def umbauen(n):
            if isinstance(n, exp.Table) and n.args.get("db"):
                n.set("db", None)                 # dbo.Kunden → Kunden (SQLite kennt keine Schemas)
                return n
            if isinstance(n, exp.National):
                return exp.Literal.string(n.this)
            if isinstance(n, (exp.Year, exp.Month, exp.Day)):
                return exp.Anonymous(this=type(n).__name__.upper(), expressions=[n.this])
            if isinstance(n, exp.Extract) and str(n.this.name).lower() in ("year", "month", "day"):
                return exp.Anonymous(this=str(n.this.name).upper(), expressions=[n.expression])
            return n
        out.append(tree.transform(umbauen).sql(dialect="sqlite"))
    return out


def main():
    try:
        import sqlglot
        from sqlglot.errors import ParseError
    except ImportError:
        print("FEHLER: sqlglot ist nicht installiert")
        sys.exit(1)
    punkte, gesamt, erster = 0, 4, None
    abfrage = (HIER / "bericht.sql").read_text(encoding="utf-8")
    ohne_kommentar = re.sub(r"--.*$", "", abfrage, flags=re.M)
    try:
        sqlglot.parse(abfrage, read="tsql")
        punkte += 1
    except ParseError as e:
        erster = erster or f"keine gültige T-SQL-Syntax: {str(e)[:150]}"
    if re.search(r"\btop\b", ohne_kommentar, re.I) and not re.search(r"\blimit\b", ohne_kommentar, re.I):
        punkte += 1
    else:
        erster = erster or "T-SQL verlangt TOP statt LIMIT"
    db = sqlite3.connect(":memory:")
    for name, teil in (("YEAR", 0), ("MONTH", 1), ("DAY", 2)):
        db.create_function(name, 1, lambda d, t=teil: int(str(d)[:10].split("-")[t]) if d else None)
    for datei in ("schema.sql", "daten.sql"):
        for st in nach_sqlite((HIER / datei).read_text(encoding="utf-8")):
            db.execute(st)
    try:
        stmts = [s for s in nach_sqlite(abfrage) if s.strip()]
        cur = db.execute(stmts[-1])
        spalten = [d[0] for d in cur.description]
        zeilen = [tuple(round(v, 2) if isinstance(v, float) else v for v in z) for z in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        print(f"TEILPUNKTE: {punkte}/{gesamt}")
        print(f"FEHLER: {erster or 'Abfrage läuft nicht'} – {type(e).__name__}: {e}"[:400])
        sys.exit(1)
    if spalten == ["Kunde", "Region", "Umsatz"]:
        punkte += 1
    else:
        erster = erster or f"Spalten {spalten}, erwartet ['Kunde', 'Region', 'Umsatz']"
    if zeilen == ERWARTET:
        punkte += 1
    else:
        erster = erster or f"Zeilen {zeilen}, erwartet {ERWARTET}"
    print(f"TEILPUNKTE: {punkte}/{gesamt}")
    if erster:
        print(f"FEHLER: {erster}"[:400])
        sys.exit(1)
    print("OK: T-SQL-Syntax, TOP, Spalten und Zeilen stimmen")


main()
