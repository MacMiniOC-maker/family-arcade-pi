"""Rocket Ride: a rocket flies up through space with the player's own head in its window.

Tilt or the stick flies the rocket round the screen, a press fires a glowing bolt, and bolts
burst tumbling asteroids into gems. Gems light a ring of lights round the window; a full ring
is a rainbow boost. A friendly alien flies across now and then. A direction is a barrel-roll
dash and a shake is hyperspace. When the camera sees a face, that face is cropped out of the
camera picture and shown live in the round window; with no camera, no face for a second, or
no working OpenCV, one of the animal friends pilots instead.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

import pygame

from arcade.camera import Frame
from arcade.camscene import CameraScene
from arcade.faces import Face, FaceTracker
from arcade.fx import Shake, bounce, glow, squash, trimmed
from arcade.input import Action, Kind
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import RAINBOW, SpriteCache

# The rocket. The art is 420 px square with a navy round window centred at (207, 196).
SHIP_SIZE = 270
SHIP_SCALE = SHIP_SIZE / 420
WIN_DX, WIN_DY = (207 - 210) * SHIP_SCALE, (196 - 210) * SHIP_SCALE  # from the picture centre
WIN_R = 78 * SHIP_SCALE
PILOT_SIZE = round(2 * WIN_R) + 3  # a little over the window so no navy rim shows
RING_R = 89 * SHIP_SCALE  # the lights sit on the white ring round the window
RING_LIGHTS = 12
NOZZLES = ((-43.0, 112.0), (38.6, 112.0))  # engine flames, from the picture centre
NOSE = 128.0  # a bolt leaves this far above the rocket's centre
SHIP_HIT_R = 80.0

HOME = (WIDTH / 2, 500.0)
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 130, 140, 105
FLY_SPEED = 560.0  # px a second at full tilt
FLY_EASE = 9.0
IDLE_HOME_SECONDS = 3.0  # untouched this long, the rocket drifts back to the lower middle
LEAN_MAX = 20.0  # degrees at full speed
LEAN_SPRING, LEAN_DAMP = 60.0, 7.0
STEER_SOUND_ON, STEER_SOUND_OFF = 0.5, 0.3
DASH_SPEED = 1500.0
DASH_DECAY = 5.5
ROLL_SECONDS = 0.6

ANGLE_STEP = 5.0  # the rocket's lean is drawn in 5 degree steps
PICTURE_BUILDS = 1  # new turned pictures made in one frame; past that a near one is lent
ROCK_ANGLE_STEP = 15.0
SHIP_CACHE = 150  # about 100 to 120 (lean, width, height) looks are reachable in play
ROCK_CACHE = 3 * 3 * round(360 / ROCK_ANGLE_STEP) + 4  # every art, size and turn step
ALIEN_CACHE = 24  # its widths while it spins
PILOT_CACHE = 120  # squashed copies of the window picture

# Bolts: (shape, colour in RAINBOW, sound), one per button in turn.
BOLTS = (("star", 2, "twinkle"), ("heart", 11, "pop"), ("dot", 6, "pop"), ("star", 10, "twinkle"))
BOLT_SPEED = 1150.0
BOLT_SIZE = 46.0
BOLT_CAP = 28
BOLT_HIT_R = 24.0

# Asteroids.
ROCK_CAP = 7
ROCK_SIZES = (110, 135, 160)
GOLD_CHANCE = 0.14
ROCK_KINDS = ("asteroid_grey", "asteroid_brown")
START_ROCKS = 3
SPAWN_SECONDS_FEW, SPAWN_SECONDS_MANY = 0.5, 1.5  # below 4 asteroids it refills quickly
ROCK_BOUNCE_SECONDS = 0.9

# Gems and the ring of lights.
GEM_CAP = 36
GEM_SIZE = 54
GEM_HOME_ACCEL = 2200.0
GEM_DRAG = 2.4
GEM_PICKUP_R = 55.0
COMBO_GAP = 1.0
COMBO_SOUNDS = ("chime", "sparkle", "chime", "twinkle", "sparkle")
SOUND_GAP = 0.07  # a rush of gems at once is a run of chimes, not a wall of noise

BOOST_SECONDS = 4.0
BOOST_FAN = (-0.5, -0.25, 0.0, 0.25, 0.5)  # radians off straight up
BOOST_FIRE_GAP = 0.25
HYPER_SECONDS = 1.3

# The alien.
ALIEN_SIZE = 170
ALIEN_R = 75.0
ALIEN_SPEED = 210.0
ALIEN_FIRST, ALIEN_GAP = 4.5, (8.0, 13.0)
ALIEN_SPIN_SECONDS = 0.8

# Stars: (count, px a second, dot sizes, colour); the far layer is slow and dim.
STAR_LAYERS = (
    (34, 60.0, (2, 3), (150, 165, 235)),
    (24, 150.0, (3, 4), (210, 218, 255)),
    (14, 310.0, (4, 6), (255, 255, 255)),
)
STREAK_SECONDS = 0.035  # a streak is this many seconds of travel long
STREAK_MIN = 14
STREAK_STEP = 16
FLOW_EASE = 5.0
BOOST_FLOW = 2.6
HYPER_FLOW = 9.0

PLANETS = ("planet_ring", "planet_candy", "planet_moon")
PLANET_SIZE = 270
PLANET_SPEED = 38.0
PLANET_FIRST, PLANET_GAP = 1.2, (3.0, 7.0)

# The pilot in the window.
GROW = 1.5  # the crop is the face box grown by this much so the whole head shows
FOLLOW = 0.25  # share of the way to the newest face a crop moves in one 60 fps frame
NO_FACE_SECONDS = 1.0
ANIMALS = ("face_bear", "face_elephant", "face_duck")
BOB_STEPS = 7
BOB_PIXELS = 3.0
WAVE_CELLS = 6  # this many moving cells in one camera picture counts as a wave
WAVE_GAP = 0.3

PARTICLE_CAP = 220
TRAIL_CAP = 160
NAVY = (0, 22, 96)

_last_animal = {"name": ""}  # a different animal friend each time the game starts


# -- cached pictures ---------------------------------------------------------------------


class Pictures:
    """Turned and scaled pictures by key, least recently used out first.

    Turning a picture costs milliseconds on the Pi, so each rounded size and angle is made
    once. Only PICTURE_BUILDS are made in one frame; past that the nearest picture the caller
    names is lent for a frame, so nothing stalls a frame. Each picture is trimmed to what it
    shows, so its blit is as small as it can be. get() gives (picture, dx, dy): blit it at the
    centre plus (dx, dy).
    """

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._items: OrderedDict[tuple, tuple[pygame.Surface, int, int]] = OrderedDict()
        self.builds_left = PICTURE_BUILDS

    def __len__(self) -> int:
        return len(self._items)

    def new_frame(self) -> None:
        self.builds_left = PICTURE_BUILDS

    def get(
        self,
        key: tuple,
        build: Callable[[], pygame.Surface],
        distance: Callable[[tuple], float | None],
    ) -> tuple[pygame.Surface, int, int]:
        item = self._items.get(key)
        if item is not None:
            self._items.move_to_end(key)
            return item
        if self.builds_left <= 0:
            near = [(d, k) for k in self._items if (d := distance(k)) is not None]
            if near:
                return self._items[min(near)[1]]
        self.builds_left -= 1
        img, (dx, dy) = trimmed(build())
        if pygame.display.get_surface() is not None:
            img = img.convert_alpha()
        item = (img, dx, dy)
        self._items[key] = item
        while len(self._items) > self._limit:
            self._items.popitem(last=False)
        return item


def circle_mask(size: int) -> pygame.Surface:
    """White with alpha 255 inside a circle and 0 outside, soft at the edge."""
    big = pygame.Surface((size * 4, size * 4), pygame.SRCALPHA)
    big.fill((255, 255, 255, 0))
    pygame.draw.circle(big, (255, 255, 255, 255), (size * 2, size * 2), size * 2)
    return pygame.transform.smoothscale(big, (size, size))


def crop_square(image: pygame.Surface, box: tuple[float, float, float]) -> pygame.Rect:
    """The square of side `box[2]` centred on (box[0], box[1]), slid to stay inside the picture."""
    iw, ih = image.get_size()
    side = max(8, min(round(box[2]), iw, ih))
    x = max(0, min(iw - side, round(box[0] - side / 2)))
    y = max(0, min(ih - side, round(box[1] - side / 2)))
    return pygame.Rect(x, y, side, side)


def round_pilot(
    image: pygame.Surface, box: tuple[float, float, float], mask: pygame.Surface
) -> pygame.Surface:
    """The square of the camera picture round `box`, scaled to the window and cut to a circle."""
    crop = image.subsurface(crop_square(image, box))
    size = (PILOT_SIZE, PILOT_SIZE)
    if crop.get_bytesize() >= 3:
        small = pygame.transform.smoothscale(crop, size)
    else:  # a 16 bit picture cannot be smoothed; a plain scale still shows the face
        small = pygame.transform.scale(crop, size)
    out = pygame.Surface(size, pygame.SRCALPHA)
    out.blit(small, (0, 0))
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


def glass_shine(size: int) -> pygame.Surface:
    """A soft rim and a bright curved highlight over the window glass."""
    k = 4
    big = pygame.Surface((size * k, size * k), pygame.SRCALPHA)
    c = size * k // 2
    pygame.draw.circle(big, (255, 255, 255, 70), (c, c), c - 2, size * k // 14)
    spot = pygame.Rect(0, 0, size * k * 5 // 10, size * k * 3 // 10)
    spot.center = (size * k * 33 // 100, size * k * 27 // 100)
    pygame.draw.ellipse(big, (255, 255, 255, 120), spot)
    pygame.draw.circle(
        big, (255, 255, 255, 170), (size * k * 66 // 100, size * k * 70 // 100), size * k // 22
    )
    return pygame.transform.smoothscale(big, (size, size))


def rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    """(x, y) turned clockwise on the screen by `degrees`."""
    a = math.radians(degrees)
    s, c = math.sin(a), math.cos(a)
    return x * c - y * s, x * s + y * c


# -- things in the sky -------------------------------------------------------------------


@dataclass(slots=True)
class Rock:
    x: float
    y: float
    vx: float
    vy: float  # where it is heading; a bounce overrides it and it eases back
    base_vx: float
    base_vy: float
    art: str
    size: int
    angle: float
    spin: float  # degrees a second
    bounced: float = 0.0  # seconds left before it can bump the rocket again

    @property
    def radius(self) -> float:
        return self.size * 0.4


@dataclass(slots=True)
class Bolt:
    x: float
    y: float
    vx: float
    vy: float
    shape: str
    colour: int
    age: float = 0.0


@dataclass(slots=True)
class Gem:
    x: float
    y: float
    vx: float
    vy: float
    age: float = 0.0


@dataclass(slots=True)
class Alien:
    x: float
    base_y: float
    vx: float
    age: float = 0.0
    spin: float = -1.0  # seconds into a happy spin, or -1 when not spinning
    wait: float = 0.0  # seconds before another hit gives gems


@dataclass(slots=True)
class Planet:
    art: str
    x: float
    y: float


class SpaceScene(CameraScene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        rng = ctx.rng
        choices = [a for a in ANIMALS if a != _last_animal["name"]]
        self.animal = rng.choice(choices)
        _last_animal["name"] = self.animal

        self.tracker: FaceTracker | None = None  # made when the first camera picture comes
        self.seq = 0  # the last detection taken in
        self.face_age = NO_FACE_SECONDS  # seconds since a face was last seen
        self.box: list[float] | None = None  # smoothed crop: centre x, centre y, side
        self.target: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self.pilot: pygame.Surface | None = None  # the round live picture
        self.pilot_builds = 0
        self.pilot_live = False
        self._fresh: Frame | None = None  # the camera picture that arrived this update
        self._mask = circle_mask(PILOT_SIZE)
        self._shine = glass_shine(PILOT_SIZE)
        self._animal_frames: list[pygame.Surface] | None = None

        self.x, self.y = HOME
        self.vx = self.vy = 0.0
        self.dash_x = self.dash_y = 0.0
        self.steer_x = self.steer_y = 0.0
        self.steering = False
        self.idle = 0.0
        self.lean = self.lean_v = 0.0
        self.squash_timer = 0.0
        self.squash_amount = 0.0
        self.roll = -1.0  # seconds into a barrel roll, or -1
        self.surge = -1.0  # seconds into hyperspace's surge, or -1

        self.rocks: list[Rock] = []
        self.bolts: list[Bolt] = []
        self.gems: list[Gem] = []
        self.alien: Alien | None = None
        self.planet: Planet | None = None
        self.spawn_in = 0.0
        self.alien_in = ALIEN_FIRST
        self.planet_in = PLANET_FIRST

        self.charge = 0
        self.boost = 0.0
        self.boost_fire = 0.0
        self.hyper = 0.0
        self.combo = 0
        self.combo_age = COMBO_GAP
        self.sound_wait = 0.0
        self.wave_wait = 0.0
        self.waves = 0
        self.fan = 0
        self.flow = 1.0  # how fast the sky streams by; 1 is cruising

        self.trail = Particles(TRAIL_CAP)
        self.burst = Particles(PARTICLE_CAP)
        self.shake = Shake(rng)
        self.fx_sprites = SpriteCache()
        self.ship_pics = Pictures(SHIP_CACHE)
        self.rock_pics = Pictures(ROCK_CACHE)
        self.alien_pics = Pictures(ALIEN_CACHE)
        self._pilot_squashed: dict[
            tuple, tuple[pygame.Surface, pygame.Surface, pygame.Surface]
        ] = {}
        self._ship_base: pygame.Surface | None = None
        self._planet_pics: dict[str, tuple[pygame.Surface, int, int]] = {}
        self._gem_pic: pygame.Surface | None = None
        self._lamp: pygame.Surface | None = None
        self.stars = [
            [[rng.uniform(0, WIDTH), rng.uniform(0, HEIGHT), rng.randrange(2)] for _ in range(n)]
            for n, *_ in STAR_LAYERS
        ]
        self._dots = [self._star_dots(sizes, colour) for _, _, sizes, colour in STAR_LAYERS]
        self._streaks: dict[tuple[int, int], pygame.Surface] = {}
        for _ in range(START_ROCKS):
            self._spawn_rock(start=True)

    # -- life ----------------------------------------------------------------------------

    def settle(self) -> None:
        self.steer_x = self.steer_y = 0.0
        self.steering = False
        self.vx = self.vy = 0.0
        self.dash_x = self.dash_y = 0.0
        self.lean = self.lean_v = 0.0

    def object_count(self) -> int:
        return (
            len(self.rocks) + len(self.bolts) + len(self.gems) + len(self.trail) + len(self.burst)
            + (self.alien is not None) + (self.planet is not None)
        )  # fmt: skip

    def close(self) -> None:
        super().close()
        if self.tracker is not None:
            self.tracker.stop()

    def _rumble(self, strength: float, seconds: float) -> None:
        if self.ctx.rumble is not None:
            self.ctx.rumble(strength, seconds)

    # -- the pilot -----------------------------------------------------------------------

    def see(self, frame: Frame, cells: list[int]) -> None:
        """A new camera picture: hand it to the face finder, note it, and fire if waved at."""
        if self.tracker is None:
            # Started here, not with the scene: with no webcam OpenCV is never even loaded.
            self.tracker = FaceTracker()
            self.tracker.start()
        self.tracker.submit(frame.small, frame.small_size)
        self._fresh = frame
        if len(cells) >= WAVE_CELLS and self.wave_wait <= 0:
            self.wave_wait = WAVE_GAP
            self.waves += 1
            self._shoot(self.waves)
            self._sound(BOLTS[self.waves % len(BOLTS)][2])

    def _watch_faces(self, dt: float) -> None:
        """Follow the largest face with a smoothed crop box and decide who pilots."""
        if self.tracker is not None:
            seq, faces = self.tracker.latest()
            if seq != self.seq:
                self.seq = seq
                if faces:
                    f = max(faces, key=lambda f: f.w * f.h)
                    self._aim(f)
        self.face_age += dt
        if self.box is not None:
            if self.face_age >= NO_FACE_SECONDS:
                self.box = None
            else:
                k = 1.0 - (1.0 - FOLLOW) ** (dt * 60.0)
                for i in range(3):
                    self.box[i] += (self.target[i] - self.box[i]) * k
        usable = self.tracker is not None and self.tracker.available is not False
        live = usable and self.video is not None and self.box is not None
        if live and not self.pilot_live:
            self._pilot_arrives()
        self.pilot_live = live
        if not live:
            self.pilot = None
        elif self._fresh is not None:
            self.pilot = round_pilot(self._fresh.image, tuple(self.box), self._mask)  # type: ignore[arg-type]
            self.pilot_builds += 1

    def _aim(self, face: Face) -> None:
        cx, cy = face.centre
        self.target = (cx, cy, max(face.w, face.h) * GROW)
        if self.box is None:
            self.box = list(self.target)  # a face just found starts exactly on it
        self.face_age = 0.0

    def _pilot_arrives(self) -> None:
        """A real face takes the window: a little pop so it is noticed."""
        self._squash(0.5)
        self._sparkles(self.x + WIN_DX, self.y + WIN_DY, 10, 300.0)
        self._sound("sparkle")

    def _animal_pictures(self) -> list[pygame.Surface]:
        """The animal in the window at each step of its bob, made once."""
        if self._animal_frames is None:
            head = pygame.transform.smoothscale(
                self.ctx.art.get(self.animal), (round(PILOT_SIZE * 1.08),) * 2
            )
            self._animal_frames = []
            for i in range(BOB_STEPS):
                lift = BOB_PIXELS * (2 * i / (BOB_STEPS - 1) - 1)
                out = pygame.Surface((PILOT_SIZE, PILOT_SIZE), pygame.SRCALPHA)
                out.fill((*NAVY, 255))
                out.blit(
                    head, head.get_rect(center=(PILOT_SIZE // 2, round(PILOT_SIZE * 0.54 + lift)))
                )
                out.blit(self._mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                if pygame.display.get_surface() is not None:
                    out = out.convert_alpha()
                self._animal_frames.append(out)
        return self._animal_frames

    def _pilot_looks(self, w: int, h: int) -> tuple[pygame.Surface, pygame.Surface]:
        """The window picture and glass shine squashed with the rocket, made only on a change."""
        pilot = self.pilot_picture()
        if (abs(w), h) == (8, 8):
            return pilot, self._shine
        key = (id(pilot), abs(w), h)
        hit = self._pilot_squashed.get(key)
        if hit is not None and hit[0] is pilot:
            return hit[1], hit[2]
        if len(self._pilot_squashed) >= PILOT_CACHE:
            self._pilot_squashed.clear()
        size = (max(2, PILOT_SIZE * abs(w) // 8), max(2, PILOT_SIZE * h // 8))
        look = (
            pilot,
            pygame.transform.scale(pilot, size),
            pygame.transform.scale(self._shine, size),
        )
        self._pilot_squashed[key] = look
        return look[1], look[2]

    def pilot_picture(self) -> pygame.Surface:
        """What shows in the window now: the live face, else the bobbing animal friend."""
        if self.pilot is not None:
            return self.pilot
        frames = self._animal_pictures()
        k = 0.5 + 0.5 * math.sin(self.time * 2.6)
        return frames[round(k * (BOB_STEPS - 1))]

    # -- input ---------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._press(action.button)
        elif action.kind is Kind.MOVE:
            self._dash(action.dx, action.dy)
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
            self.steer_y = max(-1.0, min(1.0, action.y))
            strength = math.hypot(self.steer_x, self.steer_y)
            if not self.steering and strength > STEER_SOUND_ON:
                self.steering = True
                self.ctx.sound.play("swish")
            elif self.steering and strength < STEER_SOUND_OFF:
                self.steering = False
        elif action.kind is Kind.SHAKE:
            self._hyperspace(action.strength)

    def _sound(self, name: str) -> None:
        self.ctx.sound.play(name)

    def _squash(self, amount: float) -> None:
        self.squash_timer = 1.0
        self.squash_amount = amount

    def _press(self, button: int) -> None:
        self._shoot(button)
        self._sound(BOLTS[button % len(BOLTS)][2])
        self._rumble(0.15, 0.08)

    def _shoot(self, button: int) -> None:
        """One bolt from the nose, with a recoil squash and a few sparks."""
        shape, colour, _ = BOLTS[button % len(BOLTS)]
        self._launch_bolt(shape, colour, 0.0)
        self._squash(0.4)
        self._sparkles(self.x, self.y - NOSE, 5, 220.0)

    def _launch_bolt(self, shape: str, colour: int, angle: float) -> None:
        nx, ny = rotate(0.0, -NOSE, self.lean)
        speed = BOLT_SPEED
        self.bolts.append(
            Bolt(
                self.x + nx,
                self.y + ny,
                speed * math.sin(angle),
                -speed * math.cos(angle),
                shape,
                colour,
            )
        )
        if len(self.bolts) > BOLT_CAP:
            del self.bolts[: len(self.bolts) - BOLT_CAP]

    def _dash(self, dx: int, dy: int) -> None:
        """A quick barrel-roll dash in the direction pressed."""
        length = math.hypot(dx, dy) or 1.0
        self.dash_x, self.dash_y = dx / length * DASH_SPEED, dy / length * DASH_SPEED
        self.roll = 0.0
        self._sound("swish")
        self._rumble(0.25, 0.12)
        ux, uy = (-dx / length, -dy / length) if (dx or dy) else (0.0, 1.0)
        for i in range(8):
            self.burst.add(
                Particle(
                    self.x, self.y, ux * 360 + self.ctx.rng.uniform(-140, 140),
                    uy * 360 + self.ctx.rng.uniform(-140, 140), 0.6, "star", (i * 3) % 12, 30,
                    drag=3.0,
                )
            )  # fmt: skip

    def _hyperspace(self, strength: float) -> None:
        """Stars stretch into streaks, every asteroid pops into gems and the rocket surges."""
        self.hyper = HYPER_SECONDS
        self.surge = 0.0
        for rock in list(self.rocks):
            self._pop_rock(rock, quiet=True)
        self.spawn_in = 0.4
        self.shake.kick(8.0 + 6.0 * max(0.0, min(1.0, strength)), 0.5)
        self._sound("cheer")
        self._rumble(0.9, 0.5)

    # -- asteroids, gems and the ring ----------------------------------------------------

    def _spawn_rock(self, start: bool = False) -> None:
        rng = self.ctx.rng
        plain = any(r.art == "asteroid_gold" for r in self.rocks) or rng.random() > GOLD_CHANCE
        art = rng.choice(ROCK_KINDS) if plain else "asteroid_gold"
        size = rng.choice(ROCK_SIZES)
        vy = rng.uniform(70, 125)
        vx = rng.uniform(-35, 35)
        y = rng.uniform(-60, 330) if start else -size
        x = rng.uniform(120, WIDTH - 120)
        spin = rng.uniform(25, 70) * rng.choice((-1, 1))
        self.rocks.append(Rock(x, y, vx, vy, vx, vy, art, size, rng.uniform(0, 360), spin))

    def _pop_rock(self, rock: Rock, quiet: bool = False) -> None:
        """An asteroid bursts into chunky sparkles and gems; a gold one into a rainbow."""
        rng = self.ctx.rng
        self.rocks.remove(rock)
        gold = rock.art == "asteroid_gold"
        count = 30 if gold else 10 if not quiet else 6
        warm = (0, 1, 2, 3) if rock.art == "asteroid_brown" else (6, 7, 8, 5)
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.2, 0.2)
            v = rng.uniform(180, 520)
            colour = i % 12 if gold else rng.choice(warm)
            kind = (
                rng.choice(("confetti", "star", "dot"))
                if not gold
                else rng.choice(("star", "confetti"))
            )
            self.burst.add(
                Particle(rock.x, rock.y, math.cos(a) * v, math.sin(a) * v, rng.uniform(0.6, 1.0),
                         kind, colour, rng.uniform(26, 44 if gold else 38), gravity=160, drag=2.2)
            )  # fmt: skip
        self._spawn_gems(rock.x, rock.y, 8 if gold else rng.randint(2, 3) if not quiet else 2)
        if gold:
            self.shake.kick(7.0, 0.35)
            self._rumble(0.8, 0.3)
            self._sound("cheer")
        elif not quiet:
            self._sound("pop")

    def _spawn_gems(self, x: float, y: float, count: int) -> None:
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.4, 0.4)
            v = rng.uniform(260, 420)
            self.gems.append(Gem(x, y, math.cos(a) * v, math.sin(a) * v))
        while len(self.gems) > GEM_CAP:  # the oldest are simply collected early
            self._collect(self.gems.pop(0), quiet=True)

    def _collect(self, gem: Gem, quiet: bool = False) -> None:
        """A gem reaches the rocket: a light in the ring and a rising run of chimes."""
        if self.boost <= 0:
            self.charge += 1
        self.combo = self.combo + 1 if self.combo_age < COMBO_GAP else 1
        self.combo_age = 0.0
        if not quiet:
            self._squash(0.18)
            self._sparkles(gem.x, gem.y, 3, 200.0)
            if self.sound_wait <= 0:
                self._sound(COMBO_SOUNDS[(self.combo - 1) % len(COMBO_SOUNDS)])
                self.sound_wait = SOUND_GAP
        if self.charge >= RING_LIGHTS:
            self._start_boost()

    def _start_boost(self) -> None:
        self.charge = 0
        self.boost = BOOST_SECONDS
        self.boost_fire = 0.0
        self._sound("whoosh")
        self._rumble(0.5, 0.4)
        self.shake.kick(5.0, 0.4)
        self._squash(-0.6)  # stretches tall as it surges off
        self._sparkles(self.x, self.y, 24, 520.0, front=True, rainbow=True)

    def _sparkles(
        self,
        x: float,
        y: float,
        count: int,
        speed: float,
        front: bool = False,
        rainbow: bool = False,
    ) -> None:
        """A ring of stars. They fly behind the rocket unless `front`, so its window stays clear."""
        rng = self.ctx.rng
        into = self.burst if front else self.trail
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.25, 0.25)
            v = speed * rng.uniform(0.5, 1.1)
            colour = i % 12 if rainbow else rng.choice((2, 6, 10, 7, 1))
            into.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v, 0.7, "star", colour,
                         rng.uniform(22, 34), drag=2.6)
            )  # fmt: skip

    # -- the alien -----------------------------------------------------------------------

    def _spawn_alien(self) -> None:
        rng = self.ctx.rng
        left = rng.random() < 0.5
        self.alien = Alien(
            -ALIEN_SIZE if left else WIDTH + ALIEN_SIZE,
            rng.uniform(130, 300),
            ALIEN_SPEED if left else -ALIEN_SPEED,
        )

    def _alien_happy(self, gems: int) -> None:
        a = self.alien
        if a is None or a.wait > 0:
            return
        a.spin = 0.0
        a.wait = 1.2
        self._sound("giggle")
        self._hearts(a.x, self._alien_y(a), 14)
        if gems:
            self._spawn_gems(a.x, self._alien_y(a), gems)
        self._rumble(0.3, 0.2)

    def _hearts(self, x: float, y: float, count: int) -> None:
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.3, 0.3)
            v = rng.uniform(140, 330)
            self.burst.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v - 120, 1.0, "heart",
                         rng.choice((0, 10, 11)), rng.uniform(26, 40), gravity=-60, drag=1.6)
            )  # fmt: skip

    @staticmethod
    def _alien_y(a: Alien) -> float:
        hop = 0.0
        if a.spin >= 0:
            hop = 50.0 * math.sin(math.pi * min(1.0, a.spin / ALIEN_SPIN_SECONDS))
        return a.base_y + 35.0 * math.sin(a.age * 2.2) - hop

    # -- time ----------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        self._fresh = None
        super().update(dt)  # the clock, the camera picture and see()
        self.shake.update(dt)
        self.sound_wait = max(0.0, self.sound_wait - dt)
        self.wave_wait = max(0.0, self.wave_wait - dt)
        self.combo_age += dt
        self._watch_faces(dt)
        self._fly(dt)
        self._drift(dt)
        self._boost(dt)
        self._things(dt)
        self._bolts(dt)
        self._engines(dt)
        self.trail.update(dt)
        self.burst.update(dt)

    def _fly(self, dt: float) -> None:
        """The rocket follows the tilt, leans into turns, and wobbles back from knocks."""
        ease = 1.0 - math.exp(-FLY_EASE * dt)
        self.vx += (self.steer_x * FLY_SPEED - self.vx) * ease
        self.vy += (self.steer_y * FLY_SPEED - self.vy) * ease
        keep = math.exp(-DASH_DECAY * dt)
        self.dash_x *= keep
        self.dash_y *= keep
        active = (
            abs(self.steer_x) + abs(self.steer_y) > 0.1 or abs(self.dash_x) + abs(self.dash_y) > 60
        )
        self.idle = 0.0 if active else self.idle + dt
        if self.idle > IDLE_HOME_SECONDS:
            pull = 0.5 * dt
            self.x += (HOME[0] - self.x) * pull
            self.y += (HOME[1] - self.y) * pull
        self.x += (self.vx + self.dash_x) * dt
        self.y += (self.vy + self.dash_y) * dt
        low, high = MARGIN_X, WIDTH - MARGIN_X
        self.x = max(low, min(high, self.x))
        self.y = max(MARGIN_TOP, min(HEIGHT - MARGIN_BOTTOM, self.y))
        goal = (self.vx + self.dash_x) / FLY_SPEED * LEAN_MAX
        self.lean_v += (
            (max(-45.0, min(45.0, goal)) - self.lean) * LEAN_SPRING - self.lean_v * LEAN_DAMP
        ) * dt
        self.lean += self.lean_v * dt
        self.squash_timer = max(0.0, self.squash_timer - dt / 0.55)
        if self.roll >= 0:
            self.roll += dt
            if self.roll >= ROLL_SECONDS:
                self.roll = -1.0
        if self.surge >= 0:
            self.surge += dt
            if self.surge >= HYPER_SECONDS:
                self.surge = -1.0

    def _drift(self, dt: float) -> None:
        """Stars stream down faster in a boost and as streaks in hyperspace; planets drift."""
        self.hyper = max(0.0, self.hyper - dt)
        goal = 1.0
        if self.boost > 0:
            goal = BOOST_FLOW
        if self.hyper > 0:
            envelope = min(1.0, (HYPER_SECONDS - self.hyper) / 0.2, self.hyper / 0.4)
            goal = max(goal, 1.0 + (HYPER_FLOW - 1.0) * envelope)
        self.flow += (goal - self.flow) * (1.0 - math.exp(-FLOW_EASE * dt))
        rng = self.ctx.rng
        for layer, (_, speed, _, _) in zip(self.stars, STAR_LAYERS, strict=True):
            step = speed * self.flow * dt
            for star in layer:
                star[1] += step
                if star[1] > HEIGHT:
                    star[1] -= HEIGHT
                    star[0] = rng.uniform(0, WIDTH)
        if self.planet is not None:
            self.planet.y += PLANET_SPEED * (1.0 + 0.5 * (self.flow - 1.0)) * dt
            if self.planet.y > HEIGHT + PLANET_SIZE:
                self.planet = None
                self.planet_in = rng.uniform(*PLANET_GAP)
        else:
            self.planet_in -= dt
            if self.planet_in <= 0:
                side = rng.choice((-1, 1))
                x = WIDTH / 2 + side * rng.uniform(260, 480)
                self.planet = Planet(rng.choice(PLANETS), x, -PLANET_SIZE / 2)

    def _boost(self, dt: float) -> None:
        if self.boost <= 0:
            return
        self.boost = max(0.0, self.boost - dt)
        self.boost_fire -= dt
        if self.boost_fire <= 0 and self.boost > 0.2:
            self.boost_fire = BOOST_FIRE_GAP
            for angle in BOOST_FAN:
                self.fan += 1
                self._launch_bolt(BOLTS[self.fan % len(BOLTS)][0], self.fan % 12, angle)
            self._sound("twinkle")

    def _things(self, dt: float) -> None:
        """Asteroids and the alien move, spawn, and bump into the rocket."""
        rng = self.ctx.rng
        ease = 1.0 - math.exp(-2.5 * dt)
        fall = min(2.0, 1.0 + 0.3 * (self.flow - 1.0))  # rocks come faster in a boost
        for rock in self.rocks:
            rock.vx += (rock.base_vx - rock.vx) * ease
            rock.vy += (rock.base_vy * fall - rock.vy) * ease
            rock.x += rock.vx * dt
            rock.y += rock.vy * dt
            rock.angle += rock.spin * dt
            rock.bounced = max(0.0, rock.bounced - dt)
            if (
                rock.bounced <= 0
                and math.hypot(rock.x - self.x, rock.y - self.y) < SHIP_HIT_R + rock.radius * 0.8
            ):
                self._bump_rock(rock)
        self.rocks = [r for r in self.rocks if r.y < HEIGHT + 160 and -200 < r.x < WIDTH + 200]
        self.spawn_in -= dt
        if self.spawn_in <= 0 and len(self.rocks) < ROCK_CAP:
            self._spawn_rock()
            self.spawn_in = SPAWN_SECONDS_FEW if len(self.rocks) < 4 else SPAWN_SECONDS_MANY
        a = self.alien
        if a is not None:
            a.age += dt
            a.x += a.vx * dt
            a.wait = max(0.0, a.wait - dt)
            if a.spin >= 0:
                a.spin += dt
                if a.spin >= ALIEN_SPIN_SECONDS:
                    a.spin = -1.0
            ay = self._alien_y(a)
            if math.hypot(a.x - self.x, ay - self.y) < ALIEN_R + SHIP_HIT_R and a.wait <= 0:
                self._bump_alien(a)
            if a.x < -ALIEN_SIZE * 1.5 or a.x > WIDTH + ALIEN_SIZE * 1.5:
                self.alien = None
                self.alien_in = rng.uniform(*ALIEN_GAP)
        else:
            self.alien_in -= dt
            if self.alien_in <= 0:
                self._spawn_alien()
        gone = []
        for gem in self.gems:
            gem.age += dt
            dx, dy = self.x - gem.x, self.y - gem.y
            dist = math.hypot(dx, dy)
            if gem.age > 0.12 and dist > 1:
                gem.vx += dx / dist * GEM_HOME_ACCEL * dt
                gem.vy += dy / dist * GEM_HOME_ACCEL * dt
            slow = max(0.0, 1.0 - GEM_DRAG * dt)
            gem.vx *= slow
            gem.vy *= slow
            gem.x += gem.vx * dt
            gem.y += gem.vy * dt
            if gem.age > 0.2 and (dist < GEM_PICKUP_R or gem.age > 4.0):
                gone.append(gem)
        for gem in gone:
            self.gems.remove(gem)
            self._collect(gem)

    def _bump_rock(self, rock: Rock) -> None:
        """An asteroid touches the rocket: boing, squash and wobble, and it bounces off spinning."""
        dx, dy = rock.x - self.x, rock.y - self.y
        dist = math.hypot(dx, dy) or 1.0
        rock.vx, rock.vy = dx / dist * 520, dy / dist * 520 - 120
        rock.spin = self.ctx.rng.choice((-1, 1)) * 540.0
        rock.bounced = ROCK_BOUNCE_SECONDS
        self._squash(1.0)
        self.lean_v += (1 if dx < 0 else -1) * 260.0
        self._sound("boing")
        self._rumble(0.4, 0.15)
        self.shake.kick(3.0, 0.25)
        self._sparkles(
            self.x + dx / dist * SHIP_HIT_R, self.y + dy / dist * SHIP_HIT_R, 8, 300.0, front=True
        )

    def _bump_alien(self, a: Alien) -> None:
        """The rocket and the alien bump: both giggle."""
        self._squash(0.8)
        self.lean_v += (1 if a.x < self.x else -1) * 220.0
        self._alien_happy(gems=0)

    def _bolts(self, dt: float) -> None:
        kept = []
        for bolt in self.bolts:
            bolt.age += dt
            bolt.x += bolt.vx * dt
            bolt.y += bolt.vy * dt
            if int(bolt.age * 60) % 3 == 0:
                self.trail.add(
                    Particle(bolt.x, bolt.y + 20, 0, 90, 0.35, "star", bolt.colour, 20, drag=2.0)
                )
            if bolt.y < -60 or bolt.x < -60 or bolt.x > WIDTH + 60:
                continue
            if self._bolt_hits(bolt):
                continue
            kept.append(bolt)
        self.bolts = kept

    def _bolt_hits(self, bolt: Bolt) -> bool:
        for rock in self.rocks:
            reach = BOLT_HIT_R + rock.radius
            if (rock.x - bolt.x) ** 2 + (rock.y - bolt.y) ** 2 < reach * reach:
                self._pop_rock(rock)
                return True
        a = self.alien
        if a is not None:
            reach = BOLT_HIT_R + ALIEN_R
            ay = self._alien_y(a)
            if (a.x - bolt.x) ** 2 + (ay - bolt.y) ** 2 < reach * reach:
                if a.wait > 0:
                    self._hearts(bolt.x, bolt.y, 5)
                else:
                    self._alien_happy(gems=3)
                return True
        return False

    def _engines(self, dt: float) -> None:
        """Flames at both nozzles every frame, and a sparkle trail behind the rocket."""
        rng = self.ctx.rng
        rainbow = self.boost > 0
        drop = 240.0 * self.flow
        for i, (nx, ny) in enumerate(NOZZLES):
            ox, oy = rotate(nx, ny, self.lean)
            colour = (
                (int(self.time * 14) + i * 5) % 12 if rainbow else 1 + (int(self.time * 30) + i) % 2
            )
            self.trail.add(
                Particle(self.x + ox + rng.uniform(-4, 4), self.y + oy, rng.uniform(-18, 18),
                         drop, 0.4 if rainbow else 0.26, "dot", colour, 40 if rainbow else 30)
            )  # fmt: skip
        if rainbow or int(self.time * 60) % 4 == 0:
            ox, oy = rotate(0.0, 118.0, self.lean)
            pick = rng.choice((2, 6, 10))
            if rainbow:
                pick = (int(self.time * 9) + rng.randrange(3)) % 12
            self.trail.add(
                Particle(self.x + ox + rng.uniform(-60, 60), self.y + oy, 0, drop * 0.8, 0.8,
                         "star", pick, 26)
            )  # fmt: skip

    # -- drawing: the sky ----------------------------------------------------------------

    @staticmethod
    def _star_dots(sizes: tuple[int, ...], colour: tuple[int, int, int]) -> list[pygame.Surface]:
        """A small and a larger soft dot for one layer of stars."""
        dots = []
        for s in sizes:
            dot = pygame.Surface((s * 2, s * 2), pygame.SRCALPHA)
            pygame.draw.circle(dot, (*colour, 90), (s, s), s)
            pygame.draw.circle(dot, (*colour, 255), (s, s), max(1, s * 2 // 3))
            dots.append(dot)
        return dots

    def _streak(self, layer: int, length: float) -> pygame.Surface:
        """A thin trail that is bright at its lower end, in steps of STREAK_STEP long."""
        steps = max(1, round(length / STREAK_STEP))
        key = (layer, steps)
        streak = self._streaks.get(key)
        if streak is None:
            colour = STAR_LAYERS[layer][3]
            width = (2, 3, 4)[layer]
            height = steps * STREAK_STEP
            streak = pygame.Surface((width, height), pygame.SRCALPHA)
            for y in range(height):
                streak.fill((*colour, int(255 * (y / height) ** 1.6)), (0, y, width, 1))
            if pygame.display.get_surface() is not None:
                streak = streak.convert_alpha()
            self._streaks[key] = streak
        return streak

    def _draw_stars(self, surface: pygame.Surface, layer: int) -> None:
        length = STAR_LAYERS[layer][1] * self.flow * STREAK_SECONDS
        batch = []
        if length >= STREAK_MIN:
            img = self._streak(layer, length)
            h = img.get_height()
            for x, y, _ in self.stars[layer]:
                batch.append((img, (int(x), int(y) - h)))
        else:
            dots = self._dots[layer]
            for x, y, k in self.stars[layer]:
                dot = dots[k]
                half = dot.get_width() // 2
                batch.append((dot, (int(x) - half, int(y) - half)))
        surface.fblits(batch)

    def _draw_planet(self, surface: pygame.Surface) -> None:
        p = self.planet
        if p is None:
            return
        pic = self._planet_pics.get(p.art)
        if pic is None:
            art = pygame.transform.smoothscale(self.ctx.art.get(p.art), (PLANET_SIZE, PLANET_SIZE))
            img, (dx, dy) = trimmed(art)
            if pygame.display.get_surface() is not None:
                img = img.convert_alpha()
            pic = self._planet_pics[p.art] = (img, dx, dy)
        img, dx, dy = pic
        surface.blit(img, (int(p.x) + dx, int(p.y) + dy))

    # -- drawing: things -----------------------------------------------------------------

    def _rock_picture(self, rock: Rock) -> tuple[pygame.Surface, int, int]:
        qa = round(rock.angle / ROCK_ANGLE_STEP) % round(360 / ROCK_ANGLE_STEP)
        key = ("rock", rock.art, rock.size, qa)

        def build() -> pygame.Surface:
            img = pygame.transform.smoothscale(self.ctx.art.get(rock.art), (rock.size, rock.size))
            return pygame.transform.rotozoom(img, qa * ROCK_ANGLE_STEP, 1.0) if qa else img

        def distance(k: tuple) -> float | None:
            if k[:3] != key[:3]:
                return None
            gap = abs(k[3] - qa)
            return min(gap, round(360 / ROCK_ANGLE_STEP) - gap)

        return self.rock_pics.get(key, build, distance)

    def _alien_picture(self, a: Alien) -> tuple[pygame.Surface, int, int]:
        width = 8
        if a.spin >= 0:
            width = round(8 * math.cos(math.tau * 2 * a.spin / ALIEN_SPIN_SECONDS))
        width = width or 1
        key = ("alien", width)

        def build() -> pygame.Surface:
            img = pygame.transform.smoothscale(
                self.ctx.art.get("space_alien"),
                (max(8, round(ALIEN_SIZE * abs(width) / 8)), ALIEN_SIZE),
            )
            return pygame.transform.flip(img, True, False) if width < 0 else img

        return self.alien_pics.get(
            key, build, lambda k: abs(k[1] - width) if k[0] == "alien" else None
        )

    def _gem_picture(self) -> pygame.Surface:
        if self._gem_pic is None:
            img = pygame.transform.smoothscale(self.ctx.art.get("space_gem"), (GEM_SIZE, GEM_SIZE))
            self._gem_pic = img.convert_alpha() if pygame.display.get_surface() is not None else img
        return self._gem_pic

    def _ship_look(self) -> tuple[int, int, int, float, float]:
        """(width, height, lean step, width factor, height factor) the rocket is drawn with.

        Width and height are in eighths of its size, negative width meaning mirrored.
        """
        t = bounce(self.squash_timer) * self.squash_amount if self.squash_timer > 0 else 0.0
        if self.surge >= 0:
            t -= 0.9 * math.sin(math.pi * min(1.0, self.surge / HYPER_SECONDS))  # stretches long
        sx, sy = squash(max(-1.0, min(1.0, t)), 0.22)
        if self.roll >= 0:
            sx *= math.cos(math.tau * self.roll / ROLL_SECONDS)
        w = round(sx * 8) or (1 if sx >= 0 else -1)
        h = max(4, round(sy * 8))
        qa = 0 if self.roll >= 0 else round(max(-45.0, min(45.0, self.lean)) / ANGLE_STEP)
        return w, h, qa, w / 8, h / 8

    def _ship_picture(self, w: int, h: int, qa: int) -> tuple[pygame.Surface, int, int]:
        key = (qa, w, h)

        def build() -> pygame.Surface:
            if self._ship_base is None:
                self._ship_base = pygame.transform.smoothscale(
                    self.ctx.art.get("space_ship"), (SHIP_SIZE, SHIP_SIZE)
                )
            img = self._ship_base
            if (abs(w), h) != (8, 8):
                img = pygame.transform.smoothscale(
                    img, (max(8, SHIP_SIZE * abs(w) // 8), SHIP_SIZE * h // 8)
                )
            if w < 0:
                img = pygame.transform.flip(img, True, False)
            return pygame.transform.rotozoom(img, -qa * ANGLE_STEP, 1.0) if qa else img

        return self.ship_pics.get(
            key, build, lambda k: 3 * abs(k[0] - qa) + abs(k[1] - w) + abs(k[2] - h)
        )

    def draw(self, surface: pygame.Surface) -> None:
        self.ship_pics.new_frame()
        self.rock_pics.new_frame()
        self.alien_pics.new_frame()
        surface.blit(self.ctx.art.get("space_background"), (0, 0))
        ox, oy = self.shake.offset()
        self._draw_stars(surface, 0)
        self._draw_planet(surface)
        self._draw_stars(surface, 1)
        self._draw_stars(surface, 2)
        batch = []
        for rock in self.rocks:
            img, dx, dy = self._rock_picture(rock)
            batch.append((img, (int(rock.x) + dx + ox, int(rock.y) + dy + oy)))
        a = self.alien
        if a is not None:
            img, dx, dy = self._alien_picture(a)
            batch.append((img, (int(a.x) + dx + ox, int(self._alien_y(a)) + dy + oy)))
        if self.gems:
            halo = glow((255, 225, 120), 28)
            gem = self._gem_picture()
            r, g = halo.get_width() // 2, GEM_SIZE // 2
            batch.extend((halo, (int(m.x) - r + ox, int(m.y) - r + oy)) for m in self.gems)
            batch.extend((gem, (int(m.x) - g + ox, int(m.y) - g + oy)) for m in self.gems)
        surface.fblits(batch)
        self.trail.draw(surface, self.fx_sprites, (ox, oy))
        self._draw_bolts(surface, ox, oy)
        self._draw_ship(surface, ox, oy)
        self.burst.draw(surface, self.fx_sprites, (ox, oy))

    def _draw_bolts(self, surface: pygame.Surface, ox: int, oy: int) -> None:
        batch = []
        for b in self.bolts:
            halo = glow(RAINBOW[b.colour], 24)
            h = halo.get_width() // 2
            batch.append((halo, (int(b.x) - h + ox, int(b.y) - h + oy)))
            size = BOLT_SIZE * (0.85 + 0.15 * math.sin(b.age * 40))
            sprite = self.fx_sprites.get(b.shape, b.colour, size)
            s = sprite.get_width() // 2
            batch.append((sprite, (int(b.x) - s + ox, int(b.y) - s + oy)))
        surface.fblits(batch)

    def _draw_ship(self, surface: pygame.Surface, ox: int, oy: int) -> None:
        w, h, qa, sx, sy = self._ship_look()
        bob = 5.0 * math.sin(self.time * 2.4)
        surge = (
            -110.0 * math.sin(math.pi * min(1.0, self.surge / HYPER_SECONDS))
            if self.surge >= 0
            else 0.0
        )
        cx, cy = self.x + ox, self.y + bob + surge + oy
        if self.boost > 0:
            aura = glow(RAINBOW[int(self.time * 10) % 12], 120)
            r = aura.get_width() // 2
            surface.blit(aura, (int(cx) - r, int(cy) - r))
        img, dx, dy = self._ship_picture(w, h, qa)
        surface.blit(img, (int(cx) + dx, int(cy) + dy))
        angle = qa * ANGLE_STEP
        wx, wy = rotate(WIN_DX * sx, WIN_DY * sy, angle)
        wx, wy = cx + wx, cy + wy
        if w >= 5:  # a rocket turning edge-on or showing its back has no face in the window
            pilot, shine = self._pilot_looks(w, h)
            for pic in (pilot, shine):
                surface.blit(pic, (int(wx) - pic.get_width() // 2, int(wy) - pic.get_height() // 2))
            self._draw_ring(surface, wx, wy, angle, sx, sy)
        for nx, ny in NOZZLES:
            fx, fy = rotate(nx * sx, ny * sy + 6, angle)
            halo = glow((255, 170, 60), (28, 32, 36)[int(self.time * 30) % 3])
            r = halo.get_width() // 2
            surface.blit(halo, (int(cx + fx) - r, int(cy + fy) - r))

    def _draw_ring(
        self, surface: pygame.Surface, wx: float, wy: float, angle: float, sx: float, sy: float
    ) -> None:
        """Twelve lights round the window: lit one for each gem, all of them in a boost."""
        if self._lamp is None:
            lamp = pygame.Surface((12, 12), pygame.SRCALPHA)
            pygame.draw.circle(lamp, (150, 160, 200, 255), (6, 6), 5)
            self._lamp = lamp.convert_alpha() if pygame.display.get_surface() is not None else lamp
        lit = RING_LIGHTS if self.boost > 0 else self.charge
        shift = int(self.time * 12)
        batch = []
        for i in range(RING_LIGHTS):
            a = math.tau * i / RING_LIGHTS - math.pi / 2
            lx, ly = rotate(math.cos(a) * RING_R * sx, math.sin(a) * RING_R * sy, angle)
            px, py = int(wx + lx), int(wy + ly)
            if i < lit:
                colour = (i + shift) % 12 if self.boost > 0 else i
                halo = glow(RAINBOW[colour], 12)
                batch.append((halo, (px - 12, py - 12)))
                dot = self.fx_sprites.get("dot", colour, 16)
                batch.append((dot, (px - dot.get_width() // 2, py - dot.get_width() // 2)))
            else:
                batch.append((self._lamp, (px - 6, py - 6)))
        surface.fblits(batch)
