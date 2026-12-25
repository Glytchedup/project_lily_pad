"""What the stage's audio engine does with the cues, and when its music may play."""

import contextlib
import dataclasses
import logging
from types import SimpleNamespace

import pygame
import pytest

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
        self.night = SimpleNamespace(party_blocked=False)
        self.asleep = self.party_line_pending = False
        runtime.connect(self, audio)

    def parent_keys(self, held, now):
        pass

    def now_is(self, *, asleep=False, evening=False):
        self.asleep, self.night.party_blocked = asleep, evening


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


# the same through the loop itself, with the real stage

@pytest.fixture
def room(_pygame_headless):
    """``room(script, seconds, **settings)``: when each party began, and when its music did."""
    def play(script, seconds, *, reward=None, **settings):
        cfg = config(**settings)
        cfg = dataclasses.replace(cfg, music=dataclasses.replace(cfg.music, **(reward or {})))
        with contextlib.chdir(REPO), Room(cfg, seed=1) as own:
            parties, tracks = [], []
            start, music = own.engine.start_party, own.music.play

            def opened(times, call):
                def wrapped(*args, **kwargs):
                    assert not own.engine.asleep and not own.engine.night.party_blocked
                    times.append(own.now - 100.0)
                    return call(*args, **kwargs)
                return wrapped

            own.engine.start_party = opened(parties, start)
            own.music.play = opened(tracks, music)
            own.play(script, seconds)
        return parties, tracks

    yield play
    pygame.mixer.init()                              # the room closes its mixer behind it


def test_in_the_loop_a_party_due_in_the_dark_starts_on_the_waking_key(room):
    script = [poke(key, start + 0.7 * i) for start in (1.0, 70.0) for i, key in enumerate("ABCDEFGH")]
    parties, _ = room([*script, poke("LEFTSHIFT", 260.0)], 262.0, gap=120.0, sleep=60.0)
    assert len(parties) == 2 and parties[1] == pytest.approx(260.0, abs=0.2)


def test_in_the_loop_the_waking_key_can_be_the_eighth_friend(room):
    script = [poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFG")]
    parties, _ = room([*script, poke("H", 60.0)], 62.0, sleep=30.0)
    assert parties == [pytest.approx(60.0, abs=0.2)]


def test_in_the_loop_the_first_friend_of_a_new_day_is_its_first(room):
    evening = [(20.0, what, key) for key in ("LEFTSHIFT", "RIGHTSHIFT", "ENTER") for what in ("down",)]
    evening += [(23.0, "up", key) for _, _, key in evening]
    script = [*(poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFG")), evening,
              *(poke(key, 200.0 + 0.7 * i) for i, key in enumerate("HABCDEFG"))]
    parties, _ = room(script, 210.0, rest_minutes=0.5)
    assert parties == [pytest.approx(200.0 + 0.7 * 7, abs=0.2)]


def test_in_the_loop_a_waking_key_can_complete_the_presses(room):
    script = [poke("SPACE", at) for at in (1.0, 2.0, 3.0, 60.0)]
    parties, _ = room(script, 62.0, sleep=30.0,
                      reward=dict(reward_rule="play", reward_presses=4, reward_seconds=600.0))
    assert parties == [pytest.approx(60.0, abs=0.2)]


def test_in_the_loop_goodnight_asked_for_before_the_track_ends_the_party(room):
    friends = [poke(key, 1.0 + 0.7 * i) for i, key in enumerate("ABCDEFGH")]
    combo = [(6.0, "down", key) for key in ("LEFTSHIFT", "RIGHTSHIFT", "ENTER")]
    parties, tracks = room([*friends, combo], 30.0)
    assert len(parties) == 1 and tracks == []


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
    """Every channel there is, and one list of what happened: (time, what, channel, sound)."""

    def __init__(self):
        self.now, self.log, self.broken, self.channels = 0.0, [], set(), {}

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
    working = {NARRATOR, CREATURE} - {broken} if len(broken) == 2 else set()
    assert [what for what, _, _ in told] == ["fade", "play"] * len(working)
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
