import random

import pygame
import pytest

from arcade.app import App
from arcade.games import GAMES, GameInfo
from arcade.input import Action, Kind
from arcade.scene import Scene
from arcade.sim import RandomSteering, random_events, run_app

pytestmark = pytest.mark.fuzz
SEEDS = [1, 2]


@pytest.fixture(params=SEEDS)
def fuzz_rng(request):
    return random.Random(request.param)


@pytest.fixture
def ctx(ctx, fuzz_rng):
    """Every fuzz run also tilts and shakes a pretend pad."""
    ctx.steering = RandomSteering(random.Random(fuzz_rng.random()))
    return ctx


def test_the_pretend_pad_tilts_drops_out_and_shakes(ctx):
    app = App(ctx, GAMES, 10.0, start=GAMES[0].name)
    seen = []
    handle = app.scene.handle
    app.scene.handle = lambda action: seen.append(action) or handle(action)
    tilts = set()
    for _ in range(600):
        tilts.add(ctx.steering.tilt)
        app.step([], 1 / 30)
    assert None in tilts and len(tilts) > 5
    assert any(a.kind is Kind.SHAKE and a.strength > 0 for a in seen)
    assert any(a.kind is Kind.STEER and a != Action(Kind.STEER) for a in seen)


def test_random_events_are_safe_and_never_exit(fuzz_rng):
    for event in random_events(fuzz_rng, 500):
        assert event.type != pygame.QUIT
        if event.type == pygame.KEYDOWN:
            assert event.key != pygame.K_ESCAPE


def test_menu_fuzz(ctx, fuzz_rng):
    app = App(ctx, GAMES, 10.0)
    run_app(app, 660, fuzz_rng)
    assert app.running


def test_app_switching_fuzz(ctx, fuzz_rng):
    games = [GameInfo(f"fake{i}", "tile_monster", Scene, f"Fake {i}") for i in range(3)]
    app = App(ctx, games, 0.05)
    surface = pygame.Surface((1280, 720))
    launched = set()
    returns = 0
    was_in_game = False

    def watch(a):
        nonlocal returns, was_in_game
        in_game = a.scene_name != "menu"
        if in_game:
            launched.add(a.scene_name)
        elif was_in_game:
            returns += 1
        was_in_game = in_game
        return False

    run_app(app, 90, fuzz_rng, surface=surface, until=watch)
    assert app.running
    assert app.switches > 0
    assert launched
    assert returns > 0


@pytest.mark.parametrize("game", GAMES or [None], ids=lambda g: g.name if g else "none")
def test_game_fuzz(ctx, fuzz_rng, game):
    if game is None:
        pytest.skip("no games registered yet")
    app = App(ctx, GAMES, 10.0, start=game.name)
    surface = pygame.Surface((1280, 720))
    peak = 0

    def done(a):
        nonlocal peak
        if a.scene_name != "menu":
            peak = max(peak, a.scene.object_count())
        return a.scene_name == "menu"

    elapsed = run_app(app, 640, fuzz_rng, surface=surface, until=done)
    assert app.scene_name == "menu"
    assert 624 <= elapsed <= 626
    assert peak < 5000
