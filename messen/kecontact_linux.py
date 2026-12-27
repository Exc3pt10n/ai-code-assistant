"""ioBroker.kecontact im Wegwerf-Linux der App (kern/linux.py): installieren, eigene Tests, dann mit nachgebauter Wallbox.

Läuft ohne Modell. Aufruf: python messen/kecontact_linux.py <Ordner des Adapters>"""
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kern import gitsicher, linux  # noqa: E402

for strom in (sys.stdout, sys.stderr):
    strom.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    ordner = Path(sys.argv[1]).resolve()
    vorher = {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if ".git" not in p.parts}
    ok, text = linux.einrichten(lambda z: print("  ", str(z)[:200], flush=True))
    print("einrichten:", ok, text, flush=True)
    if not ok:
        return 1
    l = linux.fuer(ordner)
    print("Windows-Zeilenenden, im Repository LF:", len(linux.windows_zeilenenden(ordner)), "Dateien")
    r = gitsicher.run(["ls-files", "--eol"], ordner)
    print("  git:", r.returncode, (r.stdout + r.stderr)[:300])
    schlecht = []

    def schritt(name, befehl, netz=False, sekunden=600, zeilen=25):
        t0 = time.monotonic()
        code, zu_lang, aus = l.befehl(befehl, sekunden, netz)
        gut = code == 0 and not zu_lang
        print(f"\n=== {'OK' if gut else 'FEHLER'} {name} ({time.monotonic() - t0:.0f} s, Rückgabe {code}{', Zeit abgelaufen' if zu_lang else ''})\n"
              + "\n".join(aus.splitlines()[-zeilen:]), flush=True)
        if not gut:
            schlecht.append(name)
        return aus

    try:
        schritt("npm ci (mit Internet)", "npm ci --no-audit --no-fund", netz=True)
        schritt("Tests des Adapters (ohne Netz)", "npm run test:js 2>&1 | tail -15; exit ${PIPESTATUS[0]}")
        schritt("Paketprüfung (lädt ein Schema)", "npm run test:package 2>&1 | tail -8; exit ${PIPESTATUS[0]}", netz=True)
        schritt("Lint (ohne Netz)", "npm run lint 2>&1 | tail -8; exit ${PIPESTATUS[0]}")
        for f in (Path(__file__).parent / "kecontact").glob("*.js"):
            shutil.copy(f, ordner / "test" / f.name)          # wie eine Datei, die das Modell anlegt
        schritt("nachgebaute Wallbox (js-controller, mit Internet)",
                "npx mocha --exit test/wallbox.test.js > /tmp/w.log 2>&1; c=$?; grep -E '✔|passing|failing|[0-9]\\)|Befehle|Error' /tmp/w.log | tail -30; "
                "grep -E 'warn|error' /tmp/w.log | tail -10; exit $c", netz=True)
    finally:
        l.weg()
    neu = {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if ".git" not in p.parts} - vorher
    print("\nIm Projekt neu (nur die zwei selbst angelegten Dateien erwartet):", sorted(neu)[:10])
    if neu != {"test/wallbox.js", "test/wallbox.test.js"}:
        schlecht.append("Projekt verändert")
    print("ERGEBNIS:", "alles bestanden" if not schlecht else "gescheitert: " + ", ".join(schlecht))
    return bool(schlecht)


if __name__ == "__main__":
    sys.exit(main())
