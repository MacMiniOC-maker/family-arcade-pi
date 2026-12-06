import random
from collections import OrderedDict

import pygame
import pytest

from arcade import fx

EASINGS = [fx.ease_out_cubic, fx.ease_in_out, fx.ease_out_back, fx.ease_out_elastic]


@pytest.mark.parametrize("ease", EASINGS)
def test_easing_end_points_and_clamping(ease):
    assert ease(0.0) == pytest.approx(0.0, abs=1e-9)
    assert ease(1.0) == pytest.approx(1.0, abs=1e-9)
    assert ease(-5.0) == ease(0.0)
    assert ease(7.0) == ease(1.0)


@pytest.mark.parametrize("ease", [fx.ease_out_cubic, fx.ease_in_out])
def test_plain_easings_rise_monotonically(ease):
    values = [ease(i / 100) for i in range(101)]
    assert values == sorted(values)


@pytest.mark.parametrize("ease", [fx.ease_out_back, fx.ease_out_elastic])
def test_springy_easings_overshoot_one(ease):
    assert max(ease(i / 100) for i in range(101)) > 1.0


def test_squash_preserves_area():
    for t in (-1.0, -0.4, 0.0, 0.3, 1.0):
        x, y = fx.squash(t, 0.3)
        assert x * y == pytest.approx(1.0)
    assert fx.squash(0.0, 0.3) == (1.0, 1.0)
    x, y = fx.squash(1.0, 0.3)
    assert x > 1.0 > y  # squash is wider and shorter
    x, y = fx.squash(-1.0, 0.3)
    assert x < 1.0 < y  # stretch is narrower and taller


def test_bounce_starts_squashed_overshoots_and_rests_at_zero():
    assert fx.bounce(1.0) == pytest.approx(1.0)
    assert fx.bounce(0.0) == pytest.approx(0.0, abs=1e-9)
    values = [fx.bounce(1 - i / 100) for i in range(101)]
    assert min(values) < 0  # springs past into a stretch
    assert fx.bounce(5.0) == fx.bounce(1.0)  # clamped


def test_soft_shadow_is_alpha_dark_and_cached():
    a = fx.soft_shadow(100, 30)
    assert a.get_flags() & 0x00010000  # SRCALPHA
    assert fx.soft_shadow(100, 30) is a
    assert fx.soft_shadow(101, 29) is a  # nearby sizes share one surface
    w, h = a.get_size()
    assert w > 100 and h > 30  # soft margin around the ellipse
    centre = a.get_at((w // 2, h // 2))
    assert centre.a > 80 and centre.r < 80
    assert a.get_at((0, 0)).a == 0


def test_caches_stay_bounded():
    for i in range(fx.CACHE_MAX * 3):
        fx.soft_shadow(20 + i * fx.SHADOW_STEP, 20)
        fx.glow((i % 256, 0, 0), 10 + i * fx.GLOW_STEP)
    assert len(fx._shadows) <= fx.CACHE_MAX
    assert len(fx._glows) <= fx.CACHE_MAX


def test_glow_is_bright_in_the_middle_and_clear_at_the_edge():
    g = fx.glow((255, 200, 50), 40)
    assert g.get_size() == (80, 80)
    assert fx.glow((255, 200, 50), 38) is g
    assert g.get_at((40, 40)).a > 200
    assert g.get_at((40, 40))[:3] == (255, 200, 50)
    assert g.get_at((0, 0)).a == 0


class _Counted(pygame.Surface):
    """A smoothscaled surface that records each conversion to the screen format."""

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
    monkeypatch.setattr(fx, "_glows", OrderedDict())
    monkeypatch.setattr(fx, "_shadows", OrderedDict())
    return _Counted


def test_glows_and_shadows_take_the_screen_format_once_there_is_a_screen(screen, counted):
    g = fx.glow((255, 200, 50), 40)
    s = fx.soft_shadow(100, 30)
    assert counted.conversions == 2
    assert fx.glow((255, 200, 50), 40) is g and fx.soft_shadow(100, 30) is s
    assert counted.conversions == 2
    assert g.get_flags() & pygame.SRCALPHA and g.get_at((40, 40)).a > 200


def test_glows_stay_as_built_with_no_screen(counted, monkeypatch):
    monkeypatch.setattr(pygame.display, "get_surface", lambda: None)
    fx.glow((255, 200, 50), 40)
    fx.soft_shadow(100, 30)
    assert counted.conversions == 0


@pytest.mark.parametrize("size", [(60, 50), (61, 51)])
def test_a_trimmed_picture_at_its_spot_draws_the_same_pixels_as_the_whole_one_centred(size):
    sprite = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.circle(sprite, (250, 200, 90, 160), (40, 20), 12)
    img, (sx, sy) = fx.trimmed(sprite)
    assert img.get_size() == sprite.get_bounding_rect().size == (24, 24)
    whole = pygame.Surface((100, 90))
    whole.fill((40, 120, 60))
    cut = whole.copy()
    whole.blit(sprite, sprite.get_rect(center=(47, 44)))
    cut.blit(img, (47 + sx, 44 + sy))
    assert pygame.image.tobytes(cut, "RGB") == pygame.image.tobytes(whole, "RGB")
    clear = pygame.Surface((8, 6), pygame.SRCALPHA)
    assert fx.trimmed(clear) == (clear, (-4, -3))


@pytest.mark.parametrize("tile", [7, 16, 64])
def test_pieces_draw_the_same_picture_and_skip_the_clear_parts(tile):
    sprite = pygame.Surface((60, 50), pygame.SRCALPHA)
    pygame.draw.circle(sprite, (250, 200, 90, 160), (12, 12), 9)
    pygame.draw.line(sprite, (20, 90, 250, 255), (5, 45), (55, 30), 3)
    parts = fx.pieces(sprite, tile)
    whole = pygame.Surface((80, 70))
    whole.fill((40, 120, 60))
    cut = whole.copy()
    whole.blit(sprite, (9, 11))
    cut.fblits([(img, (9 + x, 11 + y)) for img, (x, y) in parts])
    assert pygame.image.tobytes(cut, "RGB") == pygame.image.tobytes(whole, "RGB")
    area = sum(img.get_width() * img.get_height() for img, _ in parts)
    assert area < 60 * 50 * (0.5 if tile < 64 else 1.0)
    assert all(img.get_bounding_rect().size == img.get_size() for img, _ in parts)


def test_shake_decays_to_exactly_zero():
    s = fx.Shake(random.Random(1))
    assert s.offset() == (0, 0)
    s.kick(20, 0.5)
    seen = []
    for _ in range(40):
        s.update(1 / 60)
        seen.append(s.offset())
    assert any(o != (0, 0) for o in seen)
    assert s.offset() == (0, 0)
    for _ in range(10):
        s.update(1 / 60)
        assert s.offset() == (0, 0)


def test_shake_is_bounded_by_strength_and_deterministic():
    runs = []
    for _ in range(2):
        s = fx.Shake(random.Random(7))
        s.kick(10, 1.0)
        out = []
        for _ in range(30):
            s.update(1 / 60)
            out.append(s.offset())
        runs.append(out)
    assert runs[0] == runs[1]
    assert all(abs(dx) <= 10 and abs(dy) <= 10 for dx, dy in runs[0])


def test_shake_amplitude_shrinks_over_time():
    s = fx.Shake(random.Random(3))
    s.kick(50, 1.0)
    early, late = [], []
    for i in range(60):
        s.update(1 / 60)
        (early if i < 15 else late if i >= 45 else []).append(max(map(abs, s.offset())))
    assert max(late) < max(early)


def test_second_kick_never_weakens_a_shake():
    s = fx.Shake(random.Random(5))
    s.kick(40, 1.0)
    s.update(0.1)
    s.kick(1, 0.2)
    assert s._strength >= 30
