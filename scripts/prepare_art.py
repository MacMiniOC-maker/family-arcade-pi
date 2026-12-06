"""Make game-ready copies of a driving map's art: assets/driving/<map>/game/<name>.png.

Run: uv run python -m scripts.prepare_art assets/driving/seaside

Transparent sprites lose the faint glow that background removal left around them (alpha
below HALO_ALPHA becomes clear, near-opaque becomes opaque), are trimmed to the picture, and
are scaled down so the longest side is at most MAX_SIDE. Opaque pictures are copied as they
are. reference_*.png is a look guide, not game art, so it is skipped. The originals stay.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

HALO_ALPHA = 16
SOLID_ALPHA = 240
MAX_SIDE = 512
OUT_DIR = "game"


def _clean_alpha(surf: pygame.Surface) -> None:
    w, h = surf.get_size()
    for y in range(h):
        for x in range(w):
            r, g, b, a = surf.get_at((x, y))
            if a < HALO_ALPHA:
                if a:
                    surf.set_at((x, y), (0, 0, 0, 0))
            elif a >= SOLID_ALPHA and a != 255:
                surf.set_at((x, y), (r, g, b, 255))


def _fit(surf: pygame.Surface) -> pygame.Surface:
    w, h = surf.get_size()
    longest = max(w, h)
    if longest <= MAX_SIDE:
        return surf
    k = MAX_SIDE / longest
    return pygame.transform.smoothscale(surf, (max(1, round(w * k)), max(1, round(h * k))))


def prepare(src: Path, dst: Path) -> None:
    surf = pygame.image.load(str(src))
    if surf.get_flags() & pygame.SRCALPHA:
        surf = surf.copy()
        _clean_alpha(surf)
        surf = _fit(surf.subsurface(surf.get_bounding_rect(min_alpha=1)).copy())
        _clean_alpha(surf)  # smoothscale nudges opaque pixels just below 255
    pygame.image.save(surf, str(dst))


def prepare_map(map_dir: Path) -> list[Path]:
    map_dir = Path(map_dir)
    out = map_dir / OUT_DIR
    out.mkdir(exist_ok=True)
    written = []
    for src in sorted(map_dir.glob("*.png")):
        if src.name.startswith("reference_"):
            continue
        dst = out / src.name
        prepare(src, dst)
        written.append(dst)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    pygame.init()
    for path in prepare_map(Path(argv[0])):
        size = pygame.image.load(str(path)).get_size()
        print(f"{path}  {size[0]}x{size[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
