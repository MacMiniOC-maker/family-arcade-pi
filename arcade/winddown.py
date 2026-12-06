"""Session timer: play, dim the screen, wave goodnight, then done."""

import enum

DIM_SECONDS = 20.0
WAVE_SECONDS = 4.0
MAX_DIM = 0.8


class Phase(enum.Enum):
    PLAYING = enum.auto()
    DIMMING = enum.auto()
    WAVING = enum.auto()
    DONE = enum.auto()


class WindDown:
    def __init__(self, minutes: float) -> None:
        self._limit = minutes * 60.0
        self.elapsed = 0.0

    def update(self, dt: float) -> None:
        self.elapsed += dt

    @property
    def phase(self) -> Phase:
        over = self.elapsed - self._limit
        if over < 0:
            return Phase.PLAYING
        if over < DIM_SECONDS:
            return Phase.DIMMING
        if over < DIM_SECONDS + WAVE_SECONDS:
            return Phase.WAVING
        return Phase.DONE

    @property
    def dim(self) -> float:
        over = self.elapsed - self._limit
        return MAX_DIM * min(max(over / DIM_SECONDS, 0.0), 1.0)

    @property
    def wave_t(self) -> float:
        over = self.elapsed - self._limit - DIM_SECONDS
        return min(max(over / WAVE_SECONDS, 0.0), 1.0)
