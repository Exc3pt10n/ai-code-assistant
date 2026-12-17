"""Monatsbericht: python main.py januar.csv"""
import sys

from auswertung import auswerten
from zeilen import lese_buchungen

if __name__ == "__main__":
    bericht = auswerten(lese_buchungen(sys.argv[1] if len(sys.argv) > 1 else "januar.csv"))
    for name, summe in bericht.items():
        print(f"{name}: {summe:.2f}")
