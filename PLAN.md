# PLAN.md — Architecture & decision log

Built from RESEARCH.md findings. The optional post-research interview was skipped: research
confirmed the pre-registered hypotheses (direct-HID lighting primary, KMSDRM rendering), and
the only deviation from the original spec — targeting Raspberry Pi OS **Trixie** rather than
Bookworm — is a straight version bump with no architectural impact.

## Target platform

- **Board:** Raspberry Pi 5 (4 GB) — see BOM.md (Pi 4 works too; config is identical)
- **OS image:** Raspberry Pi OS **Lite 64-bit (Trixie / Debian 13)**, current release via
  Raspberry Pi Imager
- **Python:** 3.11+ floor (Trixie ships 3.13; dev box runs 3.14)
- **Rendering:** pygame-ce on SDL2 KMSDRM, fullscreen native mode, no desktop/compositor
- **Input:** python-evdev, `EVIOCGRAB` exclusive grab, root systemd service
- **Lighting:** direct USB (pyusb) speaking the OpenRazer wire protocol; OpenRazer daemon as
  fallback backend; mock backend for dev

## Architecture

```
                 ┌─────────────────────────────────────────────────┐
                 │                 main loop (60 fps)               │
                 │  __main__.py — mode select (--dev/--kiosk),      │
                 │  config load, backend wiring, frame clock        │
                 └───────┬──────────────┬──────────────┬───────────┘
                         │              │              │
              KeyEvents  │              │ actions      │ frame tick
                         │              │              │
   ┌─────────────────────┴──┐   ┌───────┴────────┐   ┌─┴──────────────────┐
   │ input/                 │   │ effects/       │   │ lighting/          │
   │  base.py (interface)   │   │  registry.py   │   │  base.py (iface)   │
   │  evdev_backend.py (Pi) │──▶│  engine.py     │──▶│  razer_hid.py (Pi) │
   │  sdl_backend.py (dev)  │   │  particles.py  │   │  openrazer_…py     │
   │  mapper.py             │   │  letters.py    │   │  mock.py (dev)     │
   │   keycode → action     │   │  numbers.py    │   │  keymap.py 6×22    │
   │   chords, mash-storm   │   │  ambient.py    │   │  effects: ripple,  │
   └────────────────────────┘   └───────┬────────┘   │  breathe, strobe   │
                                        │            └────────────────────┘
                         ┌──────────────┴─┐   ┌───────────────┐
                         │ audio/         │   │ escape.py      │
                         │  engine.py     │   │  ⇧+⇧+⌫ held 5s │
                         │  music.py      │   │  → clean exit  │
                         │  synth.py      │   └───────────────┘
                         │  tunes.py      │
                         └────────────────┘
```

**Event flow:** input backend produces normalized `KeyEvent`s (keycode, pressed/released,
monotonic time) → `mapper` classifies into semantic `Action`s (letter/number/space/arrow/
enter/special + chord/mash detection) → `engine` asks `registry` for effect instances and
runs them; every action is also forwarded to `lighting` (key ripple) and `audio` (cue).
`escape` watches raw key state independently of the mapper so no toddler input path can
mask it.

## Module breakdown

| Module | Responsibility | Testable without hardware |
|---|---|---|
| `lilypad/config.py` | TOML load/validate/defaults (stdlib `tomllib`) | ✔ unit tests |
| `lilypad/input/base.py` | `KeyEvent`, `InputBackend` protocol | ✔ |
| `lilypad/input/evdev_backend.py` | find all keyboard event nodes, `grab()`, non-blocking read | Pi only (VERIFY.md) |
| `lilypad/input/sdl_backend.py` | pygame KEYDOWN/KEYUP → `KeyEvent` | ✔ dev mode |
| `lilypad/input/mapper.py` | keycode→`Action`; 2-key chords; 5+ key mash-storm state machine | ✔ unit tests |
| `lilypad/effects/engine.py` | active-effect list, frame budget, degradation | ✔ unit tests (headless surface) |
| `lilypad/effects/registry.py` | action→effect factories, weighted random pick | ✔ unit tests |
| `lilypad/effects/particles.py` | bursts, fireworks, confetti | ✔ headless |
| `lilypad/effects/letters.py` | giant glyphs, bright palette | ✔ headless |
| `lilypad/effects/numbers.py` | N objects count-along | ✔ headless |
| `lilypad/effects/ambient.py` | idle attract (60 s), rainbow-chaos overlay | ✔ headless |
| `lilypad/lighting/base.py` | `LightingBackend` iface + shared frame math (ripple/breathe/strobe computed host-side into a 6×22 RGB grid) | ✔ unit tests |
| `lilypad/lighting/razer_hid.py` | pyusb: 90-byte reports, CRC, custom frame rows, brightness | Pi only (VERIFY.md) |
| `lilypad/lighting/openrazer_backend.py` | same iface via openrazer daemon | Pi only |
| `lilypad/lighting/mock.py` | logs/records frames | ✔ used by tests |
| `lilypad/lighting/keymap.py` | evdev keycode → (row, col) on BW Chroma 6×22 | ✔ unit tests |
| `lilypad/audio/engine.py` | pygame.mixer, mute flag, cue per action, idle background music | ✔ (mixer optional) |
| `lilypad/audio/music.py` | key → C-pentatonic note (from the LED matrix), diatonic triads | ✔ consonance property test |
| `lilypad/audio/synth.py` | generate WAVs: `Voice` instruments, notes, chords, character cues (pure stdlib math/wave) | ✔ unit-tested generator |
| `lilypad/audio/tunes.py` | four original instrumental loops, arranged + rendered to seamless WAVs | ✔ unit tests |
| `lilypad/escape.py` | hold-to-exit state machine (default: both Shifts + Backspace, 5 s) | ✔ unit tests |

## Key design points

- **Every key does something.** The mapper has a total mapping: unknown/oddball keycodes fall
  through to a "sparkle" action — Esc, Fn-emitted media codes, Windows key included. On the
  Pi nothing can reach the OS anyway (exclusive grab); mappings are about fun, not safety.
- **Chords:** two simultaneously-held mapped keys within 150 ms trigger a chord effect
  (color-mix supernova). **Mash-storm:** ≥5 keys held → rainbow chaos mode (screen overlay +
  keyboard strobe-rainbow) until held-count drops below 3.
- **Lighting frames host-side:** all animation math produces a 6×22 RGB grid at ~30 Hz;
  backends only ship the grid (rows 0x0B + custom-frame 0x0A) — so ripple/breathe/strobe are
  identical (and unit-testable) across razer_hid / openrazer / mock.
- **Escape hatch** reads raw held-key state (both Shifts + Backspace, continuous 5 s,
  config-overridable) → clean shutdown: restore keyboard to spectrum effect, release grabs,
  exit 0. systemd `Restart=always` would restart the app, so the service also ships
  `lilypad-stop` (`systemctl stop lilypad`) invoked via the escape path's exit code:
  escape exit uses code 0 + `SuccessExitStatus` and `Restart=on-failure`… simpler: escape
  exit runs `systemctl stop lilypad` when running under systemd (detected via
  `INVOCATION_ID`), plain `sys.exit(0)` in dev.
- **Audio:** all cues generated at install time by `synth.py` (`Voice` instruments for the
  musical layer, sine/noise envelopes for the character cues — pop, whoosh, boom, animals)
  plus letter/number names via `espeak-ng -w`. Mixer failure (no HDMI audio) degrades to
  silent, never crashes. `mute = true` config short-circuits everything.
- **The keyboard is an instrument.** Every key maps to a note of the C major pentatonic
  scale, derived from the same 6×22 matrix the lighting uses (lower rows = lower notes,
  left→right climbs, folded into MIDI 48–88). That scale has no minor 2nd, tritone or major
  7th in any inversion, so *any* set of keys pressed together is consonant by construction —
  a two-year-old leaning on the keyboard plays a chord, not a cluster. Keep the mapping
  pentatonic; never "fix" a clash downstream. Two-key chords add the diatonic triad their
  lower note roots; mash storms get an open add9 swell.
- **Background tunes:** four original anthemic-pop instrumental loops (`tunes.py`), rendered
  offline into seamless ~20 s WAVs and played through `pygame.mixer.music` during attract
  mode only, fading out on the next keypress. Same key as the key notes, so a child playing
  over a tune is playing in it. `music.tunes = "always" | "off"` overrides.
- **60 fps budget:** engine tracks EMA frame time; over budget → halves particle caps and
  disables trail effects first, then reduces to single-effect mode. Never drops input.
- **Config** (`/etc/lilypad/config.toml`, dev: `./config.toml`): volume, mute, brightness,
  escape combo + hold seconds, idle timeout, particle caps, lighting backend selection
  (`auto` → razer_hid → openrazer → mock).

## Decision log

| # | Decision | Rationale (research §) |
|---|---|---|
| D1 | Pi OS Lite 64-bit Trixie | Current stable, kernel 6.12 LTS, 5-yr support (§0) |
| D2 | Direct-HID lighting primary, OpenRazer fallback | DKMS on Pi is the fragile path; protocol fully documented (§1) |
| D3 | pygame-ce from pip in venv | Distro pygame ships broken SDL for Lite; pip wheels bundle KMSDRM-enabled SDL (§3) |
| D4 | KMSDRM direct, no compositor | Fewest moving parts at 60 fps (§3) |
| D5 | Root systemd service | evdev grab + DRM + USB control all need privilege; single-purpose appliance (§2) |
| D6 | evdev grab of ALL keyboard nodes | BW Chroma splits media keys onto a second event node (§2) |
| D7 | Pi 5 + official 27 W PSU, no hub | 1.6 A USB budget only with PD 5A; keyboard ≤500 mA (§5) |
| D8 | Overlayfs opt-in after verification | Read-only root survives power pulls but blocks updates (§4) |
| D9 | Sounds synthesized + espeak-ng at install | Zero copyright exposure in a public repo (§6) |
| D10 | Lighting math host-side, backends dumb | One implementation of ripple/breathe/strobe, fully unit-testable |
| D11 | Key notes are C major pentatonic | The scale has no minor 2nd / tritone / major 7th in any inversion, so a toddler mashing keys is consonant *by construction* — no runtime filtering, no taste calls |
| D12 | Note layout derived from `lighting/keymap.py` | One layout table, not two: adding a key for the LEDs places it musically at the same time |
| D13 | Tunes are original, in the requested style, not transcriptions | Chord progressions/tempo/production style aren't protectable, specific melodies are; keeps D9's zero-copyright-exposure property intact |
| D14 | Background tunes only during attract mode (default) | Music behind active play competes with the child's own notes; behind an empty room it invites them back |
| D15 | Animals are spec rows + one generic drawer, not 26 bespoke functions | A thousand lines of hand-drawn creatures drift in style and can't be reviewed; a data row per animal keeps the cast editable and the house style uniform. The four originals stay bespoke — they ship and look right |
| D16 | New animals are side-on and cross the screen; the original four stay front-on and peek | Mirroring or walking a *front* view sideways looks broken. Drawing orientation therefore decides the performance, and both stay correct |
| D17 | Sprite construction may be arbitrarily expensive | Everything is cached by (name, height, pose), so masks, alpha-multiply clipping and scaling are free at runtime. Only the per-frame blit budget is sacred |
| D18 | Concurrent animals capped at 5 | Every letter having a creature means a two-handed run stacks a dozen full-height alpha blits per frame — several times dearer on the Pi's software path than on the dev box. The letter and burst still fire, so no key goes dead |
| D19 | Sleep is a black *picture*, not a powered-down output | On a Pi 5 there is no software route to DPMS (`vcgencmd display_power` is gone; the DRM `dpms` node is read-only — both checked on the device), and dropping the output risks the HPD deadlock that `video=HDMI-A-1:...D` exists to prevent |
| D20 | Any raw keypress wakes the screen, not just ones that map to an action | The parent escape combo is Shift+Shift+Backspace; a lone Shift produces no Action, and a hatch that looks dead in front of a black screen is worse than no hatch |
| D21 | Animal *shape* may come from a public-domain outline; everything else stays generated | The drawn cast fails on proportion, not detail — a giraffe is a giraffe because of its neck-to-leg ratio, which stacked ellipses are structurally bad at. A traced silhouette is a stencil, not a picture: colour, shading, markings, eyes, keyline and every bit of motion are still ours. It does depart from "nothing third-party", so it is opt-out via `effects.silhouettes`. D9's concern was *copyright exposure*, and CC0 carries none |
| D22 | Traced art shipped as a three-animal trial first, then the whole side-on cast | The open question was aesthetic, not technical, and no amount of desk review answers it. Three converted animals beside twenty-three drawn ones was the cheapest way to see the difference in situ before committing to thirty outlines, thirty eye anchors and a licence audit |
| D25 | Each outline chosen from up to eight candidates, not the first hit | The first result is frequently unusable in a way that only shows when you look: pterosaurs are usually drawn from above and read as paper kites, the default monkey reads as a blob, and half the "side" views are front-on. Fetching candidates is cheap; picking badly is permanent |
| D26 | A horn and a tusk are drawn procedurally on top of the outline | There is no unicorn to photograph, and every public-domain narwhal is tuskless or drawn from above. Both animals are *defined* by the missing part, and the app already has a white horse and a whale for them to be confused with |
| D27 | Pip rests well above the bottom of the screen (`Frog.floor_y`) | He used to settle with his feet on the last row of pixels, which left literally nowhere to draw what he was sitting on. The lily pad exists in the gap that change created |
| D28 | Pip's lily pad drifts to follow him | A fixed pad cannot promise he is ever actually sitting on one — a toddler will shove him into a corner within seconds. Pads float, so drifting reads as natural rather than as a bug, and it keeps the pad cosmetic: it never blocks him, because a character a child is steering should not catch on scenery |
| D23 | Traced sprites are prebuilt at startup | Assembling one costs tens of milliseconds against about two for a drawn one. Paid lazily that is a handful of dropped frames the first time a child presses that letter — exactly when the app should feel instant. Paid at boot it is ~150 ms nobody is watching |
| D24 | Only CC0 / public-domain silhouettes, checked per image | PhyloPic mixes licences and the image a taxon shows by default is often CC-BY-NC-SA. NonCommercial in this repo would follow everyone who forks it, for art we could replace in an afternoon |
| D29 | Painted AI art, narration and music stay in the repo, credited per file | The painted route is about 380 binary files (22 MB), and keeping them in git means a fresh clone and `install.sh` give the finished look with no extra download. D9's worry was copyright exposure: every file is an original generated from pinned prompts (Gemini images, ElevenLabs narration, Lyria music), with no reference to existing characters, and its `CREDITS.md` row records model, date and style ID so any single file can be found and replaced. D38 bounds the size |
| D30 | Painted is the default, every kit degrades on its own, and `config.legacy.toml` stays pixel-identical | The classic look is the fallback and the A/B. A missing or invalid manifest or frame drops only that kit to the older route (painted -> traced -> drawn, painted FX -> glow, painted letters -> outline font) and logs once, so an art problem cannot leave a child with a blank screen. The legacy profile sets every new switch off and the config tests pin it, so the old look is one `--config config.legacy.toml` away |
| D31 | A party is earned by meeting 8 different animals (`music.reward_rule = "animals"`) | The seconds-or-presses meter rewarded volume, so one mashed key could fill it. Variety is the thing worth rewarding. Repeats, digits and non-animal keys never count. The effect engine reports the animal it actually spawned (`on_animal` -> `AudioEngine.note_animal`), so F7-F12 dinosaur picks count by name. The `"play"` rule stays, set by the legacy profile |
| D32 | The party gap is counted from the previous party's end, and there is none before the first | The gap used to start at the first event of a run, so the first party waited out the whole `reward_min_gap` after launch even with all eight animals met, and a meter filled inside the gap fired only on the next keypress. The gap exists to space parties, so it needs a previous party to space from, and it runs from that party's END so the track's own length does not eat it. Owner feedback after a live test also cut it from 180 s to 120 s. `tick()` releases a meter held back by the gap the frame it expires |
| D33 | Letters are placed clear of the characters (`ctx.occupied()`) | A large painted letter landing on Pip, Lily or a crossing animal hides what the child is watching, and the letter just pressed must stay visible. The engine reports footprints (Pip and his pad, Lily, the storybook card, the album strip, crossing animals, other glyphs); a glyph takes the sky and margins and shrinks up to 15% when crowded rather than overlap. Party fireworks reuse the same footprints |
| D34 | Googly eyes are painted layers sized once at spawn and selected by `animal_art`, not by a new setting | Cream eyes with glossy brown irises make a letter feel alive, and only the pupils (bounce on arrival, wander, blink) move per frame, so the cost stays a few small blits. The same kit gives Pip his gaze, with iris size and travel fitted to his painted eye whites. Reusing `animal_art` means traced and drawn modes keep their original eyes, with no second switch to keep in sync. The first size was enlarged after review. Count-along digits keep their old look |
| D35 | Lily, a cartoon of the owner's daughter, ships in the repo | The owner chose to commit her likeness, as a six-pose gouache cartoon and not a photograph. She is a quiet background companion (six spots, a move every 75 s, waves at arriving animals, cheers on the beat in a party, asleep when the screen is), never a control, so removing her is `scene.lily = false` with nothing else changing |
| D36 | The bundled anthems are pitch-shifted to C major | Every key plays a C-major-pentatonic note (D11, D12). An anthem in another key would clash with a child's key presses, and a child playing over a track is the point of the party. Shifting the four Lyria tracks to C with ffmpeg rubberband extends D11's consonant-by-construction guarantee to the music. Each track ships with a `.beats.json` map so the show can lock to it; a track without one runs on a 120 BPM clock |
| D37 | The narrator is recorded, plays on one reserved mixer channel, and letter names always pre-empt | One channel means two clips can never talk over each other. A letter name cuts anything off, while "X is for Animal!" waits for 0.8 s of quiet and no letter in the last 0.6 s, so a mash speaks only names. A missing clip falls back to espeak (letters, numbers) or silence (phrases, praise), and `audio.voice = "espeak"` restores the old behaviour exactly. The A and E clips were re-recorded and their TTS spellings changed to "A" and "E" because the respellings "Ay" and "Ee" did not produce the letter names |
| D38 | Assets are budgeted and credited by a test, not by review | `tests/test_asset_budget.py` fails over 1.5 MB per file, 2.5 MB for music `.ogg` (anthems stream through `mixer.music` and are never decoded into RAM), 40 MB total, a file with no CREDITS row, or a manifest naming a missing file. AI generation makes adding files cheap, and the Pi's RAM and card are finite, so the rule is enforced where it cannot be forgotten |
| D39 | The "Today's play" card holds its numbers in memory and runs on the exit path under a hard deadline | The SD card has a corruption history, so nothing about a child's play is written to disk and "today" means "since power-on". The card appears after the parent has held the escape combo, so it ignores keys, returns at its deadline, ends at once on a quit signal and never raises: a parent must never be stuck behind a summary |
| D40 | Storybook cards never queue, hide or block input | A card is a reward for three presses of one letter, not a mode. The second press prefetches on one decode thread; a card not ready within 1 s skips the show. Every key still draws over a card, so nothing a child does is swallowed. With `effects.storybook = "off"` no thread exists and no pixel changes |
| D41 | The child keeps control: encounters hand it back at once | Pip's greetings, ducks, rides and jumps are decoration. An arrow press ends a ride immediately, a ride expires after eight seconds, encounters share a six-second cooldown and pause when the frame budget degrades (quality scale under 0.5), and a pause can add at most 1.5 s to a crossing |
| D42 | V is a feathered raptor carrying an orange kitten in a gold crown and sunglasses | Owner request, replacing the earlier velociraptor look. The kitten is an original character, toes are rounded with no claws, and the pose sheet, sprite frames and storybook card V were repainted together so all three agree |
| D43 | The "Today's play" card is one page built as a base plus layers, and its picture lives apart from its loop | The card was redrawn from first principles (2026-12-24): three designs were built and judged by a panel, and the result joins the strongest two (a hero time, one sentence and one annotated ribbon; the alphabet as shelves). `effects/playcard.py` only draws; `summary.py` only keeps the exit contract of D39, so a drawing change cannot weaken it. The static card is defined as the base with every layer at rest, so the entrance cannot end on anything but the card. `halt()` is polled before every animal picture and section, a section that fails is left out, and a card too short to stage is shown whole. Parent-facing text has its own two typefaces (`assets/fonts`); the child's letters keep theirs |
| D44 | The exit combo is kept out of the play stats by a filter in the main loop, and a key press means one key | A review found that leaving with the combo showed as play: three presses, a chord and three holds, and sometimes a sitting, so "No play yet" could never appear. `PlayStats` stays a plain counter; `stats.ComboFilter` sits in front of it because only the loop knows which keys are held. A press of a combo key is in doubt until that key comes up (it was play) or the app exits (it was the gesture, and `finish` drops it with what it set off). While anything is in doubt, everything after it waits in one line (other keys, animals, parties) and is replayed in order, so the stats always hear the session in the order it happened. Two simpler rules failed review first: counting combo presses only on release let a Shift held across other keys read as a silence that split the sitting, and releasing them on the next other key counted the gesture whenever a child touched the keyboard during the parent's hold. The line is capped (`MAX_WAITING`, 2,048) and per-frame party ticks are folded, so a wedged key cannot grow it. A combo key still down when the cap is reached is counted as play (it was pressed long before any exit, and a parent's five seconds cannot fill the line); an exit that follows cannot take that press back. Chords, holds and mashes are derived from presses already counted: they extend played time and are no longer presses. The press histogram is kept sitting by sitting (`press_runs`), and on the card each sitting owns whole columns made of whole buckets, so every mark is placed by one mapping, cannot land on the wrong side of a gap, and a bar is a whole number of presses; when the gaps would be too many to read, none is drawn and the heading says the pauses are closed up |
| D45 | A second experience, the stage, sits beside the classic app and is chosen by `[experience] mode` | The classic app answers one key with a note, a letter, a spoken name, an animal crossing, particles and a ripple, and a palm on the keyboard with a storm. Filmed frame by frame (2026-12-25, `tools/art/filmstrip.py`), one press took 2 s to settle, set off 91 sounds, and a slap moved a quarter of the screen. For a 20-month-old that is noise: she cannot tell which thing her key did. The stage answers a key with one large friend, its name printed once and spoken once, its own sound, then silence. It is a separate engine (`lilypad/stage/`) with the same loop-facing surface, not a mode inside `effects/engine.py`, because almost nothing is shared (no glyphs, particles, album, storybook, attract or milestones) and because the classic app must not change: `config.legacy.toml` and `mode = "classic"` reproduce the old frames byte for byte, checked against strips captured before the first edit. The shipped `config.toml` selected the stage (now `shuffle`, D50); the dataclass default stays `classic`, so a config written for the old app behaves as it did |
| D46 | On the stage the picture decides what a press did, and sound and lights follow | In the classic loop the audio engine hears every action directly, so a slap that the picture ignores still speaks five letter names. On the stage the engine classifies each key-down first and emits cues (`tap`, `thud`, `boing`, `name`, `voice`, `count`, `say`, `hush`); `StageAudio.on_action` is silent. The rules are few and timed from key-downs, not from the mapper's mash detection: keys within 0.15 s of the last one are a cluster and never choose a friend; three in a cluster is a slap, which earns one bob, Pip's happy face and one soft thud, and for 2 s afterwards a lone key waits 0.15 s to prove it is alone; a new subject waits until the last one is 0.5 s old and at most one figure is still in view. Every key still opens its daisy on the next frame, so nothing she presses is ignored. The same key again is peekaboo (duck to the eye line, wait, pop with the sound), because repeating one key is what a toddler does and it should be the best thing on the keyboard. A clip never waits for a later frame (each voice cross-fades between two mixer channels), because a waiting clip was lost or late after a stalled frame; and the audio asks the stage whether a party may start when it needs to know, because a copy made once a frame dropped parties at waking |
| D47 | The stage has no attract mode and it ends: play winds down to a goodnight (both replaced by D49: a show, and a nap any key ends) | Nothing on the stage performs to win her back; an empty page with Pip and Lily resting is a fine place to leave. After `stage.wind_down_minutes` of engaged play (default 10, 0 = never) the sun sinks and turns amber over a minute, friends come up with their eyes shut, softly named and without their own sound, the page says "night night", the narrator says goodnight to the last friend, and the screen goes dark. Keys then only wake the night page until the screen has slept `stage.rest_minutes` or a parent holds both Shifts and Enter. A natural end is kinder to hand over than a parent pulling the keyboard away mid-party, and it is the feature a parent asked the redesign panel for first. The party is kept (eight different animals still earn one song) but shows no meter, no fireworks and no flashing: friends she has met take turns in front of the sun. No party starts from dusk on; one that falls due in the last frames before dusk waits to see whether dusk comes. A party called off before its track says no closing line. A new day, by every route, starts the count from nothing |
| D48 | The page is daylight by default, the sun is drawn by code, and the bank is cut from its own painting | The night pond measured 10 of 255 at rest: handsome, and close to invisible in a lit living room at four in the afternoon. The stage's page rests near 180, with the same view repainted by moonlight for `stage.light = "moon"` and for goodnight. The plate is painted without a sun so the disc can be its own layer (it sits behind every friend as a halo, and it has to sink and change colour at dusk). The grassy bank is a separate painting on a flat colour, cut out and placed once by `tools/art/stage_page.py` with its lip at 0.65 of the screen height; a friend is drawn before the bank, so its feet stand in the grass and the four front-view busts lose their straight bottom edge (the cow and the pig sit deeper than the default to do so, `stage/cast.py`). The bank's face is shaded below its lit lip so that the cream word stands out. The cast is the painted cast re-packed from the same masters at about twice the size (`assets/stage/`, `tools/art/stage_pack.py`), because one friend now fills the page and upscaling 300 px sprites would show. The target Pi has 1 GB, so the stage loads only what it shows and never the classic kits alongside (in `shuffle` the pond's caches stay loaded: D50) |
| D49 | With nobody at the keys the stage puts on a small show, then takes a nap that any key ends (replaces the end of play in D47) | D47 let ten minutes of play end in a night that keys could not end. Dave tried it and asked why the toy had stopped working. A toy that does not answer reads as broken to a child, so an evening now has two kinds. A *nap* begins because nobody has been at the keys (`attract_minutes`, then `night_minutes` more), and any raw key-down ends it at once in any phase, with that press acting as by day. A *bedtime* is asked for, by the parent's gesture or by `wind_down_minutes` (now 0), and keeps `rest_minutes`. The show is the stage's form of the pond's running animals: at most two small friends in view, slow, nearly silent, there to say that the animals are still here. It is not a subject, so no key ever waits for it and nobody in it counts as met. The night is the stage's only darkness, so `display.sleep_timeout` is the pond's alone |
| D50 | The stage and the pond take turns in one process, behind a dark screen | Dave wanted the modes to shuffle by themselves and the running animals to stay in the rotation. A change on a lit screen would take a friend away from her; in the dark nobody sees the 1 to 5 s build, and the waking key lands on something already built. A restart of the process was rejected: it would let go of the keyboard grab and lose the play card. `rotation.Turns` keeps what outlives an experience (display, input, mapper, escape hatch, stats, lighting device) and builds the rest. A change waits until the screen has been dark for 5 s, so a child who comes straight back is answered at once; keys that arrive during a build wait and are answered by the new one. The pond's caches stay loaded; memory levels at about 340 MB on Linux at 1080p. A bedtime's night never changes over |
| D51 | Each friend has a recorded call, and one lullaby plays under the sunset | The synthesised moo was heard by a listening model as "two soft low hollow owl hoots", and the animal's own sound is what a press is for. Thirty calls were bought on the ledgered route, two or more takes each; the choice was made by a listening model that was not told the name, by level and by length, and startling ones were replaced by cubs, chicks or softer sounds. They are a stage-only set: `ANIMAL_VOICES` is shared with the pond, whose frames and sound stay as they were. The lullaby is wordless, in C major, quiet and even, ends by itself, and is streamed, never decoded whole |
| D52 | The small friends are their own pictures, sized to each other | The show needs a walking friend about a fifth of the screen high. They are made at startup from the kit's `idle` and `step` frames, scaled once, 22 friends in two poses, with heights in `cast.SMALL_HEIGHTS` so that a giraffe is taller than a fox and none is too small to see across a room. The four busts and the swimmers have no side view that could walk, so they only look in |
| D53 | The party is a line of small dancers with one solo at a time | Dave wanted the song to feel like a party. One friend at a time looked like ordinary play, and the friends she has met are what earned it. No fireworks (the pond has them) and no dark sky (on the stage, dimming means bedtime). The line is scenery: a key is answered as fast as ever. The eight friends with no walking picture get a small one made from their big one. The bow hangs on the song's end, because the length of a parent's own song is not known. `party_dancers = 0` keeps the old party |
