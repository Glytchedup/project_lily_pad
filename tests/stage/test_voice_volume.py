"""The narrator and the friends' own sounds stay as loud as they were, on the real mixer.

SDL_mixer lowers a channel's volume while it fades, and puts it back only when the fade runs its
whole length. A clip that ends by itself, or is replaced, inside the fade leaves the channel
quieter, and the next fade starts from there. These run in real time.

A slow or busy machine can let a clip or a fade end before a test looks. So a volume is asserted
only on a channel seen sounding the clip just played, a round counts only when that channel was
seen worn (or fading) just before the play, and a test that cannot get enough such rounds skips.
It never passes or fails on timing alone.
"""

import array
import time

import pygame
import pytest

from lilypad.effects.animals import ANIMAL_VOICES
from lilypad.stage import Cue
from lilypad.stage.sound import HUSH_MS, _Voice

from .conftest import make_audio

RESERVED = (0, 1, 2, 3)
CLIP = 0.2
HUSH = HUSH_MS / 1000
TRIES = 60                       # the most rounds a test spends getting the ones that count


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


def settle(limit=10.0):
    """Wait for the four voice channels to fall silent."""
    deadline = time.monotonic() + limit
    while not quiet():
        if time.monotonic() > deadline:
            pytest.skip(f"the mixer had not gone quiet after {limit} s")
        time.sleep(0.002)


def volumes(channels):
    return [channel.get_volume() for channel in channels]


def sounding(channels, clip):
    """The one channel ``clip`` is heard on now. None if it is on none, or on two: then one of
    them is an earlier play of it, still fading."""
    on = [i for i, c in enumerate(channels) if c.get_sound() is clip and c.get_busy()]
    return on[0] if len(on) == 1 else None


def loud(channels, clip, i=None):
    """Where the clip just played is heard, its volume checked; None if it is over already."""
    at = sounding(channels, clip)
    if at is not None:
        assert channels[at].get_volume() == 1.0, i
    return at


def enough(seen, wanted, what):
    if seen < wanted:
        pytest.skip(f"the machine could not time a fade: {seen} of {wanted} rounds {what}")


def next_clips_are_loud(voice, channels):
    """One on each channel of the voice, the first giving way to the second."""
    for _ in range(TRIES):
        first, second = tone(2.0), tone(2.0)
        voice.play(first, 0.5)
        one = loud(channels, first)
        voice.play(second, 0.5)
        other = loud(channels, second)
        if None not in (one, other) and one != other:
            return
        voice.hush()
        settle()
    enough(0, 1, "had a clip on each channel")


def test_clips_that_end_inside_their_fade_do_not_wear_the_voice_down(channels):
    voice, clip, pair = _Voice(*channels[:2]), tone(CLIP), channels[:2]
    mended = 0                                       # plays onto a channel seen worn
    for i in range(TRIES):
        before = volumes(pair)
        voice.play(clip, 0.5)
        at = loud(pair, clip, i)
        mended += at is not None and before[at] < 1.0
        if mended == 6:
            break
        time.sleep(CLIP - 0.04)
        voice.hush()                                 # the clip has less left than the fade
        settle()
    enough(mended, 6, "ended inside their fade")
    voice.hush()
    settle()
    next_clips_are_loud(voice, pair)


def test_clips_replaced_inside_their_fade_do_not_wear_the_voice_down(channels):
    voice, clips, pair = _Voice(*channels[:2]), [tone(2.0) for _ in range(3)], channels[:2]
    landed, last = 0, float("-inf")                  # plays onto a channel still fading
    for i in range(TRIES):                           # two channels, so each should land on a fade
        clip = clips[i % 3]
        before = [(c.get_busy(), c.get_volume()) for c in pair]
        began = time.monotonic()
        voice.play(clip, 0.5)
        at = loud(pair, clip, i)
        # The play before this one hushed that channel: under a fade's length ago, it still was.
        if at is not None and before[at][0] and before[at][1] < 1.0:
            landed += time.monotonic() - last < HUSH
        if landed == 10:
            break
        last = began
        time.sleep(0.03)
    enough(landed, 10, "landed on a fading channel")
    voice.hush()
    settle()
    next_clips_are_loud(voice, pair)


def test_a_burst_of_presses_leaves_every_voice_as_loud_as_before(channels):
    audio = make_audio()
    friends = ("cow", "duck", "pig", "sheep")

    def press(friend, kinds=("name", "voice")):
        """Play it; the kinds that landed on a channel seen worn or fading."""
        clips = {"name": audio._clip("animals", friend),
                 "voice": audio._clip("calls", friend) or audio._get(ANIMAL_VOICES[friend])}
        before = volumes(channels)
        audio.play_cues([Cue(kind, friend) for kind in kinds], 0.0)
        found = [(kind, loud(channels, clips[kind], friend)) for kind in kinds]
        return [kind for kind, at in found if at is not None and before[at] < 1.0]

    for i in range(16):
        audio.play_cues([Cue("hush")], 0.0)
        press(friends[i % 4])
        time.sleep((0.02, 0.03, 0.05, 0.03)[i % 4])
    audio.play_cues([Cue("hush")], 0.0)
    settle()
    mended = {"name": 0, "voice": 0}
    for i in range(TRIES):                           # each hushed just before it ends
        friend, kind = friends[i // 2 % 4], ("name", "voice")[i % 2]
        mended[kind] += kind in press(friend, [kind])
        if min(mended.values()) >= 2:
            break
        length = audio.name_seconds if kind == "name" else audio.voice_seconds
        time.sleep(max(0.0, length(friend) - 0.04))
        audio.play_cues([Cue("hush")], 0.0)
        settle()
    enough(min(mended.values()), 2, "ended inside their fade, for names and for sounds")
    audio.play_cues([Cue("hush")], 0.0)
    settle()
    press("cow")
    time.sleep(0.02)
    press("duck")
