"""Raw pygame events to toddler-friendly Actions."""

from __future__ import annotations

import enum
from dataclasses import dataclass

import pygame
import pygame._sdl2.controller as sdl_controller

BTN_CREATE = pygame.CONTROLLER_BUTTON_BACK
BTN_OPTIONS = pygame.CONTROLLER_BUTTON_START
DPAD = {
    pygame.CONTROLLER_BUTTON_DPAD_UP: (0, -1),
    pygame.CONTROLLER_BUTTON_DPAD_DOWN: (0, 1),
    pygame.CONTROLLER_BUTTON_DPAD_LEFT: (-1, 0),
    pygame.CONTROLLER_BUTTON_DPAD_RIGHT: (1, 0),
}
STICK_AXES = (pygame.CONTROLLER_AXIS_LEFTX, pygame.CONTROLLER_AXIS_LEFTY)
# The triggers count as buttons; each gets the button number its press reports.
TRIGGER_AXES = {pygame.CONTROLLER_AXIS_TRIGGERLEFT: 6, pygame.CONTROLLER_AXIS_TRIGGERRIGHT: 7}
AXIS_MAX = 32767
EXIT_HOLD_SECONDS = 3.0

_TRIGGER_HIGH = 0.6
_TRIGGER_LOW = 0.3
_DEADZONE = 0.15
_ARROWS = {
    pygame.K_LEFT: (-1, 0),
    pygame.K_RIGHT: (1, 0),
    pygame.K_UP: (0, -1),
    pygame.K_DOWN: (0, 1),
}


class Kind(enum.Enum):
    PRESS = "press"
    MOVE = "move"
    STEER = "steer"
    SHAKE = "shake"  # the controller was jolted; `strength` says how hard, 0 to 1
    ADULT_EXIT = "adult_exit"
    QUIT = "quit"


@dataclass(frozen=True)
class Action:
    kind: Kind
    button: int = 0
    dx: int = 0
    dy: int = 0
    x: float = 0.0
    y: float = 0.0
    strength: float = 0.0


def _clamp(v: float) -> float:
    return max(-1.0, min(1.0, v))


def _deadzone(v: float) -> float:
    a = abs(v)
    if a < _DEADZONE:
        return 0.0
    scaled = min(1.0, (a - _DEADZONE) / (1.0 - _DEADZONE))
    return scaled if v > 0 else -scaled


class InputMapper:
    def __init__(self) -> None:
        try:
            sdl_controller.init()
        except pygame.error:
            pass
        self._controllers: dict[int, object] = {}
        self._keys: set[int] = set()
        self._esc = False
        self._buttons: dict[int, set[int]] = {}
        self._axes: dict[int, list[float]] = {}
        self._armed: dict[tuple[int, int], int] = {}
        self._hold = 0.0
        self._fired = False

    def rumble(self, strength: float, seconds: float) -> None:
        """Buzz every open controller; a pad that cannot rumble is skipped."""
        ms = int(seconds * 1000)
        for pad in list(self._controllers.values()):
            try:
                pad.rumble(strength, strength, ms)
            except (pygame.error, AttributeError):
                pass

    def reset_holds(self) -> None:
        """Restart the adult-exit hold on a scene switch.

        What is physically held (keys, buttons, sticks) is kept: SDL sends no new event for a
        held key or a stick at full travel, so forgetting it would leave steering dead. An exit
        combo still held through the switch must be released before it can fire again.
        """
        self._hold = 0.0
        self._fired = self._exit_held()

    def handle_event(self, event: pygame.event.Event) -> list[Action]:
        try:
            actions = self._dispatch(event)
        except AttributeError:
            return []
        if not self._exit_held():
            self._hold = 0.0
            self._fired = False
        return actions

    def _dispatch(self, event: pygame.event.Event) -> list[Action]:
        t = event.type
        if t == pygame.QUIT:
            return [Action(Kind.QUIT)]
        if t == pygame.KEYDOWN:
            return self._key_down(event)
        if t == pygame.KEYUP:
            if event.key == pygame.K_ESCAPE:
                self._esc = False
            self._keys.discard(event.key)
            return []
        if t == pygame.CONTROLLERBUTTONDOWN:
            return self._button_down(event.instance_id, event.button)
        if t == pygame.CONTROLLERBUTTONUP:
            self._buttons.get(event.instance_id, set()).discard(event.button)
            return []
        if t == pygame.CONTROLLERAXISMOTION:
            return self._axis(event.instance_id, event.axis, event.value)
        if t == pygame.CONTROLLERDEVICEADDED:
            self._add_device(event.device_index)
        elif t == pygame.CONTROLLERDEVICEREMOVED:
            self._buttons.pop(event.instance_id, None)
            self._axes.pop(event.instance_id, None)
            self._controllers.pop(event.instance_id, None)
            for key in [k for k in self._armed if k[0] == event.instance_id]:
                del self._armed[key]
        return []

    def _key_down(self, event: pygame.event.Event) -> list[Action]:
        key = event.key
        if key == pygame.K_q and getattr(event, "mod", 0) & pygame.KMOD_CTRL:
            return [Action(Kind.QUIT)]
        if key == pygame.K_ESCAPE:
            self._esc = True
            return []
        if key in _ARROWS:
            self._keys.add(key)
            dx, dy = _ARROWS[key]
            return [Action(Kind.MOVE, dx=dx, dy=dy)]
        return [Action(Kind.PRESS, button=key % 8)]

    def _button_down(self, instance: int, button: int) -> list[Action]:
        self._buttons.setdefault(instance, set()).add(button)
        if button in (BTN_OPTIONS, BTN_CREATE):
            return []  # adult buttons: held for the exit combo, never a toddler action
        if button in DPAD:
            dx, dy = DPAD[button]
            return [Action(Kind.MOVE, dx=dx, dy=dy)]
        return [Action(Kind.PRESS, button=button % 8)]

    def _axis(self, instance: int, axis: int, raw: int) -> list[Action]:
        if axis in TRIGGER_AXES:
            return self._trigger(instance, axis, raw)
        if axis not in STICK_AXES:
            return []
        v = _clamp(raw / AXIS_MAX)
        index = STICK_AXES.index(axis)
        self._axes.setdefault(instance, [0.0, 0.0])[index] = v
        slot = (instance, index)
        if abs(v) < _TRIGGER_LOW:
            self._armed.pop(slot, None)
        elif abs(v) >= _TRIGGER_HIGH:
            step = 1 if v > 0 else -1
            # Holds the direction last emitted, so a flick straight to the other side moves again.
            if self._armed.get(slot) != step:
                self._armed[slot] = step
                dx, dy = (step, 0) if index == 0 else (0, step)
                return [Action(Kind.MOVE, dx=dx, dy=dy)]
        return []

    def _trigger(self, instance: int, axis: int, raw: int) -> list[Action]:
        """L2 and R2 are squeezed, not clicked: one squeeze past halfway is one press."""
        v = raw / AXIS_MAX
        slot = (instance, axis + len(STICK_AXES))  # clear of the two stick slots
        if v < _TRIGGER_LOW:
            self._armed.pop(slot, None)
        elif v >= _TRIGGER_HIGH and slot not in self._armed:
            self._armed[slot] = 1
            return [Action(Kind.PRESS, button=TRIGGER_AXES[axis])]
        return []

    def _add_device(self, index: int) -> None:
        try:
            pad = sdl_controller.Controller(index)
            self._controllers[pad.as_joystick().get_instance_id()] = pad
        except (pygame.error, TypeError, ValueError, AttributeError):
            pass

    def _exit_held(self) -> bool:
        if self._esc:
            return True
        return any(
            BTN_OPTIONS in held and BTN_CREATE in held for held in self._buttons.values()
        )

    def update(self, dt: float) -> list[Action]:
        actions: list[Action] = []
        if self._exit_held():
            self._hold += dt
            if self._hold >= EXIT_HOLD_SECONDS - 1e-9 and not self._fired:
                self._fired = True
                actions.append(Action(Kind.ADULT_EXIT))
        else:
            self._hold = 0.0
            self._fired = False
        actions.append(self._steer())
        return actions

    def _steer(self) -> Action:
        kx = (pygame.K_RIGHT in self._keys) - (pygame.K_LEFT in self._keys)
        ky = (pygame.K_DOWN in self._keys) - (pygame.K_UP in self._keys)
        sx = sy = 0.0
        for x, y in self._axes.values():
            if abs(x) > abs(sx):
                sx = x
            if abs(y) > abs(sy):
                sy = y
        x = float(kx) if kx else _deadzone(sx)
        y = float(ky) if ky else _deadzone(sy)
        return Action(Kind.STEER, x=x, y=y)
