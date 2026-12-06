"""Controller tilt and shake: the DualSense motion sensor steers, points, and feels a jolt.

Linux shows each pad's sensor as an input device whose name ends "Motion Sensors". Its events
are read here with the standard library alone, so nothing has to be installed or compiled. On
a machine without such a device (a Mac, or no controller) there is simply no reading.
"""

from __future__ import annotations

import glob
import math
import os
import struct
import time
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Protocol

MOTION_SUFFIX = "Motion Sensors"
RETRY_SECONDS = 2.0  # how often newly connected pads are looked for

EVENT = struct.Struct("llHHi")  # the kernel's input_event: seconds, microseconds, type, code, value
EV_SYN = 0  # with code SYN_REPORT (0): the end of one report of every axis that changed
SYN_REPORT = 0
EV_ABS = 3
# The accelerometer reads which way is up, in the pad's own directions:
ABS_X = 0  # across the pad: positive when the pad's left side is lower
ABS_Y = 1  # out of the pad's face: positive (one GRAVITY) when it lies flat, face up
ABS_Z = 2  # far edge to near edge: positive when the far edge is lower
GRAVITY = 8192  # sensor units for one g, so an axis reads GRAVITY * sin(tilt angle)

ROLL_FULL = 0.5  # share of gravity for full steering: 30 degrees of roll
PITCH_FULL = math.radians(24)  # tip this far from how the pad is being held for full up or down
DEADZONE = 0.2  # a pad held roughly level does not drift
SMOOTHING = 0.4  # share of each new reading taken per frame; calms shaky hands
NEUTRAL_SECONDS = 4.0  # how fast "level" follows the way the pad is being held, front to back
PITCH_MIN = 0.3  # share of gravity needed front-to-back; a pad on its side has no pitch to read
SHAKE_FULL = 1.5  # extra acceleration, in g, that counts as the hardest shake (1.0)
SHAKE_FADE_SECONDS = 0.3  # a full shake fades to nothing this fast once the pad is still


class SteeringSource(Protocol):
    def value(self) -> tuple[float, float] | None:
        """Tilt as (x, y), each -1 to 1 with right and down positive; None with no reading."""
        ...

    def shake(self) -> float:
        """How hard the pad was jolted, 0 to 1, as of the last value() call."""
        ...


def jolt(x: float, y: float, z: float) -> float:
    """Shake 0..1 from one raw accelerometer report.

    A pad at rest feels exactly one g (gravity) whichever way it is held, so anything more
    or less than that is the pad being moved.
    """
    extra = abs(math.sqrt(x * x + y * y + z * z) - GRAVITY) / GRAVITY
    return min(1.0, extra / SHAKE_FULL)


def tilt_from_accel(raw: float, raw_range: float = GRAVITY, deadzone: float = 0.1) -> float:
    """Scale a raw reading to -1..1, with a deadzone that is rescaled away."""
    x = max(-1.0, min(1.0, raw / raw_range))
    if abs(x) <= deadzone:
        return 0.0
    return (abs(x) - deadzone) / (1.0 - deadzone) * (1.0 if x > 0 else -1.0)


def open_motion_devices(skip: Collection[str] = ()) -> dict[str, int]:
    """Non-blocking file descriptors for every motion sensor not in `skip`, by node name."""
    found: dict[str, int] = {}
    for name_file in sorted(glob.glob("/sys/class/input/event*/device/name")):
        node = Path(name_file).parent.parent.name  # "event5"
        if node in skip:
            continue
        try:
            if Path(name_file).read_text().strip().endswith(MOTION_SUFFIX):
                found[node] = os.open(f"/dev/input/{node}", os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            continue
    return found


def _wrap(angle: float) -> float:
    """The same angle between -pi and pi."""
    return (angle + math.pi) % math.tau - math.pi


class _Pad:
    """One pad's sensor: smoothed readings turned into roll and pitch."""

    def __init__(self, fd: int) -> None:
        self.fd = fd
        self.tilt: tuple[float, float] | None = None
        self._rest = b""
        self._axes: dict[int, float] = {}
        self._neutral: float | None = None
        self._raw: dict[int, int] = {}  # last unsmoothed reading of each axis, for shake
        self.shake = 0.0

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass

    def _read(self) -> bytes | None:
        """Everything waiting on the device; None when the device is gone."""
        chunks = [self._rest]
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            except OSError:
                return None
            if not data:
                return None
            chunks.append(data)
        return b"".join(chunks)

    def poll(self, dt: float) -> bool:
        """Take in what the pad has reported. False when the pad is gone."""
        data = self._read()
        if data is None:
            return False
        whole = len(data) - len(data) % EVENT.size
        self._rest = data[whole:]
        fresh: dict[int, list[int]] = {ABS_X: [], ABS_Y: [], ABS_Z: []}
        peak = 0.0
        reported = False  # an axis changed since the last end-of-report marker
        for _sec, _usec, kind, code, value in EVENT.iter_unpack(data[:whole]):
            if kind == EV_ABS and code in fresh:
                fresh[code].append(value)
                self._raw[code] = value
                reported = True
            elif kind == EV_SYN and code == SYN_REPORT and reported:
                # The kernel sends only the axes that changed, so the others keep their
                # last value. Shake uses raw readings: smoothing would hide a quick jolt.
                reported = False
                if len(self._raw) == 3:
                    peak = max(peak, jolt(self._raw[ABS_X], self._raw[ABS_Y], self._raw[ABS_Z]))
        self.shake = max(peak, self.shake - dt / SHAKE_FADE_SECONDS, 0.0)
        for code, readings in fresh.items():
            if readings:
                new = sum(readings) / len(readings)
                old = self._axes.get(code)
                self._axes[code] = new if old is None else old + (new - old) * SMOOTHING
        if ABS_X in self._axes:
            x = -tilt_from_accel(self._axes[ABS_X], GRAVITY * ROLL_FULL, DEADZONE)
            self.tilt = (x, self._pitch(dt))
        return True

    def _pitch(self, dt: float) -> float:
        """Up or down from the pad's front-to-back angle, measured from how it is being held.

        An angle (not one raw axis) keeps the response even whether the pad is held flat,
        upright, or anywhere between.
        """
        y, z = self._axes.get(ABS_Y), self._axes.get(ABS_Z)
        if y is None or z is None or math.hypot(y, z) < GRAVITY * PITCH_MIN:
            return 0.0
        pitch = math.atan2(z, y)
        if self._neutral is None:
            self._neutral = pitch
        else:
            follow = min(1.0, dt / NEUTRAL_SECONDS)
            self._neutral = _wrap(self._neutral + _wrap(pitch - self._neutral) * follow)
        return -tilt_from_accel(_wrap(pitch - self._neutral), PITCH_FULL, DEADZONE)


class MotionTiltSource:
    """Roll and pitch from every connected pad's accelerometer, never blocking the game.

    Roll (turning the pad like a steering wheel) is absolute: level means straight ahead.
    Pitch is measured from how the pad has lately been held. With several pads, the one
    tilted furthest steers. Pads plugged in, paired or lost are noticed every RETRY_SECONDS.
    """

    def __init__(
        self,
        opener: Callable[[Collection[str]], dict[str, int]] = open_motion_devices,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._opener = opener
        self._clock = clock
        self._pads: dict[str, _Pad] = {}
        self._last = clock()
        self._next_scan = self._last
        self._scan()

    @property
    def available(self) -> bool:
        return bool(self._pads)

    def _scan(self) -> None:
        self._next_scan = self._clock() + RETRY_SECONDS
        try:
            found = self._opener(set(self._pads))
        except OSError:
            return
        for node, fd in found.items():
            self._pads[node] = _Pad(fd)

    def value(self) -> tuple[float, float] | None:
        now = self._clock()
        dt = max(0.0, min(0.1, now - self._last))
        self._last = now
        if now >= self._next_scan:
            self._scan()
        for node, pad in list(self._pads.items()):
            if not pad.poll(dt):
                pad.close()
                del self._pads[node]
        tilts = [pad.tilt for pad in self._pads.values() if pad.tilt is not None]
        if not tilts:
            return None
        return (max((t[0] for t in tilts), key=abs), max((t[1] for t in tilts), key=abs))

    def shake(self) -> float:
        """The hardest shake across pads, as of the last value() call; 0.0 with no pad."""
        return max((pad.shake for pad in self._pads.values()), default=0.0)
