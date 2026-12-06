import pygame
import pytest

from arcade.games import GAMES
from arcade.games.monster import (
    BURP_EVERY,
    CONFETTI_CAP,
    CONFETTI_LIFE,
    CONFETTI_PER_BURP,
    FLIGHT_CAP,
    FLIGHT_SECONDS,
    FOOD_CACHE_MAX,
    FOODS,
    GROW,
    MAX_SCALE,
    MONSTER_CACHE_MAX,
    MonsterScene,
)
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH

PRESS = Action(Kind.PRESS, button=1)
MOVE = Action(Kind.MOVE, dx=1)


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


@pytest.fixture
def scene(ctx):
    ctx.sound = SpySound()
    return MonsterScene(ctx)


def advance(scene, seconds, step=0.01):
    for _ in range(round(seconds / step)):
        scene.update(step)


def eat(scene, n=1):
    for _ in range(n):
        scene.handle(PRESS)
        advance(scene, FLIGHT_SECONDS + 0.05)


def test_registered_first_in_games():
    assert [g.name for g in GAMES[:1]] == ["monster"]
    assert GAMES[0].tile == "tile_monster"
    assert GAMES[0].factory is MonsterScene


@pytest.mark.parametrize("action", [PRESS, MOVE])
def test_press_or_move_adds_food_with_whoosh(scene, action):
    scene.handle(action)
    assert len(scene.foods) == 1
    assert scene.foods[0].name in FOODS
    assert scene.ctx.sound.played == ["whoosh"]


def test_steer_does_nothing(scene):
    scene.handle(Action(Kind.STEER, x=1.0, y=1.0))
    assert scene.foods == []
    assert scene.ctx.sound.played == []


def test_foods_start_at_bottom_corners_and_vary(scene):
    names, sides = set(), set()
    for _ in range(40):
        scene.foods.clear()
        scene.handle(PRESS)
        f = scene.foods[0]
        names.add(f.name)
        assert f.sy >= HEIGHT - 120
        sides.add(f.sx < WIDTH / 2)
    assert names == set(FOODS)
    assert sides == {True, False}


def test_food_flies_along_an_arc_into_the_mouth(scene):
    scene.handle(PRESS)
    f = scene.foods[0]
    mx, my = scene.mouth()
    start = scene.food_pos(f)
    advance(scene, FLIGHT_SECONDS / 2)
    mid = scene.food_pos(f)
    assert mid[1] < min(start[1], my)  # arcs above both ends
    scene.update(FLIGHT_SECONDS / 2 - 0.005)
    end = scene.food_pos(f)
    assert abs(end[0] - mx) < 15 and abs(end[1] - my) < 15


def test_arrival_after_flight_chomps_and_grows(scene):
    scene.handle(PRESS)
    advance(scene, FLIGHT_SECONDS - 0.05)
    assert scene.ctx.sound.played == ["whoosh"]
    assert len(scene.foods) == 1
    advance(scene, 0.1)
    assert scene.foods == []
    assert scene.ctx.sound.played == ["whoosh", "chomp"]
    assert scene.scale == pytest.approx(1.0 + GROW, abs=0.01)


def test_mouth_open_only_in_last_quarter_second(scene):
    assert scene.mouth_open() is False
    scene.handle(PRESS)
    advance(scene, FLIGHT_SECONDS - 0.3)
    assert scene.mouth_open() is False
    advance(scene, 0.1)
    assert scene.mouth_open() is True
    advance(scene, 0.3)
    assert scene.mouth_open() is False


def test_draw_uses_open_and_closed_monster_art(scene):
    seen = []
    real_get = scene.ctx.art.get
    scene.ctx.art.get = lambda n: (seen.append(n), real_get(n))[1]
    surface = pygame.Surface((WIDTH, HEIGHT))
    scene.draw(surface)
    assert "monster_closed" in seen and "monster_open" not in seen
    seen.clear()
    scene.handle(PRESS)
    advance(scene, FLIGHT_SECONDS - 0.1)
    scene.draw(surface)
    assert "monster_open" in seen
    assert any(n.startswith("food_") for n in seen)
    assert seen[0] == "monster_background"


def test_fifth_arrival_burps_confetti(scene):
    eat(scene, BURP_EVERY - 1)
    assert "burp" not in scene.ctx.sound.played
    assert scene.object_count() == 0
    scene.handle(PRESS)
    advance(scene, FLIGHT_SECONDS + 0.01)
    assert scene.ctx.sound.played.count("burp") == 1
    assert len(scene.confetti) == CONFETTI_PER_BURP == 40
    eat(scene, BURP_EVERY)
    assert scene.ctx.sound.played.count("burp") == 2


def test_scale_clamps_at_max(scene):
    for _ in range(60):
        scene.handle(PRESS)
        scene.update(0.001)
        scene.update(FLIGHT_SECONDS)
        assert scene.scale <= MAX_SCALE
    # Chomp while already at the max: the clamp (not relaxation) must hold it there.
    scene.foods.clear()
    scene.handle(PRESS)
    scene.update(FLIGHT_SECONDS - 0.01)
    scene.scale = MAX_SCALE
    scene.update(0.02)
    assert scene.scale == pytest.approx(MAX_SCALE, abs=0.01)


def test_scale_relaxes_to_one_at_015_per_second(scene):
    scene.scale = 1.5
    advance(scene, 1.0)
    assert scene.scale == pytest.approx(1.35, abs=0.01)
    advance(scene, 5.0)
    assert scene.scale == 1.0


def test_flight_cap_and_extra_presses_wiggle(scene):
    for _ in range(FLIGHT_CAP):
        scene.handle(PRESS)
    assert len(scene.foods) == FLIGHT_CAP == 10
    assert scene.wiggle == 0
    scene.ctx.sound.played.clear()
    scene.handle(PRESS)
    assert len(scene.foods) == FLIGHT_CAP
    assert scene.wiggle > 0
    assert scene.ctx.sound.played  # still audible
    for _ in range(1000):
        scene.handle(MOVE)
        assert len(scene.foods) <= FLIGHT_CAP


def test_wiggle_decays(scene):
    for _ in range(FLIGHT_CAP + 1):
        scene.handle(PRESS)
    advance(scene, 1.0)
    assert scene.wiggle == 0


def test_confetti_cap_and_expiry(scene):
    for _ in range(40):
        scene._burp()
        assert len(scene.confetti) <= CONFETTI_CAP
    assert len(scene.confetti) == CONFETTI_CAP
    assert scene.object_count() == CONFETTI_CAP
    advance(scene, CONFETTI_LIFE + 0.1)
    assert scene.confetti == []


def test_confetti_fades_over_life(scene):
    scene._burp()
    advance(scene, CONFETTI_LIFE - 0.1)
    assert scene.confetti
    advance(scene, 0.2)
    assert not scene.confetti


def test_mashing_with_arrivals_stays_bounded(scene):
    for _ in range(3000):
        scene.handle(PRESS)
        scene.update(0.05)
        assert scene.object_count() <= FLIGHT_CAP + CONFETTI_CAP
    assert 1.0 <= scene.scale <= MAX_SCALE


def test_every_action_and_dt_draws_without_error(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    for action in (PRESS, MOVE, Action(Kind.STEER, x=1), Action(Kind.ADULT_EXIT)):
        scene.handle(action)
        for dt in (0.0, 0.016, 0.1):
            scene.update(dt)
            scene.draw(surface)


def test_big_monster_stays_on_screen(scene):
    scene.scale = MAX_SCALE
    seen = []
    surface = pygame.Surface((WIDTH, HEIGHT))
    real_blit = surface.blit

    class Spy:
        def blit(self, src, dest, *a, **k):
            seen.append((src.get_size(), dest))
            return real_blit(src, dest, *a, **k)

    scene.draw(Spy())
    rects = [d for s, d in seen if s != (WIDTH, HEIGHT)]
    assert rects and rects[0].top >= 0 and rects[0].bottom <= HEIGHT + 1


@pytest.fixture
def transforms(monkeypatch):
    """Counts every scale and rotate the game asks pygame for."""
    calls = []

    def counted(name):
        real = getattr(pygame.transform, name)

        def spy(*args, **kwargs):
            calls.append(name)
            return real(*args, **kwargs)

        return spy

    for name in ("smoothscale", "scale", "rotozoom", "rotate"):
        monkeypatch.setattr(pygame.transform, name, counted(name))
    return calls


def play_a_round(scene, surface):
    """Grow to the biggest with flights in the air, then relax all the way back down."""
    for _ in range(14):
        scene.handle(PRESS)
        for _ in range(8):
            scene.update(1 / 60)
            scene.draw(surface)
    for _ in range(round(5.0 * 60)):
        scene.update(1 / 60)
        scene.draw(surface)


def test_a_warmed_up_game_never_scales_or_turns_a_picture(scene, transforms):
    surface = pygame.Surface((WIDTH, HEIGHT))
    play_a_round(scene, surface)
    assert transforms  # the first round fills the caches
    transforms.clear()
    play_a_round(scene, surface)
    assert transforms == []


def test_the_monster_at_rest_is_the_art_itself(scene, transforms):
    assert scene.monster_image("monster_closed") is scene.ctx.art.get("monster_closed")
    assert transforms == []


def test_the_monster_size_follows_its_scale_to_a_few_pixels(scene):
    width = scene.ctx.art.get("monster_closed").get_width()
    for scale in (1.03, 1.2, 1.37, MAX_SCALE):
        scene.scale = scale
        assert abs(scene.monster_image("monster_open").get_width() - width * scale) <= 4


def test_the_picture_caches_stay_bounded(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    for _ in range(3):
        play_a_round(scene, surface)
    assert len(scene._monsters) <= MONSTER_CACHE_MAX
    assert len(scene._foods) <= FOOD_CACHE_MAX
