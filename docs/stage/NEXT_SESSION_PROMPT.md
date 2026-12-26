# Prompt for the next session

Paste everything in the block as the first message of a fresh conversation in
`C:\Github_Repos\project_lily_pad`.

```
ultracode. Continue the Lily Pad toddler redesign and finish it in this session. Use workflows with
background workers for the building and the checking; you are the orchestrator.

Working directory: C:\Github_Repos\project_lily_pad. Branch: explore/toddler-first-redesign (draft PR #8
into main, https://github.com/Glytchedup/project_lily_pad/pull/8). Read docs/HANDOVER.md and
docs/stage/SPEC-16-idle-ladder.md in full before anything else; SPEC-16 is the contract for this work.

THE STORY SO FAR
1. I asked for a first-principles redesign of the keyboard toy for my 20-month-old daughter: maximum
   clarity, hierarchy and polish, a complete working build, on a new exploratory branch, with up to $15
   for sprites and sounds.
2. You built "the stage": one key brings one friend up in front of the sun, prints its name once, says
   it once, plays its sound, then is quiet. Same key again is peekaboo, digits count ducklings, a palm
   slap gets one soft answer, eight different animals earn a party. The old busy pond is still there as
   "classic" and is byte-identical. It is all checked (7314 tests on Windows, 7224 on Linux, a
   30-minute soak, two outside reviews) and pushed. $1.48 of the $15 is spent.
3. I tried it and asked for changes. These are what you build now:
   a. It must never stop responding. After 5 minutes with no keys, switch to a fun, screensaver-like
      show that reminds her the animals are here. After another 5 minutes with no keys, play night
      night (the sunset, "night night", then dark) in place of the old black screen. Any key always
      wakes it and goes straight back to active play, and that key must do its normal thing.
   b. The stage and the old running-animals pond should shuffle automatically. Change over behind the
      dark screen so nobody sees it happen.
   c. Keep the running animals in the rotation where it makes the most sense: as the pond's own turn,
      and as small friends crossing the page in the stage's screensaver show.
   d. Use some of the remaining money to make one aspect amazing. The agreed target: every friend gets
      its own real-sounding call (today's synthetic moo is heard as an owl by a listening model, and
      several animals share one sound), then one gentle lullaby under the sunset.

WHAT IS ALREADY SETTLED (do not redo or re-argue)
- A "nap" (nobody at the keys) is woken by any key. A "bedtime" I ask for with both Shifts + Enter
  keeps its lock for rest_minutes. The automatic play limit (wind_down_minutes) is off by default.
- The stage's only darkness is the night; it stops reading display.sleep_timeout. Both idle times are
  settings, so a film strip or I can run the whole ladder in under a minute.
- The change-over happens inside one process when the screen goes black. Keep the display, the
  keyboard grab, the lighting device and the play card's stats; swap only the engine, the audio and
  the lighting wrapper. The memory spike is done: about 315 MB steady at 1080p, no growth. Leave the
  pond's caches loaded.
- Sounds are made on the ledgered OpenRouter route (seed-audio for calls, Lyria for the lullaby,
  gemini-4-neon to listen and judge). Recipes, prompts that worked and the helper scripts are in the
  handover and docs/stage/handover/. Ask me before using any other paid account.
- The settings and the shuffle mode name are already in config.py, read by nothing yet.

WHAT TO DO, IN ORDER (details and the file-ownership table are in docs/HANDOVER.md, "Next step")
1. Flip the parked defaults (the patch for config.toml and wind_down_minutes = 0).
2. Run four builders at once on separate files: flow (the idle ladder, the show, the lights), art
   (small walking pictures), rotation (taking turns in __main__), sound (recorded calls with the
   synthetic one as fallback, and the lullaby).
3. While they run, generate and pick the 30 calls and the lullaby yourself. Keep them gentle: nothing
   that could frighten a two-year-old. Plan on $2 to $4; the cap is the $15 total.
4. Check adversarially (three checkers, then a Codex review), fix, and repeat until a round finds
   nothing major.
5. Update the docs and PR #8's description.
6. Run every gate on the final tree: both full test suites, both smoke tests, the classic and legacy
   byte-identical compare, the 30-minute soak, the frame-time bench.
7. Film the show and the nap, send me a before/after sheet, start the app in a window on this computer
   so I can play with it and listen to the sounds, push to PR #8, and give me a short report.

RULES
- Lead with the next action, number the steps, say which step you are on, keep lists short.
- You may push this branch to PR #8. Do not merge to main and do not touch the Raspberry Pi.
- Never send my daughter's pictures or any personal detail to an outside service.
- Tell me plainly what was not verified: nothing has run on the Pi, and nobody has heard the mix.
- In your report, tell me that the goodnight gesture still locks, and how to turn each new thing off.
```
