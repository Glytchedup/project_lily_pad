"""The idle ladder (docs/stage/SPEC-16-idle-ladder.md, 16.3 and 16.4): rest, the show, a nap, and
the key that ends it. The rule above all others: any key always wakes the toy and does its thing."""

import random
from dataclasses import replace
from pathlib import Path

import pygame
import pytest

from lilypad import config
from lilypad.input.base import KeyEvent
from lilypad.input.mapper import KeyMapper
from lilypad.stage import cast, runtime
from lilypad.stage.art import MOON, SUN, PageGrade
from lilypad.stage.night import DUSK_SECONDS, FADE_AT, FADE_SECONDS, SAY_AFTER, SLEEPER_AT

ROOT = Path("src/lilypad/assets")
SIZE = (640, 360)
FRAME = 1 / 60
COMBO = ("LEFTSHIFT", "RIGHTSHIFT", "ENTER")
GOODNIGHT = DUSK_SECONDS                                 # these are counted from the start of dusk
RISES = GOODNIGHT + SLEEPER_AT
BLACK = GOODNIGHT + FADE_AT + FADE_SECONDS
LULLABY, STOP = ("lullaby", ""), ("lullaby", "stop")


class House:
    """The stage as the loop runs it, keys through the real mapper, with frames of any length."""

    def __init__(self, size=SIZE, **stage):
        cfg = config.load(Path("config.toml"))
        self.cfg = replace(cfg, stage=replace(cfg.stage, **stage))
        pygame.init()
        pygame.display.set_mode(size)
        self.engine = runtime.build_engine(size, self.cfg, root=ROOT, rng=random.Random(5))
        self.engine.name_seconds, self.engine.voice_seconds = lambda name: 0.6, lambda name: 0.8
        self.night, self.show = self.engine.night, self.engine.idle_show
        self.met, self.cues, self.held = [], [], set()
        self.engine.on_animal = lambda name, now: self.met.append(name)
        self.mapper = KeyMapper(chord_window=self.cfg.effects.chord_window)
        self.now = 100.0
        self.frame(0.0)

    def frame(self, dt=FRAME, down=(), up=()):
        """One turn of the loop: the keys that came up and went down since the last, and a frame."""
        self.now += dt
        now, engine = self.now, self.engine
        for key, pressed in (*((key, False) for key in up), *((key, True) for key in down)):
            (self.held.add if pressed else self.held.discard)(key)
            if pressed:
                engine.wake(now)
            for action in self.mapper.feed(KeyEvent(key, pressed, now)):
                engine.spawn(action, now)
        for action in self.mapper.poll_holds(now):
            engine.spawn(action, now)
        engine.parent_keys(frozenset(self.held), now)
        engine.update(dt, now)
        self.cues += [(now, cue) for cue in engine.drain_cues()]

    def run(self, seconds, step=FRAME):
        end = self.now + seconds
        while self.now < end - 1e-6:
            self.frame(min(step, end - self.now))

    def until(self, done, limit, step=FRAME):
        end = self.now + limit
        while not done():
            assert self.now < end, f"not within {limit} s"
            self.frame(step)

    def tap(self, *keys):
        """Down on one frame, up on the next."""
        self.frame(down=keys)
        self.frame(up=keys)

    def nap(self, into=0.0):
        """Nobody comes until ``into`` seconds of an evening have gone by. Fine frames at the end."""
        self.until(lambda: self.engine.phase == "dusk", 700.0)
        assert self.night.nap
        began = self.now
        if into > 1.0:
            self.run(into - 0.5, step=0.05)
        self.run(began + into - self.now)

    def heard(self, since=0.0, *kinds):
        """``(kind, name)`` of every cue but the taps."""
        return [(cue.kind, cue.name) for at, cue in self.cues
                if at >= since - 1e-9 and cue.kind != "tap" and (not kinds or cue.kind in kinds)]


SHORT = dict(attract_minutes=0.0, night_minutes=0.02)    # the sun sets after 1.2 s


# ----------------------------------------------------------------- the rungs

def test_the_rungs_come_when_the_settings_say():
    house = House(attract_minutes=0.5, night_minutes=0.25)
    house.tap("LEFTSHIFT")
    touched = house.now - FRAME
    house.until(lambda: house.show.active, 40.0)
    assert house.now - touched == pytest.approx(30.0, abs=0.05)
    house.until(lambda: house.engine.phase == "dusk", 40.0)
    assert house.now - touched == pytest.approx(45.0, abs=0.1)
    assert house.night.nap and not house.show.active
    dusk = house.now
    house.until(lambda: house.engine.asleep, 90.0)
    assert house.now - dusk == pytest.approx(BLACK, abs=0.1)
    assert house.engine.phase == "night" and house.engine.day_over
    house.run(3600.0, step=5.0)
    assert house.engine.asleep and house.engine.day_over


def test_a_key_starts_the_wait_again():
    house = House(attract_minutes=0.1, night_minutes=0.1)
    for _ in range(12):
        house.tap("LEFTSHIFT")
        house.run(5.8)
        assert not house.show.active and house.engine.phase == "day"
    house.run(0.5)
    assert house.show.active


@pytest.mark.parametrize("attract, night, shows, dusk_at", [
    (0.0, 0.1, False, 6.0), (0.1, 0.0, True, None), (0.0, 0.0, False, None), (0.05, 0.05, True, 6.0)])
def test_nought_leaves_a_rung_out(attract, night, shows, dusk_at):
    house = House(attract_minutes=attract, night_minutes=night)
    start, seen, dusk = house.now, False, None
    while house.now - start < 30.0 and dusk is None:
        house.frame()
        seen |= house.show.active
        if house.engine.phase != "day":
            dusk = house.now - start
        assert not house.engine.asleep
    assert seen == shows
    assert dusk == (None if dusk_at is None else pytest.approx(dusk_at, abs=0.1))


def test_the_screen_timeout_of_the_pond_means_nothing_here():
    house = House(attract_minutes=0.0, night_minutes=0.0)
    assert house.cfg.display.sleep_timeout > 0
    house.run(house.cfg.display.sleep_timeout * 2, step=1.0)
    assert not house.engine.asleep and house.engine.phase == "day"


@pytest.mark.parametrize("key", ["C", "0"])
def test_very_small_times_catch_a_friend_still_up(key):
    """The rungs come over a friend, or ducklings, that are still there: it dozes and goes."""
    house = House(attract_minutes=0.01, night_minutes=0.01)
    house.tap(key)
    house.until(lambda: house.engine.phase == "dusk", 3.0)
    assert house.engine.subjects() and house.show.figures == []       # the show waited for them
    house.until(lambda: not house.engine.subjects(), 15.0)
    house.until(lambda: house.engine.asleep, 90.0, step=0.05)
    house.tap("D")
    assert house.engine.phase == "day" and house.engine.friend == "duck"


# --------------------------------------------------------------- the lullaby

def test_the_lullaby_begins_on_dusks_first_frame_and_stops_before_the_dark():
    house = House(**SHORT)
    house.nap()
    assert [(at, cue.name) for at, cue in house.cues if cue.kind == "lullaby"] == [(house.now, "")]
    house.until(lambda: house.engine.asleep, 90.0, step=0.05)
    assert house.heard(0.0, "lullaby") == [LULLABY, STOP]
    assert house.cues[-1][0] == house.now                          # as it went black, not before
    dark = house.now
    house.run(20.0, step=0.5)
    house.tap("LEFTSHIFT")
    assert house.heard(dark + FRAME) == [STOP]                     # and on the new day


def test_a_bedtime_has_the_lullaby_too():
    house = House()
    house.frame(down=COMBO)
    house.until(lambda: house.engine.phase == "dusk", 3.0)
    assert not house.night.nap and house.heard(house.now) == [LULLABY]


def test_the_lullaby_can_be_turned_off():
    house = House(lullaby=False, **SHORT)
    house.until(lambda: house.engine.asleep, 90.0, step=0.05)
    house.tap("C")
    assert LULLABY not in house.heard()


# -------------------------------------------------------- the key that ends a nap

#: Seconds into the evening: every place where something begins, ends or is on its way.
FIRST_FRAMES = [n * FRAME for n in range(4)]
AROUND = [edge + n * FRAME for edge in (GOODNIGHT, RISES, RISES + SAY_AFTER, GOODNIGHT + FADE_AT, BLACK)
          for n in range(-3, 4)]
JUST_RISEN = [RISES + n * FRAME for n in range(4, 34, 3)]         # a new subject waits 0.5 s
WITHIN = [5.0, 30.0, 59.0, 65.0, 75.0, BLACK + 1.0, BLACK + 100.0]
MOMENTS = sorted((*FIRST_FRAMES, *AROUND, *JUST_RISEN, *WITHIN))
SOME = sorted((*FIRST_FRAMES[:2], 30.0, GOODNIGHT, RISES - FRAME, RISES, RISES + FRAME, RISES + 0.3,
               BLACK - FRAME, BLACK, BLACK + FRAME, BLACK + 5.0))


def test_a_letter_at_any_moment_of_a_nap_brings_its_friend_at_once_and_only_once():
    house = House(**SHORT)
    for i, moment in enumerate(MOMENTS):
        house.nap(moment)
        key, name = (("C", "cow"), ("D", "duck"))[i % 2]          # the sleeper, and another
        if i % 4 == 3:
            key, name = (("D", "duck"), ("C", "cow"))[i % 2]
        days, met, at = house.night.new_days, len(house.met), house.now + FRAME
        house.frame(down=[key])
        assert house.engine.friend == name, moment
        assert house.engine.phase == "day" and not house.engine.asleep and not house.night.nap
        assert house.night.new_days == days + 1 and house.met[met:] == [name], moment
        assert len(house.engine.subjects()) <= 2, moment
        assert not house.engine.companions.asleep and not house.engine.friend_up.sleepy
        house.frame(up=[key])
        house.run(1.1)                                            # before the sun sets again
        assert house.heard(at, "name") == [("name", name)], moment
        assert house.heard(at, "voice") == [("voice", name)], moment
        assert house.heard(at, "say", "lullaby") == [STOP], moment


@pytest.mark.parametrize("key", ["D", "C", "G"])
def test_the_sleeping_friends_own_key_wakes_that_one_and_no_double(key):
    house = House()
    house.tap(key)
    house.nap()
    house.until(lambda: house.engine.phase == "goodnight" and house.engine.friend_up, 200.0)
    house.run(3.0)
    name = house.engine.friend_up.name
    assert name == cast.friend_for_key(key)
    at = house.now
    house.frame(down=[key])
    words = []
    for i in range(60):
        assert [who for who, _ in house.engine.subjects()] == [name]
        words.append(house.engine.friend_up.word_alpha(house.now))
        house.frame(up=[key] if i == 0 else ())
    assert words[0] == 0.0 and words == sorted(words) and words[-1] == 1.0   # it fades in, as ever
    friend = house.engine.friend_up
    assert friend.name == name and not friend.sleepy
    assert ("name", name) in house.heard(at, "name")


def test_a_digit_at_any_moment_of_a_nap_counts_from_one():
    house = House(**SHORT)
    for moment in SOME:
        house.nap(moment)
        at = house.now + FRAME
        house.frame(down=["3"])
        assert [name for name, _ in house.engine.subjects()][-1] == "ducklings", moment
        assert [cue.n for t, cue in house.cues if cue.kind == "count" and t >= at] == [1], moment
        assert house.engine.phase == "day"
        house.frame(up=["3"])


def test_a_lone_shift_ends_a_nap_and_brings_nobody():
    house = House(**SHORT)
    for moment in SOME:
        house.nap(moment)
        days, at = house.night.new_days, house.now + FRAME
        house.tap("LEFTSHIFT")
        assert house.engine.phase == "day" and not house.engine.asleep, moment
        assert house.night.new_days == days + 1
        assert house.engine.friend is None
        assert set(house.heard(at)) <= {STOP, ("hush", "")}
        house.run(0.3)
        assert house.engine.subjects() == [], moment


@pytest.mark.parametrize("together", [True, False])
def test_a_palm_slap_ends_a_nap_once_and_gets_one_thud(together):
    house = House(**SHORT)
    for moment in SOME:
        house.nap(moment)
        days, met, at = house.night.new_days, len(house.met), house.now + FRAME
        slap = ("D", "F", "G", "V", "R")
        for keys in ([slap] if together else [[key] for key in slap]):
            house.frame(down=keys)
        assert house.engine.friend == "duck" and house.met[met:] == ["duck"], moment
        assert house.night.new_days == days + 1
        assert house.heard(at, "thud") == [("thud", "")], moment
        house.frame(up=slap)


def test_no_figure_still_going_down_can_refuse_the_waking_key():
    """Times so small that the sun sets while one friend is still making way for the next."""
    house = House(attract_minutes=0.0, night_minutes=0.0005)      # 0.03 s
    crowded = 0
    for first, second in (("C", "D"), ("3", "D"), ("C", "3")):
        for frames in range(30):
            house.tap(first)
            house.run(1.0)
            house.frame(down=[first, second][1:])
            house.until(lambda: house.engine.phase == "dusk", 1.0)
            house.run(frames * FRAME)
            house.frame(up=[second])
            crowded += len(house.engine.subjects()) >= 2
            house.frame(down=["F"])
            assert house.engine.friend == "fox", (first, second, frames)
            assert len(house.engine.subjects()) <= 2
            house.frame(up=["F"])
    assert crowded


def test_a_key_held_back_by_an_old_slap_does_not_take_the_waking_keys_place():
    house = House(attract_minutes=0.0, night_minutes=0.0005)
    house.tap("TAB", "CAPSLOCK", "ESC")                          # a slap: the next key waits 0.15 s
    house.run(0.3)
    house.frame(down=["C"])
    house.until(lambda: house.engine.phase == "dusk", 1.0)
    house.run(0.2)
    house.frame(up=["C"])
    house.frame(down=["D"])
    assert house.engine.friend == "duck"


def test_a_frame_of_several_seconds_neither_skips_the_sunset_nor_loses_a_key():
    house = House(attract_minutes=0.05, night_minutes=0.05)
    house.tap("LEFTSHIFT")
    house.frame(9.0)                                              # past both rungs at once
    house.until(lambda: house.engine.phase == "dusk", 0.2)
    assert house.night.grade(house.now) == PageGrade() and house.heard()[-1] == LULLABY
    for stall in (0.5, 9.0, 61.0, 100.0, 1000.0):                 # and it ends with a key
        house.nap(0.1) if house.engine.phase == "day" else None
        house.frame(stall, down=["C"])
        assert house.engine.friend == "cow" and house.engine.phase == "day", stall
        house.frame(up=["C"])
        house.frame(stall, down=["D"])                            # by day too
        assert house.engine.friend == "duck" and house.engine.phase == "day", stall
        house.frame(up=["D"])


# ------------------------------------------------------------------ the light

@pytest.mark.parametrize("light, day", [("day", PageGrade()), ("moon", PageGrade(night=1.0, disc=MOON))])
def test_the_new_day_climbs_from_the_light_the_nap_was_in(light, day):
    house = House(light=light, **SHORT)
    for moment in (0.0, 20.0, 40.0, 65.0, BLACK + 10.0):
        house.nap(moment)
        before = house.night.grade(house.now + FRAME)
        house.frame(down=["LEFTSHIFT"])
        assert house.night.grade(house.now) == before, moment
        climb = [house.night.grade(house.now + 0.5 * i) for i in range(7)]
        assert [g.level for g in climb] == sorted(g.level for g in climb)
        assert climb[-1] == day
        assert (before.disc == (SUN if light == "day" else MOON)) == (moment == 0.0)
        house.frame(up=["LEFTSHIFT"])


def test_the_page_is_lit_on_the_very_frame_of_the_waking_key():
    house = House(**SHORT)
    house.nap(BLACK + 5.0)
    surface = pygame.Surface(SIZE)
    house.engine.draw(surface)
    assert pygame.transform.average_color(surface)[:3] == (0, 0, 0)
    house.frame(down=["C"])
    house.engine.draw(surface)
    assert sum(pygame.transform.average_color(surface)[:3]) > 60


# --------------------------------------------------------------- naps and bedtimes

@pytest.mark.parametrize("moment", [None, 0.0, 30.0, RISES, BLACK + 5.0])
def test_the_parents_combo_in_the_show_or_a_nap_asks_for_a_bedtime(moment):
    """Its first key ends the nap; held on, the same keys are heard in full."""
    house = House(attract_minutes=0.05, night_minutes=0.5)
    if moment is None:
        house.until(lambda: house.show.figures, 10.0)
    else:
        house.nap(moment)
    days = house.night.new_days
    house.frame(down=COMBO)
    assert house.engine.phase == "day" and not house.show.active
    assert house.night.new_days == days + (moment is not None)
    house.until(lambda: house.engine.phase == "dusk", house.cfg.stage.goodnight_hold + 0.2)
    assert not house.night.nap
    house.frame(up=COMBO)
    house.tap("C")                                                # sleepy, as at any bedtime
    assert house.engine.phase == "dusk" and house.engine.friend_up.sleepy
    house.until(lambda: house.engine.asleep, 90.0, step=0.05)
    assert not house.engine.day_over
    house.tap("D")
    assert house.engine.phase == "night" and house.night.new_days == days + (moment is not None)


def test_a_combo_that_was_down_before_the_nap_began_makes_it_a_bedtime():
    house = House(attract_minutes=0.0, night_minutes=0.01)        # shorter than the hold
    house.frame(down=COMBO)
    house.until(lambda: house.engine.phase == "dusk", 1.0)
    assert house.night.nap
    house.run(house.cfg.stage.goodnight_hold)
    assert house.engine.phase == "dusk" and not house.night.nap


@pytest.mark.parametrize("attract", [0.0, 0.02])
def test_play_time_brings_a_bedtime_also_during_the_show(attract):
    house = House(wind_down_minutes=0.1, attract_minutes=attract, night_minutes=10.0)
    house.tap("LEFTSHIFT")
    shown = False
    while house.engine.phase == "day":
        house.frame()
        shown |= bool(house.show.figures)
        assert house.now < 110.0
    assert shown == (attract > 0) and not house.night.nap
    house.run(0.2)
    assert house.show.bounds(house.now) == []                     # nobody is left on the page
    house.tap("C")
    assert house.engine.phase == "dusk" and house.engine.friend_up.sleepy


def test_when_the_play_time_and_the_wait_run_out_together_it_is_bedtime():
    """The sunset is already a few frames on its way when the play time runs out."""
    for early in (0.0, 1.0, 2.0, 3.0):
        house = House(wind_down_minutes=0.1, attract_minutes=0.0, night_minutes=0.1 - early * FRAME / 60)
        house.tap("LEFTSHIFT")
        house.until(lambda: house.engine.phase == "dusk", 7.0)
        assert not house.night.nap, early


def test_the_combo_that_wakes_a_bedtime_slept_out_does_not_also_start_the_next():
    """Unlike a nap's: a bedtime's morning takes the whole hold."""
    house = House(rest_minutes=0.1)
    house.frame(down=COMBO)
    house.until(lambda: house.engine.phase == "dusk", 3.0)
    house.frame(up=COMBO)
    house.until(lambda: house.engine.asleep, 90.0, step=0.05)
    house.run(10.0, step=0.5)
    house.frame(down=COMBO)
    assert house.engine.phase == "day"
    house.run(5.0)
    assert house.engine.phase == "day" and house.night.new_days == 1


def test_the_combo_that_runs_out_on_a_black_screen_begins_one_new_day():
    house = House(rest_minutes=0.0)                               # any dark at all is a rest
    house.engine.parent_keys(frozenset(COMBO), house.now)
    house.frame(down=COMBO)
    house.until(lambda: house.engine.phase == "dusk", 3.0)
    house.frame(up=COMBO)
    house.until(lambda: house.engine.asleep, 90.0, step=0.05)
    for _ in range(140):                                          # held, and no key-down heard
        house.now += FRAME
        house.engine.parent_keys(frozenset(COMBO), house.now)
        house.engine.update(FRAME, house.now)
    assert house.engine.phase == "day" and house.night.new_days == 1 and not house.engine.asleep


# ------------------------------------------------------------- the day that is over

def test_day_over_is_the_dark_after_a_nap_and_nothing_else():
    house = House(attract_minutes=0.02, night_minutes=0.02)
    while not house.engine.asleep:
        assert not house.engine.day_over
        house.frame(0.05)
    assert house.engine.day_over
    house.tap("LEFTSHIFT")
    assert not house.engine.day_over


def test_a_stage_that_starts_dark_waits_without_a_sound_for_its_first_key():
    house = House()
    fresh = runtime.build_engine(SIZE, house.cfg, root=ROOT, rng=random.Random(5))
    house.engine, house.night, house.show = fresh, fresh.night, fresh.idle_show
    fresh.start_dark(house.now)
    assert fresh.asleep and fresh.day_over and runtime.party_gate(fresh) == "evening"
    surface = pygame.Surface(SIZE)
    house.run(3000.0, step=1.0)
    fresh.draw(surface)
    assert house.cues == [] and pygame.transform.average_color(surface)[:3] == (0, 0, 0)
    assert fresh.day_over and fresh.night.new_days == 0
    fresh.name_seconds = fresh.voice_seconds = lambda name: 0.5
    house.frame(down=["C"])
    assert fresh.friend == "cow" and fresh.phase == "day" and fresh.night.new_days == 1
    fresh.draw(surface)
    assert sum(pygame.transform.average_color(surface)[:3]) > 60
    house.run(2.0)
    assert house.heard(0.0, "name", "voice") == [("name", "cow"), ("voice", "cow")]


def test_keys_held_down_since_before_a_dark_stage_was_built_ask_it_for_nothing():
    house = House()
    hold = house.cfg.stage.goodnight_hold
    house.frame(down=COMBO)                                       # to the stage before this one
    fresh = runtime.build_engine(SIZE, house.cfg, root=ROOT, rng=random.Random(5))
    house.engine, house.night, house.show = fresh, fresh.night, fresh.idle_show
    fresh.start_dark(house.now)
    house.run(hold + 1.0)
    assert fresh.night.nap and fresh.day_over
    house.frame(up=COMBO[:1])
    house.run(0.1)
    fresh.parent_keys(frozenset(COMBO), house.now)
    house.run(0.1)
    house.frame(up=COMBO[1:])                                     # now they have all been let go
    house.run(0.1)
    house.frame(down=COMBO)
    assert fresh.phase == "day"
    house.until(lambda: fresh.phase == "dusk", hold + 0.2)
    assert not fresh.night.nap


# ----------------------------------------------------------------------- parties

def test_the_wait_stands_still_during_a_party_and_starts_again_after_it():
    house = House(attract_minutes=0.05, night_minutes=0.05)
    house.until(lambda: house.show.figures, 5.0)
    house.engine.start_party(house.now)
    assert not house.show.active                                  # with no wait for the next frame
    house.run(0.2)
    assert not house.show.active and house.show.bounds(house.now) == []
    house.run(60.0, step=0.05)
    assert house.engine.party and house.engine.phase == "day" and not house.show.active
    house.engine.end_party(house.now)
    house.run(2.9)
    assert not house.show.active and house.engine.phase == "day"
    house.run(0.2)
    assert house.show.active
    house.until(lambda: house.engine.phase == "dusk", 3.2)
    assert house.night.nap


def test_the_gate_is_open_in_the_show_and_shut_in_a_nap():
    house = House(attract_minutes=0.02, night_minutes=0.05)
    house.until(lambda: house.show.active, 5.0)
    while house.show.active:
        assert runtime.party_gate(house.engine) == "open"
        house.frame()
    gates = []
    while house.engine.phase == "day":                            # the few frames of notice
        gates.append(runtime.party_gate(house.engine))
        house.frame()
    assert gates == ["held"] * len(gates) and gates
    for _ in range(100):
        assert runtime.party_gate(house.engine) == "evening"
        house.frame(1.0)
    house.tap("LEFTSHIFT")
    assert runtime.party_gate(house.engine) == "open"


@pytest.mark.parametrize("stage_first", [False, True])
def test_a_party_that_falls_due_around_a_naps_dusk_never_plays_into_it(stage_first):
    """With nobody at the keys, on each frame around the one the sun would set on."""
    house = House(attract_minutes=0.0, night_minutes=0.05)
    began = []
    for earned in range(-4, 6):
        house.tap("LEFTSHIFT")
        due = house.now - FRAME + 3.0
        while house.now < due + 12 * FRAME:
            house.now += FRAME
            engine, now = house.engine, house.now
            starts = round((now - due) / FRAME) == earned and runtime.party_gate(engine) == "open"
            if stage_first:
                engine.update(FRAME, now)
            if starts:
                engine.start_party(now, None)
            if not stage_first:
                engine.update(FRAME, now)
            assert not (engine.party and engine.phase != "day"), earned
        began.append(engine.party)
        assert engine.party or (engine.phase == "dusk" and house.night.nap)
        engine.end_party(house.now)
    assert began[0] and not began[-1]
