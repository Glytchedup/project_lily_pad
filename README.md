# 🐸 Project Lily Pad — Toddler Keyboard Playground

A locked-down, fullscreen Raspberry Pi app for a 2-year-old. Every key on a
**Razer BlackWidow Chroma** does something delightful on the HDMI screen — giant
letters, count-along shapes, confetti, fireworks, a bouncing frog — and the
keyboard's own RGB lights react with ripples and rainbows. The toddler cannot
exit the app, reach the OS, or trigger anything unexpected.

There are **two experiences**, and the shipped `config.toml` lets them take turns
(`[experience] mode = "shuffle"`). It starts on the **stage**: a daylight page from a board
book where one key brings one large friend, its name printed and spoken, its own recorded
call, then quiet. The same key again plays peekaboo and a digit counts ducklings. Every key
opens a daisy, and a palm slap gets one soft answer.

With nobody at the keys for 5 minutes, small friends walk and fly across the page to say
they are still here. After 5 more the sun sets to a lullaby, the page says night night and
the screen goes dark. **Any key brings play back at once**, and does its normal thing.
Each time the screen goes dark like that, the stage and the pond change places behind it.
Eight different animals earn a party: the narrator says so, the song follows, and the friends
met dance in a line, with a solo in front of the sun now and then. From sunset on no party
starts, and one still waiting then is dropped. A new day starts the count towards a party again.

**Classic** (`mode = "classic"`, and the pond's turn in `shuffle`) is the busy pond, and the
list below, *The sound* and *The pond* describe it. A Pi set up before the stage keeps its config and stays classic until you
add the `[experience]` table. The stage runs on the Pi; `VERIFY.md` §7d lists what is
still to be judged in the room.

- **Letters** → giant colored letter + burst + **an animal for every letter** (+ spoken letter)
- **Numbers** → that many shapes pop in, count-along (+ spoken number)
- **Space** → confetti storm · **Enter** → fireworks · **Arrows** → shove Pip the frog
- **F7–F12** → 🦖 a dinosaur thunders across the screen
- **Esc / Windows / other F-keys / media keys** → fun effects, never OS actions
- **Two keys at once** → chord supernova · **Mashing 5+ keys** → rainbow chaos mode
- **Keyboard RGB**: pressed keys flash, ripples spread, idle breathing, mash strobe
- **After 5 quiet minutes** the screen goes black and the keys go dark; any key wakes it
- **A painted pond**: animals walk, hop, fly and swim across a moonlit pond, a narrator
  says the letters, and meeting 8 different animals earns a **dance party**

**Parent escape hatch: hold BOTH Shifts + Backspace for 5 seconds.** A small
progress bar appears bottom-right while you hold. The app exits cleanly and
stays exited until you `sudo systemctl start lilypad` (or reboot).

**Goodnight gesture (stage only): hold BOTH Shifts + Enter for 2 seconds.** It starts
a bedtime sunset. A bedtime stays: keys only show the sleeping page until the screen has been
dark for `stage.rest_minutes` (30), or until you hold the gesture again. After a sunset that
came by itself you do not need it: any key brings play back. A party already playing its song
finishes first; one whose song has not started yet ends there, without its closing line.

Docs: [RESEARCH.md](RESEARCH.md) · [PLAN.md](PLAN.md) · [BOM.md](BOM.md) ·
[VERIFY.md](VERIFY.md) · [CHANGELOG.md](CHANGELOG.md) · [docs/ART_BIBLE.md](docs/ART_BIBLE.md)

---

## Hardware

See [BOM.md](BOM.md). Short version: **Raspberry Pi 5 (2 GB, given 2026 memory
prices — 4 GB is fine too) + official 27 W USB-C PSU** (the 27 W supply is
required — it unlocks the 1.6 A USB budget the keyboard's lighting needs),
32 GB A2 microSD, micro-HDMI→HDMI cable, case with fan. You already have the
keyboard and monitor.

## Flash → playing, start to finish

### 1. Flash the SD card

1. Install [Raspberry Pi Imager](https://www.raspberrypi.com/software/) on your PC.
2. Choose OS → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)**
   (Trixie; Bookworm Lite 64-bit also works).
3. Click the ⚙️ / **Edit settings** before writing:
   - **Hostname**: `lilypad`
   - **Username/password**: user `pi`, a password you'll remember
   - **Wi-Fi**: your SSID + password (or skip if using Ethernet)
   - **Services tab: enable SSH** (password auth is fine)
4. Write the card, then boot the Pi with it (HDMI0 — the micro-HDMI port next
   to the USB-C power connector — keyboard plugged into any USB port).

### 2. Install Lily Pad

From your PC (the Pi needs internet on first install):

```bash
ssh pi@lilypad.local
sudo apt install -y git      # Pi OS Lite ships without it
git clone https://github.com/Glytchedup/project_lily_pad.git
cd project_lily_pad
sudo ./install.sh
sudo reboot
```

That's it. After the reboot the screen goes straight to the playground —
hand over the keyboard.

`install.sh` is idempotent — re-run it any time (e.g. after `git pull`) to
upgrade. It installs the venv to `/opt/lilypad`, sounds to
`/opt/lilypad/sounds`, config to `/etc/lilypad/config.toml`, and the systemd
unit that boots to the app with the login console disabled.

### 3. First-boot checks

Work through [VERIFY.md](VERIFY.md) once — it verifies the exclusive keyboard
grab, the RGB backend, 60 fps, the escape hatch, and power-pull recovery, and
tells you what to do if a step fails.

### 4. Optional: survive power pulls (recommended)

Once VERIFY.md passes, make the SD card read-only so yanking the power cord
can never corrupt it:

```bash
sudo raspi-config nonint do_overlayfs 0   # enable overlay (read-only root)
```

To update the app later: disable the overlay (`... do_overlayfs 1`), reboot,
`git pull && sudo ./install.sh`, re-enable, reboot.

---

## The sound

The keyboard is a musical instrument. Every key plays a note of the C major
pentatonic scale, laid out like a piano — lower rows are lower notes, left to
right climbs. That scale has no clashing intervals, so *any* combination of
keys pressed at once is a chord: a toddler lying on the keyboard still makes
music. Two keys inside the chord window add the diatonic triad their lower note
roots; a mash storm brings a wide open swell.

The room is quiet while your child plays. A **narrator** says each letter's name
(then "A is for Alligator!" once the keyboard goes quiet) and counts the number
shapes aloud; if a recording is missing it falls back to the built-in robot voice.

Music is **earned**. Meet 8 different animals (letters A-Z and the F7-F12
dinosaurs; pressing the same key over and over earns nothing) and the screen
fills with fireworks, then a whole song plays while Pip dances, Lily cheers and
the keyboard lights follow the beat. The next party can start two minutes
after the last one ends. The little bar in the top-right corner shows how close
the next party is. The song comes from your own MP3s in the `music/` folder if
there are any, then from four bundled anthems, then from the built-in tunes
(`music.reward_source`). Every song is in the same key as the keys, so
playing over it lands in tune.

## The pond

The classic look is a painted, moonlit pond (the "Moonlit Gouache" style in
[docs/ART_BIBLE.md](docs/ART_BIBLE.md)); the art was AI-generated and every file is
credited in the `CREDITS.md` beside it under `src/lilypad/assets/`.

- **Letters** are painted animal-pattern stickers with googly eyes, placed so they
  don't cover the animals, Pip or Lily.
- **Pip** greets passing animals, ducks, and sometimes rides one; an arrow key
  always hands control straight back.
- **Lily**, a cartoon girl, sits at one of six spots and moves
  every 75 seconds. Turn her off with `scene.lily = false`.
- **Storybook**: press the same letter three times quickly and its full-screen
  picture-book page appears for a few seconds.
- **Sticker album**: each new animal flies its portrait into a strip along the top
  edge; while idle the strip shows the whole collection.
- **Grand Parade**: find all 26 letters and every animal crosses the pond in a
  parade with Pip riding the brachiosaurus.
- **Today's play card**: when you leave with the escape combo, a picture-book page
  shows how long your child played, a ribbon of every key press with the breaks and
  parties marked, the animals met most, and the alphabet with each found animal in
  colour. It is kept in memory only, never saved, and it never holds up the exit.

Prefer the original look? Run with `--config config.legacy.toml` (or copy it over
`/etc/lilypad/config.toml`): drawn pond, traced animals, robot voice, and the older
rule where a party is earned by playing for a minute.

## The animals

Every letter of the alphabet brings a creature with it, each with its own
call:

| | | | |
|---|---|---|---|
| **A** alligator | **H** horse | **O** owl | **V** velociraptor 🦖 |
| **B** bear | **I** iguana | **P** pig | **W** whale |
| **C** cow | **J** jellyfish | **Q** quail | **X** x-ray fish |
| **D** duck | **K** koala | **R** rabbit | **Y** yak |
| **E** elephant | **L** lion | **S** sheep | **Z** zebra |
| **F** fox | **M** monkey | **T** T. rex 🦖 | |
| **G** giraffe | **N** narwhal | **U** unicorn | |

They don't just appear — they travel. Quadrupeds walk across with a two-beat
bob; rabbits, monkeys and the two dinosaurs hop in arcs, squashing and kicking
up dust on every landing; owls, quail, jellyfish and the pterodactyl fly;
whales, narwhals and the x-ray fish swim. Each one faces the way it's going.
The four original farm animals still pop up from the bottom edge and now take
a couple of little jumps while they're there.

**F7 to F12 summon a dinosaur** — stegosaurus, triceratops, brachiosaurus and
pterodactyl join the T. rex and velociraptor there. (F1–F6 still do balloons.)

To swap a letter's animal, edit one row of
`src/lilypad/effects/animal_specs.py` and the matching entry in
`ANIMAL_LETTERS` / `ANIMAL_VOICES` in `src/lilypad/effects/animals.py`.

## The pond's dark screen

(The stage has its own: the sunset after `stage.night_minutes`.) In the pond, after `display.sleep_timeout` — 5 minutes by default — with nobody touching
the keyboard, the screen goes fully black, the keyboard lights go out and the
background music stops. Pressing any key brings it all straight back.

This is a black picture on a live HDMI output, not a powered-down one. A Pi 5
has no software route to switching the output off (`vcgencmd display_power` is
gone from the firmware and the DRM `dpms` node is read-only — both checked on
the actual device), and cutting the signal would risk the monitor dropping
hot-plug detect, which is the deadlock the forced `video=` mode exists to
prevent. If you want the backlight off too, use the monitor's own power saving.

## Configuration

Edit `/etc/lilypad/config.toml` (dev mode uses `./config.toml`), then
`sudo systemctl restart lilypad`. The `effects` and `scene` settings mostly shape the
classic pond. On the stage:

- It always speaks with the recorded narrator, whatever `audio.voice` says.
- Its music is the party's song and the sunset's lullaby (`stage.lullaby`).
  `music.tunes = "off"` means no parties, and every other value means the party reward (a
  changed value is logged when the stage is built).
- `audio.phrases`, `lighting.mirror_animals` and `display.idle_timeout` do nothing.
- `music.party_show` only decides whether the party's dance follows the song's beat map; off,
  it keeps a steady half-second beat.
- `music.key_notes` (the quiet key tap), `audio.count_aloud`, `audio.mute` and `scene.lily`
  act as described below.
- A bad `[stage]` value stops the start with an error. In classic mode it is one warning and
  the `[stage]` defaults are used.

| Setting | Default | Notes |
|---|---|---|
| `experience.mode` | `"classic"` if the line is absent; `"shuffle"` in the shipped `config.toml` | `shuffle` (the two take turns) \| `stage` \| `classic` |
| `stage.light` | `"day"` | `day` \| `moon` (the moonlit page from the start) |
| `stage.attract_minutes` | `5.0` | minutes with no key before the friends' small show; `0` = no show |
| `stage.night_minutes` | `5.0` | minutes more with no key before the sunset any key ends; `0` = never, and then `shuffle` never leaves the stage |
| `stage.attract_calls` | `true` | a friend in the show calls softly now and then |
| `stage.lullaby` | `true` | music under the sunset |
| `stage.wind_down_minutes` | `0.0` | engaged play before a bedtime sunset; `0` = never |
| `stage.rest_minutes` | `30.0` | how long a bedtime's dark lasts before a key starts a new day |
| `stage.party_dancers` | `5` | friends in the party's dance line, 5 at most; `3` is lighter work, `0` = no line, petals or breathing lights |
| `stage.hold_seconds` | `6.5` | how long a friend stays after the last press |
| `stage.word` | `true` | print the friend's name |
| `stage.goodnight_combo` | `["LEFTSHIFT", "RIGHTSHIFT", "ENTER"]` | parent's goodnight gesture: starts a bedtime, or ends one that has gone dark; at least 2 different keys, named as in `escape.combo` (a misspelled name never matches) |
| `stage.goodnight_hold` | `2.0` | seconds the gesture is held |
| `audio.mute` | `false` | `true` = fully silent |
| `audio.volume` | `0.65` | keypress cue level, 0–1 |
| `audio.voice` | `"narrator"` | `narrator` (recorded clips) \| `espeak` (robot voice, the old behaviour) |
| `music.key_notes` | `true` | every key plays a musical note |
| `music.tunes` | `"reward"` | background music: `reward` \| `active` \| `idle` \| `always` \| `off` |
| `music.tune_volume` | `0.6` | background music level, 0–1 |
| `music.background_folder` | `"music"` | your own MP3s for `reward`/`active`; git-ignored |
| `music.reward_rule` | `"animals"` | what earns a party: `animals` (meet `reward_animals` different animals) \| `play` (the older seconds-or-presses meter) |
| `music.reward_animals` | `8` | `animals`: different animals that earn a party |
| `music.reward_min_gap` | `120` | `animals`: seconds from the end of one party before the next can start |
| `music.reward_seconds` | `60` | `play`: engaged seconds that earn a track |
| `music.reward_presses` | `50` | `play`: keypresses that earn a track |
| `music.reward_window` | `10` | `play`: gap over which play stops counting as engaged |
| `music.reward_source` | `"folder_first"` | where party songs come from: `folder_first` \| `bundled` \| `generated` |
| `music.party_show` | `true` | keyboard, Pip, Lily and fireworks follow the song's beat |
| `lighting.backend` | `"auto"` | `razer_hid` → `openrazer` → `mock` fallback chain |
| `lighting.brightness` | `0.9` | keyboard LEDs, 0–1 |
| `escape.combo` | both Shifts + Backspace | evdev key names |
| `escape.hold_seconds` | `5.0` | |
| `display.idle_timeout` | `60` | seconds until the attract animation |
| `display.sleep_timeout` | `300` | seconds until the pond's screen goes black; `0` = never, and then `shuffle` never leaves the pond. The stage does not read it |
| `effects.animal_art` | `"painted"` | `painted` \| `traced` \| `drawn`; overrides `silhouettes` |
| `effects.silhouettes` | `true` | traced-outline art for all 26 side-on animals; `false` = the older drawn versions |
| `effects.pip_art` / `effects.fx_style` | `"painted"` | `painted` or `drawn` Pip; `painted` or `glow` particles |
| `effects.ecosystem` / `storybook` / `album` / `parade` | on (`storybook = "both"`) | Pip's encounters; storybook cards (`encore` \| `attract` \| `both` \| `off`); sticker album; Grand Parade |
| `scene.world` / `scene.lily` | `"painted"` / `true` | painted or drawn (classic) pond; Lily on or off |

## Dev mode (no Pi needed)

Runs windowed on Windows/macOS/Linux with normal keyboard input and a mock
lighting backend that logs LED frames:

```bash
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m lilypad --dev        # play in a window; same escape combo exits
pytest                         # 7799 passed, 7 skipped
python -m lilypad --dev --smoke 6   # 6s automated self-test, exit code 0 = healthy
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| Black screen at boot | `journalctl -u lilypad -e` over SSH. `EGL not initialized` → re-run `install.sh` (installs Mesa/EGL). Two displays/cards: set `SDL_KMSDRM_DEVICE_INDEX=1` in the unit. |
| Keyboard RGB dead but app fine | `journalctl -u lilypad | grep lighting` — if `razer_hid` failed, try the OpenRazer fallback: install per [openrazer.github.io](https://openrazer.github.io/) (use `--no-install-recommends` on Pi OS), set `lighting.backend = "openrazer"`. |
| Keyboard lights flicker / disconnect | Underpowered USB. Confirm the official 27 W PSU (Pi 5); lower `lighting.brightness`; last resort: powered hub (BOM contingency). |
| Screen black; log says `no display yet` | The monitor is off, asleep, or on another input — the Pi genuinely can't see it, because a sleeping monitor often drops HDMI hot-plug detect. Wake the monitor and the app takes the screen within ~3 s on its own. The app also forces any port whose monitor still answers over DDC, which covers a monitor that has dropped hot-plug detect after a long sleep. To stop it happening at all, force a mode: append `video=<connector>:1920x1080@60D` to the single line in `/boot/firmware/cmdline.txt` and reboot — the `D` is what makes the Pi drive the port regardless of hot-plug; without it the line only picks a resolution. Use the connector the monitor is really on (`/sys/class/drm/card*-HDMI-*/status`; on a Pi 5 the two micro-HDMI sockets are `HDMI-A-1` and `HDMI-A-2`). `install.sh` adds the `D` to an existing pin if it is missing. **Recommended before enabling overlayfs.** |
| No sound | Monitor may need HDMI audio selected; test `speaker-test -t wav` over SSH. Or set `audio.mute = true` and enjoy the silence. |
| Keys leak to a console after escape | They shouldn't — getty@tty1 is disabled. Get a shell via SSH, not the console. |
| Forgot the escape combo | It's in `/etc/lilypad/config.toml` — or just pull power; the app restarts on boot (enable overlayfs and the card doesn't care). |

## Architecture

Python 3.11+, pygame-ce on SDL KMSDRM (no desktop), python-evdev with an
exclusive `EVIOCGRAB` grab, and direct-USB Razer lighting with OpenRazer and
mock fallbacks. See [PLAN.md](PLAN.md) for the module map and
[RESEARCH.md](RESEARCH.md) for why each piece was chosen. Key and effect cues are procedurally generated (synth + espeak-ng). The painted art, narrator
recordings, the friends' calls and the lullaby on the stage, and the four bundled party anthems are AI-generated originals written
for this project, credited file by file; no copyrighted characters or recordings.

## License

MIT — see [LICENSE](LICENSE). Original code and art; inspired by
the spirit of BabySmash and bambam (see RESEARCH.md §6), sharing no code.
