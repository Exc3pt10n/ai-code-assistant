"""Excel-Arbeitsmappen lesen (.xlsx, .xlsm): Werte, Formeln, benannte Bereiche, Tabellen, Makros und Verweise zwischen Blättern.

Nur Standardbibliothek. Eine Arbeitsmappe ist ein Zip mit XML und kann von Fremden stammen. Deshalb:
* Gelesen wird nur aus dem Zip im Speicher, nichts wird entpackt. Verweise auf andere Dateien werden genannt, nie geöffnet.
* Entpackte Größe und Zahl der Zellen sind begrenzt, gezählt wird beim Entpacken statt nach der Angabe im Zip.
* XML mit DOCTYPE (Entitäten) wird abgelehnt, Excel schreibt so etwas nie.
Makros werden als Text gelesen (vba.py), nie ausgeführt. Formeln werden zerlegt, aber nicht ausgerechnet: Als Ergebnis gilt, was Excel in der Datei gespeichert hat.
"""
from __future__ import annotations

import bisect
import contextlib
import datetime
import posixpath
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from xml.parsers import expat

from . import sprache, vba

ENDUNGEN = (".xlsx", ".xlsm")
ANDERE = (".xls", ".xlsb", ".xlt", ".ods")     # gehören zu Excel, aber mit anderem Aufbau
MAX_DATEI = 50 * 1024 * 1024
MAX_ENTPACKT = 200 * 1024 * 1024
MAX_TIEFE = 200                # so tief schachtelt keine echte Arbeitsmappe
MAX_ZELLEN = 400_000
ANFANG_ZELLEN, ANFANG_BLAETTER = 2_000, 50      # so viel von jedem Blatt auch dann, wenn die Blätter davor schon alles aufgebraucht haben
MAX_DURCHLAUF = 3 * MAX_ENTPACKT                # beim Zählen und Nachlesen bleibt fast nichts davon im Speicher
MAX_NACHLESEN = 20_000                          # Zellen, mehr als je gezeigt werden
MAX_ZEILE, MAX_SPALTE = 1_048_576, 16_384


class ExcelFehler(ValueError):
    pass


class _Genug(Exception):
    """Zellgrenze erreicht: den Rest des Blatts nicht mehr lesen."""


# ------------------------------------------------------------------------------------------- Adressen
def spalte(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def spaltennummer(s: str) -> int:
    n = 0
    for c in s.upper():
        n = n * 26 + ord(c) - 64
    return n


def adresse(z: int, s: int) -> str:
    return f"{spalte(s)}{z}"


_ZELLE = re.compile(r"(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})")


def zelle(text: str) -> tuple[int, int] | None:
    m = _ZELLE.fullmatch(text.strip())
    if not m:
        return None
    z, s = int(m[4]), spaltennummer(m[2])
    return (z, s) if 1 <= z <= MAX_ZEILE and s <= MAX_SPALTE else None


@dataclass(frozen=True)
class Bereich:
    blatt: str
    z1: int
    s1: int
    z2: int
    s2: int

    @property
    def einzeln(self) -> bool:
        return self.z1 == self.z2 and self.s1 == self.s2

    def text(self, mit_blatt: bool = True) -> str:
        if self.z1 == 1 and self.z2 == MAX_ZEILE:
            t = f"{spalte(self.s1)}:{spalte(self.s2)}"
        elif self.s1 == 1 and self.s2 == MAX_SPALTE:
            t = f"{self.z1}:{self.z2}"
        else:
            t = adresse(self.z1, self.s1) + ("" if self.einzeln else ":" + adresse(self.z2, self.s2))
        return f"{blattname(self.blatt)}!{t}" if mit_blatt else t


def blattname(name: str) -> str:
    """So, wie Excel den Namen in Formeln schreibt: mit Anführungszeichen, wenn nötig."""
    return name if re.fullmatch(r"[^\W\d][\w.]*", name) and not _ZELLE.fullmatch(name) else "'" + name.replace("'", "''") + "'"


# ------------------------------------------------------------------------------------------- Formeln zerlegen
# Längen begrenzt (Excel erlaubt 31 Zeichen je Blatt, 255 je Name): sonst kostet eine präparierte Formel Sekunden
_BLATT = r"(?:'(?:[^']|''){1,120}'|(?:\[\d{1,5}\])?[^\W\d][\w.]{0,60}(?::[^\W\d][\w.]{0,60})?|\[\d{1,5}\])!"
_TEIL = re.compile(rf"""
    (?P<text>"(?:[^"]|"")*")
  | (?P<blatt>{_BLATT})?(?P<ref>\$?[A-Za-z]{{1,3}}\$?\d{{1,7}}(?::\$?[A-Za-z]{{1,3}}\$?\d{{1,7}})?
        |\$?[A-Za-z]{{1,3}}:\$?[A-Za-z]{{1,3}}|\$?\d{{1,7}}:\$?\d{{1,7}})(?![\w(.\[!])
  | (?P<funktion>[^\W\d][\w.]*)\(
  | (?P<tabelle>(?:[^\W\d][\w.]*)?\[(?:[^\[\]]|\[[^\[\]]*\])*\])
  | (?P<nblatt>{_BLATT})?(?P<name>[^\W\d][\w.?\\]*)
  | (?P<zahl>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+)
  | (?P<fehler>\#[A-Z/0]+[!?]?)
  | (?P<rest>.)""", re.X | re.S)
_REF = re.compile(r"(\$?)([A-Za-z]{0,3})(\$?)(\d{0,7})")
# Ergebnis hängt vom Zeitpunkt oder Zufall ab: der gespeicherte Wert sagt nichts über heute
ZEITPUNKT = {"TODAY", "NOW", "RAND", "RANDBETWEEN", "RANDARRAY", "CELL", "INFO"}
# Wohin die Formel zeigt, steht erst beim Rechnen fest
DYNAMISCH = {"INDIRECT", "OFFSET"}


def anzeige(formel: str) -> str:
    """Ohne die internen Vorsilben neuerer Funktionen (_xlfn.XLOOKUP)."""
    return re.sub(r"\b_xl(?:fn|ws|pm|udf)\.", "", formel)


def _ecken(ref: str) -> tuple[tuple, tuple]:
    a, _, b = ref.partition(":")
    ma = _REF.fullmatch(a)
    mb = _REF.fullmatch(b) if b else ma
    return ma.groups(), mb.groups()


def _blatt_aus(praefix: str | None) -> str | None:
    if not praefix:
        return None
    p = praefix[:-1]
    return p[1:-1].replace("''", "'") if p.startswith("'") else p


def _verschoben(ref: str, dz: int, ds: int) -> str:
    out = []
    for fs, sp, fz, ze in _ecken(ref) if ":" in ref else _ecken(ref)[:1]:
        if sp and not fs:
            n = spaltennummer(sp) + ds
            sp = spalte(n) if 1 <= n <= MAX_SPALTE else "#REF!"
        if ze and not fz:
            n = int(ze) + dz
            ze = str(n) if 1 <= n <= MAX_ZEILE else "#REF!"
        out.append(f"{fs}{sp}{fz}{ze}")
    return ":".join(out)


def verschieben(formel: str, dz: int, ds: int) -> str:
    """Formel, wie sie nach dem Kopieren um dz Zeilen und ds Spalten aussieht (geteilte Formeln)."""
    return _TEIL.sub(lambda m: (m["blatt"] or "") + _verschoben(m["ref"], dz, ds) if m["ref"] else m[0], formel)


def muster(formel: str, z: int, s: int) -> str:
    """Gleich für alle Zellen, in die dieselbe Formel kopiert wurde: Verweise relativ zur Zelle."""
    def rel(m: re.Match) -> str:
        if not m["ref"]:
            return m[0]
        teile = []
        for fs, sp, fz, ze in _ecken(m["ref"]):
            teile.append((f"Z{ze}" if fz else f"Z[{int(ze) - z}]") if ze else "")
            teile.append((f"S{sp.upper()}" if fs else f"S[{spaltennummer(sp) - s}]") if sp else "")
        return f"{m['blatt'] or ''}<{','.join(teile)}>"
    return _TEIL.sub(rel, formel)


# ------------------------------------------------------------------------------------------- Aufbau
@dataclass
class Tabelle:
    name: str
    bereich: Bereich
    spalten: list[str]
    kopf: int = 1
    summe: int = 0


@dataclass
class Blatt:
    name: str
    versteckt: bool = False
    code: str = ""                                   # Name in den Makros (Tabelle1), bleibt beim Umbenennen des Reiters gleich
    werte: dict = field(default_factory=dict)        # (Zeile, Spalte) -> str, float, bool, date, datetime oder Fehlerwert
    formeln: dict = field(default_factory=dict)      # (Zeile, Spalte) -> Formel oder (Formel, dz, ds)
    matrix: dict = field(default_factory=dict)       # Zelle in einer Matrixformel -> Zelle mit der Formel
    regeln: list = field(default_factory=list)       # Eingabeprüfungen und bedingte Formate: (Zellen, Text)
    kommentare: dict = field(default_factory=dict)
    gekuerzt: bool = False
    gelesen: int = 0                                 # bei gekuerzt: letzte vollständig gelesene Zeile
    zeilen: int = 0                                  # bei gekuerzt: letzte Zeile in der Datei, 0 = nicht feststellbar
    _spalten: dict | None = None
    _fspalten: dict | None = None

    def formel(self, pos) -> str | None:
        f = self.formeln.get(pos)
        return verschieben(*f) if isinstance(f, tuple) else f

    def muster(self, pos) -> str:
        f = self.formeln[pos]
        return muster(f[0], pos[0] - f[1], pos[1] - f[2]) if isinstance(f, tuple) else muster(f, *pos)

    def zellen(self) -> set:
        return self.werte.keys() | self.formeln.keys()

    def groesse(self) -> tuple[int, int]:
        alle = self.zellen()
        return (max(z for z, _ in alle), max(s for _, s in alle)) if alle else (0, 0)

    def _verzeichnis(self, zellen) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {}
        for z, s in sorted(zellen):
            out.setdefault(s, []).append(z)
        return out

    def in_bereich(self, b: Bereich, nur_formeln: bool = False):
        """Belegte Zellen eines Bereichs, ohne leere Zellen abzuklappern (auch bei ganzen Spalten)."""
        if self._spalten is None:
            self._spalten, self._fspalten = self._verzeichnis(self.zellen()), self._verzeichnis(self.formeln)
        verz = self._fspalten if nur_formeln else self._spalten
        for s in sorted(x for x in verz if b.s1 <= x <= b.s2) if b.s2 - b.s1 > len(verz) else range(b.s1, b.s2 + 1):
            zeilen = verz.get(s, ())
            for i in range(bisect.bisect_left(zeilen, b.z1), len(zeilen)):
                if zeilen[i] > b.z2:
                    break
                yield zeilen[i], s


@dataclass
class Fehlerwert:
    """#NV, #DIV/0! und so weiter."""
    text: str


@dataclass
class Mappe:
    name: str
    blaetter: dict[str, Blatt] = field(default_factory=dict)
    namen: dict = field(default_factory=dict)        # (name klein, Blatt oder "") -> (Name, Formel)
    tabellen: dict[str, Tabelle] = field(default_factory=dict)
    extern: list[str] = field(default_factory=list)
    makros: bool = False
    module: list = field(default_factory=list)       # Quelltext der Makros (vba.Modul), nie ausgeführt
    makro_fehler: str = ""                           # warum er sich nicht lesen ließ
    makroblaetter: list[str] = field(default_factory=list)       # Excel-4-Makros aus der Zeit vor VBA, nicht gelesen
    knoepfe: list = field(default_factory=list)      # (Blatt, Name des Makros): Schaltflächen
    datum1904: bool = False
    manuell: bool = False                            # Berechnung steht auf „manuell“
    neu_rechnen: bool = False                        # ein Programm hat die Datei geschrieben, Excel rechnet erst beim Öffnen
    _zustand: dict = field(default_factory=dict)
    _besucht: set = field(default_factory=set)       # Namen, denen `bezuege` in dieser Formel schon gefolgt ist
    _gruppen: list | None = None
    _prozeduren: list | None = None
    _quelle: tuple | None = None                     # (Datei, {Blatt: Teil im Zip}, gemeinsame Texte, Datumsformate) zum Nachlesen

    def blatt(self, name: str) -> Blatt | None:
        return self.blaetter.get(name) or next((b for n, b in self.blaetter.items() if n.lower() == name.lower()), None)

    # ---------- Verweise ----------
    def bezuege(self, formel: str, blatt: str, pos=(0, 0), tiefe: int = 0) -> tuple[list[Bereich], set[str]]:
        """Bereiche, die eine Formel liest, und Gründe, warum das nicht alles oder nicht verlässlich ist."""
        if tiefe == 0:
            self._besucht = set()
        out: list[Bereich] = []
        gruende: set[str] = set()
        for m in _TEIL.finditer(formel):
            if m["ref"]:
                b = self._bereich(_blatt_aus(m["blatt"]) or blatt, m["ref"])
                if isinstance(b, Bereich):
                    out.append(b)
                else:
                    gruende.add(b)
            elif m["funktion"]:
                f = m["funktion"].upper().rsplit(".", 1)[-1] if m["funktion"].startswith("_xl") else m["funktion"].upper()
                if f in ZEITPUNKT:
                    gruende.add("zeit")
                elif f in DYNAMISCH:
                    gruende.add("dynamisch")
                elif (f.lower(), "") in self.namen and tiefe < 100:      # eigene Funktion (LAMBDA) unter einem Namen
                    self._dazu(self.namen[(f.lower(), "")][1], blatt, pos, tiefe, out, gruende)
            elif m["tabelle"]:
                b = self._tabellenbezug(m["tabelle"], blatt, pos)
                if b:
                    out.append(b)
                else:
                    gruende.add("extern" if re.match(r"\[\d+\]", m["tabelle"]) else "dynamisch")
            elif m["name"] and m["name"].upper() not in ("TRUE", "FALSE") and not m["name"].startswith("_xlpm."):
                fremd = _blatt_aus(m["nblatt"])
                if fremd and fremd.startswith("["):
                    gruende.add("extern")
                    continue
                d = self.name_auf(m["name"], fremd or blatt)
                if d and tiefe < 100:
                    self._dazu(d[1], blatt, pos, tiefe, out, gruende)
                elif not d and m["name"].lower() in self.tabellen:
                    out.append(self._daten(self.tabellen[m["name"].lower()]))
        return list(dict.fromkeys(out)), gruende

    def _dazu(self, formel, blatt, pos, tiefe, out, gruende):
        # Jeden Namen je Auswertung nur einmal verfolgen: Verweisen Namen mehrfach aufeinander, wüchse der Aufwand sonst exponentiell
        if (formel, blatt) in self._besucht:
            return
        self._besucht.add((formel, blatt))
        b, g = self.bezuege(formel, blatt, pos, tiefe + 1)
        out += b
        gruende |= g

    def name_auf(self, name: str, blatt: str) -> tuple[str, str] | None:
        return self.namen.get((name.lower(), blatt.lower())) or self.namen.get((name.lower(), ""))

    def _bereich(self, blatt: str, ref: str) -> Bereich | str:
        if blatt.startswith("[") or "\\" in blatt or "[" in blatt:
            return "extern"
        b = self.blatt(blatt)
        if b is None:
            return "dynamisch"                       # Blatt gibt es nicht mehr oder Bezug über mehrere Blätter
        (_, s1, _, z1), (_, s2, _, z2) = _ecken(ref)
        zs = sorted((int(z1), int(z2))) if z1 else (1, MAX_ZEILE)
        ss = sorted((spaltennummer(s1), spaltennummer(s2))) if s1 else (1, MAX_SPALTE)
        if zs[0] < 1 or zs[1] > MAX_ZEILE or ss[1] > MAX_SPALTE:
            return "dynamisch"
        return Bereich(b.name, zs[0], ss[0], zs[1], ss[1])

    @staticmethod
    def _daten(t: Tabelle) -> Bereich:
        b = t.bereich
        return Bereich(b.blatt, min(b.z1 + t.kopf, b.z2), b.s1, max(b.z2 - t.summe, b.z1), b.s2)

    def _tabellenbezug(self, text: str, blatt: str, pos) -> Bereich | None:
        """Tabelle1[Preis], Tabelle1[[#This Row],[Preis]], Tabelle1[[A]:[B]] …"""
        name, _, innen = text.partition("[")
        innen = innen[:-1]
        t = self.tabellen.get(name.lower()) if name else next(
            (t for t in self.tabellen.values() if t.bereich.blatt == blatt and t.bereich.z1 <= pos[0] <= t.bereich.z2
             and t.bereich.s1 <= pos[1] <= t.bereich.s2), None)
        if t is None:
            return None
        teile = re.findall(r"\[([^\[\]]*)\]", innen) if "[" in innen else [innen]
        spalten = [re.sub(r"'(.)", r"\1", x) for x in teile if x and not x.startswith("#")]
        klein = [x.lower() for x in t.spalten]
        if any(x.lower() not in klein for x in spalten):
            return None
        d, b = self._daten(t), t.bereich
        art = {x.lower() for x in teile if x.startswith("#")}
        z1, z2 = d.z1, d.z2
        if "#this row" in art:
            z1 = z2 = pos[0]
        elif "#all" in art:
            z1, z2 = b.z1, b.z2
        elif "#headers" in art:
            z1, z2 = b.z1, d.z2 if "#data" in art else b.z1
        elif "#totals" in art:
            z1, z2 = d.z1 if "#data" in art else b.z2, b.z2
        ss = [b.s1 + klein.index(x.lower()) for x in spalten] or [b.s1, b.s2]
        return Bereich(b.blatt, z1, min(ss), z2, max(ss))

    def zellbezuege(self, blatt: str, pos) -> tuple[list[Bereich], set[str]]:
        b = self.blaetter[blatt]
        anker = b.matrix.get(pos, pos)
        f = b.formel(anker)
        return self.bezuege(f, blatt, anker) if f else ([], set())

    # ---------- Verlässlichkeit ----------
    def zweifel(self, blatt: str, pos, bekannt: set | None = None, grenze: int = 200_000) -> set[str]:
        """Warum der gespeicherte Wert einer Zelle nicht als Beleg taugt, auch über Zwischenschritte hinweg.

        bekannt: Zellen, deren Wert der geprüfte Code selbst bekommt; was dahinter liegt, zählt nicht."""
        merken = bekannt is None
        if merken and (blatt, pos) in self._zustand:
            return self._zustand[(blatt, pos)]
        gruende, offen, gesehen, bereiche = set(), [(blatt, pos)], {(blatt, pos)}, set()
        while offen:
            bl, p = offen.pop()
            if merken and (bl, p) in self._zustand:
                gruende |= self._zustand[(bl, p)]
                continue
            b = self.blaetter[bl]
            if p not in b.werte:
                gruende.add("fehlt")
            refs, g = self.zellbezuege(bl, p)
            gruende |= g - {"dynamisch"}
            for r in refs:
                if r in bereiche:
                    continue
                bereiche.add(r)
                for q in self.blaetter[r.blatt].in_bereich(r, nur_formeln=True):
                    k = (r.blatt, q)
                    if k not in gesehen and not (bekannt and k in bekannt):
                        gesehen.add(k)
                        offen.append(k)
            if len(gesehen) > grenze:
                gruende.add("gross")
                break
        if merken:
            self._zustand[(blatt, pos)] = gruende
            if not gruende:                          # alles dahinter ist ebenso unverdächtig
                self._zustand.update(dict.fromkeys(gesehen, gruende))
        return gruende

    def quellen(self, blatt: str, pos, bekannt: set, grenze: int = 3000) -> list[tuple[str, tuple]]:
        """Eingetippte Werte, von denen eine Zelle abhängt und die nicht in bekannt stehen."""
        offen, gesehen, out = [(blatt, pos)], {(blatt, pos)}, []
        while offen and len(gesehen) < grenze:
            bl, p = offen.pop()
            for r in self.zellbezuege(bl, p)[0]:
                b = self.blaetter[r.blatt]
                for q in b.in_bereich(r):
                    k = (r.blatt, q)
                    if k in gesehen or k in bekannt:
                        continue
                    gesehen.add(k)
                    if len(gesehen) >= grenze:
                        break
                    if q in b.formeln or q in b.matrix:
                        offen.append(k)
                    else:
                        out.append(k)
        return out


# ------------------------------------------------------------------------------------------- Lesen
class _Zip:
    def __init__(self, datei):
        self.zip = zipfile.ZipFile(datei)
        self.namen = {i.filename.lstrip("/").lower(): i for i in self.zip.infolist()[:20_000]}
        self.gelesen = 0
        self.grenze = MAX_ENTPACKT

    def hat(self, name: str) -> bool:
        return name.lower() in self.namen

    def stuecke(self, name: str):
        with self.zip.open(self.namen[name.lower()]) as f:
            while teil := f.read(65536):
                self.gelesen += len(teil)
                if self.gelesen > self.grenze:
                    raise ExcelFehler(sprache.t("Die Excel-Datei ist entpackt größer als {0} MB und wird deshalb nicht gelesen.",
                                                self.grenze // 2**20))
                yield teil

    def xml(self, name: str, auf=None, zu=None, ab_zeile: int = 0):
        """XML Stück für Stück lesen. auf(element, attribute), zu(element, text); Namensräume fallen weg.

        ab_zeile: Zeilen eines Blatts davor dürfen fehlen."""
        if not self.hat(name):
            return
        p = expat.ParserCreate()
        text: list[str] = []
        tiefe = 0

        def start(e, a):
            nonlocal tiefe
            tiefe += 1
            if tiefe > MAX_TIEFE:
                raise ExcelFehler(sprache.t("Die Excel-Datei ist zu tief verschachtelt und wird nicht gelesen."))
            text.clear()
            if auf:
                auf(e.rsplit(":", 1)[-1], a)

        def ende(e):
            nonlocal tiefe
            tiefe -= 1
            if zu:
                zu(e.rsplit(":", 1)[-1], "".join(text))
            text.clear()

        def doctype(*_):
            raise ExcelFehler(sprache.t("Die Excel-Datei enthält unerlaubtes XML (DOCTYPE) und wird nicht gelesen."))
        p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = start, ende, text.append
        p.StartDoctypeDeclHandler = doctype
        for teil in _ab_zeile(self.stuecke(name), ab_zeile) if ab_zeile > 1 else self.stuecke(name):
            p.Parse(teil, False)
        p.Parse(b"", True)

    def verweise(self, teil: str) -> dict[str, tuple[str, str, bool]]:
        """Beziehungen eines Teils: Kennung -> (Art, Ziel im Zip, außerhalb?)."""
        ordner, datei = posixpath.split(teil)
        out = {}

        def auf(e, a):
            if e == "Relationship":
                ziel, aussen = a.get("Target", ""), a.get("TargetMode", "").lower() == "external"
                if not aussen:
                    ziel = ziel.lstrip("/") if ziel.startswith("/") else posixpath.normpath(posixpath.join(ordner, ziel))
                out[a.get("Id", "")] = (a.get("Type", "").rsplit("/", 1)[-1], ziel, aussen)
        self.xml(posixpath.join(ordner, "_rels", datei + ".rels"), auf)
        return out


def lesen(pfad: Path, name: str = "") -> Mappe:
    """Arbeitsmappe lesen. ExcelFehler mit verständlichem Grund, wenn das nicht geht."""
    pfad = Path(pfad)
    name = name or pfad.name
    endung = Path(name).suffix.lower()
    if endung in ANDERE:
        raise ExcelFehler(sprache.t("{0} hat ein anderes Format. Bitte in Excel öffnen und als .xlsx speichern.", name))
    if pfad.stat().st_size > MAX_DATEI:
        raise ExcelFehler(sprache.t("Die Excel-Datei ist zu groß (höchstens {0} MB).", MAX_DATEI // 2**20))
    with _offen(pfad, name) as z:
        m, teile, texte, datum = _lesen(z, name)
    if any(b.gekuerzt for b in m.blaetter.values()):
        with _offen(pfad, name) as z:
            z.grenze = MAX_DURCHLAUF
            for n, b in m.blaetter.items():
                if b.gekuerzt:
                    b.zeilen = max(_letzte_zeile(z, teile[n]), 0)
        m._quelle = (pfad, teile, texte, datum)
    return m


@contextlib.contextmanager
def _offen(pfad: Path, name: str):
    """Die Datei als Zip; was beim Lesen schiefgeht, wird zu einem ExcelFehler mit verständlichem Grund."""
    with open(pfad, "rb") as f:
        if f.read(8) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise ExcelFehler(sprache.t("{0} ist mit einem Kennwort geschützt oder im alten Excel-Format. Bitte in Excel ohne "
                                        "Kennwort als .xlsx speichern.", name))
        f.seek(0)
        try:
            yield _Zip(f)
        except ExcelFehler:
            raise
        except (zipfile.BadZipFile, zlib.error, expat.ExpatError, EOFError, KeyError, IndexError, ValueError, RuntimeError,
                NotImplementedError, OverflowError, MemoryError) as e:
            raise ExcelFehler(sprache.t("{0} ist keine lesbare Excel-Datei ({1}).", name, str(e)[:120] or type(e).__name__)) from None


_REIHE = re.compile(rb"""<(?:\w{1,20}:)?row(?=[\s/>])(?:[^<>]*?\sr=["'](\d{1,7})["'])?""")


def _ab_zeile(stuecke, z1: int):
    """Ganze Zeilen vor z1 weglassen, ohne sie zu zerlegen: Das Ende eines großen Blatts kostete sonst über zehn Sekunden.
    Zeilen ohne Nummer und solche mit Vorlagen für geteilte Formeln bleiben drin."""
    rest = b""
    for stueck in stuecke:
        block = rest + stueck
        erste, i = _REIHE.search(block), block.rfind(b"<row")
        letzte = _REIHE.match(block, i) if i >= 0 else None
        if not (erste and erste[1] and letzte and letzte[1]):
            if len(block) < 300_000 and not (erste and not erste[1]):
                rest = block                         # noch keine Zeile, oder die letzte ist mitten im Anfang abgeschnitten
                continue
            yield block
            rest = b""
            continue
        if int(letzte[1]) > z1:
            yield block
            break
        weg = b"shared" not in block[erste.start():i]
        yield block[:erste.start() if weg else i]
        rest = block[i:]
    else:
        yield rest
    yield from stuecke


def _letzte_zeile(z: _Zip, teil: str) -> int:
    """Nummer der letzten Zeile eines Blatts, 0 wenn sie sich nicht feststellen lässt. Gezählt, weil die Angabe <dimension>
    bei Dateien aus anderen Programmen fehlen oder falsch sein kann."""
    n, rest = 0, b""
    try:
        for stueck in z.stuecke(teil):
            block = rest + stueck
            ende = block.rfind(b"<")
            rest = block[ende:] if 0 <= ende and len(block) - ende < 65536 else b""
            dahinter = 0                             # Zeilen ohne Nummer folgen auf die letzte mit Nummer
            for nr in reversed(_REIHE.findall(block, 0, max(ende, 0))):
                if nr:
                    n = int(nr)
                    break
                dahinter += 1
            n += dahinter
    except ExcelFehler:
        return 0
    return n if n <= MAX_ZEILE else 0


def nachlesen(m: Mappe, r: Bereich) -> Blatt:
    """Ein Ausschnitt eines Blatts, das für das ganze Lesen zu groß ist, frisch aus der Datei. Höchstens MAX_NACHLESEN Zellen."""
    pfad, teile, texte, datum = m._quelle
    b = Blatt(r.blatt)
    with _offen(pfad, m.name) as z:
        z.grenze = MAX_DURCHLAUF
        _blatt(z, teile[r.blatt], b, texte, datum, m.datum1904, MAX_NACHLESEN, r)
    return b


def _wahr(wert) -> bool:
    return str(wert or "").lower() in ("1", "true")


def _lesen(z: _Zip, name: str) -> tuple[Mappe, dict, list, set]:
    m = Mappe(name)
    haupt = next((ziel for art, ziel, aussen in z.verweise("").values() if art == "officeDocument" and not aussen), "xl/workbook.xml")
    if not z.hat(haupt):
        raise ExcelFehler(sprache.t("{0} ist keine lesbare Excel-Datei ({1}).", name, "workbook.xml"))
    rel = z.verweise(haupt)
    blaetter, namen, aktuell = [], [], {}

    def auf(e, a):
        if e == "sheet":
            blaetter.append((a.get("name", ""), a.get("state", "visible") != "visible",
                             next((v for k, v in a.items() if k.rsplit(":", 1)[-1] == "id" and ":" in k), "")))
        elif e == "workbookPr":
            m.datum1904 = _wahr(a.get("date1904"))
        elif e == "calcPr":
            m.manuell = a.get("calcMode") == "manual"
            m.neu_rechnen = _wahr(a.get("fullCalcOnLoad"))
        elif e == "definedName":
            aktuell.clear()
            aktuell.update(a)

    def zu(e, text):
        if e == "definedName" and not aktuell.get("name", "_xlnm.").startswith("_xlnm."):
            namen.append((aktuell["name"], aktuell.get("localSheetId"), text.strip()))
    z.xml(haupt, auf, zu)
    for n, wo, formel in namen:
        lokal = blaetter[int(wo)][0].lower() if wo and int(wo) < len(blaetter) else ""
        m.namen[(n.lower(), lokal)] = (n, formel)
    _makros(z, m)
    texte: list[str] = []
    datum: set[int] = set()
    for art, ziel, aussen in rel.values():
        if aussen:
            continue
        if art == "sharedStrings":
            texte = _texte(z, ziel)
        elif art == "styles":
            datum = _datumsformate(z, ziel)
        elif art == "externalLink":
            m.extern += [posixpath.basename(t.replace("\\", "/"))[:120] for _, t, a in z.verweise(ziel).values() if a]
    frei, anfaenge, teile = MAX_ZELLEN, ANFANG_BLAETTER, {}
    for n, versteckt, rid in blaetter:
        art, ziel, aussen = rel.get(rid, ("", "", True))
        if "macrosheet" in art.lower() and not aussen:
            m.makroblaetter.append(n)
        if aussen or art != "worksheet":             # Diagrammblätter haben keine Zellen
            continue
        b = m.blaetter[n] = Blatt(n, versteckt)
        teile[n] = ziel
        if frei < min(ANFANG_ZELLEN, MAX_ZELLEN) and anfaenge:        # sonst sähe ein Blatt hinter einem großen wie leer aus
            anfaenge -= 1
            _blatt(z, ziel, b, texte, datum, m.datum1904, ANFANG_ZELLEN)
        else:
            frei -= _blatt(z, ziel, b, texte, datum, m.datum1904, frei)
        for a, t, draussen in z.verweise(ziel).values():
            if draussen:
                continue
            if a == "table":
                _tabelle(z, t, m, n)
            elif a == "comments":
                _kommentare(z, t, b)
            elif a in ("drawing", "vmlDrawing") and m.module:
                _knoepfe(z, t, m, n)
        if m.module:
            _knoepfe(z, ziel, m, n)
    return m, teile, texte, datum


def _makros(z: _Zip, m: Mappe) -> None:
    """Quelltext der Makros. Lässt er sich nicht lesen, bleibt der Rest der Mappe trotzdem brauchbar."""
    teil = next((x for x in z.namen if x.endswith("vbaproject.bin")), "")
    if not teil:
        return
    m.makros = True
    roh = bytearray()
    for stueck in z.stuecke(teil):
        roh += stueck
        if len(roh) > vba.MAX_PROJEKT:
            m.makro_fehler = "too large"
            return
    try:
        m.module = vba.lesen(bytes(roh))
    except vba.VbaFehler as e:
        m.makro_fehler = str(e)[:80] or "unknown format"


_KNOPF = re.compile(rb"""\bmacro="([^"<>]{1,200})"|<x:FmlaMacro>([^<]{1,200})<""")


def _knoepfe(z: _Zip, teil: str, m: Mappe, blatt: str) -> None:
    """Schaltflächen und Formen, die ein Makro starten. Der Name steht als Attribut in der Zeichnung oder im Blatt."""
    if not z.hat(teil):
        return
    rest = b""
    for stueck in z.stuecke(teil):
        text = rest + stueck
        for t in _KNOPF.finditer(text):
            name = (t[1] or t[2]).decode("utf-8", "replace").strip()
            if name and (blatt, name) not in m.knoepfe and len(m.knoepfe) < 500:
                m.knoepfe.append((blatt, name))
        rest = text[-300:]                           # ein Name kann zwischen zwei Stücken liegen


def _texte(z: _Zip, teil: str) -> list[str]:
    out, stuecke, tief = [], [], [0]

    def auf(e, _a):
        if e == "si":
            stuecke.clear()
        elif e == "rPh":                             # Lautschrift gehört nicht zum Text
            tief[0] += 1

    def zu(e, text):
        if e == "t" and not tief[0]:
            stuecke.append(text)
        elif e == "rPh":
            tief[0] -= 1
        elif e == "si":
            out.append("".join(stuecke))
    z.xml(teil, auf, zu)
    return out


def _ist_datum(code: str) -> bool:
    c = re.sub(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]', "", code.split(";")[0]).lower()
    return bool(re.search(r"[yd]", c) or "m" in c and not re.search(r"[hs]", c)) and "general" not in c


def _datumsformate(z: _Zip, teil: str) -> set[int]:
    eigene, out, zaehler, innen = {}, set(), [0], [False]

    def auf(e, a):
        if e == "numFmt":
            eigene[int(a.get("numFmtId", 0))] = _ist_datum(a.get("formatCode", ""))
        elif e == "cellXfs":
            innen[0] = True
        elif e == "xf" and innen[0]:
            n = int(a.get("numFmtId", 0))
            if eigene.get(n, 14 <= n <= 17 or n == 22 or 27 <= n <= 31 or n == 36 or 50 <= n <= 54 or 57 <= n <= 58):
                out.add(zaehler[0])
            zaehler[0] += 1

    def zu(e, _t):
        if e == "cellXfs":
            innen[0] = False
    z.xml(teil, auf, zu)
    return out


def als_datum(zahl: float, basis1904: bool = False):
    """Excel-Zahl als Datum; Excel kennt einen 29.02.1900, den es nie gab."""
    if not (basis1904 or 1 <= zahl) or not 0 <= zahl < 2_958_466 or not basis1904 and 60 <= zahl < 61:
        return zahl
    basis = datetime.datetime(1904, 1, 1) if basis1904 else datetime.datetime(1899, 12, 30 if zahl >= 61 else 31)
    try:
        d = basis + datetime.timedelta(seconds=round(zahl * 86400))
    except OverflowError:
        return zahl
    return d if d.time() != datetime.time() else d.date()


def bereiche(sqref: str, blatt: str) -> list[Bereich]:
    out = []
    for teil in sqref.replace("$", "").split():
        a, _, b = teil.partition(":")
        p, q = zelle(a), zelle(b or a)
        if p and q:
            out.append(Bereich(blatt, min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])))
    return out


_VERGLEICH = {"between": "between {0} and {1}", "notBetween": "not between {0} and {1}", "equal": "= {0}", "notEqual": "<> {0}",
              "greaterThan": "> {0}", "lessThan": "< {0}", "greaterThanOrEqual": ">= {0}", "lessThanOrEqual": "<= {0}"}


def _blatt(z: _Zip, teil: str, b: Blatt, texte: list[str], datum: set[int], basis1904: bool, frei: int,
           nur: Bereich | None = None) -> int:
    geteilt: dict[str, tuple[str, int, int]] = {}
    c: dict = {}
    f: dict = {}
    regel: dict = {}
    formeln: list[str] = []
    pos = [0, 0]
    matrizen = []

    def auf(e, a):
        if e == "c":
            p = zelle(a["r"]) if "r" in a else (max(pos[0], 1), pos[1] + 1)
            if p is None:
                raise ExcelFehler(sprache.t("{0} ist keine lesbare Excel-Datei ({1}).", b.name, a["r"][:20]))
            pos[:] = p
            c.clear()
            c.update(t=a.get("t", "n"), s=int(a.get("s", 0)), v=None, text=[])
            f.clear()
        elif e == "sheetPr":
            b.code = a.get("codeName", "")
        elif e == "row":
            pos[:] = [int(a["r"]) if "r" in a else pos[0] + 1, 0]
            if nur and pos[0] > nur.z2:
                raise _Genug
        elif e == "f":
            f.clear()
            f.update(a, da=True)
        elif e == "dataValidation":
            formeln.clear()
            regel.clear()
            regel.update(a)
            f.clear()
        elif e == "conditionalFormatting":
            regel.clear()
            regel.update(a)
        elif e == "cfRule":
            formeln.clear()
            regel.update(type=a.get("type", ""), operator=a.get("operator", ""))

    def zu(e, text):
        if e == "v":
            c["v"] = text
        elif e == "t" and c.get("t") == "inlineStr":
            c["text"].append(text)
        elif e == "f":
            f["text"] = text.strip()
        elif e == "c":
            if nur and not (nur.z1 <= pos[0] <= nur.z2 and nur.s1 <= pos[1] <= nur.s2):
                if f.get("t") == "shared" and f.get("text"):         # Vorlage für Zellen im Ausschnitt
                    geteilt[f.get("si", "")] = (f["text"], *pos)
                return
            if len(b.werte) + len(b.formeln) >= frei:
                raise _Genug
            _zelle_merken(b, tuple(pos), c, f, geteilt, matrizen, texte, datum, basis1904)
        elif e in ("formula1", "formula2", "formula"):
            formeln.append(text.strip() or f.pop("text", ""))        # neuere Regeln (x14) schreiben <formula1><xm:f>…
        elif e == "sqref":
            regel["sqref"] = text.strip()
        elif e == "dataValidation" and formeln and len(b.regeln) < 500:
            art = regel.get("type", "")
            wie = "one of {0}" if art == "list" else "{0}" if art == "custom" else \
                art + " " + _VERGLEICH.get(regel.get("operator", "between"), "{0}")
            hilfe = regel.get("error") or regel.get("prompt") or ""
            b.regeln.append((regel.get("sqref", ""), "allowed input: " + wie.format(*formeln, "?") + (f' (message: "{kurz(hilfe, 200)}")' if hilfe else "")))
        elif e == "cfRule" and formeln and len(b.regeln) < 500:
            wie = _VERGLEICH.get(regel.get("operator", ""), "{0}") if regel.get("type") == "cellIs" else "{0}"
            b.regeln.append((regel.get("sqref", ""), "highlighted when " + wie.format(*formeln, "?")))
    try:
        z.xml(teil, auf, zu, nur.z1 if nur else 0)
    except _Genug:
        b.gekuerzt, b.gelesen = True, pos[0] - 1     # die letzte Zeile kann mittendrin abgeschnitten sein
    for anker, wo in matrizen:                       # Matrixformel: Die Formel steht nur in der ersten Zelle
        for p in list(b.in_bereich(wo)):
            if p != anker and p not in b.formeln:
                b.matrix[p] = anker
    b._spalten = None
    return len(b.werte) + len(b.formeln)


def _zelle_merken(b: Blatt, pos, c, f, geteilt, matrizen, texte, datum, basis1904) -> None:
    t, v = c["t"], c["v"]
    wert = None
    if t == "inlineStr":
        wert = "".join(c["text"])
    elif t == "str":
        wert = v or ""                               # Formel mit leerem Text als Ergebnis
    elif v not in (None, ""):
        if t == "s":
            wert = texte[int(v)]
        elif t == "b":
            wert = _wahr(v)
        elif t == "e":
            wert = Fehlerwert(v)
        elif t == "d":
            wert = datetime.datetime.fromisoformat(v.replace("Z", ""))
        else:
            wert = float(v)
            if c["s"] in datum:
                wert = als_datum(wert, basis1904)
    if wert is not None and (f or wert != ""):
        b.werte[pos] = wert
    if not f:
        return
    text, art = f.get("text", ""), f.get("t", "")
    if art == "shared":
        if text:
            geteilt[f.get("si", "")] = (text, *pos)
        elif f.get("si", "") in geteilt:
            vor, z0, s0 = geteilt[f["si"]]
            b.formeln[pos] = (vor, pos[0] - z0, pos[1] - s0)
            return
    elif art == "array" and f.get("ref") and text:
        matrizen += [(pos, wo) for wo in bereiche(f["ref"], b.name)[:1] if not wo.einzeln]
    elif art == "dataTable":
        text = "TABLE(…)"                            # Was-wäre-wenn-Tabelle
    if text:
        b.formeln[pos] = text


def _tabelle(z: _Zip, teil: str, m: Mappe, blatt: str) -> None:
    t: dict = {}
    spalten: list[str] = []

    def auf(e, a):
        if e == "table":
            t.update(a)
        elif e == "tableColumn":
            spalten.append(re.sub(r"_x([0-9A-Fa-f]{4})_", lambda x: chr(int(x[1], 16)), a.get("name", "")))
    z.xml(teil, auf)
    wo = bereiche(t.get("ref", ""), blatt)
    name = t.get("displayName") or t.get("name") or ""
    if wo and name:
        m.tabellen[name.lower()] = Tabelle(name, wo[0], spalten, int(t.get("headerRowCount", 1)), int(t.get("totalsRowCount", 0)))


def _kommentare(z: _Zip, teil: str, b: Blatt) -> None:
    ref, stuecke = [""], []

    def auf(e, a):
        if e == "comment":
            ref[0] = a.get("ref", "")
            stuecke.clear()

    def zu(e, text):
        if e == "t":
            stuecke.append(text)
        elif e == "comment" and (p := zelle(ref[0])) and len(b.kommentare) < 500:
            b.kommentare[p] = "".join(stuecke).strip()
    z.xml(teil, auf, zu)


# ------------------------------------------------------------------------------------------- Anzeige von Werten
def kurz(text, laenge: int = 60) -> str:
    t = " ".join(str(text).split())
    return t if len(t) <= laenge else t[:laenge - 1] + "…"


def wert_text(w, laenge: int = 60) -> str:
    if w is None:
        return "(empty)"
    if isinstance(w, bool):
        return "TRUE" if w else "FALSE"
    if isinstance(w, float):
        return str(int(w)) if w.is_integer() and abs(w) < 1e15 else repr(w)
    if isinstance(w, Fehlerwert):
        return w.text
    if isinstance(w, (datetime.date, datetime.datetime)):
        return w.isoformat()
    return '"' + kurz(w, laenge) + '"'
