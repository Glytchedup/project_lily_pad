"""A seeded random toddler plays the whole stage, and what must never be false is checked every frame.

``Toddler`` writes a script: gestures at the keyboard, each a list of ``(time, what, value)``
steps. ``Room`` plays one the way ``lilypad.__main__`` does, with the real mapper, audio engine
and lights. Only the music's transport is simulated: the mixer plays in real time and a script
does not. ``Rules`` is told about everything that happens.

``LILYPAD_SOAK_MINUTES`` makes the sessions longer and ``LILYPAD_SOAK_SEEDS`` (``"100-119"``)
picks others.
"""

import logging
import math
import os
import random
import zlib
from collections import Counter, deque
from dataclasses import replace
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pygame
import pytest

from lilypad.__main__ import SLEEP_FPS, _mirror_frame
from lilypad.audio.tracks import BeatClock
from lilypad.config import load as load_config
from lilypad.input.base import KeyEvent
from lilypad.input.mapper import KeyMapper
from lilypad.lighting.keymap import COLS, KEY_MATRIX, ROWS
from lilypad.lighting.mock import MockLightingBackend
from lilypad.stage import cast, runtime
from lilypad.stage.idleshow import CALL_EVERY, CALL_GAIN, MOST_CROSSING
from lilypad.stage.night import DUSK_SECONDS, FADE_AT, FADE_SECONDS

ROOT = Path("src/lilypad/assets")
SMALL, FULL = (640, 360), (1920, 1080)
FRAME = 1 / 60
MINUTES = float(os.environ.get("LILYPAD_SOAK_MINUTES", "20"))

PHASE_AFTER = {"day": "dusk", "dusk": "goodnight", "goodnight": "night", "night": "day"}
ABED = ("goodnight", "night")
ACTS = ("name", "voice", "count", "thud", "boing")      # what only an answered press may sound
NOT_A_PRESS = ("chord", "mash_start", "mash_end", "hold_start", "hold_end")

MAX_DAISIES = 8
MAX_SUBJECTS = 2
TOP_MARGIN = 0.02                # of the screen's height
HELD_BYTES = 150_000_000
TAP_EVERY = 0.12
NAME_EVERY = 0.5
LONGEST_ANSWER = 20.0            # ten ducklings and their stay, with room to spare
NIGHT_PAGE_SECONDS = 20.0
SUNSET_SECONDS = DUSK_SECONDS + FADE_AT + FADE_SECONDS     # from the first of dusk to black
ALONE = 1.0                      # a key this long after the last is no part of a slap
SLACK = 1.0
EPSILON = 1e-6
#: The most entries a list or dict may come to hold, unless it was built with more.
MAX_ENTRIES = 64
#: Dimmed copies are bounded in bytes, by ``art.py``, not in number: a picture can have one per
#: figure level below full light (four), and about 135 pictures can be dimmed, so at the small
#: screens of these sessions the bytes alone would let more than 400 copies stay. 400 is above what
#: the sessions reach in practice, not above that ceiling.
MAX_KEPT = {"StageArt._tones": 400}

DRAW_EVERY = 11                  # frames; no divisor of a second
HELD_EVERY = 97
DIGEST_EVERY = 100 * DRAW_EVERY
SIZES_EVERY = 1201

UNPLACED = ("MUTE", "VOLUMEUP", "PLAYPAUSE", "KEY_240", "102ND", "RIGHTMETA")
EVERY_KEY = (*KEY_MATRIX, *UNPLACED)
FRIEND_KEYS = tuple(key for key in KEY_MATRIX if cast.friend_for_key(key))
DIGITS = tuple("1234567890")
OTHERS = ("SPACE", "ENTER", "UP", "DOWN", "LEFT", "RIGHT")
#: Seconds at which something on the stage begins or ends: a second key is most awkward there.
EDGES = (0.10, 0.12, 0.15, 0.18, 0.20, 0.25, 0.40, 0.50, 0.58, 0.60, 0.80, 1.2, 2.0, 2.5, 3.0,
         4.0, 5.0, 6.5, 7.3)


# ------------------------------------------------------------------- the toddler

class Toddler:
    """Writes one session as a list of gestures. She never looks at the screen."""

    def __init__(self, seed: int, cfg) -> None:
        self.rng, self.cfg = random.Random(seed), cfg
        self.at = 1.0
        self.haste = self.rng.choice((0.2, 0.6, 1.0))
        self.gestures: list[list[tuple]] = []
        self._up_at: dict[str, float] = {}           # when each key is next free
        wanders = 8 if cfg.stage.night_minutes < 1.0 else 2      # where the ladder is a short one
        self._moves = ((self.poke, 30), (self.again, 12), (self.slap, 12), (self.slaps, 5),
                       (self.lean, 7), (self.both_hands, 8), (self.tour, 8), (self.two_in_turn, 5),
                       (self.peekaboo, 12), (self.on_the_edge, 20), (self.party, 4),
                       (self.combo, 4), (self.stall, 1), (self.wander_off, wanders))

    def write(self, minutes: float) -> list[list[tuple]]:
        moves, weights = zip(*self._moves)
        while self.at < minutes * 60.0:
            self._steps: list[tuple] = []
            began = self.at
            self.rng.choices(moves, weights)[0]()
            self.gestures.append(self._steps)
            if self.rng.random() < 0.1:              # the other hand does not wait for this one
                self.at = began + self.rng.uniform(0.0, 0.3)
            low, high = self.rng.choices(((0.0, 0.15), (0.15, 1.0), (1.0, 4.0), (6.0, 12.0)),
                                         (3, 5, 5, 1))[0]
            self.at += self.haste * self.rng.uniform(low, high)
        return self.gestures

    def key(self) -> str:
        pool = self.rng.choices((FRIEND_KEYS, DIGITS, OTHERS, EVERY_KEY), (5, 2, 2, 3))[0]
        return self.rng.choice(pool)

    def press(self, key: str, at: float, down: float) -> None:
        """A key that is down already cannot go down again."""
        if at < self._up_at.get(key, 0.0):
            return
        self._up_at[key] = at + down + 0.001
        self._steps += [(at, "down", key), (at + down, "up", key)]

    def poke(self, key: str | None = None) -> None:
        self.press(key or self.key(), self.at, self.rng.uniform(0.02, 0.3))
        self.at += 0.1

    def again(self) -> None:
        key, gap = self.key(), self.rng.uniform(0.12, 1.5)
        for _ in range(self.rng.randint(3, 12)):
            self.poke(key)
            self.at += gap * self.rng.uniform(0.7, 1.3)

    def peekaboo(self) -> None:
        """The same friend or number, after it has had its say."""
        key = self.rng.choice((*FRIEND_KEYS, *DIGITS))
        for _ in range(self.rng.randint(2, 6)):
            self.poke(key)
            self.at += self.rng.uniform(1.5, 5.0)

    def on_the_edge(self) -> None:
        """Two or three keys, each as long after the last as something on the stage takes."""
        keys = [self.key(), self.key()]
        for key in (keys[0], self.rng.choice(keys), self.rng.choice(keys)):
            self.press(key, self.at, 0.05)
            self.at += self.rng.choice(EDGES) + self.rng.choice((-1, 0, 1)) * FRAME

    def slap(self) -> None:
        for key in self.rng.sample(EVERY_KEY, self.rng.randint(3, 10)):
            self.press(key, self.at + self.rng.uniform(0.0, 0.03), self.rng.uniform(0.05, 0.5))
        self.at += 0.1

    def slaps(self) -> None:
        for _ in range(self.rng.randint(2, 6)):
            self.slap()
            self.at += self.rng.uniform(0.1, 1.2)

    def lean(self) -> None:
        for _ in range(self.rng.randint(1, 5)):
            self.press(self.key(), self.at + self.rng.uniform(0.0, 0.5), self.rng.uniform(0.5, 12.0))
        self.at += self.rng.uniform(0.5, 6.0)

    def both_hands(self) -> None:
        began = self.at
        self.rng.choice((self.slap, self.again, self.lean))()
        self.at = began + self.rng.uniform(0.0, 0.5)
        self.rng.choice((self.slap, self.again, self.poke))()

    def tour(self) -> None:
        """Enough different friends to earn a party."""
        for key in self.rng.sample(FRIEND_KEYS, self.rng.randint(6, 12)):
            self.poke(key)
            self.at += self.rng.uniform(0.45, 1.6)

    def two_in_turn(self) -> None:
        keys, gap = (self.key(), self.key()), self.rng.uniform(0.2, 0.9)
        for i in range(self.rng.randint(4, 14)):
            self.poke(keys[i % 2])
            self.at += gap

    def combo(self) -> None:
        """The parent's goodnight gesture; now and then the hand comes off too early."""
        hold = self.cfg.stage.goodnight_hold
        down = self.rng.choice((self.rng.uniform(0.3, hold - 0.1), self.rng.uniform(hold + 0.4, hold + 3)))
        for key in self.cfg.stage.goodnight_combo:
            self.press(key, self.at + self.rng.uniform(0.0, 0.25), down)
        self.at += self.rng.uniform(0.5, down + 0.5)

    def party(self) -> None:
        """A party at any moment, ended at any moment, with or without a beat to follow."""
        self._steps.append((self.at, "party", (self.rng.uniform(0.02, 25.0), self.rng.random() < 0.5)))

    def stall(self) -> None:
        self._steps.append((self.at, "stall", self.rng.uniform(1.0, 8.0)))

    def wander_off(self) -> None:
        """For as long as it takes to reach any rung of the ladder, or the edge of one."""
        stage, chance = self.cfg.stage, self.rng.uniform
        show = stage.attract_minutes * 60.0
        dusk = show + stage.night_minutes * 60.0
        black = dusk + SUNSET_SECONDS
        self.at += self.rng.choice((
            chance(0.0, dusk), show + chance(-0.2, 2.0), chance(show, dusk), dusk + chance(-0.2, 0.5),
            dusk + chance(0.0, SUNSET_SECONDS), dusk + DUSK_SECONDS + chance(-0.2, 2.0),
            black + chance(-0.5, 0.5), black + stage.rest_minutes * 60.0 * chance(0.2, 1.3)))
        self.poke(self.rng.choice((*FRIEND_KEYS, *DIGITS, "LEFTSHIFT")))


# ---------------------------------------------------------------------- the room

class Music:
    """``pygame.mixer.music`` on the script's clock, with tracks of chance length, most of them short."""

    def __init__(self, rng: random.Random) -> None:
        self._rng, self.now = rng, 0.0
        self._from = self._to = float("-inf")

    def load(self, path) -> None:
        assert Path(path).is_file()

    def set_volume(self, volume) -> None:
        assert 0.0 <= volume <= 1.0

    def play(self, loops=0, start=0.0, fade_ms=0) -> None:
        low, high = self._rng.choices(((8.0, 50.0), (150.0, 200.0)), (4, 1))[0]
        self._from, self._to = self.now, self.now + self._rng.uniform(low, high)

    def fadeout(self, ms) -> None:
        self._to = min(self._to, self.now + ms / 1000.0)

    def stop(self) -> None:
        self._to = self.now

    def get_busy(self) -> bool:
        return self.now < self._to

    def get_pos(self) -> int:
        """The mixer hands sound out in blocks, so its position is never exact."""
        return round(1000 * (self.now - self._from) - self._rng.uniform(0, 25)) if self.get_busy() else -1


class Warnings(logging.Handler):
    """The audio engine logs what it catches; a session has nothing to log."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: list[str] = []

    def emit(self, record) -> None:
        self.lines.append(record.getMessage())


class Room:
    """Everything the main loop owns, and one turn of that loop. Use as a context manager."""

    def __init__(self, cfg, size=SMALL, seed=0, *, jitter=False) -> None:
        self.cfg, self.size, self.now = cfg, size, 100.0
        self._clock = random.Random(seed) if jitter else None
        self.music = Music(random.Random(seed))
        self._patch = mock.patch.object(pygame.mixer, "music", self.music)
        self.warnings = Warnings()

    def __enter__(self):
        self._patch.start()
        logging.getLogger("lilypad").addHandler(self.warnings)
        self.screen = pygame.Surface(self.size)
        self.engine = runtime.build_engine(self.size, self.cfg, root=ROOT, rng=random.Random(5))
        self.audio = runtime.build_audio(self.cfg)
        self.audio._playlist.sort()                  # shuffled with a source of chance of its own
        assert self.audio._enabled and self.audio._playlist
        self.backend = MockLightingBackend(log_every=float("inf"))
        self.lighting = runtime.build_lighting(self.backend, self.cfg)
        runtime.connect(self.engine, self.audio)
        self.engine.on_animal = self.audio.note_animal
        self.mapper = KeyMapper(chord_window=self.cfg.effects.chord_window)
        self.held: set[str] = set()
        self._tracked: set = set()
        self._own_party = None                       # (ends at, its beat clock) of a scripted party
        self.frames = 0
        self.rules = Rules(self)
        return self

    def __exit__(self, *exc):
        self.lighting.close()
        self.audio.close()
        self.engine.close()
        logging.getLogger("lilypad").removeHandler(self.warnings)
        self._patch.stop()

    def play(self, gestures, until: float) -> "Rules":
        """The script's times count from the moment this is called."""
        began = self.now
        steps = deque(sorted((step for gesture in gestures for step in gesture), key=lambda s: s[0]))
        while self.now - began < until:
            dt = self._frame_time()
            if steps and steps[0][1] == "stall" and began + steps[0][0] <= self.now + dt:
                dt = steps.popleft()[2]
            due = []
            while steps and steps[0][1] != "stall" and began + steps[0][0] <= self.now + dt:
                due.append(steps.popleft()[1:])
            self.turn(dt, due)
        return self.rules

    def _frame_time(self) -> float:
        dt = 1 / SLEEP_FPS if self.engine.asleep else FRAME
        if self._clock is None:
            return dt
        return 0.0 if self._clock.random() < 0.005 else dt * self._clock.uniform(0.8, 1.3)

    def turn(self, dt: float, due=()) -> None:
        """One turn of the loop in ``__main__.main``, step for step."""
        self.now += dt
        self.frames += 1
        now, engine, audio, rules = self.now, self.engine, self.audio, self.rules
        self.music.now = now
        rules.begin(dt)
        for what, value in due:
            if what in ("down", "up"):
                self._key(value, what == "down")
        for action in self.mapper.poll_holds(now):
            self._handle(action)
        runtime.before_update(engine, audio, frozenset(self.held), now)
        rules.phase()
        audio.tick(now)
        self._parties(dt, [value for what, value in due if what == "party"])
        engine.update(dt, now)
        audio.set_idle(engine.attract is not None)
        rules.heard(runtime.after_update(engine, audio, self.lighting, now))
        self.lighting.set_sleep(engine.asleep)
        if self.frames % DRAW_EVERY == 0 or rules.woke:
            engine.draw(self.screen)
            rules.drawn(self.screen)
        if self.cfg.lighting.mirror_animals:
            self._tracked = _mirror_frame(engine, self.lighting, self._tracked, now)
        self.lighting.tick(now)
        rules.end()

    def _key(self, name: str, down: bool) -> None:
        (self.held.add if down else self.held.discard)(name)
        if down:
            self.rules.touched(name)
            was_asleep = self.engine.asleep
            self.rules.woken(was_asleep, self.engine.wake(self.now))
            self.engine.attract_key(name)
            self.lighting.key_pressed(name, self.now)
        for action in self.mapper.feed(KeyEvent(name, down, self.now)):
            self._handle(action)
        if down:
            self.audio.notify_activity(self.now)

    def _handle(self, action) -> None:
        self.audio.on_action(action)
        self.engine.spawn(action, self.now)
        cues = runtime.after_spawn(self.engine, self.audio, self.lighting, self.now)
        self.rules.answered(action, cues)

    def _parties(self, dt: float, asked) -> None:
        """The audio engine's parties, and the script's own wherever the loop could start one."""
        now, engine, audio = self.now, self.engine, self.audio
        if audio.consume_party_started():
            self._own_party = None
            engine.start_party(now, audio.beat_clock)
            self.rules.seen["party earned"] += 1
        elif self._own_party is not None:
            ends_at, clock = self._own_party
            if clock is not None:
                clock.advance(dt)
            if now >= ends_at:
                self._own_party = None
                engine.end_party(now)
        elif engine.party and not audio.party_active:
            engine.end_party(now)
        elif (engine.party and audio.beat_clock is not None
              and engine.beat_clock is not audio.beat_clock):
            engine.set_party_clock(audio.beat_clock)
        elif asked and not (engine.party or engine.asleep or audio.party_active or audio.party_blocked):
            seconds, with_clock = asked[0]
            self._own_party = (now + seconds, BeatClock() if with_clock else None)
            engine.start_party(now, self._own_party[1])
            self.rules.seen["party by hand"] += 1


# --------------------------------------------------------------------- the rules

def containers(*roots) -> dict[str, int]:
    """The size of the largest list, dict, set or deque under each name, such as ``Daisies._open``."""
    sizes: dict[str, int] = {}
    seen, todo = set(), [("", root) for root in roots]
    while todo:
        path, item = todo.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, (list, dict, set, deque)):
            sizes[path] = max(sizes.get(path, 0), len(item))
            inside = item.values() if isinstance(item, dict) else item
            todo += [(path + "[]", value) for value in inside]
        elif type(item).__module__.startswith("lilypad") and hasattr(item, "__dict__"):
            todo += [(f"{type(item).__name__}.{name}", value) for name, value in vars(item).items()]
    return sizes


class Rules:
    """What must never be false. ``said`` is the record of the session, ``seen`` what it covered."""

    def __init__(self, room: Room) -> None:
        self.room, self.engine = room, room.engine
        self.said: list[tuple] = []
        self.seen: Counter = Counter()
        self.woke = False
        self._phase = self.engine.phase
        self._goodnights = 0                         # lines said since this goodnight began
        self._tap_at = self._name_at = float("-inf")
        self._line_until = float("-inf")             # when the narrator's last name or line is over
        self._quiet = 0.0                            # seconds of frames since a key, long ones cut
        self._days = 0                               # begun in this session
        self._napping = self._showing = False        # when last looked at
        self._met = 0                                # friends met when the show began
        self._singing = False                        # the lullaby
        self._called_at = float("-inf")              # when somebody in the show last called
        self._down_at = float("-inf")                # the last key-down
        self._expected: tuple[int, str] | None = None          # a frame, and who must be up on it
        self._frames_lit = 0
        self.lights = self.pictures = 0              # digests, to tell one session from another
        self._sizes = self._measure()
        self.largest = dict(self._sizes)

    def _measure(self) -> dict[str, int]:
        return containers(self.engine, self.room.audio, self.room.lighting)

    def check(self, ok, what: str) -> None:
        if not ok:
            pytest.fail(f"{self.room.now - 100.0:.3f} s, frame {self.room.frames}, "
                        f"{self.engine.phase}: {what}")

    # ------------------------------------------------------- as things happen

    def begin(self, dt: float) -> None:
        self.woke = False
        self._quiet = 0.0 if self.engine.party else self._quiet + min(dt, 0.1)

    def phase(self) -> None:
        now = self.engine.phase
        if now == self._phase:
            return
        self.check(now == PHASE_AFTER[self._phase] or (now == "day" and self._napping),
                   f"the phase went from {self._phase} to {now}")
        if self._napping and now == "day":
            self.seen[f"nap ended at {self._phase}"] += 1
        if now == "goodnight":
            self._goodnights = 0
        elif now == "night":
            self.check(self._goodnights == 1, f"night night was said {self._goodnights} times")
        elif now == "day":
            self._quiet = 0.0                        # it may begin well after the key went down
            self._days += 1
        self.said.append((self.room.frames, now))
        self.seen[now] += 1
        self._phase = now

    def touched(self, key: str) -> None:
        """A raw key-down, before anything has heard of it."""
        now, engine = self.room.now, self.engine
        self._napping = engine.night.nap
        if self._napping or engine.idle_show.active:
            name = "ducklings" if key in DIGITS else cast.friend_for_key(key)
            if name is not None and now - self._down_at > ALONE:
                self._expected = self.room.frames, name
        self._down_at = now

    def woken(self, was_asleep: bool, said_so: bool) -> None:
        self._quiet = 0.0
        engine = self.engine
        self.check(not engine.idle_show.active and engine.show_key is None, "the show went on")
        self.check(not self._napping or engine.phase == "day", "a key left the nap going")
        self._showing = False
        self.check(not self.engine.asleep, "a key left the screen asleep")
        self.check(said_so == was_asleep, "wake() did not say whether the screen was asleep")
        self.woke |= was_asleep
        self.seen["wake"] += was_asleep
        self.phase()
        self._napping = False
        self.check(engine.night.new_days == self._days, "a nap ended other than once")

    def answered(self, action, cues) -> None:
        self.heard(cues)
        if action.kind in NOT_A_PRESS:
            self.check(not cues, f"{action.kind} made a sound")
            return
        self.check(self.engine.daisies.is_open(action.key), f"{action.key} opened no daisy")
        self.check(self.room.now - self._tap_at < TAP_EVERY, f"{action.key} was not tapped")

    def heard(self, cues) -> None:
        self.phase()
        for cue in cues:
            self.said.append((self.room.frames, cue))
            self.seen[cue.kind] += 1
            self.check(0.0 < cue.gain <= 1.0, f"a gain of {cue.gain}")
            self.check(not self.engine.asleep or cue.kind == "hush" or cue.name == "stop",
                       f"{cue} on a black screen")
            self.check(cue.kind not in ACTS or self._phase not in ABED, f"{cue} at bedtime")
            if cue.kind == "voice" and self.engine.idle_show.active:
                self._call(cue)
                continue
            self.check(cue.kind not in ACTS or self._quiet < LONGEST_ANSWER, f"{cue} with nobody there")
            getattr(self, f"_{cue.kind}", lambda cue: None)(cue)

    def _tap(self, cue) -> None:
        since = self.room.now - self._tap_at
        self.check(since >= TAP_EVERY - EPSILON, f"two taps {since:.3f} s apart")
        self._tap_at = self.room.now

    def _hush(self, cue) -> None:
        self._name_at = self._line_until = float("-inf")

    def _name(self, cue) -> None:
        since = self.room.now - self._name_at
        self.check(since >= NAME_EVERY - EPSILON, f"two names {since:.3f} s apart")
        self.check(self.engine.friend == cue.name, f"{cue.name} was named and is not there")
        self._name_at = self.room.now
        self._line_until = self.room.now + self.room.audio.name_seconds(cue.name)

    def _voice(self, cue) -> None:
        over = self._line_until - self.room.now
        self.check(over <= EPSILON, f"{cue.name} called over the narrator, {over:.2f} s too soon")
        self.check(self.engine.friend == cue.name, f"{cue.name} called and is not there")
        self.check(self._phase == "day", f"{cue.name} called at {self._phase}")

    def _call(self, cue) -> None:
        """Somebody in the idle show calls: not an answer to any key."""
        now = self.room.now
        self.seen["call"] += 1
        self.check(cue.gain == CALL_GAIN, f"{cue.name} called at {cue.gain}")
        self.check(cue.name in [name for name, _ in self.engine.idle_show.figures],
                   f"{cue.name} called and is not in the show")
        self.check(now - self._called_at >= CALL_EVERY - EPSILON, "two calls too close together")
        self.check(now >= self._line_until - EPSILON, f"{cue.name} called over the narrator")
        self._called_at = now

    def _lullaby(self, cue) -> None:
        if cue.name == "stop":
            self._singing = False
            return
        self.check(self._phase == "dusk" and not self._singing, f"the lullaby began at {self._phase}")
        self.check((self.room.frames, "dusk") in self.said[-20:], "the lullaby did not begin with the dusk")
        self._singing = True

    def _say(self, cue) -> None:
        clip = self.room.audio._clip(*cue.name.split("/"))
        self._line_until = self.room.now + (clip.get_length() if clip is not None else 0.0)
        if cue.name.startswith("night/"):
            self.check(self._phase == "goodnight", f"{cue.name} at {self._phase}")
            self._goodnights += 1
        else:                    # dusk may begin on the very frame that ends a party
            self.check(self._phase == "day" or (cue.name, self._phase) == ("praise/party_end", "dusk"),
                       f"{cue.name} at {self._phase}")

    def drawn(self, screen: pygame.Surface) -> None:
        if self.room.frames % DIGEST_EVERY == 0:
            self.pictures = zlib.crc32(screen.get_view("2"), self.pictures)
        lit = any(screen.get_at((x, screen.get_height() // 2))[:3] != (0, 0, 0)
                  for x in range(0, screen.get_width(), screen.get_width() // 16))
        if self.engine.asleep:
            self.check(not lit, "a sleeping screen shows something")
        elif self.woke:
            self.check(lit, "the screen woke black")

    # ----------------------------------------------------- once a frame, at the end

    def end(self) -> None:
        self.phase()
        room, engine = self.room, self.engine
        self.check(not (self.woke and engine.asleep), "the screen went black on the key that woke it")
        self.check(not engine._cues, "a cue was left behind")
        self._napping = engine.night.nap
        self._page()
        self._show()
        self._bed()
        self._keyboard()
        if room.frames % HELD_EVERY == 0:
            held = sum(engine.art.held().values())
            self.check(held <= HELD_BYTES, f"pictures hold {held / 1e6:.0f} MB")
        if room.frames % SIZES_EVERY == 0:
            self.sizes()
        self.check(not room.warnings.lines, f"logged: {room.warnings.lines}")

    def _page(self) -> None:
        engine, (w, h) = self.engine, self.room.size
        self.seen["peek"] += engine.friend_up is not None and engine.friend_up.ducked
        row = engine.counting._standing
        self.check(engine.friend is None or row is None, "a friend stands among the ducklings")
        self.check(all(friend.leaving for friend in engine._outgoing), "two friends stand on the page")
        self.check(sum(not r.leaving for r in engine.counting._rows) <= 1, "two counts at once")
        subjects = engine.subjects()
        self.check(len(subjects) <= MAX_SUBJECTS, f"{len(subjects)} subjects")
        for name, rect in subjects:
            self.check(rect.left >= 0 and rect.right <= w, f"{name} is off the side: {rect}")
            self.check(rect.top >= int(TOP_MARGIN * h), f"{name} is too high: {rect}")
        daisies = sum(self.room.now < daisy.fold_at for daisy in engine.daisies._open.values())
        self.check(daisies <= MAX_DAISIES, f"{daisies} daisies are open")
        if engine.asleep:
            self.check(not subjects and not len(engine.daisies), "somebody is up on a black screen")
        if self._phase in ("day", "dusk") and self._quiet > LONGEST_ANSWER:
            self.check(not subjects, f"{subjects} will not leave")

    def _show(self) -> None:
        engine, show = self.engine, self.engine.idle_show
        figures = show.figures
        ways = [how for _, how in figures]
        self.check(show.active or not figures, "the show is over and somebody is still on")
        self.check(sum(how == "cross" for how in ways) <= MOST_CROSSING, f"{figures} at once")
        self.check(ways == ["peek"] or "peek" not in ways, f"{figures} at once")
        if show.active:
            self.check(self._phase == "day" and not engine.party and not engine.asleep, "a show too many")
            self.check(not figures or not engine.subjects(), "the show is in somebody's way")
            if not self._showing:
                self._met = len(engine.friends_met)
            self.check(len(engine.friends_met) == self._met, "somebody in the show counts as met")
            self.seen["show"] += not self._showing
            for how in ways:
                self.seen[f"show {how}"] += 1
        self._showing = show.active
        self.check(engine.show_key is None or figures, "a key glows for nobody")
        for rect in show.bounds(self.room.now):
            self.check(rect.top >= 0, f"somebody in the show is too high: {rect}")

    def _bed(self) -> None:
        engine, cfg = self.engine, self.room.cfg
        frame, name = self._expected or (self.room.frames, None)
        if name is not None and (name in [who for who, _ in engine.subjects()]
                                 or self.room.frames > frame):
            self.check(name in [who for who, _ in engine.subjects()], f"nobody answered: {name}")
            self.seen["answered at once"] += 1
            self._expected = None
        self.check(engine.night.new_days == self._days, f"{engine.night.new_days} new days")
        self.check(not engine.asleep or self._phase == "night", "a black screen by day")
        self.check(engine.day_over == (engine.asleep and self._napping), "day_over is wrong")
        lullaby = {"day": False, "dusk": True, "goodnight": True}.get(self._phase, self._singing)
        self.check(self._singing == (lullaby and not engine.asleep), "the lullaby is wrong")
        self.check(not engine.party or self._phase == "day", f"a party at {self._phase}")
        self.check(not self.room.audio.party_active or self._phase == "day", f"party music at {self._phase}")
        self.check(not engine.party or not engine.asleep, "a party on a black screen")
        night = cfg.stage.night_minutes
        sunset = (cfg.stage.attract_minutes + night) * 60.0 if night > 0 else math.inf
        limit = {"day": sunset, "night": NIGHT_PAGE_SECONDS}.get(self._phase, math.inf)
        self.check(engine.asleep or self._quiet < limit + SLACK, "the page will not go dark")

    def _keyboard(self) -> None:
        backend = self.room.backend
        if backend.frames_applied == self._frames_lit:
            return
        self._frames_lit, grid = backend.frames_applied, backend.last_grid
        self.check(len(grid) == ROWS and all(len(row) == COLS for row in grid), "the grid's shape")
        self.lights = hash((self.lights, *map(tuple, grid)))
        colours = {colour for row in grid for colour in row}
        self.check(all(len(c) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in c)
                       for c in colours), f"colours {colours}")
        self.check(not self.engine.asleep or colours == {(0, 0, 0)}, "the keyboard is lit in the dark")

    def sizes(self) -> None:
        for path, size in self._measure().items():
            self.largest[path] = max(size, self.largest.get(path, 0))
            limit = max(MAX_KEPT.get(path, MAX_ENTRIES), self._sizes.get(path, 0))
            self.check(size <= limit, f"{path} has grown to {size}")


# ------------------------------------------------------------------ the sessions

def config(*, gap=120.0, sleep=300.0, **stage):
    """The shipped settings; the music is the bundled one, whatever this machine has. ``sleep`` is
    the pond's screen timeout, which the stage does not read."""
    cfg = load_config(Path("config.toml"))
    return replace(cfg, stage=replace(cfg.stage, **stage),
                   display=replace(cfg.display, sleep_timeout=sleep),
                   music=replace(cfg.music, reward_min_gap=gap, reward_source="bundled",
                                 background_folder="tests/no-such-folder"))


#: By turns: the shipped settings; short days with whole evenings; the same by moonlight, with no
#: show; days that only the parent or an empty room ends, with no words; a show that goes on for
#: ever.
HOUSES = (
    dict(),
    dict(gap=20.0, attract_minutes=0.1, night_minutes=0.3, wind_down_minutes=0.25, rest_minutes=0.4),
    dict(gap=15.0, attract_minutes=0.0, night_minutes=0.2, wind_down_minutes=0.5, rest_minutes=0.3,
         light="moon"),
    dict(gap=30.0, attract_minutes=0.05, night_minutes=0.4, rest_minutes=0.5, word=False),
    dict(gap=30.0, attract_minutes=0.05, night_minutes=0.0, rest_minutes=0.5),
)


def _seeds() -> range:
    first, _, last = os.environ.get("LILYPAD_SOAK_SEEDS", "0-4").partition("-")
    return range(int(first), int(last or first) + 1)


def session(seed: int, minutes: float) -> Rules:
    cfg = config(**HOUSES[seed % len(HOUSES)])
    script = Toddler(seed, cfg).write(minutes)
    with Room(cfg, FULL if seed % 5 == 2 else SMALL, seed, jitter=True) as room:
        rules = room.play(script, minutes * 60.0)
        rules.sizes()
    return rules


@cache
def played(seed: int, minutes: float) -> SimpleNamespace:
    """What is worth keeping of a session, without the room it was played in."""
    rules = session(seed, minutes)
    return SimpleNamespace(said=rules.said, lights=rules.lights, pictures=rules.pictures, seen=rules.seen)


@pytest.mark.parametrize("seed", _seeds())
def test_nothing_a_toddler_does_breaks_the_stage(seed):
    played(seed, MINUTES)


def test_the_same_seed_plays_the_same_session():
    once, again = played(1, MINUTES), session(1, MINUTES)
    assert once.said == again.said
    assert (once.lights, once.pictures) == (again.lights, again.pictures)


def test_the_sessions_go_everywhere():
    """Or a rule could hold because nothing ever tried it."""
    seen = sum((played(seed, MINUTES).seen for seed in range(5)), Counter())
    for what in (*PHASE_AFTER, "wake", "party earned", "party by hand", "peek", *ACTS, "show",
                 "show cross", "show peek", "call", "lullaby", "answered at once", "nap ended at dusk",
                 "nap ended at goodnight", "nap ended at night"):
        assert seen[what], f"nobody ever saw: {what}"


# -------------------------------------------------- what the long sessions found

def poke(key: str, at: float) -> list[tuple]:
    return [(at, "down", key), (at + 0.08, "up", key)]


def test_a_friend_does_not_call_over_the_line_that_opens_a_party():
    """A party begins while a friend speaks, and one frame takes longer than its own sound."""
    script = [poke("R", 1.0), [(1.2, "party", (3.0, False)), (2.0, "stall", 0.5)]]
    with Room(config()) as room:
        seen = room.play(script, 5.0).seen
    assert seen["party by hand"] and seen["name"] and seen["voice"]


def test_no_party_starts_in_a_nap():
    """The next party is earned at once, and its wait ends after the sun has set on an empty room."""
    tour = [poke(key, start + 0.7 * i) for start in (1.0, 70.0) for i, key in enumerate("ABCDEFGH")]
    with Room(config(gap=120.0, attract_minutes=0.0, night_minutes=0.5), seed=1) as room:
        seen = room.play([*tour, poke("LEFTSHIFT", 260.0)], 262.0).seen
    assert seen["party earned"] == 1 and seen["nap ended at night"] == 1


def test_a_party_whose_wait_ends_during_the_show_ends_the_show():
    """Nobody is at the keys, and it is still day: the eight friends she met have earned it."""
    tour = [poke(key, start + 0.7 * i) for start in (1.0, 70.0) for i, key in enumerate("ABCDEFGH")]
    with Room(config(gap=60.0, attract_minutes=0.1, night_minutes=5.0), seed=1) as room:
        seen = room.play(tour, 200.0).seen
    assert seen["party earned"] == 2 and seen["show"] >= 2 and not seen["dusk"]
