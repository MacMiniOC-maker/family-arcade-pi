"""Game picker: a grid of big tiles with a bouncing highlight."""

from __future__ import annotations

import math
from typing import NamedTuple

import pygame

from arcade.games import GameInfo
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH, Context, Scene


class Layout(NamedTuple):
    """How the grid is laid out for a range of game counts."""

    max_games: int  # the largest game count this row serves
    per_row: int
    tile: int  # square tile size in px
    gap_x: int
    gap_y: int
    label_gap: int  # tile bottom to label top: clear of the selection ring at its widest
    label_h: int
    label_pad: int
    font_size: int  # "Feed the Monster" must stay narrower than one tile plus its gap


# Biggest tiles that fit on the 1280x720 canvas, ring and wiggle included. Fewer games get
# bigger tiles; the first row whose max_games covers the count wins.
LAYOUTS = (
    Layout(6, 3, 256, 64, 20, 26, 36, 16, 40),  # the art's own size, so no scaling
    Layout(10, 5, 208, 40, 24, 28, 32, 12, 30),
    Layout(12, 6, 172, 30, 24, 24, 28, 10, 26),
)
MAX_SCALED = 32  # scaled tile surfaces kept; a menu needs about one per game plus the chosen one
WIGGLE_SECONDS = 0.4
RING = (255, 220, 90)
CARD = (255, 255, 255)
CARD_EDGE = (50, 40, 70)
BACKDROP = (255, 214, 224)
FRIEND = (255, 190, 120)


class MenuScene(Scene):
    def __init__(self, ctx: Context, games: list[GameInfo], selected: int = 0) -> None:
        super().__init__(ctx)
        self.games = games
        self.selected = min(max(selected, 0), max(len(games) - 1, 0))
        self.wiggle = 0.0
        self.time = 0.0
        self._font: pygame.font.Font | None = None
        self._font_size = 0
        self._labels: dict[tuple[str, Layout], pygame.Surface] = {}
        self._scaled: dict[tuple[str, int], pygame.Surface] = {}
        self._still_image: pygame.Surface | None = None
        self._still_for = -1  # the choice _still_image was drawn for

    @property
    def layout(self) -> Layout:
        """The layout for this many games; past the largest, the largest (it may overflow)."""
        n = len(self.games)
        return next((lay for lay in LAYOUTS if n <= lay.max_games), LAYOUTS[-1])

    @property
    def per_row(self) -> int:
        return self.layout.per_row

    def tile_rect(self, index: int) -> pygame.Rect:
        """Unscaled tile position; rows are centred, each tile with a label below."""
        lay = self.layout
        n = len(self.games)
        rows = (n + lay.per_row - 1) // lay.per_row
        row, col = divmod(index, lay.per_row)
        in_row = min(lay.per_row, n - row * lay.per_row)
        row_w = in_row * lay.tile + (in_row - 1) * lay.gap_x
        cell_h = lay.tile + lay.label_gap + lay.label_h
        grid_h = rows * cell_h + (rows - 1) * lay.gap_y
        x = (WIDTH - row_w) // 2 + col * (lay.tile + lay.gap_x)
        y = (HEIGHT - grid_h) // 2 + row * (cell_h + lay.gap_y)
        return pygame.Rect(x, y, lay.tile, lay.tile)

    def label_rect(self, index: int) -> pygame.Rect:
        tile = self.tile_rect(index)
        top = tile.bottom + self.layout.label_gap
        return self._label(index).get_rect(midtop=(tile.centerx, top))

    def _label(self, index: int) -> pygame.Surface:
        key = (self.games[index].title, self.layout)
        if key not in self._labels:
            self._labels[key] = self._render_label(key[0])
        return self._labels[key]

    def _render_label(self, title: str) -> pygame.Surface:
        """The game's name on a white pill, for grown-ups choosing a game."""
        lay = self.layout
        if self._font is None or self._font_size != lay.font_size:
            self._font = pygame.font.Font(None, lay.font_size)
            self._font_size = lay.font_size
        text = self._font.render(title, True, CARD_EDGE)
        pill = pygame.Surface((text.get_width() + 2 * lay.label_pad, lay.label_h), pygame.SRCALPHA)
        rect = pill.get_rect()
        pygame.draw.rect(pill, CARD, rect, border_radius=lay.label_h // 2)
        pygame.draw.rect(pill, CARD_EDGE, rect, width=3, border_radius=lay.label_h // 2)
        pill.blit(text, text.get_rect(center=rect.center))
        return pill

    def handle(self, action: Action) -> None:
        if action.kind is Kind.MOVE:
            before = self.selected
            if action.dx:
                self._step_row(action.dx)
            if action.dy:
                self._step_column(action.dy)
            self.ctx.sound.play("chime")
            if self.selected == before:
                self.wiggle = WIGGLE_SECONDS
        elif action.kind is Kind.PRESS:
            if self.games:
                self.ctx.sound.play("launch")
                self.request = self.games[self.selected].name
            else:
                self.ctx.sound.play("chime")
                self.wiggle = WIGGLE_SECONDS

    def _step_row(self, dx: int) -> None:
        target = self.selected + (1 if dx > 0 else -1)
        per_row = self.per_row
        if 0 <= target < len(self.games) and target // per_row == self.selected // per_row:
            self.selected = target

    def _step_column(self, dy: int) -> None:
        per_row = self.per_row
        row = self.selected // per_row + (1 if dy > 0 else -1)
        candidates = [i for i in range(len(self.games)) if i // per_row == row]
        if candidates:
            cx = self.tile_rect(self.selected).centerx
            self.selected = min(candidates, key=lambda i: abs(self.tile_rect(i).centerx - cx))

    def update(self, dt: float) -> None:
        self.time += dt
        self.wiggle = max(0.0, self.wiggle - dt)

    def _wiggle_offset(self) -> int:
        return int(math.sin(self.time * 50) * 12 * self.wiggle / WIGGLE_SECONDS)

    def draw(self, surface: pygame.Surface) -> None:
        if not self.games:
            surface.blit(self.ctx.art.get("menu_background"), (0, 0))
            self._draw_friend(surface)
            return
        # Only the chosen tile moves. Everything else (backdrop, the other cards with their
        # rounded edges, the labels) is one picture redrawn when the choice changes, so a
        # frame is a plain full-screen copy plus one card (about 6.5 ms before, on the Pi).
        surface.blit(self._still(), (0, 0))
        chosen = self.games[self.selected]
        self._draw_tile(surface, self.selected, chosen, 1.08, self._wiggle_offset())

    def _still(self) -> pygame.Surface:
        """The menu without its chosen tile, drawn once per choice."""
        if self._still_for != self.selected or self._still_image is None:
            image = pygame.Surface((WIDTH, HEIGHT))
            if pygame.display.get_surface() is not None:
                image = image.convert()  # the screen's format, so copying it is fast
            image.blit(self.ctx.art.get("menu_background"), (0, 0))
            for i, game in enumerate(self.games):
                if i != self.selected:
                    self._draw_tile(image, i, game, 1.0, 0)
            for i in range(len(self.games)):
                image.blit(self._label(i), self.label_rect(i))
            self._still_image, self._still_for = image, self.selected
        return self._still_image

    def _draw_tile(self, surface, index: int, game: GameInfo, scale: float, dx: int) -> None:
        rect = self.tile_rect(index)
        grow = int(rect.width * (scale - 1))
        grown = rect.inflate(grow, grow)
        grown.x += dx
        if index == self.selected:
            bounce = (math.sin(self.time * 6) + 1) / 2
            ring = grown.inflate(int(16 + 14 * bounce), int(16 + 14 * bounce))
            pygame.draw.rect(surface, RING, ring, width=10, border_radius=48)
        pygame.draw.rect(surface, CARD, grown, border_radius=40)
        pygame.draw.rect(surface, CARD_EDGE, grown, width=4, border_radius=40)
        surface.blit(self._scaled_tile(game.tile, grown.width), grown)

    def _scaled_tile(self, name: str, size: int) -> pygame.Surface:
        """Tile art at size x size, scaled once and reused (scaling per frame is slow on the Pi)."""
        key = (name, size)
        if key not in self._scaled:
            if len(self._scaled) >= MAX_SCALED:
                self._scaled.clear()
            art = self.ctx.art.get(name)
            if art.get_size() != (size, size):
                art = pygame.transform.smoothscale(art, (size, size))
            self._scaled[key] = art
        return self._scaled[key]

    def _draw_friend(self, surface: pygame.Surface) -> None:
        pulse = 1.0 + 0.08 * math.sin(self.time * 3)
        r = int(110 * pulse)
        centre = (WIDTH // 2 + self._wiggle_offset(), HEIGHT // 2)
        pygame.draw.circle(surface, FRIEND, centre, r)
        pygame.draw.circle(surface, CARD_EDGE, centre, r, width=6)
