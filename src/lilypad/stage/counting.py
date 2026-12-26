"""Digits: ducklings to count, one at a time, behind the lip of the bank.

A count takes the stage (``engine.take_stage``), then pops one duckling up every 0.8 s,
saying its number as it appears. A row on its way down is kept, and drawn, until it is out
of sight. Everything is a function of the ``now`` passed in, and the ducklings only move by
translation.
"""

from __future__ import annotations

import math

import pygame

from . import Cue, cast
from .friend import (ANY_PRESS_KEEPS, DIP, DIP_SECONDS, EXIT_SECONDS, SLEEPY_GAIN, WORD_FROM,
                     WORD_TO)

GAP = 0.8                    # from one duckling to the next
LATE = 0.1                   # a duckling later than this is timed from now, not from when it was due
STAY = 4.0                   # after the last one
POP_SECONDS, POP_OVERSHOOT = 0.18, 0.012
POP_SHOWS = 0.35             # of its height, over the lip on the first frame
_POP_TOP = 0.7               # the share of the pop spent going up; the rest settles back
HOP, HOP_SECONDS = 0.03, 0.35
SPEAKS_FOR = 0.9             # how long the narrator is taken to be busy after a number
SPACING = 0.085              # of the screen's width, between neighbours
#: Of the screen's width, from the first duckling to the last: the flat top of the painted
#: mound. Further out the lip falls away to the water, where Lily and Pip sit.
ROW_REACH = 0.50
SINK = 0.025                 # feet below the lip, deep enough for the grass to hide them
SHOULDER = 0.02              # lower still, at most, where the lip falls away under one foot
GRASS = 0.03                 # a hidden duckling's head is at least this far under the lip


def _ease_out(u: float) -> float:
    return 1.0 - (1.0 - u) ** 3


def _size(n: int) -> int:
    """Which of the duckling pictures a row of ``n`` uses: the longer, the smaller."""
    return 0 if n <= 5 else 1 if n <= 8 else 2


def _feet(sprite) -> range:
    """The columns a duckling's feet fill, counted from its anchor."""
    w, h = sprite.image.get_size()
    ink = sprite.image.subsurface((0, h - h // 10, w, h // 10)).get_bounding_rect(min_alpha=128)
    if not ink.w:                            # a damaged picture: it stands on its whole width
        ink = pygame.Rect(0, 0, w, 1)
    return range(ink.left - sprite.ax, ink.right - sprite.ax)


class _Row:
    """One count: where each duckling stands, how many are up, and whether it is going down."""

    def __init__(self, n: int, key: str, engine, sprite, feet: range, now: float) -> None:
        lay = engine.layout
        self.n, self.key, self.started = n, key, now
        self.sprite = sprite
        spacing = lay.w * min(SPACING, ROW_REACH / max(1, n - 1))
        #: (x, y of the feet at rest, how far down is out of sight, how far down it pops from)
        self.spots: list[tuple[float, float, float, float]] = []
        for i in range(n):
            x = lay.centre_x + (i - (n - 1) / 2) * spacing
            under_feet = max(lay.crest(x + column) for column in feet)
            y = min(under_feet, lay.crest(x) + SHOULDER * lay.h) + SINK * lay.h
            at = self.sprite.rect_at(x, y)
            floor = max(lay.crest(column) for column in range(at.left, at.right))
            self.spots.append((x, y, floor + GRASS * lay.h - at.top,
                               lay.crest(x) - POP_SHOWS * at.h - at.top))
        self._px = lay.px
        self.up: list[float] = []                        # when each one that is up appeared
        self.keep_until = now + (n - 1) * GAP + STAY
        self.hop_at = self.dip_at = float("-inf")
        self.left_at: float | None = None
        self._exit_seconds = 0.0
        self._left_from: list[float] = []
        self._fade = (now + WORD_FROM, 0.0, now + WORD_TO, 1.0)

    @property
    def leaving(self) -> bool:
        return self.left_at is not None

    def gone(self, now: float) -> bool:
        return self.leaving and now - self.left_at >= self._exit_seconds

    def leave(self, now: float, seconds: float) -> None:
        if self.leaving and now + seconds >= self.left_at + self._exit_seconds:
            return
        self._left_from = [self._offset(i, now) for i in range(len(self.up))]
        self._fade = (now, self.word_alpha(now), now + seconds, 0.0)
        self.left_at, self._exit_seconds = now, seconds

    def word_alpha(self, now: float) -> float:
        t0, a0, t1, a1 = self._fade
        if now >= t1:
            return a1
        return a0 + (a1 - a0) * max(0.0, (now - t0) / (t1 - t0))

    def _offset(self, i: int, now: float) -> float:
        """Pixels below the resting place."""
        _, _, depth, pops_from = self.spots[i]
        if self.leaving:
            u = min(1.0, max(0.0, now - self.left_at) / self._exit_seconds)
            return self._left_from[i] + (depth - self._left_from[i]) * u * u
        over = self._px(POP_OVERSHOOT)
        u = min(1.0, max(0.0, now - self.up[i]) / POP_SECONDS)
        if u < _POP_TOP:
            offset = pops_from - (pops_from + over) * _ease_out(u / _POP_TOP)
        else:
            offset = -over * (1.0 - u) / (1.0 - _POP_TOP)
        if 0.0 <= (t := now - self.dip_at) < DIP_SECONDS:
            offset += self._px(DIP) * math.sin(math.pi * t / DIP_SECONDS)
        if self.up[i] <= self.hop_at and 0.0 <= (t := now - self.hop_at) < HOP_SECONDS:
            offset -= self._px(HOP) * math.sin(math.pi * t / HOP_SECONDS)
        return offset

    def rects(self, now: float) -> list[pygame.Rect]:
        """Each duckling that is up, hidden part and all."""
        return [self.sprite.rect_at(x, y + self._offset(i, now))
                for i, (x, y, *_) in enumerate(self.spots[:len(self.up)])]


class Counting:
    def __init__(self, engine) -> None:
        self._engine = engine
        self._rows: list[_Row] = []                      # oldest first; only the last may be up
        self._feet = [_feet(sprite) for sprite in engine.art.ducklings]
        self._quiet_at = float("-inf")                   # when the last number has been said

    @property
    def active(self) -> bool:
        """Ducklings are on the page, those on their way down included."""
        return bool(self._rows)

    def in_view(self, now: float) -> int:
        """How many rows are on the page, those on their way down included."""
        return sum(not row.gone(now) for row in self._rows)

    @property
    def _standing(self) -> _Row | None:
        return self._rows[-1] if self._rows and not self._rows[-1].leaving else None

    def press(self, n: int, key: str, now: float) -> bool:
        """Digit ``n`` (1 to 10) was poked. True if the ducklings answered."""
        row = self._standing
        if row is not None and row.n == n:
            self._again(row, now)
            return True
        if not self._engine.may_replace(now):
            return False
        self._engine.take_stage(now)                     # first: it sends away what is there
        size = _size(n)
        self._rows.append(_Row(n, key, self._engine, self._engine.art.ducklings[size],
                               self._feet[size], now))
        return True

    def _again(self, row: _Row, now: float) -> None:
        """The same digit: they all hop, and the last number is said again."""
        row.keep_until = max(row.keep_until, now + STAY)
        if now - row.hop_at >= HOP_SECONDS:
            row.hop_at = now
        if len(row.up) == row.n and now >= self._quiet_at:
            self._say(row, now)

    def _say(self, row: _Row, now: float) -> None:
        """The number of ducklings now up, with the ending if that is all of them."""
        count = len(row.up)
        gain = SLEEPY_GAIN if self._engine.night.sleepy else 1.0
        self._engine.emit(Cue("count", "final" if count == row.n else "", row.key, count, gain))
        self._quiet_at = now + SPEAKS_FOR

    def keep(self, now: float) -> None:
        """Some key was pressed: stay at least another 2.5 s."""
        if (row := self._standing) is not None:
            row.keep_until = max(row.keep_until, now + ANY_PRESS_KEEPS)

    def dip(self, now: float) -> None:
        """A palm slap: one small bob."""
        row = self._standing
        if row is not None and now - row.dip_at >= DIP_SECONDS:
            row.dip_at = now

    def leave(self, now: float, seconds: float) -> None:
        """Drop behind the bank over ``seconds``, saying nothing more."""
        for row in self._rows:
            row.leave(now, seconds)

    def clear(self) -> None:
        """Off the page at once (the screen is going to sleep)."""
        self._rows.clear()
        self._quiet_at = float("-inf")

    def keep_newest(self) -> None:
        """Rows that were making way for the newest one are off the page at once."""
        del self._rows[:-1]

    def update(self, now: float) -> None:
        """Once a frame, before drawing."""
        if (row := self._standing) is not None:
            due = row.up[-1] + GAP if row.up else row.started
            if len(row.up) < row.n and now >= due:
                # After a stall the rest still come one at a time, each number heard.
                came = due if now - due < LATE else now
                row.up.append(came)
                row.keep_until = max(row.keep_until, came + STAY)
                self._say(row, now)
            elif len(row.up) == row.n and now >= row.keep_until:
                row.leave(now, EXIT_SECONDS)
        self._rows = [row for row in self._rows if not row.gone(now)]

    def bounds(self, now: float) -> pygame.Rect | None:
        """Everything it is about to draw; the bank is laid over this again afterwards."""
        rects = [rect for row in self._rows for rect in row.rects(now)]
        return rects[0].unionall(rects[1:]) if rects else None

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        """Draw the row, each picture through ``tone(image)``."""
        drawn = []
        for row in self._rows:
            for rect in row.rects(now):
                surface.blit(tone(row.sprite.image), rect)
                drawn.append(rect)
        # The engine lays the bank back only down to ``art.cover``, the lip's lowest point
        # under a friend. Out towards the ends of a row it falls further, so the rest of the
        # bank goes back here.
        art = self._engine.art
        below = pygame.Rect(0, art.cover, self._engine.size[0], self._engine.size[1] - art.cover)
        for rect in drawn:
            if (part := rect.clip(below)).h:
                surface.blit(art.bank, part, part.move(0, -art.bank_top))

    def word(self, now: float):
        """``(sprite from engine.art.word, alpha 0..1)`` or None."""
        if not self._engine.show_word:
            return None
        for row in reversed(self._rows):
            if row.up and (alpha := row.word_alpha(now)) > 0.0:
                return self._engine.art.word(cast.NUMBER_WORDS[len(row.up) - 1]), alpha
        return None
