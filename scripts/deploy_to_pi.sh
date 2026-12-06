#!/usr/bin/env bash
# Copy the arcade from this computer to a Raspberry Pi and set it up there:
#   scripts/deploy_to_pi.sh <user@host>
# (To set up a Pi from the Pi itself, clone the project there and run scripts/install_on_pi.sh.)
set -euo pipefail

if [ $# -lt 1 ] || [ -z "${1:-}" ]; then
  echo "usage: $0 <user@host>" >&2
  exit 2
fi

target="$1"
repo="$(cd "$(dirname "$0")/.." && pwd)"

rsync -az --delete \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  --exclude '.pytest_cache' \
  --exclude '.ruff_cache' \
  --exclude 'screenshots/' \
  --exclude 'docs/plans/' \
  --exclude 'todos/' \
  "$repo/" "$target:family-arcade/"

echo "Copied to $target:~/family-arcade/"

# uv, Python, pygame, start at login and the desktop shortcut: all done on the Pi by one script.
ssh "$target" 'family-arcade/scripts/install_on_pi.sh'
