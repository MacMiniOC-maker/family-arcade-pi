"""The kart-style things along a Driving road, and the small drawings they need.

Stars to collect in rows and arcs, boost strips painted on a lane, friendly rival cars, surprise
boxes and the finish arch. The scene owns them and moves them; this module holds their data,
the patterns stars are laid out in, the road's moods after each arch, and code-drawn pictures
(the spinning star, the star meter, speed lines). Nothing here keeps score: the meter is
shapes only, and nothing can be lost.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from arcade.fx import ease_out_back
from arcade.games.driving.track import LANES
from arcade.sprites import OUTLINE, RAINBOW

# The notes of a run of stars, low to high. "pop" starts lowest; each star in a run climbs
# one note, the top note repeats, and a short pause starts the tune again from the bottom.
STAR_NOTES = ("pop", "chime", "sparkle", "twinkle")

STAR_EVERY = 3  # segments between stars in a row: a fifth of a second at cruising speed
HIGH_LIFT = 300.0  # world units: a star this high above the others needs a hop
METER_STARS = 5
STARS_PER_SLOT = 5  # stars collected to fill one meter star: a Super Star every 25
METER_FULL = METER_STARS * STARS_PER_SLOT

TREATS = ("turbo", "giant", "magnet", "storm")
RIVALS = ("rival_truck", "rival_pink", "rival_van")

SPIN_FRAMES = 8  # a collectible star turns through these many pictures
SPINS = tuple(f"spin{i}" for i in range(SPIN_FRAMES))  # their names in a SpriteCache
GOLD = (255, 214, 64)
GOLD_LIGHT = (255, 246, 180)
METER_EMPTY = (255, 250, 236)

Spot = tuple[float, float, float]  # where a thing was last drawn: screen x, y and size


@dataclass
class Star:
    x: float  # road half-widths
    z: float
    lift: float = 0.0  # world units above the usual star height; a high one needs a hop
    screen: Spot | None = None


@dataclass
class Boost:
    """Chevrons painted across one lane: driving over them gives a turbo."""

    x: float
    z: float  # where the strip starts; it runs BOOST_SEGMENTS further


@dataclass
class Rival:
    name: str
    x: float
    z: float
    speed: float  # world units per second, a little slower than the player
    target: float  # the lane it is drifting to
    phase: float
    age: float = 0.0  # seconds on the road, for its pop-in
    wobble: float = 0.0  # seconds of a bump's wobble left
    kick: float = 0.0  # extra speed from a bump, so it scoots ahead
    change: float = 4.0  # seconds until it thinks about changing lane
    screen: Spot | None = None


@dataclass
class Box:
    x: float
    z: float
    phase: float
    screen: Spot | None = None


@dataclass
class Flight:
    """A star flying across the screen: to the meter after a pickup, or to the car by magnet."""

    x0: float
    y0: float
    x1: float
    y1: float
    life: float
    size: float
    collects: bool  # a magnet star counts as collected when it reaches the car
    age: float = 0.0


@dataclass(frozen=True)
class Mix:
    """How a stretch of road feels. Each finish arch changes to another mix."""

    name: str
    curviness: float  # scales how often and how hard the road bends
    star_gap: tuple[int, int]  # segments between star patterns
    rival_every: tuple[float, float]  # seconds between new rivals
    box_gap: tuple[int, int]  # segments between surprise boxes
    boost_gap: tuple[int, int]  # segments between boost strips


MIXES: dict[str, Mix] = {
    "plain": Mix("plain", 1.0, (6, 14), (4.0, 7.0), (160, 260), (110, 190)),
    "curvy": Mix("curvy", 1.6, (6, 12), (4.0, 7.0), (160, 240), (90, 160)),
    "starry": Mix("starry", 1.0, (1, 4), (5.0, 8.0), (140, 220), (100, 170)),
    "busy": Mix("busy", 1.1, (6, 12), (1.5, 3.0), (90, 150), (80, 140)),
}


def formation(rng: random.Random) -> tuple[list[tuple[float, int, float]], bool]:
    """One pattern of stars, as (x, segments from the first star, lift), and whether an
    obstacle sits under its middle for a hop to clear.

    Rows sit in a lane, weaves sway across all three, switches step from one lane to the next,
    and hops and high rows float a little up, where a hop grabs them.
    """
    kind = rng.choices(("row", "weave", "switch", "hop", "high"), (3, 2, 2, 2, 1))[0]
    lane = rng.choice(LANES)
    if kind == "row":
        return [(lane, k * STAR_EVERY, 0.0) for k in range(5)], False
    if kind == "weave":
        start = rng.uniform(0, math.tau)
        width = LANES[2]
        return [(width * math.sin(start + k * 0.75), k * STAR_EVERY, 0.0) for k in range(7)], False
    if kind == "switch":
        other = rng.choice([x for x in LANES if abs(x - lane) < 0.7 and x != lane])
        xs = [lane, lane, lane + (other - lane) / 3, lane + 2 * (other - lane) / 3, other, other]
        return [(x, k * STAR_EVERY, 0.0) for k, x in enumerate(xs)], False
    if kind == "hop":
        lifts = (0.0, 0.55, 1.0, 0.55, 0.0)
        return [(lane, k * STAR_EVERY, f * HIGH_LIFT) for k, f in enumerate(lifts)], True
    return [(lane, k * STAR_EVERY, HIGH_LIFT) for k in range(4)], False


def star_points(
    cx: float, cy: float, outer: float, inner: float, angle: float = 0.0
) -> list[tuple[float, float]]:
    """A five-pointed star's corners, point up when angle is 0 (radians, clockwise)."""
    out = []
    for i in range(10):
        r = outer if i % 2 == 0 else inner
        a = -math.pi / 2 + angle + i * math.pi / 5
        out.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return out


def star_master(kind: str, _colour: int) -> pygame.Surface:
    """A collectible star turned `kind` steps of SPIN_FRAMES, on a soft warm glow.

    The glow is part of the same picture, so each star on the road is one small blit.
    """
    size = 192
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size / 2
    for ring in range(24, 0, -1):  # big and faint first
        alpha = int(70 * (1 - ring / 24) ** 1.5) + 4
        pygame.draw.circle(surf, (255, 230, 120, alpha), (c, c), size / 2 * ring / 24)
    flat = pygame.Surface((size, size), pygame.SRCALPHA)
    r = size * 0.34
    pygame.draw.polygon(flat, OUTLINE, star_points(c, c, r + 7, r * 0.48 + 5))
    pygame.draw.polygon(flat, GOLD, star_points(c, c, r, r * 0.48))
    pygame.draw.polygon(flat, GOLD_LIGHT, star_points(c - r * 0.1, c - r * 0.12, r * 0.4, r * 0.2))
    turn = int(kind[4:]) if kind.startswith("spin") else 0
    width = max(0.3, abs(math.cos(turn * math.pi / SPIN_FRAMES)))
    if width < 0.999:
        thin = pygame.transform.smoothscale(flat, (max(1, round(size * width)), size))
        flat = pygame.Surface((size, size), pygame.SRCALPHA)
        flat.blit(thin, thin.get_rect(center=(c, c)))
    surf.blit(flat, (0, 0))
    return surf


def draw_meter(
    surface: pygame.Surface,
    centres: list[tuple[int, int]],
    fills: list[float],
    sizes: list[float],
    angle: float,
    radius: float,
) -> None:
    """The star meter: five big outlines along the top, each filling from the middle.

    Drawn as plain polygons, which cost the Pi almost nothing next to alpha blits.
    """
    polygon = pygame.draw.polygon
    for (cx, cy), fill, k in zip(centres, fills, sizes, strict=True):
        r = radius * k
        polygon(surface, OUTLINE, star_points(cx, cy, r + 6, r * 0.5 + 5, angle))
        polygon(surface, METER_EMPTY, star_points(cx, cy, r, r * 0.5, angle))
        if fill <= 0:
            continue
        g = r * (0.35 + 0.65 * ease_out_back(fill)) if fill < 1 else r
        polygon(surface, GOLD, star_points(cx, cy, g, g * 0.5, angle))
        if fill >= 1:
            polygon(surface, GOLD_LIGHT, star_points(cx - r * 0.08, cy - r * 0.1, r * 0.42,
                                                     r * 0.2, angle))  # fmt: skip


def draw_speed_lines(
    surface: pygame.Surface, centre: tuple[float, float], time: float, strength: float
) -> None:
    """White streaks rushing out of the horizon, longer and faster the further out they are."""
    cx, cy = centre
    line = pygame.draw.line
    count = 18
    for i in range(count):
        a = (i * 2.399 + 0.3) % math.tau  # golden-angle spread, so no two lines bunch up
        p = (time * 1.6 + i * 0.37) % 1.0
        near = 60 + 900 * p * p
        far = near + (60 + 260 * p) * strength
        dx, dy = math.cos(a), math.sin(a) * 0.62  # flattened, like the road's perspective
        width = 2 + int(4 * p)
        line(surface, (255, 255, 255), (cx + dx * near, cy + dy * near),
             (cx + dx * far, cy + dy * far), width)  # fmt: skip


def rainbow(i: int) -> tuple[int, int, int]:
    return RAINBOW[i % len(RAINBOW)]
