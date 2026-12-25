"""The audio engine of the stage: it plays the stage's cues and starts nothing by itself.

The reward meter, the party music and the mixer are the classic engine's. What a key press
sounds like is not: the stage decides that, so ``on_action`` and every spoken reward line of
the classic app are silent here.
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
VOICE_GAIN = 0.50
BOING_GAIN = 0.35
HUSH_MS = 80


class StageAudio(AudioEngine):
    def __init__(self, *args, **kwargs) -> None:
        #: Set every frame by ``runtime``: no party may start (dusk and night).
        self.party_blocked = False
        self._creature = None
        self._clips: dict[tuple[str, str], object] = {}
        super().__init__(*args, **kwargs)
        if not self._enabled:
            return
        import pygame
        # Channel 0 is the narrator, channel 1 the friend's own sound: both can be faded, and
        # no tap can land on either.
        pygame.mixer.set_reserved(2)
        self._creature = pygame.mixer.Channel(1)
        self._preload()

    def _preload(self) -> None:
        """Decode everything a key press can ask for now, so that no press waits for a file."""
        for key in sorted(KEY_MATRIX):
            self._get(f"note_{note_for_key(key)}")
        for cue in (THUD_NOTE, "boing", *sorted(set(ANIMAL_VOICES.values()))):
            self._get(cue)
        if self._narrator is None:
            return
        for name in cast.FRIENDS:
            self._clip("animals", name)
            self._clip("night", name)
        self._clip("night", "night")
        for n in range(1, 11):
            self._clip("numbers", str(n))
            self._clip("endings", str(n))
        for line in ("party_start", "party_end"):
            self._clip("praise", line)

    def _clip(self, group: str, key: str):
        """A narrator clip, held for good (the loader's own cache is smaller than the cast)."""
        if (group, key) not in self._clips:
            loader = self.voice_loader
            find = loader.get if group in ("numbers", "endings") else loader.get_packaged
            self._clips[group, key] = find(group, key) if self._enabled else None
        return self._clips[group, key]

    def name_seconds(self, name: str) -> float:
        clip = self._clip("animals", name) if self._narrator is not None else None
        return clip.get_length() if clip is not None else DEFAULT_NAME_SECONDS

    def voice_seconds(self, name: str) -> float:
        cue = ANIMAL_VOICES.get(name)
        sound = self._get(cue) if cue is not None else None
        return sound.get_length() if sound is not None else 0.0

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
            if voice := ANIMAL_VOICES.get(cue.name):
                self._effect(voice, VOICE_GAIN * cue.gain, self._creature)
        elif kind == "hush":
            for channel in (self._narrator, self._creature):
                if channel is not None:
                    channel.fadeout(HUSH_MS)
        elif kind == "name":
            self._say("animals", cue.name, cue.gain)
        elif kind == "count":
            if self.count_aloud:
                self._say("endings" if cue.name == "final" else "numbers", str(cue.n), cue.gain)
        elif kind == "say":
            group, _, key = cue.name.partition("/")
            if group == "night" and self._clip(group, key) is None:
                key = "night"
            self._say(group, key, cue.gain)

    def _effect(self, name: str, gain: float, channel=None) -> None:
        sound = self._get(name)
        if sound is None:
            return
        sound.set_volume(min(1.0, self.volume * gain * self._duck))
        if channel is not None:
            channel.play(sound)
        else:
            sound.play()

    def _say(self, group: str, key: str, gain: float) -> None:
        """Straight to the narrator's channel: the stage has already decided who may speak."""
        if self._narrator is None:
            return
        clip = self._clip(group, key)
        if clip is None:
            return
        clip.set_volume(min(1.0, gain * self.volume * self.narrator.gain(
            party_playing=self._party == "playing")))
        self._narrator.play(clip)

    # ------------------------------------------- what the classic loop asks for

    def on_action(self, action) -> None:
        pass

    def on_celebration(self) -> None:
        pass

    def narrate(self, event, now=None) -> bool:
        return False

    @property
    def reward_progress(self) -> float:
        """The page shows no meter."""
        return 0.0

    def _start_party(self, now: float) -> None:
        if self.party_blocked:
            # Friends met at bedtime do not buy a party for the moment the day begins again.
            self._active_seconds = 0.0
            self._press_count = 0
            self._animals_met.clear()
            return
        super()._start_party(now)

    def close(self) -> None:
        if self._enabled and self._creature is not None:
            try:
                self._creature.stop()
            except Exception:                 # noqa: BLE001
                pass
        self._creature = None
        self._clips.clear()
        super().close()
