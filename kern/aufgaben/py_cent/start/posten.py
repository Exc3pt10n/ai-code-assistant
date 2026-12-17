"""Ein Posten einer Rechnung."""
from dataclasses import dataclass


@dataclass
class Posten:
    name: str
    preis: float      # Euro je Stück
    menge: int = 1

    def summe(self):
        return self.preis * self.menge
