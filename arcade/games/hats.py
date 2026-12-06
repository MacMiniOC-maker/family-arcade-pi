"""Silly Hats: everyone in front of the TV wears a hat that follows their head.

The live camera picture is the background and every face found (up to four) wears its own
hat, sized to the face and tilted with the head. A press changes every hat, some buttons go
straight to a set (one always gives the Christmas hats), a shake sends the hats flying and
drops fresh ones on, tilt makes them wobble and lean, and a direction swaps hats between
heads. When nobody is seen (or there is no camera, or face finding cannot run) three animal
friends bob along the bottom wearing the hats instead, and every input works on them.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass

import pygame

from arcade.art import Art
from arcade.camera import Frame
from arcade.camscene import CameraScene
from arcade.faces import Face, FaceTracker
from arcade.fx import Shake, ease_in_out, ease_out_back
from arcade.input import Action, Kind
from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.sprites import SpriteCache

HATS = (
    "hat_santa", "hat_antlers", "hat_elf", "hat_crown", "hat_bunny", "hat_party",
    "hat_wizard", "hat_pirate", "hat_dino", "hat_cat", "hat_flowers", "hat_chef",
)  # fmt: skip
CHRISTMAS = (0, 1, 2)  # santa, antlers, elf
EARS = (4, 9, 8)  # bunny, cat, dino
FANCY = (3, 6, 7, 11, 10, 5)  # crown, wizard, pirate, chef, flowers, party
GROUPS = {1: CHRISTMAS, 2: EARS, 3: FANCY}  # button -> hats it steps through; others: next hat
# How far below the usual spot each hat's bottom edge sits, in face widths. Headbands end
# low at the sides of the head and a fur rim covers the forehead; a crown perches on top.
HAT_SINK = (0.1, 0.38, 0.12, 0.0, 0.38, 0.0, 0.05, 0.05, 0.25, 0.38, 0.22, 0.0)

MAX_FACES = 4
HAT_SCALE = 1.5  # hat width for each pixel of face width
ANCHOR_UP = 0.62  # the hat's bottom edge sits this many face widths above the face centre
MATCH_DISTANCE = 1.0  # a detection this many face widths from a track is that same face
FOLLOW = 0.3  # share of the way to the newest detection a hat moves in one 60 fps frame
COAST_SECONDS = 0.8  # a face unseen this long has gone; its hat floats away
NO_FACE_SECONDS = 1.0  # nobody seen this long: the animal friends come out
MAX_TILT = 40.0  # degrees of head tilt a hat follows

POP_SECONDS = 0.4
POP_FROM = 0.3  # a changed hat springs up from this share of its size
POP_STEPS = 10  # the pop grows in tenths, so a few pictures serve every pop
DROP_SECONDS = 0.7
DROP_HEIGHT = 380.0  # px above the head a dropped hat starts
HOP_SECONDS = 0.5
HOP_ARC = 140.0  # px a swapped hat rises on its way to the next head

LEAN_MAX = 22.0  # degrees at full tilt
LEAN_SPRING, LEAN_DAMP = 60.0, 7.0  # a springy lean that overshoots and settles: the wobble
WOBBLE_DEGREES = 7.0  # extra quick wobble at full tilt
TILT_SOUND_ON, TILT_SOUND_OFF = 0.5, 0.3

FLY_SPIN_STEP = 30.0  # spinning hats turn in steps, so a dozen pictures serve a whole turn
FLY_GRAVITY = 260.0
FLY_SECONDS = 3.0
FLYING_CAP = 16
PARTICLE_CAP = 240
NEW_FACE_SOUND_GAP = 0.6  # a crowd arriving at once gives one boing, not four

SIZE_STEP = 8  # hat widths round to this many pixels
ANGLE_STEP = 4.0  # and angles to this many degrees
HAT_CACHE = 120
BUILDS_PER_FRAME = 1  # new hat pictures made in one frame; past that a near one is reused
STEADY = 0.75  # a drawn size or angle changes only once it is this many steps away

# Animal friends: (art, x on screen, hat anchor y and face width in the 360 px picture).
# The anchor is a little below the top of each head, where a hat would sit on the hair.
FRIEND_SIZE = 300
FRIENDS = (
    ("face_bear", 230, 122, 196),
    ("face_elephant", 640, 176, 170),
    ("face_duck", 1050, 52, 196),
)
FRIEND_BOTTOM = HEIGHT - 26  # the friends' bottom edges, at rest: on the stage boards
FRIEND_BOB = 9.0  # px
FRIEND_SLIDE = 420.0  # px below the screen a hidden friend waits
FRIEND_SHOW_SECONDS = 0.5

SPARKLE_COLOURS = (1, 2, 3, 0, 9)


def drop_ease(t: float) -> float:
    """0 to 1 like a ball landing: falls, bounces twice, settles."""
    t = max(0.0, min(1.0, t))
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


def up_vector(angle: float) -> tuple[float, float]:
    """The head's up direction on screen for a tilt in degrees (clockwise is positive)."""
    a = math.radians(angle)
    return math.sin(a), -math.cos(a)


def face_anchor(face: Face) -> tuple[float, float, float]:
    """(x, y, tilt in degrees) of the spot on top of the head where a hat sits."""
    angle = 0.0
    if face.eyes is not None:
        (lx, ly), (rx, ry) = face.eyes
        angle = max(-MAX_TILT, min(MAX_TILT, math.degrees(math.atan2(ry - ly, rx - lx))))
    cx, cy = face.centre
    ux, uy = up_vector(angle)
    return cx + ux * face.w * ANCHOR_UP, cy + uy * face.w * ANCHOR_UP, angle


@dataclass(slots=True)
class Head:
    """A head wearing a hat: a tracked face or an animal friend."""

    x: float  # where the hat meets the hair
    y: float
    width: float  # face width; the hat is HAT_SCALE times it
    angle: float  # head tilt in degrees, clockwise
    hat: int  # index into HATS
    phase: float = 0.0
    arrive: float = 0.0  # seconds since the hat arrived
    how: str = "drop"  # "drop" falls on, "pop" springs up from small, "hop" flies from elsewhere
    hop_x: float = 0.0  # where a hopping hat set off from
    hop_y: float = 0.0
    tx: float = 0.0  # the newest detection, which a tracked hat eases towards
    ty: float = 0.0
    tw: float = 0.0
    ta: float = 0.0
    unseen: float = 0.0  # seconds since a detection matched this face
    shown_w: float = 0.0  # the size and angle the hat was last drawn at (see _steady)
    shown_a: float = 0.0


@dataclass(slots=True)
class FlyingHat:
    """A hat that left its head: spinning away after a shake, or floating off."""

    x: float  # centre
    y: float
    vx: float
    vy: float
    angle: float
    spin: float  # degrees a second
    width: float
    hat: int
    age: float = 0.0


class HatPictures:
    """Scaled and turned hat pictures by (hat, width, angle), least recently used out first.

    Turning and scaling a hat costs milliseconds on the Pi, so each rounded size and angle is
    made once. Only BUILDS_PER_FRAME are made in one frame; past that the nearest picture of
    the same hat is lent for a frame, so a crowd changing hats at once never stalls a frame.
    Each picture is cropped to what it shows, so its blit is as small as it can be.
    """

    def __init__(self, art: Art, limit: int = HAT_CACHE) -> None:
        self._art = art
        self._limit = limit
        self._items: OrderedDict[tuple[int, int, int], tuple[pygame.Surface, int, int]] = (
            OrderedDict()
        )
        self.builds_left = BUILDS_PER_FRAME

    def __len__(self) -> int:
        return len(self._items)

    def new_frame(self) -> None:
        self.builds_left = BUILDS_PER_FRAME

    def get(self, hat: int, width: float, angle: float) -> tuple[pygame.Surface, int, int]:
        """(picture, dx, dy): blit it at centre + (dx, dy) to centre the hat on centre."""
        qw = max(SIZE_STEP * 2, round(width / SIZE_STEP) * SIZE_STEP)
        qa = round(angle / ANGLE_STEP)
        key = (hat, qw, qa)
        item = self._items.get(key)
        if item is not None:
            self._items.move_to_end(key)
            return item
        if self.builds_left <= 0:
            near = [k for k in self._items if k[0] == hat]
            if near:
                return self._items[min(near, key=lambda k: abs(k[1] - qw) + 8 * abs(k[2] - qa))]
        self.builds_left -= 1
        img = pygame.transform.smoothscale(self._art.get(HATS[hat]), (qw, qw))
        if qa:
            img = pygame.transform.rotozoom(img, -qa * ANGLE_STEP, 1.0)
        rect = img.get_bounding_rect()
        if rect.w == 0 or rect.h == 0:
            rect = img.get_rect()
        dx, dy = rect.x - img.get_width() // 2, rect.y - img.get_height() // 2
        img = img.subsurface(rect).copy()
        if pygame.display.get_surface() is not None:
            img = img.convert_alpha()
        item = (img, dx, dy)
        self._items[key] = item
        while len(self._items) > self._limit:
            self._items.popitem(last=False)
        return item


class HatsScene(CameraScene):
    BACKDROP = "hats_background"

    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        rng = ctx.rng
        self.tracker: FaceTracker | None = None  # made when the first camera picture comes
        self.seq = 0  # the last detection taken in
        self.tracks: list[Head] = []
        self.unseen = NO_FACE_SECONDS  # seconds since any face was tracked
        self.friends = [
            Head(x, 0.0, w * FRIEND_SIZE / 360, 0.0, hat, phase=rng.uniform(0, math.tau),
                 arrive=-0.15 * i)
            for i, ((_, x, _, w), hat) in enumerate(zip(FRIENDS, CHRISTMAS, strict=True))
        ]  # fmt: skip
        self.friend_show = 0.0  # 0 hidden below the screen, 1 in place
        self.flying: list[FlyingHat] = []
        self.particles = Particles(PARTICLE_CAP)
        self.shake = Shake(rng)
        self.cursor = {button: 0 for button in GROUPS}
        self.fresh = 0  # the next hat a newly seen face gets, round the list
        self.steer_x = 0.0
        self.steer_y = 0.0
        self.tilting = False
        self.lean = 0.0
        self.lean_v = 0.0
        self.boing_wait = 0.0
        self.pictures = HatPictures(ctx.art)
        self.fx_sprites = SpriteCache()
        self._friend_pics: list[tuple[pygame.Surface, int]] | None = None
        self._place_friends()

    def settle(self) -> None:
        self.steer_x = 0.0
        self.steer_y = 0.0
        self.tilting = False
        self.lean = 0.0
        self.lean_v = 0.0

    def object_count(self) -> int:
        return len(self.tracks) + len(self.friends) + len(self.flying) + len(self.particles)

    def close(self) -> None:
        super().close()
        if self.tracker is not None:
            self.tracker.stop()
        self.tracks.clear()

    # -- who wears the hats --------------------------------------------------------------

    def friends_wanted(self) -> bool:
        if self.tracks:
            return False
        if self.tracker is None or self.tracker.available is False:
            return True
        return self.unseen >= NO_FACE_SECONDS

    def heads(self) -> list[Head]:
        """The heads input acts on: the tracked faces, or the friends when nobody is seen."""
        return self.friends if self.friends_wanted() else self.tracks

    def _place_friends(self) -> None:
        drop = (1.0 - ease_in_out(self.friend_show)) * FRIEND_SLIDE
        for head, (_, x, anchor_y, _) in zip(self.friends, FRIENDS, strict=True):
            bob = math.sin(self.time * 1.7 + head.phase) * FRIEND_BOB
            top = FRIEND_BOTTOM - FRIEND_SIZE + bob + drop
            head.x = x
            head.y = top + anchor_y * FRIEND_SIZE / 360

    # -- face tracks ---------------------------------------------------------------------

    def see(self, frame: Frame, cells: list[int]) -> None:
        """Hand the newest small picture to the face finder, starting it on the first one."""
        if self.tracker is None:
            # Started here, not with the scene: with no webcam OpenCV is never even loaded.
            self.tracker = FaceTracker()
            self.tracker.start()
        self.tracker.submit(frame.small, frame.small_size)

    def take_faces(self, faces: list[Face]) -> None:
        """Match a new detection to the tracks: nearest first, new faces get a hat dropped on."""
        targets = [(*face_anchor(f), f.w) for f in faces]
        pairs = sorted(
            (math.hypot(t.tx - x, t.ty - y), ti, di)
            for ti, t in enumerate(self.tracks)
            for di, (x, y, _, _) in enumerate(targets)
        )
        used_tracks: set[int] = set()
        used_faces: set[int] = set()
        for dist, ti, di in pairs:
            track = self.tracks[ti]
            if ti in used_tracks or di in used_faces or dist > MATCH_DISTANCE * track.tw:
                continue
            used_tracks.add(ti)
            used_faces.add(di)
            track.tx, track.ty, track.ta, track.tw = targets[di]
            track.unseen = 0.0
        for di, (x, y, angle, w) in enumerate(targets):
            if di in used_faces or len(self.tracks) >= MAX_FACES:
                continue
            self.tracks.append(self._new_track(x, y, angle, w))

    def _new_track(self, x: float, y: float, angle: float, w: float) -> Head:
        worn = {t.hat for t in self.tracks}
        hat = self.fresh % len(HATS)
        for step in range(len(HATS)):
            if (self.fresh + step) % len(HATS) not in worn:
                hat = (self.fresh + step) % len(HATS)
                break
        self.fresh = hat + 1
        if self.boing_wait <= 0:
            self.ctx.sound.play("boing")
            self.boing_wait = NEW_FACE_SOUND_GAP
        phase = self.ctx.rng.uniform(0, math.tau)
        return Head(x, y, w, angle, hat, phase=phase, tx=x, ty=y, tw=w, ta=angle)

    def _follow(self, dt: float) -> None:
        """Ease each hat towards its face, the same speed at any frame rate; drop lost ones."""
        k = 1.0 - (1.0 - FOLLOW) ** (dt * 60.0)
        kept = []
        for t in self.tracks:
            t.unseen += dt
            if t.unseen > COAST_SECONDS:
                self._float_away(t)
                continue
            t.x += (t.tx - t.x) * k
            t.y += (t.ty - t.y) * k
            t.width += (t.tw - t.width) * k
            t.angle += (t.ta - t.angle) * k
            kept.append(t)
        self.tracks = kept

    # -- hats in the air -----------------------------------------------------------------

    def _fly(self, hat: FlyingHat) -> None:
        self.flying.append(hat)
        if len(self.flying) > FLYING_CAP:
            del self.flying[: len(self.flying) - FLYING_CAP]

    def _launch(self, head: Head, wild: bool) -> None:
        """The head's hat leaves it: thrown up spinning, or (wild False) floating gently off."""
        rng = self.ctx.rng
        cx, cy = self.hat_centre(head)
        if wild:
            vx, vy, spin = rng.uniform(-320, 320), rng.uniform(-1150, -900), rng.uniform(380, 620)
        else:
            vx, vy, spin = rng.uniform(-60, 60), rng.uniform(-260, -180), rng.uniform(40, 90)
        spin *= rng.choice((-1, 1))
        width = head.width * HAT_SCALE
        self._fly(FlyingHat(cx, cy, vx, vy, self.hat_angle(head), spin, width, head.hat))

    def _float_away(self, head: Head) -> None:
        self._launch(head, wild=False)
        self.ctx.sound.play("whoosh")

    # -- input ---------------------------------------------------------------------------

    def handle(self, action: Action) -> None:
        if action.kind is Kind.PRESS:
            self._press(action.button)
        elif action.kind is Kind.MOVE:
            self._swap(action.dx or action.dy)
        elif action.kind is Kind.STEER:
            self.steer_x = max(-1.0, min(1.0, action.x))
            self.steer_y = max(-1.0, min(1.0, action.y))
            strength = math.hypot(self.steer_x, self.steer_y)
            if not self.tilting and strength > TILT_SOUND_ON:
                self.tilting = True
                self.ctx.sound.play("swish")
            elif self.tilting and strength < TILT_SOUND_OFF:
                self.tilting = False
        elif action.kind is Kind.SHAKE:
            self._shake(action.strength)

    def _nobody(self) -> None:
        """Input while the friends are on their way and no face is seen: a little magic."""
        self._sparkles(WIDTH / 2, HEIGHT / 2, 14, 360.0)
        self.ctx.sound.play("chime")

    def _press(self, button: int) -> None:
        heads = self.heads()
        if not heads:
            self._nobody()
            return
        group = GROUPS.get(button)
        if group is None:
            for h in heads:
                self._change(h, (h.hat + 1) % len(HATS))
            self.ctx.sound.play("boing")
            return
        hat = group[self.cursor[button] % len(group)]
        if all(h.hat == hat for h in heads):  # already wearing it: go on to the next one
            self.cursor[button] += 1
            hat = group[self.cursor[button] % len(group)]
        self.cursor[button] += 1
        for h in heads:
            self._change(h, hat)
        self.ctx.sound.play("twinkle")

    def _change(self, head: Head, hat: int) -> None:
        head.hat = hat
        head.how = "pop"
        head.arrive = 0.0
        cx, cy = self.hat_centre(head)
        self._sparkles(cx, cy, 9, 300.0)

    def _shake(self, strength: float) -> None:
        heads = self.heads()
        if not heads:
            self._nobody()
            return
        rng = self.ctx.rng
        for h in heads:
            if h.arrive >= 0:  # a hat still waiting to drop has nothing to throw yet
                self._launch(h, wild=True)
            h.hat = rng.choice([i for i in range(len(HATS)) if i != h.hat])
            h.how = "drop"
            h.arrive = -0.25  # a beat after the old one leaves
        self.shake.kick(6.0 + 8.0 * max(0.0, min(1.0, strength)), 0.4)
        self.ctx.sound.play("cheer")

    def _swap(self, step: int) -> None:
        """Hats move one head along (right or down moves them right); one head: a hop."""
        heads = sorted(self.heads(), key=lambda h: h.x)
        if not heads:
            self._nobody()
            return
        step = 1 if step >= 0 else -1
        spots = [self.hat_spot(h) for h in heads]
        hats = [h.hat for h in heads]
        n = len(heads)
        for i, h in enumerate(heads):
            src = (i - step) % n
            h.hat = hats[src]
            h.hop_x, h.hop_y = spots[src]
            h.how = "hop"
            h.arrive = 0.0
        self.ctx.sound.play("swish" if n > 1 else "boing")

    def _sparkles(self, x: float, y: float, count: int, speed: float) -> None:
        rng = self.ctx.rng
        for i in range(count):
            a = math.tau * i / count + rng.uniform(-0.25, 0.25)
            v = speed * rng.uniform(0.6, 1.1)
            self.particles.add(
                Particle(x, y, math.cos(a) * v, math.sin(a) * v, 0.7, "star",
                         rng.choice(SPARKLE_COLOURS), rng.uniform(22, 36), drag=2.6)
            )  # fmt: skip

    # -- time ----------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        super().update(dt)  # the clock moves on and the newest camera picture is handed over
        self.shake.update(dt)
        self.boing_wait = max(0.0, self.boing_wait - dt)
        if self.tracker is not None:
            seq, faces = self.tracker.latest()
            if seq != self.seq:
                self.seq = seq
                self.take_faces(faces)
        self._follow(dt)
        self.unseen = 0.0 if self.tracks else self.unseen + dt
        target = 1.0 if self.friends_wanted() else 0.0
        step = dt / FRIEND_SHOW_SECONDS
        if abs(target - self.friend_show) <= step:
            self.friend_show = target
        else:
            self.friend_show += step if target > self.friend_show else -step
        self._place_friends()
        for h in self.friends + self.tracks:
            h.arrive += dt
        # The lean is a spring pulled towards the tilt, so it overshoots and wobbles in.
        self.lean_v += ((self.steer_x * LEAN_MAX - self.lean) * LEAN_SPRING - self.lean_v * LEAN_DAMP) * dt  # noqa: E501
        self.lean += self.lean_v * dt
        kept = []
        for f in self.flying:
            f.age += dt
            f.vy += FLY_GRAVITY * dt
            f.x += f.vx * dt
            f.y += f.vy * dt
            f.angle += f.spin * dt
            gone = f.y < -f.width or f.x < -f.width or f.x > WIDTH + f.width or f.y > HEIGHT + f.width  # noqa: E501
            if not gone and f.age < FLY_SECONDS:
                kept.append(f)
        self.flying = kept
        self.particles.update(dt)

    # -- where each hat is ---------------------------------------------------------------

    def hat_angle(self, head: Head) -> float:
        wobble = math.sin(self.time * 11.0 + head.phase) * WOBBLE_DEGREES
        return head.angle + self.lean + wobble * min(1.0, math.hypot(self.steer_x, self.steer_y))

    def hat_scale(self, head: Head) -> float:
        """The pop: a changed hat springs up from small, in tenths."""
        if head.how != "pop":
            return 1.0
        grown = POP_FROM + (1.0 - POP_FROM) * ease_out_back(head.arrive / POP_SECONDS)
        return round(grown * POP_STEPS) / POP_STEPS

    def hat_spot(self, head: Head) -> tuple[float, float]:
        """Where the hat's bottom edge is now: on the head, or still dropping or hopping in."""
        ux, uy = up_vector(head.angle)
        sink = HAT_SINK[head.hat] * head.width
        x, y = head.x - ux * sink, head.y - uy * sink
        if head.how == "drop":
            lift = DROP_HEIGHT * (1.0 - drop_ease(head.arrive / DROP_SECONDS))
            return x + ux * lift, y + uy * lift
        if head.how == "hop" and head.arrive < HOP_SECONDS:
            t = max(0.0, head.arrive / HOP_SECONDS)
            e = ease_in_out(t)
            hx = head.hop_x + (x - head.hop_x) * e
            hy = head.hop_y + (y - head.hop_y) * e - HOP_ARC * math.sin(math.pi * t)
            return hx, hy
        return x, y

    def hat_centre(self, head: Head) -> tuple[float, float]:
        x, y = self.hat_spot(head)
        ux, uy = up_vector(self.hat_angle(head))
        half = head.width * HAT_SCALE * self.hat_scale(head) / 2
        return x + ux * half, y + uy * half

    # -- drawing -------------------------------------------------------------------------

    def _friend_pictures(self) -> list[tuple[pygame.Surface, int]]:
        """Each friend scaled once and cropped to what it shows: (picture, its top in the 360)."""
        if self._friend_pics is None:
            self._friend_pics = []
            for name, *_ in FRIENDS:
                img = pygame.transform.smoothscale(self.ctx.art.get(name), (FRIEND_SIZE,) * 2)
                rect = img.get_bounding_rect()
                if rect.w == 0 or rect.h == 0:
                    rect = img.get_rect()
                img = img.subsurface(rect).copy()
                if pygame.display.get_surface() is not None:
                    img = img.convert_alpha()
                self._friend_pics.append((img, rect))
        return self._friend_pics

    def _draw_hat(self, surface: pygame.Surface, head: Head, ox: int, oy: int) -> None:
        if head.arrive < 0:
            return  # a fresh hat waiting for the old one to leave
        size = head.width * HAT_SCALE * self.hat_scale(head)
        # A face that only jitters keeps its hat picture: each new size or angle costs a
        # few milliseconds on the Pi, a pixel or a degree of difference cannot be seen.
        if abs(size - head.shown_w) >= SIZE_STEP * STEADY:
            head.shown_w = size
        angle = self.hat_angle(head)
        if abs(angle - head.shown_a) >= ANGLE_STEP * STEADY:
            head.shown_a = angle
        img, dx, dy = self.pictures.get(head.hat, head.shown_w, head.shown_a)
        cx, cy = self.hat_centre(head)
        surface.blit(img, (int(cx) + dx + ox, int(cy) + dy + oy))

    def draw(self, surface: pygame.Surface) -> None:
        self.pictures.new_frame()
        super().draw(surface)  # the camera picture or the little theatre stage
        ox, oy = self.shake.offset()
        if self.friend_show > 0.01:
            for head, (img, rect), (_, x, anchor_y, _) in zip(
                self.friends, self._friend_pictures(), FRIENDS, strict=True
            ):
                left = x - FRIEND_SIZE // 2 + rect.x
                top = head.y - anchor_y * FRIEND_SIZE / 360 + rect.y
                surface.blit(img, (int(left) + ox, int(top) + oy))
            for head in self.friends:
                self._draw_hat(surface, head, ox, oy)
        for head in self.tracks:
            self._draw_hat(surface, head, ox, oy)
        for f in self.flying:
            angle = round(f.angle / FLY_SPIN_STEP) * FLY_SPIN_STEP
            img, dx, dy = self.pictures.get(f.hat, f.width, angle)
            surface.blit(img, (int(f.x) + dx + ox, int(f.y) + dy + oy))
        self.particles.draw(surface, self.fx_sprites)
