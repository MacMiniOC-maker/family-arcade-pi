import importlib
import os
import subprocess
import sys
from pathlib import Path

import pygame
import pytest

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "scripts" / "deploy_to_pi.sh"
CHECKS = ("rumble", "lightbar", "motion", "buttons")


def _load(name):
    return importlib.import_module(f"scripts.pi_checks.{name}")


@pytest.fixture
def no_evdev(monkeypatch):
    """Make `import evdev` fail even if it happens to be installed."""
    monkeypatch.setitem(sys.modules, "evdev", None)


# deploy script


def test_deploy_script_is_valid_bash():
    subprocess.run(["bash", "-n", str(DEPLOY)], check=True)


def test_deploy_without_argument_exits_2_with_usage():
    done = subprocess.run(["bash", str(DEPLOY)], capture_output=True, text=True)
    assert done.returncode == 2
    assert "usage" in (done.stderr + done.stdout).lower()


def test_deploy_script_contents():
    text = DEPLOY.read_text()
    assert "set -euo pipefail" in text
    assert "rsync -az --delete" in text
    assert "family-arcade" in text
    for excluded in (".git", ".venv", "screenshots/", "docs/plans/", "todos/"):
        assert f"--exclude '{excluded}'" in text
    assert "family-arcade/scripts/install_on_pi.sh" in text  # the Pi sets itself up


START = ROOT / "scripts" / "start_arcade.sh"


def test_start_script_uses_the_settings_that_hold_60_fps_on_the_pi():
    subprocess.run(["bash", "-n", str(START)], check=True)
    assert os.access(START, os.X_OK)
    text = START.read_text()
    assert "SDL_VIDEODRIVER=wayland" in text and "SDL_RENDER_DRIVER=opengles2" in text
    assert 'exec uv run python -m arcade "$@"' in text


INSTALL = ROOT / "scripts" / "install_on_pi.sh"


def _install_into(home, with_uv=True):
    """Run the Pi install script with a pretend home folder and a pretend uv on the PATH."""
    bin_dir = home / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if with_uv:
        uv = bin_dir / "uv"
        uv.write_text('#!/bin/sh\necho "uv $*" >> "$HOME/uv.log"\n')
        uv.chmod(0o755)
    env = {"HOME": str(home), "PATH": f"{bin_dir}:/usr/bin:/bin"}
    return subprocess.run(["bash", str(INSTALL)], capture_output=True, text=True, env=env)


def test_install_script_is_valid_bash_and_runnable():
    subprocess.run(["bash", "-n", str(INSTALL)], check=True)
    assert os.access(INSTALL, os.X_OK)
    assert "set -euo pipefail" in INSTALL.read_text()


def test_install_fetches_python_and_pygame_through_uv(tmp_path):
    done = _install_into(tmp_path)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "uv.log").read_text().strip() == "uv sync"


def test_install_makes_the_desktop_start_the_arcade_at_login(tmp_path):
    _install_into(tmp_path)
    entry = (tmp_path / ".config" / "autostart" / "family-arcade.desktop").read_text()
    assert f"Exec={ROOT}/scripts/start_arcade.sh" in entry
    assert "Type=Application" in entry and "Terminal=false" in entry
    assert f"Icon={ROOT}/assets/tile_driving.png" in entry


def test_install_puts_a_shortcut_on_the_desktop_that_opens_on_a_double_click(tmp_path):
    _install_into(tmp_path)
    shortcut = tmp_path / "Desktop" / "family-arcade.desktop"
    assert os.access(shortcut, os.X_OK)
    assert f"Exec={ROOT}/scripts/start_arcade.sh" in shortcut.read_text()
    assert "quick_exec=1" in (tmp_path / ".config" / "libfm" / "libfm.conf").read_text()


def test_installing_twice_changes_nothing_more(tmp_path):
    _install_into(tmp_path)
    _install_into(tmp_path)
    conf = (tmp_path / ".config" / "libfm" / "libfm.conf").read_text()
    assert conf.count("quick_exec=1") == 1


# shared formatting


def test_format_result():
    common = _load("common")
    assert common.format_result(True, "ok") == "PASS: ok"
    assert common.format_result(False, "bad") == "FAIL: bad"


def test_finish_prints_one_line_and_returns_exit_code(capsys):
    common = _load("common")
    assert common.finish(True, "fine") == 0
    assert common.finish(False, "broken") == 1
    assert capsys.readouterr().out.splitlines() == ["PASS: fine", "FAIL: broken"]


# every check: no evdev means one FAIL line


@pytest.mark.parametrize("name", ("rumble", "lightbar", "motion"))
def test_evdev_checks_import_and_fail_cleanly_without_evdev(name, no_evdev, capsys, tmp_path):
    module = _load(name)
    if name == "lightbar":
        code = module.main(str(tmp_path))  # an empty sysfs root has no light bar
    else:
        code = module.main()
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 1
    assert len(lines) == 1
    assert lines[0].startswith("FAIL:")


@pytest.mark.parametrize("name", ("rumble", "motion"))
def test_fail_line_names_evdev(name, no_evdev, capsys):
    _load(name).main()
    # pip into the system Python is blocked on Raspberry Pi OS; apt is the working route.
    assert "sudo apt install python3-evdev" in capsys.readouterr().out


def test_buttons_without_controller_fails_with_one_line(capsys, monkeypatch):
    import pygame._sdl2.controller as sdl_controller

    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setattr(sdl_controller, "get_count", lambda: 0)  # even with a pad plugged in
    code = _load("buttons").main(seconds=0.1)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 1
    assert lines == ["FAIL: no controller"]


@pytest.mark.parametrize("name", CHECKS)
def test_check_runs_as_a_script(name):
    env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "pi_checks" / f"{name}.py")],
        capture_output=True,
        text=True,
        env=env,
        cwd="/",
    )
    lines = done.stdout.strip().splitlines()
    assert lines and lines[-1].startswith(("PASS:", "FAIL:"))
    assert done.returncode == (0 if lines[-1].startswith("PASS:") else 1)


# rumble helpers


def test_pick_rumble_device_needs_dualsense_with_force_feedback():
    rumble = _load("rumble")
    devices = [
        ("/dev/input/event1", "Logitech Mouse", True),
        ("/dev/input/event2", "DualSense Wireless Controller Motion Sensors", False),
        ("/dev/input/event3", "DualSense Wireless Controller", True),
        ("/dev/input/event4", "DualSense Wireless Controller", True),
    ]
    assert rumble.pick_rumble_device(devices) == "/dev/input/event3"


def test_pick_rumble_device_none():
    rumble = _load("rumble")
    assert rumble.pick_rumble_device([]) is None
    assert rumble.pick_rumble_device([("/dev/input/event1", "DualSense", False)]) is None


# lightbar helpers


def _fake_sysfs(root: Path, names):
    for name in names:
        led = root / "class" / "leds" / name
        led.mkdir(parents=True)
        (led / "multi_intensity").write_text("0 0 0\n")
        (led / "brightness").write_text("0\n")
        (led / "max_brightness").write_text("255\n")
    return root / "class" / "leds"


def test_find_led_dirs_matches_only_rgb_indicators(tmp_path):
    lightbar = _load("lightbar")
    leds = _fake_sysfs(
        tmp_path,
        ["input12:rgb:indicator", "input12:white:player-1", "input5:rgb:indicator", "mmc0::"],
    )
    found = lightbar.find_led_dirs(leds)
    assert [p.name for p in found] == ["input12:rgb:indicator", "input5:rgb:indicator"]


def test_find_led_dirs_missing_root(tmp_path):
    assert _load("lightbar").find_led_dirs(tmp_path / "nope") == []


def test_set_colour_writes_intensity_and_brightness(tmp_path):
    lightbar = _load("lightbar")
    leds = _fake_sysfs(tmp_path, ["input12:rgb:indicator"])
    led = leds / "input12:rgb:indicator"
    lightbar.set_colour(led, (255, 0, 0))
    assert (led / "multi_intensity").read_text().split() == ["255", "0", "0"]
    assert (led / "brightness").read_text().split() == ["255"]


def test_main_with_fake_sysfs_passes_and_ends_dark(tmp_path, capsys):
    lightbar = _load("lightbar")
    leds = _fake_sysfs(tmp_path, ["input12:rgb:indicator"])
    code = lightbar.main(str(tmp_path), hold=0.0)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 0
    assert len(lines) == 1 and lines[0].startswith("PASS:")
    assert (leds / "input12:rgb:indicator" / "multi_intensity").read_text().split() == [
        "0",
        "0",
        "0",
    ]


def test_main_turns_the_light_bar_off_even_when_a_write_fails(tmp_path, capsys, monkeypatch):
    lightbar = _load("lightbar")
    leds = _fake_sysfs(tmp_path, ["input12:rgb:indicator"])
    real = lightbar.set_colour
    calls = []

    def flaky(led, colour):
        calls.append(colour)
        if colour == (0, 255, 0):
            raise PermissionError("denied")
        real(led, colour)

    monkeypatch.setattr(lightbar, "set_colour", flaky)
    code = lightbar.main(str(tmp_path), hold=0.0)
    assert code == 1
    assert capsys.readouterr().out.strip().startswith("FAIL:")
    assert calls[-1] == (0, 0, 0)
    assert (leds / "input12:rgb:indicator" / "multi_intensity").read_text().split() == [
        "0",
        "0",
        "0",
    ]


def test_colours_are_red_green_blue():
    assert _load("lightbar").COLOURS == ((255, 0, 0), (0, 255, 0), (0, 0, 255))


# motion helpers


def test_pick_motion_device_matches_name_suffix():
    motion = _load("motion")
    devices = [
        ("/dev/input/event2", "DualSense Wireless Controller"),
        ("/dev/input/event3", "DualSense Wireless Controller Motion Sensors"),
    ]
    assert motion.pick_motion_device(devices) == "/dev/input/event3"
    assert motion.pick_motion_device(devices[:1]) is None
    assert motion.pick_motion_device([]) is None


def test_values_changed():
    motion = _load("motion")
    assert motion.values_changed([100, 100, 100]) is False
    assert motion.values_changed([100, 140, 100]) is True
    assert motion.values_changed([]) is False
    assert motion.values_changed([5]) is False
    assert motion.values_changed([100, 103]) is False  # sensor noise is not motion


# frame time


def test_percentile_is_nearest_rank():
    fps = _load("fps")
    values = [float(v) for v in range(1, 101)]
    assert fps.percentile(values, 0.95) == 95.0
    assert fps.percentile(values, 0.5) == 50.0
    assert fps.percentile([7.0], 0.95) == 7.0


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_the_fake_camera_shows_movement():
    from arcade.motion import moving_cells

    fps = _load("fps")
    clock = FakeClock()
    cam = fps.FakeCamera(clock)
    cam.start()
    frames = []
    for k in range(8):  # a 60 fps game, a quarter frame off the camera's beat
        clock.now = 100.0 + (k + 0.25) / 60
        frames.append(cam.poll())
    shown = [f for f in frames if f is not None]
    assert len(shown) == 4  # every other frame, like a 30 fps camera under a 60 fps game
    assert moving_cells(shown[0].grid, shown[-1].grid)


def test_the_fake_camera_prepares_its_pictures_once(monkeypatch):
    import arcade.camera

    fps = _load("fps")
    clock = FakeClock()
    cam = fps.FakeCamera(clock)
    assert len(cam.frames) == fps.LOOP_FRAMES
    monkeypatch.setattr(arcade.camera, "make_frame", lambda *a: pytest.fail("made on poll"))
    cam.start()
    seen = []
    for k in range(3 * fps.LOOP_FRAMES):
        clock.now = 100.0 + (k + 0.5) / fps.CAMERA_FPS
        seen.append(cam.poll())
    assert all(f is not None for f in seen)
    assert seen[: fps.LOOP_FRAMES] == seen[fps.LOOP_FRAMES : 2 * fps.LOOP_FRAMES]  # it loops


def test_the_fake_camera_hands_each_picture_over_once_and_restarts_on_start():
    fps = _load("fps")
    clock = FakeClock()
    cam = fps.FakeCamera(clock)
    cam.start()
    assert cam.poll() is cam.frames[0]
    assert cam.poll() is None  # no time has passed
    clock.now += 0.5
    assert cam.poll() is cam.frames[15]  # it skips to the newest, like the real camera
    cam.start()
    assert cam.poll() is cam.frames[0]


def test_fps_times_every_game_and_ends_with_one_verdict(capsys):
    from arcade.games import GAMES

    code = _load("fps").main(["--seconds", "0.2"])
    out = capsys.readouterr().out.splitlines()
    lines = [line for line in out if ":" in line]
    results = [line for line in lines if line.startswith(("PASS:", "FAIL:"))]
    assert len(results) == len(GAMES) + 1
    for game, line in zip(GAMES, results, strict=False):
        assert f" {game.name}: median " in line and "95th percentile" in line
        split = out[out.index(line) + 1]
        assert f"{game.name} medians: step " in split and ", draw " in split
        assert ", flip " in split and split.endswith(" ms")
    assert code == (0 if results[-1].startswith("PASS:") else 1)


def test_fps_timings_split_each_frame_three_ways():
    fps = _load("fps")
    t = fps.Timings(step=[1.0, 3.0, 2.0], draw=[5.0, 7.0, 6.0], flip=[2.0, 2.0, 4.0])
    assert t.totals() == [8.0, 12.0, 12.0]
    assert t.split() == "medians: step 2.0, draw 6.0, flip 2.0 ms"


def test_fps_full_screen_asks_for_the_arcades_flags(monkeypatch):
    fps = _load("fps")
    asked = []

    def set_mode(size, flags=0):
        asked.append(flags)
        raise pygame.error("stop here")  # no need to run the games

    monkeypatch.setattr(pygame.display, "set_mode", set_mode)
    assert fps.main(["--full", "--seconds", "0.1"]) == 1
    assert asked == [pygame.SCALED | pygame.FULLSCREEN]
    asked.clear()
    fps.main(["--seconds", "0.1"])
    assert asked == [pygame.SCALED]


def test_fps_runs_as_a_script():
    env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "pi_checks" / "fps.py"), "--seconds", "0.1"],
        capture_output=True,
        text=True,
        env=env,
        cwd="/",
    )
    lines = done.stdout.strip().splitlines()
    assert lines and lines[-1].startswith(("PASS:", "FAIL:"))
    assert done.returncode == (0 if lines[-1].startswith("PASS:") else 1)


# buttons helpers


def test_button_names_cover_options_and_create():
    buttons = _load("buttons")
    assert buttons.button_name(pygame.CONTROLLER_BUTTON_START) == "START (Options)"
    assert buttons.button_name(pygame.CONTROLLER_BUTTON_BACK) == "BACK (Create)"
    assert buttons.button_name(pygame.CONTROLLER_BUTTON_A) == "A (Cross)"
    assert buttons.button_name(9999) == "button 9999"


def test_summary_counts_buttons():
    buttons = _load("buttons")
    assert buttons.summary(0) == (False, "no controller")
    assert buttons.summary(3) == (True, "saw 3 buttons")
    assert buttons.summary(1) == (True, "saw 1 button")


def test_buttons_without_a_display_fails_with_one_line(capsys, monkeypatch):
    # Over SSH on the Pi there may be no video; event polling then raises pygame.error.
    import pygame
    import pygame._sdl2.controller as sdl_controller

    monkeypatch.setattr(sdl_controller, "get_count", lambda: 1)
    monkeypatch.setattr(sdl_controller, "Controller", lambda index: object())

    def no_video():
        raise pygame.error("video system not initialized")

    monkeypatch.setattr(pygame.event, "get", no_video)
    code = _load("buttons").main(seconds=0.1)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 1
    assert lines[-1].startswith("FAIL:") and "desktop" in lines[-1]


def test_buttons_without_pygame_fails_with_one_line(capsys, monkeypatch):
    # The system python3 on the Pi has no pygame; the check must say how to run it.
    monkeypatch.setitem(sys.modules, "pygame", None)
    monkeypatch.setitem(sys.modules, "pygame._sdl2.controller", None)
    code = _load("buttons").main(seconds=0.1)
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 1
    assert lines == [lines[-1]] and lines[-1].startswith("FAIL:")
    assert "uv run python scripts/pi_checks/buttons.py" in lines[-1]


def test_every_documented_buttons_command_uses_uv():
    docstring = (ROOT / "scripts" / "pi_checks" / "buttons.py").read_text().splitlines()[0]
    assert "uv run python scripts/pi_checks/buttons.py" in docstring
