# Handover: Lily Pad, the stage is built; the idle ladder, taking turns and recorded calls are next

_Written 2026-12-25, at the end of the session that built the stage (draft PR #8)._

## Goal

Dave asked for a first-principles redesign of the toddler keyboard toy for his 20-month-old daughter:
a new exploratory branch, a complete working build, up to $15 for art and sound. That produced **the
stage** (one key brings one friend), now in draft PR #8. He then tried it on his PC and asked for four
more things. None of them is built yet; they are the work this handover passes on.

1. **The toy never stops responding.** His words: "after 5 minutes we should shift to a fun
   'screensavery' mode that reminds her that the animals are here.... and after another 5 minutes of
   no keys we should play night night - 'taking over' for the old black screen mode... hitting a key
   should always wake it up and go back to active play mode."
2. **The two experiences take turns by themselves.** "I'd like it if the modes shuffled
   automatically." He chose the option where the change happens behind a dark screen.
3. **Running animals stay in the rotation.** "I'd like the running animal mode (or some form of that)
   to still be part of the rotation where it makes the most sense."
4. **Spend some of the money.** "how can we use at least some of that to really make some aspect of
   this amazing?"

## State

- **Branch and PR.** `explore/toddler-first-redesign`, pushed. Draft PR
  https://github.com/Glytchedup/project_lily_pad/pull/8 into `main`, 0 commits behind `main`
  (`d2a737f`). No merge, no Pi deploy.
- **The stage is complete and checked at `1138a8c`:**
  - Windows: 7314 passed, 6 skipped. Linux (WSL Debian, `~/lp-venv257`): 7224 passed, 16 skipped; the
    extra skips are the `tests/tools` modules, because that venv has no PIL or numpy.
  - Classic and legacy film strips are byte-identical to the oracle in `work/toddler/oracle/shipped_a`
    and `legacy_a` (commands in CLAUDE.md, "The stage").
  - Soak: `LILYPAD_SOAK_MINUTES=30 LILYPAD_SOAK_SEEDS=200-231 pytest tests/stage/test_soak.py`, 36 passed.
  - Bench: 58.5 of 60 fps in `--mode stage --scenario busy|party|evening`; worst frames 3.4, 3.4, 6.0 ms.
  - Two Codex adversarial reviews and four checker rounds; reports in `work/toddler/review/`.
- **Dave has seen it** (`python -m lilypad --dev`) and two before/after sheets
  (`work/toddler/before_after_1.png`, `after_2.png`). His reaction to the 10-minute wind-down was
  "why does it stop working?", which led to ask 1.
- **Design for the four asks:** `docs/stage/SPEC-16-idle-ladder.md`. It is the contract: the ladder
  table, the rules, the idle show, taking turns, and the names the builders' modules share. An advisor
  review shaped it. `docs/stage/SPEC.md` holds sections 1 to 15, which the stage's tests pin.
- **Parked in the last code commit (`wip(stage)`):** `StageConfig.attract_minutes`, `night_minutes`,
  `attract_calls`, `lullaby`; `experience.mode = "shuffle"` is accepted and starts on the stage;
  `runtime.rotates(cfg)`; the `lullaby` cue is documented. Nothing reads any of these yet, and no
  default that changes behaviour has moved, so the suite is still green.
- **Three spikes are done, so do not repeat them:**
  - *Changing over in one process is safe for memory.* `docs/stage/handover/spike.py` builds the stage,
    closes it, builds the pond, closes it, again and again at 1920x1080 under WSL. Resident memory is
    169 MB with the stage alone, 293 MB with the pond on top, then levels at about 315 MB and stays
    there over four cycles. A build takes 2.3 to 4.4 s (stage) and 1.2 to 2.9 s (pond). Leave the pond's
    caches loaded: clearing every cache by reflection broke Pip's art (`KeyError: 'pip'`).
  - *Recorded animal calls can be made on the ledgered route.* `bytedance-seed/seed-audio-1-0` and
    `-1-5` through OpenRouter's `/audio/speech` (`docs/stage/handover/sfx.py`), about $0.005 to $0.02 a
    take. The prompt decides everything: "a cow mooing once, warm and gentle" gave a human grunt;
    "Sound effect: a real cow moos once in a meadow. No speech." and "Nature field recording, no
    people, no voice, no narration: a real mallard duck quacks three times by a pond. Animal sound
    effect." gave a cow and a duck.
  - *A listening model can check clips.* `docs/stage/handover/hear.py google/gemini-4-neon FILES`
    answers in JSON (what it heard, which animal, speech, music, scary 0 to 3, clean, count). It heard
    the present synth moo as "two soft low hollow owl hoots", which is why the calls are the place to
    spend. Probe clips are in `work/toddler/calls/probe/`.
- **Money.** $1.48 of the $15 is spent (`work/spend-toddler.json`).
- **Nothing has run on the Pi.** A Pi that is already installed stays classic until
  `/etc/lilypad/config.toml` gets an `[experience]` table.

## Next step

**First: read `docs/stage/SPEC-16-idle-ladder.md`, then flip the parked defaults and start the four
builders.** The order after that:

1. **Flip the defaults** (the suite goes red here until the flow builder lands, so do it right before
   step 2): `git apply docs/stage/handover/config-toml-idle-ladder.patch` (shipped `mode = "shuffle"`,
   the new `[stage]` keys and their comments, `wind_down_minutes = 0.0`), and set
   `StageConfig.wind_down_minutes` to `0.0` in `src/lilypad/config.py`.
2. **Build, four builders at once, each owning its own files:**

   | Builder | Model | Owns | Builds |
   |---|---|---|---|
   | flow | Opus | `stage/night.py`, `engine.py`, new `idleshow.py`, `friend.py`, `companions.py`, `counting.py`, `daisies.py`, `party.py`, `runtime.py`, `lighting/stage.py`, `bench.py`, `tools/art/filmstrip.py`, and `tests/stage` except the sound and look tests | the ladder (SPEC 16.3, 16.4), the idle show (16.5), `day_over`, `start_dark`, the lights, film scenarios `show` and `nap`, a soak that crosses the ladder |
   | art | Sonnet | `stage/art.py`, `layout.py`, `cast.py`, `tools/art/stage_pack.py`, `stage_eyes.py`, `assets/stage/**`, `tests/stage/test_look.py`, pack and budget tests | `StageArt.small(name, pose)` and `small_names`: small right-facing pictures (idle and step) for the friends whose kit folder has `step.webp`, at most 14 MB at 1080p, start-up at most 0.4 s slower |
   | rotation | Opus | `__main__.py`, new `rotation.py`, new `tests/test_rotation.py`, `tests/test_sleep.py`, `tests/test_stencil.py` | taking turns (16.6): the change behind the dark screen, the fallback, a Linux test that memory does not grow |
   | sound | Sonnet | `stage/sound.py`, `audio/voice.py` (additions only), `assets/voice/manifest.toml`, the stage sound tests | recorded calls with the synth cue as fallback, `Cue.gain` honoured for a call, the lullaby streamed with `pygame.mixer.music` |

   Builders do not commit, generate paid assets or use the network. Each one's tests must fail without
   its change.
3. **Make the sounds** (the orchestrator, while the builders run), with
   `OPENROUTER_ENV_FILE=C:/Users/davek/claude-cloud.env COLLAGE_SPEND_CAP=15
   LILYPAD_ART_SPEND=work/spend-toddler.json`:
   - 30 calls, two or three takes each, into `work/toddler/calls/`; pick with `hear.py` (the animal is
     recognised, no speech, no music, scary at most 1, clean); cubs and babies for the lion, the T. rex,
     the alligator and the bear. Trim to 2.2 s at most with a 150 ms fade-out, mono 24 kHz Vorbis, mean
     level about -19 dB with peaks under -3 dB (the narrator's clips are mono 24 kHz Vorbis at -17.7 dB
     mean). They go to `src/lilypad/assets/voice/calls/<friend>.ogg`, each with a `CREDITS.md` row.
   - One lullaby of about 80 s (music box, slow, C major, ends by itself) from `google/lyria-3-pro-preview`
     ($0.08 a request, as the party anthems were made) to `src/lilypad/assets/voice/night/lullaby.ogg`,
     mono Vorbis under 1.5 MB.
   - Plan on $2 to $4. Move `sfx.py` and `hear.py` into `tools/art/` with tests and README rows.
4. **Check:** three adversarial checkers (the ladder; taking turns; sound, art and the look of the show
   in filmed strips at 1920x1080), then a Codex review (`-m` the newest astra slug, after
   `wait-memory.ps1`). Fix and re-check until a round finds nothing major.
5. **Docs:** CHANGELOG, CLAUDE.md ("The stage" intro and rules), README config table and test count,
   PLAN (D49 onward), VERIFY §7d, `tools/art/README.md`, and PR #8's body, which says "Play ends itself".
6. **Gates on the final tree:** both full suites, both smokes, the classic and legacy oracle compare,
   the 30-minute soak, the bench, `py -V:Astral/CPython3.11.15 -m compileall`.
7. **Show Dave:** film `show` and `nap`, send a sheet, start `python -m lilypad --dev` in the
   background for him (nobody has heard the calls or the mix; he must listen), push to PR #8, report.

## Parked / blocked

- **The `wip(stage)` commit** is settings only (see State). `config.toml` is untouched; its intended
  text is the patch in step 1.
- **Tell Dave when it lands:** the parent's goodnight gesture (both Shifts + Enter, 2 s) still starts a
  bedtime that locks for `rest_minutes`; only a nap is woken by any key. `wind_down_minutes` is off.
- **The pond's turn keeps its synth calls.** Recorded calls in classic mode are not in this work.
- **Accepted, not fixed:** the duck and the sheep lift 4 to 7 px clear of the grass at the top of a
  peekaboo pop; a repeated digit can be silent for 0.3 s; a 3 s freeze during dawn skips dimming steps;
  two 9 s freezes skip the goodnight line; with `music.party_show` off a name can blip for 80 ms when
  goodnight lands on its frame.
- **Ground-Zero** (`registry/projects/project-lily-pad.yaml`) does not mention the stage yet.
- **PR #4** (`worktree-improvements-and-testing`, August) is still open and is ported feature by
  feature, never merged.
- **Still open from the November handover:** the painted letter V keeps its old pattern (a paid
  one-sheet job; confirm the spend first); the bundled songs' beat maps have no drop markers; with
  `reward_source = "folder_first"` the Pi plays Dave's own songs at parties before the bundled ones.

## Environment

- **Dev box:** Windows 11, `C:/Python314/python.exe`. Tests need
  `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy` and `-p no:cacheprovider`. Linux runs go through
  `wsl -d Debian -- bash -lc 'cd /mnt/c/Github_Repos/project_lily_pad && PYTHONPATH=src ... ~/lp-venv257/bin/python -m pytest ...'`.
- **Paid generation** goes through `tools/art/orc.py` (OpenRouter, with the ledger and cap in the
  variables under Next step 3). The ElevenLabs key and the ElevenLabs and Higgsfield connectors bill
  other accounts that the $15 cap does not see: ask Dave before using them.
- **Codex:** name the model on every launch; gate on
  `~/.claude/skills/codex-heavy/wait-memory.ps1 -ReserveGB 4 -PerJobGB 2`; afterwards run
  `~/.claude/hooks/reap-codex-brokers.ps1`.
- **Pi access:** `lilypad.local` (IPv6 mDNS; Ethernet `end0` is `192.168.0.131/24`), user `pi`, key
  `~/.ssh/lilypad_ed25519`, passwordless sudo, Git's `ssh.exe`/`scp.exe`. `tools/pi/find_pi.ps1` finds
  it; `tools/pi/pi_run.ps1` runs scripts (`-Script`, `-Command`), restarts (`-Restart`) and fetches.
- **Monitor:** ASUS VE276 on DRM `HDMI-A-2`; its ALSA card is card 1.
- **Nothing is running:** no background job, workflow, worktree or stash is left from this session.

**Deploy recipe**, for when code must reach the Pi. Production rules apply: name the target and scope
and get Dave's go in that session. Steps marked **(stops app)** take the kiosk down, so the go must
cover them.

1. Read-only checks: `pwsh tools/pi/find_pi.ps1`, then `pi_run.ps1 -Command 'findmnt -no SOURCE,FSTYPE /; cd ~/project_lily_pad && git status --short && git log --oneline -1; free -m'`.
2. **(stops app)** Unlock: `sudo systemctl stop lilypad; sudo raspi-config nonint do_overlayfs 1; sudo systemctl reboot`. Afterwards root must be `ext4`.
3. **(stops app)** Pull and install, as one `pi_run.ps1 -Script ... -Restart`:
   - `git pull --ff-only`
   - `sudo mount -o remount,rw /boot/firmware`
   - `sudo ./install.sh`, which must end with `==> Done`
   - check `/etc/lilypad/config.toml` against the repo for new keys; `install.sh` keeps the existing file
   - `sudo mount -o remount,ro /boot/firmware`
4. **(stops app)** Optional smoke test: `sudo /opt/lilypad/venv/bin/python -m lilypad --kiosk --smoke 15 --config /etc/lilypad/config.toml`. Run it with the service stopped and `-Restart`.
5. **(stops app)** Relock: `sync; sudo raspi-config nonint do_overlayfs 0; sudo systemctl reboot`. Then check:
   - root is `overlayroot overlay`
   - the service is `active`
   - `tmds_char_rate=148500000` in `/sys/kernel/debug/dri/1/state`
   - a `kill -USR1` frame dump looks right
6. **(stops app)** Bench (`lilypad.bench --display`) and any red-screen display test.

## Decisions

Settled; a fresh session builds on them.

- **The stage** is the answer to the redesign: one friend at a time in front of the sun, its name
  printed and spoken once, daylight by default. Classic frames stay byte-identical and
  `effects/engine.py` is not edited. PLAN D45 to D48 hold the reasons.
- **A nap is not a bedtime.** An evening that nobody asked for is woken by any raw key, and the press
  that wakes it acts. An evening the parent asked for keeps today's lock. Both idle times are settings.
- **The stage has one darkness, the night.** It stops reading `display.sleep_timeout`.
- **Taking turns happens in one process, when the screen goes black,** so the waking key is instant.
  The display, the keyboard grab, the lighting device and the play card's stats are kept; only the
  engine, the audio and the lighting wrapper change. A restart of the process was rejected: it would
  release the grab and lose the play card.
- **The idle show is the stage's form of the running animals:** small friends crossing along the bank,
  and now and then one rising at full size with its word. Mostly silent.
- **The money goes on each friend's own sound first, then one lullaby,** on the ledgered route.
  `ANIMAL_VOICES` is left alone because classic imports it; the calls are a stage-only kit with the
  synth cue as fallback.
- **Reference aesthetics** (Dave left the placeholder empty): a calm open-ended digital toy, a single
  friendly hero, a picture-book spread. No image prompt names an existing show or character.
- **Lily's pictures are never sent to an outside service** without Dave saying so.
- From November, still true: `main` is the only official branch; party rule is 8 distinct animals with
  a 120 s gap; deploys never upgrade system packages; the EDID pin fixes boot order.

## Files touched this session

- `src/lilypad/stage/` (new package), `src/lilypad/lighting/stage.py`: the stage.
- `src/lilypad/config.py`, `config.toml`: `[experience]`, `[stage]`; the parked settings.
- `src/lilypad/__main__.py`, `src/lilypad/bench.py`: the stage's loop steps and bench scenarios.
- `src/lilypad/audio/synth.py`: a corrupt `cues.version` rebuilds the cues.
- `src/lilypad/assets/stage/`, `assets/voice/night/`: the stage kit and the goodnight lines.
- `tools/art/stage_pack.py`, `stage_eyes.py`, `stage_page.py`, `stage_build.py`, `filmstrip.py`.
- `tests/stage/`, `tests/tools/test_stage_*.py`: the stage's tests.
- `CLAUDE.md`, `CHANGELOG.md`, `PLAN.md`, `README.md`, `VERIFY.md`, `tools/art/README.md`.
- `docs/stage/SPEC.md`, `docs/stage/SPEC-16-idle-ladder.md`, `docs/stage/handover/` (the spike, the two
  sound scripts, the sheet builder, the `config.toml` patch), `docs/stage/NEXT_SESSION_PROMPT.md`.

## Retro candidates

- A 10-minute play limit that locks the toy shipped as the default without asking Dave. He read it as
  a fault. A behaviour that makes a toy stop answering needs his yes first.
- The "Reference Aesthetics" placeholder in his first message was never filled; the references were
  chosen for him and only reported.
- The night, party and sleep seam took six review rounds. The idle ladder reopens it, so its state
  table was written before any brief.
- The Linux test venv has no PIL or numpy, so the art-tool tests have never run on Linux.
- Clearing caches by reflection looked safe and broke a kit that is not a cache.
