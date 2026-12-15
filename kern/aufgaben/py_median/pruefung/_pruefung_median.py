import sys


def pruefe():
    from statistik import median, mittelwert
    assert median([1, 2, 3, 4]) == 2.5, f"median([1, 2, 3, 4]) ergibt {median([1, 2, 3, 4])!r}, erwartet 2.5"
    assert median([4, 1, 3, 2]) == 2.5, "median([4, 1, 3, 2]) sollte 2.5 sein"
    assert median([5, 1, 3]) == 3, "median([5, 1, 3]) sollte 3 sein"
    assert median([2, 2]) == 2, "median([2, 2]) sollte 2 sein"
    assert median([7]) == 7, "median([7]) sollte 7 sein"
    assert median([]) is None, "median([]) sollte None sein"
    werte = [3, 1, 2, 10]
    median(werte)
    assert werte == [3, 1, 2, 10], "median darf die Liste nicht verändern"
    assert mittelwert([]) == 0.0 and mittelwert([1, 2]) == 1.5, "mittelwert wurde kaputt gemacht"
    return 9

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
