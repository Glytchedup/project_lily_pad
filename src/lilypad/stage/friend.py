"""One friend on the page: comes up, says who it is, rests, plays peekaboo, goes down.

Everything is a function of the ``now`` passed in, and the picture only ever moves by
translation. Distances are pixels *below* the resting place.
"""

from __future__ import annotations

import math

import pygame

from . import Cue, cast
from .art import StageArt

RISE_FROM = 0.05
RISE_SECONDS = 0.20
NAME_AT = 0.10
WORD_FROM, WORD_TO = 0.15, 0.45
VOICE_GAP = 0.30             # the friend's own sound, after the end of its name
BLINK_AT, BLINK_SECONDS = 3.0, 0.15
EXIT_SECONDS = 0.8
DROP_SECONDS = 0.15          # making way for the next one
DIP, DIP_SECONDS = 0.02, 0.25
PEEK_DOWN, PEEK_WAIT, PEEK_UP = 0.20, 0.40, 0.18
PEEK_EYES = 0.045            # the eye line stays this far above the lip
PEEK_OVERSHOOT = 0.012
NAME_AGAIN = 4.0             # a peek says the name again when it was last heard this long ago
ANY_PRESS_KEEPS = 2.5
SLEEPY_GAIN = 0.5


def _ease_out(u: float) -> float:
    return 1.0 - (1.0 - u) ** 3


class Friend:
    """``speaks`` / ``calls``: whether it says its name / makes its sound on arriving."""

    def __init__(self, name: str, key: str, art: StageArt, now: float, *, hold: float,
                 emit, name_seconds, voice_seconds, sleepy: bool = False,
                 speaks: bool = True, calls: bool = True, word: bool = True) -> None:
        self.name, self.key = name, key
        self.arrived_at = now
        self.sleepy = sleepy
        self._hold, self._emit = hold, emit
        self._name_seconds, self._voice_seconds = name_seconds, voice_seconds
        self._calls = calls and not sleepy
        self._art, lay = art, art.layout
        self._hero = art.heroes[name]
        self._x = lay.centre_x
        self._y = lay.crest() + cast.fit_for(name).sink * lay.h
        self._px = lay.px
        top = self._hero.rect_at(self._x, self._y).top
        self._depth = max(1, art.cover - top)            # far enough down to be out of sight
        self._peek_depth = max(0, lay.crest() - lay.px(PEEK_EYES) - (top + self._hero.eye_y))

        self._word = art.word(cast.word_for(name)) if word else None
        self._fade = (now + WORD_FROM, 0.0, now + WORD_TO, 1.0)
        self._move, self._moved_at, self._from = "rise", now, float(lay.px(RISE_FROM))
        self._exit_seconds = EXIT_SECONDS
        self._dip_at = float("-inf")
        self.sway = 0.0                                  # pixels sideways, set by the party
        self._keep_until = now + hold
        self._name_at: float | None = None               # when the name was last spoken
        self._name_due = now + NAME_AT if speaks else None
        self._voice_due = None if speaks or not self._calls else now + NAME_AT
        self._sounds_until = now                         # the end of what it has begun to say

    # ----------------------------------------------------------------- state

    @property
    def leaving(self) -> bool:
        return self._move == "exit"

    def gone(self, now: float) -> bool:
        return self.leaving and now - self._moved_at >= self._exit_seconds

    def busy(self, now: float) -> bool:
        """Its name or its own sound is being said, or is still to come."""
        return (self._name_due is not None or self._voice_due is not None
                or now < self._sounds_until)

    @property
    def ducked(self) -> bool:
        """Going down or waiting behind the bank in a game of peekaboo."""
        return self._move in ("down", "wait")

    # --------------------------------------------------------------- requests

    def come_again(self, looker: Friend, now: float) -> None:
        """It was already looking in when its key came: from where that figure stands, out of
        sight and up again, so that the press is seen to be answered. Mostly out of sight as it
        is, it only comes up."""
        self._moved_at, self._from = now, looker._offset(now)
        self._move = "dive" if 2 * self._from < self._depth else "rise"
        self.sway = looker.sway
        if looker._word is not None:                      # a sleeper has none: it comes as ever
            self._fade = (now, looker.word_alpha(now), now + 0.15, 1.0)

    def speaking_until(self, until: float) -> None:
        """Treat it as speaking until then: its own key only gets a nod, and if it was on its
        way down it comes back without a word."""
        self._sounds_until = until

    def doze(self, hold: float, now: float | None = None) -> None:
        """Sleepy from now on: eyes shut, ``hold`` after a press, no own sound still to come.
        A sound that is already sounding is left to finish. Given ``now``, it stays ``hold``
        from then, whatever was left of its stay by day."""
        if now is not None:
            self._keep_until = now + hold
        self.sleepy, self._hold = True, hold
        self._calls, self._voice_due = False, None

    def keep(self, now: float) -> None:
        """Somebody pressed something: whatever it was, do not leave on top of it."""
        self._keep_until = max(self._keep_until, now + ANY_PRESS_KEEPS)

    def repeat(self, now: float) -> None:
        """Its own key again."""
        self._keep_until = max(self._keep_until, now + self._hold)
        if self._move in ("down", "wait", "exit"):
            self._pop(now)
        elif self._move == "up":
            pass                                          # already popping: that is the answer
        elif self.sleepy or self.busy(now) or self._move in ("dive", "rise"):
            self.dip(now)
        else:
            self._go("down", now)

    def dip(self, now: float) -> None:
        """A small nod (its own key while it speaks) or bob (a palm slap)."""
        if now - self._dip_at >= DIP_SECONDS:
            self._dip_at = now

    def leave(self, now: float, seconds: float = EXIT_SECONDS) -> None:
        """Go down behind the bank, the word with it, saying nothing more."""
        if self.leaving and now + seconds >= self._moved_at + self._exit_seconds:
            return
        self._fade = (now, self.word_alpha(now), now + seconds, 0.0)
        self._go("exit", now)
        self._exit_seconds = seconds
        self._name_due = self._voice_due = None
        self._sounds_until = now

    def _go(self, move: str, now: float) -> None:
        self._from = self._offset(now)
        self._move, self._moved_at = move, now

    def _pop(self, now: float) -> None:
        if self.leaving:
            self._fade = (now, self.word_alpha(now), now + 0.15, 1.0)
        self._go("up", now)
        if self.sleepy or self.busy(now):
            return
        if self._name_at is None or now - self._name_at >= NAME_AGAIN:
            self._name_due = now
        elif self._calls:
            self._voice_due = now

    # ------------------------------------------------------------------ time

    def update(self, now: float) -> None:
        since = now - self._moved_at
        if self._move == "dive" and since >= DROP_SECONDS:
            self._go("rise", now)
            self.sway = 0.0                               # out of sight, so nobody sees it move
        elif self._move == "rise" and since >= RISE_SECONDS:
            self._go("rest", now)
        elif self._move == "down" and since >= PEEK_DOWN:
            self._go("wait", now)
        elif self._move == "wait" and since >= PEEK_WAIT:
            self._pop(now)
        elif self._move == "up" and since >= PEEK_UP:
            self._go("rest", now)
        if self._move == "rest" and now >= self._keep_until and not self.busy(now):
            self.leave(now)
        if self._name_due is not None and now >= self._name_due:
            self._name_due, self._name_at = None, now
            self._sounds_until = now + self._name_seconds(self.name)
            self._emit(Cue("name", self.name, self.key, gain=SLEEPY_GAIN if self.sleepy else 1.0))
            if self._calls:
                self._voice_due = self._sounds_until + VOICE_GAP
        if self._voice_due is not None and now >= self._voice_due:
            self._voice_due = None
            self._sounds_until = now + self._voice_seconds(self.name)
            self._emit(Cue("voice", self.name, self.key))

    def _offset(self, now: float) -> float:
        t = max(0.0, now - self._moved_at)
        if self._move == "dive":
            u = min(1.0, t / DROP_SECONDS)
            return self._from + (self._depth - self._from) * u * u
        if self._move == "rise":
            return self._from * (1.0 - _ease_out(min(1.0, t / RISE_SECONDS)))
        if self._move == "down":
            u = min(1.0, t / PEEK_DOWN)
            return self._from + (self._peek_depth - self._from) * u * u * (3 - 2 * u)
        if self._move == "wait":
            return self._from
        if self._move == "up":
            u, over = min(1.0, t / PEEK_UP), self._px(PEEK_OVERSHOOT)
            if u < 0.7:
                return self._from - (self._from + over) * _ease_out(u / 0.7)
            return -over * (1.0 - (u - 0.7) / 0.3)
        if self._move == "exit":
            u = min(1.0, t / self._exit_seconds)
            return self._from + (self._depth - self._from) * u * u
        return 0.0

    def _dip(self, now: float) -> float:
        """On top of any move, so that one that begins during a nod does not cut it off."""
        t = now - self._dip_at
        if not 0.0 <= t < DIP_SECONDS:
            return 0.0
        return self._px(DIP) * math.sin(math.pi * t / DIP_SECONDS)

    # --------------------------------------------------------------- picture

    def eyes_shut(self, now: float) -> bool:
        return (self.sleepy or self.ducked
                or 0.0 <= now - self.arrived_at - BLINK_AT < BLINK_SECONDS)

    def _at(self, now: float) -> tuple[float, float]:
        return self._x + self.sway, self._y + self._offset(now) + self._dip(now)

    def bounds(self, now: float) -> pygame.Rect:
        """The whole figure as it stands now, the part behind the bank included."""
        return self._hero.rect_at(*self._at(now))

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        self._hero.draw(surface, *self._at(now), eyes_shut=self.eyes_shut(now),
                        floor=self._art.cover, tone=tone)

    def word_alpha(self, now: float) -> float:
        t0, a0, t1, a1 = self._fade
        if now >= t1:
            return a1
        return a0 + (a1 - a0) * max(0.0, (now - t0) / (t1 - t0))

    def word(self, now: float):
        """``(sprite, alpha 0..1)`` for the bank, or None."""
        alpha = self.word_alpha(now)
        return (self._word, alpha) if self._word is not None and alpha > 0.0 else None
