"""Magic Mirror: the webcam shows the room like a mirror, and moving makes magic.

Sparkles appear wherever something moves, bubbles pop when a hand waves through them, and the
controller moves a star wand whose buttons cast spells. With no camera the same game plays
over a twilight sky picture with a few twinkling stars.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from arcade.camera import GRID_W, Frame
from arcade.camscene import CameraScene
from arcade.input import Action, Kind
from arcade.motion import CELL_H, CELL_W, waved_through
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import RAINBOW, SpriteCache

MOTION_SPARKS = 8  # most sparkles one camera picture adds
MOTION_CHIME_GAP = 1.5  # seconds between the soft chimes that answer movement

BUBBLE_COUNT = 6
RADIUS_MIN, RADIUS_MAX = 56, 88
RISE_MIN, RISE_MAX = 30.0, 70.0
WOBBLE_AMP_MAX = 26.0
GROW_SECONDS = 0.5  # a new bubble swells in, and cannot pop until it is full size
RESPAWN_SECONDS = 1.2

WAND_SIZE = 112
# The glow behind the star is a faint tint, so its edge cannot be seen; at 1.4 times the star
# (was 2) its alpha blit covers half the pixels, which matters on the Pi.
GLOW_SCALE = 1.4
WAND_R = 44
WAND_EDGE = 80  # the wand's centre stays this far from the screen edges
MOVE_STEP = 90
STEER_SPEED = 760.0
PULSE_SECONDS = 0.3
TRAIL_GAP = 28.0  # pixels the wand travels between trail stars

STAR_COUNT = 14  # twinkles kept over the backdrop
STAR_SKY_HEIGHT = 330  # they stay above this y

PARTICLE_CAP = 360
SPELLS = 4


@dataclass(slots=True)
class Bubble:
    x: float  # centre of the sideways wobble
    y: float
    r: float
    vy: float  # upward speed, px/s
    phase: float
    amp: float
    freq: float
    colour: int
    age: float = 0.0


class MirrorScene(CameraScene):
    BACKDROP = "mirror_background"

    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        # A light sprinkle over the upper sky only, so the clouds and moon below stay clean.
        self._stars = [t for t in self._twinkles if t[1] < STAR_SKY_HEIGHT][:STAR_COUNT]
        self.wx = WIDTH / 2
        self.wy = HEIGHT * 0.6
        self.steer_x = 0.0
        self.steer_y = 0.0
        self.pulse = 0.0
        self.trail = 0.0
        self.chime_wait = 0.0
        self.particles = Particles(PARTICLE_CAP)
        self.pending: list[float] = []  # seconds left until each popped bubble comes back
        self.bubbles: list[Bubble] = [self._spawn(start=True) for _ in range(BUBBLE_COUNT)]
        self._sprites = SpriteCache()

    def settle(self) -> None:
        self.steer_x = 0.0
        self.steer_y = 0.0

    def object_count(self) -> int:
        return len(self.particles) + len(self.bubbles) + len(self.pending)

    # -- bubbles -------------------------------------------------------------------------

    def _spawn(self, start: bool = False) -> Bubble:
        """A new bubble somewhere on screen, clear of the wand unless the game is starting."""
        rng = self.ctx.rng
        r = float(rng.randint(RADIUS_MIN, RADIUS_MAX))
        x = y = 0.0
        for _ in range(20):
            x = rng.uniform(r + WOBBLE_AMP_MAX, WIDTH - r - WOBBLE_AMP_MAX)
            y = rng.uniform(r, HEIGHT - r)
            if start or math.hypot(x - self.wx, y - self.wy) > r + WAND_R + WOBBLE_AMP_MAX + 40:
                break
        return Bubble(
            x=x,
            y=y,
            r=r,
            vy=rng.uniform(RISE_MIN, RISE_MAX),
            phase=rng.uniform(0, math.tau),
            amp=rng.uniform(8.0, WOBBLE_AMP_MAX),
            freq=rng.uniform(1.2, 2.6),
            colour=rng.randrange(len(RAINBOW)),
            age=GROW_SECONDS if start else 0.0,
        )

    def draw_x(self, b: Bubble) -> float:
        return b.x + math.sin(self.time * b.freq + b.phase) * b.amp

    def _pop(self, b: Bubble) -> None:
        self.bubbles.remove(b)
        self.pending.append(RESPAWN_SECONDS)
        x = self.draw_x(b)
        for i in range(10):
            a = math.tau * i / 10
            self.particles.add(
                Particle(x, b.y, math.cos(a) * 260, math.sin(a) * 260, 0.55, "dot", b.colour, 26,
                         drag=3.0)
            )  # fmt: skip
        self.ctx.sound.play("pop")

    # -- particles -----------------------------------------------------------------------

    def _hue(self, x: float) -> int:
        """A rainbow that sweeps across the screen and turns with time."""
        return int(self.time * 4 + x / WIDTH * len(RAINBOW)) % len(RAINBOW)

    def _trail_star(self) -> None:
        rng = self.ctx.rng
        self.particles.add(
            Particle(
                self.wx + rng.uniform(-14, 14), self.wy + rng.uniform(-14, 14),
                rng.uniform(-50, 50), rng.uniform(-90, -20), 0.6, "star", self._hue(self.wx), 34,
            )
        )  # fmt: skip

    def _cast(self, spell: int) -> None:
        """Each button is its own spell, so mashing the pad gives a mix of all of them."""
        rng = self.ctx.rng
        add = self.particles.add
        self.pulse = PULSE_SECONDS
        colours = len(RAINBOW)
        if spell == 0:  # a ring of stars bursts out of the wand
            first = rng.randrange(colours)
            for i in range(20):
                a = math.tau * i / 20
                add(
                    Particle(self.wx, self.wy, math.cos(a) * 460, math.sin(a) * 460, 0.9, "star",
                             (first + i // 2) % colours, 46, drag=2.2)
                )  # fmt: skip
            self.ctx.sound.play("sparkle")
        elif spell == 1:  # hearts rain down from the top
            for i in range(14):
                x = (i + rng.uniform(0.1, 0.9)) * WIDTH / 14
                add(
                    Particle(x, rng.uniform(-160, -40), rng.uniform(-30, 30), rng.uniform(220, 380),
                             2.8, "heart", rng.choice((0, 0, 11, 10, 1)), rng.uniform(44, 64),
                             gravity=90.0)
                )  # fmt: skip
            self.ctx.sound.play("giggle")
        elif spell == 2:  # a rainbow fountain shoots up under the wand
            for i in range(24):
                add(
                    Particle(self.wx, HEIGHT + 20, (i - 11.5) * 26 + rng.uniform(-12, 12),
                             rng.uniform(-1020, -820), 1.9, "dot", i % colours, 40, gravity=950.0)
                )  # fmt: skip
            self.ctx.sound.play("whoosh")
        else:  # confetti cannons fire from both bottom corners
            for side in (-1, 1):
                x = WIDTH / 2 - side * (WIDTH / 2 + 10)
                for _ in range(14):
                    add(
                        Particle(x, HEIGHT + 10, side * rng.uniform(180, 620),
                                 rng.uniform(-980, -520), 2.0, "confetti", rng.randrange(colours),
                                 rng.uniform(26, 38), gravity=820.0)
                    )  # fmt: skip
            self.ctx.sound.play("cheer")

    # -- input and time ------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._cast(action.button % SPELLS)
        elif action.kind is Kind.MOVE:
            self._move_wand(action.dx * MOVE_STEP, action.dy * MOVE_STEP)
            self.pulse = PULSE_SECONDS
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
            self.steer_y = max(-1.0, min(1.0, action.y))

    def _move_wand(self, dx: float, dy: float) -> None:
        x = max(WAND_EDGE, min(WIDTH - WAND_EDGE, self.wx + dx))
        y = max(WAND_EDGE, min(HEIGHT - WAND_EDGE, self.wy + dy))
        self.trail += math.hypot(x - self.wx, y - self.wy)
        self.wx, self.wy = x, y
        while self.trail >= TRAIL_GAP:
            self.trail -= TRAIL_GAP
            self._trail_star()

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Turn what moved in one camera picture into sparkles and pops."""
        if not cells:
            return
        rng = self.ctx.rng
        for i in rng.sample(cells, min(MOTION_SPARKS, len(cells))):
            x = (i % GRID_W + rng.random()) * CELL_W
            y = (i // GRID_W + rng.random()) * CELL_H
            self.particles.add(
                Particle(x, y, rng.uniform(-40, 40), rng.uniform(-150, -60), 0.75, "star",
                         self._hue(x), rng.uniform(26, 42))
            )  # fmt: skip
        moving = set(cells)
        for b in list(self.bubbles):
            if b.age >= GROW_SECONDS and waved_through(self.draw_x(b), b.y, b.r, moving):
                self._pop(b)
        if len(cells) >= 3 and self.chime_wait <= 0:
            self.chime_wait = MOTION_CHIME_GAP
            self.ctx.sound.play("chime")

    def update(self, dt: float) -> None:
        self.pulse = max(0.0, self.pulse - dt)
        self.chime_wait = max(0.0, self.chime_wait - dt)
        super().update(dt)  # the clock moves on and the newest camera picture is seen
        if self.steer_x or self.steer_y:
            self._move_wand(self.steer_x * STEER_SPEED * dt, self.steer_y * STEER_SPEED * dt)

        for i, b in enumerate(self.bubbles):
            b.age += dt
            b.y -= b.vy * dt
            if b.y + b.r < 0:
                fresh = self._spawn(start=True)
                fresh.y = HEIGHT + fresh.r
                self.bubbles[i] = fresh
        for b in list(self.bubbles):
            touching = math.hypot(self.draw_x(b) - self.wx, b.y - self.wy) < b.r + WAND_R
            if b.age >= GROW_SECONDS and touching:
                self._pop(b)
        self.pending = [t - dt for t in self.pending]
        due = sum(1 for t in self.pending if t <= 0)
        self.pending = [t for t in self.pending if t > 0]
        for _ in range(due):
            self.bubbles.append(self._spawn())

        self.particles.update(dt)

    # -- drawing -------------------------------------------------------------------------

    def draw(self, surface: pygame.Surface) -> None:
        super().draw(surface)  # the camera picture or the twilight backdrop
        if self.video is None:
            self._draw_twinkles(surface, self._stars)
        sprite = self._sprites.get
        for b in self.bubbles:
            grown = min(1.0, b.age / GROW_SECONDS)
            img = sprite("bubble", b.colour, max(16.0, b.r * 2 * grown))
            surface.blit(img, img.get_rect(center=(int(self.draw_x(b)), int(b.y))))
        self.particles.draw(surface, self._sprites)
        colour = int(self.time * 3) % len(RAINBOW)
        swell = 1.0 + 0.35 * (self.pulse / PULSE_SECONDS) + 0.05 * math.sin(self.time * 4)
        centre = (int(self.wx), int(self.wy))
        glow = sprite("glow", colour, WAND_SIZE * GLOW_SCALE * swell)
        surface.blit(glow, glow.get_rect(center=centre))
        wand = sprite("star", colour, WAND_SIZE * swell)
        surface.blit(wand, wand.get_rect(center=centre))
