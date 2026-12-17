import ast
import inspect
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import _pruefung_gemeinsam as g  # noqa: E402


@g.pruefung("neue Schnittstelle get_choice_opt(options, optname, *, allowed, default=None, ignore_case=False)")
def _():
    from pygments.util import get_choice_opt
    P = inspect.Parameter
    ist = [(p.name, p.kind, p.default) for p in inspect.signature(get_choice_opt).parameters.values()]
    soll = [("options", P.POSITIONAL_OR_KEYWORD, P.empty), ("optname", P.POSITIONAL_OR_KEYWORD, P.empty),
            ("allowed", P.KEYWORD_ONLY, P.empty), ("default", P.KEYWORD_ONLY, None),
            ("ignore_case", P.KEYWORD_ONLY, False)]
    assert ist == soll, f"Signatur ist {inspect.signature(get_choice_opt)}"


@g.pruefung("Verhalten unverändert (Standardwert, ignore_case, Fehler)")
def _():
    from pygments.util import get_choice_opt, OptionError
    erlaubt = ["foo", "bar"]
    assert get_choice_opt({}, "a", allowed=erlaubt, default="bar") == "bar"
    assert get_choice_opt({"a": "foo"}, "a", allowed=erlaubt, default="bar") == "foo"
    assert get_choice_opt({}, "a", allowed=erlaubt, default="Bar", ignore_case=True) == "bar"
    assert get_choice_opt({"a": "FOO"}, "a", allowed=erlaubt, ignore_case=True) == "foo"
    try:
        get_choice_opt({"a": "FOO"}, "a", allowed=erlaubt)
        raise AssertionError("ohne ignore_case muss 'FOO' abgelehnt werden")
    except OptionError as e:
        assert str(e) == "Value for option a must be one of foo, bar", f"Fehlermeldung geändert: {e}"
    for aufruf in (lambda: get_choice_opt({}, "a", erlaubt, "foo"),
                   lambda: get_choice_opt({}, "a", allowed=erlaubt, default="foo", normcase=True)):
        try:
            aufruf()
            raise AssertionError("alter Aufruf (Position bzw. normcase) wird noch angenommen")
        except TypeError:
            pass


def aufrufe():
    """Alle Aufrufe von get_choice_opt im Projekt (ohne Beispieldateien der Tests)."""
    for f in sorted(Path(".").rglob("*.py")):
        teile = f.parts
        if f.name.startswith("_pruefung") or "examplefiles" in teile or "snippets" in teile or "__pycache__" in teile:
            continue
        try:
            baum = ast.parse(f.read_text(encoding="utf-8", errors="replace"), filename=str(f))
        except (SyntaxError, ValueError):
            continue
        for n in ast.walk(baum):
            if isinstance(n, ast.Call):
                name = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", None)
                if name == "get_choice_opt":
                    yield f, n


@g.pruefung("alle Aufrufer im Projekt angepasst")
def _():
    n = 0
    for f, call in aufrufe():
        n += 1
        ort = f"{f.as_posix()}:{call.lineno}"
        assert len(call.args) <= 2 and not any(isinstance(a, ast.Starred) for a in call.args), \
            f"{ort}: noch Parameter über die Position übergeben"
        assert not any(k.arg == "normcase" for k in call.keywords), f"{ort}: noch normcase="
    assert n >= 11, f"nur {n} Aufrufe von get_choice_opt gefunden – Aufrufer entfernt statt angepasst?"


@g.pruefung("Lexer mit Auswahl-Optionen funktionieren wie vorher")
def _():
    from pygments.lexers.dotnet import CSharpLexer, NemerleLexer
    from pygments.lexers.special import RawTokenLexer
    from pygments.lexers.typst import TypstLexer
    from pygments.util import OptionError
    for cls in (CSharpLexer, NemerleLexer):
        for stufe in ("none", "basic", "full"):
            cls(unicodelevel=stufe)
        cls()
        try:
            cls(unicodelevel="viel")
            raise AssertionError(f"{cls.__name__}(unicodelevel='viel') wurde angenommen")
        except OptionError:
            pass
    assert TypstLexer().start_state == "markup"
    assert TypstLexer(start="CODE").start_state == "code", "TypstLexer(start='CODE'): Groß-/Kleinschreibung"
    assert TypstLexer(start="Math").start_state == "math"
    assert RawTokenLexer().compress == "" and RawTokenLexer(compress="gz").compress == "gz"


@g.pruefung("Formatter und Filter mit Auswahl-Optionen funktionieren wie vorher")
def _():
    from pygments.filters import KeywordCaseFilter, SymbolFilter
    from pygments.formatters import IRCFormatter, RawTokenFormatter, TerminalFormatter
    from pygments.formatters import img
    assert TerminalFormatter(bg="dark").darkbg is True and TerminalFormatter().darkbg is False
    assert IRCFormatter(bg="dark").darkbg is True and IRCFormatter().darkbg is False
    assert RawTokenFormatter(compress="bz2").compress == "bz2" and RawTokenFormatter().compress == ""
    assert KeywordCaseFilter(case="upper").convert("def") == "DEF"
    assert KeywordCaseFilter().convert("DEF") == "def"
    assert SymbolFilter(lang="latex").symbols is SymbolFilter.latex_symbols
    assert SymbolFilter().symbols is SymbolFilter.isabelle_symbols
    # ImageFormatter braucht PIL; bis zur Auswahl des Bildformats kommt er auch ohne.
    vorher = img.pil_available
    img.pil_available = True
    try:
        obj = img.ImageFormatter.__new__(img.ImageFormatter)
        try:
            img.ImageFormatter.__init__(obj, image_format="PNG")
        except Exception:  # noqa: BLE001 – Schriften/PIL fehlen: egal, das Bildformat ist schon gesetzt
            pass
        assert getattr(obj, "image_format", None) == "png", "ImageFormatter(image_format='PNG') geht nicht mehr"
    finally:
        img.pil_available = vorher


g.projekttests_pruefen()
g.main()
