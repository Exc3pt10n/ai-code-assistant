import sys


def pruefe():
    from lager import Lager, BestandFehler
    from bestellung import bestellen
    from preise import rabatt
    n = 0
    for menge, satz in [(1, 0.0), (9, 0.0), (10, 0.1), (11, 0.1), (49, 0.1), (50, 0.2), (200, 0.2)]:
        assert rabatt(menge) == satz, f"rabatt({menge}) = {rabatt(menge)}, erwartet {satz}"
        n += 1
    l = Lager({"Schraube": 100, "Hammer": 2, "Bohrer": 5})
    assert bestellen(l, [("Schraube", 50), ("Hammer", 1)]) == 16.0, "Preis für 50 Schrauben + 1 Hammer sollte 16.0 sein"
    assert l.bestand == {"Schraube": 50, "Hammer": 1, "Bohrer": 5}, f"Bestand nach Bestellung: {l.bestand}"
    n += 2
    vorher = dict(l.bestand)
    try:
        bestellen(l, [("Schraube", 10), ("Bohrer", 1), ("Hammer", 3)])
        raise AssertionError("zu große Bestellung wurde nicht abgelehnt")
    except BestandFehler:
        pass
    assert l.bestand == vorher, f"alles oder nichts verletzt: Bestand {l.bestand}, erwartet {vorher}"
    n += 2
    try:
        bestellen(l, [("Schraube", 30), ("Schraube", 30)])           # gleicher Artikel zweimal: 60 > 50
        raise AssertionError("Bestellung über den Bestand (gleicher Artikel zweimal) wurde nicht abgelehnt")
    except BestandFehler:
        pass
    assert l.bestand == vorher, f"alles oder nichts verletzt (gleicher Artikel zweimal): {l.bestand}"
    n += 2
    try:
        bestellen(l, [("Dübel", 1)])                                   # Artikel ohne Bestand
        raise AssertionError("Artikel ohne Bestand wurde nicht abgelehnt")
    except BestandFehler:
        pass
    assert bestellen(l, []) == 0.0
    return n + 2

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
