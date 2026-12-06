# Pi hardware checks

Run on the Pi with a DualSense connected. Each prints exactly one final line, `PASS: ...` or `FAIL: ...`, and exits 0 or 1.

| Check | Command | Needs |
| --- | --- | --- |
| rumble | `python3 scripts/pi_checks/rumble.py` | `evdev`, access to `/dev/input` |
| lightbar | `python3 scripts/pi_checks/lightbar.py` | write access to `/sys/class/leds` (try `sudo`) |
| motion | `python3 scripts/pi_checks/motion.py` | `evdev`; move the controller for 3 s |
| buttons | `uv run python scripts/pi_checks/buttons.py` | pygame; press buttons for 15 s, confirm Options is START and Create is BACK |
| fps | `SDL_VIDEODRIVER=wayland SDL_RENDER_DRIVER=opengles2 uv run python scripts/pi_checks/fps.py` | pygame and the Pi desktop; no pad or camera needed. Runs each game for `--seconds` (default 20) and prints its median and 95th-percentile frame time against 16.7 ms, then the medians of step, draw and flip. `--full` runs it full screen. The pretend camera's pictures are prepared once, as the real camera prepares them on its own thread |

Install evdev for the system Python first: `sudo apt install python3-evdev`.

Deploy from the dev machine with `scripts/deploy_to_pi.sh <user@host>`.
