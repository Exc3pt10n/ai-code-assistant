"""Prüfung „Namenskürzel: Fehler ohne Tests finden“: PHP-Prüfskript, ausgeführt mit php."""
import shutil
import subprocess
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
CHECKS = r'''<?php
set_error_handler(function ($n, $t, $f, $l) { throw new ErrorException($t . " (Zeile $l)"); });
require_once __DIR__ . '/namen.php';
function P($name, $f) {
    try { echo ($f() ? "OK " : "FEHLER ") . $name . "\n"; }
    catch (Throwable $e) { echo "FEHLER $name: " . get_class($e) . ": " . $e->getMessage() . "\n"; }
}
P('zwei Leerzeichen', fn() => kuerzel('Anna  Maria Schmidt') === 'AMS');
P('normaler Name', fn() => kuerzel('Anna Maria Schmidt') === 'AMS');
P('Leerzeichen außen', fn() => kuerzel('  jan peters ') === 'JP');
P('Tabulator zwischen Namen', fn() => kuerzel("Jan\tPeters") === 'JP');
P('ein Name', fn() => kuerzel('Cher') === 'C');
P('leerer Name', fn() => kuerzel('') === '' && kuerzel('   ') === '');
P('listenname unverändert', fn() => listenname(' Anna ', 'Schmidt') === 'Schmidt, Anna' && listenname('', 'Peters') === 'Peters');
'''


def main():
    if not shutil.which("php"):
        print("FEHLER: php ist nicht installiert")
        sys.exit(1)
    f = HIER / "_pruefung_namen_php.php"
    f.write_text(CHECKS, encoding="utf-8")
    try:
        r = subprocess.run(["php", f.name], cwd=str(HIER), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    finally:
        f.unlink(missing_ok=True)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.startswith(("OK ", "FEHLER "))]
    if not lines:
        print("TEILPUNKTE: 0/7")
        print(("FEHLER: PHP-Fehler – " + (r.stdout + r.stderr).strip()[-250:])[:400])
        sys.exit(1)
    ok = sum(1 for ln in lines if ln.startswith("OK "))
    print(f"TEILPUNKTE: {ok}/7")
    bad = [ln for ln in lines if ln.startswith("FEHLER ")]
    if bad or len(lines) < 7:
        print(("FEHLER: " + (bad[0][7:] if bad else "Prüfung abgebrochen")).strip()[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


main()
