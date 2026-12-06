# Status

Updated: 2026-11-30

**Done.** All units are merged, and rounds 12 and 13 were clean back to back on the same code (main 20cfc85): all six checks passed and the Opus review found nothing. What is left needs you (see "Needs you").

## Units

| # | Unit | State | PR |
| --- | --- | --- | --- |
| 0 | Project setup (spec, docs, gitignore) | merged | #1 |
| 1 | Engine + menu | merged | #2 |
| 2 | Peekaboo (removed: the owner found it boring) | retired | #3 |
| 3 | Feed the Monster | merged | #4 |
| 4 | Fireworks | merged | #5 |
| 5 | Bubble Pop | merged | #6 |
| 6 | Racing (top-down; replaced by Driving) | retired | #7 |
| 7 | Pi scripts (deploy, rumble, light bar, motion, buttons) | merged | #8 |
| 8 | Seaside driving art (originals + game-ready copies) | merged | #19 |
| 9 | Menu labels | merged | #20 |
| 10 | Driving (pseudo-3D seaside, replaces Racing) | merged | #21 |
| 11 | Magic Mirror (webcam game) | merged | #26 |

## Verification rounds

The end condition is two clean rounds in a row with no code changes between them, after all units are merged. Rounds before that only gate each unit's PR.

| Round | Unit | ruff | pytest | fuzz | screenshots | launch | Opus review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | engine + menu | pass | 119 pass | 6 pass | menu ok | 3/3 clean | final rounds only |
| 2 | peekaboo | pass | 140 pass | 8 pass | hidden, opening, shown, goodnight ok | clean | final rounds only |
| 3 | monster | pass | 162 pass | 10 pass | monster in bounds at max size | clean | final rounds only |
| 4 | fireworks | pass | 188 pass | 12 pass | dark sky, bursts readable | 3/3 clean after driver fix | final rounds only |
| 5 | bubbles | pass | 220 pass | 14 pass | empty screen found and fixed | clean after grid-navigation fix | final rounds only |
| 6 | racing (since retired) | pass | 287 pass | 16 pass | road, cars, sparkles ok | all 5 games clean | final rounds only |
| final 1 | all (main 8e485f7) | pass | 315 pass | 16 pass | all 16 ok | clean | **6 confirmed bugs**, fixed in #9; count reset |
| final 2 | all (main 8fbba85) | pass | 324 pass | 16 pass | all 16 ok | clean | **3 confirmed bugs**, fixed in #10; count reset |
| final 3 | all (main 68876b3) | pass | 329 pass | 16 pass | all 16 ok | clean | **1 confirmed bug** (sounds dropped when mashing), fixed in #11; count reset |
| final 4 | all (main 493227a) | pass | 330 pass | 16 pass | all 16 ok | clean | **3 confirmed** (drift during wave, pulse off-screen, untested plug-in), fixed in #12; count reset |
| final 5 | all (main 46dfbf2) | pass | 333 pass | 16 pass | all 16 ok | clean | **1 confirmed** (tilt steered during the wave), fixed in #13; count reset. Refuted: triggers do nothing (a recorded decision) |
| final 6 | all (main 272041c) | pass | 336 pass | 16 pass | all 16 ok | clean | **2 confirmed** (palette background smear, wiggling kept a car parked), fixed in #14; count reset |
| final 7 | all (main a6fd7d6) | pass | 338 pass | 16 pass | all 16 ok | clean | engine and games clean; **3 confirmed** in shipping (smoke check blind to wind-down, tilt build prerequisite, buttons command), fixed in #15; count reset |
| final 8 | all (main c86aaf5) | pass | 344 pass | 16 pass | all 16 ok | clean | **clean: no findings** (clean round 1 of 2) |
| final 9 | all (main c86aaf5, unchanged) | pass | 344 pass | 16 pass | all 16 ok | clean | **1 confirmed** (edge fireworks burst off-screen), fixed in #16; count reset |
| final 10 | all (main 5ab4b1d) | pass | 361 pass | 16 pass | all 16 ok | clean | **clean: no findings** (clean round 1 of 2) |
| final 11 | all (main 5ab4b1d, unchanged) | pass | 361 pass | 16 pass | all 16 ok | clean | **1 confirmed** (Peekaboo press while closing did not reveal), fixed in #17; count reset |
| final 12 | all (main 20cfc85) | pass | 362 pass | 16 pass | all 16 ok | clean | **clean: no findings** (clean round 1 of 2) |
| final 13 | all (main 20cfc85, unchanged) | pass | 362 pass | 16 pass | all 16 ok | clean | **clean: no findings** (clean round 2 of 2: end condition met) |

## Unverified on real hardware

- **Verified on the Pi 400 (2026-11-30):** Raspberry Pi OS trixie, all tests pass on the Pi, and Driving holds 60 fps on the TV at 1080p with `scripts/start_arcade.sh` (Wayland, GLES renderer). A wired DualSense is seen by the game, and SDL accepts its rumble call.
- Not yet confirmed by a person at the TV: that the rumble is felt, that every button and stick works in each game, and that Options + Create held for 3 s leaves a game.
- The camera games were first run on the Pi's real webcam on 2026-11-30 (28 pictures a second in a lit room, about 15 in a dark one, where the webcam slows itself down). Not yet tried by a person in front of the TV: how hard a shake must be, hat placement on real faces in Silly Hats, and the music and sound levels.
- Tilt is on by default but its directions are worked out, not yet watched by a person: rolling the pad left should steer left, and tipping its far edge down should move a pointer up. On the Pi the sensor was read lying flat (it reports gravity as expected), which fixes the scale but not left from right. If either direction is backwards it is one minus sign in `arcade/tilt.py`.
- Shake has never felt a real pad. Its threshold (0.35, about half a g of extra jolt) is a guess, untuned until a toddler shakes a real DualSense; if it fires on a gentle wave or never fires, it is `SHAKE_THRESHOLD` in `arcade/app.py`.
- Rumble (`scripts/pi_checks/rumble.py`): not run. Needs a real DualSense with `EV_FF` on the Pi.
- Lightbar (`scripts/pi_checks/lightbar.py`): not run. The `/sys/class/leds/*:rgb:indicator*` paths are assumed from the kernel driver.
- Motion (`scripts/pi_checks/motion.py`): not run. Needs the "Motion Sensors" evdev device on the Pi.
- Buttons (`scripts/pi_checks/buttons.py`): not run. Needs a real pad to confirm Options is START and Create is BACK.

## Needs you

- **Raspberry Pi 400:** set up and deployed; the arcade starts by itself at login. Still to run with a person holding the pad: `sudo apt install python3-evdev` and the `scripts/pi_checks/` scripts (commands in `scripts/pi_checks/README.md`).
- **DualSense controller:** connected by cable and detected. Options and Create still need a real press to confirm the adult exit.
- **Art:** done for every game on the menu (see "Decisions made for you"). Say so if any picture should be redrawn.

## Decisions made for you

- **Python 3.11 pinned** (`.python-version`) to match Raspberry Pi OS Bookworm, even though this Mac has newer versions.
- **The project is public under the MIT licence** (2026-11-30, so friends with a Pi can use it). The public copy started from a clean history, the pictures carry no hidden generator ids, and nothing in the repo names a host, an account or a person. The original private repo stays as it was.
- **One script sets a Pi up** (`scripts/install_on_pi.sh`): uv, Python, pygame, start at login and the desktop shortcut. `deploy_to_pi.sh` copies the project over SSH and runs the same script, so there are no manual steps left after a deploy.
- **Project setup lands as its own PR** before the engine, so `main` carries the spec and docs that later units build on.
- **Controllers use SDL's GameController API**, not raw joystick events. It names the DualSense buttons the same way on macOS and on the Pi (raw joystick button numbers differ between the two), so Options + Create works on both.
- **Screen scaling uses pygame's `SCALED` mode**: the game always draws at 1280x720 and SDL letterboxes it to the TV.
- **Menu edges do not wrap.** Pushing a direction at the edge makes the tile wiggle and chime instead (this is how "pressing with no selection change still does something" is met). Any press launches the highlighted game straight away.
- **`--minutes` accepts fractions** (for example `--minutes 0.05` for a 3 second session) so the automated launch check can wind down every game quickly.
- **Wind-down timing:** 20 s of dimming to 80% dark, then 4 s of the goodnight wave, then the menu. Presses still work while dimming and are ignored during the wave.
- **STEER carries both axes** (x for driving, y for the bubble pointer). Only the left stick steers; triggers and the right stick are ignored.
- **Tinted art comes from fixed palettes**, so the tint cache cannot grow during a long session.
- **Games register in `arcade/games/__init__.py`**, in spec order, so the menu order matches the spec.
- **Peekaboo is removed** (2026-11-30): you found it boring. The game, its tests and its art names (curtain, background, the four friends, its tile) are gone rather than hidden. The goodnight friend stays.
- **Feed the Monster:** food flies to the centre of the monster picture (chat Claude was asked to draw the open mouth there). Every 5th bite burps confetti. If 10 foods are already flying, a press makes the monster wiggle instead.
- **Fireworks:** the button picks the shape (round, ring, star, heart) and colours; arrows or the stick move the launcher. At most 12 rockets fly; a 13th press sets off the oldest one early (never lower than a normal burst). The boom is quieter than other sounds.
- **Bubble Pop:** popped bubbles come back on screen (lower part, away from the pointer) after half a second, instead of floating up from below. Otherwise a toddler mashing buttons emptied the screen. The pointer always stays fully on screen. Bubbles that float off the top come back from below.
- **Driving replaces Racing** (2026-11-30, from the seaside art brief). The old top-down game and its tests are removed rather than kept alongside. There are no other cars. The car drives itself on an endless road and is clamped to it; hitting an obstacle bumps, rumbles and bounces the obstacle away, and dodging one earns a small cheer. A press honks; an arrow tap glides one lane over.
- **The car is `car_rear_b`**, your pick (2026-11-30); it is one line in `arcade/games/driving/maps/seaside.toml`.
- **The menu tile for Driving is the car itself** (`assets/tile_driving.png`, made from the car art) until chat Claude draws a tile.
- **Sea on the right, grass on the left**, as in the reference: the backdrop's water shows beyond a sea wall. A soft haze hides where the drawn road ends near the horizon.
- **Game-ready art is made by `scripts/prepare_art.py`**, which also removes the faint glow every delivered sprite had around it. Re-run it after new art lands in a map folder.
- **Menu tiles show the game's name** on a pill below each tile, for grown-ups. The games themselves still have no text.
- **The menu never scrolls.** Tiles shrink as games are added so a toddler always sees every game: full size up to six games, then five per row up to ten, then six per row up to twelve. A thirteenth game would need a new layout.
- **Options and Create do nothing on their own.** They are the adult buttons: holding both for 3 seconds leaves a game, or quits from the menu. Before this, pressing them launched a game from the menu, so a controller could never quit.
- **A held stick or arrow keeps working across a game launch.** Switching scenes only restarts the adult-exit timer. An exit combo still held while the scene changes must be let go and held again, so it can never quit by accident right after a wind-down.
- **Nothing steers during the goodnight wave, tilt included.** Games are told "nothing held", so the pointer, car and launcher settle instead of gliding on, and when the wave starts each game's `settle()` stops motion already under way (such as Driving's arrow-tap lane glide). Tilt reaches games only through the same steering action, never directly.
- **Backgrounds are always flattened to solid pictures**, whatever PNG format arrives (palette PNGs with a transparent colour, RGBA), so nothing from the previous screen can show through.
- **L2 and R2 (the triggers) are fun buttons too** (2026-11-30, you asked for every button to honk in Driving). Squeezing one past halfway is one press in every game. They still never steer.
- **Quiet background music plays everywhere** (2026-11-30, at your request, at 15% volume under the sound effects): four looping instrumental tunes made with your Higgsfield account (ElevenLabs Music), about 52 credits. The menu, Feed the Monster and the dress-up game use the playful one; Fireworks, Bubble Pop and Magic Mirror the dreamy one; Driving the bouncy one; a festive one is ready for the Christmas games. The tune fades out for the goodnight wave. Each game's tune is one word in `arcade/games/__init__.py`, and the volume is one number in `arcade/music.py`.
- **24 sound channels, and a new sound takes over the oldest one when all are busy.** Every press makes a sound even when a toddler mashes two controllers in Fireworks.
- **Tilt keeps the last reading** while the pad is held still, and looks for a pad again every 2 seconds if none is connected or it disconnects.
- **Tilting the controller steers in every game, always on** (2026-11-30, because a toddler cannot use the stick yet): it drives the car, moves the Bubble Pop pointer, aims the fireworks and moves the Magic Mirror wand. A pushed stick or held arrow wins over tilt. Full steering takes 30 degrees of roll, and a pad held roughly level does not drift. Up and down is measured from however the pad is being held, so it works flat or upright. With two pads, whichever is tilted furthest steers. In Driving an arrow tap's lane change now finishes before steering resumes, because a tilted pad steers all the time and used to cancel it. A pad left lying tilted keeps steering until it is set down level. The `--tilt` flag is gone.
- **Tilt needs nothing installed.** The arcade reads the motion sensor's Linux input events itself, so the `evdev` extra (which had to compile on the Pi) is removed. The hardware checks in `scripts/pi_checks/` still use the system `python3-evdev`.
- **A fourth Pi check, `buttons.py`,** prints which controller buttons are pressed, so a real pad can confirm Options and Create before relying on the adult exit.
- **Fireworks launched near the edge curve inward as they rise**, so every burst shape shows whole. The launcher itself still reaches the edges.
- **The night sky placeholder is dark blue** (not a random colour), so fireworks read before the art arrives.
- **The Pi starts the arcade by itself** when its desktop logs in (`deploy_to_pi.sh` installs the autostart entry). Holding Options + Create for 3 s on the menu quits to the desktop for grown-ups.
- **The TV runs at 1920x1080, 60 Hz** (saved in the Pi's `~/.config/kanshi/config`). It had picked 4096x2160 at 30 Hz, which made motion choppy and cost the Pi frame rate.
- **The arcade starts with Wayland and the GLES renderer on the Pi** (`scripts/start_arcade.sh`). Measured in Driving: 61 fps, against 38 to 50 with the defaults.
- **Magic Mirror uses the webcam only while it is on screen**, and never saves or sends a picture. It needs no new software: pygame reads the camera itself. Entering the game may pause for a moment while the camera opens. With no camera, or if it is unplugged, the game carries on over a night sky.
- **All art is one generated clay-toy set** (2026-11-30), made with your Higgsfield account using the car as the style reference: the monster and its foods, the bubble, the pointer star, the goodnight bear, four backgrounds, every menu tile, and the balloon, hats and animal faces for the games still to come. It cost about 41 credits. The files in `assets/` are game-ready sizes; the full-size originals are in your Higgsfield library. A test now fails if any picture in the manifest is missing or the wrong size.
- **Shaking the controller is an input** (`SHAKE`, for the coming camera games): the motion sensor feels any jolt beyond plain gravity, and a shake of 0.35 or harder (1.0 is 1.5 g of extra jolt) reaches the game at most once every 0.35 s, with its strength. Like everything else it is ignored during the goodnight wave. The threshold is untuned until tried on a real pad.
- **Camera pictures are read and prepared on the camera's own thread** (mirrored, fitted to the screen and turned into the brightness grid, into three reused images), so the game loop only picks up finished pictures; measured on the Pi before the change (median ms per frame, step/draw/flip/total, Wayland and GLES), monster 0.3/10.1/3.5/13.8, fireworks 1.1/4.6/3.7/9.4, bubbles 0.3/2.9/3.8/7.0, driving 0.2/12.4/3.4/16.0, mirror 3.3/9.3/3.6/16.2, balloons 3.5/7.4/3.9/14.9, snowglobe 5.2/7.8/3.9/16.9, painter 4.2/5.7/3.5/13.3 and menu 0.1/6.5/3.9/10.6, with preparing one picture costing 4.7 to 12 ms of the camera games' step. The same change caches the monster's and foods' scaled pictures, draws the menu's still parts once per choice, and halves the area of the mirror wand's glow; `scripts/pi_checks/fps.py` now prints the step/draw/flip split to confirm it on the Pi.
- **The four slowest games draw fewer pixels and make fewer calls a frame** (2026-11-30). Measured on the Pi before the change (`fps.py --seconds 5 --full`, median ms, step/draw/flip/total): driving 0.3/12.9/2.9/16.2 (95th percentile 19.1), snowglobe 2.7/10.4/2.9/16.1 (17.1), fruit 2.6/9.4/2.9/15.6 (22.0), balloons 0.9/7.4/2.9/11.1 (17.1), mirror 1.0/7.9/2.9/11.7, against bubbles 6.2 and tree 8.9 in total. What was slow: alpha-blitted pixels (about 12 ns each on the Pi, clear ones included), Driving's 410 road polygons, full-screen backdrop and sprite-cache thrash (1.5 rescales a frame, 6 in Santa's Sleigh), and Snow Globe scrolling the finished frame for every shaking frame. What changed: Driving merges each stripe group's strips into one polygon per colour (about 130 calls), copies only the backdrop the ground leaves showing, keeps 400 sprite sizes, turns flyers in 10 degree steps from a bounded cache, and draws big sprites and the car as trimmed pieces (`fx.pieces`); Fruit Splash and Balloon Party trim their turned and scaled pictures to the pixels that show (`fx.trimmed`); Snow Globe trims its glass shine and shakes by drawing everything moved; glows and shadows take the screen's format. Alpha pixels a frame: driving 443k to 339k, sleigh 620k to 494k, fruit 617k to 461k, snowglobe 356k to 307k, balloons 292k to 269k. Driving's road differs from before only by edge pixels and the flyers' turn steps; the other games' frames are identical (Snow Globe's bar a few edge pixels mid-shake). Fruit Splash's step in a 5 second run is mostly its warm-up, one fruit picture made a frame for its first 4.8 s.
- **Santa's Sleigh is Driving on a new snow map** (2026-11-30, for the Christmas visit), on the menu as its own game: a sleigh, an icy road with candy-cane kerbs, gingerbread houses, snowmen, presents and penguins, and sleigh bells where the car honks. It is one map file (`arcade/games/driving/maps/snow.toml`) and one art folder, about 11 Higgsfield credits; a map can now name its own horn sound.
- **Silly Hats uses OpenCV to find faces** (2026-11-30, the one extra dependency you agreed to): a small face model (YuNet, MIT, credited in `assets/models/README.md`) runs on its own thread, about 25 ms a look on the Pi, and places a hat on up to four faces. Face positions are used for that frame only and never stored. OpenCV loads only when a camera picture arrives; if it is missing or broken, three animal friends wear the hats and every other game is unaffected. Hat placement was tuned on drawn heads, so expect to nudge it once real people have tried it (`ANCHOR_UP` and `HAT_SINK` in `arcade/games/hats.py`).
- **Bubble Pop is removed** (2026-12-06): you found it too close to Magic Mirror, which already has bubbles to pop. The game, its tests and its four pictures are gone; a spaceship game takes its place on the menu.
- **More generated art, 2026-12-06** (you asked for richer scenery): the seaside road gains palm trees, an ice cream stand and beach umbrellas; new backgrounds for Magic Mirror, Balloon Party and Silly Hats when no camera is on; and the pieces for a spaceship game and a kart-style Driving (rocket, asteroids, planets, rival cars, a surprise box, a finish arch). About 28 Higgsfield credits.
- **Music is at 30% now** (2026-12-06): at 15% you could not hear it on the TV. Two more tunes were made the same way (about 26 credits): a racing one, now on Driving, and a space one for the spaceship game.
- **Rocket Ride replaces Bubble Pop** (2026-12-06, your idea): tilt flies a rocket, presses fire star bolts at asteroids, gems fill a ring of lights for a rainbow boost, a shake is hyperspace. When the camera sees a face it appears live in the rocket's round window; otherwise a bear, elephant or duck pilots. Face tracking is the same as Silly Hats, and nothing is stored.
- **Driving and Santa's Sleigh are kart-style now** (2026-12-06, you asked for something more addictive): rows of stars to collect with a climbing run of notes, a five-star meter that sets off a Super Star burst, boost strips, three friendly rival cars to overtake, surprise boxes, a hop on any press, and a finish arch about every 40 seconds. It is an original design, and it still cannot be lost and shows no numbers. The earlier rule "no score" is kept in that sense: the meter is shapes filling up, never a count.
- **Three games show generated backdrops when no camera is on** (2026-12-06): Magic Mirror a twilight sky, Balloon Party a garden party, Silly Hats a little theatre stage.
- **None of the 2026-12-06 work has run on the Pi yet** (it was switched off): Rocket Ride, the kart features, the new backdrops and the louder music are checked on the Mac only. Run `scripts/pi_checks/fps.py --full` after the next deploy.
- **No pause after the goodnight wave.** The spec says the arcade returns to the menu, so a press there launches a game straight away. If you want the goodnight to end the session (for example, the menu ignores presses for a minute), say so; it is a small change.
