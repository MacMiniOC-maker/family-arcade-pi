"""A scene played in front of the webcam, with a backdrop whenever there is no camera.

The backdrop is the art a game names in `BACKDROP`, or a night sky when it names none.

The camera opens when the scene starts and closes when it is left. Each new picture is shown
as the background and handed to `see()` with the grid cells that moved since the last one.
"""

from __future__ import annotations

import math

import pygame

from arcade.camera import GRID_H, GRID_W, Frame
from arcade.motion import moving_cells
from arcade.scene import HEIGHT, WIDTH, Context, Scene

VIDEO_TIMEOUT = 2.0  # a camera silent this long is gone: show the night sky again
SKY_TOP, SKY_BOTTOM = (22, 18, 66), (118, 52, 128)
TWINKLES = 48


class CameraScene(Scene):
    # The art shown when there is no camera picture; None means the built-in night sky.
    BACKDROP: str | None = None

    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.camera = ctx.camera
        if self.camera is not None:
            self.camera.start()
        self.video: pygame.Surface | None = None
        self.video_age = 0.0
        self.grid: bytes | None = None
        self.time = 0.0
        rng = ctx.rng
        self._twinkles = [
            (rng.randrange(WIDTH), rng.randrange(HEIGHT), rng.uniform(0, math.tau), rng.randint(2, 4))  # noqa: E501
            for _ in range(TWINKLES)
        ]
        self._sky: pygame.Surface | None = None

    def close(self) -> None:
        if self.camera is not None:
            self.camera.stop()
        self.video = None
        self.grid = None

    def see(self, frame: Frame, cells: list[int]) -> None:
        """A new camera picture arrived; `cells` are the grid cells that moved (maybe none)."""

    def update(self, dt: float) -> None:
        """Advance the clock and take in the newest camera picture, if there is one."""
        self.time += dt
        self.video_age += dt
        frame = self.camera.poll() if self.camera is not None else None
        if frame is not None:
            cells = moving_cells(self.grid, frame.grid) if self.grid is not None else []
            if len(frame.grid) != GRID_W * GRID_H:
                cells = []  # a grid of the wrong size has no screen positions to give
            self.video = frame.image
            self.video_age = 0.0
            self.grid = frame.grid
            self.see(frame, cells)
        elif self.video is not None and self.video_age > VIDEO_TIMEOUT:
            self.video = None
            self.grid = None

    def _draw_twinkles(self, surface: pygame.Surface, twinkles: list[tuple[int, int, float, int]]) -> None:  # noqa: E501
        for x, y, phase, r in twinkles:
            k = 0.5 + 0.5 * math.sin(self.time * 2.2 + phase)
            shade = int(150 + 105 * k)
            pygame.draw.circle(surface, (shade, shade, min(255, shade + 20)), (x, y), 1 + r * k)

    def _draw_sky(self, surface: pygame.Surface) -> None:
        if self._sky is None:
            self._sky = pygame.Surface((WIDTH, HEIGHT))
            for y in range(HEIGHT):
                k = y / (HEIGHT - 1)
                ends = zip(SKY_TOP, SKY_BOTTOM, strict=True)
                colour = tuple(int(a + (b - a) * k) for a, b in ends)
                pygame.draw.line(self._sky, colour, (0, y), (WIDTH, y))
        surface.blit(self._sky, (0, 0))
        self._draw_twinkles(surface, self._twinkles)

    def draw(self, surface: pygame.Surface) -> None:
        """The camera picture, or the game's own backdrop, or the night sky when it has none."""
        if self.video is not None:
            surface.blit(self.video, (0, 0))
        elif self.BACKDROP is not None:
            surface.blit(self.ctx.art.get(self.BACKDROP), (0, 0))
        else:
            self._draw_sky(surface)
