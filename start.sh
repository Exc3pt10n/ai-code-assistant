#!/usr/bin/env bash
# Start für Linux und macOS
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Erster Start: AI Code Assistant wird eingerichtet ..."
  python3 -m venv .venv
  # Feste Fassungen mit Prüfsummen; ohne das Fenster-Paket öffnet sich die App im Browser
  .venv/bin/python -m pip install -q --disable-pip-version-check --require-hashes -r installer/requirements-bau.lock &&
    .venv/bin/python -m pip install -q --disable-pip-version-check --no-build-isolation --require-hashes -r installer/start.lock ||
    echo "Das Fenster-Paket ließ sich nicht einrichten, die App öffnet sich im Browser."
fi
exec .venv/bin/python -m kern "$@"
