"""A corrupt file on the card, or a mixer that refuses a call, costs a sound and nothing else."""

import logging
import shutil

import pygame
import pytest

from lilypad.audio.synth import build_cues
from lilypad.audio.voice import VoiceLoader
from lilypad.effects.animals import ANIMAL_VOICES
from lilypad.stage import Cue
from lilypad.stage.engine import DEFAULT_NAME_SECONDS
from lilypad.stage.sound import StageAudio

from .test_stage_sound import CREATURE, NARRATOR, ask, mixer  # noqa: F401 — a fixture

CUES = [Cue("tap", key="C"), Cue("name", "cow"), Cue("voice", "cow"), Cue("hush"),
        Cue("count", n=2), Cue("say", "praise/party_start"), Cue("thud"), Cue("boing")]


@pytest.fixture(scope="module")
def cues(tmp_path_factory):
    """A complete, current cue set, built once; each test gets a copy to damage."""
    where = tmp_path_factory.mktemp("cues")
    build_cues(where)
    return where


@pytest.fixture
def sounds(cues, tmp_path):
    return shutil.copytree(cues, tmp_path / "sounds")


@pytest.fixture(autouse=True)
def no_recordings():
    """These are about the synthetic cues, which a friend's recorded call plays in place of."""
    # Its own patcher: the shared one would then outlive ``build``'s teardown, patched mixer and all.
    with pytest.MonkeyPatch.context() as patch:
        for method in ("get_packaged", "packaged_path"):
            real = getattr(VoiceLoader, method)
            patch.setattr(VoiceLoader, method, lambda self, group, key, _real=real:
                          None if group == "calls" else _real(self, group, key))
        yield


@pytest.fixture
def build(_pygame_headless, sounds):
    def make():
        return StageAudio(sounds, voice="narrator", tunes="off")

    yield make
    if pygame.mixer.get_init():          # not closed: that would stop the mixer for later modules
        pygame.mixer.stop()
        pygame.mixer.set_reserved(0)


def warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_truncated_cue_is_silent_and_the_others_still_play(build, sounds, caplog, monkeypatch):
    pygame.mixer.init()
    broken = sounds / f"{ANIMAL_VOICES['cow']}.wav"
    broken.write_bytes(broken.read_bytes()[:20])
    with pytest.raises(pygame.error):
        pygame.mixer.Sound(str(broken))
    audio = build()
    assert broken.stat().st_size == 20                       # nothing rebuilt it
    assert audio.voice_seconds("cow") == 0.0
    assert audio.voice_seconds("duck") > 0.0
    audio.play_cues([Cue("voice", "cow")], 10.0)
    audio.play_cues([Cue("voice", "cow")], 11.0)
    assert not any(pygame.mixer.Channel(i).get_busy() for i in CREATURE)
    assert len(warnings(caplog)) == 1 and broken.stem in warnings(caplog)[0]
    others = {path.stem for path in sounds.glob("*.wav")} - {broken.stem}
    assert all(audio._get(name) is not None
               for name in others & {*ANIMAL_VOICES.values(), "boing", "note_48"})
    audio.play_cues([Cue("voice", "duck")], 12.0)
    assert any(pygame.mixer.Channel(i).get_busy() for i in CREATURE)


def test_a_sound_that_will_not_tell_its_length_gives_the_default(build):
    class Broken:
        def get_length(self):
            raise pygame.error("bad sound")

    audio = build()
    audio._clips["animals", "cow"] = Broken()
    audio._sounds[ANIMAL_VOICES["cow"]] = Broken()
    assert audio.name_seconds("cow") == DEFAULT_NAME_SECONDS
    assert audio.voice_seconds("cow") == 0.0


def test_a_loader_that_raises_anything_leaves_the_clip_silent(build, monkeypatch):
    audio = build()
    audio._clips.clear()

    def fail(group, key):
        raise ValueError("corrupt")

    monkeypatch.setattr(audio.voice_loader, "get_packaged", fail)
    assert audio.name_seconds("cow") == DEFAULT_NAME_SECONDS
    audio.play_cues([Cue("name", "cow")], 10.0)


@pytest.mark.parametrize("call", ["set_reserved", "Channel"])
def test_a_mixer_that_gives_no_voice_channels_still_taps(build, monkeypatch, caplog, call):
    """The classic engine's own calls (one reserved channel, channel 0) still work."""
    real = getattr(pygame.mixer, call)

    def refuse(number):
        if number != (1 if call == "set_reserved" else 0):
            raise pygame.error("no such channel")
        return real(number)

    pygame.mixer.init()
    pygame.mixer.stop()
    monkeypatch.setattr(pygame.mixer, call, refuse)
    audio = build()
    monkeypatch.setattr(pygame.mixer, "quit", lambda: None)  # or later modules lose the mixer
    audio.play_cues(CUES[1:6], 10.0)                         # speech and the friend's own sound
    assert not pygame.mixer.get_busy()
    audio.play_cues(CUES, 11.0)
    assert pygame.mixer.get_busy()                           # the tap, the thud, the boing
    audio.close()
    assert len(warnings(caplog)) == 1


@pytest.mark.parametrize("cue, voice", [("name", NARRATOR), ("voice", CREATURE)])
def test_a_fade_that_fails_stops_the_channel_so_two_voices_never_sound(
        build, mixer, cue, voice):  # noqa: F811
    audio = build()

    def fail(ms):
        raise pygame.error("no fade")

    for index in voice:
        mixer.channel(index).fadeout = fail
    ask(mixer, audio, 10.0, Cue(cue, "cow"))
    told = ask(mixer, audio, 10.1, Cue("hush"), Cue(cue, "duck"))
    assert [what for what, _, _ in told] == ["stop", "play"]
    assert sum(mixer.channel(index).get_busy() for index in voice) == 1
