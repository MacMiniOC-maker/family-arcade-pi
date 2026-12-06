import pygame
import pytest

from arcade.__main__ import ASSETS
from arcade.app import MENU_MUSIC, App
from arcade.games import GAMES, GameInfo
from arcade.music import VOLUME, Music
from arcade.scene import Scene
from arcade.winddown import Phase

TUNES = ASSETS / "music"


class SpyMusic:
    def __init__(self):
        self.calls = []

    def play(self, track):
        self.calls.append(track)

    def stop(self):
        self.calls.append("stop")


def test_every_game_and_the_menu_has_a_tune_that_ships():
    for track in {MENU_MUSIC} | {game.music for game in GAMES}:
        assert (TUNES / f"{track}.mp3").is_file(), track


def test_a_tune_plays_quietly_on_a_loop():
    music = Music(TUNES)
    music.play(MENU_MUSIC)
    assert music.track == MENU_MUSIC
    assert pygame.mixer.music.get_busy()
    assert pygame.mixer.music.get_volume() == pytest.approx(VOLUME, abs=0.01)
    assert VOLUME == 0.3


def test_asking_for_the_tune_already_playing_does_not_restart_it(monkeypatch):
    music = Music(TUNES)
    music.play(MENU_MUSIC)
    loads = []
    monkeypatch.setattr(pygame.mixer.music, "load", lambda path: loads.append(path))
    music.play(MENU_MUSIC)
    assert loads == []


def test_a_missing_tune_plays_nothing_and_raises_nothing(tmp_path):
    music = Music(tmp_path)
    music.play("nothing_here")
    assert not pygame.mixer.music.get_busy()


def test_no_sound_on_this_machine_means_no_music_and_no_error():
    pygame.mixer.quit()
    music = Music(TUNES)
    assert music.available is False
    music.play(MENU_MUSIC)
    music.stop()


def test_stop_fades_out_and_the_same_tune_can_start_again():
    music = Music(TUNES)
    music.play(MENU_MUSIC)
    music.stop()
    assert music.track is None
    music.play(MENU_MUSIC)
    assert music.track == MENU_MUSIC


def test_the_menu_and_each_game_ask_for_their_own_tune(ctx):
    ctx.music = SpyMusic()
    games = [
        GameInfo("a", "tile_monster", Scene, "A", "dreamy"),
        GameInfo("b", "tile_monster", Scene, "B"),
    ]
    app = App(ctx, games)
    app._launch("a")
    app._to_menu()
    app._launch("b")
    assert ctx.music.calls == [MENU_MUSIC, "dreamy", MENU_MUSIC, "playful"]


def test_the_music_stops_for_the_goodnight_wave_and_returns_with_the_menu(ctx):
    ctx.music = SpyMusic()
    app = App(ctx, [GameInfo("a", "tile_monster", Scene, "A", "bouncy")], 0.05, start="a")
    while app.winddown is not None and app.winddown.phase is not Phase.WAVING:
        app.step([], 0.1)
    assert ctx.music.calls[-1] == "stop"
    while app.scene_name != "menu":
        app.step([], 0.1)
    assert ctx.music.calls[-1] == MENU_MUSIC


def test_the_arcade_runs_without_music(ctx):
    assert ctx.music is None
    app = App(ctx, [GameInfo("a", "tile_monster", Scene, "A")], 0.05, start="a")
    for _ in range(400):
        app.step([], 0.1)
    assert app.scene_name == "menu"
