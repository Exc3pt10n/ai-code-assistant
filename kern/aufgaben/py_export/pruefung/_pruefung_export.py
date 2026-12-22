import sys

PRUEFUNGEN = []
PY = __import__("json").loads(__import__("os").environ.get("AICA_PYTHON") or "null") or [sys.executable]


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko

import importlib
import json
import os
import subprocess
import types

POSTEN = [{"name": "Klemme", "preis": 0.333, "menge": 3, "rabatt_prozent": 15},
          {"name": "Kabel", "preis": 19.99, "menge": 2, "rabatt_prozent": 5},
          {"name": "Dose", "preis": 2.5, "menge": 7, "rabatt_prozent": 0}]


def _soll(posten):
    netto = sum(p["preis"] * p["menge"] for p in posten)
    rabatt = sum(p["preis"] * p["menge"] * p["rabatt_prozent"] / 100 for p in posten)
    return {"netto": round(netto, 2), "rabatt": round(rabatt, 2), "gesamt": round(netto - rabatt, 2)}


def _frisch():
    for m in ("summen", "export_json", "export_csv", "export_text"):
        sys.modules.pop(m, None)


def _exporter():
    return (importlib.import_module("export_json").als_json, importlib.import_module("export_csv").als_csv,
            importlib.import_module("export_text").als_text)


def _summen_aus(j, c, t):
    js = json.loads(j)["summen"]
    cs = {z.split(";")[1].split()[1]: float(z.split(";")[2].replace(",", ".")) for z in c.splitlines() if ";SUMME " in z}
    ts = {}
    for z in t.splitlines():
        for key, label in (("netto", "Netto:"), ("rabatt", "Rabatt:"), ("gesamt", "Gesamt:")):
            if z.startswith(label):
                ts[key] = float(z.split()[1])
    return js, cs, ts


@pruefung("summen.berechne_summen rechnet wie bisher export_json")
def _():
    _frisch()
    from summen import berechne_summen
    for posten in (POSTEN, POSTEN[:1], []):
        ist = berechne_summen(posten)
        assert {k: ist.get(k) for k in ("netto", "rabatt", "gesamt")} == _soll(posten), f"{ist} statt {_soll(posten)}"


@pruefung("alle drei Exporter benutzen berechne_summen")
def _():
    _frisch()
    fake = types.ModuleType("summen")
    fake.berechne_summen = lambda posten: {"netto": 11.11, "rabatt": 2.22, "gesamt": 8.89}
    sys.modules["summen"] = fake
    try:
        als_json, als_csv, als_text = _exporter()
        js, cs, ts = _summen_aus(als_json("X", POSTEN), als_csv("X", POSTEN), als_text("X", POSTEN))
    finally:
        _frisch()
    soll = {"netto": 11.11, "rabatt": 2.22, "gesamt": 8.89}
    for name, ist in (("JSON", js), ("CSV", cs), ("Text", ts)):
        assert ist == soll, f"{name} rechnet noch selbst (Summen {ist})"


@pruefung("CSV und Text zeigen dieselben Summen wie JSON")
def _():
    _frisch()
    als_json, als_csv, als_text = _exporter()
    js, cs, ts = _summen_aus(als_json("B-7", POSTEN), als_csv("B-7", POSTEN), als_text("B-7", POSTEN))
    assert js == _soll(POSTEN), f"JSON {js}"
    assert cs == js, f"CSV {cs} statt {js}"
    assert ts == js, f"Text {ts} statt {js}"


@pruefung("Ausgabeformat unverändert")
def _():
    _frisch()
    als_json, als_csv, als_text = _exporter()
    c = als_csv("B-7", POSTEN).splitlines()
    assert c[0] == "bestellung;name;preis;menge;rabatt_prozent" and c[1] == "B-7;Klemme;0,33;3;15", c[:2]
    assert c[4:] == ["B-7;SUMME netto;58,48;;", "B-7;SUMME rabatt;2,15;;", "B-7;SUMME gesamt;56,33;;"], c[4:]
    t = als_text("B-7", POSTEN).splitlines()
    assert t[:2] == ["Bestellung B-7", "  3 x Klemme: 1.00 EUR"], t[:2]
    assert t[-3:] == ["Netto:  58.48 EUR", "Rabatt: 2.15 EUR", "Gesamt: 56.33 EUR"], t[-3:]


@pruefung("vorhandene Tests bestehen")
def _():
    r = subprocess.run([*PY, "-m", "unittest", "test_export"], capture_output=True, text=True, timeout=60,
                       encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, (r.stderr.strip().splitlines() or ["?"])[-1]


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
