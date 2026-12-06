"""Light bar check: red, green, blue (run: python3 scripts/pi_checks/lightbar.py)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.pi_checks.common import finish  # noqa: E402

COLOURS = ((255, 0, 0), (0, 255, 0), (0, 0, 255))
HOLD_SECONDS = 0.5


def find_led_dirs(leds_root: Path) -> list[Path]:
    """The RGB indicator LED directories under a sysfs `class/leds` folder, sorted by name."""
    if not leds_root.is_dir():
        return []
    return sorted(leds_root.glob("*:rgb:indicator*"))


def set_colour(led: Path, colour: tuple[int, int, int]) -> None:
    (led / "multi_intensity").write_text(" ".join(str(c) for c in colour))
    (led / "brightness").write_text(str(max(colour)))


def main(sysfs_root: str = "/sys", hold: float = HOLD_SECONDS) -> int:
    leds = find_led_dirs(Path(sysfs_root) / "class" / "leds")
    if not leds:
        return finish(False, "no DualSense light bar found in /sys/class/leds")
    try:
        for colour in COLOURS:
            for led in leds:
                set_colour(led, colour)
            time.sleep(hold)
    except OSError as error:
        return finish(False, f"could not write the light bar: {error} (try sudo)")
    finally:
        _switch_off(leds)
    return finish(True, f"showed red, green, blue on {len(leds)} light bar(s)")


def _switch_off(leds: list[Path]) -> None:
    """Always leave the bar dark, even after a failed write."""
    for led in leds:
        try:
            set_colour(led, (0, 0, 0))
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
