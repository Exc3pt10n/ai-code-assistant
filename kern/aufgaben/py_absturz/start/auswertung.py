"""Summen je Konto."""
from kontenplan import KONTEN


def auswerten(buchungen):
    summen = {nummer: 0.0 for nummer in KONTEN}
    for buchung in buchungen:
        summen[buchung.konto] += buchung.betrag
    return {KONTEN[nummer]: round(wert, 2) for nummer, wert in summen.items() if wert}
