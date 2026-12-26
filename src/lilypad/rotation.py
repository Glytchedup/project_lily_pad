"""The stage and the pond, built whole, and how they take turns.

``Turns`` builds whichever experience is on screen: the engine that draws it, its sound, its
keyboard lights, and the hooks between them. With ``experience.mode = "shuffle"`` it also changes
one for the other once the screen has gone dark with nobody at the keys, and the new one waits
in the dark for the next key. Whatever outlives an experience is not built here (the display, the
keyboard, the key mapper, the session's stats) or is kept across a change (the lighting device).
"""

from __future__ import annotations

import gc
import logging
import math
import random
import time
from pathlib import Path
from typing import NamedTuple

import pygame

from .audio.engine import PHRASE_WINDOW
from .effects import animals, glow, letters
from .effects.animals import ANIMAL_LETTERS, ANIMAL_VOICES
from .effects.engine import EffectEngine
from .effects.layout import layout_for
from .lighting.base import LightingEngine
from .stage import runtime
from .stage.engine import _SEED as STAGE_SEED
from .stage.sound import SafeCues

log = logging.getLogger(__name__)

#: The screen has been dark this long before a change begins: a child who hits a key the moment
#: it goes dark is answered at once, not after a build.
DARK_FIRST = 5.0


class PlaygroundAudio(SafeCues):
    """Connect the narrator's existing reward event and the actual playing track to the scene."""

    def __init__(self, *args, party_show=True, dark=False, **kwargs):
        """``dark``: built behind a dark screen, so ``tunes = "always"`` waits for the first key."""
        self._dark = dark
        super().__init__(*args, party_show=party_show, **kwargs)
        self._parties = self._alphabets = 0
        self._last_wow = float("-inf")
        self._wow_at = None
        self._letter_cue = (None, float("-inf"))

    def _start_tune(self, loops=-1):
        if not self._dark:
            super()._start_tune(loops)

    def _first_key(self):
        if self._dark:
            self._dark = False
            if self.tunes == "always":
                self._start_tune()

    def notify_activity(self, now):
        self._first_key()
        super().notify_activity(now)

    def on_action(self, action):
        self._first_key()               # any action wakes the pond, a held key let go included
        super().on_action(action)
        if action.kind == "letter":
            self._letter_cue = (ANIMAL_LETTERS.get(action.letter.upper()), self._clock())

    def storybook_shown(self, letter, animal, source):
        now = self._clock()
        if self.phrases and self._narrator is not None:
            self._phrase_wanted = (letter, now + PHRASE_WINDOW)
        # A prefetched encore often opens in the very input frame that
        # sounded its animal. Layering a second copy would double its level.
        last_animal, sounded = self._letter_cue
        if source == "encore" and animal == last_animal and now - sounded < .1:
            return
        if cue := ANIMAL_VOICES.get(animal):
            self._play(cue, "boing")

    def narrate(self, event, now=None):
        now = self._clock() if now is None else now
        if event == "party_start":
            self._parties += 1
            if self._parties % 2 == 0:
                event = "lily_party"
            if self._parties % 3 == 0 and now - self._last_wow >= 120:
                self._wow_at = now
        elif event == "alphabet_complete":
            self._alphabets += 1
            if self._alphabets % 2 == 0:
                event = "lily_all"
        return super().narrate(event, now)

    def tick(self, now):
        super().tick(now)
        if self._wow_at is not None:
            elapsed = now - self._wow_at
            if elapsed > 6 or not self.party_active:
                self._wow_at = None
            elif elapsed >= 1.5 and self._praise_wanted is None:
                super().narrate("lily_wow", now)
                self._last_wow, self._wow_at = now, None


class _SceneTracks(dict):
    """Supply a background layer through the lighting compositor's track protocol.

    Only animal entries occupy tracked slots. The compositor requests pixels
    at its own frame rate, then paints animals, blooms and key feedback above.
    """

    def __init__(self, scene):
        super().__init__()
        self.scene = scene

    def values(self):
        if self.scene.show is not None or self.scene.parade is not None:
            yield self
        yield from super().values()

    def pixels(self, now):
        for r, row in enumerate(self.scene.lighting_frame()):
            for c, colour in enumerate(row):
                yield r, c, colour


class PlaygroundLighting(LightingEngine):
    def __init__(self, backend, scene, **kwargs):
        super().__init__(backend, **kwargs)
        self._tracks = _SceneTracks(scene)
        self._mash_held = False

    def set_mash(self, on):
        self._mash_held = on

    def tick(self, now):
        # The standalone mash strobe bypasses all other layers. Keep the
        # choreography and individual key flashes visible throughout the show.
        scene = self._tracks.scene
        super().set_mash(self._mash_held and scene.show is None and scene.parade is None)
        super().tick(now)


def _mirror_frame(engine, lighting, previous, now):
    live = list(engine.tracked())
    current = {row[0] for row in live}
    for token in previous - current:
        lighting.untrack(token)
    for row in live:
        lighting.track(*row, now)
    for x, y, colour in engine.blooms:
        lighting.bloom(x, y, colour, now)
    return current


class Experience(NamedTuple):
    """One experience, built and joined up."""

    engine: object
    audio: object
    lighting: object
    staged: bool                # the stage; otherwise the pond


def _name(staged: bool) -> str:
    return "stage" if staged else "pond"


class Turns:
    """Builds the experience on screen, and changes it for the other one in the dark."""

    def __init__(self, cfg, size, *, root, kiosk: bool, lighting: str, play, lily_seed=None) -> None:
        """``lighting`` is the backend's name, ``play`` the ``ComboFilter`` that hears of every
        animal shown."""
        self._cfg, self._size, self._root, self._kiosk = cfg, size, root, kiosk
        self._lighting_name, self._play, self._lily_seed = lighting, play, lily_seed
        self._backend = None                    # the lighting device: opened once, closed once
        self._on: Experience | None = None
        self._prewarmed = False
        self._takes_turns = runtime.rotates(cfg)
        self._dark_since: float | None = None
        self._changed = False                   # in this darkness, already
        # One stage goes on where the last one left off: the same source of chance (or every
        # stage would play the first one's show again), the friends met, and the last of them.
        self._rng = random.Random(STAGE_SEED)
        self._friends: tuple[list[str], str | None] = [], None
        if self._takes_turns:
            if cfg.stage.night_minutes <= 0:
                log.info("the stage never goes dark (stage.night_minutes = 0): the pond gets no turn")
            elif cfg.display.sleep_timeout <= 0:
                log.info("the pond never goes dark (display.sleep_timeout = 0): "
                         "once it has its turn it keeps it")

    # -------------------------------------------------------------- building

    def prewarm(self) -> None:
        """Load what the pond draws with. It stays loaded, so only the first call does anything."""
        if self._prewarmed:
            return
        cfg = self._cfg
        letters.set_letter_art(cfg.effects.animal_art, root=self._root)
        letters.set_eye_art(cfg.effects.animal_art, root=self._root)
        glow.set_fx_style(cfg.effects.fx_style, root=self._root)
        animals.prewarm(self._size[1], screen_width=self._size[0],
                        max_sprite_width=cfg.effects.max_sprite_width,
                        layout=layout_for(cfg.scene.world))
        self._prewarmed = True

    def start(self) -> Experience:
        """The experience the app opens with, lit."""
        self._on = self._build(runtime.is_stage(self._cfg))
        return self._on

    def _device(self):
        if self._backend is None:
            from .lighting import make_backend
            self._backend = make_backend(self._lighting_name)
        return self._backend

    def _build(self, staged: bool, *, dark: bool = False) -> Experience:
        cfg, engine, audio = self._cfg, None, None
        try:
            if staged:
                engine = runtime.build_engine(self._size, cfg, root=self._root, rng=self._rng)
                engine.friends_met, engine.last_friend = self._friends
                lighting = runtime.build_lighting(self._device(), cfg)
            else:
                engine = EffectEngine.from_config(self._size, cfg, root=self._root,
                                                  lily_seed=self._lily_seed)
                lighting = PlaygroundLighting(self._device(), engine, fps=cfg.lighting.fps,
                                              brightness=cfg.lighting.brightness,
                                              mirror_animals=cfg.lighting.mirror_animals)
            if dark:
                lighting.set_sleep(True)        # and a key brings the board up as after any night
            if staged:
                audio = runtime.build_audio(cfg, kiosk=self._kiosk)
                runtime.connect(engine, audio)
            else:
                audio = _pond_audio(cfg, kiosk=self._kiosk, dark=dark)
            self._join(engine, audio)
            if dark:
                # Asked for here, after the build: how long that took is not time spent asleep.
                _darken(engine, staged, time.monotonic())
        except BaseException:
            for part in (audio, engine):
                if part is not None:
                    part.close()
            raise
        return Experience(engine, audio, lighting, staged)

    def _join(self, engine, audio) -> None:
        play = self._play

        def animal_shown(name, now):
            play.on_animal(name, now)
            audio.note_animal(name, now)   # the "animals" reward rule counts these

        engine.on_animal = animal_shown
        if engine.storybook is not None:
            engine.storybook.on_show.append(audio.storybook_shown)

    # ---------------------------------------------------------- taking turns

    def due(self, now: float) -> bool:
        """Asked at the end of every frame: is it time for the other one? Once for each time the
        screen goes dark, however long it stays so."""
        if not self._takes_turns:
            return False
        engine, _, _, staged = self._on
        if not engine.asleep:
            self._changed = False
        # A bedtime's night is dark too, and keeps the stage.
        if self._changed or not (engine.day_over if staged else engine.asleep):
            self._dark_since = None
            return False
        if self._dark_since is None:
            self._dark_since = now
        return now - self._dark_since >= DARK_FIRST

    def change(self) -> Experience:
        """Close the experience on screen, build the other one and leave it asleep.

        Whoever calls this lets go of the old one first, or both are in memory at once. If the
        other one cannot be built, the one there was is built again and keeps its place from then
        on; if that fails too, this raises."""
        was = self._on.staged
        self._changed, self._dark_since = True, None
        started = time.perf_counter()               # for the log line below, nothing else
        log.info("dark with nobody at the keys: changing over to the %s", _name(not was))
        try:
            self._put_away()
            if was:
                self.prewarm()
            self._on = self._build(not was, dark=True)
        except Exception:
            log.exception("the %s cannot be built: back to the %s, and no more turns",
                          _name(not was), _name(was))
            self._takes_turns = False
        # Outside the handler, whose exception holds on to whatever was half built.
        if self._on is None:
            self._put_away()
            self._on = self._build(was, dark=True)
        log.info("the %s waits in the dark, built in %.1f s", _name(self._on.staged),
                 time.perf_counter() - started)
        return self._on

    def _put_away(self) -> None:
        """Close what is on, free it, and leave a fresh mixer for the next one.

        The lighting wrapper is dropped, not closed: closing it would close the device."""
        on, self._on = self._on, None
        if on is not None:
            if on.staged:
                self._friends = list(on.engine.friends_met), on.engine.last_friend
            on.audio.close()
            on.engine.close()
        del on
        gc.collect()                # an engine and its audio point at each other
        _open_mixer()

    def close(self) -> None:
        """The app is leaving."""
        backend, self._backend = self._backend, None
        if backend is not None:
            backend.close()
        on, self._on = self._on, None
        if on is not None:
            on.audio.close()
            on.engine.close()


def _open_mixer() -> None:
    """Open the mixer the way ``pygame.init()`` does for the first audio engine, with no channel
    reserved. Closing an audio engine closes the mixer; one that opened it for itself would get
    another sample rate, and the reserved channels of the one before it."""
    try:
        pygame.mixer.init()
        pygame.mixer.set_reserved(0)
    except pygame.error as exc:
        log.warning("the mixer did not reopen (%s)", exc)


def _darken(engine, staged: bool, now: float) -> None:
    """Put a freshly built engine to sleep until the first key."""
    if staged:
        engine.start_dark(now)
        return
    engine._fall_asleep()
    # The pond's ``update`` leaves a dark screen alone only while the quiet has outlasted
    # ``sleep_timeout``. With none set it never does, and must not take the dark for a quiet
    # moment to perform in. ``wake`` sets the real time.
    engine.last_action_time = -math.inf if engine.sleep_timeout > 0 else math.inf


def _pond_audio(cfg, *, kiosk: bool, dark: bool) -> PlaygroundAudio:
    a, m = cfg.audio, cfg.music
    installed = Path("/opt/lilypad")
    return PlaygroundAudio(
        installed / "sounds" if kiosk else Path("assets/sounds/generated"),
        mute=a.mute, volume=a.volume, voice=a.voice, phrases=a.phrases, count_aloud=a.count_aloud,
        party_show=m.party_show, key_notes=m.key_notes, tunes=m.tunes, tune_volume=m.tune_volume,
        background_folder=installed / m.background_folder if kiosk else Path(m.background_folder),
        fade_after=m.fade_after, reward_seconds=m.reward_seconds, reward_presses=m.reward_presses,
        reward_window=m.reward_window, reward_rule=m.reward_rule, reward_animals=m.reward_animals,
        reward_min_gap=m.reward_min_gap, bundled_tracks=m.bundled_tracks,
        reward_source=m.reward_source, party_volume=m.party_volume, party_duck=m.party_duck,
        dark=dark)
