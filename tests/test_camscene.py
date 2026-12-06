import pygame
import pytest

from arcade.camera import GRID_H, GRID_W, Frame
from arcade.camscene import VIDEO_TIMEOUT, CameraScene
from arcade.scene import HEIGHT, WIDTH

STILL = bytes([100]) * (GRID_W * GRID_H)


class FakeCamera:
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


class Watcher(CameraScene):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.seen = []

    def see(self, frame, cells):
        self.seen.append((frame, cells))


def frame(*cells, colour=(40, 90, 60), grid=None):
    image = pygame.Surface((WIDTH, HEIGHT))
    image.fill(colour)
    data = bytearray(STILL if grid is None else grid)
    for i in cells:
        data[i] = 220
    return Frame(image, bytes(data), b"", (0, 0))


@pytest.fixture
def cam():
    return FakeCamera()


@pytest.fixture
def scene(ctx, cam):
    ctx.camera = cam
    return Watcher(ctx)


def show(scene, cam, *frames):
    for f in frames:
        cam.frames.append(f)
        scene.update(0.016)


def test_the_camera_starts_with_the_scene_and_stops_on_close(scene, cam):
    assert (cam.started, cam.stopped) == (1, 0)
    show(scene, cam, frame())
    scene.close()
    assert cam.stopped == 1
    assert scene.video is None and scene.grid is None


def test_no_camera_is_fine(ctx, screen):
    scene = Watcher(ctx)
    scene.update(0.1)
    scene.draw(screen)
    scene.close()
    assert scene.seen == []


def test_each_new_picture_is_seen_with_the_cells_that_moved(scene, cam):
    first, second, third = frame(), frame(5, 40), frame(5, 40)
    show(scene, cam, first, second, third)
    assert scene.seen == [(first, []), (second, [5, 40]), (third, [])]


def test_no_new_picture_means_nothing_seen(scene):
    scene.update(0.1)
    assert scene.seen == []


def test_a_grid_of_the_wrong_size_has_no_moving_cells(scene, cam):
    short = bytes([100]) * 10
    show(scene, cam, frame(grid=short), frame(3, grid=short))
    assert [cells for _, cells in scene.seen] == [[], []]


def test_the_picture_is_the_background_until_the_camera_goes_quiet(scene, cam, screen):
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.draw(screen)
    assert screen.get_at((20, 20))[:3] == (10, 200, 30)
    for _ in range(round((VIDEO_TIMEOUT + 0.2) / 0.05)):
        scene.update(0.05)
    assert scene.video is None and scene.grid is None
    scene.draw(screen)
    assert screen.get_at((20, 20))[:3] != (10, 200, 30)


def test_a_scene_with_no_named_art_gets_the_night_sky(ctx, screen):
    scene = CameraScene(ctx)
    assert scene.BACKDROP is None
    scene.draw(screen)
    top, bottom = screen.get_at((3, 3)), screen.get_at((3, HEIGHT - 3))
    assert sum(top[:3]) < sum(bottom[:3]) < 400


def test_the_named_art_is_drawn_when_there_is_no_camera_picture(ctx, screen):
    class Styled(CameraScene):
        BACKDROP = "balloons_background"

    scene = Styled(ctx)
    scene.draw(screen)
    art = ctx.art.get("balloons_background")
    spots = [(x, y) for x in range(0, WIDTH, 80) for y in range(0, HEIGHT, 80)]
    assert all(screen.get_at(s)[:3] == art.get_at(s)[:3] for s in spots)


def test_a_camera_picture_covers_the_named_art(ctx, cam, screen):
    class Styled(CameraScene):
        BACKDROP = "balloons_background"

    ctx.camera = cam
    scene = Styled(ctx)
    show(scene, cam, frame(colour=(10, 200, 30)))
    scene.draw(screen)
    assert screen.get_at((20, 20))[:3] == (10, 200, 30)


def test_the_clock_runs(ctx):
    scene = CameraScene(ctx)
    scene.update(0.25)
    scene.update(0.25)
    assert scene.time == pytest.approx(0.5)
