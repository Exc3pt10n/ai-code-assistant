"""SQL-Dialekte erkennen und SQL statisch prüfen (Sprint 10, D1/D2).

SQL ist nicht gleich SQL: Eine T-SQL-Prozedur läuft nicht in SQLite, eine HANA-Prozedur (SQLScript) nirgends außer
in HANA. Die App erkennt den Dialekt aus den Dateien, sagt ihn dem Modell und prüft die Syntax passend:

* sqlglot (mitgeliefert, reines Python) für SQLite, T-SQL, MySQL, PostgreSQL, Oracle …
* SQLScript (HANA) erkennt dieses Modul nur, geprüft wird es im SAP-Plugin.

Gemeldet werden nur Fehler, die durch die Änderung neu sind – sqlglot kennt nicht jede Besonderheit jedes
Dialekts, ein „Fehler“ in unverändertem Code ist eher eine Lücke des Parsers als ein Fehler im Code.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import sprache

NAMES = {"sqlite": "SQLite", "tsql": "T-SQL (SQL Server)", "mysql": "MySQL/MariaDB", "postgres": "PostgreSQL",
         "oracle": "Oracle (PL/SQL)", "hana": "SAP HANA (SQLScript)"}

HANA_EXT = (".hdbprocedure", ".hdbfunction", ".hdbtablefunction", ".hdbview", ".hdbtable", ".hdbcalculationview",
            ".hdbsynonym", ".hdbsequence", ".hdbcds", ".hdbtabletype")

_SIGNS = {
    "hana": [r"\blanguage\s+sqlscript\b", r"\bcolumn\s+table\b", r"\bsql\s+security\s+(?:invoker|definer)\b",
             r"\breads\s+sql\s+data\b", r"\bseries_generate", r"\bce_\w+\s*\(", r"^\s*\w+\s*=\s*select\b",
             r"\bdefault\s+schema\b", r"\bbinary_search\b", r"\bsessioncontext\s*\(", r"\bapply_filter\s*\("],
    "tsql": [r"^\s*go\s*$", r"\bnvarchar\s*\(\s*max\s*\)", r"\bset\s+nocount\b", r"\bidentity\s*\(\s*\d",
             r"\bselect\s+top\s*\(?\s*\d", r"\bdbo\.", r"(?<![\w\])])\[\w+\]", r"\bgetdate\s*\(", r"\bisnull\s*\(",
             r"\bbegin\s+tran", r"@@\w+", r"\bdeclare\s+@\w+", r"\bexec(?:ute)?\s+(?:sp_|dbo\.)",
             r"\bcreate\s+(?:or\s+alter\s+)?proc(?:edure)?\b[^;]*\bas\b"],
    "mysql": [r"`\w+`", r"\bauto_increment\b", r"\bengine\s*=", r"^\s*delimiter\b", r"\bunsigned\b",
              r"\blimit\s+\d+\s*,\s*\d+", r"\bifnull\s*\(", r"\bon\s+duplicate\s+key\b", r"\bcharset\s*="],
    "postgres": [r"\bserial\b", r"\bbigserial\b", r"::\s*\w+", r"\$\$", r"\breturning\b", r"\bilike\b",
                 r"\bplpgsql\b", r"\bjsonb\b", r"\bon\s+conflict\b", r"\bgenerate_series\s*\(",
                 r"\btimestamptz\b", r"\brow\s+level\s+security\b", r"\bcreate\s+policy\b", r"\bgen_random_uuid\s*\(",
                 r"\bcreate\s+extension\b", r"\bcreate\s+type\s+[\w.\"]+\s+as\s+enum\b"],
    "oracle": [r"\bvarchar2\b", r"\bnumber\s*\(", r"\bfrom\s+dual\b", r"\bnvl\s*\(", r"\brownum\b",
               r"^\s*/\s*$", r"\bsysdate\b", r"\bto_date\s*\(", r"\bexception\s+when\b", r"\bsequence\.\w*nextval"],
    "sqlite": [r"\bautoincrement\b", r"^\s*pragma\b", r"\binteger\s+primary\s+key\b", r"\bstrftime\s*\(",
               r"\bjulianday\s*\(", r"\bwithout\s+rowid\b", r"\bsqlite_"],
}
_SIGN_RE = {d: [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in ps] for d, ps in _SIGNS.items()}


def detect(text: str, name: str = "") -> str | None:
    """Dialekt eines SQL-Texts (oder None, wenn nichts darauf hinweist – dann ist es portables SQL)."""
    low = name.lower()
    if low.endswith(HANA_EXT):
        return "hana"
    if low.endswith(".sql") and re.search(r"(?:^|[\\/])supabase[\\/]", low):
        return "postgres"                   # Supabase ist immer PostgreSQL
    scores = {d: sum(1 for r in rs if r.search(text or "")) for d, rs in _SIGN_RE.items()}
    best = max(scores, key=lambda d: scores[d])
    return best if scores[best] else None


def project_dialect(root: Path, files) -> str | None:
    """Vorherrschender Dialekt der SQL-Dateien eines Projekts (eine .db-Datei spricht für SQLite)."""
    votes: dict[str, int] = {}
    n = 0
    for rel in files:
        low = rel.lower()
        if low.endswith((".db", ".sqlite", ".sqlite3")):
            votes["sqlite"] = votes.get("sqlite", 0) + 2
            continue
        if not low.endswith((".sql",) + HANA_EXT):
            continue
        n += 1
        if n > 60:
            break
        try:
            text = (Path(root) / rel).read_text(encoding="utf-8", errors="replace")[:60000]
        except OSError:
            continue
        d = detect(text, rel)
        if d:
            votes[d] = votes.get(d, 0) + 1
    return max(votes, key=lambda d: votes[d]) if votes else None


def is_sql_file(rel: str) -> bool:
    return rel.lower().endswith((".sql",) + HANA_EXT)


# ---------------------------------------------------------------- Syntax mit sqlglot

def _ohne_psql(text: str) -> str:
    """Befehle an psql (`\\set`, `\\echo` …) und seine Variablen (`:'name'`) sind kein SQL. Zeilen und Spalten bleiben gleich.
    Gesehen 30.12.2026: Einrichtungs- und Testskripte für PostgreSQL galten deshalb als Syntaxfehler."""
    if not re.search(r"^[ \t]*\\[a-z!]", text, re.I | re.M):
        return text
    out, offen = [], ""
    for zeile in text.split("\n"):
        if not offen and re.match(r"[ \t]*\\[a-z!]", zeile, re.I):
            out.append("")
            continue
        out.append(re.sub(r"(?<![:\w']):(?=(['\"])\w+\1)", " ", zeile) if not offen else zeile)
        offen = _offen(zeile, offen)
    return "\n".join(out)


_ANFANG = re.compile(r"--.*$|/\*|'|\"|\$\w*\$")


def _offen(zeile: str, offen: str) -> str:
    """Womit eine Zeichenkette, ein $$-Block oder ein Kommentar am Ende der Zeile noch offen ist ("" = nichts)."""
    i = 0
    while True:
        if offen:
            j = zeile.find(offen, i)
            if j < 0:
                return offen
            i, offen = j + len(offen), ""
        m = _ANFANG.search(zeile, i)
        if not m or m[0].startswith("--"):
            return ""
        i, offen = m.end(), "*/" if m[0] == "/*" else m[0]


def sqlglot_errors(text: str, dialect: str | None) -> list[tuple[int, str]] | None:
    """(Zeile, Meldung) je Syntaxfehler; None, wenn sqlglot fehlt oder der Dialekt nicht unterstützt wird."""
    if dialect == "hana":
        return None
    try:
        import sqlglot
        from sqlglot.errors import ErrorLevel, ParseError, TokenError
    except ImportError:
        return None
    read = dialect or "sqlite"
    if dialect == "oracle" and re.search(r"\bbegin\b", text, re.I):
        return []                           # PL/SQL-Blöcke kennt sqlglot nicht – keine Fehlalarme
    if dialect == "postgres":
        text = _ohne_psql(text)
        # „LANGUAGE sql SECURITY DEFINER“ hält der Parser für das „SQL SECURITY“ von MySQL. Gleich lang ersetzt, bleiben die Stellen richtig.
        text = re.sub(r"(?i)(\blanguage\s+sql\s+)(security\s+(?:definer|invoker))\b", lambda m: m[1] + re.sub(r"\S", " ", m[2]), text)
    if dialect == "tsql":
        # GO trennt Stapel, ist aber keine SQL-Anweisung
        text = re.sub(r"(?im)^\s*go\s*;?\s*$", ";", text)
    try:
        sqlglot.parse(text, read=read, error_level=ErrorLevel.RAISE)
    except ParseError as e:
        out = []
        for err in (e.errors or [])[:5]:
            line = int(err.get("line") or 1)
            desc = " ".join(str(err.get("description") or e).split())
            desc = re.sub(r"\s*for <class '[^']*'>", "", desc).replace("Required keyword: 'this' missing",
                                                                         "Ausdruck unvollständig")
            near = " ".join(str(err.get("highlight") or "").split())
            out.append((line, desc + (f" (bei „{near[:40]}“)" if near else "")))
        return out or [(1, " ".join(str(e).split())[:200])]
    except TokenError as e:
        return [(1, " ".join(str(e).split())[:200])]
    except Exception:                       # Parser-Lücke – lieber nichts melden als Falsches
        return []
    return []


def check(text: str, dialect: str | None) -> tuple[str, list[tuple[int, str]]] | None:
    """(Werkzeugname, Fehler) für einen SQL-Text im Dialekt; None, wenn nicht prüfbar."""
    res = sqlglot_errors(text, dialect)
    return None if res is None else (f"SQL-Syntax ({NAMES.get(dialect or 'sqlite', dialect)})", res)


# ---------------------------------------------------------------- angenähert ausführen (Sprint 13, S1)

_READ = {"tsql": "tsql", "mysql": "mysql", "postgres": "postgres", "oracle": "oracle", "sqlite": "sqlite"}
# Ablaufsteuerung und Prozeduren: lassen sich in SQLite nicht nachbilden – ehrlich als „nicht ausführbar“ melden
_NOT_RUNNABLE = re.compile(
    r"^\s*(declare\b|if\b|while\b|begin\b|exec(ute)?\b|print\b|set\s+(nocount|ansi|quoted)\b|use\s+\w|raiserror\b|"
    r"throw\b|delimiter\b|do\s+\$\$|create\s+(or\s+(alter|replace)\s+)?(proc(edure)?|function|trigger|package|type)\b|"
    r"alter\s+(proc(edure)?|function)\b|grant\b|revoke\b|commit\b|rollback\b|begin\s+tran)", re.IGNORECASE)


def _split_statements(text: str, read: str | None) -> list[str]:
    """Anweisungen an den Semikolons der obersten Ebene trennen (Zeichenketten und Kommentare beachtet)."""
    from sqlglot.dialects.dialect import Dialect
    from sqlglot.tokens import TokenType
    try:
        tokens = Dialect.get_or_raise(read).tokenize(text)
    except Exception:
        return [s for s in (p.strip() for p in text.split(";")) if s]
    out, start = [], 0
    for t in tokens:
        if t.token_type == TokenType.SEMICOLON:
            out.append(text[start:t.start])
            start = t.end + 1
    out.append(text[start:])
    return [s.strip() for s in out if s.strip()]


def to_sqlite(text: str, dialect: str | None) -> tuple[list[str], list[str]]:
    """SQL eines anderen Dialekts nach SQLite übersetzen: (ausführbare Anweisungen, übersprungene mit Grund).
    Angenähert: Datentypen, Rundung, Datumsrechnung und Sortierung können sich im Detail unterscheiden."""
    import logging
    import sqlglot
    from sqlglot import exp
    logging.getLogger("sqlglot").setLevel(logging.ERROR)       # Warnungen zur Datumsrechnung nicht ausgeben
    read = _READ.get(dialect or "")
    text = re.sub(r"(?im)^\s*go\s*;?\s*$", ";", text)           # T-SQL: Stapeltrenner
    ok, skipped = [], []
    for stmt in _split_statements(text, read):
        first = stmt.strip().splitlines()[0][:80]
        body = re.sub(r"^(\s*--[^\n]*\n)+", "", stmt)               # führende Kommentare
        if _NOT_RUNNABLE.match(body):
            skipped.append(sprache.t("{0} – Ablaufsteuerung/Prozedur, lässt sich hier nicht ausführen", first))
            continue
        try:
            tree = sqlglot.parse_one(body, read=read)
        except Exception as e:
            skipped.append(sprache.t("{0} – nicht übersetzbar ({1})", first, str(e).splitlines()[0][:100]))
            continue
        for t in tree.find_all(exp.Table):                         # dbo.Kunden → Kunden (SQLite kennt kein Schema)
            t.set("db", None)
            t.set("catalog", None)
        for n in list(tree.find_all(exp.National)):                # N'Text' → 'Text'
            n.replace(exp.Literal.string(n.this))
        try:
            sql = tree.sql(dialect="sqlite")
        except Exception as e:
            skipped.append(sprache.t("{0} – nicht übersetzbar ({1})", first, str(e).splitlines()[0][:100]))
            continue
        sql = re.sub(r"\b(BIG|SMALL)?SERIAL\b", "INTEGER", sql, flags=re.IGNORECASE)
        ok.append(sql)
    return ok, skipped


# Ersatz für Funktionen anderer Datenbanken – als Text, damit der SQL-Selbsttest (läuft im Python des Nutzers, ohne
# die App) genau dieselben Funktionen bekommt wie die Rückmeldung der App
COMPAT_PY = '''
def _kompat(conn):
    """Funktionen anderer Datenbanken, die SQLite fehlen (LEFT, REVERSE, CHARINDEX …), nachbilden."""
    def sicher(f):
        return lambda *a: None if any(x is None for x in a) else f(*a)
    fns = {
        ("left", 2): lambda s, n: str(s)[:int(n)],
        ("right", 2): lambda s, n: str(s)[-int(n):] if int(n) > 0 else "",
        ("reverse", 1): lambda s: str(s)[::-1],
        ("len", 1): lambda s: len(str(s).rstrip()),
        ("charindex", 2): lambda sub, s: str(s).find(str(sub)) + 1,
        ("split_part", 3): lambda s, d, i: (str(s).split(str(d)) + [""] * int(i))[int(i) - 1] if int(i) > 0 else "",
        ("lpad", 3): lambda s, n, p: (str(p) * int(n) + str(s))[-int(n):] if len(str(s)) < int(n) else str(s)[:int(n)],
        ("rpad", 3): lambda s, n, p: (str(s) + str(p) * int(n))[:int(n)],
        # Datumsteile (T-SQL/MySQL YEAR(d) usw.); Datum als Text „JJJJ-MM-TT…“ wie in SQLite üblich
        ("year", 1): lambda d: int(str(d)[:4]),
        ("month", 1): lambda d: int(str(d)[5:7]),
        ("day", 1): lambda d: int(str(d)[8:10]),
    }
    for (name, n), f in fns.items():
        try:
            conn.create_function(name, n, sicher(f), deterministic=True)
        except Exception:
            pass
'''


def register_compat(conn) -> None:
    ns: dict = {}
    exec(COMPAT_PY, ns)                       # noqa: S102 – fester Text aus diesem Modul
    ns["_kompat"](conn)


def runnable(dialect: str | None) -> bool:
    """Lässt sich SQL dieses Dialekts (angenähert) in SQLite ausführen? SQLScript (HANA) nicht."""
    return dialect != "hana"
