"""SQL-Dialekte erkennen und SQL statisch prüfen (Sprint 10, D1/D2).

SQL ist nicht gleich SQL: Eine T-SQL-Prozedur läuft nicht in SQLite, eine HANA-Prozedur (SQLScript) nirgends außer
in HANA. Die App erkennt den Dialekt aus den Dateien, sagt ihn dem Modell und prüft die Syntax passend:

* sqlglot (mitgeliefert, reines Python) für SQLite, T-SQL, MySQL, PostgreSQL, Oracle …
* eine eigene, vorsichtige Prüfung für SQLScript (HANA): Blöcke und deklarierte Variablen.

Gemeldet werden nur Fehler, die durch die Änderung neu sind – sqlglot kennt nicht jede Besonderheit jedes
Dialekts, ein „Fehler“ in unverändertem Code ist eher eine Lücke des Parsers als ein Fehler im Code.
"""
from __future__ import annotations

import re
from pathlib import Path

NAMES = {"sqlite": "SQLite", "tsql": "T-SQL (SQL Server)", "mysql": "MySQL/MariaDB", "postgres": "PostgreSQL",
         "oracle": "Oracle (PL/SQL)", "hana": "SAP HANA (SQLScript)"}

HANA_EXT = (".hdbprocedure", ".hdbfunction", ".hdbtablefunction", ".hdbview", ".hdbtable", ".hdbcalculationview",
            ".hdbsynonym", ".hdbsequence", ".hdbcds", ".hdbtabletype")

_SIGNS = {
    "hana": [r"\blanguage\s+sqlscript\b", r"\bcolumn\s+table\b", r"\bsql\s+security\s+(?:invoker|definer)\b",
             r"\breads\s+sql\s+data\b", r"\bseries_generate", r"\bce_\w+\s*\(", r"^\s*\w+\s*=\s*select\b",
             r"\bdefault\s+schema\b", r"\bbinary_search\b", r"\bsessioncontext\s*\(", r"\bapply_filter\s*\("],
    "tsql": [r"^\s*go\s*$", r"\bnvarchar\s*\(\s*max\s*\)", r"\bset\s+nocount\b", r"\bidentity\s*\(\s*\d",
             r"\bselect\s+top\s*\(?\s*\d", r"\bdbo\.", r"\[\w+\]", r"\bgetdate\s*\(", r"\bisnull\s*\(",
             r"\bbegin\s+tran", r"@@\w+", r"\bdeclare\s+@\w+", r"\bexec(?:ute)?\s+(?:sp_|dbo\.)",
             r"\bcreate\s+(?:or\s+alter\s+)?proc(?:edure)?\b[^;]*\bas\b"],
    "mysql": [r"`\w+`", r"\bauto_increment\b", r"\bengine\s*=", r"^\s*delimiter\b", r"\bunsigned\b",
              r"\blimit\s+\d+\s*,\s*\d+", r"\bifnull\s*\(", r"\bon\s+duplicate\s+key\b", r"\bcharset\s*="],
    "postgres": [r"\bserial\b", r"\bbigserial\b", r"::\s*\w+", r"\$\$", r"\breturning\b", r"\bilike\b",
                 r"\bplpgsql\b", r"\bjsonb\b", r"\bon\s+conflict\b", r"\bgenerate_series\s*\("],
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


# ---------------------------------------------------------------- SQLScript (HANA)

_SS_STRIP_STR = re.compile(r"'(?:''|[^'])*'")
_SS_STRIP_QID = re.compile(r'"(?:""|[^"])*"')


def _ss_clean(text: str) -> list[str]:
    """Kommentare und Zeichenketten entfernen, Zeilen bleiben erhalten (für Zeilennummern)."""
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text or "", flags=re.S)
    lines = []
    for ln in text.split("\n"):
        ln = re.sub(r"--.*$", "", ln)
        ln = _SS_STRIP_STR.sub("''", ln)
        lines.append(_SS_STRIP_QID.sub('"x"', ln))
    return lines


_SS_OPEN = [("BEGIN", re.compile(r"\bbegin\b(?!\s+(?:autonomous\s+)?transaction)", re.I)),
            ("IF", re.compile(r"(?<!\bend\s)(?<!\bend)\bif\b(?!\s+(?:not\s+)?exists\b)", re.I)),
            ("FOR", re.compile(r"(?<!\bend\s)\bfor\b(?=[^;]*\bdo\b)", re.I)),
            ("WHILE", re.compile(r"(?<!\bend\s)\bwhile\b", re.I)),
            ("CASE", re.compile(r"\bcase\b", re.I))]
_SS_CLOSE = re.compile(r"\bend\s+(if|for|while|case)\b|\bend\b", re.I)
_SS_DECL = re.compile(r"\bdeclare\s+(\w+)", re.I)
_SS_PARAM = re.compile(r"\b(?:in|out|inout)\s+(\w+)\s", re.I)
_SS_ASSIGN = re.compile(r"(?:^|;|\bbegin\b|\bthen\b|\belse\b|\bdo\b)\s*(\w+)\s*(?:\[[^\]]*\])?\s*=(?!=)", re.I)
_SS_LOOPVAR = re.compile(r"\bfor\s+(\w+)\s+(?:as|in)\b", re.I)
_SS_CURSOR = re.compile(r"\bcursor\s+(\w+)", re.I)
_SS_INTO = re.compile(r"\binto\s+((?:\w+\s*,\s*)*\w+)", re.I)
_SS_USE = re.compile(r"(?<![:\w]):(\w+)")


def sqlscript_errors(text: str) -> list[tuple[int, str]]:
    """Vorsichtige Prüfung von SQLScript: offene/überzählige Blöcke und benutzte :variablen ohne Deklaration."""
    lines = _ss_clean(text)
    out: list[tuple[int, str]] = []
    stack: list[tuple[str, int]] = []
    for no, ln in enumerate(lines, 1):
        events = []
        for kind, rx in _SS_OPEN:
            for m in rx.finditer(ln):
                if kind == "IF" and re.search(r"\b(?:else|end)\s*$", ln[:m.start()], re.I):
                    continue                      # ELSE IF / END IF
                events.append((m.start(), "open", kind))
        for m in _SS_CLOSE.finditer(ln):
            events.append((m.start(), "close", (m.group(1) or "").upper()))
        for _pos, what, kind in sorted(events):
            if what == "open":
                stack.append((kind, no))
                continue
            want = kind or None
            if not stack:
                out.append((no, f"END{' ' + want if want else ''} ohne passenden Anfang"))
                continue
            top, _start = stack[-1]
            if want and top != want:
                out.append((no, f"END {want}, aber offen ist noch {top} aus Zeile {_start}"))
            if not want and top not in ("BEGIN", "CASE"):
                out.append((no, f"END, aber offen ist noch {top} aus Zeile {_start} (fehlt END {top}?)"))
            stack.pop()
    for kind, start in stack:
        out.append((start, f"{kind} wird nicht geschlossen (fehlt END{'' if kind in ('BEGIN', 'CASE') else ' ' + kind}?)"))
    body = "\n".join(lines)
    known = {n.lower() for rx in (_SS_DECL, _SS_PARAM, _SS_ASSIGN, _SS_LOOPVAR, _SS_CURSOR)
             for n in rx.findall(body)}
    for m in _SS_INTO.finditer(body):
        known |= {n.strip().lower() for n in m.group(1).split(",")}
    reported = set()
    for no, ln in enumerate(lines, 1):
        for m in _SS_USE.finditer(ln):
            name = m.group(1).lower()
            if name not in known and name not in reported and not name.isdigit():
                reported.add(name)
                out.append((no, f":{m.group(1)} wird benutzt, ist aber nirgends deklariert (DECLARE, Parameter "
                                "oder Zuweisung)"))
    return sorted(out)[:10]


def check(text: str, dialect: str | None) -> tuple[str, list[tuple[int, str]]] | None:
    """(Werkzeugname, Fehler) für einen SQL-Text im Dialekt; None, wenn nicht prüfbar."""
    if dialect == "hana":
        return "SQLScript-Prüfung", sqlscript_errors(text)
    res = sqlglot_errors(text, dialect)
    return None if res is None else (f"SQL-Syntax ({NAMES.get(dialect or 'sqlite', dialect)})", res)
