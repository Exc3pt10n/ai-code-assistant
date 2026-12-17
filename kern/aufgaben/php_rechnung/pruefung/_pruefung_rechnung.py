"""Prüfung „Rechnung mit Mehrwertsteuer“: PHP-Prüfskript, ausgeführt mit php."""
import shutil
import subprocess
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
CHECKS = r'''<?php
set_error_handler(function ($n, $t, $f, $l) { throw new ErrorException($t . " (Zeile $l)"); });
require_once __DIR__ . '/rechnung.php';
function P($name, $f) {
    try { echo ($f() ? "OK " : "FEHLER ") . $name . "\n"; }
    catch (Throwable $e) { echo "FEHLER $name: " . get_class($e) . ": " . $e->getMessage() . "\n"; }
}
function W($f) { try { $f(); } catch (InvalidArgumentException $e) { return true; } catch (Throwable $e) { return false; } return false; }
$pos = [
    ['artikel' => 'Brot', 'preis' => 3.50, 'menge' => 2, 'satz' => 7],
    ['artikel' => 'Wein', 'preis' => 8.99, 'menge' => 3],
    ['artikel' => 'Eier', 'preis' => 0.35, 'menge' => 10, 'satz' => 7],
];
P('netto_summe unverändert', fn() => abs(netto_summe($pos) - 37.47) < 1e-9);
P('mwst_aufteilen: Sätze und Beträge', fn() => mwst_aufteilen($pos) == [7 => 0.74, 19 => 5.12]);
P('mwst_aufteilen: aufsteigend sortiert', fn() => array_keys(mwst_aufteilen([['artikel' => 'A', 'preis' => 1, 'menge' => 1], ['artikel' => 'B', 'preis' => 1, 'menge' => 1, 'satz' => 7]])) === [7, 19]);
P('mwst_aufteilen: leer', fn() => mwst_aufteilen([]) === []);
P('ungültiger Satz', fn() => W(fn() => mwst_aufteilen([['artikel' => 'X', 'preis' => 1, 'menge' => 1, 'satz' => 16]])));
P('Menge 0', fn() => W(fn() => mwst_aufteilen([['artikel' => 'X', 'preis' => 1, 'menge' => 0]])));
P('negativer Preis', fn() => W(fn() => mwst_aufteilen([['artikel' => 'X', 'preis' => -1, 'menge' => 1]])));
$erwartet = "Brot x 2: 7,00 €\nWein x 3: 26,97 €\nEier x 10: 3,50 €\nNetto: 37,47 €\nMwSt 7 %: 0,74 €\nMwSt 19 %: 5,12 €\nBrutto: 43,33 €";
P('rechnung_text', fn() => rechnung_text($pos) === $erwartet);
P('Tausendertrennzeichen', fn() => rechnung_text([['artikel' => 'Ofen', 'preis' => 1234.5, 'menge' => 1]]) === "Ofen x 1: 1.234,50 €\nNetto: 1.234,50 €\nMwSt 19 %: 234,56 €\nBrutto: 1.469,06 €");
P('nur vorkommende Sätze', fn() => strpos(rechnung_text([['artikel' => 'Ei', 'preis' => 0.3, 'menge' => 1, 'satz' => 7]]), 'MwSt 19') === false);
'''


def main():
    if not shutil.which("php"):
        print("FEHLER: php ist nicht installiert")
        sys.exit(1)
    f = HIER / "_pruefung_rechnung_php.php"
    f.write_text(CHECKS, encoding="utf-8")
    try:
        r = subprocess.run(["php", f.name], cwd=str(HIER), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    finally:
        f.unlink(missing_ok=True)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.startswith(("OK ", "FEHLER "))]
    if not lines:
        print("TEILPUNKTE: 0/10")
        print(("FEHLER: PHP-Fehler – " + (r.stdout + r.stderr).strip()[-250:])[:400])
        sys.exit(1)
    ok = sum(1 for ln in lines if ln.startswith("OK "))
    print(f"TEILPUNKTE: {ok}/10")
    bad = [ln for ln in lines if ln.startswith("FEHLER ")]
    if bad or len(lines) < 10:
        print(("FEHLER: " + (bad[0][7:] if bad else "Prüfung abgebrochen")).strip()[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


main()
