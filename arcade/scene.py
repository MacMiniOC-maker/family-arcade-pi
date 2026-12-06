"""Scene base class and the shared context every scene receives."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pygame

from arcade.input import Action

if TYPE_CHECKING:
    from arcade.art import Art
    from arcade.camera import Camera
    from arcade.music import Music
    from arcade.sound import Sound
    from arcade.tilt import SteeringSource

WIDTH, HEIGHT = 1280, 720


@dataclass
class Context:
    art: Art
    sound: Sound
    rng: random.Random
    steering: SteeringSource | None = None
    rumble: Callable[[float, float], None] | None = None  # (strength 0..1, seconds)
    camera: Camera | None = None  # the webcam for the camera games; None plays without one
    music: Music | None = None  # background tunes; None plays none


class Scene:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.request: str | None = None

    def handle(self, action: Action) -> None:
        pass

    def update(self, dt: float) -> None:
        pass

    def draw(self, surface: pygame.Surface) -> None:
        pass

    def settle(self) -> None:
        """The goodnight wave began: stop any motion that earlier input started."""

    def close(self) -> None:
        """The scene is being left: let go of anything it opened."""
