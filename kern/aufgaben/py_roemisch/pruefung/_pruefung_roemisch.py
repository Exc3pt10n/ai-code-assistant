import sys


def pruefe():
    from roemisch import zu_roemisch
    faelle = {1: "I", 3: "III", 4: "IV", 9: "IX", 14: "XIV", 40: "XL", 58: "LVIII", 90: "XC", 400: "CD",
              944: "CMXLIV", 1994: "MCMXCIV", 2026: "MMXXVI", 3999: "MMMCMXCIX"}
    for zahl, erwartet in faelle.items():
        ist = zu_roemisch(zahl)
        assert ist == erwartet, f"zu_roemisch({zahl}) ergibt {ist!r}, erwartet {erwartet!r}"
    for falsch in (0, -5, 4000):
        try:
            zu_roemisch(falsch)
        except ValueError:
            continue
        raise AssertionError(f"zu_roemisch({falsch}) sollte ValueError auslösen")
    return len(faelle) + 3

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
