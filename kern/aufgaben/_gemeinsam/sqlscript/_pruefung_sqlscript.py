"""SQLScript nachstellen: Ohne HANA laufen einfache Prozeduren Schritt für Schritt in SQLite.

Verstanden werden Tabellenvariablen, DECLARE, Zuweisungen, SELECT … INTO, IF, Schleifen und RETURN, dazu die gängigen
HANA-Funktionen. Das genügt für die Aufgaben dieser Sammlung und ersetzt keine HANA. Was HANA ablehnen würde, SQLite aber
annimmt (GROUP BY vergessen, SELECT ohne FROM, == …), meldet dieses Skript selbst.
"""
import datetime
import re
import sqlite3
import sys

TOK = re.compile(r"""(?P<leer>\s+|--[^\n]*|/\*.*?\*/)|(?P<s>'(?:''|[^'])*')|(?P<q>"[^"\n]*")|(?P<v>:[A-Za-z_]\w*)
|(?P<n>\d+(?:\.\d+)?)|(?P<w>[A-Za-z_\#]\w*)|(?P<o>\|\||:=|<=|>=|<>|!=|==|=>|\.\.|.)""", re.S | re.X)
KLAUSEL = {"SELECT", "FROM", "WHERE", "GROUP", "ORDER", "HAVING", "UNION", "INTERSECT", "EXCEPT", "LIMIT", "INTO"}
AGG = {"SUM", "COUNT", "MIN", "MAX", "AVG"}
FREMD = {"ISNULL", "STRFTIME", "JULIANDAY", "GROUP_CONCAT", "PRINTF", "DATEDIFF", "DATEADD", "GETDATE", "LEN", "IIF", "DATETIME",
         "TOTAL", "UNIXEPOCH", "DATE"}


class Fehler(Exception):
    pass


class T:
    def __init__(self, art, text, zeile):
        self.art, self.text, self.zeile = art, text, zeile
        self.g = text.upper() if art in "wo" else ""

    @property
    def name(self):
        return self.text.lstrip(":").strip('"').lower()


def zerlegen(text, abap=False):
    if abap:
        text = re.sub(r"(?m)^\*(?!/)[^\n]*", "", text)
    out, zeile = [], 1
    for m in TOK.finditer(text):
        if m.lastgroup != "leer":
            if m.group(0) in "'\"":
                raise Fehler(f"Zeile {zeile}: Anführungszeichen nicht geschlossen")
            out.append(T(m.lastgroup, m.group(0), zeile))
        zeile += m.group(0).count("\n")
    return out


def _tag(d):
    return datetime.date.fromisoformat(re.sub(r"^(\d{4})(\d\d)(\d\d)$", r"\1-\2-\3", str(d))[:10])


def _format(d, f=None):
    if f is None or not isinstance(d, str):
        return str(d)
    t = _tag(d)
    return f.replace("YYYY", f"{t.year:04}").replace("MM", f"{t.month:02}").replace("DD", f"{t.day:02}")


def _monate(d, n):
    t = _tag(d)
    j, m = divmod(t.year * 12 + t.month - 1 + int(n), 12)
    ende = (datetime.date(j + (m == 11), (m + 1) % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(j, m + 1, min(t.day, ende)).isoformat()


def _runden(x, n=0):
    from decimal import ROUND_HALF_UP, Decimal
    return float(Decimal(str(x)).quantize(Decimal(1).scaleb(-int(n)), ROUND_HALF_UP))


FUNKTIONEN = {
    ("YEAR", 1): lambda d: _tag(d).year, ("MONTH", 1): lambda d: _tag(d).month, ("DAYOFMONTH", 1): lambda d: _tag(d).day,
    ("QUARTER", 1): lambda d: f"{_tag(d).year}-Q{(_tag(d).month + 2) // 3}",
    ("ADD_DAYS", 2): lambda d, n: (_tag(d) + datetime.timedelta(days=int(n))).isoformat(), ("ADD_MONTHS", 2): _monate,
    ("ADD_YEARS", 2): lambda d, n: _monate(d, 12 * int(n)), ("DAYS_BETWEEN", 2): lambda a, b: (_tag(b) - _tag(a)).days,
    ("TO_DATE", 1): lambda d: _tag(d).isoformat(), ("TO_DATE", 2): lambda d, _f: _tag(d).isoformat(),
    ("TO_DATS", 1): lambda d: _tag(d).strftime("%Y%m%d"),
    ("TO_VARCHAR", 1): _format, ("TO_VARCHAR", 2): _format, ("TO_NVARCHAR", 1): _format, ("TO_NVARCHAR", 2): _format,
    ("TO_DECIMAL", 1): float, ("TO_DECIMAL", 3): lambda x, _p, s: _runden(x, s), ("TO_INTEGER", 1): int, ("TO_INT", 1): int,
    ("TO_BIGINT", 1): int, ("TO_DOUBLE", 1): float, ("ROUND", 1): _runden, ("ROUND", 2): _runden,
    ("LEFT", 2): lambda s, n: str(s)[:int(n)], ("RIGHT", 2): lambda s, n: str(s)[-int(n):],
    ("LOCATE", 2): lambda s, t: str(s).find(str(t)) + 1, ("CONCAT", 2): lambda a, b: f"{a}{b}",
}


class Lauf:
    """Eine Prozedur: skalare Variablen, Tabellenvariablen (als Tabellen v_name) und die Datenbank."""

    def __init__(self, toks, db, eingaben, ausgaben=(), erlaubt=None):
        self.t, self.i, self.db = toks, 0, db
        self.wert = {k.lower(): v for k, v in eingaben.items()}
        self.erg, self.tabellen, self.erlaubt = None, set(), erlaubt
        self.fertig = False
        self.ausgaben = {a.lower() for a in ausgaben}
        self.namen = {r[0].upper() for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.spalten = {s[1].upper() for t in self.namen for s in db.execute(f'PRAGMA table_info("{t}")')}
        for (n, k), f in FUNKTIONEN.items():
            db.create_function(n, k, lambda *a, f=f: None if any(x is None for x in a) else f(*a))

    def g(self, k=0):
        return self.t[self.i + k].g if self.i + k < len(self.t) else ""

    def fehler(self, text, tok=None):
        tok = tok or self.t[min(self.i, len(self.t) - 1)]
        raise Fehler(f"Zeile {tok.zeile}: {text}")

    def bis(self, *ende):
        """Wörter bis zu einem Schlusswort auf oberster Ebene."""
        start, tiefe, faelle = self.i, 0, 0
        while self.i < len(self.t):
            g = self.g()
            if not tiefe and not faelle and g in ende:
                return self.t[start:self.i]
            if g == ";" or g in ("IF", "DECLARE", "RETURN", "WHILE") and self.i > start:
                break
            tiefe += {"(": 1, ")": -1}.get(g, 0)
            faelle += (g == "CASE") - (g == "END" and faelle > 0)
            self.i += 1
        self.fehler(f"{ende[0]} fehlt" if ende[0] != ";" else "Semikolon oder Klammer fehlt", self.t[start])

    def will(self, *worte):
        for w in worte:
            if self.g() != w:
                self.fehler(f"{w} erwartet")
            self.i += 1

    # -------------------------------------------- Anweisungen
    def block(self, ende, tun=True):
        while self.g() not in ende:
            if self.i >= len(self.t):
                if "" in ende:
                    return
                self.fehler(f"{ende[0]} fehlt")
            self.anweisung(tun and not self.fertig)

    def anweisung(self, tun):
        g = self.g()
        if g == ";":
            self.i += 1
        elif g == "BEGIN":
            self.i += 1
            self.block(("END",), tun)
            self.will("END", ";")
        elif g == "IF":
            self.i += 1
            offen = tun
            while True:
                b = self.bis("THEN")
                self.i += 1
                ja = offen and bool(self.ausdruck(b))
                self.block(("END", "ELSEIF", "ELSE"), ja)
                offen = offen and not ja
                if self.g() == "ELSEIF":
                    self.i += 1
                    continue
                if self.g() == "ELSE":
                    self.i += 1
                    self.block(("END",), offen)
                break
            self.will("END", "IF", ";")
        elif g in ("WHILE", "FOR"):
            self.schleife(g, tun)
        elif g == "DECLARE":
            self.i += 1
            s = self.bis(";")
            self.i += 1
            if s and s[0].g in ("CURSOR", "EXIT"):
                self.fehler("Cursor und Handler lassen sich hier nicht nachstellen", s[0])
            namen = [s[0].name]
            k = 1
            while k < len(s) and s[k].g == ",":
                namen.append(s[k + 1].name)
                k += 2
            z = next((j for j, x in enumerate(s) if x.g in ("=", ":=", "DEFAULT")), None)
            if len(s) > k and (s[k].g == "TABLE"):
                return
            for n in namen:
                self.wert[n] = self.ausdruck(s[z + 1:]) if z and tun else None
        elif g == "RETURN":
            self.i += 1
            s = self.bis(";")
            self.i += 1
            if tun:
                if s and s[0].art == "v" and len(s) == 1:
                    s = zerlegen("SELECT * FROM") + s
                self.erg = self.abfrage(s) if s else None
                self.fertig = True
        elif g in ("SELECT", "WITH"):
            s = self.bis(";")
            self.i += 1
            self.select_into(s, tun)
        else:
            s = self.bis(";")
            self.i += 1
            if len(s) < 3 or s[1].g not in ("=", ":="):
                self.fehler(f"„{' '.join(x.text for x in s[:4])}“ ist keine Anweisung, die sich hier nachstellen lässt", s[0])
            if not tun:
                return
            if s[2].g in ("SELECT", "WITH"):
                if s[0].name in self.wert:
                    self.fehler(f"{s[0].text} ist keine Tabellenvariable", s[0])
                self.tabelle(s[0].name, *self.abfrage(s[2:]))
            elif s[2].art == "v" and len(s) == 3 and s[2].name in self.tabellen:
                self.tabelle(s[0].name, *self.abfrage(zerlegen("SELECT * FROM") + s[2:]))
            elif s[0].name in self.wert or s[0].name in self.ausgaben:
                self.wert[s[0].name] = self.ausdruck(s[2:])
            else:
                self.fehler(f"{s[0].text} ist nicht deklariert", s[0])

    def schleife(self, g, tun):
        self.i += 1
        b = self.bis("DO")
        self.i += 1
        start = self.i
        self.block(("END",), False)
        ende = self.i
        werte = None
        if g == "FOR":
            k = next((j for j, x in enumerate(b) if x.g == ".."), None)
            if k is None or b[1].g != "IN":
                self.fehler("diese Schleife lässt sich hier nicht nachstellen", b[0])
            if tun:
                werte = range(self.ausdruck(b[2:k]), self.ausdruck(b[k + 1:]) + 1)
        runden = 0
        for w in (werte if g == "FOR" else iter(int, 1)) if tun else ():
            if g == "FOR":
                self.wert[b[0].name] = w
            elif not self.ausdruck(b):
                break
            runden += 1
            if runden > 10000:
                self.fehler("Endlosschleife", b[0])
            self.i = start
            self.block(("END",), True)
        self.i = ende
        self.will("END", g, ";")

    def select_into(self, s, tun):
        tiefe = k = 0
        for k, x in enumerate(s):
            tiefe += {"(": 1, ")": -1}.get(x.g, 0)
            if x.g == "INTO" and not tiefe:
                break
        else:
            return
        e = k + 1
        ziele = []
        while e < len(s) and s[e].g not in ("FROM", "DEFAULT"):
            if s[e].g != ",":
                ziele.append(s[e].name)
            e += 1
        ersatz = None
        if e < len(s) and s[e].g == "DEFAULT":
            f = next(j for j in range(e, len(s)) if s[j].g == "FROM")
            ersatz, e = s[e + 1:f], f
        if tun:
            for z in ziele:
                if z not in self.wert and z not in self.ausgaben:
                    self.fehler(f"{z} ist nicht deklariert", s[k])
            zeilen = self.abfrage(s[:k] + s[e:])[1]
            if len(zeilen) != 1 and not (ersatz and not zeilen):
                self.fehler(f"SELECT INTO liefert {len(zeilen)} Zeilen", s[0])
            werte = zeilen[0] if zeilen else [self.ausdruck(ersatz)]
            self.wert.update(zip(ziele, werte))

    # -------------------------------------------- SQL
    def tabelle(self, name, spalten, zeilen):
        self.db.execute(f'DROP TABLE IF EXISTS "v_{name}"')
        self.db.execute(f'CREATE TABLE "v_{name}" ({", ".join(chr(34) + s + chr(34) for s in spalten)})')
        self.db.executemany(f'INSERT INTO "v_{name}" VALUES ({",".join("?" * len(spalten))})', zeilen)
        self.tabellen.add(name)

    def ausdruck(self, s):
        for x in s:
            if x.art == "w" and x.name in self.wert:       # rechts vom = nimmt HANA Variablen auch ohne Doppelpunkt
                x = T("v", ":" + x.name, x.zeile)
        s = [T("v", ":" + x.name, x.zeile) if x.art == "w" and x.name in self.wert else x for x in s]
        return self.sql(zerlegen("SELECT") + s, s)[1][0][0]

    def abfrage(self, s):
        self.regeln(s)
        return self.sql(s, s)

    def sql(self, s, woher):
        teile, top = [], []
        k = 0
        while k < len(s):
            x = s[k]
            vor = s[k - 1].g if k else ""
            n = s[k + 1].g if k + 1 < len(s) else ""
            if x.g == "==" or x.text == "@" or x.text == "~":
                self.fehler(f"{x.text} gibt es in SQLScript nicht", x)
            if x.art == "w" and n == "(" and x.g in FREMD:
                self.fehler(f"{x.g}() gibt es in HANA nicht", x)
            if x.art == "v":
                if x.name in self.tabellen:
                    teile.append(f'"v_{x.name}"' + (f" AS {x.name}" if vor in ("FROM", "JOIN", ",") and (
                        n in ("", ";", ")", "WHERE", "GROUP", "ORDER", "INNER", "LEFT", "JOIN", ",", "UNION", "LIMIT", "ON",
                              "CROSS", "HAVING")) else ""))
                elif x.name in self.wert:
                    w = self.wert[x.name]
                    teile.append("NULL" if w is None else "'" + w.replace("'", "''") + "'" if isinstance(w, str) else repr(w))
                else:
                    self.fehler(f"{x.text} ist nicht deklariert", x)
            elif x.g == "TOP" and vor in ("SELECT", "DISTINCT"):
                top.append(s[k + 1].text)
                k += 1
            elif x.art == "q" and x.name.upper() in self.namen | self.spalten and x.text != x.text.upper() and vor != "AS":
                self.fehler(f"{x.text} in Anführungszeichen muss groß geschrieben sein", x)
            elif x.g == "SESSION_CONTEXT":
                teile.append("'100'")
                k += 3
            else:
                if vor in ("FROM", "JOIN") and x.art in "wq" and x.name.upper() in self.namen and self.erlaubt is not None \
                        and x.name not in self.erlaubt:
                    self.fehler(f"{x.name} fehlt hinter USING", x)
                teile.append(x.text)
            k += 1
        text = " ".join(teile).replace(" . ", ".")
        if top:
            text += f" LIMIT {top[0]}"
        text = re.sub(r"\bFROM\s+(?:sys\s*\.\s*)?\"?DUMMY\"?", "", text, flags=re.I)
        try:
            c = self.db.execute(text)
            return [d[0] for d in c.description], [tuple(z) for z in c.fetchall()]
        except (sqlite3.Error, TypeError) as e:
            self.fehler(f"Abfrage läuft nicht: {e}", woher[0] if woher else None)

    def regeln(self, s):
        """Was SQLite durchgehen lässt, HANA aber nicht."""
        for i, x in enumerate(s):
            if x.g != "SELECT":
                continue
            tiefe, k, teile, ort, gruppe = 0, i + 1, [[]], "SELECT", []
            von = False
            while k < len(s):
                y = s[k]
                tiefe += {"(": 1, ")": -1}.get(y.g, 0)
                if tiefe < 0 or not tiefe and y.g in ("UNION", "INTERSECT", "EXCEPT"):
                    break
                if not tiefe and y.g in KLAUSEL:
                    ort = y.g
                    von = von or y.g == "FROM"
                elif ort == "SELECT":
                    if not tiefe and y.g == ",":
                        teile.append([])
                    else:
                        teile[-1].append(y)
                elif ort == "GROUP":
                    gruppe.append(y.name)
                k += 1
            if not von:
                self.fehler("SELECT ohne FROM", x)
            hat_summe = any(p and any(y.g in AGG for y in p) and not any(y.g == "OVER" for y in p) for p in teile)
            if hat_summe or gruppe:
                for p in teile:
                    q = [y for y in p if y.g != "."]
                    if p and p[0].art in "wq" and not any(y.g in ("(", "CASE") for y in p) and p[0].g not in ("DISTINCT", "TOP"):
                        sp = p[2] if len(p) > 2 and p[1].g == "." else q[0]
                        if sp.name not in gruppe and sp.text != "*":
                            self.fehler(f"Spalte {sp.text} fehlt in GROUP BY", sp)


def kopf(text, art):
    """Parameter und Rumpf einer .hdbprocedure oder .hdbfunction: (Eingaben, Ausgaben, Rumpf, Kopftext)."""
    toks = zerlegen(text)
    i = next((k for k, x in enumerate(toks) if x.g == art), None)
    b = next((k for k, x in enumerate(toks) if x.g == "BEGIN"), None)
    if i is None or b is None:
        raise Fehler(f"{art} … BEGIN … END nicht gefunden")
    ein, aus, tiefe, neu = [], [], 0, True
    for k in range(i, b):
        x = toks[k]
        tiefe += {"(": 1, ")": -1}.get(x.g, 0)
        if tiefe == 1 and x.g in ("(", ","):
            p = toks[k + 1]
            (aus if p.g == "OUT" else ein).append((toks[k + 2] if p.g in ("IN", "OUT", "INOUT") else p).name)
        if tiefe == 0 and x.g == ")" and neu:
            break
    rumpf = toks[b + 1:]
    while rumpf and rumpf[-1].g == ";":
        rumpf.pop()
    if not rumpf or rumpf[-1].g != "END":
        raise Fehler("END am Schluss fehlt")
    return ein, aus, rumpf[:-1], " ".join(x.g or x.text for x in toks[i:b])


def ausfuehren(rumpf, db, eingaben, ausgaben=(), erlaubt=None):
    """Ergebnis: {Ausgabeparameter: (Spalten, Zeilen) oder Wert}, dazu "RETURN"."""
    lauf = Lauf(rumpf, db, eingaben, ausgaben, erlaubt)
    lauf.block(("",))
    erg = {}
    for a in ausgaben:
        a = a.lower()
        if a in lauf.tabellen:
            erg[a] = lauf.sql(zerlegen("SELECT * FROM :" + a), [])
        elif a in lauf.wert:
            erg[a] = lauf.wert[a]
    erg["RETURN"] = lauf.erg
    return erg


def zeilen(tabelle, spalten, name="Ausgabe"):
    """Zeilen einer Ausgabetabelle, die Spalten werden wie in HANA nach dem Namen zugeordnet."""
    if not isinstance(tabelle, tuple):
        raise Fehler(f"{name} bekommt keinen Wert")
    da = [s.strip('"').upper() for s in tabelle[0]]
    if sorted(da) != sorted(spalten):
        raise Fehler(f"Spalten {da}, erwartet {spalten}")
    if da != spalten:
        raise Fehler(f"Reihenfolge der Spalten {da}, erwartet {spalten}")
    return [tuple(round(w, 2) if isinstance(w, float) else w for w in z) for z in tabelle[1]]


def pruefe(schritte):
    """[(Name, Funktion)] ausführen, Ergebnis für den Modellvergleich ausgeben."""
    gut, erster = 0, None
    for name, f in schritte:
        try:
            f()
            gut += 1
        except Fehler as e:
            erster = erster or f"{name}: {e}"
        except Exception as e:  # noqa: BLE001 – kaputte Eingaben sollen die Prüfung nicht abbrechen
            erster = erster or f"{name}: {type(e).__name__}: {e}"
    print(f"TEILPUNKTE: {gut}/{len(schritte)}")
    print(f"FEHLER: {erster}"[:400] if erster else f"OK: {gut} Prüfungen bestanden")
    sys.exit(1 if erster else 0)


def gleich(ist, soll):
    if ist != soll:
        raise Fehler(f"{ist}, erwartet {soll}")
