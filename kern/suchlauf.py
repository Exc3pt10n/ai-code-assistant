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
    auftrag = json.loads(sys.stdin.buffer.read())
    rx, n = re.compile(auftrag["muster"], auftrag["flags"]), 0
    for rel in auftrag["dateien"]:
        try:
            with open(os.path.join(auftrag["ordner"], rel), encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        for i, ln in enumerate(text.splitlines()):
            m = rx.search(ln)
            if m:
                n += 1
                a = max(0, m.start() - 300) if len(ln) > 1000 else 0          # sehr lange Zeilen: nur das Stück ringsum
                sys.stdout.buffer.write((json.dumps([rel, i + 1, ln[a:a + 1000], m.start() - a]) + "\n").encode())
        sys.stdout.buffer.flush()
        if n >= auftrag["hoechstens"]:
            break


if __name__ == "__main__":
    main()
