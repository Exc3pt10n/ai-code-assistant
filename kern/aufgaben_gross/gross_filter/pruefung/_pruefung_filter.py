import io
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import _pruefung_gemeinsam as g  # noqa: E402

C_CODE = """#include <stdio.h>
/* Block-
   Kommentar */
int main(void) { // Zeile
    return 0; /* kurz */ }
"""
PY_CODE = """#!/usr/bin/env python
# Kommentar
x = 1  # rechts
def f():
    '''Docstring bleibt'''
    return "# kein Kommentar"
"""


class Puffer(io.BytesIO):
    def close(self):          # pygmentize schließt seine Ausgabe – Inhalt soll lesbar bleiben
        pass


def entfernt(tt, behalten=True):
    from pygments.token import Comment
    if tt not in Comment:
        return False
    if behalten and (tt in Comment.Preproc or tt in Comment.PreprocFile or tt in Comment.Hashbang):
        return False
    return True


def erwartet(lexer_cls, code, behalten=True):
    alle = list(lexer_cls().get_tokens(code))
    rest = [t for t in alle if not entfernt(t[0], behalten)]
    assert rest != alle, "Beispiel enthält keine Kommentare (Prüfung kaputt?)"
    return rest


@g.pruefung("Filter removecomments über seinen Namen erreichbar")
def _():
    from pygments.filter import Filter
    from pygments.filters import get_all_filters, get_filter_by_name
    assert "removecomments" in list(get_all_filters()), "removecomments fehlt in get_all_filters()"
    f = get_filter_by_name("removecomments")
    assert isinstance(f, Filter), "get_filter_by_name('removecomments') liefert keinen Filter"


@g.pruefung("C: Kommentare weg, #include bleibt, Rest unverändert")
def _():
    from pygments.lexers import CLexer
    from pygments.token import Comment
    lx = CLexer()
    lx.add_filter("removecomments")
    ist = list(lx.get_tokens(C_CODE))
    assert ist == erwartet(CLexer, C_CODE), "Token-Strom stimmt nicht (falsche Token entfernt oder verändert)"
    assert any(t in Comment.Preproc for t, _ in ist), "#include wurde entfernt"


@g.pruefung("Python: Hashbang bleibt, Option filters=[...]")
def _():
    from pygments.lexers import PythonLexer
    ist = list(PythonLexer(filters=["removecomments"]).get_tokens(PY_CODE))
    assert ist == erwartet(PythonLexer, PY_CODE), "Token-Strom stimmt nicht (Python, filters=['removecomments'])"


@g.pruefung("keep_preproc=False (auch als Text) entfernt auch Präprozessor und Hashbang")
def _():
    from pygments.lexers import CLexer, PythonLexer
    for wert in (False, "false", "no"):
        lx = CLexer()
        lx.add_filter("removecomments", keep_preproc=wert)
        ist = list(lx.get_tokens(C_CODE))
        assert ist == erwartet(CLexer, C_CODE, False), f"keep_preproc={wert!r}: Token-Strom stimmt nicht"
    lx = PythonLexer()
    lx.add_filter("removecomments", keep_preproc=True)
    assert list(lx.get_tokens(PY_CODE)) == erwartet(PythonLexer, PY_CODE), "keep_preproc=True: falsch"


@g.pruefung("pygmentize -F removecomments")
def _():
    from pygments import cmdline
    from pygments.lexers import PythonLexer
    fd, name = tempfile.mkstemp(suffix=".py")
    os.close(fd)
    try:
        Path(name).write_bytes(PY_CODE.encode("utf-8"))
        for zusatz, behalten in (("", True), (":keep_preproc=false", False)):
            alt = sys.stdout
            puffer = Puffer()
            sys.stdout = io.TextIOWrapper(puffer, "utf-8")
            try:
                rc = cmdline.main(["pygmentize", "-l", "python", "-f", "text", "-F", "removecomments" + zusatz, name])
            finally:
                sys.stdout = alt
            soll = "".join(v for _t, v in erwartet(PythonLexer, PY_CODE, behalten))
            ist = puffer.getvalue().decode("utf-8")
            assert rc == 0, f"pygmentize -F removecomments{zusatz} endet mit Code {rc}"
            assert ist == soll, f"pygmentize -F removecomments{zusatz}: Ausgabe {ist!r}, erwartet {soll!r}"
    finally:
        os.unlink(name)


@g.pruefung("Docstring beschreibt den Filter und keep_preproc")
def _():
    from pygments.filters import find_filter_class
    cls = find_filter_class("removecomments")
    assert cls is not None and cls.__doc__ and "keep_preproc" in cls.__doc__, \
        "Docstring der Filterklasse fehlt oder nennt keep_preproc nicht"


@g.pruefung("eigener Test in tests/test_basic_api.py (TestFilters), grün")
def _():
    text = Path("tests/test_basic_api.py").read_text(encoding="utf-8")
    assert "removecomments" in text, "kein Test für removecomments in tests/test_basic_api.py"
    erg = g.lauf()
    tests = {k: v for k, v in erg.items() if k.startswith("test_basic_api::TestFilters::")}
    assert tests, "Klasse TestFilters nicht gefunden"
    rot = [f"{k}: {v}" for k, v in tests.items() if v not in (None, "SKIP")]
    assert not rot, f"Test rot: {rot[0]}"


g.projekttests_pruefen()
g.main()
