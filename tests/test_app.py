import pygame

from arcade.app import SHAKE_GAP, SHAKE_THRESHOLD, App
from arcade.games import GAMES, GameInfo
from arcade.input import Kind
from arcade.scene import Scene
from arcade.winddown import Phase


class Fake(Scene):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.actions = []

    def handle(self, action):
        self.actions.append(action)


def make(ctx, minutes=10.0, n=2, start="menu"):
    games = [GameInfo(f"fake{i}", "tile_monster", Fake, f"Fake {i}") for i in range(n)]
    return App(ctx, games, minutes, start=start)


def press():
    return pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0)


def right():
    return pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0)


def run(app, seconds, dt=0.1):
    for _ in range(round(seconds / dt)):
        app.step([], dt)


def test_starts_on_menu(ctx):
    app = make(ctx)
    assert app.running and app.scene_name == "menu" and app.winddown is None


def test_press_launches_selected(ctx):
    app = make(ctx)
    app.step([right()], 0.05)
    app.step([press()], 0.05)
    assert app.scene_name == "fake1"
    assert isinstance(app.scene, Fake)
    assert app.winddown is not None
    assert app.switches == 1


def test_adult_exit_returns_to_menu_keeping_selection(ctx):
    app = make(ctx)
    app.step([right(), press()], 0.05)
    assert app.scene_name == "fake1"
    app.step([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0)], 0.1)
    run(app, 3.1)
    assert app.scene_name == "menu"
    assert app.scene.selected == 1
    assert app.running
    assert app.winddown is None


def test_adult_exit_on_menu_stops(ctx):
    app = make(ctx)
    app.step([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0)], 0.1)
    run(app, 3.1)
    assert not app.running


def test_quit_anywhere(ctx):
    app = make(ctx)
    app.step([pygame.event.Event(pygame.QUIT)], 0.1)
    assert not app.running
    app = make(ctx)
    app.step([press()], 0.1)
    app.step([pygame.event.Event(pygame.QUIT)], 0.1)
    assert not app.running


def test_ctrl_q_quits(ctx):
    app = make(ctx)
    app.step([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q, mod=pygame.KMOD_CTRL)], 0.1)
    assert not app.running


def test_actions_reach_game(ctx):
    app = make(ctx)
    app.step([press()], 0.1)
    app.step([press()], 0.1)
    kinds = [a.kind for a in app.scene.actions]
    assert Kind.PRESS in kinds and Kind.STEER in kinds


def test_start_in_game(ctx):
    app = make(ctx, start="fake1")
    assert app.scene_name == "fake1"
    assert app.winddown is not None


def test_winddown_returns_to_menu_and_plays_goodnight_once(ctx):
    played = []
    ctx.sound.play = played.append
    app = make(ctx, minutes=0.05)
    app.step([press()], 0.1)
    played.clear()
    run(app, 26.8)
    assert app.scene_name != "menu"
    run(app, 0.5)
    assert app.scene_name == "menu"
    assert played.count("goodnight") == 1
    run(app, 3.0)
    assert played.count("goodnight") == 1


def test_no_actions_while_waving(ctx):
    app = make(ctx, minutes=0.05)
    app.step([press()], 0.1)
    game = app.scene
    run(app, 24.0)
    assert app.winddown.phase is Phase.WAVING
    before = len(game.actions)
    app.step([press(), right()], 0.1)
    during_wave = game.actions[before:]
    # no press or move gets through; the game only hears "nothing held" so it settles
    assert all(a.kind is Kind.STEER and a.x == 0 and a.y == 0 for a in during_wave)


def test_release_during_the_wave_reaches_the_game_as_neutral_steering(ctx):
    # Regression: STEER was blocked during the wave, so a stick or arrow let go during the
    # goodnight kept steering the pointer, car or launcher to the edge.
    app = make(ctx, minutes=0.05, start="fake0")
    game = app.scene
    run(app, 22.9)
    app.step([right()], 0.1)
    assert game.actions[-1].kind is Kind.STEER and game.actions[-1].x == 1.0
    run(app, 0.2)
    assert app.winddown.phase is Phase.WAVING
    app.step([pygame.event.Event(pygame.KEYUP, key=pygame.K_RIGHT, mod=0)], 0.1)
    assert game.actions[-1].kind is Kind.STEER and game.actions[-1].x == 0.0


def test_unknown_request_ignored(ctx):
    app = make(ctx)
    app.scene.request = "nope"
    app.step([], 0.1)
    assert app.scene_name == "menu"
    assert app.scene.request is None
    assert app.switches == 0


def test_dt_clamped(ctx):
    app = make(ctx)
    app.step([press()], 0.1)
    app.step([], 5.0)
    assert abs(app.winddown.elapsed - 0.1) < 1e-9


def test_dimmed_frame_is_darker(ctx, screen):
    app = make(ctx, minutes=0.05)
    app.step([press()], 0.1)
    app.scene.draw = lambda s: s.fill((200, 200, 200))
    plain = pygame.Surface((1280, 720))
    app.draw(plain)
    run(app, 13.0)
    assert app.winddown.phase is Phase.DIMMING
    dim = pygame.Surface((1280, 720))
    app.draw(dim)
    assert dim.get_at((5, 5))[0] < plain.get_at((5, 5))[0]


def test_waving_draws_friend(ctx):
    app = make(ctx, minutes=0.05)
    app.step([press()], 0.1)
    app.scene.draw = lambda s: s.fill((200, 200, 200))
    run(app, 23.5)
    assert app.winddown.phase is Phase.WAVING
    a = pygame.Surface((1280, 720))
    app.draw(a)
    assert a.get_at((640, 360)) != a.get_at((5, 5))



def _pad(kind, button):
    return pygame.event.Event(kind, instance_id=0, button=button)


def _hold_combo_3s(app):
    from arcade.input import BTN_CREATE, BTN_OPTIONS

    down = pygame.CONTROLLERBUTTONDOWN
    app.step([_pad(down, BTN_OPTIONS), _pad(down, BTN_CREATE)], 0.05)
    for _ in range(62):
        app.step([], 0.05)


def test_controller_combo_quits_from_real_menu(ctx):

    app = App(ctx, GAMES, 10.0)
    _hold_combo_3s(app)
    assert app.scene_name == "menu"
    assert app.switches == 0
    assert not app.running


def test_controller_combo_exits_game_then_quits_after_rehold(ctx):
    from arcade.input import BTN_CREATE, BTN_OPTIONS

    app = make(ctx)
    app.step([press()], 0.05)
    assert app.scene_name == "fake0"
    _hold_combo_3s(app)
    assert app.scene_name == "menu" and app.running
    app.step(
        [_pad(pygame.CONTROLLERBUTTONUP, BTN_OPTIONS), _pad(pygame.CONTROLLERBUTTONUP, BTN_CREATE)],
        0.05,
    )
    _hold_combo_3s(app)
    assert not app.running


class Tilt:
    def __init__(self, v, s=0.0):
        self.v = v
        self.s = s

    def value(self):
        return self.v

    def shake(self):
        return self.s


def _steer(app):
    app.step([], 0.1)
    return app.scene.actions[-1]


def test_tilt_steers_both_ways_clamped_when_the_stick_is_at_rest(ctx):
    ctx.steering = Tilt((1.0, -0.5))
    app = make(ctx, start="fake0")
    assert (_steer(app).x, _steer(app).y) == (1.0, -0.5)
    ctx.steering.v = (9.0, -9.0)
    assert (_steer(app).x, _steer(app).y) == (1.0, -1.0)
    ctx.steering.v = None
    assert (_steer(app).x, _steer(app).y) == (0.0, 0.0)


def test_a_pushed_stick_or_held_arrow_wins_over_tilt_on_its_own_axis(ctx):
    ctx.steering = Tilt((1.0, 1.0))
    app = make(ctx, start="fake0")
    app.step([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0)], 0.1)
    action = app.scene.actions[-1]
    assert (action.x, action.y) == (-1.0, 1.0)


def test_tilt_is_neutralised_during_the_wave(ctx):
    ctx.steering = Tilt((1.0, 1.0))
    app = make(ctx, minutes=0.05, start="fake0")
    run(app, 24.0)
    assert app.winddown.phase is Phase.WAVING
    action = _steer(app)
    assert action.kind is Kind.STEER and (action.x, action.y) == (0, 0)


def test_app_wires_rumble_to_its_mapper_unless_given_one(ctx):
    assert ctx.rumble is None
    app = make(ctx)
    assert ctx.rumble == app.mapper.rumble
    own = []
    ctx.rumble = lambda s, t: own.append((s, t))
    make(ctx)
    ctx.rumble(0.5, 0.1)
    assert own == [(0.5, 0.1)]


def _shakes(app):
    return [a for a in app.scene.actions if a.kind is Kind.SHAKE]


def test_a_hard_shake_reaches_the_game_with_its_strength(ctx):
    ctx.steering = Tilt(None, s=0.8)
    app = make(ctx, start="fake0")
    app.step([], 0.05)
    assert [a.strength for a in _shakes(app)] == [0.8]


def test_a_gentle_shake_is_not_an_action(ctx):
    ctx.steering = Tilt(None, s=SHAKE_THRESHOLD - 0.01)
    app = make(ctx, start="fake0")
    run(app, 1.0, dt=0.05)
    assert _shakes(app) == []


def test_a_held_shake_gives_one_action_per_gap(ctx):
    ctx.steering = Tilt(None, s=1.0)
    app = make(ctx, start="fake0")
    run(app, SHAKE_GAP - 0.05, dt=0.05)  # inside one gap
    assert len(_shakes(app)) == 1
    run(app, 1.0, dt=0.05)
    assert len(_shakes(app)) in (3, 4)  # about one per 0.35 s, never one per frame


def test_no_shake_during_the_wave(ctx):
    ctx.steering = Tilt(None, s=1.0)
    app = make(ctx, minutes=0.05, start="fake0")
    run(app, 24.0)
    assert app.winddown.phase is Phase.WAVING
    before = len(_shakes(app))
    run(app, 1.0)
    assert len(_shakes(app)) == before
