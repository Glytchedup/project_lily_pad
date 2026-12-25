"""Keyboard lights for the stage: a steady dim cream.

A stub with its final interface: the glow of a pressed key, the friend's key and the dimming
at night come from ``follow``, which hears the same cues as the audio engine.
"""

from __future__ import annotations

from .base import LightingEngine
from .keymap import COLS, ROWS

CREAM = (70, 60, 44)


class StageLighting(LightingEngine):
    def __init__(self, backend, fps: int = 30, brightness: float = 0.9) -> None:
        super().__init__(backend, fps=fps, brightness=brightness, mirror_animals=False)

    def follow(self, cues, engine, now: float) -> None:
        """The cues of this frame, with the stage they came from (``friend_key``, ``phase``)."""

    def key_pressed(self, name: str, now: float) -> None:
        """Every raw key-down, modifiers and unmapped keys included."""

    def set_mash(self, on: bool) -> None:
        """Never: the page has no strobe."""

    def render(self, now: float):
        """This frame's 6 x 22 grid."""
        return [[CREAM] * COLS for _ in range(ROWS)]

    def tick(self, now: float) -> None:
        if self._sleep or now - self._last_frame < self.frame_interval:
            return
        self._last_frame = now
        self.backend.apply(self.render(now))
