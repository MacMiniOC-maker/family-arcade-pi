import pygame
import pytest

from arcade.app import App
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT
from arcade.games import GAMES
from arcade.games.tree import (
    CHASE_SECONDS,
    LEAVE_SECONDS,
    LIGHTS,
    ORNAMENT_STYLES,
    PARTICLE_CAP,
    PRESENTS,
    SNOW_CAP,
    SPOT_COUNT,
    SPOTS,
    STYLES,
    TREE_POS,
    OrnamentSprites,
    TreeScene,
    spot_xy,
)
from arcade.input import Action, Kind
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


def frame(moving=0):
    """A picture whose first `moving` grid cells are much brighter than the still one."""
    image = pygame.Surface((WIDTH, HEIGHT))
    image.fill((40, 90, 60))
    data = bytearray(STILL)
    for i in range(moving):
        data[i] = 220
    return Frame(image, bytes(data), b"", (0, 0))


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def scene(ctx, cam):
    ctx.sound = SpySound()
    ctx.camera = cam
    return TreeScene(ctx)


@pytest.fixture
def bare(ctx):
    """The game with no camera and a spy for sound."""
    ctx.sound = SpySound()
    return TreeScene(ctx)


def run(scene, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        scene.update(dt)


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def fill_tree(scene):
    for i in range(SPOT_COUNT):
        scene.handle(press(i % 4))
        run(scene, 0.1)
    run(scene, 1.0)


def test_is_registered_with_the_festive_tune():
    info = next(g for g in GAMES if g.name == "tree")
    assert info.tile == "tile_tree"
    assert info.title == "Trim the Tree"
    assert info.music == "festive"
    assert info.factory is TreeScene


def test_the_camera_is_open_only_while_the_game_is_on_screen(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="tree")
    assert (cam.started, cam.stopped) == (1, 0)
    app._to_menu()
    assert cam.stopped == 1
    app._launch("tree")
    app.close()
    assert (cam.started, cam.stopped) == (2, 2)


def test_there_are_24_distinct_spots_inside_the_tree_and_the_big_ones_are_low():
    assert SPOT_COUNT == len(set(SPOTS)) == 24
    assert all(0 < x < 440 and 0 < y < 660 for x, y, _ in SPOTS)
    ys = [y for _, y, _ in SPOTS]
    sizes = [s for _, _, s in SPOTS]
    assert ys == sorted(ys) and sizes == sorted(sizes)
    assert sizes[-1] > sizes[0]


def test_ornaments_do_not_overlap_on_the_tree():
    for i, a in enumerate(SPOTS):
        for b in SPOTS[i + 1 :]:
            gap = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
            assert gap > (a[2] + b[2]) / 2 * 0.85


# -- presses -------------------------------------------------------------------------------


def test_a_press_throws_an_ornament_that_lands_on_a_spot_with_a_squash_and_a_chime(bare):
    bare.handle(press())
    (o,) = bare.ornaments
    assert not o.landed and bare.ctx.sound.played == ["swish"]
    x0, _, w0, _ = bare.ornament_centre(o)
    run(bare, 0.3)
    x1, y1, _, _ = bare.ornament_centre(o)
    assert x1 != x0  # it is flying
    run(bare, 0.6)
    assert o.landed and o.land > 0
    assert bare.ctx.sound.played[-1] in ("twinkle", "chime")
    assert len(bare.particles) > 0  # sparkles
    sx, sy = spot_xy(o.spot)
    cx, cy, _, _ = bare.ornament_centre(o)
    assert abs(cx - sx) < 40 and abs(cy - sy) < 40
    widths = []
    for _ in range(30):
        bare.update(0.02)
        widths.append(bare.ornament_centre(o)[2])
    assert max(widths) > min(widths) * 1.05  # squashed, then back
    run(bare, 1.0)
    assert bare.ornament_centre(o)[2] == pytest.approx(o.size)


def test_the_pressed_side_decides_where_it_flies_from(bare):
    bare.handle(press(0))
    bare.handle(press(1))
    left, right = bare.ornaments
    assert left.side == -1 and right.side == 1
    assert bare.ornament_centre(left)[0] < WIDTH / 2 - 300
    assert bare.ornament_centre(right)[0] > WIDTH / 2 + 300


def test_different_buttons_hang_different_ornaments(bare):
    for b in range(4):
        bare.handle(press(b))
    assert len({o.style for o in bare.ornaments}) == 4


def test_every_kind_of_ornament_gets_hung_in_a_row_of_presses(bare):
    for i in range(ORNAMENT_STYLES):
        bare.handle(press(i % 4))
    names = {STYLES[o.style][0] for o in bare.ornaments}
    assert {"ornament_cane", "ornament_gingerbread", "ornament_bell", "ornament_bauble"} <= names


def test_ornaments_take_different_free_spots(bare):
    for _ in range(10):
        bare.handle(press())
    assert len({o.spot for o in bare.ornaments}) == 10


def test_tilting_aims_which_side_the_ornament_lands_on(ctx):
    sides = {}
    for tilt in (-1.0, 1.0):
        ctx.sound = SpySound()
        s = TreeScene(ctx)
        s.handle(Action(Kind.STEER, x=tilt))
        run(s, 1.0)
        for _ in range(4):
            s.handle(press())
        sides[tilt] = sum(spot_xy(o.spot)[0] for o in s.ornaments)
    assert sides[-1.0] < sides[1.0] - 200


def test_a_pressed_ornament_never_takes_a_spot_twice_while_the_tree_is_full(bare):
    for _ in range(SPOT_COUNT + 6):
        bare.handle(press())
    assert len(bare.ornaments) == SPOT_COUNT
    assert len(bare.particles) <= PARTICLE_CAP
    assert bare.ctx.sound.played[-1] == "chime"  # the extra presses still answer


def test_a_tilt_swaps_the_preview_not_the_ornaments_on_the_tree(bare):
    bare.handle(Action(Kind.MOVE, dx=1))
    assert bare.next_style == 1 and bare.preview_bounce == 1.0
    assert bare.ctx.sound.played == ["boing"]
    bare.handle(Action(Kind.MOVE, dx=-1))
    assert bare.next_style == 0
    bare.handle(Action(Kind.MOVE, dy=-1))
    assert bare.next_style == ORNAMENT_STYLES - 1
    bare.handle(press())  # the pressed ornament is the one the preview showed
    assert bare.ornaments[0].style == ORNAMENT_STYLES - 1


def test_the_preview_bounces_after_a_swap_and_settles(bare):
    bare.handle(Action(Kind.MOVE, dx=1))
    run(bare, 0.7)
    assert bare.preview_bounce == 0.0


def test_steering_sways_the_ornaments_and_moves_the_preview(bare):
    bare.handle(press())
    run(bare, 1.5)
    (o,) = bare.ornaments
    bare.handle(Action(Kind.STEER, x=1.0))
    run(bare, 1.5)
    assert o.angle > 5
    assert bare.aim > 0.9
    bare.handle(Action(Kind.STEER, x=-1.0))
    run(bare, 2.0)
    assert o.angle < -5


def test_settle_stops_the_sway(bare):
    bare.handle(press())
    run(bare, 1.5)
    bare.handle(Action(Kind.STEER, x=1.0))
    run(bare, 1.5)
    bare.settle()
    run(bare, 3.0)
    assert bare.steer_x == 0.0 and abs(bare.aim) < 0.01
    assert abs(bare.ornaments[0].angle) < 3


# -- shake and snow ------------------------------------------------------------------------


def test_a_shake_jingles_every_ornament_and_starts_snow(bare):
    for _ in range(6):
        bare.handle(press())
        run(bare, 0.15)
    run(bare, 4.0)
    assert all(abs(o.spin) < 20 for o in bare.ornaments)
    bare.handle(Action(Kind.SHAKE, strength=0.9))
    assert all(abs(o.spin) > 100 for o in bare.ornaments)
    assert bare.ctx.sound.played[-1] == "jingle"
    run(bare, 0.5)
    assert len(bare.flakes) > 5
    assert all(abs(o.angle) > 0 for o in bare.ornaments)


def test_snow_stops_after_a_moment_and_is_capped(bare):
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    for _ in range(300):
        bare.update(0.02)
        assert len(bare.flakes) <= SNOW_CAP
    run(bare, 6.0)
    assert bare.flakes == []


def test_a_shake_on_a_bare_tree_still_does_something(bare):
    bare.handle(Action(Kind.SHAKE, strength=0.5))
    assert bare.ctx.sound.played == ["jingle"]
    assert len(bare.particles) > 0 and bare.snow_left > 0


# -- the finished tree ---------------------------------------------------------------------


def test_a_full_tree_gets_the_star_lights_presents_then_floats_off_and_starts_again(bare):
    fill_tree(bare)
    assert len(bare.ornaments) == SPOT_COUNT
    assert bare.phase in ("decorate", "star")
    seen = {bare.phase}
    max_presents = 0
    for _ in range(round(25 / 0.02)):
        bare.update(0.02)
        seen.add(bare.phase)
        max_presents = max(max_presents, len(bare.presents))
        assert bare.object_count() <= 200
    assert seen == {"decorate", "star", "chase", "leave"}
    assert max_presents == len(PRESENTS)
    assert "cheer" in bare.ctx.sound.played
    assert bare.phase == "decorate" and bare.ornaments == [] and bare.presents == []
    bare.handle(press())  # ready to decorate again
    assert len(bare.ornaments) == 1


def test_the_star_flies_down_to_the_top_of_the_tree(bare):
    fill_tree(bare)
    while bare.phase != "star":
        bare.update(0.02)
    _, y0, _ = bare._star_state()
    run(bare, 1.0)
    _, y1, _ = bare._star_state()
    assert y0 < 0 < y1 or y1 > y0
    run(bare, 0.5)
    assert bare.phase == "chase"
    x, y, _ = bare._star_state()
    assert abs(x - (TREE_POS[0] + 220)) < 2 and y < TREE_POS[1] + 80


def test_the_lights_chase_during_the_celebration(bare):
    fill_tree(bare)
    while bare.phase != "chase":
        bare.update(0.02)
    levels = [[bare._light_level(i) for i in range(len(LIGHTS))]]
    run(bare, 0.1)
    levels.append([bare._light_level(i) for i in range(len(LIGHTS))])
    assert max(levels[0]) == 1.0 or max(levels[0]) > 0.9
    assert levels[0] != levels[1]
    assert min(levels[0]) < 0.8  # a wave runs along the string, not all lit at once
    run(bare, CHASE_SECONDS + 0.5)
    assert bare.phase == "leave"
    run(bare, LEAVE_SECONDS + 3)
    assert bare.phase == "decorate"


def test_pressing_during_the_celebration_still_sparkles_and_chimes(bare):
    fill_tree(bare)
    while bare.phase != "chase":
        bare.update(0.02)
    n = len(bare.ornaments)
    bare.particles.clear()
    bare.handle(press(1))
    assert len(bare.ornaments) == n
    assert len(bare.particles) > 0 and bare.ctx.sound.played[-1] == "chime"


def test_ornaments_float_up_and_shrink_when_they_leave(bare):
    fill_tree(bare)
    while bare.phase != "leave":
        bare.update(0.02)
    run(bare, 0.3)
    o = bare.ornaments[0]
    _, y0, w0, _ = bare.ornament_centre(o)
    run(bare, 1.0)
    if o in bare.ornaments:
        _, y1, w1, _ = bare.ornament_centre(o)
        assert y1 < y0 and w1 < w0


# -- the camera ----------------------------------------------------------------------------


def test_waving_makes_the_lights_twinkle_faster_and_brighter_and_sparkles_rise(scene, cam):
    run(scene, 1.0)
    calm = [scene._light_level(i) for i in range(len(LIGHTS))]
    show(scene, cam, frame(), frame(moving=200))
    assert scene.energy > 0.9
    busy = [scene._light_level(i) for i in range(len(LIGHTS))]
    assert sum(busy) > sum(calm) + 3
    scene.particles.clear()
    run(scene, 0.5)
    assert any(p.vy < 0 for p in scene.particles)  # they rise from the tree
    run(scene, 3.0)
    assert scene.energy == 0.0


def test_a_still_picture_gives_no_energy(scene, cam):
    show(scene, cam, frame(), frame(), frame())
    assert scene.energy == 0.0
    run(scene, 1.0)
    assert not any(p.vy < 0 and p.kind == "star" for p in scene.particles)


def test_few_moving_cells_cheer_the_lights_a_little(scene, cam):
    show(scene, cam, frame(), frame(moving=20))
    assert 0 < scene.energy < 0.5


def test_energy_is_zero_without_a_camera(bare):
    run(bare, 3.0)
    assert bare.energy == 0.0


def test_waving_sparkles_are_capped(scene, cam):
    for _ in range(400):
        show(scene, cam, frame(moving=300))
        assert len(scene.particles) <= PARTICLE_CAP


def test_the_camera_picture_shows_small_in_a_window_and_the_room_stays(scene, cam, screen):
    scene.draw(screen)
    before = screen.get_at((40, 40))
    show(scene, cam, frame())
    scene.draw(screen)
    from arcade.games.tree import CAM_POS, CAM_SIZE

    inside = screen.get_at((CAM_POS[0] + CAM_SIZE[0] // 2, CAM_POS[1] + CAM_SIZE[1] // 2))
    assert tuple(inside)[:3] == (40, 90, 60)  # the live picture
    assert screen.get_at((40, 40)) == before  # everything else is still the room
    assert scene.video is not None


def test_the_window_goes_when_the_camera_goes_quiet(scene, cam, screen):
    show(scene, cam, frame())
    run(scene, VIDEO_TIMEOUT + 0.5)
    scene.draw(screen)
    from arcade.games.tree import CAM_POS, CAM_SIZE

    middle = (CAM_POS[0] + CAM_SIZE[0] // 2, CAM_POS[1] + CAM_SIZE[1] // 2)
    assert tuple(screen.get_at(middle))[:3] != (40, 90, 60)


def test_the_window_has_rounded_corners_that_show_the_room(scene, cam, screen):
    from arcade.games.tree import CAM_POS

    scene.draw(screen)
    room_corner = screen.get_at((CAM_POS[0] + 1, CAM_POS[1] + 1))
    show(scene, cam, frame())
    scene.draw(screen)
    assert screen.get_at((CAM_POS[0] + 1, CAM_POS[1] + 1)) == room_corner


def test_closing_releases_the_camera(scene, cam):
    show(scene, cam, frame())
    scene.close()
    assert cam.stopped == 1
    assert scene.video is None


# -- no camera -----------------------------------------------------------------------------


def test_it_plays_a_whole_round_with_no_camera_at_all(bare, screen):
    assert bare.camera is None
    fill_tree(bare)
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    bare.handle(Action(Kind.STEER, x=0.5))
    bare.handle(Action(Kind.MOVE, dx=1))
    for _ in range(round(25 / 0.05)):
        bare.update(0.05)
        bare.draw(screen)
    assert bare.phase == "decorate"


def test_a_camera_that_never_sends_a_picture_plays_the_same_game(scene, screen):
    scene.handle(press())
    run(scene, 1.0)
    scene.draw(screen)
    assert len(scene.ornaments) == 1 and scene.video is None


def test_a_picture_of_the_wrong_grid_size_is_harmless(scene, cam, screen):
    image = pygame.Surface((WIDTH, HEIGHT))
    show(scene, cam, Frame(image, STILL, b"", (0, 0)), Frame(image, bytes([1, 2, 3]), b"", (0, 0)))
    scene.draw(screen)
    assert scene.energy == 0.0


# -- limits and drawing --------------------------------------------------------------------


def test_mashing_everything_keeps_every_list_capped(bare, screen):
    actions = [
        press(0), press(1), press(2), press(3),
        Action(Kind.MOVE, dx=1), Action(Kind.STEER, x=1.0), Action(Kind.SHAKE, strength=1.0),
    ]  # fmt: skip
    for i in range(1500):
        bare.handle(actions[i % len(actions)])
        bare.update(0.016)
        assert len(bare.ornaments) <= SPOT_COUNT
        assert len(bare.presents) <= len(PRESENTS)
        assert len(bare.particles) <= PARTICLE_CAP
        assert len(bare.flakes) <= SNOW_CAP
        assert bare.object_count() <= SPOT_COUNT + len(PRESENTS) + 1 + PARTICLE_CAP + SNOW_CAP
        if i % 50 == 0:
            bare.draw(screen)


def test_the_sprite_cache_is_bounded(ctx, screen):
    sprites = OrnamentSprites(ctx.art, limit=20)
    for w in range(8, 200, 4):
        sprites.get(0, w, w, 0.0)
    assert len(sprites) == 20


def test_sprites_are_reused_for_nearby_sizes_and_angles(ctx):
    sprites = OrnamentSprites(ctx.art)
    a = sprites.get(2, 60, 60, 4.0)
    b = sprites.get(2, 63, 61, 4.4)
    assert a is b


def test_draws_in_both_modes(scene, bare, cam, screen):
    for s in (scene, bare):
        s.handle(press())
        s.handle(Action(Kind.SHAKE, strength=1.0))
        run(s, 1.0)
        s.draw(screen)
    show(scene, cam, frame(100))
    scene.draw(screen)


def test_drawing_never_changes_the_picture_size(bare, screen):
    bare.draw(screen)
    assert screen.get_size() == (WIDTH, HEIGHT)


def test_a_long_pause_does_not_fling_things(bare):
    bare.handle(press())
    bare.update(5.0)
    (o,) = bare.ornaments
    assert o.age <= 0.05 + 1e-9


class CountingSurface(pygame.Surface):
    blits = 0

    def blit(self, *args, **kwargs):
        CountingSurface.blits += 1
        return super().blit(*args, **kwargs)


def test_a_mashed_full_tree_frame_stays_within_the_blit_budget(bare):
    target = CountingSurface((WIDTH, HEIGHT))
    worst = 0
    fill_tree(bare)
    for i in range(400):
        bare.handle(press(i % 4))
        bare.handle(Action(Kind.SHAKE, strength=1.0))
        bare.update(0.03)
        CountingSurface.blits = 0
        bare.draw(target)
        worst = max(worst, CountingSurface.blits)
    assert worst <= 150


def test_later_rounds_reuse_the_cached_sprites(bare, screen, monkeypatch):
    calls = []

    def counted(real):
        def wrapper(*args, **kwargs):
            calls.append(real.__name__)
            return real(*args, **kwargs)

        return wrapper

    for name in ("smoothscale", "rotate"):
        monkeypatch.setattr(pygame.transform, name, counted(getattr(pygame.transform, name)))

    def one_round():
        for i in range(SPOT_COUNT):
            bare.handle(press(i % 4))
            for _ in range(8):
                bare.update(0.02)
                bare.draw(screen)
        bare.handle(Action(Kind.SHAKE, strength=1.0))
        for _ in range(round((CHASE_SECONDS + LEAVE_SECONDS + 6) / 0.05)):
            bare.update(0.05)
            bare.draw(screen)

    counts = []
    for _ in range(6):  # spots and styles pair up differently each round, so it settles over a few
        calls.clear()
        one_round()
        counts.append(len(calls))
    assert counts[-1] <= 40 and counts[-1] * 4 < counts[0]
