import sys

PRUEFUNGEN = []


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko



@pruefung("Mengenrabatt ab 10 und ab 50 Stück")
def _():
    from preise import rabatt
    for menge, satz in [(1, 0.0), (9, 0.0), (10, 0.1), (11, 0.1), (49, 0.1), (50, 0.2), (200, 0.2)]:
        assert rabatt(menge) == satz, f"rabatt({menge}) = {rabatt(menge)}, erwartet {satz}"


@pruefung("normale Bestellung: Preis und Bestand")
def _():
    from lager import Lager
    from bestellung import bestellen
    l = Lager({"Schraube": 100, "Hammer": 2, "Bohrer": 5})
    assert bestellen(l, [("Schraube", 50), ("Hammer", 1)]) == 16.0, "Preis für 50 Schrauben + 1 Hammer sollte 16.0 sein"
    assert l.bestand == {"Schraube": 50, "Hammer": 1, "Bohrer": 5}, f"Bestand nach Bestellung: {l.bestand}"


@pruefung("zu große Bestellung: BestandFehler, nichts abgebucht")
def _():
    from lager import Lager, BestandFehler
    from bestellung import bestellen
    l = Lager({"Schraube": 50, "Hammer": 1, "Bohrer": 5})
    vorher = dict(l.bestand)
    try:
        bestellen(l, [("Schraube", 10), ("Bohrer", 1), ("Hammer", 3)])
        raise AssertionError("zu große Bestellung wurde nicht abgelehnt")
    except BestandFehler:
        pass
    assert l.bestand == vorher, f"alles oder nichts verletzt: Bestand {l.bestand}, erwartet {vorher}"


@pruefung("gleicher Artikel in zwei Positionen über dem Bestand")
def _():
    from lager import Lager, BestandFehler
    from bestellung import bestellen
    l = Lager({"Schraube": 50})
    try:
        bestellen(l, [("Schraube", 30), ("Schraube", 30)])
        raise AssertionError("Bestellung über den Bestand (gleicher Artikel zweimal) wurde nicht abgelehnt")
    except BestandFehler:
        pass
    assert l.bestand == {"Schraube": 50}, f"alles oder nichts verletzt (gleicher Artikel zweimal): {l.bestand}"


@pruefung("Artikel ohne Bestand")
def _():
    from lager import Lager, BestandFehler
    from bestellung import bestellen
    try:
        bestellen(Lager({"Schraube": 5}), [("Dübel", 1)])
        raise AssertionError("Artikel ohne Bestand wurde nicht abgelehnt")
    except BestandFehler:
        pass


@pruefung("leere Bestellung")
def _():
    from lager import Lager
    from bestellung import bestellen
    assert bestellen(Lager({"Schraube": 5}), []) == 0.0, "leere Bestellung sollte 0.0 kosten"


def main():
    ok, erster = 0, None
    for name, fn in PRUEFUNGEN:
        try:
            fn()
            ok += 1
        except Exception as e:  # noqa: BLE001
            if erster is None:
                erster = f"{name}: {type(e).__name__}: {e}".rstrip(": ")
    print(f"TEILPUNKTE: {ok}/{len(PRUEFUNGEN)}")
    if erster is not None:
        print(f"FEHLER: {erster}"[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


main()
