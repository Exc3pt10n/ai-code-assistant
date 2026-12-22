#!/usr/bin/env bash
# Alte Releases entfernen: die neuesten BEHALTEN Versionen (Standard 5) bleiben.
# Angefasst werden nur Releases mit Namen vX.Y.Z; die Git-Tags bleiben, jeder alte Stand lässt sich neu bauen.
# Probelauf ohne Löschen: PROBE=1 bash .github/scripts/releases_aufraeumen.sh
set -euo pipefail
behalten="${BEHALTEN:-5}"
[[ "$behalten" =~ ^[1-9][0-9]*$ ]] || { echo "BEHALTEN muss mindestens 1 sein"; exit 1; }
alle=$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases?per_page=100" --jq '.[] | select(.draft | not) | .tag_name')
versionen=$(grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' <<<"$alle" | sort -rV || true)
neueste=$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq .tag_name)
echo "Bleiben:" $(head -n "$behalten" <<<"$versionen")
n=0
while read -r tag; do
  [[ -n "$tag" && "$tag" != "$neueste" ]] || continue
  n=$((n + 1))
  if [[ -n "${PROBE:-}" ]]; then echo "würde löschen: $tag"; else gh release delete "$tag" -R "$GITHUB_REPOSITORY" --yes && echo "gelöscht: $tag"; fi
done < <(tail -n "+$((behalten + 1))" <<<"$versionen")
echo "$n alte Releases"
