import math
import subprocess
import sys
from pathlib import Path

import pygame
import pytest

import arcade.games.hats as hats
from arcade.app import App
from arcade.art import Art
from arcade.camera import GRID_H, GRID_W, SMALL_SIZE, Frame
from arcade.faces import Face
from arcade.games import GAMES
from arcade.games.hats import (
    CHRISTMAS,
    COAST_SECONDS,
    FLYING_CAP,
    HAT_CACHE,
    HAT_SCALE,
    HATS,
    MAX_FACES,
    NO_FACE_SECONDS,
    PARTICLE_CAP,
    HatPictures,
    HatsScene,
    face_anchor,
)
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH

ASSETS = Path(__file__).parent.parent / "assets"
DT = 1 / 60


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


class FakeCamera:
    """Hands out the same picture on every poll, like a camera at the frame rate."""

    def __init__(self):
        image = pygame.Surface((WIDTH, HEIGHT))
        image.fill((60, 80, 100))
        small = bytes(SMALL_SIZE[0] * SMALL_SIZE[1] * 3)
        self.frame = Frame(image, bytes([100]) * (GRID_W * GRID_H), small, SMALL_SIZE)
        self.started = 0
        self.stopped = 0
        self.on = True

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def poll(self):
        return self.frame if self.on else None


class FakeTracker:
    """Reports `faces` as a new detection every time a picture is handed in."""

    instances = []

    def __init__(self):
        self.faces = []
        self.seq = 0
        self.submitted = 0
        self.started = 0
        self.stopped = 0
        self.available = True
        FakeTracker.instances.append(self)

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def submit(self, pixels, size):
        self.submitted += 1
        self.seq += 1

    def latest(self):
        return self.seq, list(self.faces)


def face(cx, cy, w=160, tilt=0.0):
    """A face box centred on (cx, cy) with eyes tilted by `tilt` degrees clockwise."""
    a = math.radians(tilt)
    d = w * 0.2
    eyes = ((cx - d * math.cos(a), cy - d * math.sin(a)), (cx + d * math.cos(a), cy + d * math.sin(a)))  # noqa: E501
    return Face(cx - w / 2, cy - w * 0.6, w, w * 1.2, eyes)


def press(button=0):
    return Action(Kind.PRESS, button=button)


def run(scene, seconds):
    for _ in range(round(seconds / DT)):
        scene.update(DT)


@pytest.fixture(autouse=True)
def fake_tracker(monkeypatch):
    FakeTracker.instances = []
    monkeypatch.setattr(hats, "FaceTracker", FakeTracker)


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def scene(ctx, cam):
    ctx.sound = SpySound()
    ctx.camera = cam
    s = HatsScene(ctx)
    s.update(DT)  # the first picture starts the face finder
    return s


@pytest.fixture
def bare(ctx):
    """No camera at all: the animal friends."""
    ctx.sound = SpySound()
    return HatsScene(ctx)


def with_faces(scene, *faces, seconds=0.5):
    scene.tracker.faces = list(faces)
    run(scene, seconds)


# registry and life


def test_is_registered_with_a_title():
    info = next(g for g in GAMES if g.name == "hats")
    assert (info.name, info.tile, info.title, info.music) == (
        "hats", "tile_hats", "Silly Hats", "playful"
    )
    assert info.factory is HatsScene


def test_close_stops_the_tracker_and_the_camera(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="hats")
    app.step([], DT)
    tracker = FakeTracker.instances[-1]
    assert (cam.started, tracker.started) == (1, 1)
    app._to_menu()
    assert (cam.stopped, tracker.stopped) == (1, 1)


def test_the_face_finder_starts_only_once_a_camera_picture_arrives(ctx, cam):
    cam.on = False
    ctx.camera = cam
    s = HatsScene(ctx)
    run(s, 0.5)
    assert s.tracker is None and FakeTracker.instances == []
    cam.on = True
    run(s, 0.1)
    assert s.tracker.started == 1
    assert s.tracker.submitted >= 1


# animal friends


def test_with_no_camera_the_friends_wear_christmas_hats(bare):
    run(bare, 1.0)
    assert bare.friends_wanted()
    assert [f.hat for f in bare.friends] == list(CHRISTMAS)
    assert bare.heads() is bare.friends
    assert bare.friend_show == 1.0


def test_with_a_camera_but_no_faces_the_friends_come_after_a_second(scene):
    scene.unseen = 0.0
    run(scene, NO_FACE_SECONDS * 0.5)
    assert not scene.friends_wanted()
    run(scene, NO_FACE_SECONDS * 0.6)
    assert scene.friends_wanted()


def test_when_face_finding_is_unavailable_the_friends_come_at_once(scene):
    scene.tracker.available = False
    scene.unseen = 0.0
    assert scene.friends_wanted()


def test_without_a_camera_the_friends_stand_on_the_stage_art(bare, screen):
    assert bare.BACKDROP == "hats_background"
    bare.draw(screen)
    art = bare.ctx.art.get("hats_background")
    assert screen.get_at((3, 3))[:3] == art.get_at((3, 3))[:3]  # the curtain shows
    # a friend's feet are inside the picture, on the boards below the back wall
    assert 540 < hats.FRIEND_BOTTOM <= HEIGHT


def test_the_friends_bob_gently(bare):
    run(bare, 1.0)
    ys = []
    for _ in range(60):
        bare.update(DT)
        ys.append(bare.friends[0].y)
    assert 4 < max(ys) - min(ys) < 25


def test_a_face_sends_the_friends_away(scene):
    run(scene, 1.5)
    assert scene.friends_wanted()
    with_faces(scene, face(640, 400), seconds=1.0)
    assert not scene.friends_wanted()
    assert scene.friend_show == 0.0
    assert scene.heads() is scene.tracks


# tracks


def test_each_face_gets_its_own_hat_on_top_of_the_head(scene):
    with_faces(scene, face(400, 400), face(900, 380))
    assert len(scene.tracks) == 2
    assert len({t.hat for t in scene.tracks}) == 2
    centre_y = {400: 400, 900: 380}
    for t in scene.tracks:
        assert t.y < centre_y[round(t.x)] - 160 * 0.5  # above the face centre by over half a face
        assert t.width == pytest.approx(160, abs=1)


def test_the_hat_is_one_and_a_half_faces_wide(scene, screen):
    with_faces(scene, face(640, 400, w=160), seconds=2.0)
    t = scene.tracks[0]
    img, _, _ = scene.pictures.get(t.hat, t.width * HAT_SCALE * scene.hat_scale(t), 0)
    assert img.get_width() <= 240 + 8
    assert img.get_width() >= 240 * 0.8  # cropped to what it shows, but most of the width


def test_the_hat_tilts_with_the_eyes(scene):
    with_faces(scene, face(640, 400, tilt=20), seconds=2.0)
    assert scene.tracks[0].angle == pytest.approx(20, abs=0.5)
    x, y, angle = face_anchor(face(640, 400, tilt=20))
    assert angle == pytest.approx(20)
    assert x > 640  # tilted clockwise, the top of the head moves right


def test_a_face_without_eyes_gives_an_upright_hat():
    _, _, angle = face_anchor(Face(100, 100, 80, 96))
    assert angle == 0.0


def test_a_hat_follows_its_face_smoothly(scene):
    with_faces(scene, face(400, 400), seconds=1.0)
    t = scene.tracks[0]
    start = t.x
    scene.tracker.faces = [face(460, 400)]
    scene.update(DT)
    first = t.x - start
    assert 0.25 * 60 < first < 0.35 * 60  # about 0.3 of the way in one 60 fps frame
    run(scene, 1.0)
    assert t.x - start == pytest.approx(60, abs=0.5)
    assert len(scene.tracks) == 1  # the same face, not a new one


def test_smoothing_is_the_same_at_any_frame_rate(ctx, cam):
    ends = []
    for dt in (1 / 60, 1 / 30):
        s = HatsScene(ctx.__class__(ctx.art, SpySound(), ctx.rng, camera=cam))
        s.update(dt)
        s.tracker.faces = [face(400, 400)]
        s.update(dt)
        t = s.tracks[0]
        s.tracker.faces = [face(500, 400)]
        for _ in range(round(0.1 / dt)):
            s.update(dt)
        ends.append(t.x)
    assert ends[0] == pytest.approx(ends[1], abs=1.0)


def test_a_far_detection_is_a_new_face_not_a_jump(scene):
    with_faces(scene, face(300, 400))
    with_faces(scene, face(300, 400), face(1000, 400))
    assert len(scene.tracks) == 2
    assert sorted(round(t.x) for t in scene.tracks)[0] == pytest.approx(300, abs=5)


def test_at_most_four_faces_wear_hats(scene):
    with_faces(scene, *[face(150 + 200 * i, 400, w=120) for i in range(6)])
    assert len(scene.tracks) == MAX_FACES


def test_a_lost_face_coasts_then_its_hat_floats_away(scene):
    with_faces(scene, face(640, 400))
    scene.tracker.faces = []
    run(scene, COAST_SECONDS * 0.8)
    assert len(scene.tracks) == 1
    run(scene, COAST_SECONDS * 0.4)
    assert scene.tracks == []
    assert len(scene.flying) == 1
    assert scene.flying[0].vy < 0  # floats up
    assert "whoosh" in scene.ctx.sound.played


def test_a_new_face_gets_a_hat_dropped_on_with_a_boing(scene):
    scene.ctx.sound.played.clear()
    scene.tracker.faces = [face(640, 400)]
    scene.update(DT)
    t = scene.tracks[0]
    assert t.how == "drop"
    assert scene.hat_spot(t)[1] < t.y - 200  # still high above the head
    assert scene.ctx.sound.played == ["boing"]
    run(scene, 1.0)
    assert scene.hat_spot(t)[1] == pytest.approx(t.y + hats.HAT_SINK[t.hat] * t.width, abs=1)


def test_the_first_faces_get_the_christmas_hats(scene):
    with_faces(scene, face(300, 400), face(700, 400), face(1100, 400))
    assert sorted(t.hat for t in scene.tracks) == list(CHRISTMAS)


# input


def test_a_press_changes_every_hat_to_the_next_with_a_pop(scene):
    with_faces(scene, face(400, 400), face(900, 400))
    before = [t.hat for t in scene.tracks]
    scene.ctx.sound.played.clear()
    scene.handle(press(0))
    assert [t.hat for t in scene.tracks] == [(h + 1) % len(HATS) for h in before]
    assert all(t.how == "pop" for t in scene.tracks)
    assert scene.hat_scale(scene.tracks[0]) < 0.5  # starts small
    assert scene.ctx.sound.played == ["boing"]
    assert len(scene.particles) > 0
    run(scene, 1.0)
    assert scene.hat_scale(scene.tracks[0]) == 1.0


def test_one_button_steps_through_the_christmas_hats(bare):
    run(bare, 1.0)
    seen = []
    for _ in range(4):
        bare.handle(press(1))
        seen.append({f.hat for f in bare.friends})
    assert seen == [{0}, {1}, {2}, {0}]  # Santa, antlers, elf, and round again
    assert bare.ctx.sound.played.count("twinkle") == 4


def test_the_christmas_button_skips_the_hat_everyone_already_wears(bare):
    for f in bare.friends:
        f.hat = CHRISTMAS[0]
    bare.handle(press(1))
    assert {f.hat for f in bare.friends} == {CHRISTMAS[1]}


@pytest.mark.parametrize("button", [2, 3])
def test_other_buttons_jump_to_their_own_hats(bare, button):
    bare.handle(press(button))
    assert {f.hat for f in bare.friends} == {hats.GROUPS[button][0]}


def test_a_shake_throws_every_hat_and_drops_fresh_ones_with_a_cheer(scene):
    with_faces(scene, face(400, 400), face(900, 400), seconds=1.0)
    before = [t.hat for t in scene.tracks]
    scene.handle(Action(Kind.SHAKE, strength=1.0))
    assert len(scene.flying) == 2
    assert all(f.vy < -800 and abs(f.spin) > 300 for f in scene.flying)
    assert all(t.hat != b for t, b in zip(scene.tracks, before, strict=True))
    assert all(t.how == "drop" for t in scene.tracks)
    assert scene.ctx.sound.played[-1] == "cheer"
    run(scene, 3.5)
    assert scene.flying == []  # spun off the screen


def test_tilt_leans_and_wobbles_the_hats_with_a_swish(bare):
    run(bare, 1.0)
    f = bare.friends[0]
    upright = bare.hat_angle(f)
    bare.handle(Action(Kind.STEER, x=1.0, y=0.0))
    run(bare, 0.4)
    angles = []
    for _ in range(60):
        bare.update(DT)
        angles.append(bare.hat_angle(f))
    assert min(angles) > upright + 5  # leaning right
    assert max(angles) - min(angles) > 4  # and wobbling
    assert bare.ctx.sound.played.count("swish") == 1


def test_settle_stops_the_lean(bare):
    bare.handle(Action(Kind.STEER, x=1.0))
    run(bare, 0.5)
    bare.settle()
    assert (bare.lean, bare.lean_v, bare.steer_x, bare.steer_y) == (0.0, 0.0, 0.0, 0.0)
    run(bare, 1.0)
    assert bare.lean == 0.0


def test_a_direction_swaps_hats_between_faces(scene):
    with_faces(scene, face(300, 400), face(700, 400), face(1100, 400))
    by_x = sorted(scene.tracks, key=lambda t: t.x)
    before = [t.hat for t in by_x]
    scene.handle(Action(Kind.MOVE, dx=1))
    assert [t.hat for t in by_x] == [before[2], before[0], before[1]]
    assert all(t.how == "hop" for t in by_x)
    assert scene.ctx.sound.played[-1] == "swish"
    scene.handle(Action(Kind.MOVE, dx=-1))
    assert [t.hat for t in by_x] == before


def test_a_direction_with_one_face_hops_its_hat(scene):
    with_faces(scene, face(640, 400), seconds=1.0)
    t = scene.tracks[0]
    hat = t.hat
    scene.handle(Action(Kind.MOVE, dy=1))
    assert t.hat == hat and t.how == "hop"
    run(scene, 0.25)
    assert scene.hat_spot(t)[1] < t.y - 50  # up in the air
    assert scene.ctx.sound.played[-1] == "boing"


def test_a_direction_swaps_the_friends_hats(bare):
    bare.handle(Action(Kind.MOVE, dx=1))
    assert [f.hat for f in bare.friends] == [CHRISTMAS[2], CHRISTMAS[0], CHRISTMAS[1]]


def test_input_with_nobody_in_sight_still_sparkles(scene):
    scene.unseen = 0.0  # a face just left; the friends are not out yet
    assert scene.heads() == []
    for action in (press(), Action(Kind.SHAKE, strength=0.5), Action(Kind.MOVE, dx=1)):
        scene.particles.clear()
        scene.ctx.sound.played.clear()
        scene.handle(action)
        assert len(scene.particles) > 0
        assert scene.ctx.sound.played == ["chime"]


# caps


def test_everything_is_capped_when_mashing(bare):
    for i in range(400):
        bare.handle(press(i % 8))
        bare.handle(Action(Kind.SHAKE, strength=1.0))
        bare.update(0.002)
    assert len(bare.flying) <= FLYING_CAP
    assert len(bare.particles) <= PARTICLE_CAP
    assert bare.object_count() <= FLYING_CAP + PARTICLE_CAP + 3


def test_object_count_counts_hats_flying_hats_and_particles(bare):
    assert bare.object_count() == 3
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    assert bare.object_count() == 3 + len(bare.flying) + len(bare.particles)


def test_the_hat_picture_cache_is_bounded_and_rounds(screen):
    pics = HatPictures(Art(ASSETS), limit=10)
    a = pics.get(0, 200, 0)
    assert pics.get(0, 202, 1.0) is a  # same rounded width and angle
    for i in range(40):
        pics.new_frame()
        pics.get(i % len(HATS), 100 + 8 * i, 0)
    assert len(pics) == 10


def test_only_a_few_hat_pictures_are_made_in_one_frame(screen):
    pics = HatPictures(Art(ASSETS), limit=HAT_CACHE)
    pics.get(0, 200, 0)
    pics.new_frame()
    for i in range(10):
        pics.get(0, 208 + 8 * i, 0)
    assert len(pics) == 1 + hats.BUILDS_PER_FRAME


def test_a_turned_hat_keeps_its_centre(screen):
    pics = HatPictures(Art(ASSETS))
    for angle in (0, 40, -40, 180):
        img, dx, dy = pics.get(5, 240, angle)  # the party hat
        middle = (dx + img.get_width() / 2, dy + img.get_height() / 2)
        assert abs(middle[0]) < 120 and abs(middle[1]) < 120


# drawing


def draw_all_kinds(scene, screen):
    for action in (press(0), press(1), Action(Kind.SHAKE, strength=1.0), Action(Kind.MOVE, dx=1)):
        scene.handle(action)
        for _ in range(10):
            scene.update(DT)
            scene.draw(screen)


def test_drawing_with_faces_over_the_camera(ctx, cam, screen):
    ctx.art = Art(ASSETS)
    ctx.camera = cam
    s = HatsScene(ctx)
    s.update(DT)
    with_faces(s, face(400, 420), face(900, 400, tilt=15))
    draw_all_kinds(s, screen)
    run(s, 1.0)
    s.draw(screen)
    for t in s.tracks:
        x, y = s.hat_centre(t)
        box = pygame.Rect(0, 0, 120, 120)
        box.center = (int(x), int(y))
        covered = sum(
            screen.get_at((px, py))[:3] != (60, 80, 100)
            for px in range(box.left, box.right, 6)
            for py in range(box.top, box.bottom, 6)
        )
        assert covered > 40  # a hat covers the video around its centre


def test_drawing_the_friends_without_a_camera(ctx, screen):
    ctx.art = Art(ASSETS)
    s = HatsScene(ctx)
    run(s, 1.0)
    draw_all_kinds(s, screen)
    run(s, 1.0)
    s.draw(screen)
    bear = s.friends[0]
    assert screen.get_at((int(bear.x), int(bear.y) + 120))[:3] != screen.get_at((640, 300))[:3]


def test_drawing_with_placeholder_art(ctx, cam, screen):
    ctx.camera = cam
    s = HatsScene(ctx)
    s.update(DT)
    with_faces(s, face(640, 400))
    draw_all_kinds(s, screen)
    s.tracker.faces = []
    run(s, 2.5)
    draw_all_kinds(s, screen)


def test_drawing_when_face_finding_is_unavailable(ctx, cam, screen):
    ctx.camera = cam
    s = HatsScene(ctx)
    s.update(DT)
    s.tracker.available = False
    run(s, 1.0)
    assert s.friend_show == 1.0
    draw_all_kinds(s, screen)


# OpenCV missing


def test_every_game_runs_with_opencv_missing():
    # A fresh interpreter where `import cv2` and `import numpy` fail, as on a broken install.
    code = """
import os, random, sys, time
os.environ['SDL_VIDEODRIVER'] = 'dummy'; os.environ['SDL_AUDIODRIVER'] = 'dummy'
sys.modules['cv2'] = None; sys.modules['numpy'] = None
import pygame
pygame.init(); screen = pygame.display.set_mode((1280, 720))
from pathlib import Path
from arcade.art import Art
from arcade.camera import make_frame
from arcade.games import GAMES
from arcade.input import Action, Kind
from arcade.scene import Context
from arcade.sound import Sound
raw = pygame.Surface((640, 480)); raw.fill((90, 100, 110))
class Cam:
    def start(self): pass
    def stop(self): pass
    def poll(self): return make_frame(raw)
for game in GAMES:
    ctx = Context(Art(Path('assets')), Sound(), random.Random(1), camera=Cam())
    scene = game.factory(ctx)
    for i in range(30):
        scene.handle(Action(Kind.PRESS, button=i % 8))
        scene.update(1 / 60)
        scene.draw(screen)
        time.sleep(0.002)
    if game.name == 'hats':
        assert scene.tracker.available is False, scene.tracker.available
        assert scene.friends_wanted()
    scene.close()
print('ok')
"""
    root = Path(__file__).parent.parent
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().endswith("ok")
