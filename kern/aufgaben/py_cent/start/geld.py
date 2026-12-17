"""Geldbeträge formatieren und runden."""


def formatiere(betrag):
    """Betrag in Euro als Text, z. B. 1234.5 -> '1.234,50 €'."""
    text = f"{betrag:,.2f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def runde(betrag):
    """Auf ganze Cent runden."""
    return round(betrag, 2)
