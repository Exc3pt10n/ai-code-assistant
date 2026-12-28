"""Makros einer Arbeitsmappe ordnen: Welche Prozeduren gibt es, wer startet sie, welche Zellen lesen und schreiben sie?

Den Quelltext liefert vba.py, ausgeführt wird nichts. Zugeordnet wird nach dem Text: Range("B2"), Cells(i, 4), With-Blöcke,
Set ws = Worksheets("Preise"), benannte Bereiche. Was erst beim Laufen feststeht, bleibt offen und wird so genannt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .geheim import MASKE

_KOPF = re.compile(r"\s*(?:(?:Public|Private|Friend|Global)\s+)?(?:Static\s+)?(Sub|Function|Property\s+(?:Get|Let|Set))\s+([^\W\d]\w*)", re.I)
_ENDE = re.compile(r"\s*End\s+(?:Sub|Function|Property)\b", re.I)
_TEXT = re.compile(r'"(?:[^"]|"")*"')
# Rechnen, entscheiden, nachschlagen: Prozeduren ohne all das formatieren, drucken oder zeigen Fenster
_REGEL = re.compile(r"\bIf\b|\bSelect\s+Case\b|\bMod\b|[*/^\\]|[\w)]\s*[+-]\s*[\w(.]|\bWorksheetFunction\b|\bEvaluate\b|\.Formula", re.I)
_ZAEHLER = re.compile(r"\b(\w+)\s*=\s*\1\s*[+-]\s*1\b(?!\.)", re.I)
_CONST = re.compile(r"(?:^|[\s,])([^\W\d]\w*)[%&@!#$]?(?:\s+As\s+\w+)?\s*=\s*(\d+|\"[^\"]*\")", re.I)
_BLATT = r'(?:(?:ThisWorkbook|ActiveWorkbook)\s*\.\s*)?\b(?:Work)?Sheets\s*\(\s*"(?P<blatt>[^"]{1,40})"\s*\)'
_ZIEL = re.compile(
    rf'(?:(?:{_BLATT}|(?P<obj>\b[^\W\d]\w*))\s*(?=\.))?(?P<punkt>\.\s*)?(?:'
    r'\bRange\s*\(\s*"(?P<a>[^"]{1,255})"(?:\s*,\s*"(?P<b>[^"]{1,40})")?\s*\)'
    r'|\bRange\s*\(\s*"\$?(?P<spalte>[A-Z]{1,3})\$?"\s*&'
    r'|\bCells\s*\(\s*(?P<z>[^,()"]{1,60}(?:\([^()]{0,40}\))?)\s*,\s*(?P<s>"[A-Z]{1,3}"|\w+)\s*\)'
    r'|(?<![\w)\]])\[(?P<k>[^\[\]"]{1,60})\])', re.I)
_MIT = re.compile(rf"\s*With\s+(?:(?:\w+\.)?{_BLATT}|(?P<obj>[^\W\d]\w*))?", re.I)
_SETZE = re.compile(rf"\bSet\s+(?P<var>[^\W\d]\w*)\s*=\s*{_BLATT}\s*$", re.I)
# Kennwörter in Verbindungstexten und beim Blattschutz: Das Modell braucht sie für keine Regel
_KENNWORT = re.compile(r'((?:\b(?:pwd|password|passwort|kennwort)\s*:?=\s*"?)|\b(?:Unprotect|Protect)\s{0,20}\(?\s{0,20}")([^";\s)]+)', re.I)
# Begrenzte Längen: Namen in VBA haben höchstens 255 Zeichen, und ohne Grenze wächst die Laufzeit quadratisch
_KENNWORT_WERT = re.compile(r'((?:pwd|passwor[dt]|kennwort)\w{0,255}(?:\s{1,20}As\s{1,20}String)?\s{0,20}=\s{0,20}")([^"]+)', re.I)


_EREIGNISSE = {"click", "dblclick", "change", "initialize", "activate", "deactivate", "enter", "exit", "beforeupdate", "afterupdate",
               "keydown", "keypress", "keyup", "mousedown", "mouseup", "queryclose", "terminate"}


@dataclass
class Prozedur:
    modul: str
    name: str                          # "" für den Kopf des Moduls (Konstanten, Variablen)
    art: str
    text: str
    regel: bool = False
    blatt: str = ""                    # Blatt, zu dem das Modul gehört
    zugriffe: list = field(default_factory=list)       # (Blatt oder "", Adresse, Name oder Spalte, schreibt?)
    ruft: list[str] = field(default_factory=list)
    start: list[str] = field(default_factory=list)     # wer die Prozedur auslöst, in Worten
    in_formeln: bool = False

    @property
    def ort(self) -> str:
        return f"{self.modul}.{self.name}" if self.name else self.modul


def verdeckt(text: str) -> str:
    return _KENNWORT_WERT.sub(rf"\1{MASKE}", _KENNWORT.sub(rf"\1{MASKE}", text))


def _ohne_kommentar(zeile: str) -> str:
    if "'" in zeile:
        blind = _TEXT.sub(lambda m: "x" * len(m[0]), zeile)
        if (i := blind.find("'")) >= 0:
            zeile = zeile[:i]
    return "" if re.match(r"\s*Rem\b", zeile, re.I) else zeile


def _anweisungen(text: str) -> list[str]:
    """Zeilen ohne Kommentare, fortgesetzte Zeilen („ _“) zusammengefügt. Sehr lange werden gekürzt."""
    out, offen = [], ""
    for z in text.split("\n"):
        z = _ohne_kommentar(z)
        if z.endswith(" _") and len(offen) < 4000:
            offen += z[:-1]
            continue
        out.append((offen + z)[:4000])
        offen = ""
    return out + ([offen] if offen else [])


def _innen(p: Prozedur) -> list[str]:
    zeilen = _anweisungen(p.text)
    return zeilen[next((i for i, z in enumerate(zeilen) if _KOPF.match(z)), 0) + 1:]


def prozeduren(module, blaetter: dict[str, str], einziges: str = "") -> list[Prozedur]:
    """module: vba.Modul-Liste, blaetter: interner Name eines Blatts (klein) -> Name auf dem Reiter."""
    out: list[Prozedur] = []
    for m in module:
        blatt, kopf, p, zeilen = blaetter.get(m.name.lower(), ""), [], None, []
        for nr, z in enumerate(m.text.split("\n"), 1):
            if p is None:
                t = _KOPF.match(z)
                if t:
                    zeilen = [z]                     # der Kommentar direkt darüber erklärt meist die Regel
                    while kopf and kopf[-1][0] == nr - len(zeilen) and not _ohne_kommentar(kopf[-1][1]).strip():
                        zeilen.insert(0, kopf.pop()[1])
                    p = Prozedur(m.name, t[2], " ".join(t[1].split()).title(), "", blatt=blatt)
                    if re.search(r":\s*End\s+(?:Sub|Function|Property)\b", z, re.I):
                        p.text = verdeckt("\n".join(zeilen))
                        out.append(p)
                        p = None
                elif z.strip() and not re.match(r"\s*Option\b", z, re.I):
                    kopf.append((nr, z))
                continue
            zeilen.append(z)
            if _ENDE.match(z):
                p.text = verdeckt("\n".join(zeilen))
                out.append(p)
                p = None
        if p is not None:                            # abgeschnittenes Modul: zeigen, was da ist
            p.text = verdeckt("\n".join(zeilen))
            out.append(p)
        if any(_ohne_kommentar(z).strip() for _, z in kopf):
            out.insert(next((i for i, q in enumerate(out) if q.modul == m.name), len(out)),
                       Prozedur(m.name, "", "Declarations", verdeckt("\n".join(z for _, z in kopf)), blatt=blatt))
    fest: dict[str, str] = {}
    for p in out:
        for z in _anweisungen(p.text):
            if re.match(r"\s*(?:(?:Public|Private|Global)\s+)?Const\b", z, re.I):
                fest.update({t[1].lower(): t[2].strip('"') for t in _CONST.finditer(z)})
    namen: dict[str, dict[str, Prozedur]] = {}       # Name -> Modul -> Prozedur; derselbe Name kann in mehreren Modulen stehen
    for p in out:
        if p.name:
            namen.setdefault(p.name.lower(), {}).setdefault(p.modul.lower(), p)
    for p in out:
        if p.name:
            _untersuchen(p, fest, blaetter, einziges)
            _aufrufe(p, namen)
    return out


def _aufrufe(p: Prozedur, namen: dict) -> None:
    kahl = _TEXT.sub('""', "\n".join(_innen(p)))
    for modul, wort in dict.fromkeys((a.lower(), w.lower()) for a, w in re.findall(r"(?:(?<![\w.])(\w+)\.|(?<![\w.]))([^\W\d]\w*)", kahl)):
        wo = namen.get(wort, {})
        ziel = wo.get(modul) if modul else wo.get(p.modul.lower()) or next(iter(wo.values()), None)
        if ziel and ziel is not p and ziel.name != p.name and ziel.ort not in p.ruft:
            p.ruft.append(ziel.ort)
            ziel.start.append(f"called by {p.ort}")


def _untersuchen(p: Prozedur, fest: dict, blaetter: dict, einziges: str) -> None:
    innen = _innen(p)
    kahl = _TEXT.sub('""', "\n".join(innen))
    variablen: dict[str, str] = {}
    mit: list[str | None] = []
    eigenes = p.blatt or einziges

    def blatt_von(t) -> str | None:
        """Leer: steht erst beim Laufen fest (aktives Blatt). None: Es ist gar kein Blatt genannt."""
        if t["blatt"]:
            return t["blatt"]
        o = (t["obj"] or "").lower()
        if o == "me":
            return p.blatt
        return variablen.get(o) or blaetter.get(o) or ("" if o else None)
    for z in innen:
        if t := _SETZE.search(z.rstrip()):
            variablen[t["var"].lower()] = t["blatt"]
        if re.match(r"\s*End\s+With\b", z, re.I):
            if mit:
                mit.pop()
            continue
        if t := _MIT.match(z):
            mit.append(blatt_von(t) if t["blatt"] or t["obj"] else mit[-1] if mit else None)
        blind = _TEXT.sub(lambda x: "\0" * len(x[0]), z)
        for t in _ZIEL.finditer(z):
            if blind[t.start()] == "\0":             # steht in einem Text, etwa einer Meldung
                continue
            wo = blatt_von(t)
            if wo is None and t["punkt"] and t.start() and z[t.start() - 1] not in " \t(,=:":
                wo = ""                              # hängt an etwas, das hier nicht erkannt ist: Sheets(1).Range(…)
            elif wo is None:
                wo = (mit[-1] if mit and t["punkt"] else eigenes) or ""
            if t["spalte"]:
                was = f"{t['spalte'].upper()}:{t['spalte'].upper()}"
            elif t["z"]:
                zeile, spalte = (fest.get(x.strip('" ').lower(), x.strip('" ')) for x in (t["z"], t["s"]))
                if spalte.isdigit() and 1 <= int(spalte) <= 16384:
                    from .exceldatei import spalte as buchstabe
                    spalte = buchstabe(int(spalte))
                elif not t["s"].startswith('"') and not re.fullmatch(r"[A-Z]{1,3}", spalte):
                    continue                         # Cells(i, j): welche Spalte, steht erst beim Laufen fest
                was = f"{spalte.upper()}{zeile}" if zeile.isdigit() else f"{spalte.upper()}:{spalte.upper()}"
            else:
                was = (t["a"] or t["k"]).strip() + (f":{t['b'].strip()}" if t["b"] else "")
            vorher = z[:t.start()].strip()
            schreibt = (not vorher or vorher.endswith(":") or re.search(r"\b(?:Then|Else)$", vorher, re.I) is not None) \
                and re.match(r"\s*(?:\.\s*(?:Value2?|Formula\w*)\s*)?=", re.sub(r"^[^()]*\)", "", z[t.end():]) if t["spalte"] else z[t.end():], re.I) is not None
            p.zugriffe.append((wo, was, schreibt))
    p.zugriffe = list(dict.fromkeys(p.zugriffe))
    p.regel = p.art == "Function" or any(s for _, _, s in p.zugriffe) or bool(_REGEL.search(_ZAEHLER.sub("", kahl)))


def ausloeser(p: Prozedur, art_des_moduls: bool) -> str:
    """Ereignisse erkennt man am Namen, aber nur in Modulen von Blättern, Arbeitsmappe und Formularen."""
    if not art_des_moduls or "_" not in p.name:
        return ""
    wer, _, was = p.name.rpartition("_")
    if wer.lower() == "worksheet":
        return f"event {was} on sheet {p.blatt or '?'}"
    return f"event {was} of {wer}" if wer.lower() == "workbook" or was.lower() in _EREIGNISSE else ""


def genannt(p: Prozedur, antwort: str) -> bool:
    """Nennt die Antwort dieses Makro? Ein Allerweltswort wie „Preis“ zählt nur, wenn es als Name dasteht."""
    n = re.escape(p.name)
    if re.search(rf"\b{re.escape(p.modul)}\s*[.!:]\s*{n}\b", antwort, re.I):
        return True
    if re.search(r"_|\d|[^\W\d_][A-ZÄÖÜ]", p.name) and re.search(rf"(?<!\w){n}(?!\w)", antwort, re.I):
        return True
    return re.search(rf"[`„\"'*]{n}[`“”\"'*(]|(?<!\w){n}\(\)", antwort, re.I) is not None


def erfunden(module, antwort: str) -> list[str]:
    """„Modul1.Skonto“, obwohl das Wort Skonto im Modul gar nicht vorkommt."""
    out = []
    for m in module:
        if m.dokument:                               # Tabelle1.Range ist kein Makroname
            continue
        for t in re.finditer(rf"(?<![\w.]){re.escape(m.name)}\.([^\W\d]\w*)", antwort, re.I):
            if t[1].lower() not in ("bas", "cls", "frm") and not re.search(rf"\b{re.escape(t[1])}\b", m.text, re.I):
                out.append(t[0])
    return list(dict.fromkeys(out))
