"""The parent's "today's play" card, shown for a few seconds as the app exits.

SAFETY-CRITICAL: this runs on the exit path, after the parent has already held
the escape combo. It must never delay shutdown beyond its deadline, never raise,
and never trap anybody:

* ``run_summary`` returns at ``deadline`` (an absolute value of the injected
  ``clock``) or as soon as ``poll()`` is truthy, whichever comes first. Setup is
  checked against both between every unit of work, the clock is read again
  after anything that may have been slow, and the frame loop is bounded twice
  over, so the worst case is the deadline plus one small step.
* Every ``Exception`` is caught here, logged, and turned into a plain return.
* Keys are ignored. ``poll()`` exists only to keep the input grab drained and to
  report a quit/SIGTERM flag: it must return a bool (truthy = stop now) and must
  *not* hand the raw event list back, or any keypress would end the card.
* Nothing is written to disk, and the card draws no random numbers of its own
  (the animal art it shows is built from fixed seeds, as everywhere else).

This module is the loop and the staging; the picture itself is drawn once by
``effects.playcard``. The staged entrance is decoration on top of that contract:
it is driven by the same clock, costs nothing once it has settled, and a card
too short to hold it simply fades in whole.
"""

from __future__ import annotations

import logging
import math
import time

import pygame

from .effects.playcard import (ENTRANCE_SECONDS, CardBuild, Layer, animal_title, build_card,
                               format_duration, render_card)

__all__ = ["CardBuild", "Layer", "animal_title", "build_card", "format_duration", "render_card",
           "run_summary"]

log = logging.getLogger(__name__)

FPS = 30
MAX_FPS = 240
FADE_IN = 0.35      # the page comes up from black
FADE_OUT = 0.4
# A card shorter than this skips the staging: there would be no time left to read it.
STAGED_MIN = ENTRANCE_SECONDS + FADE_OUT + 1.0
# How much requested sleep beyond the budget proves the clock has stopped telling the time.
STALL_GRACE = 1.0


def _ease(p: float) -> float:
    """Ease-out cubic: quick to arrive, gentle to settle."""
    p = min(1.0, max(0.0, p))
    return 1.0 - (1.0 - p) ** 3


def _display_format(surface: pygame.Surface, *, alpha: bool) -> pygame.Surface:
    """A private copy in the display's pixel format, so later blits take the fast path."""
    try:
        return surface.convert_alpha() if alpha else surface.convert()
    except pygame.error:
        return surface.copy()


class _Arrival:
    """One layer and when it arrives. Whatever the build asked for, it is at rest
    by ``ENTRANCE_SECONDS``: bad timing data can make the entrance plain, never
    leave part of the card missing."""

    __slots__ = ("surface", "pos", "start", "end", "rise", "slide", "wipe")

    def __init__(self, layer: Layer) -> None:
        self.surface = _display_format(layer.surface, alpha=True)
        self.pos = (int(layer.pos[0]), int(layer.pos[1]))
        self.start = min(ENTRANCE_SECONDS, max(0.0, float(layer.start)))
        self.end = min(ENTRANCE_SECONDS, self.start + max(0.0, float(layer.duration)))
        self.rise, self.slide, self.wipe = int(layer.rise), int(layer.slide), bool(layer.wipe)

    def place(self, target: pygame.Surface, t: float) -> None:
        span = self.end - self.start
        e = _ease((t - self.start) / span) if span > 0 else 1.0
        surface, (x, y) = self.surface, self.pos
        if e >= 1.0:
            target.blit(surface, (x, y))
        elif self.wipe:
            width = int(surface.get_width() * e)
            if width > 0:
                target.blit(surface, (x, y), pygame.Rect(0, 0, width, surface.get_height()))
        else:
            surface.set_alpha(round(255 * e))
            try:
                target.blit(surface, (x + round(self.slide * (1.0 - e)),
                                      y + round(self.rise * (1.0 - e))))
            finally:
                # 255, never None: None switches per-pixel blending off, and the
                # layer's transparent pixels would then paint over the page.
                surface.set_alpha(255)


class _Staging:
    """Draws the card as it looks ``t`` seconds after it first appeared.

    Layers that have arrived are baked into ``page`` in draw order, so once the
    entrance is over a frame is one opaque blit and what holds on screen is
    ``CardBuild.final()``. Unstaged, the page is the finished card from the start.
    """

    def __init__(self, page: pygame.Surface, layers: tuple[_Arrival, ...] = ()) -> None:
        self.page = page
        self.layers = layers
        self.baked = 0
        self.fade_in, self.fade_out, self.lead = FADE_IN, FADE_OUT, 0.0
        self._scratch: pygame.Surface | None = None

    @classmethod
    def prepare(cls, build: CardBuild, staged: bool, halt=None) -> _Staging | None:
        """Put the build into the display's format, one layer at a time; ``None``
        the moment ``halt()`` says to stop."""
        page = _display_format(build.base, alpha=False)
        arrivals = []
        for layer in build.layers:
            if halt is not None and halt():
                return None
            if staged:
                arrivals.append(_Arrival(layer))
            else:
                page.blit(layer.surface, layer.pos)
        return cls(page, tuple(arrivals))

    def open(self, room: float, frame: float) -> None:
        """Fit the fades to the time there is, so a short card is not spent in the dark."""
        self.fade_in = min(FADE_IN, max(0.0, room) / 4)
        self.fade_out = min(FADE_OUT, max(0.0, room) / 4)
        self.lead = frame               # the first frame is already one step up from black

    def draw(self, screen: pygame.Surface, t: float, remaining: float) -> None:
        layers = self.layers
        while self.baked < len(layers) and t >= layers[self.baked].end:
            arrived = layers[self.baked]
            self.page.blit(arrived.surface, arrived.pos)
            arrived.surface = None      # it is part of the page now: let its pixels go
            self.baked += 1
        moving = [layer for layer in layers[self.baked:] if t > layer.start or t >= layer.end]
        fade = 1.0
        if self.fade_in > 0:
            fade = min(fade, (t + self.lead) / self.fade_in)
        if self.fade_out > 0:
            fade = min(fade, remaining / self.fade_out)
        if fade >= 1.0:
            if self.baked == len(layers):
                self._scratch = None    # nothing left to compose: only the page is kept
            screen.blit(self.page, (0, 0))
            for layer in moving:
                layer.place(screen, t)
            return
        frame = self.page
        if moving:
            if self._scratch is None:
                self._scratch = self.page.copy()
            frame = self._scratch
            frame.blit(self.page, (0, 0))
            for layer in moving:
                layer.place(frame, t)
        screen.fill((0, 0, 0))
        frame.set_alpha(round(255 * max(0.0, fade)))
        try:
            screen.blit(frame, (0, 0))
        finally:
            frame.set_alpha(None)       # the page is opaque: no per-pixel alpha to lose


def run_summary(screen, stats, deadline, poll, clock=time.monotonic, *,
                sleep=time.sleep, fps=FPS, root=None) -> None:
    """Show the card until ``deadline`` (absolute, on ``clock``) or until
    ``poll()`` is truthy. Never raises; never overruns by more than a frame."""
    try:
        begin = clock()
        budget = deadline - begin
        if not 0.0 < budget < math.inf:         # also false for NaN: no card without a real deadline
            return
        rate = min(MAX_FPS, max(1.0, float(fps)))
        frame = 1.0 / rate
        halted = False

        def halt() -> bool:
            nonlocal halted
            if not halted:
                try:
                    halted = clock() >= deadline or bool(poll()) or clock() >= deadline
                except Exception:       # a poll that cannot answer: leave, do not carry on blind
                    log.exception("summary card: the poll failed; continuing to exit")
                    halted = True
            return halted

        if halt():
            return
        build = build_card(screen.get_size(), stats, root, halt)
        if build is None or halt():
            return
        staging = _Staging.prepare(build, deadline - clock() >= STAGED_MIN, halt)
        del build                       # the staging holds its own copies: free the build's
        if staging is None:
            return
        # Two bounds besides the deadline, so a clock that stalls or runs backwards
        # cannot hold the exit hostage: a frame cap, and the sleep this loop has
        # itself asked for, which honest time can only exceed. Both err towards
        # leaving early.
        max_frames = int(budget * rate * 2) + 30
        slept = 0.0
        shown = None                    # the entrance is timed from the first frame drawn
        for _ in range(max_frames):
            if halt():
                return
            now = clock()               # read again: poll may have been slow
            if now >= deadline or slept >= budget + STALL_GRACE:
                return
            if shown is None:
                shown = now
                staging.open(deadline - now, frame)
            staging.draw(screen, now - shown, deadline - now)
            if clock() >= deadline:     # a slow draw must not buy itself a flip as well
                return
            pygame.display.flip()
            after = clock()
            pause = max(0.0, min(frame, frame - (after - now), deadline - after))
            slept += pause
            sleep(pause)
    except Exception:
        log.exception("summary card failed; continuing to exit")
