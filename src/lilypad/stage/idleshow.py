"""The idle show: with nobody at the keys, the friends cross the page and look in, one by one.

It is the stage's form of the pond's running animals, and calm: one thing to look at at a time,
slow and mostly silent. Nothing in it is a subject. No key waits for it, nobody in it counts as
met, and the first key sends it behind the bank. The engine says when it may run
(``Night.show_time``); everything else follows from ``now`` and the engine's seeded ``rng``.
"""

from __future__ import annotations

import logging
import math

import pygame

from ..effects.animals import GAITS
from . import Cue, cast
from .friend import DROP_SECONDS, Friend
from .party import KEY_OF

log = logging.getLogger(__name__)

#: Seconds from one edge of the page to the other.
CROSS_SECONDS = {"walk": 14.0, "hop": 14.0, "fly": 12.0}
NEXT_AT = 2 / 3               # of its way: then the next one sets out
MOST_CROSSING = 2
PEEK_AFTER = 4                # crossings in a row; whoever is next then looks in instead
PEEK_SECONDS = 5.0            # before it sinks again
BREATH = 1.5                  # an empty page between a crosser and a peeker
FIRST_BREATH = 0.5            # and before the first of a show, or after a friend she called

# From one foot's plant to the next. A pose is held while the picture glides on, so a longer step
# has a short-legged friend skate and a much shorter one has it scurry.
STEP_SECONDS = 0.35
STRIDE_EASE = 0.5             # how much a walker slows at each plant
BOB = 0.006                   # these heights are all shares of the screen's
HOP_SECONDS = 1.0
HOP_GROUND = 0.30             # the share of a hop spent on the ground, gathering itself
HOP_HEIGHT = 0.075
FLAP_SECONDS = 0.5
WAVE, WAVE_SECONDS = 0.02, 5.0
SKY = 0.03                    # clear page above a flyer at the top of its wave
SINK = 0.018                  # feet below the lip, for the grass to hide them
#: Left and right of the bank its lip falls away to the water. The way across goes on along the
#: painted far shore, which is where the lip begins to fall.
SHORE = 0.710
LEVEL_OVER = 0.10             # the way is levelled over this much of the width: about one figure

CALL_GAIN = 0.35
CALL_EVERY = 45.0
CALL_FROM, CALL_TO = 1.0, 2.5 # into a figure's time on the page


def _levelled(ground: list[float], reach: int) -> list[float]:
    """The running mean over ``reach`` columns either side: a figure is wider than a tuft."""
    sums = [0.0]
    for y in ground:
        sums.append(sums[-1] + y)
    last = len(ground)
    return [(sums[min(last, x + reach + 1)] - sums[max(0, x - reach)])
            / (min(last, x + reach + 1) - max(0, x - reach)) for x in range(last)]


class _Crosser:
    """One small friend on its way across, left to right: the way its picture faces."""

    def __init__(self, name: str, art, way: tuple[float, ...], now: float) -> None:
        lay = art.layout
        self.name, self.key, self.started = name, KEY_OF[name], now
        self._art, self._way = art, way
        self._idle, self._step = art.small(name, "idle"), art.small(name, "step")
        self._w, self._h = self._idle.get_size()
        gait = GAITS.get(name, "walk")
        self._gait = gait if gait in CROSS_SECONDS else "walk"
        self._seconds = CROSS_SECONDS[self._gait]
        self._high = lay.px(SKY + WAVE) + self._h        # the feet of a flyer, mid-wave
        self._left_at: float | None = None

    @property
    def leaving(self) -> bool:
        return self._left_at is not None

    def gone(self, now: float) -> bool:
        if self._left_at is not None:
            return now - self._left_at >= DROP_SECONDS
        return now - self.started >= self._seconds

    def leave(self, now: float) -> None:
        """Drop out of sight where it is."""
        if self._left_at is None:
            self._left_at = now

    def through(self, now: float) -> float:
        """How much of the way is behind it."""
        return (now - self.started) / self._seconds

    def _moving(self, age: float) -> tuple[float, float, bool]:
        """``(share of the way, height above the ground in pixels, shows its step picture)``."""
        px = self._art.layout.h
        if self._gait == "hop":
            n, into = divmod(age / HOP_SECONDS, 1.0)
            air = max(0.0, (into - HOP_GROUND) / (1.0 - HOP_GROUND))
            hops = self._seconds / HOP_SECONDS
            return (n + air) / hops, px * HOP_HEIGHT * math.sin(math.pi * air), air > 0.0
        if self._gait == "fly":
            wave = px * WAVE * math.sin(2 * math.pi * age / WAVE_SECONDS)
            return age / self._seconds, wave, int(age / FLAP_SECONDS) % 2 == 1
        step = age / STEP_SECONDS
        eased = step - STRIDE_EASE * math.sin(2 * math.pi * step) / (2 * math.pi)
        lift = px * BOB * abs(math.sin(math.pi * step))
        return eased * STEP_SECONDS / self._seconds, lift, int(step) % 2 == 1

    def _at(self, now: float) -> tuple[pygame.Rect, int, bool]:
        """Its picture's rectangle, the ground under it, and whether it shows its step."""
        still = now if self._left_at is None else self._left_at
        share, lift, stepping = self._moving(max(0.0, still - self.started))
        w = self._art.layout.w
        x = share * (w + self._w) - self._w / 2
        ground = round(self._way[max(0, min(w - 1, round(x)))])
        rect = pygame.Rect(0, 0, self._w, self._h)
        rect.midbottom = round(x), round((self._high if self._gait == "fly" else ground) - lift)
        if self._left_at is not None:
            u = min(1.0, max(0.0, now - self._left_at) / DROP_SECONDS)
            rect.y += round((ground - rect.top) * u * u)
        return rect, ground, stepping

    def bounds(self, now: float) -> pygame.Rect:
        """What is above the ground of its picture."""
        rect, ground, _ = self._at(now)
        rect.h = max(0, min(rect.bottom, ground) - rect.top)
        return rect

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        """Nothing is drawn below the ground it stands on, so out on the shore, where there is no
        bank to hide it, a figure that drops goes out of sight all the same."""
        rect, ground, stepping = self._at(now)
        shown = pygame.Rect(0, 0, rect.w, min(rect.h, ground - rect.top))
        if shown.h > 0:
            surface.blit(tone(self._step if stepping else self._idle), rect, shown)


class IdleShow:
    def __init__(self, engine, *, calls: bool = True) -> None:
        self._engine, self._calls = engine, calls
        lay = engine.layout
        shore = SHORE * lay.h
        way = _levelled([min(shore, lay.crest(x)) for x in range(lay.w)], round(LEVEL_OVER / 2 * lay.w))
        self._way = tuple(y + SINK * lay.h for y in way)      # the ground, for each column
        self._deck: list[str] = []            # who is still to come before anybody comes again
        self._last: str | None = None         # who came last, in this show or the one before
        self._call_after = float("-inf")      # no call before this
        self._calling_until = float("-inf")   # one may be sounding until then
        self.active = False
        self.clear()

    def clear(self) -> None:
        """Off the page at once (the screen is going black)."""
        self.active = False
        self._crossers: list[_Crosser] = []   # oldest first, those dropping included
        self._peeker: Friend | None = None
        self._crossed = 0                     # crossings since the last look in
        self._next_at = 0.0
        self._newest: _Crosser | Friend | None = None
        self._call_at: float | None = None    # when the newest one calls

    # ------------------------------------------------------ what the stage asks

    @property
    def figures(self) -> list[tuple[str, str]]:
        """Who is on show, those dropping left out: ``(name, "cross" or "peek")``."""
        peeker = self._peeker
        return [*((c.name, "cross") for c in self._crossers if not c.leaving),
                *([(peeker.name, "peek")] if peeker is not None and not peeker.leaving else [])]

    @property
    def key(self) -> str | None:
        """The key that would bring the friend who came on last, while it is on show."""
        newest = self._newest
        return newest.key if self.active and newest is not None and not newest.leaving else None

    def bounds(self, now: float) -> list[pygame.Rect]:
        """What each figure fills, those dropping included."""
        out = [crosser.bounds(now) for crosser in self._crossers]
        if self._peeker is not None:
            out.append(self._peeker.bounds(now))
        return out

    def word(self, now: float):
        """The peeker's ``(sprite, alpha 0..1)`` for the bank, or None."""
        return self._peeker.word(now) if self._peeker is not None else None

    def take(self, name: str, now: float) -> Friend | None:
        """Hand over whoever is looking in, if that is ``name`` and still in view: the press
        that asks for it is answered by that figure, not by a second one rising on top of it."""
        looker = self._peeker
        if looker is None or looker.name != name or looker.gone(now):
            return None
        self._peeker = None
        return looker

    # ------------------------------------------------------------------ time

    def leave(self, now: float) -> None:
        """Everybody drops behind the bank, and whoever is calling stops."""
        if not self.active:
            return
        self.active, self._newest, self._call_at = False, None, None
        for crosser in self._crossers:
            crosser.leave(now)
        if self._peeker is not None:
            self._peeker.leave(now, DROP_SECONDS)
        if now < self._calling_until:
            self._calling_until = float("-inf")
            self._engine.hush()

    def update(self, now: float) -> None:
        """Once a frame, by day and night, after the night has been asked what time it is."""
        if not self._engine.night.show_time(now):
            self.leave(now)
        elif not self.active:
            self._begin(now)
        if self._crossers:
            self._crossers = [crosser for crosser in self._crossers if not crosser.gone(now)]
            if not self._crossers:
                self._next_at = now + BREATH
        if self._newest is not None and self._newest.gone(now):
            self._newest = None
        if self._peeker is not None:
            self._peeker.update(now)
            if self._peeker.gone(now):
                self._peeker = None
                self._next_at = now + BREATH
        if self.active:
            self._call(now)
            self._go_on(now)

    def _begin(self, now: float) -> None:
        log.info("no keypresses for %.0f s: the friends put on a show", self._engine.idle_seconds(now))
        self.active, self._crossed, self._next_at = True, 0, now + FIRST_BREATH
        # Friends she has met since the last show come before those she has not.
        met = set(self._engine.friends_met)
        self._deck.sort(key=lambda name: name not in met)

    def _go_on(self, now: float) -> None:
        """Bring the next one on, once the page is ready for it."""
        engine = self._engine
        if engine.subjects():                         # somebody she called is still up
            self._next_at = now + FIRST_BREATH
        if self._peeker is not None or now < self._next_at:
            return
        if not self._deck:
            self._deal()
        name = self._deck[0]
        if name in engine.art.small_names and self._crossed < PEEK_AFTER:
            ahead = self._crossers
            if len(ahead) >= MOST_CROSSING or (ahead and (ahead[-1].leaving
                                                          or ahead[-1].through(now) < NEXT_AT)):
                return
            self._newest = _Crosser(name, engine.art, self._way, now)
            self._crossers.append(self._newest)
            self._crossed += 1
        else:
            if self._crossers:
                return
            self._newest = self._peeker = Friend(
                name, KEY_OF[name], engine.art, now, hold=PEEK_SECONDS, emit=engine.emit,
                name_seconds=engine.name_seconds, voice_seconds=engine.voice_seconds,
                speaks=False, calls=False, word=engine.show_word)
            self._crossed = 0
        self._last = self._deck.pop(0)
        self._call_at = now + engine.rng.uniform(CALL_FROM, CALL_TO)

    def _deal(self) -> None:
        """The whole cast in a new order: friends met this session first, and in each half those
        who can only look in spread evenly among those who cross."""
        rng, small, met = self._engine.rng, self._engine.art.small_names, set(self._engine.friends_met)
        for known in (True, False):
            places = []
            for crosses in (True, False):
                names = [name for name in cast.FRIENDS
                         if (name in met) == known and (name in small) == crosses]
                rng.shuffle(names)
                places += [((i + 0.5) / len(names), name) for i, name in enumerate(names)]
            self._deck += [name for _, name in sorted(places)]
        if self._deck[0] == self._last:
            self._deck[:2] = self._deck[1::-1]

    def _call(self, now: float) -> None:
        """The newest one's own sound, softly, if nobody has called for a while."""
        if self._call_at is None or now < self._call_at:
            return
        self._call_at, newest = None, self._newest
        if not self._calls or newest is None or newest.leaving or now < self._call_after:
            return
        self._call_after = now + CALL_EVERY
        self._calling_until = now + self._engine.voice_seconds(newest.name)
        self._engine.emit(Cue("voice", newest.name, gain=CALL_GAIN))

    # --------------------------------------------------------------- picture

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        """Every figure; the engine lays the bank's lip over them afterwards."""
        art = self._engine.art
        for crosser in self._crossers:
            crosser.draw(surface, now, tone)
        # The engine's lip ends at ``art.cover``, its lowest point under a friend at the centre.
        # Further out it is lower, so the rows below go back here.
        below = pygame.Rect(0, art.cover, art.layout.w, art.layout.h - art.cover)
        for crosser in self._crossers:
            if (part := crosser.bounds(now).clip(below)).h:
                surface.blit(art.bank, part, part.move(0, -art.bank_top))
        if self._peeker is not None:
            self._peeker.draw(surface, now, tone)
