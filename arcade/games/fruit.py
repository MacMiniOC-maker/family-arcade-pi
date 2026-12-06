"""Fruit Splash: fruit is tossed up in gentle arcs and splits into juicy halves when touched.

Waving a hand through a fruit in the camera picture splashes it: it splits along the direction
of the wave, the halves tumble apart, juice flies and a soft splat mark blooms. A star cursor
moved by the controller splashes what it touches, a press tosses three more fruits and splashes
the one nearest the cursor, and a shake splashes everything at once. Fruit nobody touches just
falls out of sight and is tossed again, so nothing is ever lost or counted. With no camera it is
the same game in front of an orchard.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass

import pygame

from arcade.art import Art
from arcade.camera import Frame
from arcade.camscene import CameraScene
from arcade.fx import Shake, Spot, bounce, ease_out_back, glow, trimmed
from arcade.input import Action, Kind
from arcade.motion import motion_centre, waved_through
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import RAINBOW, SpriteCache, shape_master

# (art name, juice colour, flat colour of the cut face)
KINDS: tuple[tuple[str, tuple[int, int, int], tuple[int, int, int]], ...] = (
    ("fruit_watermelon", (240, 64, 92), (236, 62, 88)),
    ("fruit_orange", (255, 150, 30), (255, 168, 44)),
    ("fruit_strawberry", (226, 36, 72), (246, 96, 112)),
    ("fruit_pineapple", (255, 214, 60), (255, 226, 96)),
    ("fruit_kiwi", (140, 205, 50), (150, 210, 62)),
    ("fruit_peach", (255, 150, 96), (255, 190, 124)),
    ("fruit_apple", (240, 226, 140), (250, 244, 204)),
    ("fruit_banana", (250, 220, 90), (255, 240, 174)),
)
RAINBOW_AT = len(KINDS)  # particle colour index of the first rainbow colour
COLOURS = tuple(juice for _, juice, _ in KINDS) + RAINBOW

MASTER_DROP = 96  # a droplet is drawn once at this size, then shrunk
FRUIT_SIZE = 170  # the 256 px art, shrunk
FRUIT_CAP = 6  # most fruits alive at once, in the air or waiting to be tossed
FRUIT_RADIUS = 70  # how much of the fruit counts as touchable
GRAVITY = 1000.0  # px/s^2 for fruit and halves alike
APEX_MIN, APEX_MAX = 170.0, 290.0  # a toss peaks at this height, in the upper third
SPIN_MAX = 80.0  # degrees per second a fruit turns at most
TOSS_GAP_MIN, TOSS_GAP_MAX = 1.5, 2.3  # seconds between the self-tosses
TOSS_STAGGER = 0.17  # seconds between the fruits of one toss
TOUCHABLE_AGE = 0.12  # a fruit that just left the bottom edge cannot be splashed yet
VISIBLE_MARGIN = 24  # a fruit is on screen once its centre is this far above the bottom

HALF_CAP = 10
SPLAT_CAP = 5
PARTICLE_CAP = 180
SPLAT_SIZE = 176
SPLAT_SECONDS = 1.5
SPLAT_GROW = 0.26
FLASH_SECONDS = 0.3  # the juice-coloured glow behind a fresh splash
DROPLETS = 12
COMBO_COUNT = 3  # this many splashes within COMBO_SECONDS earn the cheer
COMBO_SECONDS = 1.0
CHEER_GAP = 1.5

CURSOR_SPEED = 760.0  # px/s at full tilt
CURSOR_STEP = 170  # px a direction press jumps
CURSOR_SIZE = 86
CURSOR_REACH = 36  # the cursor touches a fruit this much beyond the fruit's own radius
CURSOR_LINGER = 5.0  # seconds the cursor stays after the last controller input
CURSOR_TRAIL_GAP = 0.05
STEER_DEADZONE = 0.08
PULSE_SECONDS = 0.45

ANGLE_STEP = 15  # degrees: fruit pictures are turned once per step, never per frame
CUT_STEPS = 12  # the cut line is one of 12 directions around half a turn
FRUIT_SPRITE_CACHE = 200
CUT_CACHE = 120
TUMBLE_CACHE = 260
SPLAT_FADES = (1.0, 0.7, 0.42, 0.18)  # how solid a splat is as it fades, one picture each
SPLAT_SPRITE_CACHE = 160
SPLAT_STEP = 16
MOTION_MEMORY = 0.4  # seconds an old motion centre still tells which way a hand is going
MIN_STROKE = 6.0  # px a motion centre must travel to give a direction


@dataclass(slots=True)
class Fruit:
    x: float
    y: float
    vx: float
    vy: float
    kind: int  # index into KINDS
    angle: float
    spin: float  # degrees per second
    age: float = 0.0  # negative: waiting below the screen for its turn to be tossed


@dataclass(slots=True)
class Half:
    x: float
    y: float
    vx: float
    vy: float
    kind: int
    cut: int  # the cut direction step, as seen on the upright fruit
    side: int  # +1 or -1: which side of the cut line
    rot: float  # degrees the half is turned: the fruit's angle at the cut, then its tumble
    spin: float
    age: float = 0.0


@dataclass(slots=True)
class Splat:
    x: float
    y: float
    kind: int
    age: float = 0.0


@dataclass(slots=True)
class Flash:
    x: float
    y: float
    kind: int
    age: float = 0.0


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return (
        int(a[0] + (b[0] - a[0]) * k),
        int(a[1] + (b[1] - a[1]) * k),
        int(a[2] + (b[2] - a[2]) * k),
    )


def _core(src: pygame.Surface, scale: float, colour: tuple[int, int, int]) -> pygame.Surface:
    """The fruit's own shape, shrunk towards its middle and painted one flat colour."""
    w, h = src.get_size()
    small = pygame.transform.smoothscale(src, (max(2, int(w * scale)), max(2, int(h * scale))))
    layer = pygame.Surface((w, h), pygame.SRCALPHA)
    layer.blit(small, small.get_rect(center=(w // 2, h // 2)))
    layer.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MIN)  # keep only the alpha
    layer.fill((*colour, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return layer


def cut_fruit(
    src: pygame.Surface, cut_step: int, inner: tuple[int, int, int]
) -> list[tuple[pygame.Surface, tuple[int, int]]]:
    """Both halves of a fruit picture cut by a straight line through its middle.

    Each half comes with its cut face painted a flat colour (a paler ring of pith, then the
    flesh), cropped to its own size, and the offset of its middle from the fruit's middle.
    The first half is the side the cut line's normal points to, the second the other one.
    """
    w, h = src.get_size()
    c = (w / 2, h / 2)
    phi = cut_step * math.pi / CUT_STEPS
    d = (math.cos(phi), math.sin(phi))
    n = (-d[1], d[0])
    reach = max(w, h)
    white = src.copy()
    white.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_ADD)  # alpha is kept
    pith = _core(src, 0.9, _blend(inner, (255, 255, 255), 0.55))
    flesh = _core(src, 0.76, inner)
    pith.blit(flesh, (0, 0))
    pith.blit(white, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)  # never outside the fruit
    out = []
    for side in (1, -1):
        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        mask.fill((255, 255, 255, 0))
        corners = [
            (c[0] - d[0] * reach, c[1] - d[1] * reach),
            (c[0] + d[0] * reach, c[1] + d[1] * reach),
            (c[0] + d[0] * reach + side * n[0] * reach, c[1] + d[1] * reach + side * n[1] * reach),
            (c[0] - d[0] * reach + side * n[0] * reach, c[1] - d[1] * reach + side * n[1] * reach),
        ]  # fmt: skip
        pygame.draw.polygon(mask, (255, 255, 255, 255), corners)
        half = src.copy()
        face = pith.copy()
        for layer in (half, face):
            layer.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        half.blit(face, (0, 0))
        rect = half.get_bounding_rect()
        if rect.width < 1 or rect.height < 1:
            rect = pygame.Rect(0, 0, 1, 1)
        crop = half.subsurface(rect).copy()
        out.append((crop, (int(rect.centerx - c[0]), int(rect.centery - c[1]))))
    return out


def splat_master(colour: tuple[int, int, int]) -> pygame.Surface:
    """A soft blot: a round middle, a ring of lobes and a few flying drops."""
    size = 192
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    mid = size // 2
    pale = _blend(colour, (255, 255, 255), 0.35)
    for i in range(8):
        a = i * math.tau / 8 + 0.3
        r = 20 if i % 2 else 28
        pos = (mid + math.cos(a) * 52, mid + math.sin(a) * 52)
        pygame.draw.circle(surf, (*colour, 215), pos, r)
    for i in range(6):
        a = i * math.tau / 6 + 0.9
        pygame.draw.circle(
            surf, (*colour, 200), (mid + math.cos(a) * 80, mid + math.sin(a) * 80), 8
        )
    pygame.draw.circle(surf, (*colour, 225), (mid, mid), 58)
    pygame.draw.circle(surf, (*pale, 200), (mid - 16, mid - 18), 18)
    return surf


def _master(kind: str, colour: int) -> pygame.Surface:
    """Droplets are plain glossy drops of juice; the cursor and sparkles use the shared shapes."""
    rgb = COLOURS[colour]
    if kind != "dot":
        return shape_master(kind, rgb)
    surf = pygame.Surface((MASTER_DROP, MASTER_DROP), pygame.SRCALPHA)
    mid = MASTER_DROP // 2
    pygame.draw.circle(surf, _blend(rgb, (0, 0, 0), 0.3), (mid, mid), mid - 2)
    pygame.draw.circle(surf, rgb, (mid, mid), int(mid * 0.82))
    pygame.draw.circle(surf, _blend(rgb, (255, 255, 255), 0.7), (mid - 14, mid - 16), 14)
    return surf


class FruitSprites:
    """Fruit and half-fruit pictures, each made once per fruit, angle step and cut step.

    Every cache is bounded and drops its least recently used picture first, so a long game
    never grows without limit and nothing is scaled, turned or cut per frame. Pictures come
    trimmed to their visible pixels, each with the spot its top left goes (see fx.trimmed).
    """

    def __init__(self, art: Art) -> None:
        self._art = art
        self._base: dict[int, pygame.Surface] = {}
        self._turned: OrderedDict[tuple[int, int], tuple[pygame.Surface, Spot]] = OrderedDict()
        self._cuts: OrderedDict[tuple[int, int], list] = OrderedDict()
        self._tumbled: OrderedDict[tuple[int, int, int, int], tuple] = OrderedDict()
        self._splats: dict[tuple[int, int, int], tuple[pygame.Surface, Spot]] = {}
        self._splat_masters: dict[int, pygame.Surface] = {}

    def __len__(self) -> int:
        return len(self._turned) + len(self._cuts) + len(self._tumbled) + len(self._splats)

    def _fast(self, surf: pygame.Surface) -> pygame.Surface:
        return surf.convert_alpha() if pygame.display.get_surface() is not None else surf

    def _remember(self, cache: OrderedDict, key, limit: int, build):
        item = cache.get(key)
        if item is None:
            item = build()
            cache[key] = item
            while len(cache) > limit:
                cache.popitem(last=False)
        else:
            cache.move_to_end(key)
        return item

    def whole(self, kind: int, step: int) -> tuple[pygame.Surface, Spot]:
        """The fruit turned by `step` angle steps, trimmed, with the spot from its middle."""
        step %= 360 // ANGLE_STEP

        def build() -> tuple[pygame.Surface, Spot]:
            base = self._base.get(kind)
            if base is None:
                art = self._art.get(KINDS[kind][0])
                base = pygame.transform.smoothscale(art, (FRUIT_SIZE, FRUIT_SIZE))
                self._base[kind] = base
            img, spot = trimmed(pygame.transform.rotozoom(base, step * ANGLE_STEP, 1.0))
            return self._fast(img), spot

        return self._remember(self._turned, (kind, step), FRUIT_SPRITE_CACHE, build)

    def _halves(self, kind: int, cut: int) -> list:
        """Both halves of the upright fruit, cut along `cut` as seen on the upright fruit."""

        def build() -> list:
            self.whole(kind, 0)  # makes the shrunk upright picture
            halves = cut_fruit(self._base[kind], cut, KINDS[kind][2])
            return [(self._fast(img), off) for img, off in halves]

        return self._remember(self._cuts, (kind, cut), CUT_CACHE, build)

    def half(self, kind: int, cut: int, side: int, rot: float):
        """One half turned by rot: (picture, offset of its middle from the fruit's middle, spot).

        Draw it with its top left at the spot from the fruit's middle moved by the offset.
        The cut is made on the upright fruit and the half is turned afterwards, so a split
        costs a few pictures shared by every fruit of that kind, whatever its angle.
        """
        img, off = self._halves(kind, cut)[0 if side > 0 else 1]
        step = round(rot / ANGLE_STEP) % (360 // ANGLE_STEP)
        if step == 0:
            return img, off, (-(img.get_width() // 2), -(img.get_height() // 2))

        def build():
            angle = math.radians(step * ANGLE_STEP)
            dx, dy = off
            turned = (
                dx * math.cos(angle) + dy * math.sin(angle),
                -dx * math.sin(angle) + dy * math.cos(angle),
            )
            pic, spot = trimmed(pygame.transform.rotozoom(img, step * ANGLE_STEP, 1.0))
            return self._fast(pic), turned, spot

        return self._remember(self._tumbled, (kind, cut, side, step), TUMBLE_CACHE, build)

    def warmup(self) -> Iterator[None]:
        """Make every fruit picture and every cut, one per step, so no frame makes many at once."""
        for step in range(360 // ANGLE_STEP):
            for kind in range(len(KINDS)):
                self.whole(kind, step)
                yield
        for kind in range(len(KINDS)):
            for cut in range(CUT_STEPS):
                self._halves(kind, cut)
                yield

    def splat(self, kind: int, size: float, fade: int = 0) -> tuple[pygame.Surface, Spot]:
        """A splat mark at about `size`, faded to level `fade` of SPLAT_FADES, trimmed.

        The fade is baked into a few pictures: drawing one picture with a surface alpha on top
        of its own pixel alpha is about five times slower than a plain blit.
        """
        px = max(SPLAT_STEP, int(size) // SPLAT_STEP * SPLAT_STEP)
        key = (kind, px, fade)
        pic = self._splats.get(key)
        if pic is None:
            master = self._splat_masters.get(kind)
            if master is None:
                master = self._splat_masters[kind] = splat_master(KINDS[kind][1])
            pic = pygame.transform.smoothscale(master, (px, px))
            if fade:
                pic.fill(
                    (255, 255, 255, int(255 * SPLAT_FADES[fade])),
                    special_flags=pygame.BLEND_RGBA_MULT,
                )
            img, spot = trimmed(pic)
            pic = (self._fast(img), spot)
            if len(self._splats) >= SPLAT_SPRITE_CACHE:
                self._splats.clear()
            self._splats[key] = pic
        return pic


class FruitScene(CameraScene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.fruits: list[Fruit] = []
        self.halves: list[Half] = []
        self.splats: list[Splat] = []
        self.flashes: list[Flash] = []
        self.particles = Particles(PARTICLE_CAP)
        self.shake = Shake(ctx.rng)
        self.sprites = FruitSprites(ctx.art)
        self._warming = self.sprites.warmup()  # one picture a frame until all are made
        self.fx_sprites = SpriteCache(_master)
        self.steer_x = 0.0
        self.steer_y = 0.0
        self.cx, self.cy = WIDTH / 2.0, HEIGHT * 0.55
        self.cursor_dir = (0.0, -1.0)
        self.cursor_timer = 0.0  # the star appears on the first controller input
        self.cursor_pulse = 0.0
        self.trail_wait = 0.0
        self.toss_wait = 0.3
        self.recent: list[float] = []  # when each of the latest splashes happened
        self.last_cheer = -CHEER_GAP
        self.last_centre: tuple[float, float] | None = None
        self.last_centre_time = 0.0
        self.last_kind = -1
        self._background: pygame.Surface | None = None

    def settle(self) -> None:
        self.steer_x = 0.0
        self.steer_y = 0.0

    def object_count(self) -> int:
        return (
            len(self.fruits) + len(self.halves) + len(self.splats) + len(self.flashes)
            + len(self.particles)
        )  # fmt: skip

    # -- tossing -------------------------------------------------------------------------

    def _pick_kind(self) -> int:
        """A fruit that is not already in the air, if there is one, and never the last one twice."""
        rng = self.ctx.rng
        air = {f.kind for f in self.fruits}
        free = [k for k in range(len(KINDS)) if k not in air and k != self.last_kind]
        kind = rng.choice(free or list(range(len(KINDS))))
        self.last_kind = kind
        return kind

    def _toss(self, count: int, first_delay: float = 0.0) -> int:
        """Throw up to `count` fruits from below the bottom edge; returns how many were thrown."""
        rng = self.ctx.rng
        thrown = 0
        lanes = list(range(6))
        rng.shuffle(lanes)
        for i in range(count):
            if len(self.fruits) >= FRUIT_CAP:
                break
            lane_w = (WIDTH - 2 * FRUIT_SIZE) / 6
            x = FRUIT_SIZE + (lanes[i % 6] + rng.random()) * lane_w
            y = HEIGHT + FRUIT_SIZE * 0.7
            apex = rng.uniform(APEX_MIN, APEX_MAX)
            vy = -math.sqrt(2 * GRAVITY * (y - apex))
            vx = (WIDTH / 2 - x) * rng.uniform(0.05, 0.22) + rng.uniform(-50, 50)
            spin = rng.choice((-1, 1)) * rng.uniform(25, SPIN_MAX)
            self.fruits.append(
                Fruit(x, y, vx, vy, self._pick_kind(), rng.uniform(0, 360), spin,
                      age=-(first_delay + i * TOSS_STAGGER + rng.uniform(0, 0.06)))
            )  # fmt: skip
            thrown += 1
        return thrown

    def _on_screen(self, f: Fruit) -> bool:
        return f.age >= 0 and f.y < HEIGHT - VISIBLE_MARGIN

    # -- splashing -----------------------------------------------------------------------

    def _split(self, f: Fruit, cut_angle: float, loud: bool = True, rainbow: bool = False) -> None:
        """Split a fruit along `cut_angle` (radians): halves, juice, a splat, a flash, a shake."""
        rng = self.ctx.rng
        if f in self.fruits:
            self.fruits.remove(f)
        shown = round(f.angle / ANGLE_STEP) * ANGLE_STEP  # the angle the fruit was drawn at
        # The cut is stored as seen on the upright fruit, then turned with the half.
        local = (cut_angle + math.radians(shown)) % math.pi
        cut = round(local / (math.pi / CUT_STEPS)) % CUT_STEPS
        phi = cut * math.pi / CUT_STEPS - math.radians(shown)  # the cut line on the screen
        nx, ny = -math.sin(phi), math.cos(phi)  # the halves part along the line's normal
        for side in (1, -1):
            push = rng.uniform(230, 330)
            self.halves.append(
                Half(f.x + side * nx * 6, f.y + side * ny * 6,
                     f.vx * 0.5 + side * nx * push, f.vy * 0.4 + side * ny * push - 130,
                     f.kind, cut, side, float(shown), side * rng.uniform(70, 150))
            )  # fmt: skip
        del self.halves[: max(0, len(self.halves) - HALF_CAP)]
        self.splats.append(Splat(f.x, f.y, f.kind))
        del self.splats[: max(0, len(self.splats) - SPLAT_CAP)]
        self.flashes.append(Flash(f.x, f.y, f.kind))
        del self.flashes[:-2]
        self._juice(f.x, f.y, f.kind, phi)
        self.shake.kick(4.0, 0.2)
        now = self.time
        self.recent = [t for t in self.recent if now - t < COMBO_SECONDS] + [now]
        if rainbow or len(self.recent) >= COMBO_COUNT:
            self._rainbow(f.x, f.y, 12)
        if loud:
            self.ctx.sound.play("splat")
        if len(self.recent) >= COMBO_COUNT and now - self.last_cheer >= CHEER_GAP:
            self.last_cheer = now
            self.ctx.sound.play("cheer")

    def _juice(self, x: float, y: float, kind: int, phi: float) -> None:
        """Droplets in the fruit's colour, mostly out of the two sides of the cut."""
        rng = self.ctx.rng
        for i in range(DROPLETS):
            a = phi + math.pi / 2 + (math.pi if i % 2 else 0.0) + rng.uniform(-1.0, 1.0)
            v = rng.uniform(220, 640)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v - 140, rng.uniform(0.7, 1.3),
                         "dot", kind, rng.uniform(16, 32), gravity=900.0, drag=0.6)
            )  # fmt: skip

    def _rainbow(self, x: float, y: float, count: int) -> None:
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.2, 0.2)
            v = rng.uniform(260, 560)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v - 100, rng.uniform(0.9, 1.4),
                         "dot", RAINBOW_AT + i % len(RAINBOW), rng.uniform(18, 30),
                         gravity=700.0, drag=0.9)
            )  # fmt: skip

    def _sparkles(self, x: float, y: float, count: int, speed: float = 260.0) -> None:
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.2, 0.2)
            v = speed * rng.uniform(0.6, 1.1)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v, 0.6, "star",
                         RAINBOW_AT + rng.randrange(len(RAINBOW)), rng.uniform(24, 38), drag=2.4)
            )  # fmt: skip

    def _random_cut(self) -> float:
        return self.ctx.rng.uniform(0, math.pi)

    # -- the cursor ----------------------------------------------------------------------

    def _cursor_on(self) -> bool:
        return self.cursor_timer > 0

    def _wake_cursor(self) -> None:
        self.cursor_timer = CURSOR_LINGER

    def _splash_touched(self, x0: float, y0: float, x1: float, y1: float, cut: float) -> bool:
        """Splash every fruit the cursor touched going from (x0, y0) to (x1, y1)."""
        reach = FRUIT_SIZE / 2 + CURSOR_REACH
        hit = [
            f for f in self.fruits
            if self._on_screen(f) and f.age >= TOUCHABLE_AGE
            and _near_segment(f.x, f.y, x0, y0, x1, y1) <= reach
        ]  # fmt: skip
        for i, f in enumerate(hit):
            self._split(f, cut, loud=i == 0)
        return bool(hit)

    # -- input ---------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._press()
        elif action.kind is Kind.MOVE:
            self._jump(action.dx, action.dy)
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
            self.steer_y = max(-1.0, min(1.0, action.y))
        elif action.kind is Kind.SHAKE:
            self._shake(action.strength)

    def _press(self) -> None:
        """Splash the fruit nearest the cursor, then toss three fresh ones with a whoosh."""
        self._wake_cursor()
        self.cursor_pulse = 1.0
        live = [f for f in self.fruits if self._on_screen(f)]
        if live:
            near = min(live, key=lambda f: math.hypot(f.x - self.cx, f.y - self.cy))
            self._split(near, self._random_cut(), loud=True)
        count = self._toss(3)
        self.toss_wait = self.ctx.rng.uniform(TOSS_GAP_MIN, TOSS_GAP_MAX)
        rng = self.ctx.rng
        for _ in range(max(count, 1)):  # puffs at the bottom edge where the fruit leaves
            self._sparkles(rng.uniform(200, WIDTH - 200), HEIGHT - 30, 4, 300.0)
        self.ctx.sound.play("whoosh")

    def _jump(self, dx: int, dy: int) -> None:
        """Jump the cursor one step; fruit on the way is splashed."""
        self._wake_cursor()
        self.cursor_pulse = 1.0
        x0, y0 = self.cx, self.cy
        self.cx = max(40.0, min(WIDTH - 40.0, self.cx + dx * CURSOR_STEP))
        self.cy = max(40.0, min(HEIGHT - 40.0, self.cy + dy * CURSOR_STEP))
        if dx or dy:
            self.cursor_dir = (float(dx), float(dy))
        cut = math.atan2(self.cursor_dir[1], self.cursor_dir[0])
        splashed = self._splash_touched(x0, y0, self.cx, self.cy, cut)
        self._sparkles(self.cx, self.cy, 6, 220.0)
        if not splashed:
            self.ctx.sound.play("swish")

    def _shake(self, strength: float) -> None:
        """Splash every fruit on screen in one big juicy burst."""
        self._wake_cursor()
        self.last_cheer = self.time  # the one cheer below covers the whole burst
        for f in [f for f in self.fruits if self._on_screen(f)]:
            self._split(f, self._random_cut(), loud=False, rainbow=True)
        self._rainbow(self.cx, self.cy, 14)  # something happens even with nothing in the air
        self.shake.kick(9.0 + 7.0 * max(0.0, min(1.0, strength)), 0.5)
        self.ctx.sound.play("splat")
        self.ctx.sound.play("cheer")
        self.toss_wait = self.ctx.rng.uniform(0.5, 0.9)

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Splash every fruit that enough of the moving picture passes through."""
        centre = motion_centre(cells)
        if centre is None:
            return
        direction = None
        if self.last_centre is not None and self.time - self.last_centre_time < MOTION_MEMORY:
            dx, dy = centre[0] - self.last_centre[0], centre[1] - self.last_centre[1]
            if math.hypot(dx, dy) >= MIN_STROKE:
                direction = math.atan2(dy, dx)
        self.last_centre, self.last_centre_time = centre, self.time
        moving = set(cells)
        first = True
        for f in list(self.fruits):
            if not self._on_screen(f) or f.age < TOUCHABLE_AGE:
                continue
            if waved_through(f.x, f.y, FRUIT_RADIUS, moving):
                cut = self._random_cut() if direction is None else direction
                self._split(f, cut, loud=first)  # one splat sound per picture, however many
                first = False

    # -- time ----------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        super().update(dt)  # the clock moves on and the newest camera picture is seen
        self.shake.update(dt)
        next(self._warming, None)
        self._move_cursor(dt)
        for f in self.fruits:
            f.age += dt
            if f.age < 0:
                continue
            f.vy += GRAVITY * dt
            f.x += f.vx * dt
            f.y += f.vy * dt
            f.angle = (f.angle + f.spin * dt) % 360
            if (f.x < FRUIT_SIZE / 2 and f.vx < 0) or (f.x > WIDTH - FRUIT_SIZE / 2 and f.vx > 0):
                f.vx = -f.vx
        self.fruits = [
            f for f in self.fruits if not (f.age > 0.3 and f.vy > 0 and f.y > HEIGHT + FRUIT_SIZE)
        ]  # fell out of sight: it is simply tossed again later
        if self._cursor_on():
            self._splash_touched(self.cx, self.cy, self.cx, self.cy, self._cut_from_dir())
        self._keep_lively(dt)
        for h in self.halves:
            h.age += dt
            h.vy += GRAVITY * dt
            h.x += h.vx * dt
            h.y += h.vy * dt
            h.rot += h.spin * dt
        self.halves = [h for h in self.halves if h.y < HEIGHT + FRUIT_SIZE and h.age < 2.5]
        for s in self.splats:
            s.age += dt
        self.splats = [s for s in self.splats if s.age < SPLAT_SECONDS]
        for fl in self.flashes:
            fl.age += dt
        self.flashes = [fl for fl in self.flashes if fl.age < FLASH_SECONDS]
        self.particles.update(dt)

    def _cut_from_dir(self) -> float:
        return math.atan2(self.cursor_dir[1], self.cursor_dir[0])

    def _move_cursor(self, dt: float) -> None:
        self.cursor_pulse = max(0.0, self.cursor_pulse - dt / PULSE_SECONDS)
        mx, my = self.steer_x, self.steer_y
        moving = math.hypot(mx, my) > STEER_DEADZONE
        if moving:
            self._wake_cursor()
            x0, y0 = self.cx, self.cy
            self.cx = max(40.0, min(WIDTH - 40.0, self.cx + mx * CURSOR_SPEED * dt))
            self.cy = max(40.0, min(HEIGHT - 40.0, self.cy + my * CURSOR_SPEED * dt))
            self.cursor_dir = (mx, my)
            self.trail_wait -= dt
            if self.trail_wait <= 0 and (self.cx, self.cy) != (x0, y0):
                self.trail_wait = CURSOR_TRAIL_GAP
                self._sparkles(self.cx, self.cy, 1, 90.0)
        else:
            self.cursor_timer = max(0.0, self.cursor_timer - dt)

    def _keep_lively(self, dt: float) -> None:
        """Toss two or three fruits now and then, and at once when the air is empty."""
        rng = self.ctx.rng
        if not self.fruits:
            self.toss_wait = min(self.toss_wait, 0.3)
        self.toss_wait -= dt
        if self.toss_wait > 0:
            return
        self.toss_wait = rng.uniform(TOSS_GAP_MIN, TOSS_GAP_MAX)
        if len(self.fruits) <= 3:
            self._toss(rng.choice((2, 3)))

    # -- drawing -------------------------------------------------------------------------

    def draw(self, surface: pygame.Surface) -> None:
        if self.video is not None:
            surface.blit(self.video, (0, 0))
        else:
            if self._background is None:
                self._background = self.ctx.art.get("fruit_background")
            surface.blit(self._background, (0, 0))
        ox, oy = self.shake.offset()
        blits = self._marks(ox, oy)
        whole, half = self.sprites.whole, self.sprites.half
        for f in self.fruits:
            if f.age < 0 or f.y > HEIGHT + FRUIT_SIZE:
                continue
            img, (sx, sy) = whole(f.kind, round(f.angle / ANGLE_STEP))
            blits.append((img, (int(f.x) + ox + sx, int(f.y) + oy + sy)))
        for h in self.halves:
            img, (dx, dy), (sx, sy) = half(h.kind, h.cut, h.side, h.rot)
            blits.append((img, (int(h.x + dx) + ox + sx, int(h.y + dy) + oy + sy)))
        surface.fblits(blits)
        self.particles.draw(surface, self.fx_sprites)
        self._draw_cursor(surface)

    def _marks(self, ox: int, oy: int) -> list[tuple[pygame.Surface, tuple[int, int]]]:
        """The blits of splat marks and the quick glow behind a fresh splash, under the fruit."""
        blits = []
        for fl in self.flashes:
            k = 1.0 - fl.age / FLASH_SECONDS
            radius = max(72, round(FRUIT_SIZE * (0.55 + 0.4 * k) / 24) * 24)
            halo = glow(KINDS[fl.kind][1], radius)
            r = halo.get_width() // 2  # glows are square: the spot get_rect(center=...) gives
            blits.append((halo, (int(fl.x) + ox - r, int(fl.y) + oy - r)))
        for s in self.splats:
            size = SPLAT_SIZE * max(0.05, ease_out_back(s.age / SPLAT_GROW))
            gone = max(0.0, s.age - SPLAT_SECONDS * 0.35) / (SPLAT_SECONDS * 0.65)  # 0..1
            level = min(len(SPLAT_FADES) - 1, int(gone * len(SPLAT_FADES)))
            img, (sx, sy) = self.sprites.splat(s.kind, size, level)
            blits.append((img, (int(s.x) + ox + sx, int(s.y) + oy + sy)))
        return blits

    def _draw_cursor(self, surface: pygame.Surface) -> None:
        """A brush-like rainbow star that pops bigger on a press and shrinks away when idle."""
        if not self._cursor_on():
            return
        grow = ease_out_back(self.cursor_timer / 0.4)  # springs out of nothing, shrinks at the end
        pop = 1.0 + 0.35 * (bounce(self.cursor_pulse) if self.cursor_pulse > 0 else 0.0)
        size = (
            CURSOR_SIZE * min(1.0, max(0.0, grow)) * pop * (0.94 + 0.06 * math.sin(self.time * 6))
        )
        colour = RAINBOW_AT + int(self.time * 3) % len(RAINBOW)
        halo = glow((255, 244, 190), 72)
        pos = (int(self.cx), int(self.cy))
        surface.blit(halo, halo.get_rect(center=pos))
        img = self.fx_sprites.get("star", colour, size)
        surface.blit(img, img.get_rect(center=pos))


def _near_segment(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
    """How far the point is from the segment between (x0, y0) and (x1, y1)."""
    dx, dy = x1 - x0, y1 - y0
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / length2))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))
