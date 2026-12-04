#!/usr/bin/env bash
# Build one .skill zip per skill into dist/, for uploading to the Claude app or claude.ai.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p dist
for d in skills/*/; do
  name=$(basename "$d")
  rm -f "dist/$name.skill"
  (cd skills && zip -qr "../dist/$name.skill" "$name" -x '*/__pycache__/*' '*.pyc')
  echo "dist/$name.skill"
done
