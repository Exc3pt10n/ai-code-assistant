"""Rabatt auf alle Posten."""
from geld import runde
from posten import Posten


def mit_rabatt(posten_liste, prozent):
    """Neue Posten mit um `prozent` reduziertem Stückpreis."""
    return [Posten(p.name, runde(p.preis * (1 - prozent / 100)), p.menge) for p in posten_liste]
