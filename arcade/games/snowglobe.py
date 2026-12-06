"""Snow Globe: the room is inside a snow globe, and the snow answers everything.

Soft flakes fall, drift and settle into a bank along the bottom. Tilting the pad tips the
globe so the snow slides sideways, shaking it throws every flake and the bank into a swirl,
a press puffs in more snow, and a wave in front of the camera clears a path through the flakes.
With no camera the same snow falls over a winter night with a cabin. All drawn in code.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import CameraScene
from arcade.fx import Shake, bounce, ease_in_out, ease_out_back, glow, pieces, soft_shadow
from arcade.input import Action, Kind
from arcade.motion import CELL_H, CELL_W, motion_centre
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import SpriteCache

MAX_DT = 0.05  # a long pause (a slow frame) never throws the snow across the screen

# flakes
FLAKE_CAP = 300
AMBIENT = 160  # flakes that always fall; more come from presses and shakes, then melt into the bank
FLAKE_PX = (12, 20, 30)  # the three sizes, drawn once and cached
GLITTER_PX = (18, 26, 34)
SPARKLE_PX = 36  # the few big sparkly flakes
SPARKLE_CHANCE = 0.07
FALL = (34.0, 52.0, 74.0)  # px/s by size: big flakes are close and fall faster
DRIFT = (26.0, 20.0, 14.0)  # sideways sway by size
POP_SECONDS = 0.35  # a new flake swells in with a little overshoot
RELAX = 1.6  # per second: how fast a flake's speed returns to calm falling after a throw
TILT_PUSH = 230.0  # sideways speed at full tilt
SWIRL_ACCEL = 620.0
SWIRL_SECONDS = 3.5

# the snow bank
COLS = 80
COL_W = WIDTH / COLS
FLOOR = 16.0  # the bank never sinks below this
CAP = HEIGHT / 5  # nor rises above a fifth of the screen
ADD = 7.0  # bank height gained from one landed flake, spread over three columns
SINK = 0.02  # fraction of the bank's height that melts away per second
SLIDE = 2.0
SPREAD = 5.0  # how quickly the bank levels itself

# controller
GUST = 520.0
SHAKE_FLING_MAX = 70  # most flakes one shake lifts out of the bank
GLITTER_SECONDS = 5.0
PUFF = (34, 40, 22, 30)  # flakes for each of the four buttons
PARTICLE_CAP = 64
MOTION_PUSH = 300.0
MOTION_NUDGE = 10.0
MOTION_SPARKS = 3
MOTION_SOUND_GAP = 1.6

# fairy lights
LIGHTS = 18
SWAGS = 3

TONES = (
    (255, 255, 255), (244, 249, 255), (228, 240, 255),
    (212, 230, 252), (250, 250, 244), (236, 244, 255),
)  # fmt: skip
SPARKS = ((235, 245, 255), (255, 80, 80), (70, 225, 110), (255, 205, 80), (150, 200, 255))
BULBS = ((255, 80, 80), (255, 205, 90), (80, 225, 120), (110, 170, 255))
GLOW_RADII = (20, 28, 36, 44)
MASTER = 192
SHINE = 176  # size of each glass highlight, drawn small and blown up so it is soft
SHINE_TOP = 70
SHINE_TILE = 32
SHAKE_MARGIN = 32  # more than the biggest screen shake, in pixels


@dataclass(slots=True)
class Flake:
    x: float
    y: float
    vx: float
    vy: float
    size: int  # 0..2, an index into FLAKE_PX
    tone: int
    phase: float
    fall: float
    drift: float
    sparkle: bool = False
    glit: int = -1  # 0..2 is red, green or gold glitter; -1 is plain snow
    extra: bool = False  # not one of the ambient flakes: it melts into the bank when it lands
    age: float = 0.0
    alive: bool = True
    img: pygame.Surface | None = None  # the cached sprite; None while it still pops in or twinkles
    half: int = 0


# -- sprites -----------------------------------------------------------------------------


def _disc(surf: pygame.Surface, rgb: tuple[int, int, int], rim: tuple[int, int, int], peak: int):
    """A soft round blob: solid in the middle, fading to a pale blue rim and then to nothing."""
    c = MASTER // 2
    for i in range(24, 0, -1):
        t = i / 24
        alpha = peak if t < 0.5 else int(peak * (1 - (t - 0.5) / 0.5) ** 1.2)
        k = max(0.0, (t - 0.5) / 0.5)
        colour = tuple(int(a + (b - a) * k) for a, b in zip(rgb, rim, strict=True))
        pygame.draw.circle(surf, (*colour, alpha), (c, c), c * i // 24)


def master(kind: str, colour: int) -> pygame.Surface:
    surf = pygame.Surface((MASTER, MASTER), pygame.SRCALPHA)
    c = MASTER // 2
    if kind == "flake":
        # The blue rim keeps the flake visible over a bright room as well as a dark night.
        _disc(surf, TONES[colour], (110, 145, 215), 255)
    elif kind == "spark":  # a four-point twinkle with a soft halo
        rgb = SPARKS[colour]
        _disc(surf, rgb, rgb, 120)
        long, short = c * 0.97, c * 0.13
        points = [
            (c, c - long), (c + short, c - short), (c + long, c), (c + short, c + short),
            (c, c + long), (c - short, c + short), (c - long, c), (c - short, c - short),
        ]  # fmt: skip
        pygame.draw.polygon(surf, (*rgb, 255), points)
        pygame.draw.circle(surf, (255, 255, 255, 255), (c, c), c * 0.18)
    else:  # a small light bulb: a round glass body under a dark cap
        rgb = BULBS[colour]
        pygame.draw.rect(surf, (45, 70, 55), (c - 22, 6, 44, 36), border_radius=8)
        pygame.draw.circle(surf, tuple(v * 6 // 10 for v in rgb), (c, c + 22), c - 30)
        pygame.draw.circle(surf, rgb, (c, c + 22), c - 38)
        pygame.draw.circle(surf, (255, 255, 255), (c - 22, c + 2), 14)
    return surf


def _shine_sprite() -> pygame.Surface:
    """One soft curved highlight for the top left corner of the glass."""
    k = 4  # drawn four times too big, shrunk (which smooths the edge), then blown up (which blurs)
    big = pygame.Surface((48 * k, 48 * k), pygame.SRCALPHA)
    cx = cy = 46 * k
    outer, steps = 40.0 * k, 24
    arc = [math.pi * (1.02 + 0.44 * i / steps) for i in range(steps + 1)]
    out = [(cx + outer * math.cos(a), cy + outer * math.sin(a)) for a in arc]
    inner = [
        (cx + (outer - 6 * k * math.sin(math.pi * i / steps)) * math.cos(a),
         cy + (outer - 6 * k * math.sin(math.pi * i / steps)) * math.sin(a))
        for i, a in enumerate(arc)
    ]  # fmt: skip
    pygame.draw.polygon(big, (255, 255, 255, 150), out + inner[::-1])
    pygame.draw.circle(big, (255, 255, 255, 140), (cx - outer + 2 * k, cy + 9 * k), 2 * k)
    small = pygame.transform.smoothscale(big, (48, 48))
    return pygame.transform.smoothscale(small, (SHINE, SHINE))


# -- the night without a camera ------------------------------------------------------------


def _hill(base: float, a: float, b: float, p: float) -> list[tuple[int, int]]:
    return [
        (x, int(base + a * math.sin(x * 0.006 + p) + b * math.sin(x * 0.017 + p * 2)))
        for x in range(0, WIDTH + 16, 16)
    ]


def _hill_y(hill: list[tuple[int, int]], x: float) -> int:
    return hill[min(len(hill) - 1, int(x // 16))][1]


def _pine(surf: pygame.Surface, x: int, base: int, h: int) -> None:
    w = h * 0.62
    shadow = soft_shadow(w * 0.8, h * 0.09)
    surf.blit(shadow, shadow.get_rect(center=(x + h // 8, base + 2)))
    pygame.draw.rect(surf, (70, 48, 40), (x - h // 16, base - h // 6, h // 8, h // 6))
    for i in range(3):
        top = base - h + i * h * 0.22
        bottom = base - h * 0.14 - (2 - i) * h * 0.2
        half = w * (0.38 + 0.2 * i) / 2 * 1.2
        pygame.draw.polygon(surf, (22, 66, 62), [(x, top), (x - half, bottom), (x + half, bottom)])
        pygame.draw.polygon(
            surf, (226, 238, 250),
            [(x, top), (x - half * 0.45, top + (bottom - top) * 0.45),
             (x - half * 0.15, top + (bottom - top) * 0.36),
             (x + half * 0.18, top + (bottom - top) * 0.5),
             (x + half * 0.5, top + (bottom - top) * 0.42)],
        )  # fmt: skip


def _cabin(surf: pygame.Surface, x: int, base: int) -> None:
    w, h = 170, 92
    shadow = soft_shadow(w * 1.3, 30)
    surf.blit(shadow, shadow.get_rect(center=(x + 14, base + 4)))
    pygame.draw.rect(surf, (104, 64, 46), (x - w // 2, base - h, w, h), border_radius=4)
    for y in range(base - h + 16, base, 16):
        pygame.draw.line(surf, (82, 50, 38), (x - w // 2, y), (x + w // 2, y), 2)
    pygame.draw.rect(surf, (70, 44, 36), (x + w // 4, base - h - 40, 22, 40))  # chimney
    pygame.draw.rect(
        surf, (226, 238, 250), (x + w // 4 - 3, base - h - 46, 28, 10), border_radius=4
    )
    roof = [(x - w // 2 - 14, base - h + 4), (x, base - h - 52), (x + w // 2 + 14, base - h + 4)]
    pygame.draw.polygon(surf, (62, 42, 58), roof)
    pygame.draw.polygon(
        surf, (232, 242, 252),
        [(x - w // 2 - 14, base - h + 4), (x, base - h - 52), (x + w // 2 + 14, base - h + 4),
         (x + w // 2 - 6, base - h - 4), (x + w // 4, base - h + 6), (x, base - h - 30),
         (x - w // 4, base - h + 6), (x - w // 2 + 6, base - h - 4)],
    )  # fmt: skip
    window = pygame.Rect(0, 0, 40, 34)
    window.center = (x - w // 5, base - h // 2 - 2)
    halo = glow((255, 190, 90), 80)
    surf.blit(halo, halo.get_rect(center=window.center))
    pygame.draw.rect(surf, (255, 206, 120), window, border_radius=4)
    pygame.draw.line(surf, (120, 70, 40), window.midtop, window.midbottom, 3)
    pygame.draw.line(surf, (120, 70, 40), window.midleft, window.midright, 3)
    pygame.draw.rect(surf, (90, 56, 40), window, 3, border_radius=4)
    pygame.draw.rect(surf, (70, 44, 36), (x + w // 6, base - 56, 32, 56), border_radius=4)
    pygame.draw.circle(surf, (255, 206, 120), (x + w // 6 + 24, base - 28), 3)


def night_scene() -> pygame.Surface:
    """A deep blue winter night with soft hills, pines and a cabin, drawn once."""
    surf = pygame.Surface((WIDTH, HEIGHT))
    for y in range(HEIGHT):
        k = y / (HEIGHT - 1)
        top, bottom = (10, 16, 54), (52, 84, 148)
        colour = tuple(int(a + (b - a) * k) for a, b in zip(top, bottom, strict=True))
        pygame.draw.line(surf, colour, (0, y), (WIDTH, y))
    rng = random.Random(7)
    for _ in range(90):
        shade = rng.randint(150, 255)
        pygame.draw.circle(
            surf,
            (shade, shade, 255),
            (rng.randrange(WIDTH), rng.randrange(380)),
            rng.choice((1, 1, 2)),
        )
    moon = glow((255, 248, 215), 150)
    surf.blit(moon, moon.get_rect(center=(1040, 130)))
    pygame.draw.circle(surf, (255, 250, 228), (1040, 130), 44)
    pygame.draw.circle(surf, (238, 232, 204), (1054, 116), 9)
    pygame.draw.circle(surf, (238, 232, 204), (1028, 146), 6)
    far, mid, near = _hill(470, 26, 12, 0.6), _hill(545, 22, 10, 2.1), _hill(615, 16, 8, 4.0)
    for hill, colour in ((far, (62, 90, 150)), (mid, (110, 140, 196)), (near, (176, 200, 234))):
        pygame.draw.polygon(surf, colour, [(0, HEIGHT), *hill, (WIDTH, HEIGHT)])
    for x in (360, 430, 600, 660):
        _pine(surf, x, _hill_y(far, x) + 8, 90)
    cabin_x = 880
    _cabin(surf, cabin_x, _hill_y(mid, cabin_x) + 14)
    for x, h in ((150, 190), (235, 150), (1110, 200), (1190, 150), (520, 120), (730, 110)):
        _pine(surf, x, _hill_y(mid, x) + 14, h)
    return surf.convert() if pygame.display.get_surface() is not None else surf


def _uncover(surface: pygame.Surface, back: pygame.Surface, ox: int, oy: int) -> None:
    """Fill the edges a background drawn at (ox, oy) leaves bare with the background unmoved,
    as scrolling the frame would have left them."""
    if ox > 0:
        surface.blit(back, (0, 0), (0, 0, ox, HEIGHT))
    elif ox < 0:
        surface.blit(back, (WIDTH + ox, 0), (WIDTH + ox, 0, -ox, HEIGHT))
    if oy > 0:
        surface.blit(back, (0, 0), (0, 0, WIDTH, oy))
    elif oy < 0:
        surface.blit(back, (0, HEIGHT + oy), (0, HEIGHT + oy, WIDTH, -oy))


# -- the scene -------------------------------------------------------------------------------


class SnowGlobeScene(CameraScene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self._sprites = SpriteCache(master)
        self.particles = Particles(PARTICLE_CAP)
        self.shake = Shake(ctx.rng)
        self.tilt_x = 0.0
        self.tilt_y = 0.0
        self.gust_x = 0.0  # a blown gust slides the bank a little too, and fades
        self.swirl = 0.0  # 0..1, how hard the globe is still swirling
        self.swirl_dir = 1.0
        self.glitter = 0.0
        self.wave = -99.0  # where the blinking sequence is along the string of lights
        self.flash = 0.0
        self.light_bounce = 0.0
        self.bank_bounce = 0.0
        self.bank_kick = 0.0
        self.sound_wait = 0.0
        self.heights = [
            FLOOR + 9 + 4 * math.sin(i * 0.37) + 3 * math.sin(i * 0.11 + 1) for i in range(COLS)
        ]
        self.flakes: list[Flake] = []
        for _ in range(AMBIENT):
            self.flakes.append(self._new_flake(ctx.rng.random() * HEIGHT))
        for f in self.flakes:
            f.age = POP_SECONDS
            self._skin(f)
        self._build_lights()
        self._night: pygame.Surface | None = None
        shine = _shine_sprite()
        # The two glass highlights are thin arcs in 176 px squares: blitting only the pieces
        # that show saves the Pi about 0.6 ms a frame of clear pixels.
        self._shines = [
            (piece, (left + x, SHINE_TOP + y))
            for img, left in ((shine, 22), (pygame.transform.flip(shine, True, False),
                                            WIDTH - 22 - SHINE))
            for piece, (x, y) in pieces(img, SHINE_TILE)
        ]  # fmt: skip
        self._halos: dict[tuple[int, int], pygame.Surface] = {}  # (colour, level step)

    def settle(self) -> None:
        self.tilt_x = 0.0
        self.tilt_y = 0.0
        self.gust_x = 0.0

    def object_count(self) -> int:
        return len(self.flakes) + len(self.particles)

    # -- flakes ----------------------------------------------------------------------------

    def _new_flake(self, y: float, *, x: float | None = None, extra: bool = False) -> Flake:
        rng = self.ctx.rng
        size = rng.choices((0, 1, 2), (45, 35, 20))[0]
        fall = FALL[size] * rng.uniform(0.85, 1.15)
        flake = Flake(
            x=rng.uniform(0, WIDTH) if x is None else x,
            y=y,
            vx=0.0,
            vy=fall,
            size=size,
            tone=rng.randrange(len(TONES)),
            phase=rng.uniform(0, math.tau),
            fall=fall,
            drift=DRIFT[size] * rng.uniform(0.6, 1.2),
            sparkle=rng.random() < SPARKLE_CHANCE,
            extra=extra,
        )
        if self.glitter > 0 and rng.random() < 0.35:
            flake.glit = rng.randrange(3)
        return flake

    def _skin(self, f: Flake) -> None:
        """Pick the cached sprite a settled flake is drawn with."""
        if f.sparkle and f.glit < 0:
            f.img = None
            f.half = 0
            return
        if f.glit >= 0:
            f.img = self._sprites.get("spark", f.glit + 1, GLITTER_PX[f.size])
        else:
            f.img = self._sprites.get("flake", f.tone, FLAKE_PX[f.size])
        f.half = f.img.get_width() // 2

    def _add_flake(self, f: Flake) -> bool:
        if len(self.flakes) >= FLAKE_CAP:
            return False
        self._skin(f)
        self.flakes.append(f)
        return True

    def _land(self, col: int) -> None:
        h = self.heights
        for j, share in ((col - 1, 0.25), (col, 0.5), (col + 1, 0.25)):
            if 0 <= j < COLS:
                h[j] = min(CAP, h[j] + ADD * share)

    def _fly(self, dt: float) -> None:
        """Move every flake: gentle fall, tilt, swirl, then land in the bank."""
        heights = self.heights
        rng = self.ctx.rng
        tilt = self.tilt_x * TILT_PUSH
        # tilt * (0.5 + 0.25 * size), worked out once for the three sizes
        pushes = (tilt * 0.5, tilt * 0.75, tilt * 1.0)
        fall_scale = max(0.2, 1.0 + 0.7 * self.tilt_y)
        swirl = self.swirl * SWIRL_ACCEL * self.swirl_dir * dt
        sway = self.time * 0.7
        relax = min(1.0, RELAX * dt)
        sin, hypot = math.sin, math.hypot
        cx, cy = WIDTH / 2, HEIGHT / 2
        top, floor = 6.0, float(HEIGHT)
        landed = False
        # This loop runs for 300 flakes every frame and was most of the Pi's 2.7 ms update,
        # so each flake's numbers are read into locals once and written back once.
        for f in self.flakes:
            f.age += dt
            x, y, vx, vy = f.x, f.y, f.vx, f.vy
            vx += (pushes[f.size] + sin(sway + f.phase) * f.drift - vx) * relax
            vy += (f.fall * fall_scale - vy) * relax
            if swirl:
                dx, dy = x - cx, y - cy
                k = swirl / (hypot(dx, dy) + 60.0)
                vx -= dy * k
                lift = dx * k
                vy += lift * min(1.0, y / 160.0) if lift < 0 else lift
            x += vx * dt
            y += vy * dt
            if x < -20.0:
                x += WIDTH + 40.0
            elif x > WIDTH + 20.0:
                x -= WIDTH + 40.0
            if y < top and vy < 0:  # the glass lid: flakes bounce off it, on screen
                y = top
                vy = -vy * 0.5
            f.x, f.y, f.vx, f.vy = x, y, vx, vy
            col = int(x / COL_W)
            if col >= COLS:
                col = COLS - 1
            elif col < 0:
                col = 0
            if vy > 0 and y >= floor - heights[col] - 4:
                self._land(col)
                if f.extra:
                    f.alive = False
                    landed = True
                else:  # an ambient flake starts its fall again from the top
                    f.x = rng.uniform(0, WIDTH)
                    f.y = -rng.uniform(10, 60)
                    f.vx, f.vy, f.age = 0.0, f.fall, 0.0
                    if self.glitter > 0 and rng.random() < 0.35:
                        f.glit = rng.randrange(3)
                        self._skin(f)
        if landed:
            self.flakes = [f for f in self.flakes if f.alive]

    # -- the bank --------------------------------------------------------------------------

    def _bank(self, dt: float) -> None:
        h = self.heights
        keep = 1.0 - SINK * dt
        slide = self.tilt_x + self.gust_x
        rate = min(0.5, abs(slide) * SLIDE * dt) if abs(slide) > 0.05 else 0.0
        step = 1 if slide > 0 else -1
        level = min(1.0, SPREAD * dt)
        new = [FLOOR + (v - FLOOR) * keep for v in h]
        if rate:
            moved = [(v - FLOOR) * rate for v in new]
            for i in range(COLS):
                j = i + step
                if 0 <= j < COLS:
                    new[i] -= moved[i]
                    new[j] += moved[i]
        for i in range(COLS):
            left = new[i - 1] if i else new[i]
            right = new[i + 1] if i < COLS - 1 else new[i]
            h[i] = min(CAP, new[i] + ((left + right) / 2 - new[i]) * level)

    def _fling_from_bank(self, strength: float) -> None:
        """Shaking throws some of the snow in the bank up into the air as flakes."""
        n = min(FLAKE_CAP - len(self.flakes), round(strength * SHAKE_FLING_MAX))
        h = self.heights
        total = sum(v - FLOOR for v in h)
        if n <= 0 or total <= 0:
            return
        rng = self.ctx.rng
        frac = min(0.6, n * ADD / total)
        weights = [v - FLOOR + 0.01 for v in h]
        for i in range(COLS):
            h[i] -= (h[i] - FLOOR) * frac
        for col in rng.choices(range(COLS), weights, k=n):
            f = self._new_flake(HEIGHT - h[col] - 10, x=(col + rng.random()) * COL_W, extra=True)
            f.vx = rng.uniform(-300, 300)
            f.vy = -strength * rng.uniform(300, 900)
            f.age = POP_SECONDS
            self._add_flake(f)

    # -- input -----------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._press(action.button % 4)
        elif action.kind is Kind.MOVE:
            self._blow(action.dx, action.dy)
        elif action.kind is Kind.STEER:
            self.tilt_x = max(-1.0, min(1.0, action.x))
            self.tilt_y = max(-1.0, min(1.0, action.y))
        elif action.kind is Kind.SHAKE:
            self._shake(max(0.0, min(1.0, action.strength)))

    def _spark(
        self, x: float, y: float, vx: float, vy: float, colour: int, size: float, life: float = 1.0
    ):
        self.particles.add(
            Particle(x, y, vx, vy, life, "spark", colour, size, gravity=30.0, drag=1.2)
        )

    def _press(self, which: int) -> None:
        """A puff of extra snow from the top. The four buttons add a little of their own."""
        rng = self.ctx.rng
        if which == 1:
            self.glitter = GLITTER_SECONDS
            for f in self.flakes:
                if rng.random() < 0.35:
                    f.glit = rng.randrange(3)
                    self._skin(f)
        elif which == 2:
            self.wave = -3.0
        self.light_bounce = 1.0
        for _ in range(PUFF[which]):
            f = self._new_flake(-rng.uniform(10, 90), extra=True)
            f.vy = rng.uniform(120, 240)
            f.vx = rng.uniform(-40, 40)
            f.sparkle = which == 3 and rng.random() < 0.5
            f.glit = rng.randrange(3) if which == 1 else -1
            if not self._add_flake(f):
                break
        for _ in range(12):
            colour = rng.randrange(1, 4) if which == 1 else 0
            x, y = rng.uniform(0, WIDTH), rng.uniform(-10, 60)
            vx, vy = rng.uniform(-50, 50), rng.uniform(80, 200)
            self._spark(x, y, vx, vy, colour, rng.uniform(22, 36), 1.2)
        self.ctx.sound.play("twinkle")

    def _blow(self, dx: int, dy: int) -> None:
        """A gust in the pressed direction: flakes lurch along, streaks of snow whoosh past."""
        rng = self.ctx.rng
        for f in self.flakes:
            lift = 0.6 + 0.3 * f.size
            f.vx += dx * GUST * lift
            f.vy += dy * GUST * lift
        self.gust_x = float(dx)
        length = math.hypot(dx, dy) or 1.0
        for _ in range(10):
            x = rng.uniform(0, WIDTH) if dx == 0 else (WIDTH * 0.1 if dx > 0 else WIDTH * 0.9)
            y = rng.uniform(0, HEIGHT) if dy == 0 else (HEIGHT * 0.1 if dy > 0 else HEIGHT * 0.9)
            x += rng.uniform(-200, 200) * (dx == 0)
            y += rng.uniform(-200, 200) * (dy == 0)
            speed = rng.uniform(700, 1100)
            vx, vy = dx / length * speed, dy / length * speed
            size = rng.uniform(36, 66)
            self.particles.add(Particle(x, y, vx, vy, 0.7, "flake", 0, size, drag=2.2))
        self.ctx.sound.play("whoosh")

    def _shake(self, strength: float) -> None:
        """The main joy: every flake and the bank are thrown up and around, then drift back."""
        s = max(0.25, strength)
        rng = self.ctx.rng
        self.swirl = max(self.swirl, s)
        self.swirl_dir = rng.choice((-1.0, 1.0))
        for f in self.flakes:
            f.vy -= s * rng.uniform(250, 800)
            f.vx += s * rng.uniform(-350, 350)
        self._fling_from_bank(s)
        self.bank_kick, self.bank_bounce = s, 1.0
        self.shake.kick(3 + 9 * s, 0.5)
        self.flash = 1.0
        self.light_bounce = 1.0
        for _ in range(14):
            x, y = WIDTH / 2 + rng.uniform(-420, 420), HEIGHT / 2 + rng.uniform(-240, 200)
            vx, vy = rng.uniform(-180, 180), rng.uniform(-220, 60)
            self._spark(x, y, vx, vy, rng.choice((0, 0, 3, 4)), rng.uniform(26, 44), 1.4)
        self.ctx.sound.play("jingle")

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Moving cells push the flakes inside them away and swirl them, so an arm clears a path."""
        if not cells:
            return
        moving = set(cells)
        centre = motion_centre(moving)
        if centre is None:
            return
        mx, my = centre
        hypot, cos, sin = math.hypot, math.cos, math.sin
        for f in self.flakes:
            gx, gy = int(f.x / CELL_W), int(f.y / CELL_H)
            if 0 <= gx < GRID_W and 0 <= gy < GRID_H and gy * GRID_W + gx in moving:
                # A flake right at the middle of the movement still goes somewhere.
                dx, dy = f.x - mx + cos(f.phase) * 12, f.y - my + sin(f.phase) * 12
                d = hypot(dx, dy) + 1.0
                ux, uy = dx / d, dy / d
                f.vx += (ux - uy * 0.6) * MOTION_PUSH
                f.vy += (uy + ux * 0.6) * MOTION_PUSH
                f.x += ux * MOTION_NUDGE
                f.y += uy * MOTION_NUDGE
        rng = self.ctx.rng
        for i in rng.sample(cells, min(MOTION_SPARKS, len(cells))):
            x = (i % GRID_W + rng.random()) * CELL_W
            y = (i // GRID_W + rng.random()) * CELL_H
            self._spark(
                x, y, rng.uniform(-60, 60), rng.uniform(-90, -20), 0, rng.uniform(20, 34), 0.8
            )
        if len(cells) >= 3 and self.sound_wait <= 0:
            self.sound_wait = MOTION_SOUND_GAP
            self.ctx.sound.play("swish")

    # -- time ------------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        dt = min(dt, MAX_DT)
        self.sound_wait = max(0.0, self.sound_wait - dt)
        super().update(dt)  # the clock, and the newest camera picture, which may call see()
        self.swirl = max(0.0, self.swirl - dt / SWIRL_SECONDS)
        self.gust_x *= max(0.0, 1.0 - 1.4 * dt)
        self.flash = max(0.0, self.flash - dt * 1.6)
        self.light_bounce = max(0.0, self.light_bounce - dt * 1.7)
        self.bank_bounce = max(0.0, self.bank_bounce - dt * 1.6)
        if self.wave > -50:
            self.wave += dt * 16.0
            if self.wave > 2 * LIGHTS + 3:
                self.wave = -99.0
        if self.glitter > 0:
            self.glitter -= dt
            if self.glitter <= 0:
                for f in self.flakes:
                    if f.glit >= 0:
                        f.glit = -1
                        self._skin(f)
        self.shake.update(dt)
        self._fly(dt)
        self._bank(dt)
        self.particles.update(dt)

    # -- lights and drawing ------------------------------------------------------------------

    def _build_lights(self) -> None:
        """Three swags of fairy lights along the top: the wire's points and each bulb's spot."""
        per = LIGHTS // SWAGS
        span = WIDTH / SWAGS
        self.wire: list[list[tuple[int, int]]] = []
        for s in range(SWAGS):
            self.wire.append(
                [
                    (int(s * span + span * k / 24), int(8 + 36 * math.sin(math.pi * k / 24)))
                    for k in range(25)
                ]
            )
        self.bulbs: list[tuple[int, int, int]] = []  # x, y, colour
        for s in range(SWAGS):
            for k in range(per):
                u = (k + 0.5) / per
                x = s * span + span * u
                self.bulbs.append(
                    (int(x), int(8 + 36 * math.sin(math.pi * u)) + 12, (s * per + k) % len(BULBS))
                )

    def _light_level(self, i: int) -> float:
        wave = self.wave
        twinkle = 0.45 + 0.2 * math.sin(self.time * 2.1 + i * 1.3)
        if wave < -50:  # no blinking sequence running: it lights nothing
            return min(1.0, twinkle + 0.5 * self.flash)
        hit = max(
            max(0.0, 1 - abs(i - wave) / 2.5),
            max(0.0, 1 - abs(2 * LIGHTS - 1 - i - wave) / 2.5),
        )
        return min(1.0, twinkle + ease_in_out(hit) + 0.5 * self.flash)

    def _draw_lights(self, surface: pygame.Surface, ox: int = 0, oy: int = 0) -> None:
        for pts in self.wire:
            if ox or oy:
                pts = [(x + ox, y + oy) for x, y in pts]
            pygame.draw.lines(surface, (30, 60, 46), False, pts, 3)
        sprite = self._sprites.get
        pulse = bounce(self.light_bounce) * 0.25
        halos = self._halos
        blits = []
        for i, (x, y, colour) in enumerate(self.bulbs):
            x += ox
            y += oy
            grow = ease_out_back((self.time - 0.2 - i * 0.05) / 0.4)
            level = self._light_level(i)
            step = round(level * 3)
            if grow == 1.0:  # grown in: one of four halos per colour, kept here
                halo = halos.get((colour, step))
                if halo is None:
                    halo = halos[(colour, step)] = glow(BULBS[colour], GLOW_RADII[step])
            else:
                halo = glow(BULBS[colour], GLOW_RADII[step] * max(0.2, grow))
            r = halo.get_width() // 2  # the same spot as get_rect(center=...), without a Rect
            blits.append((halo, (x - r, y + 8 - r)))
            bulb = sprite("bulb", colour, 30 * max(0.1, grow) * (1.0 + pulse) * (0.9 + 0.2 * level))
            blits.append((bulb, (x - bulb.get_width() // 2, y - 8)))
        surface.fblits(blits)

    def _draw_bank(self, surface: pygame.Surface, ox: int = 0, oy: int = 0) -> None:
        squash = 1.0 - 0.3 * self.bank_kick * bounce(self.bank_bounce)
        floor = HEIGHT + oy
        top = [
            (int(i * COL_W + COL_W / 2) + ox, int(floor - v * squash))
            for i, v in enumerate(self.heights)
        ]
        # The outline runs past the screen's sides and bottom, so a shaken bank still reaches
        # every edge.
        left, right, bottom = -SHAKE_MARGIN, WIDTH + SHAKE_MARGIN, HEIGHT + SHAKE_MARGIN
        shape = [(left, bottom), (left, top[0][1]), *top, (right, top[-1][1]), (right, bottom)]
        shade = [(x, y + 12) for x, y in shape[1:-1]]
        pygame.draw.polygon(surface, (196, 216, 244), [(left, bottom), *shade, (right, bottom)])
        pygame.draw.polygon(surface, (247, 251, 255), shape)
        pygame.draw.aalines(surface, (255, 255, 255), False, top)

    def _changing_sprite(self, f: Flake) -> tuple[pygame.Surface, tuple[int, int]]:
        """The sprite and spot of a flake still popping in, or a sparkly one twinkling."""
        sprite = self._sprites.get
        scale = ease_out_back(f.age / POP_SECONDS) if f.age < POP_SECONDS else 1.0
        if f.sparkle and f.glit < 0:
            twinkle = 0.75 + 0.3 * math.sin(self.time * 5 + f.phase)
            img = sprite("spark", 0, SPARKLE_PX * scale * twinkle)
        elif f.glit >= 0:
            img = sprite("spark", f.glit + 1, GLITTER_PX[f.size] * scale)
        else:
            img = sprite("flake", f.tone, FLAKE_PX[f.size] * scale)
        half = img.get_width() // 2
        return img, (int(f.x) - half, int(f.y) - half)

    def draw(self, surface: pygame.Surface) -> None:
        if self.video is not None:
            back = self.video
        else:
            if self._night is None:
                self._night = night_scene()
            back = self._night
        # The screen shake draws everything moved by the offset. Scrolling the finished frame
        # instead cost the Pi a full-screen copy on every frame of a shake.
        ox, oy = self.shake.offset()
        surface.blit(back, (ox, oy))
        if ox or oy:
            _uncover(surface, back, ox, oy)
        # Most flakes have their sprite picked already; one comprehension with a plain tuple for
        # them is the least Python per flake, and fblits the quickest way to hand pygame 300
        # small blits.
        changing = self._changing_sprite
        blits = [
            (f.img, (int(f.x) - f.half, int(f.y) - f.half))
            if f.img is not None and f.age >= POP_SECONDS
            else changing(f)
            for f in self.flakes
        ]
        if ox or oy:
            blits = [(img, (x + ox, y + oy)) for img, (x, y) in blits]
        surface.fblits(blits)
        self._draw_bank(surface, ox, oy)
        self.particles.draw(surface, self._sprites, (ox, oy))
        self._draw_lights(surface, ox, oy)
        if ox or oy:
            surface.fblits([(img, (x + ox, y + oy)) for img, (x, y) in self._shines])
        else:
            surface.fblits(self._shines)
