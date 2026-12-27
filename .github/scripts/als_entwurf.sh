#!/usr/bin/env bash
# Soll die neue Version ein Entwurf bleiben, bis der Herausgeber sie unterschreibt? Ende 0: ja, 1: nein.
# Aufruf im Projektordner: bash .github/scripts/als_entwurf.sh <Tag der letzten veröffentlichten Version>
# Nein nur, wenn hier kein Schlüssel hinterlegt ist oder die letzte Version nachweislich noch keinen kennt.
set -euo pipefail
python=$(command -v python3 || command -v python)
schluessel() { "$python" -c 'import sys; d = {"__name__": "x"}; exec(sys.stdin.buffer.read(), d); print(len(d["OEFFENTLICH"]))'; }
neu=$(schluessel < kern/unterschrift.py)
[[ "$neu" != 0 ]] || exit 1
[[ -n "${1:-}" ]] || exit 0             # letzte Version unbekannt: lieber ein Entwurf
alt=$(git show "$1:kern/unterschrift.py" 2>/dev/null | schluessel 2>/dev/null) || exit 0
[[ "$alt" != 0 ]]
