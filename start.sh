#!/usr/bin/env bash
# Start für Linux und macOS
set -e
cd "$(dirname "$0")"
case "${LC_ALL:-${LC_MESSAGES:-$LANG}}" in de*) deutsch=1 ;; *) deutsch= ;; esac
sag() { if [ -n "$deutsch" ]; then echo "$1"; else echo "$2"; fi; }
if [ ! -x .venv/bin/python ]; then
  if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    sag "Python 3.10 oder neuer wird gebraucht." "Python 3.10 or newer is required."
    exit 1
  fi
  # Debian und Ubuntu liefern venv getrennt aus; ohne diese Prüfung bliebe eine halbe .venv zurück
  if ! python3 -c 'import ensurepip, venv' 2>/dev/null; then
    sag "Das Python-Modul venv fehlt. Unter Debian/Ubuntu: sudo apt install python3-venv" \
      "The Python module venv is missing. On Debian/Ubuntu: sudo apt install python3-venv"
    exit 1
  fi
  sag "Erster Start: AI Code Assistant wird eingerichtet ..." "First start: AI Code Assistant is being set up ..."
  python3 -m venv .venv
  # Feste Fassungen mit Prüfsummen; ohne das Fenster-Paket öffnet sich die App im Browser
  .venv/bin/python -m pip install -q --disable-pip-version-check --require-hashes -r installer/requirements-bau.lock &&
    .venv/bin/python -m pip install -q --disable-pip-version-check --no-build-isolation --require-hashes -r installer/start.lock ||
    sag "Das Fenster-Paket ließ sich nicht einrichten, die App öffnet sich im Browser." \
      "The window package could not be set up, the app opens in the browser."
fi
# SQL-Prüfung und Datenbankanbindung. Die Kopie der Liste in .venv merkt sich, was schon eingerichtet ist;
# so kommen die Pakete auch in eine .venv, die eine ältere Version angelegt hat.
if [ -f installer/zusatz.lock ] && ! cmp -s installer/zusatz.lock .venv/zusatz.lock; then
  .venv/bin/python -m pip install -q --disable-pip-version-check --require-hashes --only-binary=:all: -r installer/zusatz.lock ||
    sag "SQL-Prüfung und Datenbankanbindung ließen sich nicht einrichten. Neuer Versuch: .venv/zusatz.lock löschen und neu starten." \
      "SQL checks and database access could not be set up. To try again: delete .venv/zusatz.lock and restart."
  cp installer/zusatz.lock .venv/zusatz.lock
fi
exec .venv/bin/python -m kern "$@"
