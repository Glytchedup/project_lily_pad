"""Building the stage and the few loop steps only it needs.

``__main__``, ``tools/art/filmstrip.py`` and ``lilypad.bench`` all go through here, so what the
tools show and time is what runs in the room. A loop does, in this order::

    engine.spawn(action, now);  after_spawn(...)        for every action
    before_update(...)                                  once a frame
    engine.update(dt, now);     after_update(...)
    engine.draw(screen)
"""

from __future__ import annotations

import logging
from pathlib import Path

from ..lighting.stage import StageLighting
from .engine import StageEngine
from .sound import StageAudio

log = logging.getLogger(__name__)


def is_stage(cfg) -> bool:
    """Does the app start on the stage? ``shuffle`` does: the pond takes the next turn."""
    return cfg.experience.mode in ("stage", "shuffle")


def rotates(cfg) -> bool:
    """Do the stage and the pond take turns, changing over while the screen is dark?"""
    return cfg.experience.mode == "shuffle"


def build_engine(size, cfg, *, root, rng=None, lily_seed=None) -> StageEngine:
    return StageEngine.from_config(size, cfg, root=root, rng=rng, lily_seed=lily_seed)


def build_audio(cfg, *, kiosk: bool = False) -> StageAudio:
    a, m = cfg.audio, cfg.music
    installed = Path("/opt/lilypad")
    # The stage's only music is the party, and it speaks with the packaged narrator only.
    tunes = "off" if m.tunes == "off" else "reward"
    if tunes != m.tunes:
        log.info('stage: music.tunes = "%s" plays as "%s" (the only music is the party)',
                 m.tunes, tunes)
    return StageAudio(
        installed / "sounds" if kiosk else Path("assets/sounds/generated"),
        mute=a.mute, volume=a.volume, voice="narrator", phrases=a.phrases, count_aloud=a.count_aloud,
        party_show=m.party_show, key_notes=m.key_notes, tunes=tunes, tune_volume=m.tune_volume,
        background_folder=installed / m.background_folder if kiosk else Path(m.background_folder),
        fade_after=m.fade_after, reward_seconds=m.reward_seconds, reward_presses=m.reward_presses,
        reward_window=m.reward_window, reward_rule=m.reward_rule, reward_animals=m.reward_animals,
        reward_min_gap=m.reward_min_gap, bundled_tracks=m.bundled_tracks,
        reward_source=m.reward_source, party_volume=m.party_volume, party_duck=m.party_duck)


def build_lighting(backend, cfg) -> StageLighting:
    return StageLighting(backend, fps=cfg.lighting.fps, brightness=cfg.lighting.brightness)


def party_gate(engine) -> str:
    """May a party start now? See ``StageAudio.party_gate``."""
    if engine.night.evening:
        return "evening"
    return "held" if engine.asleep or engine.night.party_blocked else "open"


def connect(engine: StageEngine, audio: StageAudio) -> None:
    """Let the stage time the friend's own sound from the clip that says its name and ask how a
    party ended and whether it is still in its opening, and the audio ask the stage whether a
    party may start and which day it is."""
    audio.party_gate = lambda: party_gate(engine)
    audio.new_days = lambda: engine.night.new_days
    engine.party_cut_short = lambda: audio.party_cut_short
    engine.party_opening = lambda: audio.party_opening
    engine.name_seconds = audio.name_seconds
    engine.voice_seconds = audio.voice_seconds


def _follow(engine, audio, lighting, now: float) -> list:
    cues = engine.drain_cues()
    if cues:
        audio.play_cues(cues, now)
    if lighting is not None:
        lighting.follow(cues, engine, now)
    return cues


def after_spawn(engine, audio, lighting, now: float) -> list:
    """Sound what a press did at once. Returns the cues played."""
    return _follow(engine, audio, lighting, now)


def before_update(engine, audio, held, now: float) -> None:
    """``held``: the names of the keys that are down."""
    engine.parent_keys(held, now)
    audio.party_line_pending = engine.party_line_pending


def after_update(engine, audio, lighting, now: float) -> list:
    """Sound what time brought: names, the friends' own sounds, held-back presses."""
    return _follow(engine, audio, lighting, now)
