"""Preise und Mengenrabatt."""

PREISE = {"Schraube": 0.10, "Dübel": 0.05, "Bohrer": 4.50, "Hammer": 12.00}


def rabatt(menge: int) -> float:
    """Rabattsatz für eine Position (0.1 = 10 %)."""
    if menge > 50:
        return 0.2
    if menge > 10:
        return 0.1
    return 0.0


def positionspreis(artikel: str, menge: int) -> float:
    return round(PREISE[artikel] * menge * (1 - rabatt(menge)), 2)
