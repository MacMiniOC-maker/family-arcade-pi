import math

import pygame
import pytest

import arcade.games.space as space
from arcade.app import App
from arcade.camera import GRID_H, GRID_W, SMALL_SIZE, Frame
from arcade.faces import Face
from arcade.games import GAMES
from arcade.games.space import (
    ANIMALS,
    BOLT_CAP,
    BOOST_SECONDS,
    GEM_CAP,
    GROW,
    HOME,
    NO_FACE_SECONDS,
    PARTICLE_CAP,
    PILOT_SIZE,
    RING_LIGHTS,
    ROCK_CAP,
    TRAIL_CAP,
    Alien,
    Gem,
    Rock,
    SpaceScene,
    crop_square,
    round_pilot,
)
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH

DT = 1 / 60
STILL = bytes([100]) * (GRID_W * GRID_H)


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


def camera_image():
    """Red on the left half, blue on the right, so a crop shows where it was taken."""
    image = pygame.Surface((WIDTH, HEIGHT))
    image.fill((220, 30, 30), (0, 0, WIDTH // 2, HEIGHT))
    image.fill((30, 30, 220), (WIDTH // 2, 0, WIDTH // 2, HEIGHT))
    return image


class FakeCamera:
    """Hands out the same picture on every poll, like a camera at the frame rate."""

    def __init__(self):
        small = bytes(SMALL_SIZE[0] * SMALL_SIZE[1] * 3)
        self.frame = Frame(camera_image(), STILL, small, SMALL_SIZE)
        self.started = 0
        self.stopped = 0
        self.on = True

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def poll(self):
        if not self.on:
            return None
        # A new Frame object each poll, as the real camera makes one for each picture.
        f = self.frame
        return Frame(f.image, f.grid, f.small, f.small_size)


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


def face(cx, cy, w=160):
    return Face(cx - w / 2, cy - w * 0.6, w, w * 1.2)


def press(button=0):
    return Action(Kind.PRESS, button=button)


def steer(x=0.0, y=0.0):
    return Action(Kind.STEER, x=x, y=y)


def run(scene, seconds):
    for _ in range(round(seconds / DT)):
        scene.update(DT)


def quiet(scene):
    """An empty sky that stays empty, so a test controls everything in it."""
    scene.rocks.clear()
    scene.spawn_in = 99.0
    scene.alien = None
    scene.alien_in = 99.0
    scene.planet_in = 99.0


def rock(scene, x, y, art="asteroid_grey", size=135):
    r = Rock(x, y, 0.0, 0.0, 0.0, 0.0, art, size, 0.0, 0.0)
    scene.rocks.append(r)
    return r


@pytest.fixture(autouse=True)
def fake_tracker(monkeypatch):
    FakeTracker.instances = []
    monkeypatch.setattr(space, "FaceTracker", FakeTracker)


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def rumbles():
    return []


@pytest.fixture
def scene(ctx, cam, rumbles):
    ctx.sound = SpySound()
    ctx.camera = cam
    ctx.rumble = lambda strength, seconds: rumbles.append((strength, seconds))
    s = SpaceScene(ctx)
    s.update(DT)  # the first picture starts the face finder
    quiet(s)
    return s


@pytest.fixture
def bare(ctx, rumbles):
    """No camera at all: an animal friend pilots."""
    ctx.sound = SpySound()
    ctx.rumble = lambda strength, seconds: rumbles.append((strength, seconds))
    s = SpaceScene(ctx)
    quiet(s)
    return s


def with_face(scene, *faces, seconds=0.5):
    scene.tracker.faces = list(faces)
    run(scene, seconds)


def colour_at(surface, x, y):
    return tuple(surface.get_at((x, y)))[:3]


def near(colour, expected, slack=12):
    """Scaling and the circle mask blur colours a little."""
    return all(abs(a - b) <= slack for a, b in zip(colour, expected, strict=True))


# registry and life


def test_is_registered_with_a_title():
    info = next(g for g in GAMES if g.name == "space")
    assert (info.name, info.tile, info.title, info.music) == (
        "space",
        "tile_space",
        "Rocket Ride",
        "space",
    )
    assert info.factory is SpaceScene


def test_close_stops_the_tracker_and_the_camera(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="space")
    app.step([], DT)
    tracker = FakeTracker.instances[-1]
    assert (cam.started, tracker.started) == (1, 1)
    app._to_menu()
    assert (cam.stopped, tracker.stopped) == (1, 1)


def test_the_face_finder_starts_only_once_a_camera_picture_arrives(ctx, cam):
    cam.on = False
    ctx.camera = cam
    s = SpaceScene(ctx)
    run(s, 0.5)
    assert s.tracker is None and FakeTracker.instances == []
    cam.on = True
    run(s, 0.1)
    assert s.tracker.started == 1 and s.tracker.submitted >= 1


def test_the_camera_picture_is_not_the_background(scene, screen):
    scene.draw(screen)
    # Red and blue halves of the fake camera never show; the sky is dark navy and purple.
    assert colour_at(screen, 200, 400) != (220, 30, 30)
    assert colour_at(screen, 1000, 400) != (30, 30, 220)


def test_a_different_animal_each_time_the_game_starts(ctx):
    ctx.sound = SpySound()
    animals = [SpaceScene(ctx).animal for _ in range(6)]
    assert set(animals) <= set(ANIMALS)
    assert all(a != b for a, b in zip(animals, animals[1:], strict=False))
    assert len(set(animals)) >= 2


# the pilot in the window


def test_with_no_camera_the_animal_pilots_in_the_window(bare, screen):
    run(bare, 2.0)
    assert not bare.pilot_live and bare.pilot is None
    pic = bare.pilot_picture()
    assert pic.get_size() == (PILOT_SIZE, PILOT_SIZE)
    bare.draw(screen)  # draws without any camera, face finder or error


def test_the_animal_bobs_a_little(bare):
    seen = set()
    for _ in range(120):
        bare.update(DT)
        seen.add(id(bare.pilot_picture()))
    assert 3 <= len(seen) <= space.BOB_STEPS


def test_a_face_puts_a_round_picture_of_the_right_size_in_the_window(scene):
    with_face(scene, face(300, 300))
    assert scene.pilot_live
    assert scene.pilot.get_size() == (PILOT_SIZE, PILOT_SIZE)
    assert scene.pilot_picture() is scene.pilot
    centre = PILOT_SIZE // 2
    assert scene.pilot.get_at((centre, centre)).a == 255
    for corner in (
        (0, 0),
        (PILOT_SIZE - 1, 0),
        (0, PILOT_SIZE - 1),
        (PILOT_SIZE - 1, PILOT_SIZE - 1),
    ):
        assert scene.pilot.get_at(corner).a == 0  # cut to a circle


def test_the_picture_is_cut_from_where_the_face_is(scene):
    with_face(scene, face(300, 300), seconds=1.0)
    assert near(colour_at(scene.pilot, PILOT_SIZE // 2, PILOT_SIZE // 2), (220, 30, 30))
    with_face(scene, face(1000, 300), seconds=1.0)
    assert near(colour_at(scene.pilot, PILOT_SIZE // 2, PILOT_SIZE // 2), (30, 30, 220))


def test_the_round_picture_is_rebuilt_only_when_a_new_camera_frame_arrives(scene, cam):
    with_face(scene, face(300, 300))
    cam.on = False
    run(scene, 0.2)  # time passes, no new frame
    builds = scene.pilot_builds
    pilot = scene.pilot
    run(scene, 0.5)
    assert scene.pilot_builds == builds
    assert scene.pilot is pilot
    cam.on = True
    scene.update(DT)
    assert scene.pilot_builds == builds + 1
    scene.update(DT)
    assert scene.pilot_builds == builds + 2  # one build for each frame


def test_drawing_never_rebuilds_the_picture(scene, screen):
    with_face(scene, face(300, 300))
    builds = scene.pilot_builds
    for _ in range(10):
        scene.draw(screen)
    assert scene.pilot_builds == builds


def test_the_crop_is_the_face_grown_and_kept_inside_the_picture():
    image = camera_image()
    rect = crop_square(image, (640, 360, 200 * GROW))
    assert rect.size == (300, 300) and rect.center == (640, 360)
    corner = crop_square(image, (20, 20, 300))
    assert corner.topleft == (0, 0)
    far = crop_square(image, (WIDTH - 10, HEIGHT - 10, 300))
    assert far.bottomright == (WIDTH, HEIGHT)
    huge = crop_square(image, (640, 360, 5000))
    assert huge.size == (HEIGHT, HEIGHT)  # never taller than the picture


def test_the_face_box_is_grown_by_one_and_a_half(scene):
    with_face(scene, face(640, 360, w=200), seconds=1.0)
    assert scene.box[2] == pytest.approx(max(200, 240) * GROW)


def test_a_sixteen_bit_picture_still_makes_a_round_face():
    flat = pygame.Surface((WIDTH, HEIGHT), depth=16)
    flat.fill((200, 100, 50))
    pic = round_pilot(flat, (640, 360, 300), space.circle_mask(PILOT_SIZE))
    assert pic.get_size() == (PILOT_SIZE, PILOT_SIZE)


def test_the_largest_face_is_the_pilot(scene):
    with_face(scene, face(300, 300, w=100), face(1000, 300, w=220), seconds=1.0)
    assert near(colour_at(scene.pilot, PILOT_SIZE // 2, PILOT_SIZE // 2), (30, 30, 220))


def test_the_crop_follows_a_moving_face_smoothly(scene):
    with_face(scene, face(400, 360), seconds=1.0)
    start = scene.box[0]
    scene.tracker.faces = [face(500, 360)]
    scene.update(DT)
    scene.update(DT)  # the new detection arrives with the next picture
    first = scene.box[0] - start
    assert 0 < first < 60  # about two steps of a quarter, not the whole 100 px jump
    run(scene, 1.0)
    assert scene.box[0] == pytest.approx(500, abs=1)


def test_smoothing_is_the_same_at_any_frame_rate(ctx):
    ends = []
    for dt in (1 / 60, 1 / 30):
        ctx.sound = SpySound()
        ctx.camera = FakeCamera()
        s = SpaceScene(ctx)
        s.update(dt)
        s.tracker.faces = [face(400, 360)]
        s.update(dt)
        s.update(dt)
        s.tracker.faces = [face(500, 360)]
        for _ in range(round(0.15 / dt)):
            s.update(dt)
        ends.append(s.box[0])
    assert ends[0] == pytest.approx(ends[1], abs=3.0)


def test_the_animal_comes_back_when_no_face_is_seen_for_a_second(scene):
    with_face(scene, face(300, 300))
    assert scene.pilot_live
    scene.tracker.faces = []
    run(scene, NO_FACE_SECONDS * 0.6)
    assert scene.pilot_live  # a short gap keeps the face
    run(scene, NO_FACE_SECONDS * 0.6)
    assert not scene.pilot_live and scene.pilot is None
    assert scene.pilot_picture().get_size() == (PILOT_SIZE, PILOT_SIZE)


def test_without_working_face_finding_the_animal_pilots(scene):
    scene.tracker.available = False
    scene.tracker.faces = [face(300, 300)]
    run(scene, 1.0)
    assert not scene.pilot_live and scene.pilot is None


def test_a_camera_that_goes_quiet_gives_the_window_back_to_the_animal(scene, cam):
    with_face(scene, face(300, 300))
    cam.on = False
    run(scene, 2.5)
    assert not scene.pilot_live


def test_a_face_that_appears_gets_a_little_welcome(scene):
    scene.ctx.sound.played.clear()
    with_face(scene, face(300, 300), seconds=0.2)
    assert "sparkle" in scene.ctx.sound.played
    assert scene.squash_timer > 0 or scene.pilot_live


def test_the_pilot_is_drawn_in_the_window(scene, screen):
    with_face(scene, face(300, 300), seconds=1.0)
    scene.shake._offset = (0, 0)
    scene.draw(screen)
    wx = int(scene.x + space.WIN_DX)
    wy = int(scene.y + space.WIN_DY + 5.0 * math.sin(scene.time * 2.4))
    r, g, b = colour_at(screen, wx, wy + 14)
    assert r > 150 and b < 120  # the red half of the fake camera, in the window


# flying


def test_steering_flies_the_rocket_and_it_leans_into_the_turn(scene):
    x0 = scene.x
    scene.handle(steer(1.0, 0.0))
    run(scene, 0.4)
    assert scene.x > x0 + 100
    assert scene.lean > 5
    scene.handle(steer(-1.0, 0.0))
    run(scene, 0.5)
    assert scene.lean < -5


def test_the_rocket_stays_on_the_screen(scene):
    scene.handle(steer(1.0, -1.0))
    run(scene, 5.0)
    assert scene.x <= WIDTH - space.MARGIN_X and scene.y >= space.MARGIN_TOP
    scene.handle(steer(-1.0, 1.0))
    run(scene, 8.0)
    assert scene.x >= space.MARGIN_X and scene.y <= HEIGHT - space.MARGIN_BOTTOM


def test_the_rocket_reaches_the_whole_screen(scene):
    scene.handle(steer(0.0, -1.0))
    run(scene, 3.0)
    assert scene.y == pytest.approx(space.MARGIN_TOP)
    scene.handle(steer(0.0, 1.0))
    run(scene, 4.0)
    assert scene.y == pytest.approx(HEIGHT - space.MARGIN_BOTTOM)


def test_an_untouched_rocket_drifts_home_to_the_lower_middle(scene):
    scene.handle(steer(-1.0, -1.0))
    run(scene, 2.0)
    scene.handle(steer(0.0, 0.0))
    run(scene, 14.0)
    assert scene.x == pytest.approx(HOME[0], abs=15)
    assert scene.y == pytest.approx(HOME[1], abs=15)


def test_a_hard_tilt_swishes_once(scene):
    scene.handle(steer(1.0))
    scene.handle(steer(1.0))
    assert scene.ctx.sound.played.count("swish") == 1
    scene.handle(steer(0.0))
    scene.handle(steer(1.0))
    assert scene.ctx.sound.played.count("swish") == 2


def test_settle_stops_the_motion_held_input_started(scene):
    scene.handle(steer(1.0, 1.0))
    run(scene, 0.5)
    scene.handle(Action(Kind.MOVE, dx=1))
    scene.settle()
    x = scene.x
    run(scene, 0.5)
    assert scene.x == pytest.approx(x, abs=0.01)
    assert (scene.vx, scene.vy, scene.dash_x, scene.lean) == (0, 0, 0, 0)


def test_the_stars_stream_down_in_layers_at_different_speeds(scene):
    before = [[s[1] for s in layer] for layer in scene.stars]
    scene.update(0.1)
    moved = []
    for old, layer in zip(before, scene.stars, strict=True):
        moved.append(sum((s[1] - y) % HEIGHT for y, s in zip(old, layer, strict=True)) / len(old))
    assert moved[0] < moved[1] < moved[2]
    assert moved[0] == pytest.approx(6.0, abs=0.5)


def test_a_planet_drifts_slowly_down_behind_everything(scene, screen):
    scene.planet_in = 0.0
    scene.update(DT)
    assert scene.planet is not None
    y = scene.planet.y
    run(scene, 1.0)
    assert 20 < scene.planet.y - y < 60
    scene.draw(screen)


def test_a_planet_leaves_and_another_comes(scene):
    scene.planet_in = 0.0
    scene.update(DT)
    scene.planet.y = HEIGHT + space.PLANET_SIZE + 5
    scene.update(DT)
    assert scene.planet is None and scene.planet_in > 0


# bolts and asteroids


def test_a_press_fires_a_bolt_up_with_a_sound_and_a_squash(scene, rumbles):
    scene.handle(press(0))
    assert len(scene.bolts) == 1
    bolt = scene.bolts[0]
    assert bolt.vy < 0 and bolt.y < scene.y
    assert scene.ctx.sound.played[-1] in ("pop", "twinkle")
    assert scene.squash_timer == 1.0
    assert rumbles
    y = bolt.y
    scene.update(DT)
    assert bolt.y < y - 10


def test_different_buttons_fire_different_bolts(scene):
    for b in range(4):
        scene.handle(press(b))
    assert len({(b.shape, b.colour) for b in scene.bolts}) == 4


def test_bolts_leave_the_top_of_the_screen_and_are_forgotten(scene):
    scene.handle(press(0))
    run(scene, 1.5)
    assert scene.bolts == []


def test_a_bolt_bursts_an_asteroid_into_gems(scene):
    r = rock(scene, scene.x, scene.y - 300)
    scene.handle(press(0))
    run(scene, 0.4)
    assert r not in scene.rocks
    assert 2 <= len(scene.gems) <= 3
    assert len(scene.burst) > 5
    assert "pop" in scene.ctx.sound.played


def test_a_gold_asteroid_is_a_big_rainbow_burst(scene, rumbles):
    rock(scene, scene.x, scene.y - 300, art="asteroid_gold")
    scene.handle(press(0))
    rumbles.clear()
    run(scene, 0.4)
    assert len(scene.gems) == 8
    assert "cheer" in scene.ctx.sound.played
    assert any(s >= 0.7 for s, _ in rumbles)
    assert len({p.colour for p in scene.burst}) >= 8
    assert scene.shake._left > 0


def test_gems_curve_to_the_rocket_and_chime_as_they_are_collected(scene):
    scene.ctx.sound.played.clear()
    scene.gems.append(Gem(scene.x + 300, scene.y - 200, 0, 0))
    scene.gems.append(Gem(scene.x - 300, scene.y - 200, 0, 0))
    run(scene, 2.0)
    assert scene.gems == []
    assert scene.charge == 2
    played = set(scene.ctx.sound.played)
    assert played & {"chime", "sparkle", "twinkle"}


def test_a_run_of_gems_climbs_through_different_sounds(scene):
    for _ in range(4):
        scene.ctx.sound.played.clear()
        scene._collect(Gem(0, 0, 0, 0))
        scene.sound_wait = 0
    assert scene.combo == 4
    scene.combo_age = space.COMBO_GAP + 1
    scene._collect(Gem(0, 0, 0, 0))
    assert scene.combo == 1


def test_a_rush_of_gems_is_not_a_wall_of_noise(scene):
    scene.ctx.sound.played.clear()
    for _ in range(10):
        scene._collect(Gem(0, 0, 0, 0))
    assert len(scene.ctx.sound.played) == 1


def test_an_asteroid_touching_the_rocket_boings_and_bounces_off_spinning(scene, rumbles):
    r = rock(scene, scene.x + 90, scene.y)
    r.spin = 30.0
    scene.update(DT)
    assert "boing" in scene.ctx.sound.played
    assert scene.squash_timer > 0.9
    assert abs(scene.lean_v) > 100
    assert r.bounced > 0 and abs(r.spin) > 400 and r.vx > 200
    assert rumbles
    run(scene, 0.5)
    assert r.x > scene.x + 150


def test_a_bounced_asteroid_does_not_bump_again_at_once(scene):
    r = rock(scene, scene.x + 90, scene.y)
    scene.update(DT)
    scene.ctx.sound.played.clear()
    r.x, r.y = scene.x + 90, scene.y
    scene.update(DT)
    assert "boing" not in scene.ctx.sound.played


def test_nothing_is_ever_lost(scene):
    scene.charge = 3
    r = rock(scene, scene.x + 90, scene.y)
    scene.update(DT)
    assert scene.charge == 3  # a bump costs nothing
    assert r in scene.rocks


def test_asteroids_keep_coming_and_are_capped(bare):
    bare.spawn_in = 0.0
    run(bare, 20.0)
    assert 1 <= len(bare.rocks) <= ROCK_CAP
    assert {r.art for r in bare.rocks} <= {"asteroid_grey", "asteroid_brown", "asteroid_gold"}


def test_there_is_always_something_to_shoot_within_a_second_or_two(ctx):
    ctx.sound = SpySound()
    s = SpaceScene(ctx)
    assert len(s.rocks) >= 3  # a few from the very first frame
    s.rocks.clear()
    s.spawn_in = 0.0
    run(s, 2.0)
    assert len(s.rocks) >= 2


def test_asteroids_tumble_slowly_down_the_screen(bare):
    bare._spawn_rock()
    r = bare.rocks[0]
    y, a = r.y, r.angle
    run(bare, 1.0)
    assert r.y > y + 40
    assert r.angle != a


def test_only_one_gold_asteroid_at_a_time(ctx):
    ctx.sound = SpySound()
    s = SpaceScene(ctx)
    s.rocks.clear()
    ctx.rng.random = lambda: 0.0  # always rolls gold
    for _ in range(5):
        s._spawn_rock()
    assert sum(r.art == "asteroid_gold" for r in s.rocks) == 1


# the ring and the boost


def test_gems_light_the_ring_and_a_full_ring_starts_a_rainbow_boost(scene, rumbles):
    for _ in range(RING_LIGHTS - 1):
        scene._collect(Gem(0, 0, 0, 0))
    assert scene.charge == RING_LIGHTS - 1 and scene.boost == 0
    scene.ctx.sound.played.clear()
    scene._collect(Gem(0, 0, 0, 0))
    assert scene.boost == BOOST_SECONDS
    assert scene.charge == 0
    assert "whoosh" in scene.ctx.sound.played
    assert rumbles


def test_the_boost_speeds_the_stars_fires_a_fan_by_itself_then_ends(scene):
    scene.boost = BOOST_SECONDS
    scene.boost_fire = 0.0
    run(scene, 0.5)
    assert scene.flow > 2.0
    assert len(scene.bolts) >= 5
    assert len({round(b.vx) for b in scene.bolts}) >= 3  # a fan, not a line
    run(scene, BOOST_SECONDS)
    assert scene.boost == 0
    run(scene, 2.0)
    assert scene.flow == pytest.approx(1.0, abs=0.1)


def test_the_ring_starts_again_after_a_boost(scene):
    scene.charge = RING_LIGHTS - 1
    scene._collect(Gem(0, 0, 0, 0))
    run(scene, BOOST_SECONDS + 0.5)
    scene._collect(Gem(0, 0, 0, 0))
    assert scene.charge == 1


def test_the_boost_leaves_a_rainbow_trail(scene):
    scene.boost = BOOST_SECONDS
    run(scene, 0.5)
    assert len({p.colour for p in scene.trail}) >= 6


# the alien


def test_the_alien_flies_across_now_and_then_and_leaves(scene):
    scene.alien_in = 0.0
    scene.update(DT)
    assert scene.alien is not None
    run(scene, 12.0)
    assert scene.alien is None
    assert scene.alien_in > 0


def test_a_bolt_near_the_alien_makes_hearts_a_spin_and_gems(scene, rumbles):
    scene.alien = Alien(640.0, 150.0, 0.0)
    scene.handle(steer(0, 0))
    scene.x = 640.0
    scene.ctx.sound.played.clear()
    scene.bolts.append(space.Bolt(640.0, scene._alien_y(scene.alien) + 20, 0.0, -1000.0, "star", 2))
    scene.update(DT)
    assert scene.bolts == []
    assert scene.alien.spin >= 0
    assert len(scene.gems) == 3
    assert any(p.kind == "heart" for p in scene.burst)
    assert "giggle" in scene.ctx.sound.played


def test_bumping_the_alien_makes_both_giggle(scene):
    scene.alien = Alien(scene.x, scene.y - 120, 0.0)
    scene.ctx.sound.played.clear()
    scene.update(DT)
    assert scene.ctx.sound.played.count("giggle") == 1
    assert scene.alien.spin >= 0
    assert scene.squash_timer > 0


def test_the_alien_spin_ends_and_it_can_giggle_again_later(scene):
    scene.alien = Alien(100.0, 200.0, 0.0)
    scene._alien_happy(gems=0)
    run(scene, 1.5)
    assert scene.alien.spin == -1.0 and scene.alien.wait == 0.0


# dash and hyperspace


def test_a_direction_is_a_barrel_roll_dash(scene, rumbles):
    x0 = scene.x
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.roll == 0.0 and "swish" in scene.ctx.sound.played
    run(scene, 0.3)
    assert scene.x > x0 + 100
    w, _, _, _, _ = scene._ship_look()
    assert w != 8  # mid-roll the rocket is turning, not front on
    run(scene, 0.6)
    assert scene.roll == -1.0
    assert scene._ship_look()[0] == 8


def test_a_vertical_dash_goes_up_and_down(scene):
    y0 = scene.y
    scene.handle(Action(Kind.MOVE, dy=-1))
    run(scene, 0.3)
    assert scene.y < y0 - 100


def test_a_shake_is_hyperspace(scene, rumbles):
    for x in (200, 500, 800, 1100):
        rock(scene, x, 200)
    scene.ctx.sound.played.clear()
    scene.handle(Action(Kind.SHAKE, strength=1.0))
    assert scene.rocks == []
    assert len(scene.gems) >= 8
    assert "cheer" in scene.ctx.sound.played
    assert any(s >= 0.8 for s, _ in rumbles)
    assert scene.shake._left > 0
    run(scene, 0.4)
    assert scene.flow > 4.0  # the stars are streaking
    assert scene.surge >= 0
    run(scene, 3.0)
    assert scene.flow == pytest.approx(1.0, abs=0.1)
    assert scene.surge == -1.0


def test_the_stars_become_streaks_in_hyperspace(scene, screen):
    scene.draw(screen)
    assert not scene._streaks
    scene.handle(Action(Kind.SHAKE, strength=0.5))
    run(scene, 0.5)
    scene.draw(screen)
    assert scene._streaks
    heights = [s.get_height() for s in scene._streaks.values()]
    assert max(heights) >= 60


def test_a_shake_with_nothing_on_screen_still_does_something(scene):
    scene.handle(Action(Kind.SHAKE, strength=0.0))
    assert scene.hyper > 0 and scene.flow >= 1.0
    run(scene, 0.4)
    assert scene.flow > 2.0


# the camera


def test_waving_at_the_camera_fires_bolts(scene, cam):
    cells = list(range(10))
    for _ in range(12):
        scene.see(cam.frame, cells)
        run(scene, 0.1)
    assert scene.waves >= 3


def test_a_still_room_fires_nothing(scene, cam):
    scene.see(cam.frame, [1, 2])
    assert scene.waves == 0 and scene.bolts == []


def test_waving_is_paced(scene, cam):
    for _ in range(20):
        scene.see(cam.frame, list(range(10)))
    assert scene.waves == 1


# sky and pictures


def test_every_input_changes_the_picture(scene, screen):
    def snap():
        scene.draw(screen)
        return pygame.image.tobytes(screen, "RGB")

    run(scene, 0.5)
    base = snap()
    for action in (press(0), Action(Kind.MOVE, dx=-1), steer(1.0), Action(Kind.SHAKE, strength=1)):
        scene.handle(action)
        run(scene, 0.2)
        assert snap() != base
        base = snap()


def test_the_ship_picture_is_cached_by_lean_and_squash(bare, screen):
    bare.draw(screen)
    first = bare._ship_picture(8, 8, 0)
    assert bare._ship_picture(8, 8, 0) is first
    bare.ship_pics.new_frame()
    other = bare._ship_picture(10, 7, 2)
    assert other is not first
    assert len(bare.ship_pics) == 2


def test_turned_pictures_are_made_one_a_frame_and_a_near_one_is_lent(bare):
    pics = space.Pictures(10)
    made = []

    def build(n):
        def make():
            made.append(n)
            return pygame.Surface((8, 8), pygame.SRCALPHA)

        return make

    pics.get(("a", 0), build(0), lambda k: abs(k[1]))
    near = pics.get(("a", 5), build(5), lambda k: abs(k[1] - 5))
    assert made == [0]  # the second was lent the first, not built
    assert near is pics._items[("a", 0)]
    pics.new_frame()
    pics.get(("a", 5), build(5), lambda k: abs(k[1] - 5))
    assert made == [0, 5]


def test_the_caches_are_bounded(bare, screen):
    for qa in range(-30, 30):
        bare.ship_pics.new_frame()
        bare._ship_picture(8, 8, qa)
    assert len(bare.ship_pics) <= space.SHIP_CACHE
    for angle in range(0, 360, 5):
        bare.rock_pics.new_frame()
        bare._rock_picture(Rock(0, 0, 0, 0, 0, 0, "asteroid_grey", 135, float(angle), 0.0))
    assert len(bare.rock_pics) <= space.ROCK_CACHE


def test_the_alien_picture_spins_through_widths(scene):
    scene.alien = Alien(300.0, 200.0, 100.0)
    scene._alien_happy(gems=0)
    widths = set()
    for _ in range(50):
        scene.update(DT)
        scene.alien_pics.new_frame()
        widths.add(scene._alien_picture(scene.alien)[0].get_width())
    assert len(widths) >= 3


# caps and soak


def test_nothing_grows_without_bound_when_mashing(scene):
    for i in range(400):
        scene.handle(press(i))
        if i % 7 == 0:
            scene.handle(Action(Kind.SHAKE, strength=1))
        if i % 11 == 0:
            scene._spawn_gems(scene.x, scene.y - 100, 12)
        scene.update(DT)
    assert len(scene.bolts) <= BOLT_CAP
    assert len(scene.gems) <= GEM_CAP
    assert len(scene.rocks) <= ROCK_CAP
    assert len(scene.burst) <= PARTICLE_CAP
    assert len(scene.trail) <= TRAIL_CAP
    assert scene.object_count() < 600


def test_a_long_idle_run_stays_small_and_lively(ctx, screen):
    ctx.sound = SpySound()
    s = SpaceScene(ctx)
    for _ in range(60):
        run(s, 1.0)
        assert len(s.rocks) >= 1  # something to shoot, all the time
    s.draw(screen)
    assert s.object_count() < 300


def test_the_pilot_survives_a_flicker_of_faces(scene, screen):
    for i in range(60):
        scene.tracker.faces = [face(300 + i * 5, 300)] if i % 3 else []
        scene.update(DT)
        scene.draw(screen)
    assert scene.pilot_picture().get_size() == (PILOT_SIZE, PILOT_SIZE)


# regressions from review


def test_waving_fires_a_bolt_with_a_sound(scene, cam):
    scene.see(cam.frame, list(range(10)))
    assert len(scene.bolts) == 1
    assert scene.ctx.sound.played[-1] in ("pop", "twinkle")


def test_the_picture_caches_hold_every_reachable_turn():
    keys = 3 * 3 * round(360 / space.ROCK_ANGLE_STEP)
    assert space.ROCK_CACHE >= keys
    assert space.ALIEN_CACHE >= 17
    assert space.SHIP_CACHE >= 120


def test_steady_play_stops_building_pictures(scene, screen, monkeypatch):
    scene.rocks.clear()
    arts = ("asteroid_grey", "asteroid_brown", "asteroid_gold")
    for i in range(9):  # every art at every size, all spinning: the whole working set
        art, size = arts[i % 3], space.ROCK_SIZES[i // 3]
        scene.rocks.append(Rock(100 + i * 120, 100, 0.0, 0.0, 0.0, 0.0, art, size, 0.0, 200.0))
    scene.spawn_in = 99.0
    builds = []
    real = space.trimmed
    monkeypatch.setattr(space, "trimmed", lambda img: (builds.append(1), real(img))[1])

    def minute():
        builds.clear()
        for _ in range(round(8 / DT)):
            scene.update(DT)
            for r in scene.rocks:
                r.y = 100.0  # keep them on screen, spinning
            scene.draw(screen)
        return len(builds)

    minute()  # warm: every turn step of the rocks gets made once
    assert minute() <= 2


def test_the_pilot_shrinks_with_the_window(scene, screen):
    scene.roll = 0.08  # early in a barrel roll the rocket is narrower
    w, h, *_ = scene._ship_look()
    assert (abs(w), h) != (8, 8)
    pilot, shine = scene._pilot_looks(w, h)
    assert pilot.get_size() == shine.get_size()
    assert pilot.get_width() == PILOT_SIZE * abs(w) // 8
    assert pilot.get_height() == PILOT_SIZE * h // 8
    again, _ = scene._pilot_looks(w, h)
    assert again is pilot  # made once, not every frame


def test_an_unsquashed_pilot_is_drawn_as_made(scene):
    pilot, shine = scene._pilot_looks(8, 8)
    assert pilot is scene.pilot_picture() and shine is scene._shine
