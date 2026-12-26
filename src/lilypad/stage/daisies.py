"""The daisies along the foot of the page: every key press opens its own, whatever else happens."""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from .art import DAISY_STEPS, StageArt

OPEN_SECONDS = 0.12
STAY_SECONDS = 1.2
MAX_OPEN = 8
_STEP = OPEN_SECONDS / len(DAISY_STEPS)


@dataclass
class _Daisy:
    opened_at: float
    fold_at: float
    held: bool = False


class Daisies:
    def __init__(self, art: StageArt) -> None:
        self._art = art
        self._open: dict[str, _Daisy] = {}      # oldest press first

    def press(self, key: str, now: float, stay: float = STAY_SECONDS) -> None:
        """Open this key's daisy. One that is already open closes a little and opens again."""
        again = self._open.pop(key, None)
        start = now if again is None or now >= again.fold_at else now - _STEP
        self._open[key] = _Daisy(start, now + stay)
        up = [d for d in self._open.values() if now < d.fold_at]
        for daisy in up[:-MAX_OPEN]:
            daisy.fold_at, daisy.held = now, False

    def hold(self, key: str, on: bool, now: float) -> None:
        """Keep a held key's daisy open; let it fold when the key comes up."""
        daisy = self._open.get(key)
        if daisy is None or daisy.held == on or now >= daisy.fold_at:
            return
        daisy.held = on
        daisy.fold_at = float("inf") if on else max(now, daisy.opened_at + STAY_SECONDS)

    def is_open(self, key: str) -> bool:
        """This key's daisy is on the page, open, opening or folding."""
        return key in self._open

    def clear(self) -> None:
        self._open.clear()

    def __len__(self) -> int:
        return len(self._open)

    def update(self, now: float) -> None:
        for key in [k for k, d in self._open.items() if now >= d.fold_at + OPEN_SECONDS]:
            del self._open[key]

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        lay, last = self._art.layout, len(DAISY_STEPS) - 1
        for key, daisy in self._open.items():
            step = min(last, int((now - daisy.opened_at) / _STEP))
            if now >= daisy.fold_at:
                step = min(step, last - int((now - daisy.fold_at) / _STEP))
            if step < 0:
                continue
            bloom = self._art.daisies[lay.daisy_colour(key, len(self._art.daisies))][step]
            surface.blit(tone(bloom.image), bloom.rect_at(lay.daisy_x(key), lay.daisy_foot))
