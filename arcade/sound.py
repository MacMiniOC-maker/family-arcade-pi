"""Synthesized sounds from small recipes. No audio files; silent when the mixer is unavailable.

A sound is a few layers. Each layer is one oscillator (sine, triangle or smoothed noise) with
an optional pitch glide, harmonic partials, a soft attack and an exponential decay. Layers are
mixed, then scaled (never clamped) so the peak sits at the sound's volume.

Generation is pure Python and the Pi is slow, so oscillators read from a cached wavetable and
the per-sample work is done in list comprehensions and itertools, not function calls. Sounds are
synthesized at the mixer rate (no repeated samples, so no ultrasonic images), one channel
copied into every channel.
"""

from __future__ import annotations

import array
import math
from itertools import accumulate, repeat
from operator import mul
from typing import NamedTuple

import pygame

NAMES = (
    "chime", "launch", "giggle", "chomp", "burp", "whoosh", "boom",
    "pop", "honk", "sparkle", "boing", "cheer", "goodnight",
    "bounce", "inflate", "swish", "twinkle", "splat", "jingle",
)  # fmt: skip

TABLE_SIZE = 1024  # one wavetable cycle; a power of two so the index is a mask
FADE_OUT_SECONDS = 0.006  # every layer ends silent, so nothing clicks


class Layer(NamedTuple):
    wave: str  # "sine", "triangle" or "noise"
    f0: float  # Hz at the start (ignored for noise)
    f1: float  # Hz at the end; differs from f0 for a pitch glide
    length: float  # seconds
    start: float = 0.0  # seconds from the start of the sound
    attack: float = 0.02  # seconds of linear fade in
    decay: float = 0.15  # time constant of the exponential fall, in seconds
    gain: float = 1.0
    partials: tuple[float, ...] = ()  # weights of harmonics 2, 3, ... on top of the fundamental
    smooth: float = 1.0  # noise only: 1 is white, smaller is a duller, softer rush
    seed: int = 1  # noise only


def _note(f: float, start: float, length: float, decay: float, **kw) -> Layer:
    return Layer("sine", f, f, length, start, decay=decay, **kw)


_BELL = (0.25,)

RECIPES: dict[str, tuple[Layer, ...]] = {
    "chime": (
        _note(659.3, 0.0, 0.35, 0.12, attack=0.012, partials=_BELL),
        _note(880.0, 0.12, 0.5, 0.16, attack=0.012, partials=_BELL),
    ),
    "launch": (
        Layer("triangle", 220, 880, 0.4, attack=0.06, decay=0.5, gain=0.7),
        Layer("noise", 0, 0, 0.4, attack=0.1, decay=0.4, gain=0.15, smooth=0.12, seed=3),
    ),
    "giggle": tuple(
        _note(f, i * 0.075, 0.1, 0.035, attack=0.01, partials=(0.2,))
        for i, f in enumerate((700, 900, 760, 960, 820))
    ),
    "chomp": (
        Layer("noise", 0, 0, 0.1, 0.0, 0.004, 0.025, 0.5, smooth=0.25, seed=5),
        Layer("sine", 200, 110, 0.14, 0.0, 0.008, 0.05, partials=(0.3,)),
        Layer("noise", 0, 0, 0.1, 0.17, 0.004, 0.025, 0.5, smooth=0.25, seed=7),
        Layer("sine", 190, 100, 0.16, 0.17, 0.008, 0.05, partials=(0.3,)),
    ),
    "burp": (
        Layer("triangle", 120, 70, 0.5, attack=0.03, decay=0.2, partials=(0.5, 0.3)),
        Layer("triangle", 124, 74, 0.5, attack=0.03, decay=0.2, partials=(0.4,), gain=0.8),
    ),
    "whoosh": (
        Layer("noise", 0, 0, 0.55, attack=0.17, decay=0.2, smooth=0.1, seed=11),
        Layer("sine", 300, 700, 0.5, attack=0.15, decay=0.2, gain=0.15),
    ),
    "boom": (
        Layer("sine", 95, 38, 0.7, attack=0.01, decay=0.2, partials=(0.2,)),
        Layer("noise", 0, 0, 0.25, attack=0.008, decay=0.07, gain=0.5, smooth=0.06, seed=13),
    ),
    "pop": (
        Layer("sine", 750, 280, 0.1, attack=0.004, decay=0.03),
        Layer("noise", 0, 0, 0.03, attack=0.002, decay=0.01, gain=0.25, smooth=0.3, seed=17),
    ),
    "honk": (
        Layer("triangle", 330, 300, 0.38, attack=0.04, decay=0.3, partials=(0.5, 0.25)),
        Layer("triangle", 335, 304, 0.38, attack=0.04, decay=0.3, partials=(0.3,), gain=0.6),
    ),
    "sparkle": tuple(
        _note(f, i * 0.07, 0.3, 0.08, attack=0.008, partials=(0.15,))
        for i, f in enumerate((1318.5, 1568.0, 1760.0, 2093.0))
    ),
    "boing": (
        Layer("sine", 200, 600, 0.16, attack=0.01, decay=0.3, partials=(0.3,)),
        Layer("sine", 600, 240, 0.4, 0.14, 0.01, 0.15, partials=(0.3,)),
    ),
    "cheer": (
        *(
            _note(f, i * 0.06, 0.35, 0.1, attack=0.012, partials=_BELL)
            for i, f in enumerate((523.3, 659.3, 784.0, 1046.5))
        ),
        Layer("noise", 0, 0, 0.4, attack=0.1, decay=0.2, gain=0.08, smooth=0.15, seed=19),
    ),
    "goodnight": tuple(
        _note(f, i * 0.2, 0.35, 0.2, attack=0.04, partials=(0.2,))
        for i, f in enumerate((523.3, 440.0, 349.2))
    ),
    "bounce": (
        Layer("sine", 420, 190, 0.2, attack=0.006, decay=0.07, partials=(0.2,)),
        Layer("noise", 0, 0, 0.04, attack=0.002, decay=0.012, gain=0.15, smooth=0.15, seed=23),
    ),
    "inflate": (
        Layer("noise", 0, 0, 0.7, attack=0.4, decay=5.0, gain=0.5, smooth=0.1, seed=29),
        Layer("sine", 200, 520, 0.7, attack=0.3, decay=5.0, gain=0.25),
    ),
    "swish": (
        Layer("noise", 0, 0, 0.22, attack=0.07, decay=0.07, smooth=0.2, seed=31),
        Layer("sine", 500, 900, 0.2, attack=0.06, decay=0.07, gain=0.1),
    ),
    "twinkle": tuple(
        _note(f, i * 0.09, 0.4, 0.13, attack=0.01, partials=(0.2,))
        for i, f in enumerate((1568.0, 2093.0, 1760.0))
    ),
    "splat": (
        Layer("noise", 0, 0, 0.28, attack=0.005, decay=0.07, smooth=0.3, seed=37),
        Layer("sine", 260, 90, 0.22, attack=0.008, decay=0.07, gain=0.6),
    ),
    "jingle": tuple(
        _note(f, i * 0.08, 0.35, 0.1, attack=0.008, partials=(0.3,))
        for i, f in enumerate((1046.5, 1318.5, 1046.5, 1568.0))
    ),
}  # fmt: skip

DEFAULT_VOLUME = 0.35
MIX_CHANNELS = 24  # enough for a toddler mashing two controllers in Fireworks
# Sounds that can stack (a fireworks finale) are quieter than the default.
VOLUMES: dict[str, float] = {"boom": 0.1, "cheer": 0.2}

_TABLES: dict[tuple[str, tuple[float, ...]], list[float]] = {}


def _table(wave: str, partials: tuple[float, ...]) -> list[float]:
    """One cycle of the waveform with its harmonics, scaled to a peak of 1."""
    key = (wave, partials)
    if key not in _TABLES:
        weights = (1.0, *partials)
        step = 2 * math.pi / TABLE_SIZE
        if wave == "sine":
            tab = [
                sum(w * math.sin((h + 1) * step * i) for h, w in enumerate(weights))
                for i in range(TABLE_SIZE)
            ]
        else:  # triangle, built from its own harmonics so partials stay in tune
            tab = [
                sum(w * _tri((h + 1) * i / TABLE_SIZE) for h, w in enumerate(weights))
                for i in range(TABLE_SIZE)
            ]
        peak = max(abs(v) for v in tab)
        _TABLES[key] = [v / peak for v in tab]
    return _TABLES[key]


def _tri(cycles: float) -> float:
    x = cycles % 1.0
    return 4 * x - 1 if x < 0.5 else 3 - 4 * x


def _envelope(n: int, rate: int, attack: float, decay: float, gain: float) -> list[float]:
    """Per-sample gain: linear attack, exponential decay, short fade so the end is silent."""
    env = list(accumulate(repeat(math.exp(-1 / (decay * rate)), n - 1), mul, initial=gain))
    na = min(n, max(1, int(attack * rate)))
    for i in range(na):
        env[i] *= i / na
    nf = min(n, max(1, int(FADE_OUT_SECONDS * rate)))
    for i in range(nf):
        env[n - 1 - i] *= i / nf
    return env


def _noise(n: int, smooth: float, seed: int) -> list[float]:
    """Deterministic low-passed white noise (linear congruential generator), peak 1."""
    state = seed & 0x7FFFFFFF
    y = 0.0
    out = []
    append = out.append
    for _ in range(n):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        y += smooth * (state / 0x3FFFFFFF - 1.0 - y)
        append(y)
    peak = max(max(out), -min(out)) or 1.0
    return [v / peak for v in out]


def _layer(layer: Layer, rate: int) -> list[float]:
    n = max(2, int(layer.length * rate))
    env = _envelope(n, rate, layer.attack, layer.decay, layer.gain)
    if layer.wave == "noise":
        return [v * e for v, e in zip(_noise(n, layer.smooth, layer.seed), env, strict=True)]
    table = _table(layer.wave, layer.partials)
    inc = layer.f0 * TABLE_SIZE / rate  # table steps per sample
    if layer.f1 == layer.f0:
        steps = repeat(inc, n)
    else:  # a glide that is even in musical terms: constant ratio per sample
        steps = accumulate(repeat((layer.f1 / layer.f0) ** (1 / n), n - 1), mul, initial=inc)
    mask = TABLE_SIZE - 1
    phases = accumulate(steps, initial=0.0)
    return [table[int(p) & mask] * e for p, e in zip(phases, env, strict=False)]


def synthesize(name: str, rate: int, channels: int, volume: float = DEFAULT_VOLUME) -> bytes:
    """Signed 16-bit interleaved samples for one sound, peaking at volume * 32767."""
    layers = RECIPES[name]
    total = max(int((lay.start + lay.length) * rate) for lay in layers) + 1
    mix = [0.0] * total
    for lay in layers:
        samples = _layer(lay, rate)
        s = int(lay.start * rate)
        mix[s : s + len(samples)] = [
            a + b for a, b in zip(mix[s : s + len(samples)], samples, strict=True)
        ]
    # Scale the whole mix down to the target rather than clamping, so layers never distort.
    scale = volume * 32767 / (max(max(mix), -min(mix)) or 1.0)
    mono = array.array("h", [int(v * scale) for v in mix])
    # Copy the one channel into every channel.
    out = array.array("h", bytes(2 * len(mono) * channels))
    for c in range(channels):
        out[c::channels] = mono
    return out.tobytes()


class Sound:
    def __init__(self, enabled: bool = True) -> None:
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        init = pygame.mixer.get_init() if enabled else None
        self.available = init is not None
        if init is not None:
            # pygame's default is 8 channels; Fireworks alone can overlap more than that.
            pygame.mixer.set_num_channels(MIX_CHANNELS)
            rate, _fmt, channels = init
            for name in RECIPES:
                data = synthesize(name, rate, channels, VOLUMES.get(name, DEFAULT_VOLUME))
                self._sounds[name] = pygame.mixer.Sound(buffer=data)

    def play(self, name: str) -> None:
        if name not in RECIPES:
            raise KeyError(name)
        if self.available:
            # force=True takes over the longest-playing channel when all are busy, so a press
            # is never silent (a plain Sound.play() just gives up).
            channel = pygame.mixer.find_channel(True)
            if channel is not None:
                channel.play(self._sounds[name])
