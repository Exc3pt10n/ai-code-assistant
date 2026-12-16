import sys

TEXT = '''; Beispiel
name = Demo
[Datenbank]
Host = localhost
port = 5432
timeout = 2.5
aktiv = Ja
# Kommentar
passwort = "geheim ; # mit Zeichen"
leer = ""
port = 6543

[Ausgabe]
farbe=false
pfad = C:\\Daten\\out
'''


def pruefe():
    from konfig import lies_konfig
    k = lies_konfig(TEXT)
    erwartet = {"": {"name": "Demo"},
                "Datenbank": {"host": "localhost", "port": 6543, "timeout": 2.5, "aktiv": True,
                              "passwort": "geheim ; # mit Zeichen", "leer": ""},
                "Ausgabe": {"farbe": False, "pfad": "C:\\Daten\\out"}}
    for abschnitt, werte in erwartet.items():
        assert abschnitt in k, f"Abschnitt {abschnitt!r} fehlt"
        for s, w in werte.items():
            assert s in k[abschnitt], f"[{abschnitt}] {s} fehlt"
            assert k[abschnitt][s] == w and type(k[abschnitt][s]) is type(w), \
                f"[{abschnitt}] {s} = {k[abschnitt][s]!r}, erwartet {w!r}"
    assert set(k) == set(erwartet), f"unerwartete Abschnitte: {sorted(set(k) - set(erwartet))}"
    assert lies_konfig("") == {} or lies_konfig("") == {"": {}}, "leerer Text"
    try:
        lies_konfig("[A]\nx = 1\n\nkaputte zeile\n")
        raise AssertionError("ungültige Zeile löst keinen ValueError aus")
    except ValueError as e:
        assert "4" in str(e), f"Zeilennummer fehlt in der Meldung: {e}"
    assert lies_konfig("[A]\nzahl = -3\n")["A"]["zahl"] == -3, "negative Zahl"
    assert lies_konfig("[A]\nv = 1.2.3\n")["A"]["v"] == "1.2.3", "'1.2.3' ist Text"
    return 14

try:
    n = pruefe()
except Exception as e:  # noqa: BLE001
    print(f"FEHLER: {type(e).__name__}: {e}".rstrip(": "))
    sys.exit(1)
print(f"OK: {n} Prüfungen bestanden")
