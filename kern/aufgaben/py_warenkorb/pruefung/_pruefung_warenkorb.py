import sys


def pruefe():
    from warenkorb import Warenkorb
    w = Warenkorb()
    w.hinzufuegen("Apfel", 0.5, 2)
    w.hinzufuegen("Brot", 2.2)
    w.hinzufuegen("Apfel", 0.5, 3)
    assert len(w.positionen) == 2, f"{len(w.positionen)} Positionen, erwartet 2 (Apfel zusammengefasst)"
    assert w.anzahl() == 6, f"anzahl() ergibt {w.anzahl()}, erwartet 6"
    assert w.summe() == 4.7, f"summe() ergibt {w.summe()}, erwartet 4.7"
    assert w.entfernen("Apfel") is True, "entfernen('Apfel') sollte True liefern"
    assert w.entfernen("Apfel") is False, "zweites entfernen('Apfel') sollte False liefern"
    assert w.entfernen("Käse") is False, "entfernen eines unbekannten Artikels sollte False liefern"
    assert w.anzahl() == 1 and w.summe() == 2.2, "nach dem Entfernen stimmt der Warenkorb nicht"
    return 7

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
