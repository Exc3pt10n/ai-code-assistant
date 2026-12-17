"""Eine Buchung aus dem Export der Buchhaltung."""
from dataclasses import dataclass


@dataclass
class Buchung:
    datum: str
    konto: str
    text: str
    betrag: float
