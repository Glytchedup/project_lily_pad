"""The narrator and the friends' own sounds stay as loud as they were, on the real mixer.

SDL_mixer lowers a channel's volume while it fades, and puts it back only when the fade runs its
whole length. A clip that ends by itself, or is replaced, inside the fade leaves the channel
quieter, and the next fade starts from there. These run in real time.
"""

import array
import time

import pygame
import pytest

from lilypad.stage import Cue
from lilypad.stage.sound import _Voice

from .conftest import make_audio

RESERVED = (0, 1, 2, 3)
CLIP = 0.2


def wait(done, limit=5.0):
    deadline = time.monotonic() + limit
    while not done():
        assert time.monotonic() < deadline, f"not after {limit} s"
        time.sleep(0.002)


def quiet():
    return not any(pygame.mixer.Channel(i).get_busy() for i in RESERVED)


@pytest.fixture
def channels(_pygame_headless):
    if not pygame.mixer.get_init():
        pygame.mixer.init()
    own = [pygame.mixer.Channel(i) for i in RESERVED]

    def reset():
        for channel in own:
            channel.stop()
            channel.set_volume(1.0)

    reset()
    yield own
    reset()
    pygame.mixer.set_reserved(0)


def tone(seconds):
    rate, _, width = pygame.mixer.get_init()
    return pygame.mixer.Sound(buffer=array.array("h", [4000] * (round(seconds * rate) * width)).tobytes())


def next_clips_are_loud(voice, channels):
    """One on each channel of the voice, the first giving way to the second."""
    first, second = tone(2.0), tone(2.0)
    voice.play(first, 0.5)
    one, = (c for c in channels if c.get_sound() is first and c.get_busy())
    assert one.get_volume() == 1.0
    voice.play(second, 0.5)
    other, = (c for c in channels if c.get_sound() is second and c.get_busy())
    assert other is not one and other.get_volume() == 1.0
    wait(lambda: not one.get_busy())
    assert [c.get_volume() for c in channels] == [1.0, 1.0]


def test_clips_that_end_inside_their_fade_do_not_wear_the_voice_down(channels):
    voice, clip = _Voice(*channels[:2]), tone(CLIP)
    for _ in range(8):
        voice.play(clip, 0.5)
        playing, = (c for c in channels[:2] if c.get_busy())
        assert playing.get_volume() == 1.0
        time.sleep(CLIP - 0.04)
        voice.hush()
        wait(quiet)
    next_clips_are_loud(voice, channels[:2])


def test_clips_replaced_inside_their_fade_do_not_wear_the_voice_down(channels):
    voice, clips = _Voice(*channels[:2]), [tone(2.0) for _ in range(3)]
    for i in range(12):                              # two channels, so every play lands on a fade
        clip = clips[i % 3]
        voice.play(clip, 0.5)
        playing, = (c for c in channels[:2] if c.get_sound() is clip and c.get_busy())
        assert playing.get_volume() == 1.0, i
        time.sleep(0.03)
    voice.hush()
    wait(quiet)
    next_clips_are_loud(voice, channels[:2])


def test_a_burst_of_presses_leaves_every_voice_as_loud_as_before(channels):
    audio = make_audio()
    friends = ("cow", "duck", "pig", "sheep")
    for i in range(16):
        friend = friends[i % 4]
        audio.play_cues([Cue("hush"), Cue("name", friend), Cue("voice", friend)], 0.0)
        time.sleep((0.02, 0.03, 0.05, 0.03)[i % 4])
    for i in range(4):                               # and hushed just before the clips end
        friend = friends[i]
        audio.play_cues([Cue("name", friend), Cue("voice", friend)], 0.0)
        time.sleep(max(0.0, min(audio.name_seconds(friend), audio.voice_seconds(friend)) - 0.04))
        audio.play_cues([Cue("hush")], 0.0)
        wait(quiet)
    audio.play_cues([Cue("name", "cow"), Cue("voice", "cow")], 0.0)
    time.sleep(0.02)
    audio.play_cues([Cue("name", "duck"), Cue("voice", "duck")], 0.0)
    wait(lambda: sum(c.get_busy() for c in channels) == 2)
    assert [c.get_volume() for c in channels] == [1.0] * 4
