"""The parent's "today's play" card, shown for a few seconds as the app exits.

SAFETY-CRITICAL: this runs on the exit path, after the parent has already held
the escape combo. It must never delay shutdown beyond its deadline, never raise,
and never trap anybody:

* ``run_summary`` returns at ``deadline`` (an absolute value of the injected
  ``clock``) or as soon as ``poll()`` is truthy, whichever comes first. Setup is
  checked against both between every unit of work, and the frame loop is capped,
  so the worst case is the deadline plus one small step.
* Every ``Exception`` is caught here, logged, and turned into a plain return.
* Keys are ignored. ``poll()`` exists only to keep the input grab drained and to
  report a quit/SIGTERM flag: it must return a bool (truthy = stop now) and must
  *not* hand the raw event list back, or any keypress would end the card.
* Nothing is written to disk and no randomness is used.

This module is the loop and the staging; the picture itself is drawn once by
``effects.playcard``. The staged entrance is decoration on top of that contract:
it is driven by the same clock, costs nothing once it has settled, and a card
too short to hold it simply fades in whole.
"""

from __future__ import annotations

import logging
import time

import pygame

from .effects.playcard import (ENTRANCE_SECONDS, CardBuild, Layer, animal_title, build_card,
                               format_duration, render_card)

__all__ = ["CardBuild", "Layer", "animal_title", "build_card", "format_duration", "render_card",
           "run_summary"]

log = logging.getLogger(__name__)

FPS = 30
FADE_IN = 0.35      # the page comes up from black
FADE_OUT = 0.4
# A card shorter than this skips the staging: there would be no time left to read it.
STAGED_MIN = ENTRANCE_SECONDS + FADE_OUT + 1.0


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
            target.blit(surface, (x + round(self.slide * (1.0 - e)),
                                  y + round(self.rise * (1.0 - e))))
            surface.set_alpha(None)


class _Staging:
    """Draws the card as it looks ``t`` seconds after it first appeared.

    Layers that have arrived are baked into ``page`` in draw order, so once the
    entrance is over a frame is one opaque blit and what holds on screen is
    ``CardBuild.final()``. Unstaged, the page is the finished card from the start.
    """

    def __init__(self, build: CardBuild, staged: bool) -> None:
        if staged:
            self.page = _display_format(build.base, alpha=False)
            self.layers = tuple(_Arrival(layer) for layer in build.layers)
        else:
            self.page = _display_format(build.final(), alpha=False)
            self.layers = ()
        self.baked = 0
        self._scratch: pygame.Surface | None = None

    def draw(self, screen: pygame.Surface, t: float, remaining: float) -> None:
        layers = self.layers
        while self.baked < len(layers) and t >= layers[self.baked].end:
            arrived = layers[self.baked]
            self.page.blit(arrived.surface, arrived.pos)
            self.baked += 1
        moving = [layer for layer in layers[self.baked:] if t > layer.start]
        fade = min(1.0, t / FADE_IN, remaining / FADE_OUT)
        if fade >= 1.0:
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
        screen.blit(frame, (0, 0))
        frame.set_alpha(None)


def run_summary(screen, stats, deadline, poll, clock=time.monotonic, *,
                sleep=time.sleep, fps=FPS, root=None) -> None:
    """Show the card until ``deadline`` (absolute, on ``clock``) or until
    ``poll()`` is truthy. Never raises; never overruns by more than a frame."""
    try:
        begin = clock()
        frame = 1.0 / max(1, fps)
        halted = False

        def halt() -> bool:
            nonlocal halted
            halted = halted or clock() >= deadline or bool(poll())
            return halted

        if halt():
            return
        build = build_card(screen.get_size(), stats, root, halt)
        if build is None or halt():
            return
        staging = _Staging(build, staged=deadline - clock() >= STAGED_MIN)
        # A stalled clock must not hold the exit hostage.
        max_frames = int(max(0.0, deadline - begin) * fps * 2) + 30
        shown = None                    # the entrance is timed from the first frame drawn
        for _ in range(max_frames):
            now = clock()
            if now >= deadline or poll():
                return
            if shown is None:
                shown = now
            staging.draw(screen, now - shown, deadline - now)
            pygame.display.flip()
            after = clock()
            sleep(max(0.0, min(frame, frame - (after - now), deadline - after)))
    except Exception:
        log.exception("summary card failed; continuing to exit")
