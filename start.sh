#!/usr/bin/env bash
# Start für Linux und macOS
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Erster Start: AI Code Assistant wird eingerichtet ..."
  python3 -m venv .venv
  .venv/bin/python -m pip install -q --disable-pip-version-check pywebview || true
fi
exec .venv/bin/python -m kern "$@"
