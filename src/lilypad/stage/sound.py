"""The audio engine of the stage: it plays the stage's cues and starts nothing by itself.

The reward meter, the party music and the mixer are the classic engine's. What a key press
sounds like is not: the stage decides that, so ``on_action`` and every spoken reward line of
the classic app are silent here.

A friend's own sound is its recording in the voice kit (``calls/<friend>``), or without one the
synthetic cue of ``ANIMAL_VOICES``. The sunset's lullaby (``night/lullaby``) is streamed on
``pygame.mixer.music``, which the party's track also plays on, so the two never share it.
"""

from __future__ import annotations

import logging

from ..audio.engine import AudioEngine
from ..audio.music import note_for_key
from ..effects.animals import ANIMAL_VOICES
from ..lighting.keymap import KEY_MATRIX
from . import cast
from .engine import DEFAULT_NAME_SECONDS

log = logging.getLogger(__name__)

TAP_GAIN = 0.30
THUD_GAIN = 0.40
THUD_NOTE = "note_48"
VOICE_GAIN = 0.50           # the synthetic cue of a friend's own sound
CALL_GAIN = 0.80            # its recording, levelled to a mean of about -19 dB
#: Under "night night" with no ducking, which would step the music's level: about 12 dB below
#: the narrator, for a recording levelled like the calls.
LULLABY_GAIN = 0.25
LULLABY_FADE_IN_MS = 2000
LULLABY_FADE_MS = 700       # fading out
BOING_GAIN = 0.35
HUSH_MS = 80
PARTY_LINE_WAIT = 8.0       # the track waits this long for the party line, at most
LATE_FRAME = 0.5            # the most one frame takes off that wait: a stall is not waiting


class _Voice:
    """One speaker on two mixer channels, so that a clip starts while the last one still fades.

    ``play()`` on a channel cuts whatever is on it, which clicks. The mixer is asked what is
    sounding, not a clock: after a long frame only the mixer knows.

    A clip that ends, or is replaced, inside a fade leaves its channel's volume lowered for good,
    so ``play`` puts it back. Between clips a channel may read low; nothing sounds on it then.
    """

    def __init__(self, *channels) -> None:
        self._channels = channels
        self._fading: list = []                     # hushed, the one hushed first in front

    def hush(self) -> None:
        for channel in self._channels:
            if channel not in self._fading and self._busy(channel):
                try:
                    channel.fadeout(HUSH_MS)
                    self._fading.append(channel)
                except Exception as exc:            # noqa: BLE001 — sound is never worth a crash
                    log.warning("a voice failed to fade (%s)", exc)
                    try:
                        channel.stop()              # a click is better than two voices
                    except Exception:               # noqa: BLE001
                        pass

    def play(self, sound, volume: float) -> None:
        """At once, over the last 80 ms of whatever this voice was saying."""
        self.hush()
        idle = [channel for channel in self._channels if not self._busy(channel)]
        channel = (idle or self._fading or self._channels)[0]
        try:
            sound.set_volume(volume)
            channel.set_volume(1.0)
            channel.play(sound)
            channel.set_volume(1.0)                 # a fade that ran until ``play`` lowered it again
        except Exception as exc:                    # noqa: BLE001
            log.warning("a voice failed to play (%s)", exc)
            return
        if channel in self._fading:
            self._fading.remove(channel)

    def _busy(self, channel) -> bool:
        try:
            busy = channel.get_busy()
        except Exception as exc:                    # noqa: BLE001
            log.warning("a voice's channel does not answer (%s)", exc)
            busy = False
        if not busy and channel in self._fading:
            self._fading.remove(channel)
        return busy

    def stop(self) -> None:
        self._fading.clear()
        for channel in self._channels:
            try:
                channel.stop()
            except Exception:                       # noqa: BLE001
                pass


class SafeCues(AudioEngine):
    """The classic audio engine, for the stage and the pond alike, on a card that can corrupt a file."""

    def _get(self, name: str):
        """A cue file that cannot be decoded is silence, logged once."""
        try:
            return super()._get(name)
        except Exception as exc:                    # noqa: BLE001
            log.warning("sound %s cannot be read (%s)", name, exc)
            self._sounds[name] = None
            return None


class StageAudio(SafeCues):
    def __init__(self, *args, **kwargs) -> None:
        #: Set by ``runtime.connect``, asked whenever it matters: may a party start now?
        #: "open"; "held" (a black screen by day, or dusk may be about to begin: a party that
        #: falls due waits, and friends count); "evening" (it is dropped, and nothing counts
        #: towards the next).
        self.party_gate = lambda: "open"
        #: Set by ``runtime.connect``: how many new days have begun. Each starts from nothing.
        self.new_days = lambda: 0
        self._new_days_seen = 0
        self._party_held = False
        self._unheard = False           # a party has begun and not yet been ticked
        self._ticked_at = 0.0           # when the party's clock was last looked at
        #: The last party ended before its track began, so the stage says no closing line.
        self.party_cut_short = False
        #: Set every frame by ``runtime``: the party is still to be announced.
        self.party_line_pending = False
        self._speech: _Voice | None = None
        self._calls: _Voice | None = None
        self._clips: dict[tuple[str, str], object] = {}
        self._lullaby_wanted = False    # asked for, and the music stream not yet free
        self._lullaby_on = False        # the stream was last given to the lullaby
        self._lullaby_gain = 1.0
        self._lullaby_told = False      # that it cannot be played is logged once
        super().__init__(*args, **kwargs)
        if not self._enabled:
            return
        import pygame
        # Two channels for the narrator, two for the friend's own sound; no tap can land on them.
        try:
            pygame.mixer.set_reserved(4)
            speech = _Voice(self._narrator, pygame.mixer.Channel(1))
            calls = _Voice(pygame.mixer.Channel(2), pygame.mixer.Channel(3))
        except Exception as exc:                    # noqa: BLE001
            log.warning("no channels for the voices (%s): no speech, no friends' sounds", exc)
        else:
            self._speech, self._calls = speech, calls
        self._preload()

    def _preload(self) -> None:
        """Decode everything a key press can ask for now, so that no press waits for a file."""
        for key in sorted(KEY_MATRIX):
            self._get(f"note_{note_for_key(key)}")
        for cue in (THUD_NOTE, "boing", *sorted(set(ANIMAL_VOICES.values()))):
            self._get(cue)
        for name in cast.FRIENDS:
            self._clip("animals", name)
            self._clip("night", name)
            self._clip("calls", name)
        self._clip("night", "night")
        for n in range(1, 11):
            self._clip("numbers", str(n))
            self._clip("endings", str(n))
        for line in ("party_start", "party_end"):
            self._clip("praise", line)

    def _clip(self, group: str, key: str):
        """A clip of the voice kit, held for good (the loader's own cache is smaller than the cast)."""
        if (group, key) not in self._clips:
            loader = self.voice_loader
            find = loader.get if group in ("numbers", "endings") else loader.get_packaged
            try:
                self._clips[group, key] = find(group, key) if self._enabled else None
            except Exception as exc:                # noqa: BLE001
                log.warning("clip %s/%s cannot be read (%s)", group, key, exc)
                self._clips[group, key] = None
            else:
                # The loader says nothing of a file it cannot decode, and a call that is there
                # and not heard should be in the log.
                if (group == "calls" and self._enabled and self._clips[group, key] is None
                        and loader.packaged_path(group, key) is not None):
                    log.warning("call %s cannot be decoded: its synthetic sound plays instead", key)
        return self._clips[group, key]

    def name_seconds(self, name: str) -> float:
        clip = self._clip("animals", name)
        return self._length(clip, DEFAULT_NAME_SECONDS)

    def voice_seconds(self, name: str) -> float:
        """The length of whichever plays: the recording, or else the synthetic cue."""
        sound = self._clip("calls", name)
        if sound is None and (cue := ANIMAL_VOICES.get(name)) is not None:
            sound = self._get(cue)
        return self._length(sound, 0.0)

    def _length(self, sound, default: float) -> float:
        """Asked from inside the stage's update, where a raise would reach the main loop."""
        if sound is None:
            return default
        try:
            return sound.get_length()
        except Exception as exc:                    # noqa: BLE001
            log.warning("a sound does not tell its length (%s)", exc)
            return default

    # ------------------------------------------------------------------ cues

    def play_cues(self, cues, now: float) -> None:
        if not self._enabled or self.mute:
            return
        for cue in cues:
            try:
                self._play_cue(cue)
            except Exception as exc:         # noqa: BLE001 — sound is never worth a crash
                log.warning("cue %s failed to play (%s)", cue.kind, exc)

    def _play_cue(self, cue) -> None:
        kind = cue.kind
        if kind == "tap":
            if self.key_notes:
                self._effect(f"note_{note_for_key(cue.key)}", TAP_GAIN * cue.gain)
        elif kind == "thud":
            self._effect(THUD_NOTE, THUD_GAIN * cue.gain)
        elif kind == "boing":
            self._effect("boing", BOING_GAIN * cue.gain)
        elif kind == "voice":
            if self._calls is None:
                return
            if (recorded := self._clip("calls", cue.name)) is not None:
                self._calls.play(recorded, min(1.0, self.volume * CALL_GAIN * cue.gain * self._duck))
            elif voice := ANIMAL_VOICES.get(cue.name):
                self._effect(voice, VOICE_GAIN * cue.gain, self._calls)
        elif kind == "lullaby":
            if cue.name == "stop":
                self._stop_lullaby()
            else:
                self._lullaby_gain, self._lullaby_wanted = cue.gain, True
                self._start_lullaby()
        elif kind == "hush":
            for voice in (self._speech, self._calls):
                if voice is not None:
                    voice.hush()
        elif kind == "name":
            self._say("animals", cue.name, cue.gain)
        elif kind == "count":
            if self.count_aloud:
                group = "endings" if cue.name == "final" else "numbers"
                self._say(group, str(cue.n), cue.gain)
        elif kind == "say":
            group, _, key = cue.name.partition("/")
            if group == "night" and self._clip(group, key) is None:
                key = "night"
            self._say(group, key, cue.gain)

    def _effect(self, name: str, gain: float, voice: _Voice | None = None) -> None:
        sound = self._get(name)
        if sound is None:
            return
        volume = min(1.0, self.volume * gain * self._duck)
        if voice is not None:
            voice.play(sound, volume)
        else:
            sound.set_volume(volume)
            sound.play()

    def _say(self, group: str, key: str, gain: float) -> None:
        """Straight to the narrator's channels: the stage has already decided who may speak."""
        clip = self._clip(group, key)
        if clip is None or self._speech is None:
            return
        volume = min(1.0, gain * self.volume * self.narrator.gain(
            party_playing=self._party == "playing"))
        self._speech.play(clip, volume)

    # --------------------------------------------------------------- lullaby

    def _start_lullaby(self) -> None:
        """Play it once, when no party is on and the music stream is free. ``load`` waits on the
        main thread for a fade-out to finish, so while anything sounds it stays wanted and
        ``tick`` asks again."""
        if not self._lullaby_wanted or self._party != "idle":
            return
        if self._music_playing():
            if self._lullaby_on:
                self._lullaby_wanted = False        # it is the lullaby that is playing
            return
        self._lullaby_wanted = False
        path = self.voice_loader.packaged_path("night", "lullaby")
        if path is None:
            self._no_lullaby(logging.INFO, "there is no recording")
            return
        try:
            import pygame
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.set_volume(
                min(1.0, self.volume * LULLABY_GAIN * self._lullaby_gain))
            pygame.mixer.music.play(loops=0, fade_ms=LULLABY_FADE_IN_MS)
        except Exception as exc:                    # noqa: BLE001 — the night can be silent
            self._no_lullaby(logging.WARNING, exc)
            return
        self._lullaby_on = True

    def _no_lullaby(self, level: int, why) -> None:
        if not self._lullaby_told:
            self._lullaby_told = True
            log.log(level, "no lullaby: %s", why)

    def _stop_lullaby(self) -> None:
        """Fade it out. With none playing, the stream is someone else's and is left alone."""
        self._lullaby_wanted = False
        if not self._lullaby_on:
            return
        self._lullaby_on = False
        import pygame
        try:
            pygame.mixer.music.fadeout(LULLABY_FADE_MS)
        except Exception as exc:                    # noqa: BLE001
            log.warning("the lullaby failed to fade (%s)", exc)
            try:
                pygame.mixer.music.stop()           # or it would play on, and nobody's to stop
            except Exception:                       # noqa: BLE001
                pass

    def _party_track(self, now: float) -> None:
        """The track has the stream to itself: whatever is left on it is stopped, not faded, so
        that ``load`` does not wait and a track that fails to load leaves nothing that could
        pass for it."""
        self._lullaby_on = False
        try:
            import pygame
            pygame.mixer.music.stop()
        except Exception:                           # noqa: BLE001, S110 — music is optional
            pass
        super()._party_track(now)

    # ------------------------------------------------------------------ time

    def tick(self, now: float) -> None:
        if self._gate() == "open" and self._party_held:
            self._start_party(now)
        super().tick(now)
        self._start_lullaby()

    def _tick_reward(self, now: float) -> None:
        """The track waits for the party line. A party still to get its track is called off
        when the evening comes first."""
        if self._party == "starting" and self._gate() != "open":
            self._call_off(now)
            return
        late, self._ticked_at = max(0.0, now - self._ticked_at - LATE_FRAME), now
        unheard, self._unheard = self._unheard, False
        if self._party == "starting":
            if unheard and self._party_pending:
                # The stage has not heard of it, so it has no line to ask us to wait for yet.
                # The party's clock starts when it hears, which is right after this tick.
                self._party_at = now
                return
            self._party_at += late          # or one long frame would spend the line's time
        if (self._party == "starting" and self.party_line_pending
                and now - self._party_at < PARTY_LINE_WAIT):
            return
        was_starting = self._party == "starting"
        super()._tick_reward(now)
        if was_starting and self._party == "idle":          # there was no track to play
            self.party_cut_short = True

    # ------------------------------------------- what the classic loop asks for

    def on_action(self, action) -> None:
        pass

    def on_celebration(self) -> None:
        pass

    def narrate(self, event, now=None) -> bool:
        return False

    def narrate_count(self, n, kind=None) -> None:
        pass

    def _speak(self, group, sound, now) -> bool:
        """The classic narrator knows one of the two channels, so it never gets to speak."""
        return False

    @property
    def reward_progress(self) -> float:
        """The page shows no meter."""
        return 0.0

    # ------------------------------------------------------------- the party gate

    @property
    def party_blocked(self) -> bool:
        return self.party_gate() != "open"

    @property
    def party_opening(self) -> bool:
        """A party has begun and its track has not."""
        return self._party == "starting"

    def _gate(self) -> str:
        """The gate now. The evening empties the count, and so does a new day: the screen can
        sleep from one day into the next with no evening between them."""
        gate, days = self.party_gate(), self.new_days()
        if gate == "evening" or days != self._new_days_seen:
            self._new_days_seen = days
            self._active_seconds = 0.0
            self._press_count = 0
            self._last_activity = None      # or the time away could count as play
            self._animals_met.clear()
            self._party_held = False
        return gate

    def note_animal(self, name: str, now: float) -> None:
        if self._gate() != "evening":
            super().note_animal(name, now)

    def notify_activity(self, now: float) -> None:
        if self._gate() != "evening":
            super().notify_activity(now)

    def _start_party(self, now: float) -> None:
        gate = self._gate()
        self._party_held = gate == "held"
        if gate == "open":
            self._stop_lullaby()
            self.party_cut_short = False
            super()._start_party(now)
            self._unheard, self._ticked_at = True, now

    def consume_party_started(self) -> bool:
        if self._party_pending and self._gate() != "open":
            self._call_off(self._party_at)
        return super().consume_party_started()

    def _call_off(self, now: float) -> None:
        """The gate closed between a party's start and its track."""
        if not self._party_pending:
            self._end_party(now)
            self.party_cut_short = True
            return
        # The stage has not heard of it yet: there was no party. Unless it is evening, it is owed.
        self._party, self._party_pending = "idle", False
        self._party_held = self.party_gate() == "held"

    def close(self) -> None:
        for voice in (self._speech, self._calls):
            if self._enabled and voice is not None:
                voice.stop()
        self._speech = self._calls = None
        self._lullaby_wanted = self._lullaby_on = False
        self._clips.clear()
        super().close()
