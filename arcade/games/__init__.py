from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from arcade.scene import Context, Scene


@dataclass(frozen=True)
class GameInfo:
    name: str  # "monster"
    tile: str  # art name, "tile_monster"
    factory: Callable[[Context], Scene]
    title: str  # shown under the menu tile, for the grown-ups: "Feed the Monster"
    music: str = "playful"  # the tune looping quietly while it is played: assets/music/<name>.mp3


GAMES: list[GameInfo] = []  # each game unit appends its entry here, in spec order

# Registered after GameInfo exists, in spec order. Each game unit adds its entry below.
from arcade.games.monster import MonsterScene  # noqa: E402

GAMES.append(GameInfo("monster", "tile_monster", MonsterScene, "Feed the Monster"))
from arcade.games.fireworks import FireworksScene  # noqa: E402

GAMES.append(GameInfo("fireworks", "tile_fireworks", FireworksScene, "Fireworks", "dreamy"))
from arcade.games.driving import DrivingScene  # noqa: E402

GAMES.append(GameInfo("driving", "tile_driving", DrivingScene, "Driving", "racing"))
from arcade.games.mirror import MirrorScene  # noqa: E402

GAMES.append(GameInfo("mirror", "tile_mirror", MirrorScene, "Magic Mirror", "dreamy"))
from arcade.games.balloons import BalloonsScene  # noqa: E402

GAMES.append(GameInfo("balloons", "tile_balloons", BalloonsScene, "Balloon Party", "bouncy"))
from arcade.games.snowglobe import SnowGlobeScene  # noqa: E402

GAMES.append(GameInfo("snowglobe", "tile_snowglobe", SnowGlobeScene, "Snow Globe", "festive"))
from arcade.games.painter import PainterScene  # noqa: E402

GAMES.append(GameInfo("painter", "tile_painter", PainterScene, "Magic Painter", "dreamy"))
from arcade.games.fruit import FruitScene  # noqa: E402

GAMES.append(GameInfo("fruit", "tile_fruit", FruitScene, "Fruit Splash", "bouncy"))
from arcade.games.tree import TreeScene  # noqa: E402

GAMES.append(GameInfo("tree", "tile_tree", TreeScene, "Trim the Tree", "festive"))


def _sleigh(ctx: Context) -> Scene:
    """Driving again, on the snowy Christmas road."""
    return DrivingScene(ctx, "snow")


GAMES.append(GameInfo("sleigh", "tile_sleigh", _sleigh, "Santa's Sleigh", "festive"))
from arcade.games.hats import HatsScene  # noqa: E402

GAMES.append(GameInfo("hats", "tile_hats", HatsScene, "Silly Hats", "playful"))
from arcade.games.space import SpaceScene  # noqa: E402

GAMES.append(GameInfo("space", "tile_space", SpaceScene, "Rocket Ride", "space"))
