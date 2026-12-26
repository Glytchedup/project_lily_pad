"""Spike: build stage, tear down, build classic, tear down, N times; log resident memory."""
import gc, os, sys, time, types
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame
from dataclasses import replace
from pathlib import Path

CLEAR = sys.argv[1] if len(sys.argv) > 1 else "none"      # none | caches
CYCLES = int(sys.argv[2]) if len(sys.argv) > 2 else 8
SIZE = (1920, 1080)

def rss_mb():
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    except OSError:
        import ctypes, ctypes.wintypes as w
        class PMC(ctypes.Structure):
            _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD)] + [(n, ctypes.c_size_t) for n in
                ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                 "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = ctypes.c_void_p
        ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(pmc), pmc.cb)
        return pmc.WorkingSetSize / 1e6

def surf_mb():
    total = 0
    for o in gc.get_objects():
        if type(o) is pygame.Surface:
            try:
                total += o.get_width() * o.get_height() * o.get_bytesize()
            except pygame.error:
                pass
    return total / 1e6

def clear_caches():
    n = 0
    for name, mod in list(sys.modules.items()):
        if not name.startswith("lilypad") or mod is None:
            continue
        for attr, val in list(vars(mod).items()):
            if hasattr(val, "cache_clear"):
                val.cache_clear(); n += 1
            elif isinstance(val, type):
                for a2, v2 in list(vars(val).items()):
                    f = getattr(v2, "__func__", v2)
                    if hasattr(f, "cache_clear"):
                        f.cache_clear(); n += 1
            elif isinstance(val, dict) and ("cache" in attr.lower()):
                val.clear(); n += 1
    return n

pygame.init()
screen = pygame.display.set_mode(SIZE)
from lilypad.config import load as load_config
from lilypad.effects.engine import EffectEngine
from lilypad.effects import critter, letters
from lilypad.effects.animal_art import set_art_mode
from lilypad.effects.animals import prewarm
from lilypad.effects.assets import asset_root
from lilypad.effects.glow import set_fx_style
from lilypad.effects.layout import layout_for
from lilypad.stage import runtime
import lilypad.__main__ as M

cfg = load_config("config.toml")
root = asset_root(kiosk=False)
set_art_mode(cfg.effects.animal_art, root=root)
critter.set_pip_art(cfg.effects.pip_art, root=root)

def build_stage():
    e = runtime.build_engine(SIZE, cfg, root=root)
    a = runtime.build_audio(cfg, kiosk=False)
    runtime.connect(e, a)
    return e, a

def build_classic():
    letters.set_letter_art(cfg.effects.animal_art, root=root)
    letters.set_eye_art(cfg.effects.animal_art, root=root)
    set_fx_style(cfg.effects.fx_style, root=root)
    prewarm(SIZE[1], screen_width=SIZE[0], max_sprite_width=cfg.effects.max_sprite_width,
            layout=layout_for(cfg.scene.world))
    e = EffectEngine.from_config(SIZE, cfg, root=root, lily_seed=42)
    a = M.PlaygroundAudio(Path("assets/sounds/generated"), mute=cfg.audio.mute, volume=cfg.audio.volume,
                          voice=cfg.audio.voice, phrases=cfg.audio.phrases, count_aloud=cfg.audio.count_aloud,
                          party_show=cfg.music.party_show, key_notes=cfg.music.key_notes, tunes=cfg.music.tunes,
                          tune_volume=cfg.music.tune_volume, background_folder=Path(cfg.music.background_folder),
                          fade_after=cfg.music.fade_after, reward_seconds=cfg.music.reward_seconds,
                          reward_presses=cfg.music.reward_presses, reward_window=cfg.music.reward_window,
                          reward_rule=cfg.music.reward_rule, reward_animals=cfg.music.reward_animals,
                          reward_min_gap=cfg.music.reward_min_gap, bundled_tracks=cfg.music.bundled_tracks,
                          reward_source=cfg.music.reward_source, party_volume=cfg.music.party_volume,
                          party_duck=cfg.music.party_duck)
    return e, a

def run(e, frames=90):
    now = 100.0
    for i in range(frames):
        now += 1 / 60
        e.update(1 / 60, now); e.draw(screen)

print(f"clear={CLEAR} start rss={rss_mb():.0f} surf={surf_mb():.0f}", flush=True)
for c in range(CYCLES):
    for kind, build in (("stage", build_stage), ("classic", build_classic)):
        t = time.perf_counter()
        e, a = build(); built = time.perf_counter() - t
        run(e)
        up = (rss_mb(), surf_mb())
        a.close(); e.close(); del e, a
        if CLEAR == "caches":
            clear_caches()
        gc.collect()
        print(f"cycle {c} {kind:7s} build {built:4.1f}s  up rss={up[0]:5.0f} surf={up[1]:5.0f}  "
              f"down rss={rss_mb():5.0f} surf={surf_mb():5.0f}", flush=True)
