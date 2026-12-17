"""Beispiel: python beispiel.py"""
from posten import Posten
from rabatt import mit_rabatt
from rechnung import drucke

if __name__ == "__main__":
    korb = [Posten("Kabel", 2.50, 3), Posten("Stecker", 0.05, 7)]
    print(drucke(korb))
    print()
    print(drucke(mit_rabatt(korb, 10)))
