"""Driving maps: one config file plus one art folder each.

A map is `maps/<name>.toml` (every colour, scenery rule and obstacle of the look) and the art
folder `assets/driving/<art>/game/`. Code carries no map-specific values.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pygame

from arcade.art import placeholder
from arcade.sound import NAMES as SOUND_NAMES

MAPS_DIR = Path(__file__).resolve().parent / "maps"
COLOUR_NAMES = (
    "road", "road_alt", "lane", "kerb", "kerb_alt", "grass", "grass_alt", "wall", "wall_alt",
)  # fmt: skip
SIDES = ("grass", "sea")
MIN_OFFSET = 1.05  # scenery centres must sit beyond the kerb
KERB = 0.08  # kerb width in road half-widths
WALL = 0.35  # sea wall width in road half-widths
SEA_WALL_EDGE = 1 + KERB + WALL  # on a sea side, scenery stands on the wall, never in the water
CAR_SIZE = (512, 488)
SPRITE_SIZE = (360, 480)
BACKDROP_SIZE = (1344, 576)

Colour = tuple[int, int, int]


@dataclass(frozen=True)
class SceneryRule:
    image: str
    side: str  # "left" or "right"
    every: int  # segments between copies
    start: int
    offset: float  # centre x in road half-widths
    height: float  # world units


@dataclass(frozen=True)
class ObstacleSpec:
    image: str
    height: float  # world units


@dataclass(frozen=True)
class MapConfig:
    name: str
    art: str
    car: str
    backdrop: str
    backdrop_horizon: float
    horn: str  # the sound a press makes: "honk" for a car, "jingle" for a sleigh
    colours: MappingProxyType[str, Colour]
    left: str
    right: str
    scenery: tuple[SceneryRule, ...]
    obstacles: tuple[ObstacleSpec, ...]


def _colour(name: str, value: Any) -> Colour:
    ok = isinstance(value, list) and len(value) == 3
    if not ok or not all(isinstance(v, int) and 0 <= v <= 255 for v in value):
        raise ValueError(f"colour {name!r} must be 3 ints 0..255, got {value!r}")
    return value[0], value[1], value[2]


def _positive(what: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise ValueError(f"{what} must be a positive number, got {value!r}")
    return float(value)


def _scenery(raw: dict[str, Any]) -> SceneryRule:
    side, every, offset = raw["side"], raw["every"], raw["offset"]
    if side not in ("left", "right"):
        raise ValueError(f"scenery side must be left or right, got {side!r}")
    if not isinstance(every, int) or every < 1:
        raise ValueError(f"scenery 'every' must be an int >= 1, got {every!r}")
    if not isinstance(offset, int | float) or offset <= MIN_OFFSET:
        raise ValueError(f"scenery offset must be > {MIN_OFFSET} (off the road), got {offset!r}")
    return SceneryRule(
        raw["image"], side, every, int(raw["start"]), float(offset),
        _positive("scenery height", raw["height"]),
    )  # fmt: skip


def load_map_file(path: Path) -> MapConfig:
    """Parse and validate a map config; every problem is a ValueError naming it."""
    try:
        raw = tomllib.loads(Path(path).read_text())
        colours = {name: _colour(name, raw["colours"][name]) for name in COLOUR_NAMES}
        left, right = raw["sides"]["left"], raw["sides"]["right"]
        for side in (left, right):
            if side not in SIDES:
                raise ValueError(f"side must be one of {SIDES}, got {side!r}")
        horizon = raw["backdrop_horizon"]
        if not isinstance(horizon, int | float) or not 0 < horizon < 1:
            raise ValueError(f"backdrop_horizon must be between 0 and 1, got {horizon!r}")
        horn = raw.get("horn", "honk")
        if horn not in SOUND_NAMES:
            raise ValueError(f"horn must be one of the arcade's sounds, got {horn!r}")
        obstacles = tuple(
            ObstacleSpec(o["image"], _positive("obstacle height", o["height"]))
            for o in raw["obstacles"]
        )
        if not obstacles:
            raise ValueError("a map needs at least one obstacle")
        scenery = tuple(_scenery(s) for s in raw.get("scenery", []))
        sides = {"left": left, "right": right}
        for rule in scenery:
            if sides[rule.side] == "sea" and rule.offset > SEA_WALL_EDGE:
                raise ValueError(
                    f"{rule.image} would stand in the sea: offset {rule.offset} on a sea side "
                    f"must be at most {SEA_WALL_EDGE:.2f} (the sea wall)"
                )
        return MapConfig(
            name=str(raw["name"]),
            art=str(raw["art"]),
            car=str(raw["car"]),
            backdrop=str(raw["backdrop"]),
            backdrop_horizon=float(horizon),
            horn=horn,
            colours=MappingProxyType(colours),
            left=left,
            right=right,
            scenery=scenery,
            obstacles=obstacles,
        )
    except (KeyError, TypeError, OSError) as err:
        raise ValueError(f"bad map file {path}: {type(err).__name__} {err}") from err


def load_map(name: str) -> MapConfig:
    path = MAPS_DIR / f"{name}.toml"
    if not path.is_file():
        raise ValueError(f"no map called {name!r}")
    return load_map_file(path)


def _finish(surface: pygame.Surface, transparent: bool) -> pygame.Surface:
    if pygame.display.get_surface() is None:
        return surface
    return surface.convert_alpha() if transparent else surface.convert()


def load_sprites(cfg: MapConfig, assets_dir: Path) -> tuple[dict[str, pygame.Surface], set[str]]:
    """Every image the map names, and the names that had to be placeholders."""
    wanted: dict[str, tuple[tuple[int, int], bool]] = {
        cfg.car: (CAR_SIZE, True),
        cfg.backdrop: (BACKDROP_SIZE, False),
    }
    for rule in cfg.scenery:
        wanted[rule.image] = (SPRITE_SIZE, True)
    for spec in cfg.obstacles:
        wanted[spec.image] = (SPRITE_SIZE, True)
    game = Path(assets_dir) / "driving" / cfg.art / "game"
    sprites: dict[str, pygame.Surface] = {}
    placeholders: set[str] = set()
    for name, (size, transparent) in wanted.items():
        try:
            surf = pygame.image.load(str(game / f"{name}.png"))
            if not transparent:
                surf.set_colorkey(None)
        except (pygame.error, OSError, ValueError):
            placeholders.add(name)
            surf = placeholder(name, size, transparent)
        sprites[name] = _finish(surf, transparent)
    return sprites, placeholders
