"""Rumble check: a 0.5 s rumble (run: python3 scripts/pi_checks/rumble.py)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.pi_checks.common import finish  # noqa: E402

RUMBLE_MS = 500
STRENGTH = 0xC000


def pick_rumble_device(devices: list[tuple[str, str, bool]]) -> str | None:
    """Path of the first DualSense with force feedback; devices are (path, name, has_ff)."""
    for path, name, has_ff in devices:
        if "DualSense" in name and has_ff:
            return path
    return None


def main() -> int:
    try:
        import evdev
        from evdev import ecodes, ff
    except ImportError:
        return finish(False, "python evdev is not installed (sudo apt install python3-evdev)")
    devices = []
    for path in evdev.list_devices():
        try:
            device = evdev.InputDevice(path)
        except OSError:
            continue
        devices.append((path, device.name, ecodes.EV_FF in device.capabilities()))
        device.close()
    path = pick_rumble_device(devices)
    if path is None:
        return finish(False, "no DualSense with force feedback found")
    device = evdev.InputDevice(path)
    try:
        effect = ff.Effect(
            ecodes.FF_RUMBLE,
            -1,
            0,
            ff.Trigger(0, 0),
            ff.Replay(RUMBLE_MS, 0),
            ff.EffectType(ff_rumble_effect=ff.Rumble(STRENGTH, STRENGTH)),
        )
        effect_id = device.upload_effect(effect)
        device.write(ecodes.EV_FF, effect_id, 1)
        time.sleep(RUMBLE_MS / 1000 + 0.1)
        device.erase_effect(effect_id)
    except OSError as error:
        return finish(False, f"rumble failed: {error}")
    finally:
        device.close()
    return finish(True, f"played a {RUMBLE_MS} ms rumble on {path}")


if __name__ == "__main__":
    sys.exit(main())
