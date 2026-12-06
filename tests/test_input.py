import pygame
import pytest

from arcade.input import (
    AXIS_MAX,
    BTN_CREATE,
    BTN_OPTIONS,
    EXIT_HOLD_SECONDS,
    Action,
    InputMapper,
    Kind,
)

E = pygame.event.Event


def kd(key, mod=0):
    return E(pygame.KEYDOWN, key=key, mod=mod)


def ku(key):
    return E(pygame.KEYUP, key=key, mod=0)


def cbd(button, iid=7):
    return E(pygame.CONTROLLERBUTTONDOWN, instance_id=iid, button=button)


def cbu(button, iid=7):
    return E(pygame.CONTROLLERBUTTONUP, instance_id=iid, button=button)


def axis(a, value, iid=7):
    return E(pygame.CONTROLLERAXISMOTION, instance_id=iid, axis=a, value=value)


@pytest.fixture
def m():
    return InputMapper()


def steer(mapper):
    last = mapper.update(0.0)[-1]
    assert last.kind is Kind.STEER
    return last


def test_letter_press_arrow_move_esc_nothing(m):
    assert m.handle_event(kd(pygame.K_a)) == [Action(Kind.PRESS, button=pygame.K_a % 8)]
    assert m.handle_event(kd(pygame.K_LEFT)) == [Action(Kind.MOVE, dx=-1)]
    assert m.handle_event(kd(pygame.K_UP)) == [Action(Kind.MOVE, dy=-1)]
    assert m.handle_event(kd(pygame.K_ESCAPE)) == []


def test_quit_events(m):
    assert m.handle_event(kd(pygame.K_q, pygame.KMOD_CTRL)) == [Action(Kind.QUIT)]
    assert m.handle_event(kd(pygame.K_q)) == [Action(Kind.PRESS, button=pygame.K_q % 8)]
    assert m.handle_event(E(pygame.QUIT)) == [Action(Kind.QUIT)]


def test_controller_buttons(m):
    assert m.handle_event(cbd(pygame.CONTROLLER_BUTTON_A)) == [
        Action(Kind.PRESS, button=pygame.CONTROLLER_BUTTON_A % 8)
    ]
    assert m.handle_event(cbd(pygame.CONTROLLER_BUTTON_DPAD_UP)) == [Action(Kind.MOVE, dy=-1)]
    assert m.handle_event(cbd(pygame.CONTROLLER_BUTTON_DPAD_RIGHT)) == [Action(Kind.MOVE, dx=1)]
    assert m.handle_event(cbd(BTN_OPTIONS)) == []
    assert m.handle_event(cbd(BTN_CREATE)) == []


def test_axis_crossing_emits_once_and_rearms(m):
    lx = pygame.CONTROLLER_AXIS_LEFTX
    assert m.handle_event(axis(lx, 0)) == []
    assert m.handle_event(axis(lx, int(0.7 * AXIS_MAX))) == [Action(Kind.MOVE, dx=1)]
    assert m.handle_event(axis(lx, int(0.9 * AXIS_MAX))) == []
    assert m.handle_event(axis(lx, int(0.1 * AXIS_MAX))) == []
    assert m.handle_event(axis(lx, int(0.7 * AXIS_MAX))) == [Action(Kind.MOVE, dx=1)]
    assert m.handle_event(axis(lx, int(-0.8 * AXIS_MAX), iid=9)) == [Action(Kind.MOVE, dx=-1)]
    ly = pygame.CONTROLLER_AXIS_LEFTY
    assert m.handle_event(axis(ly, -AXIS_MAX)) == [Action(Kind.MOVE, dy=-1)]


def test_axis_flick_straight_to_opposite_side_moves_again(m):
    lx = pygame.CONTROLLER_AXIS_LEFTX
    assert m.handle_event(axis(lx, int(0.9 * AXIS_MAX))) == [Action(Kind.MOVE, dx=1)]
    assert m.handle_event(axis(lx, int(-0.9 * AXIS_MAX))) == [Action(Kind.MOVE, dx=-1)]
    assert m.handle_event(axis(lx, int(-0.95 * AXIS_MAX))) == []


def test_steer_keyboard_and_deadzone(m):
    assert steer(m) == Action(Kind.STEER)
    m.handle_event(kd(pygame.K_RIGHT))
    assert steer(m).x == 1.0
    m.handle_event(kd(pygame.K_LEFT))
    assert steer(m).x == 0.0
    m.handle_event(ku(pygame.K_LEFT))
    assert steer(m).x == 1.0
    m.handle_event(ku(pygame.K_RIGHT))
    assert steer(m).x == 0.0
    m.handle_event(kd(pygame.K_UP))
    assert steer(m).y == -1.0
    m.handle_event(ku(pygame.K_UP))
    m.handle_event(axis(pygame.CONTROLLER_AXIS_LEFTX, int(0.1 * AXIS_MAX)))
    assert steer(m).x == 0.0
    m.handle_event(axis(pygame.CONTROLLER_AXIS_LEFTX, AXIS_MAX))
    assert steer(m).x == pytest.approx(1.0)


def test_controller_axes_steer(m):
    m.handle_event(axis(pygame.CONTROLLER_AXIS_LEFTY, -32768))
    assert steer(m).y == pytest.approx(-1.0)
    m.handle_event(axis(pygame.CONTROLLER_AXIS_LEFTY, 0))
    before = m.handle_event(axis(pygame.CONTROLLER_AXIS_TRIGGERLEFT, -32768))
    assert before == []
    assert steer(m) == Action(Kind.STEER)
    m.handle_event(axis(pygame.CONTROLLER_AXIS_RIGHTX, AXIS_MAX))
    assert steer(m) == Action(Kind.STEER)


def test_update_always_ends_with_one_steer(m):
    m.handle_event(kd(pygame.K_ESCAPE))
    acts = m.update(EXIT_HOLD_SECONDS)
    assert [a.kind for a in acts] == [Kind.ADULT_EXIT, Kind.STEER]


def exits(actions):
    return [a for a in actions if a.kind is Kind.ADULT_EXIT]


def test_esc_hold_timing_and_rearm(m):
    m.handle_event(kd(pygame.K_ESCAPE))
    assert not exits(m.update(2.9))
    assert len(exits(m.update(0.2))) == 1
    assert not exits(m.update(1.0))
    m.handle_event(ku(pygame.K_ESCAPE))
    m.handle_event(kd(pygame.K_ESCAPE))
    assert len(exits(m.update(3.0))) == 1


def test_esc_released_early_needs_full_hold(m):
    m.handle_event(kd(pygame.K_ESCAPE))
    m.update(2.5)
    m.handle_event(ku(pygame.K_ESCAPE))
    m.update(0.1)
    m.handle_event(kd(pygame.K_ESCAPE))
    assert not exits(m.update(2.9))
    assert len(exits(m.update(0.2))) == 1


def test_controller_exit_combo(m):
    m.handle_event(cbd(BTN_OPTIONS, 7))
    m.handle_event(cbd(BTN_CREATE, 7))
    assert not exits(m.update(2.9))
    assert len(exits(m.update(0.2))) == 1


def test_controller_combo_needs_same_device(m):
    m.handle_event(cbd(BTN_OPTIONS, 7))
    m.handle_event(cbd(BTN_CREATE, 8))
    assert not exits(m.update(5.0))


def test_controller_removed_cancels_hold(m):
    m.handle_event(cbd(BTN_OPTIONS, 7))
    m.handle_event(cbd(BTN_CREATE, 7))
    m.update(2.0)
    m.handle_event(E(pygame.CONTROLLERDEVICEREMOVED, instance_id=7))
    assert not exits(m.update(5.0))


def test_button_release_cancels_combo(m):
    m.handle_event(cbd(BTN_OPTIONS))
    m.handle_event(cbd(BTN_CREATE))
    m.update(2.0)
    m.handle_event(cbu(BTN_CREATE))
    assert not exits(m.update(5.0))


def test_raw_joystick_events_ignored(m):
    for ev in (
        E(pygame.JOYBUTTONDOWN, instance_id=0, button=0),
        E(pygame.JOYHATMOTION, instance_id=0, hat=0, value=(0, 1)),
        E(pygame.JOYAXISMOTION, instance_id=0, axis=0, value=1.0),
    ):
        assert m.handle_event(ev) == []
    assert steer(m) == Action(Kind.STEER)


def test_hot_plug_and_malformed_events_do_not_raise(m):
    assert m.handle_event(E(pygame.CONTROLLERDEVICEADDED, device_index=99)) == []
    assert m.handle_event(E(pygame.CONTROLLERDEVICEREMOVED, instance_id=1234)) == []
    assert m.handle_event(E(pygame.CONTROLLERBUTTONDOWN)) == []
    assert m.handle_event(E(pygame.KEYDOWN)) == []
    assert m.handle_event(E(pygame.CONTROLLERAXISMOTION)) == []


def test_reset_holds_restarts_the_exit_timer_but_keeps_what_is_held(m):
    # A scene switch must not forget a stick or arrow the toddler is still holding
    # (SDL sends no new event for a held key or a stick at full travel).
    m.handle_event(kd(pygame.K_RIGHT))
    m.handle_event(axis(pygame.CONTROLLER_AXIS_LEFTY, AXIS_MAX))
    m.reset_holds()
    assert steer(m) == Action(Kind.STEER, x=1.0, y=pytest.approx(1.0))


def test_exit_combo_held_through_a_scene_switch_fires_only_after_release(m):
    m.handle_event(kd(pygame.K_ESCAPE))
    assert len(exits(m.update(3.0))) == 1
    m.reset_holds()  # the app left the game; Esc is still down
    assert not exits(m.update(5.0))
    m.handle_event(ku(pygame.K_ESCAPE))
    m.handle_event(kd(pygame.K_ESCAPE))
    assert len(exits(m.update(3.0))) == 1


def test_partial_exit_hold_through_a_switch_needs_a_fresh_hold(m):
    # Safer: a combo held while the scene changes (e.g. at the end of a wind-down) never
    # quits by carrying on; the adult lets go and holds again.
    m.handle_event(cbd(BTN_OPTIONS))
    m.handle_event(cbd(BTN_CREATE))
    m.update(2.0)
    m.reset_holds()
    assert not exits(m.update(5.0))
    m.handle_event(cbu(BTN_CREATE))
    m.handle_event(cbd(BTN_CREATE))
    assert len(exits(m.update(3.0))) == 1


class FakePad:
    def __init__(self, instance_id):
        self._id = instance_id

    def as_joystick(self):
        return self

    def get_instance_id(self):
        return self._id


def test_plugging_in_a_pad_opens_and_keeps_it_until_unplugged(monkeypatch):
    # SDL only sends a pad's events while it is open, so the mapper must keep a reference.
    import arcade.input as input_module

    opened = []

    def fake_controller(index):
        opened.append(index)
        return FakePad(40 + index)

    monkeypatch.setattr(input_module.sdl_controller, "Controller", fake_controller)
    m = InputMapper()
    m.handle_event(pygame.event.Event(pygame.CONTROLLERDEVICEADDED, device_index=2))
    assert opened == [2]
    assert isinstance(m._controllers.get(42), FakePad)
    m.handle_event(pygame.event.Event(pygame.CONTROLLERDEVICEREMOVED, instance_id=42))
    assert 42 not in m._controllers


class RumblePad(FakePad):
    def __init__(self, instance_id, fail=False):
        super().__init__(instance_id)
        self.calls = []
        self.fail = fail

    def rumble(self, low, high, ms):
        if self.fail:
            raise pygame.error("no rumble")
        self.calls.append((low, high, ms))


def test_rumble_reaches_every_pad_and_survives_a_failing_one():
    m = InputMapper()
    good, bad = RumblePad(1), RumblePad(2, fail=True)
    m._controllers = {1: good, 2: bad, 3: object()}  # a pad without rumble is skipped too
    m.rumble(0.6, 0.25)
    assert good.calls == [(0.6, 0.6, 250)]


def test_rumble_with_no_pads_is_a_noop():
    InputMapper().rumble(1.0, 1.0)


L2, R2 = pygame.CONTROLLER_AXIS_TRIGGERLEFT, pygame.CONTROLLER_AXIS_TRIGGERRIGHT


def test_squeezing_a_trigger_is_one_press_until_it_is_let_go(m):
    assert m.handle_event(axis(L2, 10000)) == []  # a light touch is not a press
    assert m.handle_event(axis(L2, 30000)) == [Action(Kind.PRESS, button=6)]
    assert m.handle_event(axis(L2, 32767)) == []  # still the same squeeze
    assert m.handle_event(axis(L2, 15000)) == []  # eased off, but not let go
    assert m.handle_event(axis(L2, 30000)) == []
    assert m.handle_event(axis(L2, 0)) == []
    assert m.handle_event(axis(L2, 30000)) == [Action(Kind.PRESS, button=6)]


def test_each_trigger_is_its_own_button_and_never_steers(m):
    assert m.handle_event(axis(R2, 32767)) == [Action(Kind.PRESS, button=7)]
    assert m.handle_event(axis(L2, 32767)) == [Action(Kind.PRESS, button=6)]
    assert (steer(m).x, steer(m).y) == (0.0, 0.0)


def test_a_trigger_held_when_its_pad_is_unplugged_presses_again_on_the_next_pad(m):
    m.handle_event(axis(R2, 32767))
    m.handle_event(E(pygame.CONTROLLERDEVICEREMOVED, instance_id=7))
    assert m.handle_event(axis(R2, 32767)) == [Action(Kind.PRESS, button=7)]
