import math
import random

import pygame
import pytest

from arcade.__main__ import ASSETS
from arcade.app import App
from arcade.art import Art
from arcade.games import GAMES
from arcade.games.driving import DrivingScene
from arcade.games.driving.kart import METER_FULL
from arcade.games.driving.scene import (
    BACKDROP_MARGIN,
    BOOST_CAP,
    BOX_CAP,
    FLIGHT_CAP,
    FLYER_CAP,
    FLYER_TURN_CACHE,
    FLYER_TURN_STEP,
    HIT_HALF,
    OBSTACLE_CAP,
    PARTICLE_CAP,
    RIVAL_CAP,
    SPARKLE_CAP,
    SPEED,
    SPRITE_CACHE_MAX,
    STAR_CAP,
    STEER_SPEED,
    X_MAX,
    Obstacle,
    visible_rows,
)
from arcade.games.driving.track import LANES, PLAYER_Z, ROAD_HALF, SEGMENT, STRIPE, Track, walk
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH
from arcade.winddown import Phase


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


class Bend(Track):
    def __init__(self, curve):
        super().__init__(random.Random(1))
        self.curve = curve

    def _section(self):
        return [self.curve] * 40


def calm(s):
    """Nothing new comes down the road unless a test asks for it."""
    s.next_obstacle_seg = s.next_star_seg = s.next_boost_seg = s.next_box_seg = 10**9
    s.rival_clock = math.inf
    s.arch_clock = -math.inf
    return s


def wake(s):
    """Everything comes down the road again, starting now."""
    s.next_obstacle_seg = s.next_star_seg = s.next_boost_seg = s.next_box_seg = 0
    s.rival_clock = s.arch_clock = 0.0
    return s


@pytest.fixture
def scene(ctx):
    ctx.sound = SpySound()
    ctx.rumble = lambda strength, seconds: ctx.rumbles.append((strength, seconds))
    ctx.rumbles = []
    return calm(DrivingScene(ctx))


def advance(scene, seconds, step=0.01):
    for _ in range(round(seconds / step)):
        scene.update(step)


def steer(scene, x=0.0):
    scene.handle(Action(Kind.STEER, x=x))


def obstacle_at(scene, lane_x, ahead=PLAYER_Z + 300.0):
    ob = Obstacle(x=lane_x, z=scene.z + ahead, spec=scene.cfg.obstacles[0], phase=0.0)
    scene.obstacles.append(ob)
    return ob


def test_is_registered_with_a_title():
    game = next(g for g in GAMES if g.name == "driving")
    assert game.tile == "tile_driving" and game.title == "Driving"
    assert game.factory is DrivingScene


def test_drives_forward_at_a_steady_speed_and_clamps_dt(scene):
    advance(scene, 2.0)
    assert scene.z == pytest.approx(SPEED * 2.0)
    scene.update(100.0)
    assert scene.z == pytest.approx(SPEED * 2.1)
    scene.update(-5.0)
    assert scene.z == pytest.approx(SPEED * 2.1)
    assert scene.x == 0.0


def test_steer_moves_x_and_clamps_both_ways(scene):
    steer(scene, 1.0)
    advance(scene, 0.1)
    assert scene.x == pytest.approx(STEER_SPEED * 0.1)
    advance(scene, 3.0)
    assert scene.x == X_MAX
    steer(scene, -1.0)
    advance(scene, 6.0)
    assert scene.x == -X_MAX
    steer(scene, 9.0)  # out of range is clamped
    scene.update(0.05)
    assert scene.x == pytest.approx(-X_MAX + STEER_SPEED * 0.05)


def test_tilting_the_pad_steers_the_car_and_the_stick_wins_when_pushed(ctx):
    class Tilt:
        def value(self):
            return (-1.0, 0.0)

        def shake(self):
            return 0.0

    ctx.steering = Tilt()
    app = App(ctx, GAMES, start="driving")
    app.scene.next_obstacle_seg = 10**9
    app.step([], 0.1)
    assert app.scene.x == pytest.approx(-STEER_SPEED * 0.1)
    app.mapper._axes[0] = [1.0, 0.0]  # the stick held right
    app.step([], 0.1)
    assert app.scene.x == pytest.approx(0.0, abs=1e-9)


def test_steer_beyond_full_is_clamped(scene):
    steer(scene, 9.0)
    advance(scene, 0.1)
    assert scene.x == pytest.approx(STEER_SPEED * 0.1)


def test_arrow_tap_glides_to_the_next_lane_centre(scene):
    scene.handle(Action(Kind.MOVE, dx=1))
    advance(scene, 0.1)
    assert 0 < scene.x < LANES[2]
    advance(scene, 1.0)
    assert scene.x == LANES[2]
    scene.handle(Action(Kind.MOVE, dx=-1))
    advance(scene, 1.0)
    assert scene.x == LANES[1]
    scene.handle(Action(Kind.MOVE, dx=-1))
    advance(scene, 1.0)
    assert scene.x == LANES[0]


def test_arrow_tap_at_the_edge_hops_and_chimes(scene):
    scene.x = LANES[2]
    scene.handle(Action(Kind.MOVE, dx=1))
    assert scene.ctx.sound.played == ["chime"]
    assert scene.bounce > 0 and scene.target is None
    advance(scene, 1.0)
    assert scene.x == LANES[2]


def test_vertical_arrow_hops_and_chimes(scene):
    scene.handle(Action(Kind.MOVE, dy=-1))
    assert scene.ctx.sound.played == ["chime"] and scene.bounce > 0


def test_a_glide_finishes_even_while_steering_then_steering_takes_over(scene):
    # A tilted pad steers on every frame: an arrow tap must still change lane.
    scene.handle(Action(Kind.MOVE, dx=1))
    target = scene.target
    steer(scene, -0.1)
    while scene.target is not None:
        scene.update(0.01)
    assert scene.x == pytest.approx(target)
    scene.update(0.1)
    assert scene.x == pytest.approx(target - 0.1 * STEER_SPEED * 0.1)


def test_santas_sleigh_is_driving_on_the_snow_map_with_bells(ctx):
    game = next(g for g in GAMES if g.name == "sleigh")
    assert (game.tile, game.title, game.music) == ("tile_sleigh", "Santa's Sleigh", "festive")
    ctx.sound = SpySound()
    ctx.art = Art(ASSETS)
    scene = game.factory(ctx)
    assert isinstance(scene, DrivingScene) and scene.cfg.name == "snow"
    assert not scene.placeholders
    scene.handle(Action(Kind.PRESS, button=2))
    assert ctx.sound.played == ["jingle"] and scene.hop_v > 0


def test_press_honks_and_hops(scene):
    scene.handle(Action(Kind.PRESS, button=3))
    assert scene.ctx.sound.played == ["honk"] and scene.hop_v > 0
    assert scene.z == 0.0
    advance(scene, 0.1)
    assert scene.hop_y > 0


def test_hitting_an_obstacle_bumps_and_the_car_keeps_going(scene):
    ob = obstacle_at(scene, scene.x)
    advance(scene, 0.2)
    assert scene.ctx.sound.played == ["boing"]
    assert scene.ctx.rumbles == [(0.6, 0.25)]
    assert ob not in scene.obstacles and len(scene.flying) == 1
    assert scene.bounce > 0 and scene.shake > 0
    z = scene.z
    advance(scene, 1.0)
    assert scene.z == pytest.approx(z + SPEED * 1.0)


def test_dodging_an_obstacle_cheers_with_sparkles_and_no_rumble(scene):
    obstacle_at(scene, scene.x + HIT_HALF + 0.05)
    advance(scene, 0.5)
    assert scene.ctx.sound.played == ["cheer"]
    assert scene.ctx.rumbles == [] and not scene.flying
    assert len(scene.sparkles) > 0


def test_a_hit_without_a_rumble_hook_does_not_raise(scene):
    scene.ctx.rumble = None
    obstacle_at(scene, scene.x)
    advance(scene, 0.5)
    assert len(scene.flying) == 1


def test_flyers_leave_and_are_removed(scene):
    obstacle_at(scene, scene.x)
    advance(scene, 0.3)
    assert scene.flying
    advance(scene, 1.3)
    assert not scene.flying


def test_obstacles_appear_ahead_and_keep_coming(scene):
    scene.next_obstacle_seg = 0
    advance(scene, 0.1)
    assert scene.obstacles
    assert all(ob.z > scene.z + PLAYER_Z for ob in scene.obstacles)
    assert all(ob.x in LANES for ob in scene.obstacles)
    assert scene.obstacles[0].z <= scene.z + (SEGMENT * 125)
    advance(scene, 30.0)
    assert scene.ctx.sound.played


def test_caps_hold_under_mashing_and_a_long_drive(scene):
    for i in range(1000):
        scene.handle(Action(Kind.PRESS, button=i % 8))
        scene.handle(Action(Kind.MOVE, dx=(i % 3) - 1, dy=(i % 5) - 2))
    wake(scene)
    drive = random.Random(9)
    surface = pygame.Surface((WIDTH, HEIGHT))
    for i in range(30 * 240):
        if i % 20 == 0:
            steer(scene, drive.uniform(-1, 1))
        if i % 7 == 0:
            scene.handle(Action(Kind.PRESS))
        if i % 300 == 0:
            scene.give(("turbo", "giant", "magnet", "storm")[i // 300 % 4])
        scene.update(1 / 30)
        if i % 5 == 0:
            scene.draw(surface)  # magnets and confetti storms work on what is on screen
        assert len(scene.obstacles) <= OBSTACLE_CAP
        assert len(scene.flying) <= FLYER_CAP
        assert len(scene.sparkles) <= SPARKLE_CAP
        assert len(scene.stars) <= STAR_CAP and len(scene.flights) <= FLIGHT_CAP
        assert len(scene.rivals) <= RIVAL_CAP and len(scene.boosts) <= BOOST_CAP
        assert len(scene.boxes) <= BOX_CAP and len(scene.particles) <= PARTICLE_CAP
    lists = (scene.obstacles, scene.flying, scene.sparkles, scene.stars, scene.flights,
             scene.rivals, scene.boosts, scene.boxes, scene.particles)  # fmt: skip
    arch = scene.arch_z is not None
    assert scene.object_count() == sum(len(items) for items in lists) + arch


def test_backdrop_shifts_on_curves_and_returns_on_straights(scene):
    scene.track = Bend(3.5)
    advance(scene, 3.0)
    assert scene.backdrop_x < -50
    assert abs(scene.backdrop_x) <= BACKDROP_MARGIN
    scene.track = Bend(-3.5)
    advance(scene, 3.0)
    assert scene.backdrop_x > 50 and scene.backdrop_x <= BACKDROP_MARGIN
    scene.track = Bend(0.0)
    advance(scene, 3.0)
    assert abs(scene.backdrop_x) < 1.0


def test_uses_only_ctx_rng(scene, monkeypatch):
    for name in ("random", "uniform", "randint", "choice", "randrange"):
        monkeypatch.setattr(random, name, lambda *a, **k: pytest.fail("module random used"))
    wake(scene)
    scene.arch_clock = 35.0
    scene.handle(Action(Kind.PRESS))
    surface = pygame.Surface((WIDTH, HEIGHT))
    for treat in ("turbo", "giant", "magnet", "storm"):
        scene.give(treat)
        for _ in range(10):
            advance(scene, 0.25)
            scene.draw(surface)
    scene.star_count = METER_FULL - 1
    scene._pickup(None)
    advance(scene, 8)
    scene.draw(surface)


def test_same_seed_same_drive(ctx):
    def run(seed):
        ctx.rng = random.Random(seed)
        s = DrivingScene(ctx)
        for _ in range(600):
            s.update(1 / 30)
        return (
            s.z, [(o.x, o.z) for o in s.obstacles], s.track.segment(900).curve,
            [(t.x, t.z) for t in s.stars], [(r.name, r.x, r.z) for r in s.rivals],
        )  # fmt: skip

    assert run(4) == run(4)


def test_actions_of_every_kind_never_raise(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    for action in (
        Action(Kind.PRESS, button=7),
        Action(Kind.MOVE, dx=1, dy=1),
        Action(Kind.MOVE, dx=-1),
        Action(Kind.STEER, x=1, y=1),
        Action(Kind.ADULT_EXIT),
        Action(Kind.QUIT),
    ):
        scene.handle(action)
        for dt in (0.0, 0.016, 0.5, 5.0):
            scene.update(dt)
            scene.draw(surface)


def frame(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    scene.draw(surface)
    return surface


def pixels(surface):
    return pygame.image.tobytes(surface, "RGB")


def test_frame_changes_when_steering_and_over_time(scene):
    base = pixels(frame(scene))
    advance(scene, 0.2)
    assert pixels(frame(scene)) != base  # road stripes move
    scene.x = 0.0
    straight = frame(scene)
    steer(scene, 1.0)
    advance(scene, 0.4)
    scene.x = 0.0
    tilted = frame(scene)
    car_area = pygame.Rect(360, 380, 560, 340)
    assert pixels(straight.subsurface(car_area)) != pixels(tilted.subsurface(car_area))


def test_the_car_is_drawn_at_the_bottom_centre(scene):
    surface = frame(scene)
    rect = scene.car_rect()
    assert rect.centerx == WIDTH // 2 and rect.bottom <= 700 and rect.bottom > HEIGHT * 2 // 3
    assert rect.top > HEIGHT // 3
    car = scene.car_image(0.0)
    inside = (car.get_width() // 2, car.get_height() * 11 // 20)  # on the body, below the window
    got = surface.get_at((rect.left + inside[0], rect.top + inside[1]))[:3]
    want = car.get_at(inside)[:3]
    assert all(abs(g - w) <= 8 for g, w in zip(got, want, strict=True))  # edges are soft


def test_the_road_runs_to_a_vanishing_point(scene):
    surface = frame(scene)
    wide = scene.cfg.colours["road"], scene.cfg.colours["road_alt"]
    assert surface.get_at((200, 650))[:3] in wide
    left = [x for x in range(WIDTH) if surface.get_at((x, 712))[:3] in wide]
    far_left = [x for x in range(WIDTH) if surface.get_at((x, 340))[:3] in wide]
    assert min(left) <= 5 and max(left) >= WIDTH - 6  # the road fills the width at the bottom
    assert 0 < len(far_left) < 300  # and narrows to a point far away


def test_the_sprite_cache_is_bounded_after_a_long_drive(scene):
    scene.next_obstacle_seg = 0
    surface = pygame.Surface((WIDTH, HEIGHT))
    for i in range(30 * 90):
        scene.update(1 / 30)
        if i % 3 == 0:
            scene.draw(surface)
    assert 0 < len(scene.sprite_cache) <= SPRITE_CACHE_MAX


@pytest.mark.parametrize("map_name", ["seaside", "snow"])
def test_draws_with_the_real_art_and_every_kart_piece(ctx, screen, map_name):
    ctx.art = Art(ASSETS)
    scene = wake(DrivingScene(ctx, map_name))
    assert not scene.placeholders
    for name in ("rival_truck", "rival_pink", "rival_van", "kart_box", "kart_arch"):
        assert not ctx.art.is_placeholder(name), name
    scene.arch_clock = 30.0
    for i in range(30 * 20):
        scene.update(1 / 30)
        if i % 10 == 0:
            scene.draw(screen)
    assert scene.sprite_cache and scene._arch_cache


def test_goodnight_wave_does_not_tilt_steer_the_car(ctx):
    class Tilt:
        def value(self):
            return (-1.0, 0.0)

        def shake(self):
            return 0.0

    ctx.steering = Tilt()
    app = App(ctx, GAMES, 0.05, start="driving")
    app.scene.next_obstacle_seg = 10**9
    while app.winddown.phase is not Phase.WAVING:
        app.step([], 1 / 30)
    app.scene.x = 0.25
    for _ in range(30):
        app.step([], 1 / 30)
    assert app.scene.x == 0.25


def test_a_lane_glide_under_way_stops_when_the_goodnight_wave_starts(ctx):
    # Regression: an arrow tap just before the wave kept gliding the car a lane over.
    app = App(ctx, GAMES, 0.05, start="driving")
    app.scene.next_obstacle_seg = 10**9
    while app.winddown.phase is not Phase.WAVING:
        app.scene.x = 0.0
        app.scene.target = 2 / 3  # a glide right, started on the frame the wave begins
        app.step([], 1 / 30)
    held = app.scene.x
    for _ in range(15):
        app.step([], 1 / 30)
    assert app.scene.x == held


def test_offscreen_roadside_sprites_are_never_scaled(ctx, monkeypatch):
    scene = calm(DrivingScene(ctx))
    scaled = []
    real = scene._scaled
    monkeypatch.setattr(scene, "_scaled", lambda n, h: scaled.append(real(n, h)) or scaled[-1])
    blits = []
    surface = pygame.Surface((WIDTH, HEIGHT))
    real_fblits = surface.fblits

    class Spy:
        def fblits(self, seq, *a, **k):
            blits.extend(img for img, _dest in seq)
            return real_fblits(seq, *a, **k)

    for _ in range(240):
        scene.update(1 / 60)
        scene._draw_sprites(Spy(), walk(scene.track, scene.z, scene.x * ROAD_HALF))
    # every sprite scaled is drawn, each by all of its pieces
    assert scaled and len(blits) == sum(len(parts) for _size, parts in scaled)


def _ground(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    surface.fill((255, 0, 255))
    strips = walk(scene.track, scene.z, scene.x * ROAD_HALF)
    scene._draw_ground(surface, visible_rows(strips))
    return surface, strips


@pytest.mark.parametrize("curve", [0.0, 3.0, -3.0])
def test_the_road_has_no_gaps_from_the_bottom_to_its_far_end(ctx, curve):
    scene = DrivingScene(ctx)
    scene.track = Bend(curve)
    scene.z = SEGMENT * 7.3
    surface, strips = _ground(scene)
    for y in range(int(strips[-1].y_far) + 2, HEIGHT):
        s = next(s for s in strips if s.y_far <= y + 0.5 <= s.y_near)
        t = (y + 0.5 - s.y_far) / max(s.y_near - s.y_far, 1e-9)
        x = s.x_far + t * (s.x_near - s.x_far)
        if 0 <= x < WIDTH:
            assert surface.get_at((int(x), y))[:3] != (255, 0, 255), f"gap at row {y}"


def test_each_stripe_shade_draws_its_quads_in_order_with_lane_dashes_on_plain_stripes(ctx):
    scene = DrivingScene(ctx)  # seaside: grass on the left, a sea wall on the right
    c = scene.cfg.colours
    plain, alt = (scene._ground_plans[k] for k in (False, True))
    assert [q[0] for q in plain] == [
        c["grass"], c["kerb"], c["wall"], c["kerb"], c["road"], c["lane"], c["lane"]
    ]
    assert [q[0] for q in alt] == [c["grass_alt"], c["kerb_alt"], c["wall_alt"], c["kerb_alt"],
                                   c["road_alt"]]  # fmt: skip
    assert plain[4][1:] == alt[4][1:] == (-1.0, 1.0)  # the road spans its full width


def test_far_strips_thinner_than_a_pixel_are_not_drawn_one_by_one(ctx, monkeypatch):
    # The Pi spent 7 ms a frame drawing about 700 road quads, most of them under a pixel tall.
    scene = DrivingScene(ctx)
    road = {scene.cfg.colours["road"], scene.cfg.colours["road_alt"]}
    quads = []
    real = pygame.draw.polygon

    def spy(surf, colour, pts):
        quads.append(colour)
        return real(surf, colour, pts)

    monkeypatch.setattr(pygame.draw, "polygon", spy)
    _surface, strips = _ground(scene)
    rows = len({int(s.y_far) for s in strips})
    drawn = sum(1 for c in quads if tuple(c) in road)
    assert drawn <= rows < len(strips)


def _quads_one_by_one(scene, surface, rows):
    """The ground as it was drawn before strips were merged: one quad per strip and colour."""
    for s, y1, y2 in reversed(rows):
        for colour, k0, k1 in scene._ground_plans[(s.index // STRIPE) % 2 == 1]:
            pygame.draw.polygon(surface, colour, [
                (s.x_near + k0 * s.w_near, y2), (s.x_near + k1 * s.w_near, y2),
                (s.x_far + k1 * s.w_far, y1), (s.x_far + k0 * s.w_far, y1),
            ])  # fmt: skip


@pytest.mark.parametrize("curve", [0.0, 3.0, -3.0])
def test_merged_ground_matches_strip_by_strip_quads_and_makes_far_fewer_calls(
    ctx, curve, monkeypatch
):
    scene = DrivingScene(ctx)
    scene.track = Bend(curve)
    scene.z = SEGMENT * 7.3
    rows = visible_rows(walk(scene.track, scene.z, 0.0))
    want = pygame.Surface((WIDTH, HEIGHT))
    _quads_one_by_one(scene, want, rows)
    calls = []
    real = pygame.draw.polygon
    monkeypatch.setattr(pygame.draw, "polygon", lambda *a: calls.append(1) or real(*a))
    got = pygame.Surface((WIDTH, HEIGHT))
    scene._draw_ground(got, rows)
    ground = range(rows[-1][1] + 1, HEIGHT)
    differ = sum(
        1 for y in ground for x in range(0, WIDTH, 2) if got.get_at((x, y)) != want.get_at((x, y))
    )
    assert differ < 0.01 * len(ground) * WIDTH / 2  # only the odd edge pixel moves
    quads = sum(len(scene._ground_plans[(s.index // STRIPE) % 2 == 1]) for s, _, _ in rows)
    assert len(calls) < quads / 2


@pytest.mark.parametrize("map_name", ["seaside", "snow"])
@pytest.mark.parametrize("curve", [0.0, 3.0, -3.0])
def test_only_the_backdrop_the_ground_leaves_showing_is_drawn(ctx, map_name, curve):
    scene = DrivingScene(ctx, map_name)
    scene.track = Bend(curve)
    scene.z = SEGMENT * 7.3
    scene.backdrop_x = 37.0
    rows = visible_rows(walk(scene.track, scene.z, 0.0))
    whole = pygame.Surface((WIDTH, HEIGHT))
    left = (WIDTH - scene._backdrop.get_width()) // 2 + round(scene.backdrop_x)
    whole.blit(scene._backdrop, (left, scene._backdrop_top))
    scene._draw_ground(whole, rows)
    part = pygame.Surface((WIDTH, HEIGHT))
    part.fill((255, 0, 255))
    scene._draw_backdrop(part, rows)
    scene._draw_ground(part, rows)
    assert pixels(part) == pixels(whole)


def test_flyers_turn_in_steps_from_a_bounded_cache(scene):
    name = scene.cfg.obstacles[0].image
    first = scene._turned(name, 150.0, 0.0)
    assert scene._turned(name, 150.0, FLYER_TURN_STEP * 0.4) is first
    assert scene._turned(name, 151.0, 360.0) is first  # a whole turn, a near height
    for angle in range(0, 3600, 7):
        for height in (100.0, 150.0, 200.0):
            scene._turned(name, height, float(angle))
    assert len(scene._turn_cache) <= FLYER_TURN_CACHE
