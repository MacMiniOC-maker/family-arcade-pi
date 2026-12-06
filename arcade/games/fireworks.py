"""Fireworks: each press launches a rocket that bursts into a coloured shape; arrows aim."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH, Context, Scene

AIM_START = 640
AIM_MIN, AIM_MAX = 80, 1200
AIM_STEP = 120
STEER_SPEED = 600.0
PULSE_SECONDS = 0.3

LAUNCH_Y = HEIGHT - 60
RISE_SECONDS = 0.9
RISE_MIN, RISE_MAX = 150.0, 350.0
ROCKET_CAP = 12
# The widest burst (300 px/s, slowed by drag) spreads about 270 px over its life; a little more
# for the particle size. Bursts are centred at least this far from the sides.
BURST_MARGIN = 285.0

PARTICLE_CAP = 1500
PARTICLE_LIFE = 1.6
GRAVITY = 140.0

PALETTES: tuple[tuple[tuple[int, int, int], ...], ...] = (
    ((255, 80, 90), (255, 190, 90), (255, 240, 150)),
    ((90, 200, 255), (150, 240, 255), (255, 255, 255)),
    ((120, 255, 140), (220, 255, 120), (80, 200, 170)),
    ((255, 130, 220), (200, 130, 255), (255, 200, 240)),
    ((255, 220, 70), (255, 160, 40), (255, 250, 190)),
    ((120, 140, 255), (190, 120, 255), (120, 220, 255)),
    ((255, 120, 60), (255, 70, 70), (255, 200, 120)),
    ((255, 255, 255), (255, 120, 200), (120, 255, 255)),
)

ROUND_COUNT = 70
RING_COUNT = 48
RING_SPEED = 260.0
STAR_SPOKES = 10
STAR_PER_SPOKE = 6
HEART_COUNT = 60


def shape_velocities(shape: int, rng: random.Random) -> list[tuple[float, float]]:
    """Burst velocities (px/s) for shape 0 round, 1 ring, 2 star, 3 heart."""
    out: list[tuple[float, float]] = []
    if shape == 0:
        for _ in range(ROUND_COUNT):
            a = rng.uniform(0, math.tau)
            s = rng.uniform(60, 300)
            out.append((math.cos(a) * s, math.sin(a) * s))
    elif shape == 1:
        for i in range(RING_COUNT):
            a = math.tau * i / RING_COUNT
            out.append((math.cos(a) * RING_SPEED, math.sin(a) * RING_SPEED))
    elif shape == 2:
        for i in range(STAR_SPOKES):
            a = math.tau * i / STAR_SPOKES - math.pi / 2
            reach = 300.0 if i % 2 == 0 else 140.0
            for k in range(1, STAR_PER_SPOKE + 1):
                s = reach * k / STAR_PER_SPOKE
                out.append((math.cos(a) * s, math.sin(a) * s))
    else:
        for i in range(HEART_COUNT):
            t = math.tau * i / HEART_COUNT
            hx = 16 * math.sin(t) ** 3
            hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            out.append((hx * 15.0, hy * 15.0))
    return out


@dataclass
class Rocket:
    x: float  # where it left the launcher
    rise: float
    shape: int
    palette: int
    t: float = 0.0

    @property
    def burst_x(self) -> float:
        """Where it bursts: far enough from the sides for the whole shape to show."""
        return max(BURST_MARGIN, min(WIDTH - BURST_MARGIN, self.x))


class FireworksScene(Scene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.aim = float(AIM_START)
        self.steer_x = 0.0
        self.pulse = 0.0
        self.time = 0.0
        self.rockets: list[Rocket] = []
        # particle: [x, y, vx, vy, age, r, g, b, size]
        self.particles: list[list[float]] = []

    def object_count(self) -> int:
        return len(self.rockets) + len(self.particles)

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._launch(action.button)
        elif action.kind is Kind.MOVE:
            self.aim = self._clamp(self.aim + action.dx * AIM_STEP)
            self.pulse = PULSE_SECONDS
            self.ctx.sound.play("chime")
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))

    @staticmethod
    def _clamp(x: float) -> float:
        return max(float(AIM_MIN), min(float(AIM_MAX), x))

    def _launch(self, button: int) -> None:
        if len(self.rockets) >= ROCKET_CAP:
            self._burst(self.rockets.pop(0))
        rise = self.ctx.rng.uniform(RISE_MIN, RISE_MAX)
        self.rockets.append(Rocket(self.aim, rise, button % 4, button % 8))
        self.ctx.sound.play("launch")

    @staticmethod
    def _rise(rocket: Rocket) -> float:
        """0 at the launcher, 1 at the top, easing out."""
        u = min(1.0, rocket.t / RISE_SECONDS)
        return 1 - (1 - u) ** 2

    @classmethod
    def rocket_y(cls, rocket: Rocket) -> float:
        return LAUNCH_Y - rocket.rise * cls._rise(rocket)

    @classmethod
    def rocket_x(cls, rocket: Rocket) -> float:
        # Curves from the launcher toward its burst point, so edge launches burst on screen.
        return rocket.x + (rocket.burst_x - rocket.x) * cls._rise(rocket)

    def _burst(self, rocket: Rocket) -> None:
        rng = self.ctx.rng
        # A rocket burst early by the cap may still be low; lift it to the lowest normal burst.
        y = min(self.rocket_y(rocket), LAUNCH_Y - RISE_MIN)
        palette = PALETTES[rocket.palette]
        for vx, vy in shape_velocities(rocket.shape, rng):
            r, g, b = rng.choice(palette)
            self.particles.append([rocket.burst_x, y, vx, vy, 0.0, r, g, b, rng.uniform(4, 8)])
        del self.particles[: max(0, len(self.particles) - PARTICLE_CAP)]
        self.ctx.sound.play("boom")

    def update(self, dt: float) -> None:
        self.time += dt
        self.pulse = max(0.0, self.pulse - dt)
        self.aim = self._clamp(self.aim + self.steer_x * STEER_SPEED * dt)
        for rocket in self.rockets:
            rocket.t += dt
        bursting = [r for r in self.rockets if r.t >= RISE_SECONDS]
        self.rockets = [r for r in self.rockets if r.t < RISE_SECONDS]
        for rocket in bursting:
            self._burst(rocket)
        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[2] *= max(0.0, 1 - 0.8 * dt)
            p[3] = p[3] * max(0.0, 1 - 0.8 * dt) + GRAVITY * dt
            p[4] += dt
        self.particles = [p for p in self.particles if p[4] < PARTICLE_LIFE]

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(self.ctx.art.get("fireworks_background"), (0, 0))
        for rocket in self.rockets:
            x, y = int(self.rocket_x(rocket)), int(self.rocket_y(rocket))
            colour = PALETTES[rocket.palette][0]
            for i in range(1, 6):
                pygame.draw.circle(surface, colour, (x, y + i * 12), max(2, 8 - i))
            pygame.draw.circle(surface, (255, 255, 255), (x, y), 9)
        for x, y, _vx, _vy, age, r, g, b, size in self.particles:
            fade = 1.0 - age / PARTICLE_LIFE
            k = 0.25 + 0.75 * fade
            pygame.draw.circle(
                surface,
                (int(r * k), int(g * k), int(b * k)),
                (int(x), int(y)),
                max(1, int(size * fade + 1)),
            )
        self._draw_marker(surface)

    def _draw_marker(self, surface: pygame.Surface) -> None:
        scale = 1.0 + 0.8 * (self.pulse / PULSE_SECONDS)
        bounce = math.sin(self.time * 6) * 4
        x = int(self.aim)
        y = HEIGHT - 28 + bounce
        w, h = 34 * scale, 44 * scale
        points = [(x, y - h), (x - w, y), (x + w, y)]
        pygame.draw.polygon(surface, (255, 235, 120), points)
        pygame.draw.polygon(surface, (255, 255, 255), points, 4)
