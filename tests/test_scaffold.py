import dataclasses

import pygame
import pytest

import arcade.games
from arcade.games import GameInfo


def test_pygame_ce_installed():
    assert pygame.version.ver.startswith("2.")


def test_games_registry_is_a_list():
    assert isinstance(arcade.games.GAMES, list)


def test_gameinfo_is_frozen():
    info = GameInfo(name="x", tile="tile_x", factory=lambda ctx: None, title="X")
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.name = "y"


def test_pygame_and_opencv_are_the_only_runtime_dependencies():
    import re
    import tomllib
    from pathlib import Path

    data = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())
    names = [re.split(r"[<>=!~ ]", d)[0] for d in data["project"]["dependencies"]]
    assert names == ["pygame-ce", "opencv-python-headless"]
    assert "optional-dependencies" not in data["project"]


def test_tracked_pictures_carry_no_hidden_metadata():
    # Generated art arrives with job ids in text chunks; the public repo must not ship them.
    import struct
    import subprocess
    from pathlib import Path

    root = Path(__file__).parent.parent
    names = subprocess.run(
        ["git", "ls-files", "*.png"], capture_output=True, text=True, cwd=root
    ).stdout.split()
    assert names
    for name in names:
        data = (root / name).read_bytes()
        at = 8
        while at < len(data):
            length, kind = struct.unpack(">I4s", data[at : at + 8])
            assert kind not in (b"tEXt", b"iTXt", b"zTXt", b"eXIf"), name
            at += 12 + length
