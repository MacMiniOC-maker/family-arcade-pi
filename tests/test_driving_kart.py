"""Driving's kart pieces: stars and their tune, the star meter, the Super Star, boost strips,
rival cars, surprise boxes, the hop and the finish arch."""

import math
import random

import pygame
import pytest

from arcade.app import App
from arcade.games import GAMES
from arcade.games.driving import DrivingScene
from arcade.games.driving.kart import (
    HIGH_LIFT,
    METER_FULL,
    METER_STARS,
    MIXES,
    RIVALS,
    STAR_EVERY,
    STAR_NOTES,
    STARS_PER_SLOT,
    Boost,
    Box,
    Rival,
    Star,
    formation,
)
from arcade.games.driving.scene import (
    ARCH_EVERY,
    HOP_CLEAR,
    HOP_MAX,
    NOTE_PAUSE,
    RIVAL_CAP,
    SPEED,
    STAR_AHEAD,
    STAR_CAP,
    SUPER_SECONDS,
    TREAT_SECONDS,
    TURBO_SECONDS,
    Obstacle,
)
from arcade.games.driving.track import DRAW_SEGMENTS, LANES, PLAYER_Z, SEGMENT, Track
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH
from arcade.winddown import Phase


class SpySound:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


def calm(s):
    """Nothing new comes down the road unless a test asks for it."""
    s.next_obstacle_seg = s.next_star_seg = s.next_boost_seg = s.next_box_seg = 10**9
    s.rival_clock = math.inf
    s.arch_clock = -math.inf
    return s


@pytest.fixture(params=["seaside", "snow"])
def scene(ctx, request):
    ctx.sound = SpySound()
    ctx.rumbles = []
    ctx.rumble = lambda strength, seconds: ctx.rumbles.append((strength, seconds))
    return calm(DrivingScene(ctx, request.param))


def advance(scene, seconds, step=0.01):
    for _ in range(round(seconds / step)):
        scene.update(step)


def ahead(scene, segments):
    """A z this many segments in front of the car's row."""
    return scene.z + PLAYER_Z + segments * SEGMENT


def notes(scene):
    return [n for n in scene.ctx.sound.played if n in STAR_NOTES]


def frame(scene):
    surface = pygame.Surface((WIDTH, HEIGHT))
    scene.draw(surface)
    return surface


# stars and the tune


def test_a_row_of_five_stars_plays_a_climbing_tune_that_starts_again_after_a_pause(scene):
    for k in range(5):
        scene.stars.append(Star(scene.x, ahead(scene, 2 + k * STAR_EVERY)))
    advance(scene, 1.5)
    assert not scene.stars
    assert notes(scene) == ["pop", "chime", "sparkle", "twinkle", "twinkle"]
    assert scene.star_count == 5
    assert len(scene.sparkles) > 0
    scene.ctx.sound.played.clear()
    advance(scene, NOTE_PAUSE)
    scene.stars.append(Star(scene.x, ahead(scene, 2)))
    advance(scene, 0.5)
    assert notes(scene) == ["pop"]  # the pause started the tune again from the bottom


def test_a_star_in_another_lane_is_passed_by_without_a_sound(scene):
    scene.stars.append(Star(LANES[2], ahead(scene, 2)))
    advance(scene, 0.5)
    assert not scene.stars and not notes(scene) and scene.star_count == 0


def test_a_collected_star_flies_up_to_its_meter_star_which_pops(scene):
    scene.stars.append(Star(scene.x, ahead(scene, 1)))
    frame(scene)  # where the star was drawn is where it flies from
    advance(scene, 0.3)
    assert scene.star_count == 1 and scene.meter_pop[0] > 0
    assert scene.flights and not scene.flights[0].collects
    target = scene.flights[0].y1
    assert target < 120  # up to the meter along the top
    advance(scene, 0.5)
    assert not scene.flights


def test_a_high_star_needs_a_hop(scene):
    scene.stars.append(Star(scene.x, ahead(scene, 2), lift=HIGH_LIFT))
    advance(scene, 0.5)
    assert scene.star_count == 0  # driving underneath does not reach it
    scene.stars.append(Star(scene.x, ahead(scene, 6), lift=HIGH_LIFT))
    advance(scene, 0.25)
    scene.handle(Action(Kind.PRESS))
    advance(scene, 0.5)
    assert scene.star_count == 1


def test_star_patterns_stay_on_the_road_and_hops_bring_their_own_obstacle():
    rng = random.Random(3)
    kinds = set()
    for _ in range(300):
        stars, hop = formation(rng)
        assert 4 <= len(stars) <= 7
        assert all(-LANES[2] - 1e-9 <= x <= LANES[2] + 1e-9 for x, _k, _lift in stars)
        steps = [k for _x, k, _lift in stars]
        assert steps == sorted(steps) and steps[0] == 0
        lifts = {lift for _x, _k, lift in stars}
        kinds.add((hop, max(lifts) > 0, len({x for x, _k, _l in stars}) > 1))
        if hop:
            assert max(lifts) == HIGH_LIFT and stars[0][2] == 0
    # plain rows, rows across lanes, high rows and hops over an obstacle all turn up
    assert {(False, False, False), (False, False, True), (False, True, False)} <= kinds
    assert any(hop for hop, _high, _across in kinds)


def test_there_is_nearly_always_a_line_of_stars_ahead(ctx):
    scene = DrivingScene(ctx)
    seen = []
    for i in range(60 * 60):
        scene.update(1 / 60)
        if i % 30 == 0 and i > 60:
            plane = scene.z + PLAYER_Z
            near = [s for s in scene.stars if s.z - plane < DRAW_SEGMENTS * SEGMENT * 0.7]
            seen.append(len(near) >= 3)
        assert len(scene.stars) <= STAR_CAP
    assert sum(seen) >= 0.9 * len(seen)


def test_a_hop_pattern_puts_an_obstacle_under_its_highest_star(ctx):
    ctx.rng = random.Random(0)
    for seed in range(200):
        rng = random.Random(seed)
        if formation(rng)[1]:
            break
    scene = calm(DrivingScene(ctx))
    scene.ctx.rng = random.Random(seed)
    scene.next_star_seg = 0
    scene.update(1 / 60)
    high = max(scene.stars, key=lambda s: s.lift)
    assert any(ob.x == high.x and ob.z == high.z for ob in scene.obstacles)


# the meter and the Super Star


def test_the_meter_fills_star_by_star_and_draws_along_the_top(scene):
    empty = frame(scene).subsurface((0, 0, WIDTH, 110)).copy()
    assert scene.meter_fills() == [0.0] * METER_STARS
    scene.star_count = STARS_PER_SLOT + 2
    assert scene.meter_fills()[:3] == [1.0, pytest.approx(2 / STARS_PER_SLOT), 0.0]
    filled = frame(scene).subsurface((0, 0, WIDTH, 110))
    assert pygame.image.tobytes(empty, "RGB") != pygame.image.tobytes(filled, "RGB")


def test_a_full_meter_makes_a_super_star_for_a_while_then_empties_with_a_whoosh(scene):
    scene.star_count = METER_FULL - 1
    scene.stars.append(Star(scene.x, ahead(scene, 1)))
    advance(scene, 0.2)
    assert scene.super_t > 0 and "cheer" in scene.ctx.sound.played
    assert scene.meter_fills() == [1.0] * METER_STARS
    advance(scene, 2.0)
    assert scene.speed > SPEED * 1.2  # clearly faster
    assert len(scene.ctx.rumbles) >= 2 and all(s <= 0.4 for s, _t in scene.ctx.rumbles)
    assert any(c >= 4 for *_rest, c, _size in scene.sparkles)  # the rainbow trail
    frame(scene)
    advance(scene, SUPER_SECONDS - 2.0)
    assert scene.super_t == 0 and "whoosh" in scene.ctx.sound.played
    assert scene.star_count == 0 and scene.meter_drain > 0
    advance(scene, 3.0)
    assert scene.speed == pytest.approx(SPEED, rel=0.01)


def test_a_super_star_pulls_in_stars_from_the_next_lane(scene):
    scene.super_t = SUPER_SECONDS
    scene.stars.append(Star(LANES[2], ahead(scene, 8)))
    advance(scene, 1.0)
    assert not scene.stars
    assert notes(scene)


def test_a_super_star_flings_what_it_touches_in_confetti_with_a_cheer(scene):
    scene.super_t = SUPER_SECONDS
    scene.obstacles.append(Obstacle(scene.x, ahead(scene, 1), scene.cfg.obstacles[0], 0.0))
    advance(scene, 0.2)
    assert "cheer" in scene.ctx.sound.played and "boing" not in scene.ctx.sound.played
    assert scene.flying and len(scene.particles) > 10


# boost strips


def test_a_boost_strip_gives_a_short_turbo(scene):
    scene.boosts.append(Boost(LANES[1], ahead(scene, 1)))
    advance(scene, 0.2)
    assert scene.turbo > 0 and "whoosh" in scene.ctx.sound.played and scene.ctx.rumbles
    advance(scene, 0.6)
    assert scene.speed > SPEED * 1.3
    _sx, sy = scene.car_shape()
    assert sy > 1.02  # the car stretches
    before = frame(scene)
    scene.turbo = 0.0
    advance(scene, TURBO_SECONDS + 2.0)
    assert scene.speed == pytest.approx(SPEED, rel=0.01) and not scene.boosts
    after = frame(scene)
    assert pygame.image.tobytes(before, "RGB") != pygame.image.tobytes(after, "RGB")


def test_a_boost_strip_in_another_lane_does_nothing(scene):
    scene.boosts.append(Boost(LANES[0], ahead(scene, 1)))
    advance(scene, 0.5)
    assert scene.turbo == 0 and not scene.boosts and scene.speed == SPEED


def test_boost_strips_are_painted_on_the_road(scene):
    plain = frame(scene)
    scene.boosts.append(Boost(LANES[1], ahead(scene, 4)))
    painted = frame(scene)
    area = pygame.Rect(440, 420, 400, 200)
    assert pygame.image.tobytes(plain.subsurface(area), "RGB") != pygame.image.tobytes(
        painted.subsurface(area), "RGB"
    )


# rivals


def rival(scene, lane, segments):
    r = Rival(RIVALS[0], lane, ahead(scene, segments), SPEED * 0.5, lane, 0.0, age=1.0,
              change=99.0)  # fmt: skip
    scene.rivals.append(r)
    return r


def test_overtaking_a_rival_earns_a_cheer_and_a_toot_back(scene):
    rival(scene, LANES[2], 6)
    advance(scene, 3.0)
    assert not scene.rivals
    played = scene.ctx.sound.played
    assert "honk" in played and ("cheer" in played or "giggle" in played)
    assert "boing" not in played


def test_bumping_a_rival_is_funny_and_never_a_setback(scene):
    r = rival(scene, scene.x, 3)
    z = scene.z
    advance(scene, 0.5)
    assert "boing" in scene.ctx.sound.played and scene.ctx.rumbles
    assert r in scene.rivals and r.wobble > 0 and r.kick > 0
    assert abs(r.target - scene.x) > 0.4  # it scoots aside
    assert scene.z == pytest.approx(z + SPEED * 0.5)  # the car never slows
    frame(scene)
    advance(scene, 8.0)
    assert not scene.rivals and "honk" in scene.ctx.sound.played  # then overtaken after all


def test_hopping_over_a_rival_does_not_bump_it(scene):
    rival(scene, scene.x, 4)
    scene.hop_y = HOP_MAX
    scene.hop_v = 0.0
    advance(scene, 0.1)
    assert "boing" not in scene.ctx.sound.played


def test_rivals_appear_ahead_drift_and_change_lanes_and_never_pass_three(ctx):
    scene = calm(DrivingScene(ctx))
    scene.rival_clock = 0.0
    lanes = set()
    for _ in range(60 * 40):
        scene.update(1 / 60)
        scene.rival_clock = min(scene.rival_clock, 0.2)
        assert len(scene.rivals) <= RIVAL_CAP
        assert all(r.z > scene.z + PLAYER_Z for r in scene.rivals)
        assert all(r.speed < SPEED for r in scene.rivals)
        lanes |= {r.target for r in scene.rivals}
    assert len(scene.rivals) == RIVAL_CAP and len(lanes) == 3


def test_a_rival_moves_out_of_the_way_of_an_obstacle(scene):
    r = rival(scene, LANES[0], 30)
    scene.obstacles.append(Obstacle(LANES[0], r.z + 3 * SEGMENT, scene.cfg.obstacles[0], 0.0))
    scene.update(0.01)
    assert r.target != LANES[0]


# surprise boxes


def test_a_surprise_box_pops_and_gives_a_treat(scene):
    scene.boxes.append(Box(scene.x, ahead(scene, 1), 0.0))
    frame(scene)
    advance(scene, 0.2)
    assert not scene.boxes and "pop" in scene.ctx.sound.played
    assert scene.treat in TREAT_SECONDS and len(scene.particles) > 10


def test_a_box_in_another_lane_stays_shut(scene):
    scene.boxes.append(Box(LANES[0], ahead(scene, 1), 0.0))
    advance(scene, 0.3)
    assert scene.treat is None and "pop" not in scene.ctx.sound.played


def test_a_box_never_gives_the_same_treat_twice_running(scene):
    for _ in range(30):
        last = scene.treat
        scene.boxes.append(Box(scene.x, ahead(scene, 1), 0.0))
        advance(scene, 0.2)
        assert scene.treat != last


def test_the_turbo_treat(scene):
    scene.give("turbo")
    assert scene.turbo == TREAT_SECONDS["turbo"] and "launch" in scene.ctx.sound.played
    advance(scene, 1.0)
    assert scene.speed > SPEED * 1.3


def test_the_giant_treat_grows_the_car_and_squashes_obstacles_flat(scene):
    scene.give("giant")
    assert "inflate" in scene.ctx.sound.played
    advance(scene, 0.6)
    sx, sy = scene.car_shape()
    assert sx > 1.2 and sy > 1.2
    scene.obstacles.append(Obstacle(scene.x, ahead(scene, 1), scene.cfg.obstacles[0], 0.0))
    advance(scene, 0.2)
    assert "splat" in scene.ctx.sound.played and "boing" not in scene.ctx.sound.played
    assert scene.flying[0].flat > 0
    frame(scene)
    advance(scene, 0.5)
    assert "boing" in scene.ctx.sound.played and scene.flying[0].flat <= 0  # springs back up
    advance(scene, TREAT_SECONDS["giant"])
    assert scene.car_shape() == pytest.approx((1.0, 1.0), abs=0.05)


def test_the_magnet_treat_pulls_every_star_on_screen_to_the_car(scene):
    for k, lane in enumerate(LANES * 3):
        scene.stars.append(Star(lane, ahead(scene, 4 + 4 * k)))
    frame(scene)  # every star is on screen
    scene.give("magnet")
    assert "swish" in scene.ctx.sound.played
    scene.update(0.01)
    assert not scene.stars and len(scene.flights) == 9
    frame(scene)
    advance(scene, 1.0)
    assert scene.star_count == 9 and notes(scene)


def test_the_confetti_storm_turns_every_obstacle_on_screen_into_stars(scene):
    for lane in LANES:
        scene.obstacles.append(Obstacle(lane, ahead(scene, 10), scene.cfg.obstacles[0], 0.0))
    scene.obstacles.append(Obstacle(0.0, ahead(scene, 500), scene.cfg.obstacles[0], 0.0))
    frame(scene)
    scene.give("storm")
    assert "boom" in scene.ctx.sound.played and len(scene.particles) > 0
    scene.update(0.01)
    assert len(scene.obstacles) == 1  # the one beyond sight stays
    assert len(scene.stars) == 9 and "twinkle" in scene.ctx.sound.played
    advance(scene, 1.0)
    assert any(p.kind == "confetti" for p in scene.particles)


# the hop


def test_a_hop_rises_stretches_lands_and_squashes(scene):
    scene.handle(Action(Kind.PRESS))
    heights = []
    shapes = []
    for _ in range(100):
        scene.update(0.01)
        heights.append(scene.hop_y)
        shapes.append(scene.car_shape())
    peak = max(heights)
    assert HOP_CLEAR * 2 < peak <= HOP_MAX
    assert heights[-1] == 0.0  # down again within a second
    assert any(sy > 1.05 for _sx, sy in shapes[:20])  # stretched on the way up
    landed = heights.index(0.0)
    assert any(sx > 1.05 for sx, _sy in shapes[landed:])  # squashed as it lands


def test_the_shadow_shrinks_as_the_car_rises(scene):
    (low, _), _parts = scene._shadow_pieces(1.0)
    scene.hop_y = 160.0
    (high, _), _parts = scene._shadow_pieces(1.0 / (1.0 + scene.hop_y / 160.0))
    assert high < low


def test_mashing_in_the_air_never_goes_higher_than_the_cap(scene):
    for _ in range(200):
        scene.handle(Action(Kind.PRESS))
        scene.update(0.02)
        assert scene.hop_y <= HOP_MAX


def test_a_shake_hops_too(scene):
    scene.handle(Action(Kind.SHAKE, strength=0.8))
    assert scene.hop_v > 0 and scene.ctx.sound.played == [scene.cfg.horn]


def test_hopping_over_an_obstacle_earns_the_clean_pass_cheer(scene):
    scene.obstacles.append(Obstacle(scene.x, ahead(scene, 3), scene.cfg.obstacles[0], 0.0))
    scene.handle(Action(Kind.PRESS))
    advance(scene, 0.35)
    assert not scene.obstacles
    assert "cheer" in scene.ctx.sound.played and "boing" not in scene.ctx.sound.played
    assert not scene.flying


# the finish arch


def test_the_finish_arch_comes_every_forty_seconds_and_changes_the_road_after_it(scene):
    scene.arch_clock = ARCH_EVERY - 0.005
    scene.update(0.01)
    assert scene.arch_z is not None and scene._arch_warm
    assert scene.arch_z > scene.z + PLAYER_Z + DRAW_SEGMENTS * SEGMENT * 0.9  # far ahead
    frame(scene)
    while scene.arch_z is not None:
        scene.update(0.01)
    assert scene.time < 10.0 and not scene._arch_warm
    assert "cheer" in scene.ctx.sound.played and scene.ctx.rumbles
    assert scene.meter_spin > 0 and any(p.kind == "confetti" for p in scene.particles)
    assert scene.mix.name != "plain" and scene.track.curviness == scene.mix.curviness
    first = scene.mix
    scene.arch_clock = ARCH_EVERY
    advance(scene, 10.0)
    assert scene.mix is not first  # each stretch feels new


def test_the_meter_stars_spin_as_the_car_drives_under_the_arch(scene):
    scene.arch_z = ahead(scene, 1)
    advance(scene, 0.1)
    assert scene.meter_spin > 0 and any(p.kind == "confetti" for p in scene.particles)
    still = frame(scene).subsurface((0, 0, WIDTH, 110)).copy()
    advance(scene, 0.2)
    spun = frame(scene).subsurface((0, 0, WIDTH, 110))
    assert pygame.image.tobytes(still, "RGB") != pygame.image.tobytes(spun, "RGB")


def test_the_arch_is_scaled_on_a_ladder_of_sizes_made_ahead_of_time(scene):
    # one size at a time, never two in a frame, and all of them long before the first arch
    rungs = len(scene._arch_warm)
    assert rungs > 20 and not scene._arch_cache
    steps = 0
    while scene._arch_warm:
        before = len(scene._arch_cache)
        scene.update(1 / 60)
        steps += 1
        assert len(scene._arch_cache) - before <= 1
    assert steps / 60 < ARCH_EVERY * 0.75 and len(scene._arch_cache) == rungs
    scene.arch_clock = ARCH_EVERY
    made = len(scene._arch_cache)
    for _ in range(400):
        scene.update(1 / 60)
        frame(scene) if scene.arch_z is not None else None
    assert len(scene._arch_cache) <= made + 1


def test_every_mix_is_a_real_change(ctx):
    plain = MIXES["plain"]
    for mix in MIXES.values():
        if mix is plain:
            continue
        assert (
            mix.curviness > plain.curviness
            or mix.star_gap[1] < plain.star_gap[1]
            or mix.rival_every[1] < plain.rival_every[1]
        )


def stars_in_a_minute(ctx, mix, seed):
    ctx.rng = random.Random(seed)
    s = DrivingScene(ctx, "seaside")
    s.arch_clock = -math.inf
    s.mix = MIXES[mix]
    seen = {}  # holding every star keeps its id from being reused
    for _ in range(60 * 30):
        s.update(1 / 30)
        seen.update((id(star), star) for star in s.stars)
        assert len(s.stars) <= STAR_CAP
    return len(seen)


def test_the_starry_road_really_brings_more_stars(ctx):
    # the cap must leave room for a starry stretch to show more stars than the plain road
    plain = sum(stars_in_a_minute(ctx, "plain", seed) for seed in range(3))
    starry = sum(stars_in_a_minute(ctx, "starry", seed) for seed in range(3))
    assert starry > 1.3 * plain


def test_stars_grow_in_where_they_are_laid_rather_than_popping_in(scene):
    scene.next_star_seg = int(scene.z // SEGMENT) + STAR_AHEAD
    scene.update(0.01)
    assert scene.stars
    frame(scene)
    first = min(scene.stars, key=lambda s: s.z)
    assert first.screen is None  # laid, but not big enough to see yet
    scene.stars = [Star(0.0, ahead(scene, 20)), Star(0.0, ahead(scene, 40))]
    frame(scene)
    near, edge = scene.stars
    # smaller than distance alone would make it
    assert near.screen and edge.screen and edge.screen[2] < near.screen[2] * 20 / 40


def test_a_curvier_track_bends_harder_with_shorter_straights():
    def sections(curviness):
        track = Track(random.Random(5))
        track.curviness = curviness
        curves = track.curves(0, 2000)
        straights = sum(1 for c in curves if c == 0.0)
        return max(abs(c) for c in curves), straights

    plain_peak, plain_straight = sections(1.0)
    curvy_peak, curvy_straight = sections(1.6)
    assert curvy_peak > plain_peak * 1.3 and curvy_straight < plain_straight


# settling for the goodnight wave


def test_settle_stops_steering_and_gliding_even_mid_turbo_and_super_star(scene):
    scene.handle(Action(Kind.STEER, x=1.0))
    scene.handle(Action(Kind.MOVE, dx=1))
    scene.give("turbo")
    scene.super_t = SUPER_SECONDS
    scene.update(0.05)
    scene.settle()
    held = scene.x
    advance(scene, 2.0)
    assert scene.x == held


def test_during_the_goodnight_wave_the_new_things_never_steer_the_car(ctx):
    app = App(ctx, GAMES, 0.05, start="driving")
    while app.winddown.phase is not Phase.WAVING:
        app.step([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0)], 1 / 30)
    held = app.scene.x
    for _ in range(60):
        app.step([], 1 / 30)
    assert app.scene.x == held
