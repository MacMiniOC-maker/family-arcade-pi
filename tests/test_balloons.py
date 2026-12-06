import math

import pygame
import pytest

from arcade.__main__ import ASSETS
from arcade.app import App
from arcade.art import Art
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT
from arcade.games import GAMES
from arcade.games.balloons import (
    BALLOON_COUNT,
    BALLOON_SPRITE_CACHE,
    BAT_COOLDOWN,
    BAT_VY,
    BATTABLE_AGE,
    FULL_H,
    FULL_W,
    PALETTE,
    PARTICLE_CAP,
    RESPAWN_SECONDS,
    SCALES,
    Balloon,
    BalloonSprites,
    BalloonsScene,
)
from arcade.input import Action, Kind
from arcade.motion import CELL_H, CELL_W
from arcade.scene import HEIGHT, WIDTH
from arcade.sprites import RAINBOW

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
    """A still picture with the given (column, row) cells much brighter."""
    data = bytearray(STILL)
    for gx, gy in cells:
        data[gy * GRID_W + gx] = 220
    return bytes(data)


def frame(cells=(), colour=(40, 90, 60)):
    image = pygame.Surface((WIDTH, HEIGHT))
    image.fill(colour)
    return Frame(image, grid(*cells), b"", (0, 0))


def block(gx, gy, size=5):
    return [(gx + i, gy + j) for i in range(size) for j in range(size)]


def balloon_at(x, y, stage=2, colour=0, drift=0.0):
    """A full-grown balloon that does not sway or sink, ready to be batted."""
    s = SCALES[stage]
    return Balloon(x, y, 0.0, 0.0, colour, drift, 0.0, 1.0, 0.0, stage, s, s, age=BATTABLE_AGE + 1)


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def scene(ctx, cam):
    ctx.sound = SpySound()
    ctx.camera = cam
    s = BalloonsScene(ctx)
    s.balloons.clear()
    s.idle_bump = 1e9  # frames arrive only when a test sends them; keep the self-bumps out
    return s


@pytest.fixture
def bare(ctx):
    """The game with no camera and a spy for sound, balloons as the game made them."""
    ctx.sound = SpySound()
    return BalloonsScene(ctx)


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def run(scene, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        scene.update(dt)


def test_is_registered_with_a_title():
    info = next(g for g in GAMES if g.name == "balloons")
    assert info.tile == "tile_balloons"
    assert info.title == "Balloon Party"
    assert info.factory is BalloonsScene


def test_the_camera_is_open_only_while_the_game_is_on_screen(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="balloons")
    assert (cam.started, cam.stopped) == (1, 0)
    app._to_menu()
    assert cam.stopped == 1
    app._launch("balloons")
    app.close()
    assert (cam.started, cam.stopped) == (2, 2)


def test_it_starts_with_seven_different_balloons_that_pop_in(bare):
    assert len(bare.balloons) == BALLOON_COUNT == 7
    assert len({b.colour for b in bare.balloons}) == BALLOON_COUNT
    assert all(0 <= b.colour < len(PALETTE) for b in bare.balloons)
    assert all(b.stage >= 1 for b in bare.balloons)  # a shake always has something to pop
    assert all(bare.scale(b) == pytest.approx(0.0) for b in bare.balloons)  # they spring in
    run(bare, 1.5)
    assert all(abs(bare.scale(b) - SCALES[b.stage]) < 1e-6 for b in bare.balloons)


def test_a_new_balloon_overshoots_its_size_as_it_springs_in(bare):
    b = bare.balloons[0]
    seen = []
    for _ in range(40):
        bare.update(0.01)
        seen.append(bare.scale(b))
    assert max(seen) > SCALES[b.stage] * 1.02  # ease_out_back overshoots, then settles


# -- the camera ----------------------------------------------------------------------------


def test_waving_through_a_balloon_bats_it_up_and_away(scene, cam):
    b = balloon_at(700, 400)
    scene.balloons = [b]
    # The movement is a block just left of the balloon, so it flies right and up.
    gx, gy = int(520 / CELL_W), int(380 / CELL_H)
    show(scene, cam, frame(), frame(block(gx, gy, 8)))
    assert b.vy <= -BAT_VY
    assert b.vx > 0
    assert b.squash > 0 and b.flash > 0
    assert scene.ctx.sound.played[0] in ("bounce", "boing")
    assert len(scene.particles) > 0


def test_a_bat_away_from_the_right_sends_the_balloon_left(scene, cam):
    b = balloon_at(500, 400)
    scene.balloons = [b]
    gx, gy = int(480 / CELL_W), int(320 / CELL_H)
    show(scene, cam, frame(), frame(block(gx, gy, 5)))  # the hand is on its right side
    assert b.vx < 0 and b.vy < 0


def test_movement_elsewhere_leaves_a_balloon_alone(scene, cam):
    b = balloon_at(700, 400)
    scene.balloons = [b]
    show(scene, cam, frame(), frame(block(1, 1)))
    assert b.vy == 0 and scene.ctx.sound.played == []


def test_one_flickering_cell_does_not_bat_a_balloon(scene, cam):
    b = balloon_at(700, 400)
    scene.balloons = [b]
    show(scene, cam, frame(), frame([(int(700 / CELL_W), int(400 / CELL_H))]))
    assert b.vy == 0


def test_a_balloon_cannot_be_batted_twice_in_a_row(scene, cam):
    b = balloon_at(700, 400)
    scene.balloons = [b]
    cells = block(int(520 / CELL_W), int(380 / CELL_H), 8)
    show(scene, cam, frame(), frame(cells))
    b.vy = 0.0
    show(scene, cam, frame(), frame(cells))
    assert b.vy == 0.0  # still cooling down
    b.bat_wait = 0.0
    show(scene, cam, frame(), frame(cells))
    assert b.vy < 0
    assert BAT_COOLDOWN > 0


def test_a_balloon_still_springing_in_cannot_be_batted(scene, cam):
    b = balloon_at(700, 400)
    b.age = 0.0
    scene.balloons = [b]
    show(scene, cam, frame(), frame(block(int(520 / CELL_W), int(380 / CELL_H), 8)))
    assert b.vy == 0


def test_two_balloons_batted_at_once_make_one_sound(scene, cam):
    scene.balloons = [balloon_at(620, 400), balloon_at(780, 400, colour=1)]
    show(scene, cam, frame(), frame(block(int(520 / CELL_W), int(280 / CELL_H), 10)))
    assert all(b.vy < 0 for b in scene.balloons)
    assert len(scene.ctx.sound.played) == 1


def test_a_batted_balloon_comes_back_down_and_keeps_drifting(scene, cam):
    b = balloon_at(700, 400, drift=40.0)
    scene.balloons = [b]
    show(scene, cam, frame(), frame(block(int(520 / CELL_W), int(380 / CELL_H), 8)))
    run(scene, 0.3)
    assert b.y < 400  # it flew up
    run(scene, 8.0)
    assert b.vy > 0  # and it sinks again


def test_a_still_room_makes_nothing(scene, cam):
    scene.balloons = [balloon_at(700, 400)]
    show(scene, cam, frame(), frame(), frame())
    assert scene.particles == []
    assert scene.ctx.sound.played == []


def test_the_camera_picture_is_the_background(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.draw(screen)
    assert screen.get_at((3, 3))[:3] == (10, 200, 30)


def test_a_camera_that_goes_silent_gives_way_to_the_garden_party(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    for _ in range(round((VIDEO_TIMEOUT + 0.2) / 0.05)):
        scene.update(0.05)
    assert scene.video is None
    scene.draw(screen)
    assert screen.get_at((20, 20))[:3] != (10, 200, 30)
    scene.balloons = [balloon_at(700, 400)]
    show(scene, cam, frame(), frame(block(int(520 / CELL_W), int(380 / CELL_H), 8)))
    assert scene.video is not None and scene.balloons[0].vy < 0  # it plays on when frames return


def test_with_a_camera_the_balloons_are_not_bumped_on_their_own(scene, cam):
    scene.idle_bump = 0.0  # due at once, so only the camera check keeps it from firing
    b = balloon_at(700, 400, drift=30.0)
    scene.balloons = [b]
    for _ in range(300):
        cam.frames.append(frame())
        scene.update(0.02)
        assert b.vy >= 0


def test_a_balloon_floating_back_in_can_still_be_batted_up(scene, cam):
    b = balloon_at(700, 100, drift=40.0)
    b.entering = True
    scene.balloons = [b]
    y0 = b.y
    show(scene, cam, frame(), frame(block(int(640 / CELL_W), int(60 / CELL_H), 8)))
    assert b.vy < 0
    run(scene, 0.2)
    assert b.y < y0


# -- the edges -----------------------------------------------------------------------------


def test_balloons_bounce_softly_off_the_sides(scene):
    left, right = balloon_at(100, 400), balloon_at(WIDTH - 100, 400)
    left.vx, right.vx = -600.0, 600.0
    scene.balloons = [left, right]
    run(scene, 0.5, 0.01)
    assert left.vx > 0 and right.vx < 0
    for b in scene.balloons:
        half = FULL_W * scene.scale(b) / 2
        assert half <= b.x <= WIDTH - half


def test_balloons_bounce_off_the_top(scene):
    b = balloon_at(600, 250, drift=30.0)
    b.vy = -900.0
    scene.balloons = [b]
    run(scene, 1.0, 0.01)
    assert b.y - FULL_H * scene.scale(b) / 2 >= -1
    assert b.vy > 0 or b.y > 0


def test_a_balloon_that_sinks_below_the_bottom_floats_back_in_from_the_top(scene):
    b = balloon_at(600, HEIGHT - 50, drift=120.0)
    scene.balloons = [b]
    seen_above = False
    for _ in range(600):
        scene.update(0.02)
        if b.y < 0:
            seen_above = True
            assert b.vy > 0
    assert seen_above
    assert len(scene.balloons) == 1


def test_a_balloon_coming_back_in_is_not_thrown_off_by_the_top_edge(scene):
    b = balloon_at(600, HEIGHT - 50, drift=120.0)
    scene.balloons = [b]
    scene.steer_y = -1.0  # holding the lift stick while it re-enters
    ys = []
    for _ in range(200):
        scene.update(0.02)
        ys.append(b.y)
    jumps = [abs(b - a) for a, b in zip(ys, ys[1:], strict=False)]
    assert max(jumps) < 60  # never a snap across the top edge


def test_no_balloon_is_ever_lost(bare):
    for i in range(400):
        bare.handle(Action(Kind.STEER, x=math.sin(i / 20), y=math.cos(i / 17)))
        bare.update(0.02)
    assert len(bare.balloons) + len(bare.pending) == BALLOON_COUNT
    for b in bare.balloons:
        assert -FULL_H <= b.y <= HEIGHT + FULL_H
        assert 0 <= b.x <= WIDTH


# -- the controller ------------------------------------------------------------------------


def test_the_stick_blows_every_balloon_sideways_and_leans_them(scene):
    scene.balloons = [balloon_at(300, 300), balloon_at(800, 500, colour=1)]
    scene.handle(Action(Kind.STEER, x=1.0))
    run(scene, 1.0)
    assert all(b.vx > 100 for b in scene.balloons)
    assert all(scene.lean(b) < -3 for b in scene.balloons)  # tilted with the wind


def test_the_stick_lifts_and_sinks_the_balloons(scene):
    up, down = balloon_at(300, 400, drift=30.0), balloon_at(900, 400, drift=30.0)
    scene.balloons = [up]
    scene.handle(Action(Kind.STEER, y=-1.0))
    run(scene, 1.0)
    assert up.vy < 0
    scene.balloons = [down]
    scene.handle(Action(Kind.STEER, y=1.0))
    run(scene, 1.0)
    assert down.vy > 100


def test_a_fresh_gust_swishes_once_not_every_tick(scene):
    for _ in range(20):
        scene.handle(Action(Kind.STEER, x=0.9))
    assert scene.ctx.sound.played == ["swish"]
    scene.handle(Action(Kind.STEER, x=0.0))
    scene.handle(Action(Kind.STEER, x=0.9))
    assert scene.ctx.sound.played == ["swish", "swish"]


def test_a_gentle_tilt_makes_no_sound(scene):
    scene.handle(Action(Kind.STEER, x=0.2, y=0.1))
    assert scene.ctx.sound.played == []


def test_a_press_inflates_the_balloon_nearest_the_middle(scene):
    near = balloon_at(WIDTH / 2 + 80, HEIGHT / 2, stage=0)
    far = balloon_at(200, 200, stage=0, colour=1)
    scene.balloons = [far, near]
    scene.handle(press())
    assert (near.stage, far.stage) == (1, 0)
    assert scene.ctx.sound.played == ["inflate"]
    assert near.squash > 0 and len(scene.particles) > 0
    assert scene.scale(near) == SCALES[0]  # it springs from where it was...
    run(scene, 0.6)
    assert abs(scene.scale(near) - SCALES[1]) < 1e-6  # ...to the next size


def test_inflating_overshoots_on_the_way(scene):
    b = balloon_at(WIDTH / 2, HEIGHT / 2, stage=0)
    scene.balloons = [b]
    scene.handle(press())
    seen = []
    for _ in range(40):
        scene.update(0.01)
        seen.append(scene.scale(b))
    assert max(seen) > SCALES[1] * 1.02


def test_three_presses_grow_it_in_three_steps_and_the_third_pops_it(scene):
    b = balloon_at(WIDTH / 2, HEIGHT / 2, stage=0)
    scene.balloons = [b]
    scene.handle(press())
    scene.handle(press())
    assert b.stage == 2 and scene.balloons == [b]
    scene.handle(press())
    assert scene.balloons == []
    assert scene.ctx.sound.played == ["inflate", "inflate", "pop"]
    confetti = [p for p in scene.particles if p.kind == "confetti"]
    assert len(confetti) >= 12 and {p.colour for p in confetti} == {PALETTE[b.colour]}


def test_a_popped_balloon_is_replaced_by_a_small_one_after_a_moment(scene):
    b = balloon_at(WIDTH / 2, HEIGHT / 2)
    scene.balloons = [b]
    scene.handle(press())
    assert scene.balloons == [] and len(scene.pending) == 1
    run(scene, RESPAWN_SECONDS - 0.2)
    assert scene.balloons == []
    run(scene, 0.4)
    assert len(scene.balloons) == 1 and scene.pending == []
    assert scene.balloons[0].stage == 0
    assert scene.balloons[0].scale_to == SCALES[0]


def test_replacement_balloons_take_a_colour_not_already_in_play(bare):
    gone = bare.balloons[0]
    bare._pop(gone)
    run(bare, RESPAWN_SECONDS + 0.1)
    assert len(bare.balloons) == BALLOON_COUNT
    assert len({b.colour for b in bare.balloons}) == BALLOON_COUNT


def test_any_button_number_does_something(scene):
    for button in range(8):
        scene.balloons = [balloon_at(WIDTH / 2, HEIGHT / 2, stage=0)]
        scene.particles.clear()
        scene.ctx.sound.played.clear()
        scene.handle(press(button))
        assert scene.particles and scene.ctx.sound.played


def test_a_press_with_no_balloons_up_still_sparkles(scene):
    scene.handle(press())
    assert len(scene.particles) > 0
    assert scene.ctx.sound.played == ["chime"]


def test_a_shake_pops_every_full_size_balloon_and_they_all_come_back(scene):
    full = [balloon_at(200 + 250 * i, 300, colour=i) for i in range(3)]
    small = balloon_at(1100, 500, stage=0, colour=5)
    scene.balloons = [*full, small]
    scene.handle(Action(Kind.SHAKE, strength=1.0))
    assert scene.balloons == [small]
    assert len(scene.pending) == 3
    assert scene.ctx.sound.played == ["cheer"]
    scene.update(0.016)
    assert small.vy < 0 and small.squash > 0  # the small one hops
    run(scene, RESPAWN_SECONDS + 0.5)
    assert len(scene.balloons) == 4 and scene.pending == []


def test_a_shake_with_nothing_full_size_still_cheers(scene):
    scene.balloons = [balloon_at(600, 300, stage=0)]
    scene.handle(Action(Kind.SHAKE, strength=0.3))
    assert len(scene.balloons) == 1
    assert scene.ctx.sound.played == ["cheer"]


def test_a_direction_nudges_every_balloon(scene):
    scene.balloons = [balloon_at(300, 300), balloon_at(900, 400, colour=1)]
    scene.handle(Action(Kind.MOVE, dx=1))
    assert all(b.vx > 100 for b in scene.balloons)
    scene.handle(Action(Kind.MOVE, dy=-1))
    assert all(b.vy < -100 for b in scene.balloons)
    assert scene.ctx.sound.played == ["swish", "swish"]
    assert len(scene.particles) > 0


# -- caps ----------------------------------------------------------------------------------


def test_mashing_never_grows_past_the_caps(bare):
    for i in range(600):
        kind = i % 4
        if kind == 0:
            bare.handle(press(i % 8))
        elif kind == 1:
            bare.handle(Action(Kind.MOVE, dx=1 - 2 * (i % 2)))
        elif kind == 2:
            bare.handle(Action(Kind.SHAKE, strength=1.0))
        else:
            bare.handle(Action(Kind.STEER, x=math.sin(i), y=math.cos(i)))
        bare.update(0.005)
        assert len(bare.particles) <= PARTICLE_CAP
        assert len(bare.balloons) + len(bare.pending) == BALLOON_COUNT
        assert bare.object_count() <= PARTICLE_CAP + 2 * BALLOON_COUNT


def test_particles_fade_away(bare):
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    run(bare, 6.0)
    assert len(bare.particles) <= 20  # only fresh sparkles from the self-bumps remain


@pytest.mark.parametrize("real_art", [False, True])
@pytest.mark.parametrize("angle", [0.0, 6.0, -12.0, 18.0])
@pytest.mark.parametrize("size", [(120, 184), (208, 312), (232, 288)])
def test_a_trimmed_balloon_draws_the_same_pixels_as_the_whole_picture(
    ctx, screen, real_art, angle, size
):
    if real_art:
        ctx.art = Art(ASSETS)
    img, (sx, sy) = BalloonSprites(ctx.art).get(3, *size, angle)
    whole = pygame.transform.smoothscale(ctx.art.tinted("balloon", RAINBOW[PALETTE[3]]), size)
    whole = pygame.transform.rotate(whole, angle)
    assert img.get_width() * img.get_height() < whole.get_width() * whole.get_height()
    want = pygame.Surface((600, 500))
    want.fill((30, 90, 160))
    got = want.copy()
    want.blit(whole, whole.get_rect(center=(300, 250)))
    got.blit(img, (300 + sx, 250 + sy))
    assert pygame.image.tobytes(got, "RGB") == pygame.image.tobytes(want, "RGB")


def test_the_sprite_cache_is_bounded_and_reuses_pictures(ctx):
    sprites = BalloonSprites(ctx.art, limit=10)
    a = sprites.get(0, 200, 300, 0.0)
    assert sprites.get(0, 203, 303, 0.5) is a  # rounded to the same size and angle
    for w in range(100, 400, 8):
        sprites.get(1, w, 300, 0.0)
    assert len(sprites) == 10
    assert BALLOON_SPRITE_CACHE >= 100


def test_a_long_wild_game_keeps_the_sprite_cache_bounded(bare, screen):
    for i in range(800):
        bare.handle(Action(Kind.STEER, x=math.sin(i / 9), y=math.cos(i / 13)))
        if i % 15 == 0:
            bare.handle(press(i))
        bare.update(0.02)
        bare.draw(screen)
    assert len(bare.sprites) <= BALLOON_SPRITE_CACHE


# -- settle, no camera, drawing -------------------------------------------------------------


def test_settle_lets_go_of_the_wind(scene):
    scene.balloons = [balloon_at(600, 300, drift=30.0)]
    scene.handle(Action(Kind.STEER, x=1.0, y=-1.0))
    run(scene, 0.5)
    scene.settle()
    assert (scene.steer_x, scene.steer_y) == (0.0, 0.0)
    run(scene, 6.0)
    b = scene.balloons[0]
    assert abs(b.vx) < 20 and b.vy > 0  # calm drift again


def test_without_a_camera_it_draws_the_garden_party_art(bare, screen):
    assert bare.BACKDROP == "balloons_background"
    bare.balloons = []
    run(bare, 1.0)
    bare.draw(screen)
    art = bare.ctx.art.get("balloons_background")
    spots = [(x, y) for x in range(0, WIDTH, 40) for y in range(0, HEIGHT, 40)]
    assert all(screen.get_at(s)[:3] == art.get_at(s)[:3] for s in spots)


def test_without_a_camera_the_balloons_get_bumped_on_their_own(bare):
    bare.balloons = [
        balloon_at(200 + 150 * i, 450, colour=i, drift=40.0) for i in range(BALLOON_COUNT)
    ]
    flew = set()
    for _ in range(600):
        bare.update(0.02)
        for i, b in enumerate(bare.balloons):
            if b.vy < -200:
                flew.add(i)
    assert len(flew) >= 3
    assert bare.ctx.sound.played == []  # quiet: nobody asked for it


def test_a_self_bump_always_flies_up(bare):
    b = balloon_at(640, 500, drift=40.0)
    bare.balloons = [b]
    bare.idle_bump = 0.0
    bare.update(0.016)
    assert b.vy < -BAT_VY + 1 or b.vy < -200


def test_drawing_every_state_works_with_and_without_a_camera(ctx, screen):
    for camera in (None, FakeCamera()):
        ctx.camera = camera
        ctx.sound = SpySound()
        s = BalloonsScene(ctx)
        if camera is not None:
            camera.frames.append(frame())
        s.handle(press())
        s.handle(Action(Kind.STEER, x=0.8, y=-0.5))
        s.handle(Action(Kind.MOVE, dx=1))
        for i in range(240):
            if i == 60:
                s.handle(Action(Kind.SHAKE, strength=1.0))
            if i in (30, 90, 150):
                s.handle(press())
            s.update(0.02)
            s.draw(screen)
        s.close()


def test_the_shake_moves_the_balloons_on_screen_but_not_the_picture(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.handle(Action(Kind.SHAKE, strength=1.0))
    scene.update(0.016)
    scene.draw(screen)
    assert screen.get_at((3, 3))[:3] == (10, 200, 30)


def test_close_releases_the_camera(scene, cam):
    scene.close()
    assert cam.stopped == 1 and scene.video is None
