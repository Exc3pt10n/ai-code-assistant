"""Suche mit regulärem Ausdruck in einem eigenen Prozess (nur ohne ripgrep).

Manche Muster rechnen in Python praktisch endlos und halten dabei alle anderen Fäden der App an. Ein eigener Prozess
lässt sich dagegen jederzeit beenden. Wird als Datei gestartet (`python -I suchlauf.py`), Auftrag als JSON über die
Standardeingabe; je Treffer kommt eine Zeile JSON zurück.
"""
import json
import os
import re
import sys


def main() -> None:
    a = json.loads(sys.stdin.buffer.read())
    rx, n = re.compile(a["muster"], a["flags"]), 0
    for rel in a["dateien"]:
        try:
            with open(os.path.join(a["ordner"], rel), encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        for i, ln in enumerate(text.splitlines()):
            if rx.search(ln):
                n += 1
                sys.stdout.buffer.write((json.dumps(f"{rel}:{i + 1}:{ln.strip()[:300]}") + "\n").encode())
        sys.stdout.buffer.flush()
        if n > 400:
            break


if __name__ == "__main__":
    main()
