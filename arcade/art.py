"""Art loading: assets/<name>.png when present, else a bright placeholder shape."""

from __future__ import annotations

import colorsys
import zlib
from collections import OrderedDict
from pathlib import Path

import pygame

MANIFEST: dict[str, tuple[int, int, bool]] = {
    "menu_background": (1280, 720, False),
    "tile_monster": (256, 256, True),
    "tile_fireworks": (256, 256, True),
    "tile_driving": (256, 256, True),
    "tile_mirror": (256, 256, True),
    "monster_background": (1280, 720, False),
    "monster_closed": (420, 420, True),
    "monster_open": (420, 420, True),
    "food_apple": (128, 128, True),
    "food_banana": (128, 128, True),
    "food_cookie": (128, 128, True),
    "food_carrot": (128, 128, True),
    "fireworks_background": (1280, 720, False),
    "goodnight_friend": (360, 360, True),
    "tile_balloons": (256, 256, True),
    "tile_snowglobe": (256, 256, True),
    "tile_hats": (256, 256, True),
    "tile_painter": (256, 256, True),
    "balloon": (240, 360, True),  # near white, so games can tint it any colour
    # Hats sit on a head: each picture's bottom edge is where the hat meets the hair.
    "hat_crown": (384, 384, True),
    "hat_bunny": (384, 384, True),
    "hat_party": (384, 384, True),
    "hat_wizard": (384, 384, True),
    "hat_pirate": (384, 384, True),
    "hat_dino": (384, 384, True),
    "hat_cat": (384, 384, True),
    "hat_flowers": (384, 384, True),
    "hat_chef": (384, 384, True),
    # Friends who wear the hats when no face is on camera.
    "face_bear": (360, 360, True),
    "face_elephant": (360, 360, True),
    "face_duck": (360, 360, True),
    "hat_santa": (384, 384, True),
    "hat_antlers": (384, 384, True),
    "hat_elf": (384, 384, True),
    "tree": (440, 660, True),
    "tree_star": (160, 160, True),
    "tile_tree": (256, 256, True),
    "tile_fruit": (256, 256, True),
    "tile_sleigh": (256, 256, True),
    "space_ship": (420, 420, True),
    "asteroid_grey": (200, 200, True),
    "asteroid_brown": (200, 200, True),
    "asteroid_gold": (200, 200, True),
    "planet_ring": (320, 320, True),
    "planet_candy": (320, 320, True),
    "planet_moon": (320, 320, True),
    "space_alien": (220, 220, True),
    "space_gem": (96, 96, True),
    "tile_space": (256, 256, True),
    "rival_truck": (360, 360, True),
    "rival_pink": (360, 360, True),
    "rival_van": (360, 360, True),
    "kart_box": (200, 200, True),
    "kart_arch": (1100, 420, True),
    "space_background": (1280, 720, False),
    "mirror_background": (1280, 720, False),
    "balloons_background": (1280, 720, False),
    "hats_background": (1280, 720, False),
    "ornament_bauble": (128, 128, True),
    "ornament_cane": (128, 128, True),
    "ornament_gingerbread": (128, 128, True),
    "ornament_bell": (128, 128, True),
    "ornament_present": (128, 128, True),
    "fruit_watermelon": (256, 256, True),
    "fruit_orange": (256, 256, True),
    "fruit_strawberry": (256, 256, True),
    "fruit_pineapple": (256, 256, True),
    "fruit_kiwi": (256, 256, True),
    "fruit_peach": (256, 256, True),
    "fruit_apple": (256, 256, True),
    "fruit_banana": (256, 256, True),
    "tree_background": (1280, 720, False),
    "fruit_background": (1280, 720, False),
}

TINT_CACHE_MAX = 64
OUTLINE = (50, 40, 70)
FACE_PREFIXES = ("monster_", "car_")
# Placeholders whose look matters to the game: a night sky must be dark for fireworks to show.
PLACEHOLDER_COLOURS = {"fireworks_background": (30, 36, 84)}


def _base_colour(name: str) -> tuple[int, int, int]:
    if name in PLACEHOLDER_COLOURS:
        return PLACEHOLDER_COLOURS[name]
    hue = (zlib.crc32(name.encode()) % 360) / 360
    r, g, b = colorsys.hsv_to_rgb(hue, 0.55, 0.95)
    return int(r * 255), int(g * 255), int(b * 255)


def _gradient(size: tuple[int, int], colour: tuple[int, int, int]) -> pygame.Surface:
    w, h = size
    surf = pygame.Surface(size)
    for y in range(h):
        k = 0.65 + 0.35 * (1 - y / max(1, h - 1))
        pygame.draw.line(surf, tuple(int(c * k) for c in colour), (0, y), (w, y))
    return surf


def _shape(name: str, size: tuple[int, int], colour: tuple[int, int, int]) -> pygame.Surface:
    w, h = size
    surf = pygame.Surface(size, pygame.SRCALPHA)
    body = pygame.Rect(w // 16, h // 16, w - w // 8, h - h // 8)
    radius = min(w, h) // 4
    pygame.draw.rect(surf, colour, body, border_radius=radius)
    pygame.draw.rect(surf, OUTLINE, body, width=max(3, min(w, h) // 40), border_radius=radius)
    cx, cy, unit = w // 2, h // 2, min(w, h)
    if name.startswith("car_"):
        for wy in (cy - unit // 3, cy + unit // 12):
            win = pygame.Rect(0, 0, w // 2, unit // 4)
            win.center = (cx, wy)
            pygame.draw.rect(surf, (200, 235, 255), win, border_radius=8)
            pygame.draw.rect(surf, OUTLINE, win, width=3, border_radius=8)
    elif name.startswith(FACE_PREFIXES) or name == "goodnight_friend":
        eye = max(4, unit // 18)
        for ex in (cx - unit // 6, cx + unit // 6):
            pygame.draw.circle(surf, OUTLINE, (ex, cy - unit // 8), eye)
        smile = pygame.Rect(0, 0, unit // 3, unit // 5)
        smile.center = (cx, cy + unit // 12)
        pygame.draw.arc(surf, OUTLINE, smile, 3.5, 5.9, max(3, unit // 40))
    return surf


def placeholder(name: str, size: tuple[int, int], transparent: bool) -> pygame.Surface:
    """A bright stand-in for art that is missing: a face or car shape, or a gradient."""
    colour = _base_colour(name)
    if transparent:
        return _shape(name, size, colour)
    return _gradient(size, colour)


def _to_32bit(surface: pygame.Surface) -> pygame.Surface:
    out = pygame.Surface(surface.get_size(), pygame.SRCALPHA, 32)
    out.blit(surface, (0, 0))
    return out


def _finish(surface: pygame.Surface, transparent: bool) -> pygame.Surface:
    if not transparent:
        # Backgrounds must cover every pixel: scenes never clear the screen. Drop any colour
        # key (a palette PNG's transparent index) and alpha by flattening onto black.
        surface.set_colorkey(None)
        flat = pygame.Surface(surface.get_size())
        flat.blit(surface, (0, 0))
        surface = flat
    if pygame.display.get_surface() is None:
        return surface
    return surface.convert_alpha() if transparent else surface.convert()


class Art:
    def __init__(self, assets_dir: Path) -> None:
        self.assets_dir = Path(assets_dir)
        self._cache: dict[str, pygame.Surface] = {}
        self._placeholders: set[str] = set()
        self._tints: OrderedDict[tuple[str, tuple[int, int, int]], pygame.Surface] = OrderedDict()

    def get(self, name: str) -> pygame.Surface:
        if name not in MANIFEST:
            raise KeyError(name)
        if name not in self._cache:
            self._cache[name] = self._load(name)
        return self._cache[name]

    def is_placeholder(self, name: str) -> bool:
        self.get(name)
        return name in self._placeholders

    def tinted(self, name: str, color: tuple[int, int, int]) -> pygame.Surface:
        key = (name, tuple(color))
        if key in self._tints:
            return self._tints[key]
        surf = self.get(name).copy()
        surf.fill((*color, 255), special_flags=pygame.BLEND_RGBA_MULT)
        self._tints[key] = surf
        while len(self._tints) > TINT_CACHE_MAX:
            self._tints.popitem(last=False)
        return surf

    def _load(self, name: str) -> pygame.Surface:
        w, h, transparent = MANIFEST[name]
        try:
            surf = pygame.image.load(str(self.assets_dir / f"{name}.png"))
            if surf.get_size() != (w, h):
                surf = pygame.transform.smoothscale(_to_32bit(surf), (w, h))
        except (pygame.error, OSError, ValueError):
            self._placeholders.add(name)
            surf = placeholder(name, (w, h), transparent)
        return _finish(surf, transparent)
