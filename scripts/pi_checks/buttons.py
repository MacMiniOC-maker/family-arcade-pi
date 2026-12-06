"""Button check, 15 s of presses (run: uv run python scripts/pi_checks/buttons.py)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.pi_checks.common import finish  # noqa: E402

SECONDS = 15.0
_NAMES = {
    "A": "A (Cross)",
    "B": "B (Circle)",
    "X": "X (Square)",
    "Y": "Y (Triangle)",
    "BACK": "BACK (Create)",
    "START": "START (Options)",
    "GUIDE": "GUIDE (PS)",
    "LEFTSTICK": "LEFTSTICK (L3)",
    "RIGHTSTICK": "RIGHTSTICK (R3)",
    "LEFTSHOULDER": "LEFTSHOULDER (L1)",
    "RIGHTSHOULDER": "RIGHTSHOULDER (R1)",
    "DPAD_UP": "DPAD_UP",
    "DPAD_DOWN": "DPAD_DOWN",
    "DPAD_LEFT": "DPAD_LEFT",
    "DPAD_RIGHT": "DPAD_RIGHT",
    "TOUCHPAD": "TOUCHPAD",
}


def button_name(button: int) -> str:
    import pygame

    for short, label in _NAMES.items():
        if getattr(pygame, f"CONTROLLER_BUTTON_{short}", None) == button:
            return label
    return f"button {button}"


def summary(count: int) -> tuple[bool, str]:
    if count == 0:
        return False, "no controller"
    return True, f"saw {count} button{'' if count == 1 else 's'}"


def main(seconds: float = SECONDS) -> int:
    try:
        import pygame
        import pygame._sdl2.controller as sdl_controller
    except ImportError:
        # The system python3 has no pygame; the arcade's uv environment does.
        return finish(False, "pygame missing: run uv run python scripts/pi_checks/buttons.py")

    pygame.init()
    sdl_controller.init()
    if sdl_controller.get_count() == 0:
        return finish(*summary(0))
    pad = sdl_controller.Controller(0)  # keep a reference so events keep flowing
    print(f"Press buttons on the controller for {seconds:g} seconds.")
    count = 0
    end = time.monotonic() + seconds
    try:
        while time.monotonic() < end:
            for event in pygame.event.get():
                if event.type == pygame.CONTROLLERBUTTONDOWN:
                    count += 1
                    print(button_name(event.button))
            time.sleep(0.01)
    except pygame.error as error:
        # Event polling needs video; over SSH with no display it is not available.
        return finish(False, f"no display ({error}): run this from the Pi desktop")
    finally:
        del pad
    if count == 0:
        return finish(False, "saw 0 buttons")
    return finish(*summary(count))


if __name__ == "__main__":
    sys.exit(main())
