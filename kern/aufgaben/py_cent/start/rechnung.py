"""Rechnungsbeträge und Ausdruck."""
from geld import formatiere, runde

MWST = 0.19


def netto(posten):
    return runde(sum(p.summe() for p in posten))


def steuer(posten):
    return runde(netto(posten) * MWST)


def brutto(posten):
    return runde(netto(posten) + steuer(posten))


def drucke(posten):
    zeilen = [f"{p.name}: {p.menge} x {formatiere(p.preis)} = {formatiere(p.summe())}" for p in posten]
    zeilen.append(f"Netto: {formatiere(netto(posten))}")
    zeilen.append(f"MwSt: {formatiere(steuer(posten))}")
    zeilen.append(f"Brutto: {formatiere(brutto(posten))}")
    return "\n".join(zeilen)
