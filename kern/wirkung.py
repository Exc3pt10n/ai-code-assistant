"""Wirkung einer Änderung: Wer hängt über mehrere Schritte an einer Stelle, und welche Tests erreichen sie?

Grundlage ist der Index aus abhaengigkeiten.py. Er kennt Namen, keine Typen: Was über ein Objekt aufgerufen wird
(`x.save()`), zur Laufzeit zusammengesetzt oder von einem Rahmenwerk gerufen wird, fehlt. Darum heißt es hier
„wahrscheinlich unbenutzt“, und gelöscht wird nie etwas.

`/impact` zeigt das im Chat, ohne Modell. Nach einer Änderung bekommt das Modell Kette und Tests von selbst (tools.py).
"""
from __future__ import annotations

import ast
import difflib
import re
from collections import Counter, deque
from dataclasses import dataclass, field

from . import sprache
from .abhaengigkeiten import DepIndex, bloecke, lang_of, _strip_comments, _strip_php
from .project import is_test_path

TIEFE = 6
MAX_KNOTEN = 600
MAX_LISTE = 15


@dataclass
class Betroffen:
    datei: str
    stufe: int                       # 1 = benutzt die Stelle selbst, 2 = benutzt einen Benutzer …
    zeile: int                       # nur bei Stufe 1 bekannt, sonst 0
    namen: list[str] = field(default_factory=list)      # eigene Funktionen/Klassen, die betroffen sind
    ueber: str = ""                  # Datei, über die es hierher führt


def kette(idx: DepIndex, rel: str, namen, tiefe: int = TIEFE) -> list[Betroffen]:
    """Alle Dateien, die direkt oder über andere Funktionen an `namen` aus `rel` hängen, nächste zuerst."""
    idx.build()
    out: dict[str, Betroffen] = {}
    todo = deque((rel, n, 0) for n in namen)
    gesehen = {(rel, n) for n in namen}
    while todo and len(gesehen) < MAX_KNOTEN:
        datei, name, stufe = todo.popleft()
        if stufe >= tiefe or not name:
            continue
        for block in (idx.ex.get(datei, {}).get("von") or {}).get(name, ()):      # in derselben Datei
            if block and (datei, block) not in gesehen:
                gesehen.add((datei, block))
                todo.append((datei, block, stufe))
        for f, zeile, _txt in idx.dependents(datei, {name}):
            b = out.get(f)
            if b is None and f != rel:
                b = out[f] = Betroffen(f, stufe + 1, zeile if stufe == 0 else 0, ueber=datei if stufe else "")
            for block in idx.benutzer(f, datei, name):
                if b and block and block not in b.namen:
                    b.namen.append(block)
                if (f, block) not in gesehen:
                    gesehen.add((f, block))
                    todo.append((f, block, stufe + 1))
    return sorted(out.values(), key=lambda b: (b.stufe, b.datei))


def geaenderte(rel: str, alt: str, neu: str) -> list[str]:
    """Namen der Funktionen, Klassen, Tabellen …, in denen sich etwas geändert hat (nach dem alten Stand)."""
    a, b = alt.replace("\r\n", "\n").split("\n"), neu.replace("\r\n", "\n").split("\n")
    zeilen: set[int] = set()
    for tag, i1, i2, _j1, _j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "insert":
            zeilen |= {i1, i1 + 1}               # eingefügt: die Funktion, in der beide Nachbarzeilen liegen
        elif tag != "equal":
            zeilen |= set(range(i1 + 1, i2 + 1))
    return [n for von, bis, n in deklarationen(rel, alt) if any(von <= z <= bis for z in zeilen)]


def deklarationen(rel: str, text: str) -> list[tuple[int, int, str]]:
    """[(erste, letzte Zeile, Name)] auf oberster Ebene."""
    text, lang = text.replace("\r\n", "\n"), lang_of(rel)
    if lang == "py":
        try:
            baum = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
        out = []
        for n in baum.body:
            ziele = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            for name in [n.name] if hasattr(n, "name") else [z.id for z in ziele if isinstance(z, ast.Name)]:
                out.append((min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", [])]), n.end_lineno, name))
        return out
    if lang == "abap":
        from .abhaengigkeiten import _abap
        return [(1, text.count("\n") + 1, n) for n in _abap(text)["dec"][:1]]
    return bloecke(lang, _strip_php(text, False) if lang == "php" else _strip_comments(text)) if lang else []


# ---------------------------------------------------------------- Kreise
def kreise(idx: DepIndex) -> list[list[str]]:
    """Dateien, die sich beim Laden im Kreis importieren (Python, JavaScript/TypeScript, PHP), je Gruppe ein kürzester
    Kreis. Importe in Funktionen und reine Typ-Importe zählen nicht: Sie laufen erst später oder gar nicht."""
    idx.build()
    kanten: dict[str, set[str]] = {}
    for ziel, liste in idx.rev.items():
        for importeur, zeile, namen in liste:
            d = idx.ex[importeur]
            if d["lang"] == "php" and namen or d["lang"] not in ("py", "js", "php") or zeile in (d.get("spaet") or ()):
                continue
            if any(l_ == zeile for l_, *_ in (d["imp"] if d["lang"] != "php" else d.get("datei", ()))):
                kanten.setdefault(importeur, set()).add(ziel)
    out = []
    for gruppe in _gruppen(kanten):
        out.append(min((w for s in sorted(gruppe) if (w := _zurueck(kanten, s, gruppe))), key=lambda w: (len(w), w)))
    return sorted(out, key=lambda w: (len(w), w))


def _gruppen(kanten: dict[str, set[str]]) -> list[set[str]]:
    """Stark zusammenhängende Gruppen mit mehr als einer Datei (Tarjan, ohne Rekursion)."""
    nr: dict[str, int] = {}
    tief: dict[str, int] = {}
    stapel: list[str] = []
    drin: set[str] = set()
    out = []
    for start in sorted(kanten):
        if start in nr:
            continue
        arbeit = [(start, iter(sorted(kanten[start])))]
        nr[start] = tief[start] = len(nr)
        stapel.append(start)
        drin.add(start)
        while arbeit:
            v, nachbarn = arbeit[-1]
            w = next(nachbarn, None)
            if w is not None:
                if w not in nr:
                    nr[w] = tief[w] = len(nr)
                    stapel.append(w)
                    drin.add(w)
                    arbeit.append((w, iter(sorted(kanten.get(w, ())))))
                elif w in drin:
                    tief[v] = min(tief[v], nr[w])
                continue
            arbeit.pop()
            if arbeit:
                tief[arbeit[-1][0]] = min(tief[arbeit[-1][0]], tief[v])
            if tief[v] == nr[v]:
                gruppe = set()
                while v not in gruppe:
                    gruppe.add(w := stapel.pop())
                    drin.discard(w)
                if len(gruppe) > 1:
                    out.append(gruppe)
    return out


def _zurueck(kanten: dict[str, set[str]], start: str, gruppe: set[str]) -> list[str]:
    """Kürzester Weg von `start` zurück zu `start` innerhalb der Gruppe."""
    her, todo = {start: ""}, deque([start])
    while todo:
        v = todo.popleft()
        for w in sorted(kanten.get(v, ())):
            if w == start:
                weg = [v]
                while her[weg[-1]]:
                    weg.append(her[weg[-1]])
                return weg[::-1]
            if w in gruppe and w not in her:
                her[w] = v
                todo.append(w)
    return []


# ---------------------------------------------------------------- wahrscheinlich unbenutzt
_WORT_RE = re.compile(r"[A-Za-z_$][\w$]*")
_DOKU = (".md", ".rst", ".txt", ".adoc", ".lock", ".log", ".csv")
_MAX_BYTES = 1_500_000


def _kandidaten(rel: str, text: str) -> list[tuple[int, int, str]]:
    """Funktionen und Klassen, bei denen eine fehlende Verwendung etwas sagt. Mit Dekorator, Attribut oder fremder
    Oberklasse ruft sie oft ein Rahmenwerk, darum bleiben sie draußen."""
    lang = lang_of(rel)
    if lang == "py":
        try:
            baum = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
        return [(n.lineno, n.end_lineno, n.name) for n in baum.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not n.decorator_list
                and not (isinstance(n, ast.ClassDef) and (n.bases or n.keywords)) and not n.name.startswith("__") and n.name != "main"]
    if lang not in ("js", "php", "java", "cs"):
        return []
    zeilen = text.split("\n")
    out = []
    for von, bis, name in deklarationen(rel, text):
        kopf, davor = zeilen[von - 1], zeilen[von - 2].strip() if von > 1 else ""
        if re.search(r"\b(?:function|class|interface|trait|enum|record|struct)\b", kopf, re.I) \
                and not re.search(r"\b(?:extends|implements|default)\b|\bclass\s+\w+[^{]*:", kopf) \
                and not davor.startswith(("@", "[", "#[")) and name not in ("Program", "Main", "Startup"):
            out.append((von, bis, name))
    return out


def unbenutzt(project) -> tuple[list[tuple[str, int, str]], list[tuple[str, int, str]]]:
    """(nirgends erwähnt, nur in Tests erwähnt): [(Datei, Zeile, Name)]. Es zählt jede Erwähnung im Projekt, auch in
    Zeichenketten, Vorlagen und Einstellungen; nur Dokumentation nicht."""
    with project.lock:
        dateien = sorted(project.files)
    code: Counter = Counter()
    tests: Counter = Counter()
    kand: list[tuple[str, int, str, int]] = []
    for rel in dateien:
        if rel.lower().endswith(_DOKU):
            continue
        try:
            p = project.root / rel
            if p.stat().st_size > _MAX_BYTES:
                continue
            text = p.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
        except OSError:
            continue
        test = is_test_path(rel)
        (tests if test else code).update(_WORT_RE.findall(text))
        if test:
            continue
        zeilen = text.split("\n")
        for von, bis, name in _kandidaten(rel, text):
            eigene = sum(w == name for z in zeilen[von - 1:bis] for w in _WORT_RE.findall(z))
            kand.append((rel, von, name, eigene))
    nie, nur_tests = [], []
    for rel, zeile, name, eigene in kand:
        if code[name] <= eigene:
            (nur_tests if tests[name] else nie).append((rel, zeile, name))
    return nie, nur_tests


# ---------------------------------------------------------------- Berichte
def _liste(zeilen: list[str], hoechstens: int = MAX_LISTE) -> str:
    rest = len(zeilen) - hoechstens
    return "\n".join("- " + z for z in zeilen[:hoechstens]) + ("\n- " + sprache.t("… und {0} weitere", rest) if rest > 0 else "")


def finden(project, was: str) -> list[tuple[str, list[str]]]:
    """Ziel eines `/impact`: Datei (alle ihre Namen), „datei:name“ oder Name → [(Datei, Namen)]."""
    idx = project.deps()
    idx.build()
    was = was.strip().strip("`\"'„“").replace("\\", "/")
    datei, _, name = was.rpartition(":")
    if datei and name.isdigit():
        datei, name = was[:-len(name) - 1], ""
    if not datei:
        datei, name = was, ""
    datei = datei.removeprefix("./")
    treffer = [r for r in idx.ex if r == datei] or [r for r in idx.ex if r.lower().endswith("/" + datei.lower()) or r.lower() == datei.lower()]
    if treffer:
        return [(r, [name] if name else _namen(idx, r)) for r in treffer]
    name = name or was.rstrip("()")
    genau = [(r, [n]) for r in idx.ex for n in _namen(idx, r) if n == name]
    return genau or [(r, [n]) for r in idx.ex for n in _namen(idx, r) if n.lower() == name.lower()]


def _namen(idx: DepIndex, rel: str) -> list[str]:
    d = idx.ex[rel]
    return list(dict.fromkeys([*d["dec"], *(d.get("sqldec") or ())]))


def bericht(project, was: str = "") -> str:
    """Antwort auf `/impact [Datei oder Name]`."""
    return _bericht_stelle(project, was) if was.strip() else _bericht_projekt(project)


def _bericht_stelle(project, was: str) -> str:
    idx, ziele = project.deps(), finden(project, was)
    if not ziele:
        return sprache.t("Im Projekt finde ich weder eine Datei noch eine Funktion, Klasse oder Tabelle „{0}“. Ausgewertet werden Python, "
                         "JavaScript/TypeScript, PHP, C#, Java/Kotlin, Go, SQL und ABAP.", was.strip())
    teile = []
    for rel, namen in ziele[:4]:
        titel = f"`{rel}`" if len(namen) != 1 else f"`{namen[0]}` ({rel})"
        alle = kette(idx, rel, namen)
        ohne_namen = {f for f, _ln, _n in idx.rev.get(rel, ())} - {b.datei for b in alle}
        if len(namen) != 1:
            alle += [Betroffen(f, 1, ln) for f, ln, _t in idx.dependents(rel) if f in ohne_namen]
        code, tests = [b for b in alle if not is_test_path(b.datei)], [b for b in alle if is_test_path(b.datei)]

        def zeile(b: Betroffen) -> str:
            return f"`{b.datei}{':' + str(b.zeile) if b.zeile else ''}`" + (f" ({', '.join(b.namen[:4])}{' …' if len(b.namen) > 4 else ''})"
                                                                         if b.namen else "") + \
                (sprache.t(", über `{0}`", b.ueber) if b.ueber else "")
        direkt, weiter = [zeile(b) for b in code if b.stufe == 1], [zeile(b) for b in code if b.stufe > 1]
        t = [f"**{titel}**"]
        t.append(sprache.t("Direkt betroffen ({0}):", len(direkt)) + "\n" + _liste(direkt) if direkt else
                 sprache.t("Keine andere Datei benutzt das direkt."))
        if weiter:
            t.append(sprache.t("Über andere Funktionen betroffen ({0}):", len(weiter)) + "\n" + _liste(weiter))
        t.append(sprache.t("Tests, die das erreichen ({0}):", len(tests)) + "\n" + _liste([f"`{b.datei}`" for b in tests]) if tests else
                 sprache.t("Kein Test erreicht das."))
        teile.append("\n\n".join(t))
    if len(ziele) > 4:
        teile.append(sprache.t("Den Namen gibt es noch {0}-mal. Genauer geht es mit „datei:name“.", len(ziele) - 4))
    return "\n\n".join(teile) + "\n\n" + sprache.t("Nicht erfasst: Aufrufe über Objekte (`x.speichern()`), zusammengesetzte Namen und Aufrufe "
                                                  "durch ein Rahmenwerk.")


def _bericht_projekt(project) -> str:
    idx = project.deps()
    ringe = kreise(idx)
    nie, nur_tests = unbenutzt(project)
    t = [sprache.t("Dateien, die sich im Kreis importieren ({0}):", len(ringe)) + "\n" +
         _liste([" → ".join(f"`{f}`" for f in [*w, w[0]]) for w in ringe]) if ringe else sprache.t("Keine Importe im Kreis.")]

    def orte(liste):
        return "\n" + _liste([f"`{n}` (`{r}:{z}`)" for r, z, n in liste], 25)
    t.append(sprache.t("Wahrscheinlich unbenutzt, der Name kommt sonst nirgends vor ({0}):", len(nie)) + orte(nie) if nie else
             sprache.t("Keine Funktion oder Klasse ohne Verwendung gefunden."))
    if nur_tests:
        t.append(sprache.t("Nur noch von Tests benutzt ({0}):", len(nur_tests)) + orte(nur_tests))
    if nie or nur_tests:
        t.append(sprache.t("Geändert habe ich nichts. Bitte vor dem Löschen prüfen: Andere Projekte oder ein Rahmenwerk können diese Namen "
                           "trotzdem benutzen. Methoden sind nicht dabei."))
    return "\n\n".join(t)


def notiz(project, rel: str, namen, direkt_genannt: bool) -> str:
    """Kurzer Hinweis ans Modell nach einer Änderung: was indirekt daran hängt und welche Tests es erreichen."""
    alle = kette(project.deps(), rel, namen)
    code = [b for b in alle if not is_test_path(b.datei) and b.stufe > (1 if direkt_genannt else 0)]
    tests = [b.datei for b in alle if is_test_path(b.datei)]
    teile = []
    if code:
        teile.append(("Indirectly affected: " if direkt_genannt else "Affected: ") + "; ".join(
            b.datei + (f" ({', '.join(b.namen[:3])})" if b.namen else "") for b in code[:6]) + (f"; {len(code) - 6} more files" if len(code) > 6 else ""))
    if tests:
        teile.append("Tests that reach it: " + ", ".join(tests[:6]) + (f", {len(tests) - 6} more" if len(tests) > 6 else ""))
    return f"[{', '.join(list(namen)[:4])}. {'. '.join(teile)}.]" if teile else ""
