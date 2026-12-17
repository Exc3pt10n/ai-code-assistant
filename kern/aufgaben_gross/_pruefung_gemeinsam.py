"""Gemeinsames Prüfwerkzeug für die Aufgaben am großen Testprojekt (Pygments).

Wird zusammen mit der versteckten Prüfung einer Aufgabe ins Projekt kopiert und danach wieder entfernt.
Es führt die vorhandenen Tests des Projekts ohne pytest aus (nur Standardbibliothek):
- alle Golden-Dateien unter tests/snippets und eine Auswahl unter tests/examplefiles
  (Eingabe + erwartete Token – genau wie tests/conftest.py),
- ausgewählte Testmodule unter tests/ mit einem kleinen pytest-Ersatz.

Gezählt werden nur Rückschritte: Tests, die auf dem unveränderten Original grün waren (_pruefung_basis.json),
müssen grün bleiben. Tests, die auf diesem Rechner schon im Original nicht laufen, zählen nicht.

Basislauf (einmal je Rechner, macht die App selbst):
    python _pruefung_gemeinsam.py --basis <projektordner> <ausgabe.json>
"""
import contextlib
import inspect
import io
import json
import math
import os
import random
import re
import sys
import types
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

# Testmodule, die mit dem Ersatz laufen (keine Zusatzpakete, keine Unterprozesse)
MODULE = [
    "test_basic_api", "test_cmdline", "test_coffeescript", "test_func", "test_graphql", "test_groff_formatter",
    "test_html_formatter", "test_html_formatter_linenos_elements", "test_inherit", "test_irc_formatter",
    "test_latex_formatter", "test_markup", "test_modeline", "test_mysql", "test_pangomarkup_formatter",
    "test_perllexer", "test_raw_token", "test_regexlexer", "test_regexopt", "test_rtf_formatter", "test_ruby",
    "test_sql", "test_templates", "test_terminal_formatter", "test_theorem", "test_tnt", "test_token",
    "test_unistring", "test_using_api", "test_util", "test_words",
]
# Golden-Dateien unter tests/examplefiles: nur diese Ordner (alle wären zu langsam)
BEISPIELE = ["c", "cpp", "csharp", "css", "html", "javascript", "nemerle", "python", "typst"]


# ---------------------------------------------------------------- kleiner pytest-Ersatz

class Ueberspringen(Exception):
    pass


class _Info:
    def __init__(self, e=None):
        self.value, self.type = e, type(e) if e is not None else None

    @property
    def typename(self):
        return self.type.__name__ if self.type else ""

    def match(self, muster):
        assert re.search(muster, str(self.value)), f"{muster!r} passt nicht zu {str(self.value)!r}"
        return True


class _Raises:
    def __init__(self, exc, match=None):
        self.exc, self.muster, self.info = exc, match, _Info()

    def __enter__(self):
        return self.info

    def __exit__(self, typ, wert, tb):
        if typ is None:
            raise AssertionError(f"DID NOT RAISE {self.exc}")
        if not issubclass(typ, self.exc):
            return False
        self.info.value, self.info.type = wert, typ
        if self.muster is not None:
            self.info.match(self.muster)
        return True


def raises(exc, *args, match=None, **kwargs):
    if args:
        fn, *rest = args
        try:
            fn(*rest, **kwargs)
        except exc as e:
            return _Info(e)
        raise AssertionError(f"DID NOT RAISE {exc}")
    return _Raises(exc, match)


class _Param:
    def __init__(self, *values, id=None, marks=()):
        self.values, self.id = values, id
        marks = marks if isinstance(marks, (list, tuple)) else [marks]
        self.skip = next((m._ist_skip for m in marks if getattr(m, "_ist_skip", None)), None)


def param(*values, id=None, marks=()):
    return _Param(*values, id=id, marks=marks)


def _skip_marke(grund="übersprungen"):
    def deko(fn):
        fn._skip = grund
        return fn
    deko._ist_skip = grund or "übersprungen"      # auch als Marke in pytest.param(..., marks=...)
    return deko


class _Mark:
    def parametrize(self, argnames, argvalues, ids=None, **_kw):
        namen = [n.strip() for n in argnames.split(",")] if isinstance(argnames, str) else list(argnames)
        werte = list(argvalues)

        def deko(fn):
            fn._pz = [(namen, werte, ids)] + list(getattr(fn, "_pz", []))
            return fn
        return deko

    def skip(self, *args, reason="übersprungen", **_kw):
        if args and callable(args[0]):
            return _skip_marke(reason)(args[0])
        return _skip_marke(args[0] if args else reason)

    def skipif(self, bedingung, *args, reason="übersprungen", **_kw):
        if isinstance(bedingung, str):
            bedingung = eval(bedingung, {"sys": sys})  # noqa: S307 – wie pytest
        return _skip_marke(reason) if bedingung else (lambda fn: fn)

    def xfail(self, *args, **_kw):
        if args and callable(args[0]):
            return _skip_marke("xfail")(args[0])
        return _skip_marke("xfail")

    def __getattr__(self, name):          # unbekannte Marken (z. B. slow) ändern nichts
        def marke(*args, **_kw):
            if args and callable(args[0]) and len(args) == 1:
                return args[0]
            return lambda fn: fn
        return marke


def fixture(*args, scope="function", autouse=False, name=None, params=None, **_kw):
    def deko(fn):
        fn._fixture = {"scope": scope, "autouse": autouse, "name": name or fn.__name__, "params": params}
        return fn
    if args and callable(args[0]):
        return deko(args[0])
    return deko


def skip(grund="übersprungen", **_kw):
    raise Ueberspringen(grund)


def fail(grund="fehlgeschlagen", **_kw):
    raise AssertionError(grund)


def importorskip(name, *args, **_kw):
    try:
        return __import__(name)
    except ImportError:
        raise Ueberspringen(f"{name} fehlt") from None


class _Approx:
    def __init__(self, erwartet, rel=None, abs=None):
        self.erwartet, self.rel, self.abs = erwartet, rel or 1e-6, abs or 1e-12

    def _gleich(self, a, b):
        if isinstance(b, (list, tuple)):
            return len(a) == len(b) and all(self._gleich(x, y) for x, y in zip(a, b))
        if isinstance(b, dict):
            return a.keys() == b.keys() and all(self._gleich(a[k], b[k]) for k in b)
        return math.isclose(a, b, rel_tol=self.rel, abs_tol=self.abs)

    def __eq__(self, other):
        try:
            return self._gleich(other, self.erwartet)
        except TypeError:
            return False

    def __repr__(self):
        return f"approx({self.erwartet!r})"


def approx(erwartet, rel=None, abs=None):
    return _Approx(erwartet, rel, abs)


def pytest_ersatz():
    m = types.ModuleType("pytest")
    m.raises, m.param, m.fixture, m.skip, m.fail, m.importorskip, m.approx = \
        raises, param, fixture, skip, fail, importorskip, approx
    m.mark = _Mark()
    m.skip.Exception = Ueberspringen
    m.Item = m.File = object
    return m


# ---------------------------------------------------------------- Testmodule ausführen

def _kennung(wert, i):
    if isinstance(wert, type):
        return wert.__name__
    if isinstance(wert, (str, int, float, bool)) and len(str(wert)) <= 60:
        return str(wert)
    return str(i)


def _kombinationen(fn):
    kombis = [({}, "", None)]
    for namen, werte, ids in reversed(getattr(fn, "_pz", [])):
        neu = []
        for i, w in enumerate(werte):
            sk, pid = None, None
            if isinstance(w, _Param):
                sk, pid = w.skip, w.id
                w = w.values if len(namen) > 1 else w.values[0]
            if isinstance(ids, (list, tuple)) and i < len(ids):
                pid = str(ids[i])
            werte_d = dict(zip(namen, w)) if len(namen) > 1 else {namen[0]: w}
            kenn = pid or _kennung(w, i)
            for d, k, s in kombis:
                neu.append(({**d, **werte_d}, f"{k}-{kenn}" if k else kenn, s or sk))
        kombis = neu
    gesehen, out = {}, []
    for d, k, s in kombis:          # doppelte Kennungen eindeutig machen
        n = gesehen.get(k, 0)
        gesehen[k] = n + 1
        out.append((d, f"{k}#{n}" if n else k, s))
    return out


class _Fixtures:
    def __init__(self, defs):
        self.defs = {f._fixture["name"]: f for f in defs}
        self.cache, self.abbau_modul = {}, []

    def autouse(self):
        return [n for n, f in self.defs.items() if f._fixture["autouse"]]

    def hole(self, name, lokal, abbau):
        if name in lokal:
            return lokal[name]
        f = self.defs.get(name)
        if f is None or f._fixture["params"]:
            raise Ueberspringen(f"Fixture {name} wird vom Ersatz nicht unterstützt")
        scope = f._fixture["scope"]
        if scope != "function" and name in self.cache:
            return self.cache[name]
        kw = {p: self.hole(p, lokal, abbau) for p in inspect.signature(f).parameters}
        wert = f(**kw)
        if inspect.isgenerator(wert):
            gen, wert = wert, next(wert)
            (abbau if scope == "function" else self.abbau_modul).append(gen)
        if scope == "function":
            lokal[name] = wert
        else:
            self.cache[name] = wert
        return wert


def _abbauen(gens):
    for g in reversed(gens):
        try:
            next(g)
        except StopIteration:
            pass
    gens.clear()


def _ein_test(fx, fn, werte, ergebnis, kenn, skip_grund):
    if skip_grund or getattr(fn, "_skip", None):
        ergebnis[kenn] = "SKIP"
        return
    lokal, abbau = dict(werte), []
    ordner = os.getcwd()
    try:
        for n in fx.autouse():
            fx.hole(n, lokal, abbau)
        kw = {p: fx.hole(p, lokal, abbau) for p in inspect.signature(fn).parameters}
        fn(**kw)
        ergebnis[kenn] = None
    except Ueberspringen:
        ergebnis[kenn] = "SKIP"
    except (Exception, SystemExit) as e:  # noqa: BLE001
        ergebnis[kenn] = f"{type(e).__name__}: {e}"[:300]
    finally:
        try:
            _abbauen(abbau)
        except Exception:  # noqa: BLE001
            pass
        os.chdir(ordner)


class _UTErgebnis(unittest.TestResult):
    def __init__(self, ergebnis, praefix):
        super().__init__()
        self.erg, self.praefix = ergebnis, praefix

    def _k(self, t):
        return f"{self.praefix}::{t.id().split('.')[-2]}::{t.id().split('.')[-1]}"

    def addSuccess(self, t):
        self.erg[self._k(t)] = None

    def addFailure(self, t, err):
        self.erg[self._k(t)] = f"{err[0].__name__}: {err[1]}"[:300]

    addError = addFailure

    def addSkip(self, t, grund):
        self.erg[self._k(t)] = "SKIP"

    def addExpectedFailure(self, t, err):
        self.erg[self._k(t)] = "SKIP"

    def addUnexpectedSuccess(self, t):
        self.erg[self._k(t)] = None


def modul_tests(modname, ergebnis):
    """Ein Testmodul aus tests/ laden und alle Tests darin ausführen."""
    random.seed(0)
    try:
        mod = __import__(f"tests.{modname}", fromlist=["*"])
    except (Exception, SystemExit) as e:  # noqa: BLE001
        ergebnis[f"{modname}::import"] = f"{type(e).__name__}: {e}"[:300]
        return
    ergebnis[f"{modname}::import"] = None
    eigene = [o for o in vars(mod).values() if getattr(o, "__module__", None) == mod.__name__]
    fx = _Fixtures([o for o in eigene if inspect.isfunction(o) and hasattr(o, "_fixture")])
    for name, obj in list(vars(mod).items()):
        if getattr(obj, "__module__", None) != mod.__name__ or hasattr(obj, "_fixture"):
            continue
        try:
            _eintrag(modname, name, obj, fx, ergebnis)
        except (Exception, SystemExit) as e:  # noqa: BLE001 – Sammeln selbst ging schief
            ergebnis[f"{modname}::{name}"] = f"{type(e).__name__}: {e}"[:300]
    try:
        _abbauen(fx.abbau_modul)
    except (Exception, SystemExit):  # noqa: BLE001
        pass


def _eintrag(modname, name, obj, fx, ergebnis):
    if inspect.isfunction(obj) and name.startswith("test"):
        for werte, k, sk in _kombinationen(obj):
            _ein_test(fx, obj, werte, ergebnis, f"{modname}::{name}[{k}]" if k else f"{modname}::{name}", sk)
    elif inspect.isclass(obj) and name.startswith("Test"):
        if issubclass(obj, unittest.TestCase):
            unittest.TestLoader().loadTestsFromTestCase(obj).run(_UTErgebnis(ergebnis, modname))
            return
        if "__init__" in vars(obj):
            return
        for mname in sorted(dir(obj)):
            meth = getattr(obj, mname, None)
            if not mname.startswith("test") or not callable(meth):
                continue
            for werte, k, sk in _kombinationen(meth):
                kenn = f"{modname}::{name}::{mname}" + (f"[{k}]" if k else "")
                try:
                    inst = obj()
                except (Exception, SystemExit) as e:  # noqa: BLE001
                    ergebnis[kenn] = f"{type(e).__name__}: {e}"[:300]
                    continue
                _ein_test(fx, getattr(inst, mname), werte, ergebnis, kenn, sk)


# ---------------------------------------------------------------- Golden-Dateien (wie tests/conftest.py)

def _token_text(tokens, fehler_erlaubt):
    from pygments.token import Error
    zeilen = []
    for tok, wert in tokens:
        if tok is Error and not fehler_erlaubt:
            raise ValueError(f"Error-Token bei {wert!r}")
        zeilen.append(f"{wert!r:<13} {str(tok)[6:]}")
        if wert.endswith("\n"):
            zeilen.append("")
    return "\n".join(zeilen).rstrip("\n") + "\n"


def _golden(datei, eingabe, erwartet, fehler_erlaubt, ergebnis, kenn):
    try:
        import pygments.lexers
        lexer = pygments.lexers.get_lexer_by_name(datei.parent.name)
        ist = _token_text(lexer.get_tokens(eingabe), fehler_erlaubt)
        if ist != erwartet:
            a, b = ist.splitlines(), erwartet.splitlines()
            i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            ergebnis[kenn] = (f"Token weichen ab (Zeile {i + 1}: {a[i] if i < len(a) else '–'!r} statt "
                              f"{b[i] if i < len(b) else '–'!r})")[:300]
        else:
            ergebnis[kenn] = None
    except (Exception, SystemExit) as e:  # noqa: BLE001
        ergebnis[kenn] = f"{type(e).__name__}: {e}"[:300]


def _snippet(f):
    inhalt = f.read_text(encoding="utf-8")
    inhalt, _, erwartet = inhalt.partition("\n---tokens---\n")
    if inhalt.startswith("---input---\n"):
        inhalt = "\n" + inhalt
    _kommentar, _, eingabe = inhalt.rpartition("\n---input---\n")
    if not eingabe.endswith("\n"):
        eingabe += "\n"
    return eingabe, erwartet


def golden_tests(wurzel, ergebnis):
    tests = wurzel / "tests"
    for f in sorted((tests / "snippets").rglob("*.txt")):
        kenn = f"snippets/{f.relative_to(tests / 'snippets').as_posix()}"
        try:
            eingabe, erwartet = _snippet(f)
        except (OSError, ValueError) as e:
            ergebnis[kenn] = f"{type(e).__name__}: {e}"[:300]
            continue
        _golden(f, eingabe, erwartet, True, ergebnis, kenn)
    for ordner in BEISPIELE:
        for f in sorted((tests / "examplefiles" / ordner).glob("*")):
            if not f.is_file() or f.suffix == ".output":
                continue
            kenn = f"examplefiles/{ordner}/{f.name}"
            try:
                aus = Path(str(f) + ".output")
                erwartet = aus.read_text(encoding="utf-8") if aus.is_file() else ""
                eingabe = f.read_text(encoding="utf-8")
            except (OSError, ValueError) as e:
                ergebnis[kenn] = f"{type(e).__name__}: {e}"[:300]
                continue
            _golden(f, eingabe, erwartet, False, ergebnis, kenn)


def projekttests(wurzel):
    """Alle ausgewählten Projekttests ausführen: {Kennung: None (grün) | "SKIP" | Fehlertext}."""
    wurzel = Path(wurzel).resolve()
    if str(wurzel) not in sys.path:
        sys.path.insert(0, str(wurzel))
    sys.modules["pytest"] = pytest_ersatz()
    ergebnis = {}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        golden_tests(wurzel, ergebnis)
        for m in MODULE:
            if (wurzel / "tests" / f"{m}.py").is_file():
                modul_tests(m, ergebnis)
    return ergebnis


# ---------------------------------------------------------------- Rahmen für die Prüfungen

PRUEFUNGEN = []
_LAUF = {}
WURZEL = Path.cwd().resolve()      # Projektordner; manche Projekttests wechseln das Arbeitsverzeichnis


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko


def lauf():
    """Ergebnis der Projekttests im aktuellen Ordner (einmal ausgeführt, dann gemerkt)."""
    if "erg" not in _LAUF:
        _LAUF["erg"] = projekttests(WURZEL)
    return _LAUF["erg"]


def basis():
    return set(json.loads((WURZEL / "_pruefung_basis.json").read_text(encoding="utf-8"))["bestanden"])


def rueckschritte():
    """Tests, die im Original grün waren und jetzt fehlen oder fehlschlagen."""
    erg = lauf()
    aus = []
    for k in sorted(basis()):
        if k not in erg:
            aus.append(f"{k}: Test fehlt")
        elif erg[k] not in (None, "SKIP"):
            aus.append(f"{k}: {erg[k]}")
    return aus


def projekttests_pruefen():
    """Als letzte Prüfung anmelden: Die vorhandenen Tests des Projekts bleiben grün."""
    @pruefung("vorhandene Tests des Projekts bleiben grün")
    def _():
        fehler = rueckschritte()
        if fehler:
            raise AssertionError(f"{len(fehler)} Projekttest(s) jetzt rot, z. B. {fehler[0]}")


def main():
    ok, erster = 0, None
    for name, fn in PRUEFUNGEN:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fn()
            ok += 1
        except Exception as e:  # noqa: BLE001
            if erster is None:
                erster = f"{name}: {type(e).__name__}: {e}".rstrip(": ")
    print(f"TEILPUNKTE: {ok}/{len(PRUEFUNGEN)}")
    if erster is not None:
        print(f"FEHLER: {erster}"[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--basis":
    erg = projekttests(Path(sys.argv[2]))
    gruen = sorted(k for k, v in erg.items() if v is None)
    Path(sys.argv[3]).write_text(json.dumps({"bestanden": gruen, "gesamt": len(erg)}, ensure_ascii=False),
                                 encoding="utf-8")
    print(f"{len(gruen)} von {len(erg)} Projekttests grün")
