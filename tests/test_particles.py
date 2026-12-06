import pygame
import pytest

from arcade.particles import Particle, Particles
from arcade.scene import HEIGHT
from arcade.sprites import SpriteCache


def dot(x=100.0, y=100.0, vx=0.0, vy=0.0, life=1.0, **kw):
    return Particle(x, y, vx, vy, life, "dot", 0, 30, **kw)


def test_empty_at_first():
    p = Particles(10)
    assert len(p) == 0
    assert p == []
    assert not p


def test_the_cap_drops_the_oldest():
    p = Particles(3)
    items = [dot(x=float(i)) for i in range(5)]
    for item in items:
        p.add(item)
    assert len(p) == 3
    assert list(p) == items[2:]


def test_particles_move_fall_and_slow():
    p = Particles(10)
    flying = dot(vx=100.0, vy=0.0, gravity=200.0)
    slowed = dot(vx=100.0, drag=2.0)
    p.add(flying)
    p.add(slowed)
    p.update(0.1)
    assert flying.x == pytest.approx(110.0)
    assert flying.vy == pytest.approx(20.0)
    assert flying.y == pytest.approx(102.0)
    assert slowed.vx == pytest.approx(80.0)


def test_particles_end_with_their_life():
    p = Particles(10)
    p.add(dot(life=0.15))
    p.update(0.1)
    assert len(p) == 1
    p.update(0.1)
    assert p == []


def test_particles_falling_off_the_bottom_are_gone_but_rising_ones_stay():
    p = Particles(10)
    rising = dot(y=HEIGHT + 200, vy=-50.0)
    p.add(rising)
    p.add(dot(y=HEIGHT + 100, vy=50.0))
    p.update(0.01)
    assert list(p) == [rising]


def test_clear_empties():
    p = Particles(10)
    p.add(dot())
    p.clear()
    assert p == []


def test_draw_puts_each_particle_on_screen():
    p = Particles(10)
    p.add(dot(x=50.0, y=60.0))
    surface = pygame.Surface((200, 200))
    surface.fill((0, 0, 0))
    p.draw(surface, SpriteCache())
    assert surface.get_at((50, 60))[:3] != (0, 0, 0)
    assert surface.get_at((150, 150))[:3] == (0, 0, 0)


def test_draw_with_an_offset_moves_every_particle_by_it():
    cache = SpriteCache()
    p = Particles(10)
    p.add(Particle(60.0, 50.0, 0, 0, 1.0, "dot", 2, 30.0, age=0.2))
    p.add(Particle(120.4, 90.6, 0, 0, 1.0, "star", 5, 40.0))
    moved = pygame.Surface((220, 180))
    p.draw(moved, cache, (-7, 9))
    still = pygame.Surface((220, 180))
    p.draw(still, cache)
    shifted = pygame.Surface((220, 180))
    shifted.blit(still, (-7, 9))
    assert pygame.image.tobytes(moved, "RGB") == pygame.image.tobytes(shifted, "RGB")


def test_draw_centres_each_sprite_on_its_particle_like_get_rect():
    cache = SpriteCache()
    p = Particles(10)
    for i, size in enumerate((26.0, 33.0, 47.0)):
        p.add(Particle(40.5 + 60 * i, 70.7, 0, 0, 1.0, "dot", i, size, age=0.3))
    batched = pygame.Surface((200, 140))
    p.draw(batched, cache)
    one_by_one = pygame.Surface((200, 140))
    for q in p:
        img = cache.get(q.kind, q.colour, q.size * (1.0 - (q.age / q.life) ** 2))
        one_by_one.blit(img, img.get_rect(center=(int(q.x), int(q.y))))
    assert pygame.image.tobytes(batched, "RGB") == pygame.image.tobytes(one_by_one, "RGB")
