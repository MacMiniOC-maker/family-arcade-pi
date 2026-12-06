#!/usr/bin/env bash
# Start the arcade on the Pi's TV. deploy_to_pi.sh makes the desktop run this at every login.
# Extra arguments pass through, for example: scripts/start_arcade.sh --minutes 5
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
# Measured on the Pi 400 at 1080p: Wayland with the GLES renderer holds 60 fps in Driving;
# X11 or SDL's default renderer gave 38 to 50.
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
  export SDL_VIDEODRIVER=wayland
fi
export SDL_RENDER_DRIVER=opengles2
exec uv run python -m arcade "$@"
