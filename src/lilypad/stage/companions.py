"""Lily and Pip, watching from their pads. At rest they only blink; keys and slaps get a small
answer. The party and the night drive them through the same few calls."""

from __future__ import annotations

import math
import random

import pygame

from .art import StageArt

HOP_HEIGHT, HOP_SECONDS = 0.15, 0.5
SMALL_HOP = 0.05
LEAN, LEAN_SECONDS = 0.02, 0.4           # of the screen's width
DUCK, DUCK_SECONDS = 0.025, 0.35
WAVE_SECONDS = 1.2
HAPPY_SECONDS = 1.0
BLINK_SECONDS = 0.15
BLINK_EVERY = (4.0, 9.0)
_NEVER = float("-inf")


class Companions:
    def __init__(self, art: StageArt, rng: random.Random) -> None:
        self._art, self._rng = art, rng
        #: Both with their eyes shut (goodnight).
        self.asleep = False
        self._blink_at = _NEVER
        self.clear()

    def clear(self) -> None:
        self._hop = (_NEVER, 1.0, 0.0)           # started, seconds, height
        self._lean = (_NEVER, 0.0)
        self._duck_at = _NEVER
        self._pip_pose: tuple[str, float] = ("idle", _NEVER)
        self._lily_pose: tuple[str, float] = ("tummy", _NEVER)

    # --------------------------------------------------------------- requests

    def hop(self, now: float, height: float = HOP_HEIGHT, seconds: float = HOP_SECONDS) -> bool:
        """Pip hops (height in screen heights). One higher than the hop he is in takes over
        from where he is; any other is refused (False) while he is in the air."""
        started, lasting, top = self._hop
        if now < started + lasting and height <= top:
            return False
        # Joined on the way up, at the point of the new hop where he already is.
        joined = (1.0 - math.sqrt(1.0 - self._airborne(now) / height)) / 2.0
        self._hop = (now - joined * seconds, seconds, height)
        return True

    def lean(self, side: int, now: float) -> None:
        """Pip leans left (-1) or right (1), and back."""
        if now - self._lean[0] >= LEAN_SECONDS:
            self._lean = (now, side)

    def duck(self, now: float) -> None:
        if now - self._duck_at >= DUCK_SECONDS:
            self._duck_at = now

    def wave(self, now: float) -> None:
        self.lily_pose("wave", now + WAVE_SECONDS)

    def happy(self, now: float) -> None:
        """Pip's smiling, eyes-closed face."""
        self.pip_pose("blink", now + HAPPY_SECONDS)

    def pip_pose(self, pose: str, until: float) -> None:
        self._pip_pose = (pose, until)

    def lily_pose(self, pose: str, until: float) -> None:
        self._lily_pose = (pose, until)

    @property
    def pip_asked(self) -> tuple[str, float]:
        """The pose Pip was last asked to hold, and until when."""
        return self._pip_pose

    @property
    def lily_asked(self) -> tuple[str, float]:
        """The pose Lily was last asked to hold, and until when."""
        return self._lily_pose

    # ------------------------------------------------------------------ time

    def update(self, now: float) -> None:
        if now >= self._blink_at + BLINK_SECONDS:
            self._blink_at = now + self._rng.uniform(*BLINK_EVERY)

    def _airborne(self, now: float) -> float:
        started, seconds, height = self._hop
        u = (now - started) / seconds
        return 4.0 * height * u * (1.0 - u) if 0.0 < u < 1.0 else 0.0

    def _pip(self, now: float) -> str:
        if self.asleep:
            return "blink"
        if now < self._hop[0] + self._hop[1]:
            return "cheer"
        if now < self._pip_pose[1]:
            return self._pip_pose[0]
        if now - self._duck_at < DUCK_SECONDS or 0.0 <= now - self._blink_at < BLINK_SECONDS:
            return "blink"
        return "idle"

    def _lily(self, now: float) -> str:
        if self.asleep:
            return "sit_blink"
        return self._lily_pose[0] if now < self._lily_pose[1] else "tummy"

    # --------------------------------------------------------------- picture

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        art, lay = self._art, self._art.layout
        pad = tone(art.pad.image)
        if art.lily:
            x, y = lay.lily_at
            surface.blit(pad, art.pad.rect_at(x, lay.pad_bottom))
            lily = art.lily[self._lily(now)]
            surface.blit(tone(lily.image), lily.rect_at(x, y))
        x, y = lay.pip_at
        surface.blit(pad, art.pad.rect_at(x, lay.pad_bottom))
        y -= self._airborne(now) * lay.h
        if (t := now - self._lean[0]) < LEAN_SECONDS:
            x += self._lean[1] * LEAN * lay.w * math.sin(math.pi * t / LEAN_SECONDS)
        if (t := now - self._duck_at) < DUCK_SECONDS:
            y += DUCK * lay.h * math.sin(math.pi * t / DUCK_SECONDS)
        pip = art.pip[self._pip(now)]
        surface.blit(tone(pip.image), pip.rect_at(x, y))
