import pygame
import pytest

from arcade.__main__ import parse_args, run


def test_defaults():
    args = parse_args([])
    assert args.windowed is False
    assert args.minutes == 10.0


def test_options():
    args = parse_args(["--windowed", "--minutes", "0.5"])
    assert args.windowed is True
    assert args.minutes == 0.5


def test_tilt_is_always_on_and_harmless_without_a_pad():
    def on_frame(app, frame):
        if frame == 0:
            from arcade.tilt import MotionTiltSource

            assert isinstance(app.scene.ctx.steering, MotionTiltSource)
        if frame == 3:
            pygame.event.post(pygame.event.Event(pygame.QUIT))

    assert run(["--windowed"], on_frame=on_frame) == 0


@pytest.mark.parametrize("value", ["0", "-1"])
def test_bad_minutes_rejected(value):
    with pytest.raises(SystemExit):
        parse_args(["--minutes", value])


def test_run_quits_on_event():
    def on_frame(app, frame):
        if frame == 3:
            pygame.event.post(pygame.event.Event(pygame.QUIT))

    assert run(["--windowed"], on_frame=on_frame) == 0
