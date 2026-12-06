import math

import pygame
import pytest

from arcade.app import App
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT
from arcade.games import GAMES
from arcade.games.fruit import (
    ANGLE_STEP,
    CUT_CACHE,
    CUT_STEPS,
    FRUIT_CAP,
    FRUIT_SIZE,
    FRUIT_SPRITE_CACHE,
    HALF_CAP,
    KINDS,
    PARTICLE_CAP,
    SPLAT_CAP,
    TUMBLE_CACHE,
    Fruit,
    FruitScene,
    FruitSprites,
    cut_fruit,
)
from arcade.input import Action, Kind
from arcade.motion import CELL_H, CELL_W
from arcade.scene import HEIGHT, WIDTH

STILL = bytes([100]) * (GRID_W * GRID_H)


def press(button=0):
    return Action(Kind.PRESS, button=button)


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


class FakeCamera:
    """Hands out queued frames, one per poll."""

    def __init__(self):
        self.frames = []
        self.started = 0
        self.stopped = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def poll(self):
        return self.frames.pop(0) if self.frames else None


def grid(*cells):
    data = bytearray(STILL)
    for gx, gy in cells:
        if 0 <= gx < GRID_W and 0 <= gy < GRID_H:  # a block at an edge is cut off by it
            data[gy * GRID_W + gx] = 220
    return bytes(data)


def frame(cells=(), colour=(40, 90, 60)):
    image = pygame.Surface((WIDTH, HEIGHT))
    image.fill(colour)
    return Frame(image, grid(*cells), b"", (0, 0))


def block(gx, gy, size=5):
    return [(gx + i, gy + j) for i in range(size) for j in range(size)]


def around(x, y, size=5):
    """A block of moving cells centred on a screen point."""
    return block(int(x / CELL_W) - size // 2, int(y / CELL_H) - size // 2, size)


def fruit_at(x, y, kind=0):
    """A fruit hanging still, old enough to be touched."""
    return Fruit(x, y, 0.0, 0.0, kind, 0.0, 0.0, age=1.0)


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def scene(ctx, cam):
    ctx.sound = SpySound()
    ctx.camera = cam
    s = FruitScene(ctx)
    s.toss_wait = 1e9  # nothing is tossed unless a test asks
    return s


@pytest.fixture
def bare(ctx):
    """The game with no camera and a spy for sound."""
    ctx.sound = SpySound()
    return FruitScene(ctx)


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def run(scene, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        scene.update(dt)


def test_is_registered_with_a_title_and_a_tune():
    info = next(g for g in GAMES if g.name == "fruit")
    assert info.tile == "tile_fruit"
    assert info.title == "Fruit Splash"
    assert info.factory is FruitScene
    assert info.music == "bouncy"


def test_every_art_name_is_in_the_manifest(ctx):
    for name, _, _ in KINDS:
        assert ctx.art.get(name).get_size() == (256, 256)
    assert ctx.art.get("fruit_background").get_size() == (WIDTH, HEIGHT)


# -- tossing -------------------------------------------------------------------------------


def test_it_starts_by_tossing_fruit_from_below_the_screen(bare):
    run(bare, 0.4)
    assert 2 <= len(bare.fruits) <= 3
    assert all(f.y > HEIGHT * 0.9 for f in bare.fruits)  # only just leaving the bottom edge


def test_a_toss_rises_to_the_upper_part_and_falls_back(bare):
    bare.fruits = []
    bare.toss_wait = 1e9
    bare._toss(1)
    f = bare.fruits[0]
    top = f.y
    for _ in range(300):
        bare.update(0.01)
        top = min(top, f.y)
    assert 0 < top < HEIGHT * 0.45  # peaks in the upper half, around the upper third
    assert 0 <= f.x <= WIDTH


def test_fruits_spin_slowly(bare):
    bare.fruits = []
    bare._toss(3)
    assert all(25 <= abs(f.spin) <= 80 for f in bare.fruits)


def test_fruit_nobody_touches_falls_away_and_is_tossed_again(bare):
    run(bare, 30.0)
    assert len(bare.fruits) >= 1  # always something up or on its way
    assert bare.halves == [] and bare.splats == []  # nothing was splashed


@pytest.mark.parametrize("seed", range(5))
def test_a_bare_scene_never_splashes_fruit_on_its_own(ctx, seed):
    ctx.rng.seed(seed)
    ctx.sound = SpySound()
    scene = FruitScene(ctx)
    run(scene, 5.0, dt=0.016)
    assert not scene._cursor_on()
    assert scene.halves == [] and scene.splats == []
    assert "splat" not in ctx.sound.played


def test_it_keeps_the_screen_lively_after_the_air_empties(bare):
    bare.fruits = []
    bare.toss_wait = 5.0
    run(bare, 0.5)
    assert bare.fruits  # an empty air is refilled almost at once


def test_never_more_than_six_fruits(bare):
    for _ in range(40):
        bare.handle(press())
        run(bare, 0.1)
        assert len(bare.fruits) <= FRUIT_CAP == 6


def test_a_toss_mixes_the_fruits(bare):
    bare.fruits = []
    bare._toss(3)
    assert len({f.kind for f in bare.fruits}) == 3


# -- the camera ----------------------------------------------------------------------------


def test_waving_through_a_fruit_splits_it_in_two_with_juice_and_a_splat(scene, cam):
    f = fruit_at(640, 300)
    scene.fruits = [f]
    show(scene, cam, frame(), frame(around(640, 300)))
    assert f not in scene.fruits
    assert len(scene.halves) == 2
    assert len(scene.splats) == 1
    assert len(scene.particles) >= 10
    assert scene.ctx.sound.played[0] == "splat"
    assert scene.shake._strength > 0  # a tiny shake


def test_the_halves_fly_apart_and_tumble(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(around(640, 300)))
    a, b = scene.halves
    assert a.side == -b.side
    assert (a.vx - b.vx) ** 2 + (a.vy - b.vy) ** 2 > 300**2
    assert a.spin != 0 and b.spin != 0
    run(scene, 0.3)
    assert abs(a.rot) > 10


def test_a_downward_wave_cuts_vertically_and_the_halves_part_left_and_right(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(around(640, 120)), frame(around(640, 300)))
    a, b = scene.halves
    assert a.cut == b.cut == CUT_STEPS // 2
    assert abs(a.vx - b.vx) > 2 * abs(a.vy - b.vy)


def test_a_sideways_wave_cuts_across_and_the_halves_part_up_and_down(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(around(440, 300)), frame(around(640, 300)))
    a, b = scene.halves
    assert a.cut == b.cut == 0
    assert abs(a.vy - b.vy) > 2 * abs(a.vx - b.vx)


def test_movement_elsewhere_leaves_a_fruit_alone(scene, cam):
    f = fruit_at(640, 300)
    scene.fruits = [f]
    show(scene, cam, frame(), frame(block(1, 1)))
    assert scene.fruits == [f] and scene.ctx.sound.played == []


def test_one_flickering_cell_does_not_splash_a_fruit(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame([(int(640 / CELL_W), int(300 / CELL_H))]))
    assert len(scene.fruits) == 1


def test_a_fruit_below_the_screen_or_just_launched_cannot_be_splashed(scene, cam):
    below = fruit_at(400, HEIGHT + 60)
    young = fruit_at(900, 300)
    young.age = 0.0
    waiting = fruit_at(200, 300)
    waiting.age = -0.5
    scene.fruits = [below, young, waiting]
    cells = around(400, HEIGHT - 40, 8) + around(900, 300) + around(200, 300)
    show(scene, cam, frame(), frame(cells))
    assert len(scene.fruits) == 3


def test_two_fruits_in_one_picture_make_one_splat_sound(scene, cam):
    scene.fruits = [fruit_at(500, 300), fruit_at(700, 300, 1)]
    show(scene, cam, frame(), frame(block(int(440 / CELL_W), int(240 / CELL_H), 12)))
    assert scene.fruits == []
    assert scene.ctx.sound.played.count("splat") == 1


def test_three_splashes_in_a_moment_earn_a_cheer_and_a_rainbow(scene, cam):
    scene.fruits = [fruit_at(300, 300), fruit_at(640, 300, 1), fruit_at(980, 300, 2)]
    show(scene, cam, frame(), frame(around(300, 300)))
    show(scene, cam, frame(around(640, 300)))
    assert "cheer" not in scene.ctx.sound.played
    before = len(scene.particles)
    show(scene, cam, frame(around(980, 300)))
    assert scene.ctx.sound.played.count("cheer") == 1
    assert len(scene.particles) - before > 18  # the juice plus a ring of rainbow drops


def test_slow_splashes_do_not_cheer(scene, cam):
    for x in (300, 640, 980):
        scene.fruits = [fruit_at(x, 300)]
        show(scene, cam, frame(), frame(around(x, 300)))
        run(scene, 1.3)
    assert "cheer" not in scene.ctx.sound.played


def test_a_still_room_makes_nothing(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(), frame())
    assert len(scene.halves) == 0 and scene.ctx.sound.played == []


def test_splat_marks_fade_and_go(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(around(640, 300)))
    assert len(scene.splats) == 1
    run(scene, 3.0)
    assert scene.splats == [] and scene.flashes == []


def test_halves_fall_out_of_sight_and_are_gone(scene, cam):
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(around(640, 300)))
    run(scene, 4.0)
    assert scene.halves == []


def test_the_camera_picture_is_the_background(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.draw(screen)
    assert screen.get_at((3, 3))[:3] == (10, 200, 30)


def test_a_camera_that_goes_silent_gives_way_to_the_orchard(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    for _ in range(round((VIDEO_TIMEOUT + 0.2) / 0.05)):
        scene.update(0.05)
    assert scene.video is None
    scene.draw(screen)
    assert screen.get_at((640, 20))[:3] != (10, 200, 30)
    scene.fruits = [fruit_at(640, 300)]
    show(scene, cam, frame(), frame(around(640, 300)))
    assert scene.video is not None and len(scene.halves) == 2  # it plays on when frames return


def test_the_camera_is_open_only_while_the_game_is_on_screen(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="fruit")
    assert (cam.started, cam.stopped) == (1, 0)
    app._to_menu()
    assert cam.stopped == 1
    app._launch("fruit")
    app.close()
    assert (cam.started, cam.stopped) == (2, 2)


def test_close_releases_the_camera(scene, cam):
    scene.close()
    assert cam.stopped == 1 and scene.video is None


# -- the controller ------------------------------------------------------------------------


def test_the_stick_moves_the_cursor_and_it_splashes_a_fruit_it_touches(scene):
    scene.cx, scene.cy = 300.0, 300.0
    f = fruit_at(520, 300)
    scene.fruits = [f]
    scene.handle(Action(Kind.STEER, x=1.0))
    run(scene, 0.4)
    assert scene.cx > 500
    assert f not in scene.fruits and len(scene.halves) == 2
    assert scene.ctx.sound.played[0] == "splat"


def test_the_cursor_stays_on_screen(scene):
    scene.handle(Action(Kind.STEER, x=1.0, y=1.0))
    run(scene, 4.0)
    assert 0 < scene.cx < WIDTH and 0 < scene.cy < HEIGHT
    scene.handle(Action(Kind.STEER, x=-1.0, y=-1.0))
    run(scene, 4.0)
    assert 0 < scene.cx < WIDTH and 0 < scene.cy < HEIGHT


def test_a_hover_over_nothing_splashes_nothing_and_makes_no_sound(scene):
    scene.handle(Action(Kind.STEER, x=0.5, y=0.2))
    run(scene, 0.5)
    assert scene.ctx.sound.played == []


def test_the_cursor_leaves_a_sparkle_trail(scene):
    scene.handle(Action(Kind.STEER, x=1.0))
    run(scene, 0.3)
    assert len(scene.particles) > 0


def test_a_press_tosses_three_fruits_with_a_whoosh_and_splashes_the_nearest(scene):
    near, far = fruit_at(WIDTH / 2 + 30, HEIGHT * 0.55), fruit_at(150, 150, 1)
    scene.fruits = [far, near]
    scene.handle(press())
    assert near not in scene.fruits and far in scene.fruits
    assert len(scene.fruits) == 1 + 3
    assert scene.ctx.sound.played == ["splat", "whoosh"]
    assert len(scene.halves) == 2 and len(scene.splats) == 1


def test_a_press_with_nothing_in_the_air_still_tosses_and_whooshes(scene):
    scene.handle(press())
    assert len(scene.fruits) == 3
    assert scene.ctx.sound.played == ["whoosh"]
    assert len(scene.particles) > 0


def test_a_press_when_the_air_is_full_still_does_something(scene):
    scene.fruits = [fruit_at(150 + 150 * i, 200, i) for i in range(FRUIT_CAP)]
    scene.handle(press())
    assert len(scene.fruits) <= FRUIT_CAP
    assert "whoosh" in scene.ctx.sound.played and len(scene.halves) == 2


def test_a_direction_jumps_the_cursor_one_step(scene):
    scene.cx, scene.cy = 600.0, 400.0
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.cx > 700 and scene.cy == 400.0
    assert scene.ctx.sound.played == ["swish"]
    assert len(scene.particles) > 0


def test_a_jump_splashes_a_fruit_it_passes_over(scene):
    scene.cx, scene.cy = 400.0, 300.0
    scene.fruits = [fruit_at(480, 300)]
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.fruits == [] and scene.ctx.sound.played == ["splat"]


def test_a_shake_splashes_every_fruit_on_screen_at_once(scene):
    scene.fruits = [fruit_at(200 + 200 * i, 250, i) for i in range(5)]
    below = fruit_at(640, HEIGHT + 80, 6)
    scene.fruits.append(below)
    scene.handle(Action(Kind.SHAKE, strength=1.0))
    assert scene.fruits == [below]
    assert len(scene.halves) == 10  # five fruits make ten halves
    assert len(scene.splats) == 5
    assert scene.ctx.sound.played.count("cheer") == 1
    assert scene.shake._strength >= 9


def test_a_shake_with_nothing_in_the_air_still_bursts_and_cheers(scene):
    scene.handle(Action(Kind.SHAKE, strength=0.5))
    assert scene.ctx.sound.played[-1] == "cheer"
    assert len(scene.particles) > 0


def test_after_a_shake_fresh_fruit_is_tossed_soon(bare):
    run(bare, 0.5)
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    most = 0
    for _ in range(100):
        bare.update(0.02)
        most = max(most, len(bare.fruits))  # the star may splash some as they pass it
    assert most >= 2


def test_settle_stops_a_held_stick(scene):
    scene.handle(Action(Kind.STEER, x=1.0, y=-1.0))
    run(scene, 0.2)
    scene.settle()
    x, y = scene.cx, scene.cy
    run(scene, 0.5)
    assert (scene.cx, scene.cy) == (x, y)


def test_a_hidden_cursor_splashes_nothing_and_input_brings_it_back(scene):
    scene.cursor_timer = 0.0
    assert not scene._cursor_on()
    scene.fruits = [fruit_at(scene.cx, scene.cy)]
    run(scene, 0.1)
    assert len(scene.fruits) == 1
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene._cursor_on()


# -- caps and bounds -----------------------------------------------------------------------


def test_mashing_never_breaks_a_cap(bare):
    for i in range(300):
        bare.handle(press())
        bare.handle(Action(Kind.STEER, x=math.sin(i / 7), y=math.cos(i / 5)))
        if i % 25 == 0:
            bare.handle(Action(Kind.SHAKE, strength=1.0))
        bare.update(0.016)
        assert len(bare.fruits) <= FRUIT_CAP
        assert len(bare.halves) <= HALF_CAP
        assert len(bare.splats) <= SPLAT_CAP
        assert len(bare.particles) <= PARTICLE_CAP
        assert len(bare.flashes) <= 2


def test_object_count_counts_everything_alive(scene):
    assert scene.object_count() == 0
    scene.fruits = [fruit_at(640, 300)]
    scene.handle(Action(Kind.SHAKE, strength=0.5))
    assert scene.object_count() == (
        len(scene.fruits) + len(scene.halves) + len(scene.splats) + len(scene.flashes)
        + len(scene.particles)
    )  # fmt: skip
    assert scene.object_count() > 10


def test_a_long_game_stays_a_steady_size(bare):
    biggest = 0
    for i in range(1500):
        if i % 40 == 0:
            bare.handle(press())
        bare.update(0.02)
        biggest = max(biggest, bare.object_count())
    assert biggest < FRUIT_CAP + HALF_CAP + SPLAT_CAP + 2 + PARTICLE_CAP


# -- pictures ------------------------------------------------------------------------------


def test_cutting_a_fruit_gives_two_halves_that_make_up_the_whole(ctx):
    src = pygame.transform.smoothscale(ctx.art.get("fruit_watermelon"), (FRUIT_SIZE, FRUIT_SIZE))
    (a, off_a), (b, off_b) = cut_fruit(src, 3, (200, 20, 20))
    area_a = pygame.mask.from_surface(a, 8).count()
    area_b = pygame.mask.from_surface(b, 8).count()
    whole = pygame.mask.from_surface(src, 8).count()
    assert abs(area_a + area_b - whole) < whole * 0.05
    assert off_a != off_b  # they sit on opposite sides of the cut


def test_the_cut_face_is_painted_the_fruits_flat_inner_colour():
    src = pygame.Surface((FRUIT_SIZE, FRUIT_SIZE), pygame.SRCALPHA)
    pygame.draw.circle(src, (30, 160, 40, 255), src.get_rect().center, FRUIT_SIZE // 2 - 2)
    inner = (230, 40, 60)
    (a, _), (b, _) = cut_fruit(src, 0, inner)  # a horizontal cut
    for half in (a, b):
        rect = half.get_rect()
        probe = half.get_at((rect.centerx, rect.centery))
        assert probe[3] == 255
        assert all(abs(p - c) <= 2 for p, c in zip(probe[:3], inner, strict=True))  # not rind


def test_the_halves_are_made_once_per_fruit_and_cut(ctx):
    sprites = FruitSprites(ctx.art)
    a = sprites.half(0, 5, 1, 0.0)
    b = sprites.half(0, 5, 1, 0.0)
    assert a[0] is b[0]
    assert sprites.half(0, 5, -1, 0.0)[0] is not a[0]
    assert sprites.half(0, 6, 1, 0.0)[0] is not a[0]
    assert sprites.whole(0, 2) is sprites.whole(0, 2)


def test_a_turned_half_is_made_once_per_angle_step(ctx):
    sprites = FruitSprites(ctx.art)
    one = sprites.half(1, 4, 1, 41.0)[0]
    two = sprites.half(1, 4, 1, 39.0)[0]  # both round to the same 45 degree step
    assert one is two
    assert sprites.half(1, 4, 1, 60.0)[0] is not one


def test_the_picture_caches_are_bounded(ctx):
    sprites = FruitSprites(ctx.art)
    for kind in range(len(KINDS)):
        for step in range(360 // ANGLE_STEP):
            sprites.whole(kind, step)
            for cut in range(CUT_STEPS):
                sprites.half(kind, cut, 1, step * ANGLE_STEP)
                sprites.half(kind, cut, -1, step * ANGLE_STEP)
    assert len(sprites._turned) <= FRUIT_SPRITE_CACHE
    assert len(sprites._cuts) <= CUT_CACHE
    assert len(sprites._tumbled) <= TUMBLE_CACHE


def test_a_turned_fruit_is_cut_along_the_motion_as_seen_on_screen(scene, cam):
    # The fruit is turned a quarter, so the cut stored on the upright fruit is a quarter off,
    # yet a sideways wave must still part the halves up and down on the screen.
    f = fruit_at(640, 300)
    f.angle = 90.0
    scene.fruits = [f]
    show(scene, cam, frame(), frame(around(440, 300)), frame(around(640, 300)))
    a, b = scene.halves
    assert a.cut == CUT_STEPS // 2  # a horizontal cut on the screen is vertical on the fruit
    assert a.rot == pytest.approx(90.0, abs=3.0)  # it starts from the fruit's own angle
    assert abs(a.vy - b.vy) > 2 * abs(a.vx - b.vx)


# -- drawing -------------------------------------------------------------------------------


def test_the_orchard_shows_when_there_is_no_camera(bare, screen):
    bare.draw(screen)
    orchard = bare.ctx.art.get("fruit_background").get_at((640, 20))[:3]
    assert screen.get_at((640, 20))[:3] == orchard


def test_drawing_works_in_both_modes_in_every_state(ctx, cam, screen):
    ctx.sound = SpySound()
    for camera in (None, cam):
        ctx.camera = camera
        s = FruitScene(ctx)
        for i in range(120):
            if camera is not None and i % 2 == 0:
                cam.frames.append(frame(around(300 + 8 * i, 300 + 2 * i, 6)))
            if i == 20:
                s.handle(press())
            if i == 40:
                s.handle(Action(Kind.STEER, x=0.8, y=-0.4))
            if i == 70:
                s.handle(Action(Kind.SHAKE, strength=1.0))
            if i == 90:
                s.handle(Action(Kind.MOVE, dy=1))
            s.update(0.03)
            s.draw(screen)
        s.close()


def test_a_splash_changes_the_picture(ctx, screen):
    ctx.sound = SpySound()
    a, b = FruitScene(ctx), FruitScene(ctx)
    for s in (a, b):
        s.toss_wait = 1e9
        s.fruits = [fruit_at(640, 300)]
    b.handle(Action(Kind.SHAKE, strength=1.0))
    shots = []
    for s in (a, b):
        s.update(0.2)
        s.draw(screen)
        shots.append(pygame.image.tobytes(screen, "RGB"))
    assert shots[0] != shots[1]


def test_a_drawn_fruit_is_not_turned_again_every_frame(bare, screen, monkeypatch):
    bare.toss_wait = 1e9
    bare.fruits = [Fruit(640, 300, 0, 0, 3, 90.0, 0.0, age=1.0)]
    bare.draw(screen)  # the picture for this angle is made here
    calls = []
    original = pygame.transform.rotozoom

    def spy(*args, **kw):
        calls.append(1)
        return original(*args, **kw)

    monkeypatch.setattr(pygame.transform, "rotozoom", spy)
    for _ in range(5):
        bare.draw(screen)
    assert calls == []
