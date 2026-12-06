"""Small animation toolkit: easing, squash and stretch, soft shadows, glows and screen shake.

Everything here is pure or cached, so a game can call it every frame. Surfaces are built at low
resolution and smoothscaled up, which is both the blur and the reason they are cheap on the Pi.
"""

from __future__ import annotations

import math
import random
from collections import OrderedDict

import pygame

# --- easing: each maps 0..1 to 0..1 and clamps its input ---


def _clamp01(t: float) -> float:
    return 0.0 if t < 0.0 else 1.0 if t > 1.0 else t


def ease_out_cubic(t: float) -> float:
    """Fast start, gentle landing."""
    u = 1.0 - _clamp01(t)
    return 1.0 - u * u * u


def ease_in_out(t: float) -> float:
    """Smoothstep: gentle at both ends."""
    t = _clamp01(t)
    return t * t * (3.0 - 2.0 * t)


def ease_out_back(t: float) -> float:
    """Overshoots 1 a little, then settles."""
    u = _clamp01(t) - 1.0
    c1 = 1.70158
    return 1.0 + (c1 + 1.0) * u * u * u + c1 * u * u


def ease_out_elastic(t: float) -> float:
    """Springs past 1 and wobbles in."""
    t = _clamp01(t)
    if t in (0.0, 1.0):
        return t
    return 2.0 ** (-10.0 * t) * math.sin((10.0 * t - 0.75) * (2.0 * math.pi / 3.0)) + 1.0


# --- squash and stretch ---


def squash(t: float, amount: float) -> tuple[float, float]:
    """(x scale, y scale) for a squash (t > 0: wider, shorter) or a stretch (t < 0: taller).

    The two scales multiply to 1, so the thing keeps its area and looks squishy, not resized.
    t is usually in -1..1 and amount is the biggest change, e.g. 0.25 for 25 percent wider.
    """
    x = 1.0 + amount * t
    return x, 1.0 / x


def bounce(timer: float) -> float:
    """Turn a "just pressed" timer (1 at the press, 0 when done) into a t for squash.

    Starts fully squashed, springs past into a stretch, and rings down to exactly 0.
    """
    p = 1.0 - _clamp01(timer)
    return (1.0 - p) ** 2 * math.cos(p * 3.0 * math.pi)


# --- cached soft surfaces ---

SHADOW_STEP = 16  # sizes round up to this, so many sizes share a surface
SHADOW_SCALE = 4  # the shadow is drawn this many times smaller, then smoothscaled up
SHADOW_MARGIN = 3  # low-res pixels of fade around the ellipse
GLOW_STEP = 4
GLOW_SCALE = 4
CACHE_MAX = 48

_shadows: OrderedDict[tuple[int, int], pygame.Surface] = OrderedDict()
_glows: OrderedDict[tuple[tuple[int, int, int], int], pygame.Surface] = OrderedDict()


def _round_up(value: float, step: int) -> int:
    return max(step, math.ceil(value / step) * step)


def _remember(cache: OrderedDict, key, build) -> pygame.Surface:
    if key in cache:
        cache.move_to_end(key)
    else:
        surf = build()
        if pygame.display.get_surface() is not None:
            # The screen's own format: glows and shadows are blitted every frame, and a
            # surface in another format is converted pixel by pixel on every blit.
            surf = surf.convert_alpha()
        cache[key] = surf
        while len(cache) > CACHE_MAX:
            cache.popitem(last=False)
    return cache[key]


Spot = tuple[int, int]  # where a picture's top left goes, from the point it is centred on


def trimmed(surface: pygame.Surface) -> tuple[pygame.Surface, Spot]:
    """The picture cut down to its visible pixels, and the spot its top left now goes.

    Turned and tinted sprites carry clear corners and margins, and the Pi pays about 12 ns for
    each pixel of an alpha blit, clear or not. Blitting the trimmed picture with its top left
    at the spot from a point draws the same pixels as blitting the whole one centred there.
    """
    w, h = surface.get_size()
    seen = surface.get_bounding_rect()
    if not (seen.width and seen.height):
        seen = surface.get_rect()  # nothing shows: keep it whole rather than make it empty
    elif seen.size != (w, h):
        surface = surface.subsurface(seen).copy()
    return surface, (seen.x - w // 2, seen.y - h // 2)


def pieces(surface: pygame.Surface, tile: int) -> list[tuple[pygame.Surface, Spot]]:
    """The surface cut into tiles, each trimmed to its visible pixels, the empty ones dropped.

    Blitting every piece at its offset from the surface's top left gives exactly the same
    picture as blitting the surface, without paying for the clear pixels of a mostly
    see-through sprite: the Pi spends about 12 ns on each pixel of an alpha blit.
    """
    out = []
    fast = pygame.display.get_surface() is not None
    w, h = surface.get_size()
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            part = surface.subsurface((x, y, min(tile, w - x), min(tile, h - y)))
            seen = part.get_bounding_rect()
            if seen.width and seen.height:
                piece = part.subsurface(seen).copy()
                out.append((piece.convert_alpha() if fast else piece, (x + seen.x, y + seen.y)))
    return out


def soft_shadow(width: float, height: float) -> pygame.Surface:
    """A blurred dark ellipse about width x height, with alpha, plus a soft margin all round.

    The surface is larger than asked by SHADOW_MARGIN * SHADOW_SCALE on each side, so blit it
    centred on the thing it sits under. Do not draw on it; it is shared.
    """
    w = _round_up(width, SHADOW_STEP)
    h = _round_up(height, SHADOW_STEP)

    def build() -> pygame.Surface:
        lw, lh = w // SHADOW_SCALE, h // SHADOW_SCALE
        m = SHADOW_MARGIN
        small = pygame.Surface((lw + 2 * m, lh + 2 * m), pygame.SRCALPHA)
        # Concentric ellipses, faint outside to dark inside; the upscale smooths the steps.
        for i in range(m + 1):
            rect = pygame.Rect(i, i, lw + 2 * (m - i), lh + 2 * (m - i))
            pygame.draw.ellipse(small, (20, 15, 40, 120 * (i + 1) // (m + 1)), rect)
        size = (small.get_width() * SHADOW_SCALE, small.get_height() * SHADOW_SCALE)
        return pygame.transform.smoothscale(small, size)

    return _remember(_shadows, (w, h), build)


def glow(colour: tuple[int, int, int], radius: float) -> pygame.Surface:
    """A soft radial glow of the colour, bright in the middle and clear at the edge.

    The surface is 2 * radius square (radius rounded up to a multiple of GLOW_STEP). Do not
    draw on it; it is shared.
    """
    r = _round_up(radius, GLOW_STEP)
    key = ((colour[0], colour[1], colour[2]), r)

    def build() -> pygame.Surface:
        lr = r // GLOW_SCALE
        small = pygame.Surface((2 * lr, 2 * lr), pygame.SRCALPHA)
        for ring in range(lr, 0, -1):  # big and faint first, small and bright last
            alpha = int(255 * (1 - (ring - 1) / lr) ** 2)
            pygame.draw.circle(small, (*key[0], alpha), (lr, lr), ring)
        return pygame.transform.smoothscale(small, (2 * r, 2 * r))

    return _remember(_glows, key, build)


# --- screen shake ---


class Shake:
    """A small decaying jitter. kick() it on a bump; add offset() to where you draw."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._strength = 0.0
        self._seconds = 0.0
        self._left = 0.0
        self._offset = (0, 0)

    def kick(self, strength: float, seconds: float) -> None:
        # A second kick never weakens a shake already under way.
        current = self._strength * self._left / self._seconds if self._left > 0 else 0.0
        self._strength = max(strength, current)
        self._seconds = self._left = max(seconds, 1e-6)

    def update(self, dt: float) -> None:
        if self._left <= 0:
            return
        self._left -= dt
        if self._left <= 0:
            self._left = 0.0
            self._offset = (0, 0)
            return
        a = self._strength * self._left / self._seconds
        self._offset = (round(self._rng.uniform(-a, a)), round(self._rng.uniform(-a, a)))

    def offset(self) -> tuple[int, int]:
        return self._offset
