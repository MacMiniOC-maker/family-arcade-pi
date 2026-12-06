# Family Arcade

A toddler-friendly arcade for a Raspberry Pi on the TV. Every button does something nice. There is no losing, no score, and no text, and after ten minutes a sleepy bear waves goodnight.

It is played with a PS5 DualSense controller (tilt it, shake it, press anything) or a keyboard, and several games use a USB webcam so a child can play with their whole body.

## Games

| Game | What happens |
| --- | --- |
| Feed the Monster | Any press tosses food to a fuzzy monster, who chomps, grows and burps confetti. |
| Fireworks | Each press launches a firework; different buttons give different shapes and colours. |
| Driving | A friendly kart drive down a seaside road: tilt to steer through rows of stars that play a tune and fill a star meter, press to hop, hit boost strips and surprise boxes, overtake friendly rivals, and drive under a finish arch. Nobody can lose. |
| Santa's Sleigh | The same drive in a sleigh on a snowy Christmas road, with jingle bells, snowmen and penguins. |
| Magic Mirror | The webcam shows the room; moving makes sparkles and pops bubbles. |
| Balloon Party | Bat balloons with real hands, tilt for wind, press to inflate and pop. |
| Snow Globe | Shake the controller to shake the snow over the room; tilt tips it. |
| Magic Painter | Move to paint glowing colour; tilt picks the colour, a shake wipes the page. |
| Fruit Splash | Wave at tossed fruit to splash it into juicy halves; press tosses more, shake splashes all. |
| Trim the Tree | Each press hangs an ornament on the tree; fill it for a star, chasing lights and presents. |
| Silly Hats | Everyone on camera wears a hat that follows their head; press to swap, shake to throw them. |
| Rocket Ride | Fly a rocket with your own face in its window; press to shoot asteroids into gems, shake for hyperspace. |

Every camera game also plays without a webcam.

## What you need

- A Raspberry Pi 400, 4 or 5 with Raspberry Pi OS (desktop) and a TV.
- A keyboard is enough to play. A DualSense controller (USB or Bluetooth) adds tilt, shake and rumble.
- Optional: a USB webcam for the camera games.

## Install on the Pi

On the Pi, in a terminal:

```sh
git clone https://github.com/MacMiniOC-maker/family-arcade-pi.git family-arcade
family-arcade/scripts/install_on_pi.sh
```

The script installs [uv](https://docs.astral.sh/uv/) if it is missing (uv fetches Python 3.11, pygame and OpenCV), makes the arcade start by itself when the desktop logs in, and puts a Family Arcade shortcut on the desktop. Reboot, or start it straight away with `family-arcade/scripts/start_arcade.sh`.

To pair a DualSense over Bluetooth: hold Create and the PS button until the light bar double-flashes, then add it from the Bluetooth menu in the Pi's top bar.

If you keep the project on another computer, `scripts/deploy_to_pi.sh user@host` copies it to the Pi over SSH and runs the same install there.

## Controls

| Action | Controller | Keyboard |
| --- | --- | --- |
| Do something fun | any button except Options and Create, including the triggers | any key except arrows and Esc |
| Move / aim / steer | tilt the controller, D-pad or left stick | arrow keys |
| Shake things up | shake the controller | |
| Back to menu (in a game) or quit (in the menu) | hold Options + Create for 3 s | hold Esc for 3 s |
| Quit at once | | Ctrl+Q |

After 10 minutes in a game the screen slowly dims, a friend waves goodnight, and the arcade returns to the menu.

## Privacy and safety

- The webcam is switched on only while a camera game is on screen. Pictures are used for one frame and are never saved, recorded or sent anywhere.
- Silly Hats and Rocket Ride look for faces only to place the hats and the pilot picture; face positions are never stored.
- The arcade makes no network connections at all. It needs the internet only once, to install.
- There is nothing to buy, no accounts, and no text for a child to read.

## Run it on a computer

```sh
uv run python -m arcade              # full screen
uv run python -m arcade --windowed   # in a window
uv run python -m arcade --minutes 1  # wind down after 1 minute instead of 10
```

## Develop

```sh
uv run ruff check .
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy uv run pytest
```

The contract is `docs/specs/arcade.md`; what has been checked on real hardware, and the decisions made along the way, are in `docs/STATUS.md`. Art lives in `assets/<name>.png` (names and sizes in `arcade/art.py`); anything missing is drawn as a bright placeholder shape. `scripts/pi_checks/` has small hardware checks for the Pi, including a frame-time check for every game.

## Licence and credits

The code is under the MIT licence (see `LICENSE`). The pictures and music in `assets/` were made with AI image and music tools for this project and are shared for personal, non-commercial use with the arcade. The face model in `assets/models/` comes from OpenCV Zoo under the MIT licence (see the README there).
