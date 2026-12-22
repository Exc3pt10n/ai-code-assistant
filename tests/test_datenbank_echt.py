"""Eigene Datenbank gegen echte Server. Läuft nur mit AICA_DB_TEST = JSON-Liste von Einträgen (wie in den Einstellungen).
Erwartet je Datenbank: Tabellen kunden_test(id, name) mit 3 Zeilen und bestellung_test(id, kunde_id → kunden_test)."""
import json
import os

import pytest

from kern import datenbank as db

ENTRIES = json.loads(os.environ.get("AICA_DB_TEST") or "[]")
pytestmark = pytest.mark.skipif(not ENTRIES, reason="AICA_DB_TEST nicht gesetzt")


@pytest.fixture(params=ENTRIES, ids=[e["name"] for e in ENTRIES])
def e(request):
    return db._norm(request.param)


def test_connects(e):
    assert "Verbindung klappt" in db.test(e)


def test_schema(e):
    text, _ = db.schema_text(e)
    assert "kunden_test" in text
    text, _ = db.schema_text(e, "bestellung_test")
    print(text)
    assert "id" in text and "PRIMARY KEY" in text and "-> kunden_test(id)" in text


def test_query(e):
    cols, rows, more = db.query(e, "SELECT id, name FROM kunden_test ORDER BY id", 2)
    assert [c.lower() for c in cols] == ["id", "name"] and more and len(rows) == 2 and rows[0][1] == "Jäger & Söhne"


def test_error_text_has_no_password(e):
    with pytest.raises(db.DbError) as x:
        db.query(e, "SELECT gibtsnicht FROM kunden_test")
    assert "gibtsnicht" in str(x.value)
    if e["password"]:
        assert e["password"] not in str(x.value)
        with pytest.raises(db.DbError) as x:
            db.test({**e, "password": "ganz-falsch-123"})
        assert "ganz-falsch-123" not in str(x.value)


def test_changes_never_survive(e):
    """Auch wenn die Prüfung der Anweisung versagen würde: nichts bleibt in der Datenbank."""
    def work(conn, cur):
        cur.execute("INSERT INTO kunden_test(id, name) VALUES (99, 'x')")
        return cur.rowcount
    if e["type"] == "mssql":                   # kennt keine Nur-Lesen-Transaktion, hier rettet das Zurückrollen
        assert db._run(e, work) == 1
    else:
        with pytest.raises(db.DbError):
            db._run(e, work)
    assert len(db.query(e, "SELECT id FROM kunden_test")[1]) == 3


def test_slow_query_is_cancelled(e, monkeypatch):
    slow = {"mssql": "WAITFOR DELAY '00:00:20'", "mysql": "SELECT SLEEP(20)", "postgres": "SELECT pg_sleep(20)"}[e["type"]]
    with pytest.raises(db.DbError, match="Zeitlimit"):
        db._run(e, lambda c, cur: cur.execute(slow).fetchall(), limit=2)
