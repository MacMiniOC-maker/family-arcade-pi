"""Frame time check, every game in turn (run: uv run python scripts/pi_checks/fps.py).

Each game runs for --seconds (default 20) in a real window with a pretend webcam showing a
bright blob moving over a gradient, random presses, and a pretend pad that tilts and shakes.
A frame's time is the work the arcade does for it (input, update, draw, flip), so the result
does not depend on the 60 fps pacing; each game's verdict line is followed by the medians of
those three parts. Run it on the Pi desktop with the same video settings as
scripts/start_arcade.sh to measure what the TV will get; --full runs it full screen.
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.pi_checks.common import finish, format_result  # noqa: E402

SECONDS = 20.0
BUDGET_MS = 1000 / 60  # 16.7 ms: one frame at 60 fps
CAMERA_SIZE = (640, 480)  # what the real camera is asked for
CAMERA_FPS = 30  # what the real camera gives
LOOP_FRAMES = 30  # prepared pictures: one trip of the blob round the picture each second
PRESS_CHANCE = 0.1  # share of frames with a button press


def percentile(values: list[float], share: float) -> float:
    """The nearest-rank percentile: the smallest value with `share` of values at or below it."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


class FakeCamera:
    """A webcam at 30 pictures a second: a bright blob circling over a gradient.

    The real camera prepares its pictures on its own thread, so the game loop only picks up
    finished frames. This one prepares a loop of LOOP_FRAMES once and hands them out at
    CAMERA_FPS, so the check times the games and not the picture preparation.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        import pygame

        from arcade.camera import make_frame

        w, h = CAMERA_SIZE
        base = pygame.Surface(CAMERA_SIZE)
        for y in range(h):
            shade = 40 + 120 * y // h
            pygame.draw.line(base, (shade, shade // 2 + 30, 90), (0, y), (w, y))
        self.frames = []
        for i in range(LOOP_FRAMES):
            angle = math.tau * i / LOOP_FRAMES
            raw = base.copy()
            centre = (w / 2 + math.cos(angle) * w / 3, h / 2 + math.sin(angle) * h / 3)
            pygame.draw.circle(raw, (250, 250, 240), centre, 60)
            self.frames.append(make_frame(raw))
        self._clock = clock
        self._started = clock()
        self._handed = -1  # the number of the last picture handed over

    def start(self) -> None:
        self._started = self._clock()
        self._handed = -1

    def stop(self) -> None:
        pass

    def poll(self):
        """The next picture once its turn has come at CAMERA_FPS, else None."""
        due = int((self._clock() - self._started) * CAMERA_FPS)
        if due <= self._handed:
            return None
        self._handed = due
        return self.frames[due % LOOP_FRAMES]


@dataclass
class Timings:
    """Milliseconds per frame of one game, split into its three parts."""

    step: list[float] = field(default_factory=list)  # input and update
    draw: list[float] = field(default_factory=list)
    flip: list[float] = field(default_factory=list)  # handing the picture to the screen

    def totals(self) -> list[float]:
        return [s + d + f for s, d, f in zip(self.step, self.draw, self.flip, strict=True)]

    def split(self) -> str:
        parts = (("step", self.step), ("draw", self.draw), ("flip", self.flip))
        medians = ", ".join(f"{name} {statistics.median(ms):.1f}" for name, ms in parts)
        return f"medians: {medians} ms"


def time_game(name: str, seconds: float, ctx, rng) -> Timings:
    """Milliseconds of work for each frame of one game."""
    import pygame

    from arcade.app import App
    from arcade.games import GAMES

    screen = pygame.display.get_surface()
    app = App(ctx, GAMES, minutes=seconds / 60 + 10, start=name)
    clock = pygame.time.Clock()
    clock.tick()
    times = Timings()
    end = time.monotonic() + seconds
    while time.monotonic() < end and app.running:
        dt = clock.tick(60) / 1000
        start = time.perf_counter()
        events = pygame.event.get()
        if rng.random() < PRESS_CHANCE:
            key = rng.choice((pygame.K_a, pygame.K_s, pygame.K_d, pygame.K_f, pygame.K_SPACE))
            events.append(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0))
            events.append(pygame.event.Event(pygame.KEYUP, key=key, mod=0))
        app.step(events, dt)
        stepped = time.perf_counter()
        app.draw(screen)
        drawn = time.perf_counter()
        pygame.display.flip()
        flipped = time.perf_counter()
        times.step.append((stepped - start) * 1000)
        times.draw.append((drawn - stepped) * 1000)
        times.flip.append((flipped - drawn) * 1000)
    app.close()
    return times


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Frame time of every game")
    parser.add_argument("--seconds", type=float, default=SECONDS, help="seconds per game")
    parser.add_argument("--full", action="store_true", help="full screen, like the arcade")
    args = parser.parse_args(argv)
    try:
        import pygame
    except ImportError:
        # The system python3 has no pygame; the arcade's uv environment does.
        return finish(False, "pygame missing: run uv run python scripts/pi_checks/fps.py")

    import random

    from arcade.__main__ import ASSETS
    from arcade.art import Art
    from arcade.games import GAMES
    from arcade.scene import HEIGHT, WIDTH, Context
    from arcade.sim import RandomSteering
    from arcade.sound import Sound

    pygame.init()
    try:
        pygame.mixer.init()
    except pygame.error:
        pass
    try:
        # The same flags as `python -m arcade` (windowed unless --full).
        flags = pygame.SCALED | (pygame.FULLSCREEN if args.full else 0)
        pygame.display.set_mode((WIDTH, HEIGHT), flags)
    except pygame.error as error:
        return finish(False, f"no display ({error}): run this from the Pi desktop")
    pygame.display.set_caption("Family Arcade frame time")
    rng = random.Random(1)
    ctx = Context(Art(ASSETS), Sound(), rng, RandomSteering(rng), camera=FakeCamera())
    slow = []
    try:
        for game in GAMES:
            timings = time_game(game.name, args.seconds, ctx, rng)
            times = timings.totals()
            if not times:
                slow.append(game.name)
                print(format_result(False, f"{game.name}: no frames"))
                continue
            median, p95 = statistics.median(times), percentile(times, 0.95)
            ok = p95 <= BUDGET_MS
            if not ok:
                slow.append(game.name)
            line = f"{game.name}: median {median:.1f} ms, 95th percentile {p95:.1f} ms"
            print(format_result(ok, f"{line} ({len(times)} frames)"))
            print(f"      {game.name} {timings.split()}")
    finally:
        pygame.quit()
    if slow:
        return finish(False, f"over {BUDGET_MS:.1f} ms at the 95th percentile: {', '.join(slow)}")
    return finish(True, f"every game within {BUDGET_MS:.1f} ms at the 95th percentile")


if __name__ == "__main__":
    sys.exit(main())
