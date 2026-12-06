#!/usr/bin/env bash
# Set the arcade up on this Raspberry Pi. Run it on the Pi, from wherever the project is:
#   scripts/install_on_pi.sh
# It installs uv if it is missing (uv fetches Python 3.11 and pygame), makes the desktop start
# the arcade at every login, and puts a Family Arcade shortcut on the desktop. Safe to run again.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (the tool that fetches Python and pygame)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
(cd "$here" && uv sync)

# Start the arcade at every desktop login, and put a shortcut on the desktop to start it again
# after quitting. quick_exec makes a double-click on the shortcut run it straight away; without
# it the Pi's file manager asks what to do with the file every time.
launcher="$HOME/.config/autostart/family-arcade.desktop"
mkdir -p "$HOME/.config/autostart" "$HOME/Desktop" "$HOME/.config/libfm"
printf '%s\n' \
  "[Desktop Entry]" "Type=Application" "Name=Family Arcade" "Terminal=false" \
  "Icon=$here/assets/tile_driving.png" \
  "Exec=$here/scripts/start_arcade.sh" \
  > "$launcher"
cp "$launcher" "$HOME/Desktop/family-arcade.desktop"
chmod +x "$HOME/Desktop/family-arcade.desktop"
grep -qs "^quick_exec=1" "$HOME/.config/libfm/libfm.conf" \
  || printf '%s\n' "[config]" "quick_exec=1" >> "$HOME/.config/libfm/libfm.conf"

echo "The arcade now starts by itself when the Pi's desktop logs in."
echo "A Family Arcade shortcut is on the desktop for starting it again."
echo "Start it now with: $here/scripts/start_arcade.sh   (or reboot)"
