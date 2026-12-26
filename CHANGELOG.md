# Changelog

All notable changes to Project Lily Pad (Toddler Keyboard Playground) are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the project is
pre-1.0, so everything lands under Unreleased until first on-device verification.

## [Unreleased]

### Added (2026-12-26, on the Pi)
- **The stage is installed on the Pi** and holds 59 to 60 fps at 1080p with five dancers.
- `tools/pi/check_install.sh` reads every installed file back from the memory card and names the damaged ones.
- `find_pi.ps1` and `pi_run.ps1` reach the Pi over Tailscale when the PC is on another network.

### Added (2026-12-26, the toy never stops answering; exploratory branch `explore/toddler-first-redesign`)
Unverified on device; the on-device items are in `VERIFY.md` §7d. Why it is built this way: `PLAN.md` D49 to D53.

- **The party has a dance line.** While the song plays, up to five of the friends she has met come in one by one along the bank and bounce on the beat with Lily and Pip. Every few bars the one in the middle takes a solo at full size in front of the sun, then the line moves up a place and somebody new comes in. A letter brings that friend for a solo and says its name; a key that brings nobody tosses flowers. Petals fall, and the keyboard lights swell softly every two beats. When the song ends they jump twice together and go. `stage.party_dancers` (5) sets how many; 3 is lighter work, 0 is the party as it was, one friend at a time.
- **An idle show instead of a dead page.** After `stage.attract_minutes` (5) with no key, small friends walk, hop and fly across the page along the bank, and now and then one looks in at full size with its word. The narrator stays silent; with `stage.attract_calls` a friend calls softly, at most once in 45 s. Any key sends them behind the bank and does its normal thing.
- **Night night instead of the black screen.** After `stage.night_minutes` (5) more with no key the sun sets, the page says "night night" and the screen goes dark. This is a nap: any key-down, a lone Shift too, ends it at any point, the light comes back, and that same press acts. The stage no longer reads `display.sleep_timeout`.
- **A bedtime is still a bedtime.** An evening the parent asks for (both Shifts + Enter, 2 s) keeps its `stage.rest_minutes`. Play no longer ends by itself: `stage.wind_down_minutes` is now 0 by default.
- **The stage and the pond take turns.** `[experience] mode = "shuffle"`, the shipped setting, changes one for the other each time the screen has been dark for 5 s after a nap (or the pond's own sleep). The keyboard grab, the display, the lighting device and the play card's statistics carry on; the waking key lands on the new one. If one cannot be built, the other keeps its place.
- **A recorded call for each of the 30 friends**, replacing the synthesised cue on the stage (which stays as the fallback), and **a lullaby** of 83 s under the sunset. AI-generated, chosen by a listening model and a level check, credited in `assets/voice/CREDITS.md`. The pond keeps its synthesised calls.
- **Tools.** Film scenarios `show` and `nap`; `lilypad.bench --scenario show`; `tools/art/sfx.py` (buys one sound take through the spend ledger) and `tools/art/hear.py` (asks a listening model what a clip sounds like).

### Fixed (2026-12-26)
- **Keys pressed while nobody reads the keyboard** (the seconds a change-over takes, any long stall). The kernel throws its queue of 64 events away when it fills, and a held key fills it in a second or two. The Pi's keyboard backend now asks the device what is down and catches up, so a key held through it acts and the parent's exit combo counts. When taps are lost beyond telling which keys they were, they still wake the toy.
- The key of the friend looking in, or of the one asleep on the night page, moves that friend; it no longer draws a second one behind it.
- An empty duckling picture no longer ends the app on a digit.
- A damaged sound cue is silence in the pond too; it used to end the app. `escape.hold_seconds = 0` no longer does.
- Nine of the stage kit's `step` pictures had a flat cut where two paintings had been joined; the stage pack now mends the join. The classic pond's own `step` pictures (`assets/painted`) still have it.

### Added (2026-12-25, the stage; exploratory branch `explore/toddler-first-redesign`)
Unverified on device; the on-device items are in `VERIFY.md` §7d. Why it is built this way: `PLAN.md` D45 to D48.

- **The shipped config now starts the stage.** `config.toml` sets `[experience] mode = "stage"`: one page of a board book by daylight, where one key brings one friend. `stage.light = "moon"` gives the moonlit look, `[experience] mode = "classic"` gives the pond, and `config.legacy.toml` (now `mode = "classic"` by name) behaves as before. `install.sh` keeps an existing `/etc/lilypad/config.toml`, and a config with no `[experience]` table stays classic, so a Pi that is already set up needs the line added.
- **Play now has an end.** After `stage.wind_down_minutes` of engaged play (default 10; 0 turns it off) the sun sinks and turns amber over a minute, friends come up sleepy, softly named and without their own sound, the page says "night night", the narrator says goodnight to the last friend and the screen goes dark. Keys then only wake the night page. A new day starts after the screen has slept `stage.rest_minutes` (30), or on the parent's gesture: both Shifts + Enter held 2 s, which also starts the sunset early.
- **What a press does.** Every key opens a daisy and sounds a quiet tap. A letter (or F7 to F12, each a fixed dinosaur) brings one large friend up in front of the sun, prints its name once, speaks it, plays the animal's own sound, then is quiet. Space makes Pip hop, the arrows nudge him and Enter makes Lily wave. There are no letter glyphs, particles, album, storybook, attract loop or chaos mode.
- **Peekaboo.** The same key again ducks the friend behind the bank and pops it up with its sound.
- **A palm slap** gets one soft answer: a bob, Pip's happy face and a low thud. For a moment afterwards a lone key waits briefly to show it is a deliberate poke.
- **Counting.** A digit (0 means ten) pops up that many ducklings one at a time, counted aloud.
- **A calm party.** Eight different animals still earn a song. The friends met so far take turns in front of the sun while Pip and Lily dance: no meter, no fireworks, no flashing.
- **Keyboard lights.** A steady dim cream, a coral glow on the key pressed, the friend's key softly lit, dim amber from dusk, off at goodnight.
- **Settings.** `[experience] mode` and the `[stage]` table: `light`, `wind_down_minutes`, `rest_minutes`, `hold_seconds`, `word`, `goodnight_combo`, `goodnight_hold`.
- **Art and narration.** `assets/stage` holds the cast at about twice the painted size, the day and night page, the grassy bank, daisies and a duckling; `assets/voice/night` holds the goodnight lines. AI-generated, credited per file.
- **Tools.** `tools/art/filmstrip.py` films presses through the app's own pipeline (`--mode classic|stage`); `tools/art/stage_pack.py` (with `stage_eyes.py`) and `tools/art/stage_page.py` write the stage kit.

### Fixed (2026-12-25, the stage, after three rounds of review)
Checked on the desktop only.

- **The party.** The narrator's line comes first and the track waits for it, 8 s at most; a line that cannot start within 4 s is not said, and nothing cuts it. While it sounds, a letter brings its friend silently and a digit only gets its daisy and tap. No party starts from dusk on or on a black screen: from dusk friends earn nothing and a party that falls due is dropped; on a black screen by day it is held until a key wakes the screen. The first friend of a new day counts. A new day by every route, a long screen sleep by day with no evening included, empties the count towards the next party and drops a held one. In the last frames before dusk, while a key can still put it off, a party that falls due waits and friends still count. A party that ends before its track began says no closing line, its opening line is faded out if it is sounding, and an opening line still to come is not said.
- **Voices.** The narrator and the friend's own sound each have two mixer channels and cross-fade over 80 ms. A clip starts when it is asked for, so a long frame no longer loses a counted number or delays the party's closing line. Names and friends' sounds no longer get quieter over a session: a clip that ended or was replaced inside a fade left its mixer channel turned down, so each clip now sets its channel back to full volume.
- **Broken sound files.** A sound file the card has corrupted is silence, logged once: the stage starts and plays the rest. A cue version file that is not text makes the cues build anew (classic too). If the mixer gives no channels for the voices, the stage runs without speech. A fade that fails stops its channel, so two names never sound at once.
- **Late frames.** A party's song never starts before the stage has heard of the party, and during its opening a frame longer than 0.5 s counts as 0.5 s, so a stall cannot put the song before the line. A friend up when dusk begins stays exactly 5 s more. The night page keeps its own 20 s whatever `display.sleep_timeout` says. With `music.party_show` off, nobody new comes on for a party called off in its opening.
- **Presses.** At most two figures are on the page at once. A key held back after a slap acts before the next key, the first duckling shows its head over the lip on its first frame, and a key on the frame that ends the goodnight fade shows the night page.
- **Goodnight and lights.** The parent gesture counts only while its keys are seen held. Keys hit fast at goodnight stay no brighter than the fade allows.
- **Settings.** The party is the stage's only music and the packaged narrator always speaks. A bad `[stage]` value is an error in stage mode and a warning otherwise. `stage.goodnight_combo` names are stripped, must not be empty and need two different keys.
- **The word on the bank.** The bank's face is deepened below its lit lip, so the cream word reaches a contrast of at least 4.7 (from 3.7). Open daisies sit below the descenders.
- **Pictures.** The pig and the cow stand behind the lip without a floating straight edge, also at the top of a peekaboo pop (the cow is a little taller, so her face stays where it was). The white sliver between the lion's front legs is see-through. The alligator's far eye is a single closed lid in its blink. The bear and the lion shut both eyes, and the blink patches follow the eyes, without rectangle edges. Friends, words and companions dim in five levels through the middle of dusk and come back the same way at dawn.
- **Tests.** Acceptance, soak and degrade tests through the real loop, pins for single constants, motions and sound cues, tests for the narrator's volume on the real mixer, and tests for the look (`tests/stage/`, `tests/tools/test_stage_eyes.py`). `LILYPAD_SOAK_MINUTES` (default 8) lengthens the soak's sessions and `LILYPAD_SOAK_SEEDS` (default `0-3`, a range) picks them.

### Changed (2026-12-24, the Today's play card, redrawn; exploratory branch `explore/todays-play-redesign`)
Not yet on the Pi. Checked on the desktop only; the on-device items are in `VERIFY.md`.

- **A page, not a panel.** The parent's exit card is rebuilt from first principles (`effects/playcard.py`). It leads with the time played, set large, which reads on into one sentence ("32 min of play in five sittings, with two parties earned"). The framed panel, the A-Z grid of stickers and the row of four figures are gone.
- **The play ribbon.** One chart shows every key press along played time: a gap wherever play stopped, a pink tent over each party, and a gold bracket under the longest stretch with its length written in it. A bracket too short for the words keeps the figure and a key on the heading line names it; one too short for the figure leaves both to the key, and no time label is written over it. Each sitting owns its own columns and its own ground line, so a bar, a tent, a time label and the gold always sit on the same side of a gap. A bar is a whole number of key presses from its own sitting, so equal counts draw equal bars, and a tent covers every column its party touched. "Start" and "End" name the two ends of the axis. With more stops than can be drawn as clear gaps (about forty at 1080p) the ribbon closes them up and its heading says so. Marks are labelled where they sit; there is no legend.
- **Met most often.** Up to four animals ranked by how often they came, with the favourite standing on a ground line beside the list. Gold marks the favourite only, also in a tie; its count carries the unit ("175 times") for the column.
- **Alphabet shelves.** Two shelves of thirteen: each letter with its animal, in colour once found and in shadow until then; the favourite's letter is underlined.
- **States with nothing to chart.** "No play yet" shows the title, one sentence and the cast in shadow. Presses that add up to no played time get the count and one mark on a short still line, worded for the case: one press ("and then all was still"), several in one moment ("all at once"), or presses more than a minute apart ("in moments a minute or more apart").
- **One emphasis rule.** Gold is the one to look at, moonlit blue is context, pink is only ever a party.
- **A staged entrance.** The page comes up from black, then its parts arrive in reading order over 1.2 s (the ribbon wipes in left to right), and the finished page holds. A card shorter than about 2.6 s skips the staging and fits its fades to the time it has.

### Added (2026-12-24)
- **Parent-facing typefaces.** Fraunces (headings and figures) and Atkinson Hyperlegible Next (labels and sentences), both SIL OFL 1.1, in `assets/fonts` with a `typeface.py` loader. They are used for text a parent reads; the child's letters keep their own art. A missing kit falls back to the default font.
- **Play timeline.** `PlayStats` records a bounded timeline (presses over played time, kept sitting by sitting, breaks, party spans, the longest stretch), the press count and per-letter counts, still in memory only.
- **`tools/art/card_preview.py`.** Renders the card from six seeded demo sessions to PNG, writes a contact sheet of the entrance (`--film`), and plays the real exit card in a window (`--show`).
- **Layout gate.** Tests place every mark of the card (text, bars, figures) and fail on a collision, a mark outside the safe area or over the painted moon, or a layered card that differs from the same card drawn flat.

### Fixed (2026-12-24)
- **Exit card timing.** A slow input poll or a slow draw could show one more frame after the deadline; the clock is now read again after each. A stalled or backwards clock costs at most the budget plus one second. A deadline that is not a time shows nothing.
- **Quit during setup.** The card now checks for a quit before every animal picture and every section, and while its layers are prepared for the display. A poll that fails stops the card instead of being skipped over.
- **The same card on Linux.** Fonts measure a few pixels differently on Linux, where the Pi runs, than on the Windows dev box. Time labels are now centred by their ink, the favourite's count drops its unit on a card too small to hold it, and the layout tests no longer assume one platform's widths; they pass on both.
- **The exit combo is not play.** The escape-combo keys held as the app exits are no longer counted (`stats.ComboFilter`), also when a child is pressing other keys at the time. Leaving an untouched keyboard now shows "No play yet"; before, the three keys, their chord and their holds showed as key presses and could add a sitting. A child's press of Shift or Backspace still counts once the key is let go, at the time it was pressed. While such a press is undecided everything after it waits in line (other keys, animals, parties), so the card's record is always in the order things happened and a Shift leaned on during play does not split the sitting.
- **A key press is one key.** Chords, holds and mashes keep a sitting going but no longer add to the count of key presses.
- **Many sittings.** The number of sittings is counted directly, so a day with more than 257 of them is no longer under-reported.
- **Memory during the card.** The staged card lets go of each layer once it has arrived and holds one page while it waits.

### Added (2026-11-26, boot robustness and remote tools)
- **EDID pin.** `install.sh` saves the attached monitor's EDID and adds `drm.edid_firmware=`, so a Pi that boots before the monitor wakes still uses the monitor's real mode and has HDMI audio. Verified with a cold boot, monitor unplugged.
- **Frame dump.** `kill -USR1 <pid>` saves the frame just shown to `/run/lilypad/frame.png` (tmpfs) for a remote look.
- **`tools/pi/pi_run.ps1`.** Runs scripts on the Pi with Unix line endings, guarantees the app restarts with `-Restart`, and fetches files with `-Fetch`.
- **CI.** GitHub Actions runs pytest and the smoke test on Python 3.11 and 3.13, plus `shellcheck` on `install.sh`.

### Changed (2026-11-26)
- `install.sh` uses `apt-get install --no-upgrade`, so deploys never move system packages.

### Deployed (2026-11-26)
- The Pi 5 card now runs `2e612a8`, up from `4b43ca6`. The deploy ran unlock, pull, `install.sh`, the repo's `config.toml` (values unchanged; the old file is kept as `/etc/lilypad/config.toml.4b43ca6`), the kiosk smoke (exit 0, peak RSS 408 MB) and relock. All 1539 venv files match their RECORD hashes after a cache drop, and ext4 is clean. The bench misses the 16.7 ms p95 target on the device: party 17.1 ms, heavy 20.5 ms, parade 24.9 ms (see VERIFY §7c). Dave checked it hands-on the same day: everything works. One problem surfaced. If the Pi boots before the monitor answers, it has no EDID, and the forced `video=` falls back to a CVT 1080p timing (172.8 MHz) that the ASUS rejects as "out of range". Audio also fails then. Restarting the app once EDID reads fixes both.

### Added (visual upgrade waves: the painted pond, 2026-11-25)
One line per user-visible change. `config.toml` ships the painted experience;
`config.legacy.toml` (`--config config.legacy.toml`) is the pixel-identical
classic profile. Every painted feature falls back to the drawn one when its
art is missing, and every new file under `src/lilypad/assets/` has a CREDITS row.

- **Painted cast.** `effects.animal_art = "painted"` (default; `traced` and `drawn` remain) draws the side-on animals, the farm four and the dinosaurs from painted PNG/WebP frames in `assets/painted`; a missing animal falls back to its traced outline, then its drawn sprite. Startup logs the painted/traced/drawn counts and prebuilds every pose at display size.
- **Walk cycles.** Each gait picks its frame from the effect clock: walkers step on every bob trough, hoppers show the step mid-hop, flyers flap, swimmers swish, the jellyfish pulses.
- **Painted pond worlds.** Four moods (starry, twilight, aurora, mist) cross-fade every `scene.mood_minutes`; shore and water drift separately; walkers and hoppers get rippling reflections; foreground water passes over swimmers; dinosaurs shake the shore; 24 fireflies gather where a key was pressed. `scene.world = "drawn"` restores the original pond.
- **Painted Pip.** `effects.pip_art = "painted"` gives Pip a painted pad and pose set (idle, blink, cheer) and pupils that follow the action; the count-along shapes are painted minis.
- **Lily.** A cartoon of the family's daughter lives in the pond as a quiet companion: six spots, a move every `scene.lily_move_seconds` (75) with a sparkle and a fade, waves at arriving animals, cheers on the beat in a party, sleeps with the screen (`scene.lily`).
- **Painted effects.** `effects.fx_style = "painted"` swaps the glow dots for painted stars, petal and leaf confetti, bubbles, balloons, firework glints and bokeh flashes, on the same particle budget.
- **Painted letters.** A-Z are patterned animal stickers (`assets/letters`) with cream googly eyes (`assets/eyes`, `effects/eyes.py`) whose pupils bounce on arrival, wander and blink. Digits and symbols keep the outlined font.
- **Letters stay clear of characters.** Giant letters and count-along digits are placed through `ctx.occupied()` in the sky and margins, away from crossing animals, Pip, Lily, other glyphs, album stickers and storybook animals; a crowded scene shrinks a glyph by up to 15%.
- **Storybook cards.** Three presses of the same letter within 1.2 s dissolve the pond into that letter's full-screen card for 4 s (`effects.storybook`: `encore`, `attract`, `both`, `off`); attract mode cycles the cards every 8 s. All 26 cards are painted.
- **Sticker album.** The first sighting of each animal flies its painted portrait into a strip along the top edge; attract mode shows the whole collection (`effects.album`).
- **Today's play card.** The parent escape combo can show a timed summary: time played, an A-Z grid lit where letters were found, favourite animal, parties earned and the longest streak. In memory only, never written to disk, and it can never delay or block the exit.
- **Living pond.** Pip greets passing animals, ducks, jumps, waves and rides a moving back for up to eight seconds; any arrow press hands control straight back (`effects.ecosystem`). Encounters share a six-second cooldown and pause when the frame budget degrades.
- **Party show.** A reward party plays a parent folder track, one of four bundled anthems or a generated tune (`music.reward_source`, `music.bundled_tracks`); Pip lands on the beat, and the keyboard, Lily and fireflies follow it (120 BPM clock when a track has no beat map). Drop markers fire fireworks and every eighth bar can bring a trio of animals across (`music.party_show`).
- **Bundled music.** Four original Lyria-generated anthems with beat maps in `assets/music`, shifted to C major so they sit in the keyboard's pentatonic key.
- **Grand Parade.** Completing the alphabet sends all 26 animals across the pond with Pip riding the brachiosaurus, the farm animals cheering, and a heart firework and fanfare to close (`effects.parade`).
- **Narrator.** `audio.voice = "narrator"` (default) speaks 127 recorded lines (letters, animal phrases, counting, praise, five for Lily) on a reserved mixer channel: letter names always pre-empt, "X is for Animal!" follows only after a quiet moment, so a mash speaks only names. Missing clips fall back to espeak (`audio.voice = "espeak"` is the old behaviour).
- **Keyboard mirror.** The RGB keyboard follows up to five crossing animals (coat patterns, owl blinks, waves, dinosaur stomps), flashes at firework bursts, and choreographs beat chases, downbeat rainbow wipes, drop flashes and a parade ribbon.
- **Clean sprites.** `effects.clean_sprites` keeps particle trails in their own buffer so animals, Pip and letters stay crisp over them; `effects.max_sprite_width` caps wide animals (0.60 of the screen).
- **Config and tooling.** 22 painted-pond settings with validation and `config.legacy.toml`; pond and classic layout presets; `python -m lilypad.bench` (heavy, party and idle scenes, `--display` for real presentation); `python -m lilypad.effects.assets --probe` (WebP decoder check); optional `art` dependencies.
- **Art toolkit.** `tools/art/` generates, cuts, splices, packs, QA-reviews and captures art, renders narration takes and builds beat maps, all through a shared spend ledger; synthetic tests cover the paid interfaces.
- **Asset budget test.** `tests/test_asset_budget.py` caps every file at 1.5 MB (2.5 MB for music `.ogg`) and the bundle at 40 MB, and requires a CREDITS row per file and a real file behind every manifest reference.

### Changed (visual upgrade waves, 2026-11-25)
- **Parties are earned by meeting animals.** `music.reward_rule = "animals"` (default) fires a party on the 8th different animal (`music.reward_animals`) since the last one, at most once every `music.reward_min_gap` (120 s) counted from the previous party's end; repeats, digits and non-animal keys never count, and the top-right meter shows animals met out of eight. `"play"` keeps the old seconds-or-presses meter and is what `config.legacy.toml` sets. Mechanics in the party-timing entry below.
- **More party fireworks.** Sky bursts through the fanfare and the track, and a bigger heart, star or smiley burst on every downbeat.
- **Painted celebrations.** The painted pond celebrates with fireworks and confetti and no longer draws the solid party border.
- **Time spent watching a party counts as play** for the day card and the longest streak.
- **Crossings follow the scene.** Walkers, fliers and swimmers use the selected scene's ground, flight and swim bands; the legacy profile keeps the classic bands and uncapped sizes.
- **V is a feathered raptor.** The velociraptor now carries a crowned orange kitten rider in sunglasses (sprite frames and storybook card V).
- **Bigger painted googly eyes** on the letters.

### Fixed (visual upgrade waves, 2026-11-25)
- The narrator said "Ay" and "Ee" for A and E; both letter clips (and the A phrase) were re-recorded so they say the letter names.
- The first party of a run waited out the whole gap after launch, and a held-back meter fired only on the next keypress; the 8th animal now fires it at once and the expiring gap fires it with no further input (party-timing entry below).
- Painted pond moods fade the outgoing moon into a shared dark sky, and Mist's shoreline meets the walkers' ground and reflections (plate 43 px lower at 1080p).
- Painted portraits stay grounded through the farm animals' peekaboo jumps.
- Album stickers whose start point is off-screen are clamped onto the screen.

### fix: the party fires on the 8th animal, comes back sooner, and has more fireworks (2026-11-25)
Owner feedback after a live test: the party took a long time to trigger, the
wait between parties should be two minutes, and there should be more fireworks.

- **Root cause of the delay.** `AudioEngine._gap_origin` was started at the
  first event the engine saw (about app start), so the *first* party of a run
  waited out the whole `reward_min_gap` (180 s) after launch even with all eight
  animals met. And a meter filled inside the gap only fired on the next
  keypress or animal, because only `notify_activity` / `note_animal` checked it.
  Now the gap exists only after a party, measured from that party's **end**
  (`_gap_origin` stays `None` until one has ended), so the 8th distinct animal
  fires it on that same `note_animal` call (the main loop starts the show the
  same frame). `tick()` also checks the meter each frame, so one held back by
  the gap fires the moment the gap expires with no further input.
- `music.reward_min_gap` default 180 -> 120 (`config.py`, `config.toml`, the
  `AudioEngine` constructor). `config.legacy.toml` is untouched (still `play`
  rule, 180).
- **More party fireworks** (`music.party_show`, so legacy is unchanged): a sky
  burst every 0.8 s through the track and every 0.4 s through the 3 s fanfare,
  plus a bigger heart/star/smiley burst on every bar's downbeat. Previously the
  party showed only the opening salvo and the occasional drop star. Bursts spawn
  in the sky band (6-46% of screen height), rotate across left/middle/right
  lanes, steer clear of `ctx.occupied()` (Pip, Lily, animals, storybook card),
  and are skipped while `max_particles` is spent. Bench `party` p95 6.5 -> 7.1 ms.

### fix: a monitor that drops hot-plug detect no longer leaves the Pi blind (2026-09-13)
After two idle weeks the Pi 5 booted with both HDMI connectors
`disconnected`, dmesg saying `Cannot find any crtc or sizes`, and the app
waiting on "kmsdrm not available" forever. The card imaged and checked
flawless; the monitor (ASUS VE276) had simply stopped asserting hot-plug
detect after deep sleep while still answering over DDC. Forcing the
connector on via debugfs brought the display up within a second.

Two layers now cover it. At runtime, every failed display attempt forces
each `disconnected` HDMI connector on and keeps it only if an EDID appears,
reverting an empty port to real hot-plug detection — so a fresh card with
no `video=` pin at all still recovers. On a configured card, the `D` suffix
in `video=<connector>:1920x1080@60D` is what makes the pin force the port
rather than merely pick a mode; the live card lacked it, and `install.sh`
now adds it to an existing pin. Docs no longer hardcode `HDMI-A-1`.

### Changed (device notes from the same incident — Pi 5, live card, 2026-09-13)
What was done to the physical appliance, as distinct from the repo. The card
is the `lilypad` Pi 5 card locked with `overlayroot`; none of this is in git.

- **Symptom.** After two idle weeks the app "stopped starting": black screen,
  keyboard lights off. The Pi was in fact booted and on the network, the
  service was running, and the log said `no display yet (kmsdrm not
  available)` every 30 s. Both `/sys/class/drm/card1-HDMI-*/status` read
  `disconnected` with a 0-byte EDID and dmesg said `Cannot find any crtc or
  sizes`. `throttled=0x50000`, kernel 6.18.34, bootloader Aug 2025.
- **Card exonerated first, on the PC.** Imaged the whole card with elevated
  Python (`wsl --mount` refuses the USB reader), then in WSL Debian:
  `fsck.vfat -n` and `e2fsck -n -f` both clean, zero read errors over
  15.6 GB, offline debsums clean bar the two known false positives
  (`g_ether.conf`, `EXTERNALLY-MANAGED`), `kernel_2712.img`/`initramfs_2712`
  byte-identical to their `/boot` copies, installed venv identical to
  `main` at 4b43ca6, `cmdline.txt` unchanged since the Aug 30 relock. The
  journal is volatile under the overlay, so the failed boots left no log.
- **Root cause, found live.** `echo on > /sys/class/drm/card1-HDMI-A-2/status`
  made the connector `connected` with a 256-byte EDID (ASUS VE276, ELD
  populated) and the app took the screen within a second. The monitor had
  stopped asserting hot-plug detect after deep sleep while still answering
  over DDC. The cmdline pin `video=HDMI-A-2:1920x1080@60` had no force
  suffix, so it only chose a mode and the port stayed gated on hot-plug.
- **Fix applied to the card.** `/boot/firmware/cmdline.txt` now ends the pin
  with `D`: `video=HDMI-A-2:1920x1080@60D`. Done over SSH with
  `mount -o remount,rw /boot/firmware`, `sed`, remount `ro`; verified after a
  reboot: `HDMI-A-2` reads `connected` at boot with no help, the app logs
  `display=1920x1080` two seconds after the service starts, audio ELD shows
  the monitor. Root overlay and boot partition both still `ro`.
- **Debugfs `force` is the wrong knob on this kernel.** Writing `on` to
  `/sys/kernel/debug/dri/1/<conn>/force` sets the flag without re-probing,
  and it rejects both `detect` and `unspecified` with EIO, so a port forced
  there stays forced. The sysfs `status` node re-probes synchronously and
  takes `detect` as its revert; a forced-on *empty* port grows five default
  modes and SDL would drive it blind, hence the EDID gate in the runtime
  fix above. The empty port (`HDMI-A-1`) was returned to `unspecified`.
- **Bootloader EEPROM updated in place**, Aug 28 2025 → May 26 2026, on the
  locked card: remount `/boot/firmware` rw, `rpi-eeprom-update -a`, remount
  ro, reboot. Confirmed `BOOTLOADER: up to date`. The bootloader leaves
  `pieeprom.upd`, `pieeprom.sig` and `RECOVERY.000` behind; they were
  deleted so the partition does not read as a pending update. Unrelated to
  the display fault; done because the machine was open.
- **Power is fine.** The Pi negotiated 5 V / 5 A (`max_current` 5000 mA,
  `usb_max_current_enable=1`), i.e. the 27 W supply from the BOM. The
  `0x50000` flag is a two-second undervoltage blip during USB enumeration at
  every boot (`Undervoltage detected!` then `Voltage normalised` two seconds
  later), never during play, never during a party. Historical bits only.
  Act on it only if `get_throttled` ever shows the low nibble set; then a
  shorter USB-C cable first, a powered hub for the keyboard second.
- **Not deployed:** the runtime self-heal in this release. The `D` pin makes
  the code path unreachable on this card, and unlocking it costs two reboots
  on a card with a corruption history. It ships with the next real update.
  The Pi runs `main` at 4b43ca6 plus the cmdline edit above.

### feat: a party meter in the top-right, and parties come twice as fast (2026-08-30)
`music.reward_presses` 100 → 50, so a party is earned in about half the
playing. The 60-second engaged-play threshold is unchanged; whichever lands
first still wins.

A small bar in the top corner now fills as the meter does, warming from teal
to gold, so a child can see the party coming instead of being surprised by
it. It shows whichever threshold is further along, and hides itself when
there is nothing to say — reward mode off, no audio device, or a party
already running (the fireworks are their own feedback). It never paints over
a sleeping screen. Progress comes from `AudioEngine.reward_progress`; the
audio engine already owned the meter, so the bar is a read of existing state
rather than a second copy of it.

### tune: the reward track is the loudest thing in the room (2026-08-30)
During a party the music now plays at `music.party_volume` (0.95) instead of
the `tune_volume` background-bed level, and key cues duck to
`music.party_duck` (0.25, was a hardcoded 0.45). `tune_volume` is chosen to
sit *under* play; a party is the opposite of that, so it needed its own
level. Both are config knobs — the balance is a matter of taste and of the
room, and tuning it should not need a code change. Requested after the first
on-device party on the Pi 5.

### feat: music is earned — a reward track, fireworks, and a frog dance party (2026-08-29)
New `music.tunes = "reward"` mode, now the default. The playground starts
quiet (key notes and letter voices only). A meter fills as the child plays,
and when it fills — `music.reward_seconds` (60) of *engaged* play or
`music.reward_presses` (100) keypresses, whichever lands first — the screen
throws full fireworks over silence for three seconds, then plays a whole
track from `music.background_folder` while Pip throws a dance party on his
lily pad. The track ending ends the party; the next one has to be earned
again.

"Engaged" is the point of `music.reward_window` (10 s): a gap longer than
that stops counting, so a key touched once a minute never earns a track,
while a toddler who wanders off and comes back picks up their banked
progress rather than starting from zero. Presses during a party don't bank
the next one.

Details that matter to the feel:
- Key notes and character cues duck to 45% under the reward track, so the
  music is the event and the keys still answer.
- The attract animation and the 5-minute screen sleep are both suppressed
  during a party — nobody presses a key while watching the frog dance, and a
  three-minute track is far longer than either timeout.
- Milestone celebrations are suppressed during a party; the party already is
  the celebration.
- A 10-minute hard cap ends a party whose track never reports finishing (a
  wedged mixer would otherwise latch the party, and the sleep suppression
  riding on it, on forever).
- `mute = true` or no audio device means no reward cycle at all, logged once
  at startup.
- With `background_folder` empty or missing it falls back to the generated
  tunes, played once rather than looped, so the party can still end. The
  `idle`/`always`/`active` modes keep looping them forever, unchanged.

`music.tunes = "active"` (the previous default) is unchanged and still
available for constant background music.

### feat: at most six giant letters on screen at once (2026-08-29)
A two-handed run along the keyboard used to stack a dozen screen-sized
glyphs into an unreadable pile — the opposite of "this key made THAT
happen". `MAX_GLYPHS = 6` concurrent giant letters / count-alongs; over the
cap the *oldest* glyph is retired into its fade rather than the newest one
dropped, so the key you just pressed is always the one you can see. The
existing `MAX_ANIMALS` cap, particle budget and degradation ladder are
unchanged.

### fix: Pip settles from a landing bounce instead of shaking for seconds (2026-08-22)
A hard hop's bounce decayed slowly (0.7 restitution): up to 8 re-triggering
landings over ~2.5s for a single shove, each one re-flashing his squash and
spawning another splash ring — so after a toddler stopped pushing him around
he kept visibly juddering, with rings piling on top of each other well after
he'd actually landed. Restitution dropped to 0.45; the same hop now settles
in ~4 bounces inside a second. Found during on-device Pi 3 testing.

### tune: background music louder, keypress cues softer (2026-08-22)
`audio.volume` 0.8 → 0.65 (keypress/character cues), `music.tune_volume`
0.45 → 0.6 (background tunes and the active playlist). Requested after
on-device Pi 3 testing.

### feat: background music that plays while active, fading out when the toddler wanders off (2026-08-22)
New `music.tunes = "active"` mode (now the default): plays a shuffled personal
music library while keys are being pressed and fades it out after
`music.fade_after` seconds (default 30 s) of no activity, resuming the same
track — not the top — the next time a key is touched. This is the mirror
image of the existing `"idle"` attract-mode soundtrack, which is unchanged
and still available.

The library lives in `music.background_folder` (default `music/`, resolved
against the repo root in dev and `/opt/lilypad` in kiosk mode) and is scanned
for `.mp3`/`.ogg`/`.oga`/`.flac`/`.wav` files. It's git-ignored on purpose —
this project's no-copyrighted-assets rule covers what ships in the repo, not
what a parent drops onto their own SD card — so an empty or missing folder
falls back to looping the existing generated tunes, keeping a stock checkout
fully functional with zero copyrighted content. `install.sh` now copies a
`music/` folder next to it onto `/opt/lilypad/music` if one exists.

### Verified on real hardware — first full on-device bring-up (2026-08-12)
Installed and run end-to-end on the actual Pi 5 (1 GB, Rev 1.1) with the
BlackWidow attached. Everything below is measured, not inferred. Four faults
cost most of the session; each is written up with the one command that
identifies it, so the next occurrence takes minutes instead of hours.

**What passed.** `install.sh` clean in all 6 phases on Raspberry Pi OS Lite 64-bit
Trixie (Debian 13, kernel 6.18.34, Python 3.13.5, pygame-ce 2.5.8 / SDL 2.32.10).
`--kiosk --smoke 15` exits 0. `razer_hid` claims the keyboard directly — the
OpenRazer fallback was never needed. Exclusive `EVIOCGRAB` takes all four Razer
event nodes. 156 traced-outline sprites prebuilt at boot; `animal art` reports
`traced outlines`, not the `drawn` fallback. Power is clean under load:
`throttled=0x0`, zero under-voltage events on the official 27 W PSU. The §8 kill
test (`kill -9` the MainPID) recovers in ~3 s with `NRestarts` 0→1, re-grabbing
both keyboard nodes and re-claiming the RGB device. Cold boot to playground is
**7.1 s** (1.5 s kernel + 5.6 s userspace). Resident set ~217 MB of 990 MB.

**SDL picks the right DRM card unaided.** The Pi 5 exposes `card0` = `v3d`
(render-only, no CRTCs) and `card1` = `vc4-drm` (all connectors). SDL 2.32.10
enumerates past v3d correctly, so `SDL_KMSDRM_DEVICE_INDEX=1` — offered in
README troubleshooting and VERIFY.md §1 — was **not** required. Leave it unset
unless the log actually says `kmsdrm not available`.

**Fault 1 — Pi 5 bootloader offers net install ("Configure this Raspberry Pi").**
Means the bootloader found no bootable OS. Not an OS-level problem; the app is
irrelevant here. Cause was a corrupt FAT32 `bootfs` partition — Windows reported
`HealthStatus=Warning` and refused to mount it. *Diagnose:* put the card in a PC
and look at the boot partition; 0-byte or unmountable is conclusive. *Fix:*
reflash. *With no PC to hand:* the bootloader's own network install (hold SHIFT
at that screen) reflashes the card using only the Pi, a USB keyboard and **wired
Ethernet** — the bootloader cannot use Wi-Fi. Cheap oversized microSDs are a
counterfeit risk; `BOM.md` specifies 32 GB A2/U3 for a reason.

**Fault 2 — no audio, and resolution stuck at 1024x768.** Both symptoms, one
cause: the HDMI link read **0 bytes of EDID**. Without a CEA extension block the
sink advertises no audio capability, `vc4-hdmi` refuses to open a PCM, and ALSA
returns **error 524 (ENOTSUPP)**; `dmesg` repeats `HDMI: Unknown ELD version 0`.
The connector still reports `connected` because hot-plug detect is a separate
pin from the DDC lines, so video works at the generic fallback modes and nothing
looks obviously broken. *Diagnose in one command:*
`wc -c < /sys/class/drm/card1-HDMI-A-1/edid` — zero means EDID, not ALSA.
*On this board the near HDMI port (HDMI-A-1, closest to USB-C) has dead DDC
lines*; the same cable in the far port returned a full 256 bytes and identified
the display. This contradicts `README.md`'s advice to use HDMI0, which remains
correct in general — try the other port before suspecting the cable or the TV.
Consequences once on the far port: it is ALSA **card 1**, not the default card 0,
so `/etc/asound.conf` needs `defaults.pcm.card 1` / `defaults.ctl.card 1`, and
the mode must be pinned with `video=HDMI-A-2:1920x1080@60D` in `cmdline.txt`
(VERIFY.md §1's fix, retargeted). Restarting the service alone will **not** lift
the app off 1024x768 — SDL inherits whatever mode the CRTC negotiated at boot, so
only a reboot re-negotiates. Confirmed the forced mode does not break audio.
Note `/proc/asound/card*/eld` keeps a **stale** ELD after unplugging, so a
populated `monitor_name` there is not proof the port is live.

**Fault 3 — Wi-Fi fails with `ssid-not-found` and an empty scan list.** Looks
exactly like a wrong password and is not one: NetworkManager logs
`has security, and secrets exist. No new secrets needed.` before failing, and
`nmcli device wifi list` returns nothing at all — not even neighbours' networks.
Cause is a regulatory-domain split: `iw reg get` showed `global country US` but
**`phy#0 country 00: DFS-UNSET`**, and regdom `00` makes 5 GHz unusable. A Wi-Fi
6E router living on 5 GHz + 6 GHz then has no band the Pi 5 radio can reach (it
does 2.4/5 GHz only, never 6 GHz). *Fix is a reboot, not a command* — the
self-managed `brcmfmac` driver reads its country at load time, so
`iw phy phy0 set country US` on a running system achieves nothing. Imager already
writes `cfg80211.ieee80211_regdom=US` into `cmdline.txt`; a cold boot applies it
and the radio associates immediately. *Diagnose:* check `iw reg get` for a
global/phy0 mismatch before touching credentials.

**Fault 4 — `authorized_keys` silently ends up 0 bytes.** Pushing a public key
over a pipe from PowerShell created the file with correct 600/700 permissions and
no content, so key auth failed while every permission check looked right. Verify
with `ssh-keygen -lf ~/.ssh/authorized_keys` and compare the fingerprint rather
than trusting `ls`. Note `/home/pi` at `700` is fine for sshd's `StrictModes`.

### Changed (deployment notes from the same bring-up — 2026-08-12)
- **The read-only overlay on Trixie is `overlayroot`, not `boot=overlay`.**
  `raspi-config nonint do_overlayfs 0` installs the Debian `overlayroot` package,
  regenerates both initramfs images and prepends `overlayroot=tmpfs` to
  `cmdline.txt`; `/` then mounts as `overlay` with `lowerdir=/media/root-ro`.
  Detect it with `mount | grep -i overlay` — grepping for `boot=overlay` gives a
  **false negative**. `/boot/firmware` stays `rw`, so it remains reversible.
  README's update dance (`do_overlayfs 1` → reboot → change → re-enable → reboot)
  is unchanged and still required for config edits and app updates.
- **`NetworkManager-wait-online` is worth disabling on an appliance.** The Imager
  image enables it and cloud-init pulls in `network-online.target`, which can
  stall boot for up to a minute when the network is absent. `lilypad.service` has
  no network dependency of any kind and the app is fully offline — all cues are
  generated to disk at install time. Disabling the wait contributed to the 7.1 s
  boot, and the playground was verified running on Wi-Fi alone with the Ethernet
  cable unplugged.

### Changed (the whole side-on cast is traced, and Pip got a makeover — 2026-08-10)
- **All 26 side-on creatures now use traced outlines**, up from three. Every
  letter animal and every dinosaur is built from a public-domain silhouette
  instead of stacked ellipses. The four front-on farm animals (cow, duck, pig,
  sheep) are deliberately unchanged — they peek up from the bottom rather than
  crossing, so there is no side view to trace.
- **A horn and a tusk are drawn procedurally**, because the outline cannot
  supply them: there is no unicorn to photograph, and every public-domain
  narwhal is either tuskless or drawn from above. Without them the two are a
  white horse and a small whale, and the cast already has both.
- Each outline was chosen from up to eight candidates rather than taking the
  first hit — a top-down pterosaur reads as a paper kite, and the default
  monkey reads as a blob. Notes on the awkward picks are in
  `assets/silhouettes/CREDITS.md`.
- Startup pre-warm now builds 156 sprites (~1 s at 1080p on a dev box).

### Changed (Pip the frog — 2026-08-10)
- **Pip is cel-shaded and sits on his own lily pad.** Flat colour with
  hard-edged shadow and highlight bands and a single heavy keyline, which is
  what reads from across a room where a soft gradient turns to mush. Bigger
  eyes, a full-width smile, rosy cheeks, and a proper closed-lid blink.
- His sprite is now **cached by (radius, pose)** instead of being redrawn from
  a dozen primitives every frame. Squash stays continuous and is applied as a
  cheap scale at draw time.
- **His resting height moved up** (`Frog.floor_y`). He used to settle with his
  feet on the very bottom row of pixels, which left nowhere to draw what he was
  sitting on. The pad drifts along under him — it floats, so following him
  reads as natural, and it means he is *always* on his pad even after a toddler
  has shoved him into a corner.
- The engine's splash-ripple check now asks the frog where its floor is instead
  of assuming the bottom of the screen.

### Fixed
- **Zebra stripes merged into solid black.** Each stripe got its own random
  tilt, so they fanned out toward the bottom of the sprite, overlapped and
  swallowed the legs entirely. Stripes are now parallel under a single shear.
- **The frog's mouth never rendered.** `pygame.draw.arc` is unreliable on a
  wide, flat rect with a thick stroke and silently drew nothing; it is an
  explicit sampled curve now.
- **The unicorn's horn and the narwhal's tusk were cropped to stubs.** Sprites
  are cut tight to the traced outline — that is what puts an animal's feet on
  the ground line — so both accessories, which by definition stick out past the
  outline, lost roughly a third of their length including the tip. The sprite
  surface now reserves the room they need, derived from the same constants the
  drawing uses so the two cannot drift apart again. The tusk also got slightly
  thicker with a pair of spiral ridges, which is what makes it read as a tusk
  rather than a hairline at the size it actually appears.
- **Pip's lily pad hung a few pixels off the bottom of the screen.** His
  resting height was a guessed multiple of his radius; it is now measured from
  the pad sprite itself, including the bob, so the front notch stays on screen
  at any resolution.

### Added (traced animal outlines, a three-creature trial — 2026-08-10)
- **Giraffe, triceratops and whale are now drawn from a real anatomical
  outline** instead of being assembled from ellipses. The shape comes from a
  public-domain [PhyloPic](https://www.phylopic.org/) silhouette; everything
  else — body colour, belly shading, coat markings, the oversized cartoon eye,
  the dark keyline, and every bit of movement — is still generated by
  `effects/animal_stencil.py`. The outline is used as a *stencil*, not a
  picture: filling it with `BLEND_RGB_MAX` swaps the colour and leaves the
  anti-aliased edge intact at any size.
- `effects.silhouettes` (default `true`) turns the trial off, putting those
  three back to the drawn version. That is the point of it — it is how you
  compare them.
- All three sprites are **prebuilt at startup** (~150 ms), so the first press
  of G, W or a triceratops key never drops frames.
- The three outlines ship in `src/lilypad/assets/silhouettes/` with a
  `CREDITS.md` naming the artist and licence of each. Every one is CC0.

### Fixed
- **`pytest` inside a git worktree was testing the wrong checkout.**
  `pip install -e` records one absolute path, so `import lilypad` resolved to
  the main checkout and the suite silently validated code that was not being
  edited. `tests/conftest.py` now puts this checkout's `src/` first.
- Package data was not declared, so a non-editable install would have shipped
  without the silhouettes and quietly fallen back to the drawn animals.

### Added (the whole alphabet is a zoo — 2026-08-10)
- **An animal for every letter, A–Z.** Twenty-six creatures where there were
  four: alligator, bear, cow, duck, elephant, fox, giraffe, horse, iguana,
  jellyfish, koala, lion, monkey, narwhal, owl, pig, quail, rabbit, sheep,
  T. rex, unicorn, velociraptor, whale, x-ray fish, yak, zebra. The four
  originals (cow, duck, pig, sheep) keep their hand-drawn front-on art
  untouched.
- **Dinosaurs.** Six of them: T. rex (T) and velociraptor (V) have their own
  letters; stegosaurus, triceratops, brachiosaurus and pterodactyl arrive on
  **F7–F12**, which previously all did the same balloon effect as F1–F6.
  Stegosaurus and triceratops also joined the countable objects, so counting
  to five can now mean five little stegosauruses.
- **Animals move.** The new cast is drawn side-on and *crosses the screen*
  rather than popping up and fading: quadrupeds walk with a two-beat bob,
  rabbit/monkey/T. rex/velociraptor hop in parabolic arcs, owl/quail/
  pterodactyl/jellyfish fly, whale/narwhal/x-ray fish swim. Direction is
  random and sprites are mirrored to face the way they are going. Landings
  squash and kick up dust. The front-on originals now take two little jumps
  during their peekaboo, with the same squash and dust.
- **Eleven new animal calls** (`roar`, `growl`, `screech`, `trumpet`, `neigh`,
  `hoot`, `chirp`, `squeak`, `whalesong`, `bloop`, `stomp`), all procedurally
  generated like the rest. Deliberately un-scary: the "big" calls are low,
  short and soft-attacked, because a convincing T. rex roar is one a
  two-year-old cries at. `CUE_VERSION` → 4, so devices regenerate on start.
- **Screen sleep.** After `display.sleep_timeout` (default **300 s**) with no
  keypresses the screen goes fully black, the keyboard LEDs go out, background
  music stops and the render loop drops to 10 fps. Any key — including one
  that produces no effect, like a lone Shift — brings it straight back.
  `sleep_timeout = 0` disables it.

### Changed
- `effects/animals.py` split three ways: `animal_specs.py` (the cast list, one
  data row per creature), `animal_art.py` (drawing and sprite caches), and
  `animals.py` (who appears for which key, what they sound like, how they
  move). Twenty-six bespoke drawing functions would have been a thousand lines
  nobody could keep consistent.
- The audio engine now reads `ANIMAL_VOICES` from the visual cast instead of
  keeping its own copy, so a creature can never end up with art and no sound.
- At most **5** animals are on screen at once (`MAX_ANIMALS`). With every
  letter carrying a creature, a two-handed run along the keyboard otherwise
  stacked a dozen full-height alpha blits per frame. The surplus animal is
  dropped; the letter and its burst still fire.

### Fixed
- Peekaboo animals stopped blinking when the jumps were added — the jump
  windows completely covered both blink windows, so the blink pose could never
  be reached. Blinks now sit between the jumps.
- Flying animals could sail off the top of the screen: the band a flyer starts
  in now leaves room for half a sprite *plus* the full wave amplitude.
- Sprites were being sliced by their own surface bounds — alligator and iguana
  tails, rabbit ears, the unicorn's horn, the triceratops' beak and the whale's
  spout all ran past the edge. Tails are clamped, head placement scales with
  head size, and the head's vertical clamp leaves headroom for whatever sits on
  top of it. `tests/test_animals.py` now asserts no sprite touches its own
  left, right or top edge.

### Not done, and why
- **Powering the HDMI output down during sleep.** Both routes are dead on a
  Pi 5, verified on the device: `vcgencmd display_power` returns `Command not
  registered`, and `/sys/class/drm/card1-HDMI-A-1/dpms` is read-only. Blanking
  the output would also risk the monitor dropping hot-plug detect — the exact
  deadlock that forced `video=HDMI-A-1:1920x1080@60D` into cmdline.txt. Sleep
  is therefore a black picture on a live output; use the monitor's own power
  saving if you want the backlight off too.

### Fixed (first on-device run — Raspberry Pi 5, 2026-08-10)
- **A monitor that was off at boot put the app in a permanent restart storm.**
  Both HDMI connectors read `disconnected`, the kernel logged `Cannot find any
  crtc or sizes`, SDL raised `kmsdrm not available`, and the app exited — so
  systemd restarted it every ~2.5 s, indefinitely. `--kiosk` now *waits* for a
  display (`_wait_for_display`) instead of exiting: the moment the monitor
  comes back the app starts, with no manual intervention. A monitor being
  switched off is an ordinary event in a child's room, not an error.
- **The unit could latch into `failed` and never recover.** `lilypad.service`
  never set `StartLimitIntervalSec`, so systemd's default 5-starts-per-10 s
  applied; the observed storm sat just under it by luck of timing. Any
  faster-failing crash would have tripped it and left a black screen that
  stayed black even after the cause cleared. Now `StartLimitIntervalSec=0`.
  `Restart=on-failure` is unchanged, so the parent escape hatch's clean exit
  still stays stopped.
- `VERIFY.md` kill test used `pkill -9 -f "python -m lilypad"`, which matches
  whole command lines — the shell running that very command matched its own
  pattern and killed the SSH session along with the app. Now targets MainPID.

### Added (musical audio — keys are notes, chords, and background tunes)
- `audio/music.py`: the theory core. Every key maps to a note of the **C major
  pentatonic** scale, derived from `lighting/keymap.py`'s LED matrix so the
  musical and lighting layouts cannot drift apart — lower physical rows are
  lower notes, left to right climbs the scale, everything folded into MIDI
  48–88 (C3–E6). That scale contains no minor 2nd, tritone or major 7th in any
  inversion, so **any** combination of keys pressed together is consonant by
  construction; `tests/test_music.py::test_no_two_keys_can_clash` asserts it
  directly. Also: diatonic triad tables and `chord_for_keys()`.
- `audio/tunes.py`: four original instrumental loops (`sunrise`, `counting`,
  `boats`, `party`) in an anthemic pop-piano style — four-chord loops, an
  eighth-note piano ostinato, soft stomp-clap backbeat and a singable melody.
  Rendered at build time into seamless ~20 s WAVs (the reverb tail is wrapped
  back over the loop start, so repeats have no click). All in C major, the same
  key as the keys, so playing over a tune lands in tune.
- Background music: `AudioEngine.set_idle()`, driven from the frame loop by
  `engine.attract is not None`. Tunes fade in with the attract animation and
  fade straight out on the next keypress, round-robining through the four.
  Played via `pygame.mixer.music` so cues never steal the music's channel.
- `[music]` config section: `key_notes` (default `true`), `tunes`
  (`idle` | `always` | `off`, default `idle`), `tune_volume` (default `0.45`,
  independent of `audio.volume`). An invalid `tunes` value raises at load.

### Changed (audio)
- `audio/synth.py` grew a real instrument model: a `Voice` dataclass with
  **per-harmonic exponential decay** (upper partials die faster — the ear's main
  cue for "struck/plucked" rather than "beep"), a gentle attack ramp, a detuned
  chorus layer, pitch-dependent brightness rolloff so the top of the keyboard
  sparkles instead of piercing, and a short lowpassed reverb tail. Voices:
  `BELL` (letters), `MARIMBA` (counting), `PAD` (chords), `PIANO`/`PLUCK`/`BASS`
  (tunes).
- Keypresses now sound their note: letters play the note **and** the spoken
  letter name (previously name-*or*-chime), with a per-family gain table
  keeping the note under the voice. Space/enter/arrows/specials/sparkles layer
  a note under their character cue. Numbers keep the counting ladder, now a
  marimba.
- Two-key chords play the diatonic triad their lower note roots (was a single
  static three-note stab); mash storms get a wide open add9 swell.
  `celebration` is recomposed as a I–V–vi–IV cadence.
- Synth plumbing rewritten for the ~100× more samples the tunes need: a `Mixer`
  class (slice + `zip` listcomp) replaces the O(n·layers) indexed loop, WAV
  writing goes through `array('h').tobytes()`, and oscillators use a fixed-point
  wavetable. A full cue build (56 files, 6 MB, including four tunes) takes ~6 s.
- `build_cues(dest, tunes=False)` skips the slow tune render for tests.
- Character cues (whoosh, boom, drum, boing, animal calls) stay caricatures
  rather than instruments, but were retuned to sit *under* the notes and the
  spoken letter name — see the gentler-audio entry below.

### Changed (gentler audio — cues were hard on the ears)
Carried over from the `worktree-softer-sounds` branch and re-pointed at the new
synth. The parts of that branch which retuned the old beep-style musical cues
(`_tone` defaults, chime, count_note, celebration) are superseded: those cues no
longer exist, and the `Voice` renderer shapes brightness by pitch instead.
- Character cues softened: slower attacks (no clicky onsets), tamer harmonic
  stacks (duck/pig buzz reduced), quieter noise layers (whoosh/boom/drum),
  lower sparkle/pop pitch ranges, per-cue gains trimmed. `_mix` headroom
  dropped from 0.9 to 0.72 — at full scale the animal calls buried both the
  letter name and the key note.
- New `_soften()` finishing pass — gentle one-pole ~3 kHz lowpass plus
  downward-only peak normalisation — applied to the character cues **only**.
  The musical cues are deliberately excluded: `Voice` already rolls off high
  partials by pitch and adds a reverb tail, and a lowpass on top of that just
  makes the bells sound underwater.
- `CUE_VERSION` stamp (`cues.version`, now at 3) written by `build_cues()`;
  the audio engine regenerates any sounds dir with a missing or stale stamp.
  Without this a device with WAVs already on disk would keep playing the old
  cues forever and no retune would ever reach it. A `tunes=False` build is
  deliberately left unstamped — that set really is incomplete.
- Cue regeneration failure (read-only dir — `/opt` under the Pi's overlayfs)
  now degrades to the existing cues with a warning instead of crashing.
- `_tone()` deleted: dead code once every caller moved to `render_note`.

### Added (visual WOW upgrade — implements all 10 VISUAL_REVIEW.md recommendations)
- Pond scene (`effects/scenery.py`): pre-rendered night/dusk/aurora gradient
  skies with baked moon, stars, and drifting lily pads; slow crossfade between
  variants every 5 minutes; twinkling star overlay.
- Additive glow rendering (`effects/glow.py`): cached radial-gradient sprites
  blitted with `BLEND_ADD` replace flat circles in `ParticleSystem.draw` —
  overlapping particles now sum toward white.
- Motion trails: the engine clears each frame with a translucent scene veil
  (plus a subtract/max-snap pass that defeats pygame's integer-blend ghosting)
  so lights streak and fade; `effects.trails` config toggle.
- Glossy interactive bubbles (`effects/bubbles.py`): letter B blows a flotilla
  of specular-highlight bubbles that Pip pops on contact (droplet spray);
  attract mode now uses the same glossy sprites.
- Farm-animal peekaboo cast (`effects/animals.py`): C/D/P/S slide a
  primitive-drawn cow/duck/pig/sheep up from the bottom edge — blink, wiggle,
  and a procedural moo/quack/oink/baa — then slide away.
- Fireworks upgrade: glitter trails on climbing rockets, white crackle
  micro-pops partway through each burst, and 50% shaped explosions that draw a
  heart, star, or smiley in the sky.
- Characterful letters: thick contrasting outline, 1-in-4 rainbow-gradient
  fill, gentle bob/sway wobble, and googly eyes during the hold phase.
- Count-along with real things: digits now count ducks/apples/frogs/flowers/
  stars (one kind per press), with a left-to-right mini-burst fanfare and an
  ascending pentatonic count note per press.
- Key-hold rainbow comets (`effects/comet.py`): any key held ~0.4 s becomes a
  wandering hue-cycling comet (max 4) that grows while held and bursts on
  release; `KeyMapper.poll_holds` drives hold_start/hold_end actions.
- Milestone mega-celebrations: every 50th press (configurable via
  `effects.milestone_every`) fires fireworks + confetti + balloons + a timed
  rainbow border pulse + frog joy-hops + a celebration fanfare; completing all
  26 letters adds a heart-shaped burst.
- Frog splash-down ripples (water rings at his feet on real impacts).
- Audio: new procedural cues (moo/quack/oink/baa, count_0..9 pentatonic
  ladder, celebration fanfare) and `AudioEngine.on_celebration()`.
- Tests: 171 (was 52) — new coverage for animals, bubbles, comet, glow,
  scenery, synth cues, hold detection, engine integration, and regression
  tests from both adversarial review rounds.

### Fixed (visual WOW upgrade)
- A resting frog re-triggered its floor bounce every frame (sub-pixel gravity
  re-entry), which kept him permanently squashed and would have rained
  ripples; bounces now require a real impact.

### Fixed (adversarial review round 3 — Fable deep semantic + product/edge
### reviewers, briefed to find what the previous six missed)
- Rate-triggered rainbow-chaos latched ON permanently when 3-4 keys were
  merely resting (a toy on the keyboard): both mash exits required fewer
  than 3 held keys, a floor designed for the 5-keys-held entry path the
  rate trigger never took. Mash now tracks WHY it engaged — the held-count
  hysteresis only applies when the held path justified it, so rate-mash
  exits on rate decay regardless of resting keys.
- Sustained fast play violated the "every key does something visible"
  invariant with no chaos involved: ordinary spawns self-saturated the
  particle budget and 28-39% of presses were silently dropped by the spawn
  gate (measured at 6 space presses/s, default config). A gated press now
  always spawns a small guaranteed-affordable burst instead of nothing.
- Idle attract mode ("nobody's here" bubbles) activated while a child was
  actively holding a key with a live comet — a held key emits exactly one
  action, so the idle clock ran; live comets now count as activity.
- Engine scene and chaos-wash surfaces are convert()ed to the display
  format when possible (avoids potential per-frame pixel-format conversion
  on the Pi's software blit path).
- SHIP-BLOCKER: the count-along fade restored the shared cached object
  sprite with `set_alpha(None)`, which in pygame disables per-pixel alpha
  entirely — after the very first number press faded, every later count
  rendered opaque black squares instead of objects for the rest of the
  session. Restore is now `set_alpha(255)`.
- Comet was resolution-blind (fixed 10-26 px head, fixed px/s speed): a
  marquee effect at 720p, a crawling speck on a 4K TV. Head, speed, trail
  and edge-clamp now scale with screen height.
- Anti-ghost pass strengthened (SUB 6→9/step) to clear the grey "ghost
  ladder" large peekaboo sprites left when rising through the trail veil.
- Known cosmetic (documented, not fixed): the aurora pond variant reads
  as a flat band rather than a curtain; balloons spawn just below the
  bottom edge so the F-key reaction takes ~0.3 s to become obvious at
  800x480.

### Fixed (adversarial review round 2 — three fresh independent reviewers:
### whole-branch, fix-regression hunt, and rendered-frame visual QA)
- Glow sprites pushed every core ~92% toward white, erasing the particle
  palette (71% of burst pixels measured colorless) and flattening the fade
  curve; the core now keeps ~half its saturation, so single particles read
  as their color and true white only appears where glows overlap.
- Googly eyes were placed glyph-blind and punched pupil-holes through
  letter strokes (white ball invisible on the white outline); they now
  perch on top of the glyph with a dark rim — every letter reads as a
  creature and legibility is untouched.
- The count-along digit lived a fixed 1.9 s and was gone before the 8th,
  9th and 10th objects even appeared; it now holds until the count (and
  fanfare) finish. Fanfare bursts are bigger and fire above each object.
- Alphabet completion during the celebration cooldown silently destroyed
  both the party and the 26-letter progress (97% of completions eaten at
  mash speeds); the big party now bypasses cooldown and budget, and
  progress is only consumed when it actually fires. A budget-blocked
  ordinary milestone no longer arms the cooldown either.
- Round-1's "honest" overlay budget weight starved mash mode of its own
  bursts (72% fewer at default config; zero below max_particles=250) —
  the engine-owned mash overlay no longer taxes the spawn gates
  (CelebrationPulse, which lives in the effects list, still does).
- Trails now pause while mash chaos is active: the veil re-blended the
  full-screen hue wash every frame into a solid saturated screen.
- Space bar's drawn Rings stacked into a full-screen bullseye moiré under
  trails; replaced with expanding rings made of fading glow particles.
- Pond variants each baked their own moon and starfield, so crossfades
  showed two moons; all variants now share one sky layout. Lily pads sat
  almost entirely below the bottom edge; raised into view.
- Comet: inward steering strengthened and the clamp inset by the head
  size (heads/bursts pinned half-clipped into edges); stuck-hold auto-
  release raised 30 s → 120 s so a toddler leaning on a key keeps their
  comet; wash surface re-created on size mismatch.
- Audio: count-cue fallback removed (it double-fired "pop" at 2x amplitude
  on pre-upgrade sound dirs — the voice line already falls back);
  ANIMAL_LETTERS now imported from effects.animals instead of duplicated.
- Rainbow letter gradient now spans the full glyph (violet end previously
  fell past the ink); mini duck's stick-bill replaced with a rounded one;
  registry docstring corrected; celebration pulse draws at the same depth
  as the mash overlay it subclasses; dead `rising_balloons` removed.

### Fixed (adversarial review round 1 — three independent reviewers)
- `ChaosOverlay.draw` allocated and filled a full-screen surface every frame
  (~12 MB/frame of churn, ~1.9 ms/overlay); the wash surface is now
  persistent. Worst-case frame time dropped ~32% (17.4 → 11.8 ms mean on the
  dev box), p95 ~37%.
- Milestone celebrations now respect the particle-budget gate and a 10 s
  cooldown — under a mash storm the mega-party recurred every ~1.7 s,
  stacked up to 3 full-screen overlays, and made 3.5% of presses visually
  dead by saturating the budget.
- The degradation ladder can now shed the trail veil (off below scale 0.4,
  back above 0.6): its cost is fixed per frame, so particle scaling alone
  measurably could not recover the budget. The anti-ghost SUB/MAX pass also
  runs every 4th frame instead of every frame (~2 ms → ~0.5 ms).
- Comet trail shedding is now dt-based (was per-tick: doubled at 120 fps,
  starved at 30), and a comet whose key-release never arrives (USB unplug
  mid-hold) auto-releases after 30 s instead of living forever.
- Rate-triggered mash mode no longer strobes on/off ~19x/s under fast
  tapping (it now stays on while the press rate holds, and exits via the
  per-frame poll once tapping slows — previously it could also wedge ON
  forever, since exit only ran on a release event).
- Chaos overlay now counts toward the particle budget (its wash measured
  ~880 particle-equivalents but reported 30, blinding the spawn gates).
- Count-along pop-in scale curve was discontinuous (26% single-frame size
  snap at the overshoot boundary); digit glyph now uses the clamped count;
  fade no longer rescales sprites to an identical size every frame.
- Giant letters: a white fill could draw a white outline (~1% of letters
  became a flat glyph); the fade phase copied a ~1 MB surface per frame
  (now set_alpha in place).
- New audio cues (animal sounds, count notes) now fall back to pre-upgrade
  cues on a sounds dir generated before this change.
- `poll_holds` iterates a snapshot of held keys (latent
  dictionary-changed-during-iteration hazard for future callers).

### Added
- `VISUAL_REVIEW.md`: visual-design review of the effects layer with 10 ranked
  recommendations (glossy bubbles, farm-animal cast, additive glow, motion
  trails, shaped fireworks, characterful letters, countable objects, pond
  scene, key-hold comets, milestone celebrations) plus build order and Pi
  performance guardrails.
- Repo bootstrap: `.gitignore`, `.gitattributes` (LF for Pi-executed files),
  `CLAUDE.md` project context, this changelog.
- `RESEARCH.md`: verified findings + citations for RGB control (direct-HID
  primary / OpenRazer fallback), EVIOCGRAB capture, KMSDRM rendering, boot
  hardening, USB power budget, prior art. Target OS bumped to Raspberry Pi
  OS Lite 64-bit **Trixie** (current stable; spec assumed Bookworm).
- `PLAN.md` (architecture, module map, decision log D1–D10) and `BOM.md`
  (Pi 5 + mandatory 27 W PSU; Pi 4 budget alternative; hub as contingency).
- Core app:
  - TOML config (`lilypad.config`) with defaults, clamping, validation.
  - Input: `KeyEvent`/backend interface; SDL dev backend; evdev Pi backend
    grabbing **all** keyboard nodes exclusively; synthetic smoke backend.
  - Mapper: total keycode→action mapping (letters, numbers, space, arrows,
    enter, named specials, sparkle fallback), 2-key chords, mash-storm
    detection (5+ held or 8 presses/s).
  - Effects: particle primitives (burst, confetti, balloons, rings,
    fireworks, vacuum, spirals), giant pop-in letters, count-along numbers,
    idle attract mode, rainbow-chaos overlay, Pip the frog (arrow-key
    critter), frame-budget graceful degradation.
  - Lighting: host-side 6×22 frame math (breathing, ripples, key flash,
    mash strobe); backends: direct-USB `razer_hid` (OpenRazer wire
    protocol via pyusb), `openrazer` daemon fallback, `mock`; auto-fallback
    factory; BlackWidow Chroma key-position map.
  - Audio: pure-stdlib procedural cues (chimes, pop, whoosh, boom, drum,
    boing, chord fanfare), espeak-ng voice generation, mute flag,
    silence-on-failure mixer engine.
  - Parent escape hatch (both Shifts + Backspace, 5 s hold) with on-screen
    progress cue; clean exit stays stopped under systemd.
  - `--smoke N` self-test mode exercising the full pipeline with synthetic
    toddler input.
- Deployment: idempotent `install.sh` (apt deps, `/opt/lilypad` venv, sound
  generation, config, quiet-boot cmdline, getty@tty1 off), systemd unit
  (boot-to-app, restart-on-failure), udev keyboard-replug restart rule,
  SysRq-off sysctl.
- Tests: 47 pytest cases (mapper, chords, mash, escape timing, config,
  registry totality, lighting math, keymap bounds, synth WAVs, razer report
  layout/CRC) — all green on Windows/Python 3.14.
- Docs: `README.md` (flash-to-playing walkthrough, config table,
  troubleshooting), `VERIFY.md` (on-device checklist), MIT `LICENSE`.

### Changed (post-build quality audit)
- Hardware lighting backends now run behind a threaded latest-wins wrapper:
  razer_hid's ~7 USB control transfers per frame no longer block the render
  loop (they cost ~300 ms/s at 30 lighting fps — guaranteed stutter).
- `install.sh` no longer requests `libasound2` explicitly (Debian 13 t64
  package rename hazard); `alsa-utils` pulls the correct ALSA lib.
- Tests: 52 (added threaded-wrapper coverage: async delivery, frame
  collapsing, non-blocking apply, exception survival, clean shutdown).

### Fixed
- Lighting engine dropped its first frame when ticked at t=0 (`_last_frame`
  now starts at −∞).
- Frame-time measurement included `clock.tick`'s fps-cap sleep, so the
  graceful-degradation *recovery* path could never trigger; now measures
  work time only.
- `install.sh` was committed without its executable bit (authored on
  Windows) — `sudo ./install.sh` would have failed on the Pi.
- README license link pointed at pyproject.toml instead of LICENSE.
