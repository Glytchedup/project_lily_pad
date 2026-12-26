# SPEC 16: the idle ladder, the show, and taking turns (Dave, 2026-12-25)

This section is the contract for the idle ladder, the show and taking turns. It is built. It adds to SPEC
sections 1 to 15 (`docs/stage/SPEC.md`);
where the two disagree, this section wins.

## 16.0 What Dave asked for, in his words

- "what happens when it goes night night? why does it stop working?"
- "after 5 minutes we should shift to a fun 'screensavery' mode that reminds her that the animals
  are here.... and after another 5 minutes of no keys we should play night night - 'taking over'
  for the old black screen mode... hitting a key should always wake it up and go back to active
  play mode."
- "I'd like it if the modes shuffled automatically", and "I'd like the running animal mode (or
  some form of that) to still be part of the rotation where it makes the most sense."
- The stage and the pond change over behind a dark screen (his choice from the options offered).

## 16.1 Settings

Already in `src/lilypad/config.py` (`StageConfig`, `ExperienceConfig`) and `config.toml`; read
them there. New: `stage.attract_minutes` (A, 5), `stage.night_minutes` (N, 5),
`stage.attract_calls`, `stage.lullaby`, `experience.mode = "shuffle"`. Changed default:
`stage.wind_down_minutes` is 0. `runtime.is_stage(cfg)` is true for `stage` and `shuffle`;
`runtime.rotates(cfg)` is true for `shuffle`.

The stage no longer reads `display.sleep_timeout`: a night is the stage's only darkness.

## 16.2 Words

- **idle**: seconds since the last raw key-down (`engine.last_action_time`). While a party plays
  the idle clock stands still; the party's end restarts it (`end_party` already does).
- **nap**: an evening that began because nobody was at the keys. Any raw key-down ends it.
- **bedtime**: an evening the parent's goodnight combo asked for, or `wind_down_minutes` brought.
  A bedtime behaves exactly as every evening does in SPEC 1 to 15: sleepy friends at dusk, keys
  only acknowledge in goodnight and night, the night page shows for 20 s after a key, and a new
  day comes after `rest_minutes` of dark or the combo.

## 16.3 The ladder (by day, with no party and no bedtime)

| Rung | When | The page | Sound | Keyboard lights | A raw key-down |
|---|---|---|---|---|---|
| rest | idle < A | as today | as today | as today | acts as today |
| show | A <= idle < A + N | the idle show (16.5) | no narrator; with `attract_calls`, one friend's own sound at gain 0.35, at most one in 45 s | the key of the friend on show glows softly, nothing else | the show's figures drop behind the bank within `DROP_SECONDS`, and that same press acts through the normal path (`press.py`, `may_replace`, `take_stage`) |
| sunset | idle >= A + N | the show's figures drop, then dusk exactly as today (60 s) | `Cue("lullaby")` on dusk's first frame | as dusk today | a new day at once (`Night._new_day`: the light climbs from where it was, as dawn does today), `Cue("lullaby", name="stop")`, and that same press acts as by day |
| goodnight | dusk done | as today: the sleeper, "night night" on the bank, the fade | the `night/<name>` line as today; the lullaby goes on | as today | as for sunset |
| dark | fade done | black; `engine.asleep` | silence | dark | a new day, and that same press acts |

A = 0 means no show (the sunset then comes at N). N = 0 means no nap: the page stays lit.

## 16.4 Rules

1. A nap's key is any raw key-down, a lone Shift included: `StageEngine.wake` is where a nap
   ends, because the main loop calls it for every raw key-down before the mapper sees the key.
2. The press that ends a nap, or the show, is never lost and never doubled: one friend rises,
   with its name and its sound, exactly as by day. A palm slap still gets its one thud.
3. The show is not a subject. `may_replace` never waits for it, `subjects()` never lists it, and
   it is not counted as a friend met (`on_animal` is not called, the party count does not move).
4. The show runs only by day with no party. A party that starts ends the show.
5. A bedtime begun during the show or during a nap is a bedtime (the combo's own key-downs end
   the nap first; the hold then asks for bedtime).
6. A night that is dark is `engine.asleep`. Nothing else is: there is no other screen sleep on
   the stage.
7. `Night.new_days` rises for every new day, a nap's included, so the party count starts afresh
   as it does today. The show alone changes nothing about parties.
8. `Cue("lullaby")` is emitted when any dusk begins (nap or bedtime) and `stage.lullaby` is on.
   `Cue("lullaby", name="stop")` is emitted on every new day and when the screen goes black.
9. Both idle times are settings so that a filmstrip, the soak and Dave can run the whole ladder
   in under a minute. Time still comes only from `now` and `dt`.
10. Every rule in CLAUDE.md's "The stage" still holds: time and chance from `now`, `dt` and the
    seeded `rng`; nothing scales, decodes or renders text after startup; classic frames stay
    byte-identical and `effects/engine.py` is not edited.

## 16.5 The idle show

Purpose: tell a child across the room that the friends are still here. It is calm: one thing to
look at at a time, slow, mostly silent. It is the stage's own form of the pond's running animals.

- **Crossers.** A small friend crosses the page along the far side of the bank's crest, feet in
  the grass (drawn before the bank), in the direction its picture faces. Beside the bank, where its
  edge falls to the water, the way goes on along the painted far shore. Its idle and step
  pictures alternate at its footfalls; a hopper hops, a flyer crosses the sky above the bank.
  The next sets out when the one before is about two thirds across, so two at most are in view.
- **Peekers.** Every few crossings one friend rises at full size in front of the sun, as if its
  key had been pressed: its word shows on the bank, the narrator stays silent, and with
  `attract_calls` it gives its own sound softly. It stays about 5 s and sinks. The four busts
  (cow, duck, pig, sheep), the swimmers and any friend with no small pictures only ever peek.
- **Order.** A seeded shuffle of the whole cast, friends met this session first.
- **A key.** Every show figure drops behind the bank within `DROP_SECONDS`. If the key is that of the
  friend looking in, the same figure drops out of sight and comes up again as the pressed friend.
- **Lily and Pip** keep their own small rest moves.

The builder films it (`tools/art/filmstrip.py`) and looks at the frames before calling it done.

## 16.6 Taking turns (`experience.mode = "shuffle"`)

- The app starts on the stage. Each time the current experience has gone dark with nobody at
  the keys, the app changes over behind the black screen and puts the new experience straight
  to sleep. The waking key lands on the new one, which is already built.
- Gone dark means: on the stage, `engine.day_over` (dark after a nap; a bedtime's night keeps
  the stage); in the pond, `engine.asleep`.
- Kept across a change: the display, the input backend (the keyboard grab is never released),
  the lighting backend (the device stays open; only the wrapper changes), `PlayStats` and its
  `ComboFilter`, the key mapper, the escape hatch. A stage also hands the next one its source of
  chance, the friends met and the last friend.
- Keys go unread during a build. Afterwards a key still down acts, and lost taps wake the toy. A
  goodnight combo pressed during a build must be let go and pressed again.
- A change that fails is logged; the app builds the experience it had again and stops taking
  turns for this run. If that fails too it raises, and systemd restarts the service.
- Memory: the pond's caches stay loaded between turns. Measured on Linux at 1920x1080 with
  `docs/stage/handover/spike.py`:
  resident memory levels after the first full cycle and stays there: about 340 MB on the stage's turns
  and 320 MB on the pond's, with the show's small pictures and the recorded calls loaded.
- A change waits until the screen has been dark for 5 s (`rotation.DARK_FIRST`), so a child who comes
  straight back is answered at once and not after a build.

## 16.7 Contracts between the builders' modules

| Provided by | Name | Meaning |
|---|---|---|
| flow | `StageEngine.day_over -> bool` | the screen is dark after a nap; a key will start a new day |
| flow | `StageEngine.start_dark(now)` | put a freshly built stage straight into a nap's dark night |
| flow | `StageEngine.idle_show` | the show object; `StageEngine.attract` stays `None` |
| flow | `StageEngine.show_key -> str or None` | the key of the friend the show brought on last, for the lights |
| flow | `Cue("voice", name=..., gain=0.35)` | a show friend's soft call |
| flow | `Cue("lullaby")`, `Cue("lullaby", name="stop")` | rule 8 |
| art | `StageArt.small(name, pose) -> Surface or None` | a friend's small picture; `pose` is `"idle"` or `"step"`; `None` if it has none |
| art | `StageArt.small_names -> frozenset[str]` | friends that have small pictures |
| art | every small picture | faces right, is trimmed to its ink (its bottom row is its feet), and a friend's two poses are the same size |
| sound | `calls/<friend>` in the voice kit | the friend's recorded call; the synth cue in `ANIMAL_VOICES` is the fallback |
| sound | `StageAudio.voice_seconds(name)` | the length of whichever sound will play |

Files that code must work without:
`src/lilypad/assets/voice/calls/<friend>.ogg` (30 friends) and
`src/lilypad/assets/voice/night/lullaby.ogg` (about 80 s, streamed, never decoded whole).
