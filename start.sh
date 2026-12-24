#!/usr/bin/env bash
# Start für Linux und macOS
set -e
cd "$(dirname "$0")"
case "${LC_ALL:-${LC_MESSAGES:-$LANG}}" in de*) deutsch=1 ;; *) deutsch= ;; esac
sag() { if [ -n "$deutsch" ]; then echo "$1"; else echo "$2"; fi; }
if [ ! -x .venv/bin/python ]; then
  sag "Erster Start: AI Code Assistant wird eingerichtet ..." "First start: AI Code Assistant is being set up ..."
  python3 -m venv .venv
  # Feste Fassungen mit Prüfsummen; ohne das Fenster-Paket öffnet sich die App im Browser
  .venv/bin/python -m pip install -q --disable-pip-version-check --require-hashes -r installer/requirements-bau.lock &&
    .venv/bin/python -m pip install -q --disable-pip-version-check --no-build-isolation --require-hashes -r installer/start.lock ||
    sag "Das Fenster-Paket ließ sich nicht einrichten, die App öffnet sich im Browser." \
      "The window package could not be set up, the app opens in the browser."
fi
exec .venv/bin/python -m kern "$@"
