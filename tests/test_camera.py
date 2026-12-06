import threading
import time

import pygame
import pytest

from arcade import camera as camera_module
from arcade.camera import GRID_H, GRID_W, SMALL_SIZE, Camera, make_frame, open_first
from arcade.scene import HEIGHT, WIDTH

RED, BLUE = (255, 0, 0), (0, 0, 255)
WAIT = 5.0  # seconds a test waits for the capture thread before it fails


def halves(size=(640, 480)):
    """A camera picture: red on its left half, blue on its right."""
    raw = pygame.Surface(size, 0, 24)
    raw.fill(RED, pygame.Rect(0, 0, size[0] // 2, size[1]))
    raw.fill(BLUE, pygame.Rect(size[0] // 2, 0, size[0] - size[0] // 2, size[1]))
    return raw


def wait_for(condition, seconds=WAIT):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the capture thread did not get there in time"
        time.sleep(0.001)


class FakeCam:
    """A device that has `pictures` ready; give() makes more. Records which threads used it."""

    def __init__(self, ready=True, pictures=1, picture=None, fail_start=False, slow_stop=False):
        self.ready = ready  # False: opens but never shows a picture
        self.pictures = pictures
        self.picture = picture or halves()
        self.fail_start = fail_start
        self.started = False
        self.stopped = threading.Event()
        self.let_go = threading.Event()  # a slow device releases only once this is set
        if not slow_stop:
            self.let_go.set()
        self.asked = 0
        self.callers = set()
        self.log = []
        self._lock = threading.Lock()

    def _called(self, what):
        self.callers.add(threading.get_ident())
        self.log.append(what)

    def give(self, n=1):
        with self._lock:
            self.pictures += n

    def settle(self):
        """Wait until every picture given so far has been taken and published."""
        wait_for(lambda: self.pictures == 0)
        asked = self.asked
        wait_for(lambda: self.asked > asked)  # the loop came round again, so it published

    def start(self):
        self._called("start")
        if self.fail_start:
            raise pygame.error("device busy")
        self.started = True

    def stop(self):
        self._called("stop")
        self.let_go.wait(WAIT)
        self.stopped.set()

    def query_image(self):
        self._called("query")
        with self._lock:
            self.asked += 1
            return self.ready and self.pictures > 0

    def get_image(self):
        self._called("get")
        with self._lock:
            self.pictures -= 1
        return self.picture


class FakeBackend:
    def __init__(self, cams, fail_init=False):
        self.cams = cams  # device name -> FakeCam
        self.fail_init = fail_init
        self.opened = []

    def init(self):
        if self.fail_init:
            raise pygame.error("no camera support")

    def list_cameras(self):
        return list(self.cams)

    def Camera(self, device, size, mode):  # noqa: N802 (pygame's own name)
        self.opened.append(device)
        return self.cams[device]


@pytest.fixture(autouse=True)
def quick_probe(monkeypatch):
    monkeypatch.setattr(camera_module, "FIRST_FRAME_SECONDS", 0.05)


def started(backend):
    cam = Camera(backend)
    cam.start()
    return cam


def next_frame(cam):
    """The next frame poll() hands over, waiting for the capture thread to finish one."""
    found = []
    wait_for(lambda: found.append(cam.poll()) or found[-1] is not None)
    return found[-1]


def stopped(cam, fake):
    cam.stop()
    cam.thread.join(WAIT)
    assert not cam.thread.is_alive()
    assert fake.stopped.is_set()


# make_frame


def test_the_picture_is_flipped_like_a_mirror_and_fills_the_screen():
    frame = make_frame(halves())
    assert frame.image.get_size() == (WIDTH, HEIGHT)
    assert frame.image.get_at((100, HEIGHT // 2))[:3] == BLUE
    assert frame.image.get_at((WIDTH - 100, HEIGHT // 2))[:3] == RED


def test_the_grid_has_one_brightness_per_cell_and_is_flipped_too():
    raw = pygame.Surface((640, 480), 0, 24)
    raw.fill((255, 255, 255), pygame.Rect(0, 0, 320, 480))  # bright on the camera's left
    grid = make_frame(raw).grid
    assert len(grid) == GRID_W * GRID_H
    row = grid[GRID_W * (GRID_H // 2) : GRID_W * (GRID_H // 2 + 1)]
    assert row[0] < 20 and row[-1] > 235


def test_the_small_face_picture_is_rgb_and_mirrored_like_the_image():
    frame = make_frame(halves())
    w, h = frame.small_size
    assert (w, h) == SMALL_SIZE
    assert len(frame.small) == w * h * 3
    middle = (h // 2) * w * 3
    assert tuple(frame.small[middle + 3 * 5 : middle + 3 * 6]) == BLUE  # left: the camera's right
    assert tuple(frame.small[middle + 3 * (w - 5) : middle + 3 * (w - 4)]) == RED


def test_the_small_face_picture_shows_the_same_crop_as_the_image():
    raw = pygame.Surface((640, 480), 0, 24)
    raw.fill((255, 255, 255), pygame.Rect(0, 60, 640, 360))  # exactly the part that is shown
    frame = make_frame(raw)
    assert set(frame.small) == {255}


def test_a_small_bright_object_shows_up_in_its_own_cell():
    # The 640 x 480 picture is cropped to 640 x 360, so a grid cell is 20 x 20 camera pixels.
    raw = pygame.Surface((640, 480), 0, 24)
    raw.fill((255, 255, 255), pygame.Rect(100, 60 + 200, 20, 20))  # cell column 5, row 10
    grid = make_frame(raw).grid
    col, row = GRID_W - 1 - 5, 10  # flipped like a mirror
    brightest = max(range(len(grid)), key=grid.__getitem__)
    assert brightest == row * GRID_W + col
    assert grid[brightest] > 100
    assert sum(1 for value in grid if value > 30) <= 4  # it stays where it is


@pytest.mark.parametrize("size", [(640, 480), (1280, 720), (320, 240), (480, 640)])
def test_any_camera_shape_is_cropped_not_stretched(size):
    w, h = size
    raw = pygame.Surface(size, 0, 24)
    pygame.draw.circle(raw, (255, 255, 255), (w // 2, h // 2), min(w, h) // 8)
    image = make_frame(raw).image
    spot = [x for x in range(WIDTH) if image.get_at((x, HEIGHT // 2))[0] > 128]
    rows = [y for y in range(HEIGHT) if image.get_at((WIDTH // 2, y))[0] > 128]
    assert abs(len(spot) - len(rows)) <= 8  # a circle stays a circle


def test_the_image_surface_is_reused_between_frames(screen):
    first = make_frame(halves())
    second = make_frame(halves(), first.image)
    assert second.image is first.image


# open_first


def test_the_first_device_that_shows_a_picture_is_used():
    good = FakeCam()
    backend = FakeBackend({"/dev/video0": good, "/dev/video1": FakeCam()})
    assert open_first(backend) is good
    assert backend.opened == ["/dev/video0"]


def test_devices_are_tried_lowest_number_first():
    cams = {"/dev/video10": FakeCam(), "/dev/video1": FakeCam(), "/dev/video0": FakeCam()}
    backend = FakeBackend(cams)
    open_first(backend)
    assert backend.opened == ["/dev/video0"]


def test_a_device_that_fails_or_shows_nothing_is_skipped_and_stopped():
    busy = FakeCam(fail_start=True)
    silent = FakeCam(ready=False)
    backend = FakeBackend({"/dev/video0": busy, "/dev/video1": silent})
    assert open_first(backend) is None
    assert silent.stopped.is_set()


def test_only_the_first_nodes_are_probed():
    cams = {f"/dev/video{i}": FakeCam(ready=False) for i in range(12)}
    backend = FakeBackend(cams)
    open_first(backend)
    assert backend.opened == ["/dev/video0", "/dev/video1"]


# Camera: the capture thread


def test_no_camera_support_means_no_camera():
    assert open_first(FakeBackend({}, fail_init=True)) is None
    cam = started(FakeBackend({}, fail_init=True))
    cam.thread.join(WAIT)
    assert not cam.thread.is_alive()
    assert cam.poll() is None


def test_poll_gives_a_frame_only_when_a_new_picture_is_ready():
    fake = FakeCam()
    cam = started(FakeBackend({"/dev/video0": fake}))
    assert next_frame(cam).image.get_size() == (WIDTH, HEIGHT)
    fake.settle()
    assert cam.poll() is None
    fake.give()
    assert next_frame(cam) is not None
    stopped(cam, fake)


def test_the_same_frame_is_not_handed_over_twice():
    fake = FakeCam()
    cam = started(FakeBackend({"/dev/video0": fake}))
    first = next_frame(cam)
    fake.settle()
    assert [cam.poll() for _ in range(20)] == [None] * 20
    fake.give()
    assert next_frame(cam) is not first
    stopped(cam, fake)


def test_poll_never_calls_the_device_from_the_calling_thread():
    fake = FakeCam()
    cam = started(FakeBackend({"/dev/video0": fake}))
    next_frame(cam)
    for _ in range(3):
        fake.give()
        next_frame(cam)
    stopped(cam, fake)
    assert fake.callers and threading.get_ident() not in fake.callers


def test_poll_before_start_and_after_stop_gives_nothing():
    fake = FakeCam()
    cam = Camera(FakeBackend({"/dev/video0": fake}))
    assert cam.poll() is None
    cam.start()
    fake.settle()  # a finished frame is waiting
    stopped(cam, fake)
    assert cam.poll() is None


def test_stop_returns_before_a_slow_device_is_released():
    fake = FakeCam(slow_stop=True)
    cam = started(FakeBackend({"/dev/video0": fake}))
    next_frame(cam)
    cam.stop()  # would hang here for WAIT seconds if it waited for the device
    assert not fake.stopped.is_set()
    fake.let_go.set()
    cam.thread.join(WAIT)
    assert fake.stopped.is_set()


def test_start_right_after_stop_waits_for_the_device_and_works():
    fake = FakeCam(slow_stop=True)
    backend = FakeBackend({"/dev/video0": fake})
    cam = started(backend)
    next_frame(cam)
    cam.stop()
    fake.give()
    cam.start()
    wait_for(lambda: "stop" in fake.log)
    assert backend.opened == ["/dev/video0"]  # not reopened while the old one is releasing
    fake.let_go.set()
    assert next_frame(cam) is not None
    assert backend.opened == ["/dev/video0", "/dev/video0"]
    starts = [i for i, call in enumerate(fake.log) if call == "start"]
    assert fake.log.index("stop") < starts[1]  # released before it was started again
    stopped(cam, fake)


def test_starting_twice_opens_the_device_once():
    fake = FakeCam()
    backend = FakeBackend({"/dev/video0": fake})
    cam = started(backend)
    cam.start()
    next_frame(cam)
    assert backend.opened == ["/dev/video0"]
    stopped(cam, fake)


def test_it_can_be_started_again_after_a_stop():
    fake = FakeCam()
    backend = FakeBackend({"/dev/video0": fake})
    cam = started(backend)
    next_frame(cam)
    stopped(cam, fake)
    fake.give()
    cam.start()
    assert next_frame(cam) is not None
    assert backend.opened == ["/dev/video0", "/dev/video0"]
    stopped(cam, fake)


def test_a_stop_while_the_device_is_still_opening_closes_it():
    slow = FakeCam(ready=False)
    cam = Camera(FakeBackend({"/dev/video0": slow}))
    cam.start()
    cam.stop()
    cam.thread.join(WAIT)
    assert not cam.thread.is_alive()
    assert cam.poll() is None
    assert slow.stopped.is_set() or not slow.started


def test_three_frames_in_a_row_use_three_different_images(screen):
    fake = FakeCam()
    cam = started(FakeBackend({"/dev/video0": fake}))
    frames = [next_frame(cam)]
    for _ in range(3):
        fake.give()
        frames.append(next_frame(cam))
    first, second, third, fourth = (f.image for f in frames)
    assert len({id(first), id(second), id(third)}) == 3
    assert fourth is first  # the ring is reused, not reallocated
    stopped(cam, fake)


def test_the_image_the_game_is_drawing_is_never_written(screen):
    fake = FakeCam()
    cam = started(FakeBackend({"/dev/video0": fake}))
    drawing = next_frame(cam).image
    fake.give(7)  # the camera keeps going while the game does not ask
    fake.settle()
    assert next_frame(cam).image is not drawing
    stopped(cam, fake)


def test_a_camera_unplugged_mid_game_is_dropped_without_an_error():
    class Broken(FakeCam):
        def get_image(self):
            raise pygame.error("device gone")

    broken = Broken()
    cam = started(FakeBackend({"/dev/video0": broken}))
    cam.thread.join(WAIT)
    assert not cam.thread.is_alive()  # the loop ended
    assert broken.stopped.is_set()
    assert cam.poll() is None
