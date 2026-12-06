import os

import pygame
import pytest

from arcade.art import MANIFEST, Art

EXPECTED = {
    "menu_background": (1280, 720, False),
    "tile_monster": (256, 256, True),
    "tile_fireworks": (256, 256, True),
    "tile_driving": (256, 256, True),
    "tile_mirror": (256, 256, True),
    "monster_background": (1280, 720, False),
    "monster_closed": (420, 420, True),
    "monster_open": (420, 420, True),
    "food_apple": (128, 128, True),
    "food_banana": (128, 128, True),
    "food_cookie": (128, 128, True),
    "food_carrot": (128, 128, True),
    "fireworks_background": (1280, 720, False),
    "goodnight_friend": (360, 360, True),
    "tile_balloons": (256, 256, True),
    "tile_snowglobe": (256, 256, True),
    "tile_hats": (256, 256, True),
    "tile_painter": (256, 256, True),
    "balloon": (240, 360, True),
    "hat_crown": (384, 384, True),
    "hat_bunny": (384, 384, True),
    "hat_party": (384, 384, True),
    "hat_wizard": (384, 384, True),
    "hat_pirate": (384, 384, True),
    "hat_dino": (384, 384, True),
    "hat_cat": (384, 384, True),
    "hat_flowers": (384, 384, True),
    "hat_chef": (384, 384, True),
    "face_bear": (360, 360, True),
    "face_elephant": (360, 360, True),
    "face_duck": (360, 360, True),
    "hat_santa": (384, 384, True),
    "hat_antlers": (384, 384, True),
    "hat_elf": (384, 384, True),
    "tree": (440, 660, True),
    "tree_star": (160, 160, True),
    "tile_tree": (256, 256, True),
    "tile_fruit": (256, 256, True),
    "tile_sleigh": (256, 256, True),
    "space_ship": (420, 420, True),
    "asteroid_grey": (200, 200, True),
    "asteroid_brown": (200, 200, True),
    "asteroid_gold": (200, 200, True),
    "planet_ring": (320, 320, True),
    "planet_candy": (320, 320, True),
    "planet_moon": (320, 320, True),
    "space_alien": (220, 220, True),
    "space_gem": (96, 96, True),
    "tile_space": (256, 256, True),
    "rival_truck": (360, 360, True),
    "rival_pink": (360, 360, True),
    "rival_van": (360, 360, True),
    "kart_box": (200, 200, True),
    "kart_arch": (1100, 420, True),
    "space_background": (1280, 720, False),
    "mirror_background": (1280, 720, False),
    "balloons_background": (1280, 720, False),
    "hats_background": (1280, 720, False),
    "ornament_bauble": (128, 128, True),
    "ornament_cane": (128, 128, True),
    "ornament_gingerbread": (128, 128, True),
    "ornament_bell": (128, 128, True),
    "ornament_present": (128, 128, True),
    "fruit_watermelon": (256, 256, True),
    "fruit_orange": (256, 256, True),
    "fruit_strawberry": (256, 256, True),
    "fruit_pineapple": (256, 256, True),
    "fruit_kiwi": (256, 256, True),
    "fruit_peach": (256, 256, True),
    "fruit_apple": (256, 256, True),
    "fruit_banana": (256, 256, True),
    "tree_background": (1280, 720, False),
    "fruit_background": (1280, 720, False),
}


def test_every_picture_in_the_manifest_ships_at_its_exact_size():
    # Art that is the wrong size gets rescaled on every start, which is slow on the Pi.
    from arcade.__main__ import ASSETS

    for name, (w, h, _transparent) in MANIFEST.items():
        path = ASSETS / f"{name}.png"
        assert path.exists(), f"{name} is still a placeholder"
        assert pygame.image.load(str(path)).get_size() == (w, h), name


def colours(surface, n=12):
    w, h = surface.get_size()
    return {
        tuple(surface.get_at((int(w * (i + 0.5) / n), int(h * (j + 0.5) / n))))
        for i in range(n)
        for j in range(n)
    }


def test_manifest_matches_handoff_table():
    assert MANIFEST == EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_placeholder_for_every_name(tmp_path, name):
    art = Art(tmp_path)
    w, h, transparent = EXPECTED[name]
    surf = art.get(name)
    assert surf.get_size() == (w, h)
    assert art.is_placeholder(name)
    assert len(colours(surf)) >= 2
    corner = surf.get_at((0, 0))
    assert (corner.a == 0) if transparent else (corner.a == 255)


def test_valid_png_loads_and_rescales(tmp_path):
    src = pygame.Surface((10, 10), pygame.SRCALPHA)
    src.fill((200, 10, 10, 255))
    pygame.image.save(src, os.fspath(tmp_path / "tree_star.png"))
    art = Art(tmp_path)
    surf = art.get("tree_star")
    assert not art.is_placeholder("tree_star")
    assert surf.get_size() == (160, 160)
    assert tuple(surf.get_at((48, 48)))[:3] == (200, 10, 10)


def test_corrupt_file_falls_back(tmp_path):
    (tmp_path / "tree_star.png").write_bytes(os.urandom(200))
    art = Art(tmp_path)
    assert art.get("tree_star").get_size() == (160, 160)
    assert art.is_placeholder("tree_star")


def test_unknown_name_raises(tmp_path):
    art = Art(tmp_path)
    with pytest.raises(KeyError):
        art.get("nope")
    with pytest.raises(KeyError):
        art.tinted("nope", (1, 2, 3))
    with pytest.raises(KeyError):
        art.is_placeholder("nope")


def test_cache_returns_same_object(tmp_path):
    art = Art(tmp_path)
    assert art.get("tree_star") is art.get("tree_star")
    assert art.tinted("balloon", (255, 0, 0)) is art.tinted("balloon", (255, 0, 0))


def test_tinted_differs_and_keeps_size(tmp_path):
    art = Art(tmp_path)
    base = art.get("balloon")
    tint = art.tinted("balloon", (255, 0, 0))
    assert tint.get_size() == base.get_size()
    assert colours(tint) != colours(base)


def test_tint_cache_is_capped(tmp_path):
    art = Art(tmp_path)
    for i in range(100):
        art.tinted("tree_star", (i, 0, 0))
    assert len(art._tints) <= 64


def test_works_with_display_mode_set(tmp_path, screen):
    art = Art(tmp_path)
    assert art.get("goodnight_friend").get_size() == (360, 360)
    assert art.get("menu_background").get_size() == (1280, 720)


def test_night_sky_placeholder_is_dark(tmp_path):
    # Fireworks need a dark sky to read, even before the real art arrives.
    sky = Art(tmp_path).get("fireworks_background")
    for y in (0, 360, 719):
        r, g, b = sky.get_at((640, y))[:3]
        assert max(r, g, b) < 90


def test_opaque_background_drops_a_palette_colour_key(tmp_path, monkeypatch, screen):
    # Regression: a palette PNG with a transparent index (what PNG optimisers produce) kept
    # its colour key after convert(); scenes never clear the screen, so keyed pixels showed
    # the previous frame.
    keyed = pygame.Surface((1280, 720), depth=8)
    keyed.set_palette([(0, 0, 0)] + [(200, 100, 50)] * 255)
    keyed.fill(1)
    keyed.fill(0, pygame.Rect(0, 0, 200, 200))
    keyed.set_colorkey(0)
    monkeypatch.setattr(pygame.image, "load", lambda path: keyed.copy())
    bg = Art(tmp_path).get("menu_background")
    assert bg.get_colorkey() is None
    target = pygame.Surface((1280, 720))
    target.fill((255, 0, 0))
    target.blit(bg, (0, 0))
    assert target.get_at((50, 50))[:3] != (255, 0, 0)  # the background covers every pixel


def test_placeholder_is_public_and_draws_car_windows():
    from arcade.art import placeholder

    car = placeholder("car_rear_a", (512, 488), True)
    assert car.get_size() == (512, 488)
    assert car.get_at((0, 0)).a == 0
    assert (200, 235, 255) in {tuple(car.get_at((256, y)))[:3] for y in range(488)}
    sky = placeholder("backdrop_horizon", (1344, 576), False)
    assert sky.get_size() == (1344, 576) and sky.get_at((0, 0)).a == 255
