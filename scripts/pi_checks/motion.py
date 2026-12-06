"""Motion check: reads the accelerometer for 3 s (run: python3 scripts/pi_checks/motion.py)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.pi_checks.common import finish  # noqa: E402

SECONDS = 3.0
MOTION_SUFFIX = "Motion Sensors"
MIN_CHANGE = 20  # raw units; smaller swings are sensor noise


def pick_motion_device(devices: list[tuple[str, str]]) -> str | None:
    """Path of the first device whose name ends "Motion Sensors"; devices are (path, name)."""
    for path, name in devices:
        if name.endswith(MOTION_SUFFIX):
            return path
    return None


def values_changed(values: list[int]) -> bool:
    return len(values) > 1 and max(values) - min(values) >= MIN_CHANGE


def main(seconds: float = SECONDS) -> int:
    try:
        import evdev
        from evdev import ecodes
    except ImportError:
        return finish(False, "python evdev is not installed (sudo apt install python3-evdev)")
    found = []
    for path in evdev.list_devices():
        try:
            device = evdev.InputDevice(path)
        except OSError:
            continue
        found.append((path, device.name))
        device.close()
    path = pick_motion_device(found)
    if path is None:
        return finish(False, 'no "Motion Sensors" device found')
    print("Move the controller for 3 seconds.")
    values: list[int] = []
    device = evdev.InputDevice(path)
    try:
        os.set_blocking(device.fd, False)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                for event in device.read():
                    if event.type == ecodes.EV_ABS and event.code == ecodes.ABS_X:
                        values.append(event.value)
            except BlockingIOError:
                pass
            time.sleep(0.01)
    except OSError as error:
        return finish(False, f"could not read the motion sensors: {error}")
    finally:
        device.close()
    if values_changed(values):
        return finish(True, f"accelerometer changed across {len(values)} readings")
    return finish(False, f"accelerometer did not change ({len(values)} readings)")


if __name__ == "__main__":
    sys.exit(main())
