import array
import time

import pygame
import pytest

from arcade.sound import (
    DEFAULT_VOLUME,
    NAMES,
    RECIPES,
    VOLUMES,
    Sound,
    synthesize,
)


def _samples(data: bytes) -> array.array:
    a = array.array("h")
    a.frombytes(data)
    return a


def _volume(name: str) -> float:
    return VOLUMES.get(name, DEFAULT_VOLUME)


def test_names_match_recipes_and_include_the_new_sounds():
    assert set(NAMES) == set(RECIPES)
    assert len(NAMES) == len(set(NAMES))
    assert {"bounce", "inflate", "swish", "twinkle", "splat", "jingle"} <= set(NAMES)
    assert set(VOLUMES) <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("rate,channels", [(44100, 2), (22050, 1)])
def test_every_name_builds_audible_in_range_and_short(name, rate, channels):
    s = _samples(synthesize(name, rate, channels, _volume(name)))
    assert len(s) % channels == 0
    peak = max(abs(v) for v in s)
    assert peak <= 32767
    assert peak <= _volume(name) * 32767 + 1
    assert peak > 0.9 * _volume(name) * 32767  # scaled to the target, not silent
    seconds = len(s) / channels / rate
    assert 0.05 <= seconds <= 0.8
    assert abs(s[0]) < 200 and abs(s[-1]) < 200  # soft start and end, no click


@pytest.mark.parametrize("name", NAMES)
def test_stereo_channels_are_identical(name):
    s = _samples(synthesize(name, 44100, 2))
    assert s[0::2] == s[1::2]


@pytest.mark.parametrize("name", NAMES)
def test_builds_are_deterministic(name):
    assert synthesize(name, 44100, 2) == synthesize(name, 44100, 2)


LOWEST_MIXER_RATE = 22050


@pytest.mark.parametrize("name", ["chime", "sparkle", "twinkle", "jingle", "cheer"])
def test_bright_sounds_are_not_sample_held(name):
    # Repeating each sample (a lower synth rate) puts ultrasonic images on bright tones.
    mono = _samples(synthesize(name, 44100, 1))
    held = sum(1 for a, b in zip(mono, mono[1:], strict=False) if a == b)
    assert held < len(mono) * 0.1


def test_recipes_keep_partials_below_the_lowest_mixer_nyquist():
    for name, layers in RECIPES.items():
        for lay in layers:
            if lay.wave != "noise":
                top = max(lay.f0, lay.f1) * (1 + len(lay.partials))
                assert top < LOWEST_MIXER_RATE / 2, name
            assert lay.start + lay.length <= 0.8, name


def test_building_every_sound_is_fast():
    # The Pi is about 8x slower than a dev machine; the real budget is 0.5 s here.
    start = time.perf_counter()
    for name in NAMES:
        synthesize(name, 44100, 2, _volume(name))
    elapsed = time.perf_counter() - start
    print(f"built {len(NAMES)} sounds in {elapsed:.3f} s")
    assert elapsed < 2.0


def test_every_name_plays_with_mixer():
    if not pygame.mixer.get_init():
        pytest.skip("mixer unavailable")
    sound = Sound()
    assert sound.available
    for name in NAMES:
        sound.play(name)


def test_boom_is_softer_than_other_sounds():
    assert VOLUMES["boom"] < DEFAULT_VOLUME / 2
    if not pygame.mixer.get_init():
        return
    sound = Sound()
    peak = {n: max(abs(v) for v in _samples(sound._sounds[n].get_raw())) for n in ("boom", "chime")}
    assert peak["boom"] < peak["chime"] / 2


def test_cheer_is_quieter_than_the_default():
    assert VOLUMES["cheer"] < DEFAULT_VOLUME


def test_sounds_are_short():
    if not pygame.mixer.get_init():
        pytest.skip("mixer unavailable")
    sound = Sound()
    for name in NAMES:
        assert sound._sounds[name].get_length() < 0.8


def test_no_mixer_is_noop():
    pygame.mixer.quit()
    sound = Sound()
    assert sound.available is False
    for name in NAMES:
        sound.play(name)


def test_disabled_is_noop():
    assert Sound(enabled=False).available is False


def test_unknown_name_raises_in_both_modes():
    with pytest.raises(KeyError):
        Sound().play("nope")
    pygame.mixer.quit()
    with pytest.raises(KeyError):
        Sound().play("nope")


def test_mashing_never_drops_a_sound():
    # Regression: with pygame's default 8 channels, a 9th overlapping sound was refused and
    # Fireworks presses went silent. Every play must reach a channel.
    try:
        pygame.mixer.init()
    except pygame.error:
        pytest.skip("no mixer")
    sound = Sound()
    assert pygame.mixer.get_num_channels() >= 16
    busy = []
    for _ in range(40):
        sound.play("launch")
        busy.append(sum(pygame.mixer.Channel(i).get_busy() for i in range(
            pygame.mixer.get_num_channels())))
    # every play found a channel: the busy count rises with each play until all are in use
    assert busy[:16] == list(range(1, 17))
    assert busy[-1] == pygame.mixer.get_num_channels()
    # with every channel busy, a new sound still plays (it takes over the oldest channel)
    sound.play("pop")
    channels = [pygame.mixer.Channel(i) for i in range(pygame.mixer.get_num_channels())]
    assert any(ch.get_sound() is sound._sounds["pop"] for ch in channels)
