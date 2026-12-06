"""Headless simulation: a random event stream and a driver that steps an App with it."""

from __future__ import annotations

import random
import string
from collections.abc import Callable

import pygame

from arcade.app import App
from arcade.input import BTN_CREATE, BTN_OPTIONS

_KEYS = [ord(c) for c in string.ascii_lowercase + string.digits] + [
    pygame.K_SPACE,
    pygame.K_LEFT,
    pygame.K_RIGHT,
    pygame.K_UP,
    pygame.K_DOWN,
]
_BUTTONS = [b for b in range(21) if b not in (BTN_CREATE, BTN_OPTIONS)]
_KINDS = (
    "keydown",
    "keyup",
    "padbtn",
    "padbtnup",
    "axis",
    "added",
    "removed",
    "joy",
)


def _event(rng: random.Random) -> pygame.event.Event:
    kind = rng.choice(_KINDS)
    instance = rng.randint(100, 103)
    if kind == "keydown":
        return pygame.event.Event(pygame.KEYDOWN, key=rng.choice(_KEYS), mod=0)
    if kind == "keyup":
        return pygame.event.Event(pygame.KEYUP, key=rng.choice(_KEYS), mod=0)
    if kind == "padbtn":
        return pygame.event.Event(
            pygame.CONTROLLERBUTTONDOWN, instance_id=instance, button=rng.choice(_BUTTONS)
        )
    if kind == "padbtnup":
        return pygame.event.Event(
            pygame.CONTROLLERBUTTONUP, instance_id=instance, button=rng.choice(_BUTTONS)
        )
    if kind == "axis":
        return pygame.event.Event(
            pygame.CONTROLLERAXISMOTION,
            instance_id=instance,
            axis=rng.randint(0, 5),
            value=rng.randint(-32768, 32767),
        )
    if kind == "added":
        return pygame.event.Event(pygame.CONTROLLERDEVICEADDED, device_index=rng.randint(0, 3))
    if kind == "removed":
        return pygame.event.Event(pygame.CONTROLLERDEVICEREMOVED, instance_id=instance)
    joy = rng.choice((pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP, pygame.JOYAXISMOTION))
    button = rng.randint(0, 20)
    return pygame.event.Event(joy, instance_id=instance, button=button, axis=0, value=0.5)


def random_events(rng: random.Random, n: int) -> list[pygame.event.Event]:
    return [_event(rng) for _ in range(n)]


class RandomSteering:
    """A pretend motion sensor: the tilt wanders, drops out now and then, and the pad shakes.

    Put it in `Context.steering` so a simulated run covers tilt and SHAKE as well as buttons.
    """

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.tilt: tuple[float, float] | None = None
        self.jolt = 0.0

    def value(self) -> tuple[float, float] | None:
        rng = self.rng
        roll = rng.random()
        if roll < 0.01:
            self.tilt = None  # the pad was put down or unplugged
        elif roll < 0.06:
            self.tilt = (rng.uniform(-1.2, 1.2), rng.uniform(-1.2, 1.2))
        if rng.random() < 0.03:
            self.jolt = rng.uniform(0.1, 1.0)
        else:
            self.jolt = max(0.0, self.jolt - 0.1)
        return self.tilt

    def shake(self) -> float:
        return self.jolt


def run_app(
    app: App,
    seconds: float,
    rng: random.Random,
    fps: int = 30,
    surface: pygame.Surface | None = None,
    draw_every: int = 15,
    until: Callable[[App], bool] | None = None,
) -> float:
    dt = 1.0 / fps
    frames = round(seconds * fps)
    for frame in range(frames):
        if until is not None and until(app):
            return frame * dt
        app.step(random_events(rng, rng.randint(0, 3)), dt)
        if surface is not None and frame % draw_every == 0:
            app.draw(surface)
        if not app.running:
            return (frame + 1) * dt
    return frames * dt
