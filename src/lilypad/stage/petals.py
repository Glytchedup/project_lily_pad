"""Petals over a party: a few drift down the sky, and keys that bring nobody toss flowers up.

Each one is a prebuilt picture moved along a path that depends only on its age.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

PETAL_EVERY = 0.45                       # seconds between two that set out
PETAL_SECONDS = (5.0, 7.5)               # from the top of the page to the hills
MOST_PETALS = 16
DRIFT = 0.035                            # of the width, either side of its line
FADE_FROM = 0.80                         # of its way: it is gone before it meets the bank

TOSS = 6                                 # flowers a key throws
MOST_TOSSED = 24                         # in the air; a key then throws only what is left
TOSS_SECONDS = (1.1, 1.5)
TOSS_HEIGHT = (0.40, 0.62)               # of the screen's height, from the foot of the page
TOSS_SPREAD = 0.13                       # of the width, by the time it is down again
TURNS_A_SECOND = 4.0                     # pictures of a spinning petal or flower shown a second


@dataclass(frozen=True)
class _Falling:
    since: float
    seconds: float
    x: float
    reach: float                         # sideways: the drift of a petal, the throw of a flower
    height: float                        # a flower's
    colour: int
    turn: int                            # which picture it begins with

    def through(self, now: float) -> float:
        return (now - self.since) / self.seconds


class Petals:
    def __init__(self, art, rng) -> None:
        self._art, self._rng = art, rng
        self.clear()

    def clear(self) -> None:
        self._petals: list[_Falling] = []
        self._tossed: list[_Falling] = []
        self._next_at = float("-inf")

    @property
    def falling(self) -> int:
        return len(self._petals)

    @property
    def tossed(self) -> int:
        return len(self._tossed)

    def toss(self, key: str, now: float) -> None:
        """A handful of flowers from where this key's daisy grows."""
        rng, x = self._rng, self._art.layout.daisy_x(key)
        for _ in range(min(TOSS, MOST_TOSSED - len(self._tossed))):
            self._tossed.append(_Falling(
                now, rng.uniform(*TOSS_SECONDS), x, rng.uniform(-TOSS_SPREAD, TOSS_SPREAD),
                rng.uniform(*TOSS_HEIGHT), rng.randrange(len(self._art.blossoms)), rng.randrange(8)))

    def update(self, now: float, *, more: bool) -> None:
        """Once a frame; ``more``: new petals still set out."""
        self._petals = [p for p in self._petals if p.through(now) < 1.0]
        self._tossed = [f for f in self._tossed if f.through(now) < 1.0]
        if more and now >= self._next_at and len(self._petals) < MOST_PETALS:
            rng = self._rng
            self._next_at = now + PETAL_EVERY
            self._petals.append(_Falling(
                now, rng.uniform(*PETAL_SECONDS), rng.uniform(0.04, 0.96) * self._art.layout.w,
                DRIFT, 0.0, rng.randrange(len(self._art.petals)), rng.randrange(8)))

    @staticmethod
    def _picture(turning, fall: _Falling, now: float) -> pygame.Surface:
        return turning[(fall.turn + int((now - fall.since) * TURNS_A_SECOND)) % len(turning)]

    def draw_behind(self, surface: pygame.Surface, now: float, tone) -> None:
        """The petals: in the sky, behind everybody."""
        art, lay = self._art, self._art.layout
        for petal in self._petals:
            image, u = tone(self._picture(art.petals[petal.colour], petal, now)), petal.through(now)
            x = petal.x + petal.reach * lay.w * math.sin(2 * math.pi * u + petal.turn)
            y = -image.get_height() + u * art.bank_top
            image.set_alpha(round(255 * min(1.0, (1.0 - u) / (1.0 - FADE_FROM))))
            surface.blit(image, (round(x - image.get_width() / 2), round(y)))
            image.set_alpha(255)

    def draw_front(self, surface: pygame.Surface, now: float, tone) -> None:
        """The tossed flowers: up from the foot of the page and down again."""
        art, lay = self._art, self._art.layout
        for flower in self._tossed:
            image, u = tone(self._picture(art.blossoms[flower.colour], flower, now)), flower.through(now)
            x = flower.x + flower.reach * lay.w * u
            y = lay.h - 4.0 * u * (1.0 - u) * flower.height * lay.h
            surface.blit(image, (round(x - image.get_width() / 2), round(y)))
