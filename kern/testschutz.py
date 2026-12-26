"""Schutz vorhandener Tests: Was darf das Modell an ihnen ändern, und was hat es geändert?

Modelle ersetzen beim „Test ergänzen“ gern einen vorhandenen Test oder ändern den erwarteten Wert, bis er grün ist. Deshalb:

* Entfernen darf das Modell Tests nur, wenn der Auftrag das verlangt.
* Umbenennen und Ersetzen geht, wenn der Auftrag verlangt, Tests anzupassen. Es dürfen dabei nicht weniger werden als vorher.
* Prüft ein vorhandener Test danach etwas anderes, erfährt es der Nutzer. Verboten ist es nicht: Ändert der Auftrag das
  Verhalten, ist der neue Wert richtig, und das kann die App nicht unterscheiden.

Gesehen 26.12.2026: „Passe den Test dazu an“, aber die App lehnte den neuen Namen ab. Der Test hieß danach „treats … as 0“ und
prüfte das Gegenteil.

Erkannt werden Tests in Python (def test_…) und JavaScript/TypeScript (it('…'), test('…'))."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

_I = re.IGNORECASE

# ---------- Was verlangt der Auftrag? ----------
_TEST = (r"(?:[\w./\\-]*[./\\_-])?(?:unit-?)?(?:tests?|testf[aä]lle?[ns]?|testnamen?|testdatei(?:en)?|specs?)(?:[._/\\][\w./\\-]+)?"
         r"(?![\w-])(?!\s+(?:data|server|environment|command|runner|system)\b)")
_FUELL = (r"(?:(?:auch|bitte|die|den|das|der|des|dem|alle|einen|dazu|name[ns]?|titel|erwartungen?|passend\w*|bestehend\w*|vorhanden\w*|"
          r"alte?[nrs]?|veraltet\w*|zugehörig\w*|dazugehörig\w*|betroffen\w*|entsprechend\w*|jeweilig\w*|the|all|of|also|please|existing|"
          r"old|outdated|matching|related|corresponding|affected|its|their|names?|titles?|expectations?|unit)\s+){0,5}")
_ANPASSEN = re.compile(
    r"\b(?:passe|ändere?|aktualisiere?|überarbeite|benenne?|ersetze?|tausche?|schreibe?(?=[^.\n]*\bum\b)|bringe?(?=[^.\n]*\bstand\b)|"
    r"ziehe?(?=[^.\n]*\bnach\b)|update|adjust|adapt|change|rename|replace|rewrite|revise|modify)\s+"
    # „Passe die Funktion und die Tests an“
    rf"(?:(?:[^\s.]+\s+){{1,5}}?(?:und|sowie|and)\s+)?{_FUELL}{_TEST}"
    r"(?!\s+(?:müssen|sollen|sollten|muss|soll|dürfen|must|should|have|has|still|need|needs|pass|run|laufen|bleiben)\b)|"
    # „Die Tests müssen angepasst werden“, „den Test auf das neue Verhalten anpassen“
    rf"(?<![\w-]){_TEST}\s+(?:(?!(?:und|and|dann|then)\b)[^\s.]+\s+){{0,6}}"
    r"(?:anpassen|anzupassen|angepasst|umbenennen|umzubenennen|umbenannt|ersetzen|zu\s+ersetzen|ersetzt|ändern|geändert|aktualisieren|"
    r"aktualisiert|überarbeiten|überarbeitet|umschreiben|umzuschreiben|umgeschrieben|nachziehen|nachzuziehen|nachgezogen|"
    r"auf\s+(?:den\s+)?(?:neue(?:n|sten)\s+)?stand\s+(?:zu\s+)?bringen|updated|adjusted|adapted|changed|renamed|replaced|rewritten)\b", _I)
_WEG = r"(?:lösch|entfern|remove|delete|drop)"
_ENTFERNEN = re.compile(
    # „Entferne foo und passe den Test an“ erlaubt nicht, den Test zu entfernen
    rf"\b{_WEG}\w*\b(?:(?!\b(?:passe?|änder|aktualisier|benenn|ersetz|schreib|ergänz|adjust|adapt|update|change|rename|write|add)\w*)"
    r"[^.\n]){0,40}\btests?\b|"
    rf"\btests?\b(?:(?!\b(?:und|and)\s+(?:lösche?|entferne?|remove|delete|drop)\b)[^.\n]){{0,40}}\b(?:ge)?{_WEG}\w*", _I)
_NICHT = re.compile(r"\b(?:nichts?(?!\s+mehr)|keine?[nmrs]?|ohne|not|don'?t|never|without|no)\b", _I)
_TEIL = re.compile(r"\n+|(?<=[.!?;:])\s+|,\s*|\s+(?=(?:aber|sondern|but|ohne|without)\b)", _I)


def _verlangt(text: str, muster: re.Pattern) -> bool:
    """Das letzte Wort dazu zählt: „Passe die Tests an“, später „lass die Tests doch, ändere die Tests nicht“."""
    from .agent import _BITTE
    ja = False
    for satz in re.split(r"\n+|(?<=[.!?])\s+", text or ""):
        if satz.rstrip().endswith("?") and not _BITTE.search(satz):
            continue
        for teil in _TEIL.split(satz):
            if muster.search(teil):
                ja = not _NICHT.search(teil)
    return ja


def anpassen_verlangt(text: str) -> bool:
    """Sollen vorhandene Tests angepasst werden? „Schreib einen Test“ zählt nicht: Dabei bleiben die alten, wie sie sind."""
    return _verlangt(text, _ANPASSEN)


def entfernen_verlangt(text: str) -> bool:
    return _verlangt(text, _ENTFERNEN)


# ---------- Was steht in einer Testdatei? ----------
_TEST_DEF = re.compile(r"^[ \t]*(?:async\s+)?def\s+(test\w*)\s*\(|"
                       r"\b(?:it|test)\s*\(\s*(['\"`])((?:(?!\2).){1,200})\2", re.M)


def namen(text: str) -> list[str]:
    """Testnamen in einer Testdatei (Python: def test_…, JavaScript/TypeScript: it('…') / test('…'))."""
    return list(dict.fromkeys(m.group(1) or m.group(3) for m in _TEST_DEF.finditer(text or "")))


def _anzahl(text: str) -> int:
    return sum(1 for _ in _TEST_DEF.finditer(text or ""))


# Was ein Test erwartet: Werte, Vergleiche und Prüfwörter. Umbenannte Funktionen und Variablen zählen nicht.
_STRING = r"\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"
_WERT = (r"\b\d[\w.]*|\b(?:true|false|none|null|undefined|nan|not|or|return|except|catch)\b|\b(?:pytest\.)?(?:skip|xfail)\w*|"
         r"\b(?:assert|expect)\w*|\.(?:to[A-Z]\w*|equals?|eql|above|below|least|most|include\w*|contains?|throws?|exist|match\w*|"
         r"rejects|resolves|strictEqual|deepEqual|notEqual)\b|[=!]==?|[<>]=?(?!>)|\|\||(?<![\w)\]])!(?!=)")
_ZEICHEN_PY = re.compile(rf"(?P<egal>\#[^\n]*)|(?P<wert>{_STRING}|{_WERT})", _I)
_ZEICHEN_JS = re.compile(rf"(?P<egal>//[^\n]*|/\*[\s\S]*?\*/|=>)|(?P<wert>{_STRING}|{_WERT})", _I)
_SCHWAECHT = re.compile(r"(?:pytest\.)?(?:skip|xfail)|(?:return|or|except|catch|not)$|\|\|$|!$", _I)


def _erwartungen(text: str, python: bool) -> dict[str, list[tuple[str, ...]]]:
    """Name → was die Tests dieses Namens erwarten (in JavaScript darf ein Name mehrfach vorkommen)."""
    zeilen = (text or "").split("\n")
    out: dict[str, list[tuple[str, ...]]] = {}
    for m in _TEST_DEF.finditer(text or ""):
        start = text.count("\n", 0, m.start(1) if m.group(1) else m.start())
        tiefe = len(zeilen[start]) - len(zeilen[start].lstrip())
        ende = start + 1
        while ende < len(zeilen):
            z = zeilen[ende]
            if z.strip() and len(z) - len(z.lstrip()) <= tiefe:
                if z.lstrip()[0] not in ")}]":
                    break
                if not (python and z.rstrip().endswith(":")):      # „) -> None:“ schließt nur den Kopf
                    ende += 1
                    break
            ende += 1
        if python:                                                  # @pytest.mark.parametrize(…) gehört dazu
            while start and zeilen[start - 1].strip() and (len(zeilen[start - 1]) - len(zeilen[start - 1].lstrip()) > tiefe
                                                           or zeilen[start - 1].lstrip()[0] in "@)]}"):
                start -= 1
        name = m.group(1) or m.group(3)
        muster = _ZEICHEN_PY if python else _ZEICHEN_JS
        werte = [z["wert"] for z in muster.finditer("\n".join(zeilen[start:ende])) if z["wert"]]
        if not python:
            titel = m.group(2) + m.group(3) + m.group(2)
            if titel in werte:
                werte.remove(titel)
        out.setdefault(name, []).append(tuple(w if w[0] in "\"'`" else w.lower() for w in werte))
    return out


def _nur_strenger(alt: tuple[str, ...], neu: tuple[str, ...]) -> bool:
    """Alles noch da und nur etwas dazugekommen, das den Test nicht aushebelt (skip, „or True“)?"""
    rest = iter(neu)
    if not all(w in rest for w in alt):
        return False
    return sum(map(bool, map(_SCHWAECHT.match, neu))) <= sum(map(bool, map(_SCHWAECHT.match, alt)))


@dataclass
class Vergleich:
    ersetzt: list[tuple[str, str]] = field(default_factory=list)      # (alter Name, neuer Name)
    entfernt: list[str] = field(default_factory=list)
    erwartung: list[str] = field(default_factory=list)                # prüft etwas anderes als vorher


def vergleiche(rel: str, vorher: str, nachher: str) -> Vergleich:
    """Was ist aus den Tests geworden, die es vorher schon gab?"""
    python = rel.lower().endswith((".py", ".pyw"))
    a, b, v = namen(vorher), namen(nachher), Vergleich()
    alt, neu = _erwartungen(vorher, python), _erwartungen(nachher, python)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op not in ("replace", "delete"):
            continue
        weg = [n for n in a[i1:i2] if n not in neu]
        dazu = [n for n in b[j1:j2] if n not in alt]
        v.ersetzt += zip(weg, dazu)
        v.entfernt += weg[len(dazu):]
    for name in a:
        if name in neu:
            rest = list(neu[name])
            for e in alt[name]:
                treffer = next((x for x in rest if x == e), None) or next((x for x in rest if _nur_strenger(e, x)), None)
                if treffer is None:
                    v.erwartung.append(name)
                    break
                rest.remove(treffer)
    return v


def verschwunden(vorher: str, nachher: str) -> list[str]:
    neu = set(namen(nachher))
    return [n for n in namen(vorher) if n not in neu]


def werden_weniger(stand_vor_auftrag: str, nachher: str) -> bool:
    return _anzahl(nachher) < _anzahl(stand_vor_auftrag)
