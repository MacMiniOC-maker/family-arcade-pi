import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def pygame_session():
    """Fresh pygame before every test, so a test that calls pygame.quit() cannot leak."""
    pygame.init()
    try:
        pygame.mixer.init()
    except pygame.error:
        pass
    yield


@pytest.fixture
def screen():
    return pygame.display.set_mode((1280, 720))


@pytest.fixture
def ctx(tmp_path):
    from arcade.art import Art
    from arcade.scene import Context
    from arcade.sound import Sound

    return Context(Art(tmp_path), Sound(), random.Random(1))
