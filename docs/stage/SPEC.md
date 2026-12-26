# Lily Pad "stage" experience: build spec

Repo: `C:\Github_Repos\project_lily_pad`, branch `explore/toddler-first-redesign`. Audience: one 20-month-old, with a parent beside her. This spec is the contract every worker codes to. Sizes are fractions of screen width (W) and height (H). Times are seconds.

## 1. The idea

The screen is one page of a board book: a pale sky, one big sun, a dark grassy bank. A key brings ONE friend up in front of the sun and prints its name on the bank. Nothing else competes: no letter glyphs, particles, album strip, meter, attract loop, chaos overlay, comets, fireworks or storybook card. Press the same key again and the friend plays peekaboo behind the bank. After a parent-set amount of play the sun sinks, turns amber, and the page says "night night".

What "done" means is the acceptance test in section 12.

## 2. Shape of the code

- The classic app stays byte-for-byte as it is. `src/lilypad/effects/engine.py` is not edited.
- New package `src/lilypad/stage/`. Its engine, `StageEngine`, offers the same loop-facing surface as `EffectEngine` (section 10), and the main loop picks one by config.
- Config: `[experience] mode = "stage" | "classic"`. The dataclass default is `"classic"`; the shipped `config.toml` sets `"stage"`; `config.legacy.toml` sets `"classic"` explicitly. Settings for the stage live in a new `[stage]` table (section 11).
- The stage decides what a press did (new friend, repeat, acknowledgement only) and emits cues; audio and keyboard lights only follow cues. In stage mode `audio.on_action` is silent.
- Stage-specific loop steps live in ONE module, `src/lilypad/stage/runtime.py`, and `__main__`, `tools/art/filmstrip.py` and `lilypad/bench.py` all call it, so the tools measure the real app.
- Tests read the source text of `main()` for these literals, which must stay inside `main()`: `set_art_mode(cfg.effects.animal_art,` before the first `prewarm(`; `SLEEP_FPS if engine.asleep`; `lighting.set_sleep(engine.asleep)`; the wake call before `mapper.feed`. See `tests/test_sleep.py` and `tests/test_stencil.py`.
- Everything is driven by the `now` and `dt` passed in. No wall-clock reads, no unseeded randomness, in anything that affects pixels or cues. The stage has its own `random.Random` (seedable), separate from the classic engine's. One exception, by design: during a party the beat comes from the music's own clock, and the audio engine chooses the track, so party frames follow the music and not the seed.
- Python 3.11 is the floor. pygame-ce 2.5.7.

## 3. Layout (one `Layout` object computed from the screen size)

| Thing | Where |
|---|---|
| Sun disc | centre (0.50 W, 0.36 H), radius 0.29 H. Colour #FFF0C4, soft 0.012 H edge, slightly paler rim. Drawn by code, in front of the plate and behind the bank. |
| Bank lip (crest) | 0.65 H at the centre column, lower toward the edges. Measured per column from the bank layer's alpha once the art is loaded; the code-drawn fallback bank uses `0.65 H + 0.07 H * ((x - 0.5 W) / (0.5 W)) ** 2`. |
| Friend | centred on 0.50 W. Its manifest `anchor` point sits at crest + 0.015 H, so feet stand in the grass and the four front-view busts (cow, duck, pig, sheep) lose their straight cut behind the lip. Fliers (owl, pterodactyl) hover: anchor at crest - 0.04 H. |
| Friend size | The stage kit canvases carry 6% margins, so figure height is about 0.88 of canvas height. Default canvas height 0.648 H (700 px at 1080p, the native size). Giraffe canvas 0.833 H with anchor sunk to crest + 0.12 H. Brachiosaurus canvas 0.741 H, sunk to crest + 0.05 H. Never wider than 0.55 W. A per-creature override table lives in `stage/cast.py`. Check every creature's top edge stays below 0.02 H. |
| Word | Fraunces Black (`typeface` role `display`), lowercase, type size 0.20 H, shrunk to fit 0.50 W, cream #FFF1D6, baseline 0.875 H, centred, on the bank's dark face. Never over a companion. |
| Lily | left: centre x 0.095 W, feet at 0.955 H, on her own lily pad (pads are 0.075 H tall, bottom edge at 0.985 H) with a soft contact shadow. Her standing height is 0.30 H and each pose scales by the painted manifest's `heights` ratio (so `tummy` is about 0.165 H, `sit` 0.234 H). Rest pose `tummy`: it is painted facing right, toward the friend, so no mirroring. Asleep: `sit_blink`. |
| Pip | right: centre x 0.905 W, the bottom of his picture at 0.972 H (his feet stand at 0.958 H, level with Lily), height 0.21 H (stage kit `[pip]`: idle, blink, cheer), on his pad, looking out at the child at rest. |
| Daisies | along the foot of the page, feet at 0.995 H, one column per keyboard column (use `lilypad.lighting.keymap.position(key)` and `COLS`), each keyboard row nudged by up to 0.36 of a column so the keys of one column open side by side and not on top of each other, spanning 0.20 W to 0.80 W, so a daisy never sits under a companion. Height 0.085 H. Drawn before the word, and never touching it: the top of an open daisy stays clear of the word's descenders (g, j, p, q, y). |

Draw order each frame: page (one opaque blit of a cached surface that already holds plate, disc and bank) → subject (friend or ducklings) → the part of the bank layer that overlaps the subject's rectangle (re-blit clipped, so the subject is behind the lip) → daisies → word → Lily and Pip.

Performance budget (Raspberry Pi 5, 1080p60, software blits): one opaque full-screen blit, one large alpha blit for the friend, one bank patch, and small sprites. No per-frame scaling or rotation of large surfaces: move things by translation and swap pre-built pose frames. No full-screen alpha blit per frame; the dusk blend recomposes the cached page at most every 0.5 s.

## 4. What a press does

Every key press gets an acknowledgement on the next frame: its daisy opens (bud → open over 0.12 s, folds after 1.2 s, stays open while the key is held past the mapper's `hold_start` until `hold_end`) and a quiet tap sounds (at most one tap per 0.12 s). At most 8 daisies are open; the oldest folds early.

Then the press is classified. Mapper actions `chord`, `mash_start`, `mash_end`, `hold_start`, `hold_end` never pick a friend.

```
on press(key, now):
    acknowledge(key)
    clustered = (now - last_press_at) <= 0.15
    last_press_at = now
    if clustered:
        cluster_n += 1
        pending = None
        if cluster_n == 3: slap(now)          # once per cluster
        return
    cluster_n = 1
    if now < slap_until:
        pending = (key, now)                  # is this the first key of another slap?
        return
    act(key, now)

on update(now):
    if pending and now - pending.at > 0.15:   # nothing followed it: a deliberate poke
        act(pending.key, now); pending = None

slap(now): slap_until = now + 2.0; the friend on stage gives one small bob (0.02 H);
           Pip shows his happy closed-eye face for 1 s; one soft low thud; no voice.
```

`act(key)`:

- Letter (and F7-F12, each a fixed dinosaur: F7 stegosaurus, F8 triceratops, F9 brachiosaurus, F10 pterodactyl, F11 trex, F12 velociraptor):
  - Same friend already on stage → repeat (section 6).
  - Otherwise, if a friend arrived less than 0.5 s ago → nothing more (the acknowledgement already happened).
  - Otherwise → new friend (section 5).
- Digit → counting (section 7). Same 0.5 s rule.
- Space → Pip hops 0.15 H (0.5 s, `cheer` pose in the air) with a soft boing.
- Arrows → Pip leans that way (left/right: 0.02 W and back; up: a small hop; down: a small duck).
- Enter → Lily waves (`wave` pose, 1.2 s).
- Everything else → the acknowledgement only.

Any press at all keeps the current subject on stage until at least now + 2.5 s.

## 5. A friend's life

| t | What |
|---|---|
| 0 (first frame after the press) | Whole friend, full size, opaque, 0.05 H low. Tap. The previous subject, if any, drops behind the bank in 0.15 s and its voice fades out over 0.08 s. `on_animal(name, now)` fires. |
| 0 to 0.20 | Rises to rest, ease-out, translation only. |
| 0.10 | Narrator says the name ("cow!"). The word fades in from 0.15 to 0.45. |
| name end + 0.30 | The friend's own sound, 6 dB under today's level. |
| after that | Still. One blink (the `blink` frame for 0.15 s) about 3 s after arrival. Then silence: nothing speaks unless a press causes it. |
| `hold_seconds` (6.5) after the last press that reached this friend | It sinks behind the bank over 0.8 s and the word fades with it. The page is at rest by 7.5 s after a single press. |

Side-view friends face right as painted. Do not mirror them.

## 6. Repeat: peekaboo

The same key while its friend is on stage:

- While the name or the friend's sound is still playing → a small nod (0.02 H dip, 0.25 s) and nothing else.
- Otherwise → peek: over 0.20 s the friend slides down until its eye line (`eye_at`) is 0.045 H above the lip, eyes shut (`blink` frame); it waits 0.40 s; then pops up over 0.18 s with a 0.012 H overshoot, eyes open, and its sound plays at the pop. If the name was last spoken 4 s or more ago, the name plays at the pop and the sound follows it as in section 5. The word stays. The same key while it is down makes it pop at once.
- Every repeat restarts the hold.

## 7. Counting

A digit N (0 counts as 10): the current friend drops; N ducklings pop up behind the lip one at a time, 0.8 s apart, the first on the next frame, in a centred row following the crest (spacing min(0.085 W, 0.50 W / (N - 1)), so that ten still stand on the flat of the mound; height 0.17 H for N <= 5, 0.14 H for 6 to 8, 0.115 H for 9 and 10). Each is counted aloud as it appears and the last gets the "N!" ending. The word shows the number being spoken ("one", "two", "three"). They stay 4 s after the last one, then drop. The same digit again while they are up: they all hop 0.03 H and the ending is said again if nothing is speaking. This is the one deliberate exception to "one subject".

## 8. Party, sleep and goodnight

**Party.** (With `stage.party_dancers` above 0, the shipped setting, the turns below become solos in front of a dance line: `PLAN.md` D53. The paragraph describes the party without it, and its rules on sound and dusk hold for both.) The audio engine still decides when (8 different animals, no meter drawn). `start_party(now, beat_clock)`: the narrator's existing "party_start" line, then the track. Friends she has met this session take the stage one at a time, swapping every 8 beats (4 s without a beat clock), swaying 0.01 H on the beat, with their word and no voice. Pip dances on the beat, Lily alternates `cheer` and `sit` on bars, one or two daisies open on each bar. A letter key brings that friend at once (name spoken); rotation resumes 8 beats later. No fireworks, no flashing, no brightness pulsing. `end_party(now)`: the friend drops, the existing "party_end" line, back to rest, idle clocks restart. The narrator's line comes first and the track waits for it (8 s at most); a line that cannot start within 4 s is not said. While it sounds a new friend comes silently and a digit only gets its daisy and tap. A party never starts once dusk has begun: friends met from dusk on earn nothing, a party that falls due then is dropped, and a new day starts with an empty count. A party that falls due while the screen is black by day is held, and starts when a key wakes the screen. The audio asks the stage (`StageAudio.party_gate`, set by `runtime.connect`) at the moment it needs to know, never from a copy made earlier in the frame.

**Rest and sleep.** Rest is the empty page with Pip and Lily; Pip blinks now and then (Lily's resting pose has no blink frame) and they do not perform. No attract loop. After `display.sleep_timeout` without a key the screen goes black and the keyboard lights go out, exactly as classic (`asleep`). Any raw key wakes it.

**Goodnight.** Phases: `day` → `dusk` → `goodnight` → `night`.

- Engaged play time accumulates while the last press was under 10 s ago. When it reaches `wind_down_minutes` the stage waits for a moment with nothing on stage and no party (at most 60 s, then takes the next friend's exit), and starts `dusk`. A parent can also start it: both Shifts + Enter held 2 s (`goodnight_combo`, `goodnight_hold`).
- `dusk` (60 s): the page blends to night, the disc sinks 0.12 H and turns amber (#F0A860). Friends still come when called but sleepy: eyes shut, name spoken 6 dB softer, no own sound, 5 s hold, a repeat only nods.
- `goodnight`: the last friend she met (the sheep if none) rises asleep before the low amber disc. The word reads "night night". The narrator says "Night night, cow." once (clip `night/<name>`, falling back to `night/night`). Pip and Lily shut their eyes. Keys only acknowledge, dimly. After 12 s the picture fades to black over 6 s and the screen sleeps.
- `night`: a key wakes the night page (sleeping friend, "night night", low amber disc, nothing spoken). Keys only acknowledge. Black again after 20 s without a key.
- A new day starts when the screen has been asleep for `rest_minutes`, or on the parent combo.

The night page is the painted moonlit plate (section 13), the bank multiplied by #8090C8, and the disc as given per phase. `[stage] light = "moon"` makes the play state that night page as painted (disc a pale moon #F4F1DC at the day position); dusk, goodnight and night then only sink the disc, turn it amber, and darken the whole page to 72%. With `light = "day"`, dusk crossfades the day page to the night page darkened to 72%.

## 9. Cues: what audio and lights hear

`StageEngine.drain_cues()` returns and clears a list of `Cue(kind, name="", key="", n=0, gain=1.0)`:

| kind | Audio does |
|---|---|
| `tap` | the key's pentatonic note (`AudioEngine._play_note`) at 0.3 gain |
| `thud` | one soft low note for a slap |
| `hush` | fade the narrator's voice and the creature's voice over 80 ms. Each voice has two mixer channels: a clip asked for while one fades starts at once on the other, so nothing waits for a later frame and no fade is cut short. |
| `name` | narrator clip `animals/<name>` (gain 0.5 during dusk) |
| `voice` | the creature's own cue (`ANIMAL_VOICES[name]`) on one reserved channel at 0.5 gain |
| `count` | narrator clip `numbers/<n>`, or `endings/<n>` when `name == "final"` |
| `say` | narrator clip by id: `praise/party_start`, `praise/party_end`, `night/<name>` |
| `boing` | Pip's hop, soft |

The engine times `voice` from the name clip's length: it calls `engine.name_seconds(name)`, a hook the runtime points at the audio engine (default 0.7 s when unknown). Missing clips are silence, never an error. Praise lines, letter names, "X is for..." phrases and milestone fanfares never play in stage mode.

Lights (`StageLighting`): steady dim cream; a pressed key glows coral (#F08A70 at about three quarters strength on the LEDs: 184, 106, 86) and fades over 1.2 s; the current friend's key stays softly lit; dusk and night dim to amber; goodnight fades to off. No ripples, rainbows or mash strobe.

## 10. The loop-facing surface of `StageEngine`

Attributes the loop reads: `asleep`, `party`, `praise` (always None), `album` (None), `attract` (None), `storybook` (None), `show` (None), `parade` (None), `beat_clock`, `blooms` (empty), `on_animal` (hook, set by the loop).

Methods: `from_config(size, cfg, *, root, rng=None, lily_seed=None)`, `spawn(action, now)`, `update(dt, now)`, `draw(surface)`, `wake(now) -> bool`, `attract_key(name)` (no-op), `consume_celebration() -> False`, `start_party(now, beat_clock)`, `end_party(now)`, `set_party_clock(clock)`, `tracked()` (yields nothing), `lighting_frame()` (None), `note_frame_time(seconds)`, `close()`.

Stage extras: `drain_cues()`, `name_seconds` (hook), `parent_keys(held, now)` (goodnight combo), `phase`, `friend` (name on stage or None), `friend_key`.

Stats keep working unchanged: the loop still calls `play.on_action` for every action, and the engine calls `on_animal(name, now)` once each time a press brings a friend up (not for repeats, not for party rotation).

## 11. Settings (`[stage]`)

| Key | Default | Meaning |
|---|---|---|
| `light` | `"day"` | `"day"` or `"moon"` |
| `wind_down_minutes` | `10.0` | engaged play before dusk; 0 = never |
| `rest_minutes` | `30.0` | sleep needed before a new day |
| `hold_seconds` | `6.5` | how long a friend stays after the last press |
| `word` | `true` | print the name |
| `goodnight_combo` | `["LEFTSHIFT", "RIGHTSHIFT", "ENTER"]` | parent's goodnight / new-day gesture |
| `goodnight_hold` | `2.0` | seconds the combo is held |

## 12. Acceptance test

- **A.** One press → one large centred subject on the next frame, at least 45% of H tall. (The alligator, long and low and held to 0.55 W, shows 0.43 H on that frame and 0.50 H at rest: the one accepted exception.)
- **B.** Held, then the page is settled by about 8 s. No cuts.
- **C.** The same key gives the same friend, with one small variation.
- **D.** A palm slap gives one soft response: at most one friend, no flash, no stack, every key acknowledged. Three slaps a second apart do not change the friend; "C, then D 0.7 s later" does.
- **E.** Readable in a lit room: day rest frame mean brightness 140 to 200 of 255 (not dark, not a white glare; the built page rests at about 192).
- **F.** No HUD. The only typography is the one word.
- **G.** Name → own sound → silence. No stacking, nothing sudden or loud. A slap speaks at most one name.
- **H.** A natural end (goodnight), and nothing performs to win her back.
- **I.** Fits the Pi 5 budget in section 3.

## 13. Art kit `src/lilypad/assets/stage/`

Already there: `manifest.toml` with `[animals.<name>]` rows (same schema as the painted kit: `frames` idle/blink[/step], `native_height`, `anchor`, `eye_at`, `back_at`, `view`) and `[pip]`, at about twice the painted size. Being painted now, and described by these manifest keys (code must work before they land, and when they are absent):

```toml
[page]
plate = "page/day.webp"     # opaque 1920x1080 painting: sky without a sun, far shore, water. Scaled to the screen.
night = "page/night.webp"   # the same view by bright moonlight
bank = "page/bank.webp"     # RGBA 1920x409, full screen width: the grassy bank with its lip; transparent at the corners
bank_top = 0.6213           # fraction of H of that strip's top row; it runs to the bottom of the screen

[props]
daisies = ["props/daisy_coral.webp", "props/daisy_white.webp", "props/daisy_yellow.webp"]   # open blooms; a key's column picks its colour
duckling = "props/duckling.webp"
```

These exist now, written by `tools/art/stage_page.py`. Scale the bank strip by `W / 1920` once at load. The crest is read from the scaled strip: per column, the first row whose alpha is over 127 (0.65 H at the centre column); smooth it with a median over about 0.02 W before standing a row of ducklings on it, because single grass blades stick up. The page is plate → disc → bank; there is no separate far-shore layer, because the lip hides the far shore wherever the disc can be.

A daisy opens by stepping through three sizes of its bloom (35%, 70%, 100%) built once at load, anchored at the foot of its stem.

Every kit degrades alone and logs once: no stage kit or a missing frame → the painted kit's frame scaled up; no page art → a code-drawn page (sky gradient #96D9CF to #E2F0DE, disc, bank #3A7960 to #21544C with the crest formula); no night plate → the day page multiplied by #4A588E plus 12% of #2B3470; no daisy → a drawn one; no duckling → the painted `minis/duck`. Lily and the lily pads come from the painted kit (`effects/lily.py`, `effects/critter.py` show how they are loaded).

Friends, words and companions are drawn at 80% brightness on the darkened (72%) night page; build those dimmed copies once, not per frame. On the way there and back (dusk, dawn) they pass through a few fixed levels (100, 95, 90, 85, 80%), each change on one of the page's own repaint steps, never a per-frame fade and never one 20% jump.


## 14. Decided after the reviews (the code is right where this differs from the sections above)

- A new day's light comes up in 6 steps over 3 s (dawn).
- A friend already up when dusk starts dozes: eyes shut, its own sound dropped, 5 s more.
- A friend's own key while it is sinking away brings it back up.
- A palm slap also bobs the ducklings. Ducklings counted at dusk are counted at half gain.
- The screen never sleeps during a party.
- `music.key_notes`, `audio.count_aloud`, `audio.mute` and `scene.lily` act on the stage too. `audio.voice`, `audio.phrases`, `music.party_show`, `lighting.mirror_animals` and `display.idle_timeout` do not: the narrator always speaks, and `music.tunes` is either "off" (no party) or the party.
- The goodnight combo's keys are ordinary keys as well: Enter makes Lily wave, and pressed together they are a palm slap.
- A new subject asks `engine.may_replace(now)`: 0.5 s since the last one came and at most one figure still in view, so there are never more than two figures on the page.
- The four front-view busts (cow, duck, pig, sheep) hide the cut at the bottom of their picture behind the lip at every size.
- With both eyes in view, both shut.

## 15. Decided after the later review rounds (the code is right where this differs from the sections above)

- Each voice (narrator, friend's sound) owns two mixer channels and cross-fades over 80 ms. `_Voice.play` sets the channel's volume to 1.0 around every play, because a fade can leave it lowered.
- The party gate has three answers: `open`; `held` (a black screen by day, or the few notice frames before dusk: a party that falls due waits and friends still count); `evening` (dusk has begun or the parent asked for goodnight: the party is dropped and the count emptied).
- A new day by every route (the parent's combo at night, a key after `rest_minutes`, a screen sleep by day of `rest_minutes` or more) empties the count towards the next party and drops a held one.
- A party called off before its track began says no closing line; its opening line, if sounding, is hushed; nobody new comes on for it. A party whose track is playing when goodnight is asked finishes first.
- `music.party_show` on the stage only decides whether the dance follows the track's beat map.
- The cow's fit is height 0.68 H, sink 0.035 H and the pig's sink is 0.09 H, so their straight cuts stay behind the grass at the top of the peekaboo pop. The cow is drawn about 5% above her packed frame at 1080p.
- Friends dim in five fixed levels through dusk (100, 95, 90, 85, 80%).
- Open daisies sit low enough to clear the descenders of the word, so their stems can run off the bottom of the screen.
- During a party's opening a frame longer than 0.5 s counts as 0.5 s towards the 8 s track wait and the 4 s line window, and the track never starts before the stage has heard of the party.
- The duck and the sheep are outlined all round (no cut): the peekaboo pop may lift them clear of the grass by no more than the pop itself.
- A sound file that cannot be decoded is silence; the stage still starts.
