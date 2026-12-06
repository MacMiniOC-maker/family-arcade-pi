"""Quiet background music: one looping tune at a time, under the sound effects.

Tunes are `assets/music/<name>.mp3`. They are streamed from disk, so they cost almost nothing
to play. A missing file or a machine with no sound simply plays nothing.
"""

from __future__ import annotations

from pathlib import Path

import pygame

VOLUME = 0.3  # the owner's choice: 0.15 could not be heard on the TV
FADE_MS = 1200  # tunes ease in and out, so a change of game never cuts or jumps


class Music:
    def __init__(self, folder: Path, enabled: bool = True) -> None:
        self.folder = Path(folder)
        self.available = enabled and pygame.mixer.get_init() is not None
        self.track: str | None = None  # the tune playing now (or wanted, when there is no sound)

    def play(self, track: str) -> None:
        """Loop this tune. Asking again for the tune already playing changes nothing."""
        if track == self.track:
            return
        self.track = track
        if not self.available:
            return
        try:
            pygame.mixer.music.load(str(self.folder / f"{track}.mp3"))
            pygame.mixer.music.set_volume(VOLUME)
            pygame.mixer.music.play(loops=-1, fade_ms=FADE_MS)
        except (pygame.error, OSError):
            pygame.mixer.music.stop()  # a tune that will not load must not leave the old one on

    def stop(self) -> None:
        """Fade to silence (the goodnight wave)."""
        self.track = None
        if self.available:
            pygame.mixer.music.fadeout(FADE_MS)
