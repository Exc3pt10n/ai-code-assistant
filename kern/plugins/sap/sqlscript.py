"""SQLScript (SAP HANA) statisch prüfen, auch in ABAP-Klassen (AMDP).

HANA läuft nicht auf dem Rechner des Nutzers, und einen frei nutzbaren fertigen Parser gibt es nicht. Diese Prüfung
zerlegt den Text in Wörter und folgt dem Aufbau der Prozedur: Blöcke, Anweisungen, Klammern, Variablen. Sie kennt nicht
die ganze Sprache. Gemeldet wird deshalb nur, was HANA sicher ablehnt oder was sicher nicht gemeint war – im Zweifel
nichts. Ob eine Prozedur richtig rechnet, zeigt nur eine echte HANA.
"""
from __future__ import annotations

import difflib
import re
from typing import NamedTuple

from ... import sprache

HINWEIS = (" SQLScript rules: read variables and table variables with a colon (:lv_x, FROM :lt_x), assign without one; "
           "end every statement with a semicolon, also END IF; and END FOR;; write ELSEIF, not ELSE IF; there is no @ "
           "variable, no SELECT without FROM (use FROM DUMMY), and T-SQL/MySQL functions such as ISNULL, "
           "GETDATE, DATEDIFF do not exist (IFNULL, CURRENT_TIMESTAMP, DAYS_BETWEEN).")
HINWEIS_AMDP = (" AMDP rules (METHOD … BY DATABASE PROCEDURE/FUNCTION FOR HDB LANGUAGE SQLSCRIPT): the class needs "
                "INTERFACES if_amdp_marker_hdb, all parameters are passed with VALUE(...), every table, view or AMDP "
                "method used in the body is listed after USING, and the body is SQLScript (semicolons, no ABAP).")


class Tok(NamedTuple):
    art: str        # w Wort, q "Name", s Zeichenkette, n Zahl, v :variable, o Zeichen
    text: str
    zeile: int
    neu: bool       # erstes Wort der Zeile

    @property
    def gross(self) -> str:
        return self.text.upper() if self.art == "w" else self.text if self.art == "o" else ""

    @property
    def name(self) -> str:
        """Name ohne Doppelpunkt und Anführungszeichen, klein geschrieben."""
        return self.text.lstrip(":").strip('"').lower()


_TOK = re.compile(r"""(?P<leer>\s+|--[^\n]*|/\*.*?\*/)
|(?P<s>'(?:''|[^'])*')
|(?P<q>"(?:""|[^"\n])*")
|(?P<sys>::\w+)
|(?P<v>:(?:[^\W\d]|\#)[\w#$]*|:"[^"\n]*")
|(?P<n>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w])|\.\d+)
|(?P<at>@@?\w+)
|(?P<w>(?:[^\W\d]|[#$])[\w#$]*)
|(?P<o>\|\||:=|=>|<=|>=|<>|!=|==|\.\.|->|.)""", re.S | re.X)


def zerlegen(text: str, ab: int = 1, abap: bool = False) -> tuple[list[Tok], list[tuple[int, str]]]:
    """Text in Wörter zerlegen. In AMDP sind Zeilen, die mit * beginnen, Kommentare."""
    if abap:
        text = re.sub(r"(?m)^\*(?!/)[^\n]*", "", text)
        # ABAP-Kommentar mit " am Zeilenende: kommt in öffentlichem Code vor, deshalb überlesen statt melden
        text = re.sub(r'(?m)(^|[ \t])"[ \t][^\n]*', r"\1", text)
    toks: list[Tok] = []
    fehler: list[tuple[int, str]] = []
    zeile, neu, rest = ab, True, 0
    for m in _TOK.finditer(text):
        art, s = m.lastgroup, m.group(0)
        if rest == zeile and "\n" not in s:
            continue                          # Rest der Zeile nach einem ABAP-Kommentar mit "
        if art == "leer":
            if "\n" in s:
                zeile += s.count("\n")
                neu = True
            continue
        if art == "o" and s == "'":
            fehler.append((zeile, sprache.t("Zeichenkette wird nicht geschlossen (fehlt ')")))
            break
        if art == "o" and s == '"':
            if abap:
                rest = zeile
                continue
            fehler.append((zeile, sprache.t("Anführungszeichen \" wird nicht geschlossen")))
            break
        if art == "o" and text.startswith("/*", m.start()):
            fehler.append((zeile, sprache.t("Kommentar /* wird nicht geschlossen")))
            break
        if art == "v" and toks and toks[-1].art in ("w", "q") and not text[m.start() - 1].isspace():
            art = "sys"                       # bibliothek:funktion, keine Variable
        toks.append(Tok(art, s, zeile, neu))
        zeile += s.count("\n")
        neu = False
    return toks, fehler


# Wörter mit fester Bedeutung: nie als Tippfehler, Name oder Spalte deuten
_WOERTER = frozenset("""
SELECT FROM WHERE GROUP BY ORDER HAVING UNION ALL INTERSECT EXCEPT MINUS DISTINCT TOP LIMIT OFFSET TOTAL ROWCOUNT AS ON
JOIN INNER LEFT RIGHT FULL OUTER CROSS LATERAL NATURAL MANY ONE EXACT CASE WHEN THEN ELSE END AND OR NOT NULL IS IN
EXISTS BETWEEN LIKE LIKE_REGEXPR ESCAPE FLAG OF ANY SOME ASC DESC NULLS FIRST LAST COLLATE WITH RECURSIVE HINT RANGE
RESTRICTION OVER PARTITION ROWS ROW UNBOUNDED PRECEDING FOLLOWING CURRENT GROUPING SETS ROLLUP CUBE BEST SUBTOTAL
BALANCE TEXT_FILTER STRUCTURED RESULT PREFIX MULTIPLE RESULTSETS FOR UPDATE SHARE LOCK IGNORE LOCKED WAIT NOWAIT JSON
XML TABLESAMPLE SYSTEM BERNOULLI TIME SYSTEM_TIME APPLICATION_TIME INSERT UPSERT REPLACE INTO VALUES DEFAULT SET DELETE
MERGE USING MATCHED TRUNCATE TABLE PRIMARY KEY CREATE ALTER DROP COLUMN LOCAL GLOBAL TEMPORARY VIEW INDEX UNIQUE LIKE
DATA NO PROCEDURE FUNCTION LIBRARY LANGUAGE SQLSCRIPT SQL SECURITY INVOKER DEFINER READS SCHEMA RETURNS RETURN BEGIN IF
ELSEIF WHILE LOOP DO DECLARE CONSTANT CURSOR OPEN CLOSE FETCH BREAK CONTINUE CALL EXEC EXECUTE IMMEDIATE BULK COLLECT EXIT
HANDLER SQLEXCEPTION SQLWARNING FOUND CONDITION SQL_ERROR_CODE SIGNAL RESIGNAL MESSAGE_TEXT COMMIT ROLLBACK SAVEPOINT
AUTONOMOUS TRANSACTION PARALLEL SEQUENTIAL EXECUTION REVERSE ARRAY UNNEST ORDINALITY SEARCH AUTO SEARCHABLE HOLD WITHOUT
OUT INOUT PUBLIC PRIVATE VARIABLE HEADER ONLY ENCRYPTION OVERVIEW PARAMETERS PLACEHOLDER OVERRIDING USER VALUE FILTER
WITHIN LEADING TRAILING BOTH DUMMY SESSION_USER CURRENT_USER CURRENT_SCHEMA CURRENT_DATE CURRENT_TIME CURRENT_TIMESTAMP
CURRENT_UTCDATE CURRENT_UTCTIME CURRENT_UTCTIMESTAMP CURRENT_CONNECTION CURRENT_LINE_NUMBER
CURRENT_OBJECT_NAME CURRENT_OBJECT_SCHEMA SYSUUID TRUE FALSE UNKNOWN DETERMINISTIC DO IMPORT EXPORT PATH EDGE VERTEX
GRAPH WORKSPACE OPENCYPHER_TABLE MATCHING START STOP STEP UNLOAD LOAD PERSISTENT MEMORY COMMENT ASSOCIATION TO CHECK
OPTION STRUCTURED PRIVILEGE CACHE STATIC DYNAMIC RETENTION TRIGGER BEFORE AFTER EACH REFERENCING STATEMENT INSTEAD NEW
OLD ROWTYPE TYPE ADD MODIFY GENERATED ALWAYS IDENTITY CONSTRAINT FOREIGN REFERENCES GRANT REVOKE USE PORTION INVALID
RENAME SYNONYM SEQUENCE INCREMENT CONNECT ABSTRACT SQL_CACHE EMPTY OCCURRENCE FREQUENCY FILL ERROR NESTED COLUMNS
WINDOW ROUTE SERIES EXPLAIN PLAN USER PASSWORD ROLE AT ZONE CONDITIONAL WRAPPER KEEP QUOTES SCALAR PASSING ANALYTIC
RETURNING DEFERRED INITIALLY IMMEDIATELY VALIDATED ENFORCED ACTIVE INACTIVE LOB LOCATION REMOTE SOURCE VIRTUAL
""".split())
_SKALAR = frozenset("""
INT INTEGER TINYINT SMALLINT BIGINT DECIMAL DEC SMALLDECIMAL NUMERIC REAL FLOAT DOUBLE BOOLEAN VARCHAR NVARCHAR CHAR
NCHAR CHARACTER ALPHANUM SHORTTEXT TEXT CLOB NCLOB BLOB BINARY VARBINARY DATE TIME TIMESTAMP SECONDDATE DAYDATE
SECONDTIME LONGDATE ST_GEOMETRY ST_POINT BINTEXT FIXED FIXED8 FIXED12 FIXED16 HALF_VECTOR REAL_VECTOR
""".split())
_ANFANG = frozenset("""
SELECT WITH INSERT UPSERT REPLACE UPDATE DELETE MERGE TRUNCATE CALL EXEC EXECUTE SIGNAL RESIGNAL RETURN BREAK CONTINUE
OPEN CLOSE FETCH COMMIT ROLLBACK SAVEPOINT CREATE DROP ALTER SET LOCK DECLARE IF FOR WHILE LOOP BEGIN END ELSE ELSEIF USING
IMPORT EXPORT GRANT REVOKE UNLOAD LOAD COMMENT RENAME REFRESH VALIDATE EXPLAIN TRACE PUBLIC PRIVATE FUNCTION PROCEDURE
VARIABLE CONSTANT DO RECOMPILE CONNECT ANNOTATE BACKUP NULL
""".split())
_KLAUSEL = ("SELECT", "FROM", "WHERE", "GROUP", "ORDER", "HAVING", "JOIN", "INNER", "LEFT", "UNION", "INTO", "VALUES",
            "INSERT", "UPDATE", "DELETE", "BETWEEN", "LIKE", "LIMIT", "DISTINCT", "WHEN", "THEN")
# Funktionen anderer Datenbanken, die HANA nicht kennt, und was dort stattdessen gilt
_FREMD = {"ISNULL": "IFNULL", "GETDATE": "CURRENT_TIMESTAMP", "GETUTCDATE": "CURRENT_UTCTIMESTAMP",
          "DATEADD": "ADD_DAYS / ADD_MONTHS", "DATE_ADD": "ADD_DAYS / ADD_MONTHS", "DATE_SUB": "ADD_DAYS / ADD_MONTHS",
          "DATEDIFF": "DAYS_BETWEEN", "DATE_DIFF": "DAYS_BETWEEN", "DATEPART": "YEAR / MONTH / EXTRACT",
          "CHARINDEX": "LOCATE", "INSTRB": "LOCATE", "LEN": "LENGTH", "DATE_FORMAT": "TO_VARCHAR",
          "STR_TO_DATE": "TO_DATE", "GROUP_CONCAT": "STRING_AGG", "IIF": "CASE WHEN", "CURDATE": "CURRENT_DATE",
          "NEWID": "SYSUUID", "PATINDEX": "LOCATE_REGEXPR", "TRY_CAST": "CAST", "TRY_CONVERT": "CAST"}
_AGG = frozenset(("SUM", "COUNT", "MIN", "MAX", "AVG", "STRING_AGG", "STDDEV", "VAR", "MEDIAN"))


def _wert_ende(t: Tok) -> bool:
    """Kann mit diesem Wort ein Ausdruck oder Name enden?"""
    return (t.art in "sqnv" or t.art in ("sys", "at") or t.text in (")", "]")
            or (t.art == "w" and (t.gross not in _WOERTER or t.gross in ("END", "NULL", "DUMMY"))))


def _name(t: Tok) -> bool:
    return t.art == "q" or (t.art == "w" and t.gross not in _WOERTER)


class _Abbruch(Exception):
    """Der Aufbau ist hier nicht mehr klar – nichts weiter raten."""


class _Leser:
    def __init__(self, toks: list[Tok], fehler: list[tuple[int, str]], abap: bool = False):
        self.t, self.i, self.fehler, self.abap = toks, 0, fehler, abap
        self.tabellen: set[str] = set()       # Tabellenvariablen
        self.skalare: set[str] = set()
        self.bekannt: set[str] = set()        # alles, was mit :name gelesen werden darf
        self.cte: set[str] = set()
        self.aliase: set[str] = set()
        self.nur_lesen = False
        self.unklar = False                   # Parameter unbekannt: keine Aussage über nicht deklarierte Namen
        self._vorab()

    def melde(self, zeile: int, text: str) -> None:
        self.fehler.append((zeile, text))

    def da(self, k: int = 0) -> Tok | None:
        return self.t[self.i + k] if 0 <= self.i + k < len(self.t) else None

    def g(self, k: int = 0) -> str:
        t = self.da(k)
        return t.gross if t else ""

    # ------------------------------------------------ Namen sammeln (großzügig, unabhängig vom Aufbau)
    def _vorab(self) -> None:
        t = self.t
        for i, x in enumerate(t):
            n1 = t[i + 1] if i + 1 < len(t) else None
            g = x.gross
            if x.art in ("w", "q") and n1 is not None and n1.gross == "AS" and i + 2 < len(t) and t[i + 2].text == "(":
                self.cte.add(x.name)
            if x.text == ")" and n1 is not None and n1.gross == "AS" and i + 2 < len(t) and t[i + 2].text == "(":
                k = self._auf(i)              # WITH a (spalte, …) AS (
                if k > 0:
                    self.cte.add(t[k - 1].name)
            if g == "AS" and n1 is not None:
                self.aliase.add(n1.name)
            if g == "DECLARE":
                k = i + 1
                while k < len(t) and t[k].art in ("w", "q"):
                    if t[k].gross == "CURSOR":
                        k += 1
                        continue
                    self.bekannt.add(t[k].name)
                    if k + 1 < len(t) and t[k + 1].text == ",":
                        k += 2
                        continue
                    typ = t[k + 1].gross if k + 1 < len(t) else ""
                    if typ == "CONSTANT" and k + 2 < len(t):
                        typ = t[k + 2].gross
                    if typ in _SKALAR and not (k + 2 < len(t) and t[k + 2].gross == "ARRAY"):
                        self.skalare.add(t[k].name)
                    elif typ == "TABLE":
                        self.tabellen.add(t[k].name)
                    break
            elif g in ("IN", "OUT", "INOUT", "CURSOR", "VARIABLE", "CONSTANT", "FOR") and n1 is not None:
                self.bekannt.add(n1.name)
            elif g == "INTO":
                k = i + 1
                while k < len(t) and (t[k].art in ("w", "q", "v", "n") or t[k].text in ",[].") \
                        and t[k].gross not in ("FROM", "VALUES", "SELECT"):
                    self.bekannt.add(t[k].name)
                    k += 1
            elif g == "CALL":
                k = i + 1
                while k < len(t) and t[k].text != ";":
                    if t[k].art in ("w", "q", "v"):
                        self.bekannt.add(t[k].name)
                    k += 1
            elif x.text in ("=", ":=") and i:
                k = i - 1
                if t[k].text == "]":
                    while k > 0 and t[k].text != "[":
                        k -= 1
                    k -= 1
                while k > 1 and t[k - 1].text == "." and t[k].art in ("w", "q"):
                    k -= 2
                    if t[k].text == "]":
                        while k > 0 and t[k].text != "[":
                            k -= 1
                        k -= 1
                if t[k].text == ")":          # (a, b) = funktion(…)
                    j = self._auf(k)
                    if j >= 0 and self._beginn(j):
                        self.bekannt |= {y.name for y in t[j:k] if y.art in ("w", "q")}
                elif k >= 0 and t[k].art in ("w", "q") and self._beginn(k):
                    self.bekannt.add(t[k].name)
                    if n1 is not None and n1.gross in ("SELECT", "WITH") and k == i - 1:
                        self.tabellen.add(t[k].name)

    def _auf(self, k: int) -> int:
        tiefe = 0
        while k >= 0:
            if self.t[k].text == ")":
                tiefe += 1
            elif self.t[k].text == "(":
                tiefe -= 1
                if tiefe == 0:
                    return k
            k -= 1
        return -1

    def _beginn(self, k: int) -> bool:
        """Steht an dieser Stelle der Anfang einer Anweisung? (Fehlendes Semikolon davor: Zeilenanfang nach einem Wert)"""
        if k == 0:
            return True
        v = self.t[k - 1]
        return (v.text == ";" or v.gross in ("BEGIN", "THEN", "ELSE", "DO", "EXECUTION", "TRANSACTION", "SQLEXCEPTION", "LOOP")
                or (self.t[k].neu and _wert_ende(v)))

    # ------------------------------------------------ Aufbau
    def parameter(self) -> list[Tok]:
        """(IN a INTEGER, OUT b TABLE (…)) ab der offenen Klammer lesen, zurück kommen die OUT-Parameter."""
        tiefe, start = 0, True
        ausgaben: list[Tok] = []
        while self.da() is not None:
            x = self.da()
            if x.text == "(":
                tiefe += 1
                self.i += 1
                continue
            if x.text == ")":
                tiefe -= 1
                self.i += 1
                if tiefe == 0:
                    return ausgaben
                continue
            if x.text == ";":
                self.melde(x.zeile, sprache.t("Klammer der Parameterliste wird nicht geschlossen"))
                raise _Abbruch
            if tiefe == 1 and x.text == ",":
                start = True
            elif tiefe == 1 and start:
                start = False
                aus = x.gross == "OUT"
                if x.gross in ("IN", "OUT", "INOUT"):
                    self.i += 1
                    x = self.da() or x
                if aus:
                    ausgaben.append(x)
                if x.art in ("w", "q"):
                    self.bekannt.add(x.name)
                    typ = self.da(1)
                    if typ is not None and typ.gross in _SKALAR and self.g(2) != "ARRAY":
                        self.skalare.add(x.name)
                    elif typ is not None and (typ.gross == "TABLE" or typ.art == "q"):
                        self.tabellen.add(x.name)
            self.i += 1
        return ausgaben

    def routine(self) -> None:
        """PROCEDURE/FUNCTION/LIBRARY/TRIGGER: Kopf bis BEGIN lesen, dann den Block."""
        kopf = self.da()
        art = kopf.gross
        self.i += 1
        while self.da() is not None and self.da().text not in ("(", ";") and self.g() not in ("AS", "RETURNS", "LANGUAGE",
                                                                                          "BEGIN", "BEFORE", "AFTER"):
            self.i += 1
        ausgaben = self.parameter() if self.da() is not None and self.da().text == "(" else []
        nur_lesen = tabelle = False
        offen: list[Tok] = []
        while self.da() is not None and self.g() != "BEGIN":
            x = self.da()
            if x.text == "(":
                offen.append(x)
            elif x.text == ")" and offen:
                offen.pop()
            elif offen and x.gross == "LANGUAGE":
                self.melde(offen[-1].zeile, sprache.t("Klammer {0} wird nicht geschlossen", "("))
                raise _Abbruch
            if x.gross == "LANGUAGE" and self.g(1) not in ("SQLSCRIPT", ""):
                self.andere_sprache()
                return
            if x.gross == "READS" and self.g(1) == "SQL":
                nur_lesen = True
            if x.gross == "RETURNS":
                tabelle = self.g(1) == "TABLE"
                if not tabelle:               # RETURNS summe DECIMAL(…): Rückgabevariable
                    k = 1
                    while self.da(k) is not None and self.g(k) not in ("LANGUAGE", "AS", "BEGIN", "SQL", "READS"):
                        if self.da(k).art in ("w", "q"):
                            self.bekannt.add(self.da(k).name)
                        k += 1
            if x.gross == "HEADER" and self.g(1) == "ONLY":
                self.bis_semikolon()
                return
            if x.gross in ("AS", "") and (x.gross == "AS" or x.text == ";") and self.da(1) is not None \
                    and self.da(1).art in ("w", "q"):
                self.bekannt.add(self.da(1).name)   # AS lv_x INTEGER; BEGIN: Variablen vor dem Block
            if x.gross in ("CREATE", "ALTER"):
                break
            self.i += 1
        if self.g() != "BEGIN":
            if art in ("PROCEDURE", "FUNCTION"):
                self.melde(kopf.zeile, sprache.t("{0} ohne BEGIN … END", art))
            raise _Abbruch
        alt, self.nur_lesen = self.nur_lesen, nur_lesen or (art == "FUNCTION")
        von = self.i
        self.block()
        self.nur_lesen = alt
        namen = {x.name for x in self.t[von:self.i]}
        for x in ausgaben:
            if self.i - von > 4 and x.name not in namen:
                self.melde(x.zeile, sprache.t("Ausgabeparameter {0} bekommt nirgends einen Wert", x.text))
        if art == "FUNCTION" and tabelle and not any(x.gross == "RETURN" for x in self.t[von:self.i]):
            self.melde(kopf.zeile, sprache.t("Tabellenfunktion ohne RETURN"))

    def andere_sprache(self) -> None:
        """R, GRAPH …: bis zur nächsten Prozedur überspringen. Die Variablen dort sind uns unbekannt."""
        self.unklar = True
        while self.da() is not None:
            self.i += 1
            if self.g() in ("CREATE", "ALTER") and self.t[self.i - 1].text == ";" and (
                    self.g(1) in ("OR", "PROCEDURE", "FUNCTION", "TABLE", "COLUMN", "VIEW")):
                return

    def bis_semikolon(self) -> None:
        while self.da() is not None and self.da().text != ";":
            self.i += 1
        self.i += 1

    def block(self) -> None:
        start = self.da()
        self.i += 1
        if self.g() in ("SEQUENTIAL", "PARALLEL", "AUTONOMOUS"):
            self.i += 2
        self.anweisungen("BEGIN", start.zeile, ("END",))
        self.i += 1                           # END
        if self.g() in ("PROCEDURE", "FUNCTION") and (self.da(1) is None or self.da(1).text == ";"):
            self.melde(self.da().zeile, sprache.t("END {0} gibt es in SQLScript nicht. Der Block endet nur mit END", self.g()))
            self.i += 1

    def anweisungen(self, offen: str, zeile: int, ende: tuple[str, ...]) -> None:
        """Anweisungen lesen, bis eines der Schlusswörter kommt (es bleibt stehen)."""
        while True:
            x = self.da()
            if x is None:
                if offen:
                    self.melde(zeile, sprache.t("{0} wird nicht geschlossen (fehlt END{1}?)", offen,
                                                "" if offen == "BEGIN" else " " + offen))
                    raise _Abbruch
                return
            g = x.gross
            if g in ("END", "ELSE", "ELSEIF"):
                nach = self.g(1) if g == "END" else ""
                nach = nach if nach in ("IF", "FOR", "WHILE", "LOOP") else ""
                if g in ende and (g != "END" or nach == ("" if offen == "BEGIN" else offen)):
                    return
                if not offen:
                    self.melde(x.zeile, sprache.t("END{0} ohne passenden Anfang", " " + nach if nach else "")
                               if g == "END" else sprache.t("{0} ohne passendes IF", g))
                elif g != "END":
                    self.melde(x.zeile, sprache.t("{0} ohne passendes IF", g))
                elif nach:
                    self.melde(x.zeile, sprache.t("END {0}, aber offen ist noch {1} aus Zeile {2}", nach, offen, zeile))
                else:
                    self.melde(x.zeile, sprache.t("END, aber offen ist noch {0} aus Zeile {1} (fehlt END {0}?)",
                                                  offen, zeile))
                raise _Abbruch
            self.anweisung()

    def semikolon(self, nach: str) -> None:
        x = self.da()
        if x is not None and x.text == ";":
            self.i += 1
        elif x is not None and x.gross != "END" or (x is not None and nach != "END"):
            self.melde(self.t[self.i - 1].zeile, sprache.t("Semikolon nach {0} fehlt", nach))

    def bedingung(self, bis: str, wort: str) -> None:
        """Ausdruck bis THEN bzw. DO lesen."""
        start, faelle = self.i, 0
        while True:
            x = self.da()
            if x is None or x.text == ";" or (x.gross in ("BEGIN", "END IF") and not faelle):
                self.melde(self.t[start - 1].zeile, sprache.t("{0} ohne {1}", wort, bis))
                raise _Abbruch
            if x.gross == "CASE":
                faelle += 1
            elif x.gross == "END" and faelle:
                faelle -= 1
            elif x.gross == bis and not faelle:
                break
            self.i += 1
        self.pruefe(self.t[start:self.i], bedingung=True)
        self.i += 1

    def anweisung(self) -> None:
        x = self.da()
        g = x.gross
        if x.art == "at" and self.da(1) is not None and self.da(1).text == "(":
            self.i += 1                       # @Test(…) vor einer Prozedur
            tiefe = 0
            while self.da() is not None:
                tiefe += {"(": 1, ")": -1}.get(self.da().text, 0)
                self.i += 1
                if not tiefe:
                    break
        elif x.text == ";":
            self.i += 1
        elif g == "BEGIN":
            self.block()
            self.semikolon("END")
        elif g == "IF":
            self.i += 1
            self.bedingung("THEN", "IF")
            sonst = False
            while True:
                self.anweisungen("IF", x.zeile, ("END",) if sonst else ("END", "ELSE", "ELSEIF"))
                if self.g() == "END":
                    break
                if self.g() == "ELSEIF":
                    self.i += 1
                    self.bedingung("THEN", "ELSEIF")
                else:
                    sonst = True
                    self.i += 1
            self.i += 2
            self.semikolon("END IF")
        elif g in ("FOR", "WHILE"):
            self.i += 1
            self.bedingung("DO", g)
            self.anweisungen(g, x.zeile, ("END",))
            self.i += 2
            self.semikolon("END " + g)
        elif g == "LOOP":
            self.i += 1
            self.anweisungen(g, x.zeile, ("END",))
            self.i += 2
            self.semikolon("END LOOP")
        elif g == "DECLARE" and self.g(1) in ("EXIT", "CONTINUE") and self.g(2) == "HANDLER":
            self.i += 4                       # DECLARE EXIT HANDLER FOR
            while self.da() is not None and (self.g() in ("SQLEXCEPTION", "SQLWARNING", "NOT", "FOUND", "SQL_ERROR_CODE")
                                             or self.da().art == "n" or self.da().text == ","
                                             or self.t[self.i - 1].text == ","
                                             or self.t[self.i - 1].gross == "FOR"):
                self.i += 1
            self.anweisung()
        elif g in ("PUBLIC", "PRIVATE", "DECLARE") and self.g(1) in ("FUNCTION", "PROCEDURE"):
            self.i += 1
            self.routine()
            self.semikolon("END")
        elif g in ("PROCEDURE", "FUNCTION"):
            self.routine()
            self.semikolon("END")
        else:
            self.einfach()

    def einfach(self) -> None:
        """Eine Anweisung bis zum Semikolon."""
        start, tiefe, faelle = self.i, 0, 0
        while True:
            x = self.da()
            if x is None or x.text == ";":
                break
            if x.text in "([":
                tiefe += 1
            elif x.text in (")", "]"):
                tiefe -= 1
            g = x.gross
            punkt = self.i > start and self.t[self.i - 1].text == "."
            if g == "CASE" and not punkt:
                faelle += 1
            elif g == "END" and not punkt:
                if not faelle:
                    break
                faelle -= 1
            elif g == "ELSEIF" or (g == "ELSE" and not faelle):
                break
            n = self.da(1)
            if self.abap and x.text == "." and (n is None or n.neu) and not x.neu:
                self.melde(x.zeile, sprache.t("Anweisung endet mit einem Punkt. SQLScript braucht ein Semikolon"))
                self.pruefe(self.t[start:self.i])
                self.i += 1
                return
            self.i += 1
        teil = self.t[start:self.i]
        if teil:
            self.pruefe(teil)
        x = self.da()
        if x is not None and x.text == ";":
            self.i += 1
        elif teil and (x is not None or self.abap):
            self.melde(teil[-1].zeile, sprache.t("Semikolon am Ende der Anweisung fehlt"))
        elif not teil:
            self.i += 1

    # ------------------------------------------------ eine Anweisung oder Bedingung
    def pruefe(self, s: list[Tok], bedingung: bool = False) -> None:
        if not s:
            return
        vorher = len(self.fehler)
        if not bedingung:
            self._anfang(s)
        self._klammern(s)
        if len(self.fehler) > vorher:
            return                            # Folgefehler vermeiden
        self._folge(s, bedingung)
        if len(self.fehler) > vorher:
            return
        self._abfragen(s)
        self._variablen(s)

    def _anfang(self, s: list[Tok]) -> None:
        x = s[0]
        g = x.gross
        n = s[1] if len(s) > 1 else None
        if self.nur_lesen and g in ("INSERT", "UPDATE", "DELETE", "UPSERT", "MERGE", "TRUNCATE"):
            if not any(t.text.startswith("#") or t.art == "v" and t.name in self.tabellen for t in s[1:4]):
                self.melde(x.zeile, sprache.t("{0} ist hier nicht erlaubt, die Prozedur oder Funktion darf nur lesen", g))
            return
        if x.art != "w" or g in _ANFANG or n is not None and (n.text in ("=", ":=", ".", "[", "(", ",") or n.art == "sys"):
            return
        aehnlich = difflib.get_close_matches(g, sorted(_ANFANG), 1, 0.75)
        if aehnlich:
            self.melde(x.zeile, sprache.t("{0} ist kein SQLScript-Befehl. Gemeint ist wohl {1}", x.text, aehnlich[0]))
        elif n is not None and g not in _WOERTER:
            self.melde(x.zeile, sprache.t("„{0} {1}“ ist keine gültige SQLScript-Anweisung", x.text, n.text[:30]))

    def _klammern(self, s: list[Tok]) -> None:
        offen: list[Tok] = []
        for i, x in enumerate(s):
            if x.text in ("(", "["):
                offen.append(x)
            elif x.text in (")", "]"):
                if not offen or (offen[-1].text == "(") != (x.text == ")"):
                    self.melde(x.zeile, sprache.t("Klammer {0} ohne passende offene Klammer", x.text))
                    return
                offen.pop()
        if offen:
            self.melde(offen[-1].zeile, sprache.t("Klammer {0} wird nicht geschlossen", offen[-1].text))

    def _folge(self, s: list[Tok], bedingung: bool) -> None:
        """Was nebeneinander steht: Kommas, fehlende Semikolons, vertippte Schlüsselwörter, fremde Schreibweisen."""
        erstes = s[0].gross
        zuweisung = len(s) > 1 and s[1].text in ("=", ":=")
        mit = any(x.gross == "WITH" for x in s)
        tiefe = 0
        for i, x in enumerate(s):
            v = s[i - 1] if i else None
            n = s[i + 1] if i + 1 < len(s) else None
            g = x.gross
            if x.text in ("(", "["):
                tiefe += 1
            elif x.text in (")", "]"):
                tiefe -= 1
            if x.art == "at":
                self.melde(x.zeile, sprache.t("{0}: Variablen mit @ gibt es in SQLScript nicht. Deklarieren mit DECLARE "
                                              "name, lesen mit :name", x.text))
                return
            if x.text == "==":
                self.melde(x.zeile, sprache.t("== gibt es in SQLScript nicht, verglichen wird mit ="))
                return
            if self.abap and x.text == "~" and v is not None and _wert_ende(v):
                self.melde(x.zeile, sprache.t("~ ist ABAP SQL. In SQLScript trennt ein Punkt Tabelle und Spalte"))
                return
            if x.text == "," and (n is None or n.text in (")", ",") or n.gross in ("FROM", "WHERE", "GROUP", "ORDER",
                                                                                 "HAVING", "UNION", "INTO")):
                # Eine Spalte darf „from“ nicht heißen, nach dem Komma fehlt also etwas
                self.melde(x.zeile, sprache.t("Komma zu viel vor {0}", n.text if n is not None else sprache.t("dem Ende")))
                return
            if g in _FREMD and n is not None and n.text == "(" and (v is None or v.text != ".") \
                    and v is not None and v.gross not in ("FUNCTION", "TABLE", "INTO"):
                self.melde(x.zeile, sprache.t("{0}() gibt es in HANA nicht. Dort heißt es {1}", g, _FREMD[g]))
                return
            if v is None or bedingung and tiefe:
                continue
            if not bedingung and tiefe == 0 and _wert_ende(v) and x.art in ("w", "q"):
                neue = False
                if _name(x) and g not in _SKALAR and n is not None and n.text in ("=", ":="):
                    danach = s[i + 2].gross if i + 2 < len(s) else ""
                    neue = x.neu or danach in ("SELECT", "WITH") or n.text == ":="
                elif x.neu and g in ("DECLARE", "WHILE", "CALL", "EXEC", "IF", "TRUNCATE", "COMMIT", "RETURN", "BREAK",
                                     "SIGNAL", "RESIGNAL", "OPEN", "CLOSE", "FETCH", "INSERT", "UPSERT", "UPDATE",
                                     "DELETE", "MERGE") and erstes not in ("CREATE", "ALTER", "DROP", "GRANT", "VIEW"):
                    neue = True
                elif x.neu and g == "SELECT" and not mit and (zuweisung or erstes == "SELECT"):
                    neue = True
                if neue:
                    self.melde(v.zeile, sprache.t("Semikolon vor „{0}“ in Zeile {1} fehlt", x.text, x.zeile))
                    return
            if erstes in ("CREATE", "ALTER", "DROP", "GRANT", "REVOKE", "IMPORT", "EXPORT", "COMMENT", "SET", "CALL",
                          "TABLE", "COLUMN", "DECLARE", "TYPE", "ROW") and not any(y.gross == "SELECT" for y in s[:i]):
                continue
            if x.art == "w" and g not in _WOERTER and n is not None and v.text != ".":
                if (v.text in ("=", ":=", "(") or v.gross in ("RETURN", "UNION", "ALL", "EXCEPT", "INTERSECT", "FOR")) \
                        and (n.art in ("w", "q", "s", "n", "v") or n.text == "*") \
                        and (n.gross not in _WOERTER or n.gross in ("DISTINCT", "TOP", "CASE") or n.text == "*") \
                        and difflib.SequenceMatcher(None, g, "SELECT").ratio() > 0.8 \
                        and any(y.gross == "FROM" for y in s[i:]):
                    self.melde(x.zeile, sprache.t("{0} ist kein Schlüsselwort. Gemeint ist wohl {1}", x.text, "SELECT"))
                    return
                if _wert_ende(v) and v.gross != "END" and (n.text == "(" or n.gross in ("NOT", "CASE", "EXISTS")) \
                        and difflib.get_close_matches(g, ("WHERE", "HAVING"), 1, 0.8):
                    self.melde(x.zeile, sprache.t("{0} ist kein Schlüsselwort. Gemeint ist wohl {1}", x.text,
                                                  "WHERE" if g[:1] == "W" else "HAVING"))
                    return
                stern = v.text == "*" and i > 1 and s[i - 2].gross in ("SELECT", "DISTINCT", ".")
                if (_wert_ende(v) or stern) and v.gross != "END" and (n.art in ("w", "q", "s", "n", "v") or n.text == "*") \
                        and (n.art != "w" or n.gross not in _WOERTER or n.gross == "BY"):
                    passt = difflib.get_close_matches(g, _KLAUSEL, 1, 0.74)
                    if passt:
                        self.melde(x.zeile, sprache.t("{0} ist kein Schlüsselwort. Gemeint ist wohl {1}", x.text, passt[0]))
                        return
                if v.gross in ("LEFT", "RIGHT", "INNER", "OUTER", "FULL", "CROSS") and n.text not in ("(", ".") \
                        and difflib.get_close_matches(g, ("JOIN", "OUTER"), 1, 0.74):
                    self.melde(x.zeile, sprache.t("{0} ist kein Schlüsselwort. Gemeint ist wohl {1}", x.text, "JOIN"))
                    return
        if not bedingung and s[-1].art == "o" and s[-1].text in ("=", ":=", "+", "-", "/", "||", "<", ">", "<=", ">=", "<>",
                                                               "!=") \
                or s[-1].gross in ("AND", "OR", "WHERE", "FROM", "BY", "HAVING", "JOIN", "SELECT", "UNION", "INTO"):
            self.melde(s[-1].zeile, sprache.t("Nach „{0}“ fehlt etwas", s[-1].text))

    def _abfragen(self, s: list[Tok]) -> None:
        """Jedes SELECT für sich: fehlt FROM, fehlt GROUP BY?"""
        for i, x in enumerate(s):
            if x.gross != "SELECT" or (i and s[i - 1].text == "."):
                continue
            tiefe, k, teile, liste = 0, i + 1, [[]], True
            klauseln = set()
            while k < len(s):
                y = s[k]
                if y.text in ("(", "["):
                    tiefe += 1
                elif y.text in (")", "]"):
                    tiefe -= 1
                    if tiefe < 0:
                        break
                elif tiefe == 0 and y.gross in ("UNION", "INTERSECT", "EXCEPT", "MINUS"):
                    break
                elif tiefe == 0 and y.gross in ("FROM", "INTO", "WHERE", "GROUP", "HAVING") and s[k - 1].text != ".":
                    klauseln.add(y.gross)
                    liste = False
                if liste:
                    if tiefe == 0 and y.text == ",":
                        teile.append([])
                    else:
                        teile[-1].append(y)
                k += 1
            if "FROM" not in klauseln:
                self.melde(x.zeile, sprache.t("SELECT ohne FROM. Ohne Tabelle braucht HANA FROM DUMMY"))
                return
            if "GROUP" in klauseln:
                continue
            summe = spalte = None
            for p in teile:
                if p and p[0].gross in ("DISTINCT", "ALL"):
                    p = p[1:]
                if not p:
                    continue
                if p[0].gross in _AGG and len(p) > 1 and p[1].text == "(" and not any(y.gross == "OVER" for y in p):
                    summe = summe or p[0]
                    continue
                q = p[2:] if len(p) > 2 and p[1].text == "." else p
                if _name(p[0]) and _name(q[0]) and (len(q) == 1 or q[1].gross == "AS" or len(q) == 2 and _name(q[1])) \
                        and p[0].gross not in _WOERTER:
                    spalte = spalte or q[0]
            if summe and spalte:
                self.melde(spalte.zeile, sprache.t("Spalte {0} steht neben {1}(), aber GROUP BY fehlt", spalte.text,
                                                   summe.gross))
                return

    def _variablen(self, s: list[Tok]) -> None:
        """Tabellenvariablen, denen in einer Abfrage der Doppelpunkt fehlt. (Einfache Variablen nimmt HANA in vielen
        Abfragen auch ohne an, das zeigt laufender öffentlicher Code.)"""
        if s[0].gross in ("DELETE", "TRUNCATE", "CREATE", "ALTER", "DROP") and not any(x.gross == "SELECT" for x in s):
            return
        ab = next((i for i, x in enumerate(s) if x.gross in ("SELECT", "WHERE")), None)
        if ab is None:
            return
        for i in range(ab, len(s)):
            x, v = s[i], s[i - 1] if i else None
            n = s[i + 1] if i + 1 < len(s) else None
            if v is None or x.art not in ("w", "q") or (n is not None and n.text in (".", "(", "=>")):
                continue
            if v.gross in ("FROM", "JOIN") and x.name in self.tabellen and x.name not in self.cte:
                self.melde(x.zeile, sprache.t("Tabellenvariable {0} ohne Doppelpunkt, gelesen wird mit :{0}", x.text))
                return

    # ------------------------------------------------ ganzer Text
    def unbekannte(self) -> None:
        gemeldet = set()
        for i, x in enumerate(self.t):
            if x.art == "v" and x.name not in self.bekannt and x.name not in gemeldet:
                gemeldet.add(x.name)
                self.melde(x.zeile, sprache.t(":{0} wird benutzt, ist aber nirgends deklariert (DECLARE, Parameter oder "
                                              "Zuweisung)", x.text.lstrip(":").strip('"')))

    def datei(self) -> None:
        """Eine Datei mit Prozeduren, Funktionen und einzelnen Anweisungen."""
        while self.da() is not None:
            k = 0
            while self.g(k) in ("CREATE", "ALTER", "OR", "REPLACE"):
                k += 1
            if self.g(k) in ("PROCEDURE", "FUNCTION", "LIBRARY", "TRIGGER"):
                self.i += k
                self.routine()
                if self.da() is not None and self.da().text == ";":
                    self.i += 1
            elif self.g() == "DO" and (self.g(1) == "BEGIN" or self.da(1) is not None and self.da(1).text == "("):
                self.i += 1
                if self.da().text == "(":
                    self.parameter()
                while self.da() is not None and self.g() != "BEGIN":
                    if self.g() == "LANGUAGE" and self.g(1) != "SQLSCRIPT":
                        self.andere_sprache()
                        break
                    if self.da().text == ";":
                        self.melde(self.t[self.i - 1].zeile, sprache.t("{0} ohne BEGIN … END", "DO"))
                        raise _Abbruch
                    self.i += 1
                if self.g() == "BEGIN":
                    self.block()
            elif self.g() in ("END", "ELSE", "ELSEIF", "IF", "FOR", "WHILE"):
                self.anweisungen("", 0, ())
            else:
                self.einfach()


def _fertig(fehler: list[tuple[int, str]]) -> list[tuple[int, str]]:
    return sorted(dict.fromkeys(fehler))[:10]


def fehler(text: str) -> list[tuple[int, str]]:
    """SQLScript prüfen, auch wenn der Text AMDP-Methoden enthält."""
    return pruefe_amdp(text) if ist_amdp(text) else pruefe(text)


def pruefe(text: str) -> list[tuple[int, str]]:
    """(Zeile, Meldung) je Fehler in einer SQLScript-Datei."""
    toks, fehler = zerlegen(text or "")
    if fehler:
        return fehler                         # ab hier wäre alles verschoben
    leser = _Leser(toks, fehler)
    try:
        leser.datei()
    except _Abbruch:
        pass
    if not leser.unklar:
        leser.unbekannte()
    return _fertig(fehler)


# ---------------------------------------------------------------- AMDP: SQLScript in ABAP-Methoden

_METHODE = re.compile(r"^[ \t]*METHOD\s+([\w/~]+)\s+BY\s+DATABASE\s+(PROCEDURE|FUNCTION)\s+FOR\s+HDB\s+LANGUAGE\s+SQLSCRIPT\b"
                      r"((?:[^.\"]|\"[^\n]*)*)\.(.*?)^[ \t]*ENDMETHOD\b", re.I | re.S | re.M)
_OHNE_USING = re.compile(r"(?:DUMMY|M_\w+|#.*|SYS_\w+|TABLES|TABLE_COLUMNS|VIEWS|OBJECTS|SCHEMAS)", re.I)


def ist_amdp(text: str) -> bool:
    return bool(re.search(r"\bBY\s+DATABASE\s+(?:PROCEDURE|FUNCTION)\s+FOR\s+HDB\b", text or "", re.I))


def _abap_ohne_kommentar(text: str) -> str:
    return re.sub(r'(?m)^\*[^\n]*|"[^\n]*', "", text)


def _methodenkopf(text: str, name: str) -> tuple[int, str] | None:
    """(Zeile, Text) der Deklaration einer Methode im Definitionsteil."""
    # nur vor der Implementierung suchen; Kommentare raus, Zeilen bleiben erhalten
    kopf = _abap_ohne_kommentar(text)
    impl = re.search(r"^\s*CLASS\s+\S+\s+IMPLEMENTATION\b", kopf, re.I | re.M)
    kopf = kopf[:impl.start()] if impl else kopf
    m = re.search(r"\b(?:CLASS-)?METHODS\b:?(?:[^.]*?,)?\s*" + re.escape(name) + r"\b([^.,]*)[.,]", kopf, re.I)
    if not m:
        return None
    return kopf.count("\n", 0, m.start(1)) + 1, m.group(1)


def pruefe_amdp(text: str) -> list[tuple[int, str]]:
    """SQLScript in den AMDP-Methoden einer ABAP-Klasse, dazu die Regeln, die ABAP für AMDP verlangt."""
    alle: list[tuple[int, str]] = []
    for m in _METHODE.finditer(text or ""):
        name, art, zusatz, rumpf = m.group(1), m.group(2).upper(), m.group(3), m.group(4)
        zeile = text.count("\n", 0, m.start(1)) + 1
        rumpf = re.sub(r'\A[ \t]*"[^\n]*', "", rumpf)     # ABAP-Kommentar hinter dem Punkt von METHOD
        toks, fehler = zerlegen(rumpf, text.count("\n", 0, m.start(4)) + 1, abap=True)
        if fehler:
            alle += fehler
            continue
        leser = _Leser(toks, fehler, abap=True)
        kopf = _methodenkopf(text, name)
        if kopf is None or re.search(r"\bFOR\s+TABLE\s+FUNCTION\b", kopf[1], re.I):
            leser.unklar = True               # Parameter stehen in einer CDS-Funktion oder einer anderen Datei
        else:
            leser.bekannt |= {p.lower() for p in re.findall(r"\bVALUE\s*\(\s*!?(\w+)\s*\)", kopf[1], re.I)}
            ohne = re.sub(r"\bVALUE\s*\([^)]*\)", "VALUE", kopf[1], flags=re.I)
            ohne = re.sub(r"\bRAISING\b.*", "", ohne, flags=re.I | re.S)
            for p in re.finditer(r"!?\b(\w+)\s+(?:TYPE|LIKE)\b", ohne, re.I):
                if p.group(1).upper() != "VALUE":
                    leser.bekannt.add(p.group(1).lower())
                    alle.append((kopf[0] + ohne.count("\n", 0, p.start()),
                                 sprache.t("AMDP-Parameter {0} muss als Wert übergeben werden: VALUE({0})", p.group(1))))
        leser.nur_lesen = art == "FUNCTION" or bool(re.search(r"\bREAD-ONLY\b", zusatz, re.I))
        try:
            leser.anweisungen("", 0, ())
        except _Abbruch:
            pass
        if not leser.unklar:
            leser.unbekannte()
        if art == "FUNCTION" and kopf and not fehler and not any(x.gross == "RETURN" for x in toks):
            ziel = re.search(r"\bRETURNING\s+VALUE\s*\(\s*!?(\w+)", kopf[1], re.I)
            if ziel and not any(x.name == ziel.group(1).lower() for x in toks if x.art in ("w", "q")):
                alle.append((zeile, sprache.t("AMDP-Funktion ohne RETURN")))
        alle += fehler + _using(leser, zusatz)
    if alle or _METHODE.search(text or ""):
        kopf_text = _abap_ohne_kommentar(text)
        d = re.search(r"^\s*CLASS\s+\S+\s+DEFINITION\b(.*?)^\s*ENDCLASS\b", kopf_text, re.I | re.S | re.M)
        if d and not re.search(r"\bif_amdp_marker_hdb\b|^\s*INTERFACES\b", d.group(1), re.I | re.M) \
                and not re.search(r"\bINHERITING\s+FROM\b", d.group(1), re.I):
            alle.append((kopf_text.count("\n", 0, d.start(1)) + 1,
                         sprache.t("Die Klasse hat AMDP-Methoden, ihr fehlt aber INTERFACES if_amdp_marker_hdb")))
    return _fertig(alle)


def _in_funktion(t: list[Tok], k: int) -> bool:
    """Steht das FROM an Stelle k in den Klammern einer Funktion, nicht in einer Abfrage?"""
    tiefe = 0
    while k > 0:
        k -= 1
        if t[k].text == ")":
            tiefe += 1
        elif t[k].text == "(":
            tiefe -= 1
            if tiefe < 0:
                return True
        elif tiefe == 0 and (t[k].gross in ("SELECT", "DELETE") or t[k].text == ";"):
            return False
    return False


def _using(leser: _Leser, zusatz: str) -> list[tuple[int, str]]:
    """Tabellen, Views und AMDP-Methoden müssen hinter USING stehen, sonst lehnt ABAP die Methode ab."""
    m = re.search(r"\bUSING\b(.*)", _abap_ohne_kommentar(zusatz), re.I | re.S)
    genannt = {n.strip(",").lower() for n in (m.group(1).split() if m else [])}
    out, t = [], leser.t
    for i, x in enumerate(t):
        if x.art not in ("w", "q"):
            continue
        v = t[i - 1] if i else None
        n = t[i + 1] if i + 1 < len(t) else None
        if x.art == "q" and "=>" in x.text:
            tabelle = True
        else:
            tabelle = (v is not None and v.gross in ("FROM", "JOIN", "INTO", "UPDATE", "UPSERT", "REPLACE") and (_name(x))
                       and not (n is not None and n.text in ("(", ".")))
            if v is not None and v.gross == "INTO" and not (i > 1 and t[i - 2].gross in ("INSERT", "MERGE", "UPSERT",
                                                                                       "REPLACE")):
                tabelle = False               # SELECT … INTO variable
            if tabelle and v.gross == "FROM" and _in_funktion(t, i - 1):
                tabelle = False               # EXTRACT(MONTH FROM spalte), TRIM(… FROM …)
        if (tabelle and x.name not in genannt and x.name not in leser.cte | leser.tabellen | leser.bekannt
                and not _OHNE_USING.fullmatch(x.name)):
            genannt.add(x.name)
            out.append((x.zeile, sprache.t("{0} fehlt hinter USING in der Zeile METHOD … BY DATABASE", x.text.strip('"'))))
    return out
