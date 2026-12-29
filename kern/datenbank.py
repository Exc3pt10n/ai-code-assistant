"""Eigene Datenbanken anbinden (Sprint 18, F2): Tabellen ansehen und Abfragen ausführen – nur lesend.

SQL Server, MySQL/MariaDB, PostgreSQL und SAP HANA über ODBC (pyodbc; den ODBC-Treiber der Datenbank installiert der
Nutzer), SQLite-Dateien direkt. Zugangsdaten liegen im Datenordner, das Passwort unter Windows verschlüsselt.

Drei Schichten gegen Änderungen an den Daten:
1. `check_read_only` (kern/nurlesen.py): genau eine Anweisung, die mit SELECT/WITH (bzw. SHOW/DESCRIBE/EXPLAIN)
   beginnt und kein änderndes Schlüsselwort enthält.
2. Was der Server selbst erzwingt: Nur-Lesen-Transaktion (PostgreSQL, MySQL, HANA; SQLite-Datei nur lesend geöffnet).
   SQL Server und unbekannte ODBC-Datenquellen kennen so etwas nicht – das sagt dann die Rückfragekarte.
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

from . import geheim, nurlesen, protokoll, sprache
from .config import data_dir, privat_schreiben
from .nurlesen import DbError

LOGIN_TIMEOUT = 10
QUERY_TIMEOUT = 30
MAX_ROWS = 200
MAX_CELL = 200
MAX_TEXT = 12000            # Zeichen, die vom Ergebnis ans Modell gehen
MAX_TABLES = 150

TYPES: dict[str, dict] = {
    "mssql": {"label": "SQL Server", "dialect": "T-SQL", "port": 1433,
              "drivers": [r"^ODBC Driver \d+ for SQL Server$", r"^SQL Server Native Client", r"^SQL Server$", r"^FreeTDS$"],
              "install": "winget install Microsoft.msodbcsql.18" if os.name == "nt" else
              "https://learn.microsoft.com/sql/connect/odbc/linux-mac/installing-the-microsoft-odbc-driver-for-sql-server"},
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


# ------------------------------------------------------------------------------------------- Einstellungen
def _file() -> Path:
    return data_dir() / "datenbanken.json"


def clean_name(name) -> str:
    n = re.sub(r"[^\w.-]", "_", str(name or "").strip())[:40].strip("_")
    return n or "datenbank"


def _norm(e: dict) -> dict:
    typ = str(e.get("type") or "")
    if typ not in TYPES:
        raise ValueError(sprache.t("Bitte die Art der Datenbank wählen."))
    try:
        port = int(e.get("port") or 0)
    except (TypeError, ValueError):
        raise ValueError(sprache.t("Der Port muss eine Zahl sein.")) from None
    if not 0 <= port <= 65535:
        raise ValueError(sprache.t("Der Port muss zwischen 1 und 65535 liegen."))
    out = {"name": clean_name(e.get("name")), "type": typ, "port": port, "password": str(e.get("password") or "")}
    for k in ("server", "database", "user", "extra"):
        out[k] = str(e.get(k) or "").strip()
    out["windows_login"] = typ == "mssql" and bool(e.get("windows_login"))
    out["trust_cert"] = typ == "mssql" and bool(e.get("trust_cert"))
    out["enabled"] = e.get("enabled", True) is not False
    return out


def load(streng: bool = False) -> list[dict]:
    """streng: vor dem Ändern. Eine unlesbare Datei gilt dann als Fehler und nicht als leer, sonst gingen alle Verbindungen verloren."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        if streng:
            raise ValueError(sprache.t("Die gespeicherten Datenbanken lassen sich nicht lesen: {0}", _file())) from e
        return []
    out, altbestand = [], False
    for e in d if isinstance(d, list) else []:
        try:
            e = roh = _norm(e)
        except (ValueError, AttributeError):
            continue
        e = dict(roh)
        e["password"], ok = geheim.unprotect(e["password"])
        extra, extra_ok = geheim.unprotect(e["extra"])
        e["extra"] = extra if extra_ok else e["extra"]
        e["password_ok"] = ok and extra_ok
        _anmelden(e)
        altbestand |= extra == roh["extra"] and bool(geheim.verdecken(extra)[1])
        out.append(e)
    if altbestand and geheim.umstellen_moeglich() and len(out) == len(d) and all(e["password_ok"] for e in out):
        try:
            save(out)                           # Passwort in „Weitere Angaben“ (bis 0.27.2 im Klartext) verschlüsseln
        except OSError:
            pass
    return out


def _anmelden(e: dict) -> None:
    """Passwörter nie im Fehlerprotokoll oder Fehlerbericht."""
    for wert in [e["password"], *geheim.verdecken(e["extra"])[1]]:
        protokoll.add_secret(wert)


def save(entries: list[dict]) -> None:
    for e in entries:
        _anmelden(e)
    rows = [{**{k: e[k] for k in FIELDS}, "password": geheim.protect(e["password"]),
             # nur wenn ein Geheimnis darin steht, sonst bleibt die Angabe lesbar
             "extra": geheim.protect(e["extra"]) if geheim.verdecken(e["extra"])[1] else e["extra"]} for e in entries]
    privat_schreiben(_file(), json.dumps(rows, indent=1, ensure_ascii=False))


def public(entries: list[dict]) -> list[dict]:
    """Für die Oberfläche: nie das Passwort, nur ob eins gespeichert ist."""
    return [{**{k: e[k] for k in FIELDS}, "extra": geheim.verdecken(e["extra"])[0], "label": sprache.t(TYPES[e["type"]]["label"]), "has_password": bool(e["password"]),
             "password_ok": e.get("password_ok", True)} for e in entries]


def prepare(entry: dict) -> dict:
    """Eingabe aus der Oberfläche prüfen. Leeres Passwort = gespeichertes behalten – aber nur für denselben Server
    und Benutzer, sonst ginge es an einen anderen Rechner."""
    new = _norm(entry)
    if new["type"] in ("sqlite", "odbc"):
        if not new["database"]:
            raise ValueError(sprache.t("Bitte die Datei angeben.") if new["type"] == "sqlite" else sprache.t("Bitte den Namen der Datenquelle (DSN) angeben."))
    elif not new["server"]:
        raise ValueError(sprache.t("Bitte den Server angeben, z. B. localhost."))
    old = next((e for e in load() if e["name"] == clean_name(entry.get("old_name") or new["name"])), None)
    same = old and all(old[k] == new[k] for k in ("type", "server", "port", "user"))
    if not new["password"] and same:
        new["password"] = old["password"]
    if geheim.MASKE in new["extra"]:
        new["extra"] = geheim.aufdecken([new["extra"]], [old["extra"]] if same else [])[0]
    return new


def upsert(entry: dict) -> dict:
    new = prepare(entry)
    old_name = clean_name(entry.get("old_name") or new["name"])
    entries = load(streng=True)
    if old_name != new["name"] and any(e["name"] == new["name"] for e in entries):
        raise ValueError(sprache.t("Es gibt schon eine Datenbank mit dem Namen „{0}“.", new['name']))
    save([e for e in entries if e["name"] not in (old_name, new["name"])] + [new])
    return new


def set_enabled(name: str, on: bool) -> None:
    entries = load(streng=True)
    for e in entries:
        if e["name"] == name:
            e["enabled"] = bool(on)
    save(entries)


def remove(name: str) -> None:
    save([e for e in load(streng=True) if e["name"] != name])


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
_ARTEN: dict[tuple, str] = {}               # ODBC-Datenquelle → Art laut Server (nach der ersten Verbindung)
_DARF_SCHREIBEN: dict[tuple, bool] = {}     # SQL Server: Darf der eingetragene Benutzer Daten ändern?


def _schluessel(e: dict) -> tuple:
    return tuple(e[k] for k in ("type", "server", "port", "database", "user", "windows_login", "extra"))


def _art_aus_name(name: str) -> str:
    """Art der Datenbank aus dem Namen von Server oder Treiber; „odbc“ = unbekannt, dann gelten die strengsten Regeln."""
    n = name.lower()
    if n in ("excel", "access") or "microsoft excel" in n or "microsoft access" in n:
        return "access"                     # wie „odbc“, dazu Namen in eckigen Klammern: [Tabelle1$]
    for typ, teile in (("postgres", ("postgresql", "psqlodbc")), ("mysql", ("mysql", "mariadb")),
                       ("mssql", ("sql server", "sqlncli", "msodbcsql")), ("hana", ("hdb",))):
        if any(x in n for x in teile):
            return typ
    return "odbc"


def art(e: dict) -> str:
    """Nach welchen Regeln wird geprüft? Bei einer ODBC-Datenquelle sagt es der Server, vorher der Name des Treibers."""
    if e["type"] != "odbc":
        return e["type"]
    if (known := _ARTEN.get(_schluessel(e))) is not None:
        return known
    try:
        quellen = {k.lower(): v for k, v in _pyodbc().dataSources().items()}
    except Exception:                       # noqa: BLE001 – dann eben streng
        return "odbc"
    return _art_aus_name(quellen.get(e["database"].lower(), ""))


def check_read_only(sql: str, typ: str) -> str:
    """Gibt die Abfrage zurück, wie sie an den Server geht, oder wirft DbError mit einer Erklärung fürs Modell."""
    return nurlesen.pruefen(sql, typ)


def schutz(e: dict) -> tuple[bool, str]:
    """(Ist gesichert, dass eine Abfrage nichts ändert?, ehrlicher Text für die Rückfragekarte)"""
    typ = art(e)
    if typ == "sqlite":
        return True, sprache.t("Nur lesend: Die Datei ist schreibgeschützt geöffnet.")
    if typ in ("postgres", "mysql", "hana"):
        return True, sprache.t("Nur lesend: Die App prüft die Abfrage, und die Datenbank lehnt Änderungen an den Daten ab.")
    schreibt = _DARF_SCHREIBEN.get(_schluessel(e)) if typ == "mssql" else None
    if schreibt is False:
        return True, sprache.t("Nur lesend: Die App prüft die Abfrage, und dein Benutzer darf in dieser Datenbank nichts ändern.")
    return False, (sprache.t("Die App prüft, dass die Abfrage nur liest. Der Server selbst verhindert Änderungen nicht")
                   + (sprache.t(", denn dein Datenbank-Benutzer darf auch schreiben") if schreibt else "")
                   + sprache.t(". Sicher ist ein Benutzer, der nur lesen darf."))


_RECHTE_SQL = """SELECT CASE WHEN
 IS_SRVROLEMEMBER('sysadmin') = 1 OR IS_ROLEMEMBER('db_owner') = 1
 OR HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'INSERT') = 1 OR HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'UPDATE') = 1
 OR HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'DELETE') = 1 OR HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'ALTER') = 1
 OR HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'EXECUTE') = 1
 OR EXISTS (SELECT 1 FROM sys.objects o WHERE o.type IN ('U', 'V') AND o.is_ms_shipped = 0 AND (
   HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'INSERT') = 1
   OR HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'UPDATE') = 1
   OR HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'DELETE') = 1
   OR HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'ALTER') = 1))
 THEN 1 ELSE 0 END"""


def _rechte_pruefen(cur, e: dict) -> None:
    """SQL Server kennt keine Nur-Lesen-Transaktion: einmal nachsehen, was der Benutzer darf. Unklar = darf schreiben."""
    if art(e) != "mssql" or _schluessel(e) in _DARF_SCHREIBEN:
        return
    try:
        darf = cur.execute(_RECHTE_SQL).fetchone()[0] != 0
    except Exception:                       # noqa: BLE001 – ohne Antwort lieber vorsichtig
        darf = True
    _DARF_SCHREIBEN[_schluessel(e)] = darf


# ------------------------------------------------------------------------------------------- Verbindung
def _pyodbc():
    try:
        import pyodbc
    except ImportError as e:
        raise DbError(sprache.t("Der ODBC-Baustein (pyodbc) fehlt oder startet nicht: {0}", e)) from e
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
            raise DbError(sprache.t("Der ODBC-Treiber für {0} ist nicht installiert. Installieren: {1}", t['label'], t['install']))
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
    extra = _nur_eine_anweisung(e["extra"].strip(";")) if typ in ("mysql", "odbc") else e["extra"].strip(";")
    return s + (";" + extra if extra else "")


MULTI_STATEMENTS = 1 << 26


def _nur_eine_anweisung(extra: str) -> str:
    """MySQL/MariaDB: die Erlaubnis für mehrere Anweisungen je Aufruf aus den weiteren Angaben nehmen. Die App schickt
    immer nur eine; ohne die Erlaubnis weist auch der Treiber alles andere ab."""
    extra = re.sub(r"(?i)(?:^|;)\s*MULTI_STATEMENTS\s*=[^;]*", "", extra)
    return re.sub(r"(?i)(?<![\w])(OPTION\s*=\s*\{?\s*)(\d+)", lambda m: m[1] + str(int(m[2]) & ~MULTI_STATEMENTS),
                  extra).strip(";")


def _mask(text, e: dict) -> str:
    text = re.sub(r"(?i)\b(pwd|password)\s*=\s*(\{[^}]*\}|[^;\s]*)", r"\1=***", str(text))
    for wert in geheim.verdecken(e["extra"])[1]:
        text = text.replace(wert, "***") if len(wert) >= 4 else text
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
            raise DbError(sprache.t("Datei nicht gefunden: {0}", f))
        return sqlite3.connect(f.resolve().as_uri() + "?mode=ro", uri=True, timeout=LOGIN_TIMEOUT, check_same_thread=False)
    if not e.get("password_ok", True):
        raise DbError(sprache.t("Das gespeicherte Passwort lässt sich nicht entschlüsseln (anderer PC oder anderes Konto). "
                      "Bitte in den Einstellungen neu eingeben."))
    odbc = _pyodbc()
    conn = odbc.connect(connection_string(e, odbc.drivers()), timeout=LOGIN_TIMEOUT, autocommit=False)
    try:
        cur = conn.cursor()
        if e["type"] == "odbc":
            _ARTEN[_schluessel(e)] = _art_aus_name(str(conn.getinfo(odbc.SQL_DBMS_NAME) or ""))
        nurlesen.vorbereiten(cur, art(e))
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
            why = sprache.t("Zeitlimit {0} s überschritten", limit)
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
    typ = art(e)
    sql = check_read_only(sql, typ)
    n = max(1, min(MAX_ROWS, int(max_rows or 50)))

    def work(conn, cur):
        if art(e) != typ and check_read_only(sql, art(e)) != sql:   # erst der Server hat gesagt, was er wirklich ist
            raise DbError(f"this data source is a {'Excel/Access' if art(e) == 'access' else TYPES[art(e)]['dialect']} database; send the query again")
        _rechte_pruefen(cur, e)
        nurlesen.ausfuehren(conn, cur, art(e), sql, n + 1)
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
            return head + "\n" + "\n".join(lines[:MAX_TABLES]) + more, sprache.t("{0} Tabellen", len(tabs))
        w = want.lower()
        hits = [t for t, f in zip(tabs, full) if w in (f.lower(), t[1].lower())] or \
               [t for t, f in zip(tabs, full) if w in f.lower()]
        if not hits:
            return f"{head}\nNo table or view contains '{want}'.", sprache.t("keine passende Tabelle")
        parts = []
        for s, n, kind in hits[:8]:
            parts.append((f"{s}.{n}" if s else n) + (" (view)" if kind == "view" else "") + "\n" + "\n".join(_columns(cur, e, s, n)))
        rest = [(f"{s}.{n}" if s else n) for s, n, _ in hits[8:8 + MAX_TABLES]]
        text = "\n\n".join(parts) + ("\n\nMore matches: " + ", ".join(rest) if rest else "")
        return text[:MAX_TEXT], ", ".join(n for _, n, _ in hits[:3]) + (" …" if len(hits) > 3 else "")
    return _run(e, work, stop)


def test(entry: dict) -> str:
    """Verbindung prüfen; Text für die Oberfläche."""
    def work(conn, cur):
        _DARF_SCHREIBEN.pop(_schluessel(entry), None)       # Rechte können sich geändert haben
        _rechte_pruefen(cur, entry)
        return len(_tables(cur, entry))
    text = sprache.t("Verbindung klappt – {0} Tabellen und Sichten gefunden.", _run(entry, work, limit=20))
    if schutz(entry)[0]:
        return text
    return text + (sprache.t(" Hinweis: Dieser Server verhindert Änderungen nicht selbst")
                   + (sprache.t(", und der Benutzer darf auch schreiben") if art(entry) == "mssql" else "")
                   + sprache.t(". Trag am besten einen Benutzer ein, der nur lesen darf. Bis dahin wird vor jeder Abfrage gefragt."))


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
