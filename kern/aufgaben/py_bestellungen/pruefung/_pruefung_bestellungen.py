import sys


def pruefe():
    from bestellungen import lies_bestellungen
    text = "artikel;menge;preis\r\nKaffee;2;3,50\r\n\r\n  Milch ;10;0,99\r\nKuchen;1;12\r\n"
    ist = lies_bestellungen(text)
    erwartet = [{"artikel": "Kaffee", "menge": 2, "preis": 3.5}, {"artikel": "Milch", "menge": 10, "preis": 0.99},
                {"artikel": "Kuchen", "menge": 1, "preis": 12.0}]
    assert ist == erwartet, f"Ergebnis {ist!r}, erwartet {erwartet!r}"
    assert isinstance(ist[0]["menge"], int) and isinstance(ist[2]["preis"], float), "falsche Datentypen"
    assert lies_bestellungen("artikel;menge;preis\n") == [], "nur Kopfzeile sollte [] ergeben"
    assert lies_bestellungen("artikel;menge;preis\nTee;1;2,20") == [{"artikel": "Tee", "menge": 1, "preis": 2.2}], \
        "letzte Zeile ohne Zeilenumbruch fehlt"
    return 4

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
