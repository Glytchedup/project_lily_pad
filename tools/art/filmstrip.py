"""Film strips of what a child's keypresses do, drawn by the app's own pipeline.

Each scenario feeds timed key events through the real mapper, effect engine and
audio engine on a virtual 60 fps clock, then writes:

  <scenario>.png    a contact sheet of the frames at the listed times
  <scenario>.json   per-frame numbers (motion, new pixels, brightness, live
                    effects), the sounds that would have played, and the time
                    the screen took to settle after the last press

Scenarios (--help lists them). KEY is an evdev key name without KEY_ (C, 3, SPACE,
ENTER, F8, LEFT).

--mode picks the classic pond or the stage, whatever the config says; without it a config that
lets the two take turns ("shuffle") films the stage. In stage mode the JSON also has every cue
with its time, who was on the page in each frame and how tall, who was in the idle show, the
phase and party at each frame, and when the page was first empty again.

    python tools/art/filmstrip.py --out work/strips one:C repeat:C mash tour
    python tools/art/filmstrip.py --out work/legacy --config config.legacy.toml one:C
    python tools/art/filmstrip.py --out work/stage --mode stage one:C pair:C:D mash
    python tools/art/filmstrip.py --out work/stage --mode stage count:10 party goodnight dawn
    python tools/art/filmstrip.py --out work/stage --size 1920x1080 show nap

It runs headless and offline, and never opens a window.
"""

import argparse
from collections import Counter
import dataclasses
import json
import os
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FPS = 60
SEED = 319
WARMUP = 3.0          # seconds of untouched pond before the first press
THUMB_W = 480
LABEL_H = 34
COLUMNS = 4
PIXEL_STEP = 28       # a channel has to move this far to count as changed
SETTLE_HOLD = 0.5     # seconds the motion must stay low to call the screen settled

# Three palm slaps: keys that sit under one small hand, landing within 30 ms.
_SLAPS = (("D", "F", "G", "C", "V", "R"), ("J", "K", "L", "M", "COMMA", "I"),
          ("SPACE", "B", "N", "H", "G"))


#: Every scenario and what it does, for --help.
SCENARIOS = """scenarios:
  one:KEY       one press
  repeat:KEY    five presses, 0.7 s apart
  hold:KEY      a key held for 3 s
  pair:A:B      A, then B 0.7 s later
  mash          three palm slaps
  tour          C D 3 SPACE G ENTER, 1.6 s apart
  idle          nobody touches anything
  count:N       the digit for N, from 1 to 10 (0 is the key for ten)
  party         stage only: eight friends met quickly, the party they earn, one letter in it
  goodnight     stage only: the parent combo, dusk, goodnight, black, the night page woken
  dawn          stage only: goodnight, then the combo again from the woken night page
  show          stage only: nobody touches anything and the idle show runs, until a key
  nap           stage only: the show, the sunset nobody asked for, black, and the key that ends it
"""
STAGE_ONLY = ("party", "goodnight", "dawn", "show", "nap")
#: ``[stage]`` settings a scenario needs so that it is not minutes long. The show starts as the
#: warm-up ends: the page is touched at the beginning of it.
SETTINGS = {
    "show": {"attract_minutes": WARMUP / 60, "night_minutes": 0.0},
    "nap": {"attract_minutes": WARMUP / 60, "night_minutes": 0.1},
}
SHOW_SECONDS = 60.0                 # of the show, before the key in "show"
PARTY_FRIENDS = "CDEFGHIJ"          # eight different friends
PARTY_GAP = 0.6                     # further apart than a new friend can replace the last
COMBO_STAGGER = 0.2                 # further apart than the keys of a palm slap
COMBO_SPARE = 0.3                   # how long the combo stays down once its hold is full


def _tap(key, at, held=0.12):
    return [(at, key, True), (at + held, key, False)]


def check_scenario(name):
    """Raise for a name no mode has, without needing the app."""
    kind, _, arg = name.partition(":")
    if kind == "count":
        if not arg.isdigit() or not 1 <= int(arg) <= 10:
            raise ValueError(f"count needs a number from 1 to 10: {name}")
    elif kind not in STAGE_ONLY:
        script_for(name)


def _combo(stage, at):
    """The parent combo, one key after another, and the moment its hold is full."""
    keys = stage.goodnight_combo
    full = at + COMBO_STAGGER * (len(keys) - 1) + stage.goodnight_hold
    events = [(at + i * COMBO_STAGGER, key, True) for i, key in enumerate(keys)]
    return events + [(full + COMBO_SPARE, key, False) for key in keys], full


def _party_script():
    events = [e for i, key in enumerate(PARTY_FRIENDS) for e in _tap(key, i * PARTY_GAP)]
    start = (len(PARTY_FRIENDS) - 1) * PARTY_GAP         # the eighth friend buys it
    events += _tap("Z", start + 14.0)
    after = (0.2, 1.2, 2.5, 4.0, 6.0, 8.0, 10.5, 12.5, 14.5, 16.0, 19.0, 23.0)
    return events, tuple(start + t for t in after)


def _evening_script(stage, dawn):
    """Goodnight from start to the woken night page; with ``dawn``, on into a new day."""
    from lilypad.stage import night

    events, dusk = _combo(stage, 0.0)                    # dusk begins a few frames later
    goodnight = dusk + night.DUSK_SECONDS
    black = goodnight + night.FADE_AT + night.FADE_SECONDS
    woken = black + 4.0
    events += _tap("D", dusk + 25.0) + _tap("K", woken)
    if not dawn:
        shots = (-0.02, dusk - 0.5, dusk + 0.5, dusk + 20.0, dusk + 26.0, dusk + 45.0, dusk + 59.5,
                 goodnight + 2.0, goodnight + 8.0, goodnight + 14.0, goodnight + 16.5, black + 1.0,
                 woken + 0.3, woken + 2.0)
        return events, shots
    again, new_day = _combo(stage, woken + 3.0)
    shots = (woken + 2.0, new_day - 0.1, new_day + 0.2, new_day + 0.8, new_day + 1.5,
             new_day + 2.2, new_day + 3.2, new_day + 5.0)
    return events + again, shots


def _show_script():
    """The idle show, and the key that sends whoever is on the page away."""
    shots = tuple(1.0 + 3.0 * i for i in range(20))
    return _tap("C", SHOW_SECONDS), (*shots, *(SHOW_SECONDS + t for t in (0.0, 0.1, 0.3, 2.0)))


def _nap_script():
    """From the show through a sunset nobody asked for to the key that ends the dark."""
    from lilypad.stage import night

    dusk = SETTINGS["nap"]["night_minutes"] * 60
    goodnight = dusk + night.DUSK_SECONDS
    black = goodnight + night.FADE_AT + night.FADE_SECONDS
    woken = black + 4.0
    return _tap("C", woken), (
        dusk - 0.5, dusk + 0.3, dusk + 20.0, dusk + 40.0, dusk + 59.5, goodnight + 2.0,
        goodnight + 10.0, goodnight + 15.0, black + 1.0, woken - 0.02, woken, woken + 0.1,
        woken + 0.4, woken + 0.9, woken + 1.6, woken + 2.6)


def config_for(cfg, name):
    """The config a scenario runs with."""
    changes = SETTINGS.get(name.partition(":")[0])
    return cfg if changes is None else dataclasses.replace(
        cfg, stage=dataclasses.replace(cfg.stage, **changes))


def script_for(name, stage=None):
    """(key events, capture times) for a scenario. Times are seconds after the warm-up.

    ``stage`` is the config's ``[stage]`` table; only the parent's scenarios need it.
    """
    kind, _, key = name.partition(":")
    if kind == "party":
        return _party_script()
    if kind in ("goodnight", "dawn"):
        return _evening_script(stage, kind == "dawn")
    if kind == "show":
        return _show_script()
    if kind == "nap":
        return _nap_script()
    if kind == "count":
        last = (int(key) - 1) * 0.8                      # when the last one comes up
        shots = (-0.02, 0.3, last / 2 + 0.3, last + 0.3, last + 2.0, last + 4.2, last + 4.6,
                 last + 6.5)
        return _tap(str(int(key) % 10), 0.0), shots
    key = key.upper() or "C"
    if kind == "one":
        return _tap(key, 0.0), (-0.02, 0.05, 0.25, 0.5, 1.0, 2.0, 4.0, 7.0)
    if kind == "repeat":
        events = [e for i in range(5) for e in _tap(key, i * 0.7)]
        return events, (0.3, 1.0, 1.7, 2.4, 3.1, 4.5, 6.5, 9.5)
    if kind == "hold":
        return _tap(key, 0.0, held=3.0), (0.1, 0.5, 1.0, 2.0, 3.0, 3.5, 5.0, 8.0)
    if kind == "pair":
        first, _, second = key.partition(":")
        if not second:
            raise ValueError(f"pair needs two keys: {name}")
        return (_tap(first, 0.0) + _tap(second, 0.7),
                (0.05, 0.6, 0.72, 0.8, 1.0, 1.5, 3.0, 9.0))
    if kind == "mash":
        events = []
        for i, slap in enumerate(_SLAPS):
            for j, k in enumerate(slap):
                events += _tap(k, i * 1.2 + j * 0.006, held=0.25)
        return events, (0.05, 0.3, 1.0, 1.5, 2.7, 3.6, 5.5, 8.5)
    if kind == "tour":
        keys = ("C", "D", "3", "SPACE", "G", "ENTER")
        events = [e for i, k in enumerate(keys) for e in _tap(k, i * 1.6)]
        return events, tuple(i * 1.6 + 0.9 for i in range(6)) + (11.0, 14.0)
    if kind == "idle":
        return [], (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0)
    raise ValueError(f"Unknown scenario: {name}")


def shots_for(name, staged, stage=None):
    """Capture times; the stage gets one more, late enough to show the page at rest again."""
    _, shots = script_for(name, stage)
    return (*shots, 8.0) if staged and name.startswith("one:") else shots


def build_audio(app, cfg, log):
    """The app's own audio engine on a dummy device, recording instead of sounding."""

    class RecordingAudio(app.PlaygroundAudio):
        now = 0.0

        def _play(self, *names):
            played = next((n for n in names if self._get(n) is not None), None)
            log.append({"t": round(self.now, 3), "cue": played or names[0], "found": played is not None})
            super()._play(*names)

        def _speak(self, group, sound, now):
            spoken = super()._speak(group, sound, now)
            log.append({"t": round(now, 3), "voice": group, "clip": self._asked.get(group),
                        "seconds": round(sound.get_length(), 2) if sound is not None else 0.0,
                        "spoken": spoken})
            return spoken

    audio = RecordingAudio(
        Path("assets/sounds/generated"), mute=cfg.audio.mute, volume=cfg.audio.volume,
        voice=cfg.audio.voice, phrases=cfg.audio.phrases, count_aloud=cfg.audio.count_aloud,
        party_show=cfg.music.party_show, key_notes=cfg.music.key_notes, tunes=cfg.music.tunes,
        tune_volume=cfg.music.tune_volume, background_folder=Path(cfg.music.background_folder),
        fade_after=cfg.music.fade_after, reward_seconds=cfg.music.reward_seconds,
        reward_presses=cfg.music.reward_presses, reward_window=cfg.music.reward_window,
        reward_rule=cfg.music.reward_rule, reward_animals=cfg.music.reward_animals,
        reward_min_gap=cfg.music.reward_min_gap, bundled_tracks=cfg.music.bundled_tracks,
        reward_source=cfg.music.reward_source, party_volume=cfg.music.party_volume,
        party_duck=cfg.music.party_duck)
    audio._asked = {}
    audio._clock = lambda: audio.now
    loader = getattr(audio, "voice_loader", None)
    for method in ("get", "get_packaged"):
        original = getattr(loader, method, None)
        if original is None:
            continue

        def asked(group, key, _original=original):
            audio._asked[group] = str(key)
            return _original(group, key)
        setattr(loader, method, asked)
    return audio


def live_effects(eng):
    """What is on screen by class name, so a strip can say how crowded it is."""
    counts = Counter(type(e).__name__ for e in getattr(eng, "effects", ()))
    particles = getattr(eng, "particles", None)
    if particles is not None:
        try:
            counts["particles"] = len(particles)
        except TypeError:
            pass
    return dict(sorted(counts.items()))


def stage_frame(eng, size):
    """Who is on the page now and how much of the screen each one fills."""
    w, h = size
    lip = eng.layout.crest()
    return {
        "phase": eng.phase, "party": eng.party,
        "friend": eng.friend, "daisies": len(eng.daisies),
        "subjects": [{"name": who, "height": round(box.h / h, 3), "centre_x": round(box.centerx / w, 3),
                      "top": round(box.top / h, 3), "visible": round(max(0, min(box.bottom, lip) - box.top) / h, 3)}
                     for who, box in eng.subjects()],
        "show": [{"name": who, "how": how} for who, how in eng.idle_show.figures],
    }


def run_scenario(pygame, np, app, cfg, name, size, out, root):
    from lilypad.audio.tracks import BeatClock
    from lilypad.effects.engine import EffectEngine
    from lilypad.input.base import KeyEvent
    from lilypad.input.mapper import KeyMapper
    from lilypad.stage import runtime

    source, cfg = cfg_path_name(cfg), config_for(cfg, name)
    staged = runtime.is_stage(cfg)
    events, shots = script_for(name, cfg.stage)[0], shots_for(name, staged, cfg.stage)
    cues, shown, emptied = [], [], None
    party = None
    sounds = []
    surface = pygame.display.get_surface()
    surface.fill((0, 0, 0))
    if staged:
        # The mixer plays in real time and this clock does not: let the beats run on the
        # frames alone, or two runs would dance differently.
        BeatClock.resync = lambda self, position: None
        eng = runtime.build_engine(size, cfg, root=root, rng=random.Random(SEED))
        audio = runtime.build_audio(cfg)
        runtime.connect(eng, audio)
    else:
        eng = EffectEngine.from_config(size, cfg, rng=random.Random(SEED), lily_seed=SEED, root=root)
        audio = build_audio(app, cfg, sounds)
    held = set()
    mapper = KeyMapper(chord_window=cfg.effects.chord_window)

    def on_animal(animal, now):
        shown.append({"t": round(now - WARMUP, 3), "name": animal})
        audio.note_animal(animal, now)

    def heard(played, now):
        cues.extend({"t": round(now - WARMUP, 3), **{k: v for k, v in dataclasses.asdict(c).items()
                                                      if k == "kind" or v != type(c).__dataclass_fields__[k].default}}
                    for c in played)

    eng.on_animal = on_animal
    if getattr(eng, "storybook", None) is not None:
        eng.storybook.on_show.append(audio.storybook_shown)

    def handle(action, now):
        audio.on_action(action)
        eng.spawn(action, now)
        if staged:
            heard(runtime.after_spawn(eng, audio, None, now), now)
            return
        if eng.praise:
            audio.narrate(eng.praise, now)
            eng.praise = None

    def step(now, due):
        audio.now = now
        for _, key, pressed in due:
            (held.add if pressed else held.discard)(key)
            if pressed:
                woke = eng.wake(now)
                eng.attract_key(key)
            for action in mapper.feed(KeyEvent(name=key, pressed=pressed, ts=now)):
                handle(action, now)
            if pressed:
                if woke:
                    audio.narrate("lily_hi", now)
                audio.notify_activity(now)
        for action in mapper.poll_holds(now):
            handle(action, now)
        if eng.consume_celebration():
            audio.on_celebration()
        if staged:
            runtime.before_update(eng, audio, held, now)
        if not cfg.music.party_show:
            eng.update(1 / FPS, now)
            audio.set_idle(eng.attract is not None)
        audio.tick(now)
        if audio.consume_party_started():
            nonlocal party
            party = {"t": round(now - WARMUP, 3), "beat_clock": False, "ended": None}
            eng.start_party(now, audio.beat_clock)
        elif eng.party and not audio.party_active:
            party["ended"] = round(now - WARMUP, 3)
            eng.end_party(now)
        elif eng.party and audio.beat_clock is not None and eng.beat_clock is not audio.beat_clock:
            party["beat_clock"] = True              # the track, and its clock, start later
            eng.set_party_clock(audio.beat_clock)
        if cfg.music.party_show:
            eng.update(1 / FPS, now)
            audio.set_idle(eng.attract is not None)
        if staged:
            heard(runtime.after_update(eng, audio, None, now), now)
        eng.draw(surface)
        if not eng.asleep:
            app._draw_party_meter(surface, audio.reward_progress)
            if getattr(eng, "album", None) is not None:
                eng.album.draw(surface)

    def pixels():
        return pygame.surfarray.array3d(surface).astype(np.int16)

    def changed(a, b):
        return np.abs(a - b).max(axis=2) > PIXEL_STEP

    warm = round(WARMUP * FPS)
    queue = sorted((warm + round(t * FPS), k, p) for t, k, p in events)
    shot_ticks = {warm + round(t * FPS): t for t in shots}
    last_press = max((tick for tick, _, pressed in queue if pressed), default=warm)
    end = max(max(shot_ticks), last_press + round(12 * FPS))
    rest = previous = None
    motion, frames = [], []
    try:
        eng.wake(0.)
        for tick in range(1, end + 1):
            due = [e for e in queue if e[0] == tick]
            step(tick / FPS, due)
            now_px = pixels()
            if tick == warm - 1:
                rest = now_px
            motion.append(float(changed(now_px, previous).mean()) if previous is not None else 0.0)
            previous = now_px
            if staged and tick >= last_press:
                if eng.subjects():
                    emptied = None
                elif emptied is None:
                    emptied = (tick - last_press) / FPS
            if tick in shot_ticks:
                luma = now_px @ np.array((0.2126, 0.7152, 0.0722))
                new = changed(now_px, rest) if rest is not None else np.zeros(luma.shape, bool)
                xs, ys = np.nonzero(new)
                frames.append({
                    "t": shot_ticks[tick], "image": surface.copy(),
                    "keys_down": sorted(k for t, k, p in queue if p and t <= tick
                                        and not any(t2 > t and t2 <= tick and k2 == k and not p2
                                                    for t2, k2, p2 in queue)),
                    "motion_pct": round(100 * motion[-1], 2),
                    "new_pct": round(100 * float(new.mean()), 2),
                    "new_box": ([round(float(xs.min()) / size[0], 3), round(float(ys.min()) / size[1], 3),
                                 round(float(xs.max()) / size[0], 3), round(float(ys.max()) / size[1], 3)]
                                if xs.size else None),
                    "luma_mean": round(float(luma.mean()), 1),
                    "luma_p95": round(float(np.percentile(luma, 95)), 1),
                    "live": live_effects(eng),
                    **({"stage": stage_frame(eng, size)} if staged else {}),
                })
    finally:
        if hasattr(eng, "close"):
            eng.close()
        audio.close()

    ambient = max(motion[round(FPS):warm - 1]) if warm > FPS + 1 else 0.0
    quiet = max(ambient * 1.5, 0.0005)
    settled, run = None, 0
    for tick in range(last_press, end):
        run = run + 1 if motion[tick] <= quiet else 0
        if run >= round(SETTLE_HOLD * FPS):
            settled = (tick - run + 1 - last_press) / FPS
            break
    peak = max(motion[warm:end], default=0.0)
    report = {
        "scenario": name, "size": list(size), "config": str(source),
        "presses": [{"t": round((tick - warm) / FPS, 3), "key": k} for tick, k, p in queue if p],
        "ambient_motion_pct": round(100 * ambient, 3),
        "peak_motion_pct": round(100 * peak, 2),
        "settle_seconds_after_last_press": None if settled is None else round(settled, 2),
        "frames": [{k: v for k, v in f.items() if k != "image"} for f in frames],
        "sounds": [dict(s, t=round(s["t"] - WARMUP, 3)) for s in sounds if s["t"] >= WARMUP - 0.05],
    }
    if staged:
        report.update(mode="stage", cues=cues, friends_shown=shown, party_started=party,
                      page_empty_seconds_after_last_press=None if emptied is None else round(emptied, 2))
    stem = name.replace(":", "-")
    (out / (stem + ".json")).write_text(json.dumps(report, indent=1), encoding="utf-8")
    sheet(pygame, frames, size, out / (stem + ".png"), report)
    return report


def cfg_path_name(cfg):
    return getattr(cfg, "_source", "config")


def sheet(pygame, frames, size, path, report):
    thumb = (THUMB_W, round(THUMB_W * size[1] / size[0]))
    rows = -(-len(frames) // COLUMNS)
    board = pygame.Surface((COLUMNS * thumb[0], rows * (thumb[1] + LABEL_H) + LABEL_H))
    board.fill((18, 18, 22))
    font = pygame.font.Font(None, 20)
    settle = report["settle_seconds_after_last_press"]
    title = (f"{report['scenario']}   presses: "
             + " ".join(f"{p['key']}@{p['t']:g}" for p in report["presses"][:14])
             + f"   settles {'never' if settle is None else f'{settle:g}s'} after last press"
             + f"   peak motion {report['peak_motion_pct']:g}%")
    board.blit(font.render(title, True, (255, 232, 150)), (8, 9))
    for i, frame in enumerate(frames):
        x, y = (i % COLUMNS) * thumb[0], LABEL_H + (i // COLUMNS) * (thumb[1] + LABEL_H)
        board.blit(pygame.transform.smoothscale(frame["image"], thumb), (x, y))
        pygame.draw.rect(board, (70, 70, 80), (x, y, *thumb), 1)
        held = "+".join(frame["keys_down"][:4]) or "-"
        text = (f"t={frame['t']:+.2f}s  held {held}  moving {frame['motion_pct']:g}%  "
                f"new {frame['new_pct']:g}%  luma {frame['luma_mean']:g}")
        if "stage" in frame:
            phase = "party" if frame["stage"]["party"] else frame["stage"]["phase"]
            text = f"t={frame['t']:+.2f}s  {phase}  held {held}  luma {frame['luma_mean']:g}"
        board.blit(font.render(text, True, (232, 232, 236)), (x + 6, y + thumb[1] + 9))
    pygame.image.save(board, path)


def run(args):
    src = args.src.resolve()
    sys.path.insert(0, str(src))
    os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    os.chdir(src.parent)    # the app resolves its generated sounds from the repo root
    import numpy as np
    import pygame
    from lilypad import __main__ as app
    from lilypad import config
    from lilypad.effects import animal_art, animals, critter, glow, letters
    from lilypad.effects.assets import asset_root
    from lilypad.effects.layout import layout_for
    from lilypad.stage import runtime

    path = args.config.resolve() if args.config else src.parent / "config.toml"
    cfg = config.load(path)
    if args.mode:
        cfg = dataclasses.replace(cfg, experience=dataclasses.replace(cfg.experience, mode=args.mode))
    try:
        cfg._source = path.name
    except (AttributeError, TypeError):
        pass
    size = tuple(map(int, args.size.split("x")))
    if not runtime.is_stage(cfg):
        if wanted := [n for n in args.scenario if n.partition(":")[0] in STAGE_ONLY]:
            raise SystemExit(f"{', '.join(wanted)}: stage only; add --mode stage")
    random.seed(SEED)
    pygame.init()
    try:
        pygame.display.set_mode(size)
        args.out.mkdir(parents=True, exist_ok=True)
        root = asset_root(kiosk=False)
        animal_art.set_art_mode(cfg.effects.animal_art, root=root)
        critter.set_pip_art(cfg.effects.pip_art, root=root)
        if not runtime.is_stage(cfg):
            letters.set_letter_art(cfg.effects.animal_art, root=root)
            letters.set_eye_art(cfg.effects.animal_art, root=root)
            glow.set_fx_style(cfg.effects.fx_style, root=root)
            animals.prewarm(size[1], screen_width=size[0], max_sprite_width=cfg.effects.max_sprite_width,
                            layout=layout_for(cfg.scene.world))
        for name in args.scenario:
            report = run_scenario(pygame, np, app, cfg, name, size, args.out, root)
            settle = report["settle_seconds_after_last_press"]
            print(f"{name}: settles {'never' if settle is None else f'{settle:g}s'}, "
                  f"peak motion {report['peak_motion_pct']:g}%, "
                  f"{len(report['cues'] if 'cues' in report else report['sounds'])} sounds")
    finally:
        pygame.quit()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, epilog=SCENARIOS,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scenario", nargs="+", help="see the list of scenarios below")
    p.add_argument("--src", type=Path, default=ROOT / "src")
    p.add_argument("--config", type=Path)
    p.add_argument("--mode", choices=("classic", "stage"),
                   help="instead of the config's own, where shuffle films the stage")
    p.add_argument("--size", default="1280x720")
    p.add_argument("--out", type=Path, default=Path("work/strips"))
    p.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    argv = sys.argv[1:] if argv is None else argv
    args = p.parse_args(argv)
    for name in args.scenario:
        check_scenario(name)
    if args._worker:
        run(args)
    else:
        args.out = args.out.resolve()
        env = dict(os.environ, PYTHONHASHSEED="0", PYGAME_HIDE_SUPPORT_PROMPT="1")
        rest = [a for a in argv if a != "--out" and Path(a).resolve() != args.out]
        worker = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--_worker", "--out", str(args.out), *rest],
            env=env)
        if worker.returncode:
            raise SystemExit(worker.returncode)


if __name__ == "__main__":
    main()
