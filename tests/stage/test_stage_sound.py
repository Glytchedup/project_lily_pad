"""What the stage's audio engine does with the cues, and when its music may play."""

import array
import contextlib
import dataclasses
import logging
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import pygame
import pytest

from lilypad.effects.animals import ANIMAL_VOICES
from lilypad.stage import Cue, cast, runtime

from .conftest import DT, REPO, Rig, stage_config
from .test_soak import Room, config, poke

NAMES = ("cow", "duck", "pig", "sheep", "cat", "dog", "owl", "frog")    # one party's worth
HUSH = 0.08
NARRATOR, CREATURE = (0, 1), (2, 3)          # the mixer channels of each voice


@pytest.fixture
def build(_pygame_headless):
    """``build(voice=..., tunes=..., mute=...)``: a stage audio engine from the shipped config."""
    made = []

    def make(**changes):
        cfg = stage_config()
        audio = {k: changes.pop(k) for k in ("voice", "mute") if k in changes}
        music = {"reward_source": "bundled", "background_folder": "tests/no-such-folder", **changes}
        cfg = dataclasses.replace(cfg, audio=dataclasses.replace(cfg.audio, **audio),
                                  music=dataclasses.replace(cfg.music, **music))
        with contextlib.chdir(REPO):
            made.append(runtime.build_audio(cfg))
        return made[-1]

    yield make
    if pygame.mixer.get_init():          # not closed: that would stop the mixer for later modules
        pygame.mixer.stop()
        pygame.mixer.music.stop()
        pygame.mixer.set_reserved(0)


def meet(audio, now):
    for name in NAMES:
        audio.note_animal(name, now)


class Stage:
    """What ``runtime`` reads of the engine."""

    def __init__(self, audio):
        self.night = SimpleNamespace(evening=False, party_blocked=False, new_days=0)
        self.asleep = self.party_line_pending = False
        runtime.connect(self, audio)

    def parent_keys(self, held, now):
        pass

    def now_is(self, *, asleep=False, evening=False, notice=False):
        """``notice``: dusk may be about to begin, but a key can still put it off."""
        self.asleep, self.night.evening = asleep, evening
        self.night.party_blocked = evening or notice

    def new_day(self):
        self.night.new_days += 1
        self.now_is()


def frame(stage, audio, now):
    """What the loop does with the audio once a frame. True: a party has just begun."""
    runtime.before_update(stage, audio, frozenset(), now)
    audio.tick(now)
    return audio.consume_party_started()


# ------------------------------------------------------------------ parties

def earned_in_the_gap(audio, stage):
    """The next party's friends are met at once, and its wait is over at 140 s."""
    meet(audio, 10.0)
    assert frame(stage, audio, 10.0)
    audio._end_party(20.0)
    meet(audio, 30.0)
    assert not frame(stage, audio, 30.0)


@pytest.mark.parametrize("key_first", [False, True])
def test_a_party_that_falls_due_in_the_dark_waits_for_the_light(build, key_first):
    audio = build()
    stage = Stage(audio)
    earned_in_the_gap(audio, stage)
    stage.now_is(asleep=True)
    assert not any(frame(stage, audio, 135.0 + i) for i in range(60))
    assert not audio.party_active
    stage.now_is()
    if key_first:                                    # the loop hears a key before anything else
        audio.notify_activity(200.0)
    assert frame(stage, audio, 200.0)
    assert not frame(stage, audio, 200.1)


@pytest.mark.parametrize("key_first", [False, True])
def test_a_party_earned_by_presses_in_the_dark_waits_for_the_light(build, key_first):
    audio = build(reward_rule="play", reward_presses=3)
    stage = Stage(audio)
    stage.now_is(asleep=True)
    for i in range(4):
        audio.notify_activity(100.0 + i)
        assert not frame(stage, audio, 100.0 + i)
    stage.now_is()
    if key_first:
        audio.notify_activity(200.0)
    assert frame(stage, audio, 200.0)


def test_a_party_held_in_the_dark_is_dropped_when_the_evening_comes(build):
    audio = build()
    stage = Stage(audio)
    earned_in_the_gap(audio, stage)
    stage.now_is(asleep=True)
    frame(stage, audio, 150.0)
    stage.now_is(asleep=True, evening=True)
    frame(stage, audio, 160.0)
    stage.now_is()
    assert not any(frame(stage, audio, 170.0 + i) for i in range(30))


@pytest.mark.parametrize("asleep", [False, True])
def test_a_party_that_falls_due_in_the_evening_is_dropped(build, asleep):
    audio = build()
    stage = Stage(audio)
    earned_in_the_gap(audio, stage)
    stage.now_is(asleep=asleep, evening=True)
    assert not frame(stage, audio, 200.0)
    stage.now_is()
    assert not any(frame(stage, audio, 210.0 + i) for i in range(30))


def test_the_friend_that_wakes_the_screen_still_counts(build):
    audio = build()
    stage = Stage(audio)
    for name in NAMES[:-1]:
        audio.note_animal(name, 10.0)
    stage.now_is(asleep=True)
    assert not frame(stage, audio, 400.0)
    stage.now_is()
    audio.note_animal(NAMES[-1], 401.0)
    assert frame(stage, audio, 401.0)


def test_nothing_done_in_the_evening_counts_towards_a_party(build):
    """Neither before the new day nor in it, and the gate is asked at the very moment."""
    audio = build()
    stage = Stage(audio)
    for name in NAMES[:-1]:
        audio.note_animal(name, 10.0)
    stage.now_is(evening=True)
    meet(audio, 11.0)
    assert not frame(stage, audio, 11.0)
    stage.now_is()
    audio.note_animal(NAMES[0], 12.0)                # the first friend of the new day
    for name in NAMES[1:-1]:
        audio.note_animal(name, 13.0)
        assert not frame(stage, audio, 13.0)
    audio.note_animal(NAMES[-1], 14.0)
    assert frame(stage, audio, 14.0)


def test_presses_in_the_evening_count_for_nothing(build):
    audio = build(reward_rule="play", reward_presses=3)
    stage = Stage(audio)
    stage.now_is(evening=True)
    for i in range(5):
        audio.notify_activity(10.0 + i)
        assert not frame(stage, audio, 10.0 + i)
    stage.now_is()
    began = []
    for i in range(3):
        audio.notify_activity(100.0 + i)
        began.append(frame(stage, audio, 100.0 + i))
    assert began == [False, False, True]


@pytest.mark.parametrize("asleep, evening", [(True, False), (False, True)])
def test_a_party_is_not_announced_once_the_gate_has_closed(build, asleep, evening):
    """The combo can run out on the frame of the key that earns the party."""
    audio = build()
    stage = Stage(audio)
    meet(audio, 10.0)
    stage.now_is(asleep=asleep, evening=evening)
    assert not audio.consume_party_started()
    assert not any(frame(stage, audio, 10.0 + i) for i in range(10))
    assert not audio.party_active
    stage.now_is()
    assert frame(stage, audio, 30.0) == asleep       # held in the dark, dropped at bedtime


def test_a_party_that_falls_due_just_before_dusk_waits_to_see_whether_it_comes(build):
    for dusk_came in (False, True):
        audio = build()
        stage = Stage(audio)
        for name in NAMES[:-1]:
            audio.note_animal(name, 10.0)
        stage.now_is(notice=True)
        assert not frame(stage, audio, 11.0)
        audio.note_animal(NAMES[-1], 11.1)               # counted, and the last one needed
        assert not frame(stage, audio, 11.1) and not audio.party_active
        stage.now_is(evening=dusk_came)
        assert frame(stage, audio, 11.2) != dusk_came
        stage.now_is()
        assert not any(frame(stage, audio, 200.0 + i) for i in range(30))


def test_presses_just_before_dusk_still_count(build):
    audio = build(reward_rule="play", reward_presses=3)
    stage = Stage(audio)
    audio.notify_activity(10.0)
    stage.now_is(notice=True)
    audio.notify_activity(11.0)
    assert not frame(stage, audio, 11.0)
    stage.now_is()
    audio.notify_activity(12.0)
    assert frame(stage, audio, 12.0)


def test_a_new_day_with_no_evening_before_it_starts_from_nothing(build):
    audio = build()
    stage = Stage(audio)
    for name in NAMES[:-1]:
        audio.note_animal(name, 10.0)
    stage.now_is(asleep=True)
    frame(stage, audio, 400.0)
    stage.new_day()
    audio.note_animal(NAMES[-1], 2000.0)                 # the key that began the day counts
    assert not frame(stage, audio, 2000.0)
    for name in NAMES[:-2]:
        audio.note_animal(name, 2001.0)
        assert not frame(stage, audio, 2001.0)
    audio.note_animal(NAMES[-2], 2002.0)
    assert frame(stage, audio, 2002.0)


def test_a_new_day_drops_the_party_held_from_the_day_before(build):
    audio = build()
    stage = Stage(audio)
    earned_in_the_gap(audio, stage)
    stage.now_is(asleep=True)
    assert not frame(stage, audio, 150.0)
    stage.new_day()
    audio.notify_activity(2000.0)
    assert not any(frame(stage, audio, 2000.0 + i) for i in range(30))


@pytest.mark.parametrize("rule", [dict(reward_presses=3, reward_seconds=600.0),
                                  dict(reward_presses=100, reward_seconds=2.0)])
def test_a_new_day_forgets_presses_and_the_time_they_took(build, rule):
    audio = build(reward_rule="play", reward_window=8.0, **rule)
    stage = Stage(audio)
    for at in (10.0, 11.9):
        audio.notify_activity(at)
    stage.new_day()
    began = []
    for at in (13.0, 14.0, 15.0):
        audio.notify_activity(at)
        began.append(frame(stage, audio, at))
    assert began == [False, False, True]


# the same through the loop itself, with the real stage

@pytest.fixture
def loop(_pygame_headless):
    """``loop(script, seconds, **settings)``: when each party began and when its music did, every
    cue, when goodnight was asked for and when dusk began. ``stage_first`` is the loop with
    ``music.party_show`` off: the stage is updated before the audio is asked for a party.
    ``show`` and ``nap``: seconds with no key before the friends put on their show, and how many
    more before the sun sets; without them neither comes."""
    def play(script, seconds, *, reward=None, stage_first=False, stall=None, stall_after=0,
             show=0.0, nap=0.0, **settings):
        cfg = config(attract_minutes=show / 60.0, night_minutes=nap / 60.0, **settings)
        cfg = dataclasses.replace(cfg, music=dataclasses.replace(cfg.music, **(reward or {})))
        with contextlib.chdir(REPO), Room(cfg, seed=1) as own:
            parties, tracks, cues, asked, dusk = [], [], [], [], []
            start, music = own.engine.start_party, own.music.play
            heard, update, tick = own.rules.heard, own.engine.update, own.audio.tick
            begin_dusk, parent_keys = own.engine.night._begin_dusk, own.engine.parent_keys

            def hear(new):
                cues.extend((own.now - 100.0, cue) for cue in new)
                heard(new)

            def falls(now):
                dusk.append(now - 100.0)
                begin_dusk(now)

            def keys(held, now):
                parent_keys(held, now)
                if own.engine.night.party_blocked and not asked and own.engine.phase == "day":
                    asked.append(now - 100.0)

            brought, bring = [], own.engine.bring

            def comes(name, *args, **kwargs):
                brought.append((own.now - 100.0, name, kwargs.get("met", True), own.engine.party))
                return bring(name, *args, **kwargs)

            own.engine.bring = comes
            own.rules.heard, own.engine.night._begin_dusk = hear, falls
            own.engine.parent_keys = keys
            if stage_first:
                last = [own.now]

                def update_then_tick(now):
                    update(now - last[0], now)
                    last[0] = now
                    tick(now)

                own.audio.tick, own.engine.update = update_then_tick, lambda dt, now: None

            def opened(times, call):
                def wrapped(*args, **kwargs):
                    assert not own.engine.asleep and not own.engine.night.party_blocked
                    times.append(own.now - 100.0)
                    return call(*args, **kwargs)
                return wrapped

            track_plays = opened(tracks, music)

            def streams(*args, **kwargs):           # a party's track, or else the lullaby
                return (track_plays if own.audio.party_active else music)(*args, **kwargs)

            own.engine.start_party = opened(parties, start)
            own.music.play = streams
            heard_order = []                        # cues and track starts, as they happen
            if stall is not None:
                late, frame_time, begins = [], own._frame_time, own.audio._start_party
                written, play_track = own.rules.heard, own.music.play

                def begin(now):
                    begins(now)
                    if own.audio.party_active:
                        late.extend([stall, *[None] * stall_after])     # popped from the end

                def note(new):
                    new = list(new)
                    heard_order.extend(cue.name if cue.kind == "say" else cue.kind for cue in new
                                       if cue.kind in ("name", "voice", "say"))
                    written(new)

                def track(*args, **kwargs):
                    heard_order.append("track" if own.engine.party else "track with no party")
                    return play_track(*args, **kwargs)

                own.audio._start_party, own.rules.heard, own.music.play = begin, note, track
                own._frame_time = lambda: (late.pop() if late else None) or frame_time()
            own.play(script, seconds)
        return SimpleNamespace(parties=parties, tracks=tracks, cues=cues, asked=asked, dusk=dusk,
                               order=heard_order, brought=brought)

    yield play
    pygame.mixer.init()                              # the room closes its mixer behind it


@pytest.fixture
def room(loop):
    """``room(script, seconds, **settings)``: when each party began, and when its music did."""
    def play(script, seconds, **settings):
        went = loop(script, seconds, **settings)
        return went.parties, went.tracks
    return play


def test_in_the_loop_a_party_due_in_the_idle_show_starts_with_nobody_at_the_keys(room):
    script = [poke(key, start + 0.7 * i) for start in (1.0, 70.0) for i, key in enumerate("ABCDEFGH")]
    parties, _ = room(script, 262.0, gap=120.0, show=30.0)
    assert len(parties) == 2 and parties[1] > 70.0 + 0.7 * 7 + 30.0


def test_in_the_loop_the_key_that_ends_the_show_can_be_the_eighth_friend(room):
    script = [poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFG")]
    parties, _ = room([*script, poke("H", 60.0)], 62.0, show=30.0)
    assert parties == [pytest.approx(60.0, abs=0.2)]


def test_in_the_loop_the_first_friend_of_a_new_day_is_its_first(room):
    evening = [(20.0, what, key) for key in ("LEFTSHIFT", "RIGHTSHIFT", "ENTER") for what in ("down",)]
    evening += [(23.0, "up", key) for _, _, key in evening]
    script = [*(poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFG")), evening,
              *(poke(key, 200.0 + 0.7 * i) for i, key in enumerate("HABCDEFG"))]
    parties, _ = room(script, 210.0, rest_minutes=0.5)
    assert parties == [pytest.approx(200.0 + 0.7 * 7, abs=0.2)]


def test_in_the_loop_the_key_that_ends_the_show_can_complete_the_presses(room):
    script = [poke("SPACE", at) for at in (1.0, 2.0, 3.0, 60.0)]
    parties, _ = room(script, 62.0, show=30.0,
                      reward=dict(reward_rule="play", reward_presses=4, reward_seconds=600.0))
    assert parties == [pytest.approx(60.0, abs=0.2)]


def test_in_the_loop_goodnight_asked_for_before_the_track_ends_the_party(room):
    friends = [poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFGH")]
    combo = [(6.0, "down", key) for key in ("LEFTSHIFT", "RIGHTSHIFT", "ENTER")]
    parties, tracks = room([*friends, combo], 30.0)
    assert len(parties) == 1 and tracks == []


@pytest.mark.parametrize("stage_first", [False, True])
def test_in_the_loop_a_nap_forgets_the_friends_met_before_it(room, stage_first):
    script = [*(poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFG")),
              *(poke(key, 100.0 + 0.7 * i) for i, key in enumerate("HABCDEFG"))]
    parties, _ = room(script, 107.0, nap=30.0, stage_first=stage_first)
    assert parties == [pytest.approx(100.0 + 0.7 * 7, abs=0.2)]


@pytest.mark.parametrize("stage_first", [False, True])
def test_in_the_loop_a_nap_forgets_the_party_that_was_held(room, stage_first):
    script = [poke(key, start + 0.7 * i) for start in (1.0, 70.0) for i, key in enumerate("ABCDEFGH")]
    parties, _ = room([*script, poke("C", 260.0)], 265.0, gap=120.0, nap=60.0,
                      stage_first=stage_first)
    assert len(parties) == 1


@pytest.mark.parametrize("stage_first", [False, True])
def test_in_the_loop_a_friend_in_the_last_frames_before_dusk_still_counts(loop, stage_first):
    seven = [poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFG")]
    settings = dict(wind_down_minutes=0.1, stage_first=stage_first)
    dusk, = loop(seven, 25.0, **settings).dusk
    for frames in range(-1, 5):                      # before the frame dusk would begin on
        at = dusk - frames * DT
        went = loop([*seven, poke("H", at - DT / 2)], at + 0.5, **settings)
        if frames < 0:
            assert went.parties == [] and went.dusk == [dusk]
        else:
            assert went.parties == [pytest.approx(at, abs=3.5 * DT)], frames
            assert went.dusk == [], frames


PARTY_KEYS = [poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFGH")]      # the last at 5.9 s


def goodnight_combo(at):
    return [(at, "down", key) for key in ("LEFTSHIFT", "RIGHTSHIFT", "ENTER")]


def lines(went, name):
    return [at for at, cue in went.cues if cue.kind == "say" and cue.name == f"praise/{name}"]


@pytest.mark.parametrize("stage_first", [False, True])
@pytest.mark.parametrize("around", ["the start", "the line"])
def test_in_the_loop_a_party_called_off_before_its_track_goes_without_a_word(loop, stage_first, around):
    """The parent's combo completes on each frame around the party's start and its line."""
    down = 5.0
    script = [*PARTY_KEYS, goodnight_combo(down)]
    calm = loop(script, 14.0, goodnight_hold=60.0, stage_first=stage_first)    # room for a long call
    (began,), (said,) = calm.parties, lines(calm, "party_start")
    moment = began if around == "the start" else said
    came = set()                                     # frames from the moment to the combo's end
    for frames in (-3, -2, -1, 0, 1, 2, 30):
        went = loop(script, 17.0, goodnight_hold=moment + (frames - 0.5) * DT - down,
                    stage_first=stage_first)
        asked, = went.asked
        came.add(round((asked - moment) / DT))
        assert went.tracks == [] and went.dusk, frames
        assert lines(went, "party_end") == [], frames
        assert lines(went, "party_start") == ([said] if said < asked else []), frames
        if said < asked:
            assert [(at, cue.kind) for at, cue in went.cues if at > said][0] == (asked, "hush"), frames
    assert came >= {-1, 0, 1, 2}


@pytest.mark.parametrize("stage_first", [False, True])
def test_in_the_loop_a_party_whose_track_has_played_keeps_its_last_line(loop, stage_first):
    """Whether or not the parent asked for goodnight in the middle of it."""
    for combo in ([], goodnight_combo(12.0)):
        went = loop([*PARTY_KEYS, combo], 80.0, stage_first=stage_first)
        assert len(went.tracks) == 1
        assert len(lines(went, "party_start")) == len(lines(went, "party_end")) == 1


@pytest.mark.parametrize("stage_first", [False, True])
@pytest.mark.parametrize("stall", [3.2, 6.0, 10.0])
@pytest.mark.parametrize("frames_on", [0, 1, 2, 3])
def test_in_the_loop_a_late_frame_cannot_put_the_track_before_the_line(loop, stage_first, stall,
                                                                       frames_on):
    """The eighth friend's key is held back after a slap, so it is the stage's own update that
    starts the party, and the next frame, or one soon after it, is very late."""
    slap = [poke(key, 6.0 + 0.02 * i) for i, key in enumerate(("SPACE", "ENTER", "UP"))]
    went = loop([*PARTY_KEYS[:7], *slap, poke("H", 6.6)], 40.0, stage_first=stage_first,
                stall=stall, stall_after=frames_on)
    assert len(went.tracks) == 1 and "track with no party" not in went.order
    eighth = [i for i, what in enumerate(went.order) if what == "name"][7]
    before = went.order[eighth:went.order.index("track")]
    assert before == ["name", "voice", "praise/party_start"]


@pytest.mark.parametrize("stage_first", [False, True])
@pytest.mark.parametrize("page", ["a friend up", "empty", "empty, dance line"])
def test_in_the_loop_a_party_called_off_in_its_opening_brings_nobody_new(loop, stage_first, page):
    """The parent's goodnight completes between the party's start and its track. The rotation's
    first turn falls in there, 1.5 s after the start; with a dance line it falls much later."""
    if page != "a friend up":   # seven friends, long gone, and the 11th press (3 are the combo) is SPACE
        script, down, reward = [*PARTY_KEYS[:7], poke("SPACE", 20.0)], 16.0, dict(
            reward_rule="play", reward_presses=11, reward_seconds=600.0)
    else:
        script, down, reward = PARTY_KEYS, 5.0, {}
    settings = dict(stage_first=stage_first, reward=reward,
                    party_dancers=0 if page == "empty" else 5)
    script = [*script, goodnight_combo(down)]
    calm = loop(script, 30.0, goodnight_hold=60.0, **settings)
    (began,), track = calm.parties, calm.tracks[0]
    turns = [at for at, _, met, party in calm.brought if party and not met]
    if page == "empty":
        assert turns and began < turns[0] < track
    assert page == "a friend up" or began == pytest.approx(20.0, abs=2 * DT)
    opening = round((track - began) / DT)
    # Every frame around the rotation's first turn and the two ends, and a sample between.
    first = round(1.5 / DT)
    frames = {*range(0, opening, 12), *range(first - 3, first + 6), 1, opening - 2, opening - 1}
    for k in sorted(f for f in frames if f < opening):
        went = loop(script, began + k * DT + 1.0, goodnight_hold=began + (k - 0.5) * DT - down,
                    **settings)
        asked, = went.asked
        assert went.tracks == [], k
        assert [b for b in went.brought if not b[2] and b[0] >= asked - DT / 2] == [], k


def track_starts(audio, monkeypatch):
    """When the track was started, from here on."""
    started = []
    monkeypatch.setattr(audio, "_party_track", started.append)
    monkeypatch.setattr(audio, "_music_playing", lambda: True)
    return started


def party(audio, seconds, line_until):
    """A party from 100 s, its line still to be said for ``line_until`` seconds."""
    stage = Stage(audio)
    meet(audio, 100.0)
    for tenth in range(round(seconds * 10) + 1):
        now = 100.0 + tenth / 10
        stage.party_line_pending = now - 100.0 < line_until - 0.01
        runtime.before_update(stage, audio, frozenset(), now)
        audio.tick(now)


@pytest.mark.parametrize("line_until, starts_at", [
    (0.0, 3.0),          # the three seconds are the least it waits
    (2.0, 3.0),
    (6.5, 6.5),
    (60.0, 8.0),         # and eight the most
])
def test_the_track_waits_for_the_party_line(build, monkeypatch, line_until, starts_at):
    audio = build()
    started = track_starts(audio, monkeypatch)
    party(audio, 10.0, line_until)
    assert started == [pytest.approx(100.0 + starts_at, abs=0.11)]


@pytest.mark.parametrize("track", [True, False])
def test_a_party_with_no_track_to_play_was_cut_short(build, monkeypatch, track):
    audio = build()
    monkeypatch.setattr(audio, "_party_track", lambda now: None)
    monkeypatch.setattr(audio, "_music_playing", lambda: track)
    party(audio, 4.0, 0.0)
    assert audio.party_active == track and audio.party_cut_short != track
    monkeypatch.setattr(audio, "_music_playing", lambda: False)
    audio.tick(105.0)
    assert not audio.party_active and audio.party_cut_short != track


@pytest.mark.parametrize("tunes", ["idle", "always", "active"])
def test_every_music_setting_but_off_is_the_party_on_the_stage(build, caplog, tunes):
    with caplog.at_level(logging.INFO, "lilypad.stage.runtime"):
        audio = build(tunes=tunes)
    assert audio.tunes == "reward"
    assert [r.name for r in caplog.records if "music.tunes" in r.getMessage()] == [
        "lilypad.stage.runtime"]
    audio.notify_activity(10.0)
    audio.tick(10.1)
    assert not pygame.mixer.music.get_busy()
    meet(audio, 11.0)
    assert audio.party_active


@pytest.mark.parametrize("tunes", ["off", "reward"])
def test_music_that_needs_no_change_is_not_logged_and_off_means_no_party(build, caplog, tunes):
    with caplog.at_level(logging.INFO, "lilypad.stage.runtime"):
        audio = build(tunes=tunes)
    assert not [r for r in caplog.records if "music.tunes" in r.getMessage()]
    meet(audio, 10.0)
    audio.tick(10.0)
    assert audio.party_active == (tunes == "reward")


# ------------------------------------------------------------------ speech

class Channel:
    """A mixer channel on the test's own clock, which writes down what is done to it."""

    def __init__(self, mixer, index):
        self.mixer, self.index = mixer, index
        self.until, self.faded_until = float("-inf"), None

    def _log(self, what, sound=None):
        self.mixer.log.append((self.mixer.now, what, self.index, sound))

    def set_volume(self, volume):
        self.mixer.volumes.append(("volume", self.index, volume))

    def get_busy(self):
        end = self.until if self.faded_until is None else min(self.until, self.faded_until)
        return self.mixer.now < end - 1e-9

    def play(self, sound):
        if self.index in self.mixer.broken:
            raise pygame.error("no such device")
        if self.get_busy():
            self._log("cut")
        self.until, self.faded_until = self.mixer.now + sound.get_length(), None
        self._log("play", sound)
        self.mixer.volumes.append(("play", self.index, None))

    def fadeout(self, ms):
        if self.index in self.mixer.broken:
            raise pygame.error("no such device")
        self._log("fade")
        if self.get_busy():
            self.faded_until = self.mixer.now + ms / 1000.0

    def stop(self):
        self._log("stop")
        self.until = float("-inf")


class Mixer:
    """Every channel there is, and one list of what happened: (time, what, channel, sound).
    ``volumes`` has the volume settings and the plays, in order: (what, channel, volume)."""

    def __init__(self):
        self.now, self.log, self.broken, self.channels = 0.0, [], set(), {}
        self.volumes = []

    def channel(self, index):
        return self.channels.setdefault(index, Channel(self, index))

    def did(self, *what):
        return [(at, w, index) for at, w, index, _ in self.log if w in what]

    def played(self, voice):
        return [(at, sound) for at, what, index, sound in self.log if what == "play" and index in voice]


@pytest.fixture
def mixer(monkeypatch, _pygame_headless):
    own = Mixer()
    monkeypatch.setattr(pygame.mixer, "Channel", own.channel)
    return own


def ask(mixer, audio, at, *cues):
    """These cues at this moment. What the channels were told: (what, channel, sound)."""
    mixer.now, before = at, len(mixer.log)
    audio.play_cues(list(cues), at)
    return [entry[1:] for entry in mixer.log[before:]]


def name(audio, friend):
    return audio._clip("animals", friend)


def test_the_narrator_speaks_whatever_the_voice_setting_says(build, mixer):
    audio = build(voice="espeak")
    ask(mixer, audio, 10.0, Cue("name", "cow"))
    assert mixer.played(NARRATOR) == [(10.0, name(audio, "cow"))]


def test_muted_stays_silent(build):
    pygame.mixer.init()
    pygame.mixer.stop()
    audio = build(voice="espeak", mute=True)
    audio.play_cues([Cue("name", "cow"), Cue("voice", "cow"), Cue("tap", key="C")], 10.0)
    audio.tick(11.0)
    assert not pygame.mixer.get_busy()


@pytest.mark.parametrize("voice, first, second", [
    (NARRATOR, Cue("name", "cow"), Cue("count", n=3)),
    (CREATURE, Cue("voice", "cow"), Cue("voice", "duck")),
])
def test_a_clip_asked_for_with_the_hush_starts_at_once_on_the_other_channel(
        build, mixer, voice, first, second):
    audio = build()
    (_, was, moo), = ask(mixer, audio, 10.0, first)
    told = ask(mixer, audio, 10.1, Cue("hush"), second)
    other, = set(voice) - {was}
    assert [entry[:2] for entry in told] == [("fade", was), ("play", other)]
    assert told[1][2] not in (None, moo) and told[1][2].get_volume() > 0.0
    for later in (10.12, 10.19, 10.5):
        mixer.now = later
        audio.tick(later)
    assert len(mixer.log) == 3


def test_a_clip_that_replaces_one_nobody_hushed_fades_it(build, mixer):
    audio = build()
    (_, was, _), = ask(mixer, audio, 10.0, Cue("name", "cow"))
    told = ask(mixer, audio, 10.1, Cue("count", n=2))
    assert [entry[:2] for entry in told] == [("fade", was), ("play", 1 - was)]


def test_with_nothing_sounding_nothing_is_faded_and_nothing_waits(build, mixer):
    audio = build()
    assert ask(mixer, audio, 10.0, Cue("hush")) == []
    told = ask(mixer, audio, 10.0, Cue("hush"), Cue("name", "cow"), Cue("voice", "cow"))
    assert [what for what, _, _ in told] == ["play", "play"]


def test_a_second_hush_leaves_a_fading_channel_alone(build, mixer):
    audio = build()
    ask(mixer, audio, 10.0, Cue("name", "cow"))
    assert len(ask(mixer, audio, 10.1, Cue("hush"))) == 1
    assert ask(mixer, audio, 10.15, Cue("hush")) == []


def test_two_hushes_in_one_fade_give_up_the_channel_that_began_to_fade_first(build, mixer):
    audio = build()
    (_, was, _), = ask(mixer, audio, 10.0, Cue("name", "cow"))
    ask(mixer, audio, 10.10, Cue("hush"), Cue("name", "duck"))
    told = ask(mixer, audio, 10.13, Cue("hush"), Cue("name", "pig"))
    assert [entry[:2] for entry in told] == [("fade", 1 - was), ("cut", was), ("play", was)]
    told = ask(mixer, audio, 10.13, Cue("hush"), Cue("name", "bear"))      # and at the same time
    assert [entry[:2] for entry in told] == [("fade", was), ("cut", 1 - was), ("play", 1 - was)]


def test_every_clip_plays_on_a_channel_at_full_volume(build, mixer):
    """A fade lowers it, and may do so until ``play`` ends the fade: so before, and again after."""
    audio = build()
    for i, friend in enumerate(("cow", "duck", "pig", "cow")):
        ask(mixer, audio, 10.0 + i * 0.03, Cue("hush"), Cue("name", friend), Cue("voice", friend))
    plays = [index for what, index, _ in mixer.volumes if what == "play"]
    assert len(plays) == 8
    assert mixer.volumes == [told for index in plays for told in (
        ("volume", index, 1.0), ("play", index, None), ("volume", index, 1.0))]


def test_a_channel_whose_fade_is_over_is_free_again(build, mixer):
    audio = build()
    friends = sorted(cast.FRIENDS)[:8]
    for i, friend in enumerate(friends):
        ask(mixer, audio, 10.0 + i * (HUSH + 0.02), Cue("hush"), Cue("name", friend))
    assert mixer.did("cut") == []
    assert [sound for _, sound in mixer.played(NARRATOR)] == [name(audio, friend) for friend in friends]


def test_a_number_is_heard_when_the_next_frame_takes_a_second(build, mixer):
    """F9, then 3 while the name is being said, then a long frame."""
    audio = build()
    rig = Rig(audio)

    def run(seconds):
        for _ in range(round(seconds / DT)):
            mixer.now = rig.now
            audio.tick(rig.now)
            rig.step()

    run(1.0)
    rig.tap("F9")
    run(0.6)
    rig.tap("3")
    run(DT)
    rig.frame += 60
    run(4.0)
    asked = [(at, cue) for at, cue in rig.cues if cue.kind == "count"]
    assert [cue.n for _, cue in asked] == [1, 2, 3]
    clips = [audio._clip("endings" if cue.name == "final" else "numbers", str(cue.n))
             for _, cue in asked]
    said = [(at, sound) for at, sound in mixer.played(NARRATOR) if sound in clips]
    assert said == [(at, clip) for (at, _), clip in zip(asked, clips)]
    assert mixer.did("cut") == []


@pytest.mark.parametrize("broken", [NARRATOR, CREATURE, NARRATOR + CREATURE])
def test_a_channel_that_fails_is_logged_and_leaves_the_others_alone(build, mixer, caplog, broken):
    audio = build()
    ask(mixer, audio, 10.0, Cue("name", "cow"), Cue("voice", "cow"))
    mixer.broken = set(broken)
    told = ask(mixer, audio, 10.1, Cue("hush"), Cue("name", "duck"), Cue("voice", "duck"))
    audio.tick(10.3)
    deaf = [bool(set(voice) & set(broken)) for voice in (NARRATOR, CREATURE)]
    # the hush: a fade, or a stop where the fade failed; then each sound voice's next clip
    assert [what for what, _, _ in told] == (["stop" if d else "fade" for d in deaf]
                                             + ["play"] * deaf.count(False))
    assert [r.levelname for r in caplog.records].count("WARNING") >= 2


def test_the_classic_narrator_cannot_speak_on_the_stage(build, mixer):
    audio = build()
    audio.narrate_count(3)
    audio.narrate("party_start", 10.0)
    audio._phrase_wanted = ("C", float("inf"))
    for i in range(50):
        mixer.now = 10.0 + i
        audio.tick(mixer.now)
    assert mixer.log == []


def test_no_tap_can_land_on_a_voice_and_closing_stops_them_all(build, mixer, monkeypatch):
    reserved = []
    monkeypatch.setattr(pygame.mixer, "set_reserved", reserved.append)
    monkeypatch.setattr(pygame.mixer, "quit", lambda: None)
    audio = build()
    assert reserved[-1] == 4
    audio.close()
    assert {index for _, _, index in mixer.did("stop")} == {0, 1, 2, 3}


# ------------------------------------------------- recorded calls and the lullaby

class Kit:
    """A voice kit and one bundled track of the test's own, in place of the shipped ones."""

    def __init__(self, root):
        self.root = root
        self._rows = {"voice": [], "music": []}
        for kind in self._rows:
            (root / kind).mkdir(parents=True)

    def add(self, table, seconds=0.3, *, kind="voice", data=None):
        """``table`` is ``group.key``. ``data`` writes these bytes in place of a recording."""
        path = self.root / kind / f"{table}.wav"
        if data is not None:
            path.write_bytes(data)
        else:
            with wave.open(str(path), "wb") as clip:
                clip.setparams((2, 2, 22050, 0, "NONE", "not compressed"))
                clip.writeframes(array.array("h", [3000] * (round(seconds * 22050) * 2)).tobytes())
        self._rows[kind].append(f'[{table}]\nfile = "{path.name}"\n')
        (self.root / kind / "manifest.toml").write_text("".join(self._rows[kind]), encoding="utf-8")
        return path


@pytest.fixture
def kit(tmp_path, monkeypatch, _pygame_headless):
    own = Kit(tmp_path / "kit")
    monkeypatch.setattr("lilypad.audio.engine.asset_root", lambda **kwargs: own.root)
    return own


class Stream:
    """``pygame.mixer.music`` as it is, noting what is loaded, played and faded."""

    def __init__(self, monkeypatch):
        self.loads, self.plays, self.fades = [], [], []
        for name, notes in (("load", self.loads), ("play", self.plays), ("fadeout", self.fades)):
            monkeypatch.setattr(pygame.mixer.music, name,
                                self._noting(getattr(pygame.mixer.music, name), notes))

    @staticmethod
    def _noting(real, notes):
        def call(*args, **kwargs):
            notes.append((args, kwargs))
            return real(*args, **kwargs)
        return call

    def loaded(self):
        return [Path(args[0]) for args, _ in self.loads]


@pytest.fixture
def stream(monkeypatch, _pygame_headless):
    yield Stream(monkeypatch)
    if pygame.mixer.get_init():
        pygame.mixer.music.stop()


def until(done, audio=None, at=15.0, limit=5.0):
    """Real time passes, the engine ticking (its own clock standing at ``at``), until ``done``.
    How long that took."""
    began = time.monotonic()
    while not done():
        assert time.monotonic() - began < limit
        time.sleep(0.01)
        if audio is not None:
            audio.tick(at)
    return time.monotonic() - began


def silent():
    return not pygame.mixer.music.get_busy()


def timed(call):
    began = time.monotonic()
    call()
    return time.monotonic() - began


@pytest.mark.parametrize("gain", [1.0, 0.35])
def test_a_recorded_call_is_the_friend_own_sound(kit, build, mixer, gain):
    kit.add("calls.cow", 0.4)
    audio = build()
    (_, channel, sound), = ask(mixer, audio, 10.0, Cue("voice", "cow", gain=gain))
    assert channel in CREATURE and sound is audio._clip("calls", "cow")
    assert sound.get_volume() == pytest.approx(0.65 * 0.80 * gain, abs=0.01)
    assert audio.voice_seconds("cow") == pytest.approx(0.4, abs=0.001)
    assert ask(mixer, audio, 10.1, Cue("hush")) == [("fade", channel, None)]


@pytest.mark.parametrize("gain", [1.0, 0.35])
def test_a_friend_with_no_recording_keeps_its_synthetic_cue(kit, build, mixer, gain):
    kit.add("calls.cow")
    audio = build()
    (_, channel, sound), = ask(mixer, audio, 10.0, Cue("voice", "duck", gain=gain))
    assert channel in CREATURE and sound is audio._get(ANIMAL_VOICES["duck"])
    assert sound.get_volume() == pytest.approx(0.65 * 0.50 * gain, abs=0.01)
    assert audio.voice_seconds("duck") == sound.get_length() > 0.0


def test_every_call_is_decoded_before_the_first_press(kit, build, mixer, monkeypatch):
    for name in cast.FRIENDS:
        kit.add(f"calls.{name}", 0.1)
    audio = build()

    def late(*args, **kwargs):
        pytest.fail("a press waited for a file")

    monkeypatch.setattr(pygame.mixer, "Sound", late)
    for at, name in enumerate(cast.FRIENDS):
        assert audio.voice_seconds(name) == pytest.approx(0.1, abs=0.001)
        (_, _, sound), *_ = [e for e in ask(mixer, audio, 10.0 + at, Cue("voice", name))
                             if e[0] == "play"]
        assert sound is audio._clip("calls", name)


def test_a_corrupt_call_is_logged_once_and_the_synthetic_cue_plays(kit, build, mixer, caplog):
    kit.add("calls.cow", data=b"this is no sound")
    audio = build()
    for at in (10.0, 20.0):
        (_, _, sound), = ask(mixer, audio, at, Cue("voice", "cow"))
        assert sound is audio._get(ANIMAL_VOICES["cow"])
        assert audio.voice_seconds("cow") == sound.get_length() > 0.0
    told = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(told) == 1 and "cow" in told[0]


def test_the_lullaby_is_streamed_once_and_softly(kit, build, stream, monkeypatch):
    path = kit.add("night.lullaby", 0.3)

    def decoded(source, *args, **kwargs):
        assert "lullaby" not in str(source), "the lullaby was decoded whole"
        return real(source, *args, **kwargs)

    real = pygame.mixer.Sound
    monkeypatch.setattr(pygame.mixer, "Sound", decoded)
    audio = build()
    audio.play_cues([Cue("lullaby")], 10.0)
    assert stream.loaded() == [path.resolve()]
    assert stream.plays == [((), {"loops": 0, "fade_ms": 2000})]
    assert pygame.mixer.music.get_volume() == pytest.approx(0.65 * 0.25, abs=0.01)
    audio.play_cues([Cue("lullaby")], 10.1)              # it is playing: not begun again
    audio.tick(10.2)
    until(silent, audio)
    for i in range(20):
        audio.tick(11.0 + i)
    assert len(stream.loads) == 1


def test_stop_fades_the_lullaby_out_in_under_a_second(kit, build, stream):
    kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 10.0)
    time.sleep(0.1)
    assert timed(lambda: audio.play_cues([Cue("lullaby", name="stop")], 10.1)) < 0.2
    assert not silent()                                  # fading, not cut off
    assert until(silent, audio) < 1.0


def test_a_lullaby_that_will_not_fade_is_cut_off(kit, build, stream, monkeypatch, caplog):
    kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 10.0)

    def refuse(ms):
        raise pygame.error("no fade")

    monkeypatch.setattr(pygame.mixer.music, "fadeout", refuse)
    assert not silent()
    audio.play_cues([Cue("lullaby", name="stop")], 10.1)
    assert silent() and "no fade" in caplog.text


def test_a_stop_with_no_lullaby_playing_leaves_the_music_alone(kit, build, stream):
    track = kit.add("tracks.one", 5.0, kind="music")
    kit.add("night.lullaby")
    audio = build()
    pygame.mixer.music.load(str(track))
    pygame.mixer.music.play()
    audio.play_cues([Cue("lullaby", name="stop")], 10.0)
    assert stream.fades == [] and not silent()


def test_a_new_lullaby_waits_for_the_fade_without_holding_up_the_loop(kit, build, stream):
    kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 10.0)
    time.sleep(0.1)
    audio.play_cues([Cue("lullaby", name="stop")], 10.1)
    assert timed(lambda: audio.play_cues([Cue("lullaby")], 10.2)) < 0.2
    assert timed(lambda: audio.tick(10.3)) < 0.2
    assert len(stream.loads) == 1
    until(lambda: len(stream.loads) == 2, audio)
    assert not silent()


def test_a_stop_takes_back_a_lullaby_that_is_still_waiting(kit, build, stream):
    kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 10.0)
    time.sleep(0.1)
    audio.play_cues([Cue("lullaby", name="stop"), Cue("lullaby"), Cue("lullaby", name="stop")], 10.1)
    until(silent, audio)
    audio.tick(12.0)
    assert len(stream.loads) == 1


def fanfare(audio, start):
    """Tick through a party's opening, frame by frame, in no real time."""
    for i in range(12):
        audio.tick(start + 0.4 * i)


def test_a_lullaby_never_starts_while_a_party_is_on(kit, build, stream):
    track = kit.add("tracks.one", 0.3, kind="music")
    lullaby = kit.add("night.lullaby", 20.0)
    audio = build()
    meet(audio, 10.0)
    assert audio.consume_party_started()
    audio.play_cues([Cue("lullaby")], 10.0)
    fanfare(audio, 10.0)
    assert audio.party_active and stream.loaded() == [track.resolve()]
    until(lambda: not audio.party_active, audio)         # the track ends, not a lullaby's
    audio.tick(16.0)
    assert stream.loaded() == [track.resolve(), lullaby.resolve()]


def test_the_evening_that_calls_off_a_party_still_gets_its_lullaby(kit, build, stream):
    kit.add("tracks.one", 0.3, kind="music")
    kit.add("night.lullaby", 20.0)
    audio = build()
    stage = Stage(audio)
    meet(audio, 10.0)
    assert audio.consume_party_started()
    stage.now_is(evening=True)
    audio.play_cues([Cue("lullaby")], 10.1)
    audio.tick(10.2)
    assert not audio.party_active and len(stream.loads) == 1
    time.sleep(0.9)
    assert not silent()                                  # the party's end did not fade it away


@pytest.mark.parametrize("stopped", [True, False])
def test_a_party_gets_its_own_track_at_its_own_volume(kit, build, stream, stopped):
    """After a wake, and also were the stop never to come."""
    track = kit.add("tracks.one", 5.0, kind="music")
    lullaby = kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 1.0)
    time.sleep(0.1)
    if stopped:
        audio.play_cues([Cue("lullaby", name="stop")], 1.1)
    meet(audio, 10.0)
    assert audio.consume_party_started()
    assert stream.fades                                  # the lullaby does not play on under it
    assert timed(lambda: fanfare(audio, 10.0)) < 0.3     # no waiting on the lullaby's fade
    assert stream.loaded() == [lullaby.resolve(), track.resolve()]
    assert audio.party_active
    assert pygame.mixer.music.get_volume() == pytest.approx(0.95, abs=0.01)


def test_a_fading_lullaby_does_not_pass_for_a_track_that_will_not_load(kit, build, stream):
    kit.add("tracks.one", kind="music", data=b"this is no music")
    kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 1.0)
    time.sleep(0.1)
    meet(audio, 10.0)
    assert audio.consume_party_started()
    fanfare(audio, 10.0)
    assert not audio.party_active and audio.party_cut_short


def test_a_muted_or_mixerless_stage_has_no_lullaby(kit, build, stream, monkeypatch):
    kit.add("night.lullaby")
    muted = build(mute=True)
    muted.play_cues([Cue("lullaby"), Cue("lullaby", name="stop")], 10.0)
    muted.tick(11.0)
    assert stream.loads == [] == stream.fades

    def none(*args, **kwargs):
        raise pygame.error("no audio device")

    monkeypatch.setattr(pygame.mixer, "init", none)
    deaf = build()
    deaf.play_cues([Cue("lullaby"), Cue("lullaby", name="stop")], 10.0)
    deaf.tick(11.0)
    deaf.close()
    assert stream.loads == [] == stream.fades


@pytest.mark.parametrize("data", [None, b"this is no music"])
def test_a_lullaby_that_is_missing_or_corrupt_is_silence_logged_once(kit, build, stream, caplog, data):
    if data is not None:
        kit.add("night.lullaby", data=data)
    audio = build()
    caplog.set_level(logging.INFO, logger="lilypad.stage.sound")
    for night in range(3):
        audio.play_cues([Cue("lullaby")], 10.0 + night)
        audio.tick(10.5 + night)
        audio.play_cues([Cue("lullaby", name="stop")], 10.7 + night)
    assert silent()
    told = [r for r in caplog.records if "lullaby" in r.getMessage()]
    assert len(told) == 1
    assert told[0].levelno == (logging.INFO if data is None else logging.WARNING)


def test_closing_stops_the_lullaby(kit, build, stream, monkeypatch):
    monkeypatch.setattr(pygame.mixer, "quit", lambda: None)      # or later modules lose the mixer
    kit.add("night.lullaby", 20.0)
    audio = build()
    audio.play_cues([Cue("lullaby")], 10.0)
    assert not silent()
    audio.play_cues([Cue("lullaby", name="stop"), Cue("lullaby")], 10.1)     # one more waits
    audio.close()
    assert silent()
    audio.tick(11.0)
    assert len(stream.loads) == 1
