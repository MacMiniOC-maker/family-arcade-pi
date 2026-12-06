import pygame
import pytest

from arcade.sprites import (
    MASTER,
    RAINBOW,
    SPRITE_CACHE_MAX,
    SpriteCache,
    bubble_master,
    shape_master,
    star_points,
)


def test_the_rainbow_has_twelve_bright_colours():
    assert len(RAINBOW) == 12
    assert all(max(c) == 255 for c in RAINBOW)


def test_a_star_has_ten_points_alternating_out_and_in():
    points = star_points(0, 0, 10, 4)
    assert len(points) == 10
    radii = [round((x * x + y * y) ** 0.5) for x, y in points]
    assert radii == [10, 4] * 5
    assert points[0] == pytest.approx((0, -10))  # the first point is straight up


@pytest.mark.parametrize("kind", ["star", "heart", "dot", "confetti", "glow"])
def test_every_shape_draws_something_in_the_middle(kind):
    surf = shape_master(kind, RAINBOW[0])
    assert surf.get_size() == (MASTER, MASTER)
    assert surf.get_at((MASTER // 2, MASTER // 2)).a > 0
    assert surf.get_at((0, 0)).a == 0


def test_a_bubble_is_see_through_in_the_middle():
    surf = bubble_master(RAINBOW[3])
    assert 0 < surf.get_at((128, 128)).a < 128


def test_sizes_round_down_to_four_pixels_with_a_floor():
    cache = SpriteCache()
    assert cache.get("dot", 0, 47.9).get_size() == (44, 44)
    assert cache.get("dot", 0, 44).get_size() == (44, 44)
    assert len(cache) == 1
    assert cache.get("dot", 0, 1).get_size() == (8, 8)


def test_the_same_request_gives_the_same_sprite():
    cache = SpriteCache()
    assert cache.get("star", 2, 40) is cache.get("star", 2, 40)


def test_the_sprite_cache_is_bounded():
    cache = SpriteCache()
    for colour in range(len(RAINBOW)):
        for size in range(8, 8 + 4 * 120, 4):
            cache.get("dot", colour, size)
    assert len(RAINBOW) * 120 > SPRITE_CACHE_MAX  # the loop really goes past the bound
    assert 0 < len(cache) <= SPRITE_CACHE_MAX


def test_a_game_can_bring_its_own_shapes_and_each_is_drawn_once():
    made = []

    def master(kind, colour):
        made.append((kind, colour))
        surf = pygame.Surface((64, 64), pygame.SRCALPHA)
        surf.fill((colour, 0, 0, 255))
        return surf

    cache = SpriteCache(master, limit=3)
    for size in (16, 20, 24, 28, 32):
        sprite = cache.get("block", 200, size)
        assert sprite.get_size() == (size, size)
        assert sprite.get_at((2, 2)).r > 190  # smooth scaling may shade it a touch
    assert made == [("block", 200)]
    assert len(cache) <= 3


class _Counted(pygame.Surface):
    """A scaled sprite that records each conversion to the screen format."""

    conversions = 0

    def convert_alpha(self, *args):
        _Counted.conversions += 1
        return super().convert_alpha(*args)


@pytest.fixture
def counted(monkeypatch):
    real = pygame.transform.smoothscale

    def smoothscale(surface, size):
        scaled = real(surface, size)
        out = _Counted(scaled.get_size(), pygame.SRCALPHA, 32)
        out.blit(scaled, (0, 0))
        return out

    _Counted.conversions = 0
    monkeypatch.setattr(pygame.transform, "smoothscale", smoothscale)
    return _Counted


def test_sprites_take_the_screen_format_once_there_is_a_screen(screen, counted):
    cache = SpriteCache()
    sprite = cache.get("heart", 1, 40)
    assert counted.conversions == 1
    assert cache.get("heart", 1, 40) is sprite
    assert counted.conversions == 1


def test_sprites_stay_as_scaled_with_no_screen(counted, monkeypatch):
    monkeypatch.setattr(pygame.display, "get_surface", lambda: None)
    SpriteCache().get("heart", 1, 40)
    assert counted.conversions == 0
