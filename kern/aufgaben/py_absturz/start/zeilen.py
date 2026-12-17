"""Einlesen der CSV-Datei aus der Buchhaltung (Trennzeichen Semikolon)."""
from buchung import Buchung


def zerlege(zeile):
    teile = zeile.rstrip("\n").split(";")
    datum, konto, text, betrag = teile
    return Buchung(datum, konto, text, float(betrag.replace(",", ".")))


def lese_buchungen(pfad):
    with open(pfad, encoding="utf-8") as f:
        f.readline()          # Kopfzeile
        return [zerlege(z) for z in f if z.strip()]
