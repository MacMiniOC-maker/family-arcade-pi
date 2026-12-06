import math
import os

import pytest

from arcade import tilt
from arcade.tilt import (
    ABS_X,
    ABS_Y,
    ABS_Z,
    DEADZONE,
    EV_ABS,
    EV_SYN,
    EVENT,
    GRAVITY,
    NEUTRAL_SECONDS,
    PITCH_FULL,
    ROLL_FULL,
    SHAKE_FADE_SECONDS,
    SHAKE_FULL,
    SYN_REPORT,
    MotionTiltSource,
    jolt,
    tilt_from_accel,
)

ROLL = int(GRAVITY * ROLL_FULL)  # raw X reading for full steering
FULL_TIP = math.degrees(PITCH_FULL)


def held(degrees):
    """Y and Z readings for a pad whose far edge is tipped down by this many degrees."""
    angle = math.radians(degrees)
    return (ABS_Y, round(GRAVITY * math.cos(angle))), (ABS_Z, round(GRAVITY * math.sin(angle)))


def test_zero_is_zero():
    assert tilt_from_accel(0) == 0.0


def test_full_scale_is_one_either_way():
    assert tilt_from_accel(8192) == pytest.approx(1.0)
    assert tilt_from_accel(-8192) == pytest.approx(-1.0)


def test_clamps_beyond_range():
    assert tilt_from_accel(30000) == 1.0
    assert tilt_from_accel(-30000) == -1.0


def test_deadzone_gives_zero_and_rescales_outside():
    assert tilt_from_accel(800) == 0.0  # 0.0977 of range, inside 0.1
    assert tilt_from_accel(-800) == 0.0
    assert tilt_from_accel(4096) == pytest.approx(0.4 / 0.9)
    assert 0.0 < tilt_from_accel(900) < 0.02  # continuous at the edge of the deadzone


def test_custom_range_and_deadzone():
    assert tilt_from_accel(500, raw_range=1000, deadzone=0.0) == pytest.approx(0.5)
    assert tilt_from_accel(500, raw_range=1000, deadzone=0.5) == 0.0


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Pad:
    """A pretend motion device: a pipe the test writes kernel events into."""

    def __init__(self):
        self.read_fd, self.write_fd = os.pipe()
        os.set_blocking(self.read_fd, False)

    def send(self, *events):
        for code, value in events:
            os.write(self.write_fd, EVENT.pack(0, 0, EV_ABS, code, value))

    def unplug(self):
        os.close(self.write_fd)


def opener(pads):
    """An opener over a dict of node name -> Pad that the test can change."""
    return lambda skip: {node: p.read_fd for node, p in pads.items() if node not in skip}


@pytest.fixture
def pad():
    return Pad()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def source(pad, clock):
    return MotionTiltSource(opener({"event5": pad}), clock)


def tip(source, pad, clock, degrees, frames=30):
    y = 0.0
    for _ in range(frames):
        clock.now += 1 / 60
        pad.send(*held(degrees))
        y = source.value()[1]
    return y


def test_no_device_means_no_reading():
    source = MotionTiltSource(lambda skip: {})
    assert source.available is False
    assert source.value() is None


def test_a_device_that_cannot_be_opened_means_no_reading():
    def boom(skip):
        raise PermissionError("no access")

    source = MotionTiltSource(boom)
    assert source.available is False
    assert source.value() is None


def test_no_reading_until_the_pad_reports(source):
    assert source.available is True
    assert source.value() is None


def test_a_level_pad_steers_nowhere(source, pad):
    pad.send((ABS_X, 0), *held(0))
    assert source.value() == (0.0, 0.0)


def test_left_side_down_steers_left(source, pad):
    pad.send((ABS_X, ROLL))  # the sensor reads positive X when the left side is lower
    assert source.value()[0] == pytest.approx(-1.0)


def test_right_side_down_steers_right(source, pad):
    pad.send((ABS_X, -ROLL))
    assert source.value()[0] == pytest.approx(1.0)


def test_full_steering_needs_only_thirty_degrees(source, pad):
    pad.send((ABS_X, -GRAVITY))  # the pad on its side
    assert source.value()[0] == 1.0
    assert ROLL_FULL == 0.5


def test_a_slightly_tilted_pad_does_not_drift(source, pad):
    pad.send((ABS_X, int(ROLL * DEADZONE) - 5))
    assert source.value()[0] == 0.0


def test_the_reading_is_held_between_reports(source, pad):
    pad.send((ABS_X, -ROLL))
    assert source.value()[0] == pytest.approx(1.0)
    for _ in range(5):
        assert source.value()[0] == pytest.approx(1.0)


def test_shaky_readings_are_smoothed(source, pad):
    pad.send((ABS_X, 0))
    source.value()
    pad.send((ABS_X, -ROLL))
    x = source.value()[0]
    assert 0.0 < x < 1.0
    for _ in range(30):
        pad.send((ABS_X, -ROLL))
        x = source.value()[0]
    assert x == pytest.approx(1.0, abs=0.01)


def test_many_reports_in_one_frame_are_averaged(source, pad):
    pad.send(*[(ABS_X, v) for v in (-ROLL - 400, -ROLL + 400) * 20])
    assert source.value()[0] == pytest.approx(1.0)


def test_other_events_are_ignored(source, pad):
    os.write(pad.write_fd, EVENT.pack(0, 0, 0, 0, 0))  # a sync marker
    os.write(pad.write_fd, EVENT.pack(0, 0, EV_ABS, 3, 30000))  # a gyro axis
    assert source.value() is None


def test_half_an_event_waits_for_its_other_half(source, pad):
    packed = EVENT.pack(0, 0, EV_ABS, ABS_X, -ROLL)
    os.write(pad.write_fd, packed[:10])
    assert source.value() is None
    os.write(pad.write_fd, packed[10:])
    assert source.value()[0] == pytest.approx(1.0)


@pytest.mark.parametrize("hold", [0, 10, 45, -60, -90, -120])
def test_tipping_forward_points_up_and_back_points_down_however_it_is_held(
    source, pad, clock, hold
):
    # hold 0 is flat on the lap; -90 is upright, facing the child.
    pad.send((ABS_X, 0), *held(hold))
    assert source.value() == (0.0, 0.0)
    assert tip(source, pad, clock, hold + FULL_TIP) < -0.8
    assert tip(source, pad, clock, hold - FULL_TIP, frames=60) > 0.8


def test_level_follows_how_the_pad_is_held(source, pad, clock):
    pad.send((ABS_X, 0), *held(0))
    source.value()
    y = tip(source, pad, clock, 20, frames=int(NEUTRAL_SECONDS * 6 * 60))
    assert y == 0.0  # the new hold has become level


def test_a_pad_on_its_side_has_no_up_or_down(source, pad):
    pad.send((ABS_X, GRAVITY), (ABS_Y, 300), (ABS_Z, -200))
    assert source.value() == (-1.0, 0.0)


def test_with_two_pads_the_one_tilted_furthest_steers(clock):
    first, second = Pad(), Pad()
    source = MotionTiltSource(opener({"event5": first, "event9": second}), clock)
    first.send((ABS_X, 0), *held(0))
    second.send((ABS_X, -ROLL), *held(0))
    assert source.value() == (pytest.approx(1.0), 0.0)
    x = 0.0
    for _ in range(30):
        second.send((ABS_X, 0))
        first.send((ABS_X, ROLL))
        x = source.value()[0]
    assert x == pytest.approx(-1.0, abs=0.01)


def test_a_second_pad_connected_later_is_picked_up(pad, clock):
    pads = {"event5": pad}
    source = MotionTiltSource(opener(pads), clock)
    pad.send((ABS_X, 0))
    assert source.value()[0] == 0.0
    pads["event9"] = Pad()
    pads["event9"].send((ABS_X, -ROLL))
    assert source.value()[0] == 0.0
    clock.now += 2.0
    assert source.value()[0] == pytest.approx(1.0)


def test_an_unplugged_pad_reads_none_and_is_found_again(pad, clock):
    pads = {"event5": pad}
    source = MotionTiltSource(opener(pads), clock)
    pad.send((ABS_X, -ROLL))
    assert source.value()[0] == pytest.approx(1.0)
    pad.unplug()
    del pads["event5"]
    assert source.value() is None
    assert source.available is False
    pads["event5"] = Pad()
    clock.now += 1.9
    assert source.value() is None and source.available is False
    clock.now += 0.1
    assert source.value() is None  # found again, but no reading yet
    assert source.available is True
    pads["event5"].send((ABS_X, ROLL))
    assert source.value()[0] == pytest.approx(-1.0)


def test_pads_are_looked_for_only_every_two_seconds(clock):
    calls = []
    source = MotionTiltSource(lambda skip: calls.append(1) or {}, clock)
    assert len(calls) == 1
    for _ in range(3):
        clock.now += 0.5
        source.value()
    assert len(calls) == 1
    clock.now += 0.5
    source.value()
    assert len(calls) == 2


def test_finds_motion_devices_by_name_and_skips_ones_already_open(tmp_path, monkeypatch):
    names = {"event3": "DualSense Wireless Controller", "event5": "DualSense Motion Sensors"}
    files = []
    for node, name in names.items():
        folder = tmp_path / node / "device"
        folder.mkdir(parents=True)
        (folder / "name").write_text(name + "\n")
        files.append(str(folder / "name"))
    opened = []
    monkeypatch.setattr(tilt.glob, "glob", lambda pattern: files)
    monkeypatch.setattr(tilt.os, "open", lambda path, flags: opened.append(path) or 7)
    assert tilt.open_motion_devices() == {"event5": 7}
    assert opened == ["/dev/input/event5"]
    assert tilt.open_motion_devices(skip={"event5"}) == {}


def test_no_motion_device_on_this_machine(monkeypatch):
    monkeypatch.setattr(tilt.glob, "glob", lambda pattern: [])
    assert tilt.open_motion_devices() == {}


# shake


def report(pad, x, y, z):
    """One full sensor report: three axes, then the kernel's end-of-report marker."""
    pad.send((ABS_X, x), (ABS_Y, y), (ABS_Z, z))
    os.write(pad.write_fd, EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0))


def frame(source, clock, seconds=1 / 60):
    clock.now += seconds
    source.value()
    return source.shake()


def test_jolt_is_zero_at_rest_and_full_at_one_and_a_half_g_extra():
    assert jolt(0, GRAVITY, 0) == 0.0
    assert jolt(GRAVITY, 0, 0) == 0.0  # at rest on its side is still one g
    assert jolt(0, GRAVITY * (1 + SHAKE_FULL), 0) == pytest.approx(1.0)
    assert jolt(0, GRAVITY * 1.75, 0) == pytest.approx(0.5)
    assert jolt(0, GRAVITY * 9, 0) == 1.0
    assert jolt(0, 0, 0) == pytest.approx(1 / SHAKE_FULL)  # free fall is a jolt too


def test_no_pad_means_no_shake():
    source = MotionTiltSource(lambda skip: {})
    source.value()
    assert source.shake() == 0.0


def test_a_still_pad_gives_no_shake(source, pad, clock):
    for _ in range(30):
        report(pad, 0, GRAVITY, 0)
        assert frame(source, clock) == 0.0


def test_a_jolt_gives_shake(source, pad, clock):
    report(pad, 0, GRAVITY, 0)
    frame(source, clock)
    report(pad, 0, round(GRAVITY * 2.5), 0)
    assert frame(source, clock) == pytest.approx(1.0)


def test_the_hardest_report_in_a_frame_counts(source, pad, clock):
    report(pad, 0, GRAVITY, 0)
    report(pad, 0, round(GRAVITY * 1.75), 0)
    report(pad, 0, GRAVITY, 0)
    assert frame(source, clock) == pytest.approx(0.5, abs=0.01)


def test_axes_without_an_end_of_report_marker_make_no_shake(source, pad, clock):
    pad.send((ABS_X, 0), (ABS_Y, GRAVITY * 3), (ABS_Z, 0))
    assert frame(source, clock) == 0.0


def test_an_axis_left_out_of_a_report_keeps_its_last_value(source, pad, clock):
    report(pad, 0, GRAVITY, 0)
    frame(source, clock)
    pad.send((ABS_X, round(GRAVITY * 1.5)))  # only X changed; Y still holds gravity
    os.write(pad.write_fd, EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0))
    expected = jolt(round(GRAVITY * 1.5), GRAVITY, 0)
    assert frame(source, clock) == pytest.approx(expected)


def test_shake_fades_once_the_pad_is_still(source, pad, clock):
    report(pad, 0, GRAVITY * 3, 0)
    assert frame(source, clock) == 1.0
    report(pad, 0, GRAVITY, 0)
    step = SHAKE_FADE_SECONDS / 6  # frames shorter than the 0.1 s cap on one frame's time
    for _ in range(3):
        half = frame(source, clock, step)
    assert half == pytest.approx(0.5)
    for _ in range(3):
        rest = frame(source, clock, step)
    assert rest == pytest.approx(0.0, abs=1e-9)
    assert frame(source, clock) == 0.0


def test_with_two_pads_the_harder_shake_counts(clock):
    first, second = Pad(), Pad()
    source = MotionTiltSource(opener({"event5": first, "event9": second}), clock)
    report(first, 0, round(GRAVITY * 1.75), 0)
    report(second, 0, round(GRAVITY * 2.5), 0)
    assert frame(source, clock) == pytest.approx(1.0)
    report(first, 0, round(GRAVITY * 1.75), 0)
    report(second, 0, GRAVITY, 0)
    for _ in range(10):  # long enough for the hard jolt to fade
        frame(source, clock, 0.05)
    report(first, 0, round(GRAVITY * 1.75), 0)
    assert frame(source, clock) == pytest.approx(0.5, abs=0.01)
