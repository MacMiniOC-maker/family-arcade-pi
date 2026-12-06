import pygame

from scripts.prepare_art import HALO_ALPHA, MAX_SIDE, prepare_map


def _sprite(path, size=(400, 300), body=(100, 50, 200, 150)):
    surf = pygame.Surface(size, pygame.SRCALPHA)
    surf.fill((255, 200, 0, 8))  # a faint glow over the whole canvas
    surf.fill((200, 40, 40, 253), pygame.Rect(body))  # the picture, a little short of opaque
    pygame.image.save(surf, str(path))


def test_sprite_loses_its_halo_and_is_trimmed_to_the_picture(tmp_path):
    _sprite(tmp_path / "obstacle_box.png")
    prepare_map(tmp_path)
    out = pygame.image.load(str(tmp_path / "game" / "obstacle_box.png"))
    assert out.get_size() == (200, 150)
    assert out.get_at((0, 0)).a == 255  # near-opaque snaps to opaque
    assert out.get_at((100, 75))[:3] == (200, 40, 40)


def test_halo_pixels_become_fully_clear(tmp_path):
    surf = pygame.Surface((100, 100), pygame.SRCALPHA)
    surf.fill((255, 255, 255, HALO_ALPHA - 1))
    surf.fill((0, 0, 255, 255), pygame.Rect(10, 10, 50, 20))
    surf.fill((0, 0, 255, 255), pygame.Rect(10, 40, 50, 20))  # glow shows in the gap between
    surf.fill((0, 255, 0, 120), pygame.Rect(60, 10, 20, 50))  # a real soft edge stays
    pygame.image.save(surf, str(tmp_path / "scenery_x.png"))
    prepare_map(tmp_path)
    out = pygame.image.load(str(tmp_path / "game" / "scenery_x.png"))
    assert out.get_size() == (70, 50)
    assert out.get_at((55, 5)).a == 120
    assert out.get_at((20, 25)).a == 0


def test_big_sprite_is_scaled_to_the_max_side_keeping_its_shape(tmp_path):
    _sprite(tmp_path / "car_rear_a.png", size=(1200, 1200), body=pygame.Rect(0, 0, 1000, 800))
    prepare_map(tmp_path)
    out = pygame.image.load(str(tmp_path / "game" / "car_rear_a.png"))
    assert out.get_size() == (MAX_SIDE, round(MAX_SIDE * 0.8))
    # Regression: smoothscale left the inside at alpha 253, so sprites were slightly see-through.
    assert out.get_at((MAX_SIDE // 2, 200)).a == 255


def test_opaque_backdrop_is_copied_and_reference_skipped(tmp_path):
    back = pygame.Surface((300, 100))
    back.fill((10, 120, 200))
    pygame.image.save(back, str(tmp_path / "backdrop_horizon.png"))
    pygame.image.save(back, str(tmp_path / "reference_seaside.png"))
    prepare_map(tmp_path)
    out = pygame.image.load(str(tmp_path / "game" / "backdrop_horizon.png"))
    assert out.get_size() == (300, 100)
    assert out.get_at((5, 5))[:3] == (10, 120, 200)
    assert not (tmp_path / "game" / "reference_seaside.png").exists()


def test_rerunning_does_not_read_its_own_output(tmp_path):
    _sprite(tmp_path / "obstacle_box.png")
    prepare_map(tmp_path)
    prepare_map(tmp_path)
    assert not (tmp_path / "game" / "game").exists()
    assert sorted(p.name for p in (tmp_path / "game").iterdir()) == ["obstacle_box.png"]
