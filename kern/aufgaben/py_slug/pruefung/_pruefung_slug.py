import sys


def pruefe():
    from text import slug
    faelle = {"Grüße aus Köln": "gruesse-aus-koeln", "ÄRGER über Öl": "aerger-ueber-oel",
              "Straße 12": "strasse-12", "  Hallo,  Welt!  ": "hallo-welt", "Übermäßig": "uebermaessig",
              "abc": "abc"}
    for text, erwartet in faelle.items():
        ist = slug(text)
        assert ist == erwartet, f"slug({text!r}) ergibt {ist!r}, erwartet {erwartet!r}"
    return len(faelle)

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
