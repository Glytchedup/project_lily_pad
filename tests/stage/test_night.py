"""Goodnight: the phases, the parent's combo, the black screen and the light, on the real stage."""

import random
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pygame
import pytest

from lilypad import config
from lilypad.input.mapper import classify
from lilypad.stage import cast, runtime
from lilypad.stage.art import MOON, SUN, PageGrade
from lilypad.stage.night import DUSK_HOLD

ROOT = Path("src/lilypad/assets")
SIZE = (640, 360)
STEP = 0.05
AMBER = (0xF0, 0xA8, 0x60)                        # the low disc, as the spec has it
COMBO = ("LEFTSHIFT", "RIGHTSHIFT", "ENTER")
PHASE_AFTER = {"day": "dusk", "dusk": "goodnight", "goodnight": "night", "night": "day"}


@pytest.fixture(scope="module", autouse=True)
def display():
    pygame.init()
    pygame.display.set_mode(SIZE)
    yield


class Room:
    """One stage, its clock, and everything it has said and been through."""

    def __init__(self, **stage):
        cfg = config.load(Path("config.toml"))
        cfg = replace(cfg, stage=replace(cfg.stage, **stage))
        self.engine = runtime.build_engine(SIZE, cfg, root=ROOT, rng=random.Random(5))
        self.night = self.engine.night
        self.now = 100.0
        self.cues = []
        self.phases = [self.engine.phase]
        self._napping = False
        self.began = self.now                     # when the phase it is in began
        self.met = []
        self.engine.on_animal = lambda name, now: self.met.append(name)

    def _note(self):
        self.cues += [(round(self.now, 2), cue) for cue in self.engine.drain_cues()]
        if self.engine.phase != self.phases[-1]:
            assert (self.engine.phase == PHASE_AFTER[self.phases[-1]]
                    or (self._napping and self.engine.phase == "day"))
            self.phases.append(self.engine.phase)
            self.began = self.now
        self._napping = self.night.nap

    def run(self, seconds, held=(), step=STEP):
        for _ in range(round(seconds / step)):
            self.now += step
            self.engine.parent_keys(frozenset(held), self.now)
            self.engine.update(step, self.now)
            self._note()

    def until(self, phase, limit=300.0, held=()):
        end = self.now + limit
        while self.engine.phase != phase:
            assert self.now < end, f"never reached {phase}"
            self.run(STEP, held)

    def press(self, key):
        """As the loop does it: the raw key first, and then what the mapper makes of it."""
        self.engine.wake(self.now)
        self.engine.spawn(classify(key), self.now)
        self._note()

    def combo(self, seconds=2.2):
        """The parent's hold, keys going down first, then everything up."""
        for i, key in enumerate(COMBO):
            self.press(key)
            self.run(0.2, held=COMBO[:i + 1])
        self.run(seconds, held=COMBO)
        self.run(STEP)

    def said(self, since=0.0, kind=None):
        return [c for t, c in self.cues if t >= since and (kind is None or c.kind == kind)]

    def brightness(self):
        surface = pygame.Surface(SIZE)
        self.engine.draw(surface)
        return sum(pygame.transform.average_color(surface)[:3]) / 3

    def put_to_bed(self):
        self.combo()
        self.until("night")


# ------------------------------------------------------------- the day runs out

def test_with_no_wind_down_and_no_combo_it_is_day_for_ever():
    room = Room(wind_down_minutes=0.0)
    for i in range(400):
        room.press("CDEF"[i % 4])
        room.run(5.0, step=0.5)
    assert room.phases == ["day"]


def test_only_engaged_play_counts():
    room = Room(wind_down_minutes=0.25)           # 15 s
    room.press("C")
    room.run(120.0)                               # ten of these seconds were play
    assert room.engine.phase == "day"
    room.press("C")
    room.run(4.5)
    assert room.engine.phase == "day"
    room.run(10.0)
    assert room.engine.phase == "dusk"


def test_dusk_waits_for_the_page_to_empty():
    room = Room(wind_down_minutes=0.1)            # 6 s, inside the friend's stay
    room.press("C")
    room.run(6.4)
    assert room.engine.phase == "day" and room.engine.subjects()
    room.until("dusk", limit=3.0)
    assert not room.engine.subjects()


def test_after_a_minute_of_waiting_dusk_takes_the_next_exit():
    room = Room(wind_down_minutes=0.1)
    letters = "CD"
    for i in range(24):                           # a new friend every 3 s: never an empty page
        room.press(letters[i % 2])
        room.run(3.0)
        if room.engine.phase != "day":
            break
    assert room.engine.phase == "dusk"
    assert 60.0 < room.now - 106.0 <= 66.5     # within two presses of the minute
    assert room.engine.subjects()                 # the newcomer was not brought down


def test_waiting_never_brings_the_friend_down_early():
    room = Room(wind_down_minutes=0.1)
    for _ in range(45):                           # one friend, called again and again
        room.press("C")
        room.run(2.0)
    assert room.engine.phase == "day" and room.engine.friend == "cow"
    room.until("dusk", limit=12.0)
    assert not room.engine.subjects()


# ---------------------------------------------------------------- the combo

def test_the_combo_starts_dusk_without_waiting_for_an_empty_page():
    room = Room()
    room.press("C")
    room.run(1.0)
    room.combo()
    assert room.engine.phase == "dusk" and room.engine.friend == "cow"


@pytest.mark.parametrize("stay", [{}, {"hold_seconds": 12.0}], ids=["default", "hold-12"])
def test_a_friend_up_when_dusk_begins_stays_five_seconds_more(stay):
    """Whatever was left of its stay by day: under five seconds with the default, more with 12."""
    room = Room(**stay)
    room.press("C")
    room.run(1.0)
    room.combo()
    assert room.engine.phase == "dusk" and room.engine.friend == "cow"
    room.run(room.began + DUSK_HOLD - 2 * STEP - room.now)
    assert room.engine.friend == "cow"
    room.run(4 * STEP)
    assert room.engine.friend is None             # on its way down


def test_the_combo_needs_every_key_for_the_whole_time_without_a_gap():
    room = Room()
    room.run(5.0, held=COMBO[:2])
    room.run(1.8, held=COMBO)
    room.run(STEP, held=COMBO[:2])
    room.run(1.8, held=COMBO)
    assert room.engine.phase == "day"
    room.run(0.4, held=COMBO)
    assert room.engine.phase == "dusk"


def test_the_combo_does_nothing_in_dusk_or_goodnight():
    room = Room()
    room.combo()
    start = room.now
    room.combo()
    assert room.engine.phase == "dusk"
    room.until("goodnight", limit=60.0)
    assert room.now - start < 60.0
    room.combo()
    assert room.engine.phase == "goodnight"


def test_dusk_never_begins_during_a_party_and_the_combo_is_remembered():
    room = Room(wind_down_minutes=0.1)
    room.engine.start_party(room.now, None)
    room.press("C")
    room.combo()
    room.run(90.0)
    assert room.engine.phase == "day"
    room.engine.end_party(room.now)
    room.run(STEP)
    assert room.engine.phase == "dusk"


def test_one_hold_does_one_thing():
    room = Room()
    room.put_to_bed()
    for key in COMBO:
        room.press(key)                           # wakes the night page
    room.run(8.0, held=COMBO)                     # a new day, and then nothing more
    assert room.engine.phase == "day"
    room.run(3.0, held=COMBO[:1])                 # not all up yet
    room.run(3.0, held=COMBO)
    assert room.engine.phase == "day"
    room.run(STEP)
    room.run(2.2, held=COMBO)
    assert room.engine.phase == "dusk"


def test_a_combo_that_wakes_a_rested_screen_does_not_also_start_dusk():
    room = Room(rest_minutes=1.0)
    room.put_to_bed()
    room.run(61.0, step=0.5)
    room.combo(6.0)
    assert room.engine.phase == "day" and not room.engine.asleep


# ------------------------------------------------------------------- dusk

def test_dusk_lasts_a_minute_whatever_she_does():
    room = Room()
    room.combo()
    began = room.now - 0.2                        # the combo ran out just before
    for i in range(70):
        room.press("CDEFG"[i % 5])
        room.run(1.0)
        if room.engine.phase != "dusk":
            break
    assert room.engine.phase == "goodnight"
    assert room.now - began == pytest.approx(60.0, abs=2.0)


def test_friends_called_at_dusk_come_sleepy_and_only_nod():
    room = Room()
    room.combo()
    start = room.now
    room.press("C")
    room.run(3.0)
    assert [c.gain for c in room.said(start, "name")] == [0.5]
    assert room.night.sleepy and room.night.hold_seconds == 5.0
    assert not room.said(start, "voice")
    spoken = len(room.said(start))
    room.press("C")                               # the repeat: a tap and a nod
    room.run(1.0)
    assert [c.kind for c in room.said(start)[spoken:]] == ["tap"]
    room.run(3.8)
    assert room.engine.friend == "cow"
    room.run(0.4)
    assert room.engine.friend is None             # five seconds, not six and a half


def test_a_friend_that_came_up_by_day_only_nods_when_called_at_dusk():
    room = Room()
    room.press("C")
    room.run(1.0)
    room.combo()
    room.run(1.0)
    assert room.engine.phase == "dusk" and room.engine.friend == "cow"
    start = room.now
    room.press("C")
    room.run(2.0)
    assert [c.kind for c in room.said(start)] == ["tap"]


# --------------------------------------------------------------- goodnight

def test_goodnight_brings_the_last_friend_asleep_and_says_so_once():
    room = Room()
    room.press("C")
    room.run(8.0)
    room.press("D")
    room.run(8.0)
    met = list(room.met)
    room.combo()
    room.until("goodnight")
    start = room.now
    room.run(0.5)
    assert room.engine.friend is None and room.night.word(room.now) is None
    room.run(0.2)
    assert room.engine.friend == "duck"
    room.run(10.0)
    says = [(t, c) for t, c in room.cues if c.kind == "say"]
    assert [c.name for _, c in says] == ["night/duck"]
    assert says[0][0] - start == pytest.approx(1.6, abs=0.11)
    assert not [c for c in room.said(start) if c.kind in ("name", "voice")]
    assert room.engine.friend == "duck" and room.met == met
    assert room.night.word(room.now)[0] is room.engine.art.word(cast.NIGHT_WORD)
    assert room.engine.companions.asleep
    assert room.night.party_blocked


def test_the_sheep_sleeps_when_nobody_was_met():
    room = Room()
    room.combo()
    room.until("goodnight")
    room.run(3.0)
    assert room.engine.friend == "sheep"
    assert [c.name for c in room.said(kind="say")] == ["night/sheep"]
    assert room.engine.friends_met == [] and room.met == []


def test_keys_at_goodnight_are_only_acknowledged_softly():
    room = Room()
    room.combo()
    room.until("goodnight")
    room.run(3.0)
    start = room.now
    for key in ("C", "3", "SPACE", "ENTER", "UP", "F11", "C"):
        room.press(key)
        room.run(0.7)
    assert {(c.kind, c.gain) for c in room.said(start)} == {("tap", 0.5)}
    assert len(room.engine.daisies) > 0 and room.engine.friend == "sheep"


def test_the_picture_fades_over_the_last_six_seconds_then_the_screen_sleeps():
    room = Room()
    room.combo()
    room.until("goodnight")
    start = room.now
    room.run(11.9)
    full = room.brightness()
    seen = [full]
    for _ in range(5):
        room.run(1.0)
        seen.append(room.brightness())
    assert seen == sorted(seen, reverse=True)
    assert seen[3] == pytest.approx(full / 2, rel=0.25)
    room.until("night")
    assert room.now - start == pytest.approx(18.0, abs=0.11)
    assert room.engine.asleep and room.brightness() == 0


# ------------------------------------------------------------------- night

def test_a_key_shows_the_night_page_without_a_word_spoken_and_it_goes_black_again():
    room = Room()
    room.press("C")
    room.put_to_bed()
    room.run(100.0, step=0.5)
    start = room.now
    room.press("P")
    room.run(1.0)
    assert not room.engine.asleep and room.engine.friend == "cow"
    assert room.night.word(room.now) is not None
    assert room.brightness() > 20
    room.run(10.0)
    room.press("Q")                               # twenty seconds from the last key
    room.run(19.8)
    assert not room.engine.asleep and room.engine.friend == "cow"
    room.run(0.4)
    assert room.engine.asleep and room.engine.phase == "night"
    assert {(c.kind, c.name) for c in room.said(start)} == {("tap", ""), ("hush", ""), ("lullaby", "stop")}
    assert [c.kind for c in room.said(start)].count("hush") == 1      # as it went black


def test_the_combo_on_the_night_page_starts_a_new_day():
    room = Room()
    room.press("C")
    room.put_to_bed()
    room.press("P")
    room.run(3.0)
    room.combo()
    assert room.engine.phase == "day"
    assert not room.engine.subjects() and not room.engine.companions.asleep
    assert room.night.word(room.now) is None
    assert room.engine.friends_met == ["cow"]


def test_after_the_rest_the_waking_key_brings_its_friend_at_once():
    room = Room(rest_minutes=2.0)
    room.put_to_bed()
    room.run(121.0, step=0.5)
    room.press("D")
    assert room.engine.phase == "day" and room.engine.friend == "duck"
    assert not room.engine.companions.asleep


def test_a_night_key_before_the_rest_is_over_leaves_it_night():
    room = Room(rest_minutes=2.0)
    room.put_to_bed()
    for _ in range(5):                            # never black for two minutes at a time
        room.run(100.0, step=0.5)
        room.press("D")
    assert room.engine.phase == "night" and room.engine.friend == "sheep"


# ---------------------------------------------------- the idle clock at bedtime

def test_a_quiet_room_does_not_cut_a_bedtime_short_or_change_it():
    room = Room(attract_minutes=0.02, night_minutes=0.02)      # a nap would be due after 2.4 s
    room.combo()
    asked = room.engine.last_action_time
    room.run(58.0, step=0.5)
    assert room.engine.phase == "dusk" and not room.night.nap
    room.until("goodnight")
    room.run(11.0)
    assert not room.engine.asleep and room.engine.phase == "goodnight"
    assert room.engine.last_action_time == asked               # the evening is not somebody at the keys
    room.until("night")
    assert room.engine.asleep and not room.engine.day_over
    room.run(5.0)
    room.press("C")                                            # as at any bedtime: the night page
    assert room.engine.phase == "night" and room.engine.friend == "sheep"
    room.run(19.8)
    assert not room.engine.asleep
    room.run(0.4)
    assert room.engine.asleep and room.engine.phase == "night"


def test_a_key_wakes_the_screen_in_every_phase():
    room = Room()
    for phase in ("day", "dusk", "goodnight", "night"):
        if phase == "dusk":
            room.combo()
        room.until(phase)
        room.engine.fall_asleep(room.now)
        room.press("C")
        assert not room.engine.asleep, phase
        room.run(STEP)


# ------------------------------------------------------------- the whole cycle

def _evening(room):
    """One day, from the first press to the next morning; the cues, timed from its start."""
    start, first = room.now, len(room.cues)
    room.press("C")
    room.run(8.0)
    for i in range(40):
        room.press("CDG"[i % 3])
        room.run(3.0)
        if room.engine.phase != "day":
            break
    room.until("night")
    room.run(5.0)
    room.press("M")
    room.run(25.0)
    room.run(70.0, step=0.5)
    room.press("LEFTSHIFT")                       # rested: a new day, and nothing to see
    room.run(2.0)
    return [(round(t - start, 1), c) for t, c in room.cues[first:]]


def test_a_whole_day_goes_round_the_same_way_twice():
    room = Room(wind_down_minutes=0.5, rest_minutes=1.0)
    room.press("LEFTSHIFT")                       # as the second evening is started
    room.run(2.0)
    first, second = _evening(room), _evening(room)
    assert room.phases == ["day", "dusk", "goodnight", "night"] * 2 + ["day"]
    assert [c for _, c in first] == [c for _, c in second]
    assert [t for t, _ in first] == pytest.approx([t for t, _ in second], abs=0.11)
    assert [c.name for _, c in first if c.kind == "say"] == [f"night/{room.engine.last_friend}"]


# ------------------------------------------------------------------- the light

def test_the_day_light_crosses_to_a_dim_amber_night_in_steps():
    room = Room()
    assert room.night.grade(room.now) == PageGrade()
    room.combo()
    room.until("dusk")
    began = room.now
    grades = [room.night.grade(began + i * STEP) for i in range(round(60 / STEP))]
    assert len(set(grades)) <= 61
    assert {g.figures for g in grades} == {1.0, 0.95, 0.9, 0.85, 0.8}
    figures = [g.figures for g in grades]
    assert figures == sorted(figures, reverse=True)
    assert figures.index(0.95) * STEP == pytest.approx(24.0, abs=1.0)     # the middle fifth
    assert figures.index(0.8) * STEP == pytest.approx(36.0, abs=1.0)
    assert [g.sink for g in grades] == sorted(g.sink for g in grades)
    end = room.night.grade(began + 61.0)
    assert (end.night, end.disc, end.sink, end.figures) == (1.0, AMBER, 1.0, 0.8)
    assert end.level == pytest.approx(0.72)
    assert grades[0].disc == SUN
    room.until("night")
    assert room.night.grade(room.now) == end


def test_the_moon_light_only_sinks_turns_and_darkens():
    room = Room(light="moon")
    assert room.night.grade(room.now) == PageGrade(night=1.0, disc=MOON)
    room.combo()
    room.until("dusk")
    assert {room.night.grade(room.now + i).night for i in range(60)} == {1.0}
    room.until("goodnight")
    end = room.night.grade(room.now)
    assert (end.disc, end.sink, end.figures) == (AMBER, 1.0, 0.8)
    assert end.level == pytest.approx(0.72)


def test_the_word_can_be_turned_off():
    room = Room(word=False)
    room.combo()
    room.until("goodnight")
    room.run(3.0)
    assert room.night.word(room.now) is None


# --------------------------------------------------------------- the odd moments

def test_a_new_day_never_leaves_the_screen_black():
    """The parent starts the hold as the picture fades and it runs out on the black screen."""
    room = Room()
    room.combo()
    room.until("goodnight")
    room.run(17.0)
    for key in COMBO:
        room.press(key)
    room.run(2.5, held=COMBO)
    assert room.phases[-2:] == ["night", "day"]
    assert not room.engine.asleep and room.brightness() > 30        # the dawn has only begun
    assert not room.engine.subjects()
    room.run(3.0)
    assert room.brightness() > 100


def test_a_press_held_back_by_a_slap_at_the_end_of_dusk_does_nothing_at_goodnight():
    room = Room()
    room.combo()
    began = room.began
    room.run(began + 59.0 - room.now)
    for key in ("Q", "W", "E"):                   # a slap: the next key waits its 0.15 s
        room.press(key)
        room.now += 0.02
    room.run(began + 59.95 - room.now, step=0.01)
    assert room.engine.phase == "dusk"
    room.press("SPACE")
    room.until("goodnight", limit=1.0)
    start = room.now
    room.run(0.5, step=0.01)
    assert not [c for c in room.said(start) if c.kind != "hush"]


def test_a_day_time_friend_called_at_dusk_keeps_its_sound_to_itself_and_goes_in_five_seconds():
    room = Room()
    room.engine.voice_seconds = lambda name: 1.0
    room.run(1.8, held=COMBO)
    room.press("C")
    room.run(0.4, held=COMBO)                     # dusk, between its name and its moo
    assert room.engine.phase == "dusk" and room.engine.friend == "cow"
    start = room.now
    assert not room.said(kind="voice")
    room.press("C")
    room.run(3.0)
    assert not room.said(start, "voice")
    room.press("C")
    room.run(4.8)
    assert room.engine.friend == "cow"
    room.run(0.4)
    assert room.engine.friend is None


def test_after_the_minute_one_row_of_ducklings_giving_way_to_another_is_an_exit():
    room = Room(wind_down_minutes=0.1)
    for i in range(40):
        room.press("23"[i % 2])
        room.run(2.0)
        if room.engine.phase != "day":
            break
    assert room.engine.phase == "dusk"
    assert 60.0 < room.now - 106.0 <= 66.5


@pytest.mark.parametrize("by_combo", [False, True])
@pytest.mark.parametrize("stage_first", [False, True])
def test_a_party_earned_around_the_start_of_dusk_never_plays_into_it(by_combo, stage_first):
    """The loop's own order. The audio asks the stage whether a party may start when a key
    press would start one, and with ``music.party_show`` off the stage hears of the party only
    after its own update."""
    parties = []
    for earned in range(-3, 6):                   # frames from the one dusk would begin on
        room = Room(wind_down_minutes=0.0 if by_combo else 0.05)
        audio = SimpleNamespace()
        if not by_combo:
            room.press("LEFTSHIFT")
        calm = round((2.0 if by_combo else 3.0) / STEP)
        for frame in range(calm + 20):
            room.now += STEP
            started = frame == calm + earned and runtime.party_gate(room.engine) == "open"
            runtime.before_update(room.engine, audio, COMBO if by_combo else (), room.now)
            if stage_first:
                room.engine.update(STEP, room.now)
            if started:
                room.engine.start_party(room.now, None)
            if not stage_first:
                room.engine.update(STEP, room.now)
            assert not (room.engine.party and room.engine.phase != "day"), earned
        parties.append(room.engine.party)
        assert room.engine.party or room.engine.phase == "dusk"
    assert parties[0] and not parties[-1]


def test_any_raw_key_keeps_the_night_page_up():
    """The loop calls ``wake`` for every key-down, one the mapper makes nothing of included."""
    room = Room()
    room.put_to_bed()
    room.press("C")
    room.run(15.0)
    room.engine.wake(room.now)
    room.run(15.0)
    assert not room.engine.asleep
    room.run(5.2)
    assert room.engine.asleep


def test_the_sleepers_own_letter_stays_lit():
    room = Room()
    room.press("T")
    room.put_to_bed()
    room.press("P")
    assert room.engine.friend == "trex" and room.engine.friend_key == "T"


def test_a_stall_at_goodnight_never_speaks_from_a_black_screen():
    room = Room()
    room.combo()
    room.until("goodnight")
    room.run(1.0)
    start = room.now
    room.run(20.0, step=20.0)
    assert room.engine.asleep and room.engine.phase == "night"
    assert [(c.kind, c.name) for c in room.said(start)] == [("lullaby", "stop"), ("hush", "")]
    room.press("C")
    assert not room.engine.asleep


# ----------------------------------------------- held-back keys and sleepy friends

SLAP = ("TAB", "CAPSLOCK", "ESC")             # none of these brings anybody


def _slap(room, held=()):
    for key in SLAP:
        room.press(key)
        room.run(0.02, held=held, step=0.01)


@pytest.mark.parametrize("key", ["C", "3", "SPACE"])
def test_a_key_held_back_at_the_end_of_dusk_only_gets_its_acknowledgement(key):
    room = Room()
    room.combo()
    began = room.began
    room.run(began + 59.0 - room.now)
    _slap(room)
    room.run(began + 59.95 - room.now, step=0.01)
    room.press(key)
    assert room.engine.phase == "dusk"
    room.until("goodnight", limit=1.0)
    heard = len(room.cues)
    room.run(0.4, step=0.01)                      # it is let go 0.15 s after it went down
    assert not [c for _, c in room.cues[heard:] if c.kind != "hush"]
    assert not room.engine.subjects()


def test_the_friends_key_held_back_at_the_end_of_day_gets_a_nod_at_dusk():
    room = Room()
    room.press("C")
    room.run(2.5)                                 # her name and her moo are over
    room.run(1.0, held=COMBO, step=0.01)
    _slap(room, held=COMBO)
    room.run(0.9, held=COMBO, step=0.01)
    heard = len(room.cues)
    room.press("C")
    assert room.engine.phase == "day"
    rest = dict(room.engine.subjects())["cow"].top
    tops = []
    for _ in range(40):
        room.run(0.01, held=COMBO, step=0.01)
        tops.append(dict(room.engine.subjects())["cow"].top)
    assert room.engine.phase == "dusk"
    assert 0 < max(tops) - rest <= 0.02 * SIZE[1] + 1 and tops[-1] == rest
    assert [c.kind for _, c in room.cues[heard:]] == ["tap", "lullaby"]


def test_a_friend_still_owing_its_sound_dozes_when_the_combo_starts_dusk():
    room = Room()
    room.engine.voice_seconds = lambda name: 1.0
    room.run(1.9, held=COMBO)
    room.press("C")
    room.run(0.4, held=COMBO)                     # dusk, between its name and its moo
    assert room.engine.phase == "dusk"
    room.run(3.0)
    assert room.engine.friend_up.eyes_shut(room.now) and not room.said(kind="voice")


def test_a_friend_still_owing_its_sound_dozes_when_the_timed_dusk_begins():
    room = Room(wind_down_minutes=0.1)
    room.engine.voice_seconds = lambda name: 1.0
    for i in range(400):                          # a new friend every 3.5 s: never an empty page
        if i % 14 == 0:
            room.press("CD"[i // 14 % 2])
        room.run(STEP * 5)
        if room.engine.phase != "day":
            break
    assert room.engine.phase == "dusk"
    assert room.engine.friend_up is not None and room.engine.friend_up.sleepy
    heard = len(room.cues)
    room.run(4.0)
    assert not [c for _, c in room.cues[heard:] if c.kind == "voice"]


# ------------------------------------------------------------------ engaged play

def test_a_stall_that_ends_with_a_key_press_is_not_play():
    room = Room(wind_down_minutes=0.25)           # 15 s
    for _ in range(5):
        room.now += 8.0
        room.press("LEFTSHIFT")                   # brings nobody: dusk would not have to wait
        room.engine.update(8.0, room.now)
        room._note()
    room.run(1.0)
    assert room.engine.phase == "day"


# ----------------------------------------------------------------------- the dawn

def _rest(room):
    """Put to bed, rested, and woken: a new day begins on this very instant."""
    room.put_to_bed()
    room.run(61.0, step=0.5)
    room.press("LEFTSHIFT")
    assert room.engine.phase == "day"
    return room.now


def _combo_dawn(room):
    """Put to bed, then the parent's hold on the black screen: return when the day began."""
    room.put_to_bed()
    for key in COMBO:
        room.press(key)
    while room.engine.phase != "day":
        room.run(STEP, held=COMBO)
    return room.now


@pytest.mark.parametrize("light,day", [("day", PageGrade()), ("moon", PageGrade(night=1.0, disc=MOON))])
def test_a_new_day_dawns_in_six_steps(light, day):
    room = Room(rest_minutes=1.0, light=light)
    assert room.night.grade(room.now) == day      # no dawn before the first night
    for by_combo in (False, True):
        began = _combo_dawn(room) if by_combo else _rest(room)
        dark = room.night.grade(began)
        assert (dark.night, dark.disc, dark.sink, dark.figures) == (1.0, AMBER, 1.0, 0.8)
        assert dark.level == pytest.approx(0.72)
        half = room.night.grade(began + 1.5)
        assert half.sink == pytest.approx(0.5) and half.figures == 0.95
        assert half.level == pytest.approx(0.86)
        assert room.night.grade(began + 3.0) == day
        for step in range(6):                     # one value for the whole of each step
            inside = {room.night.grade(began + 0.5 * step + t) for t in (0.001, 0.25, 0.499)}
            assert len(inside) == 1
            assert inside.pop().figures == (0.8, 0.85, 0.9, 0.95, 1.0, 1.0)[step]
        assert len({room.night.grade(began + i * 0.01) for i in range(300)}) == 6
        room.run(4.0)


def test_the_page_comes_up_with_the_dawn_and_everything_else_is_day_at_once():
    room = Room(rest_minutes=1.0)
    _rest(room)
    seen = []
    for _ in range(8):
        seen.append(room.brightness())
        room.run(0.5)
    assert seen == sorted(seen) and seen[-1] > 2 * seen[0]
    assert max(b - a for a, b in zip(seen, seen[1:])) < (seen[-1] - seen[0]) / 2

    start = room.now
    _rest(room)
    room.run(0.2)                                 # not on top of the key that woke it
    room.press("C")
    room.run(2.0)
    assert [c.kind for c in room.said(start, "voice")] == ["voice"]
    assert not room.night.sleepy and not room.night.party_blocked


def test_a_dusk_that_begins_while_the_day_is_still_dawning_starts_from_that_light():
    """The parent holds the combo on a dark nap: its first key wakes the page, and two seconds
    later the sun is to go down again."""
    room = Room(attract_minutes=0.0, night_minutes=0.02, goodnight_hold=0.7)
    room.until("night")
    for key in COMBO:
        room.press(key)
    grades = [room.night.grade(room.now)]
    while room.engine.phase == "day":
        room.run(STEP, held=COMBO)
        grades.append(room.night.grade(room.now))
    assert grades[-1] == grades[-2] != PageGrade()             # no jump up to the full day
    room.run(59.5, step=0.5)
    levels = [room.night.grade(room.now - 59.5 + i * 0.5) for i in range(120)]
    assert [g.sink for g in levels] == sorted(g.sink for g in levels)
    assert [g.figures for g in levels] == sorted((g.figures for g in levels), reverse=True)
    room.until("goodnight")
    end = room.night.grade(room.now)
    assert (end.night, end.disc, end.sink, end.figures) == (1.0, AMBER, 1.0, 0.8)


# ------------------------------------------------------- keys and the black screen

def test_a_key_on_the_frame_that_ends_the_fade_shows_the_night_page():
    room = Room()
    room.press("C")
    room.combo()
    room.until("goodnight")
    room.run(17.9)
    assert room.engine.phase == "goodnight"
    while room.now + 0.02 - room.began < 18.0:
        room.run(0.02, step=0.02)
    assert room.brightness() <= 1
    room.now += 0.02
    room.engine.wake(room.now)                    # the loop, for every raw key
    room.engine.update(0.02, room.now)
    room._note()
    start = room.now
    assert room.engine.phase == "night" and not room.engine.asleep
    assert room.engine.friend == "cow" and room.night.word(room.now) is not None
    room.run(0.1)
    assert room.brightness() > 20
    room.run(19.7)
    assert not room.engine.asleep and not room.said(start)
    room.run(0.4)
    assert room.engine.asleep


def test_a_key_after_a_stall_through_goodnight_brings_the_sleeper():
    room = Room()
    room.combo()
    room.until("goodnight")
    room.engine.wake(room.now + 20.0)
    room.run(20.0, step=20.0)
    assert room.engine.phase == "night" and room.engine.friend == "sheep"


def test_a_key_on_an_earlier_frame_does_not_keep_the_night_page_up():
    room = Room()
    room.combo()
    room.until("goodnight")
    room.run(17.5)
    room.press("C")
    room.until("night")
    assert room.engine.asleep


@pytest.mark.parametrize("gap,phase", [(0.6, "night"), (0.2, "day")])
def test_a_combo_is_only_held_while_the_loop_can_see_it(gap, phase):
    """Enter may have come up and gone down again inside a long frame."""
    room = Room()
    room.put_to_bed()
    room.press("LEFTSHIFT")
    room.run(1.5, held=COMBO)
    room.run(gap, held=COMBO, step=gap)
    room.run(1.9 - 1.5, held=COMBO)
    assert room.engine.phase == phase
    room.run(1.7, held=COMBO)
    assert room.engine.phase == "day"             # two whole seconds since the gap


def test_every_way_to_the_black_screen_is_silent():
    room = Room(attract_minutes=0.0, night_minutes=0.02)
    room.until("night")                           # the end of a nap
    assert room.engine.asleep and room.said()[-1].kind == "hush"
    room = Room()
    room.combo()
    room.until("night")                           # and of a bedtime
    assert room.said()[-1].kind == "hush"
    room.press("C")
    start = room.now
    room.run(20.2)                                # and of the night page
    assert room.engine.asleep and [c.kind for c in room.said(start)][-1] == "hush"


def test_the_first_key_of_a_new_day_does_not_wait_for_the_sleeper():
    room = Room()
    room.put_to_bed()
    room.press("LEFTSHIFT")                       # up comes the sleeper
    room.run(0.6)
    room.night._new_day(room.now)
    room.run(0.15, step=0.01)
    room.press("C")
    assert room.engine.phase == "day" and room.engine.friend == "cow"
