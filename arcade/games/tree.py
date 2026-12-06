"""Trim the Tree: a cosy living room, a bare tree, and a button hangs the next ornament on it.

Each press flies an ornament in from the pressed side and hangs it on a free spot with a
squash and a chime. When every spot is full the golden star flies to the top, the fairy lights
chase, presents pop up under the tree, then everything floats gently away and the tree is bare
again. A shake jingles every ornament and sends snow past the window, tilt sways the ornaments
and aims the glowing preview, a direction swaps the ornament that comes next. A camera, when
there is one, shows the child in a small window and waving cheers the lights up. The room, the
tree and the window frame are baked into one picture, so a frame is one big opaque blit.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass

import pygame

from arcade.art import Art
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import CameraScene
from arcade.fx import bounce, ease_in_out, ease_out_back, ease_out_cubic, glow, soft_shadow, squash
from arcade.input import Action, Kind
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import SpriteCache

TREE_POS = (420, 44)  # where the 440 x 660 tree picture sits on the room picture
TREE_CENTRE = TREE_POS[0] + 220
STAR_SIZE = 104
STAR_REST = (TREE_CENTRE, TREE_POS[1] + 42)  # centre of the star once it sits on the top

# Hanging spots inside the green, as (x, y, size) on the tree picture. Rows run top to bottom
# and the ornaments get bigger towards the wide, low tiers.
_ROWS = (
    (105, 44, (220,)),
    (160, 48, (170, 270)),
    (218, 54, (120, 220, 320)),
    (268, 56, (110, 220, 330)),
    (328, 60, (95, 175, 265, 345)),
    (388, 62, (80, 160, 280, 360)),
    (447, 68, (65, 150, 290, 375)),
    (498, 72, (100, 220, 340)),
)
SPOTS = tuple((x, y, size) for y, size, xs in _ROWS for x in xs)
SPOT_COUNT = len(SPOTS)  # 24

# The ornaments, in the order the preview and the buttons walk through them.
STYLES: tuple[tuple[str, tuple[int, int, int] | None], ...] = (
    ("ornament_bauble", (255, 70, 80)),
    ("ornament_cane", None),
    ("ornament_bauble", (80, 150, 255)),
    ("ornament_gingerbread", None),
    ("ornament_bauble", (255, 205, 60)),
    ("ornament_bell", None),
    ("ornament_bauble", (190, 110, 255)),
    ("ornament_bauble", (70, 215, 190)),
)
ORNAMENT_STYLES = len(STYLES)  # the buttons and the preview walk through these
PRESENT_TINTS = (
    (255, 90, 90), (90, 160, 255), (255, 210, 80), (110, 220, 120), (230, 120, 255), (255, 150, 60),
)  # fmt: skip
STYLES += tuple(("ornament_present", tint) for tint in PRESENT_TINTS)  # the presents under the tree
GLOW_COLOURS = ((255, 90, 90), (255, 255, 255), (110, 170, 255), (240, 190, 120),
                (255, 215, 80), (255, 215, 80), (200, 130, 255), (90, 230, 200))  # fmt: skip

SPARKLE_COLOURS = (1, 2, 2, 3)  # RAINBOW oranges and yellows
FLIGHT_SECONDS = 0.75
LAND_SECONDS = 0.6  # the squash and bounce after landing
SWING_K, SWING_C = 70.0, 2.4  # spring and damping of an ornament's swing, in degrees
SWAY_DEGREES = 9.0  # how far full tilt leans the ornaments
JINGLE_DEGREES = 260.0  # swing speed a full-strength shake gives
PREVIEW_Y = 66
PREVIEW_PX = 60
PREVIEW_REACH = 300  # how far left and right the preview moves on full tilt
AIM_REACH = 230  # how far from the tree's middle the aim can pick a spot

# the celebration
STAR_WAIT = 0.9  # after the last ornament is hung, before the star comes
STAR_FLY = 1.2
CHASE_SECONDS = 5.0
PRESS_START = 0.5  # presents start this long after the star lands
PRESENT_GAP = 0.45
PRESENT_POP = 0.5
PRESENTS = ((520, 662), (452, 684), (768, 662), (836, 684), (396, 666), (888, 668))
PRESENT_PX = 76
LEAVE_SECONDS = 2.2
LEAVE_STAGGER = 0.07

# fairy lights: (garland y, left x, right x, count) on the tree picture
GARLANDS = ((172, 120, 320, 5), (270, 92, 348, 6), (380, 64, 376, 8), (490, 34, 406, 9))
LIGHT_COLOURS = ((255, 90, 90), (255, 220, 90), (110, 170, 255), (255, 140, 230), (150, 255, 160))
LIGHT_RADII = (10, 14, 20)  # glow radius at three brightness steps
CHASE_SPEED = 16.0  # lights per second

# camera
MOVE_FULL = 0.12  # share of the picture moving that counts as full energy
ENERGY_FALL = 0.9  # energy lost per second once the waving stops

# snow
SNOW_CAP = 24
SNOW_SECONDS = 3.2
SNOW_RATE = 34.0

PARTICLE_CAP = 36
SPRITE_CACHE = 800  # a whole round (8 ornament styles at rest, plus squash, flight, presents) fits
SIZE_STEP = 8  # coarse, so squash, flight and the leave shrink share a small ladder of sizes
ANGLE_STEP = 5
MAX_SWING = 15  # degrees; the cached angles run -15..15 in steps of ANGLE_STEP

CAM_SIZE = (256, 144)
CAM_POS = (WIDTH - CAM_SIZE[0] - 16, 16)
CAM_RADIUS = 24


@dataclass(slots=True)
class Ornament:
    style: int
    spot: int
    side: int  # -1 flies in from the left, 1 from the right
    size: float
    phase: float
    age: float = 0.0  # seconds since it was thrown
    land: float = 0.0  # 1 at the landing, 0 when the bounce is over
    landed: bool = False
    angle: float = 0.0
    spin: float = 0.0
    leave: float = -1.0  # negative: staying; otherwise seconds since it began to float off
    leave_delay: float = 0.0


@dataclass(slots=True)
class Flake:
    x: float
    y: float
    vx: float
    vy: float
    size: int


def spot_xy(spot: int) -> tuple[float, float]:
    x, y, _ = SPOTS[spot]
    return TREE_POS[0] + x, TREE_POS[1] + y


def light_positions() -> list[tuple[float, float]]:
    """Fairy light spots along four sagging garlands, one tier after the other."""
    out = []
    for row, (y, x0, x1, n) in enumerate(GARLANDS):
        xs = [x0 + (x1 - x0) * i / (n - 1) for i in range(n)]
        if row % 2:
            xs.reverse()  # the string zigzags down the tree, so the chase runs on along it
        for x in xs:
            u = (x - x0) / (x1 - x0)
            out.append((TREE_POS[0] + x, TREE_POS[1] + y - 28 + 18 * math.sin(math.pi * u)))
    return out


LIGHTS = tuple(light_positions())


class OrnamentSprites:
    """Ornament pictures by (style, width, height, swing), bounded and least-recent first out.

    Scaling and rotating happen once per rounded size and angle, never per frame.
    """

    def __init__(self, art: Art, limit: int = SPRITE_CACHE) -> None:
        self._art = art
        self._limit = limit
        self._items: OrderedDict[tuple[int, int, int, int], pygame.Surface] = OrderedDict()

    def __len__(self) -> int:
        return len(self._items)

    def get(self, style: int, w: float, h: float, angle: float) -> pygame.Surface:
        qw = max(SIZE_STEP, round(w / SIZE_STEP) * SIZE_STEP)
        qh = max(SIZE_STEP, round(h / SIZE_STEP) * SIZE_STEP)
        qa = round(max(-MAX_SWING, min(MAX_SWING, angle)) / ANGLE_STEP)
        key = (style, qw, qh, qa)
        img = self._items.get(key)
        if img is not None:
            self._items.move_to_end(key)
            return img
        name, tint = STYLES[style]
        base = self._art.tinted(name, tint) if tint is not None else self._art.get(name)
        img = pygame.transform.smoothscale(base, (qw, qh))
        if qa:
            img = pygame.transform.rotate(img, qa * ANGLE_STEP)
        if pygame.display.get_surface() is not None:
            img = img.convert_alpha()
        self._items[key] = img
        while len(self._items) > self._limit:
            self._items.popitem(last=False)
        return img


def _bezier(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], t: float):
    u = 1.0 - t
    return (
        u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
        u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
    )


class TreeScene(CameraScene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.steer_x = 0.0
        self.aim = 0.0  # smoothed steer: where the preview floats and where ornaments land
        self.next_style = 0
        self.preview_bounce = 0.0
        self.ornaments: list[Ornament] = []
        self.presents: list[float] = []  # age of each present on the floor
        self.particles = Particles(PARTICLE_CAP)
        self.flakes: list[Flake] = []
        self.snow_left = 0.0
        self.energy = 0.0  # camera movement, 0 calm to 1 busy
        self.rise_wait = 0.0
        self.phase = "decorate"  # decorate, star, chase, leave
        self.phase_age = 0.0
        self.star_age = 0.0
        self.star_leave = -1.0
        self.chase_age = 0.0
        self.sprites = OrnamentSprites(ctx.art)
        self.fx_sprites = SpriteCache()
        self.light_phases = [ctx.rng.uniform(0, math.tau) for _ in LIGHTS]
        self._room: pygame.Surface | None = None
        self._frame: pygame.Surface | None = None
        self._cam: pygame.Surface | None = None
        self._flake_img: list[pygame.Surface] = []
        self._star_sizes: dict[int, pygame.Surface] = {}

    def settle(self) -> None:
        self.steer_x = 0.0

    def object_count(self) -> int:
        star = 1 if self._star_state() is not None else 0
        return (
            len(self.ornaments) + len(self.presents) + star + len(self.particles) + len(self.flakes)
        )

    # -- the baked room ----------------------------------------------------------------

    def _bake(self) -> None:
        """The room with the tree in it, and the rounded frame for the camera window."""
        art = self.ctx.art
        room = art.get("tree_background").copy()
        shadow = soft_shadow(300, 60)
        room.blit(shadow, shadow.get_rect(center=(TREE_CENTRE, TREE_POS[1] + 654)))
        room.blit(art.get("tree"), TREE_POS)
        w, h = CAM_SIZE
        frame = pygame.Surface((w, h), pygame.SRCALPHA)
        frame.blit(room, (0, 0), pygame.Rect(CAM_POS, CAM_SIZE))  # the room shows in the corners
        pygame.draw.rect(frame, (0, 0, 0, 0), frame.get_rect(), border_radius=CAM_RADIUS)
        pygame.draw.rect(frame, (255, 226, 150), frame.get_rect(), 7, border_radius=CAM_RADIUS)
        pygame.draw.rect(frame, (200, 40, 50), frame.get_rect().inflate(-7, -7), 5,
                         border_radius=CAM_RADIUS - 4)  # fmt: skip
        if pygame.display.get_surface() is not None:
            room = room.convert()
            frame = frame.convert_alpha()
        self._room, self._frame = room, frame
        self._flake_img = []
        for r in (3, 4, 6):
            img = pygame.Surface((r * 2 + 2, r * 2 + 2), pygame.SRCALPHA)
            pygame.draw.circle(img, (255, 255, 255, 120), (r + 1, r + 1), r + 1)
            pygame.draw.circle(img, (255, 255, 255, 255), (r + 1, r + 1), r)
            self._flake_img.append(img.convert_alpha() if pygame.display.get_surface() else img)

    # -- ornaments ---------------------------------------------------------------------

    def _free_spot(self, aim_x: float) -> int | None:
        taken = {o.spot for o in self.ornaments}
        free = [i for i in range(SPOT_COUNT) if i not in taken]
        if not free:
            return None
        rng = self.ctx.rng
        return min(free, key=lambda i: abs(spot_xy(i)[0] - aim_x) + rng.uniform(0, 90))

    def _sparkles(self, x: float, y: float, count: int, speed: float = 220.0) -> None:
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.25, 0.25)
            v = speed * rng.uniform(0.6, 1.1)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v, 0.8, "star",
                         rng.choice(SPARKLE_COLOURS), rng.uniform(22, 36), drag=2.4)
            )  # fmt: skip

    def _hang(self, button: int) -> None:
        side = -1 if button % 2 == 0 else 1
        style = (self.next_style + 2 * button) % ORNAMENT_STYLES  # even steps: no parity trap
        spot = None
        if self.phase == "decorate":
            spot = self._free_spot(TREE_CENTRE + self.aim * AIM_REACH)
        if spot is None:  # the tree is full or celebrating: still answer with a burst
            x = WIDTH / 2 + side * 330
            self._sparkles(x, 300, 10, 330.0)
            self.ctx.sound.play("chime")
            return
        _, _, size = SPOTS[spot]
        self.ornaments.append(
            Ornament(style, spot, side, size, self.ctx.rng.uniform(0, math.tau))
        )
        self._advance()
        self.ctx.sound.play("swish")

    def _advance(self, step: int = 1) -> None:
        self.next_style = (self.next_style + step) % ORNAMENT_STYLES
        self.preview_bounce = 1.0

    def _flight(self, o: Ornament) -> tuple[float, float, float]:
        """Where a thrown ornament is: centre x, y and its scale, on an arc to its spot."""
        end = spot_xy(o.spot)
        start = (WIDTH / 2 + o.side * 760, 430.0)
        ctrl = ((start[0] + end[0]) / 2, min(start[1], end[1]) - 240)
        t = ease_in_out(min(1.0, o.age / FLIGHT_SECONDS))
        x, y = _bezier(start, ctrl, end, t)
        return x, y, 0.35 + 0.65 * ease_out_back(min(1.0, o.age / (FLIGHT_SECONDS * 0.6)))

    def _land(self, o: Ornament) -> None:
        o.landed = True
        o.land = 1.0
        o.spin = self.ctx.rng.choice((-1, 1)) * 150.0
        x, y = spot_xy(o.spot)
        self._sparkles(x, y, 6, 200.0)
        self.ctx.sound.play(self.ctx.rng.choice(("twinkle", "chime")))

    def ornament_centre(self, o: Ornament) -> tuple[float, float, float, float]:
        """Centre x, y and drawn width, height of an ornament, hanging from its hook."""
        if not o.landed:
            x, y, k = self._flight(o)
            return x, y, o.size * k, o.size * k
        sx, sy = squash(bounce(o.land) if o.land > 0 else 0.0, 0.3)
        w, h = o.size * sx, o.size * sy
        px, py = spot_xy(o.spot)
        a = math.radians(o.angle)
        hook_y = py - o.size / 2
        cx = px + math.sin(a) * h / 2
        cy = hook_y + math.cos(a) * h / 2
        if o.leave >= 0:
            t = max(0.0, o.leave) / LEAVE_SECONDS
            k = 1.0 - ease_in_out(t)
            cx += math.sin(o.leave * 2.2 + o.phase) * 28 * t
            cy -= 220 * ease_in_out(t)
            w, h = w * k, h * k
        return cx, cy, w, h

    # -- input -------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._hang(action.button)
        elif action.kind is Kind.MOVE:
            self._advance(1 if action.dx + action.dy >= 0 else -1)
            self._sparkles(WIDTH / 2 + self.aim * PREVIEW_REACH, PREVIEW_Y, 5, 150.0)
            self.ctx.sound.play("boing")
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
        elif action.kind is Kind.SHAKE:
            self._shake(action.strength)

    def _shake(self, strength: float) -> None:
        """Every ornament jingles on its hook and snow drifts past."""
        rng = self.ctx.rng
        power = 0.5 + 0.5 * max(0.0, min(1.0, strength))
        for o in self.ornaments:
            if o.landed:
                o.spin += rng.choice((-1, 1)) * JINGLE_DEGREES * power * rng.uniform(0.7, 1.1)
                o.land = max(o.land, 0.7)
        self.snow_left = SNOW_SECONDS
        self.ctx.sound.play("jingle")
        x, y = TREE_CENTRE, TREE_POS[1] + 300
        self._sparkles(x, y, 8, 280.0)

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Keep the live picture for the window and measure how busy the child is."""
        self._cam = pygame.transform.scale(frame.image, CAM_SIZE)
        level = min(1.0, len(cells) / (GRID_W * GRID_H * MOVE_FULL))
        self.energy = max(self.energy, level)

    # -- time --------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        dt = min(dt, 0.05)
        super().update(dt)  # the clock and the newest camera picture
        self.energy = max(0.0, self.energy - ENERGY_FALL * dt)
        self.aim += (self.steer_x - self.aim) * min(1.0, 6.0 * dt)
        self.preview_bounce = max(0.0, self.preview_bounce - dt / 0.5)
        self._update_ornaments(dt)
        self._update_phase(dt)
        self._update_rising(dt)
        self._update_snow(dt)
        self.particles.update(dt)

    def _update_ornaments(self, dt: float) -> None:
        target_base = self.aim * SWAY_DEGREES
        for o in self.ornaments:
            o.age += dt
            if not o.landed:
                if o.age >= FLIGHT_SECONDS:
                    self._land(o)
                continue
            o.land = max(0.0, o.land - dt / LAND_SECONDS)
            target = target_base + math.sin(self.time * 1.3 + o.phase) * 1.5
            o.spin += (-SWING_K * (o.angle - target) - SWING_C * o.spin) * dt
            o.angle += o.spin * dt
            if o.leave >= 0:
                o.leave_delay -= dt
                if o.leave_delay <= 0:
                    o.leave += dt
        self.ornaments = [o for o in self.ornaments if o.leave < LEAVE_SECONDS]

    def _update_phase(self, dt: float) -> None:
        self.phase_age += dt
        if self.phase == "decorate":
            full = len(self.ornaments) >= SPOT_COUNT and all(o.landed for o in self.ornaments)
            if full and self.phase_age > STAR_WAIT:
                self._to("star")
        elif self.phase == "star":
            self.star_age += dt
            if self.star_age >= STAR_FLY:
                self._to("chase")
                self.ctx.sound.play("cheer")
                self._sparkles(*STAR_REST, 16, 420.0)
        elif self.phase == "chase":
            self.chase_age += dt
            due = int((self.chase_age - PRESS_START) / PRESENT_GAP) + 1
            while len(self.presents) < min(len(PRESENTS), max(0, due)):
                self.presents.append(0.0)
                x, y = PRESENTS[len(self.presents) - 1]
                self._sparkles(x, y - 30, 6, 200.0)
                self.ctx.sound.play("boing")
            if self.chase_age >= CHASE_SECONDS:
                self._to("leave")
                for i, o in enumerate(self.ornaments):
                    o.leave = 0.0
                    o.leave_delay = i * LEAVE_STAGGER
                self.star_leave = 0.0
                self.ctx.sound.play("whoosh")
        elif self.phase == "leave":
            self.star_leave += dt
            if self.star_leave >= LEAVE_SECONDS and not self.ornaments:
                self._to("decorate")
        self.presents = [a + dt for a in self.presents]

    def _to(self, phase: str) -> None:
        self.phase = phase
        self.phase_age = 0.0
        if phase == "star":
            self.star_age = 0.0
        elif phase == "chase":
            self.chase_age = 0.0
        elif phase == "decorate":
            self.presents = []
            self.star_leave = -1.0
            self.ornaments = []

    def _update_rising(self, dt: float) -> None:
        """Waving makes sparkles rise from the tree."""
        if self.energy < 0.2:
            return
        self.rise_wait -= dt * (0.5 + self.energy * 2.5)
        if self.rise_wait > 0:
            return
        self.rise_wait = 0.12
        rng = self.ctx.rng
        x = TREE_CENTRE + rng.uniform(-120, 120)
        y = TREE_POS[1] + rng.uniform(180, 480)
        self.particles.add(
            Particle(x, y, rng.uniform(-20, 20), rng.uniform(-170, -100), 1.1, "star",
                     rng.choice(SPARKLE_COLOURS), rng.uniform(20, 30), drag=0.3)
        )  # fmt: skip

    def _update_snow(self, dt: float) -> None:
        rng = self.ctx.rng
        if self.snow_left > 0:
            self.snow_left -= dt
            for _ in range(round(SNOW_RATE * dt + rng.random() - 0.5)):
                if len(self.flakes) < SNOW_CAP:
                    self.flakes.append(
                        Flake(rng.uniform(-20, WIDTH), -10, rng.uniform(-30, 20),
                              rng.uniform(110, 220), rng.randrange(3))
                    )  # fmt: skip
        for f in self.flakes:
            f.x += (f.vx + math.sin(self.time * 2 + f.y * 0.02) * 18) * dt
            f.y += f.vy * dt
        self.flakes = [f for f in self.flakes if f.y < HEIGHT + 10]

    # -- drawing -----------------------------------------------------------------------

    def _light_level(self, i: int) -> float:
        """Brightness of fairy light i, 0 to 1: a twinkle that speeds up when the child waves."""
        speed = 2.0 * (1.0 + 2.5 * self.energy)
        level = 0.55 + 0.35 * math.sin(self.time * speed + self.light_phases[i])
        level += 0.3 * self.energy
        if self.phase == "chase":
            d = abs((i - self.chase_age * CHASE_SPEED) % len(LIGHTS))
            d = min(d, len(LIGHTS) - d)
            level = max(level * 0.6, 1.0 - d / 5.0)
        return max(0.0, min(1.0, level))

    def _draw_lights(self, surface: pygame.Surface) -> None:
        for i, (x, y) in enumerate(LIGHTS):
            level = self._light_level(i)
            colour = LIGHT_COLOURS[i % len(LIGHT_COLOURS)]
            r = LIGHT_RADII[min(2, int(level * 3))]
            halo = glow(colour, r)
            surface.blit(halo, halo.get_rect(center=(int(x), int(y))))
            core = tuple(int(c + (255 - c) * level) for c in colour)
            pygame.draw.circle(surface, core, (int(x), int(y)), 3 if level < 0.7 else 4)

    def _draw_ornaments(self, surface: pygame.Surface) -> None:
        for o in self.ornaments:
            cx, cy, w, h = self.ornament_centre(o)
            if w < 4 or h < 4:
                continue
            if o.landed and o.land > 0.5:  # a brief flash on the landing
                halo = glow(GLOW_COLOURS[o.style], max(48, round(o.size * 0.9 / 8) * 8))
                surface.blit(halo, halo.get_rect(center=(int(cx), int(cy))))
            # unrotated while squashing or leaving, so only resting ornaments use angles
            swing = -o.angle if o.landed and o.land <= 0 and o.leave < 0 else 0.0
            img = self.sprites.get(o.style, w, h, swing)
            surface.blit(img, img.get_rect(center=(int(cx), int(cy))))

    def _star_state(self) -> tuple[float, float, float] | None:
        """Centre x, y and size of the golden star, or None when it is not out."""
        if self.phase == "star":
            t = self.star_age / STAR_FLY
            k = ease_out_back(t)
            y = -90 + (STAR_REST[1] + 90) * k
            return STAR_REST[0], y, STAR_SIZE * (0.5 + 0.5 * ease_out_cubic(t))
        if self.phase == "chase":
            pulse = 1.0 + 0.06 * math.sin(self.chase_age * 7)
            return STAR_REST[0], STAR_REST[1], STAR_SIZE * pulse
        if self.phase == "leave" and 0 <= self.star_leave < LEAVE_SECONDS:
            t = ease_in_out(self.star_leave / LEAVE_SECONDS)
            return STAR_REST[0], STAR_REST[1] - 240 * t, STAR_SIZE * (1 - t)
        return None

    def _draw_star(self, surface: pygame.Surface) -> None:
        state = self._star_state()
        if state is None or state[2] < 6:
            return
        x, y, size = state
        halo = glow((255, 225, 120), 112)
        surface.blit(halo, halo.get_rect(center=(int(x), int(y))))
        s = max(SIZE_STEP, round(size / 8) * 8)
        img = self.ctx.art.get("tree_star")
        if s not in self._star_sizes:
            self._star_sizes[s] = pygame.transform.smoothscale(img, (s, s))
        star = self._star_sizes[s]
        surface.blit(star, star.get_rect(center=(int(x), int(y))))

    def _draw_presents(self, surface: pygame.Surface) -> None:
        for i, age in enumerate(self.presents):
            x, y = PRESENTS[i]
            k = ease_out_back(age / PRESENT_POP)
            if self.phase == "leave":
                k *= max(0.0, 1.0 - 1.6 * self.star_leave / LEAVE_SECONDS)
            sx, sy = squash(bounce(1.0 - min(1.0, age / 0.7)) if age < 0.7 else 0.0, 0.25)
            w, h = PRESENT_PX * k * sx, PRESENT_PX * k * sy
            if w < 4 or h < 4:
                continue
            img = self.sprites.get(ORNAMENT_STYLES + i, w, h, 0.0)
            surface.blit(img, img.get_rect(midbottom=(x, y + 20)))

    def _draw_preview(self, surface: pygame.Surface) -> None:
        x = WIDTH / 2 + self.aim * PREVIEW_REACH
        y = PREVIEW_Y + math.sin(self.time * 2.4) * 5
        halo = glow(GLOW_COLOURS[self.next_style], 80)
        surface.blit(halo, halo.get_rect(center=(int(x), int(y))))
        sx, sy = squash(bounce(self.preview_bounce) if self.preview_bounce > 0 else 0.0, 0.3)
        img = self.sprites.get(self.next_style, PREVIEW_PX * sx, PREVIEW_PX * sy, 0.0)
        surface.blit(img, img.get_rect(center=(int(x), int(y))))

    def draw(self, surface: pygame.Surface) -> None:
        if self._room is None:
            self._bake()
        surface.blit(self._room, (0, 0))
        if self.video is not None and self._cam is not None:
            surface.blit(self._cam, CAM_POS)
            surface.blit(self._frame, CAM_POS)
        self._draw_lights(surface)
        self._draw_ornaments(surface)
        self._draw_star(surface)
        self._draw_presents(surface)
        if self.phase == "decorate":
            self._draw_preview(surface)
        self.particles.draw(surface, self.fx_sprites)
        for f in self.flakes:
            img = self._flake_img[f.size]
            surface.blit(img, img.get_rect(center=(int(f.x), int(f.y))))
