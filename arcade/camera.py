"""Webcam frames for the Magic Mirror: mirrored, fitted to the screen, with a brightness grid.

Frames stay in memory for one draw and are never saved or sent anywhere.

Check a camera by hand: `uv run python -m arcade.camera`.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pygame

from arcade.scene import HEIGHT, WIDTH

GRID_W, GRID_H = 32, 18  # one brightness value per 40 x 40 pixel cell of the screen
SAMPLE_SIZE = (GRID_W * 5, GRID_H * 5)  # 160 x 90: each grid cell averages 5 x 5 samples
REQUEST_SIZE = (640, 480)  # every USB webcam offers this uncompressed at 30 frames a second
MAX_DEVICES = 2  # a webcam is /dev/video0 plus a metadata node; a Pi's higher nodes are codecs
FIRST_FRAME_SECONDS = 2.0  # a node that opens but shows nothing in this long is not a camera
RING_SIZE = 3  # reused full-screen images, so the one the game is drawing is never rewritten
IDLE_SECONDS = 0.004  # the capture thread's nap while no picture is ready (30 come a second)
SMALL_SIZE = (320, 180)  # the picture faces are looked for in: YuNet takes about 16 ms on the Pi


@dataclass(frozen=True)
class Frame:
    image: pygame.Surface  # WIDTH x HEIGHT, flipped left to right like a mirror
    grid: bytes  # GRID_W * GRID_H brightness values (0..255), row by row, same flip
    small: bytes  # the same mirrored view as RGB bytes, row by row, at small_size
    small_size: tuple[int, int]


def _crop(size: tuple[int, int]) -> pygame.Rect:
    """The largest centred part of a camera picture with the screen's shape."""
    w, h = size
    if w * HEIGHT > h * WIDTH:
        cw = max(1, h * WIDTH // HEIGHT)
        return pygame.Rect((w - cw) // 2, 0, cw, h)
    ch = max(1, w * HEIGHT // WIDTH)
    return pygame.Rect(0, (h - ch) // 2, w, ch)


def make_frame(raw: pygame.Surface, into: pygame.Surface | None = None) -> Frame:
    """Mirror and fit a camera picture. `into` is reused for the image when its format fits."""
    view = pygame.transform.flip(raw.subsurface(_crop(raw.get_size())), True, False)
    if pygame.display.get_surface() is not None:
        view = view.convert()  # the screen's own format, so drawing it is a plain copy
    elif view.get_bitsize() < 24:
        deep = pygame.Surface(view.get_size(), 0, 32)
        deep.blit(view, (0, 0))
        view = deep
    # Averaging every pixel of the view costs 3.5 ms on the Pi. Picking every few pixels first
    # and averaging only those gives the same one brightness per cell at a fraction of it.
    sample = pygame.transform.scale(view, SAMPLE_SIZE)
    small = pygame.transform.smoothscale(sample, (GRID_W, GRID_H))
    grid = pygame.image.tobytes(small, "RGB")[1::3]  # green is close enough to brightness
    # A plain pick-every-few-pixels scale: almost free, and sharp enough for finding faces.
    face_view = pygame.image.tobytes(pygame.transform.scale(view, SMALL_SIZE), "RGB")
    if into is not None and into.get_masks() == view.get_masks():
        image = pygame.transform.scale(view, (WIDTH, HEIGHT), into)
    else:
        image = pygame.transform.scale(view, (WIDTH, HEIGHT))
    return Frame(image, grid, face_view, SMALL_SIZE)


def _ordered(devices: list[Any]) -> list[Any]:
    """Lowest device number first: /dev/video0 before /dev/video10."""

    def number(item: tuple[int, Any]) -> tuple[int, int]:
        index, device = item
        match = re.search(r"(\d+)$", device) if isinstance(device, str) else None
        return (int(match.group(1)) if match else index, index)

    return [device for _, device in sorted(enumerate(devices), key=number)]


def _stop(cam: Any) -> None:
    if cam is None:
        return
    try:
        cam.stop()
    except Exception:  # a camera that is already gone has nothing left to stop
        pass


def _delivers(cam: Any, cancelled: Callable[[], bool]) -> bool:
    """True once the opened device has a picture ready."""
    query = getattr(cam, "query_image", None)
    if query is None:
        return True
    deadline = time.monotonic() + FIRST_FRAME_SECONDS
    while time.monotonic() < deadline and not cancelled():
        if query():
            return True
        time.sleep(0.02)
    return False


def open_first(backend: Any, cancelled: Callable[[], bool] = lambda: False) -> Any:
    """The first device that opens and shows a picture, started; None when there is none."""
    try:
        backend.init()
        devices = _ordered(list(backend.list_cameras()))[:MAX_DEVICES]
    except Exception:  # no camera support on this machine: the mirror plays without one
        return None
    for device in devices:
        if cancelled():
            return None
        cam = None
        try:
            cam = backend.Camera(device, REQUEST_SIZE, "RGB")
            cam.start()
            if _delivers(cam, cancelled):
                return cam
        except Exception:  # busy, unplugged, or not a camera at all: try the next one
            pass
        _stop(cam)
    return None


def _pygame_backend() -> Any:
    import pygame.camera

    return pygame.camera


class Camera:
    """A webcam that is only open between start() and stop().

    A helper thread opens the device and then keeps reading it: each picture is mirrored and
    fitted there (make_frame takes 5 to 12 ms on the Pi, and pygame lets go of Python's lock
    while it scales), so the game loop only picks up finished frames. poll() never waits and
    never touches the device; stop() returns at once and the thread releases the device.
    """

    def __init__(self, backend: Any = None) -> None:
        self._backend = backend
        self._lock = threading.Lock()  # guards everything below that both threads use
        self._opening = threading.Lock()  # one device open at a time, held until it is released
        self._generation = 0
        self._wanted = False
        self._ready: Frame | None = None  # finished and not handed over yet
        self._handed: pygame.Surface | None = None  # the image the game may still be drawing
        self._raw_size: tuple[int, int] | None = None  # the device's picture size, for main()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        with self._lock:
            if self._wanted:
                return
            self._wanted = True
            self._generation += 1
            generation = self._generation
        self.thread = threading.Thread(target=self._run, args=(generation,), daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Cancel at once; the capture thread stops the device itself."""
        with self._lock:
            self._wanted = False
            self._generation += 1
            self._ready = None
            self._handed = None

    def poll(self) -> Frame | None:
        """The newest finished picture not handed over before, else None (also with no camera)."""
        with self._lock:
            frame, self._ready = self._ready, None
            if frame is not None:
                self._handed = frame.image
        return frame

    def _run(self, generation: int) -> None:
        def cancelled() -> bool:
            return generation != self._generation

        # The lock is held until the device is stopped, so a start() right after a stop()
        # waits here for the device to be free instead of finding it busy.
        with self._opening:
            if cancelled():
                return
            try:
                backend = self._backend or _pygame_backend()
            except ImportError:
                return
            cam = open_first(backend, cancelled)
            if cam is None:
                return
            try:
                self._capture(cam, generation)
            finally:
                _stop(cam)

    def _capture(self, cam: Any, generation: int) -> None:
        """Read, prepare and publish pictures until cancelled or the device fails."""
        query = getattr(cam, "query_image", None)
        # Three images: the one the game is drawing, one finished and waiting, and one to write.
        ring: list[pygame.Surface | None] = [None] * RING_SIZE
        slot = 0
        while generation == self._generation:
            try:
                if query is not None and not query():
                    time.sleep(IDLE_SECONDS)
                    continue
                raw = cam.get_image()
                with self._lock:
                    waiting = self._ready.image if self._ready is not None else None
                    busy = {id(waiting), id(self._handed)}
                # At most two images are busy, so one of the three is always free to write.
                while ring[slot] is not None and id(ring[slot]) in busy:
                    slot = (slot + 1) % RING_SIZE
                frame = make_frame(raw, ring[slot])
            except Exception:  # unplugged mid-game: end here, the game carries on without it
                return
            ring[slot] = frame.image
            slot = (slot + 1) % RING_SIZE
            with self._lock:
                if generation != self._generation:
                    return
                self._ready = frame
                self._raw_size = raw.get_size()


def main() -> int:
    """Print whether a camera opens and how many pictures a second it gives."""
    pygame.init()
    backend = _pygame_backend()
    try:
        backend.init()
        print("devices:", _ordered(list(backend.list_cameras())))
    except Exception as error:
        print(f"FAIL: no camera support here ({error})")
        return 1
    camera = Camera(backend)
    camera.start()
    # Wait for the first picture (each device gets FIRST_FRAME_SECONDS), then count for 3 s.
    deadline = time.monotonic() + FIRST_FRAME_SECONDS * MAX_DEVICES + 1.0
    first = None
    while first is None and camera.thread.is_alive() and time.monotonic() < deadline:
        first = camera.poll()
        time.sleep(0.005)
    frames = 0
    if first is not None:
        start = time.monotonic()
        while time.monotonic() - start < 3.0:
            if camera.poll() is not None:
                frames += 1
            time.sleep(0.005)
    size = camera._raw_size
    camera.stop()
    if not frames or size is None:
        print("FAIL: no camera gave a picture")
        return 1
    print(f"PASS: {frames / 3.0:.0f} pictures a second at {size[0]}x{size[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
