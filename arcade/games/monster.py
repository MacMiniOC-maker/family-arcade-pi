"""Feed the Monster: any input tosses food into a hungry monster who chomps, grows and burps."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from arcade.art import MANIFEST
from arcade.input import Action, Kind
from arcade.scene import HEIGHT, WIDTH, Context, Scene

FOODS = ("food_apple", "food_banana", "food_cookie", "food_carrot")
FLIGHT_SECONDS = 0.6
MOUTH_OPEN_SECONDS = 0.25
FLIGHT_CAP = 10
ARC_HEIGHT = 260.0

GROW = 0.06
MAX_SCALE = 1.6
RELAX_PER_SECOND = 0.15

BURP_EVERY = 5
CONFETTI_PER_BURP = 40
CONFETTI_CAP = 400
CONFETTI_LIFE = 1.5
CONFETTI_COLOURS = (
    (255, 90, 110),
    (255, 205, 70),
    (90, 200, 120),
    (90, 170, 255),
    (200, 120, 255),
    (255, 150, 60),
)

WIGGLE_SECONDS = 0.4

SIZE_STEP = 8  # the monster's drawn width is rounded to this many pixels
# Every size from 1x to MAX_SCALE, open and closed, so a warmed-up game never scales.
MONSTER_CACHE_MAX = 2 * (round(MANIFEST["monster_closed"][0] * (MAX_SCALE - 1) / SIZE_STEP) + 1)
FOOD_STEPS = 36  # pictures per flight: one per frame at 60 fps, so the spin looks the same
FOOD_CACHE_MAX = len(FOODS) * (FOOD_STEPS + 1)
MONSTER_BOTTOM = HEIGHT - 30
MOUTH_FROM_BOTTOM = 0.5  # mouth height as a fraction of the monster's drawn height


@dataclass
class Food:
    name: str
    sx: float
    sy: float
    t: float = 0.0


class MonsterScene(Scene):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx)
        self.foods: list[Food] = []
        # confetti: [x, y, vx, vy, age, colour index]
        self.confetti: list[list[float]] = []
        self.scale = 1.0
        self.eaten = 0
        self.wiggle = 0.0  # seconds of wiggle left
        self.time = 0.0
        self._monsters: dict[tuple[str, int], pygame.Surface] = {}
        self._foods: dict[tuple[str, int], pygame.Surface] = {}

    def object_count(self) -> int:
        return len(self.foods) + len(self.confetti)

    def handle(self, action: Action) -> None:
        if action.kind not in (Kind.PRESS, Kind.MOVE):
            return
        self.ctx.sound.play("whoosh")
        if len(self.foods) >= FLIGHT_CAP:
            self.wiggle = WIGGLE_SECONDS
            return
        rng = self.ctx.rng
        left = rng.random() < 0.5
        offset = rng.uniform(40, 160)
        sx = offset if left else WIDTH - offset
        self.foods.append(Food(rng.choice(FOODS), sx, HEIGHT - 30))

    def mouth(self) -> tuple[float, float]:
        height = self.ctx.art.get("monster_closed").get_height() * self.scale
        return WIDTH / 2, MONSTER_BOTTOM - height * MOUTH_FROM_BOTTOM

    def food_pos(self, food: Food) -> tuple[float, float]:
        u = min(1.0, food.t / FLIGHT_SECONDS)
        mx, my = self.mouth()
        x = food.sx + (mx - food.sx) * u
        y = food.sy + (my - food.sy) * u - ARC_HEIGHT * 4 * u * (1 - u)
        return x, y

    def mouth_open(self) -> bool:
        return any(f.t >= FLIGHT_SECONDS - MOUTH_OPEN_SECONDS for f in self.foods)

    def update(self, dt: float) -> None:
        self.time += dt
        self.wiggle = max(0.0, self.wiggle - dt)
        self.scale = max(1.0, self.scale - RELAX_PER_SECOND * dt)
        arrived = 0
        for food in self.foods:
            food.t += dt
            if food.t >= FLIGHT_SECONDS:
                arrived += 1
        self.foods = [f for f in self.foods if f.t < FLIGHT_SECONDS]
        for _ in range(arrived):
            self._chomp()
        for c in self.confetti:
            c[0] += c[2] * dt
            c[1] += c[3] * dt
            c[3] += 500 * dt
            c[4] += dt
        self.confetti = [c for c in self.confetti if c[4] < CONFETTI_LIFE]

    def _chomp(self) -> None:
        self.ctx.sound.play("chomp")
        self.scale = min(MAX_SCALE, self.scale + GROW)
        self.eaten += 1
        if self.eaten % BURP_EVERY == 0:
            self.ctx.sound.play("burp")
            self._burp()

    def _burp(self) -> None:
        rng = self.ctx.rng
        mx, my = self.mouth()
        for _ in range(CONFETTI_PER_BURP):
            angle = rng.uniform(math.pi * 1.1, math.pi * 1.9)
            speed = rng.uniform(250, 700)
            self.confetti.append(
                [
                    mx,
                    my,
                    math.cos(angle) * speed,
                    math.sin(angle) * speed,
                    0.0,
                    float(rng.randrange(len(CONFETTI_COLOURS))),
                ]
            )
        del self.confetti[: max(0, len(self.confetti) - CONFETTI_CAP)]

    def monster_image(self, name: str) -> pygame.Surface:
        """The monster at its current size, rounded to SIZE_STEP pixels and scaled only once.

        Smoothscaling a 420 px picture every frame took most of this game's draw on the Pi;
        the size changes every frame while it relaxes, but in steps too small to see.
        """
        image = self.ctx.art.get(name)
        w, h = image.get_size()
        grow = round(w * (self.scale - 1.0) / SIZE_STEP) * SIZE_STEP
        if grow <= 0:
            return image
        key = (name, grow)
        scaled = self._monsters.get(key)
        if scaled is None:
            if len(self._monsters) >= MONSTER_CACHE_MAX:
                self._monsters.clear()
            scaled = pygame.transform.smoothscale(image, (w + grow, round(h * (w + grow) / w)))
            self._monsters[key] = scaled
        return scaled

    def food_image(self, food: Food) -> pygame.Surface:
        """The food turned and shrunk for its point in the flight, from FOOD_STEPS pictures."""
        step = min(FOOD_STEPS, round(food.t / FLIGHT_SECONDS * FOOD_STEPS))
        key = (food.name, step)
        picture = self._foods.get(key)
        if picture is None:
            if len(self._foods) >= FOOD_CACHE_MAX:
                self._foods.clear()
            u = step / FOOD_STEPS
            picture = pygame.transform.rotozoom(self.ctx.art.get(food.name), u * 360, 1 - 0.4 * u)
            self._foods[key] = picture
        return picture

    def draw(self, surface: pygame.Surface) -> None:
        art = self.ctx.art
        surface.blit(art.get("monster_background"), (0, 0))
        scaled = self.monster_image("monster_open" if self.mouth_open() else "monster_closed")
        shake = math.sin(self.time * 40) * 16 * (self.wiggle / WIGGLE_SECONDS)
        surface.blit(scaled, scaled.get_rect(midbottom=(WIDTH // 2 + shake, MONSTER_BOTTOM)))
        for food in self.foods:
            x, y = self.food_pos(food)
            small = self.food_image(food)
            surface.blit(small, small.get_rect(center=(int(x), int(y))))
        for x, y, _vx, _vy, age, colour in self.confetti:
            fade = 1.0 - age / CONFETTI_LIFE
            r = max(2, int(5 + 6 * fade))
            pygame.draw.rect(
                surface, CONFETTI_COLOURS[int(colour)], (int(x) - r, int(y) - r, r * 2, r)
            )
