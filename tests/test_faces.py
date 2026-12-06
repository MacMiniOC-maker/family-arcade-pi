import hashlib
import sys
import threading
import time

import pygame
import pytest

from arcade import faces
from arcade.camera import SMALL_SIZE, make_frame
from arcade.faces import MODEL, Face, FaceTracker, to_screen
from arcade.scene import HEIGHT, WIDTH

WAIT = 5.0
MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
W, H = SMALL_SIZE
PICTURE = bytes(W * H * 3)


def wait_for(condition, seconds=WAIT):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the tracker thread did not get there in time"
        time.sleep(0.001)


class FakeDetector:
    """Records each picture it is shown; can be held inside a detection until released."""

    def __init__(self, found=None, hold=False):
        self.seen = []
        self.found = found or []
        self.go = threading.Event()
        self.inside = threading.Event()
        if not hold:
            self.go.set()

    def __call__(self, pixels, w, h):
        self.inside.set()
        self.go.wait(WAIT)
        self.seen.append(pixels)
        return list(self.found)


def tracker_with(detector, rate=1000.0):
    tracker = FaceTracker(loader=lambda: detector, rate=rate)
    tracker.start()
    return tracker


def picture(n):
    return bytes([n]) * (W * H * 3)


# the bundled model


def test_the_bundled_model_is_the_official_yunet_file():
    assert hashlib.sha256(MODEL.read_bytes()).hexdigest() == MODEL_SHA256


def test_the_real_detector_runs_on_a_camera_picture():
    pytest.importorskip("cv2")
    raw = pygame.Surface((640, 480), 0, 24)
    raw.fill((90, 120, 160))
    pygame.draw.ellipse(raw, (230, 190, 160), pygame.Rect(260, 150, 120, 160))  # a drawn head
    for x in (295, 345):
        pygame.draw.circle(raw, (40, 30, 30), (x, 215), 9)
    frame = make_frame(raw)
    detect = faces.load_detector()
    found = detect(frame.small, *frame.small_size)
    assert isinstance(found, list)
    assert all(isinstance(f, Face) for f in found)


def test_the_haar_fallback_loads_and_runs():
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    detect = faces._haar(cv2, np)
    assert detect(PICTURE, W, H) == []


def test_without_the_neural_detector_the_haar_one_is_used(monkeypatch):
    cv2 = pytest.importorskip("cv2")
    monkeypatch.delattr(cv2, "FaceDetectorYN")
    detect = faces.load_detector()
    assert detect.__qualname__.startswith("_haar")


# coordinates


def test_faces_are_reported_in_screen_coordinates():
    face = to_screen(Face(32, 18, 64, 36, ((40.0, 30.0), (80.0, 30.0))), W, H)
    assert (face.x, face.y, face.w, face.h) == (128, 72, 256, 144)
    assert face.eyes == ((160.0, 120.0), (320.0, 120.0))
    assert face.centre == (256, 144)
    assert to_screen(Face(0, 0, W, H), W, H) == Face(0, 0, WIDTH, HEIGHT)


# the tracker thread


def test_a_picture_handed_in_is_detected_and_published():
    found = [Face(10, 10, 20, 20)]
    tracker = tracker_with(FakeDetector([Face(10, 10, 20, 20)]))
    assert tracker.latest() == (0, [])
    tracker.submit(PICTURE, SMALL_SIZE)
    wait_for(lambda: tracker.latest()[0] == 1)
    assert tracker.available is True
    assert tracker.latest()[1] == [to_screen(f, W, H) for f in found]
    tracker.stop()


def test_the_newest_picture_wins_and_older_ones_are_dropped():
    detector = FakeDetector(hold=True)
    tracker = tracker_with(detector)
    tracker.submit(picture(1), SMALL_SIZE)
    wait_for(detector.inside.is_set)  # busy with picture 1
    for n in (2, 3, 4):
        tracker.submit(picture(n), SMALL_SIZE)
    detector.go.set()
    wait_for(lambda: tracker.latest()[0] == 2)
    time.sleep(0.05)
    assert detector.seen == [picture(1), picture(4)]
    tracker.stop()


def test_detection_is_rate_limited():
    detector = FakeDetector()
    tracker = tracker_with(detector, rate=8.0)
    start = time.monotonic()
    while time.monotonic() - start < 0.5:
        tracker.submit(PICTURE, SMALL_SIZE)
        time.sleep(0.005)
    tracker.stop()
    assert 3 <= len(detector.seen) <= 5  # eight a second for half a second


def test_stop_returns_at_once_even_mid_detection():
    detector = FakeDetector(hold=True)
    tracker = tracker_with(detector)
    tracker.submit(PICTURE, SMALL_SIZE)
    wait_for(detector.inside.is_set)
    start = time.monotonic()
    tracker.stop()
    assert time.monotonic() - start < 0.05
    detector.go.set()
    tracker.thread.join(WAIT)
    assert not tracker.thread.is_alive()
    assert tracker.latest() == (0, [])  # what it found after the stop is not published


def test_an_idle_tracker_stops_at_once():
    tracker = tracker_with(FakeDetector())
    wait_for(lambda: tracker.available is True)
    tracker.stop()
    tracker.thread.join(WAIT)
    assert not tracker.thread.is_alive()


def test_pictures_are_ignored_before_start_and_after_stop():
    detector = FakeDetector()
    tracker = FaceTracker(loader=lambda: detector)
    tracker.submit(PICTURE, SMALL_SIZE)
    tracker.start()
    time.sleep(0.05)
    tracker.stop()
    tracker.submit(PICTURE, SMALL_SIZE)
    time.sleep(0.05)
    assert detector.seen == []


def test_it_can_be_started_again_after_a_stop():
    tracker = tracker_with(FakeDetector([Face(1, 1, 5, 5)]))
    tracker.stop()
    tracker.start()
    tracker.submit(PICTURE, SMALL_SIZE)
    wait_for(lambda: tracker.latest()[1])
    tracker.stop()


def test_a_detector_that_fails_on_one_picture_reports_no_faces_and_carries_on():
    calls = []

    def flaky(pixels, w, h):
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("bad picture")
        return [Face(1, 1, 5, 5)]

    tracker = tracker_with(flaky)
    tracker.submit(PICTURE, SMALL_SIZE)
    wait_for(lambda: tracker.latest()[0] == 1)
    assert tracker.latest()[1] == []
    tracker.submit(PICTURE, SMALL_SIZE)
    wait_for(lambda: tracker.latest()[0] == 2)
    assert len(tracker.latest()[1]) == 1
    tracker.stop()


def test_a_missing_opencv_makes_the_tracker_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", None)  # `import cv2` now raises ImportError
    tracker = FaceTracker()
    tracker.start()
    tracker.thread.join(WAIT)
    assert tracker.available is False
    tracker.submit(PICTURE, SMALL_SIZE)
    assert tracker.latest() == (0, [])
    tracker.stop()


def test_a_broken_opencv_makes_the_tracker_unavailable():
    def broken():
        raise RuntimeError("bad build")

    tracker = FaceTracker(loader=broken)
    tracker.start()
    tracker.thread.join(WAIT)
    assert tracker.available is False
