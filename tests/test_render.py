import random

import pygame
import pytest

from arcade.app import App
from arcade.games import GAMES
from arcade.input import Action, Kind
from arcade.menu import MenuScene
from arcade.scene import HEIGHT, WIDTH, Context
from arcade.winddown import Phase, WindDown


def sample_colours(surface):
    return {
        surface.get_at((x, y))[:3]
        for x in range(0, WIDTH, WIDTH // 8)
        for y in range(0, HEIGHT, HEIGHT // 8)
    }


def frame(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    scene.draw(surface)
    return surface


def same(a, b):
    return pygame.image.tobytes(a, "RGB") == pygame.image.tobytes(b, "RGB")


def fresh_ctx(ctx):
    return Context(ctx.art, ctx.sound, random.Random(7))


def play(scene, press):
    if press:
        scene.handle(Action(Kind.PRESS, button=1))
    for _ in range(16):
        scene.update(0.05)
    return frame(scene)


@pytest.mark.parametrize("game", GAMES, ids=[g.name for g in GAMES])
def test_game_renders_and_press_changes_the_frame(ctx, game):
    # Control scene gets the same time and the same random seed but no press, so the
    # difference can only come from the press.
    control = play(game.factory(fresh_ctx(ctx)), press=False)
    pressed = play(game.factory(fresh_ctx(ctx)), press=True)
    assert len(sample_colours(pressed)) >= 3
    assert not same(control, pressed)


def test_menu_renders_and_press_launches(ctx):
    menu = MenuScene(ctx, GAMES)
    assert len(sample_colours(play(menu, press=False))) >= 3
    menu.handle(Action(Kind.PRESS, button=1))
    if GAMES:
        assert menu.request == GAMES[0].name
    else:
        assert menu.request is None and menu.wiggle > 0


def test_dimmed_frame_is_darker_and_waving_differs(ctx):
    app = App(ctx, [], 0.05)
    app.winddown = WindDown(0.05)
    app.scene.draw = lambda s: s.fill((200, 200, 200))
    normal = frame(app)
    app.winddown.update(13.0)
    assert app.winddown.phase is Phase.DIMMING
    dimming = frame(app)
    app.winddown.update(10.5)
    assert app.winddown.phase is Phase.WAVING
    waving = frame(app)
    assert dimming.get_at((5, 5))[0] < normal.get_at((5, 5))[0]
    assert not same(waving, dimming)


def test_dim_overlay_is_allocated_once(ctx):
    app = App(ctx, [], 0.05)
    app.winddown = WindDown(0.05)
    app.winddown.update(10.0)
    surface = pygame.Surface((WIDTH, HEIGHT))
    app.draw(surface)
    first = app._overlay
    app.winddown.update(1.0)
    app.draw(surface)
    assert app._overlay is first
