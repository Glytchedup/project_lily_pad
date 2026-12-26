"""Pins for what the stage's sound plays for each cue, with the spec's values as literals.

Each test drives the audio engine's cue path with recording stand-ins for the voice calls, so
no mixer state is read and no time is real. The mutation that each one catches is in the
commit notes of part D; a change to any literal here must be a change to the spec too.
"""

import dataclasses

import pygame
import pytest

from lilypad.audio.music import note_for_key
from lilypad.effects.animals import ANIMAL_VOICES
from lilypad.stage import Cue

from .conftest import REPO, stage_config


@pytest.fixture
def audio(_pygame_headless):
    from lilypad.stage.runtime import build_audio
    import contextlib

    cfg = stage_config()
    cfg = dataclasses.replace(cfg, audio=dataclasses.replace(cfg.audio, count_aloud=True),
                              music=dataclasses.replace(
                                  cfg.music, reward_source="bundled",
                                  background_folder="tests/no-such-folder"))
    with contextlib.chdir(REPO):
        engine = build_audio(cfg)
    engine.played = []
    engine._effect = lambda name, gain, voice=None: engine.played.append(("effect", name, gain))
    engine._say = lambda group, key, gain: engine.played.append(("say", group, key, gain))
    yield engine
    if pygame.mixer.get_init():
        pygame.mixer.stop()
        pygame.mixer.music.stop()
        pygame.mixer.set_reserved(0)
    engine.close()


def play(audio, *cues):
    audio.played.clear()
    audio.play_cues(list(cues), now=0.0)
    return list(audio.played)


def test_a_tap_is_the_key_own_note_at_gain_0_3(audio):
    audio.key_notes = True
    assert play(audio, Cue(kind="tap", key="F", gain=1.0)) == [
        ("effect", f"note_{note_for_key('F')}", pytest.approx(0.30))]


def test_a_tap_scales_with_its_cue_gain(audio):
    audio.key_notes = True
    (_, _, gain), = play(audio, Cue(kind="tap", key="F", gain=0.5))
    assert gain == pytest.approx(0.15)


def test_the_thud_plays_note_48_at_gain_0_4(audio):
    assert play(audio, Cue(kind="thud", gain=1.0)) == [("effect", "note_48", pytest.approx(0.40))]


def test_the_boing_plays_at_gain_0_35(audio):
    assert play(audio, Cue(kind="boing", gain=1.0)) == [("effect", "boing", pytest.approx(0.35))]


def test_a_friend_with_no_recording_plays_its_synthetic_sound_at_gain_0_5(audio):
    voice = ANIMAL_VOICES["cow"]
    audio._clips["calls", "cow"] = None
    assert play(audio, Cue(kind="voice", name="cow", gain=1.0)) == [
        ("effect", voice, pytest.approx(0.50))]


def test_the_last_count_says_endings_and_the_others_say_numbers(audio):
    assert play(audio, Cue(kind="count", n=3, name="final", gain=1.0)) == [
        ("say", "endings", "3", pytest.approx(1.0))]
    assert play(audio, Cue(kind="count", n=2, gain=1.0)) == [
        ("say", "numbers", "2", pytest.approx(1.0))]


def test_on_action_is_silent(audio):
    class Action:
        name = "tap"

    audio.on_action(Action())
    assert audio.played == []


def test_narrate_is_silent_so_a_wake_does_not_say_lily_hi(audio):
    assert audio.narrate("lily_hi") is False
    assert audio.played == []
