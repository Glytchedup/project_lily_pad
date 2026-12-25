"""Digits: ducklings to count, one at a time, behind the lip of the bank.

A stub with its final interface: a digit is acknowledged (daisy and tap) and nothing else.

To bring the ducklings on, ``press`` calls ``engine.take_stage(now)`` (which drops whoever is
there, hushes them and restarts the half-second rule) and returns True. Sounds go through
``engine.emit(Cue("count", key=key, n=i))``, with ``name="final"`` on the last. The pictures
are ``engine.art.ducklings`` (up to five, more than five), the row stands on
``engine.layout.crest(x)``, and the words are ``engine.art.word("one")`` and so on.
"""

from __future__ import annotations

import pygame


class Counting:
    def __init__(self, engine) -> None:
        self._engine = engine

    @property
    def active(self) -> bool:
        """Ducklings are on the page, those on their way down included."""
        return False

    def press(self, n: int, key: str, now: float) -> bool:
        """Digit ``n`` (1 to 10) was poked. True if the ducklings answered."""
        return False

    def keep(self, now: float) -> None:
        """Some key was pressed: stay at least another 2.5 s."""

    def dip(self, now: float) -> None:
        """A palm slap: one small bob."""

    def leave(self, now: float, seconds: float) -> None:
        """Drop behind the bank over ``seconds``, saying nothing more."""

    def clear(self) -> None:
        """Off the page at once (the screen is going to sleep)."""

    def update(self, now: float) -> None:
        """Once a frame, before drawing."""

    def bounds(self, now: float) -> pygame.Rect | None:
        """Everything it is about to draw; the bank is laid over this again afterwards."""
        return None

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        """Draw the row, each picture through ``tone(image)``."""

    def word(self, now: float):
        """``(sprite from engine.art.word, alpha 0..1)`` or None."""
        return None
