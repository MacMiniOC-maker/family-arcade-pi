"""App: routes actions to the current scene, switches scenes, adult exit and wind-down."""

from __future__ import annotations

import dataclasses
import math

import pygame

from arcade.games import GameInfo
from arcade.input import Action, InputMapper, Kind
from arcade.menu import MenuScene
from arcade.scene import HEIGHT, WIDTH, Context, Scene
from arcade.winddown import Phase, WindDown

MAX_DT = 0.1
MENU_MUSIC = "playful"
SHAKE_THRESHOLD = 0.35  # untuned: a shake this hard (0..1) or harder is a SHAKE action
SHAKE_GAP = 0.35  # seconds after one SHAKE before the next, so one jolt is one action


class App:
    def __init__(
        self,
        ctx: Context,
        games: list[GameInfo],
        minutes: float = 10.0,
        start: str = "menu",
        mapper: InputMapper | None = None,
    ) -> None:
        self.ctx = ctx
        self.games = games
        self.minutes = minutes
        self.mapper = mapper or InputMapper()
        if ctx.rumble is None:
            ctx.rumble = self.mapper.rumble
        self.running = True
        self.switches = 0
        self.time = 0.0
        self.scene_name = "menu"
        self.scene: Scene = MenuScene(ctx, games)
        self.winddown: WindDown | None = None
        self._said_goodnight = False
        self._last_shake = -math.inf
        self._overlay: pygame.Surface | None = None  # black, reused for the wind-down dim
        self._tune(MENU_MUSIC)
        if start != "menu":
            self._launch(start)
            self.switches = 0

    def _tune(self, track: str) -> None:
        if self.ctx.music is not None:
            self.ctx.music.play(track)

    def _index(self, name: str) -> int | None:
        for i, game in enumerate(self.games):
            if game.name == name:
                return i
        return None

    def _launch(self, name: str) -> bool:
        index = self._index(name)
        if index is None:
            return False
        self.scene.close()
        self.scene = self.games[index].factory(self.ctx)
        self._tune(self.games[index].music)
        self.scene_name = name
        self.winddown = WindDown(self.minutes)
        self._said_goodnight = False
        self.mapper.reset_holds()
        self.switches += 1
        return True

    def _to_menu(self) -> None:
        selected = self._index(self.scene_name) or 0
        self.scene.close()
        self.scene = MenuScene(self.ctx, self.games, selected)
        self._tune(MENU_MUSIC)
        self.scene_name = "menu"
        self.winddown = None
        self.mapper.reset_holds()
        self.switches += 1

    def close(self) -> None:
        """The arcade is stopping: let the current scene release what it opened."""
        self.scene.close()

    def _locked(self) -> bool:
        return self.winddown is not None and self.winddown.phase in (Phase.WAVING, Phase.DONE)

    def step(self, events: list[pygame.event.Event], dt: float) -> None:
        dt = min(dt, MAX_DT)
        self.time += dt
        actions = []
        for event in events:
            actions.extend(self.mapper.handle_event(event))
        actions.extend(self.mapper.update(dt))
        if self.ctx.steering is not None:
            # Tilting the pad steers wherever the stick and arrows are at rest. It reaches games
            # only inside STEER, so the goodnight lock below neutralises it along with them.
            tilt = self.ctx.steering.value()
            if tilt is not None:
                tx, ty = (max(-1.0, min(1.0, v)) for v in tilt)
                actions = [
                    dataclasses.replace(a, x=a.x or tx, y=a.y or ty)
                    if a.kind is Kind.STEER
                    else a
                    for a in actions
                ]
            # A shake joins the other actions, so the goodnight lock below drops it too.
            shake = self.ctx.steering.shake()
            if shake >= SHAKE_THRESHOLD and self.time - self._last_shake >= SHAKE_GAP:
                self._last_shake = self.time
                actions.append(Action(Kind.SHAKE, strength=min(1.0, shake)))
        for action in actions:
            if action.kind is Kind.QUIT:
                self.running = False
            elif action.kind is Kind.ADULT_EXIT:
                if self.scene_name == "menu":
                    self.running = False
                else:
                    self._to_menu()
            elif not self._locked():
                self.scene.handle(action)
            elif action.kind is Kind.STEER:
                # During the goodnight wave nothing steers: tell the game "nothing held" so
                # a stick or arrow let go now cannot keep it gliding.
                self.scene.handle(Action(Kind.STEER))
        if not self.running:
            return
        self.scene.update(dt)
        if self.winddown is not None:
            self.winddown.update(dt)
            phase = self.winddown.phase
            if phase is Phase.WAVING and not self._said_goodnight:
                self._said_goodnight = True
                self.scene.settle()
                if self.ctx.music is not None:
                    self.ctx.music.stop()  # the goodnight is quiet; the menu's tune returns after
                self.ctx.sound.play("goodnight")
            elif phase is Phase.DONE:
                self._to_menu()
        if self.scene.request is not None:
            name, self.scene.request = self.scene.request, None
            self._launch(name)

    def draw(self, surface: pygame.Surface) -> None:
        self.scene.draw(surface)
        wd = self.winddown
        if wd is None:
            return
        if wd.dim > 0:
            if self._overlay is None or self._overlay.get_size() != surface.get_size():
                self._overlay = pygame.Surface(surface.get_size())
            self._overlay.set_alpha(int(wd.dim * 255))
            surface.blit(self._overlay, (0, 0))
        if wd.phase is Phase.WAVING:
            friend = self.ctx.art.get("goodnight_friend")
            angle = 12 * math.sin(self.time * 5)
            rotated = pygame.transform.rotate(friend, angle)
            surface.blit(rotated, rotated.get_rect(center=(WIDTH // 2, HEIGHT // 2)))
