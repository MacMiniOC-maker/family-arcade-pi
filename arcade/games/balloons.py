"""Balloon Party: big clay balloons drift over the camera picture and bounce when batted.

Waving a hand through a balloon bats it up and away. The controller blows wind across the
screen, inflates the balloon nearest the middle in three steps (the third press pops it into
confetti), and a shake pops every full-size balloon at once. With no camera the same game plays
over a sunny garden party picture and the balloons get bumped now and then on their own.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass

import pygame

from arcade.art import Art
from arcade.camera import Frame
from arcade.camscene import CameraScene
from arcade.fx import Shake, Spot, bounce, ease_out_back, glow, squash
from arcade.input import Action, Kind
from arcade.motion import motion_centre, waved_through
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import RAINBOW, SpriteCache

BALLOON_COUNT = 7
PALETTE = (0, 1, 2, 4, 6, 8, 10)  # RAINBOW colours the balloons wear: red to pink, all bright
SPARKLE_COLOURS = (1, 2, 2, 3)  # oranges and yellows
FULL_W, FULL_H = 210, 315  # a full-size balloon, the 240x360 art shrunk a little
SCALES = (0.55, 0.78, 1.0)  # small, medium and full size: the three inflate steps
GROW_SECONDS = 0.4  # a new or freshly inflated balloon springs to its size in this time
SQUASH_SECONDS = 0.6  # the wobble after a bat, an inflate or a soft bump on an edge
FLASH_SECONDS = 0.45  # the coloured halo behind a balloon that was just batted
BAT_COOLDOWN = 0.45  # one balloon cannot be batted again straight away
RESPAWN_SECONDS = 0.8  # a popped balloon is replaced by a small one after this long
RESPAWN_STAGGER = 0.06  # extra wait for each balloon after the first when many pop at once
BATTABLE_AGE = 0.4  # a balloon that is still springing in cannot be batted

DRIFT_MIN, DRIFT_MAX = 26.0, 52.0  # px/s each balloon sinks on its own
WIND_SPEED = 240.0  # sideways px/s at full stick
LIFT_SPEED = 170.0  # extra px/s up or down at full stick
NUDGE = 300.0  # px/s a direction press adds to every balloon
BAT_VX = 340.0  # sideways speed of a bat, away from the movement
BAT_VY = 430.0  # upward speed of a bat
SIDE_RELAX, VERT_RELAX = 1.6, 1.4  # how quickly a speed settles to what the wind asks for
GUST_ON, GUST_OFF = 0.5, 0.3  # stick strength that starts and ends a gust (and its sound)
LEAN_PER_SPEED = 0.05  # degrees of lean for each px/s sideways, so wind leans the balloons
LEAN_MAX = 18.0
SWAY_DEGREES = 3.0
IDLE_BUMP_MIN, IDLE_BUMP_MAX = 0.9, 1.8  # seconds between the self-bumps without a camera

PARTICLE_CAP = 300
SIZE_STEP = 8  # sprite sizes round to this, so a wobbling balloon reuses a few pictures
ANGLE_STEP = 6.0
BALLOON_SPRITE_CACHE = 240


@dataclass(slots=True)
class Balloon:
    x: float  # centre of the sideways sway
    y: float
    vx: float
    vy: float
    colour: int  # index into PALETTE
    drift: float  # px/s it sinks on a calm day
    phase: float
    freq: float
    amp: float
    stage: int  # 0 small, 1 medium, 2 full: the next press inflates it, or pops it at 2
    scale_from: float
    scale_to: float
    grow_age: float = 0.0  # negative: not showing yet
    age: float = 0.0
    squash: float = 0.0  # 1 at a bump, 0 when the wobble is over
    flash: float = 0.0
    bat_wait: float = 0.0
    entering: bool = False  # floating back in from above the top edge


class BalloonSprites:
    """Tinted balloon pictures by (colour, width, height, lean), bounded and least-recent first out.

    Scaling and rotating happen once per rounded size and angle, never per frame. Each picture
    is trimmed to the part that shows and comes with the spot its top left goes from the
    balloon's middle: the art's clear margin and a lean's clear corners cost the Pi as much
    per pixel to blit as the balloon itself.
    """

    def __init__(self, art: Art, limit: int = BALLOON_SPRITE_CACHE) -> None:
        self._art = art
        self._limit = limit
        self._items: OrderedDict[tuple[int, int, int, int], tuple[pygame.Surface, Spot]] = (
            OrderedDict()
        )
        self._seen: pygame.Rect | None = None  # the visible box of the balloon art

    def __len__(self) -> int:
        return len(self._items)

    def get(self, colour: int, w: float, h: float, angle: float) -> tuple[pygame.Surface, Spot]:
        qw = max(SIZE_STEP * 2, round(w / SIZE_STEP) * SIZE_STEP)
        qh = max(SIZE_STEP * 2, round(h / SIZE_STEP) * SIZE_STEP)
        qa = round(angle / ANGLE_STEP)
        key = (colour, qw, qh, qa)
        item = self._items.get(key)
        if item is not None:
            self._items.move_to_end(key)
            return item
        base = self._art.tinted("balloon", RAINBOW[PALETTE[colour]])
        img = pygame.transform.smoothscale(base, (qw, qh))
        if qa:
            img = pygame.transform.rotate(img, qa * ANGLE_STEP)
        shown = self._shown(base, qw, qh, qa * ANGLE_STEP, img.get_size())
        w, h = img.get_size()
        img = img.subsurface(shown)
        img = img.convert_alpha() if pygame.display.get_surface() is not None else img.copy()
        item = self._items[key] = (img, (shown.x - w // 2, shown.y - h // 2))
        while len(self._items) > self._limit:
            self._items.popitem(last=False)
        return item

    def _shown(
        self, base: pygame.Surface, qw: int, qh: int, degrees: float, size: tuple[int, int]
    ) -> pygame.Rect:
        """A part of the scaled and turned picture sure to hold every pixel that shows.

        Worked out from the art's own visible box rather than searched for pixel by pixel,
        because a wobbling balloon needs about one new picture a frame.
        """
        if self._seen is None:
            self._seen = base.get_bounding_rect()  # tinting keeps the alpha, so one box fits all
        seen = self._seen
        kx, ky = qw / base.get_width(), qh / base.get_height()
        # a pixel more all round for the smoothing, which spreads each edge a little
        corners = [
            (x * kx - qw / 2, y * ky - qh / 2)
            for x, y in ((seen.left - 1, seen.top - 1), (seen.right + 1, seen.top - 1),
                         (seen.left - 1, seen.bottom + 1), (seen.right + 1, seen.bottom + 1))
        ]  # fmt: skip
        if degrees:
            # rotate() turns anticlockwise on the screen, where y points down
            c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
            corners = [(x * c + y * s, -x * s + y * c) for x, y in corners]
        w, h = size
        left = math.floor(min(x for x, _ in corners) + w / 2) - 2
        top = math.floor(min(y for _, y in corners) + h / 2) - 2
        right = math.ceil(max(x for x, _ in corners) + w / 2) + 2
        bottom = math.ceil(max(y for _, y in corners) + h / 2) + 2
        return pygame.Rect(left, top, right - left, bottom - top).clip((0, 0, w, h))


class BalloonsScene(CameraScene):
    BACKDROP = "balloons_background"

    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.steer_x = 0.0
        self.steer_y = 0.0
        self.gusting = False
        self.idle_bump = 1.0
        self.particles = Particles(PARTICLE_CAP)
        self.shake = Shake(ctx.rng)
        self.pending: list[float] = []  # seconds left until each popped balloon is replaced
        self.balloons: list[Balloon] = [self._first(i) for i in range(BALLOON_COUNT)]
        self.sprites = BalloonSprites(ctx.art)
        self.fx_sprites = SpriteCache()

    def settle(self) -> None:
        self.steer_x = 0.0
        self.steer_y = 0.0
        self.gusting = False

    def object_count(self) -> int:
        return len(self.particles) + len(self.balloons) + len(self.pending)

    # -- balloons ------------------------------------------------------------------------

    def _make(self, x: float, y: float, stage: int, colour: int, delay: float) -> Balloon:
        rng = self.ctx.rng
        return Balloon(
            x=x,
            y=y,
            vx=0.0,
            vy=0.0,
            colour=colour,
            drift=rng.uniform(DRIFT_MIN, DRIFT_MAX),
            phase=rng.uniform(0, math.tau),
            freq=rng.uniform(0.9, 1.7),
            amp=rng.uniform(10.0, 24.0),
            stage=stage,
            scale_from=0.0,
            scale_to=SCALES[stage],
            grow_age=-delay,
        )

    def _first(self, i: int) -> Balloon:
        """The opening balloons: spread across the screen, popping in one after another."""
        rng = self.ctx.rng
        x = (i + 0.5) * WIDTH / BALLOON_COUNT + rng.uniform(-30, 30)
        y = rng.uniform(HEIGHT * 0.3, HEIGHT * 0.6)
        return self._make(x, y, rng.randint(1, 2), i % len(PALETTE), 0.07 * i)

    def _fresh(self) -> Balloon:
        """A small replacement balloon in a colour no other balloon wears, if there is one."""
        rng = self.ctx.rng
        used = {b.colour for b in self.balloons}
        free = [c for c in range(len(PALETTE)) if c not in used] or list(range(len(PALETTE)))
        x = rng.uniform(FULL_W, WIDTH - FULL_W)
        y = rng.uniform(HEIGHT * 0.25, HEIGHT * 0.5)
        return self._make(x, y, 0, rng.choice(free), 0.0)

    def draw_x(self, b: Balloon) -> float:
        return b.x + math.sin(self.time * b.freq + b.phase) * b.amp

    def scale(self, b: Balloon) -> float:
        """How big the balloon is right now: it springs to its stage's size with a little overshoot."""  # noqa: E501
        grown = ease_out_back(b.grow_age / GROW_SECONDS)
        return b.scale_from + (b.scale_to - b.scale_from) * grown

    def size(self, b: Balloon) -> tuple[float, float]:
        """Drawn width and height, squashed while it wobbles."""
        s = self.scale(b)
        sx, sy = squash(bounce(b.squash) if b.squash > 0 else 0.0, 0.26)
        return FULL_W * s * sx, FULL_H * s * sy

    def lean(self, b: Balloon) -> float:
        """Degrees to tilt: away from the direction it is blown, with a gentle sway."""
        sway = math.sin(self.time * b.freq + b.phase + 1.2) * SWAY_DEGREES
        return max(-LEAN_MAX, min(LEAN_MAX, -b.vx * LEAN_PER_SPEED + sway))

    def _sparkles(self, x: float, y: float, count: int, speed: float = 240.0) -> None:
        """Gold stars, which show up against a balloon of any colour."""
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.2, 0.2)
            v = speed * rng.uniform(0.6, 1.1)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v, 0.7, "star",
                         rng.choice(SPARKLE_COLOURS), rng.uniform(26, 40), drag=2.4)
            )  # fmt: skip

    def _bat(self, b: Balloon, source: tuple[float, float], loud: bool = True) -> None:
        """Knock a balloon up and away from `source`, with a squash and a few sparkles."""
        rng = self.ctx.rng
        x = self.draw_x(b)
        dx, dy = x - source[0], b.y - source[1]
        d = math.hypot(dx, dy) or 1.0
        b.vx = dx / d * BAT_VX + rng.uniform(-50, 50)
        b.vy = -(BAT_VY + 120.0 * abs(dy / d))
        b.squash = 1.0
        b.flash = 1.0
        b.bat_wait = BAT_COOLDOWN
        self._sparkles(x, b.y - FULL_H * self.scale(b) * 0.15, 7, 260.0)
        if loud:
            self.ctx.sound.play(rng.choice(("bounce", "boing")))

    def _pop(self, b: Balloon, delay: float = RESPAWN_SECONDS) -> None:
        """Burst into confetti in the balloon's own colour; a small one comes back later."""
        self.balloons.remove(b)
        self.pending.append(delay)
        rng = self.ctx.rng
        colour = PALETTE[b.colour]
        x, y = self.draw_x(b), b.y - FULL_H * self.scale(b) * 0.1
        for _ in range(22):
            a = rng.uniform(0, math.tau)
            v = rng.uniform(220, 640)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v - 120, rng.uniform(1.1, 1.7),
                         "confetti", colour, rng.uniform(24, 38), gravity=720.0, drag=1.4)
            )  # fmt: skip
        for i in range(8):
            a = math.tau * i / 8
            self.particles.add(
                Particle(x, y, math.cos(a) * 300, math.sin(a) * 300, 0.5, "dot", colour, 24,
                         drag=3.5)
            )  # fmt: skip

    # -- input ---------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._press()
        elif action.kind is Kind.MOVE:
            for b in self.balloons:
                b.vx += action.dx * NUDGE
                b.vy += action.dy * NUDGE
                b.squash = max(b.squash, 0.7)
                self._sparkles(self.draw_x(b), b.y, 2, 120.0)
            self.ctx.sound.play("swish")
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
            self.steer_y = max(-1.0, min(1.0, action.y))
            strength = abs(self.steer_x)
            if not self.gusting and strength > GUST_ON:
                self.gusting = True
                self.ctx.sound.play("swish")
            elif self.gusting and strength < GUST_OFF:
                self.gusting = False
        elif action.kind is Kind.SHAKE:
            self._shake(action.strength)

    def _press(self) -> None:
        """Inflate the balloon nearest the middle; the third press pops it."""
        centre = (WIDTH / 2, HEIGHT / 2)
        live = [b for b in self.balloons if b.grow_age >= 0]
        if not live:  # every balloon just popped: still answer with a little magic
            self._sparkles(*centre, 12, 380.0)
            self.ctx.sound.play("chime")
            return
        b = min(live, key=lambda o: math.hypot(self.draw_x(o) - centre[0], o.y - centre[1]))
        if b.stage >= len(SCALES) - 1:
            self._pop(b)
            self.ctx.sound.play("pop")
            return
        b.scale_from = self.scale(b)
        b.stage += 1
        b.scale_to = SCALES[b.stage]
        b.grow_age = 0.0
        b.squash = 1.0
        self._sparkles(self.draw_x(b), b.y, 8, 200.0)
        self.ctx.sound.play("inflate")

    def _shake(self, strength: float) -> None:
        """Pop every full-size balloon at once; they all come back small."""
        full = [b for b in self.balloons if b.stage >= len(SCALES) - 1 and b.grow_age >= 0]
        for i, b in enumerate(full):
            self._pop(b, RESPAWN_SECONDS + RESPAWN_STAGGER * i)
        for b in self.balloons:  # the ones that stay get a hop
            b.vy = min(b.vy, -260.0)
            b.squash = 1.0
        self.shake.kick(7.0 + 8.0 * max(0.0, min(1.0, strength)), 0.45)
        self.ctx.sound.play("cheer")

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Bat every balloon that enough of the moving picture passes through."""
        centre = motion_centre(cells)
        if centre is None:
            return
        moving = set(cells)
        batted = False
        for b in self.balloons:
            if b.age < BATTABLE_AGE or b.bat_wait > 0:
                continue
            w, h = FULL_W * self.scale(b), FULL_H * self.scale(b)
            if waved_through(self.draw_x(b), b.y - h * 0.06, w * 0.42, moving):
                self._bat(b, centre, loud=not batted)  # one sound per picture, however many
                batted = True

    # -- time ----------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        super().update(dt)  # the clock moves on and the newest camera picture is seen
        self.shake.update(dt)
        k_side, k_vert = min(1.0, SIDE_RELAX * dt), min(1.0, VERT_RELAX * dt)
        for b in self.balloons:
            b.age += dt
            b.grow_age += dt
            b.bat_wait = max(0.0, b.bat_wait - dt)
            b.squash = max(0.0, b.squash - dt / SQUASH_SECONDS)
            b.flash = max(0.0, b.flash - dt / FLASH_SECONDS)
            target_vy = b.drift + self.steer_y * LIFT_SPEED
            if b.entering:
                target_vy = max(target_vy, b.drift)
            b.vx += (self.steer_x * WIND_SPEED - b.vx) * k_side
            b.vy += (target_vy - b.vy) * k_vert
            b.x += b.vx * dt
            b.y += b.vy * dt
            self._keep_in(b)
        self.pending = [t - dt for t in self.pending]
        due = sum(1 for t in self.pending if t <= 0)
        self.pending = [t for t in self.pending if t > 0]
        for _ in range(due):
            self.balloons.append(self._fresh())
        if self.video is None:
            self._bump_on_its_own(dt)
        self.particles.update(dt)

    def _keep_in(self, b: Balloon) -> None:
        """Soft bounces off the sides and top; one that sinks out of sight floats back in on top."""
        w, h = FULL_W * self.scale(b), FULL_H * self.scale(b)
        lo, hi = w / 2 + b.amp, WIDTH - w / 2 - b.amp
        if b.x < lo or b.x > hi:
            b.x = max(lo, min(hi, b.x))
            b.vx = -b.vx * 0.55 + (30.0 if b.x == lo else -30.0)
            b.squash = max(b.squash, 0.55)
        if b.entering:
            if b.y - h / 2 >= 0:
                b.entering = False
        elif b.y - h / 2 < 0 and b.vy < 0:
            b.y = h / 2
            b.vy = -b.vy * 0.5
            b.squash = max(b.squash, 0.55)
        if b.y - h / 2 > HEIGHT:
            b.y = -h / 2 - 20
            b.x = self.ctx.rng.uniform(lo, hi)
            b.vx = 0.0
            b.vy = b.drift
            b.entering = True

    def _bump_on_its_own(self, dt: float) -> None:
        """With no camera nobody is batting, so now and then the lowest balloon gets a hop."""
        self.idle_bump -= dt
        if self.idle_bump > 0:
            return
        rng = self.ctx.rng
        self.idle_bump = rng.uniform(IDLE_BUMP_MIN, IDLE_BUMP_MAX)
        ready = [
            b for b in self.balloons if b.age >= BATTABLE_AGE and b.bat_wait <= 0 and not b.entering
        ]
        if ready:
            low = max(ready, key=lambda b: b.y)
            self._bat(low, (self.draw_x(low) + rng.uniform(-140, 140), low.y + 160), loud=False)

    # -- drawing -------------------------------------------------------------------------

    def draw(self, surface: pygame.Surface) -> None:
        super().draw(surface)  # the camera picture or the garden party backdrop
        ox, oy = self.shake.offset()
        blits = []
        for b in self.balloons:
            if self.scale(b) < 0.04:
                continue
            w, h = self.size(b)
            cx, cy = int(self.draw_x(b)) + ox, int(b.y) + oy
            if b.flash > 0:  # a halo that shrinks away, in steps so its pictures are reused
                radius = max(96, round(h * 0.62 * (0.6 + 0.5 * b.flash) / 24) * 24)
                halo = glow(RAINBOW[PALETTE[b.colour]], radius)
                r = halo.get_width() // 2  # glows are square: the spot get_rect(center=...) gives
                blits.append((halo, (cx - r, cy - int(h * 0.05) - r)))
            img, (sx, sy) = self.sprites.get(b.colour, w, h, self.lean(b))
            blits.append((img, (cx + sx, cy + sy)))
        surface.fblits(blits)
        self.particles.draw(surface, self.fx_sprites)
