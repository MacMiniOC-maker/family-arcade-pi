
import pygame
import pytest

from arcade.__main__ import ASSETS
from arcade.games.driving.maps import (
    CAR_SIZE,
    SPRITE_SIZE,
    load_map,
    load_map_file,
    load_sprites,
)

GOOD = """
name = "t"
art = "t"
car = "car_rear_a"
backdrop = "backdrop_horizon"
backdrop_horizon = 0.5

[colours]
road = [1, 2, 3]
road_alt = [1, 2, 3]
lane = [1, 2, 3]
kerb = [1, 2, 3]
kerb_alt = [1, 2, 3]
grass = [1, 2, 3]
grass_alt = [1, 2, 3]
wall = [1, 2, 3]
wall_alt = [1, 2, 3]

[sides]
left = "grass"
right = "sea"

[[scenery]]
image = "tree"
side = "left"
every = 5
start = 0
offset = 1.5
height = 1000

[[obstacles]]
image = "rock"
height = 300
"""


def test_the_snow_map_loads_and_its_art_is_committed():
    cfg = load_map("snow")
    assert cfg.name == "snow" and cfg.left == cfg.right == "grass"
    assert cfg.horn == "jingle"
    game = ASSETS / "driving" / cfg.art / "game"
    names = {cfg.car, cfg.backdrop}
    names |= {s.image for s in cfg.scenery} | {o.image for o in cfg.obstacles}
    assert len(names) >= 8
    for name in names:
        assert (game / f"{name}.png").is_file(), name


def test_a_map_without_a_horn_honks_and_an_unknown_horn_is_rejected(tmp_path):
    assert load_map_file(write(tmp_path, GOOD)).horn == "honk"
    path = write(tmp_path, GOOD.replace('car = "car_rear_a"', 'car = "x"\nhorn = "kazoo"'))
    with pytest.raises(ValueError, match="horn"):
        load_map_file(path)


def write(tmp_path, text):
    path = tmp_path / "m.toml"
    path.write_text(text)
    return path


def test_the_real_seaside_map_loads_and_its_art_is_committed():
    cfg = load_map("seaside")
    assert cfg.name == "seaside" and cfg.right == "sea" and cfg.left == "grass"
    game = ASSETS / "driving" / cfg.art / "game"
    names = {cfg.car, cfg.backdrop}
    names |= {s.image for s in cfg.scenery} | {o.image for o in cfg.obstacles}
    assert len(names) >= 8
    for name in names:
        assert (game / f"{name}.png").is_file(), name


def test_a_valid_file_parses(tmp_path):
    cfg = load_map_file(write(tmp_path, GOOD))
    assert cfg.scenery[0].offset == 1.5 and cfg.obstacles[0].height == 300
    assert cfg.colours["road"] == (1, 2, 3)
    with pytest.raises(AttributeError):
        cfg.name = "x"  # type: ignore[misc]


@pytest.mark.parametrize(
    "old,new",
    [
        ('left = "grass"', 'left = "lava"'),
        ("offset = 1.5", "offset = 0.9"),
        ("every = 5", "every = 0"),
        ("road = [1, 2, 3]", "road = [1, 2, 300]"),
        ("road = [1, 2, 3]", "road = [1, 2]"),
        ("road = [1, 2, 3]", 'road = [1, 2, "x"]'),
        ('side = "left"', 'side = "up"'),
        ("height = 300", "height = 0"),
        ("[sides]", "[nosides]"),
        ("backdrop_horizon = 0.5", "backdrop_horizon = 1.5"),
    ],
)
def test_invalid_configs_raise_value_error(tmp_path, old, new):
    assert old in GOOD
    with pytest.raises(ValueError):
        load_map_file(write(tmp_path, GOOD.replace(old, new, 1)))


def test_scenery_out_in_the_sea_is_rejected_and_on_the_wall_is_fine(tmp_path):
    # Regression: the seaside lighthouse stood in open water beyond the sea wall.
    on_wall = GOOD.replace('side = "left"', 'side = "right"').replace("1.5", "1.25", 1)
    assert load_map_file(write(tmp_path, on_wall)).scenery[0].side == "right"
    in_sea = on_wall.replace("offset = 1.25", "offset = 3.2")
    with pytest.raises(ValueError, match="sea"):
        load_map_file(write(tmp_path, in_sea))


def test_unknown_map_raises_value_error():
    with pytest.raises(ValueError):
        load_map("nope")


def test_missing_art_becomes_placeholders_with_documented_sizes(tmp_path):
    cfg = load_map_file(write(tmp_path, GOOD))
    sprites, placeholders = load_sprites(cfg, tmp_path)
    assert placeholders == {"car_rear_a", "backdrop_horizon", "tree", "rock"}
    assert sprites["car_rear_a"].get_size() == CAR_SIZE == (512, 488)
    assert sprites["tree"].get_size() == sprites["rock"].get_size() == SPRITE_SIZE == (360, 480)
    assert sprites["backdrop_horizon"].get_size() == (1344, 576)
    assert sprites["backdrop_horizon"].get_at((0, 0)).a == 255
    assert sprites["tree"].get_at((0, 0)).a == 0


def test_real_art_loads_without_placeholders(screen):
    cfg = load_map("seaside")
    sprites, placeholders = load_sprites(cfg, ASSETS)
    assert not placeholders
    assert sprites[cfg.backdrop].get_size() == (1344, 576)
    assert sprites[cfg.car].get_flags() & pygame.SRCALPHA


def test_a_corrupt_file_is_a_placeholder_too(tmp_path):
    cfg = load_map_file(write(tmp_path, GOOD))
    game = tmp_path / "driving" / "t" / "game"
    game.mkdir(parents=True)
    (game / "rock.png").write_bytes(b"not a png")
    _sprites, placeholders = load_sprites(cfg, tmp_path)
    assert "rock" in placeholders
