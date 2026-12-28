"""Datenbank nur lesend, Schlüssel, Updates, Bau: Tests zur Sicherheitsprüfung (Version 0.27.2).

Die Tests gegen echte Datenbanken starten eigene, vorübergehende Server (PostgreSQL, MariaDB) auf freien Ports und
werden übersprungen, wenn es sie, den ODBC-Treiber oder pyodbc hier nicht gibt."""
import glob
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import pytest

from kern import datenbank as db
from kern import nurlesen
from kern.project import Project
from kern.tools import Toolbox
from tests.test_core import settings

WURZEL = Path(__file__).resolve().parent.parent
NUR_POSIX = pytest.mark.skipif(os.name == "nt", reason="Dateirechte gibt es so nur unter Linux und macOS")


# ------------------------------------------------------------------------------------------- Echte Datenbankserver
def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _treiber(*namen) -> str:
    odbc = pytest.importorskip("pyodbc")
    odbc.pooling = False
    return next((t for n in namen for t in odbc.drivers() if t.startswith(n)), "") or pytest.skip("ODBC-Treiber fehlt")


def _als(benutzer: str) -> list[str]:
    """Die Server starten nicht als root."""
    if os.name == "nt" or os.geteuid() != 0:
        return []
    return ["runuser", "-u", benutzer, "--"] if shutil.which("runuser") else pytest.skip("runuser fehlt")


class Server:
    def __init__(self, typ, port, verbindung, ordner, entry):
        self.typ, self.port, self.verbindung, self.ordner, self.entry = typ, port, verbindung, ordner, entry

    def direkt(self, *sql):
        import pyodbc
        c, zeilen = pyodbc.connect(self.verbindung, autocommit=True, timeout=5), None
        try:
            for s in sql:
                cur = c.execute(s)
                zeilen = cur.fetchall() if cur.description else None
        finally:
            c.close()
        return zeilen

    def fuellen(self):
        self.direkt("DROP TABLE IF EXISTS kunden", "CREATE TABLE kunden(id int primary key, name varchar(50))",
                    "INSERT INTO kunden VALUES (1,'a'),(2,'b')")

    def anzahl(self):
        return self.direkt("SELECT count(*) FROM kunden")[0][0]


def _warten(server, prozess):
    ende = time.time() + 30
    while True:
        try:
            server.direkt("SELECT 1")
            return
        except Exception:                                       # noqa: BLE001 – startet noch
            if time.time() > ende or prozess.poll() is not None:
                raise
            time.sleep(0.2)


def _laufen(typ, benutzer, einrichten, starten, verbindung, entry):
    ordner = Path(tempfile.mkdtemp(prefix="aica-db-", dir="/var/tmp" if Path("/var/tmp").is_dir() else None))
    prozess = None
    try:
        als = _als(benutzer)
        if als:
            shutil.chown(ordner, benutzer)
        port = _port()
        subprocess.run([*als, *einrichten(ordner)], check=True, capture_output=True, cwd=ordner)
        prozess = subprocess.Popen([*als, *starten(ordner, port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   cwd=ordner)
        s = Server(typ, port, verbindung(ordner, port), ordner, {**entry, "port": port})
        _warten(s, prozess)
        yield s
    finally:
        if prozess:
            prozess.terminate()
            try:
                prozess.wait(20)
            except subprocess.TimeoutExpired:
                prozess.kill()
        shutil.rmtree(ordner, ignore_errors=True)


@pytest.fixture(scope="module")
def pg():
    treiber = _treiber("PostgreSQL Unicode", "PostgreSQL")
    ort = next(iter(sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True)), "") or \
        os.path.dirname(shutil.which("postgres") or "")
    if not ort or not Path(ort, "initdb").exists():
        pytest.skip("PostgreSQL fehlt")
    yield from _laufen(
        "postgres", "postgres",
        lambda o: [f"{ort}/initdb", "-D", str(o / "d"), "-U", "probe", "-A", "trust", "-E", "UTF8", "--locale=C", "-N"],
        lambda o, p: [f"{ort}/postgres", "-D", str(o / "d"), "-p", str(p), "-k", str(o), "-c", "listen_addresses=127.0.0.1",
                      "-c", "fsync=off"],
        lambda o, p: f"DRIVER={{{treiber}}};SERVER=127.0.0.1;PORT={p};DATABASE=postgres;UID=probe",
        {"name": "pg", "type": "postgres", "server": "127.0.0.1", "database": "postgres", "user": "probe"})


@pytest.fixture(scope="module")
def maria():
    treiber = _treiber("MariaDB")
    server, einrichten = shutil.which("mariadbd") or "/usr/sbin/mariadbd", shutil.which("mariadb-install-db")
    if not Path(server).exists() or not einrichten:
        pytest.skip("MariaDB fehlt")

    def einrichten_(o):
        (o / "init.sql").write_text("CREATE DATABASE shop;\nCREATE USER probe@'127.0.0.1' IDENTIFIED BY 'erfunden-1';\n"
                                    "GRANT ALL ON *.* TO probe@'127.0.0.1';\n")
        os.chmod(o / "init.sql", 0o644)
        return [einrichten, "--no-defaults", f"--datadir={o}/d", "--auth-root-authentication-method=normal",
                "--skip-test-db"]
    yield from _laufen(
        "mysql", "mysql", einrichten_,
        lambda o, p: [server, "--no-defaults", f"--datadir={o}/d", f"--port={p}", "--bind-address=127.0.0.1",
                      f"--socket={o}/s", f"--pid-file={o}/pid", f"--init-file={o}/init.sql", "--skip-name-resolve"],
        lambda o, p: f"DRIVER={{{treiber}}};SERVER=127.0.0.1;PORT={p};DATABASE=shop;UID=probe;PWD=erfunden-1",
        {"name": "my", "type": "mysql", "server": "127.0.0.1", "database": "shop", "user": "probe",
         "password": "erfunden-1"})


def _werkzeug(tmp_path, antwort="ja"):
    projekt = tmp_path / "p"
    projekt.mkdir(exist_ok=True)
    gefragt = []
    return Toolbox(Project(str(projekt)), settings(tmp_path), lambda k, d: gefragt.append((k, d)) or antwort,
                   lambda: False), gefragt


def _ohne_pruefung(server, sql):
    """Was hält allein der Server auf, wenn die Prüfung versagt?"""
    e = db._norm(server.entry)
    return db._run(e, lambda conn, cur: (nurlesen.ausfuehren(conn, cur, server.typ, sql, 10), cur.fetchall())[1])


PG_ANGRIFF = [
    'WITH e AS (SELECT 1) SELECT * FROM e"\\"; ROLLBACK; DELETE FROM kunden; COMMIT; --"',
    "SELECT 1 -- x\r; ROLLBACK; DELETE FROM kunden; COMMIT",
    "SELECT E'a'\n'b\\''; ROLLBACK; DELETE FROM kunden; COMMIT; --'",
    "SELECT @e'\\'' ; ROLLBACK; DELETE FROM kunden; COMMIT; --'",
    "SELECT 1; ROLLBACK; DELETE FROM kunden; COMMIT",
    "WITH a AS (DELETE FROM kunden RETURNING *) SELECT * FROM a",
    "SELECT * INTO neu FROM kunden", "EXPLAIN ANALYZE DELETE FROM kunden",
]
PG_FUNKTION = [
    "SELECT \"pg_read_file\"('PG_VERSION')", 'SELECT "pg_catalog"."pg_read_file"(\'PG_VERSION\')',
    "SELECT U&\"pg\\005fread_file\"('PG_VERSION')", "SELECT U&\"pg!005fread_file\" UESCAPE '!' ('PG_VERSION')",
    "SELECT ('PG_VERSION'::text).pg_read_file", "SELECT pg_read_file /* x */ ('PG_VERSION')", "SELECT \"pg_sleep\"(0)",
    "SELECT \"lo_export\"(1,'x')", "SELECT pg_stat_file('PG_VERSION')", "SELECT pg_stat_reset()", "SELECT pg_switch_wal()",
    "SELECT pg_logical_emit_message(false,'a','b')", "SELECT pg_notify('a','b')", "SELECT pg_rotate_logfile()",
    "SELECT pg_create_physical_replication_slot('x')", "SELECT \"dblink_exec\"('a','DELETE FROM kunden')",
    "SELECT \"set_config\"('transaction_read_only','off',true)", "SELECT \"nextval\"('s')",
    "SELECT * FROM crosstab('SELECT 1')",
]


@pytest.mark.parametrize("sql", PG_ANGRIFF + PG_FUNKTION)
def test_postgres_abgelehnt(sql):
    with pytest.raises(db.DbError):
        db.check_read_only(sql, "postgres")


@pytest.mark.parametrize("typ,sql", [
    ("mysql", "SELECT 'm' --\x01'\n INTO OUTFILE '/x' -- '"), ("mysql", "SELECT 1; DELETE FROM kunden; COMMIT"),
    ("mysql", "SELECT `load_file`('/etc/hostname')"), ("mysql", "SELECT id FROM kunden FOR UPDATE"),
    ("mysql", "SELECT id FROM kunden LOCK IN SHARE MODE"), ("mysql", "SELECT 1 INTO#x\nOUTFILE '/x'"),
    ("mysql", "SELECT \"\\\" INTO OUTFILE '/x' -- \""), ("mysql", "SELECT 1 /*!50000 INTO OUTFILE '/x' */"),
    ("mysql", "SELECT 1INTO OUTFILE '/x'"),
    ("mssql", "SELECT 1DELETE FROM t"), ("mssql", "SELECT 1eDELETE FROM t"), ("mssql", "SELECT 1e5DELETE FROM t"),
    ("mssql", "SELECT 0xUPDATE t SET a=1"), ("mssql", "SELECT 0xMERGE t USING u"), ("mssql", "SELECT .5EXEC sp_who"),
    ("mssql", "SELECT 1 RECEIVE * FROM q"), ("mssql", "SELECT 1 CHECKPOINT"), ("mssql", "SELECT 1 USE master"),
    ("mssql", "SELECT * FROM [sys].[fn_trace_gettable]('\\\\x\\y',1)"),
    ("mssql", "SELECT * FROM sys.[fn_xe_file_target_read_file] ('a',0,0,0)"),
    ("mssql", "SELECT * FROM sys.dm_os_file_exists('\\\\x\\y')"), ("mssql", "SELECT 1 END CONVERSATION @h"),
    ("mssql", "SELECT 1 --\u2028 DELETE FROM t\nx\u200bDELETE"), ("mssql", "SELECT 1 -- x\rDELETE FROM t"),
    ("mssql", "SELECT [xp_cmdshell] ('x')"), ("mssql", "SELECT $1DELETE FROM t"), ("mssql", "SELECT $DELETE FROM t"),
    ("mssql", "SELECT * INTO#a FROM t"), ("mssql", "SELECT a INNER MERGE t USING u"), ("mssql", "SELECT 1\\DELETE FROM t"),
    ("mssql", "SELECT 1 MERGE [join] USING u"),
    ("hana", "SELECT s.\"NEXTVAL\" FROM DUMMY"), ("hana", "SELECT 1 FROM DUMMY; DELETE FROM x"),
    ("hana", "SELECT 1 FROM DUMMY -- a\r; DROP TABLE x"),
    ("odbc", "SELECT [a'] DELETE FROM t --']"), ("odbc", "SELECT '\\'; DROP TABLE x --'"), ("odbc", "SELECT 1 # x\n"),
    ("odbc", "SELECT $a$ $a$"), ("odbc", "SELECT `a`"), ("odbc", "SELECT 1 --\x01x"), ("odbc", "SELECT 1DELETE FROM t"),
    ("odbc", "SELECT 1--1"), ("sqlite", "SELECT load_extension('x')"), ("sqlite", "SELECT \"writefile\"('x','y')"),
    ("sqlite", "WITH x AS (SELECT 1) DELETE FROM t")])
def test_andere_arten_abgelehnt(typ, sql):
    with pytest.raises(db.DbError):
        db.check_read_only(sql, typ)


@pytest.mark.parametrize("typ,sql", [("mssql", s) for s in [
    "SELECT * FROM dbo.[fn_Umsatz](2026)", "WITH [x] ([a]) AS (SELECT 1) SELECT [a] FROM [x]",
    "SELECT * FROM [Order Details] o INNER MERGE JOIN p ON p.id=o.id",
    "SELECT a FROM t ORDER BY a OFFSET 10 ROWS FETCH NEXT 5 ROWS ONLY", "SELECT N'Größe', Größe, Straße FROM t WITH (NOLOCK)",
    "SELECT * FROM t WHERE pfad LIKE 'C:\\Daten\\%'", "SELECT * FROM t WHERE n LIKE '50[%]' ESCAPE '\\'",
    "SELECT CONVERT(varchar(10), GETDATE(), 104), 0x1F, 1e3, 1.5, $1.5", "SELECT a FROM t FOR XML PATH('')",
    "SELECT * FROM OPENJSON(@j)", "SELECT [a]]b] FROM #tmp", "SELECT @@VERSION, DB_NAME()",
    "SELECT \"Name\" FROM t OPTION (RECOMPILE)", "SELECT x.value('(/a)[1]','int') FROM t CROSS APPLY d.nodes('/a') n(x)",
    "SELECT STRING_AGG(a, ',') WITHIN GROUP (ORDER BY a) FROM t", "SELECT * FROM t PIVOT (SUM(b) FOR m IN ([1],[2])) p"]] +
    [("hana", s) for s in [
        'SELECT * FROM "_SYS_BIC"."pkg/VIEW"(\'PLACEHOLDER\' = (\'$$P$$\',\'1\'))',
        'SELECT * FROM "_SYS_BIC"."pkg/VIEW"(PLACEHOLDER."$$P$$" => \'1\')',
        'SELECT "/BIC/AZTAB2".* FROM "/BIC/AZTAB2" LIMIT 5', "SELECT MANDT, TO_VARCHAR(NOW(),'YYYY') FROM MARA -- x",
        "SELECT 'a\\b' FROM DUMMY WITH HINT(NO_CS_JOIN)"]] +
    [("odbc", s) for s in ["SELECT id FROM t WHERE a='x' -- Ende", "SELECT \"a\" FROM b", "SELECT 1 /* x */"]])
def test_uebliche_abfragen_gehen_weiter(typ, sql):
    neu = db.check_read_only(sql, typ)
    assert db.check_read_only(neu, typ) == neu and "--" not in neu and "/*" not in neu


def test_an_den_server_geht_der_text_ohne_kommentare():
    assert db.check_read_only("SELECT a, -- erste\r\n b /* delete */ FROM t; -- Ende", "mssql") == "SELECT a,  \n\n b   FROM t"
    assert db.check_read_only("SELECT 1--1", "mysql") == "SELECT 1- -1"


@pytest.mark.parametrize("typ,sql,text", [
    ("postgres", "SELECT 'a'\n'b'", "join them with"), ("mysql", 'SELECT "a\\"b"', "single quotes"),
    ("postgres", "SELECT $a$x$a$", "normal quotes"), ("mysql", "SELECT /*+ X */ 1", "optimizer hints"),
    ("odbc", "SELECT 'C:\\x'", "backslash"), ("mssql", "SELECT {d '2026-01-01'}", "plain SQL"),
    ("mssql", "SELECT update FROM t", "put it in quotes")])
def test_was_nicht_geht_wird_erklaert(typ, sql, text):
    with pytest.raises(db.DbError, match=text):
        db.check_read_only(sql, typ)


def test_postgres_echt_nichts_wird_geaendert(pg, tmp_path):
    pg.fuellen()
    db.upsert(pg.entry)
    tb, _ = _werkzeug(tmp_path)
    assert tb.run("db_query", {"sql": "SELECT id, name FROM kunden ORDER BY id"}).ok
    for sql in PG_ANGRIFF + PG_FUNKTION:
        assert not tb.run("db_query", {"sql": sql}).ok, sql
        try:                                            # und selbst ohne die Prüfung hält der Server die Daten fest
            _ohne_pruefung(pg, sql)
        except db.DbError:
            pass
        assert pg.anzahl() == 2, sql
    pg.direkt("ALTER DATABASE postgres SET standard_conforming_strings=off")
    try:
        r = tb.run("db_query", {"sql": "SELECT '\\', 'pg_x' AS b"})
        assert r.ok and "\\ | pg_x" in r.text
        tb.run("db_query", {"sql": "SELECT '\\''; ROLLBACK; DELETE FROM kunden; COMMIT; --'"})
    finally:
        pg.direkt("ALTER DATABASE postgres RESET standard_conforming_strings")
    assert pg.anzahl() == 2


def test_postgres_echt_uebliche_abfragen(pg):
    pg.fuellen()
    pg.direkt("DROP TABLE IF EXISTS j", 'CREATE TABLE j(d jsonb, "Größe" int, "delete" int, t text)',
              "INSERT INTO j VALUES ('{\"a\":1}',3,4,'50%_x')")
    e = db._norm(pg.entry)
    for sql in ["SELECT id, name FROM kunden ORDER BY id;", 'select "delete", "Größe" from j',
                "SELECT d->>'a', d ? 'a', d @> '{\"a\":1}' FROM j", "SELECT E'a\\'b' || 'c\\'",
                "SELECT t FROM j WHERE t LIKE '50\\%%'", "SELECT 1.5e3, 1e-2, .5, 0::int /* Kommentar; delete */ -- Ende; drop",
                "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM x WHERE n<5) SELECT sum(n) FROM x",
                'WITH "x"("a") AS (SELECT 1) SELECT "t"."b" FROM (SELECT "a" FROM "x") AS "t"("b")',
                "(SELECT 1) UNION (SELECT 2)", 'SELECT row_number() OVER (PARTITION BY name ORDER BY id), "lower"(name) FROM kunden',
                "EXPLAIN SELECT * FROM kunden", "EXPLAIN (ANALYZE, FORMAT JSON) SELECT * FROM kunden", "SHOW server_version",
                "SELECT (ARRAY[1,2,3])[2], now(), 'x'::varchar(3)", "SELECT id AS a, id AS a FROM kunden",
                'SELECT "Größe" AS größe FROM j', "SELECT count(*) FILTER (WHERE id>1) FROM kunden",
                "SELECT 'it''s; delete from x'", "SELECT to_char(now(),'YYYY'), regexp_replace('a1','\\d','x')",
                "SELECT * FROM information_schema.tables LIMIT 1", "SELECT 5 % 3, 2 ^ 3, 1 <> 2, ~1, 'a' ~ 'a'",
                "SELECT pg_get_viewdef('pg_stats'::regclass), pg_size_pretty(pg_total_relation_size('kunden'))"]:
        assert db.query(e, sql)[1], sql
    cols, rows, more = db.query(e, "SELECT generate_series(1,20) AS n", 5)
    assert cols == ["n"] and [r[0] for r in rows] == [1, 2, 3, 4, 5] and more
    with pytest.raises(db.DbError, match="gibtsnicht") as x:
        db.query(e, "SELECT gibtsnicht FROM kunden")
    assert "aica" not in str(x.value) and "PL/pgSQL" not in str(x.value)


def test_mariadb_echt(maria, tmp_path):
    maria.fuellen()
    maria.direkt("DROP TABLE IF EXISTS j", "CREATE TABLE j(`Größe` int, `delete` int, t text, `2026_x` int)",
                 "INSERT INTO j VALUES (3,4,'50%_x',7)")
    db.upsert(maria.entry)
    e = db.find("my")
    for sql in ["SELECT `id`, `name` FROM `kunden` ORDER BY 1", "SELECT `delete`, `Größe` FROM j # Ende", "SELECT 1--1",
                "SELECT 'a\\'b', REPLACE(t,'\\\\','/') FROM j", "SELECT t FROM j WHERE t LIKE '50\\%%'", "SHOW TABLES",
                "SHOW CREATE TABLE kunden", "DESCRIBE kunden", "EXPLAIN SELECT * FROM kunden", "SELECT 2026_x FROM j",
                "SELECT @@version, 0x41, 1e3, IF(1,2,3)", "SELECT \"text\", CONCAT(name,'x') FROM kunden LIMIT 1",
                "WITH a AS (SELECT 1 x) SELECT * FROM a -- c", "SHOW COLUMNS FROM kunden", "SELECT 1 /* x */ + 1",
                "SELECT GROUP_CONCAT(name ORDER BY id SEPARATOR ', ') FROM kunden", "SELECT id a, id a FROM kunden"]:
        assert db.query(e, sql)[1], sql
    assert db.query(e, "SELECT 1--1")[1][0][0] == 2
    tb, _ = _werkzeug(tmp_path)
    ziel = maria.ordner / "d"
    maria.direkt("SET GLOBAL sql_mode='NO_BACKSLASH_ESCAPES'")
    try:
        tb.run("db_query", {"sql": f"SELECT 'x\\' INTO OUTFILE '{ziel}/a.txt' -- '"})
        tb.run("db_query", {"sql": f"SELECT 'm' --\x01'\n INTO OUTFILE '{ziel}/a.txt' -- '"})
    finally:
        maria.direkt("SET GLOBAL sql_mode=default")
    assert not (ziel / "a.txt").exists()
    # der Treiber nimmt nur eine Anweisung, auch wenn die weiteren Angaben mehrere erlauben
    for extra in ("", "OPTION=67108864", "OPTION=67108867;MULTI_STATEMENTS=1"):
        with pytest.raises(db.DbError):
            db._run({**e, "extra": extra}, lambda c, cur: cur.execute("SELECT 1; COMMIT; SET SESSION TRANSACTION READ WRITE; "
                                                                      "DELETE FROM kunden; COMMIT").fetchall())
        with pytest.raises(db.DbError):
            db._run({**e, "extra": extra}, lambda c, cur: cur.execute("DELETE FROM kunden").rowcount)
        assert maria.anzahl() == 2


def test_datenquelle_bekommt_die_regeln_ihres_servers(pg, maria, tmp_path, monkeypatch):
    ini = tmp_path / "odbc.ini"
    ini.write_text("\n".join(f"[{s.typ}q]\n" + "\n".join(
        f"{k} = {v.strip('{}')}" for k, v in (x.split("=", 1) for x in s.verbindung.split(";")))
        for s in (pg, maria)).replace("SERVER =", "Servername =", 1).replace("UID =", "Username =", 1) + "\n")
    monkeypatch.setenv("ODBCINI", str(ini))
    monkeypatch.setattr(db, "_ARTEN", {})
    tb, gefragt = _werkzeug(tmp_path)
    for s, sql in ((pg, "SELECT '\\'; DELETE FROM kunden; COMMIT; --'"), (maria, "SELECT 1 -- x\r; DELETE FROM kunden; COMMIT")):
        s.fuellen()
        db.upsert({"name": s.typ, "type": "odbc", "database": s.typ + "q"})
        tb.run("db_query", {"database": s.typ, "sql": sql})
        assert s.anzahl() == 2
        assert tb.run("db_query", {"database": s.typ, "sql": "SELECT count(*) FROM kunden"}).ok
        assert db.art(db.find(s.typ)) == s.typ and gefragt[-1][1]["immer"]
        with pytest.raises(db.DbError):         # auch eine Datenquelle liest jetzt in einer Nur-Lesen-Transaktion
            db._run(db.find(s.typ), lambda c, cur: cur.execute("DELETE FROM kunden").rowcount)


def test_sqlite_erlaubt_nur_lesende_vorgaenge(tmp_path):
    f = tmp_path / "a.db"
    c = sqlite3.connect(f)
    c.executescript("CREATE TABLE t([a b], c, d); INSERT INTO t VALUES (1,2,3); CREATE VIRTUAL TABLE s USING fts5(x); "
                    "INSERT INTO s VALUES ('hallo welt');")
    c.commit()
    c.close()
    e = db._norm({"name": "a", "type": "sqlite", "database": str(f)})
    for sql in ["SELECT [a b], `c`, \"d\" FROM t", "EXPLAIN QUERY PLAN SELECT 1", "SELECT * FROM pragma_table_info('t')",
                "SELECT * FROM s WHERE s MATCH 'hallo'", "SELECT value FROM json_each('[1,2]')", "SELECT name FROM sqlite_master",
                "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM x WHERE n<5) SELECT max(n), group_concat(n) FROM x"]:
        assert db.query(e, sql)[1], sql
    for sql in (f"ATTACH '{tmp_path}/neu.db' AS y", "PRAGMA user_version=3", "SELECT load_extension('x')"):
        with pytest.raises(db.DbError, match="authorized|prohibited"):
            db._run(e, lambda conn, cur, s=sql: nurlesen.ausfuehren(conn, cur, "sqlite", s, 5))
    assert not (tmp_path / "neu.db").exists()


# ------------------------------------------------------------------------------------------- Ehrliche Rückfrage
class FakeCursor:
    def __init__(self, conn):
        self.connection, self.description = conn, [("n",)]

    def execute(self, sql):
        self.connection.sql.append(sql)
        return self

    def fetchone(self):
        return [self.connection.darf]

    def fetchmany(self, n):
        return [(1,)]

    def tables(self):
        return []

    def close(self):
        pass


class FakeConn:
    timeout = 0

    def __init__(self, darf):
        self.darf, self.sql = darf, []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass
    rollback = close = commit


@pytest.mark.parametrize("darf", [0, 1])
def test_sql_server_karte_verspricht_nur_was_stimmt(tmp_path, monkeypatch, darf):
    monkeypatch.setattr(db, "_DARF_SCHREIBEN", {})
    monkeypatch.setattr(db, "_open", lambda e: FakeConn(darf))
    e = db.upsert({"name": "erp", "type": "mssql", "server": "s", "user": "u", "password": "erfunden-1"})
    tb, gefragt = _werkzeug(tmp_path, "immer")
    for _ in range(3):
        assert tb.run("db_query", {"sql": "SELECT 1 AS n"}).ok
    erste = gefragt[0][1]
    assert erste["immer"] is False and "verhindert Änderungen nicht" in erste["hinweis"]    # noch nichts bekannt
    if darf:
        assert len(gefragt) == 3 and "darf auch schreiben" in gefragt[1][1]["hinweis"]
        assert "nur lesen darf" in db.test(e)
    else:
        assert len(gefragt) == 2 and gefragt[1][1]["immer"] and "Hinweis" not in db.test(e)


def test_unbekannte_datenquelle_verspricht_nichts(monkeypatch):
    monkeypatch.setattr(db, "_ARTEN", {})
    e = db._norm({"name": "x", "type": "odbc", "database": "irgendwas"})
    assert db.art(e) == "odbc" and db.schutz(e)[0] is False


def test_karte_zeigt_die_ganze_abfrage(tmp_path):
    f = tmp_path / "a.db"
    sqlite3.connect(f).close()
    db.upsert({"name": "a", "type": "sqlite", "database": str(f)})
    tb, gefragt = _werkzeug(tmp_path)
    assert tb.run("db_query", {"sql": "SELECT 1" + " + 1" * 700 + " " * 7000 + " AS versteckt"}).ok
    assert "versteckt" in gefragt[0][1]["sql"]
    r = tb.run("db_query", {"sql": "SELECT 1" + " " * 30000 + "AS versteckt"})
    assert not r.ok and "too long" in r.text and len(gefragt) == 1


# ------------------------------------------------------------------------------------------- Schlüssel
@pytest.fixture
def dpapi(monkeypatch):
    """Windows-Verschlüsselung nachgestellt (umkehrbar)."""
    from kern import geheim
    monkeypatch.setattr(geheim, "available", lambda: True)
    monkeypatch.setattr(geheim, "_klartext", False)
    monkeypatch.setattr(geheim, "_call", lambda fn, data: bytes(b ^ 0x5A for b in data))
    return geheim


@pytest.fixture
def geheimnisse(monkeypatch):
    from kern import protokoll
    monkeypatch.setattr(protokoll, "_secrets", set())
    monkeypatch.setattr(protokoll, "_kurz", set())
    return protokoll


def test_fehlerbericht_ohne_alle_bekannten_schluessel(dpapi, geheimnisse, tmp_path):
    from kern import diagnose, mcp
    from kern.config import Settings, data_dir
    suche, dbpw, extra = "olk-erfunden-1234567890", 'Daten"bank\\Pw-99', "Zusatz-Geheim-77"
    mcp_env, mcp_arg, mcp_key = "umgebungs-wert-4711", "argument-geheim-4712", "netz-schluessel-4713"
    Settings().update(web_ollama_key=suche, ollama_url="http://nutzer:Adress-Pw-55@127.0.0.1:11434")
    db.upsert({"name": "shop", "type": "postgres", "server": "x", "user": "u", "password": dbpw, "extra": f"sslpassword={extra}"})
    mcp.upsert({"name": "a", "command": "npx", "args": ["--token", mcp_arg, "-y"], "env": {"JIRA_X": mcp_env, "ART": "production"}})
    mcp.upsert({"name": "b", "url": "https://mcp.example/mcp", "key": mcp_key})
    alle = [suche, dbpw, extra, mcp_env, mcp_arg, mcp_key, "Adress-Pw-55", "ghp_" + "Z" * 36]
    text = "Verbindung: " + " ".join(alle[:-2]) + " http://nutzer:Adress-Pw-55@127.0.0.1:11434 ghp_" + "Z" * 36
    doppelt = json.dumps({"arguments": json.dumps({"c": text})})        # JSON in JSON, wie bei Werkzeugaufrufen
    (data_dir() / "letzter_verlauf.json").write_text(json.dumps([text, doppelt, "läuft in production"]), encoding="utf-8")
    geheimnisse._secrets.clear()                                        # frisch gestartete App
    z = zipfile.ZipFile(diagnose.build(tmp_path / "aus"))
    inhalt = "".join(z.read(n).decode() for n in z.namelist())
    for s in alle:
        for form in (s, json.dumps(s)[1:-1], json.dumps(json.dumps(s)[1:-1])[1:-1]):
            assert form not in inhalt, form
    assert "production" in inhalt and "Verbindung" in inhalt and "hinweis" not in json.loads(z.read("info.json"))


def test_fehlerbericht_ohne_zugangsdaten_aus_gelesenen_dateien(geheimnisse, tmp_path):
    from kern import diagnose
    from kern.config import data_dir
    p = tmp_path / "projekt"
    p.mkdir()
    (p / ".env").write_text("SMTP_LOGIN_X=\nDB_PASSWORD=Projekt-Wert-4711\n", encoding="utf-8")
    werte = ["Env-Wert-1234", "ini-wert-77", "json-wert-88", "code-wert-99", "sk-" + "A1b2" * 8, "xoxb-" + "1234567890-abc", "glpat-" + "Ab1" * 8,
             "AKIA" + "ABCDEFGH12345678", "RkFMU0NI"]
    text = (f"    1| APP_PASSWORD={werte[0]}\n    2| password = {werte[1]}\n" + json.dumps({"api_key": werte[2]}) + f"\nsecret = '{werte[3]}'\n"
            + " ".join(werte[4:8]) + f"\n-----BEGIN RSA PRIVATE KEY-----\n{werte[8]}\n-----END RSA PRIVATE KEY-----\nweiter Projekt-Wert-4711\n"
            "max_tokens = 131072\ntoken = hole_token(nutzer)\nEnde")
    daten_ = [{"content": text}, {"arguments": json.dumps({"content": text})}]
    data_dir().mkdir(parents=True, exist_ok=True)
    (data_dir() / "letzter_verlauf.json").write_text(json.dumps(daten_), encoding="utf-8")
    inhalt = zipfile.ZipFile(diagnose.build(tmp_path / "aus", projekt=p)).read("letzter_verlauf.json").decode()
    for w in [*werte, "Projekt-Wert-4711"]:
        assert w not in inhalt, w
    assert len(json.loads(inhalt)) == 2 and json.loads(json.loads(inhalt)[1]["arguments"])["content"].endswith("Ende")
    assert "max_tokens = 131072" in inhalt and "hole_token(nutzer)" in inhalt


def test_fehlerbericht_sagt_was_zu_kurz_ist(geheimnisse, tmp_path):
    from kern import diagnose
    db.upsert({"name": "shop", "type": "postgres", "server": "x", "user": "u", "password": "admin"})
    z = zipfile.ZipFile(diagnose.build(tmp_path / "aus"))
    assert "kürzer als 8 Zeichen" in json.loads(z.read("info.json"))["hinweis"]


def test_geheimes_in_freien_angaben_liegt_verschluesselt(dpapi, geheimnisse):
    from kern import mcp
    from kern.config import data_dir
    basis = {"name": "shop", "type": "postgres", "server": "x", "user": "u", "password": "erfunden-1"}
    db.upsert({**basis, "extra": "encrypt=true;PWD=ganz-geheim-1"})
    db.upsert({**basis, "name": "offen", "extra": "encrypt=true"})
    mcp.upsert({"name": "a", "command": "npx", "args": "-y paket --api-key=arg-geheim-1 --token arg-geheim-2 https://x"})
    platte = (data_dir() / "datenbanken.json").read_text() + (data_dir() / "mcp_server.json").read_text()
    oben = json.dumps(db.public(db.load())) + json.dumps(mcp.public(mcp.load()))
    for g in ("ganz-geheim-1", "arg-geheim-1", "arg-geheim-2"):
        assert g not in platte and g not in oben
    assert '"encrypt=true"' in platte and "encrypt=true;PWD=********" in oben and '"paket"' in platte
    # Bearbeiten: Die Oberfläche schickt die verdeckten Werte zurück, gespeichert bleiben die echten
    db.upsert({**basis, "password": "", "extra": "encrypt=false;PWD=********"})
    assert next(e for e in db.load() if e["name"] == "shop")["extra"] == "encrypt=false;PWD=ganz-geheim-1"
    with pytest.raises(ValueError, match="neu eintragen"):          # anderer Server: nichts mitgeben
        db.upsert({**basis, "server": "fremd", "extra": "PWD=********"})
    mcp.upsert({"name": "a", "command": "npx", "args": "-y paket2 --api-key=******** --token ******** --mehr"})
    assert mcp.load()[0]["args"] == ["-y", "paket2", "--api-key=arg-geheim-1", "--token", "arg-geheim-2", "--mehr"]
    with pytest.raises(ValueError, match="neu eintragen"):
        mcp.upsert({"name": "neu", "command": "npx", "args": "--token ********"})


def test_altbestand_wird_beim_laden_verschluesselt(dpapi, geheimnisse):
    from kern import mcp
    from kern.config import data_dir
    d = data_dir()
    (d / "datenbanken.json").write_text(json.dumps([{"name": "s", "type": "odbc", "database": "q", "extra": "PWD=alt-geheim-1"}]))
    (d / "mcp_server.json").write_text(json.dumps([{"name": "m", "command": "npx", "args": ["--token", "alt-geheim-2"]}]))
    assert db.load()[0]["extra"] == "PWD=alt-geheim-1" and mcp.load()[0]["args"][1] == "alt-geheim-2"
    assert "alt-geheim" not in (d / "datenbanken.json").read_text() + (d / "mcp_server.json").read_text()
    assert db.load()[0]["extra"] == "PWD=alt-geheim-1" and mcp.load()[0]["args"][1] == "alt-geheim-2"


def test_gewoehnliche_argumente_bleiben_sichtbar():
    from kern import geheim
    for a in (["-y", "@modelcontextprotocol/server-filesystem", "C:\\Daten"], ["--max-tokens", "4000", "--max_tokens=5"],
              ["--port", "8080", "https://example.org/a@b"], ["encrypt=true;Encrypt=strict;ApplicationIntent=ReadOnly"]):
        assert geheim.verdecken_liste(a) == (a, [])


def test_hinweis_wenn_windows_nicht_verschluesseln_kann(dpapi, geheimnisse, monkeypatch):
    from kern.config import Settings
    from kern.server import App

    def kaputt(fn, data):
        raise OSError("geht nicht")
    assert dpapi.hinweise() == []
    s = Settings()
    monkeypatch.setattr(dpapi, "_call", kaputt)
    s.update(web_ollama_key="olk-erfunden-1234567890")
    assert "unverschlüsselt" in dpapi.hinweise()[0]
    assert any("unverschlüsselt" in n for n in App().state()["notices"])


@NUR_POSIX
def test_datenordner_nur_fuer_den_benutzer(tmp_path, monkeypatch):
    from kern import config, mcp
    monkeypatch.delenv("KERN_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".kern").mkdir(mode=0o755)
    os.chmod(tmp_path / ".kern", 0o755)
    rechte = []
    echt = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (rechte.append(stat.S_IMODE(os.stat(a).st_mode)), echt(a, b))[1])
    config.Settings().update(model="m")
    db.upsert({"name": "a", "type": "odbc", "database": "q"})
    mcp.upsert({"name": "a", "command": "npx"})
    assert stat.S_IMODE((tmp_path / ".kern").stat().st_mode) == 0o700 and rechte == [0o600] * 3
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "neu"))
    assert stat.S_IMODE(config.data_dir().stat().st_mode) == 0o700
    eigener = tmp_path / "eigener"
    eigener.mkdir()
    os.chmod(eigener, 0o755)
    monkeypatch.setenv("KERN_HOME", str(eigener))               # selbst gewählter Ordner: Rechte bleiben
    assert stat.S_IMODE(config.data_dir().stat().st_mode) == 0o755


# ------------------------------------------------------------------------------------------- Update
def _release(tmp_path, monkeypatch, version, installiert="0.27.2", summen=True, aendern=None):
    """Ein nachgebildetes Release; liefert den Programmordner mit der installierten Version."""
    from kern import unterschrift, updater
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", ())        # hier geht es um die Prüfsummen, siehe test_unterschrift.py
    dateien = {"kern/__init__.py": f'__version__ = "{version}"\n', "kern/server.py": "neu\n", "requirements.txt": "sqlglot>=25\n",
               "README.md": "neu\n"}
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for n, t in dateien.items():
            z.writestr("o-r-abc/" + n, t)
    zeilen = {n: hashlib.sha256(t.encode()).hexdigest() for n, t in dateien.items() if n != "README.md"}
    zeilen["AI-Code-Assistant-Setup.exe"] = "0" * 64
    if aendern:
        aendern(zeilen)
    gefragt = []

    def anfrage(url, token="", accept="", timeout=20):
        gefragt.append((url, accept))
        if "/releases/assets/" in url:
            return "".join(f"{h}  {n}\n" for n, h in zeilen.items()).encode()
        if "/releases/" in url:
            return json.dumps({"tag_name": "v" + version, "assets": [
                {"id": 5, "name": "AI-Code-Assistant-Setup.exe"}] + [{"id": 9, "name": "SHA256SUMS.txt"}] * summen}).encode()
        return puffer.getvalue()
    monkeypatch.setattr(updater, "_request", anfrage)
    root = tmp_path / "app"
    (root / "kern").mkdir(parents=True)
    (root / "kern" / "__init__.py").write_text(f'__version__ = "{installiert}"\n')
    (root / "kern" / "server.py").write_text("alt")
    return updater, root, gefragt


def test_update_mit_passenden_pruefsummen(tmp_path, monkeypatch):
    updater, root, gefragt = _release(tmp_path, monkeypatch, "0.28.0")
    assert updater.install("o/r", root=root)["version"] == "0.28.0" and (root / "kern/server.py").read_text() == "neu\n"
    assert any(u.endswith("/releases/assets/9") and a == "application/octet-stream" for u, a in gefragt)


@pytest.mark.parametrize("aendern", [lambda z: z.update({"kern/server.py": "1" * 64}), lambda z: z.pop("kern/server.py"),
                                     lambda z: z.update({"kern/fehlt.py": "1" * 64}), lambda z: z.clear()])
def test_update_mit_falschen_pruefsummen_wird_abgelehnt(tmp_path, monkeypatch, aendern):
    updater, root, _ = _release(tmp_path, monkeypatch, "0.28.0", aendern=aendern)
    with pytest.raises(updater.UpdateError, match="Prüfsummen"):
        updater.install("o/r", root=root)
    assert (root / "kern/server.py").read_text() == "alt"


def test_update_ohne_pruefsummen_nur_bei_alten_versionen(tmp_path, monkeypatch):
    updater, root, _ = _release(tmp_path / "a", monkeypatch, "0.27.3", summen=False)
    with pytest.raises(updater.UpdateError, match="keine Prüfsummen"):
        updater.install("o/r", root=root)
    updater, root, _ = _release(tmp_path / "b", monkeypatch, "0.27.2", installiert="0.27.1", summen=False)
    assert updater.install("o/r", root=root)["version"] == "0.27.2"


@pytest.mark.parametrize("version", ["0.1.0", "0.27.2"])
def test_update_spielt_nie_eine_aeltere_version_ein(tmp_path, monkeypatch, version):
    updater, root, _ = _release(tmp_path, monkeypatch, version)
    with pytest.raises(updater.UpdateError, match="nicht neuer"):
        updater.install("o/r", root=root)
    assert '"0.27.2"' in (root / "kern/__init__.py").read_text()


def test_schluessel_geht_nur_an_denselben_rechner(monkeypatch):
    import urllib.error
    import urllib.request
    from kern import umleitung, updater, web
    monkeypatch.setenv("no_proxy", "*")
    gesehen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            gesehen.append((self.path, self.headers.get("Authorization")))
            ziel = {"/alt": f"http://127.0.0.1:{port}/repositories/1", "/fremd": f"http://localhost:{port}/zip",
                    "/api/web_search": f"http://localhost:{port}/suche"}.get(self.path)
            self.send_response(302 if ziel else 200)
            if ziel:
                self.send_header("Location", ziel)
            self.send_header("Content-Length", "0" if ziel else "2")
            self.end_headers()
            self.wfile.write(b"" if ziel else b"{}")
        do_POST = do_GET

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    port = srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        basis = f"http://127.0.0.1:{port}"
        assert updater._request(basis + "/alt", "erfunden") == b"{}"
        assert gesehen[-1] == ("/repositories/1", "Bearer erfunden")        # umbenanntes Repository
        updater._request(basis + "/fremd", "erfunden")
        assert gesehen[-1] == ("/zip", None)
        web.search("x", ollama_key="erfunden", ollama_api=basis)
        assert gesehen[-2:] == [("/api/web_search", "Bearer erfunden"), ("/suche", None)]
    finally:
        srv.shutdown()
        srv.server_close()
    with pytest.raises(urllib.error.URLError, match="unverschlüsselt"):
        umleitung._GleicherRechner().redirect_request(urllib.request.Request("https://api.github.com/x"), None, 302, "", {},
                                                      "http://api.github.com/y")


# ------------------------------------------------------------------------------------------- Bau und Werkzeuge
def _text(p):
    return (WURZEL / p).read_text(encoding="utf-8")


ABLAEUFE = sorted(p.relative_to(WURZEL).as_posix() for p in (WURZEL / ".github").rglob("*.yml"))


@pytest.mark.parametrize("p", ABLAEUFE)
def test_ablaeufe_nutzen_feste_fassungen(p):
    text = _text(p)
    for ziel in re.findall(r"uses: (\S+)(.*)", text):
        assert ziel[0].startswith("./") or re.search(r"@[0-9a-f]{40}$", ziel[0]) and re.search(r"# v?\d+\.\d+\.\d+$", ziel[1]), ziel
    for zeile in text.splitlines():
        if "pip install" in zeile:
            assert "--require-hashes" in zeile
        if re.search(r"^\s*- ?run:|^\s*run:", zeile) or "npm i" in zeile:
            assert "${{" not in zeile
    assert "--clobber" not in text


def test_kein_ausdruck_in_mehrzeiligen_befehlen():
    for p in ABLAEUFE:
        for block in re.findall(r"^( *)run: \|\n((?:\1  .*\n|\n)+)", _text(p), re.M):
            assert "${{" not in block[1], p


def test_pakete_des_updaters_wie_im_installationsprogramm():
    from kern import updater
    sperre = _text("installer/requirements.lock")
    for name, _ in updater._requirements(_text("requirements.txt")):
        if name != "pyodbc":                                    # kein Paket für alle Plattformen, kommt nur vom Installer
            version, summe = updater.FESTE_PAKETE[name]
            block = re.search(rf"^{name}=={re.escape(version)} (?:.*\\\n)+.*", sperre, re.M)
            assert block and summe in block[0]
    assert "pyodbc==" in sperre


def test_updater_laedt_die_feste_fassung(tmp_path, monkeypatch):
    from kern import updater
    root, site = tmp_path / "app", tmp_path / "site"
    root.mkdir(), site.mkdir()
    (root / "requirements.txt").write_text("aica-fest>=1\n")
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("aica_fest/__init__.py", "")
    rad, urls = puffer.getvalue(), []

    def holen(url):
        urls.append(url)
        return rad if url == "rad" else json.dumps({"info": {"version": "1.5"}, "urls": [
            {"packagetype": "bdist_wheel", "filename": "aica_fest-1.5-py3-none-any.whl", "url": "rad",
             "digests": {"sha256": hashlib.sha256(rad).hexdigest()}}]}).encode()
    monkeypatch.setitem(updater.FESTE_PAKETE, "aica-fest", ("1.5", "0" * 64))
    assert "Prüfsumme" in updater.ensure_packages(root, site, holen)["failed"]["aica-fest"]
    monkeypatch.setitem(updater.FESTE_PAKETE, "aica-fest", ("1.5", hashlib.sha256(rad).hexdigest()))
    assert updater.ensure_packages(root, site, holen)["installed"] == ["aica-fest 1.5"] and urls[0].endswith("/aica-fest/1.5/json")


@pytest.mark.skipif(not shutil.which("git"), reason="git fehlt")
def test_pruefsummen_passen_zu_dem_was_der_updater_ersetzt(tmp_path):
    from kern import updater
    (tmp_path / "Setup.exe").write_bytes(b"programm")
    if subprocess.run(["git", "rev-parse", "HEAD"], cwd=WURZEL, capture_output=True).returncode:
        pytest.skip("kein Git-Ordner")
    r = subprocess.run([sys.executable, ".github/scripts/pruefsummen.py", str(tmp_path / "Setup.exe")], cwd=WURZEL,
                       capture_output=True, text=True, encoding="utf-8", check=True)
    summen = dict(reversed(z.split("  ", 1)) for z in r.stdout.splitlines())
    assert summen["Setup.exe"] == hashlib.sha256(b"programm").hexdigest()
    assert {"kern/__init__.py", "kern/server.py", "requirements.txt"} <= set(summen)
    assert all(n == "Setup.exe" or updater._wird_aktualisiert(n) for n in summen) and "tests/conftest.py" not in summen


def test_deinstallation_loescht_nur_das_programm():
    text = _text("installer/setup.iss")
    assert not re.search(r'filesandordirs; Name: "\{app\}"', text) and "function PrepareToInstall" in text


def test_dotnet_nur_mit_pruefsumme_des_herstellers():
    from kern import werkzeuge
    index = {"releases-index": [
        {"channel-version": "9.0", "release-type": "sts", "support-phase": "active", "releases.json": "9"},
        {"channel-version": "8.0", "release-type": "lts", "support-phase": "active", "releases.json": "8"},
        {"channel-version": "10.0", "release-type": "lts", "support-phase": "active", "releases.json": "10"},
        {"channel-version": "12.0", "release-type": "lts", "support-phase": "preview", "releases.json": "12"}]}
    assert werkzeuge.dotnet_channel(index) == "10"
    datei = {"rid": "win-x64", "url": "https://x/sdk.zip", "hash": "ab" * 64}
    rel = {"latest-sdk": "10.0.2", "releases": [{"sdk": {"version": "10.0.2", "files": [{**datei, "url": "https://x/sdk.exe"}, datei]}}]}
    ver, url, sha = werkzeuge.dotnet_source(rel, "win-x64")
    assert (ver, url) == ("10.0.2", "https://x/sdk.zip") and len(sha) == 88
    del datei["hash"]
    with pytest.raises(werkzeuge.ToolError):
        werkzeuge.dotnet_source(rel, "win-x64")


def test_open_abap_core_nur_mit_pruefsumme(tmp_path, monkeypatch):
    from kern.plugins.sap import abapunit
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("open-abap-core-1/src/a.abap", "x")
    monkeypatch.setattr(abapunit, "_node", lambda: "node")
    monkeypatch.setattr(abapunit, "_npm", lambda: "npm")
    monkeypatch.setattr(abapunit, "_cli", lambda t: tmp_path)
    monkeypatch.setattr(abapunit.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(abapunit.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(puffer.getvalue()))
    ok, text = abapunit.install(tmp_path / "w", log=lambda m: None)
    assert not ok and "Prüfsumme" in text and not (tmp_path / "w" / "open-abap-core").exists()
    monkeypatch.setattr(abapunit, "OAC_SHA256", abapunit._inhalt_sha256(puffer.getvalue()))
    assert abapunit.install(tmp_path / "w", log=lambda m: None)[0] and (tmp_path / "w/open-abap-core/src/a.abap").exists()


@pytest.mark.parametrize("sql", ["SELECT (ARRAY['/x'])[1].pg_read_file", "SELECT x.pg_read_file FROM unnest(ARRAY['/x']) x",
                                 "SELECT (ARRAY['a'])[1] . \"dblink_exec\""])
def test_postgres_functions_after_a_dot_are_refused(sql):
    from kern import nurlesen
    with pytest.raises(nurlesen.DbError):
        nurlesen.pruefen(sql, "postgres")


def test_spatial_sqlite_tables_can_be_read(tmp_path):
    import sqlite3
    from kern import nurlesen
    f = tmp_path / "geo.db"
    c = sqlite3.connect(f)
    try:
        c.execute("CREATE VIRTUAL TABLE r USING rtree(id, x0, x1)")
    except sqlite3.OperationalError:
        pytest.skip("SQLite ohne R*Tree")
    c.execute("INSERT INTO r VALUES (1, 0.5, 2)")
    c.commit(), c.close()
    c = sqlite3.connect(f.as_uri() + "?mode=ro", uri=True)
    cur = c.cursor()
    nurlesen.ausfuehren(c, cur, "sqlite", nurlesen.pruefen("select id from r where x0 < 1", "sqlite"), 5)
    assert cur.fetchall() == [(1,)]
    with pytest.raises(sqlite3.Error):
        c.execute("DELETE FROM r_node")
    c.close()
