import math

import pygame
import pytest

from arcade.games import GAMES
from arcade.games.fireworks import (
    AIM_MAX,
    AIM_MIN,
    AIM_START,
    AIM_STEP,
    LAUNCH_Y,
    PALETTES,
    PARTICLE_CAP,
    PARTICLE_LIFE,
    RISE_MIN,
    RISE_SECONDS,
    ROCKET_CAP,
    STEER_SPEED,
    FireworksScene,
    shape_velocities,
)
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH


def press(button=1):
    return Action(Kind.PRESS, button=button)


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


@pytest.fixture
def scene(ctx):
    ctx.sound = SpySound()
    return FireworksScene(ctx)


def advance(scene, seconds, step=0.01):
    for _ in range(round(seconds / step)):
        scene.update(step)


def test_registered_second_in_games():
    assert [g.name for g in GAMES[:2]] == ["monster", "fireworks"]
    assert GAMES[1].tile == "tile_fireworks"
    assert GAMES[1].factory is FireworksScene


def test_aim_starts_at_640(scene):
    assert scene.aim == AIM_START == 640


def test_press_launches_rocket_at_aim_x_with_sound(scene):
    scene.aim = 333
    scene.handle(press())
    assert len(scene.rockets) == 1
    assert scene.rockets[0].x == 333
    assert scene.ctx.sound.played == ["launch"]


def test_rocket_rises_then_bursts_after_0_9_seconds(scene):
    scene.handle(press())
    r = scene.rockets[0]
    assert 150 <= r.rise <= 350
    start_y = scene.rocket_y(r)
    advance(scene, RISE_SECONDS - 0.1)
    assert len(scene.rockets) == 1
    assert scene.rocket_y(r) < start_y
    assert scene.particles == []
    assert "boom" not in scene.ctx.sound.played
    advance(scene, 0.2)
    assert scene.rockets == []
    assert len(scene.particles) > 20
    assert scene.ctx.sound.played == ["launch", "boom"]
    peak = HEIGHT - 60 - r.rise
    assert all(abs(p[1] - peak) < 150 for p in scene.particles)


def test_rise_height_varies_within_range(scene):
    rises = set()
    for _ in range(30):
        scene.rockets.clear()
        scene.handle(press())
        rises.add(scene.rockets[0].rise)
    assert len(rises) > 5
    assert all(150 <= r <= 350 for r in rises)


def test_button_picks_shape_and_palette(scene):
    for b in range(8):
        scene.rockets.clear()
        scene.handle(press(b))
        r = scene.rockets[0]
        assert r.shape == b % 4
        assert r.palette == b
    assert len(PALETTES) == 8
    assert len({tuple(p) for p in PALETTES}) == 8


def test_burst_particles_use_the_palette(scene):
    for b in (0, 5):
        scene.particles.clear()
        scene.handle(press(b))
        advance(scene, RISE_SECONDS + 0.05)
        used = {tuple(p[5:8]) for p in scene.particles}
        assert used <= {tuple(c) for c in PALETTES[b]}
        assert len(used) >= 1


def speeds(velocities):
    return [math.hypot(vx, vy) for vx, vy in velocities]


def test_round_burst_has_varied_speeds(ctx):
    v = shape_velocities(0, ctx.rng)
    assert len(v) == 70
    assert min(speeds(v)) >= 60 - 1e-6 and max(speeds(v)) <= 300 + 1e-6
    assert max(speeds(v)) - min(speeds(v)) > 100


def test_ring_is_one_even_circle(ctx):
    v = shape_velocities(1, ctx.rng)
    assert len(v) == 48
    assert {round(s, 3) for s in speeds(v)} == {260.0}
    angles = sorted(math.atan2(vy, vx) % math.tau for vx, vy in v)
    gaps = {round(b - a, 6) for a, b in zip(angles, angles[1:], strict=False)}
    assert gaps == {round(math.tau / 48, 6)}


def test_star_spoke_tips_alternate_long_and_short(ctx):
    v = shape_velocities(2, ctx.rng)
    assert len(v) == 60
    tips = [speeds(v)[i * 6 + 5] for i in range(10)]
    assert [round(t) for t in tips] == [300, 140] * 5
    # the first spoke points straight up
    assert v[5][0] == pytest.approx(0, abs=1e-6) and v[5][1] == pytest.approx(-300)


def test_heart_points_down_at_the_tip_and_has_two_lobes_on_top(ctx):
    v = shape_velocities(3, ctx.rng)
    assert len(v) == 60
    xs = [vx for vx, _ in v]
    ys = [vy for _, vy in v]
    # left-right symmetric
    assert sorted(round(x, 3) for x in xs) == sorted(round(-x, 3) for x in xs)
    # the single lowest point (the tip, screen y grows down) is on the centre line
    tip = max(v, key=lambda p: p[1])
    assert tip[0] == pytest.approx(0, abs=1e-6)
    # the centre top dips below the lobes: the highest points are off-centre
    top = min(v, key=lambda p: p[1])
    assert abs(top[0]) > 50
    assert max(ys) > -min(ys)  # tip reaches further than the lobes


def test_move_shifts_aim_and_clamps(scene):
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.aim == AIM_START + AIM_STEP == 760
    scene.handle(Action(Kind.MOVE, dx=-1))
    scene.handle(Action(Kind.MOVE, dx=-1))
    assert scene.aim == 520
    for _ in range(20):
        scene.handle(Action(Kind.MOVE, dx=-1))
    assert scene.aim == AIM_MIN == 80
    for _ in range(40):
        scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.aim == AIM_MAX == 1200


def test_move_always_visibly_acknowledged(scene):
    before = scene.pulse
    scene.handle(Action(Kind.MOVE, dy=-1))
    assert scene.aim == AIM_START
    assert scene.pulse > before
    scene.aim = AIM_MAX
    scene.pulse = 0
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.pulse > 0
    advance(scene, 1.0)
    assert scene.pulse == 0


def test_steer_moves_aim_continuously_and_clamps(scene):
    scene.handle(Action(Kind.STEER, x=1.0))
    advance(scene, 0.5)
    assert scene.aim == pytest.approx(AIM_START + STEER_SPEED * 0.5, abs=1)
    scene.handle(Action(Kind.STEER, x=0.0))
    held = scene.aim
    advance(scene, 0.5)
    assert scene.aim == held
    scene.handle(Action(Kind.STEER, x=-1.0))
    advance(scene, 5.0)
    assert scene.aim == AIM_MIN
    scene.handle(Action(Kind.STEER, x=1.0))
    advance(scene, 5.0)
    assert scene.aim == AIM_MAX


def test_particles_fall_and_fade_then_expire(scene):
    scene.handle(press(0))
    advance(scene, RISE_SECONDS + 0.02)
    assert scene.particles
    p = scene.particles[0]
    vy0 = p[3]
    advance(scene, 0.2)
    assert p[3] > vy0  # gravity pulls down
    advance(scene, PARTICLE_LIFE)
    assert scene.particles == []
    assert scene.object_count() == 0


def test_rocket_cap_bursts_oldest_and_still_launches(scene):
    for _ in range(ROCKET_CAP):
        scene.handle(press())
    assert len(scene.rockets) == ROCKET_CAP == 12
    scene.ctx.sound.played.clear()
    scene.handle(press())
    assert len(scene.rockets) == ROCKET_CAP
    assert scene.particles  # the oldest went off early
    # ...but never down near the launcher: at least as high as the lowest normal burst
    assert all(p[1] <= LAUNCH_Y - RISE_MIN for p in scene.particles)
    assert "launch" in scene.ctx.sound.played


def test_caps_hold_under_1000_presses(scene):
    for i in range(1000):
        scene.handle(press(i))
        scene.update(0.03)
        assert len(scene.rockets) <= ROCKET_CAP
        assert len(scene.particles) <= PARTICLE_CAP
    assert PARTICLE_CAP == 1500


def test_particle_cap_drops_oldest_first(scene):
    scene.particles = [[0, 0, 0, 0, 0.0, 1, 2, 3, 0] for _ in range(PARTICLE_CAP)]
    scene.particles[0][0] = -1  # marker for the oldest
    scene.handle(press())
    advance(scene, RISE_SECONDS + 0.02)
    assert len(scene.particles) == PARTICLE_CAP
    assert all(p[0] != -1 for p in scene.particles)


def test_actions_of_every_kind_never_raise(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    for action in (
        press(7),
        Action(Kind.MOVE, dx=1, dy=1),
        Action(Kind.STEER, x=1, y=1),
        Action(Kind.ADULT_EXIT),
        Action(Kind.QUIT),
    ):
        scene.handle(action)
        for dt in (0.0, 0.016, 0.5):
            scene.update(dt)
            scene.draw(surface)


def test_draw_background_first_then_marker_changes_frame(scene):
    seen = []
    real_get = scene.ctx.art.get
    scene.ctx.art.get = lambda n: (seen.append(n), real_get(n))[1]
    surface = pygame.Surface((WIDTH, HEIGHT))
    scene.draw(surface)
    assert seen[0] == "fireworks_background"
    scene.handle(press(2))
    advance(scene, RISE_SECONDS + 0.3)
    before = surface.copy()
    scene.draw(surface)
    assert pygame.image.tobytes(before, "RGB") != pygame.image.tobytes(surface, "RGB")


def test_aim_marker_moves_on_screen(scene):
    a = pygame.Surface((WIDTH, HEIGHT))
    b = pygame.Surface((WIDTH, HEIGHT))
    scene.draw(a)
    scene.handle(Action(Kind.MOVE, dx=1))
    advance(scene, 1.0)
    scene.draw(b)
    assert pygame.image.tobytes(a, "RGB") != pygame.image.tobytes(b, "RGB")


@pytest.mark.parametrize("step", [1 / 60, 0.1])  # 0.1 s is the largest step App ever sends
@pytest.mark.parametrize("edge", [AIM_MIN, AIM_MAX])
@pytest.mark.parametrize("button", [0, 1, 2, 3])
def test_bursts_launched_at_the_edge_stay_on_screen(scene, edge, button, step):
    # Regression: at the aim limit up to 40% of a ring or heart burst was drawn off-screen.
    scene.aim = float(edge)
    scene.handle(press(button))
    for _ in range(int((RISE_SECONDS + PARTICLE_LIFE) / step) + 2):
        scene.update(step)
        for p in scene.particles:
            assert p[8] <= p[0] <= WIDTH - p[8], (edge, button, p[0])  # whole dot on screen


def test_a_rocket_starts_at_the_launcher_and_curves_inward(scene):
    scene.aim = float(AIM_MIN)
    scene.handle(press())
    rocket = scene.rockets[0]
    assert scene.rocket_x(rocket) == AIM_MIN  # leaves from where the launcher is
    scene.update(RISE_SECONDS * 0.5)
    halfway = scene.rocket_x(rocket)
    assert AIM_MIN < halfway
