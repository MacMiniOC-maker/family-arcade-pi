"""Real-window smoke launch (run: uv run python -m scripts.smoke_launch)."""

import sys
import time

import pygame

from arcade.__main__ import run
from arcade.games import GAMES
from arcade.input import EXIT_HOLD_SECONDS
from arcade.winddown import DIM_SECONDS, WAVE_SECONDS, Phase

MINUTES = 0.05
# A real wind-down: the session, then the dimming, then the goodnight wave (1 s of slack).
WINDDOWN_SECONDS = MINUTES * 60 + DIM_SECONDS + WAVE_SECONDS - 1.0
GAME_TIMEOUT = 60.0
TOTAL_TIMEOUT = 300.0


def _key(kind: int, key: int) -> None:
    pygame.event.post(pygame.event.Event(kind, key=key, mod=0, unicode="", scancode=0))


def _tap(key: int) -> None:
    _key(pygame.KEYDOWN, key)
    _key(pygame.KEYUP, key)


def _toward(menu, target: int) -> int:
    """Arrow key that moves the menu grid selection one step toward the target tile."""
    row, col = divmod(menu.selected, menu.per_row)
    target_row, target_col = divmod(target, menu.per_row)
    if row != target_row:
        return pygame.K_DOWN if target_row > row else pygame.K_UP
    return pygame.K_RIGHT if target_col > col else pygame.K_LEFT


class Driver:
    def __init__(self) -> None:
        self.start = time.monotonic()
        self.stage = 0  # index into GAMES, or len(GAMES) once finished
        self.phase = "select"
        self.phase_start = self.start
        self.failed: str | None = None
        self.seen: set[Phase] = set()  # wind-down phases seen in the current game
        self.esc_at: float | None = None  # when the adult-exit Esc went down

    def _to(self, phase: str) -> None:
        self.phase = phase
        self.phase_start = time.monotonic()
        self.seen = set()

    def _fail(self, message: str, app) -> None:
        self.failed = message
        app.running = False

    def __call__(self, app, frame: int) -> None:
        now = time.monotonic()
        if now - self.start > TOTAL_TIMEOUT:
            return self._fail("total timeout", app)
        if not GAMES:
            return self._empty(app, now)
        if self.stage >= len(GAMES):
            return self._exit(app)
        game = GAMES[self.stage]
        if self.phase == "select":
            if app.scene_name != "menu":
                return
            if app.scene.selected != self.stage:
                if frame % 6 == 0:
                    _tap(_toward(app.scene, self.stage))
            else:
                _tap(pygame.K_SPACE)
                self._to("launching")
        elif self.phase == "launching":
            if app.scene_name == game.name:
                print(f"opened {game.name}")
                self._to("playing")
            elif now - self.phase_start > 5:
                self._to("select")
        elif self.phase == "playing":
            # Check for the menu before tapping: a tap queued after the wind-down would
            # reach the menu and relaunch a game.
            if app.scene_name == "menu":
                # Back on the menu only counts if the real wind-down brought it there.
                played = now - self.phase_start
                if not {Phase.DIMMING, Phase.WAVING} <= self.seen or played < WINDDOWN_SECONDS:
                    return self._fail(
                        f"{game.name} returned to the menu without winding down "
                        f"(after {played:.1f}s, saw {sorted(p.name for p in self.seen)})",
                        app,
                    )
                print(f"wound down {game.name}")
                self.stage += 1
                self._to("select")
            else:
                if app.winddown is not None:
                    self.seen.add(app.winddown.phase)
                if frame % 10 == 0:
                    _tap(pygame.K_a + (frame // 10) % 8)
        if now - self.phase_start > GAME_TIMEOUT and self.stage < len(GAMES):
            self._fail(f"{game.name} not reached or wound down within {GAME_TIMEOUT:.0f}s", app)

    def _empty(self, app, now: float) -> None:
        if now - self.start < 2:
            return
        self._exit(app)

    def _exit(self, app) -> None:
        if app.scene_name != "menu":
            return self._fail(f"expected the menu before exiting, got {app.scene_name}", app)
        if self.phase != "exiting":
            self._to("exiting")
            self.esc_at = time.monotonic()
            _key(pygame.KEYDOWN, pygame.K_ESCAPE)
        elif time.monotonic() - self.phase_start > 6:
            self._fail("adult exit did not stop the app", app)


def main() -> int:
    driver = Driver()
    run(["--windowed", "--minutes", str(MINUTES)], on_frame=driver)
    if driver.failed:
        print(f"FAIL: {driver.failed}")
        return 1
    # The app must have stopped through the adult exit after visiting every game, not early.
    if driver.stage < len(GAMES) or driver.phase != "exiting":
        print(f"FAIL: the app stopped early ({driver.stage}/{len(GAMES)} games, {driver.phase})")
        return 1
    held = time.monotonic() - (driver.esc_at or time.monotonic())
    if held < EXIT_HOLD_SECONDS - 0.2:
        print(f"FAIL: the app quit {held:.1f}s after Esc went down, before the 3 s hold")
        return 1
    print("exited cleanly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
