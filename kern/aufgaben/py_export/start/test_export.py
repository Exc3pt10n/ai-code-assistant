import json
import unittest

from export_csv import als_csv
from export_json import als_json
from export_text import als_text

POSTEN = [{"name": "Tisch", "preis": 120.0, "menge": 1, "rabatt_prozent": 10},
          {"name": "Lampe", "preis": 30.0, "menge": 1, "rabatt_prozent": 0}]


class ExportTest(unittest.TestCase):
    def test_json(self):
        d = json.loads(als_json("B-1", POSTEN))
        self.assertEqual(d["summen"], {"netto": 150.0, "rabatt": 12.0, "gesamt": 138.0})
        self.assertEqual(d["bestellung"], "B-1")

    def test_csv(self):
        zeilen = als_csv("B-1", POSTEN).splitlines()
        self.assertEqual(zeilen[0], "bestellung;name;preis;menge;rabatt_prozent")
        self.assertEqual(zeilen[1], "B-1;Tisch;120,00;1;10")
        self.assertEqual(zeilen[-1], "B-1;SUMME gesamt;138,00;;")

    def test_text(self):
        text = als_text("B-1", POSTEN)
        self.assertIn("  1 x Tisch: 120.00 EUR", text)
        self.assertTrue(text.endswith("Gesamt: 138.00 EUR"))


if __name__ == "__main__":
    unittest.main()
