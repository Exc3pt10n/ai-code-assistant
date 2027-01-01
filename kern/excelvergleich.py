"""Code aus Excel-Regeln mit den Werten vergleichen, die Excel gespeichert hat (`check_excel`).

Die App nimmt Eingaben und erwartete Ergebnisse selbst aus der Datei, führt den Code damit aus und vergleicht. Das Modell
liefert nur die Zuordnung (welche Zellen sind welches Argument). „Bestanden“ gibt es nur, wenn wirklich verglichen wurde:
Zellen ohne gespeichertes Ergebnis, mit HEUTE() oder mit Bezug auf andere Dateien zählen nicht, und bei Dateien, die Excel
seit der letzten Änderung nicht durchgerechnet hat, bleibt es bei „ohne Beleg“.
"""
from __future__ import annotations

import datetime
import json
import math
import re
from dataclasses import dataclass, field

from . import exceldatei as xl, sprache
from .excel import bereich, eingaben
from .exceldatei import Bereich, Fehlerwert, Mappe

MAX_FAELLE = 2000
MAX_TABELLE = 50_000                  # Zellen in einem Argument, das als ganze Tabelle übergeben wird
MARKE = "AICA-EXCEL:"

# Läuft im Python des Projekts: Funktion laden, je Fall aufrufen, Ergebnisse als eine Zeile ausgeben
AUFRUFER = r'''import datetime, importlib.util, inspect, json, os, sys, traceback

FAELLE, DATEI, FUNKTION = @ANGABEN@


def lesen(w):
    if isinstance(w, dict) and "$date" in w:
        t = w["$date"]
        return datetime.datetime.fromisoformat(t) if "T" in t else datetime.date.fromisoformat(t)
    return [lesen(x) for x in w] if isinstance(w, list) else w


def schreiben(w):
    if hasattr(w, "item") and not isinstance(w, (str, bytes)):
        w = w.item()
    if type(w).__name__ == "Decimal" or type(w).__name__ == "Fraction":
        return float(w)
    if hasattr(w, "value") and hasattr(w, "name"):
        return schreiben(w.value)
    if isinstance(w, (datetime.date, datetime.datetime)):
        return w.isoformat()
    if w is None or isinstance(w, (bool, int, float, str)):
        return w
    return {"$other": type(w).__name__ + " " + repr(w)[:80]}


def ausgeben(wert):
    aus.write("\nAICA-EXCEL:" + json.dumps(wert) + "\n")
    aus.flush()


def fehler(e):
    stellen = [t for t in traceback.extract_tb(e.__traceback__) if os.path.abspath(t.filename) == os.path.abspath(DATEI)]
    ort = " (line %d: %s)" % (stellen[-1].lineno, (stellen[-1].line or "")[:80]) if stellen else ""
    return {"$error": (type(e).__name__ + ": " + str(e))[:200] + ort}


with open(FAELLE, encoding="utf-8") as f:
    daten = json.load(f)
datei, name = DATEI, FUNKTION
sys.path[:0] = [os.path.dirname(datei), os.getcwd()]
aus, sys.stdout = sys.stdout, sys.stderr
modul = os.path.splitext(os.path.basename(datei))[0]
spec = importlib.util.spec_from_file_location(modul, datei)
sys.modules[modul] = m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
f = m
for teil in name.split("."):
    f = getattr(f, teil, None)
if f is None:
    da = [k for k, v in vars(m).items() if inspect.isfunction(v) and v.__module__ == modul]
    ausgeben({"$call": "%s has no function %s. It has: %s" % (os.path.basename(datei), name, ", ".join(da[:30]) or "no functions")})
    sys.exit()
fest = {k: lesen(v) for k, v in daten["fixed"].items()}
try:
    form = inspect.signature(f)
except (TypeError, ValueError):
    form = None
if form:
    namen = {**fest, **daten["cases"][0]}
    try:
        form.bind(**namen)
    except TypeError as e:
        frei = any(p.kind == p.VAR_KEYWORD for p in form.parameters.values())
        fremd = [] if frei else [k for k in namen if k not in form.parameters]
        fehlt = [k for k, p in form.parameters.items() if p.default is p.empty and k not in namen and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
        grund = "; ".join(["no value for " + ", ".join(fehlt)] * bool(fehlt) + ["unknown " + ", ".join(fremd)] * bool(fremd)) or str(e)
        ausgeben({"$call": "%s%s was called with the arguments %s: %s" % (name, form, ", ".join(namen), grund),
                  "extra": fremd if not fehlt else [], "rest": [k for k in namen if k not in fremd]})
        sys.exit()
out = []
for fall in daten["cases"]:
    try:
        out.append(schreiben(f(**fest, **{k: lesen(v) for k, v in fall.items()})))
    except Exception as e:
        out.append(fehler(e))
ausgeben(out)
'''


@dataclass
class Plan:
    """Was verglichen wird: je Fall eine Ergebniszelle und die Argumente dazu."""
    mappe: Mappe
    ziel: Bereich
    zellen: list = field(default_factory=list)            # Ergebniszellen, die als Beleg taugen
    faelle: list[dict] = field(default_factory=list)      # Argumente je Fall (Excel-Werte)
    fest: dict = field(default_factory=dict)              # Argumente, die für alle Fälle gleich sind
    art: dict = field(default_factory=dict)               # Argument -> wie es übergeben wird
    ohne: dict = field(default_factory=dict)              # Grund -> Zellen, die nicht zählen
    gesamt: int = 0
    nicht_uebergeben: list[str] = field(default_factory=list)
    zweifel: list[str] = field(default_factory=list)      # Gründe gegen die ganze Datei


GRUND = {"formel": "typed value, no formula", "leer": "empty", "fehlt": "no saved result", "zeit": "depends on today's date or a random number",
         "extern": "depends on another file", "gross": "too many cells behind it", "excelfehler": "Excel shows an error"}


def planen(m: Mappe, result: str, arguments: dict) -> Plan:
    if not isinstance(arguments, dict) or not arguments:
        raise xl.ExcelFehler(sprache.t("Es fehlen die Argumente, zum Beispiel {0}.", '{"menge": "Blatt!D5:D200"}'))
    ziel = _gelesen(m, bereich(m, result))
    b = m.blaetter[ziel.blatt]
    p = Plan(m, ziel)
    felder = _felder(ziel)
    n = len(felder)
    if n > MAX_TABELLE:
        raise xl.ExcelFehler(sprache.t("Der Bereich {0} ist zu groß.", result))
    p.gesamt = n
    je_fall, fest_zellen = {}, set()
    for name, text in arguments.items():
        text = str(text).strip()
        ganz = text.lower().startswith("all:")
        try:
            r = _gelesen(m, bereich(m, text[4:] if ganz else text, "" if "!" in text else ziel.blatt))
        except xl.ExcelFehler as e:                  # kleine Modelle geben hier gern Rechenausdrücke oder Wertelisten an
            raise xl.ExcelFehler(f"{e} {_hilfe(m, ziel)}") from e
        zellen = _felder(r)
        if len(zellen) > MAX_TABELLE:
            raise xl.ExcelFehler(sprache.t("Der Bereich {0} ist zu groß.", text))
        if r.blatt == ziel.blatt and not set(zellen).isdisjoint(felder):
            raise xl.ExcelFehler(sprache.t("Das Argument „{0}“ enthält die Ergebniszellen selbst. So wäre nichts geprüft.", name)
                                 + " " + _hilfe(m, ziel))
        w = m.blaetter[r.blatt].werte
        gleich = (r.z2 - r.z1, r.s2 - r.s1) == (ziel.z2 - ziel.z1, ziel.s2 - ziel.s1)
        if not ganz and gleich and n > 1:
            je_fall[name] = (r.blatt, zellen)
            p.art[name] = f"one value per case from {r.text()}"
        elif r.einzeln and not ganz:
            p.fest[name] = w.get(zellen[0])
            p.art[name] = f"same value for all cases from {r.text()}"
        else:
            breite = r.s2 - r.s1 + 1
            werte = [w.get(x) for x in zellen]
            p.fest[name] = werte if breite == 1 or r.z1 == r.z2 else [werte[i:i + breite] for i in range(0, len(werte), breite)]
            p.art[name] = f"whole range {r.text()} as a list" + (" of rows" if breite > 1 and r.z1 != r.z2 else "")
        if name not in je_fall:
            fest_zellen |= {(r.blatt, x) for x in zellen}
    gut = []
    for i, pos in enumerate(felder):
        g = _untauglich(m, ziel.blatt, pos, lambda i=i: fest_zellen | {(bl, z[i]) for bl, z in je_fall.values()})
        if g:
            p.ohne.setdefault(g, []).append(xl.adresse(*pos))
        else:
            gut.append(i)
    if len(gut) > MAX_FAELLE:                              # gleichmäßig über den Bereich, mit Anfang und Ende
        gut = [gut[round(k * (len(gut) - 1) / (MAX_FAELLE - 1))] for k in range(MAX_FAELLE)]
    for i in gut:
        p.zellen.append(felder[i])
        p.faelle.append({name: m.blaetter[bl].werte.get(z[i]) for name, (bl, z) in je_fall.items()})
    if gut:
        i = gut[0]
        rest = m.quellen(ziel.blatt, felder[i], fest_zellen | {(bl, z[i]) for bl, z in je_fall.values()})
        # Überschriften in einem Suchbereich sind keine Eingaben
        p.nicht_uebergeben = [f"{xl.blattname(bl)}!{xl.adresse(*q)}" for bl, q in rest
                              if not isinstance(m.blaetter[bl].werte.get(q), str)]
    if m.neu_rechnen:
        p.zweifel.append(sprache.t("Ein Programm hat die Datei geschrieben, Excel hat sie seitdem nicht durchgerechnet"))
    if m.manuell:
        p.zweifel.append(sprache.t("Die Berechnung steht in der Datei auf „manuell“, Ergebnisse können veraltet sein"))
    if b.gekuerzt:
        p.zweifel.append(sprache.t("Das Blatt ist zu groß und wurde nur teilweise gelesen"))
    return p


def _hilfe(m: Mappe, ziel: Bereich) -> str:
    """Für das Modell: So sehen Argumente aus, und das sind die passenden Bereiche."""
    ein = eingaben(m, ziel)
    return ("Every argument must be a cell range of the file, not a calculation and not a list of values. The app reads the values itself, "
            "also those of formula cells." + (f" The formulas in {ziel.text()} use: {'; '.join(ein[:10])}" if ein else ""))


def _gelesen(m: Mappe, r: Bereich) -> Bereich:
    """Werte hinter dem gelesenen Teil fehlen im Speicher und gälten sonst als leer."""
    b = m.blaetter[r.blatt]
    if b.gekuerzt and r.z2 > b.gelesen:
        raise xl.ExcelFehler(sprache.t("Das Blatt „{0}“ ist sehr groß. Vergleichen geht nur bis Zeile {1}.", b.name, b.gelesen))
    return r


def _felder(r: Bereich) -> list[tuple[int, int]]:
    if (r.z2 - r.z1 + 1) * (r.s2 - r.s1 + 1) > 4 * MAX_TABELLE:
        raise xl.ExcelFehler(sprache.t("Der Bereich {0} ist zu groß.", r.text()))
    return [(z, s) for z in range(r.z1, r.z2 + 1) for s in range(r.s1, r.s2 + 1)]


def _untauglich(m: Mappe, blatt: str, pos, bekannt) -> str:
    """Warum diese Ergebniszelle nichts belegt, sonst ""."""
    b = m.blaetter[blatt]
    if pos not in b.formeln and pos not in b.matrix:
        return "formel" if pos in b.werte else "leer"
    if pos not in b.werte:
        return "fehlt"
    if isinstance(b.werte[pos], Fehlerwert):
        return "excelfehler"
    g = m.zweifel(blatt, pos)
    if g:                                                  # HEUTE() in einer Zelle, die der Code als Wert bekommt, stört nicht
        g = m.zweifel(blatt, pos, bekannt())
    return next((x for x in ("fehlt", "zeit", "extern", "gross") if x in g), "")


# ------------------------------------------------------------------------------------------- Ausführen
def als_json(w, python: bool):
    if isinstance(w, list):
        return [als_json(x, python) for x in w]
    if isinstance(w, float):
        return int(w) if w.is_integer() and abs(w) < 1e15 else w
    if isinstance(w, (datetime.date, datetime.datetime)):
        return {"$date": w.isoformat()} if python else w.isoformat()
    return w.text if isinstance(w, Fehlerwert) else w


def daten(p: Plan, python: bool) -> str:
    return json.dumps({"fixed": {k: als_json(v, python) for k, v in p.fest.items()},
                       "cases": [{k: als_json(v, python) for k, v in f.items()} for f in p.faelle]}, ensure_ascii=False)


def skript(faelle, quelle, funktion: str) -> str:
    return AUFRUFER.replace("@ANGABEN@", ascii((str(faelle), str(quelle), funktion)))


def ergebnisse(ausgabe: str, python: bool) -> list | dict | None:
    """Die JSON-Liste aus der Ausgabe des Programms: bei Python hinter der Marke, sonst die letzte Liste.

    Passte schon der Aufruf nicht zur Python-Funktion, kommt {"$call": Grund}."""
    if python:
        stellen = [ausgabe.rfind(MARKE) + len(MARKE)] if MARKE in ausgabe else []
    else:
        stellen, i = [], len(ausgabe)
        while len(stellen) < 200 and (i := ausgabe.rfind("[", 0, i)) >= 0:
            if not ausgabe[ausgabe.rfind("\n", 0, i) + 1:i].strip():
                stellen.append(i)
    for i in stellen:
        try:
            wert, ende = json.JSONDecoder().raw_decode(ausgabe[i:].lstrip())
        except ValueError:
            continue
        if python and isinstance(wert, dict) and "$call" in wert:
            return wert
        if isinstance(wert, list) and (python or not ausgabe[i:].lstrip()[ende:].strip()):
            return wert
    return None


def gleich(excel, code) -> bool:
    """Gleicher Wert? Zahlen auf neun Stellen (Excel rechnet mit fünfzehn), leerer Text wie nichts."""
    if isinstance(excel, bool) or isinstance(code, bool):
        return isinstance(excel, bool) and isinstance(code, bool) and excel == code
    if isinstance(excel, float):
        return isinstance(code, (int, float)) and math.isfinite(code) and math.isclose(excel, code, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(excel, (datetime.date, datetime.datetime)):
        return isinstance(code, str) and code.removesuffix("T00:00:00") == excel.isoformat()
    return (code if code is not None else "") == (excel or "")


@dataclass
class Befund:
    ok: bool
    text: str            # für das Modell
    kurz: str            # Zeile am Schritt
    hinweis: str         # für den Nutzer
    falsch: bool = False  # verglichen, und es stimmt nicht (statt: nichts zu vergleichen oder kein Beleg)


def _code_text(w) -> str:
    if isinstance(w, dict):
        return w.get("$error") or "not a single value: " + str(w.get("$other", w))[:100]
    return xl.wert_text(float(w) if isinstance(w, int) and not isinstance(w, bool) else w)


def falscher_aufruf(p: Plan, antwort: dict) -> str:
    """Gesehen 27.12.2026: „40 of 40 differ“ ließ ein kleines Modell eine Stunde an der Rechnung suchen, dabei fehlte ein Parameter."""
    grund = str(antwort["$call"])[:600]
    extra, rest = ([k for k in antwort.get(x) or [] if k in {*p.fest, *(p.faelle[0] if p.faelle else ())}] for x in ("extra", "rest"))
    if extra and rest:
        # Gesehen 28.12.2026: Der Code war richtig und hatte die Sätze als Konstanten. Statt sie im Aufruf wegzulassen, baute das
        # Modell die Funktion eine Stunde lang um, bis sie falsch war.
        return (f"NOT COMPARED: the call has too many arguments, no value was checked yet. {grund}.\nDo not change the code for this. Call "
                f"check_excel again with the same path, result and function, and in 'arguments' only: {', '.join(rest)}. Leave out "
                f"{', '.join(extra)}: values that are constants in the code are not passed.")
    return (f"NOT COMPARED: the call does not fit the code, no value was checked yet. {grund}.\n"
            "'arguments' needs one entry for every parameter, named exactly like the parameter. Best let the function take the "
            f"inputs of the formula as parameters. {_hilfe(p.mappe, p.ziel)}")


def ausgelassen(p: Plan) -> str:
    return "; ".join(f"{len(z)} {GRUND[g]} ({', '.join(z[:4])}{' …' if len(z) > 4 else ''})" for g, z in p.ohne.items())


def ohne_faelle(p: Plan) -> Befund:
    return Befund(False, "NOT COMPARED: none of the result cells can serve as proof. " + ausgelassen(p) + ". Choose formula cells with "
                  "saved results, or pass the cells with today's date as an argument. If that is not possible, tell the user that the "
                  "code could not be checked against the file.",
                  sprache.t("nichts zu vergleichen"),
                  sprache.t("Kein Vergleich mit Excel möglich: Für {0} gibt es keine verwertbaren Ergebnisse in der Datei.", p.ziel.text()))


_RUNDEN = re.compile(r"\bROUND\(.*,\s*(\d{1,2})\)", re.I | re.S)


def _nur_gerundet(b, falsch: list) -> int:
    """Weicht alles um genau eine letzte Stelle ab, die ROUND in Excel lässt? Dann die Zahl der Stellen, sonst 0.

    Gesehen 27.12.2026: 2150,625 wird in Excel 2150,63, in Python 2150,62. Das Modell hielt das für unvermeidbar."""
    stellen = {int(m[1]) if (m := _RUNDEN.search(b.formel(q) or "")) else 0 for q, _, _ in falsch}
    if len(stellen) != 1 or not (n := stellen.pop()):
        return 0
    return n if all(isinstance(b.werte[q], float) and isinstance(w, (int, float)) and not isinstance(w, bool)
                    and abs(b.werte[q] - w) < 1.01 * 10 ** -n for q, _, w in falsch) else 0


def auswerten(p: Plan, werte: list) -> Befund:
    ort = p.ziel.text()
    n = len(p.zellen)
    if len(werte) != n:
        return Befund(False, f"NOT COMPARED: the program returned {len(werte)} results for {n} cases. It must print one result per case, "
                      "in the same order.", sprache.t("{0} statt {1} Ergebnisse", len(werte), n),
                      sprache.t("Kein Vergleich mit Excel: Das Programm lieferte {0} statt {1} Ergebnisse.", len(werte), n))
    b = p.mappe.blaetter[p.ziel.blatt]
    falsch = [(pos, f, w) for pos, f, w in zip(p.zellen, p.faelle, werte) if not gleich(b.werte[pos], w)]
    zeilen = []
    gezaehlt = n + sum(len(z) for g, z in p.ohne.items() if g != "leer")
    abbrueche = {w["$error"] for _, _, w in falsch if isinstance(w, dict) and "$error" in w}
    abbruch = len(falsch) == n and len(abbrueche) == 1 and all(isinstance(w, dict) and "$error" in w for _, _, w in falsch)
    if abbruch:
        zeilen.append(f"DIFFERENT: your code stops with the same error in all {n} cases, so no value was compared in {ort}. Fix this error "
                      f"first: {abbrueche.pop()}")
    elif falsch:
        zeilen.append(f"DIFFERENT: {len(falsch)} of {n} compared cells differ in {ort}.")
        for pos, f, w in falsch[:8]:
            args = ", ".join(f"{k}={xl.wert_text(v, 30)}" for k, v in f.items())
            zeilen.append(f"- {xl.adresse(*pos)}: Excel {xl.wert_text(b.werte[pos])}, your code {_code_text(w)}" + (f"   ({args})" if args else ""))
        if len(falsch) > 8:
            zeilen.append(f"  … (+{len(falsch) - 8})")
        if all(isinstance(b.werte[q], float) and isinstance(w, (int, float)) and abs(b.werte[q] - w) < 0.0051 for q, _, w in falsch):
            zeilen.append("All differences are tiny: check where the workbook rounds and where your code rounds.")
        elif stellen := _nur_gerundet(b, falsch):
            zeilen.append(f"Only the rounding differs. Excel's ROUND rounds halves away from zero and ignores binary noise after 15 digits, "
                          f"round() in Python and similar functions do not. This is an error in the code, fix it. In Python: "
                          f"float(Decimal(f\"{{x:.15g}}\").quantize(Decimal(\"1e-{stellen}\"), ROUND_HALF_UP)) with "
                          "'from decimal import Decimal, ROUND_HALF_UP'.")
        arten = {b.muster(q) if q in b.formeln else "" for q, _, _ in falsch}
        if len(falsch) < n / 2 and len({b.muster(q) if q in b.formeln else "" for q in p.zellen}) > 1:
            zeilen.append(f"The range contains different formulas; {len(arten)} of them are affected: "
                          + "; ".join(f"{xl.adresse(*q)} ={xl.kurz(xl.anzeige(b.formel(q) or '?'), 120)}" for q, _, _ in falsch[:2]))
        zeilen.append("Correct the rule in the code. Do not special-case single rows and do not copy expected values. If a cell in the "
                      "workbook itself breaks the rule, tell the user instead of imitating it.")
    else:
        zeilen.append(f"{'NO PROOF' if p.zweifel else 'MATCH'}: {n} of {n} compared cells in {ort} agree.")
    if p.zweifel:
        zeilen.append("The saved results are not reliable: " + "; ".join(p.zweifel) + ". Never call the code checked. The user can open the "
                      "file in Excel, let it calculate, save it and compare again.")
    if p.ohne:
        zeilen.append("Not compared: " + ausgelassen(p) + ".")
    if p.gesamt > n + sum(map(len, p.ohne.values())):
        zeilen.append(f"Compared {n} cells spread evenly over {p.gesamt}.")
    verschieden = {json.dumps(als_json(b.werte[q], False)) for q in p.zellen}
    schwach = n > 1 and len(verschieden) == 1
    if not falsch and (n < 3 or schwach):
        zeilen.append("Weak evidence: " + ("all compared results are the same value." if schwach else f"only {n} case(s).")
                      + " Say so to the user.")
    if p.nicht_uebergeben:
        zeilen.append("Values from the file that your code did not get as arguments, so they must be written into the code: "
                      + ", ".join(p.nicht_uebergeben[:12]) + (f" … (+{len(p.nicht_uebergeben) - 12})" if len(p.nicht_uebergeben) > 12 else "")
                      + ". Prefer arguments or named constants with the cell in a comment.")
    zeilen.append("Arguments: " + "; ".join(f"{k}: {v}" for k, v in p.art.items()))
    if abbruch:
        kurz = sprache.t("der Code bricht ab")
        hinweis = sprache.t("Kein Vergleich mit Excel ({0}): Der Code bricht in allen {1} Fällen mit einem Fehler ab.", ort, n)
    elif falsch:
        kurz = sprache.t("{0} von {1} Zellen weichen ab", len(falsch), n)
        hinweis = sprache.t("Vergleich mit Excel ({0}): {1} von {2} Zellen weichen ab.", ort, len(falsch), n)
    else:
        kurz = sprache.t("{0} von {1} Zellen stimmen", n, n) + (sprache.t(", aber ohne Beleg") if p.zweifel else "")
        hinweis = sprache.t("Vergleich mit Excel ({0}): {1} von {2} Zellen stimmen.", ort, n, n)
    if p.zweifel:
        hinweis += " " + sprache.t("Das ist kein Beleg: {0}. Öffne die Datei in Excel, speichere sie und lass noch einmal vergleichen.",
                                   "; ".join(p.zweifel))
    if gezaehlt > n:
        hinweis += " " + sprache.t("{0} Zellen ohne verwertbares Ergebnis zählen nicht mit.", gezaehlt - n)
    if not falsch and schwach:
        hinweis += " " + sprache.t("Alle Ergebnisse sind gleich, das belegt wenig.")
    return Befund(not falsch and not p.zweifel, "\n".join(zeilen), kurz, hinweis, bool(falsch))
