"""Eigene Datenbanken anbinden (Sprint 18, F2): Tabellen ansehen und Abfragen ausführen – nur lesend.

SQL Server, MySQL/MariaDB, PostgreSQL und SAP HANA über ODBC (pyodbc; den ODBC-Treiber der Datenbank installiert der
Nutzer), SQLite-Dateien direkt. Zugangsdaten liegen im Datenordner, das Passwort unter Windows verschlüsselt.

Drei Schichten gegen Änderungen an den Daten:
1. `check_read_only`: genau eine Anweisung, die mit SELECT/WITH (bzw. SHOW/DESCRIBE/EXPLAIN) beginnt und kein
   änderndes Schlüsselwort enthält.
2. Nur-Lesen-Transaktion der Datenbank (PostgreSQL, MySQL, HANA; SQLite-Datei nur lesend geöffnet). SQL Server
   kennt so etwas nicht.
3. Nach jeder Abfrage wird zurückgerollt, nie bestätigt; jede Abfrage bekommt eine eigene Verbindung.
Am sichersten bleibt ein Datenbank-Benutzer, der nur lesen darf – das empfiehlt auch die Oberfläche.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import geheim
from .config import data_dir, ersetzen

LOGIN_TIMEOUT = 10
QUERY_TIMEOUT = 30
MAX_ROWS = 200
MAX_CELL = 200
MAX_TEXT = 12000            # Zeichen, die vom Ergebnis ans Modell gehen
MAX_TABLES = 150

TYPES: dict[str, dict] = {
    "mssql": {"label": "SQL Server", "dialect": "T-SQL", "port": 1433,
              "drivers": [r"^ODBC Driver \d+ for SQL Server$", r"^SQL Server Native Client", r"^SQL Server$", r"^FreeTDS$"],
              "install": "winget install Microsoft.msodbcsql.18"},
    "mysql": {"label": "MySQL / MariaDB", "dialect": "MySQL", "port": 3306,
              "drivers": [r"^MySQL ODBC .*Unicode", r"^MariaDB"],
              "install": "https://dev.mysql.com/downloads/connector/odbc/"},
    "postgres": {"label": "PostgreSQL", "dialect": "PostgreSQL", "port": 5432,
                 "drivers": [r"^PostgreSQL Unicode", r"^PostgreSQL"],
                 "install": "https://www.postgresql.org/ftp/odbc/releases/"},
    "hana": {"label": "SAP HANA", "dialect": "SAP HANA SQL", "port": 30015, "drivers": [r"^HDBODBC$", r"^HDBODBC"],
             "install": "https://tools.hana.ondemand.com/#hanatools (SAP HANA Client)"},
    "sqlite": {"label": "SQLite-Datei", "dialect": "SQLite", "port": 0, "drivers": [], "install": ""},
    "odbc": {"label": "Andere (ODBC-Datenquelle)", "dialect": "SQL", "port": 0, "drivers": [], "install": ""},
}
FIELDS = ("name", "type", "server", "port", "database", "user", "windows_login", "trust_cert", "extra", "enabled")


class DbError(Exception):
    pass


# ------------------------------------------------------------------------------------------- Einstellungen
def _file() -> Path:
    return data_dir() / "datenbanken.json"


def clean_name(name) -> str:
    n = re.sub(r"[^\w.-]", "_", str(name or "").strip())[:40].strip("_")
    return n or "datenbank"


def _norm(e: dict) -> dict:
    typ = str(e.get("type") or "")
    if typ not in TYPES:
        raise ValueError("Bitte die Art der Datenbank wählen.")
    try:
        port = int(e.get("port") or 0)
    except (TypeError, ValueError):
        raise ValueError("Der Port muss eine Zahl sein.") from None
    if not 0 <= port <= 65535:
        raise ValueError("Der Port muss zwischen 1 und 65535 liegen.")
    out = {"name": clean_name(e.get("name")), "type": typ, "port": port, "password": str(e.get("password") or "")}
    for k in ("server", "database", "user", "extra"):
        out[k] = str(e.get(k) or "").strip()
    out["windows_login"] = typ == "mssql" and bool(e.get("windows_login"))
    out["trust_cert"] = typ == "mssql" and bool(e.get("trust_cert"))
    out["enabled"] = e.get("enabled", True) is not False
    return out


def load() -> list[dict]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for e in d if isinstance(d, list) else []:
        try:
            e = _norm(e)
        except (ValueError, AttributeError):
            continue
        e["password"], e["password_ok"] = geheim.unprotect(e["password"])
        out.append(e)
    return out


def save(entries: list[dict]) -> None:
    rows = [{**{k: e[k] for k in FIELDS}, "password": geheim.protect(e["password"])} for e in entries]
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".neu")
    tmp.touch(mode=0o600)
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    ersetzen(tmp, f)


def public(entries: list[dict]) -> list[dict]:
    """Für die Oberfläche: nie das Passwort, nur ob eins gespeichert ist."""
    return [{**{k: e[k] for k in FIELDS}, "label": TYPES[e["type"]]["label"], "has_password": bool(e["password"]),
             "password_ok": e.get("password_ok", True)} for e in entries]


def prepare(entry: dict) -> dict:
    """Eingabe aus der Oberfläche prüfen. Leeres Passwort = gespeichertes behalten – aber nur für denselben Server
    und Benutzer, sonst ginge es an einen anderen Rechner."""
    new = _norm(entry)
    if new["type"] in ("sqlite", "odbc"):
        if not new["database"]:
            raise ValueError("Bitte die Datei angeben." if new["type"] == "sqlite" else "Bitte den Namen der Datenquelle (DSN) angeben.")
    elif not new["server"]:
        raise ValueError("Bitte den Server angeben, z. B. localhost.")
    old = next((e for e in load() if e["name"] == clean_name(entry.get("old_name") or new["name"])), None)
    same = old and all(old[k] == new[k] for k in ("type", "server", "port", "user"))
    if not new["password"] and same:
        new["password"] = old["password"]
    return new


def upsert(entry: dict) -> dict:
    new = prepare(entry)
    old_name = clean_name(entry.get("old_name") or new["name"])
    entries = load()
    if old_name != new["name"] and any(e["name"] == new["name"] for e in entries):
        raise ValueError(f"Es gibt schon eine Datenbank mit dem Namen „{new['name']}“.")
    save([e for e in entries if e["name"] not in (old_name, new["name"])] + [new])
    return new


def set_enabled(name: str, on: bool) -> None:
    entries = load()
    for e in entries:
        if e["name"] == name:
            e["enabled"] = bool(on)
    save(entries)


def remove(name: str) -> None:
    save([e for e in load() if e["name"] != name])


def enabled() -> list[dict]:
    return [e for e in load() if e["enabled"]]


def find(name: str = "") -> dict:
    have = enabled()
    if not have:
        raise DbError("no database is connected (the user can add one in the settings under Erweiterungen)")
    hit = next((e for e in have if e["name"].lower() == str(name or "").strip().lower()), None)
    if hit:
        return hit
    if not name and len(have) == 1:
        return have[0]
    raise DbError(f"unknown database '{name}'. Available: " + ", ".join(e["name"] for e in have))


# ------------------------------------------------------------------------------------------- Nur lesen
_WORDS = ("insert update delete merge drop create alter truncate exec execute call grant revoke into rename "
          "upsert commit rollback").split()
_WORDS_TSQL = ("begin declare kill shutdown backup restore dbcc waitfor reconfigure deny bulk revert set "
               "writetext updatetext save").split()
_FUNCS = re.compile(
    r"(?<![\w@#$])(?:xp_\w+|sp_\w+|openrowset|openquery|opendatasource|pg_read_\w+|pg_ls_\w+|pg_terminate_backend|"
    r"pg_cancel_backend|pg_sleep\w*|pg_reload_conf|pg_advisory\w*|lo_\w+|dblink\w*|setval|nextval|set_config|"
    r"query_to_xml\w*|load_file|sleep|benchmark|get_lock|load_extension|writefile)\s*\(|\.\s*nextval\b|"
    r"\bnext\s+value\s+for\b|\b(?:enable|disable)\s+trigger\b", re.IGNORECASE)


def strip_sql(sql: str, typ: str) -> str:
    """Kommentare, Texte und Namen in Anführungszeichen durch Leerraum/Platzhalter ersetzen. Alles, was sich nicht
    eindeutig zerlegen lässt, ist ein Fehler – sonst ließe sich darin etwas verstecken."""
    out, i, n = [], 0, len(sql)
    if "\0" in sql:
        raise DbError("invalid character in the statement")
    while i < n:
        c, two = sql[i], sql[i:i + 2]
        if two == "/*":
            e = sql.find("*/", i + 2)
            body = sql[i + 2:e]
            if e < 0 or "/*" in body or body[:1] in ("!", "M") and typ in ("mysql", "odbc"):
                raise DbError("this comment is not allowed here; send the query without comments")
            out.append(" ")
            i = e + 2
        elif two == "--" and (typ != "mysql" or i + 2 >= n or sql[i + 2].isspace()) or (c == "#" and typ == "mysql"):
            e = sql.find("\n", i)
            i = n if e < 0 else e
        elif c in "'\"`" or (c == "[" and typ in ("mssql", "sqlite")):
            close = "]" if c == "[" else c
            escapes = c != "`" and (typ in ("mysql", "odbc")
                                    or typ == "postgres" and re.search(r"(?<![\w$])[eE]$", sql[max(0, i - 2):i]))
            j = i + 1
            while True:
                if j >= n:
                    raise DbError("unclosed quote in the statement")
                if escapes and sql[j] == "\\":
                    j += 2
                elif sql[j] == close:
                    if sql[j + 1:j + 2] == close:
                        j += 2
                    else:
                        break
                else:
                    j += 1
            out.append(" '' " if c == "'" else " _q_ ")
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def check_read_only(sql: str, typ: str) -> str:
    """Gibt die Abfrage (ohne Semikolon am Ende) zurück oder wirft DbError mit einer Erklärung fürs Modell."""
    sql = str(sql or "").strip()
    bare = strip_sql(sql, typ)
    if typ == "postgres" and re.search(r"\$\w*\$", bare):
        raise DbError("dollar-quoted text is not allowed here; use normal quotes")
    if ";" in bare.rstrip().rstrip(";"):
        raise DbError("only one statement per call")
    first = re.match(r"[\s(]*([a-z]+)", bare, re.IGNORECASE)
    starts = {"select", "with"} | ({"show", "describe", "desc", "explain"} if typ == "mysql" else
                                   {"show", "explain"} if typ == "postgres" else {"explain"} if typ == "sqlite" else set())
    readonly = "the connection is read-only: only one SELECT (or WITH … SELECT) is allowed"
    if not first or first.group(1).lower() not in starts:
        raise DbError(readonly + ". Put changing statements into a .sql file for the user to run")
    words = set(re.findall(r"(?<![\w@#$])[a-z_]+(?![\w$])", bare.lower()))
    bad = [w for w in _WORDS + (_WORDS_TSQL if typ in ("mssql", "odbc") else []) if w in words]
    m = _FUNCS.search(bare)
    if bad or m:
        raise DbError(f"{readonly}, but found '{bad[0].upper() if bad else m.group(0).strip()}'"
                      + (". If it is a column name, put it in quotes" if bad else ""))
    # Kommentar am Ende könnte das Semikolon verdecken – dann stört es auch nicht
    return re.sub(r"[;\s]+$", "", sql)


# ------------------------------------------------------------------------------------------- Verbindung
def _pyodbc():
    try:
        import pyodbc
    except ImportError as e:
        raise DbError(f"Der ODBC-Baustein (pyodbc) fehlt oder startet nicht: {e}") from e
    pyodbc.pooling = False                  # keine Reste (Transaktion, Einstellungen) von der vorigen Abfrage
    return pyodbc


def drivers() -> list[str]:
    try:
        return list(_pyodbc().drivers())
    except DbError:
        return []


def pick_driver(typ: str, have: list[str]) -> str | None:
    for rx in TYPES[typ]["drivers"]:
        hits = [d for d in have if re.search(rx, d)]
        if hits:                            # neueste Fassung zuerst („ODBC Driver 18“ vor „17“, 64 bit vor 32 bit)
            return max(hits, key=lambda d: ([int(x) for x in re.findall(r"\d+", d)], d))
    return None


def _val(v) -> str:
    v = str(v)
    return "{" + v.replace("}", "}}") + "}" if re.search(r"[;{}\[\](),?*=!@\s]", v) else v


def connection_string(e: dict, have: list[str]) -> str:
    typ = e["type"]
    parts: list[tuple[str, object]] = []
    if typ == "odbc":
        parts.append(("DSN", e["database"]))
    else:
        drv = pick_driver(typ, have)
        if not drv:
            t = TYPES[typ]
            raise DbError(f"Der ODBC-Treiber für {t['label']} ist nicht installiert. Installieren: {t['install']}")
        parts.append(("DRIVER", "{" + drv + "}"))
        port = e["port"] or TYPES[typ]["port"]
        if typ == "mssql":                  # „RECHNER\\INSTANZ“ und (localdb)\\… haben keinen festen Port
            named = "\\" in e["server"] or "," in e["server"]
            parts.append(("SERVER", e["server"] if named and not e["port"] else f"{e['server']},{port}"))
        elif typ == "hana":
            parts.append(("SERVERNODE", e["server"] if ":" in e["server"] else f"{e['server']}:{port}"))
        else:
            parts += [("SERVER", e["server"]), ("PORT", port)]
        if e["database"]:
            parts.append(("DATABASENAME" if typ == "hana" else "DATABASE", e["database"]))
    if e["windows_login"]:
        parts.append(("Trusted_Connection", "yes"))
    elif e["user"]:
        parts += [("UID", e["user"]), ("PWD", e["password"])]
    if e["trust_cert"]:
        parts.append(("TrustServerCertificate", "yes"))
    raw = ("DRIVER", "SERVER", "SERVERNODE")
    s = ";".join(f"{k}={v if k in raw and ';' not in str(v) else _val(v)}" for k, v in parts)
    return s + (";" + e["extra"].strip(";") if e["extra"] else "")


def _mask(text, e: dict) -> str:
    text = re.sub(r"(?i)\b(pwd|password)\s*=\s*(\{[^}]*\}|[^;\s]*)", r"\1=***", str(text))
    return text.replace(e["password"], "***") if len(e["password"]) >= 4 else text


def _clean_error(exc: Exception, e: dict) -> str:
    text = str(exc.args[1] if len(getattr(exc, "args", ())) > 1 else exc)
    text = re.sub(r"\((?:SQL\w+|-?\d+)\)|\[(?:unixODBC|Microsoft|Driver Manager)\]", "", text)
    return _mask(" ".join(text.split())[:700], e)


def _open(e: dict):
    if e["type"] == "sqlite":
        import sqlite3
        f = Path(e["database"]).expanduser()
        if not f.is_file():
            raise DbError(f"Datei nicht gefunden: {f}")
        return sqlite3.connect(f.resolve().as_uri() + "?mode=ro", uri=True, timeout=LOGIN_TIMEOUT, check_same_thread=False)
    if not e.get("password_ok", True):
        raise DbError("Das gespeicherte Passwort lässt sich nicht entschlüsseln (anderer PC oder anderes Konto). "
                      "Bitte in den Einstellungen neu eingeben.")
    odbc = _pyodbc()
    conn = odbc.connect(connection_string(e, odbc.drivers()), timeout=LOGIN_TIMEOUT, autocommit=False)
    try:
        cur = conn.cursor()
        if e["type"] == "mysql":
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            conn.commit()                   # gilt ab der nächsten Transaktion
        elif e["type"] in ("postgres", "hana"):
            cur.execute("SET TRANSACTION READ ONLY")
        cur.close()
        try:
            conn.timeout = QUERY_TIMEOUT
        except odbc.Error:
            pass                            # nicht jeder Treiber kann das – dann greift das Abbrechen von außen
    except BaseException:
        conn.close()
        raise
    return conn


def _run(e: dict, work, stop=None, limit: int = QUERY_TIMEOUT + LOGIN_TIMEOUT):
    """`work(conn, cursor)` in einem eigenen Faden mit frischer Verbindung; Abbruch bei Stopp oder Zeitlimit."""
    box: dict = {}

    def body():
        conn = None
        try:
            conn = _open(e)
            box["conn"] = conn
            box["cur"] = cur = conn.cursor()
            box["result"] = work(conn, cur)
        except DbError as x:
            box["error"] = _mask(x, e)
        except Exception as x:              # noqa: BLE001 – Treiberfehler jeder Art als Text melden
            box["error"] = _clean_error(x, e)
        finally:
            if conn is not None:
                for step in (conn.rollback, conn.close):
                    try:
                        step()
                    except Exception:       # noqa: BLE001 – Verbindung ist dann ohnehin weg
                        pass

    t = threading.Thread(target=body, daemon=True, name="datenbank")
    t.start()
    end, why = time.time() + limit, ""
    while t.is_alive():
        t.join(0.1)
        if stop and stop():
            why = "abgebrochen"
        elif time.time() > end:
            why = f"Zeitlimit {limit} s überschritten"
        if why:
            try:
                box["conn"].interrupt() if e["type"] == "sqlite" else box["cur"].cancel()
            except Exception:               # noqa: BLE001 – noch keine Verbindung oder schon fertig
                pass
            t.join(3)
            raise DbError(why)
    if "error" in box:
        raise DbError(box["error"])
    return box["result"]


# ------------------------------------------------------------------------------------------- Lesen
def _cell(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"<{len(v)} Bytes>"
    s = str(v).replace("\r", "").replace("\n", "\\n").replace("|", "\\|")
    return s[:MAX_CELL] + "…" if len(s) > MAX_CELL else s


def query(e: dict, sql: str, max_rows: int = 50, stop=None) -> tuple[list[str], list[tuple], bool]:
    """(Spalten, Zeilen, gekürzt?)"""
    sql = check_read_only(sql, e["type"])
    n = max(1, min(MAX_ROWS, int(max_rows or 50)))

    def work(conn, cur):
        cur.execute(sql)
        if cur.description is None:
            raise DbError("the statement returned no result set")
        rows = [tuple(r) for r in cur.fetchmany(n + 1)]
        return [str(d[0]) for d in cur.description], rows[:n], len(rows) > n
    return _run(e, work, stop)


def as_text(cols: list[str], rows: list[tuple], more: bool) -> str:
    lines = [" | ".join(cols)]
    size = len(lines[0])
    for i, r in enumerate(rows):
        line = " | ".join(_cell(v) for v in r)
        size += len(line) + 1
        if size > MAX_TEXT:
            return "\n".join(lines) + f"\n[Cut after {i} of {len(rows)} rows: select fewer columns or rows.]"
        lines.append(line)
    return "\n".join(lines) + (f"\n[Only the first {len(rows)} rows. There are more.]" if more else "") + \
        ("" if rows else "\n(no rows)")


_SYSTEM = re.compile(r"^(information_schema|pg_\w+|sys|guest|db_\w+|performance_schema|mysql|sys_\w+|_sys\w*)$", re.IGNORECASE)


def _tables(cur, e: dict) -> list[tuple[str, str, str]]:
    """(Schema, Name, Art) ohne Systemtabellen."""
    if e["type"] == "sqlite":
        cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")
        return [("", r[0], r[1]) for r in cur.fetchall()]
    out = []
    for r in cur.tables():
        cat, schema, name, kind = (r[i] or "" for i in range(4))
        if kind.upper() not in ("TABLE", "VIEW", "BASE TABLE", "CALC VIEW", "COLUMN TABLE") or _SYSTEM.match(schema or cat):
            continue
        out.append((schema, name, "view" if "VIEW" in kind.upper() else "table"))
        if len(out) >= 20000:
            break
    return sorted(out, key=lambda t: (t[0].lower(), t[1].lower()))


def _columns(cur, e: dict, schema: str, table: str) -> list[str]:
    if e["type"] == "sqlite":
        q = '"' + table.replace('"', '""') + '"'
        rows = cur.execute(f"PRAGMA table_info({q})").fetchall()
        fks = {r[3]: f"{r[2]}({r[4] or 'key'})" for r in cur.execute(f"PRAGMA foreign_key_list({q})").fetchall()}
        return [f"  {r[1]} {r[2]}" + (" PRIMARY KEY" if r[5] else "") + (" NOT NULL" if r[3] else "")
                + (f" -> {fks[r[1]]}" if r[1] in fks else "") for r in rows]
    where = {"schema": schema} if schema else {}
    # Die Treiber deuten _ und % im Tabellennamen als Platzhalter – deshalb genau nachfiltern
    rows = [r for r in cur.columns(table=table, **where).fetchall() if r[2] == table and (r[1] or "") == schema]
    pk, fks = set(), {}
    try:
        pk = {r[3] for r in cur.primaryKeys(table, **where).fetchall()}
    except Exception:                       # noqa: BLE001 – kann nicht jeder Treiber
        pass
    try:
        fks = {r[7]: f"{r[2]}({r[3]})" for r in cur.foreignKeys(foreignTable=table, **({"foreignSchema": schema} if schema else {})).fetchall()}
    except Exception:                       # noqa: BLE001
        pass
    out = []
    for r in rows:
        name, typ, size, nullable = r[3], r[5], r[6], r[10]
        length = ""
        if size and "(" not in str(typ):
            if "char" in str(typ).lower() and size < 100000:
                length = f"({size})"
            elif str(typ).lower() in ("decimal", "numeric"):
                length = f"({size},{r[8] or 0})"
        out.append(f"  {name} {typ}{length}" + (" PRIMARY KEY" if name in pk else "")
                   + (" NOT NULL" if nullable == 0 else "") + (f" -> {fks[name]}" if name in fks else ""))
    return out


def schema_text(e: dict, table: str = "", stop=None) -> tuple[str, str]:
    """Ohne `table`: Liste der Tabellen. Mit `table` (Name oder Teil davon, auch Schema.Name): Spalten.
    Liefert (Text fürs Modell, kurze Zusammenfassung)."""
    want = str(table or "").strip().strip("%*").replace("[", "").replace("]", "").replace('"', "").replace("`", "")

    def work(conn, cur):
        tabs = _tables(cur, e)
        full = [(f"{s}.{n}" if s else n) for s, n, _ in tabs]
        head = f"Database '{e['name']}' ({TYPES[e['type']]['dialect']}): {len(tabs)} tables and views"
        if not want:
            lines = [f"{f}" + (" (view)" if t[2] == "view" else "") for f, t in zip(full, tabs)]
            more = f"\n[{len(lines) - MAX_TABLES} more. Pass a part of the name as table.]" if len(lines) > MAX_TABLES else ""
            return head + "\n" + "\n".join(lines[:MAX_TABLES]) + more, f"{len(tabs)} Tabellen"
        w = want.lower()
        hits = [t for t, f in zip(tabs, full) if w in (f.lower(), t[1].lower())] or \
               [t for t, f in zip(tabs, full) if w in f.lower()]
        if not hits:
            return f"{head}\nNo table or view contains '{want}'.", "keine passende Tabelle"
        parts = []
        for s, n, kind in hits[:8]:
            parts.append((f"{s}.{n}" if s else n) + (" (view)" if kind == "view" else "") + "\n" + "\n".join(_columns(cur, e, s, n)))
        rest = [(f"{s}.{n}" if s else n) for s, n, _ in hits[8:8 + MAX_TABLES]]
        text = "\n\n".join(parts) + ("\n\nMore matches: " + ", ".join(rest) if rest else "")
        return text[:MAX_TEXT], ", ".join(n for _, n, _ in hits[:3]) + (" …" if len(hits) > 3 else "")
    return _run(e, work, stop)


def test(entry: dict) -> str:
    """Verbindung prüfen; Text für die Oberfläche."""
    n = _run(entry, lambda conn, cur: len(_tables(cur, entry)), limit=20)
    return f"Verbindung klappt – {n} Tabellen und Sichten gefunden."


# ------------------------------------------------------------------------------------------- Werkzeuge
TOOLS = ("db_schema", "db_query")


def specs() -> list[dict]:
    """Werkzeugbeschreibungen, nur wenn eine Datenbank eingetragen und eingeschaltet ist."""
    have = enabled()
    if not have:
        return []
    names = ", ".join(f"'{e['name']}' ({TYPES[e['type']]['dialect']})" for e in have)
    db = {"type": "string", "description": f"One of: {names}"}

    def fn(name, desc, props, req):
        return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
            "type": "object", "properties": props, "required": req}}}
    need = ["database"] if len(have) > 1 else []
    return [
        fn("db_schema", f"Look up tables and columns in the user's real database. Connected: {names}. Without table: "
           "list of all tables. With table (name or part of it): columns, types, keys. Use it before writing SQL for "
           "this database instead of guessing names.",
           {"database": db, "table": {"type": "string", "description": "Optional table name or part of it"}}, need),
        fn("db_query", "Run ONE read-only query (SELECT or WITH … SELECT) in the user's real database, in its own "
           "dialect, and get the rows. Use it to check that your SQL works and returns the right result. Changing "
           "statements are refused: put them into a .sql file for the user. Select only what you need; the user is asked first.",
           {"database": db, "sql": {"type": "string"},
            "max_rows": {"type": "integer", "description": f"Default 50, at most {MAX_ROWS}"}}, need + ["sql"]),
    ]
