"""Ausgabe der Textsuche (Werkzeug „search“): Definition zuerst, Code vor Beiwerk, jeder Treffer sichtbar.

Gesehen in den Vergleichsläufen vom 25.12.2026: Bei 444 Treffern zeigte die Suche 80 Zeilen Änderungsliste und
Übersetzungen und keine einzige aus main.js. Lange Zeilen waren vorn abgeschnitten, der Treffer selbst fehlte. Und
find_symbol ruft das Modell praktisch nie auf, deshalb nennt die Suche selbst, wo ein Name definiert ist.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from .outline import _COMPILED, LANG

MAX_ZEILEN = 80             # so viele Treffer zeigt eine Suche höchstens …
MAX_ZEICHEN = 7000          # … und so viele Zeichen (rund 2.500 Token)
MAX_TREFFER = 5000          # danach bricht das Sammeln ab
ZEILE = 200                 # längere Zeilen: Ausschnitt um den Treffer
DAVOR = 50                  # so viel davon steht vor dem Treffer
MAX_NAMEN, MAX_JE_NAME = 6, 3


class Treffer(NamedTuple):
    rel: str
    nr: int
    text: str               # mit Einrückung; sehr lange Zeilen schon grob um den Treffer gekürzt
    spalte: int             # Beginn des Treffers in text


def ausschnitt(text: str, spalte: int) -> str:
    """Die Zeile ohne Einrückung; ist sie zu lang, das Stück um den Treffer."""
    kurz = text.strip()
    if len(kurz) <= ZEILE:
        return kurz
    spalte = min(max(0, spalte - (len(text) - len(text.lstrip()))), len(kurz))
    a = max(0, min(spalte - DAVOR, len(kurz) - ZEILE))
    return ("…" if a else "") + kurz[a:a + ZEILE].strip() + ("…" if a + ZEILE < len(kurz) else "")


# ---------------------------------------------------------------- Definitionen
_ART = (r"class|interface|enum|record|struct|union|trait|protocol|object|extension|namespace|module|mod|type|typedef|"
        r"def|function|func|fun|fn|sub|filter|property\s+(?:get|let|set)|macro_rules!|"
        r"form|method|methods|class-methods|report|program|procedure|proc|table|view|trigger|package(?:\s+body)?")
_VOR = (r"export|declare|public|private|protected|internal|static|readonly|final|const|let|var|val|override|virtual|"
        r"required|sealed|pub|global|local|dim|extern|data:?|class-data|constants:?|types:?|parameters:?")
_KEIN_KOPF = re.compile(r"(?:^|[\s(])(?:return|new|await|else|throw|yield|case|in|not|and|or|echo|print|if|while)\s+$")
_OHNE_VOR = {"python", "js", "ruby", "lua", "shell", "powershell"}       # hier steht eine Zuweisung oft allein


def _sprache(rel: str) -> str | None:
    return LANG.get("." + rel.rsplit(".", 1)[-1].lower()) if "." in rel else None


def _rang(name: str, rel: str, text: str, flags: int = 0) -> int:
    """1 = Deklaration von name, 2 = einfache Zuweisung am Zeilenanfang (zählt nur, wenn es nichts Besseres gibt), 0 = nichts."""
    if len(text) > 300:
        return 0
    n = re.escape(name)
    if rel.lower().endswith((".xsd", ".wsdl")):
        return int(bool(re.search(rf"<[\w:]*(?:complexType|simpleType)\s+name=[\"']{n}[\"']", text, flags)))
    lang = _sprache(rel)
    if not lang:
        return 0
    if re.match(rf"\s*(?:[\w()!]+\s+){{0,5}}(?:{_ART})\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[\w\"`\[\]]+(?:\.|::))*[\"`\[]?"
                rf"{n}(?![\w$-])", text, flags | re.I if lang in ("sql", "abap", "vb", "powershell") else flags):
        return 1
    if re.match(rf"\s*#define\s+{n}\b|\s*define\(\s*['\"]{n}['\"]", text, flags):
        return 1
    if re.match(r"(?: {5,}|\t{2,}| {1,4}\t)\s*(?:let|const|var)\s", text) and lang == "js" and "=>" not in text:
        return 0                                    # Variable in einer Funktion: keine Definition, die man sucht
    if re.match(rf"\s*(?:(?:{_VOR})\s+)+(?:[\w<>\[\],.?|*&:]+\s+){{0,3}}[$&*]?{n}\s*(?:[:=;{{,]|TYPE\b|As\b|$)", text,
                flags | re.I if lang in ("abap", "vb") else flags):
        return 1
    if lang == "js" and re.match(rf"\s*(?:[\w$]+\.)*{n}\s*[:=]\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|\w+\s*=>)", text, flags):
        return 1
    # Funktionen ohne Schlüsselwort (Methoden in JS, C#, Java, C): die Muster der Übersicht, Name direkt vor der Klammer
    m = re.search(rf"(?<![\w$.>]){n}\s*(?:<[^<>()]*>\s*)?(?:\(|=\s*(?:async\s*)?\()", text, flags)
    if m and lang != "python":
        vor = text[:m.start()]
        ohne_typ = vor + re.sub(r"<[^<>()]*>\s*(?=\()", "", text[m.start():], count=1)          # Lade<T>(…)
        if vor.count("(") == vor.count(")") and "=" not in vor and not _KEIN_KOPF.search(vor) \
                and any(p.search(ohne_typ) for p in _COMPILED.get(lang, [])):
            return 1
    if lang in _OHNE_VOR and re.match(rf"(?:\t|\s{{0,4}})\$?{n}\s*(?::[^=]+)?=(?![=>~])", text, flags):
        return 2
    return 0


def gesuchte_namen(muster: str, regex: bool) -> list[str]:
    """Die Bezeichner, nach denen ein Suchmuster fragt: „foo\\(|this\\.bar“ → foo, bar."""
    namen: list[str] = []
    for teil in (re.split(r"(?<!\\)\|", muster) if regex else [muster]):
        if regex:
            teil = re.sub(r"\\[bs][*+?]?|[\^$]", " ", teil)
            teil = re.sub(r"\\(.)", r"\1", teil)
        m = re.fullmatch(r"(?:[\w]+\s+){0,3}(?:[\w$]+(?:\.|->|::|\\))*\$?([A-Za-z_]\w{2,}|\d\w*[A-Za-z]\w*)\s*(?:[(=:{].*)?",
                         teil.strip(" ()"))
        if m and m[1] not in namen:
            namen.append(m[1])
    return namen[:MAX_NAMEN]


def definitionen(project, namen: list[str], treffer: list[Treffer]) -> list[Treffer]:
    """Wo die Namen definiert sind: erst in den Treffern, sonst in den Übersichten der übrigen Dateien."""
    raus: list[Treffer] = []
    for name in namen:
        gefunden: list[Treffer] = []
        for flags in (0, re.IGNORECASE):
            klein = name.lower()
            kandidaten = [t for t in treffer if klein in t.text.lower()]
            stark = [t for t in kandidaten if _rang(name, t.rel, t.text, flags) == 1]
            if not stark:
                with project.lock:
                    eintraege = [Treffer(e.path, x[0], str(x[1]).split("    ⟨doc:")[0], 0)
                                 for e in project.files.values() for x in e.outline or [] if klein in str(x[1]).lower()]
                stark = [t for t in eintraege if _rang(name, t.rel, t.text, flags) == 1]
            if not stark:                       # je Datei nur die erste Zuweisung
                je_datei: dict[str, Treffer] = {}
                for t in kandidaten:
                    if t.rel not in je_datei and _rang(name, t.rel, t.text, flags) == 2:
                        je_datei[t.rel] = t
                stark = list(je_datei.values())
            if stark:
                gefunden = stark
                break
        gefunden.sort(key=lambda t: (_klasse(t.rel), t.rel, t.nr))
        for t in gefunden[:MAX_JE_NAME]:
            if all((t.rel, t.nr) != (r.rel, r.nr) for r in raus):
                raus.append(t)
    return raus


def _ende(project, t: Treffer) -> int:
    """Letzte Zeile eines Blocks nach der Einrückung; ohne erkennbaren Block die Zeile selbst."""
    try:
        zeilen = (project.root / t.rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return t.nr
    if not 0 < t.nr <= len(zeilen):
        return t.nr
    kopf = zeilen[t.nr - 1]
    tief = len(kopf) - len(kopf.lstrip())
    python = _sprache(t.rel) == "python"
    if python and not re.match(r"\s*(?:async\s+def|def|class)\b", kopf):
        return t.nr
    if not python and re.search(r"[;,}]\s*$", kopf):
        return t.nr
    letzte = t.nr
    for i in range(t.nr, len(zeilen)):
        z = zeilen[i].strip()
        if not z:
            continue
        if len(zeilen[i]) - len(zeilen[i].lstrip()) <= tief:
            if python:
                if z[0] in ")]}":
                    letzte = i + 1
                    continue
                return letzte
            if z[0] in "{)":                    # öffnende Klammer auf eigener Zeile, Ende einer langen Parameterliste
                continue
            return i + 1 if z[0] == "}" else t.nr
        letzte = i + 1
    return letzte if python else t.nr


# ---------------------------------------------------------------- Ausgabe
def _klasse(rel: str) -> int:
    """0 = Code, 1 = Tests, 2 = alles andere (Doku, Übersetzungen, Daten, erzeugte Dateien)."""
    from .project import is_test_path
    if not _sprache(rel) or re.search(r"\.min\.\w+$", rel.lower()):
        return 2
    return 1 if is_test_path(rel) else 0


def _verteilen(gruppen: dict[str, list[Treffer]], mal: int = 1) -> dict[str, int]:
    """Wie viele Treffer je Datei gezeigt werden (vom Anfang der Listen): reihum, Code zuerst, ein Viertel bleibt für
    Tests und Beiwerk."""
    zahl = dict.fromkeys(gruppen, 0)
    zeilen, zeichen = 0, 0

    def runde(dateien: list[str], anteil: float, schritt: int) -> None:
        nonlocal zeilen, zeichen
        offen = list(dateien)
        while offen:
            for rel in list(offen):
                for _ in range(schritt):
                    if zahl[rel] >= len(gruppen[rel]):
                        offen.remove(rel)
                        break
                    t = gruppen[rel][zahl[rel]]
                    kosten = len(ausschnitt(t.text, t.spalte)) + 8 + (0 if zahl[rel] else len(rel))
                    if zeilen + 1 > MAX_ZEILEN * mal * anteil or zeichen + kosten > MAX_ZEICHEN * mal * anteil:
                        return
                    zahl[rel] += 1
                    zeilen, zeichen = zeilen + 1, zeichen + kosten

    code = [r for r in gruppen if _klasse(r) == 0]
    rest = [r for r in gruppen if _klasse(r)]
    runde(code, 0.75 if rest else 1, 4)
    runde([r for r in rest if _klasse(r) == 1], 0.9, 2)
    runde([r for r in rest if _klasse(r) == 2], 1, 1)
    runde(code, 1, 4)
    return zahl


def _nummern(nummern: list[int], hoechstens: int = 25) -> str:
    return ", ".join(map(str, nummern[:hoechstens])) + (" …" if len(nummern) > hoechstens else "")


def ausgabe(project, treffer: list[Treffer], namen: list[str], mal: int = 1) -> str:
    """Text für das Modell, bei viel Platz mal so lang. Weggelassene Treffer werden mit Zeilennummer oder Dateiname genannt, nie verschwiegen."""
    defs = definitionen(project, namen, treffer)
    teile: list[str] = []
    if defs:
        teile.append("Defined at:")
        for t in defs:
            bis = _ende(project, t)
            teile.append(f"{t.rel}:{t.nr}{f'-{bis}' if bis > t.nr else ''}: {ausschnitt(t.text, t.spalte)}")
    schon = {(t.rel, t.nr) for t in defs}
    gruppen: dict[str, list[Treffer]] = {}
    for t in sorted(treffer, key=lambda t: (_klasse(t.rel), t.rel, t.nr)):
        if (t.rel, t.nr) not in schon:
            gruppen.setdefault(t.rel, []).append(t)
    if defs:
        teile.append("Other matches:" if gruppen else "No other matches.")
    if len(treffer) > MAX_ZEILEN * mal:               # es wird gekürzt: Köpfe von Funktionen und Klassen gehen vor
        for rel, liste in gruppen.items():
            datei = project.files.get(rel)
            koepfe = {x[0] for x in (datei.outline if datei else None) or []}
            liste.sort(key=lambda t: (t.nr not in koepfe, t.nr))
    zahl = _verteilen(gruppen, mal)
    for rel, liste in gruppen.items():
        n = zahl[rel]
        if not n:
            continue
        if len(liste) == 1:
            teile.append(f"{rel}:{liste[0].nr}: {ausschnitt(liste[0].text, liste[0].spalte)}")
            continue
        teile.append(f"{rel}:")
        teile += [f"  {t.nr}: {ausschnitt(t.text, t.spalte)}" for t in sorted(liste[:n], key=lambda t: t.nr)]
        if n < len(liste):
            wo = f", lines {_nummern(sorted(t.nr for t in liste[n:]))}" if _klasse(rel) < 2 else ""
            teile.append(f"  [{len(liste) - n} more in this file{wo}]")
    ohne = [rel for rel in gruppen if not zahl[rel]]
    if ohne:
        teile.append("[Not shown: " + ", ".join(f"{rel} ({len(gruppen[rel])})" for rel in ohne[:5])
                     + (f" and {len(ohne) - 5} more files" if len(ohne) > 5 else "") + "]")
    if any(zahl[r] < len(g) for r, g in gruppen.items()):
        teile.append("[Use path or a more exact pattern to see the rest]")
    return "\n".join(teile)
