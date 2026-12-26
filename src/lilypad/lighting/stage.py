"""Keyboard lights for the stage: a steady dim cream, a coral key where she presses.

A pressed key glows and fades, the friend's key stays warm while the friend is up (more softly
while the friend is only in the idle show), and the board goes amber at dusk and dark at
goodnight. At a party the whole board breathes with the music, a little and slowly. Nothing
moves across the keys, and apart from a key lighting up under a press, every
change is a slow one.
"""

from __future__ import annotations

from .base import LightingEngine, blank_grid
from .keymap import COLS, KEY_MATRIX, ROWS

CREAM = (70, 60, 44)
AMBER = (48, 28, 6)
OFF = (0, 0, 0)
CORAL = (184, 106, 86)              # #F08A70, calmed
FRIEND = (132, 96, 54)
PULSE = (24, 11, 20)                # what the swell of the music at a party adds, at the most

PRESS_FADE_SECONDS = 1.2
FRIEND_FADE_SECONDS = 0.8           # the friend's key warms and cools this slowly
WAKE_SECONDS = 0.8                  # the board comes up from dark after sleep
DUSK_SECONDS = 60.0
GOODNIGHT_SECONDS = 18.0            # as long as the picture takes to go black
TURN_SECONDS = 1.0                  # into a new day, or the night page
SHOW_TINT = 0.6                     # of the friend's tint: the key of a friend in the idle show
DIM = 0.5                           # a press after the day is over
BEDTIME_SECONDS = 4.0               # a glow brighter than goodnight allows comes down this slowly
OVER_TINT = 0.25                    # what a press then adds, at least, to the friend's own key
LONGEST_STEP = 0.05                 # a frame that took longer does not hurry the friend's tint
PULSE_SPEED = 4.0                   # of a whole swell a second: a jump in the beat stays soft

#: phase: (resting colour, seconds to get there, strength of the friend's tint, seconds to that)
PHASES = {
    "day": (CREAM, TURN_SECONDS, 1.0, TURN_SECONDS),
    "dusk": (AMBER, DUSK_SECONDS, DIM, TURN_SECONDS),
    "goodnight": (OFF, GOODNIGHT_SECONDS, 0.0, GOODNIGHT_SECONDS),
    "night": (AMBER, TURN_SECONDS, DIM, TURN_SECONDS),
}

#: What a full tint and a full press add to the resting colour.
_FRIEND_LIFT = tuple(f - c for f, c in zip(FRIEND, CREAM))
_PRESS_LIFT = tuple(p - c for p, c in zip(CORAL, CREAM))


def _part(elapsed: float, seconds: float) -> float:
    return max(0.0, min(1.0, elapsed / seconds))


class StageLighting(LightingEngine):
    def __init__(self, backend, fps: int = 30, brightness: float = 0.9) -> None:
        super().__init__(backend, fps=fps, brightness=brightness, mirror_animals=False)
        self._phase = "day"
        self._phase_since = float("-inf")
        self._from = (*CREAM, 1.0)          # resting colour and tint strength at that change
        self._glows: dict[tuple[int, int], list] = {}       # cell: [pressed at, brightest colour]
        self._warm: dict[tuple[int, int], float] = {}       # cell: share of the friend's tint
        self._followed_at: float | None = None
        self._pulse = 0.0                   # share of the party's swell
        self._sent = self._at_bedtime = blank_grid()     # last sent, and when goodnight began
        self._waking = False
        self._woke_at = float("-inf")

    def follow(self, cues, engine, now: float) -> None:
        """The cues of this frame, with the stage they came from (``friend_key``, ``show_key``,
        ``phase``)."""
        phase = engine.phase
        if phase != self._phase and phase in PHASES:
            self._from = self._ambient(now)
            self._phase, self._phase_since = phase, now
            self._at_bedtime = self._sent

        passed = 0.0 if self._followed_at is None else now - self._followed_at
        self._followed_at = now
        passed = max(0.0, min(LONGEST_STEP, passed))
        swell, most = getattr(engine, "dance_pulse", 0.0), PULSE_SPEED * passed
        self._pulse += max(-most, min(most, swell - self._pulse))
        step = passed / FRIEND_FADE_SECONDS
        warmest = 1.0
        if (friend := KEY_MATRIX.get(engine.friend_key)) is None:
            friend, warmest = KEY_MATRIX.get(engine.show_key), SHOW_TINT
        if friend is not None:
            self._warm.setdefault(friend, 0.0)
        for cell, share in list(self._warm.items()):
            goal = warmest if cell == friend else 0.0
            share = min(goal, share + step) if share < goal else max(goal, share - step)
            if share > 0.0 or cell == friend:
                self._warm[cell] = share
            else:
                del self._warm[cell]

    def key_pressed(self, name: str, now: float) -> None:
        """Every raw key-down, modifiers and unmapped keys included."""
        if (cell := KEY_MATRIX.get(name)) is not None:
            # The colour is settled at the first frame, once this frame's phase has been heard.
            self._glows[cell] = [now, None]

    def set_mash(self, on: bool) -> None:
        """Never: the page has no strobe."""

    def set_sleep(self, on: bool) -> None:
        if on == self._sleep:
            return
        super().set_sleep(on)
        if on:
            self._glows.clear()
            self._warm.clear()
            self._pulse = 0.0
            self._sent = self._at_bedtime = blank_grid()
            self._phase_since = float("-inf")     # a change in the dark is over at once
        else:
            self._waking = True

    def _ambient(self, now: float) -> tuple[float, float, float, float]:
        """Resting red, green, blue and the tint's strength, part way into this phase."""
        colour, seconds, strength, tint_seconds = PHASES[self._phase]
        since = now - self._phase_since
        part, tint_part = _part(since, seconds), _part(since, tint_seconds)
        *was, was_strength = self._from
        return (*(a + (b - a) * part for a, b in zip(was, colour)),
                was_strength + (strength - was_strength) * tint_part)

    def _fresh(self, full, tinted) -> list[float]:
        """What a press lights a key to, before goodnight takes its share."""
        if self._phase == "day":
            return list(CORAL)
        return [max(value + lift * DIM, coral * DIM, warm + lift * OVER_TINT)
                for value, lift, coral, warm in zip(full, _PRESS_LIFT, CORAL, tinted)]

    def _fading(self, lit, full, now: float) -> list[float]:
        """At goodnight the lift above the resting board shrinks with the fade still to come, so
        that no key is bright when the screen goes black."""
        if self._phase != "goodnight":
            return list(lit)
        left = 1.0 - _part(now - self._phase_since, GOODNIGHT_SECONDS)
        return [value + (level - value) * left for level, value in zip(lit, full)]

    def _peak(self, cell: tuple[int, int], full, tinted, now: float) -> list[float]:
        """How bright a key pressed just now gets: never less than it already is."""
        glow = self._fading(self._fresh(full, tinted), full, now)
        return [max(pair) for pair in zip(glow, self._sent[cell[0]][cell[1]])]

    def _ceiling(self, cell: tuple[int, int], full, tinted, now: float) -> list[float]:
        """The most a pressed key may show at goodnight, however fast it is hit again. A key
        that was brighter when goodnight began comes down to it, so nothing drops at once."""
        extra = 1.0 - _part(now - self._phase_since, BEDTIME_SECONDS)
        most = [lit + max(0.0, was - lit) * extra for lit, was in
                zip(self._fresh(full, tinted), self._at_bedtime[cell[0]][cell[1]])]
        return self._fading(most, full, now)

    def render(self, now: float):
        """This frame's 6 x 22 grid."""
        if self._waking:
            self._waking, self._woke_at = False, now
        up = _part(now - self._woke_at, WAKE_SECONDS)
        *full, strength = self._ambient(now)
        rest = [(value + lift * self._pulse) * up for value, lift in zip(full, PULSE)]
        plain = tuple(round(value) for value in rest)
        grid = [[plain] * COLS for _ in range(ROWS)]

        self._glows = {cell: glow for cell, glow in self._glows.items()
                       if now - glow[0] < PRESS_FADE_SECONDS}
        for cell in self._warm.keys() | self._glows.keys():
            tint = strength * self._warm.get(cell, 0.0)
            colour = [value + lift * tint for value, lift in zip(rest, _FRIEND_LIFT)]
            if (glow := self._glows.get(cell)) is not None:
                if glow[1] is None:
                    glow[1] = self._peak(cell, full, colour, now)
                left = 1.0 - _part(now - glow[0], PRESS_FADE_SECONDS)
                lit = [value + (peak - value) * left for value, peak in zip(rest, glow[1])]
                if self._phase == "goodnight":
                    lit = [min(pair) for pair in zip(lit, self._ceiling(cell, full, colour, now))]
                # The brighter of the two: a glow and a tint never fade on top of each other.
                colour = [max(pair) for pair in zip(colour, lit)]
            grid[cell[0]][cell[1]] = tuple(round(value) for value in colour)
        self._sent = grid
        return grid

    def tick(self, now: float) -> None:
        if self._sleep or now - self._last_frame < self.frame_interval:
            return
        self._last_frame = now
        self.backend.apply(self.render(now))
