"""Bestellungen aus einer CSV-Datei (Semikolon, Dezimalkomma) einlesen."""


def lies_bestellungen(text: str) -> list[dict]:
    """Beispiel:
    artikel;menge;preis
    Kaffee;2;3,50
    → [{"artikel": "Kaffee", "menge": 2, "preis": 3.5}]
    """
    raise NotImplementedError
