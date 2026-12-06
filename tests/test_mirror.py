import math

import pygame
import pytest

from arcade.app import App
from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT
from arcade.games import GAMES
from arcade.games.mirror import (
    BUBBLE_COUNT,
    GROW_SECONDS,
    MOTION_SPARKS,
    MOVE_STEP,
    PARTICLE_CAP,
    RESPAWN_SECONDS,
    WAND_EDGE,
    WAND_SIZE,
    Bubble,
    MirrorScene,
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
    """A still picture with the given (column, row) cells much brighter."""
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
    s = MirrorScene(ctx)
    s.bubbles.clear()
    return s


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def still_bubble(gx, gy, r=70.0):
    """A full-grown bubble that does not drift, centred on a grid cell."""
    return Bubble((gx + 0.5) * CELL_W, (gy + 0.5) * CELL_H, r, 0.0, 0.0, 0.0, 0.0, 3, GROW_SECONDS)


def test_is_registered_with_a_title():
    info = next(g for g in GAMES if g.name == "mirror")
    assert info.title == "Magic Mirror"
    assert info.factory is MirrorScene


def test_the_camera_is_open_only_while_the_game_is_on_screen(ctx, cam):
    ctx.camera = cam
    app = App(ctx, GAMES, start="mirror")
    assert (cam.started, cam.stopped) == (1, 0)
    app._to_menu()
    assert cam.stopped == 1
    app._launch("mirror")
    app.close()
    assert (cam.started, cam.stopped) == (2, 2)


def test_the_camera_picture_is_the_background(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.wx, scene.wy = WIDTH / 2, HEIGHT / 2
    scene.draw(screen)
    assert screen.get_at((20, 20))[:3] == (10, 200, 30)


def test_the_first_picture_alone_makes_no_sparkles(scene, cam):
    show(scene, cam, frame(block(10, 5)))
    assert scene.particles == []


def test_movement_makes_sparkles_where_it_happened(scene, cam):
    show(scene, cam, frame(), frame(block(10, 5)))
    assert 0 < len(scene.particles) <= MOTION_SPARKS
    for p in scene.particles:
        assert 10 * CELL_W - 20 <= p.x <= 13 * CELL_W + 20
        assert 5 * CELL_H - 20 <= p.y <= 8 * CELL_H + 20
    assert "chime" in scene.ctx.sound.played


def test_a_still_room_makes_nothing(scene, cam):
    show(scene, cam, frame(), frame(), frame())
    assert scene.particles == []
    assert scene.ctx.sound.played == []


def test_lots_of_movement_adds_only_a_few_sparkles_per_picture(scene, cam):
    half = [(x, y) for x in range(GRID_W // 2) for y in range(GRID_H)]
    show(scene, cam, frame(), frame(half))
    assert len(scene.particles) == MOTION_SPARKS


def test_the_movement_chime_does_not_repeat_every_picture(scene, cam):
    show(scene, cam, frame(), frame(block(4, 4)), frame(), frame(block(4, 4)), frame())
    assert scene.ctx.sound.played.count("chime") == 1


def test_waving_through_a_bubble_pops_it(scene, cam):
    scene.wx, scene.wy = WAND_EDGE, WAND_EDGE
    scene.bubbles = [still_bubble(20, 9)]
    show(scene, cam, frame(), frame(block(19, 8)))
    assert scene.bubbles == []
    assert "pop" in scene.ctx.sound.played


def test_movement_elsewhere_leaves_a_bubble_alone(scene, cam):
    scene.wx, scene.wy = WAND_EDGE, WAND_EDGE
    scene.bubbles = [still_bubble(20, 9)]
    show(scene, cam, frame(), frame(block(2, 2)))
    assert len(scene.bubbles) == 1


def test_one_flickering_cell_does_not_pop_a_bubble(scene, cam):
    scene.wx, scene.wy = WAND_EDGE, WAND_EDGE
    scene.bubbles = [still_bubble(20, 9)]
    show(scene, cam, frame(), frame([(20, 9)]))
    assert len(scene.bubbles) == 1


def test_a_bubble_still_growing_cannot_pop(scene, cam):
    scene.wx, scene.wy = WAND_EDGE, WAND_EDGE
    bubble = still_bubble(20, 9)
    bubble.age = 0.0
    scene.bubbles = [bubble]
    show(scene, cam, frame(), frame(block(19, 8)))
    assert len(scene.bubbles) == 1


def test_the_wand_pops_a_bubble_it_touches(scene):
    scene.bubbles = [still_bubble(20, 9)]
    scene.wx, scene.wy = scene.bubbles[0].x, scene.bubbles[0].y
    scene.update(0.016)
    assert scene.bubbles == []


def test_popped_bubbles_come_back(scene):
    scene.wx, scene.wy = WAND_EDGE, WAND_EDGE
    bubble = still_bubble(20, 9)
    scene.bubbles = [bubble]
    scene._pop(bubble)
    for _ in range(round((RESPAWN_SECONDS + 0.1) / 0.02)):
        scene.update(0.02)
    assert len(scene.bubbles) == 1


def test_bubbles_that_float_off_the_top_return_from_below(ctx):
    scene = MirrorScene(ctx)
    scene.wx, scene.wy = WAND_EDGE, HEIGHT - WAND_EDGE
    for _ in range(3000):
        scene.update(0.02)
    assert len(scene.bubbles) + len(scene.pending) == BUBBLE_COUNT
    assert all(b.y - b.r <= HEIGHT + 1 for b in scene.bubbles)


@pytest.mark.parametrize(
    "button, kind, sound",
    [
        (0, "star", "sparkle"),
        (1, "heart", "giggle"),
        (2, "dot", "whoosh"),
        (3, "confetti", "cheer"),
    ],
)
def test_each_button_casts_its_own_spell(scene, button, kind, sound):
    scene.handle(press(button))
    assert scene.particles and {p.kind for p in scene.particles} == {kind}
    assert scene.ctx.sound.played == [sound]
    assert scene.pulse > 0


def test_any_button_number_casts_something(scene):
    for button in range(8):
        before = len(scene.particles)
        scene.handle(press(button))
        assert len(scene.particles) > before


def test_particles_fade_away(scene):
    for button in range(4):
        scene.handle(press(button))
    for _ in range(200):
        scene.update(0.02)
    assert scene.particles == []


def test_mashing_never_grows_past_the_cap(scene):
    for i in range(400):
        scene.handle(press(i % 8))
        scene.update(0.005)
        assert len(scene.particles) <= PARTICLE_CAP


def test_a_direction_moves_the_wand_and_leaves_a_trail(scene):
    x = scene.wx
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.wx == x + MOVE_STEP
    assert scene.particles and all(p.kind == "star" for p in scene.particles)


def test_the_stick_glides_the_wand_and_it_stays_on_screen(scene):
    scene.handle(Action(Kind.STEER, x=1.0, y=-1.0))
    for _ in range(300):
        scene.update(0.02)
    assert (scene.wx, scene.wy) == (WIDTH - WAND_EDGE, WAND_EDGE)


def test_settle_stops_the_wand(scene):
    scene.handle(Action(Kind.STEER, x=1.0))
    scene.settle()
    x = scene.wx
    scene.update(0.1)
    assert scene.wx == x


def test_without_a_camera_it_draws_the_twilight_art_with_bubbles_and_a_wand(ctx, screen):
    scene = MirrorScene(ctx)
    assert scene.BACKDROP == "mirror_background"
    scene.bubbles = []
    scene.handle(press(0))
    scene.update(0.1)
    scene.draw(screen)
    art = ctx.art.get("mirror_background")
    spots = [(x, y) for x in range(0, WIDTH, 40) for y in range(0, HEIGHT, 40)]
    assert len({tuple(screen.get_at(spot))[:3] for spot in spots}) > 20
    same = sum(screen.get_at(s)[:3] == art.get_at(s)[:3] for s in spots)
    assert same > len(spots) * 0.9  # the art, with only a few sprites over it


def test_a_few_stars_twinkle_over_the_upper_sky_only(ctx, screen):
    scene = MirrorScene(ctx)
    assert 0 < len(scene._stars) <= 14
    assert all(y < 330 for _, y, _, _ in scene._stars)
    scene.bubbles = []
    stars = scene._stars

    def star_pixels(time):
        """The pixels the stars add over the art at this moment (the wand is the same)."""
        scene.time = time
        scene._stars = stars
        scene.draw(screen)
        with_stars = screen.copy()
        scene._stars = []
        scene.draw(screen)
        return {
            (x, y): tuple(with_stars.get_at((x, y)))[:3]
            for x in range(WIDTH)
            for y in range(330 + 8)
            if with_stars.get_at((x, y)) != screen.get_at((x, y))
        }

    first = star_pixels(0.0)
    later = star_pixels(1.0)
    assert first and later
    assert first != later  # the stars themselves change, not just the wand
    for pixels in (first, later):
        assert all(min(abs(x - sx) + abs(y - sy) for sx, sy, _, _ in stars) <= 8 for x, y in pixels)


def test_a_camera_that_goes_silent_gives_way_to_the_twilight_art(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    for _ in range(round((VIDEO_TIMEOUT + 0.2) / 0.05)):
        scene.update(0.05)
    assert scene.video is None
    scene.draw(screen)
    assert screen.get_at((20, 20))[:3] != (10, 200, 30)
    show(scene, cam, frame(), frame(block(10, 5)))  # and it picks up again when frames return
    assert scene.video is not None and scene.particles


def test_drawing_every_spell_and_size_works(scene, cam, screen):
    show(scene, cam, frame())
    scene.bubbles = [still_bubble(6, 6), still_bubble(26, 6)]
    scene.bubbles[0].age = 0.0
    for button in range(4):
        scene.handle(press(button))
    for _ in range(120):
        scene.update(0.02)
        scene.draw(screen)
    assert len(scene._sprites) > 10


def test_spell_particles_start_where_they_should(scene):
    scene.wx, scene.wy = 400.0, 300.0
    scene.handle(press(0))
    assert all(math.hypot(p.x - 400, p.y - 300) < 1 for p in scene.particles)
    scene.particles.clear()
    scene.handle(press(1))
    assert all(p.y < 0 and 0 <= p.x <= WIDTH for p in scene.particles)


def test_the_wand_glow_covers_half_the_pixels_it_used_to(scene, screen):
    sizes = []
    real = scene._sprites.get

    def spy(kind, colour, size):
        if kind == "glow":
            sizes.append(size)
        return real(kind, colour, size)

    scene._sprites.get = spy
    scene.handle(press(0))  # a spell swells the wand to its biggest
    scene.draw(screen)
    old = WAND_SIZE * 2.0 * 1.4  # the old glow at full swell
    assert sizes and max(sizes) ** 2 <= old**2 / 2 + 1
