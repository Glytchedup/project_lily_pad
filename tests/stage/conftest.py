"""A stand-in for the main loop around the real stage, and pixel helpers.

``Rig`` does, frame by frame, what ``main()`` does with the stage: raw keys through the real
``KeyMapper``, then the ``runtime`` steps. Time is the frame count, so a script always runs the
same way.
"""

from __future__ import annotations

import contextlib
import dataclasses
import random
from pathlib import Path

import pygame
import pytest

from lilypad.config import load
from lilypad.input.base import KeyEvent
from lilypad.input.mapper import KeyMapper
from lilypad.stage import cast, runtime

REPO = Path(__file__).resolve().parents[2]
ASSETS = REPO / "src" / "lilypad" / "assets"
FULL = (1920, 1080)
SMALL = (640, 360)
DT = 1 / 60
FRAME_SLACK = 2 * DT                     # one frame to be heard of, one to be acted on
TAP_HELD = 0.08
COMBO = ("LEFTSHIFT", "RIGHTSHIFT", "ENTER")
#: The key that brings each friend, asked of the public lookup.
KEYS = {cast.friend_for_key(key): key
        for key in [f"F{n}" for n in range(7, 13)] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]}


def stage_config(**changes):
    """The shipped config with changes to its [stage] table (``sleep_timeout``: to [display]).

    Play never winds down by itself unless a test asks for it, so that a long test of
    something else does not drift into the evening.
    """
    cfg = load(REPO / "config.toml")
    display = {k: changes.pop(k) for k in ("sleep_timeout",) if k in changes}
    stage = {"wind_down_minutes": 0.0, **changes}
    return dataclasses.replace(cfg, stage=dataclasses.replace(cfg.stage, **stage),
                               display=dataclasses.replace(cfg.display, **display))


def make_audio():
    with contextlib.chdir(REPO):         # the dev build writes its cues under ./assets
        return runtime.build_audio(stage_config())


class Rig:
    def __init__(self, audio, size=SMALL, *, root=ASSETS, cfg=None, seed=319,
                 name_seconds=None, voice_seconds=None):
        self.cfg = cfg or stage_config()
        self.size = self.w, self.h = size
        self.audio = audio
        self.engine = runtime.build_engine(size, self.cfg, root=root, rng=random.Random(seed))
        runtime.connect(self.engine, audio)
        if name_seconds is not None:
            self.engine.name_seconds = lambda name: name_seconds
        if voice_seconds is not None:
            self.engine.voice_seconds = lambda name: voice_seconds
        self.mapper = KeyMapper(chord_window=self.cfg.effects.chord_window)
        self.screen = pygame.Surface(size).convert()
        self.frame = 0
        self.cues = []                   # (time, Cue)
        self.met = []                    # (name, time) from on_animal
        self.held = set()
        self._queue = []                 # (time, key, pressed)
        self.engine.on_animal = lambda name, now: self.met.append((name, now))

    # ------------------------------------------------------------------ time

    @property
    def now(self):
        return 100.0 + self.frame * DT

    def step(self):
        now, engine = self.now, self.engine
        self._queue.sort(key=lambda event: event[0])
        while self._queue and self._queue[0][0] <= now + 1e-9:
            _, key, pressed = self._queue.pop(0)
            (self.held.add if pressed else self.held.discard)(key)
            if pressed:
                engine.wake(now)
                engine.attract_key(key)
            for action in self.mapper.feed(KeyEvent(key, pressed, now)):
                self._spawn(action, now)
        for action in self.mapper.poll_holds(now):
            self._spawn(action, now)
        runtime.before_update(engine, self.audio, frozenset(self.held), now)
        engine.update(DT, now)
        self.cues += [(now, c) for c in runtime.after_update(engine, self.audio, None, now)]
        self.frame += 1

    def _spawn(self, action, now):
        self.engine.spawn(action, now)
        self.cues += [(now, c) for c in runtime.after_spawn(self.engine, self.audio, None, now)]

    def run(self, seconds, every=None):
        for _ in range(round(seconds / DT)):
            self.step()
            if every is not None:
                every()

    def run_until(self, done, limit):
        """Step until ``done()``; the seconds it took, or a failure after ``limit``."""
        start = self.now
        while not done():
            assert self.now - start < limit, f"not after {limit} s"
            self.step()
        return self.now - start

    # ------------------------------------------------------------------ keys

    def tap(self, *keys, apart=0.0, after=0.0, held=TAP_HELD):
        """Queue keys to go down ``after`` seconds from now, ``apart`` between them."""
        for i, key in enumerate(keys):
            at = self.now + after + i * apart
            self._queue += [(at, key, True), (at + held, key, False)]

    def poke(self, key):
        """Press a key and run the one frame that answers it. Returns its time."""
        at = self.now
        self.tap(key)
        self.step()
        return at

    def combo(self, seconds=2.2):
        self.tap(*COMBO, held=seconds)
        self.run(seconds + 0.1)

    def clear_page(self):
        """Wait until nobody is on the page and the daisies have folded."""
        self.run(1.6)
        self.run_until(lambda: not self.engine.subjects(), 20.0)
        self.run(0.5)

    # -------------------------------------------------------------- what is seen

    def draw(self):
        self.engine.draw(self.screen)
        return self.screen.copy()

    def heard(self, since=0.0):
        return [(t, c) for t, c in self.cues if t >= since]

    def kinds(self, since=0.0):
        return [c.kind for _, c in self.heard(since)]


# ------------------------------------------------------------------ pixels

def companion_zones(size):
    """Where Lily and Pip sit, from the layout table of the spec."""
    w, h = size
    return (pygame.Rect(0, round(0.60 * h), round(0.195 * w), h - round(0.60 * h)),
            pygame.Rect(round(0.805 * w), round(0.68 * h), w - round(0.805 * w), h - round(0.68 * h)))


def without_companions(frame):
    out = frame.copy()
    for zone in companion_zones(out.get_size()):
        out.fill((0, 0, 0), zone)
    return out


def raw(frame):
    return pygame.image.tobytes(frame, "RGB")


def changed(a, b, area=None, threshold=10):
    """Mask of the pixels of ``a`` that differ from ``b``, inside ``area``."""
    same = pygame.mask.from_threshold(a, (0, 0, 0), (threshold,) * 3 + (255,), b)
    same.invert()
    if area is None:
        return same
    keep = pygame.mask.Mask(same.get_size())
    keep.draw(pygame.mask.Mask(area.size, fill=True), area.topleft)
    return same.overlap_mask(keep, (0, 0))


def bbox(mask):
    rects = mask.get_bounding_rects()
    return rects[0].unionall(rects[1:]) if rects else None


@pytest.fixture(scope="module")
def audio(_pygame_headless):
    device = make_audio()
    yield device
    pygame.mixer.set_reserved(0)         # not closed: that would stop the mixer for later modules
