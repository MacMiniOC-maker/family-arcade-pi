"""Pseudo-3D road maths and the endless track. No drawing happens here.

The classic segment road (Lou's pseudo 3d, Jake Gordon's javascript-racer), flat with no hills.
World units: z runs along the road, x across it, y up. The camera sits CAMERA_HEIGHT above the
road at (cam_x, cam_z) looking down +z.
"""

from __future__ import annotations

import itertools
import math
import random
from collections import deque
from typing import NamedTuple

from arcade.scene import HEIGHT, WIDTH

SEGMENT = 200.0  # world units per segment
ROAD_HALF = 1100.0  # road half-width in world units
LANES = (-2 / 3, 0.0, 2 / 3)  # lane centres in road half-widths
CAMERA_HEIGHT = 1000.0
CAMERA_DEPTH = 0.84  # 1 / tan(FOV / 2), a field of view of about 100 degrees
DRAW_SEGMENTS = 120
HORIZON_Y = 250  # screen y of the horizon
STRIPE = 3  # segments per alternating colour group
PLAYER_Z = CAMERA_DEPTH * CAMERA_HEIGHT  # distance ahead of the camera that lands on the bottom row

STRAIGHT_MIN, STRAIGHT_MAX = 20, 50
EASE_MIN, EASE_MAX = 10, 30
CURVE_MIN, CURVE_MAX = 1.5, 3.5


class Segment(NamedTuple):
    index: int
    curve: float  # screen-space bend: 0 straight, positive bends right


class Strip(NamedTuple):
    """One road segment on screen. y grows downward; near is the edge closer to the camera."""

    y_near: float
    y_far: float
    x_near: float  # screen x of the road centre
    x_far: float
    w_near: float  # road half-width on screen
    w_far: float
    index: int
    shift_near: float  # world-unit sideways bend at each edge, for placing sprites
    shift_far: float


def project(
    x: float, z: float, cam_x: float, cam_z: float, shift: float = 0.0
) -> tuple[float, float, float, float] | None:
    """Screen (x, y, road half-width, scale) of the road point (x, z), or None behind the camera."""
    dist = z - cam_z
    if dist <= 0:
        return None
    scale = CAMERA_DEPTH / dist
    sx = WIDTH / 2 + scale * (x - cam_x + shift) * WIDTH / 2
    sy = HORIZON_Y + scale * CAMERA_HEIGHT * (HEIGHT - HORIZON_Y)
    sw = scale * ROAD_HALF * WIDTH / 2
    return sx, sy, sw, scale


class Track:
    """An endless road of straights and gentle curves, made lazily from one rng."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._curves: deque[float] = deque()
        self._first = 0  # index of _curves[0]
        self._straight_next = True
        # Above 1 the road bends harder and straights are shorter. It changes the road made
        # from now on; segments already made keep their bends.
        self.curviness = 1.0

    def _section(self) -> list[float]:
        rng = self._rng
        if self._straight_next:
            self._straight_next = False
            n = rng.randint(STRAIGHT_MIN, STRAIGHT_MAX)
            return [0.0] * max(STRAIGHT_MIN // 2, round(n / self.curviness))
        self._straight_next = True
        peak = rng.uniform(CURVE_MIN, CURVE_MAX) * rng.choice((-1, 1)) * self.curviness
        n_in, n_hold, n_out = (rng.randint(EASE_MIN, EASE_MAX) for _ in range(3))
        return (
            [peak * (k + 1) / n_in for k in range(n_in)]
            + [peak] * n_hold
            + [peak * (n_out - k - 1) / n_out for k in range(n_out)]
        )

    def segment(self, i: int) -> Segment:
        if i < self._first:
            raise IndexError(f"segment {i} was dropped")
        while i >= self._first + len(self._curves):
            self._curves.extend(self._section())
        return Segment(i, self._curves[i - self._first])

    def curves(self, first: int, count: int) -> list[float]:
        """The curves of `count` segments from `first`, without a Segment for each."""
        self.segment(first + count - 1)
        start = first - self._first
        if start < 0:
            raise IndexError(f"segment {first} was dropped")
        return list(itertools.islice(self._curves, start, start + count))

    def drop_before(self, i: int) -> None:
        while self._curves and self._first < i:
            self._curves.popleft()
            self._first += 1

    def stored(self) -> int:
        return len(self._curves)


def walk(track: Track, cam_z: float, cam_x: float) -> list[Strip]:
    """Screen strips for DRAW_SEGMENTS segments from the camera outward, nearest first.

    Each segment bends by its curve: the sideways shift starts at the base segment with a
    slope that undoes the part of the bend already behind the camera, then the slope grows by
    each segment's curve. Strips fully hidden behind nearer ones are skipped.
    """
    base = int(cam_z // SEGMENT)
    frac = (cam_z - base * SEGMENT) / SEGMENT
    curves = track.curves(base, DRAW_SEGMENTS)
    shift = 0.0
    slope = -curves[0] * frac
    lowest = float(HEIGHT)  # the highest on-screen row drawn so far (smallest y)
    out: list[Strip] = []
    # This runs for every segment of every frame, so project() is written out inline (with the
    # same sums in the same order, so the numbers are identical) and the near edge of a strip
    # hidden behind nearer ones is never worked out.
    half_w = WIDTH / 2
    rows = HEIGHT - HORIZON_Y
    for n in range(DRAW_SEGMENTS):
        i = base + n
        z_near = i * SEGMENT
        z_far = z_near + SEGMENT
        shift_far = shift + slope
        if z_far - cam_z > PLAYER_Z:
            far_scale = CAMERA_DEPTH / (z_far - cam_z)
            far_y = HORIZON_Y + far_scale * CAMERA_HEIGHT * rows
            if far_y < lowest:
                lowest = far_y
                # the part of the segment nearer than the screen
                clip = max(0.0, (cam_z + PLAYER_Z - z_near) / SEGMENT)
                z_clip = z_near + clip * SEGMENT
                s_clip = shift + (shift_far - shift) * clip
                scale = CAMERA_DEPTH / (z_clip - cam_z)
                out.append(
                    Strip(
                        HORIZON_Y + scale * CAMERA_HEIGHT * rows,
                        far_y,
                        half_w + scale * (0.0 - cam_x + s_clip) * WIDTH / 2,
                        half_w + far_scale * (0.0 - cam_x + shift_far) * WIDTH / 2,
                        scale * ROAD_HALF * WIDTH / 2,
                        far_scale * ROAD_HALF * WIDTH / 2,
                        i,
                        s_clip,
                        shift_far,
                    )
                )
        shift = shift_far
        slope += curves[n]
    return out


def sprite_point(
    strips: dict[int, Strip], x: float, z: float, cam_x: float, cam_z: float
) -> tuple[float, float, float] | None:
    """Screen (x, y, scale) of a world point on the road, or None when it is not drawn."""
    i = math.floor(z / SEGMENT)
    strip = strips.get(i)
    if strip is None:
        return None
    f = z / SEGMENT - i
    shift = strip.shift_near + (strip.shift_far - strip.shift_near) * f
    p = project(x, z, cam_x, cam_z, shift)
    if p is None or z - cam_z < PLAYER_Z:
        return None
    return p[0], p[1], p[3]
