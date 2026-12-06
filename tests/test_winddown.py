import pytest

from arcade.winddown import DIM_SECONDS, MAX_DIM, WAVE_SECONDS, Phase, WindDown


def at(minutes: float, seconds: float) -> WindDown:
    w = WindDown(minutes)
    w.elapsed = seconds
    return w


def test_constants():
    assert (DIM_SECONDS, WAVE_SECONDS, MAX_DIM) == (20.0, 4.0, 0.8)


def test_playing_before_limit():
    w = at(10, 599.9)
    assert w.phase is Phase.PLAYING
    assert w.dim == 0.0
    assert w.wave_t == 0.0


def test_dimming_starts_at_limit():
    w = at(10, 600.0)
    assert w.phase is Phase.DIMMING
    assert w.dim == 0.0


def test_dim_is_linear():
    assert at(10, 610.0).dim == pytest.approx(MAX_DIM / 2)


def test_waving():
    w = at(10, 620.0)
    assert w.phase is Phase.WAVING
    assert w.dim == MAX_DIM
    assert w.wave_t == 0.0
    assert at(10, 622.0).wave_t == pytest.approx(0.5)


def test_done():
    w = at(10, 624.0)
    assert w.phase is Phase.DONE
    assert w.dim == MAX_DIM
    assert w.wave_t == 1.0


def test_short_session_reaches_done_in_27_seconds():
    w = WindDown(0.05)
    for _ in range(269):
        w.update(0.1)
    assert w.phase is not Phase.DONE
    for _ in range(2):
        w.update(0.1)
    assert w.phase is Phase.DONE


def test_large_dt_jumps_to_done():
    w = WindDown(10)
    w.update(10_000.0)
    assert w.phase is Phase.DONE
    assert w.wave_t == 1.0
