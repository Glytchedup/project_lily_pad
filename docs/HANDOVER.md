# Handover: put Lily Pad's stage on the Pi

_Written 2026-12-26, after PR #8 was merged._

## Goal

Dave asked for a toddler-first redesign of the keyboard toy for his 20-month-old. It is built and merged.
What is left is getting it onto the Pi called `lilypad`, which still runs the old version, and
making the Pi reachable from other networks with Tailscale so that this is the last time it has to be
on the same network.

## State

- **Merged:** PR https://github.com/Glytchedup/project_lily_pad/pull/8 is in `main` as `0a548ca`, with
  all GitHub checks green (Python 3.11, 3.13, shell). It holds the stage, the idle show, the nap, taking
  turns with the pond, the recorded calls, the lullaby and the party's dance line (`PLAN.md` D45 to D53).
- **Tests:** 7799 passed, 7 skipped on Windows; 7689 passed, 16 skipped on Linux (WSL).
- **Dave played it on the PC** and said "Looks good", dance line included.
- **Bench on the PC, 1080p, party, p99 frame:** 3.2 ms with five dancers, 2.6 with three, 2.0 with none.
- **On the Pi:** installed and running, card locked (see Next step). Nobody has judged the sound or the look there.
- **Contract:** `docs/stage/SPEC-16-idle-ladder.md`; where it disagrees with `docs/stage/SPEC.md`
  (sections 1 to 15), SPEC-16 wins.

## Next step

**The toy is installed on the Pi's current card and survives a restart. Next: move it to a new card**, which
Dave is getting. The current one damages some of what is written to it.

What happened on 2026-12-26, with Dave's approval:

- Tailscale and `main` (`0a548ca`) were installed, the settings moved to the repo's `config.toml`
  (`mode = "shuffle"`; the old file is `/etc/lilypad/config.toml.71dbbd1`), and the 11 beat maps copied.
- After the relock restart the toy could not start: four installed files, some git objects and a few ext4
  directories read back damaged. The venv dates from the August install that damaged nine files (memory note
  `pi-sd-corruption-install`), so it looks like the same card.
- Dave asked for the install on this card anyway. A forced `fsck`, new copies of the damaged files and a
  reinstall of `git` fixed it. After the relock restart, read from the card: 1727 installed files match
  their wheel `RECORD`, 684 `.pyc` files load, the songs match the PC's, the filesystem is clean, and the
  toy started first time. Left alone, it then put on its show, went to sleep and changed over to the pond.
- Left on the card: the damaged originals in `/opt/lilypad/.bad` (kept so their blocks are not reused),
  recovered pieces in `/lost+found`, and about 650 missing documentation and shell-completion files that
  nothing here needs. `~/project_lily_pad` is now a shallow clone.
- The Pi's settings from before the repair are in `C:/Project_Data/backups/lilypad-pi-2026-12-26/keep.tgz`.

Then:

1. New microSD (32 GB, A2, SanDisk or Samsung). The kernel also logs undervoltage repeatedly while the toy
   runs (4.81 V measured), although the supply negotiates 5 A: try another outlet, cable or supply.
2. Write the new card on the PC (memory note `pi-headless-flash`), `sudo ./install.sh`, copy `music/` with
   its beat maps, install Tailscale and sign it in **before** locking the card. A beat map must be named
   exactly like its song.
3. **After any install on any card, before locking:** `sync`, drop the caches, and compare the installed
   files with the wheels' `RECORD` (`work/pi/rec.py` on the PC, git-ignored). A damaged file looks fine
   until then, because it is read from memory.
4. `VERIFY.md` section 7d with Dave.

Measured on the Pi at 1080p on the monitor, with undervoltage throttling on: party 59.3 fps (p95 17.4 ms,
p99 20.0) with five dancers, 59.4 (17.1, 18.9) with three, so five stays; busy 59.6 (14.3, 16.3); show 59.8
(9.7, 9.8). The stage's memory peaked at 371 MB; the change to the pond took 1.8 s and left 480 MB free.

## Parked / accepted

- **Dave's 11 songs have beat maps on this PC only** (`music/*.beats.json`, git-ignored): copy them to
  the Pi with the songs. `tools/art/beatmap.py`'s own tempo guess was off for some, so pass `--bpm`,
  and set `PYTHONIOENCODING=utf-8` for file names with special characters.
- **The parent's goodnight gesture still locks** (both Shifts + Enter, 2 s) for `rest_minutes`. Only a
  nap is ended by any key.
- **During a change-over nobody reads the keyboard.** An exit hold begun in it counts from its end; one
  begun and released inside it is missed; a goodnight combo pressed in it must be pressed again.
- **On a digit that wakes the pond,** the hello takes the place of "one". Older than this branch.
- **A key pressed in the last moment of a bedtime's fade** can ring for about a second in the dark.
- **From reading only, never seen:** a tap lost to a full queue while another key stays held can go
  unnoticed; a keyboard that fails once to say what is held needs those keys pressed again; a USB fault on the very frame the keyboard lights go out could
  leave them lit; `music.tunes = "always"` plays on for the 5 s of dark before the pond's change-over.
- The duck and the sheep lift 4 to 7 px clear of the grass at the top of a peekaboo pop. Small walkers
  still glide a little on each pose. The classic kit's own `step` pictures keep their flat cut.
- The pond's turn keeps its synthesised animal cues.
- **Raspberry Pi Connect does not reach this Pi.** Dave's account lists `lilypad`, last seen 2026-08-12 and
  with no remote shell; the card seems to have been rewritten after that. It is browser-only in any case.
- **Nobody has judged by ear** whether the dance fits Dave's songs. "Good Life" and "Rescue Me" were the
  hardest to pin down.
- **PR #4** (`worktree-improvements-and-testing`, August) is ported feature by feature, never merged.
- **From the November handover:** the painted letter V keeps its old pattern (a paid one-sheet job;
  confirm the spend first); the bundled songs' beat maps have no drop markers; with
  `reward_source = "folder_first"` the Pi plays the parent's own songs before the bundled ones.

## Environment

- **Dev box:** Windows 11, `C:/Python314/python.exe`. Tests need
  `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy` and `-p no:cacheprovider`. Linux runs go through
  `wsl -d Debian -- bash -lc 'cd /mnt/c/Github_Repos/project_lily_pad && PYTHONPATH=src ... ~/lp-venv257/bin/python -m pytest ...'`.
- **Paid generation** goes through `tools/art/orc.py` (OpenRouter, with the ledger and cap in the
  variables `OPENROUTER_ENV_FILE`, `COLLAGE_SPEND_CAP`, `LILYPAD_ART_SPEND`). The ElevenLabs key and the ElevenLabs and Higgsfield connectors bill
  other accounts that the $15 cap does not see: ask Dave before using them.
- **Codex:** name the model on every launch; gate on
  `~/.claude/skills/codex-heavy/wait-memory.ps1 -ReserveGB 4 -PerJobGB 2`; afterwards run
  `~/.claude/hooks/reap-codex-brokers.ps1`.
- **Tailscale:** the Pi (`lilypad`, `100.96.9.54`) and this PC (`rocky`) are on Dave's tailnet, checked with SSH
  on 2026-12-26. Both keys expire 2027-06-24. The Pi's card is locked, so a renewed sign-in there would be lost at
  the next restart: Dave can turn off key expiry for `lilypad` in the Tailscale admin page. Do not run
  `tailscale login` on the PC while it is signed in: it signs the PC out (`tailscale switch bf35` undid that).
- **Try the party on the PC:** `python -m lilypad --dev --config work/party.toml` (five animals earn it;
  `work/` is git-ignored).
- **Pi access:** `lilypad.local` (IPv6 mDNS; Ethernet `end0` is `192.168.0.131/24`), user `pi`, key
  `~/.ssh/lilypad_ed25519`, passwordless sudo, Git's `ssh.exe`/`scp.exe`. `tools/pi/find_pi.ps1` finds
  it; `tools/pi/pi_run.ps1` runs scripts (`-Script`, `-Command`), restarts (`-Restart`) and fetches.
- **Monitor:** ASUS VE276 on DRM `HDMI-A-2`; its ALSA card is card 1.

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

- **The dance line** (D53): five dancers, no fireworks, no dark sky; the bow comes when the song ends.

## Files touched

- `src/lilypad/stage/danceline.py`, `petals.py`: new, the line and the flowers.
- `src/lilypad/stage/party.py`, `engine.py`, `art.py`, `cast.py`, `idleshow.py`, `src/lilypad/lighting/stage.py`,
  `src/lilypad/config.py`, `config.toml`: wiring, pictures, the lights' swell, `[stage] party_dancers`.
- `src/lilypad/bench.py`: the party scene presses keys for solos and flowers.
- `tests/stage/test_danceline.py` and the other stage tests.
- `music/*.beats.json`: on this PC only, git-ignored.
