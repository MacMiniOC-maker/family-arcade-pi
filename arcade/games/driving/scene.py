"""Driving: a pseudo-3D chase view in the spirit of a friendly kart race nobody can lose.

The car drives itself. Stars float along the road in rows and arcs, and driving through them
plays a climbing tune and fills a star meter of shapes along the top; a full meter makes the
car a Super Star for a few seconds. Boost strips, surprise boxes, friendly rival cars to
overtake and a finish arch every so often keep each stretch new. Bumps are funny, never a
failure, and a press makes the car hop.

The road is drawn in code as perspective strips (see track.py); the car, scenery, rivals,
boxes and obstacles are sprites scaled by distance. The map's art and colours come from a
config file (maps.py); the kart pieces are in kart.py.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass
from operator import itemgetter

import pygame

from arcade.fx import bounce, ease_in_out, ease_out_back, ease_out_cubic, pieces, squash
from arcade.games.driving.kart import (
    GOLD,
    METER_FULL,
    METER_STARS,
    MIXES,
    RIVALS,
    SPIN_FRAMES,
    SPINS,
    STAR_EVERY,
    STAR_NOTES,
    STARS_PER_SLOT,
    TREATS,
    Boost,
    Box,
    Flight,
    Rival,
    Star,
    draw_meter,
    draw_speed_lines,
    formation,
    rainbow,
    star_master,
    star_points,
)
from arcade.games.driving.maps import (
    KERB,
    WALL,
    MapConfig,
    ObstacleSpec,
    load_map,
    load_sprites,
)
from arcade.games.driving.track import (
    CAMERA_DEPTH,
    CAMERA_HEIGHT,
    DRAW_SEGMENTS,
    HORIZON_Y,
    LANES,
    PLAYER_Z,
    ROAD_HALF,
    SEGMENT,
    STRIPE,
    Strip,
    Track,
    sprite_point,
    walk,
)
from arcade.input import Action, Kind
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context, Scene
from arcade.sprites import OUTLINE, SpriteCache

MAX_DT = 0.1
SPEED = 3000.0  # world units per second (15 segments)
TURBO_SPEED = 1.6  # times SPEED while a boost strip or turbo treat lasts
SUPER_SPEED = 1.35  # times SPEED for a Super Star
SPEED_EASE = 3.0  # the speed eases to its target this fast, so a turbo surges in and out
STEER_SPEED = 1.6  # road half-widths per second at full steer
GLIDE_SPEED = 3.0  # half-widths per second for an arrow-tap lane change
X_MAX = 0.72  # the car stays this far from the middle, so it never leaves the road
HIT_HALF = 0.42  # car half-width plus obstacle half-width, in road half-widths

OBSTACLE_CAP = 6
OBSTACLE_GAP = (25, 40)  # segments between obstacles
FLYER_CAP = 8
SPARKLE_CAP = 200
PARTICLE_CAP = 140  # confetti and star bursts, drawn as small alpha sprites
SPARKLE_LIFE = 1.0
FLYER_LIFE = 1.2
GRAVITY = 1600.0
# Every size an approaching sprite passes through fits, about 30 MB at most. At 160, Santa's
# Sleigh evicted sizes it was about to need and rescaled six sprites a frame.
SPRITE_CACHE_MAX = 400
SPRITE_STEP = 4  # scaled sprite heights are rounded to this many pixels
SIZE_SHARE = 0.05  # or, for big sprites, to about this share of their height (see _size)
FLYER_TURN_STEP = 10  # degrees: a tumbling flyer is turned in steps this big
FLYER_TURN_CACHE = 64
FLAT_CACHE = 16
PIECE_TILE = 48  # big sprites and the car are cut into tiles about this big (see _cut)
PIECES_FROM = 96  # sprites this tall or taller are drawn as trimmed pieces
SOLID_ALPHA = 240  # a piece this opaque all over is drawn as an opaque one
CAR_SHAPES = 64  # squashed, stretched and leaning cars kept ready to draw
SHAPE_TURN = 3  # degrees: a squashed or stretched car leans in steps this big
THIN_ROWS = 3  # a far stripe group spanning this few rows (with its overlap) shares polygons
BACKDROP_BAND = 32  # rows per piece of water drawn beyond a sea wall

BUMP_HEIGHT = 18.0  # pixels: the little bounce of a bump or an edge chime
HIT_SECONDS = 0.6
CHIME_SECONDS = 0.4
SHAKE_SECONDS = 0.3
SHAKE_PIXELS = 6.0
LEAN_DEGREES = 7.0

# The hop: a press throws the car up; it stretches as it rises and squashes as it lands.
HOP_SPEED = 950.0  # pixels per second up
HOP_GRAVITY = 3400.0  # pixels per second squared: a peak of about 130 px, half a second up
HOP_MAX = 240.0  # mashing in the air keeps it up, never higher than this
HOP_CLEAR = 45.0  # pixels up: this high, an obstacle or rival passes underneath
LAND_SECONDS = 0.35
SQUASH = 0.2  # the biggest squash or stretch of the car
# world units per screen pixel at the car, to compare a hop with a star's height
PX_TO_WORLD = PLAYER_Z / (CAMERA_DEPTH * (HEIGHT - HORIZON_Y))

# Stars along the road.
STAR_CAP = 24
# Star patterns are laid this many segments ahead, not at the end of the drawn road: over the
# whole road the cap would set how many stars there are, whatever the road's mix asks for.
STAR_AHEAD = 50
STAR_FADE = 12 * SEGMENT  # so they grow in from nothing over this much road, never pop in
STAR_Y = 300.0  # world units: stars float this high, about the middle of the car
STAR_SIZE = 300.0  # world units across
STAR_HALF = 0.3  # road half-widths: how close the car must pass to collect one
SUPER_STAR_HALF = 0.5
PULL_REACH = 0.8  # a Super Star pulls in stars this far to either side
PULL_AHEAD = 16 * SEGMENT  # once they are this close
NOTE_PAUSE = 0.8  # seconds without a star before the tune starts again from the bottom
NOTE_GAP = 0.05  # seconds: magnet stars arriving together play one note
FLIGHT_CAP = 32
FLIGHT_ARC = 90.0  # pixels: flying stars rise this much on their way

# The star meter along the top, and what a full one gives.
METER_Y = 58
METER_GAP = 96
METER_RADIUS = 34.0
POP_SECONDS = 0.45
SUPER_SECONDS = 6.0
SUPER_RUMBLE_EVERY = 0.8
DRAIN_SECONDS = 0.8
SPIN_SECONDS = 1.6

# Boost strips, rivals, surprise boxes and the arch.
BOOST_CAP = 3
BOOST_SEGMENTS = 3
BOOST_HALF = 0.34  # the strip covers one lane
TURBO_SECONDS = 2.0
RIVAL_CAP = 3
RIVAL_HEIGHT = 560.0
RIVAL_AHEAD = 55  # segments ahead a rival appears: near enough to see, then overtaken
RIVAL_SPEEDS = (0.45, 0.6)  # times SPEED
RIVAL_HIT = 0.42
BUMP_GAP = 1.5 * SEGMENT  # a rival this close ahead in the car's lane is bumped
RIVAL_WOBBLE = 0.9
RIVAL_KICK = 2600.0  # world units per second a bumped rival scoots ahead with
RIVAL_POP = 0.5
BOX_CAP = 2
BOX_HEIGHT = 420.0  # big enough to spot from far off, floating over its lane
BOX_LIFT = 200.0
TREAT_SECONDS = {"turbo": 3.0, "giant": 5.0, "magnet": 5.0, "storm": 4.0}
GIANT_SCALE = 1.35  # bigger still hid the road ahead
FLAT_SECONDS = 0.45
ARCH_EVERY = 40.0  # seconds of driving between finish arches
ARCH_HEIGHT = 2100.0  # world units: its posts stand just beyond the kerbs
ARCH_STEP = 1.12  # the arch is scaled to a ladder of heights this far apart (see _arch)
ARCH_TILE = 64
# seconds between scaling two of the arch's sizes while driving: all of them are ready well
# before the first arch, and no frame scales more than one
ARCH_WARM_EVERY = 0.4

BACKDROP_MARGIN = 160
BACKDROP_SHIFT = 40.0  # backdrop pixels per unit of curve
CAR_WIDTH = 320
CAR_BOTTOM = 700
DASH = 0.03  # lane dash half-width in road half-widths
HAZE_ROWS = 56
HAZE_MIN_ALPHA = 8  # haze rows fainter than this are not drawn: nobody sees them

SPARKLE_COLOURS: tuple[tuple[int, int, int], ...] = (
    (255, 235, 120),
    (255, 170, 200),
    (160, 230, 255),
    (190, 255, 170),
)
RAINBOW_AT = len(SPARKLE_COLOURS)
PUFF = RAINBOW_AT + 12  # the white of a take-off or landing puff
# sparkles index into this: their own colours, then the rainbow, then the puff
PALETTE = SPARKLE_COLOURS + tuple(rainbow(i) for i in range(12)) + ((255, 255, 255),)
METER_KEY = (255, 0, 255)  # the see-through colour of the still meter's picture
CHEVRON_COLOURS =((255, 255, 255), (255, 214, 64), (255, 120, 170), (120, 220, 255))
BOOST_BASE = (255, 170, 60)

# entry kinds on the road, drawn far to near
SPRITE, STAR, ARCH = 0, 1, 2


Row = tuple[Strip, int, int]  # a strip and the screen rows it is drawn over, far then near
# a scaled sprite's size, and the pieces that draw it, each offset from the sprite's top left
Scaled = tuple[tuple[int, int], list[tuple[pygame.Surface, tuple[int, int]]]]


def visible_rows(strips: list[Strip]) -> list[Row]:
    """Near to far, only the strips that reach a row no nearer strip covers.

    Far strips thinner than a pixel would otherwise cost a full set of quads each (most of
    them, on the Pi). Each kept strip stretches down one row into the one before it, so no
    seam shows and no row is missed.
    """
    kept: list[Row] = []
    top = HEIGHT + 1
    for s in strips:
        y1 = int(s.y_far)
        if y1 < top:
            kept.append((s, y1, int(s.y_near) + 1 if not kept else top + 1))
            top = y1
    return kept


def _cut(img: pygame.Surface, tile: int) -> list[tuple[pygame.Surface, tuple[int, int]]]:
    """The picture as trimmed pieces (fx.pieces), with every fully solid piece made opaque.

    The Pi pays about 12 ns a pixel for an alpha blit and a seventh of that for an opaque
    one, and the middle of a cottage, a car or the arch's posts is solid paint.
    """
    parts = pieces(img, tile)
    if pygame.display.get_surface() is None:
        return parts
    out = []
    for part, spot in parts:
        w, h = part.get_size()
        # The art's paint is a shade short of solid (alpha 250 to 254), which nobody can see.
        if pygame.mask.from_surface(part, SOLID_ALPHA - 1).count() == w * h:
            part = part.convert()
        out.append((part, spot))
    return out


def _spring(k: float, v: float, want: float, dt: float) -> tuple[float, float]:
    """A springy ease of k towards want, overshooting a little, in steps short enough to hold."""
    steps = max(1, math.ceil(dt / 0.016))
    h = dt / steps
    for _ in range(steps):
        v += ((want - k) * 160.0 - v * 13.0) * h
        k += v * h
    return k, v


@dataclass
class Obstacle:
    x: float  # lane centre in road half-widths
    z: float
    spec: ObstacleSpec
    phase: float  # bobbing offset
    screen: tuple[float, float, float] | None = None
    fades: bool = False  # laid with a row of stars, so it grows in as they do


@dataclass
class Flyer:
    """A bumped obstacle or rival flying across the screen."""

    name: str
    x: float
    y: float
    height: float  # drawn height in pixels
    vx: float
    vy: float
    angle: float = 0.0
    spin: float = 0.0
    age: float = 0.0
    bounced: bool = False
    flat: float = 0.0  # seconds left squashed flat under a giant car, before it springs off


class DrivingScene(Scene):
    def __init__(self, ctx: Context, map_name: str = "seaside") -> None:
        super().__init__(ctx)
        self.cfg: MapConfig = load_map(map_name)
        self.sprites, self.placeholders = load_sprites(self.cfg, ctx.art.assets_dir)
        for name in (*RIVALS, "kart_box", "kart_arch"):
            self.sprites[name] = ctx.art.get(name)
        self._sizes = {name: img.get_size() for name, img in self.sprites.items()}
        self.track = Track(ctx.rng)
        self.z = 0.0
        self.x = 0.0
        self.speed = SPEED
        self.steer_x = 0.0
        self.target: float | None = None  # lane centre of a glide in progress
        self.lean = 0.0
        self.bounce = 0.0
        self.bounce_len = HIT_SECONDS
        self.shake = 0.0
        self.time = 0.0
        self.backdrop_x = 0.0
        # the hop: height in pixels, speed in pixels per second (up), and the landing squash
        self.hop_y = 0.0
        self.hop_v = 0.0
        self.land = 0.0
        # timers of the powers, in seconds left, and their springy looks (0 off, 1 on)
        self.turbo = 0.0
        self.super_t = 0.0
        self.giant = 0.0
        self.magnet = 0.0
        self.storm = 0.0
        self.treat: str | None = None
        self._turbo_k = self._turbo_v = 0.0
        self._giant_k = self._giant_v = 0.0
        self._rumble_clock = 0.0
        # the star meter and the tune of a run of stars
        self.star_count = 0
        self.meter_pop = [0.0] * METER_STARS
        self.meter_spin = 0.0
        self.meter_drain = 0.0
        self.note_step = 0
        self._note_time = -math.inf  # when the last star was collected
        self._note_played = -math.inf
        # what is on the road, and when the next of each comes
        self.mix = MIXES["plain"]
        rng = ctx.rng
        self.next_obstacle_seg = DRAW_SEGMENTS + rng.randint(0, 20)
        self.next_star_seg = 8  # a row is waiting from the very start, to lead the eye
        self.next_boost_seg = DRAW_SEGMENTS + rng.randint(30, 80)
        self.next_box_seg = DRAW_SEGMENTS + rng.randint(60, 120)
        self.rival_clock = 1.0
        self.arch_clock = 0.0
        self.arch_z: float | None = None
        self.obstacles: list[Obstacle] = []
        self.stars: list[Star] = []
        self.boosts: list[Boost] = []
        self.rivals: list[Rival] = []
        self.boxes: list[Box] = []
        self.flights: list[Flight] = []
        self.flying: list[Flyer] = []
        # sparkle: [x, y, vx, vy, age, PALETTE index, radius]
        self.sparkles: list[list[float]] = []
        self.particles = Particles(PARTICLE_CAP)
        # Every size of every spin of a star fits (a SpriteCache empties itself when full, and
        # at 200 that happened every few seconds): about 16 MB at most.
        self._shapes = SpriteCache()
        self._star_art = SpriteCache(star_master)
        self._last_lane = 0.0
        self.sprite_cache: OrderedDict[tuple[str, int], Scaled] = OrderedDict()
        self._lean_cache: dict[int, pygame.Surface] = {}
        self._car_pieces: OrderedDict[tuple[int, int, int], Scaled] = OrderedDict()
        self._turn_cache: OrderedDict[tuple[str, int, int], pygame.Surface] = OrderedDict()
        self._flat_cache: OrderedDict[tuple[str, int], pygame.Surface] = OrderedDict()
        self._arch_cache: dict[int, Scaled] = {}
        # Every rung of the arch's ladder, scaled one at a time over the first stretch of
        # driving (smallest first), so the first arch never waits on a big rescale.
        top = self._arch_rung(CAMERA_DEPTH / PLAYER_Z * ARCH_HEIGHT * (HEIGHT - HORIZON_Y)) + 1
        self._arch_warm = list(range(top, 0, -1))
        self._warm_clock = 0.0
        self._shadows: dict[int, Scaled] = {}
        # the meter while nothing on it moves: its fills, its picture and where it goes
        self._meter_still: tuple[list[float | None], pygame.Surface, tuple[int, int]] | None
        self._meter_still = None
        self._backdrop, self._backdrop_top = self._prepare_backdrop()
        self._car = self._prepare_car()
        self._shadow = self._prepare_shadow()
        self._haze = self._prepare_haze()
        # Every strip of one stripe shade draws the same quads in the same colours.
        self._ground_plans = {alt: self._ground_plan(alt) for alt in (False, True)}

    def object_count(self) -> int:
        on_road = len(self.obstacles) + len(self.stars) + len(self.boosts) + len(self.rivals)
        on_road += len(self.boxes) + (self.arch_z is not None)
        effects = len(self.flying) + len(self.sparkles) + len(self.flights) + len(self.particles)
        return on_road + effects

    # preparation, once at scene start

    def _prepare_backdrop(self) -> tuple[pygame.Surface, int]:
        """Scale the backdrop so its horizon lands on HORIZON_Y and it covers the screen."""
        img = self.sprites[self.cfg.backdrop]
        w, h = img.get_size()
        horizon = self.cfg.backdrop_horizon
        scale = max(
            HORIZON_Y / (h * horizon),
            (HEIGHT - HORIZON_Y) / (h * (1 - horizon)),
            (WIDTH + 2 * BACKDROP_MARGIN) / w,
        )
        size = (math.ceil(w * scale), math.ceil(h * scale))
        scaled = pygame.transform.smoothscale(img, size)
        return scaled, round(HORIZON_Y - h * horizon * scale)

    def _prepare_car(self) -> pygame.Surface:
        img = self.sprites[self.cfg.car]
        w, h = img.get_size()
        return pygame.transform.smoothscale(img, (CAR_WIDTH, round(CAR_WIDTH * h / w)))

    def _prepare_shadow(self) -> pygame.Surface:
        shadow = pygame.Surface((CAR_WIDTH + 40, 70), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (30, 20, 40, 90), shadow.get_rect())
        return shadow

    def _prepare_haze(self) -> pygame.Surface:
        """A soft band of horizon colour so the far end of the road fades out."""
        bd = self._backdrop
        r, g, b = bd.get_at((bd.get_width() // 2, max(0, HORIZON_Y - self._backdrop_top - 4)))[:3]
        haze = pygame.Surface((WIDTH, HAZE_ROWS), pygame.SRCALPHA)
        for row in range(HAZE_ROWS):
            alpha = int(200 * (1 - row / HAZE_ROWS) ** 2)
            pygame.draw.line(haze, (r, g, b, alpha), (0, row), (WIDTH, row))
        # its faint bottom rows change nothing anyone can see, and cost the Pi a blit each
        seen = haze.get_bounding_rect(min_alpha=HAZE_MIN_ALPHA)
        return haze.subsurface((0, 0, WIDTH, seen.bottom)).copy()

    # input

    def handle(self, action: Action) -> None:
        if action.kind in (Kind.PRESS, Kind.SHAKE):
            self.ctx.sound.play(self.cfg.horn)
            self._jump()
        elif action.kind is Kind.MOVE:
            self._arrow(action.dx)
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))

    def settle(self) -> None:
        self.target = None  # a lane glide under way stops where it is
        self.steer_x = 0.0

    def _jump(self) -> None:
        """Throw the car up. In the air another press lifts it again, up to HOP_MAX."""
        if self.hop_y <= 0:
            self.hop_v = HOP_SPEED
            self._puff()
        else:
            self.hop_v = max(self.hop_v, HOP_SPEED * 0.6)
        self.land = 0.0

    def _bump_bounce(self, seconds: float) -> None:
        self.bounce, self.bounce_len = seconds, seconds

    def _arrow(self, dx: int) -> None:
        ahead = [lane for lane in LANES if lane > self.x + 1e-9] if dx > 0 else []
        behind = [lane for lane in LANES if lane < self.x - 1e-9] if dx < 0 else []
        if dx > 0 and ahead:
            self.target = min(ahead)
        elif dx < 0 and behind:
            self.target = max(behind)
        else:
            self.target = None
            self.ctx.sound.play("chime")  # no lane that way: the press still does something
            self._bump_bounce(CHIME_SECONDS)

    def _rumble(self, strength: float, seconds: float) -> None:
        if self.ctx.rumble is not None:
            self.ctx.rumble(strength, seconds)

    # simulation

    def update(self, dt: float) -> None:
        dt = max(0.0, min(MAX_DT, dt))
        self.time += dt
        self.bounce = max(0.0, self.bounce - dt)
        self.shake = max(0.0, self.shake - dt)
        self._tick(dt)
        self._update_hop(dt)
        want = SPEED * max(
            TURBO_SPEED if self.turbo > 0 else 1.0, SUPER_SPEED if self.super_t > 0 else 1.0
        )
        self.speed += (want - self.speed) * min(1.0, SPEED_EASE * dt)
        self.z += self.speed * dt
        self._move_car(dt)
        base = int(self.z // SEGMENT)
        self.track.drop_before(base - 2)
        curve = self.track.segment(base).curve
        self.track.segment(base + DRAW_SEGMENTS)
        self._spawn(base)
        self._spawn_rival(dt)
        self._arch_due(dt, base)
        self._move_rivals(dt)
        self._attract(dt)
        self._resolve()
        self._collect()
        self._drive_over_boosts()
        self._meet_rivals()
        self._open_boxes()
        self._pass_arch()
        self._powers(dt)
        self._update_flights(dt)
        self._update_flyers(dt)
        self._update_sparkles(dt)
        self.particles.update(dt)
        self._warm_clock -= dt
        if self._arch_warm and (self._warm_clock <= 0 or self.arch_z is not None):
            self._warm_clock = ARCH_WARM_EVERY
            self._arch_step(self._arch_warm.pop())
        aim = max(-BACKDROP_MARGIN, min(BACKDROP_MARGIN, -curve * BACKDROP_SHIFT))
        self.backdrop_x += (aim - self.backdrop_x) * min(1.0, 3.0 * dt)

    def _tick(self, dt: float) -> None:
        self.turbo = max(0.0, self.turbo - dt)
        self.giant = max(0.0, self.giant - dt)
        self.magnet = max(0.0, self.magnet - dt)
        self.storm = max(0.0, self.storm - dt)
        if self.turbo <= 0 and self.giant <= 0 and self.magnet <= 0 and self.storm <= 0:
            self.treat = None
        self.land = max(0.0, self.land - dt)
        self.meter_spin = max(0.0, self.meter_spin - dt)
        self.meter_drain = max(0.0, self.meter_drain - dt)
        self.meter_pop = [max(0.0, p - dt) for p in self.meter_pop]
        if self.super_t > 0:
            self.super_t = max(0.0, self.super_t - dt)
            if self.super_t <= 0:  # the Super Star is over: the meter empties, softly
                self.ctx.sound.play("whoosh")
                self.star_count = 0
                self.meter_drain = DRAIN_SECONDS
        self._turbo_k, self._turbo_v = _spring(
            self._turbo_k, self._turbo_v, 1.0 if self.turbo > 0 else 0.0, dt
        )
        self._giant_k, self._giant_v = _spring(
            self._giant_k, self._giant_v, 1.0 if self.giant > 0 else 0.0, dt
        )

    def _update_hop(self, dt: float) -> None:
        if self.hop_y <= 0 and self.hop_v <= 0:
            return
        self.hop_v -= HOP_GRAVITY * dt
        self.hop_y += self.hop_v * dt
        if self.hop_y <= 0:
            self.hop_y = self.hop_v = 0.0
            self.land = LAND_SECONDS
            self._puff()
        elif self.hop_y > HOP_MAX:
            self.hop_y, self.hop_v = HOP_MAX, min(self.hop_v, 0.0)

    def _move_car(self, dt: float) -> None:
        steer = self.steer_x
        lean_to = steer
        if self.target is not None:
            # A lane glide finishes before steering takes over again. A tilted pad steers on
            # every frame, so letting steering cancel the glide would make arrow taps useless.
            gap = self.target - self.x
            step = GLIDE_SPEED * dt
            lean_to = 0.5 if gap > 0 else -0.5
            if abs(gap) <= step:
                self.x, self.target = self.target, None
            else:
                self.x += step if gap > 0 else -step
        elif abs(steer) > 1e-9:
            self.x += steer * STEER_SPEED * dt
        self.x = max(-X_MAX, min(X_MAX, self.x))
        self.lean += (lean_to - self.lean) * min(1.0, 10.0 * dt)

    def _busy(self, lane: float, z: float, reach: float = 4 * SEGMENT) -> bool:
        """Whether a star or obstacle already sits in the lane near z."""
        for s in self.stars:
            if abs(s.x - lane) < 0.3 and abs(s.z - z) < reach:
                return True
        return any(abs(o.x - lane) < 0.3 and abs(o.z - z) < reach for o in self.obstacles)

    def _lane(self, z: float) -> float:
        free = [lane for lane in LANES if not self._busy(lane, z)]
        return self.ctx.rng.choice(free or LANES)

    def _spawn(self, base: int) -> None:
        rng = self.ctx.rng
        far = base + DRAW_SEGMENTS - 1
        self.next_star_seg = max(self.next_star_seg, base + 4)
        while self.next_star_seg <= base + STAR_AHEAD:  # the rest of the road is just later
            seg = self.next_star_seg
            stars, hop = formation(rng)
            # whole patterns only, so a run's tune is never cut short
            if len(self.stars) + len(stars) <= STAR_CAP:
                for x, k, lift in stars:
                    self.stars.append(Star(x, (seg + k) * SEGMENT + SEGMENT / 2, lift))
                if hop and len(self.obstacles) < OBSTACLE_CAP:
                    x, k, _lift = stars[len(stars) // 2]
                    spec = rng.choice(self.cfg.obstacles)
                    z = (seg + k) * SEGMENT + SEGMENT / 2
                    self.obstacles.append(
                        Obstacle(x, z, spec, rng.uniform(0, math.tau), fades=True)
                    )
                self._last_lane = min(LANES, key=lambda lane: abs(lane - stars[-1][0]))
            self.next_star_seg = seg + stars[-1][1] + 1 + rng.randint(*self.mix.star_gap)
        self.next_obstacle_seg = max(self.next_obstacle_seg, far)
        while self.next_obstacle_seg <= far:
            seg = self.next_obstacle_seg
            self.next_obstacle_seg += rng.randint(*OBSTACLE_GAP)
            if len(self.obstacles) < OBSTACLE_CAP:
                spec = rng.choice(self.cfg.obstacles)
                z = seg * SEGMENT + SEGMENT / 2
                phase = rng.uniform(0, math.tau)
                self.obstacles.append(Obstacle(self._lane(z), z, spec, phase))
        self.next_boost_seg = max(self.next_boost_seg, far)
        while self.next_boost_seg <= far:
            seg = self.next_boost_seg
            self.next_boost_seg += rng.randint(*self.mix.boost_gap)
            if len(self.boosts) < BOOST_CAP:
                # at the end of the latest row of stars, so the eye runs on into it
                last = max((s.z for s in self.stars), default=0.0)
                z = max(seg * SEGMENT, last + 2 * SEGMENT)
                self.boosts.append(Boost(self._last_lane, z))
        self.next_box_seg = max(self.next_box_seg, far)
        while self.next_box_seg <= far:
            seg = self.next_box_seg
            self.next_box_seg += rng.randint(*self.mix.box_gap)
            if len(self.boxes) < BOX_CAP:
                z = seg * SEGMENT + SEGMENT / 2
                self.boxes.append(Box(self._lane(z), z, rng.uniform(0, math.tau)))

    def _spawn_rival(self, dt: float) -> None:
        self.rival_clock -= dt
        if self.rival_clock > 0:
            return
        rng = self.ctx.rng
        self.rival_clock = rng.uniform(*self.mix.rival_every)
        if len(self.rivals) >= RIVAL_CAP:
            return
        z = self.z + PLAYER_Z + RIVAL_AHEAD * SEGMENT
        lanes = [
            lane for lane in LANES
            if not any(abs(r.x - lane) < 0.3 and abs(r.z - z) < 20 * SEGMENT for r in self.rivals)
        ]  # fmt: skip
        if not lanes:
            return
        lane = rng.choice(lanes)
        names = [n for n in RIVALS if n not in {r.name for r in self.rivals}] or list(RIVALS)
        speed = SPEED * rng.uniform(*RIVAL_SPEEDS)
        self.rivals.append(
            Rival(rng.choice(names), lane, z, speed, lane, rng.uniform(0, math.tau),
                  change=rng.uniform(3.0, 6.0))
        )  # fmt: skip

    def _move_rivals(self, dt: float) -> None:
        rng = self.ctx.rng
        for r in self.rivals:
            r.age += dt
            r.wobble = max(0.0, r.wobble - dt)
            r.kick *= math.exp(-1.5 * dt)
            r.z += (r.speed + r.kick) * dt
            r.change -= dt
            blocked = any(
                0 < ob.z - r.z < 8 * SEGMENT and abs(ob.x - r.target) < 0.3 for ob in self.obstacles
            )
            if blocked or r.change <= 0:
                r.change = rng.uniform(3.0, 6.0)
                near = [lane for lane in LANES if 0.3 < abs(lane - r.target) < 0.7]
                clear = [
                    lane for lane in near
                    if not any(0 < ob.z - r.z < 8 * SEGMENT and abs(ob.x - lane) < 0.3
                               for ob in self.obstacles)
                ]  # fmt: skip
                r.target = rng.choice(clear or near)
            r.x += (r.target - r.x) * min(1.0, 2.0 * dt)

    def _attract(self, dt: float) -> None:
        """A Super Star pulls nearby stars into its lane; a magnet sends every star it sees."""
        if self.super_t > 0:
            plane = self.z + PLAYER_Z
            pull = min(1.0, 5.0 * dt)
            for s in self.stars:
                if s.z - plane < PULL_AHEAD and abs(s.x - self.x) < PULL_REACH:
                    s.x += (self.x - s.x) * pull
        if self.magnet > 0:
            rect = self.car_rect()
            kept = []
            for s in self.stars:
                if s.screen is None or len(self.flights) >= FLIGHT_CAP:
                    kept.append(s)
                    continue
                x, y, size = s.screen
                life = 0.35 + 0.03 * len(self.flights)
                self.flights.append(
                    Flight(x, y, rect.centerx, rect.top + 60, life, max(size, 40.0), True)
                )
            self.stars = kept

    def _resolve(self) -> None:
        """An obstacle reaching the car's row is bumped, hopped, squashed, flung or dodged."""
        plane = self.z + PLAYER_Z
        passed = [ob for ob in self.obstacles if ob.z <= plane]
        if not passed:
            return
        self.obstacles = [ob for ob in self.obstacles if ob.z > plane]
        for ob in passed:
            if abs(ob.x - self.x) >= HIT_HALF or self.hop_y >= HOP_CLEAR:
                self.ctx.sound.play("cheer")  # dodged or hopped clean over: a small cheer
                self._cheer()
            elif self.super_t > 0:
                self._fling(ob.spec.image, ob.x, ob.spec.height)
            elif self.giant > 0:
                self._flatten(ob)
            else:
                self._bump(ob)

    def _at_car(self, lane_x: float, height: float) -> tuple[float, float, float]:
        """Screen x, centre y and pixel height of a thing of `height` world units at the car."""
        scale = CAMERA_DEPTH / PLAYER_Z
        h = scale * height * (HEIGHT - HORIZON_Y)
        return WIDTH / 2 + scale * (lane_x - self.x) * ROAD_HALF * WIDTH / 2, HEIGHT - h / 2, h

    def _launch(self, name: str, lane_x: float, height: float, flat: float = 0.0) -> Flyer:
        rng = self.ctx.rng
        side = 1 if lane_x > self.x else -1 if lane_x < self.x else rng.choice((-1, 1))
        sx, sy, h = self._at_car(lane_x, height)
        flyer = Flyer(
            name, sx, sy, h,
            vx=side * rng.uniform(250, 500),
            vy=-rng.uniform(500, 800),
            spin=side * rng.uniform(200, 500),
            flat=flat,
        )  # fmt: skip
        self.flying.append(flyer)
        del self.flying[: max(0, len(self.flying) - FLYER_CAP)]
        return flyer

    def _bump(self, ob: Obstacle) -> None:
        self.ctx.sound.play("boing")
        self._rumble(0.6, 0.25)
        self._bump_bounce(HIT_SECONDS)
        self.shake = SHAKE_SECONDS
        self._launch(ob.spec.image, ob.x, ob.spec.height)

    def _fling(self, name: str, lane_x: float, height: float) -> None:
        """A Super Star sends whatever it touches flying in a burst of confetti."""
        self.ctx.sound.play("cheer")
        self._rumble(0.4, 0.15)
        flyer = self._launch(name, lane_x, height)
        flyer.vy *= 1.3
        self._burst(flyer.x, flyer.y, 18, "confetti")

    def _flatten(self, ob: Obstacle) -> None:
        """A giant car squashes an obstacle flat like a pancake; it springs back up after."""
        self.ctx.sound.play("splat")
        self._rumble(0.5, 0.15)
        self.shake = SHAKE_SECONDS * 0.6
        self._launch(ob.spec.image, ob.x, ob.spec.height, flat=FLAT_SECONDS)

    def _cheer(self) -> None:
        rect = self.car_rect()
        for _ in range(10):
            self._sparkle(rect.centerx + self.ctx.rng.uniform(-160, 160), rect.top + 20)

    def _puff(self) -> None:
        """A little cloud of sparkles at the wheels, for a take-off or a landing."""
        rect = self.car_rect()
        for side in (-1, 1):
            for _ in range(3):
                self._sparkle(rect.centerx + side * 120, rect.bottom - 10, PUFF)

    def _sparkle(self, x: float, y: float, colour: int | None = None, size: float = 9.0) -> None:
        rng = self.ctx.rng
        angle = rng.uniform(0, math.tau)
        speed = rng.uniform(80, 260)
        if colour is None:
            colour = rng.randrange(len(SPARKLE_COLOURS))
        self.sparkles.append(
            [x, y, math.cos(angle) * speed, math.sin(angle) * speed, 0.0, colour, size]
        )
        del self.sparkles[: max(0, len(self.sparkles) - SPARKLE_CAP)]

    def _burst(self, x: float, y: float, n: int, kind: str, up: float = 160.0) -> None:
        rng = self.ctx.rng
        for _ in range(n):
            angle = rng.uniform(0, math.tau)
            speed = rng.uniform(150, 450)
            self.particles.add(Particle(
                x, y, math.cos(angle) * speed, math.sin(angle) * speed - up,
                rng.uniform(0.6, 1.1), kind, rng.randrange(12), rng.uniform(18, 30),
                gravity=700.0, drag=1.2,
            ))  # fmt: skip

    def _confetti_rain(self, n: int) -> None:
        rng = self.ctx.rng
        for _ in range(n):
            self.particles.add(Particle(
                rng.uniform(0, WIDTH), rng.uniform(-40, -10), rng.uniform(-80, 80),
                rng.uniform(120, 260), 2.4, "confetti", rng.randrange(12), rng.uniform(18, 28),
                gravity=160.0, drag=0.4,
            ))  # fmt: skip

    # stars and the meter

    def _collect(self) -> None:
        plane = self.z + PLAYER_Z
        if not self.stars or min(s.z for s in self.stars) > plane:
            return
        reach = SUPER_STAR_HALF if self.super_t > 0 else STAR_HALF
        up = self.hop_y * PX_TO_WORLD
        tall = self.super_t > 0 or self.giant > 0  # a Super Star or a giant reaches high ones
        kept = []
        for s in self.stars:
            if s.z > plane:
                kept.append(s)
            elif abs(s.x - self.x) < reach and (s.lift <= 0 or tall or up >= s.lift * 0.5):
                self._pickup(s.screen)
        self.stars = kept

    def _pickup(self, spot: tuple[float, float, float] | None) -> None:
        """A star collected: a note of the climbing tune, sparkles, and the meter fills."""
        if self.time - self._note_time > NOTE_PAUSE:
            self.note_step = 0
        if self.time - self._note_played >= NOTE_GAP:
            self.ctx.sound.play(STAR_NOTES[min(self.note_step, len(STAR_NOTES) - 1)])
            self._note_played = self.time
        self.note_step += 1
        self._note_time = self.time
        rect = self.car_rect()
        x, y = (spot[0], spot[1]) if spot is not None else (rect.centerx, rect.top + 40)
        for _ in range(6):
            self._sparkle(x, y, 0)
        if self.super_t > 0 or self.star_count >= METER_FULL:
            return
        self.star_count += 1
        slot = (self.star_count - 1) // STARS_PER_SLOT
        self.meter_pop[slot] = POP_SECONDS
        if len(self.flights) < FLIGHT_CAP:
            tx, ty = self._meter_centre(slot)
            self.flights.append(Flight(x, y, tx, ty, 0.4, 56.0, False))
        if self.star_count >= METER_FULL:
            self._super_start()

    def _super_start(self) -> None:
        self.super_t = SUPER_SECONDS
        self._rumble_clock = 0.0
        self.ctx.sound.play("cheer")
        rect = self.car_rect()
        self._burst(rect.centerx, rect.centery, 24, "star", up=300.0)

    @staticmethod
    def _meter_centre(slot: int) -> tuple[int, int]:
        return WIDTH // 2 + (slot - (METER_STARS - 1) // 2) * METER_GAP, METER_Y

    def meter_fills(self) -> list[float]:
        """How full each meter star is, 0 to 1, as drawn."""
        if self.meter_drain > 0:
            k = self.meter_drain / DRAIN_SECONDS
            return [max(0.0, min(1.0, k * 1.5 - i * 0.12)) for i in range(METER_STARS)]
        count = METER_FULL if self.super_t > 0 else self.star_count
        return [
            max(0.0, min(1.0, (count - i * STARS_PER_SLOT) / STARS_PER_SLOT))
            for i in range(METER_STARS)
        ]

    # boosts, rivals, boxes and the arch

    def _drive_over_boosts(self) -> None:
        plane = self.z + PLAYER_Z
        kept = []
        for b in self.boosts:
            end = b.z + BOOST_SEGMENTS * SEGMENT
            if b.z <= plane and abs(b.x - self.x) < BOOST_HALF and self.hop_y < HOP_CLEAR:
                self._turbo(TURBO_SECONDS, "whoosh")
            elif end > plane:
                kept.append(b)
        self.boosts = kept

    def _turbo(self, seconds: float, sound: str) -> None:
        self.turbo = max(self.turbo, seconds)
        self.ctx.sound.play(sound)
        self._rumble(0.5, 0.2)
        rect = self.car_rect()
        for side in (-1, 1):
            for _ in range(4):
                self._sparkle(rect.centerx + side * 110, rect.bottom - 20, RAINBOW_AT + 1)

    def _meet_rivals(self) -> None:
        plane = self.z + PLAYER_Z
        rng = self.ctx.rng
        kept = []
        for r in self.rivals:
            gap = r.z - plane
            if gap <= 0:  # overtaken: a cheer from the car and a toot back from the rival
                self.ctx.sound.play(rng.choice(("cheer", "giggle")))
                self.ctx.sound.play("honk")
                rect = self.car_rect()
                side = 1 if r.x > self.x else -1
                for _ in range(8):
                    self._sparkle(rect.centerx + side * 230, rect.top + 40)
                continue
            if (gap < BUMP_GAP and r.wobble <= 0 and abs(r.x - self.x) < RIVAL_HIT
                    and self.hop_y < HOP_CLEAR):  # fmt: skip
                if self.super_t > 0:
                    self._fling(r.name, r.x, RIVAL_HEIGHT)
                    continue
                self._bump_rival(r)
            kept.append(r)
        self.rivals = kept

    def _bump_rival(self, r: Rival) -> None:
        """A bump is funny, never a setback: both wobble, a boing, and the rival scoots aside."""
        self.ctx.sound.play("boing")
        self._rumble(0.45, 0.2)
        self._bump_bounce(HIT_SECONDS)
        self.shake = SHAKE_SECONDS * 0.7
        r.wobble = RIVAL_WOBBLE
        r.kick = RIVAL_KICK
        side = 1 if r.x > self.x else -1 if r.x < self.x else self.ctx.rng.choice((-1, 1))
        away = [lane for lane in LANES if (lane - self.x) * side > HIT_HALF]
        r.target = away[0] if away else max(LANES, key=lambda lane: abs(lane - self.x))
        rect = self.car_rect()
        for _ in range(8):
            self._sparkle(rect.centerx + side * 120, rect.top + 30)

    def _open_boxes(self) -> None:
        plane = self.z + PLAYER_Z
        kept = []
        for b in self.boxes:
            if b.z > plane:
                kept.append(b)
            elif abs(b.x - self.x) < HIT_HALF:
                self._open(b)
        self.boxes = kept

    def _open(self, box: Box) -> None:
        """The box pops in a burst of confetti and gives a treat, never the same twice running."""
        rect = self.car_rect()
        x, y = (box.screen[0], box.screen[1]) if box.screen else (rect.centerx, rect.top)
        self.ctx.sound.play("pop")
        self._burst(x, y, 22, "confetti")
        self._burst(x, y, 8, "star")
        treat = self.ctx.rng.choice([t for t in TREATS if t != self.treat])
        self.give(treat)

    def give(self, treat: str) -> None:
        """Start a surprise box's treat, with its own look and sound."""
        self.treat = treat
        seconds = TREAT_SECONDS[treat]
        if treat == "turbo":
            self._turbo(seconds, "launch")
        elif treat == "giant":
            self.giant = seconds
            self.ctx.sound.play("inflate")
            self._rumble(0.4, 0.3)
        elif treat == "magnet":
            self.magnet = seconds
            self.ctx.sound.play("swish")
        else:
            self.storm = seconds
            self.ctx.sound.play("boom")
            self._confetti_rain(30)

    def _arch_due(self, dt: float, base: int) -> None:
        self.arch_clock += dt
        if self.arch_clock < ARCH_EVERY or self.arch_z is not None:
            return
        self.arch_clock = 0.0
        self.arch_z = (base + DRAW_SEGMENTS - 2) * SEGMENT

    def _pass_arch(self) -> None:
        if self.arch_z is None or self.arch_z > self.z + PLAYER_Z:
            return
        self.arch_z = None
        self.ctx.sound.play("cheer")
        self._rumble(0.6, 0.45)
        self.meter_spin = SPIN_SECONDS
        self._confetti_rain(50)
        rect = self.car_rect()
        self._burst(rect.centerx, rect.top, 20, "star", up=320.0)
        # the road after the arch feels new: more bends, more stars or more rivals
        choices = [m for name, m in MIXES.items() if name not in ("plain", self.mix.name)]
        self.mix = self.ctx.rng.choice(choices)
        self.track.curviness = self.mix.curviness

    def _powers(self, dt: float) -> None:
        rng = self.ctx.rng
        if self.super_t > 0:
            self._rumble_clock -= dt
            if self._rumble_clock <= 0:
                self._rumble_clock = SUPER_RUMBLE_EVERY
                self._rumble(0.25, 0.2)
            # a rainbow trail streaming back from the car
            rect = self.car_rect()
            colour = RAINBOW_AT + int(self.time * 14) % 12
            for side in (-1, 1):
                self.sparkles.append([
                    rect.centerx + side * rng.uniform(90, 130), rect.bottom - 30,
                    side * rng.uniform(30, 120), rng.uniform(220, 360), 0.3, colour, 17.0,
                ])  # fmt: skip
            del self.sparkles[: max(0, len(self.sparkles) - SPARKLE_CAP)]
        if self.storm > 0:
            if rng.random() < 0.6:
                self._confetti_rain(1)
            turned = False
            kept = []
            for ob in self.obstacles:
                if ob.screen is None:
                    kept.append(ob)
                    continue
                turned = True
                x, y, _h = ob.screen
                self._burst(x, y, 10, "star")
                for k in range(3):  # where it stood, a short row of stars to collect
                    if len(self.stars) < STAR_CAP:
                        self.stars.append(Star(ob.x, ob.z + k * STAR_EVERY * SEGMENT))
            self.obstacles = kept
            if turned:
                self.ctx.sound.play("twinkle")

    def _update_flights(self, dt: float) -> None:
        arrived = 0
        kept = []
        for f in self.flights:
            f.age += dt
            if f.age < f.life:
                kept.append(f)
            elif f.collects:
                arrived += 1
        self.flights = kept
        for _ in range(arrived):
            self._pickup(None)

    def _update_flyers(self, dt: float) -> None:
        kept: list[Flyer] = []
        for f in self.flying:
            if f.flat > 0:
                f.flat -= dt
                if f.flat <= 0:  # springs back up off the road and away
                    self.ctx.sound.play("boing")
                    f.y = HEIGHT - f.height / 2
                kept.append(f)
                continue
            f.age += dt
            f.vy += GRAVITY * dt
            f.x += f.vx * dt
            f.y += f.vy * dt
            f.angle += f.spin * dt
            if f.y > HEIGHT - 60 and f.vy > 0 and not f.bounced:
                f.bounced, f.vy = True, -f.vy * 0.5
            if f.age < FLYER_LIFE and -300 < f.x < WIDTH + 300 and f.y < HEIGHT + 400:
                kept.append(f)
        self.flying = kept

    def _update_sparkles(self, dt: float) -> None:
        for s in self.sparkles:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            s[2] *= max(0.0, 1 - 2.5 * dt)
            s[3] *= max(0.0, 1 - 2.5 * dt)
            s[4] += dt
        self.sparkles = [s for s in self.sparkles if s[4] < SPARKLE_LIFE]

    # drawing

    def _bounce_offset(self) -> float:
        if self.bounce <= 0:
            return 0.0
        progress = 1.0 - self.bounce / self.bounce_len
        return -BUMP_HEIGHT * abs(math.sin(progress * math.pi * 2.5)) * (1 - progress)

    def car_rect(self) -> pygame.Rect:
        """Where the plain car (unturned, unsquashed) is drawn this frame, without the shake."""
        rect = self._car.get_rect()
        rect.midbottom = (WIDTH // 2, round(CAR_BOTTOM + self._bounce_offset() - self.hop_y))
        return rect

    def car_shape(self) -> tuple[float, float]:
        """The car's width and height as multiples of its usual size.

        It stretches while it flies and squashes as it lands, stretches under a turbo, and
        grows for the giant treat.
        """
        t = 0.0
        if self.hop_y > 0:
            t -= 0.6 * min(1.0, abs(self.hop_v) / HOP_SPEED)
        if self.land > 0:
            t += bounce(self.land / LAND_SECONDS)
        t -= 0.5 * self._turbo_k
        t = round(max(-1.0, min(1.0, t)) * 5) / 5  # a few steps of squash, cached as shapes
        sx, sy = squash(t, SQUASH)
        g = 1.0 + (GIANT_SCALE - 1.0) * self._giant_k
        return sx * g, sy * g

    def car_image(self, lean: float) -> pygame.Surface:
        """The car tilted for a steer of `lean` (-1..1), from a cache of whole degrees."""
        degrees = round(-lean * LEAN_DEGREES)
        if degrees == 0:
            return self._car
        if degrees not in self._lean_cache:
            self._lean_cache[degrees] = pygame.transform.rotate(self._car, degrees)
        return self._lean_cache[degrees]

    def _size(self, name: str, height: float) -> tuple[int, int]:
        """The size the sprite is scaled to for about `height` pixels tall.

        Heights round to SPRITE_STEP, and big ones to SIZE_SHARE of themselves: a sprite
        close up grows that much in a frame or two anyway, and every 4 pixel size of every
        big sprite did not fit the cache, so the Pi rescaled one or two a frame.
        """
        step = max(SPRITE_STEP, int(height * SIZE_SHARE) // SPRITE_STEP * SPRITE_STEP)
        h = max(SPRITE_STEP, round(height / step) * step)
        src_w, src_h = self._sizes[name]
        return max(1, round(h * src_w / src_h)), h

    def _scaled(self, name: str, height: float) -> Scaled:
        """The sprite scaled to about `height` pixels tall, through a bounded cache.

        It comes as its size and the pieces to draw it by (see _cut), each offset from its
        top left: a big pine or lamp post close up is mostly clear pixels, and the Pi pays
        for every one it blits.
        """
        size = self._size(name, height)
        key = (name, size[1])
        item = self.sprite_cache.get(key)
        if item is None:
            img = pygame.transform.scale(self.sprites[name], size)
            if size[1] >= PIECES_FROM:
                parts = _cut(img, max(PIECE_TILE, size[1] // 8))
            else:
                parts = [(img, (0, 0))]
            item = self.sprite_cache[key] = (size, parts)
            while len(self.sprite_cache) > SPRITE_CACHE_MAX:
                self.sprite_cache.popitem(last=False)
        else:
            self.sprite_cache.move_to_end(key)
        return item

    @staticmethod
    def _arch_rung(height: float) -> int:
        return max(0, round(math.log(max(height, SPRITE_STEP) / SPRITE_STEP, ARCH_STEP)))

    def _arch_step(self, rung: int) -> Scaled:
        """The arch at one rung of its ladder of sizes, kept for every later arch.

        The arch is a big picture that grows fast as it comes near; scaling it to every
        4 pixel size on the way would cost the Pi several big rescales a frame.
        """
        item = self._arch_cache.get(rung)
        if item is None:
            h = round(SPRITE_STEP * ARCH_STEP**rung)
            src_w, src_h = self._sizes["kart_arch"]
            size = (max(1, round(h * src_w / src_h)), h)
            img = pygame.transform.smoothscale(self.sprites["kart_arch"], size)
            # big rungs in big tiles, as _scaled does: hundreds of small ones cost more to cut
            parts = _cut(img, max(ARCH_TILE, h // 8)) if h >= PIECES_FROM else [(img, (0, 0))]
            item = self._arch_cache[rung] = (size, parts)
        return item

    def _turned(self, name: str, height: float, angle: float) -> pygame.Surface:
        """A flyer's sprite turned to the nearest FLYER_TURN_STEP, through a bounded cache.

        A flyer spins a few degrees a frame; turning it afresh every frame cost the Pi a
        rotation per flyer per frame, and steps this small still look like a smooth tumble.
        """
        step = round(angle / FLYER_TURN_STEP) % (360 // FLYER_TURN_STEP)
        key = (name, max(SPRITE_STEP, round(height / SPRITE_STEP) * SPRITE_STEP), step)
        img = self._turn_cache.get(key)
        if img is None:
            img = pygame.transform.scale(self.sprites[name], self._size(name, height))
            img = pygame.transform.rotate(img, step * FLYER_TURN_STEP)
            self._turn_cache[key] = img
            while len(self._turn_cache) > FLYER_TURN_CACHE:
                self._turn_cache.popitem(last=False)
        else:
            self._turn_cache.move_to_end(key)
        return img

    def _flattened(self, name: str, height: float) -> pygame.Surface:
        """The sprite squashed flat, wide and low, for a giant car's pancake."""
        key = (name, max(SPRITE_STEP, round(height / SPRITE_STEP) * SPRITE_STEP))
        img = self._flat_cache.get(key)
        if img is None:
            w, h = self._size(name, height)
            img = pygame.transform.scale(self.sprites[name], (round(w * 1.6), max(4, h // 4)))
            self._flat_cache[key] = img
            while len(self._flat_cache) > FLAT_CACHE:
                self._flat_cache.popitem(last=False)
        return img

    def draw(self, surface: pygame.Surface) -> None:
        strips = walk(self.track, self.z, self.x * ROAD_HALF)
        rows = visible_rows(strips)
        self._draw_backdrop(surface, rows)
        self._draw_ground(surface, rows)
        by_index = {s.index: s for s in strips}
        if self.boosts:
            self._draw_boosts(surface, by_index)
        self._draw_sprites(surface, strips, by_index)
        surface.blit(self._haze, (0, HORIZON_Y))
        if self._turbo_k > 0.05 or self.super_t > 0:
            far = (strips[-1].x_far if strips else WIDTH / 2, HORIZON_Y + 8)
            draw_speed_lines(surface, far, self.time, 1.0 if self.super_t > 0 else self._turbo_k)
        for f in self.flying:
            if f.flat > 0:  # flattened under the car, so drawn before it
                img = self._flattened(f.name, f.height)
                surface.blit(img, img.get_rect(midbottom=(round(f.x), HEIGHT - 4)))
        self._draw_car(surface)
        for f in self.flying:
            if f.flat <= 0:
                img = self._turned(f.name, f.height, f.angle)
                surface.blit(img, img.get_rect(center=(round(f.x), round(f.y))))
        self.particles.draw(surface, self._shapes)
        circle = pygame.draw.circle
        for x, y, _vx, _vy, age, colour, size in self.sparkles:
            # They shrink away in their own colour: darkened, they looked like specks of dirt.
            fade = 1.0 - age / SPARKLE_LIFE
            circle(surface, PALETTE[colour], (round(x), round(y)), max(2, int(size * fade)))
        if self.flights:
            self._draw_flights(surface)
        if self.shake > 0:
            amount = SHAKE_PIXELS * self.shake / SHAKE_SECONDS
            dx = round(math.sin(self.time * 70) * amount)
            dy = round(math.cos(self.time * 53) * amount / 2)
            surface.scroll(dx, dy)
        self._draw_meter(surface)

    def _draw_backdrop(self, surface: pygame.Surface, rows: list[Row]) -> None:
        """Only the parts of the backdrop the ground leaves showing.

        That is the sky above the far end of the road, and the water beyond a sea wall. The
        whole backdrop cost the Pi a full-screen copy every frame, most of it then hidden
        under the grass and the road.
        """
        img = self._backdrop
        left = (WIDTH - img.get_width()) // 2 + round(self.backdrop_x)
        top = self._backdrop_top
        if not rows:
            surface.blit(img, (left, top))
            return
        pieces = [pygame.Rect(0, 0, WIDTH, rows[-1][1] + 1)]  # down to the farthest strip
        for sign, mode in ((-1, self.cfg.left), (1, self.cfg.right)):
            if mode == "grass":
                continue  # grass runs off the screen at every distance
            outer = sign * (1 + KERB + WALL)
            # Far to near in bands: each band shows the water beyond the wall's outer edge,
            # from the edge's furthest reach into the screen within the band.
            band_top, reach = rows[-1][1], None
            for n in range(len(rows) - 1, -1, -1):
                s, _y1, y2 = rows[n]
                edges = (s.x_far + outer * s.w_far, s.x_near + outer * s.w_near)
                edge = min(edges) if sign > 0 else max(edges)
                if reach is None or (edge < reach if sign > 0 else edge > reach):
                    reach = edge
                if y2 - band_top >= BACKDROP_BAND or n == 0:
                    if sign > 0:
                        x0, x1 = max(0, math.floor(reach) - 2), WIDTH
                    else:
                        x0, x1 = 0, min(WIDTH, math.ceil(reach) + 3)
                    if x1 > x0:
                        pieces.append(pygame.Rect(x0, band_top, x1 - x0, y2 - band_top + 1))
                    band_top, reach = y2 - 1, None
        for piece in pieces:
            surface.blit(img, piece.topleft, piece.move(-left, -top))

    def _draw_ground(self, surface: pygame.Surface, rows: list[Row]) -> None:
        if not rows:
            return
        c = self.cfg.colours
        far = rows[-1][1] + 1
        for mode, x0, x1 in ((self.cfg.left, 0, WIDTH // 2), (self.cfg.right, WIDTH // 2, WIDTH)):
            if mode == "grass":
                surface.fill(c["grass"], (x0, HORIZON_Y, x1 - x0, far - HORIZON_Y))
        # On the Pi the Python around each polygon call costs as much as the drawing, so the
        # strips of one stripe group (up to STRIPE of them, one shade) share each polygon.
        groups: list[tuple[int, list[Row]]] = []
        for row in rows:
            g = row[0].index // STRIPE
            if groups and groups[-1][0] == g:
                groups[-1][1].append(row)
            else:
                groups.append((g, [row]))
        # Far groups are a row or two tall, and there are a couple of dozen of them. They get
        # the plain shade's polygons once, spanning them all, and then each other group's
        # stripe shade on top, inside its own rows only.
        split = len(groups)
        while split > 0 and groups[split - 1][1][0][2] - groups[split - 1][1][-1][1] <= THIN_ROWS:
            split -= 1
        if len(groups) - split < 2:
            split = len(groups)  # one thin group is drawn like any other
        plans = self._ground_plans
        if split < len(groups):  # far to near, so each strip's overlap row is drawn over
            far_end = [row for _g, group in groups[split:] for row in group]
            self._polygons(surface, plans[False], far_end, far_end[0][2])
            for g, group in groups[split:]:
                if g % 2 == 1:  # the row below its own is the nearer group's: leave it be
                    self._polygons(surface, plans[True], group, group[0][2] - 2)
        for g, group in reversed(groups[:split]):
            self._polygons(surface, plans[g % 2 == 1], group, group[0][2])

    @staticmethod
    def _polygons(surface: pygame.Surface, plan, rows: list[Row], near_y: int) -> None:
        """One polygon per quad of the plan, over consecutive strips from near_y up to the last.

        Their outlines run through each strip's far corners, so they match the strips' own
        quads joined edge to edge.
        """
        s = rows[0][0]
        xn, wn = s.x_near, s.w_near
        polygon = pygame.draw.polygon
        if len(rows) == 1:  # most far groups: four corners, without building lists
            xf, wf, y = s.x_far, s.w_far, rows[0][1]
            for colour, k0, k1 in plan:
                polygon(surface, colour, (
                    (xn + k0 * wn, near_y), (xf + k0 * wf, y), (xf + k1 * wf, y),
                    (xn + k1 * wn, near_y),
                ))  # fmt: skip
            return
        fars = [(r[0].x_far, r[0].w_far, r[1]) for r in rows]
        backs = fars[::-1]
        for colour, k0, k1 in plan:
            points = [(xn + k0 * wn, near_y)]
            points += [(xf + k0 * wf, y) for xf, wf, y in fars]
            points += [(xf + k1 * wf, y) for xf, wf, y in backs]
            points.append((xn + k1 * wn, near_y))
            polygon(surface, colour, points)

    def _ground_plan(self, alt: bool) -> list[tuple[tuple[int, int, int], float, float]]:
        """The quads of one road strip, in drawing order, as (colour, k0, k1) across the road."""
        c = self.cfg.colours
        plan = []
        for sign, mode in ((-1, self.cfg.left), (1, self.cfg.right)):
            if mode == "grass":
                edge = sign * 60.0  # far beyond the screen at every distance drawn
                plan.append((c["grass_alt" if alt else "grass"], edge, sign * (1 + KERB)))
            else:
                outer = sign * (1 + KERB + WALL)
                plan.append((c["wall_alt" if alt else "wall"], sign * (1 + KERB), outer))
            plan.append((c["kerb_alt" if alt else "kerb"], sign * 1.0, sign * (1 + KERB)))
        plan.append((c["road_alt" if alt else "road"], -1.0, 1.0))
        if not alt:
            for k in (-1 / 3, 1 / 3):
                plan.append((c["lane"], k - DASH, k + DASH))
        return plan

    def _draw_boosts(self, surface: pygame.Surface, by_index: dict[int, Strip]) -> None:
        """Each boost strip as a bright plate across its lane with chevrons running forward.

        Plain polygons on the road, a handful of points projected each: nearly free.
        """
        cam_x, cam_z = self.x * ROAD_HALF, self.z
        polygon = pygame.draw.polygon
        run = int(self.time * 10)
        length = BOOST_SEGMENTS * SEGMENT

        def at(u: float, z: float, lane: float) -> tuple[float, float] | None:
            p = sprite_point(by_index, (lane + u) * ROAD_HALF, z, cam_x, cam_z)
            return None if p is None else (p[0], p[1])

        for b in self.boosts:
            plate = [at(-0.3, b.z, b.x), at(0.3, b.z, b.x), at(0.3, b.z + length, b.x),
                     at(-0.3, b.z + length, b.x)]  # fmt: skip
            if all(plate):
                polygon(surface, BOOST_BASE, plate)
            for k in range(3):
                v0 = b.z + 40 + k * length / 3
                points = [
                    at(-0.24, v0, b.x), at(0.0, v0 + 110, b.x), at(0.24, v0, b.x),
                    at(0.24, v0 + 80, b.x), at(0.0, v0 + 190, b.x), at(-0.24, v0 + 80, b.x),
                ]
                if all(points):
                    colour = CHEVRON_COLOURS[(k - run) % len(CHEVRON_COLOURS)]
                    polygon(surface, colour, points)

    def _draw_sprites(
        self,
        surface: pygame.Surface,
        strips: list[Strip],
        by_index: dict[int, Strip] | None = None,
    ) -> None:
        if not strips:
            return
        if by_index is None:
            by_index = {s.index: s for s in strips}
        cam_x = self.x * ROAD_HALF
        last = strips[-1].index
        time = self.time
        # (z, kind, image, x in world units, height in world units, bob phase or None,
        #  lift in world units, grow, the thing itself or None)
        entries: list[tuple] = []
        for rule in self.cfg.scenery:
            # Straight to each rule's own segments, rather than testing every strip against
            # every rule: a few hundred Python checks a frame on the Pi.
            first = max(rule.start, strips[0].index)
            first += (rule.start - first) % rule.every
            x = (-1 if rule.side == "left" else 1) * rule.offset * ROAD_HALF
            for i in range(first, last + 1, rule.every):
                if i in by_index:
                    entries.append((i * SEGMENT + SEGMENT / 2, SPRITE, rule.image, x,
                                    rule.height, None, 0.0, 1.0, None))  # fmt: skip
        # stars, laid nearer than the end of the road, grow in from nothing as they come
        fade_from = self.z + (STAR_AHEAD + 2) * SEGMENT
        for ob in self.obstacles:
            ob.screen = None
            grow = min(1.0, (fade_from - ob.z) / STAR_FADE) if ob.fades else 1.0
            entries.append((ob.z, SPRITE, ob.spec.image, ob.x * ROAD_HALF, ob.spec.height,
                            ob.phase, 0.0, grow, ob))  # fmt: skip
        for r in self.rivals:
            r.screen = None
            x = r.x + 0.04 * math.sin(time * 1.1 + r.phase)
            lift = 0.0
            if r.wobble > 0:  # bumped: it bounces and shimmies
                k = r.wobble / RIVAL_WOBBLE
                x += 0.06 * k * math.sin(r.wobble * 30)
                lift = 160 * k * abs(math.sin(r.wobble * 12))
            grow = ease_out_back(r.age / RIVAL_POP) if r.age < RIVAL_POP else 1.0
            entries.append((r.z, SPRITE, r.name, x * ROAD_HALF, RIVAL_HEIGHT, None, lift,
                            max(0.05, grow), r))  # fmt: skip
        for b in self.boxes:
            b.screen = None
            lift = BOX_LIFT + 50 * math.sin(time * 3 + b.phase)
            entries.append((b.z, SPRITE, "kart_box", b.x * ROAD_HALF, BOX_HEIGHT, None, lift,
                            1.0, b))  # fmt: skip
        for s in self.stars:
            s.screen = None
            grow = min(1.0, (fade_from - s.z) / STAR_FADE)
            entries.append((s.z, STAR, "", s.x * ROAD_HALF, STAR_SIZE, None, s.lift, grow, s))
        if self.arch_z is not None:
            entries.append((self.arch_z, ARCH, "kart_arch", 0.0, ARCH_HEIGHT, None, 0.0, 1.0,
                            None))  # fmt: skip
        entries.sort(key=itemgetter(0), reverse=True)  # far to near, ties kept in order
        # Fifty or more sprites a frame pass through here, most of them far away and tiny, so
        # the loop keeps to arithmetic and hands every blit to pygame in one call.
        blits = []
        rows = HEIGHT - HORIZON_Y
        cam_z = self.z
        scaled, sizes, stars = self._scaled, self._sizes, self._star_art.get
        spin = int(time * 12)
        floor, mid = math.floor, WIDTH / 2
        for z, kind, name, x, height, phase, lift, grow, obj in entries:
            # sprite_point() written out, with the same sums in the same order: a hundred
            # calls a frame of it and project() cost the Pi more than the sums themselves
            i = floor(z / SEGMENT)
            strip = by_index.get(i)
            dist = z - cam_z
            if strip is None or dist < PLAYER_Z:
                continue
            f = z / SEGMENT - i
            shift = strip.shift_near + (strip.shift_far - strip.shift_near) * f
            scale = CAMERA_DEPTH / dist
            sx = mid + scale * (x - cam_x + shift) * WIDTH / 2
            sy = HORIZON_Y + scale * CAMERA_HEIGHT * rows
            h = scale * height * rows * grow
            if kind == STAR:
                if h < 6:
                    continue
                cy = sy - scale * (STAR_Y + lift) * rows
                cy -= 0.08 * h * math.sin(time * 5 + z * 0.01)  # a gentle float
                if sx + h < 0 or sx - h > WIDTH or cy + h < 0:
                    continue
                img = stars(SPINS[(spin + int(z) // 97) % SPIN_FRAMES], 0, h * 1.5)
                half = img.get_width() // 2
                blits.append((img, (round(sx) - half, round(cy) - half)))
                obj.screen = (sx, cy, h)
                continue
            if h < SPRITE_STEP:
                continue
            if phase is not None:
                sy -= (1 + math.sin(time * 4 + phase)) * 0.025 * h  # a gentle bob
            if lift:
                sy -= scale * lift * rows
            src_w, src_h = sizes[name]
            half_w = h * src_w / src_h / 2
            if sx + half_w < 0 or sx - half_w > WIDTH or sy < 0 or sy - h > HEIGHT:
                continue  # cull before scaling: big roadside sprites up close are off screen
            (w, sh), parts = scaled(name, h) if kind == SPRITE else self._arch_step(
                self._arch_rung(h)
            )
            # the top left of get_rect(midbottom=...), without making a Rect
            left, top = round(sx) - w // 2, round(sy) - sh
            blits += [(part, (left + x, top + y)) for part, (x, y) in parts]
            if obj is not None:
                obj.screen = (sx, sy - sh / 2, sh)
        surface.fblits(blits)

    def _shadow_pieces(self, k: float) -> Scaled:
        key = max(3, round(k * 10))
        item = self._shadows.get(key)
        if item is None:
            w, h = self._shadow.get_size()
            img = pygame.transform.smoothscale(self._shadow, (round(w * key / 10),
                                                              round(h * key / 10)))  # fmt: skip
            item = self._shadows[key] = (img.get_size(), pieces(img, 40))
        return item

    def _draw_aura(self, surface: pygame.Surface, cx: int, cy: int) -> None:
        """A Super Star's glow: pulsing rainbow rings behind the car.

        Plain ellipse outlines: a soft alpha glow this big would cost the Pi 2 ms a frame.
        """
        turn = int(self.time * 14)
        for i in range(3):
            k = 1.0 + 0.07 * math.sin(self.time * 11 - i * 1.3)
            rect = pygame.Rect(0, 0, (360 + i * 70) * k, (250 + i * 54) * k)
            rect.center = (cx, cy)
            pygame.draw.ellipse(surface, rainbow(turn + i * 4), rect, 12 - i * 2)

    def _draw_car(self, surface: pygame.Surface) -> None:
        rect = self.car_rect()
        g = 1.0 + (GIANT_SCALE - 1.0) * self._giant_k
        (sw, sh), shadow = self._shadow_pieces(g / (1.0 + self.hop_y / 160.0))
        sl, st = rect.centerx - sw // 2, CAR_BOTTOM - 14 - sh // 2
        if self.super_t > 0:
            self._draw_aura(surface, rect.centerx, rect.centery + 10)
        surface.fblits([(part, (sl + x, st + y)) for part, (x, y) in shadow])
        # The car is drawn by its visible pieces (see _cut): a leaning car's clear corners,
        # and the gaps around a sleigh's runners, cost the Pi as much as the car itself.
        sx, sy = self.car_shape()
        qx, qy = round(sx * 25), round(sy * 25)  # in 4 percent steps, so shapes are reused
        degrees = round(-self.lean * LEAN_DEGREES)
        if (qx, qy) != (25, 25):
            # A squashed car turns in steps of SHAPE_TURN: nobody sees a degree mid-hop, and
            # every lean times every squash did not fit the cache.
            degrees = round(degrees / SHAPE_TURN) * SHAPE_TURN
        key = (degrees, qx, qy)
        drawn = self._car_pieces.get(key)
        if drawn is None:
            if (qx, qy) == (25, 25):
                img = self.car_image(self.lean)
            else:
                w, h = self._car.get_size()
                img = pygame.transform.smoothscale(self._car, (w * qx // 25, h * qy // 25))
                if degrees:
                    img = pygame.transform.rotate(img, degrees)
            drawn = self._car_pieces[key] = (img.get_size(), _cut(img, PIECE_TILE))
            while len(self._car_pieces) > CAR_SHAPES:
                self._car_pieces.popitem(last=False)
        else:
            self._car_pieces.move_to_end(key)
        (w, h), parts = drawn
        left, top = rect.centerx - w // 2, rect.bottom - h  # get_rect(midbottom=...)'s corner
        surface.fblits([(part, (left + x, top + y)) for part, (x, y) in parts])
        if self._turbo_k > 0.05:
            self._draw_flames(surface, rect.centerx, rect.bottom, w, min(1.0, self._turbo_k))
        if self.magnet > 0:
            self._draw_orbit(surface, rect.centerx, rect.bottom - h // 2, w)

    def _draw_flames(self, surface: pygame.Surface, cx: int, bottom: int, w: int, k: float) -> None:
        """Flickering flames from the back of the car, toward the camera, under a turbo."""
        ellipse = pygame.draw.ellipse
        for i, side in enumerate((-0.27, 0.27)):
            flick = k * (0.75 + 0.25 * math.sin(self.time * 43 + i * 2.1))
            x, y = cx + side * w, bottom - 34  # from the exhaust, jetting down at the camera
            for colour, width, length in (((255, 110, 40), 44, 96), ((255, 200, 60), 30, 66),
                                          ((255, 250, 225), 14, 32)):  # fmt: skip
                rect = pygame.Rect(0, 0, width * flick, length * flick)
                rect.midtop = (round(x), y)
                ellipse(surface, colour, rect)

    def _draw_orbit(self, surface: pygame.Surface, cx: int, cy: int, w: int) -> None:
        """The magnet's look: little gold stars circling the car."""
        polygon = pygame.draw.polygon
        for i in range(6):
            a = self.time * 4 + i * math.tau / 6
            x, y = cx + math.cos(a) * w * 0.62, cy + math.sin(a) * 70
            r = 17 + 4 * math.sin(self.time * 9 + i)
            polygon(surface, OUTLINE, star_points(x, y, r + 4, r * 0.45 + 3, a))
            polygon(surface, GOLD, star_points(x, y, r, r * 0.45, a))

    def _draw_flights(self, surface: pygame.Surface) -> None:
        stars = self._star_art.get
        spin = int(self.time * 12)
        blits = []
        for i, f in enumerate(self.flights):
            p = f.age / f.life
            e = ease_in_out(p)
            x = f.x0 + (f.x1 - f.x0) * e
            y = f.y0 + (f.y1 - f.y0) * e - FLIGHT_ARC * math.sin(math.pi * p)
            img = stars(SPINS[(spin + i) % SPIN_FRAMES], 0, f.size * (1.0 - 0.35 * p))
            half = img.get_width() // 2
            blits.append((img, (round(x) - half, round(y) - half)))
        surface.fblits(blits)

    def _draw_meter(self, surface: pygame.Surface) -> None:
        sizes = []
        for i, pop in enumerate(self.meter_pop):
            k = 1.0 + 0.35 * bounce(pop / POP_SECONDS) if pop > 0 else 1.0
            if self.super_t > 0:
                k += 0.12 * math.sin(self.time * 9 + i)
            sizes.append(k)
        angle = 0.0
        if self.super_t > 0:
            angle = self.time * 2.5
        elif self.meter_spin > 0:
            angle = ease_out_cubic(1.0 - self.meter_spin / SPIN_SECONDS) * math.tau * 2
        fills = self.meter_fills()
        if self.super_t > 0 or self.meter_spin > 0 or self.meter_drain > 0:
            live = list(range(METER_STARS))  # every star moves
        else:
            live = [i for i, pop in enumerate(self.meter_pop) if pop > 0]
        # The stars standing still are one colour-keyed blit of a picture drawn once per fill:
        # their polygons and corner sums cost the Pi more than the blit. Only moving ones are
        # drawn afresh.
        still_fills = [None if i in live else f for i, f in enumerate(fills)]
        if len(live) < METER_STARS:
            if self._meter_still is None or self._meter_still[0] != still_fills:
                self._meter_still = self._still_meter(still_fills)
            _fills, still, spot = self._meter_still
            surface.blit(still, spot)
        if live:
            draw_meter(surface, [self._meter_centre(i) for i in live], [fills[i] for i in live],
                       [sizes[i] for i in live], angle, METER_RADIUS)  # fmt: skip

    def _still_meter(self, fills: list[float | None]):
        """The meter's still stars (None marks one left out) on a colour-keyed picture."""
        margin = round(METER_RADIUS * 1.5)
        w = METER_GAP * (METER_STARS - 1) + 2 * margin
        still = pygame.Surface((w, 2 * margin))
        still.fill(METER_KEY)
        left = self._meter_centre(0)[0] - margin
        shown = [i for i, f in enumerate(fills) if f is not None]
        centres = [(self._meter_centre(i)[0] - left, margin) for i in shown]
        draw_meter(still, centres, [fills[i] for i in shown], [1.0] * len(shown), 0.0,
                   METER_RADIUS)  # fmt: skip
        if pygame.display.get_surface() is not None:
            still = still.convert()
        still.set_colorkey(METER_KEY, pygame.RLEACCEL)
        return fills, still, (left, METER_Y - margin)
