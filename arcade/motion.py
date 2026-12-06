"""Movement in the camera picture: which grid cells changed, and where on screen they are."""

from __future__ import annotations

import math
from collections.abc import Collection

from arcade.camera import GRID_H, GRID_W
from arcade.scene import HEIGHT, WIDTH

CELL_W = WIDTH / GRID_W
CELL_H = HEIGHT / GRID_H

MOTION_THRESHOLD = 24  # brightness change (0..255) that counts as movement in a cell
LIGHTING_FRACTION = 0.6  # more of the picture changing at once is a light switch, not a child
POP_FRACTION = 0.25  # share of a circle that must be moving for a wave to count


def moving_cells(prev: bytes, cur: bytes) -> list[int]:
    """Grid cells whose brightness changed enough to be movement.

    A change across most of the picture is the lighting (or the camera adjusting), so it
    counts as no movement at all.
    """
    if len(prev) != len(cur):
        return []
    cells = [
        i for i, (a, b) in enumerate(zip(prev, cur, strict=True)) if abs(a - b) >= MOTION_THRESHOLD
    ]
    if len(cells) > LIGHTING_FRACTION * len(cur):
        return []
    return cells


def waved_through(
    x: float, y: float, r: float, moving: Collection[int], fraction: float = POP_FRACTION
) -> bool:
    """True when enough of the screen circle at (x, y) with radius r is moving.

    A cell counts as inside when its centre is. At least two cells must move, so one
    flickering cell never counts as a wave.
    """
    hits = total = 0
    top, bottom = int((y - r) // CELL_H), int((y + r) // CELL_H)
    left, right = int((x - r) // CELL_W), int((x + r) // CELL_W)
    rows = range(max(0, top), min(GRID_H, bottom + 1))
    cols = range(max(0, left), min(GRID_W, right + 1))
    for gy in rows:
        cy = (gy + 0.5) * CELL_H
        for gx in cols:
            if math.hypot((gx + 0.5) * CELL_W - x, cy - y) <= r:
                total += 1
                hits += gy * GRID_W + gx in moving
    return hits >= 2 and hits >= total * fraction


def motion_centre(cells: Collection[int]) -> tuple[float, float] | None:
    """The screen point at the middle of the moving cells; None when nothing moves."""
    if not cells:
        return None
    sx = sum(i % GRID_W for i in cells)
    sy = sum(i // GRID_W for i in cells)
    n = len(cells)
    return ((sx / n + 0.5) * CELL_W, (sy / n + 0.5) * CELL_H)
