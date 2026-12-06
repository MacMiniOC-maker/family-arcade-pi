"""Render every scene headlessly to screenshots/<name>.png.

Run: uv run python -m scripts.screenshots
"""

import os
import random
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

from arcade.__main__ import ASSETS  # noqa: E402
from arcade.app import App  # noqa: E402
from arcade.art import Art  # noqa: E402
from arcade.games import GAMES  # noqa: E402
from arcade.scene import HEIGHT, WIDTH, Context  # noqa: E402
from arcade.sim import run_app  # noqa: E402
from arcade.sound import Sound  # noqa: E402
from arcade.winddown import DIM_SECONDS  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "screenshots"
MINUTES = 1.0


def _save(surface: pygame.Surface, name: str) -> None:
    path = OUT / f"{name}.png"
    pygame.image.save(surface, str(path))
    print(path)


def _context() -> Context:
    return Context(Art(ASSETS), Sound(enabled=False), random.Random(7))


def main() -> int:
    pygame.init()
    pygame.display.set_mode((WIDTH, HEIGHT))
    OUT.mkdir(exist_ok=True)
    surface = pygame.Surface((WIDTH, HEIGHT))

    app = App(_context(), GAMES, MINUTES)
    app.step([], 0.1)
    app.draw(surface)
    _save(surface, "menu")

    for game in GAMES:
        app = App(_context(), GAMES, MINUTES, start=game.name)
        rng = random.Random(3)
        run_app(app, 6, rng)
        app.draw(surface)
        _save(surface, game.name)
        run_app(app, MINUTES * 60 - 6 + DIM_SECONDS * 0.9, random.Random(4))
        app.draw(surface)
        _save(surface, f"{game.name}_dimming")
        run_app(app, DIM_SECONDS * 0.1 + 1.0, random.Random(5))
        app.draw(surface)
        _save(surface, f"{game.name}_goodnight")
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
