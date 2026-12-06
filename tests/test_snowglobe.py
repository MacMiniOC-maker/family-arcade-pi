import random

import pygame
import pytest

from arcade.app import App
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT
from arcade.games import GAMES
from arcade.games.snowglobe import (
    AMBIENT,
    CAP,
    COLS,
    FLAKE_CAP,
    FLOOR,
    GLITTER_SECONDS,
    LIGHTS,
    MOTION_SPARKS,
    PARTICLE_CAP,
    Flake,
    SnowGlobeScene,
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
        data[gy * GRID_W + gx] = 220
    return bytes(data)


def frame(cells=(), colour=(40, 90, 60)):
    image = pygame.Surface((WIDTH, HEIGHT))
    image.fill(colour)
    return Frame(image, grid(*cells), b"", (0, 0))


def block(gx, gy, size=3):
    return [(gx + i, gy + j) for i in range(size) for j in range(size)]


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def scene(ctx, cam):
    ctx.sound = SpySound()
    ctx.camera = cam
    return SnowGlobeScene(ctx)


@pytest.fixture
def bare(ctx):
    """The game with no camera at all."""
    ctx.sound = SpySound()
    return SnowGlobeScene(ctx)


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def run(scene, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        scene.update(dt)


def lone_flake(x, y, vy=0.0, **kw):
    return Flake(x, y, 0.0, vy, 1, 0, 0.0, 50.0, 0.0, age=1.0, **kw)


def mean_speed(scene):
    return sum(abs(f.vx) + abs(f.vy) for f in scene.flakes) / len(scene.flakes)


def test_is_registered_with_a_title():
    game = next(g for g in GAMES if g.name == "snowglobe")
    assert game.tile == "tile_snowglobe"
    assert game.title == "Snow Globe"
    assert game.factory is SnowGlobeScene


def test_the_camera_is_open_only_while_the_game_is_on_screen(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="snowglobe")
    assert (cam.started, cam.stopped) == (1, 0)
    app._to_menu()
    assert cam.stopped == 1
    app._launch("snowglobe")
    app.close()
    assert (cam.started, cam.stopped) == (2, 2)


def test_it_starts_with_falling_snow_and_a_low_bank(bare):
    assert len(bare.flakes) == AMBIENT
    assert {f.size for f in bare.flakes} == {0, 1, 2}
    assert len({f.tone for f in bare.flakes}) > 2
    assert any(f.sparkle for f in bare.flakes)
    assert all(FLOOR <= h <= CAP for h in bare.heights)
    assert len(bare.heights) == COLS


def test_snow_falls_and_the_bank_builds_up_but_stays_low(bare):
    start = sum(bare.heights)
    run(bare, 20)
    assert sum(bare.heights) > start * 1.2
    run(bare, 400, dt=0.05)
    assert max(bare.heights) <= CAP
    assert sum(bare.heights) / COLS < CAP * 0.8  # it sinks, so it never fills the globe
    assert len(bare.flakes) == AMBIENT


def test_a_flake_that_lands_joins_the_bank(bare):
    bare.flakes = [lone_flake(WIDTH / 2, HEIGHT - 5, vy=60.0)]
    col = int(WIDTH / 2 / (WIDTH / COLS))
    before = bare.heights[col]
    bare.update(0.02)
    assert bare.heights[col] > before
    assert bare.flakes[0].y < 0  # an ambient flake starts again from the top


def test_an_extra_flake_melts_into_the_bank_when_it_lands(bare):
    bare.flakes = [lone_flake(WIDTH / 2, HEIGHT - 5, vy=60.0, extra=True)]
    bare.update(0.02)
    assert bare.flakes == []


def test_tilting_slides_the_snow_and_the_bank_sideways(bare):
    bare.flakes = []
    bare.handle(Action(Kind.STEER, x=1.0))
    left, right = sum(bare.heights[: COLS // 2]), sum(bare.heights[COLS // 2 :])
    for _ in range(100):
        bare.update(0.02)
    assert sum(bare.heights[COLS // 2 :]) - right > sum(bare.heights[: COLS // 2]) - left
    assert bare.heights[-1] > bare.heights[0]
    bare.flakes = [lone_flake(WIDTH / 2, 100.0)]
    run(bare, 1.0)
    assert bare.flakes[0].x > WIDTH / 2 + 60  # falls at an angle


def test_tilting_the_other_way_slides_left(bare):
    bare.flakes = [lone_flake(WIDTH / 2, 100.0)]
    bare.handle(Action(Kind.STEER, x=-1.0))
    run(bare, 1.0)
    assert bare.flakes[0].x < WIDTH / 2 - 60


def test_tipping_forward_or_back_changes_how_fast_snow_falls(bare):
    fast, slow = lone_flake(300, 100.0), lone_flake(300, 100.0)
    bare.flakes = [fast]
    bare.handle(Action(Kind.STEER, y=1.0))
    run(bare, 1.0)
    bare.flakes = [slow]
    slow.y = 100.0
    bare.handle(Action(Kind.STEER, y=-1.0))
    run(bare, 1.0)
    assert fast.y > slow.y or fast.vy > slow.vy


def test_settle_stops_the_tilt(bare):
    bare.handle(Action(Kind.STEER, x=1.0, y=1.0))
    bare.settle()
    assert (bare.tilt_x, bare.tilt_y) == (0.0, 0.0)
    bare.flakes = [lone_flake(WIDTH / 2, 100.0)]
    run(bare, 3)
    assert abs(bare.flakes[0].x - WIDTH / 2) < 80  # only the gentle sway is left


@pytest.mark.parametrize("strength", [0.3, 1.0])
def test_a_shake_throws_the_snow_around_and_it_drifts_back_down(bare, strength):
    run(bare, 10)
    calm = mean_speed(bare)
    bare.handle(Action(Kind.SHAKE, strength=strength))
    assert mean_speed(bare) > calm * 3
    assert "jingle" in bare.ctx.sound.played
    assert bare.shake.offset() == (0, 0)  # the jolt shows from the next update
    bare.update(0.02)
    run(bare, 1.0)
    assert bare.swirl > 0
    run(bare, 12)
    assert mean_speed(bare) < calm * 2
    assert bare.swirl == 0


def on_screen(scene):
    return sum(1 for f in scene.flakes if 0 <= f.y <= HEIGHT) / len(scene.flakes)


def test_a_shake_keeps_the_snow_on_screen(bare):
    run(bare, 10)
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    for _ in range(190):
        bare.update(1 / 60)
        assert on_screen(bare) > 0.8


def test_shaking_non_stop_never_empties_the_globe(bare):
    run(bare, 10)
    for step in range(300):  # five seconds, a shake every 0.35 s
        if step % 21 == 0:
            bare.handle(Action(Kind.SHAKE, strength=1.0))
        bare.update(1 / 60)
        assert on_screen(bare) > 0.6


def test_a_harder_shake_throws_harder(ctx):
    speeds = []
    for strength in (0.2, 1.0):
        ctx.rng = random.Random(5)
        scene = SnowGlobeScene(ctx)
        scene.handle(Action(Kind.SHAKE, strength=strength))
        speeds.append(mean_speed(scene))
    assert speeds[1] > speeds[0] * 1.5


def test_a_shake_gives_a_small_screen_shake(bare, screen):
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    offsets = set()
    for _ in range(10):
        bare.update(0.016)
        offsets.add(bare.shake.offset())
        bare.draw(screen)
    assert len(offsets) > 1


def test_a_shake_lifts_snow_out_of_the_bank(bare):
    run(bare, 30)
    before = sum(bare.heights)
    count = len(bare.flakes)
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    assert sum(bare.heights) < before
    assert len(bare.flakes) > count
    assert sum(1 for f in bare.flakes if f.extra) > 20


def test_an_empty_shake_still_does_something(bare):
    bare.handle(Action(Kind.SHAKE, strength=0.0))
    assert "jingle" in bare.ctx.sound.played
    assert bare.swirl > 0


def test_a_press_puffs_in_extra_flakes_with_a_twinkle(bare):
    before = len(bare.flakes)
    bare.handle(press(0))
    assert len(bare.flakes) > before
    assert all(f.y < 0 for f in bare.flakes if f.extra)
    assert bare.ctx.sound.played == ["twinkle"]
    assert len(bare.particles) > 0


def test_the_glitter_button_makes_coloured_flakes_for_a_few_seconds(bare, screen):
    bare.handle(press(1))
    glitter = [f for f in bare.flakes if f.glit >= 0]
    assert len(glitter) > 20
    assert {f.glit for f in glitter} == {0, 1, 2}
    assert bare.glitter == GLITTER_SECONDS
    bare.draw(screen)
    run(bare, GLITTER_SECONDS + 0.5)
    assert all(f.glit < 0 for f in bare.flakes)


def test_the_lights_button_starts_a_blinking_sequence(bare):
    bare.handle(press(2))
    quiet = [bare._light_level(i) for i in range(LIGHTS)]
    levels = []
    for _ in range(40):
        bare.update(0.02)
        levels.append([bare._light_level(i) for i in range(LIGHTS)])
    brightest = [max(row) for row in levels]
    assert max(brightest) > 0.9
    order = [row.index(max(row)) for row in levels if max(row) > 0.9]
    assert order == sorted(order)  # the pulse travels along the string
    assert max(max(row) for row in levels) > max(quiet)
    run(bare, 3)
    assert bare.wave < -50


def test_every_button_number_adds_snow(bare):
    for button in range(8):
        before = len(bare.flakes)
        bare.update(0.02)
        bare.handle(press(button))
        assert len(bare.flakes) > before or len(bare.flakes) == FLAKE_CAP


def test_a_direction_blows_a_gust_that_way(bare):
    bare.flakes = [lone_flake(300, 300), lone_flake(900, 300)]
    bare.handle(Action(Kind.MOVE, dx=1))
    assert all(f.vx > 200 for f in bare.flakes)
    assert bare.ctx.sound.played == ["whoosh"]
    assert len(bare.particles) > 0
    bare.flakes = [lone_flake(300, 300)]
    bare.handle(Action(Kind.MOVE, dx=-1))
    assert bare.flakes[0].vx < 0
    bare.handle(Action(Kind.MOVE, dy=1))
    assert bare.flakes[0].vy > 200


def test_a_gust_pushes_the_bank_a_little_too(bare):
    bare.flakes = []
    right = sum(bare.heights[COLS // 2 :])
    bare.handle(Action(Kind.MOVE, dx=1))
    run(bare, 0.8)
    assert sum(bare.heights[COLS // 2 :]) > right


def test_the_flake_cap_holds_when_mashing_and_shaking(bare):
    for i in range(300):
        bare.handle(press(i))
        if i % 7 == 0:
            bare.handle(Action(Kind.SHAKE, strength=1.0))
        if i % 11 == 0:
            bare.handle(Action(Kind.MOVE, dx=1))
        bare.update(0.01)
        assert len(bare.flakes) <= FLAKE_CAP
        assert len(bare.particles) <= PARTICLE_CAP
        assert max(bare.heights) <= CAP
        assert min(bare.heights) >= FLOOR - 1e-6
    assert bare.object_count() == len(bare.flakes) + len(bare.particles)


def test_extra_flakes_and_sparkles_all_go_away(bare):
    for button in range(4):
        bare.handle(press(button))
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    run(bare, 60)
    assert len(bare.flakes) == AMBIENT
    assert bare.particles == []


def test_a_long_pause_does_not_fling_the_snow(bare):
    bare.update(5.0)
    assert all(-100 < f.y < HEIGHT + 50 for f in bare.flakes)


def test_a_wave_in_front_of_the_camera_clears_a_path(scene, cam):
    scene.flakes = [
        lone_flake(11.5 * CELL_W, 6.5 * CELL_H),
        lone_flake(30.5 * CELL_W, 15.5 * CELL_H),
    ]
    near, far = scene.flakes
    show(scene, cam, frame(), frame(block(10, 5)))
    assert abs(near.vx) + abs(near.vy) > 150
    assert abs(far.vx) < 50
    assert far.vy < 10
    assert "swish" in scene.ctx.sound.played


def test_flakes_are_pushed_away_from_the_movement(scene, cam):
    flake = lone_flake(10.1 * CELL_W, 5.1 * CELL_H)
    scene.flakes = [
        flake,
        lone_flake(12.9 * CELL_W, 7.9 * CELL_H),
        lone_flake(11.5 * CELL_W, 6.5 * CELL_H),
    ]
    show(scene, cam, frame(), frame(block(10, 5)))
    assert flake.vx < 0 or flake.vy < 0
    assert scene.flakes[1].vx > 0 or scene.flakes[1].vy > 0


def test_a_still_room_makes_nothing(scene, cam):
    scene.flakes = [lone_flake(300, 300)]
    show(scene, cam, frame(), frame(), frame())
    assert scene.flakes[0].vx == 0 and scene.flakes[0].vy < 10  # only the gentle fall
    assert scene.ctx.sound.played == []


def test_movement_sparkles_are_few_and_the_swish_does_not_repeat(scene, cam):
    half = [(x, y) for x in range(GRID_W // 2) for y in range(GRID_H)]
    show(scene, cam, frame(), frame(half))
    assert 0 < len(scene.particles) <= MOTION_SPARKS
    show(scene, cam, frame(), frame(half))
    assert scene.ctx.sound.played.count("swish") == 1


def test_the_camera_picture_is_the_background(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.flakes = []
    scene.particles.clear()
    scene.draw(screen)
    assert screen.get_at((640, 300))[:3] == (10, 200, 30)


def test_a_camera_that_goes_silent_gives_way_to_the_night(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    run(scene, VIDEO_TIMEOUT + 0.3, dt=0.05)
    assert scene.video is None
    scene.draw(screen)
    assert screen.get_at((20, 300))[:3] != (10, 200, 30)
    show(scene, cam, frame(), frame(block(10, 5)))
    assert scene.video is not None


def test_without_a_camera_it_draws_a_winter_night(bare, screen):
    assert bare.camera is None
    run(bare, 2)
    bare.draw(screen)
    top, hill = screen.get_at((3, 200)), screen.get_at((3, 560))
    assert sum(top[:3]) < 200 < sum(hill[:3])  # dark sky above, pale snowy hills below
    warm = [
        tuple(screen.get_at((x, y)))[:3] for x in range(780, 980, 4) for y in range(450, 590, 4)
    ]
    assert any(r > 200 and g > 150 and b < 160 for r, g, b in warm)  # the cabin window glows
    spots = {
        tuple(screen.get_at((x, y)))[:3] for x in range(0, WIDTH, 40) for y in range(0, HEIGHT, 40)
    }
    assert len(spots) > 25


def test_the_night_is_drawn_once_and_kept(bare, screen):
    bare.draw(screen)
    first = bare._night
    bare.draw(screen)
    assert bare._night is first


def test_drawing_works_in_both_modes_through_every_input(scene, cam, bare, screen):
    for s in (scene, bare):
        if s is scene:
            show(s, cam, frame())
        for button in range(4):
            s.handle(press(button))
        s.handle(Action(Kind.SHAKE, strength=1.0))
        s.handle(Action(Kind.MOVE, dx=-1))
        s.handle(Action(Kind.STEER, x=0.7, y=-0.4))
        for _ in range(120):
            s.update(0.02)
            s.draw(screen)
        assert len(s._sprites) > 8
        assert len(s._sprites) < 200


def test_the_bank_is_drawn_as_snow_along_the_bottom(bare, screen):
    run(bare, 5)
    bare.flakes = []
    bare.draw(screen)
    assert screen.get_at((640, HEIGHT - 3))[:3] == (247, 251, 255)
    assert screen.get_at((640, HEIGHT - int(CAP) - 40))[:3] != (247, 251, 255)


def test_the_glass_shine_sits_near_the_top_corners(bare, screen):
    bare.flakes = []
    bare.draw(screen)
    plain = pygame.Surface((WIDTH, HEIGHT))
    plain.blit(bare._night, (0, 0))
    changed = [
        (x, y)
        for x in range(0, WIDTH, 6)
        for y in range(120, 280, 6)
        if screen.get_at((x, y))[:3] != plain.get_at((x, y))[:3]
    ]
    assert any(x < 300 for x, _ in changed) and any(x > WIDTH - 300 for x, _ in changed)


def test_fairy_lights_pop_in_then_twinkle(bare, screen):
    bare.draw(screen)  # the first picture, with every bulb still tiny
    tiny = [bare._sprites.get("bulb", c, 30 * 0.1).get_width() for c in range(4)]
    run(bare, 2)
    bare.draw(screen)
    grown = bare._sprites.get("bulb", 0, 30).get_width()
    assert grown > max(tiny)
    levels = set()
    for _ in range(20):
        run(bare, 0.3)
        levels.add(round(bare._light_level(3), 2))
    assert len(levels) > 5
    assert all(0.0 <= v <= 1.0 for v in levels)
