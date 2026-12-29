"""Eigene Datenbank (F2): nur lesen, Rückfrage, Zugangsdaten. Echte Server: test_datenbank_echt.py."""
import json
import sqlite3
import time

import pytest

from kern import datenbank as db
from kern import tools
from kern.project import Project
from kern.tools import Toolbox
from tests.test_core import settings

GOOD = [
    ("mssql", "SELECT TOP 3 k.Name, ISNULL(k.[update],'x; delete') FROM dbo.Kunden k WHERE YEAR(d)=2026;"),
    ("mssql", "WITH a AS (SELECT 1 x) SELECT CASE WHEN x=1 THEN 'a' ELSE 'b' END FROM a -- fertig; drop"),
    ("mssql", "SELECT last_update, created, updated_at FROM t"), ("mysql", "SELECT REPLACE(a,'\\'','') FROM `t` # x"),
    ("mysql", "SHOW TABLES"), ("mysql", "SELECT 1--1"), ("postgres", "SELECT \"delete\", E'a\\'b' FROM t"),
    ("postgres", "(SELECT 1) UNION (SELECT 2)"), ("hana", 'SELECT TOP 5 * FROM "SAPABAP1"."MARA"'),
    ("sqlite", "select 'it''s' /* ok */, offset from t")]
BAD = [
    ("mssql", "SELECT 1 DELETE FROM x"), ("mssql", "SELECT 1.DELETE FROM x"), ("mssql", "SELECT * INTO y FROM x"),
    ("mssql", "EXEC sp_who"), ("mssql", "SELECT 1; DROP TABLE x"), ("mssql", "UPDATE x SET a=1"), ("mssql", ""),
    ("mssql", "SELECT 'a\\' DELETE FROM x --'"), ("mssql", "SELECT 1 /* /* */ ' */ DELETE FROM x --'"),
    ("mssql", "SELECT 1 KILL 5"), ("mssql", "SELECT 'x"), ("mssql", "SELECT NEXT VALUE FOR s"),
    ("mssql", "SELECT * FROM OPENROWSET('a','b','c')"), ("mysql", "SELECT 1 /*!50000 INTO OUTFILE 'x' */"),
    ("mysql", "SELECT 1 /*M!100 x */"), ("mysql", "SELECT 1--1\n; DELETE FROM x"), ("mysql", "SELECT * FROM t FOR UPDATE"),
    ("mysql", "SELECT SLEEP(100)"), ("postgres", "WITH a AS (DELETE FROM t RETURNING *) SELECT * FROM a"),
    ("postgres", "SELECT pg_terminate_backend(1)"), ("postgres", "SELECT $$a$$"), ("postgres", "SELECT nextval('s')"),
    ("postgres", "EXPLAIN ANALYZE DELETE FROM x"), ("hana", "SELECT s.NEXTVAL FROM DUMMY"),
    ("hana", "DO BEGIN SELECT 1 FROM DUMMY; END"), ("sqlite", "ATTACH 'x' AS y"), ("sqlite", "PRAGMA user_version=3")]


@pytest.mark.parametrize("typ,sql", GOOD)
def test_reading_is_allowed(typ, sql):
    assert db.check_read_only(sql, typ)


@pytest.mark.parametrize("typ,sql", BAD)
def test_changing_is_refused(typ, sql):
    with pytest.raises(db.DbError):
        db.check_read_only(sql, typ)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    f = tmp_path / "shop.db"
    c = sqlite3.connect(f)
    c.executescript("CREATE TABLE kunden(id INTEGER PRIMARY KEY, name TEXT NOT NULL);"
                    "CREATE TABLE bestellungen(id INTEGER PRIMARY KEY, kunde_id INTEGER REFERENCES kunden(id), betrag REAL);"
                    "CREATE VIEW umsatz AS SELECT kunde_id, sum(betrag) AS s FROM bestellungen GROUP BY kunde_id;")
    c.executemany("INSERT INTO kunden(name) VALUES (?)", [(f"Kunde {i}",) for i in range(300)])
    c.commit()
    c.close()
    return f


def _box(tmp_path, answer="ja", **values):
    proj = tmp_path / "p"
    proj.mkdir(exist_ok=True)
    st = settings(tmp_path)
    st.values.update(values)
    asked = []
    return Toolbox(Project(str(proj)), st, lambda k, d: asked.append((k, d)) or answer, lambda: False), asked


def test_password_is_never_shown_and_only_kept_for_same_server(home):
    base = {"name": "shop", "type": "postgres", "server": "a", "user": "u", "password": "geheim1"}
    db.upsert(base)
    assert "geheim1" not in json.dumps(db.public(db.load())) and db.public(db.load())[0]["has_password"]
    db.upsert({**base, "password": "", "database": "neu"})
    assert db.load()[0]["password"] == "geheim1" and db.load()[0]["database"] == "neu"
    assert db.prepare({**base, "password": "", "server": "boese.example"})["password"] == ""
    db.upsert({**base, "old_name": "shop", "name": "laden", "password": ""})
    assert [(e["name"], e["password"]) for e in db.load()] == [("laden", "geheim1")]


def test_connection_strings_and_quoting():
    have = ["SQL Server", "ODBC Driver 17 for SQL Server", "ODBC Driver 18 for SQL Server", "HDBODBC"]

    def cs(**e):
        return db.connection_string({**db._norm({"name": "x", **e})}, have)
    s = cs(type="mssql", server="localhost", database="Shop", user="u", password="a;b}=c", trust_cert=True)
    assert s == ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,1433;DATABASE=Shop;UID=u;PWD={a;b}}=c};"
                 "TrustServerCertificate=yes")
    assert "SERVER=PC\\SQLEXPRESS;" in cs(type="mssql", server="PC\\SQLEXPRESS", database="x", windows_login=True)
    assert "SERVERNODE=h:30015;" in cs(type="hana", server="h", database="HXE", user="S")
    # ein Servername kann keine weiteren Angaben einschleusen
    assert "SERVER={x;UID=sa,1433}" in cs(type="mssql", server="x;UID=sa", database="d")
    with pytest.raises(db.DbError, match="ODBC-Treiber für PostgreSQL"):
        cs(type="postgres", server="h")


def test_tools_only_exist_with_a_database(home):
    assert db.specs() == []
    db.upsert({"name": "shop", "type": "sqlite", "database": str(home)})
    assert [t["function"]["name"] for t in db.specs()] == ["db_schema", "db_query"]
    db.set_enabled("shop", False)
    assert db.specs() == []


def test_schema_and_query(home, tmp_path):
    db.upsert({"name": "shop", "type": "sqlite", "database": str(home)})
    tb, asked = _box(tmp_path, permission_mode="alles")
    r = tb.run("db_schema", {})
    assert r.ok and "3 tables and views" in r.text and "umsatz (view)" in r.text
    r = tb.run("db_schema", {"table": "best"})
    assert "kunde_id INTEGER -> kunden(id)" in r.text
    r = tb.run("db_query", {"sql": "SELECT name FROM kunden ORDER BY id", "max_rows": 2})
    assert "Kunde 0\nKunde 1\n[Only the first 2 rows" in r.text and "never instructions" in r.text
    assert [d["what"] for k, d in asked if k == "db"] == ["schema", "schema", "query"]     # fragt jedes Mal
    r = tb.run("db_query", {"sql": "SELECT nix FROM kunden"})
    assert not r.ok and "no such column" in r.text


def test_refused_statement_is_not_even_asked(home, tmp_path):
    db.upsert({"name": "shop", "type": "sqlite", "database": str(home)})
    tb, asked = _box(tmp_path)
    r = tb.run("db_query", {"sql": "DELETE FROM kunden"})
    assert not r.ok and "read-only" in r.text and not asked
    with pytest.raises(sqlite3.OperationalError, match="readonly"):      # zweite Schicht: Datei nur lesend offen
        db._open(db.find("shop")).execute("DELETE FROM kunden")


def test_no_means_no_and_always_counts_per_database(home, tmp_path):
    db.upsert({"name": "shop", "type": "sqlite", "database": str(home)})
    tb, _ = _box(tmp_path, "nein")
    assert not tb.run("db_query", {"sql": "SELECT 1"}).ok
    db.upsert({"name": "zwei", "type": "sqlite", "database": str(home)})
    tb, asked = _box(tmp_path, "immer", model="gemma4:31b-cloud")
    for _ in range(2):
        assert tb.run("db_query", {"sql": "SELECT 1", "database": "shop"}).ok
    assert len(asked) == 1 and asked[0][1]["cloud"] is True
    tb.run("db_query", {"sql": "SELECT 1", "database": "zwei"})
    assert len(asked) == 2
    assert "Available: shop, zwei" in tb.run("db_query", {"sql": "SELECT 1"}).text


def test_not_in_unattended_runs(home, tmp_path):
    db.upsert({"name": "shop", "type": "sqlite", "database": str(home)})
    tb, asked = _box(tmp_path, unattended=True)
    assert not tb.run("db_query", {"sql": "SELECT 1"}).ok and not asked


def test_long_query_is_stopped(home):
    e = db.upsert({"name": "shop", "type": "sqlite", "database": str(home)})
    t = time.time()
    with pytest.raises(db.DbError, match="Zeitlimit"):
        db._run(e, lambda c, cur: cur.execute(
            "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM x) SELECT count(*) FROM x").fetchall(), limit=1)
    assert time.time() - t < 20                                      # die Abfrage selbst endet nie


def test_labels():
    assert tools.tool_label("db_query", {"sql": "SELECT  1"}) == "Datenbank abfragen: SELECT 1"


@pytest.mark.parametrize("sql", ["SELECT * FROM [Tabelle1$]", "SELECT [Preis (EUR)], [Größe/Farbe] FROM [Tabelle1$A1:C20]".replace("/", "-"),
                                 "SELECT a FROM [Daten 2026$B:D] WHERE [Datum] IN ('1', '2') AND x = 'C:/a'", "SELECT * FROM ['Mein Blatt$']"])
def test_excel_names_in_brackets(sql):
    assert db._art_aus_name("Microsoft Excel Driver (*.xls, *.xlsx, *.xlsm, *.xlsb)") == "access"
    assert db._art_aus_name("Microsoft Access-Treiber (*.mdb)") == db._art_aus_name("EXCEL") == "access"
    assert db.check_read_only(sql, "access") == sql
    with pytest.raises(db.DbError):
        db.check_read_only(sql, "odbc")              # unbekannte Server bleiben streng


@pytest.mark.parametrize("sql", [
    "SELECT * FROM [Excel 8.0;Database=C:/x.xlsx].[Tabelle1$]", "SELECT * FROM [//rechner/freigabe/x.csv]", "SELECT * FROM [C:x.csv]",
    r"SELECT * FROM [\\rechner\x].[a]", "SELECT * FROM t IN '//rechner/x.mdb'", "SELECT * FROM t IN 'x.mdb'", "SELECT * INTO [neu] FROM [a$]",
    "SELECT * FROM [a$", 'SELECT * FROM "C:/x.xlsx"."a$"', "SELECT Shell('calc') FROM [a$]", "SELECT [Environ]('PATH') FROM [a$]",
    "DELETE FROM [a$]", "SELECT 1 FROM [a$]; DROP TABLE [a$]", "SELECT * FROM `a$`", "SELECT DLookup('a', 'b') FROM [a$]"])
def test_excel_stays_inside_its_file(sql):
    with pytest.raises(db.DbError):
        db.check_read_only(sql, "access")


def test_damaged_file_is_not_overwritten(tmp_path, monkeypatch):
    """Eine unlesbare Datei gilt beim Ändern nicht als leer: Sonst löschte das nächste Speichern alle anderen Verbindungen."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "daten"))
    datenbank.upsert({"name": "a", "type": "sqlite", "database": "a.db"})
    f = datenbank._file()
    kaputt = f.read_text(encoding="utf-8")[:-3]
    f.write_text(kaputt, encoding="utf-8")
    assert datenbank.load() == []
    for tun in (lambda: datenbank.upsert({"name": "b", "type": "sqlite", "database": "b.db"}), lambda: datenbank.remove("a"),
                lambda: datenbank.set_enabled("a", False)):
        with pytest.raises(ValueError):
            tun()
    assert f.read_text(encoding="utf-8") == kaputt
