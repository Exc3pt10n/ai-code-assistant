import sys

PRUEFUNGEN = []
PY = __import__("json").loads(__import__("os").environ.get("AICA_PYTHON") or "null") or [sys.executable]


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko


def _frisch():
    for m in ("geld", "posten", "rechnung", "rabatt"):
        sys.modules.pop(m, None)


@pruefung("formatiere bekommt Cent")
def _():
    _frisch()
    from geld import formatiere
    for cent, text in [(123456, "1.234,56 €"), (5, "0,05 €"), (0, "0,00 €"), (100000000, "1.000.000,00 €"), (99, "0,99 €")]:
        assert formatiere(cent) == text, f"formatiere({cent}) = {formatiere(cent)!r}, erwartet {text!r}"


@pruefung("Posten mit preis_cent, summe() als int")
def _():
    _frisch()
    from posten import Posten
    p = Posten("A", 250, 3)
    assert p.preis_cent == 250, "Feld preis_cent fehlt"
    assert p.summe() == 750 and isinstance(p.summe(), int), f"summe() = {p.summe()!r}, erwartet 750 (int)"
    assert Posten("B", preis_cent=5).summe() == 5


@pruefung("netto, steuer, brutto in Cent, kaufmännisch gerundet")
def _():
    _frisch()
    from posten import Posten
    from rechnung import netto, steuer, brutto
    for korb, n, s, b in [([Posten("A", 150)], 150, 29, 179),
                          ([Posten("X", 1999, 3), Posten("Y", 5, 7)], 6032, 1146, 7178),
                          ([Posten("Z", 250, 1)], 250, 48, 298),
                          ([], 0, 0, 0)]:
        werte = (netto(korb), steuer(korb), brutto(korb))
        assert werte == (n, s, b), f"netto/steuer/brutto = {werte}, erwartet {(n, s, b)}"
        assert all(isinstance(w, int) for w in werte), f"Beträge sollen int sein: {werte!r}"


@pruefung("drucke mit richtigen Beträgen")
def _():
    _frisch()
    from posten import Posten
    from rechnung import drucke
    erwartet = "Kabel: 3 x 2,50 € = 7,50 €\nStecker: 7 x 0,05 € = 0,35 €\nNetto: 7,85 €\nMwSt: 1,49 €\nBrutto: 9,34 €"
    text = drucke([Posten("Kabel", 250, 3), Posten("Stecker", 5, 7)])
    assert text == erwartet, f"drucke liefert:\n{text}"


@pruefung("Rabatt auf ganze Cent kaufmännisch, Liste unverändert")
def _():
    _frisch()
    from posten import Posten
    from rabatt import mit_rabatt
    korb = [Posten("A", 999, 2), Posten("B", 5, 1), Posten("C", 250, 4)]
    neu = mit_rabatt(korb, 10)
    assert [p.preis_cent for p in neu] == [899, 5, 225], f"Preise nach 10 %: {[p.preis_cent for p in neu]}"
    assert [p.preis_cent for p in mit_rabatt(korb, 15)] == [849, 4, 213]
    assert [p.preis_cent for p in korb] == [999, 5, 250], "die übergebene Liste wurde verändert"
    assert [p.menge for p in neu] == [2, 1, 4] and all(isinstance(p.preis_cent, int) for p in neu)


@pruefung("Beispielprogramm läuft")
def _():
    import subprocess
    r = subprocess.run([*PY, "beispiel.py"], capture_output=True, text=True, timeout=30,
                       encoding="utf-8", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, (r.stderr.strip().splitlines() or ["?"])[-1]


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
