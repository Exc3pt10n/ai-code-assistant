LADEN = {
 "laden/__init__.py": "",
 "laden/preise.py": '''"""Preise."""
import math

STEUER = 0.19


def rabatt(menge, preis):
    """Ab 100 Stück 5 Prozent."""
    if menge >= 100:
        return preis * 0.95
    return preis


def brutto(netto, satz=STEUER):
    return round(netto * (1 + satz), 2)


def kisten(menge, groesse=12):
    return math.ceil(menge / groesse)
''',
 "laden/bestellung.py": '''from laden.preise import brutto, rabatt


class Bestellung:
    def __init__(self, kunde):
        self.kunde = kunde
        self.positionen = []

    def dazu(self, menge, preis):
        self.positionen.append((menge, preis))

    def summe(self):
        netto = 0
        for menge, preis in self.positionen:
            einzel = rabatt(menge, preis)
            netto += menge * einzel
        return brutto(netto, satz=0.19)


def bericht(bestellungen):
    zeilen = []
    gesamt = 0
    for b in bestellungen:
        zeilen.append(f"{b.kunde}: {b.summe():.2f}")
        gesamt += b.summe()
    zeilen.append(f"rabatt inklusive, Summe {gesamt:.2f}")
    return "\\n".join(zeilen)
''',
 "laden/lager.py": '''from laden import preise


def rabatt_text(menge):
    return "mit rabatt" if preise.rabatt(menge, 1) < 1 else "ohne"
''',
 "tests/test_laden.py": '''from laden.bestellung import Bestellung, bericht
from laden.lager import rabatt_text
from laden.preise import brutto, kisten, rabatt


def test_rabatt():
    assert rabatt(100, 10) == 9.5
    assert rabatt(99, 10) == 10


def test_summe():
    b = Bestellung("Ada")
    b.dazu(100, 10)
    assert b.summe() == brutto(950)
    assert "Ada: 1130.50" in bericht([b])


def test_rest():
    assert kisten(13) == 2
    assert rabatt_text(200) == "mit rabatt"
''',
 ".gitignore": "__pycache__/\n.pytest_cache/\n",
 "README.md": "# Laden\n\nDie Funktion `rabatt` gibt Rabatt.\n",
}
