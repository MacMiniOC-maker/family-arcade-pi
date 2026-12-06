import math

import pygame
import pytest

from arcade.app import App
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT
from arcade.games import GAMES
from arcade.games.painter import (
    BRUSH_EDGE,
    CAMERA_STAMPS,
    COLOURS,
    FADE_PERIOD,
    FADE_STRIPS,
    MOVE_STEP,
    PARTICLE_CAP,
    STAMP_CAP,
    STAMP_SECONDS,
    WIPE_SECONDS,
    PainterScene,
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
    return PainterScene(ctx)


@pytest.fixture
def bare(ctx):
    """The game with no camera at all."""
    ctx.sound = SpySound()
    return PainterScene(ctx)


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def painted(scene, rect):
    """True when any pixel in the rect differs from the blank paper."""
    for x in range(rect.left, rect.right, 4):
        for y in range(rect.top, rect.bottom, 4):
            if scene.paint.get_at((x, y)) != scene.paper.get_at((x, y)):
                return True
    return False


def gap(a, b):
    """How far apart two RGB colours are."""
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def cell_rect(gx, gy, size=3):
    return pygame.Rect(gx * CELL_W, gy * CELL_H, size * CELL_W, size * CELL_H)


def test_is_registered_with_a_title():
    game = next(g for g in GAMES if g.name == "painter")
    assert game.tile == "tile_painter"
    assert game.title == "Magic Painter"
    assert game.factory is PainterScene


def test_the_camera_is_open_only_while_the_game_is_on_screen(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="painter")
    assert (cam.started, cam.stopped) == (1, 0)
    app._to_menu()
    assert cam.stopped == 1
    app._launch("painter")
    app.close()
    assert (cam.started, cam.stopped) == (2, 2)


def test_it_starts_as_blank_paper(bare):
    assert not painted(bare, pygame.Rect(0, 0, WIDTH, HEIGHT))


def test_movement_paints_where_it_happened(scene, cam):
    show(scene, cam, frame(), frame(block(10, 5)))
    assert painted(scene, cell_rect(10, 5).inflate(80, 80))
    assert not painted(scene, cell_rect(25, 12))
    assert "twinkle" in scene.ctx.sound.played


def test_the_first_picture_alone_paints_nothing(scene, cam):
    show(scene, cam, frame(block(10, 5)))
    assert not painted(scene, pygame.Rect(0, 0, WIDTH, HEIGHT))


def test_a_still_room_paints_nothing_and_stays_quiet(scene, cam):
    show(scene, cam, frame(), frame(), frame())
    assert not painted(scene, pygame.Rect(0, 0, WIDTH, HEIGHT))
    assert scene.ctx.sound.played == []


def test_a_picture_stamps_at_most_a_dozen_blobs(scene, cam, monkeypatch):
    dabs = []
    monkeypatch.setattr(scene, "_dab", lambda *a, **k: dabs.append(a))
    half = [(x, y) for x in range(GRID_W // 2) for y in range(GRID_H)]
    show(scene, cam, frame(), frame(half))
    assert len(dabs) == CAMERA_STAMPS


def test_fast_movement_leaves_a_line_not_dots(scene, cam):
    show(scene, cam, frame(), frame(block(3, 8)), frame(block(20, 8)))
    middle = pygame.Rect(0, 0, 8 * CELL_W, 5 * CELL_H)
    middle.center = (12 * CELL_W, 9.5 * CELL_H)
    assert painted(scene, middle)


def test_a_jump_across_the_whole_screen_is_not_joined_by_a_line(scene, cam):
    show(scene, cam, frame(), frame(block(1, 8)), frame(block(30, 8)))
    middle = pygame.Rect(0, 0, 8 * CELL_W, 3 * CELL_H)
    middle.center = (16 * CELL_W, 9.5 * CELL_H)
    assert not painted(scene, middle)


def test_painting_with_the_camera_drifts_the_colour_on(scene, cam):
    before = scene.hue
    show(scene, cam, frame(), frame(block(4, 4)))
    assert scene.hue > before


def test_the_camera_picture_is_shown_small_in_a_corner(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.draw(screen)
    assert screen.get_at((WIDTH - 60, HEIGHT - 60))[:3] == (10, 200, 30)
    assert screen.get_at((20, 20))[:3] != (10, 200, 30)


def test_the_corner_picture_goes_when_the_camera_goes_silent(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    for _ in range(round((VIDEO_TIMEOUT + 0.2) / 0.05)):
        scene.update(0.05)
    assert scene.thumb is None
    scene.draw(screen)
    assert screen.get_at((WIDTH - 60, HEIGHT - 60))[:3] != (10, 200, 30)
    show(scene, cam, frame(), frame(block(10, 5)))  # and it paints again when frames return
    assert scene.thumb is not None and painted(scene, cell_rect(10, 5).inflate(80, 80))


def test_closing_lets_go_of_the_camera_picture(scene, cam):
    show(scene, cam, frame())
    scene.close()
    assert cam.stopped == 1 and scene.thumb is None


def test_the_stick_moves_the_brush_and_it_paints_as_it_goes(bare):
    start = bare.bx
    bare.handle(Action(Kind.STEER, x=1.0))
    for _ in range(30):
        bare.update(0.02)
    assert bare.bx > start + 100
    assert painted(bare, pygame.Rect(int(start), int(bare.by) - 20, int(bare.bx - start), 40))
    assert "twinkle" in bare.ctx.sound.played
    assert len(bare.particles) > 0  # a little sparkle at the tip


def test_the_brush_stays_on_screen(bare):
    bare.handle(Action(Kind.STEER, x=1.0, y=-1.0))
    for _ in range(300):
        bare.update(0.02)
    assert (bare.bx, bare.by) == (WIDTH - BRUSH_EDGE, BRUSH_EDGE)


def test_a_long_frame_still_stamps_a_bounded_number_of_blobs(bare, monkeypatch):
    dabs = []
    monkeypatch.setattr(bare, "_dab", lambda *a, **k: dabs.append(a))
    bare.handle(Action(Kind.STEER, x=1.0))
    bare.vx = 100000.0
    bare.update(1.0)
    assert 0 < len(dabs) <= 30


def test_the_stick_turns_the_colour_both_ways(bare):
    bare.hue = 5.0
    bare.handle(Action(Kind.STEER, x=1.0))
    for _ in range(100):
        bare.update(0.02)
    assert bare.hue > 5.0 or bare.hue < 1.0  # forward, possibly wrapped
    bare.hue = 5.0
    bare.bx = WIDTH / 2
    bare.vx = 0.0
    bare.handle(Action(Kind.STEER, x=-1.0))
    for _ in range(40):
        bare.update(0.02)
    assert bare.hue < 5.0


def test_a_colour_change_bounces_the_paint_pot(bare):
    bare.hue = 2.95
    bare.handle(Action(Kind.STEER, x=1.0))
    while bare.colour == 2:
        bare.update(0.02)
    assert bare.colour == 3 and bare.pot_t > 0
    for _ in range(40):
        bare.update(0.02)
    assert bare.pot_t == 0


def test_the_colour_wheel_wraps_around(bare):
    bare._turn(COLOURS + 0.5)
    assert bare.colour == 0
    bare._turn(-0.5)
    assert bare.colour == COLOURS - 1


@pytest.mark.parametrize("button, kind", [(0, "star"), (1, "heart"), (2, "flower"), (3, "dot")])
def test_each_button_stamps_its_own_shape(bare, button, kind):
    bare.bx, bare.by = 640.0, 360.0
    bare.handle(press(button))
    assert [s.kind for s in bare.stamps] == [kind]
    assert bare.ctx.sound.played == ["splat"]
    assert {p.kind for p in bare.particles} == {"dot"}  # the droplets
    assert painted(bare, pygame.Rect(600, 320, 80, 80))  # the splat is on the paper at once


def test_any_button_number_stamps_something(bare):
    for button in range(10):
        before = len(bare.stamps) + len(bare.particles)
        bare.handle(press(button))
        assert len(bare.stamps) + len(bare.particles) > before


def test_a_stamp_squashes_in_then_sticks_to_the_picture(bare, screen):
    bare.bx, bare.by = 640.0, 360.0
    bare.handle(press(0))
    seen = set()
    for _ in range(round(STAMP_SECONDS / 0.02) + 2):
        bare.update(0.02)
        bare.draw(screen)
        if bare.stamps:
            seen.add(round(bare.stamps[0].age, 2))
    assert bare.stamps == []
    assert len(seen) > 5
    assert bare.paint.get_at((640, 360))[:3] != bare.paper.get_at((640, 360))[:3]


def test_mashing_never_grows_past_the_caps(bare):
    for i in range(400):
        bare.handle(press(i % 8))
        bare.update(0.005)
        assert len(bare.stamps) <= STAMP_CAP
        assert len(bare.particles) <= PARTICLE_CAP
    assert bare.object_count() == len(bare.stamps) + len(bare.particles)


def test_a_direction_jumps_the_brush_paints_and_changes_colour(bare):
    x, colour = bare.bx, bare.colour
    bare.handle(Action(Kind.MOVE, dx=1))
    assert bare.bx == x + MOVE_STEP
    assert bare.colour == (colour + 1) % COLOURS
    assert painted(bare, pygame.Rect(int(x), int(bare.by) - 20, MOVE_STEP, 40))
    assert bare.ctx.sound.played == ["bounce"]
    assert bare.particles


def test_a_shake_wipes_the_picture_clean_with_a_sweep(bare):
    bare.handle(press(0))
    bare.handle(Action(Kind.STEER, x=1.0))
    for _ in range(40):
        bare.update(0.02)
    bare.settle()
    assert painted(bare, pygame.Rect(0, 0, WIDTH, HEIGHT))
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    assert "swish" in bare.ctx.sound.played and bare.stamps == []
    bare.update(0.1)
    assert bare.wipe is not None  # it takes a moment, it does not blink
    for _ in range(round(WIPE_SECONDS / 0.02) + 3):
        bare.update(0.02)
    assert bare.wipe is None
    assert not painted(bare, pygame.Rect(0, 0, WIDTH, HEIGHT))
    assert bare.particles  # sparkles ride the sweep


def test_painting_carries_on_after_a_wipe(bare):
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    for _ in range(round(WIPE_SECONDS / 0.02) + 3):
        bare.update(0.02)
    bare.handle(Action(Kind.MOVE, dx=1))
    assert painted(bare, pygame.Rect(int(bare.bx) - 60, int(bare.by) - 20, 120, 40))


def test_a_second_shake_during_a_wipe_does_not_restart_it(bare):
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    bare.update(0.3)
    at = bare.wipe
    bare.handle(Action(Kind.SHAKE, strength=1.0))
    assert bare.wipe == at


def test_old_paint_slowly_fades_away(bare):
    bare._dab(640, 360, 3)
    first = bare.paint.get_at((640, 360))[:3]
    paper = bare.paper.get_at((640, 360))[:3]
    for _ in range(round(FADE_PERIOD / 0.01) + 5):
        bare.update(0.01)
    one_step = bare.paint.get_at((640, 360))[:3]
    assert gap(one_step, paper) < gap(first, paper)


def test_every_colour_fades_back_to_clean_paper(bare):
    for colour in range(12):
        bare.paint.blit(bare.paper, (0, 0))
        bare._dab(640, 360, 3, colour)
        for _ in range(round(60 / 0.05)):
            bare.update(0.05)
        for dx in range(-30, 31, 6):
            for dy in range(-30, 31, 6):
                pos = (640 + dx, 360 + dy)
                assert gap(bare.paint.get_at(pos)[:3], bare.paper.get_at(pos)[:3]) <= 3 * 3


def test_a_long_frame_does_not_fade_more_than_one_pass(bare, ctx):
    other = type(bare)(ctx)
    other.paper, other.paint = bare.paper, bare.paint.copy()
    other.fade_paper = bare.fade_paper
    bare._dab(640, 360, 3)
    other.paint.blit(bare.paint, (0, 0))
    bare._fade(3.0)  # six passes' worth of time in one frame
    for _ in range(FADE_STRIPS):
        other._fade(FADE_PERIOD / FADE_STRIPS)
    assert bare.paint.get_buffer().raw == other.paint.get_buffer().raw


def test_settle_stops_the_brush(bare):
    bare.handle(Action(Kind.STEER, x=1.0))
    for _ in range(10):
        bare.update(0.02)
    bare.settle()
    x = bare.bx
    bare.update(0.1)
    assert bare.bx == x


def test_without_a_camera_it_draws_paper_a_pot_and_a_brush(bare, screen):
    bare.handle(press(0))
    bare.update(0.1)
    bare.draw(screen)
    paper = bare.paper.get_at((600, 100))[:3]
    assert screen.get_at((600, 100))[:3] == paper
    assert screen.get_at((112, HEIGHT - 80))[:3] != paper  # the pot
    spots = [(x, y) for x in range(0, WIDTH, 40) for y in range(0, HEIGHT, 40)]
    assert len({tuple(screen.get_at(s))[:3] for s in spots}) > 10


def test_drawing_works_in_both_modes_with_everything_going(scene, cam, bare, screen):
    for s in (scene, bare):
        for button in range(4):
            s.handle(press(button))
        s.handle(Action(Kind.STEER, x=0.7, y=0.4))
    for i in range(80):
        show(scene, cam, frame(block(i % 28, i % 14)))
        bare.update(0.02)
        scene.draw(screen)
        bare.draw(screen)
    scene.handle(Action(Kind.SHAKE, strength=1.0))
    for _ in range(40):
        scene.update(0.02)
        scene.draw(screen)
    assert scene.object_count() > 0


def test_caches_stay_bounded(bare, screen):
    for i in range(2000):
        bare.hue = i * 0.37
        bare.pot_t = (i % 100) / 100
        bare.handle(press(i))
        bare.update(0.011)
        bare.draw(screen)
    assert len(bare._sized) <= 400 and len(bare._pots) <= 400
    assert len(bare._blobs) <= COLOURS * 4
    assert math.isfinite(bare.bx)
