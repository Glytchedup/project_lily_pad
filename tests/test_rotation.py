"""The stage and the pond take turns behind the dark screen (docs/stage/SPEC-16-idle-ladder.md, 16.6).

Two kinds of test. Most run the real ``main()`` around small stand-in engines, on a clock that only
moves when the loop ticks, so ten dark minutes pass in a moment. The rest build the real stage and
the real pond, in a process of their own: this file is also the script that process runs, because
the pond's art changes module state that the other tests rely on.
"""

from __future__ import annotations

import dataclasses
import gc
import hashlib
import json
import logging
import os
import random
import subprocess
import sys
import time
import wave
import weakref
from pathlib import Path
from types import SimpleNamespace

import pygame
import pytest

REPO = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(REPO / "src"))

from lilypad import __main__ as app  # noqa: E402
from lilypad import config, rotation  # noqa: E402
from lilypad import lighting as lights  # noqa: E402
from lilypad.effects import animal_art, animals, critter, glow, letters  # noqa: E402
from lilypad.input import sdl_backend  # noqa: E402
from lilypad.input.base import KeyEvent  # noqa: E402
from lilypad.input.mapper import Action, classify  # noqa: E402
from lilypad.lighting.base import LightingBackend  # noqa: E402
from lilypad.stage import runtime  # noqa: E402
from lilypad.stage.engine import _SEED  # noqa: E402

EXIT_COMBO = ("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE")
QUIET = 2.0                 # a stand-in engine goes dark after this long without a key
BUILD = 4.0                 # and takes this long to build
AWAKE_FRAME, DARK_FRAME = 1 / 20, 1 / app.SLEEP_FPS

#: Both ways the stage can come to its dark are set short: ``sleep_timeout`` and the idle ladder.
CONFIG = """
[experience]
mode = "{mode}"
[display]
dev_window = [{width}, {height}]
fps = 20
sleep_timeout = {sleep}
idle_timeout = 60.0
[stage]
attract_minutes = 0.02
night_minutes = {night}
wind_down_minutes = 0.0
[escape]
hold_seconds = 0.5
summary_seconds = {summary}
{more}
"""


class SimulatedTime:
    """Stands in for ``time`` and for pygame's clock. It moves only when the loop ticks."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def Clock(self):
        world, last = self, [self.now]

        class Clock:
            def tick(self, fps=0):
                if fps:
                    world.now = max(world.now, last[0] + 1 / fps)
                passed, last[0] = world.now - last[0], world.now
                return passed * 1000.0

        return Clock()


class Keyboard:
    """The input backend. ``script`` is a generator: one ``yield`` of events for every poll."""

    def __init__(self, house, script):
        self.house, self.script = house, script(house)
        self.held, self.waiting = set(), []
        self.quit_requested = self.keys_lost = False
        self.starts = self.stops = 0
        self.stopped_early = False

    def start(self):
        self.starts += 1
        self.house.order.append("keyboard")

    def poll(self):
        try:
            events = next(self.script) or []
        except StopIteration:
            self.quit_requested, events = True, []
        events, self.waiting = [*self.waiting, *events], []
        out = []
        for name, pressed in events:
            (self.held.add if pressed else self.held.discard)(name)
            out.append(KeyEvent(name, pressed, time.monotonic()))
        return out

    def held_keys(self):
        return frozenset(self.held)

    def stop(self):
        self.stops += 1


class Device(LightingBackend):
    """The keyboard's lights. Notes every grid sent while the screen is dark or being changed."""

    def __init__(self, house):
        self.house, self.closed, self.lit_in_the_dark, self.grids = house, 0, 0, 0

    def apply(self, grid):
        self.grids += 1
        if self.house.dark and any(any(cell) for row in grid for cell in row):
            self.lit_in_the_dark += 1

    def set_brightness(self, value):
        pass

    def close(self):
        self.closed += 1


class Engine:
    """What the loop needs of an engine, and a record of what it was asked."""

    praise = album = attract = show = parade = beat_clock = friend_key = show_key = None
    party = party_line_pending = False
    blooms, phase = (), "day"

    def __init__(self, house, staged):
        self.house, self.staged = house, staged
        self.storybook = None if staged else SimpleNamespace(on_show=[])
        self.asleep = self.bedtime = self.closed = self.never_dark = False
        self.quiet_since = time.monotonic()
        self.steps, self.frame_times, self.actions, self.woken, self.comets = [], [], [], 0, set()
        self.on_animal = None
        if staged:                              # the pond has neither
            self.friends_met, self.last_friend = [], None

    @property
    def day_over(self):
        assert self.staged, "the pond has no day"
        return self.asleep and not self.bedtime

    def start_dark(self, now):
        assert self.staged and now == time.monotonic(), "asleep from when the build is done"
        self.asleep = True

    def _fall_asleep(self):
        assert not self.staged
        self.asleep = True

    sleep_timeout = QUIET

    def wake(self, now):
        was, self.asleep, self.quiet_since = self.asleep, False, now
        self.woken += was
        return was

    def spawn(self, action, now):
        if not self.staged:
            self.wake(now)                      # the pond wakes for any action, a key let go included
        self.actions.append((action.kind, action.key))
        if action.kind == "letter":
            self.on_animal(f"{action.key} animal", now)
            if self.staged:
                self.friends_met.append(action.key)
                self.last_friend = action.key

    def update(self, dt, now):
        self.steps.append(dt)
        if not self.never_dark and now - self.quiet_since >= QUIET:
            self.asleep = True

    def note_frame_time(self, seconds):
        self.frame_times.append(seconds)

    def draw(self, screen):
        screen.fill((0, 0, 0) if self.asleep else (90, 160, 90))

    def close(self):
        self.closed = True
        self.house.closed.append("stage" if self.staged else "pond")

    def letters(self):
        return [key for kind, key in self.actions if kind == "letter"]

    def attract_key(self, name): pass
    def consume_celebration(self): return False
    def tracked(self): return iter(())
    def lighting_frame(self): return None
    def drain_cues(self): return []
    def parent_keys(self, held, now): pass


class Audio:
    party_active = party_line_pending = False
    beat_clock, reward_progress = None, 0.0

    def __init__(self, house, staged):
        self.house, self.staged, self.closed = house, staged, False
        self.actions, self.met, self.said, self.active_at = [], [], [], []

    def on_action(self, action): self.actions.append(action.key)
    def note_animal(self, name, now): self.met.append(name)
    def narrate(self, line, now=None): self.said.append(line)
    def storybook_shown(self, *card): pass
    def notify_activity(self, now): self.active_at.append(now)
    def on_celebration(self): pass
    def set_idle(self, idle): pass
    def tick(self, now): pass
    def consume_party_started(self): return False
    def play_cues(self, cues, now): pass
    def close(self): self.closed = True


class House:
    """One run of the program: the script's view of it, and what it left behind."""

    def __init__(self, time_, build_seconds):
        self.time, self.build_seconds = time_, build_seconds
        self.order = []                         # what was set up and built, in order
        self.built = []                         # "stage" / "pond", every engine
        self.closed = []                        # the same, as each was closed
        self.refs = []                          # weak references to the parts of closed experiences
        self.left_over = []                     # parts still alive after the change that dropped them
        self.failing = {}                       # part name: how many times it still fails to build
        self.turns = self.device = self.keyboard = self.summary = None
        self.changing = False
        self.during_build = []                  # called in the middle of the next build
        self.boards_asleep = []                 # was each new board dark when it was handed over?
        self.latest = []                        # the frames of the engine built last
        self.chances = []                       # each stage's source of chance, and its state then
        self.ponds_dark = []                    # was each pond's sound told that it is dark?

    # what the script sees

    engine = property(lambda self: self.turns._on.engine)
    audio = property(lambda self: self.turns._on.audio)
    staged = property(lambda self: self.turns._on.staged)

    @property
    def dark(self):
        return self.changing or (self.turns._on is not None and self.engine.asleep)

    def wait(self, seconds):
        until = self.time.now + seconds
        while self.time.now < until - 1e-9:
            yield

    def tap(self, key):
        yield [(key, True)]
        yield [(key, False)]

    def until_dark(self):
        while not self.engine.asleep:
            yield

    def until_changed(self):
        """Dark, and then the other one."""
        count = len(self.built)
        yield from self.until_dark()
        waited = self.time.now
        while len(self.built) == count:
            assert self.time.now - waited < 60, "no change"
            yield

    # what the program does

    def build(self, name):
        self.order.append(name)
        kind = name.partition(" ")[2]
        if self.changing and kind == "engine":
            self.time.now += self.build_seconds
            for step in self.during_build:
                step()
            self.during_build = []
        if self.failing.get(name, 0):
            self.failing[name] -= 1
            raise RuntimeError(f"no {name}")
        if kind == "engine":
            self.built.append(name.partition(" ")[0])


@pytest.fixture
def play(tmp_path, monkeypatch):
    """``play(script, **options)`` runs ``main()`` around stand-in engines and returns the house."""
    screen = pygame.display.get_surface().get_size()

    def run(script, *, mode="shuffle", sleep=QUIET, night=0.02, summary=0, more="", failing=None,
            argv=(), code=0):
        world = SimulatedTime()
        house = House(world, BUILD)
        house.failing = dict(failing or {})
        order = house.order
        path = tmp_path / "config.toml"
        path.write_text(CONFIG.format(mode=mode, sleep=sleep, night=night, summary=summary,
                                      width=160, height=90, more=more), encoding="utf-8")
        monkeypatch.setattr(time, "monotonic", world)
        monkeypatch.setattr(time, "perf_counter", world)
        monkeypatch.setattr(pygame.time, "Clock", world.Clock)
        monkeypatch.setattr(app, "_install_signal_handlers", lambda: None)
        monkeypatch.setattr(app, "_stop_requested", False)
        monkeypatch.setattr(pygame, "quit", lambda: None)
        for module, name in ((animal_art, "set_art_mode"), (critter, "set_pip_art"),
                             (letters, "set_letter_art"), (letters, "set_eye_art"),
                             (glow, "set_fx_style"), (animals, "prewarm")):
            monkeypatch.setattr(module, name, lambda *a, _name=name, **kw: order.append(_name))

        def engine(staged):
            house.build("stage engine" if staged else "pond engine")
            return Engine(house, staged)

        def audio(staged):
            house.build("stage audio" if staged else "pond audio")
            return Audio(house, staged)

        def pond_engine(size, cfg, *, root, lily_seed):
            house.lily_seed = lily_seed
            return engine(False)

        def stage_engine(size, cfg, *, root, rng):
            house.chances.append((rng, rng.getstate()))
            rng.random()
            return engine(True)

        def pond_audio(cfg, *, kiosk, dark):
            house.ponds_dark.append(dark)
            return audio(False)

        monkeypatch.setattr(runtime, "build_engine", stage_engine)
        monkeypatch.setattr(runtime, "build_audio", lambda cfg, *, kiosk: audio(True))
        monkeypatch.setattr(runtime, "connect", lambda engine, audio: None)
        monkeypatch.setattr(rotation.EffectEngine, "from_config", pond_engine)
        monkeypatch.setattr(rotation, "_pond_audio", pond_audio)

        def device(name):
            order.append("device")
            assert house.device is None, "the lighting device is opened once"
            house.device = Device(house)
            return house.device

        monkeypatch.setattr(lights, "make_backend", device)

        class Turns(rotation.Turns):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                house.turns = self

            def change(self):
                parts = [weakref.ref(part) for part in self._on[:3]]
                closed = [self._on.engine.steps, self._on.engine.actions]
                sizes = [len(record) for record in closed]
                house.changing = True
                try:
                    on = super().change()
                finally:
                    house.changing = False
                    house.left_over += [ref() for ref in parts if ref() is not None]
                house.refs.append((parts, closed, sizes))
                house.latest = on.engine.steps
                house.boards_asleep.append(on.lighting._sleep)
                return on

        monkeypatch.setattr(app, "Turns", Turns)

        def keyboard():
            house.keyboard = Keyboard(house, script)
            return house.keyboard

        monkeypatch.setattr(sdl_backend, "SdlInputBackend", keyboard)
        monkeypatch.setattr(app, "run_summary",
                            lambda screen, stats, *a, **kw: setattr(house, "summary", stats))
        assert app.main(["--dev", "--config", str(path), *argv]) == code
        return house

    yield run
    monkeypatch.undo()
    pygame.display.set_mode(screen)
    pygame.mixer.set_reserved(0)


# ------------------------------------------------------------- one change per darkness

def test_ten_dark_minutes_bring_one_change(play):
    def script(house):
        yield from house.until_changed()
        yield from house.wait(600)
        assert house.engine.asleep and not house.staged

    assert play(script).built == ["stage", "pond"]


def test_a_key_starts_the_wait_for_the_next_change(play):
    def script(house):
        for _ in range(3):
            yield from house.until_changed()
            yield from house.wait(60)
            yield from house.tap("G")

    assert play(script).built == ["stage", "pond", "stage", "pond"]


def test_a_child_back_within_a_few_seconds_of_the_dark_is_answered_at_once(play):
    def script(house):
        yield from house.until_dark()
        yield from house.wait(rotation.DARK_FIRST - 0.5)
        first = house.engine
        yield from house.tap("G")
        assert house.engine is first and first.letters() == ["G"] and first.woken == 1
        yield from house.until_dark()                  # and the wait starts again from nothing
        yield from house.wait(rotation.DARK_FIRST - 0.5)
        assert house.engine is first
        yield from house.wait(1.0)
        assert not house.staged

    assert play(script).built == ["stage", "pond"]


def test_a_key_let_go_in_the_dark_does_not_hurry_or_stop_the_stages_change(play):
    def script(house):
        yield [("K", True)]
        yield from house.until_dark()
        yield from house.wait(1.0)
        yield [("K", False)]
        yield from house.wait(rotation.DARK_FIRST)
        assert not house.staged

    assert play(script).built == ["stage", "pond"]


def test_a_bedtime_keeps_the_stage(play):
    def script(house):
        house.engine.bedtime = True
        yield from house.until_dark()
        yield from house.wait(300)
        assert house.staged
        house.engine.bedtime = False                   # a day that ends by itself is another matter
        yield from house.until_changed()

    assert play(script).built == ["stage", "pond"]


def test_a_lit_screen_never_changes(play):
    def script(house):
        house.engine.never_dark = True
        yield from house.wait(600)

    assert play(script).built == ["stage"]


@pytest.mark.parametrize("mode, only", [("stage", "stage"), ("classic", "pond")])
def test_with_one_experience_nothing_changes_over(play, mode, only):
    def script(house):
        yield from house.until_dark()
        yield from house.wait(600)
        yield from house.tap("G")
        yield from house.until_dark()
        yield from house.wait(60)

    house = play(script, mode=mode)
    assert house.built == [only] and not house.refs


# --------------------------------------------------------------- what is built, and when

def test_what_is_set_up_and_in_what_order(play):
    def script(house):
        yield

    route = ["set_art_mode", "set_pip_art"]
    pond_art = ["set_letter_art", "set_eye_art", "set_fx_style", "prewarm"]
    stage = [*route, "keyboard", "stage engine", "device", "stage audio"]
    assert play(script, mode="stage").order == stage
    assert play(script, mode="shuffle").order == stage
    assert play(script, mode="classic").order == [
        *route, *pond_art, "keyboard", "pond engine", "device", "pond audio"]


def test_the_ponds_art_is_loaded_for_its_first_turn_and_only_then(play):
    def script(house):
        for _ in range(4):
            assert ("prewarm" in house.order) is ("pond" in house.built)
            yield from house.until_changed()
            yield from house.tap("G")

    order = play(script).order
    assert order.count("prewarm") == 1
    first = order.index("set_letter_art")
    assert order[first:first + 6] == ["set_letter_art", "set_eye_art", "set_fx_style", "prewarm",
                                      "pond engine", "pond audio"]


def test_only_a_smoke_run_fixes_lilys_seat(play):
    def script(house):
        yield

    assert play(script, mode="classic").lily_seed is None

    from lilypad.input import synthetic
    house = None

    class Smoke:
        def __new__(cls, duration):
            return sdl_backend.SdlInputBackend()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(synthetic, "SyntheticInputBackend", Smoke)
        house = play(script, mode="classic", argv=("--smoke", "1"))
    assert house.lily_seed == 42


@pytest.mark.parametrize("sleep, night, said", [
    (0, 0.02, ["the pond never goes dark"]), (QUIET, 0, ["the stage never goes dark"]),
    (0, 0, ["the stage never goes dark"]), (QUIET, 0.02, []),
])
def test_a_turn_that_can_never_end_is_said_once(play, caplog, sleep, night, said):
    def script(house):
        yield from house.wait(1)

    for mode in ("shuffle", "stage"):
        caplog.clear()
        with caplog.at_level("INFO", logger="lilypad.rotation"):
            play(script, mode=mode, sleep=sleep, night=night)
        lines = [r.getMessage() for r in caplog.records if "never goes dark" in r.getMessage()]
        expected = said if mode == "shuffle" else []
        assert len(lines) == len(expected)
        assert all(line.startswith(start) for line, start in zip(lines, expected))


# ------------------------------------------------------------------ everything follows

def test_every_hook_belongs_to_the_pair_on_screen_for_many_turns(play):
    def script(house):
        for turn in range(8):
            engine, audio = house.engine, house.audio
            assert audio.staged is engine.staged is (turn % 2 == 0)
            yield from house.tap("G")
            yield from house.tap("H")
            assert engine.letters() == audio.actions == ["G", "H"]
            assert audio.met == ["G animal", "H animal"]
            assert audio.said == (["lily_hi"] if turn else [])       # the key that woke it
            if not engine.staged:
                assert engine.storybook.on_show == [audio.storybook_shown]
                assert house.turns._on.lighting._tracks.scene is engine
            del engine, audio
            yield from house.until_changed()

    house = play(script)
    assert house.left_over == []                        # dead by the end of the change itself
    assert len(house.refs) == 8
    for _, closed, sizes in house.refs:
        assert [len(record) for record in closed] == sizes, "a closed engine was called again"


def test_the_old_one_is_gone_before_the_new_one_is_built(play):
    """Both at once do not fit in the Pi's memory."""
    alive = []

    def script(house):
        for _ in range(4):
            parts = [weakref.ref(part) for part in house.turns._on[:3]]
            house.during_build.append(lambda parts=parts: alive.extend(
                ref() for ref in parts if ref() is not None))
            yield from house.until_changed()
            yield from house.tap("G")

    assert len(play(script).built) == 5 and alive == []


def test_the_lights_stay_dark_and_the_device_stays_open(play):
    def script(house):
        for _ in range(5):
            yield from house.tap("G")
            yield from house.wait(0.5)
            assert house.device.grids > 0
            before = house.device.grids
            yield from house.until_changed()
            assert house.device.closed == 0
            yield from house.wait(20)
            assert house.device.grids - before < 60, "a dark board is left alone"

    house = play(script)
    assert house.device.lit_in_the_dark == 0
    assert house.boards_asleep == [True] * 5            # so it comes up from the dark, as on any wake
    assert house.device.closed == 1


# ------------------------------------------------------------- what one stage leaves the next

def test_a_stage_goes_on_where_the_one_before_it_left_off(play):
    def script(house):
        for key, met in (("G", ["G"]), ("H", ["G", "H"]), ("J", ["G", "H", "J"])):
            assert house.engine.friends_met == met[:-1]
            assert house.engine.last_friend == (met[-2] if met[:-1] else None)
            yield from house.tap(key)
            assert house.engine.friends_met == met
            yield from house.until_changed()             # the pond
            yield from house.tap("A")
            yield from house.until_changed()

    house = play(script)
    (rng, first), *later = house.chances
    assert first == random.Random(_SEED).getstate()      # as a stage that is alone begins
    assert len(later) == 3 and all(chance is rng for chance, _ in later)
    assert len({state for _, state in house.chances}) == 4
    assert house.left_over == []


def test_a_stage_built_again_after_a_failure_keeps_its_friends(play):
    def script(house):
        yield from house.tap("G")
        yield from house.until_dark()
        yield from house.wait(rotation.DARK_FIRST + 1)
        assert house.staged and house.engine.friends_met == ["G"] and house.engine.last_friend == "G"

    assert play(script, failing={"pond engine": 1}).built == ["stage", "stage"]


# ---------------------------------------------------------------------- the time a build takes

def test_the_time_a_build_took_belongs_to_no_frame(play):
    engines = []

    def script(house):
        for _ in range(4):
            engines.append(house.engine)
            yield from house.until_changed()
            yield from house.tap("G")

    play(script)
    assert max(step for engine in engines for step in engine.steps) <= DARK_FRAME + 1e-6
    assert max(took for engine in engines for took in engine.frame_times) < BUILD / 2


@pytest.mark.parametrize("turn", [1, 2])
def test_a_key_pressed_during_the_build_is_answered_once_by_the_new_one(play, turn):
    pressed_at = []

    def script(house):
        for _ in range(turn - 1):
            yield from house.until_changed()
            yield from house.tap("A")
        old = house.engine

        def press():
            pressed_at.append(house.time.now)
            house.keyboard.waiting += [("G", True), ("G", False)]

        house.during_build.append(press)
        before = old.letters()
        yield from house.until_changed()
        assert house.time.now - pressed_at[0] <= DARK_FRAME + 1e-6, "right after the build"
        yield
        assert not house.engine.asleep and house.engine.woken == 1
        assert house.engine.letters() == ["G"] and old.letters() == before
        assert house.audio.actions == ["G"]

    house = play(script)
    assert len(house.built) == turn + 1
    assert house.keyboard.starts == house.keyboard.stops == 1


def test_a_key_held_across_the_change_comes_up_as_itself(play):
    def script(house):
        yield [("K", True)]
        yield from house.until_changed()
        assert house.engine.asleep and house.engine.actions == []
        yield [("K", False)]
        yield
        assert house.engine.actions == [("hold_end", "K")] and not house.engine.asleep
        yield from house.tap("K")                        # up, so this is a fresh press
        assert house.engine.letters() == ["K"]

    play(script)


@pytest.mark.parametrize("turn", [1, 2])
def test_taps_that_nobody_can_name_still_wake_the_toy(play, turn):
    """More of them than the keyboard's queue holds, all while the change was being built."""
    def script(house):
        for _ in range(turn - 1):
            yield from house.until_changed()
            yield from house.tap("A")
        yield from house.until_changed()
        assert house.engine.asleep
        house.keyboard.keys_lost = True
        yield
        house.keyboard.keys_lost = False
        yield
        assert house.engine.woken == 1 and not house.engine.asleep and house.engine.actions == []
        assert len(house.audio.active_at) == 1, "its music may begin"

    play(script)


# ------------------------------------------------------------------------- the pond's sound

@pytest.fixture
def pond(tmp_path, monkeypatch):
    """``pond(dark=..., voice=...)``: the pond's real sound, as ``Turns`` builds it around a stand-in
    engine, with short cues of the test's own and ``music.tunes = "always"``."""
    from lilypad.audio.music import NOTE_MIDIS
    from lilypad.audio.synth import CUE_VERSION
    from lilypad.audio.tunes import TUNE_NAMES
    sounds = tmp_path / "assets" / "sounds" / "generated"
    (sounds / "voice").mkdir(parents=True)
    (sounds / "cues.version").write_text(str(CUE_VERSION), encoding="ascii")
    cues = {"pop", "boing", "whoosh", "boom", "sparkle", "drum", "roar", "chord", "chord_mash",
            "celebration", *animals.ANIMAL_VOICES.values(), *(f"tune_{tune}" for tune in TUNE_NAMES),
            *(f"note_{midi}" for midi in NOTE_MIDIS), *(f"chime{i}" for i in range(6)),
            *(f"count_{i}" for i in range(10)), *(f"voice/{i}" for i in range(1, 11)),
            *(f"voice/{chr(i)}" for i in range(ord("A"), ord("Z") + 1))}
    for name in cues:
        with wave.open(str(sounds / f"{name}.wav"), "wb") as clip:
            clip.setparams((2, 2, 22050, 0, "NONE", "not compressed"))
            clip.writeframes(bytes(4 * 22050 // 10))
    monkeypatch.chdir(tmp_path)
    house = House(SimpleNamespace(now=0.0), 0.0)
    monkeypatch.setattr(rotation.EffectEngine, "from_config",
                        lambda *args, **kwargs: Engine(house, False))
    built = []

    def make(*, dark, voice="narrator"):
        cfg = config.load(_config(tmp_path, more='[music]\ntunes = "always"\n'
                                                 f'[audio]\nvoice = "{voice}"\n'))
        turns = rotation.Turns(cfg, (160, 90), root=None, kiosk=False, lighting="mock",
                               play=SimpleNamespace(on_animal=lambda name, now: None))
        built.append(turns._build(False, dark=dark))
        return built[-1].audio

    yield SimpleNamespace(make=make, sounds=sounds)
    pygame.mixer.init()
    pygame.mixer.stop()
    pygame.mixer.music.stop()
    pygame.mixer.music.unload()
    pygame.mixer.set_reserved(0)


def _music():
    return pygame.mixer.music.get_busy()


def test_the_ponds_endless_tune_starts_at_once_in_the_light(pond):
    pond.make(dark=False)
    assert _music()


@pytest.mark.parametrize("wakes", [
    lambda audio: audio.notify_activity(2.0),                       # any key, a lone Shift too
    lambda audio: audio.on_action(Action("hold_end", key="K")),     # a held key that comes up
], ids=["key", "release"])
def test_a_pond_built_in_the_dark_keeps_its_endless_tune_for_the_first_key(pond, wakes):
    audio = pond.make(dark=True)
    for i in range(20):
        audio.tick(1.0 + i / 20)
        audio.set_idle(False)
    assert not _music()
    wakes(audio)
    assert _music()
    playing = audio._tune_index
    audio.on_action(classify("G"))
    audio.notify_activity(2.1)
    assert audio._tune_index == playing, "started once"


def test_only_a_pond_built_in_the_dark_is_told_so(play):
    def script(house):
        if not house.staged:
            return
        yield from house.until_changed()

    assert play(script, mode="classic").ponds_dark == [False]
    assert play(script).ponds_dark == [True]


@pytest.mark.parametrize("voice", ["narrator", "espeak"])
def test_sounds_the_card_has_corrupted_do_not_stop_the_pond(pond, caplog, voice):
    """Every file at once, and every key, as if each were the one that wakes it."""
    for path in pond.sounds.rglob("*.wav"):
        path.write_bytes(path.read_bytes()[:20])
    audio = pond.make(dark=True, voice=voice)
    keys = [*"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "SPACE", "ENTER", "UP", "ESC", "F1", "F7", "MUTE",
            "DELETE", "KP5", "F13"]
    actions = [*map(classify, keys), Action("mash_start"), Action("chord", key="H", keys=("G", "H"))]
    for _ in range(2):
        for action in actions:
            audio.on_action(action)
            audio.notify_activity(1.0)
            audio.tick(1.0)
    audio.storybook_shown("G", "giraffe", "press")
    audio.on_celebration()
    told = [r.getMessage() for r in caplog.records if "cannot be read" in r.getMessage()]
    assert told and len(told) == len(set(told)), "each is logged once"


# ----------------------------------------------------------------------------- ways out

def _leave(house):
    yield [(key, True) for key in EXIT_COMBO]
    yield from house.wait(5)
    raise AssertionError("the combo did not leave")


@pytest.mark.parametrize("when", ["before", "in the dark", "during", "after"])
def test_the_parent_can_always_leave_and_the_card_has_the_whole_session(play, when):
    def script(house):
        yield from house.tap("G")
        if when == "in the dark":
            yield from house.until_dark()
        elif when == "during":
            house.during_build.append(
                lambda: house.keyboard.waiting.extend((key, True) for key in EXIT_COMBO))
            yield from house.until_changed()
            yield from house.wait(2)
            raise AssertionError("the combo did not leave")
        elif when == "after":
            yield from house.until_changed()
            yield from house.tap("H")
            yield from house.until_changed()
            yield from house.tap("J")
        yield from _leave(house)

    house = play(script, summary=1)
    pressed = {"after": {"G", "H", "J"}}.get(when, {"G"})
    assert house.summary.letters_found == pressed
    assert house.summary.animals_seen == {f"{key} animal" for key in pressed}
    assert house.summary.presses == len(pressed)
    assert house.device.closed == house.keyboard.stops == 1


@pytest.mark.parametrize("how", ["sigterm", "quit"])
def test_a_shutdown_during_a_build_is_heard_right_after_it(play, how):
    def script(house):
        def shut_down():
            if how == "sigterm":
                app._request_stop()
            else:
                house.keyboard.quit_requested = True

        house.during_build.append(shut_down)
        yield from house.until_changed()
        yield
        raise AssertionError("still running")

    house = play(script)
    assert house.built == ["stage", "pond"] and len(house.latest) <= 1
    assert house.device.closed == 1


def test_no_build_starts_once_the_app_is_leaving(play):
    def script(house):
        yield from house.until_dark()
        while house.time.now - house.turns._dark_since < rotation.DARK_FIRST:
            yield
        house.keyboard.quit_requested = True             # in the frame the change falls due
        yield

    assert play(script).built == ["stage"]


# -------------------------------------------------------------------- when a build fails

@pytest.mark.parametrize("part", ["pond engine", "pond audio"])
def test_a_change_that_fails_brings_the_old_one_back_for_good(play, caplog, part):
    def script(house):
        yield from house.until_dark()
        yield from house.wait(rotation.DARK_FIRST + 1)
        assert house.staged and house.engine.asleep and not house.engine.closed
        assert house.engine.actions == []
        yield from house.tap("G")
        assert house.engine.letters() == ["G"] and house.audio.met == ["G animal"]
        yield from house.until_dark()
        yield from house.wait(120)

    house = play(script, failing={part: 1})
    assert house.built == (["stage", "stage"] if part == "pond engine" else ["stage", "pond", "stage"])
    assert house.closed == house.built, "what was half built is closed too"
    (record,) = [r for r in caplog.records if r.name == "lilypad.rotation" and r.levelno >= logging.ERROR]
    assert record.exc_info and f"no {part}" in str(record.exc_info[1])
    assert house.device.lit_in_the_dark == 0 and house.device.closed == 1


def test_a_pond_that_fails_to_bring_the_stage_stays_the_pond(play):
    def script(house):
        yield from house.until_changed()
        house.failing["stage engine"] = 1
        yield from house.tap("G")
        yield from house.until_dark()
        yield from house.wait(120)
        assert not house.staged and house.engine.asleep

    assert play(script).built == ["stage", "pond", "pond"]


def test_when_neither_can_be_built_the_program_ends_in_error(play, caplog):
    def script(house):
        house.failing.update({"pond engine": 1, "stage engine": 1})
        yield from house.wait(60)

    house = play(script, code=1)                         # systemd starts it again
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert ["no pond engine" in str(errors[0].exc_info[1]), "no stage engine" in str(errors[1].exc_info[1])] \
        == [True, True]
    assert house.device.closed == house.keyboard.stops == 1


# --------------------------------------------------------------- the real stage and pond

def _script(what, folder, *, timeout=150):
    """Run this file as a program, in a process of its own; returns what it found."""
    out = folder / f"{what}.json"
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"), SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
               PYTHONIOENCODING="utf-8")
    env.pop("LILYPAD_ART_DIR", None)
    run = subprocess.run([sys.executable, str(Path(__file__).resolve()), what, str(out)], cwd=REPO, env=env,
                         capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    assert run.returncode == 0, run.stderr[-4000:]
    assert "Traceback" not in run.stderr, run.stderr[-4000:]
    return json.loads(out.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def evening(tmp_path_factory):
    return _script("evening", tmp_path_factory.mktemp("evening"))


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    return _script("parts", tmp_path_factory.mktemp("parts"))


def test_the_real_program_takes_turns_and_every_key_is_answered(evening):
    turns = evening["turns"]
    assert [turn["name"] for turn in turns] == ["stage", "pond", "stage", "pond", "stage"]
    for turn in turns:
        # One key in, one animal out: to the stats and to the sound engine on screen.
        assert turn["met"] == ["giraffe"] and turn["shown"] == ["giraffe"], turn
        assert turn["lit"], turn
    assert evening["code"] == 0
    assert evening["presses"] == len(turns) and evening["counts"] == {"giraffe": len(turns)}


def test_every_real_stage_is_joined_to_its_sound(evening):
    for turn in evening["turns"]:
        if turn["name"] == "stage":
            assert turn["gates"] == ["open", "evening"] and turn["real_lengths"], turn


def test_the_dark_lasts_five_seconds_before_a_change():
    assert rotation.DARK_FIRST == 5.0


def test_nothing_of_a_real_experience_outlives_its_turn(evening):
    assert [change["alive"] for change in evening["changes"]] == [[]] * 4


def test_every_real_turn_has_a_working_mixer_like_the_first(evening):
    for turn in evening["turns"]:
        assert turn["sounds"]
        assert turn["mixer"] == evening["turns"][0]["mixer"] and turn["mixer"]
        # The narrator's own channel in the pond, two each for the narrator and the friends on stage.
        assert turn["free_channels"] == 16 - (4 if turn["name"] == "stage" else 1), turn


def test_a_pond_without_a_narrator_gets_every_channel_after_the_stage(parts):
    assert parts["espeak_free_channels"] == 16


@pytest.mark.parametrize("sleep", ["300.0", "0"])
def test_a_pond_built_in_the_dark_stays_dark_and_does_nothing(parts, sleep):
    """An hour of it: no attract show, no card, no music, and the first key starts the clocks."""
    pond = parts["dark_pond"][sleep]
    assert pond["black"] and pond["asleep"]
    assert not pond["attract"] and pond["effects"] == 0 and pond["showing"] is None
    assert pond["awake_after_key"] and pond["effects_after_key"] > 0
    assert not pond["attract_after_key"]


def test_the_real_pond_wakes_when_a_held_key_comes_up(parts):
    """As it does with no change before it; the stand-in pond above does the same."""
    assert parts["asleep_after_release"] is False


def test_the_ponds_art_does_not_change_the_stage(parts):
    before, after = parts["stage_frames"]
    assert before == after and len(set(before)) > 3


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads resident memory from /proc")
def test_memory_levels_after_the_second_cycle(tmp_path):
    cycles = _script("memory", tmp_path)["mb"]
    assert len(cycles) == 6
    assert max(cycles[2:]) - cycles[1] < 12, cycles


# --------------------------------------------------------------------- run as a program

def _config(folder: Path, **changes):
    values = dict(mode="shuffle", sleep=3.0, night=0.02, summary=1, width=640, height=360, more="")
    path = folder / "rotation.toml"
    path.write_text(CONFIG.format(**{**values, **changes}), encoding="utf-8")
    return path


def _free_channels() -> int:
    """How many sounds can start at once: every channel that is not reserved."""
    pygame.mixer.stop()
    silence, count = pygame.mixer.Sound(buffer=bytes(400_000)), 0
    while silence.play() is not None:
        count += 1
    pygame.mixer.stop()
    return count


def _evening(folder: Path) -> dict:
    """The real ``main()`` on simulated time: a key in each of five turns, then the exit combo."""
    world = SimulatedTime()
    time.monotonic, pygame.time.Clock = world, world.Clock
    found = {"turns": [], "changes": []}
    house = House(world, 0.0)

    class Turns(rotation.Turns):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            house.turns = self

        def change(self):
            parts = [(type(part).__name__, weakref.ref(part)) for part in self._on[:3]]
            on = super().change()
            house.built.append("")
            found["changes"].append({"alive": [name for name, ref in parts if ref() is not None]})
            return on

    class Play(app.ComboFilter):
        def on_animal(self, name, t):
            shown.append(name)
            super().on_animal(name, t)

    shown = []

    def script(house):
        for turn in range(5):
            if turn:
                yield from house.until_changed()
                assert house.engine.asleep
            shown.clear()
            yield from house.tap("G")
            yield from house.wait(1.0)
            colour = pygame.transform.average_color(pygame.display.get_surface())[:3]
            met, joined = sorted(house.audio._animals_met), {}
            if house.staged:                     # keeps no reference to the parts of a turn
                gates = [house.audio.party_gate()]
                yield from house.until_dark()
                joined = {"gates": gates + [house.audio.party_gate()], "real_lengths":
                          house.engine.name_seconds == house.audio.name_seconds}
            found["turns"].append({
                "name": "stage" if house.staged else "pond", "shown": list(shown),
                "met": met, "lit": sum(colour) > 30,
                "sounds": house.audio._enabled, "mixer": pygame.mixer.get_init(),
                "free_channels": _free_channels(), **joined})
        yield from _leave(house)

    def summary(screen, stats, *args, **kwargs):
        found.update(presses=stats.presses, counts=stats.animal_counts)

    app.Turns, app.ComboFilter, app.run_summary = Turns, Play, summary
    sdl_backend.SdlInputBackend = lambda: Keyboard(house, script)
    found["code"] = app.main(["--dev", "--config", str(_config(folder)), "--lighting", "mock"])
    return found


class _Rooms:
    """``Turns`` without a loop."""

    def __init__(self, folder: Path, change=lambda cfg: cfg, **settings):
        from lilypad.effects.assets import asset_root
        self.cfg = change(config.load(_config(folder, **settings)))
        self.screen = pygame.display.set_mode(self.cfg.display.dev_window)
        root = asset_root(kiosk=False)
        animal_art.set_art_mode(self.cfg.effects.animal_art, root=root)
        critter.set_pip_art(self.cfg.effects.pip_art, root=root)
        play = SimpleNamespace(on_animal=lambda name, now: None)
        self.new_turns = lambda: rotation.Turns(self.cfg, self.screen.get_size(), root=root,
                                                kiosk=False, lighting="mock", play=play)
        self.turns = self.new_turns()

    def frames(self, engine, now, count=40, dt=1 / 20):
        """A letter, and what the screen showed after it."""
        seen = []
        engine.wake(now)
        for i in range(count):
            if i == 1:
                engine.spawn(classify("G"), now)
            engine.update(dt, now)
            engine.draw(self.screen)
            if i % 5 == 0:
                seen.append(hashlib.sha256(pygame.image.tobytes(self.screen, "RGB")).hexdigest())
            now += dt
        return seen


def _parts(folder: Path) -> dict:
    found = {"dark_pond": {}}
    pygame.init()

    rooms = _Rooms(folder)
    stages = [rooms.frames(rooms.turns.start().engine, 5000.0)]
    rooms.turns.change()
    rooms.turns.change()
    # A stage that was built dark wakes into a dawn or not as it likes: compare like with like.
    rooms.turns._put_away()
    rooms.turns.close()
    rooms.turns = rooms.new_turns()     # whose first stage starts from the same chance, too
    stages.append(rooms.frames(rooms.turns.start().engine, 5000.0))
    found["stage_frames"] = stages
    rooms.turns.close()

    def no_narrator(cfg):
        return dataclasses.replace(cfg, audio=dataclasses.replace(cfg.audio, voice="espeak"))

    for sleep in ("300.0", "0"):
        pygame.mixer.init()
        rooms = _Rooms(folder, no_narrator, sleep=sleep)
        rooms.turns.start()
        engine = rooms.turns.change().engine
        found["espeak_free_channels"] = _free_channels()
        now, attract, effects, showing = time.monotonic(), False, 0, None
        for _ in range(3600):
            now += 1.0
            engine.update(0.1, now)
            attract = attract or engine.attract is not None
            effects = max(effects, len([e for e in engine.effects if type(e).__name__ != "Rings"]))
            showing = showing or engine.storybook.showing
        rooms.screen.fill((90, 90, 90))
        engine.draw(rooms.screen)
        dark = {"asleep": engine.asleep, "attract": attract, "effects": effects, "showing": showing,
                "black": pygame.transform.average_color(rooms.screen)[:3] == (0, 0, 0)}
        rooms.frames(engine, now)
        found["dark_pond"][sleep] = {**dark, "awake_after_key": not engine.asleep,
                                     "effects_after_key": len(engine.effects),
                                     "attract_after_key": engine.attract is not None}
        engine = rooms.turns.change().engine
        engine = rooms.turns.change().engine
        engine.spawn(Action("hold_end", key="K"), time.monotonic())
        found["asleep_after_release"] = engine.asleep
        del engine
        rooms.turns.close()
    return found


def _memory(folder: Path) -> dict:
    def resident():
        gc.collect()
        pages = int(Path("/proc/self/statm").read_text().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / 1e6

    pygame.init()
    rooms, sizes = _Rooms(folder), []
    rooms.frames(rooms.turns.start().engine, time.monotonic())
    for _ in range(6):
        for _ in range(2):
            on = rooms.turns.change()
            rooms.frames(on.engine, time.monotonic())
            del on
        sizes.append(round(resident(), 1))
    rooms.turns.close()
    return {"mb": sizes}


if __name__ == "__main__":
    what, target = sys.argv[1], Path(sys.argv[2])
    result = {"evening": _evening, "parts": _parts, "memory": _memory}[what](target.parent)
    target.write_text(json.dumps(result), encoding="utf-8")
