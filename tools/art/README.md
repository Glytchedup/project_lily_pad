# Lily Pad art tools

Use Python 3.11 or later with Pillow, NumPy and SciPy. The commands below start in the repository root. The generator and batch runner incur OpenRouter charges. The cutout, splice and sheet commands run offline.

## Generate

Set `COLLAGE_SPEND_CAP` in USD. The run plan uses `35`. Supply the key through `OPENROUTER_API_KEY` or set `OPENROUTER_ENV_FILE` to an absolute path containing its assignment. The default ledger is `work/spend.json` under this checkout. Set `LILYPAD_ART_SPEND` to one shared absolute path when running from multiple worktrees.

The ledger records cumulative key usage at project start. Before a paid request, the client reserves its estimate under an interprocess lock. For a hard ceiling on the actual bill, the key must also report a non-resetting OpenRouter credit limit at or below its starting usage plus the project cap. A fresh key with a $35 lifetime credit limit fits a $35 run. The client only reads this setting. It also counts other usage on a shared key and can conservatively count overlap when billing updates arrive during a request.

Image calls reserve $0.15 each. Successful calls settle at the reported cost when available. A lost response leaves its reservation in `pending`. The client sends each paid request once. After an interruption, stop workers using that ledger and reconcile the reservation against provider billing before retrying or editing the ledger.

```powershell
python tools/art/imggen.py work/giraffe.png "very long neck, long thin legs, two rounded ossicones" --animal giraffe --size 1K
python tools/art/imggen.py work/cow.png "white coat with black patches" --animal cow --front --bg "#00C853" --style-file tools/art/styles/B.txt --ref work/giraffe.png
python tools/art/imggen.py work/poses.png "long legs and patch spots" --animal giraffe --sheet --gait walk --ar 3:1
python tools/art/imggen.py work/blink.png "Gently close only the eye." --edit work/giraffe.png
python tools/art/imggen.py work/stride.png --edit work/giraffe.png --edit-pose step --gait walk
```

With `--animal`, the positional text supplies the identifying cues. Without it, give the whole subject line. Direction A, side view, white background, square aspect and 2K are the defaults. `--style-file` replaces direction A. `--sheet` takes `--gait walk|hop|fly`. `--raw` sends the prompt verbatim. In edit mode the master image comes first, followed by the exact prompt and any references. Omit the prompt with `--edit-pose blink|step` to use the pinned edit text.

```powershell
python tools/art/imggen.py work/pond.png "starry night with a crescent moon" --scene world_plate
python tools/art/imggen.py work/reeds.png --scene far_shore --ref work/pond.png
python tools/art/imggen.py work/lip.png --scene near_water --ref work/pond.png
python tools/art/imggen.py work/card.png "a quiet savanna" --scene storybook --animal giraffe --ref work/giraffe.png
```

The scene templates default to 16:9. Use `--ar` to override, `--model` to select a model, and `--size 1K|2K` to select the size. Each PNG has an adjacent receipt, for example `giraffe.png.json`, with the model, provider-reported `usage.cost` (null if absent) and `prompt_sha256` over the UTF-8 text actually sent.

## Batch

Run `python tools/art/imgbatch.py work/jobs.json`. A manifest can contain the following entries.

```json
[
  {"out": "cast/bear.png", "prompt": "round ears and a broad brown muzzle", "args": ["--animal", "bear"]},
  {"out": "cast/owl.png", "prompt": "two large eyes and rounded wings", "args": ["--animal", "owl", "--bg", "#00C853"]}
]
```

Output and input paths in jobs resolve from the manifest directory. Absolute paths work too. Existing PNGs are skipped. Set `PAR` for concurrency (default 2). A failed child gives the batch a nonzero exit code. Run dependent edits in a later batch, after their masters exist.

## Sound effects

`sfx.py` buys one sound-effect take through the same ledger and `COLLAGE_SPEND_CAP` as the images. The receipt is written beside it (`cow.mp3.json`), and an existing take is never written over. `--est` (default $0.05) is the reservation. A request refused with a 4xx status costs nothing; after a lost answer, a 408 or a server error the reservation stays in `pending`. The take is settled at what the key's total moved by, or at the estimate if the total has not moved yet.

`hear.py` asks an audio-understanding model what each clip sounds like and whether it would frighten a two-year-old, and prints one line of JSON a clip. It reserves `--est` (default $0.01) for each. The model is not told the file's name.

```powershell
python tools/art/sfx.py work/sfx/cow-01.mp3 MODEL "one gentle friendly moo"
python tools/art/hear.py MODEL work/sfx/cow-01.mp3 work/sfx/duck-01.mp3
```

## Cut, register and inspect

```powershell
python tools/art/cutout_sprite.py work/giraffe.png work/cast/idle.png
python tools/art/cutout_sprite.py work/blink.png work/cuts/blink.png
python tools/art/cutout_sprite.py work/poses.png work/panels --split 3
python tools/art/splice.py work/cast/idle.png work/cuts/blink.png work/cast/blink.png --mode blink --eye 148,42 --eye-r 8
python tools/art/splice.py work/panels/item0.png work/panels/item2.png work/cast/step.png --mode step
python tools/art/sheet.py work/cast work/cast-review.png 3 320 --bg "#0E1A2C" "#808080"
```

Cut against a flat background. Use green for pale animals and white for green animals. The cutout samples the border and uses a Euclidean RGB tolerance of 24 (`--tol`). Border-connected background and enclosed matching regions larger than 0.15% of a panel are cleared. Detached parts larger than 2% of their sprite survive. Output has straight RGBA and two transparent pixels of padding. Sheet panels are named `item0.png`, `item1.png` and so on, left to right.

Register cut PNGs at the same scale. The shift printed by `splice.py` moves the edit onto the master. The upper 55% of the visible master supplies registration features. The residual is the larger of the two directed 95th-percentile edge distances after translation, measured in pixels. A residual above 2% of the visible master height rejects the frame before writing. A correctable rigid shift can exceed that distance.

Blink coordinates are in master pixels. The disc radius is 1.6 times the eye radius. Omit `--eye-r` to measure a dark, isolated iris at the centre. Step replaces the lower 45% and feathers the first 12 pixels of the join. If a stride extends past the trimmed master, the output grows to contain it. The command prints the master's origin in that canvas.

The review sheet shows each PNG on pond navy and mid-grey by default. Pass one `--bg` colour for a single view. The two optional numbers set the sprites per row and the width of each background in pixels. Sprites retain their aspect ratio in both views.

## Preview the Today's play card

`card_preview.py` draws the parent's exit card from six seeded demo sessions (`typical`, `zero`, `first_minute`, `full`, `one_party`, `marathon`), so a change to `src/lilypad/effects/playcard.py` can be looked at without playing for an hour. It needs only pygame and runs offline.

```powershell
python tools/art/card_preview.py --out work/card --film
python tools/art/card_preview.py --out work/card typical marathon --size 1280x720 --art traced
python tools/art/card_preview.py --show typical --seconds 8
```

Each session is written as `<session>.png`. `--film` adds `<session>_film.png`, twelve frames of the entrance drawn by the app's own staging code. `--show` plays the real exit card in a window for `--seconds`. `--art painted|traced|drawn` picks the animal art, and `--art-dir` points at another asset root for the backdrop and fonts.

## Film strips

`filmstrip.py` feeds timed key events through the app's own mapper, engine and audio engine on a virtual 60 fps clock, so a change can be seen frame by frame. The stage is built and stepped through `lilypad.stage.runtime`, as the app does it. It runs headless and offline, and needs pygame and NumPy.

```powershell
python tools/art/filmstrip.py --out work/strips one:C repeat:C mash tour
python tools/art/filmstrip.py --out work/stage --mode stage one:C pair:C:D mash
python tools/art/filmstrip.py --out work/stage --mode stage count:10 party goodnight dawn
python tools/art/filmstrip.py --out work/legacy --config config.legacy.toml one:C
```

| Scenario | What happens | Mode |
|---|---|---|
| `one:KEY` | one press | both |
| `repeat:KEY` | five presses, 0.7 s apart | both |
| `hold:KEY` | a key held for 3 s | both |
| `pair:A:B` | A, then B 0.7 s later | both |
| `mash` | three palm slaps | both |
| `tour` | `C D 3 SPACE G ENTER`, 1.6 s apart | both |
| `idle` | nobody touches anything | both |
| `count:N` | the digit for N, from 1 to 10 (`0` is the key for ten) | both |
| `party` | eight friends met quickly, so the audio engine starts a party by its animals rule; shots of the line, the turns and a letter key | stage |
| `goodnight` | the parent combo held, dusk with one friend called, goodnight, the fade, black, then a key that wakes the night page | stage |
| `dawn` | goodnight, then the combo again from the woken night page, through the dawn | stage |
| `show` | nobody at the keys until the friends put on their show, a minute of it, then C | stage |
| `nap` | nobody at the keys through the show's end, the sunset, goodnight and black, then C, through the dawn | stage |

`python tools/art/filmstrip.py --help` lists them too. A key is its evdev name without `KEY_` (`C`, `3`, `SPACE`, `F8`). `--mode classic|stage` overrides the mode in the config, `--config` picks the config (default: `config.toml`), `--size` sets the frame size (default `1280x720`), `--out` the folder (default `work/strips`) and `--src` the source tree to run.

Each scenario writes `<scenario>.png`, a contact sheet, and `<scenario>.json`, with per-frame motion and brightness, the sounds that would have played and the time the screen took to settle; colons in the name become hyphens. In stage mode the JSON also has every cue, the phase, the party and who was on the page at each shot, when a party started and when the page was empty again.

The `party` strip plays whatever track the config picks, a file in `music/` first, so strips from two machines can dance differently. Its beats run on the virtual clock, not on the mixer.

To check that a change leaves the classic app alone, film it with `--mode classic` and with `--config config.legacy.toml` before the change and again after it, then compare each pair of folders file by file.

## Stills

`capture.py` renders engine scenarios and sprite boards to PNGs in a headless process. With no choice it renders every classic scenario; `--scenario NAME` (repeatable) picks some of `walk`, `hop`, `crossing`, `peekaboo`, `fireworks`, `party`, `count`, `letters` and `eyes`, `--strip ANIMAL` a pose board, `--pip` the frog, and `--all` every classic scenario, the frog and every board.

`--stage` writes stills of the stage, built and stepped through `lilypad.stage.runtime`: `stage-<light>-<moment>.png` for the lights `day` and `moon` (`stage.light`) and the moments `rest`, `friend`, `peek`, `ducklings`, `party`, `mid-dusk`, `goodnight` and `night` (the woken night page). `--all` leaves them out.

```powershell
python tools/art/capture.py --all --out work/capture
python tools/art/capture.py --stage --out work/capture-stage
```

`--size` is `1920x1080` (default) or `1280x720`, `--out` defaults to `work/capture`, `--config` and `--src` pick the config and source tree, and `--art-dir`, `--world-override` and `--pip-override` try other art (the last two on the classic scenarios).

## Bench

`python -m lilypad.bench` replays a scene on a fixed-step clock and prints frame times and memory as JSON. The config's mode decides which scenes it has, and `--mode classic|stage` overrides it.

| Mode | `--scenario` | What it replays |
|---|---|---|
| classic | `heavy` (default), `party`, `parade`, `idle` | the pond |
| stage | `busy` (default) | new friends, peekaboo repeats, palm slaps of six keys, ten ducklings, Space and arrows, every 20 s |
| stage | `party` | friends met, then a party with no beat clock |
| stage | `evening` | the parent combo, 60 s of dusk, goodnight and the fade to black |
| stage | `show` | nobody at the keys: small friends crossing, others looking in |

```powershell
python -m lilypad.bench --mode classic --scenario heavy
python -m lilypad.bench --mode stage --scenario evening --json work/bench-evening.json
```

`--seconds` (default 20) is the length of game time measured; `evening` has its own length, about 80 s. `--size`, `--config` and `--json` set the frame size, config and report file, and `--display` uses a real screen (and, for the stage, real sound). A stage report adds the maximum frame time, `phase_frame_ms` by phase (`fade` is the six-second fade) and `picture_bytes`, the pictures the stage holds. Its lights go to the mock keyboard.

## Pack the stage kit

`stage_pack.py` packs the painted cast again at about twice the size into `src/lilypad/assets/stage`, from the same registered masters as the painted kit. `HEIGHTS` sets the exceptions to the standard 700 px canvas (giraffe 900, brachiosaurus 800, Pip 480), and no master is upscaled.

```powershell
python tools/art/stage_pack.py
python tools/art/stage_pack.py --masters work/stage2/spliced --root src/lilypad/assets/stage --sheets work/prod/sheets
```

Those are the default paths. `--sheets` holds the pose sheets for creatures repainted after the masters were saved. Rerunning writes the same bytes.

`stage_pack.py` calls `stage_eyes.py` on the scaled frames before they are encoded, and notes each touch-up in CREDITS. It paints the far eyelid on the blink frame of the bear and the lion, whose painted blink leaves that eye open, and of the alligator, whose far lid was cramped around a speck of light (`FAR_EYES`). It also makes see-through the white sliver between the lion's front legs, which the background removal missed in idle and blink (`GAPS`). Both tables are in pixels of the packed frames: if `HEIGHTS`, `HEIGHT` or `WIDTH` changes the size of a frame with a row, the pack stops with an error until the row is measured again. `MEND` lists the `step` frames that show a flat cut where two paintings were joined; the pack lays the whole panel back over the cut.

`stage_page.py` packs the page: the day and night plates, the grassy bank, three daisies and the duckling, from masters in the git-ignored `work/toddler/`. It writes the manifest's `[page]` and `[props]` tables and their CREDITS rows, places the bank's lip, deepens the bank's face below the lit lip (`SHADE_*`) so that the cream word stands out on it, and writes the same bytes each time it is rerun.

```powershell
python tools/art/stage_page.py --src work/toddler --root src/lilypad/assets/stage
```
