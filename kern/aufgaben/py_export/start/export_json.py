"""Bestellung als JSON."""
import json


def als_json(bestellnr, posten):
    """posten: Liste von dicts mit name, preis (Euro), menge, rabatt_prozent."""
    netto = sum(p["preis"] * p["menge"] for p in posten)
    rabatt = sum(p["preis"] * p["menge"] * p["rabatt_prozent"] / 100 for p in posten)
    summen = {"netto": round(netto, 2), "rabatt": round(rabatt, 2), "gesamt": round(netto - rabatt, 2)}
    return json.dumps({"bestellung": bestellnr, "posten": posten, "summen": summen}, ensure_ascii=False)
