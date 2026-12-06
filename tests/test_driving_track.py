import random

import pytest

from arcade.games.driving.track import (
    CAMERA_DEPTH,
    CAMERA_HEIGHT,
    DRAW_SEGMENTS,
    HORIZON_Y,
    PLAYER_Z,
    SEGMENT,
    Track,
    project,
    walk,
)
from arcade.scene import HEIGHT, WIDTH


def test_player_plane_maps_to_the_bottom_row_at_screen_centre():
    assert PLAYER_Z == pytest.approx(CAMERA_DEPTH * CAMERA_HEIGHT)
    sx, sy, sw, _scale = project(0.0, 1000.0 + PLAYER_Z, 0.0, 1000.0)
    assert sx == pytest.approx(WIDTH / 2)
    assert sy == pytest.approx(HEIGHT)
    assert sw > 0


def test_farther_points_are_higher_narrower_and_below_the_horizon():
    last_y, last_w = HEIGHT + 1, WIDTH * 10
    for dist in range(int(PLAYER_Z), 30000, 700):
        _sx, sy, sw, scale = project(0.0, float(dist), 0.0, 0.0)
        assert HORIZON_Y < sy < last_y
        assert 0 < sw < last_w
        assert scale == pytest.approx(CAMERA_DEPTH / dist)
        last_y, last_w = sy, sw


def test_points_behind_the_camera_do_not_project():
    assert project(0.0, 100.0, 0.0, 100.0) is None
    assert project(0.0, 50.0, 0.0, 100.0) is None


def test_straight_road_is_centred_and_shifts_left_when_the_camera_moves_right():
    class Flat(Track):
        def _section(self):
            return [0.0] * 30

    strips = walk(Flat(random.Random(1)), 0.0, 0.0)
    assert strips and all(abs(s.x_near - WIDTH / 2) < 1e-6 for s in strips)
    assert all(abs(s.x_far - WIDTH / 2) < 1e-6 for s in strips)
    moved = walk(Flat(random.Random(1)), 0.0, 300.0)
    assert all(m.x_near < s.x_near for m, s in zip(moved, strips, strict=True))


class Bend(Track):
    def __init__(self, sign):
        super().__init__(random.Random(1))
        self.sign = sign

    def _section(self):
        return [2.0 * self.sign] * 30


def test_a_positive_curve_bends_far_strips_right_and_negative_left():
    right = walk(Bend(1), 0.0, 0.0)
    left = walk(Bend(-1), 0.0, 0.0)
    assert right[-1].x_far > WIDTH / 2 + 5
    assert left[-1].x_far < WIDTH / 2 - 5
    assert right[0].x_near == pytest.approx(WIDTH / 2, abs=15.0)


def test_generation_is_deterministic_and_bounded_in_magnitude():
    a, b = Track(random.Random(5)), Track(random.Random(5))
    curves = [a.segment(i).curve for i in range(2000)]
    assert curves == [b.segment(i).curve for i in range(2000)]
    assert max(abs(c) for c in curves) <= 3.5 + 1e-9
    assert any(c == 0 for c in curves)
    assert any(c > 0.5 for c in curves) and any(c < -0.5 for c in curves)


def test_segments_are_indexed_consistently():
    t = Track(random.Random(2))
    assert t.segment(10).index == 10
    assert t.segment(10) == t.segment(10)


def test_memory_stays_bounded_over_a_ten_minute_drive():
    t = Track(random.Random(3))
    z, biggest = 0.0, 0
    for _ in range(10 * 60 * 30):
        z += 3000.0 / 30
        base = int(z // SEGMENT)
        t.drop_before(base - 2)
        t.segment(base + DRAW_SEGMENTS)
        biggest = max(biggest, t.stored())
    assert biggest < 2 * DRAW_SEGMENTS + 90


def test_dropped_segments_are_gone():
    t = Track(random.Random(3))
    t.segment(300)
    t.drop_before(200)
    with pytest.raises(IndexError):
        t.segment(10)


def test_walk_is_nearest_first_ordered_and_on_screen():
    t = Track(random.Random(4))
    for cam_z in (0.0, 123.0, 9999.0, 55555.5):
        strips = walk(t, cam_z, 0.0)
        assert 0 < len(strips) <= DRAW_SEGMENTS
        for s in strips:
            assert HORIZON_Y <= s.y_far < s.y_near <= HEIGHT + 1e-6
            assert s.w_far < s.w_near
        for near, far in zip(strips, strips[1:], strict=False):
            assert far.index == near.index + 1
            assert far.y_near == pytest.approx(near.y_far)
