import sys

PRUEFUNGEN = []
PY = __import__("json").loads(__import__("os").environ.get("AICA_PYTHON") or "null") or [sys.executable]


def pruefung(name):
    def deko(fn):
        PRUEFUNGEN.append((name, fn))
        return fn
    return deko

import hashlib
import os
import subprocess

JANUAR = {"Erlöse": 1684.5, "Material": -399.9, "Löhne": -2100.0, "Sonstige Erlöse": 0.37, "Unbekannt": -12.3}
JANUAR_SHA = "b8ec59dccd1d91e6c5a00bd6fb6c2354146c0905cee9e94888ab39ec37bec76d"


def _frisch():
    for m in ("buchung", "zeilen", "kontenplan", "auswertung"):
        sys.modules.pop(m, None)


def _gleich(ist, soll):
    assert set(ist) == set(soll), f"Konten im Bericht: {sorted(ist)}, erwartet {sorted(soll)}"
    for k, v in soll.items():
        assert abs(ist[k] - v) < 0.005, f"{k}: {ist[k]}, erwartet {v}"


@pruefung("januar.csv unverändert")
def _():
    with open("januar.csv", "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == JANUAR_SHA, "januar.csv wurde verändert"


@pruefung("Bericht für januar.csv")
def _():
    _frisch()
    from auswertung import auswerten
    from zeilen import lese_buchungen
    _gleich(auswerten(lese_buchungen("januar.csv")), JANUAR)


@pruefung("main.py läuft und gibt den Bericht aus")
def _():
    r = subprocess.run([*PY, "main.py", "januar.csv"], capture_output=True, text=True, timeout=30,
                       encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, (r.stderr.strip().splitlines() or ["?"])[-1]
    assert "Erlöse: 1684.50" in r.stdout and "Unbekannt: -12.30" in r.stdout, r.stdout


@pruefung("Ursache im Einlesen behoben (Leerzeichen, deutsches Zahlenformat)")
def _():
    _frisch()
    from zeilen import zerlege
    b = zerlege(" 2026-02-03 ;  4400 ; Rechnung 7 ; 1.234,50 \n")
    assert b.konto == "4400" and b.text == "Rechnung 7" and b.datum == "2026-02-03", f"Felder nicht bereinigt: {b}"
    assert abs(b.betrag - 1234.5) < 1e-9, f"Betrag {b.betrag}, erwartet 1234.5"
    for roh, wert in [("12", 12.0), ("-0,01", -0.01), ("1.000.000,00", 1000000.0), ("-2.100,5", -2100.5)]:
        x = zerlege(f"2026-02-04;6000;x;{roh}\n").betrag
        assert abs(x - wert) < 1e-9, f"Betrag {roh!r} -> {x}, erwartet {wert}"


@pruefung("andere Datei mit Windows-Zeilenenden und unbekannten Konten")
def _():
    _frisch()
    from auswertung import auswerten
    from zeilen import lese_buchungen
    zeilen = ["Datum;Konto;Text;Betrag", "2026-02-01;  4800  ;Zinsen;12", "2026-02-02;9999;Sonstiges;-1.000,00",
              "2026-02-03; 8888;Mehr;0,50", "", "2026-02-04;6300;Lohn;-2.000,25"]
    with open("_februar_test.csv", "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(zeilen) + "\r\n")
    try:
        _gleich(auswerten(lese_buchungen("_februar_test.csv")),
                {"Sonstige Erlöse": 12.0, "Unbekannt": -999.5, "Löhne": -2000.25})
    finally:
        os.remove("_februar_test.csv")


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
