"""Nur lesende Abfragen an die eigene Datenbank: prüfen und so ausführen, dass möglichst der Server selbst nur liest.

Grundsatz: Nicht der Text des Modells geht an den Server, sondern der hier neu zusammengesetzte – Kommentare sind
durch Leerzeichen ersetzt, und alles, was sich nicht eindeutig zerlegen lässt, wird mit einer Erklärung abgelehnt.

Was der Server zusätzlich erzwingt, hängt von der Art ab:
- PostgreSQL: Nur-Lesen-Transaktion, und die Abfrage läuft über einen Zeiger (Cursor), der genau eine lesende
  Anweisung annimmt. MySQL/MariaDB: Nur-Lesen-Transaktion, der Treiber nimmt nur eine Anweisung. SAP HANA:
  Nur-Lesen-Transaktion. SQLite: Datei nur lesend offen, dazu eine Liste erlaubter Vorgänge.
- SQL Server und unbekannte Datenquellen: nichts. Dort schützt nur diese Prüfung – und ein Benutzer, der nur lesen darf.
Funktionen mit Nebenwirkung hält kein Server verlässlich auf, dafür gibt es eine Sperrliste. Eigene Funktionen des
Nutzers kennt sie nicht.
"""
from __future__ import annotations

import re
import unicodedata

MAX_SQL = 20000             # länger lässt sich auf der Rückfragekarte nicht mehr überblicken


class DbError(Exception):
    pass


_WS = " \t\n\r\f"
_VERBOTEN = set("insert update delete merge drop create alter truncate exec execute call grant revoke into rename "
                "upsert commit rollback".split())
# nur SQL Server und unbekannte Server: Dort könnte die nächste Anweisung ohne Semikolon anfangen
_VERBOTEN_TSQL = set("begin declare kill shutdown backup restore dbcc waitfor reconfigure deny bulk revert set writetext "
                     "updatetext save receive conversation checkpoint setuser use load dump readtext print raiserror "
                     "throw open close deallocate".split())
_FUNKTIONEN = re.compile(
    # SQL Server (auch Funktionen, die Netzpfade öffnen)
    r"xp_\w+|sp_\w+|openrowset|openquery|opendatasource|fn_trace_\w+|fn_xe_\w*read_file|fn_get_audit_file\w*|"
    r"fn_dump_dblog\w*|dm_os_file_exists|dm_os_enumerate_\w+|"
    # PostgreSQL
    r"pg_read_\w+|pg_ls_\w+|pg_stat_file|pg_logdir_ls|pg_file_\w+|pg_(?:terminate|cancel)_backend|pg_sleep\w*|"
    r"pg_reload_conf|pg_rotate_logfile\w*|pg_(?:try_)?advisory\w*|pg_stat_reset\w*|pg_stat_statements_reset|"
    r"pg_switch_\w+|pg_create_\w+|pg_drop_\w+|pg_copy_\w+|pg_replication_\w+|pg_logical_\w+|pg_promote|"
    r"pg_wal_replay_\w+|pg_(?:backup_)?(?:start|stop)(?:_backup)?|pg_notify|pg_export_snapshot|pg_log_\w+|"
    r"pg_import_\w+|lo_\w+|lowrite|dblink\w*|setval|nextval|set_config|(?:query|cursor)_to_xml\w*|ts_stat|"
    # … und solche, die einen Text als SQL ausführen
    r"crosstab\w*|xpath_table|ts_rewrite|"
    # MySQL/MariaDB
    r"load_file|sleep|benchmark|get_lock|release_\w*lock\w*|sys_exec|sys_eval|master_pos_wait|wait_for_\w+|"
    # SQLite
    r"load_extension|writefile|edit|fts3_tokenizer", re.IGNORECASE)
# Excel und Access: Namen in […] nur, wenn sie zu Tabellen, Bereichen und Spalten gehören können. In Klammern (und hinter IN)
# ließen sich sonst andere Dateien, Netzpfade und fremde Datenbanken öffnen: [Excel 8.0;Database=…], [C:/x.csv]
_KLAMMER = re.compile(r"\[[\w .$#()\-&%+,'?!]*(?:\$[A-Za-z]{0,3}[0-9]{0,7}:[A-Za-z]{0,3}[0-9]{0,7})?'?\]")
_ACCESS_FUNKTIONEN = re.compile(r"shell|environ|curdir|dir|eval|createobject|getobject|filecopy|mkdir|loadpicture|"
                                r"d(?:lookup|count|sum|avg|min|max|first|last)", re.IGNORECASE)
_ANFANG = {"mysql": {"show", "describe", "desc", "explain"}, "postgres": {"show", "explain"}, "sqlite": {"explain"}}
_ZAHL = re.compile(r"0[xX][0-9a-fA-F]*|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
# Woraus ein Name besteht. Bei PostgreSQL ist @ ein Rechenzeichen: „@e'…'“ ist dort ein E-Text und kein Name „@e“.
_NAME = {"mssql": re.compile(r"[^\W\d][\w$@#]*|[@#][\w$@#]*"), "hana": re.compile(r"[^\W\d][\w$#]*|#[\w$#]*"),
         "mysql": re.compile(r"[^\W\d][\w$]*|@[\w$@]*"), "sqlite": re.compile(r"[^\W\d][\w$]*")}
_NAME_SONST = re.compile(r"[^\W\d][\w$]*")
_ZIFFERN = "0123456789"
_NUR_LESEN = "the connection is read-only: only one SELECT (or WITH … SELECT) is allowed"


def _zerlegen(sql: str, typ: str) -> list[tuple[str, str]]:
    """Stücke (Art, Text): name, zahl, text, qname (Name in Anführungszeichen), z (Zeichen), ws, rest (leer)."""
    t: list[tuple[str, str]] = []
    access, typ = typ == "access", "odbc" if typ == "access" else typ
    i, n = 0, len(sql)
    name = _NAME.get(typ, _NAME_SONST)
    if "\0" in sql:
        raise DbError("invalid character in the statement")
    while i < n:
        c, two = sql[i], sql[i:i + 2]
        if access and c == '"':
            raise DbError("use single quotes for text and [name] for names in this data source")
        if access and c == "[":
            m = _KLAMMER.match(sql, i)
            if not m:
                raise DbError("in [...] only the name of a sheet, range, table or column of this data source is allowed")
            t.append(("qname", m.group()))
            i = m.end()
            continue
        if two == "/*":
            e = sql.find("*/", i + 2)
            body = sql[i + 2:e]
            if e >= 0 and body[:1] == "+":
                raise DbError("optimizer hints in comments are not supported here; send the query without them")
            if e < 0 or "/*" in body or body[:1] in ("!", "M") and typ in ("mysql", "odbc"):
                raise DbError("this comment is not allowed here; send the query without comments")
            t.append(("ws", " "))
            i = e + 2
        elif two == "--" and typ == "mysql" and i + 2 < n and sql[i + 2] not in _WS:
            t += [("z", "-"), ("ws", " ")]      # bei MySQL kein Kommentar, sondern zweimal Minus
            i += 1
        elif two == "--" and typ == "odbc" and i + 2 < n and sql[i + 2] not in _WS:
            raise DbError("put a space after -- (or between two minus signs)")
        elif two == "--" or c == "#" and typ == "mysql":
            while i < n and sql[i] not in "\r\n":   # die Datenbanken sind sich über \r nicht einig
                i += 1
            t.append(("ws", " "))
        elif c in "'\"" or c == "`" and typ in ("mysql", "sqlite") or c == "[" and typ in ("mssql", "sqlite"):
            i = _text(sql, i, typ, t)
        elif c in _ZIFFERN or c == "." and sql[i + 1:i + 2] in tuple(_ZIFFERN) and (not t or t[-1][0] in ("ws", "z")):
            m = _ZAHL.match(sql, i)
            t.append(("zahl", m.group()))
            i = m.end()
            if i < n and (name.match(sql, i) or sql[i] == "$"):
                if typ in ("mysql", "sqlite") and m.group()[:2].lower() != "0x" and sql[i] not in "eE":
                    t.append(("rest", ""))      # Name, der mit Ziffern beginnt (2026_x): Rest als Wort weiter prüfen
                else:
                    raise DbError("put a space after the number (or quotes around the name)")
        elif m := name.match(sql, i):
            t.append(("name", m.group()))
            i = m.end()
        elif typ == "odbc" and c in "#`[]":
            raise DbError(f"'{c}' is not allowed for this data source; use standard SQL")
        elif c in "{}":
            raise DbError("{…} is not allowed here; use plain SQL, e.g. a quoted date")
        elif c == "$" and typ in ("postgres", "odbc"):
            raise DbError("dollar-quoted text is not allowed here; use normal quotes")
        elif c in _WS:
            t.append(("ws", "\n" if c in "\r\n" else " "))
            i += 1
        elif not " " < c < "\x7f" or c == "\\":
            raise DbError(f"invalid character {c!r} in the statement; put unusual names in quotes")
        else:
            t.append(("z", c))
            i += 1
    return t


def _text(sql: str, i: int, typ: str, t: list[tuple[str, str]]) -> int:
    """Text oder Name in Anführungszeichen ab `i` anhängen; liefert die Stelle dahinter."""
    c, n = sql[i], len(sql)
    zu = "]" if c == "[" else c
    vor = t[-1] if t else ("", "")
    escape = c == "'" and (typ == "mysql" or typ == "postgres" and vor[0] == "name" and vor[1].lower() == "e")
    if typ == "postgres" and c == '"' and vor[1] == "&" and len(t) > 1 and t[-2][1].lower() == "u":
        raise DbError('U&"…" is not allowed here; write the name directly')
    j = i + 1
    while True:
        if j >= n:
            raise DbError("unclosed quote in the statement")
        if sql[j] == "\\" and escape:
            j += 2
            continue
        if sql[j] == "\\" and (typ == "odbc" or typ == "mysql" and c == '"'):
            raise DbError("a backslash is not allowed here" + (" in \"…\"; use single quotes" if c == '"' else
                                                               " in text; use CHAR(92) or a pattern without it"))
        if sql[j] == zu:
            if sql[j + 1:j + 2] == zu and not (c == "[" and typ == "sqlite"):
                j += 2
                continue
            break
        j += 1
    if c == "'":
        davor = next((x for x in reversed(t) if x[0] != "ws"), None)
        if typ == "postgres" and davor and davor[0] == "text":
            raise DbError("adjacent text literals are not allowed here; join them with ||")
        t.append(("text", sql[i:j + 1]))
    else:
        t.append(("qname", sql[i:j + 1]))
    return j + 1


def _nein(was: str, spalte: bool = False) -> DbError:
    return DbError(f"{_NUR_LESEN}, but found '{was}'" + (". If it is a column name, put it in quotes" if spalte else ""))


def pruefen(sql: str, typ: str) -> str:
    """Liefert den Text, der wirklich an den Server geht (ohne Kommentare und Semikolon am Ende), oder wirft DbError
    mit einer Erklärung fürs Modell."""
    sql = str(sql or "").strip()
    if len(sql) > MAX_SQL:
        raise DbError(f"the statement is too long ({len(sql)} characters, at most {MAX_SQL}); send a shorter one")
    t = _zerlegen(sql, typ)
    access, typ = typ == "access", "odbc" if typ == "access" else typ
    while t and (t[-1][0] == "ws" or t[-1][1] == ";"):
        t.pop()
    if ("z", ";") in t:
        raise DbError("only one statement per call")
    w = [x for x in t if x[0] not in ("ws", "rest")]
    k = 0
    while k < len(w) and w[k][1] == "(":
        k += 1
    erstes = w[k][1].lower() if k < len(w) and w[k][0] == "name" else ""
    if erstes not in {"select", "with"} | _ANFANG.get(typ, set()):
        raise DbError(_NUR_LESEN + ". Put changing statements into a .sql file for the user to run")
    verboten = _VERBOTEN | _VERBOTEN_TSQL if typ in ("mssql", "odbc") else _VERBOTEN
    for k, (art, x) in enumerate(w):
        vor = w[k - 1][1].lower() if k else ""
        nach = w[k + 1][1].lower() if k + 1 < len(w) else ""
        if access and (art == "text" and vor == "in" or vor == "(" and _ACCESS_FUNKTIONEN.fullmatch(w[k - 2][1].strip("[]"))):
            raise DbError(f"{_NUR_LESEN} on the tables of this data source itself")
        if art == "name":
            wort = unicodedata.normalize("NFKC", x).lower()
            wort = re.split(r"[@#]", wort)[0] or wort
            if wort in verboten and not (wort == "merge" and nach == "join" and typ in ("mssql", "odbc")) \
                    and not (wort == "create" and erstes == "show"):
                raise _nein(x.upper(), True)
            if wort == "next" and nach == "value" or wort == "trigger" and vor in ("enable", "disable"):
                raise _nein(f"{x} {nach}" if wort == "next" else f"{vor} {x}")
            if wort == "lock" and nach == "in" or wort == "for" and nach == "share":
                raise _nein(f"{x} {nach}")
        if art in ("name", "qname"):
            klar = x if art == "name" else x[1:-1].replace(x[-1] * 2, x[-1])
            klar = unicodedata.normalize("NFKC", klar).strip()
            # PostgreSQL ruft Funktionen auch in der Form wert.funktion auf: (…).f, (…)[1].f, alias.f
            punkt = typ == "postgres" and vor == "."
            if _FUNKTIONEN.fullmatch(klar) and (nach == "(" or punkt) or klar.lower() == "nextval" and vor == ".":
                raise _nein(klar)
    return "".join(x for _, x in t)


# ------------------------------------------------------------------------------------------- Ausführen
def vorbereiten(cur, typ: str) -> None:
    """Gleich nach dem Verbinden: was der Server an Schutz bietet, einschalten."""
    if typ == "mysql":
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        # sonst wäre der Rückstrich in Texten kein Sonderzeichen, die Prüfung rechnet aber damit
        cur.execute("SET SESSION sql_mode=REPLACE(@@sql_mode,'NO_BACKSLASH_ESCAPES','')")
        cur.connection.commit()                 # gilt ab der nächsten Transaktion
    elif typ in ("postgres", "hana"):
        cur.execute("SET TRANSACTION READ ONLY")
        if typ == "postgres":
            cur.execute("SET LOCAL standard_conforming_strings = on")


_SQLITE_PRAGMA = {"table_info", "table_xinfo", "table_list", "index_list", "index_info", "index_xinfo", "foreign_key_list",
                  "data_version"}


_RTREE = re.compile(r"_(?:node|rowid|parent)\Z")


def _sqlite_erlaubt(vorgang, a, b, *_):
    import sqlite3
    ok = vorgang in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE) or \
        vorgang == sqlite3.SQLITE_FUNCTION and not _FUNKTIONEN.fullmatch(b or "") or \
        vorgang == sqlite3.SQLITE_PRAGMA and a in _SQLITE_PRAGMA or \
        vorgang in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE) and _RTREE.search(a or "")
    # _RTREE: SQLite bereitet beim Öffnen räumlicher Tabellen (GeoPackage) selbst Änderungen an deren Hilfstabellen vor.
    # Eigene Änderungen lehnt pruefen ab, und die Verbindung ist nur zum Lesen geöffnet.
    return sqlite3.SQLITE_OK if ok else sqlite3.SQLITE_DENY


def ausfuehren(conn, cur, typ: str, sql: str, zeilen: int) -> None:
    """Eine geprüfte Abfrage starten; danach stehen höchstens `zeilen` Zeilen bereit (bei PostgreSQL)."""
    if typ == "postgres":
        # OPEN … FOR EXECUTE nimmt nur eine einzige lesende Anweisung an. Der Text geht hexadezimal hinein, so können
        # weder Treiber noch Server ihn anders zerlegen, als er hier geprüft wurde.
        try:
            cur.execute("DO $aica$ DECLARE c refcursor := 'aica'; BEGIN OPEN c FOR EXECUTE pg_catalog.convert_from("
                        f"pg_catalog.decode('{sql.encode('utf-8').hex()}', 'hex'), 'UTF8'); END $aica$")
        except Exception as x:
            if re.search(r'"plpgsql"|at or near "DO"', str(x)):
                raise DbError("this server does not support the protected way AI Code Assistant reads data "
                              "(PostgreSQL with PL/pgSQL is required)") from x
            raise
        cur.execute(f"FETCH FORWARD {int(zeilen)} FROM aica")
        return
    if typ == "sqlite":
        conn.set_authorizer(_sqlite_erlaubt)
    cur.execute(sql)
