"""Shapes drawn in code once, then kept at the few sizes a game asks for."""

from __future__ import annotations

import colorsys
import math
from collections.abc import Callable

import pygame

OUTLINE = (50, 40, 70)
MASTER = 192  # shapes are drawn once at this size, then shrunk smoothly
SPRITE_CACHE_MAX = 1200

RAINBOW: tuple[tuple[int, int, int], ...] = tuple(
    tuple(int(c * 255) for c in colorsys.hsv_to_rgb(i / 12, 0.72, 1.0)) for i in range(12)
)


def star_points(cx: float, cy: float, outer: float, inner: float) -> list[tuple[float, float]]:
    points = []
    for i in range(10):
        radius = outer if i % 2 == 0 else inner
        angle = -math.pi / 2 + i * math.pi / 5
        points.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    return points


def draw_shape(surf: pygame.Surface, kind: str, colour: tuple[int, int, int], k: float) -> None:
    """Draw one shape centred on a square surface, at k times its full size."""
    s = surf.get_width()
    c = s / 2

    def at(x: float, y: float) -> tuple[float, float]:
        return (c + (x - 0.5) * s * k, c + (y - 0.5) * s * k)

    if kind == "star":
        pygame.draw.polygon(surf, colour, star_points(c, c * 1.04, 0.48 * s * k, 0.23 * s * k))
    elif kind == "heart":
        for x in (0.29, 0.71):
            pygame.draw.circle(surf, colour, at(x, 0.36), 0.235 * s * k)
        pygame.draw.polygon(
            surf, colour, [at(0.075, 0.45), at(0.5, 0.3), at(0.925, 0.45), at(0.5, 0.95)]
        )
    elif kind == "dot":
        pygame.draw.circle(surf, colour, (c, c), 0.46 * s * k)
    else:  # confetti
        rect = pygame.Rect(0, 0, 0.8 * s * k, 0.5 * s * k)
        rect.center = (int(c), int(c))
        pygame.draw.rect(surf, colour, rect, border_radius=int(0.1 * s * k))


def shape_master(kind: str, colour: tuple[int, int, int]) -> pygame.Surface:
    surf = pygame.Surface((MASTER, MASTER), pygame.SRCALPHA)
    if kind == "glow":
        for i in range(12, 0, -1):
            pygame.draw.circle(surf, (*colour, 9), (MASTER // 2, MASTER // 2), MASTER * i // 24)
        return surf
    draw_shape(surf, kind, OUTLINE, 1.0)
    draw_shape(surf, kind, colour, 0.84)
    light = tuple(min(255, c + 110) for c in colour)
    draw_shape(surf, kind, light, 0.42)
    return surf


def bubble_master(colour: tuple[int, int, int]) -> pygame.Surface:
    size = 256
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    centre = (size // 2, size // 2)
    pygame.draw.circle(surf, (*colour, 70), centre, size // 2 - 2)
    pygame.draw.circle(surf, (*colour, 235), centre, size // 2 - 2, 9)
    pygame.draw.circle(surf, (255, 255, 255, 235), centre, size // 2 - 9, 3)
    pygame.draw.ellipse(surf, (255, 255, 255, 215), pygame.Rect(58, 46, 62, 36))
    pygame.draw.circle(surf, (255, 255, 255, 130), (178, 186), 12)
    return surf


def rainbow_master(kind: str, colour: int) -> pygame.Surface:
    """The default master: a bubble or a shape in one RAINBOW colour."""
    rgb = RAINBOW[colour]
    return bubble_master(rgb) if kind == "bubble" else shape_master(kind, rgb)


class SpriteCache:
    """Sprites by (kind, colour, size), each scaled down from one master per kind and colour.

    Sizes are rounded to 4 pixels so a shape that grows or fades reuses a handful of
    sprites, and the cache empties itself rather than grow past `limit`.
    """

    def __init__(
        self,
        master: Callable[[str, int], pygame.Surface] = rainbow_master,
        limit: int = SPRITE_CACHE_MAX,
    ) -> None:
        self._master = master
        self._limit = limit
        self._masters: dict[tuple[str, int], pygame.Surface] = {}
        self._sprites: dict[tuple[str, int, int], pygame.Surface] = {}

    def __len__(self) -> int:
        return len(self._sprites)

    def get(self, kind: str, colour: int, size: float) -> pygame.Surface:
        px = max(8, int(size) // 4 * 4)
        key = (kind, colour, px)
        sprite = self._sprites.get(key)
        if sprite is None:
            master = self._masters.get((kind, colour))
            if master is None:
                master = self._master(kind, colour)
                self._masters[(kind, colour)] = master
            sprite = pygame.transform.smoothscale(master, (px, px))
            if pygame.display.get_surface() is not None:
                sprite = sprite.convert_alpha()  # the screen's format, so drawing it is fast
            if len(self._sprites) >= self._limit:
                self._sprites.clear()
            self._sprites[key] = sprite
        return sprite
