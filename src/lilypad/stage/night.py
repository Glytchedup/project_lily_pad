"""Goodnight: ``day`` -> ``dusk`` -> ``goodnight`` -> ``night``, and the light that goes with it.

A stub with its final interface: it is always day, in the light the config asks for, and the
parent's combo is accepted and ignored.

The engine asks for ``grade`` every frame and repaints the page when it changes, at most twice
a second. ``engine.fall_asleep(now)`` blacks the screen; ``engine.last_friend`` is who sleeps
on the night page; ``engine.bring(..., sleepy=True)`` brings one on with its eyes shut.
"""

from __future__ import annotations

import pygame

from .art import MOON, PageGrade


class Night:
    def __init__(self, engine, cfg) -> None:
        """``cfg`` is the ``[stage]`` table (``StageConfig``)."""
        self._engine, self._cfg = engine, cfg
        self.phase = "day"
        self._day = PageGrade(night=1.0, disc=MOON) if cfg.light == "moon" else PageGrade()

    @property
    def sleepy(self) -> bool:
        """Friends come with their eyes shut, softly named and without their own sound."""
        return False

    @property
    def hold_seconds(self) -> float:
        """How long a friend stays after the last press that reached it."""
        return self._cfg.hold_seconds

    @property
    def party_blocked(self) -> bool:
        return self.phase != "day"

    @property
    def tap_gain(self) -> float:
        """How loud a key's tap is: 1.0 by day, less once keys only acknowledge."""
        return 1.0

    def grade(self, now: float) -> PageGrade:
        return self._day

    def press(self, key: str, now: float) -> bool:
        """Any key-down, before it is classified. True: acknowledge it and do nothing more."""
        return False

    def parent_keys(self, held, now: float) -> None:
        """The keys held down right now, every frame (``goodnight_combo``)."""

    def wake(self, now: float, slept: float) -> None:
        """The screen has just been woken after ``slept`` seconds."""

    def update(self, dt: float, now: float) -> None:
        """Once a frame, first of all, asleep or not."""

    def word(self, now: float):
        """``(sprite from engine.art.word, alpha 0..1)`` in place of the friend's, or None."""
        return None

    def draw_over(self, surface: pygame.Surface, now: float) -> None:
        """Last of all, on top of everything (the fade to black)."""
