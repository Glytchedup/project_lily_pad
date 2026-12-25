"""What the stage's audio engine does with the cues, and when its music may play."""

import contextlib
import dataclasses
import logging
from types import SimpleNamespace

import pygame
import pytest

from lilypad.stage import Cue, runtime

from .conftest import REPO, stage_config

NAMES = ("cow", "duck", "pig", "sheep", "cat", "dog", "owl", "frog")    # one party's worth
HUSH = 0.08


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


def stage(*, asleep=False, evening=False, line=False):
    """What ``before_update`` reads of the engine."""
    return SimpleNamespace(night=SimpleNamespace(party_blocked=evening), asleep=asleep,
                           party_line_pending=line, parent_keys=lambda held, now: None)


def narrator():
    return pygame.mixer.Channel(0)


def creature():
    return pygame.mixer.Channel(1)


# ------------------------------------------------------------------ parties

@pytest.mark.parametrize("asleep, evening", [(True, False), (False, True), (True, True)])
def test_a_party_that_falls_due_in_the_dark_is_dropped_not_held(build, asleep, evening):
    """Earned inside the gap after a party, it comes due when nobody is to hear it."""
    audio = build()
    meet(audio, 10.0)
    audio._end_party(20.0)
    meet(audio, 30.0)
    assert not audio.party_active                    # waiting for the gap
    runtime.before_update(stage(asleep=asleep, evening=evening), audio, frozenset(), 200.0)
    audio.tick(200.0)
    assert not audio.party_active
    runtime.before_update(stage(), audio, frozenset(), 210.0)
    audio.tick(210.0)
    assert not audio.party_active


def test_the_friend_that_wakes_the_screen_still_counts(build):
    """The loop brings it before ``before_update`` has seen the screen lit."""
    audio = build()
    for name in NAMES[:-1]:
        audio.note_animal(name, 10.0)
    runtime.before_update(stage(asleep=True), audio, frozenset(), 400.0)
    audio.note_animal(NAMES[-1], 401.0)
    assert audio.party_active


def test_a_friend_at_dusk_still_buys_no_party(build):
    audio = build()
    runtime.before_update(stage(evening=True), audio, frozenset(), 10.0)
    meet(audio, 10.0)
    assert not audio.party_active


def track_starts(audio, monkeypatch):
    """When the track was started, from here on."""
    started = []
    monkeypatch.setattr(audio, "_party_track", started.append)
    monkeypatch.setattr(audio, "_music_playing", lambda: True)
    return started


def party(audio, seconds, line_until):
    """A party from 100 s, its line still to be said for ``line_until`` seconds."""
    meet(audio, 100.0)
    for tenth in range(round(seconds * 10) + 1):
        now = 100.0 + tenth / 10
        runtime.before_update(stage(line=now - 100.0 < line_until - 0.01), audio, frozenset(), now)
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

def test_the_narrator_speaks_whatever_the_voice_setting_says(build):
    audio = build(voice="espeak")
    audio.play_cues([Cue("name", "cow")], 10.0)
    assert narrator().get_busy()
    assert narrator().get_sound().get_length() == pytest.approx(audio.name_seconds("cow"))


def test_muted_stays_silent(build):
    pygame.mixer.init()
    pygame.mixer.stop()
    audio = build(voice="espeak", mute=True)
    audio.play_cues([Cue("name", "cow"), Cue("voice", "cow"), Cue("tap", key="C")], 10.0)
    audio.tick(11.0)
    assert not pygame.mixer.get_busy()


def speak(audio, *cues, at):
    audio.play_cues(list(cues), at)
    return narrator().get_sound()


def test_a_clip_asked_for_during_the_hush_starts_when_the_fade_is_over(build):
    audio = build()
    name = speak(audio, Cue("name", "cow"), at=10.0)
    assert speak(audio, Cue("hush"), Cue("count", n=3), at=10.5) is name    # still fading
    audio.tick(10.5 + HUSH - 0.01)
    assert narrator().get_sound() is name
    audio.tick(10.5 + HUSH + 0.001)
    count = narrator().get_sound()
    assert count is not None and count is not name
    assert narrator().get_volume() == 1.0 and count.get_volume() > 0.0


def test_a_later_clip_replaces_the_one_that_waits(build):
    audio = build()
    first = speak(audio, Cue("name", "cow"), at=10.0)
    speak(audio, Cue("hush"), Cue("count", n=3), at=10.5)
    speak(audio, Cue("name", "duck"), at=10.52)
    audio.tick(10.6)
    heard = narrator().get_sound()
    assert heard is not first
    assert heard.get_length() == pytest.approx(audio.name_seconds("duck"))


def test_a_hush_cancels_the_waiting_clip(build):
    audio = build()
    name = speak(audio, Cue("name", "cow"), at=10.0)
    speak(audio, Cue("hush"), Cue("count", n=3), at=10.5)
    speak(audio, Cue("hush"), at=10.52)
    audio.tick(11.0)
    assert narrator().get_sound() in (name, None)


def test_a_call_asked_for_during_the_hush_waits_too(build):
    audio = build()
    audio.play_cues([Cue("voice", "cow")], 10.0)
    moo = creature().get_sound()
    audio.play_cues([Cue("hush"), Cue("voice", "duck")], 10.5)
    assert creature().get_sound() is moo
    audio.tick(10.6)
    assert creature().get_sound() not in (moo, None)


def test_without_a_hush_a_clip_plays_at_once(build):
    audio = build()
    name = speak(audio, Cue("name", "cow"), at=10.0)
    assert speak(audio, Cue("count", n=2), at=10.1) is not name
