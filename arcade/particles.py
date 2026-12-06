"""Short-lived shapes (sparkles, hearts, confetti) that fly, fall, fade and are gone."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pygame

from arcade.scene import HEIGHT
from arcade.sprites import SpriteCache


@dataclass(slots=True)
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    kind: str  # a SpriteCache kind: "star", "heart", "dot" or "confetti"
    colour: int  # index into RAINBOW
    size: float
    gravity: float = 0.0
    drag: float = 0.0
    age: float = 0.0


class Particles:
    """Every live particle, never more than `cap`: the oldest go first when mashing."""

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self._items: list[Particle] = []

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Particle]:
        return iter(self._items)

    def __eq__(self, other: object) -> bool:
        # Lets tests and callers compare against a plain list, such as `== []`.
        if isinstance(other, Particles):
            return self._items == other._items
        if isinstance(other, list):
            return self._items == other
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def clear(self) -> None:
        self._items.clear()

    def add(self, p: Particle) -> None:
        self._items.append(p)
        if len(self._items) > self.cap:
            del self._items[: len(self._items) - self.cap]

    def update(self, dt: float) -> None:
        for p in self._items:
            p.age += dt
            p.vy += p.gravity * dt
            if p.drag:
                slow = max(0.0, 1 - p.drag * dt)
                p.vx *= slow
                p.vy *= slow
            p.x += p.vx * dt
            p.y += p.vy * dt
        self._items = [
            p for p in self._items if p.age < p.life and not (p.vy > 0 and p.y > HEIGHT + 80)
        ]

    def draw(
        self, surface: pygame.Surface, cache: SpriteCache, offset: tuple[int, int] = (0, 0)
    ) -> None:
        """Each particle shrinks as it ages, slowly at first and then quickly.

        `offset` moves them all, for a scene that shakes by drawing everything moved.
        """
        # A few hundred particles are drawn each frame, so the per-particle Python work is
        # most of the cost on the Pi: one fblits call instead of a rect and a blit each.
        get = cache.get
        ox, oy = offset
        batch = []
        for p in self._items:
            fade = 1.0 - (p.age / p.life) ** 2
            img = get(p.kind, p.colour, p.size * fade)
            half = img.get_width() // 2  # sprites are square, so this centres it like get_rect
            batch.append((img, (int(p.x) - half + ox, int(p.y) - half + oy)))
        surface.fblits(batch)
