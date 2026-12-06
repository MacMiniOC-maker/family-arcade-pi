import pygame
import pytest

from arcade.games import GameInfo
from arcade.input import Action, Kind
from arcade.menu import MenuScene
from arcade.scene import Scene
from scripts import smoke_launch


@pytest.mark.parametrize("n", [5, 6, 7, 9, 10, 11, 12])
def test_toward_reaches_every_tile_on_the_real_menu_grid(ctx, n):
    keys = {
        pygame.K_LEFT: (-1, 0),
        pygame.K_RIGHT: (1, 0),
        pygame.K_UP: (0, -1),
        pygame.K_DOWN: (0, 1),
    }
    games = [GameInfo(f"g{i}", "tile_monster", Scene, "G") for i in range(n)]
    for start in range(n):
        for target in range(n):
            menu = MenuScene(ctx, games, start)
            for _ in range(2 * n):
                if menu.selected == target:
                    break
                dx, dy = keys[smoke_launch._toward(menu, target)]
                menu.handle(Action(Kind.MOVE, dx=dx, dy=dy))
            assert menu.selected == target, (start, target)


def test_smoke_fails_when_the_app_stops_before_visiting_every_game(monkeypatch, capsys):
    # Regression: the app quitting early (crash to desktop, stray quit) was reported as clean.
    monkeypatch.setattr(smoke_launch, "run", lambda argv, on_frame: 0)
    assert smoke_launch.main() == 1
    assert "FAIL" in capsys.readouterr().out


def test_smoke_passes_only_after_every_game_and_the_adult_exit(monkeypatch, capsys):
    def finished(argv, on_frame):
        on_frame.stage = len(smoke_launch.GAMES)
        on_frame.phase = "exiting"
        on_frame.esc_at = smoke_launch.time.monotonic() - 3.5  # held for the full 3 s
        return 0

    monkeypatch.setattr(smoke_launch, "run", finished)
    assert smoke_launch.main() == 0
    assert "exited cleanly" in capsys.readouterr().out


class _Menu:
    selected = 0


class _FakeApp:
    def __init__(self, scene_name, phase=None):
        self.scene_name = scene_name
        self.scene = _Menu()
        self.winddown = None if phase is None else type("W", (), {"phase": phase})()
        self.running = True


def _playing_driver(seconds_ago):
    driver = smoke_launch.Driver()
    driver._to("playing")
    driver.phase_start -= seconds_ago
    return driver


def test_a_game_that_bounces_to_the_menu_without_winding_down_fails():
    # Regression: any return to the menu counted as "wound down", even after 3 frames.
    driver = _playing_driver(seconds_ago=0.1)
    driver(_FakeApp("menu"), frame=1)
    assert driver.failed and "wind" in driver.failed


def test_a_real_wind_down_is_accepted():
    from arcade.winddown import Phase

    driver = _playing_driver(seconds_ago=0.0)
    name = smoke_launch.GAMES[0].name
    driver(_FakeApp(name, Phase.DIMMING), frame=1)
    driver(_FakeApp(name, Phase.WAVING), frame=2)
    driver.phase_start -= smoke_launch.WINDDOWN_SECONDS
    driver(_FakeApp("menu"), frame=3)
    assert driver.failed is None and driver.stage == 1


def test_an_exit_faster_than_the_three_second_hold_fails(monkeypatch, capsys):
    def instant_exit(argv, on_frame):
        on_frame.stage = len(smoke_launch.GAMES)
        on_frame._to("exiting")
        on_frame.esc_at = on_frame.phase_start  # the app stopped the moment Esc went down
        return 0

    monkeypatch.setattr(smoke_launch, "run", instant_exit)
    monkeypatch.setattr(smoke_launch.time, "monotonic", lambda: 1000.0)
    assert smoke_launch.main() == 1
    assert "hold" in capsys.readouterr().out
