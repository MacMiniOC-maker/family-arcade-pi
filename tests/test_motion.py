import pytest

from arcade.camera import GRID_H, GRID_W
from arcade.motion import (
    CELL_H,
    CELL_W,
    MOTION_THRESHOLD,
    motion_centre,
    moving_cells,
    waved_through,
)

STILL = bytes([100]) * (GRID_W * GRID_H)


def grid(*cells):
    """A still picture with the given (column, row) cells much brighter."""
    data = bytearray(STILL)
    for gx, gy in cells:
        data[gy * GRID_W + gx] = 220
    return bytes(data)


def index(gx, gy):
    return gy * GRID_W + gx


def block(gx, gy, size=3):
    return {index(gx + i, gy + j) for i in range(size) for j in range(size)}


def centre_of(gx, gy):
    return ((gx + 0.5) * CELL_W, (gy + 0.5) * CELL_H)


def test_moving_cells_finds_only_the_cells_that_changed():
    assert moving_cells(STILL, STILL) == []
    assert moving_cells(STILL, grid((3, 2), (31, 17))) == [2 * GRID_W + 3, 17 * GRID_W + 31]


def test_small_flicker_is_not_movement():
    noisy = bytes([100 + MOTION_THRESHOLD - 1]) * len(STILL)
    assert moving_cells(STILL, noisy) == []


def test_the_lights_changing_is_not_movement():
    assert moving_cells(STILL, bytes([200]) * len(STILL)) == []


def test_mismatched_grids_are_ignored():
    assert moving_cells(STILL, STILL[:-1]) == []


def test_a_wave_through_a_circle_counts():
    x, y = centre_of(20, 9)
    assert waved_through(x, y, 70.0, block(19, 8))


def test_movement_elsewhere_does_not_count():
    x, y = centre_of(20, 9)
    assert not waved_through(x, y, 70.0, block(2, 2))


def test_one_moving_cell_never_counts_even_in_a_tiny_circle():
    x, y = centre_of(20, 9)
    assert not waved_through(x, y, 70.0, {index(20, 9)})
    assert not waved_through(x, y, 10.0, {index(20, 9)})


def test_enough_of_the_circle_must_move():
    # A circle of radius 70 covers 9 cell centres; a quarter of them is 2.25, so 3 are needed.
    x, y = centre_of(20, 9)
    two = {index(19, 9), index(20, 9)}
    three = two | {index(21, 9)}
    assert not waved_through(x, y, 70.0, two)
    assert waved_through(x, y, 70.0, three)
    assert waved_through(x, y, 70.0, two, fraction=0.2)


def test_a_circle_partly_off_screen_uses_only_the_cells_on_screen():
    assert waved_through(0.0, 0.0, 70.0, block(0, 0, size=2))


def test_motion_centre_is_none_without_movement():
    assert motion_centre([]) is None


def test_motion_centre_of_one_cell_is_its_middle():
    assert motion_centre([index(3, 2)]) == pytest.approx(centre_of(3, 2))


def test_motion_centre_is_the_middle_of_all_moving_cells():
    cells = [index(0, 0), index(10, 0), index(0, 4), index(10, 4)]
    assert motion_centre(cells) == pytest.approx(centre_of(5, 2))
