"""Bestellung als lesbarer Text."""


def als_text(bestellnr, posten):
    zeilen = [f"Bestellung {bestellnr}"]
    netto = 0.0
    rabatt = 0.0
    for p in posten:
        wert = round(p["preis"] * p["menge"], 2)
        nachlass = round(wert * p["rabatt_prozent"] / 100, 2)
        netto += wert
        rabatt += nachlass
        zeilen.append(f"  {p['menge']} x {p['name']}: {wert:.2f} EUR")
    zeilen.append(f"Netto:  {netto:.2f} EUR")
    zeilen.append(f"Rabatt: {rabatt:.2f} EUR")
    zeilen.append(f"Gesamt: {netto - rabatt:.2f} EUR")
    return "\n".join(zeilen)
