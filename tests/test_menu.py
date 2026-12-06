import pygame
import pytest

from arcade.games import GameInfo
from arcade.input import Action, Kind
from arcade.menu import MenuScene
from arcade.scene import HEIGHT, WIDTH, Scene

TITLES = [
    "Feed the Monster",
    "Fireworks",
    "Rocket Ride",
    "Driving",
    "Magic Mirror",
    "Balloon Party",
    "Snow Globe",
    "Magic Painter",
    "Silly Hats",
    "Fruit Splash",
    "Trim the Tree",
    "Santa's Sleigh",
]


def games(n, titles=None):
    titles = titles or [f"Game {i}" for i in range(n)]
    return [GameInfo(f"g{i}", "tile_monster", Scene, titles[i]) for i in range(n)]


def move(dx=0, dy=0):
    return Action(Kind.MOVE, dx=dx, dy=dy)


def spy(ctx):
    played = []
    ctx.sound.play = played.append
    return played


SCREEN = pygame.Rect(0, 0, WIDTH, HEIGHT)
RING_MARGIN = 60  # the chosen tile grows 8%, the ring bounces out 30 px more, and it wiggles 12


@pytest.mark.parametrize("n", range(1, 13))
def test_tiles_and_ring_fully_on_screen(ctx, n):
    menu = MenuScene(ctx, games(n, TITLES))
    rects = [menu.tile_rect(i) for i in range(n)]
    for r in rects:
        assert SCREEN.contains(r.inflate(RING_MARGIN, RING_MARGIN))
    for i, a in enumerate(rects):
        for b in rects[i + 1 :]:
            assert not a.colliderect(b)


@pytest.mark.parametrize("n", range(1, 13))
def test_every_tile_has_its_title_below_it_on_screen(ctx, n):
    menu = MenuScene(ctx, games(n, TITLES))
    tiles = [menu.tile_rect(i) for i in range(n)]
    labels = [menu.label_rect(i) for i in range(n)]
    for i, (tile, label) in enumerate(zip(tiles, labels, strict=True)):
        assert SCREEN.contains(label)
        assert label.top > tile.bottom + 20  # clear of the selection ring
        assert label.centerx == tile.centerx
        for j, other in enumerate(tiles):
            assert not label.colliderect(other.inflate(30, 30)), (i, j)
        for other in labels[i + 1 :]:
            assert not label.colliderect(other)


@pytest.mark.parametrize("n", range(1, 13))
def test_tiles_are_as_big_as_the_count_allows(ctx, n):
    size = MenuScene(ctx, games(n, TITLES)).tile_rect(0).width
    if n <= 6:
        assert size == 256  # the art's own size
    elif n <= 10:
        assert size == 208
    else:
        assert 150 <= size < 208


def test_more_than_twelve_games_does_not_crash(ctx, screen):
    menu = MenuScene(ctx, games(14), selected=13)
    menu.draw(screen)
    menu.handle(move(dy=-1))
    assert menu.selected < 13


@pytest.mark.parametrize("n", range(1, 13))
def test_last_row_is_centred(ctx, n):
    menu = MenuScene(ctx, games(n, TITLES))
    per_row = menu.per_row
    last = [i for i in range(n) if i // per_row == (n - 1) // per_row]
    left = menu.tile_rect(last[0]).left
    right = WIDTH - menu.tile_rect(last[-1]).right
    assert abs(left - right) <= 1


def test_drawing_many_frames_scales_a_bounded_number_of_surfaces(ctx, screen, monkeypatch):
    scaled = []
    real = pygame.transform.smoothscale
    monkeypatch.setattr(pygame.transform, "smoothscale", lambda *a: scaled.append(a[1]) or real(*a))
    menu = MenuScene(ctx, games(9, TITLES))
    for _ in range(120):
        menu.update(1 / 60)
        menu.draw(screen)
    assert 0 < len(scaled) <= 10  # nine tiles plus the chosen one at its larger size


def test_down_and_up_between_a_full_row_and_a_shorter_centred_row(ctx):
    menu = MenuScene(ctx, games(9, TITLES), selected=4)
    menu.handle(move(dy=1))
    assert menu.selected == 8  # right edge of the full row lands on the right end of the short one
    menu.handle(move(dy=-1))
    assert menu.selected in (3, 4)  # back to a neighbour of where it started, never off the grid
    menu.selected = 0
    menu.handle(move(dy=1))
    assert menu.selected == 5
    menu.handle(move(dy=1))
    assert menu.selected == 5 and menu.wiggle > 0  # no third row: stay and wiggle


def test_labels_are_drawn_and_rendered_once(ctx, monkeypatch):
    menu = MenuScene(ctx, games(5))
    rendered = []
    real = menu._render_label
    monkeypatch.setattr(menu, "_render_label", lambda t: rendered.append(t) or real(t))
    surface = pygame.Surface((WIDTH, HEIGHT))
    menu.draw(surface)
    menu.draw(surface)
    assert sorted(rendered) == [f"Game {i}" for i in range(5)]
    blank = pygame.Surface((WIDTH, HEIGHT))
    blank.blit(ctx.art.get("menu_background"), (0, 0))
    label = menu.label_rect(2)
    changed = sum(
        surface.get_at((x, label.centery)) != blank.get_at((x, label.centery))
        for x in range(label.left, label.right)
    )
    assert changed > label.width // 2


def test_real_games_have_titles():
    from arcade.games import GAMES

    assert all(g.title and g.title.strip() == g.title for g in GAMES)
    assert len({g.title for g in GAMES}) == len(GAMES)


def test_right_selects_next(ctx):
    menu = MenuScene(ctx, games(5))
    menu.handle(move(dx=1))
    assert menu.selected == 1


def test_left_at_edge_stays_and_wiggles(ctx):
    played = spy(ctx)
    menu = MenuScene(ctx, games(5))
    menu.handle(move(dx=-1))
    assert menu.selected == 0
    assert menu.wiggle > 0
    assert played == ["chime"]


def test_move_plays_chime(ctx):
    played = spy(ctx)
    menu = MenuScene(ctx, games(5))
    menu.handle(move(dx=1))
    assert played == ["chime"]
    assert menu.wiggle == 0


def test_down_from_zero_with_seven(ctx):
    menu = MenuScene(ctx, games(7))
    menu.handle(move(dy=1))
    assert menu.selected == 5


def test_down_from_four_goes_to_nearest(ctx):
    menu = MenuScene(ctx, games(7), selected=4)
    menu.handle(move(dy=1))
    assert menu.selected == 6


def test_up_returns_to_first_row(ctx):
    menu = MenuScene(ctx, games(7), selected=6)
    menu.handle(move(dy=-1))
    assert menu.selected in (2, 3)


def test_no_wrap_right_at_row_end(ctx):
    menu = MenuScene(ctx, games(7), selected=4)
    menu.handle(move(dx=1))
    assert menu.selected == 4
    assert menu.wiggle > 0


def test_wiggle_lasts_about_point_four(ctx):
    menu = MenuScene(ctx, games(2))
    menu.handle(move(dx=-1))
    for _ in range(3):
        menu.update(0.1)
    assert menu.wiggle > 0
    menu.update(0.15)
    assert menu.wiggle == 0


def test_press_requests_game(ctx):
    played = spy(ctx)
    menu = MenuScene(ctx, games(3), selected=1)
    menu.handle(Action(Kind.PRESS))
    assert menu.request == "g1"
    assert played == ["launch"]


def test_steer_ignored(ctx):
    menu = MenuScene(ctx, games(3))
    menu.handle(Action(Kind.STEER, x=1.0))
    assert menu.selected == 0 and menu.wiggle == 0 and menu.request is None


def test_zero_games(ctx, screen):
    menu = MenuScene(ctx, [])
    menu.handle(Action(Kind.PRESS))
    menu.handle(move(dx=1))
    assert menu.request is None
    assert menu.wiggle > 0
    menu.update(0.1)
    menu.draw(screen)


def drawn_every_part(menu):
    """The menu drawn the slow way: backdrop, every card and label, the chosen tile on top."""
    out = pygame.Surface((WIDTH, HEIGHT))
    out.blit(menu.ctx.art.get("menu_background"), (0, 0))
    for i, game in enumerate(menu.games):
        if i != menu.selected:
            menu._draw_tile(out, i, game, 1.0, 0)
    chosen = menu.games[menu.selected]
    menu._draw_tile(out, menu.selected, chosen, 1.08, menu._wiggle_offset())
    for i in range(len(menu.games)):
        out.blit(menu._label(i), menu.label_rect(i))
    return out


@pytest.mark.parametrize("n", (3, 8, 12))
def test_the_quick_draw_looks_exactly_like_drawing_every_part(ctx, screen, n):
    menu = MenuScene(ctx, games(n, TITLES), selected=1)
    for moves in ((), (move(dx=1),), (move(dy=1), move(dx=-1))):
        for action in moves:
            menu.handle(action)
        menu.update(0.13)  # mid-bounce and mid-wiggle
        menu.draw(screen)
        expected = drawn_every_part(menu)
        assert pygame.image.tobytes(screen, "RGB") == pygame.image.tobytes(expected, "RGB")


def test_a_frame_draws_only_the_chosen_card(ctx, screen, monkeypatch):
    menu = MenuScene(ctx, games(8, TITLES))
    menu.draw(screen)
    rects = []
    real = pygame.draw.rect
    monkeypatch.setattr(pygame.draw, "rect", lambda *a, **k: rects.append(a) or real(*a, **k))
    for _ in range(10):
        menu.update(1 / 60)
        menu.draw(screen)
    assert len(rects) == 10 * 3  # the ring, the card and its edge
    menu.handle(move(dx=1))
    rects.clear()
    menu.draw(screen)
    assert len(rects) > 3  # a new choice redraws the still picture once


def test_draw_with_games(ctx, screen):
    menu = MenuScene(ctx, games(9), selected=7)
    menu.update(0.3)
    menu.draw(screen)
