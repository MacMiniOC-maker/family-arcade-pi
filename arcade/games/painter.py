"""Magic Painter: paint with your body, or with the controller when there is no camera.

One opaque paint layer the size of the screen sits on soft paper. Movement in front of the
webcam stamps glowing blobs of the current colour where it happened, the stick moves a thick
brush that paints as it goes and turns the colour around a rainbow wheel, a button stamps a
big shape with a squash-in bounce, and a shake wipes the picture clean with a diagonal sweep
of sparkles. Old paint fades slowly so the picture never turns to mud. The camera picture
(when there is one) is shown small in a corner, so the child sees themselves painting.

The paint layer is opaque and the camera is a small thumbnail (option b of the brief): that is
one full-screen opaque blit per frame whatever the camera does, and it fades to paper cleanly.
Everything on screen is drawn in code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from arcade import fx
from arcade.camera import GRID_W, Frame
from arcade.camscene import CameraScene
from arcade.input import Action, Kind
from arcade.motion import CELL_H, CELL_W, motion_centre
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import MASTER, OUTLINE, RAINBOW, SpriteCache, rainbow_master

COLOURS = len(RAINBOW)
PAPER = (248, 244, 232)

CAMERA_STAMPS = 12  # most blobs the moving cells of one camera picture stamp
LINE_STAMPS = 10  # most extra blobs between this picture's motion centre and the last one
LINE_GAP = 34.0
LINE_MAX = 760.0  # a longer jump is a new arrival, not a wave: no line
HUE_PER_PICTURE = 0.02  # the colour drifts on while someone paints with the camera
CAMERA_CHIME_GAP = 1.0

BLOB_SIZES = (44, 70, 104, 150)  # diameters
BRUSH_PATTERN = (2, 3, 2, 3, 3, 2)  # blob size index along a stroke, so it looks brushed
BRUSH_GAP = 22.0
BRUSH_STAMP_CAP = 28  # most blobs one frame of brush travel may stamp
BRUSH_EDGE = 50
MOVE_STEP = 110
STEER_SPEED = 720.0
STEER_EASE = 9.0  # how fast the brush speeds up and glides to a stop
HUE_STEER = 0.9  # colours per second at full stick

STAMP_SIZE = 208
STAMP_POP = 0.3  # seconds a shape takes to drop in and pop
STAMP_SECONDS = 0.6
STAMP_CAP = 6
SHAPES = ("star", "heart", "flower", "dot")

POT_SECONDS = 0.6
POT_CENTRE = (112, HEIGHT - 28)  # bottom-centre of the paint pot
THUMB = (320, 180)
THUMB_MARGIN = 28

FADE_PERIOD = 0.5  # seconds for every strip of the paint to take one fade step
FADE_STRIPS = 10
FADE_NUDGE = (3, 3, 3)  # the least each channel climbs back towards the paper per step
FADE_ALPHA = 14 # how much of the paper comes back on each step, out of 255

WIPE_SECONDS = 0.6
TILE = 80
WIPE_COLS, WIPE_ROWS = WIDTH // TILE, HEIGHT // TILE
WIPE_STEPS = WIPE_COLS + WIPE_ROWS - 1

PARTICLE_CAP = 240
SPARKLE_GAP = 0.05
SPRITE_LIMIT = 400


def master(kind: str, colour: int) -> pygame.Surface:
    """A flower, or one of the shared shapes, in one rainbow colour."""
    if kind != "flower":
        return rainbow_master(kind, colour)
    rgb = RAINBOW[colour]
    surf = pygame.Surface((MASTER, MASTER), pygame.SRCALPHA)
    c = MASTER / 2
    for fill, k in ((OUTLINE, 1.0), (rgb, 0.82)):
        for i in range(6):
            a = math.tau * i / 6
            pygame.draw.circle(
                surf, fill, (c + math.cos(a) * 0.29 * MASTER, c + math.sin(a) * 0.29 * MASTER),
                0.205 * MASTER * k,
            )  # fmt: skip
        pygame.draw.circle(surf, fill, (c, c), 0.2 * MASTER * k)
    pygame.draw.circle(surf, (255, 214, 64), (c, c), 0.15 * MASTER)
    pygame.draw.circle(surf, (255, 244, 170), (c - 6, c - 6), 0.07 * MASTER)
    return surf


def blob(colour: int, px: int) -> pygame.Surface:
    """A soft round blob of paint: solid and a little lighter in the middle, clear at the edge."""
    lr = max(4, px // 4)
    small = pygame.Surface((2 * lr, 2 * lr), pygame.SRCALPHA)
    r, g, b = RAINBOW[colour]
    for ring in range(lr, 0, -1):
        k = ring / lr  # 1 at the rim, 0 in the middle
        shine = 0.3 * (1 - k)
        rgb = (int(r + (255 - r) * shine), int(g + (255 - g) * shine), int(b + (255 - b) * shine))
        alpha = int(215 * min(1.0, (1 - k) / 0.42) ** 0.8)
        pygame.draw.circle(small, (*rgb, alpha), (lr, lr), ring)
    return pygame.transform.smoothscale(small, (px, px))


def pot_master(colour: int) -> pygame.Surface:
    """A chunky paint pot with a drip, drawn once per colour."""
    rgb = RAINBOW[colour]
    surf = pygame.Surface((136, 144), pygame.SRCALPHA)
    body = [(20, 56), (116, 56), (106, 132), (30, 132)]
    pygame.draw.polygon(surf, (236, 238, 248), body)
    pygame.draw.polygon(surf, rgb, [(24, 84), (112, 84), (109, 104), (27, 104)])
    pygame.draw.polygon(surf, OUTLINE, body, 6)
    pygame.draw.ellipse(surf, rgb, pygame.Rect(14, 32, 108, 46))
    pygame.draw.ellipse(surf, OUTLINE, pygame.Rect(14, 32, 108, 46), 6)
    pygame.draw.ellipse(surf, (255, 255, 255), pygame.Rect(36, 41, 34, 12))
    pygame.draw.rect(surf, rgb, pygame.Rect(82, 66, 20, 34), border_radius=10)
    pygame.draw.circle(surf, rgb, (92, 104), 11)
    pygame.draw.line(surf, OUTLINE, (82, 70), (82, 100), 3)
    return surf


def make_paper(rng) -> pygame.Surface:
    """Soft off-white paper with faint fibres and slightly darker edges, drawn once."""
    surf = pygame.Surface((WIDTH, HEIGHT))
    surf.fill(PAPER)
    for i in range(18):  # a vignette: rings that get lighter towards the middle
        shade = int(12 * (1 - i / 18) ** 2)
        rect = pygame.Rect(i * 5, i * 3, WIDTH - i * 10, HEIGHT - i * 6)
        pygame.draw.rect(surf, tuple(c - shade for c in PAPER), rect, 5)
    for _ in range(1600):
        x, y = rng.randrange(WIDTH), rng.randrange(HEIGHT)
        a, length = rng.uniform(0, math.pi), rng.randint(5, 18)
        shade = rng.randint(-9, 2)
        colour = tuple(max(0, min(255, c + shade)) for c in PAPER)
        pygame.draw.line(surf, colour, (x, y), (x + math.cos(a) * length, y + math.sin(a) * length))
    return surf.convert() if pygame.display.get_surface() is not None else surf


@dataclass(slots=True)
class Stamp:
    """A big shape dropping onto the picture; it is baked into the paint when it lands."""

    kind: str
    colour: int
    x: float
    y: float
    age: float = 0.0


class PainterScene(CameraScene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.paper = make_paper(ctx.rng)
        self.paint = self.paper.copy()
        self.fade_paper = self.paper.copy()
        self.fade_paper.set_alpha(FADE_ALPHA)
        self.bx, self.by = WIDTH / 2, HEIGHT / 2
        self.vx = self.vy = 0.0
        self.steer_x = self.steer_y = 0.0
        self.hue = float(ctx.rng.randrange(COLOURS))
        self.pot_t = 0.0
        self.hop = 0.0
        self.carry = 0.0
        self.travelled = 0.0
        self.sparkle_wait = 0.0
        self.chime_wait = 0.0
        self.fade_clock = 0.0
        self.fade_strip = 0
        self.wipe: float | None = None  # seconds into the sweep; None when not wiping
        self._wiped = -1  # the last diagonal of tiles already cleaned
        self.last_centre: tuple[float, float] | None = None
        self.thumb: pygame.Surface | None = None
        self.stamps: list[Stamp] = []
        self.particles = Particles(PARTICLE_CAP)
        self._sprites = SpriteCache(master)
        self._blobs: dict[tuple[int, int], pygame.Surface] = {}
        self._sized: dict[tuple[str, int, int, int], pygame.Surface] = {}
        self._pots: dict[tuple[int, int, int], pygame.Surface] = {}
        self._pot_masters: dict[int, pygame.Surface] = {}

    @property
    def colour(self) -> int:
        return int(self.hue) % COLOURS

    def close(self) -> None:
        super().close()
        self.thumb = None

    def settle(self) -> None:
        self.steer_x = self.steer_y = 0.0
        self.vx = self.vy = 0.0

    def object_count(self) -> int:
        return len(self.particles) + len(self.stamps)

    # -- colour --------------------------------------------------------------------------

    def _turn(self, hue: float) -> None:
        before = self.colour
        self.hue = hue % COLOURS
        if self.colour != before:
            self.pot_t = 1.0

    # -- painting ------------------------------------------------------------------------

    def _blob(self, colour: int, size: int) -> pygame.Surface:
        img = self._blobs.get((colour, size))
        if img is None:
            img = blob(colour, BLOB_SIZES[size])
            if pygame.display.get_surface() is not None:
                img = img.convert_alpha()
            self._blobs[(colour, size)] = img
        return img

    def _dab(self, x: float, y: float, size: int, colour: int | None = None) -> None:
        img = self._blob(self.colour if colour is None else colour, size)
        self.paint.blit(img, img.get_rect(center=(int(x), int(y))))

    def _stroke(self, x0: float, y0: float, x1: float, y1: float) -> None:
        """Brush blobs along a line, evenly spaced however fast the brush moved."""
        d = math.hypot(x1 - x0, y1 - y0)
        pos, count = self.carry, 0
        while pos <= d and count < BRUSH_STAMP_CAP:
            k = pos / d if d else 0.0
            self.travelled += BRUSH_GAP
            size = BRUSH_PATTERN[int(self.travelled / BRUSH_GAP) % len(BRUSH_PATTERN)]
            self._dab(x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, size)
            pos += BRUSH_GAP
            count += 1
        self.carry = 0.0 if count >= BRUSH_STAMP_CAP else pos - d

    def _move_brush(self, dx: float, dy: float) -> None:
        x = max(BRUSH_EDGE, min(WIDTH - BRUSH_EDGE, self.bx + dx))
        y = max(BRUSH_EDGE, min(HEIGHT - BRUSH_EDGE, self.by + dy))
        self._stroke(self.bx, self.by, x, y)
        self.bx, self.by = x, y

    def _sparkle(self, n: int = 1) -> None:
        rng = self.ctx.rng
        for _ in range(n):
            self.particles.add(
                Particle(
                    self.bx + rng.uniform(-14, 14), self.by + rng.uniform(-14, 14),
                    rng.uniform(-70, 70), rng.uniform(-130, -30), 0.6, "star",
                    (self.colour + rng.choice((0, 1, 6))) % COLOURS, rng.uniform(22, 38),
                )
            )  # fmt: skip

    # -- camera --------------------------------------------------------------------------

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Each moving cell (a dozen at most) stamps a blob; fast movement leaves a line."""
        self.thumb = pygame.transform.scale(frame.image, THUMB)
        if not cells:
            self.last_centre = None
            return
        rng = self.ctx.rng
        for i in rng.sample(cells, min(CAMERA_STAMPS, len(cells))):
            x = (i % GRID_W + rng.random()) * CELL_W
            y = (i // GRID_W + rng.random()) * CELL_H
            self._dab(x, y, rng.choice((0, 1, 1, 2)))
        centre = motion_centre(cells)
        if self.last_centre is not None and centre is not None:
            (x0, y0), (x1, y1) = self.last_centre, centre
            d = math.hypot(x1 - x0, y1 - y0)
            if LINE_GAP < d < LINE_MAX:
                n = min(LINE_STAMPS, int(d / LINE_GAP))
                for j in range(1, n + 1):
                    k = j / (n + 1)
                    self._dab(x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, rng.choice((1, 2)))
        self.last_centre = centre
        self._turn(self.hue + HUE_PER_PICTURE)
        if len(cells) >= 3 and self.chime_wait <= 0:
            self.chime_wait = CAMERA_CHIME_GAP
            self.ctx.sound.play("twinkle")

    # -- input ---------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._press(action.button)
        elif action.kind is Kind.MOVE:
            self._move_brush(action.dx * MOVE_STEP, action.dy * MOVE_STEP)
            self._turn(int(self.hue) + 1)
            self.hop = 1.0
            self._sparkle(6)
            self.ctx.sound.play("bounce")
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
            self.steer_y = max(-1.0, min(1.0, action.y))
        elif action.kind is Kind.SHAKE and self.wipe is None:
            self.wipe, self._wiped = 0.0, -1
            self.stamps.clear()
            self.ctx.sound.play("swish")

    def _press(self, button: int) -> None:
        """Stamp a big shape at the brush: it drops in, squashes, and splats a few droplets."""
        rng = self.ctx.rng
        if len(self.stamps) >= STAMP_CAP:
            self._bake(self.stamps.pop(0))
        self.stamps.append(Stamp(SHAPES[button % len(SHAPES)], self.colour, self.bx, self.by))
        self.hop = 1.0
        self._dab(self.bx, self.by, 3)  # a splat of paint under the shape
        for _ in range(8):
            a = rng.uniform(-math.pi, 0)
            speed = rng.uniform(220, 460)
            self.particles.add(
                Particle(self.bx, self.by, math.cos(a) * speed, math.sin(a) * speed, 0.8, "dot",
                         self.colour, rng.uniform(16, 28), gravity=1000.0)
            )  # fmt: skip
        self.ctx.sound.play("splat")

    # -- time ----------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        self.pot_t = max(0.0, self.pot_t - dt / POT_SECONDS)
        self.hop = max(0.0, self.hop - dt / 0.35)
        self.chime_wait = max(0.0, self.chime_wait - dt)
        self.sparkle_wait = max(0.0, self.sparkle_wait - dt)
        super().update(dt)  # the clock moves on and the newest camera picture is seen
        if self.video is None:
            self.thumb = None
        self._steer(dt)
        self._drop_stamps(dt)
        self._sweep(dt)
        self._fade(dt)
        self.particles.update(dt)

    def _steer(self, dt: float) -> None:
        """Ease the brush towards the stick, paint along its path and turn the colour."""
        ease = min(1.0, STEER_EASE * dt)
        self.vx += (self.steer_x * STEER_SPEED - self.vx) * ease
        self.vy += (self.steer_y * STEER_SPEED - self.vy) * ease
        speed = math.hypot(self.vx, self.vy)
        if speed < 4.0 and not (self.steer_x or self.steer_y):
            self.vx = self.vy = 0.0
            return
        self._move_brush(self.vx * dt, self.vy * dt)
        self._turn(self.hue + self.steer_x * HUE_STEER * dt)
        if speed > 80 and self.sparkle_wait <= 0:
            self.sparkle_wait = SPARKLE_GAP
            self._sparkle()
        if speed > 200 and self.chime_wait <= 0:
            self.chime_wait = CAMERA_CHIME_GAP
            self.ctx.sound.play("twinkle")

    def _drop_stamps(self, dt: float) -> None:
        for s in self.stamps:
            s.age += dt
        for s in [s for s in self.stamps if s.age >= STAMP_SECONDS]:
            self.stamps.remove(s)
            self._bake(s)

    def _bake(self, s: Stamp) -> None:
        img = self._shape(s.kind, s.colour, STAMP_SIZE, STAMP_SIZE)
        self.paint.blit(img, img.get_rect(center=(int(s.x), int(s.y))))

    def _sweep(self, dt: float) -> None:
        """Wipe the paint back to paper one diagonal of tiles at a time, with sparkles."""
        if self.wipe is None:
            return
        rng = self.ctx.rng
        self.wipe += dt
        reached = min(WIPE_STEPS - 1, int(self.wipe / WIPE_SECONDS * WIPE_STEPS))
        for d in range(self._wiped + 1, reached + 1):
            for col in range(max(0, d - WIPE_ROWS + 1), min(WIPE_COLS, d + 1)):
                rect = pygame.Rect(col * TILE, (d - col) * TILE, TILE, TILE)
                self.paint.blit(self.paper, rect.topleft, rect)
                if rng.random() < 0.5:
                    self.particles.add(
                        Particle(rect.centerx + rng.uniform(-30, 30), rect.centery + rng.uniform(-30, 30),  # noqa: E501
                                 rng.uniform(-60, 60), rng.uniform(-160, -40), 0.7, "star",
                                 (d // 2) % COLOURS, rng.uniform(30, 52), drag=1.0)
                    )  # fmt: skip
        self._wiped = reached
        if self.wipe >= WIPE_SECONDS and reached >= WIPE_STEPS - 1:
            self.wipe = None

    def _fade(self, dt: float) -> None:
        """Bring the paper back a little: one strip of the picture per step, so no frame
        pays for the whole screen."""
        self.fade_clock += dt
        step = FADE_PERIOD / FADE_STRIPS
        rows = HEIGHT // FADE_STRIPS
        for _ in range(FADE_STRIPS):  # never more than a full pass, even after a long frame
            if self.fade_clock < step:
                break
            self.fade_clock -= step
            rect = pygame.Rect(0, self.fade_strip * rows, WIDTH, rows)
            self.paint.blit(self.fade_paper, rect.topleft, rect)
            # Alpha blending rounds to nothing near the paper, so also nudge every channel
            # up a few levels and cap it at the paper: faint stains finish fading.
            self.paint.fill(FADE_NUDGE, rect, special_flags=pygame.BLEND_RGB_ADD)
            self.paint.blit(self.paper, rect.topleft, rect, special_flags=pygame.BLEND_RGB_MIN)
            self.fade_strip = (self.fade_strip + 1) % FADE_STRIPS
        self.fade_clock = min(self.fade_clock, step)

    # -- drawing -------------------------------------------------------------------------

    def _shape(self, kind: str, colour: int, w: float, h: float) -> pygame.Surface:
        """A shape squashed to about w x h, from a small bounded cache."""
        pw, ph = max(8, int(w) // 8 * 8), max(8, int(h) // 8 * 8)
        key = (kind, colour, pw, ph)
        img = self._sized.get(key)
        if img is None:
            if len(self._sized) >= SPRITE_LIMIT:
                self._sized.clear()
            img = pygame.transform.smoothscale(master(kind, colour), (pw, ph))
            if pygame.display.get_surface() is not None:
                img = img.convert_alpha()
            self._sized[key] = img
        return img

    def _draw_stamp(self, surface: pygame.Surface, s: Stamp) -> None:
        if s.age < STAMP_POP:
            t = s.age / STAMP_POP
            size = STAMP_SIZE * fx.ease_out_back(t)
            w = h = size
            cy = s.y - (1 - fx.ease_out_cubic(t)) * 70
            shadow = 0.5 + 0.5 * t
        else:
            t = 1 - (s.age - STAMP_POP) / (STAMP_SECONDS - STAMP_POP)
            sx, sy = fx.squash(fx.bounce(t), 0.22)
            w, h = STAMP_SIZE * sx, STAMP_SIZE * sy
            cy = s.y + (STAMP_SIZE - h) / 2  # the bottom stays on the paper
            shadow = 1.0
        if w < 8 or h < 8:
            return
        floor = s.y + STAMP_SIZE * 0.42
        sh = fx.soft_shadow(STAMP_SIZE * 0.8 * shadow, STAMP_SIZE * 0.22 * shadow)
        surface.blit(sh, sh.get_rect(center=(int(s.x), int(floor))))
        img = self._shape(s.kind, s.colour, w, h)
        surface.blit(img, img.get_rect(center=(int(s.x), int(cy))))

    def _draw_thumb(self, surface: pygame.Surface) -> None:
        if self.thumb is None:
            return
        rect = self.thumb.get_rect(bottomright=(WIDTH - THUMB_MARGIN, HEIGHT - THUMB_MARGIN))
        shadow = fx.soft_shadow(rect.w, rect.h)
        surface.blit(shadow, shadow.get_rect(center=(rect.centerx, rect.centery + 10)))
        pygame.draw.rect(surface, (255, 255, 255), rect.inflate(16, 16), border_radius=16)
        pygame.draw.rect(surface, OUTLINE, rect.inflate(16, 16), 4, border_radius=16)
        surface.blit(self.thumb, rect)

    def _draw_pot(self, surface: pygame.Surface) -> None:
        """The paint pot squashes and hops whenever the colour changes."""
        sx, sy = fx.squash(fx.bounce(self.pot_t), 0.28) if self.pot_t else (1.0, 1.0)
        base = self._pot_masters.get(self.colour)
        if base is None:
            base = self._pot_masters[self.colour] = pot_master(self.colour)
        w, h = int(base.get_width() * sx) // 4 * 4, int(base.get_height() * sy) // 4 * 4
        key = (self.colour, w, h)
        img = self._pots.get(key)
        if img is None:
            if len(self._pots) >= SPRITE_LIMIT:
                self._pots.clear()
            img = pygame.transform.smoothscale(base, (w, h))
            if pygame.display.get_surface() is not None:
                img = img.convert_alpha()
            self._pots[key] = img
        hop = math.sin(math.pi * (1 - self.pot_t)) * 26 if self.pot_t else 0.0
        shadow = fx.soft_shadow(84, 16)
        surface.blit(shadow, shadow.get_rect(center=(POT_CENTRE[0], POT_CENTRE[1] - 4)))
        surface.blit(img, img.get_rect(midbottom=(POT_CENTRE[0], POT_CENTRE[1] - int(hop))))

    def _draw_brush(self, surface: pygame.Surface) -> None:
        hop = math.sin(math.pi * (1 - self.hop)) * 30 if self.hop else 0.0
        centre = (int(self.bx), int(self.by - hop))
        shadow = fx.soft_shadow(70, 24)
        surface.blit(shadow, shadow.get_rect(center=(centre[0], int(self.by) + 34)))
        glow = fx.glow(RAINBOW[self.colour], 72)
        surface.blit(glow, glow.get_rect(center=centre))
        tip = self._sprites.get("dot", self.colour, 64)
        surface.blit(tip, tip.get_rect(center=centre))
        twinkle = 30 + 10 * math.sin(self.time * 9)
        star = self._sprites.get("star", (self.colour + 6) % COLOURS, twinkle)
        surface.blit(star, star.get_rect(center=(centre[0] + 30, centre[1] - 32)))

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(self.paint, (0, 0))
        for s in self.stamps:
            self._draw_stamp(surface, s)
        self.particles.draw(surface, self._sprites)
        self._draw_thumb(surface)
        self._draw_pot(surface)
        self._draw_brush(surface)

