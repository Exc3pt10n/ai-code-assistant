"""Bestellungen verarbeiten."""
from lager import Lager
from preise import positionspreis


def bestellen(lager: Lager, positionen: list[tuple[str, int]]) -> float:
    """Bucht alle Positionen ab und liefert den Gesamtpreis."""
    summe = 0.0
    for artikel, menge in positionen:
        lager.abbuchen(artikel, menge)
        summe += positionspreis(artikel, menge)
    return round(summe, 2)
