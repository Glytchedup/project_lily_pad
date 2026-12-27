# Handover: Lily Pad's stage is on the Pi; next, a new memory card

_Written 2026-12-26, when the Pi install was finished._

## Goal

Dave asked for a toddler-first redesign of the keyboard toy for his 20-month-old, installed on the Pi called
`lilypad` and reachable for later updates from any network. That is done. What is left is moving the toy
to a new memory card, because the current one damages some of what is written to it.

## State

- **In `main`:** the redesign (PR https://github.com/Glytchedup/project_lily_pad/pull/8, `0a548ca`) and these
  notes with the Pi tools' Tailscale support (PR https://github.com/Glytchedup/project_lily_pad/pull/9).
- **On the Pi:** `0a548ca`, settings equal to the repo's `config.toml` (`mode = "shuffle"`), Dave's 11 songs
  with their beat maps, Tailscale. The card is locked and the toy starts by itself. Later commits change
  only documents and PC tools, so there is nothing to update there.
- **Checked on the Pi after its last restart:** 1727 installed files and 684 compiled ones read back from
  the card without damage; filesystem clean; no errors in the toy's log. Left alone, it put on its show,
  went to sleep and changed over to the pond.
- **Speed at 1080p on the monitor**, with undervoltage throttling on: party 59.3 fps (p95 17.4 ms, p99 20.0)
  with five dancers, 59.4 (17.1, 18.9) with three, so five stays; busy 59.6 (14.3, 16.3); show 59.8 (9.7, 9.8).
  The stage's memory peaked at 371 MB; the change to the pond took 1.2 to 1.8 s.
- **Tests:** 7799 passed, 7 skipped on Windows; 7689 passed, 16 skipped on Linux (WSL).
- **Not checked:** nobody has judged the sound, the keyboard lights or the party in the room
  (`VERIFY.md` section 7d). Dave played it on the PC and said "Looks good".
- **Contract:** `docs/stage/SPEC-16-idle-ladder.md`; where it disagrees with `docs/stage/SPEC.md`
  (sections 1 to 15), SPEC-16 wins.

## Next step

**When Dave has a new microSD (32 GB, A2, SanDisk or Samsung) in the PC's card reader, write it** (memory note
`pi-headless-flash`; check the disk number first). Then:

1. Swap the cards and get Dave's go for the Pi in that session.
2. `sudo ./install.sh` from `main`. Copy `music/` with its beat maps first: a beat map must be named exactly
   like its song, and the old card's names for four songs differ from the PC's.
3. Install Tailscale and sign it in **before** locking the card. Dave removes the old `lilypad` entry and turns
   key expiry off for the new one.
4. **Before locking, and again after the restart:** `pwsh tools/pi/pi_run.ps1 -Script tools/pi/check_install.sh`.
   It must report 0 damaged. A damaged file looks fine until then, because it is read from memory.
5. Lock the card (deploy recipe, step 5), then `VERIFY.md` section 7d with Dave.

## Parked / accepted

- **The current card.** On 2026-12-26 the toy could not start after the relock restart: four installed files, some
  git objects and a few ext4 directories read back damaged. A forced `fsck`, new copies and a reinstall of
  `git` fixed it. It looks like the card that damaged nine files in August. Avoid writing to it; if something
  must be, run `check_install.sh`. Left on it: the damaged originals in `/opt/lilypad/.bad` (so their blocks are
  not reused), pieces in `/lost+found`, and about 650 missing documentation files that nothing needs.
  `~/project_lily_pad` there is a shallow clone. Its earlier settings are in
  `C:/Project_Data/backups/lilypad-pi-2026-12-26/keep.tgz`.
- **Undervoltage.** The kernel logs it repeatedly while the toy runs (4.81 V measured), although the supply
  negotiates 5 A. Dave is to try another outlet, then another official 27 W supply.
- **Tailscale key expiry.** Dave turned it off for `lilypad`, but both machines still reported 2027-06-24 some
  minutes later. Recheck with `tailscale status --json`. The locked card cannot keep a renewed sign-in.
- **Beat maps** (`music/*.beats.json`) are git-ignored like the songs. `tools/art/beatmap.py`'s own tempo guess was off for some, so pass `--bpm`,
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
- **Tailscale:** the Pi (`lilypad`) and this PC share Dave's tailnet, checked with SSH. The addresses are in the
  memory note `pi-access`. Do not run `tailscale login` on the PC while it is signed in: it signs the PC out
  (`tailscale switch <id>` from `tailscale switch --list` undoes that).
- **Try the party on the PC:** `python -m lilypad --dev --config work/party.toml` (five animals earn it;
  `work/` is git-ignored).
- **Pi access:** `lilypad.local` on its own network (IPv6 mDNS, Ethernet only), `lilypad` over Tailscale, user `pi`, key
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
   - `check_install.sh`, which must report 0 damaged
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

- `tools/pi/check_install.sh`: new, reads every installed file back from the card.
- `tools/pi/find_pi.ps1`, `tools/pi/pi_run.ps1`: `lilypad.local`, else the Tailscale name.
- `CLAUDE.md`, `README.md`, `CHANGELOG.md`, this file. The retired portfolio registry is gone from them.

## Retro candidates

- Files checked right after an install looked good and were damaged on the card; the toy failed only after the
  restart. Checking from the card belongs before the lock (now `check_install.sh`).
- `tailscale login` run on a PC that was already signed in signed it out.
- Git Bash rewrote `/tmp/...` arguments to `pi_run.ps1 -Fetch`; set `MSYS_NO_PATHCONV=1`.
- Raspberry Pi Connect was explored for a while before its entry proved months old.
