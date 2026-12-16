import sys

PRUEFUNGEN = []


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko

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


def _konfig():
    from konfig import lies_konfig
    return lies_konfig(TEXT)


def _ab(k, name):
    """Abschnitt ohne Rücksicht auf Groß-/Kleinschreibung – ein falsch geschriebener Abschnittsname
    kostet nur die Prüfung „Abschnitte“, nicht alle anderen."""
    for key in k:
        if key.lower() == name.lower():
            return k[key]
    raise AssertionError(f"Abschnitt [{name}] fehlt")


@pruefung("Abschnitte (auch \"\" vor dem ersten)")
def _():
    k = _konfig()
    assert set(k) == {"", "Datenbank", "Ausgabe"}, f"Abschnitte {sorted(k)}, erwartet ['', 'Ausgabe', 'Datenbank']"
    assert k[""] == {"name": "Demo"}, f"Abschnitt '': {k['']}"


@pruefung("Schlüssel klein, Leerzeichen entfernt")
def _():
    k = _konfig()
    db = _ab(k, "Datenbank")
    assert "host" in db and "Host" not in db, f"[Datenbank]: {sorted(db)}"
    assert db["host"] == "localhost"


def _typ(abschnitt, schluessel, wert):
    k = _ab(_konfig(), abschnitt)
    assert schluessel in k, f"[{abschnitt}] {schluessel} fehlt"
    assert k[schluessel] == wert and type(k[schluessel]) is type(wert), \
        f"[{abschnitt}] {schluessel} = {k[schluessel]!r}, erwartet {wert!r}"


@pruefung("ganze Zahl, doppelter Schlüssel: der letzte gilt")
def _():
    _typ("Datenbank", "port", 6543)


@pruefung("Kommazahl")
def _():
    _typ("Datenbank", "timeout", 2.5)


@pruefung("Wahrheitswerte ja/false")
def _():
    _typ("Datenbank", "aktiv", True)
    _typ("Ausgabe", "farbe", False)


@pruefung("Anführungszeichen mit ; und #, leerer Text")
def _():
    _typ("Datenbank", "passwort", "geheim ; # mit Zeichen")
    _typ("Datenbank", "leer", "")


@pruefung("Text mit Backslashes")
def _():
    _typ("Ausgabe", "pfad", "C:\\Daten\\out")


@pruefung("leerer Text")
def _():
    from konfig import lies_konfig
    assert lies_konfig("") in ({}, {"": {}}), f"leerer Text ergibt {lies_konfig('')!r}"


@pruefung("ungültige Zeile: ValueError mit Zeilennummer")
def _():
    from konfig import lies_konfig
    try:
        lies_konfig("[A]\nx = 1\n\nkaputte zeile\n")
        raise AssertionError("ungültige Zeile löst keinen ValueError aus")
    except ValueError as e:
        assert "4" in str(e), f"Zeilennummer fehlt in der Meldung: {e}"


@pruefung("negative Zahl und '1.2.3' als Text")
def _():
    from konfig import lies_konfig
    assert lies_konfig("[A]\nzahl = -3\n")["A"]["zahl"] == -3, "negative Zahl"
    assert lies_konfig("[A]\nv = 1.2.3\n")["A"]["v"] == "1.2.3", "'1.2.3' ist Text"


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
