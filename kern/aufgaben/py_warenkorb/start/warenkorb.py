"""Einfacher Warenkorb."""


class Warenkorb:
    def __init__(self):
        self.positionen = []          # Liste von [name, preis, menge]

    def hinzufuegen(self, name: str, preis: float, menge: int = 1) -> None:
        self.positionen.append([name, preis, menge])

    def anzahl(self) -> int:
        """Anzahl der Artikel insgesamt (Summe der Mengen)."""
        return sum(p[2] for p in self.positionen)

    def summe(self) -> float:
        return round(sum(p[1] * p[2] for p in self.positionen), 2)
