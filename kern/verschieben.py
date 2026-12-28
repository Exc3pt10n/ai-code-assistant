"""Eine Funktion, Klasse oder Konstante in eine andere Datei verschieben, samt Importen und Benutzern.

Python rechnet die App selbst: Was der Code braucht, wird im Ziel importiert, wer ihn benutzt, importiert ihn danach von
dort. Bei TypeScript und JavaScript macht das der Sprachserver.
Entstünde ein Kreis aus Importen oder bleibt etwas unklar, geschieht nichts und der Grund wird genannt.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import kleinfehler, pycheck, sprache
from .auslagern import Geht_nicht
from .kleinfehler import Quelle, _Projekt, _bindungen, _importe, _modulname, _schreibweise, _voller_name
from .pyfluss import FUNKTION, _erklaert, frei, gebunden


@dataclass
class Umzug:
    texte: dict[str, str]                                   # Pfad → neuer Inhalt
    offen: list[str] = field(default_factory=list)          # „Datei:Zeile“: Name in Anführungszeichen, bitte ansehen
    bleibt: list[str] = field(default_factory=list)         # Dateien, die den Namen weiter über die alte Datei holen


def python(quellen: dict[str, str], von: str, name: str, nach: str) -> Umzug:
    """quellen: alle Python-Dateien des Projekts (Zeilenenden \\n). Fehlt `name` in `von` und steht schon in `nach`, werden
    nur noch die Benutzer umgestellt."""
    if von == nach:
        raise Geht_nicht("source and target are the same file", sprache.t("Quelle und Ziel sind dieselbe Datei"))
    p = _Projekt({nach: "", **quellen})
    a, b = p.baum(von) if von in p.quellen else None, p.baum(nach)
    if a is None or b is None:
        raise Geht_nicht("one of the files does not exist or has a syntax error", sprache.t("eine der Dateien fehlt oder hat einen Syntaxfehler"))
    stellen = [n for n in a.body if name in _legt_an(n)]
    schon = any(name in _legt_an(n) for n in b.body)
    texte = dict(p.quellen)
    if not stellen and schon:
        im_ziel: set[str] = set()                           # von Hand verschoben: nur noch die Importe nachziehen
    else:
        if len(stellen) != 1 or name in gebunden([n for n in a.body if n is not stellen[0]]) or \
                isinstance(stellen[0], (ast.Assign, ast.AnnAssign)) and len(_legt_an(stellen[0])) != 1:
            raise Geht_nicht(f"'{name}' is not defined exactly once at the top level of {von}", sprache.t("„{0}“ steht nicht genau einmal in {1}", name, von))
        im_ziel = _versetzen(p, texte, von, nach, stellen[0], name)
    zug = Umzug({})
    _benutzer(p, texte, von, nach, name, zug)
    zug.offen = list(dict.fromkeys(zug.offen + (_ausgetauscht(p, von, stellen[0]) if stellen else [])))
    zug.texte = {r: t for r, t in texte.items() if t != quellen.get(r, "")}
    _pruefen(p, zug, quellen, im_ziel)
    return zug


def _stand(p: _Projekt, texte: dict[str, str]) -> _Projekt:
    """Projekt mit geänderten Texten; unveränderte Dateien werden nicht noch einmal gelesen."""
    q = _Projekt(texte)
    q._baeume = {r: t for r, t in p._baeume.items() if texte.get(r) == p.quellen.get(r)}
    return q


def _legt_an(n: ast.stmt) -> set[str]:
    if isinstance(n, (*FUNKTION, ast.ClassDef)):
        return {n.name}
    ziele = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) and n.value else []
    return set().union(set(), *map(gebunden, ziele))


def _relativ(datei: str, voll: str) -> str | None:
    """Voller Modulname, relativ zum Ordner von `datei` geschrieben."""
    ordner, teile, gleich = datei.split("/")[:-1], voll.split("."), 0
    while gleich < min(len(ordner), len(teile)) and ordner[gleich] == teile[gleich]:
        gleich += 1
    return "." * (len(ordner) - gleich + 1) + ".".join(teile[gleich:]) if gleich else None


def _schreiben(p: _Projekt, datei: str, ziel: str, name: str, als: str = "") -> Quelle:
    """`from ziel import name`, geschrieben wie in `datei` üblich."""
    q = _schreibweise(p, datei, ziel, name)
    if q is None and any(p.datei(d, _voller_name(d, n) or "") and (_voller_name(d, n) or "").count(".") and not n.level
                         for d in p.quellen if (t := p.baum(d)) for n in _importe(t) if isinstance(n, ast.ImportFrom)):
        q = Quelle(_modulname(ziel), name)                  # im Projekt sind volle Namen üblich
    if q is None or p.datei(datei, _aufgeloest(datei, q.modul), q.modul.startswith(".")) != ziel:
        raise Geht_nicht(f"it is unclear how {datei} has to import {ziel}", sprache.t("unklar, wie {0} die Datei {1} importieren muss", datei, ziel))
    return Quelle(q.modul, name, als if als != name else "")


def _aufgeloest(datei: str, modul: str) -> str:
    stufe = len(modul) - len(modul.lstrip("."))
    return _voller_name(datei, ast.ImportFrom(module=modul.lstrip(".") or None, names=[], level=stufe)) or ""


def _versetzen(p: _Projekt, texte: dict[str, str], von: str, nach: str, knoten: ast.stmt, name: str) -> set[str]:
    """Code aus `von` nach `nach` bringen und dort importieren, was er braucht."""
    a, b = p.baum(von), p.baum(nach)
    if any(isinstance(n, ast.Global) for n in ast.walk(knoten)):
        raise Geht_nicht("the code changes global variables of its file", sprache.t("der Code ändert globale Variablen seiner Datei"))
    braucht = frei(knoten) - {name}
    if fest := braucht & {"__file__", "__name__", "__package__"}:
        raise Geht_nicht(f"the code uses {', '.join(sorted(fest))}, which would change its meaning", sprache.t("der Code benutzt {0}", ", ".join(sorted(fest))))
    andere = [n for n in a.body if n is not knoten]
    aussen, importe, da = gebunden(andere), _bindungen(von, a), _bindungen(nach, b)
    if any(name in _erklaert(n, ast.Global) for n in ast.walk(a) if isinstance(n, FUNKTION)):
        raise Geht_nicht(f"'{name}' is changed with global in {von}", sprache.t("„{0}“ wird mit global geändert", name))

    zeilen = texte[von].split("\n")
    erste = min([knoten.lineno] + [d.lineno for d in getattr(knoten, "decorator_list", [])])
    nachbar_vor = max([n.end_lineno for n in a.body if n.end_lineno < erste], default=0)
    if erste <= nachbar_vor or any(n.lineno <= knoten.end_lineno and n is not knoten and n.end_lineno >= erste for n in a.body):
        raise Geht_nicht("several statements share one line", sprache.t("mehrere Anweisungen stehen in einer Zeile"))
    while erste - 1 > nachbar_vor and zeilen[erste - 2].startswith("#") and not re.match(r"#!|#.*coding[:=]|#\s*[-=]{3}", zeilen[erste - 2]):
        erste -= 1
    code = zeilen[erste - 1:knoten.end_lineno]

    # Ziel: der Name darf dort nur vorkommen, wenn er bisher aus der alten Datei kam
    ziel_text = texte[nach]
    if name in gebunden(b.body):
        q = da.get(name)
        if not q or p.datei(nach, q[1], q[0].modul.startswith(".")) != von or q[0].name != name:
            raise Geht_nicht(f"{nach} already has a '{name}'", sprache.t("„{0}“ gibt es in {1} schon", name, nach))
        ziel_text = _import_raus(ziel_text, nach, p, von, name)[0]
    neue: list[Quelle] = []
    zurueck = []
    for n in sorted(braucht & aussen):
        if n in importe:
            q, voll = importe[n]
            datei = p.datei(von, voll, q.modul.startswith("."))
            if n in da:
                q2, voll2 = da[n]
                if (p.datei(nach, voll2, q2.modul.startswith(".")) or voll2, q2.name) != (datei or voll, q.name):
                    raise Geht_nicht(f"'{n}' means something else in {nach}", sprache.t("„{0}“ bedeutet in {1} etwas anderes", n, nach))
                continue
            if datei == nach and q.name:
                if (q.als or q.name) != q.name:
                    raise Geht_nicht(f"'{n}' is an alias for a name in {nach}", sprache.t("„{0}“ bedeutet in {1} etwas anderes", n, nach))
                continue                                    # kam ohnehin aus der Zieldatei
            if q.modul.startswith(".") and von.split("/")[:-1] != nach.split("/")[:-1]:
                modul = _relativ(nach, voll)
                if modul is None:
                    raise Geht_nicht(f"the relative import of '{n}' does not work from {nach}", sprache.t("der relative Import von „{0}“ geht dort nicht", n))
                q = Quelle(modul, q.name, q.als)
            elif not q.modul.startswith(".") and p.datei(nach, voll) != datei:
                raise Geht_nicht(f"the import of '{n}' would find another file from {nach}", sprache.t("der Import von „{0}“ fände dort eine andere Datei", n))
            neue.append(q)
        elif any(n in _legt_an(k) for k in andere):
            zurueck.append(n)
        else:
            raise Geht_nicht(f"'{n}' is set conditionally in {von} (try or if)", sprache.t("„{0}“ entsteht in {1} nur unter einer Bedingung", n, von))
        if n in gebunden(b.body):
            raise Geht_nicht(f"'{n}' means something else in {nach}", sprache.t("„{0}“ bedeutet in {1} etwas anderes", n, nach))
    noetig = name in frei(andere)                           # braucht die alte Datei den Namen selbst noch?
    if zurueck and (noetig or p.erreicht(von, nach)):
        raise Geht_nicht(f"it needs {', '.join(zurueck)} from {von}, and {von} needs {nach}: that would be a circular import. "
                         "Move these names as well, or first", sprache.t("er braucht {0} aus {1}, das gäbe einen Import im Kreis", ", ".join(zurueck), von))
    if noetig and p.erreicht(nach, von):
        raise Geht_nicht(f"{nach} already imports {von}: that would be a circular import", sprache.t("{0} importiert {1} schon, das gäbe einen Import im Kreis", nach, von))
    neue += [_schreiben(p, nach, von, n) for n in zurueck]

    # Alte Datei: Code weg, Lücke schließen
    ende = knoten.end_lineno
    while ende < len(zeilen) - 1 and not zeilen[ende].strip():
        ende += 1
    rest = zeilen[:erste - 1] + zeilen[ende:]
    texte[von] = "\n".join(rest).rstrip("\n") + "\n" if ende >= len(zeilen) - 1 else "\n".join(rest)
    # Neue Datei: vor einem „if __name__“ am Ende, sonst ganz hinten
    ziel_baum = ast.parse(ziel_text)
    letzter = ziel_baum.body[-1] if ziel_baum.body else None
    z = ziel_text.split("\n")
    if isinstance(letzter, ast.If) and "__name__" in ast.dump(letzter.test):
        ab = letzter.lineno - 1
        while ab and z[ab - 1].startswith("#"):
            ab -= 1
        ziel_text = "\n".join([*z[:ab], *code, "", "", *z[ab:]])
    else:
        abstand = "\n" if isinstance(knoten, (ast.Assign, ast.AnnAssign)) and isinstance(letzter, (ast.Assign, ast.AnnAssign, type(None))) else "\n\n\n"
        ziel_text = (ziel_text.rstrip("\n") + abstand if ziel_text.strip() else "") + "\n".join(code) + "\n"
    texte[nach] = ziel_text
    if any(isinstance(n, ast.ImportFrom) and n.module == "__future__" for n in a.body) and "from __future__" not in ziel_text:
        zukunft = {x.name for n in a.body if isinstance(n, ast.ImportFrom) and n.module == "__future__" for x in n.names}
        if b.body and _anmerkungen(knoten):
            raise Geht_nicht(f"{von} uses 'from __future__ import', {nach} does not", sprache.t("{0} benutzt from __future__, {1} nicht", von, nach))
        if not b.body:
            neue.insert(0, Quelle("__future__", ", ".join(sorted(zukunft))))
    for q in neue:
        _import_rein(p, texte, nach, q)
    if noetig:
        _import_rein(p, texte, von, _schreiben(p, von, nach, name))
    texte[von] = kleinfehler.ueberfluessige(_stand(p, texte), von, p.quellen[von], texte[von])[0]
    return set(zurueck)


def _anmerkungen(knoten) -> bool:
    return any(isinstance(n, ast.arg) and n.annotation or isinstance(n, FUNKTION) and n.returns or isinstance(n, ast.AnnAssign)
               for n in ast.walk(knoten))


def _import_rein(p: _Projekt, texte: dict[str, str], datei: str, q: Quelle) -> None:
    neu = kleinfehler.import_einfuegen(p, datei, texte[datei], q, 10**9)
    if neu is None:
        raise Geht_nicht(f"no safe place for '{q.text()}' in {datei}", sprache.t("in {0} ist keine sichere Stelle für den Import", datei))
    texte[datei] = neu


def _import_raus(text: str, datei: str, p: _Projekt, modul_datei: str, name: str) -> tuple[str, list[tuple[int, str, str]]]:
    """Text ohne `name` in allen `from modul_datei import …`; dazu [(Zeile davor, Einzug, Alias)] der Fundstellen."""
    zeilen, stellen = text.split("\n"), []
    funde = [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.ImportFrom) and (m := _voller_name(datei, n)) is not None
             and p.datei(datei, m, bool(n.level)) == modul_datei and any(a.name == name for a in n.names)]
    for n in sorted(funde, key=lambda n: -n.lineno):
        kopf, schluss = zeilen[n.lineno - 1], zeilen[n.end_lineno - 1]
        einzug = kopf[:len(kopf) - len(kopf.lstrip())]
        if n.col_offset != len(einzug.encode()) or schluss.encode()[n.end_col_offset:].decode().strip()[:1] not in ("", "#"):
            raise Geht_nicht(f"{datei}:{n.lineno} has several statements on one line", sprache.t("mehrere Anweisungen stehen in einer Zeile"))
        bleibt = [a for a in n.names if a.name != name]
        neu: list[str] = []
        if bleibt and n.lineno != n.end_lineno and len({a.lineno for a in n.names}) == len(n.names) \
                and not {n.lineno, n.end_lineno} & {a.lineno for a in n.names}:
            weg = {a.lineno for a in n.names if a.name == name}
            neu = [zeilen[k - 1] for k in range(n.lineno, n.end_lineno + 1) if k not in weg]
        elif bleibt:
            liste = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in bleibt)
            rest = schluss.encode()[n.end_col_offset:].decode()
            zeile = f"{einzug}from {'.' * n.level}{n.module or ''} import {liste}{rest}"
            neu = [zeile] if len(zeile) <= max(100, max(map(len, zeilen))) or n.lineno == n.end_lineno else \
                [zeile[:zeile.index(" import ") + 8] + "(", *[f"{einzug}    {t}," for t in liste.split(", ")], einzug + ")" + rest]
        stellen = [(z + len(neu) - (n.end_lineno - n.lineno + 1), e, al) for z, e, al in stellen]
        stellen += [(n.lineno - 1 + len(neu), einzug, a.asname or name) for a in n.names if a.name == name]
        zeilen[n.lineno - 1:n.end_lineno] = neu
    return "\n".join(zeilen), stellen


def _benutzer(p: _Projekt, texte: dict[str, str], von: str, nach: str, name: str, zug: Umzug) -> None:
    """Alle anderen Dateien: Import umstellen. Wer den Namen über das Modul holt (`alt.name`), bekommt ihn weiter von dort."""
    ueber_modul, stamm = [], PurePosixPath(von).stem
    in_text = re.compile(rf"""["'][^"'\n]*\b{re.escape(stamm)}\.{re.escape(name)}\b[^"'\n]*["']""")
    for datei, text in p.quellen.items():
        if name not in text or datei in (von, nach):
            continue
        baum = p.baum(datei)
        if baum is None:
            if re.search(rf"\b{re.escape(stamm)}\b", text):
                raise Geht_nicht(f"{datei} has a syntax error and may use it", sprache.t("{0} hat einen Syntaxfehler", datei))
            continue
        for nr, z in enumerate(text.split("\n"), 1):
            if in_text.search(z):
                zug.offen.append(f"{datei}:{nr}")
        neu, stellen = _import_raus(text, datei, p, von, name)
        if stellen:
            zeilen = neu.split("\n")
            for ab, einzug, als in sorted(stellen, reverse=True):
                zeilen.insert(ab, einzug + _schreiben(p, datei, nach, name, als).text())
            texte[datei] = "\n".join(zeilen)
        if _ueber_modul(p, datei, baum, von, name):
            ueber_modul.append(datei)
    zug.bleibt = sorted(ueber_modul)
    if ueber_modul and name not in gebunden(ast.parse(texte[von]).body):
        if p.erreicht(nach, von) or _stand(p, texte).erreicht(nach, von):
            raise Geht_nicht(f"{', '.join(ueber_modul[:3])} use it as {stamm}.{name}, and {von} cannot import it back without a circular import",
                             sprache.t("{0} benutzt es als {1}, und das gäbe einen Import im Kreis", ueber_modul[0], f"{stamm}.{name}"))
        q = _schreiben(p, von, nach, name)
        _import_rein(p, texte, von, q)
        if not re.search(r"^\[tool\.ruff|noqa", texte[von], re.M):
            return
        texte[von] = re.sub(rf"^({re.escape(q.text())})$", r"\1  # noqa: F401", texte[von], count=1, flags=re.M)


def _ausgetauscht(p: _Projekt, von: str, knoten: ast.stmt) -> list[str]:
    """Tests, die in der alten Datei etwas austauschen, das der Code benutzt (`monkeypatch.setattr(alt, "helfer", …)`): Am
    neuen Ort wirkt das nicht mehr."""
    braucht, stamm, out = frei(knoten), PurePosixPath(von).stem, []
    for datei, text in p.quellen.items():
        if stamm not in text or datei == von or (baum := p.baum(datei)) is None:
            continue
        aliase = _aliase(p, datei, baum, von)
        for n in ast.walk(baum):
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in braucht and ast.unparse(n.value) in aliase:
                out.append(f"{datei}:{n.lineno}")          # alt.helfer = …
            if isinstance(n, ast.Call) and n.args and isinstance(k := (n.args[1] if len(n.args) > 1 else n.args[0]), ast.Constant) \
                    and (k.value in braucht and isinstance(n.args[0], (ast.Name, ast.Attribute)) and ast.unparse(n.args[0]) in aliase
                         or isinstance(k0 := n.args[0], ast.Constant) and isinstance(k0.value, str)
                         and k0.value.split(".")[-1] in braucht and k0.value.split(".")[-2:-1] == [stamm]):
                out.append(f"{datei}:{n.lineno}")
    return out


def _aliase(p: _Projekt, datei: str, baum: ast.Module, von: str) -> set[str]:
    """Unter welchen Namen kennt `datei` das Modul `von`?"""
    aliase = set()
    for n in ast.walk(baum):
        if isinstance(n, ast.Import):
            aliase |= {a.asname or a.name for a in n.names if p.datei(datei, a.name) == von}
        elif isinstance(n, ast.ImportFrom) and (m := _voller_name(datei, n)) is not None:
            aliase |= {a.asname or a.name for a in n.names if p.datei(datei, f"{m}.{a.name}" if m else a.name, bool(n.level)) == von}
    return aliase


def _ueber_modul(p: _Projekt, datei: str, baum: ast.Module, von: str, name: str) -> bool:
    aliase = _aliase(p, datei, baum, von)
    for n in ast.walk(baum):
        if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) \
                and p.datei(datei, _voller_name(datei, n) or "", bool(n.level)) == von:
            return True
        if isinstance(n, ast.Attribute) and n.attr == name and ast.unparse(n.value) in aliase:
            return True
        if isinstance(n, ast.Call) and any(isinstance(x, ast.Constant) and x.value == name for x in n.args) \
                and any(isinstance(x, ast.Name) and x.id in aliase for x in n.args):
            return True                                     # monkeypatch.setattr(alt, "name", …), getattr(alt, "name")
    return False


def _pruefen(p: _Projekt, zug: Umzug, vorher: dict[str, str], zurueck: set[str]) -> None:
    q = _stand(p, {**p.quellen, **zug.texte})
    for datei, text in zug.texte.items():
        if q.baum(datei) is None:
            raise Geht_nicht(f"{datei} would not be valid Python afterwards", sprache.t("das Ergebnis wäre kein gültiges Python"))
        if pycheck.new_undefined_names(vorher.get(datei, ""), text):
            raise Geht_nicht(f"{datei} would use undefined names afterwards", sprache.t("danach fehlten Namen"))
        for f in q.laedt(datei):
            if q.erreicht(f, datei) and not (f in p.laedt(datei) and p.erreicht(f, datei)):
                raise Geht_nicht(f"{datei} and {f} would import each other", sprache.t("{0} und {1} würden sich im Kreis importieren", datei, f))


# ---------------------------------------------------------------- TypeScript und JavaScript
def typescript(root: Path, texte: dict[str, str], von: str, name: str, nach: str, trust: bool) -> Umzug:
    """Über den Sprachserver („Move to file“). texte: Inhalte der JS/TS-Dateien des Projekts."""
    from . import sprachserver
    from .wirkung import deklarationen
    treffer = [d for d in deklarationen(von, texte.get(von, "")) if d[2] == name]
    if len(treffer) != 1 or von == nach:
        raise Geht_nicht(f"'{name}' is not defined exactly once at the top level of {von}", sprache.t("„{0}“ steht nicht genau einmal in {1}", name, von))
    if any(d[2] == name for d in deklarationen(nach, texte.get(nach, ""))):
        raise Geht_nicht(f"{nach} already has a '{name}'", sprache.t("„{0}“ gibt es in {1} schon", name, nach))
    a, b, _n = treffer[0]
    zeilen = texte[von].split("\n")
    with sprachserver.ts_umbau(root, von, texte[von], trust) as frage:
        if frage is None:
            raise Geht_nicht("this needs the TypeScript language server, which is not available here",
                             sprache.t("dafür fehlt der TypeScript-Sprachserver („Werkzeuge einrichten“)"))
        ziel = str((Path(root) / nach).resolve())
        antwort = frage("getEditsForRefactor", {
            "startLine": a, "startOffset": 1, "endLine": b, "endOffset": sprachserver.utf16_col(zeilen[b - 1], len(zeilen[b - 1])) + 1,
            "refactor": "Move to file", "action": "Move to file", "interactiveRefactorArguments": {"targetFile": ziel}})
        edits = (antwort or {}).get("edits") or []
        try:
            neu = sprachserver.ts_aendern(texte, root, edits)
        except ValueError as e:
            raise Geht_nicht("files outside the project would change", sprache.t("dabei würden Dateien außerhalb des Projekts geändert")) from e
    if von not in neu or nach not in neu or not any(d[2] == name for d in deklarationen(nach, neu[nach])):
        raise Geht_nicht("the TypeScript server cannot move this", sprache.t("der Sprachserver kann das nicht verschieben"))
    if fremd := [r for r in neu if r not in texte and r != nach]:
        raise Geht_nicht(f"files that are not part of the project would change: {', '.join(fremd[:3])}",
                         sprache.t("dabei würden Dateien außerhalb des Projekts geändert"))

    def laedt(datei: str, andere: str) -> bool:
        stamm = re.sub(r"\.\w+$", "", PurePosixPath(andere).name)
        return bool(re.search(rf"""(?:\bfrom\s*|\brequire\(\s*)["'][^"']*\b{re.escape(stamm)}(?:\.\w+)?["']""", neu.get(datei) or ""))
    if laedt(von, nach) and laedt(nach, von):
        raise Geht_nicht(f"{von} and {nach} would import each other. Move the names it needs as well, or first",
                         sprache.t("{0} und {1} würden sich im Kreis importieren", von, nach))
    return Umzug(neu)
