"""Where the faces are in the camera picture, found on a helper thread.

Privacy: the small picture handed in is looked at once and dropped. Nothing is saved, recorded
or sent anywhere, and the face positions are used only to place the hats on screen.

OpenCV (and numpy) are imported here only, lazily and on the worker thread, so the arcade and
every other game start and run even when OpenCV is missing or broken: the tracker then just
reports `available = False` and the game plays without faces.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from arcade.scene import HEIGHT, WIDTH

MODEL = Path(__file__).resolve().parent.parent / "assets" / "models" / "face_detection_yunet_2023mar.onnx"  # noqa: E501
RATE = 8.0  # detections a second at most: hats are smoothed in the game, the Pi has 4 cores
SCORE = 0.6  # YuNet confidence a face needs; lower finds more faces and more wallpaper
HAAR_FILE = "haarcascade_frontalface_default.xml"

Point = tuple[float, float]


@dataclass(frozen=True)
class Face:
    """One face in screen coordinates (1280 x 720) of the mirrored picture."""

    x: float  # left edge of the box
    y: float  # top edge
    w: float
    h: float
    eyes: tuple[Point, Point] | None = None  # left then right on screen; None from Haar

    @property
    def centre(self) -> Point:
        return (self.x + self.w / 2, self.y + self.h / 2)


# A detector takes RGB bytes, width and height and gives faces in that picture's pixels.
Detector = Callable[[bytes, int, int], list[Face]]


def _yunet(cv2: Any, np: Any) -> Detector:
    """YuNet: a small neural face finder with eye points, bundled in assets/models."""
    model = cv2.FaceDetectorYN.create(str(MODEL), "", (320, 180), SCORE, 0.3, 20)
    size = [0, 0]

    def detect(pixels: bytes, w: int, h: int) -> list[Face]:
        if size != [w, h]:
            model.setInputSize((w, h))
            size[:] = [w, h]
        bgr = cv2.cvtColor(np.frombuffer(pixels, np.uint8).reshape(h, w, 3), cv2.COLOR_RGB2BGR)
        _, found = model.detect(bgr)
        faces = []
        for row in [] if found is None else found:
            a, b = (float(row[4]), float(row[5])), (float(row[6]), float(row[7]))
            eyes = (a, b) if a[0] <= b[0] else (b, a)
            faces.append(Face(float(row[0]), float(row[1]), float(row[2]), float(row[3]), eyes))
        return faces

    return detect


def _haar(cv2: Any, np: Any) -> Detector:
    """The face finder that ships inside OpenCV: boxes only, so hats do not tilt."""
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + HAAR_FILE)
    if cascade.empty():
        raise RuntimeError("no Haar face cascade in this OpenCV")

    def detect(pixels: bytes, w: int, h: int) -> list[Face]:
        rgb = np.frombuffer(pixels, np.uint8).reshape(h, w, 3)
        grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        found = cascade.detectMultiScale(grey, scaleFactor=1.1, minNeighbors=5, minSize=(16, 16))
        return [Face(float(x), float(y), float(fw), float(fh)) for x, y, fw, fh in found]

    return detect


def load_detector() -> Detector:
    """YuNet when it loads, else the Haar cascade. Raises when OpenCV cannot be used at all."""
    import cv2  # inside the function: a missing or broken OpenCV must not stop the arcade
    import numpy as np

    cv2.setNumThreads(1)  # one core for faces; the game and the camera need the others
    try:
        return _yunet(cv2, np)
    except Exception:  # an OpenCV without FaceDetectorYN, or a missing model file
        return _haar(cv2, np)


def to_screen(face: Face, w: int, h: int) -> Face:
    """A face found in a w x h picture, moved to screen coordinates."""
    sx, sy = WIDTH / w, HEIGHT / h
    eyes = None
    if face.eyes is not None:
        eyes = tuple((x * sx, y * sy) for x, y in face.eyes)
    return Face(face.x * sx, face.y * sy, face.w * sx, face.h * sy, eyes)


class FaceTracker:
    """Finds faces in the newest small picture handed in, on its own thread.

    submit() keeps only the newest picture (an older one waiting is dropped, never queued);
    the worker looks at most RATE times a second and publishes what it found under a lock.
    OpenCV lets go of Python's lock while it works, so the game loop is not held up.
    `available` is None until the detector has loaded, then True, or False when it cannot.
    """

    def __init__(self, loader: Callable[[], Detector] = load_detector, rate: float = RATE) -> None:
        self._loader = loader
        self._interval = 1.0 / rate
        self._cond = threading.Condition()  # guards everything below and wakes the worker
        self._generation = 0
        self._running = False
        self._picture: tuple[bytes, int, int] | None = None
        self._faces: list[Face] = []
        self._seq = 0  # goes up with every finished detection, so the game knows what is new
        self.available: bool | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        with self._cond:
            if self._running:
                return
            self._running = True
            self._generation += 1
            generation = self._generation
        self.thread = threading.Thread(target=self._run, args=(generation,), daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Returns at once; the worker finishes the detection it is on and ends."""
        with self._cond:
            self._running = False
            self._generation += 1
            self._picture = None
            self._faces = []
            self._cond.notify_all()

    def submit(self, pixels: bytes, size: tuple[int, int]) -> None:
        """The newest small picture; one still waiting is replaced."""
        with self._cond:
            if not self._running or not pixels:
                return
            self._picture = (pixels, size[0], size[1])
            self._cond.notify_all()

    def latest(self) -> tuple[int, list[Face]]:
        """(detection number, faces in screen coordinates) of the newest finished detection."""
        with self._cond:
            return self._seq, list(self._faces)

    def _run(self, generation: int) -> None:
        def live() -> bool:
            return generation == self._generation

        try:
            detect = self._loader()
        except Exception:  # ImportError or a broken OpenCV: the game plays without faces
            self.available = False
            return
        self.available = True
        last = -self._interval
        while True:
            with self._cond:
                # Sleep until a picture is waiting and the rate allows, or stop() wakes us.
                while live():
                    wait = last + self._interval - time.monotonic()
                    if self._picture is not None and wait <= 0:
                        break
                    self._cond.wait(wait if self._picture is not None else None)
                if not live():
                    return
                pixels, w, h = self._picture
                self._picture = None
            last = time.monotonic()
            try:
                found = [to_screen(f, w, h) for f in detect(pixels, w, h)]
            except Exception:  # one bad picture: report no faces and keep going
                found = []
            with self._cond:
                if not live():
                    return
                self._faces = found
                self._seq += 1
