"""Entry point: `python -m arcade [--windowed] [--minutes N]`."""

from __future__ import annotations

import argparse
import random
import sys
from collections.abc import Callable
from pathlib import Path

import pygame

from arcade.app import App
from arcade.art import Art
from arcade.camera import Camera
from arcade.games import GAMES
from arcade.music import Music
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sound import Sound
from arcade.tilt import MotionTiltSource

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _positive(text: str) -> float:
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="arcade", description="Family Arcade")
    parser.add_argument("--windowed", action="store_true", help="run in a window")
    parser.add_argument("--minutes", type=_positive, default=10.0, help="minutes per game")
    return parser.parse_args(argv)


def run(
    argv: list[str] | None = None,
    on_frame: Callable[[App, int], None] | None = None,
) -> int:
    args = parse_args(argv)
    pygame.init()
    try:
        pygame.mixer.init()
    except pygame.error:
        pass
    flags = pygame.SCALED | (0 if args.windowed else pygame.FULLSCREEN)
    screen = pygame.display.set_mode((WIDTH, HEIGHT), flags)
    pygame.display.set_caption("Family Arcade")
    if not args.windowed:
        pygame.mouse.set_visible(False)
    ctx = Context(
        Art(ASSETS),
        Sound(),
        random.Random(),
        MotionTiltSource(),
        camera=Camera(),
        music=Music(ASSETS / "music"),
    )
    app = App(ctx, GAMES, args.minutes)
    clock = pygame.time.Clock()
    frame = 0
    while app.running:
        if on_frame is not None:
            on_frame(app, frame)
        app.step(pygame.event.get(), clock.tick(60) / 1000)
        app.draw(screen)
        pygame.display.flip()
        frame += 1
    app.close()
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(run())
