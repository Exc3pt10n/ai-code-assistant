"""Lagerbestand."""


class BestandFehler(Exception):
    """Ein Artikel ist nicht in ausreichender Menge vorrätig."""


class Lager:
    def __init__(self, bestand: dict[str, int] | None = None):
        self.bestand = dict(bestand or {})

    def verfuegbar(self, artikel: str) -> int:
        return self.bestand.get(artikel, 0)

    def abbuchen(self, artikel: str, menge: int) -> None:
        if menge > self.verfuegbar(artikel):
            raise BestandFehler(f"{artikel}: nur {self.verfuegbar(artikel)} vorrätig")
        self.bestand[artikel] = self.verfuegbar(artikel) - menge
