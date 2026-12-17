import hashlib
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import _pruefung_gemeinsam as g  # noqa: E402

STILDATEIEN_SHA256 = "e36a11c0b21c24c2807f27b3aff60e8e329332fa39ca0d66961fde177f20a3c4"


def stil(name):
    from pygments.styles import get_style_by_name
    return get_style_by_name(name)


def merkmale(s, token):
    d = s.style_for_token(token)
    return d["color"], d["bold"], d["italic"]


@g.pruefung("Stil default: Kommentare, Zeichenketten, Zahlen, True/None")
def _():
    from pygments.token import Comment, String, Number, Keyword
    s = stil("default")
    erwartet = [
        (Comment.Single, ("3D7B7B", False, True), "Kommentar # …"),
        (String.Double, ("BA2121", False, False), 'Zeichenkette "abc"'),
        (Number.Integer, ("666666", False, False), "Zahl 42"),
        (Keyword.Constant, ("008000", True, False), "True/None"),
        (Keyword, ("008000", True, False), "Schlüsselwort def"),
    ]
    for token, soll, was in erwartet:
        ist = merkmale(s, token)
        assert ist == soll, f"{was} ({token}): (Farbe, fett, kursiv) = {ist}, erwartet {soll}"


@g.pruefung("eigene Angaben eines Untertyps ergänzen die geerbten")
def _():
    from pygments.token import Comment, String, Keyword, Token
    s = stil("default")
    for token, soll in [(Keyword.Pseudo, ("008000", False, False)), (Keyword.Type, ("B00040", False, False)),
                        (Comment.Preproc, ("9C6500", False, False)), (String.Doc, ("BA2121", False, True)),
                        (Comment.PreprocFile, ("3D7B7B", False, True))]:
        ist = merkmale(s, token)
        assert ist == soll, f"{token}: (Farbe, fett, kursiv) = {ist}, erwartet {soll}"
    ly = stil("lilypond")           # „noinherit“: nur die Grundeinstellung von Token
    assert ly.style_for_token(String.Symbol) == ly.style_for_token(Token), "noinherit wirkt nicht mehr richtig"


@g.pruefung("alle Stile: Untertypen ohne eigene Angabe sehen aus wie ihr Obertyp")
def _():
    from pygments.styles import STYLE_MAP
    for name in sorted(STYLE_MAP):
        s = stil(name)
        for token in list(s._styles):
            if token.parent is None or s.styles.get(token, ""):
                continue
            ist, oben = s.style_for_token(token), s.style_for_token(token.parent)
            assert ist == oben, f"Stil {name}: {token} weicht von {token.parent} ab ({ist} statt {oben})"


@g.pruefung("HTML-Ausgabe: CSS für Kommentare")
def _():
    from pygments import highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import PythonLexer
    css = HtmlFormatter(style="default").get_style_defs(".highlight")
    assert re.search(r"\.c1 \{[^}]*color: #3D7B7B[^}]*font-style: italic", css), \
        "CSS-Regel für .c1 (Comment.Single) ohne Farbe/kursiv"
    html = highlight("x = 1  # Hinweis\n", PythonLexer(), HtmlFormatter(noclasses=True, style="default"))
    m = re.search(r'<span style="([^"]*)"># Hinweis</span>', html)
    assert m and "#3D7B7B" in m.group(1) and "italic" in m.group(1), "Kommentar in der HTML-Ausgabe nicht grün-kursiv"


@g.pruefung("Stildefinitionen unter pygments/styles/ unverändert")
def _():
    h = hashlib.sha256()
    for f in sorted(Path("pygments/styles").glob("*.py")):
        h.update(f.name.encode() + b"\0" + f.read_bytes())
    assert h.hexdigest() == STILDATEIEN_SHA256, "Dateien unter pygments/styles/ wurden verändert"


g.projekttests_pruefen()
g.main()
