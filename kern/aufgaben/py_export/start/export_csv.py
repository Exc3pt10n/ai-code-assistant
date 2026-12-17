"""Bestellung als CSV (Semikolon, deutsches Zahlenformat)."""


def _zahl(x):
    return f"{x:.2f}".replace(".", ",")


def als_csv(bestellnr, posten):
    zeilen = ["bestellung;name;preis;menge;rabatt_prozent"]
    for p in posten:
        zeilen.append(f"{bestellnr};{p['name']};{_zahl(p['preis'])};{p['menge']};{p['rabatt_prozent']}")
    netto = sum(p["preis"] for p in posten)
    rabatt = sum(p["preis"] * p["rabatt_prozent"] / 100 for p in posten)
    zeilen.append(f"{bestellnr};SUMME netto;{_zahl(netto)};;")
    zeilen.append(f"{bestellnr};SUMME rabatt;{_zahl(rabatt)};;")
    zeilen.append(f"{bestellnr};SUMME gesamt;{_zahl(netto - rabatt)};;")
    return "\n".join(zeilen)
