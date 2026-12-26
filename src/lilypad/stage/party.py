"""The dance party: the friends met so far take turns while the music plays.

The audio engine says when it starts and ends. Friends come on without a word, sway in time,
and Pip, Lily and the daisies dance along. Beats and bars are read from the track's
``BeatClock``, which the audio engine advances; until there is one, a beat is half a second
counted from the start.

With a dance line (``[stage] party_dancers``) those turns are solos in front of it, with a while
between them for the line alone, and petals fall. Without one there is a friend up all the time.
"""

from __future__ import annotations

import math

from ..effects.animals import ANIMAL_LETTERS
from ..lighting.keymap import KEY_MATRIX
from . import cast
from .danceline import FINALE_SECONDS, JUMP, JUMP_AFTER, JUMP_SECONDS, JUMPS, DanceLine
from .petals import Petals

FIRST_FRIEND = 1.5          # the rotation's first friend, after the start at the soonest
LINE_SECONDS = 2.4          # the "party_start" clip (2.3 s) and a breath: nothing is said over it
LINE_WITHIN = 4.0           # of the start: an announcement later than this is not made at all
LATE_FRAME = 0.5            # the most one frame takes off that: a stall is not waiting
SWAP_BEATS = 8
OPENING_BEATS = 16          # the line comes in and dances this long before the first solo
PULSE_BEATS = 2             # from one swell of the keyboard's lights to the next
FREE_BEAT = 0.5             # seconds, while there is no beat clock
BAR_BEATS = 4
SWAY = 0.01                 # of the screen's height, either side; out and back in two beats
SWAY_SPEED = 0.12           # screen heights a second at most, so a change of clock cannot jerk
HOP, HOP_OF_BEAT = 0.03, 0.8
LILY_BARS = ("cheer", "sit")
DAISIES_A_BAR = (1, 2)
_EPSILON = 1e-9
_KEYS = sorted(KEY_MATRIX)
#: The key that brings each friend: its letter, or else its function key.
KEY_OF = {name: key for keys in (cast.DINOSAUR_KEYS, ANIMAL_LETTERS)
          for key, name in keys.items()}


class PartyShow:
    def __init__(self, engine, dancers: int) -> None:
        self._engine = engine
        self._dancing = dancers > 0             # there is a dance line, and all that goes with it
        self.line = DanceLine(engine, dancers)
        self.petals = Petals(engine.art, engine.rng)
        self._position = 0.0                    # beats since the start of the party
        self._danced_at: float | None = None
        self._bows: list[float] = []            # when Pip still has to jump with the line
        self.active = False
        self.clock = None
        self._line_due = False                  # the party is still to be announced
        self._line_until = float("-inf")        # the announcement is sounding until then

    @property
    def line_pending(self) -> bool:
        """The announcement is still to come, or sounding."""
        return self.active and (self._line_due or self._now < self._line_until)

    def announcing(self, now: float) -> bool:
        """The announcement is sounding: nothing may be said over it, or cut it."""
        return self.active and now < self._line_until

    def start(self, now: float, clock) -> None:
        self.active = True
        self.set_clock(clock)
        if self._dancing:
            self.line.start()
            self._bows.clear()
        self._started = self._now = now
        self._index = self._bar = -1            # the clock's last beat and bar
        self._rebase = False
        self._beats = 0                         # beats heard since the start, over any clock
        self._position = 0.0                    # the same, with the part of a beat
        self._bars = 0
        self._turn = 0                          # next in ``friends_met``
        self._due: float | None = None          # the next swap, in beats; None before the first
        self._new_turn = False                  # ``_due`` is to be counted from this frame
        self._first_at = now + FIRST_FRIEND
        self._line_due, self._line_until = True, float("-inf")
        self._line_by = now + LINE_WITHIN
        #: Who is dancing. A friend already up, such as the one that earned the party, joins in.
        self._friend = self._engine.friend_up

    def set_clock(self, clock) -> None:
        self.clock = clock
        self._rebase = True

    def end(self, now: float) -> None:
        if not self.active:
            return
        self.active, self.clock, self._friend = False, None, None
        self._engine.companions.pip_pose("idle", now)
        self._engine.companions.lily_pose("tummy", now)
        self._engine.clear_page(now)            # first: it hushes whatever is being said
        cut_short = self._engine.party_cut_short()
        if not cut_short:
            self._engine.say("praise/party_end", now)
        if self._dancing:
            self._bow(now, bow=not cut_short and not self._engine.night.party_blocked)

    def _bow(self, now: float, *, bow: bool) -> None:
        """The line jumps together, Pip with it, while Lily waves. Or it only leaves."""
        if not bow or not self.line.names:
            self.line.leave()
            return
        self.line.end(now)
        self._bows = [now + JUMP_AFTER + i * JUMP_SECONDS for i in range(JUMPS)]
        self._engine.companions.lily_pose("wave", now + FINALE_SECONDS)

    def toss(self, key: str, now: float) -> None:
        """A key that brings nobody, during the party: flowers."""
        if self._dancing and self.active:
            self.petals.toss(key, now)

    def clear(self) -> None:
        """Off the page at once (the screen is going black)."""
        self.line.clear()
        self.petals.clear()
        self._bows.clear()

    @property
    def pulse(self) -> float:
        """0 to 1 and back every ``PULSE_BEATS``, while the line dances to a beat."""
        if not (self.active and self._dancing and self._index >= 0):
            return 0.0
        return 0.5 - 0.5 * math.cos(2 * math.pi * self._position / PULSE_BEATS)

    def dance(self, now: float) -> None:
        """Once a frame, party or not: the line, which bows after the music, and the petals."""
        elapsed = 0.0 if self._danced_at is None else max(0.0, now - self._danced_at)
        self._danced_at = now
        self.petals.update(now, more=self.active and self._dancing)
        if not self.line.active:
            return
        if not self.active and self._engine.phase != "day":
            self.line.leave()
        self.line.update(now, elapsed, self._position)
        if not self.line.finale:
            self._bows.clear()
        elif self._bows and now >= self._bows[0]:
            self._bows.pop(0)
            self._engine.companions.hop(now, JUMP, JUMP_SECONDS)

    def act(self, name: str, key: str, now: float) -> bool:
        """A friend's key during the party. False: treat it as at any other time."""
        engine = self._engine
        if not self.active:
            return False
        up = engine.friend_up
        if up is not None and up.name == name:
            self._friend, self._new_turn = up, True     # no swap on top of its peekaboo
            return False
        if engine.may_replace(now):
            self._bring(name, key, now, asked=True)
            self._new_turn = True
        return True

    def _bring(self, name: str, key: str, now: float, *, asked: bool) -> None:
        """``asked`` by a press: named, unless the announcement is sounding."""
        announcing = self.announcing(now)
        self._friend = self._engine.bring(name, key, now, speaks=asked and not announcing,
                                          calls=False, met=asked)
        if announcing:
            self._friend.speaking_until(self._line_until)

    def update(self, now: float) -> None:
        """Once a frame while ``active``, before the friend is updated."""
        elapsed, self._now = now - self._now, now
        self._line_by += max(0.0, elapsed - LATE_FRAME)
        self._follow_beat(now)
        self._hold_poses(now)
        if self._new_turn:
            self._due, self._new_turn = self._position + SWAP_BEATS, False
        if self._friend is not None and self._friend.leaving:
            self._friend = None
        called_off = self._say_line(now)
        if not self._engine.counting.active and not called_off:
            self._rotate(now)
        if self._friend is not None:
            self._friend.keep(now)
            self._swing(elapsed)

    # ------------------------------------------------------------------ the beat

    def _follow_beat(self, now: float) -> None:
        clock = self.clock
        if clock is None:
            beats = (now - self._started) / FREE_BEAT + _EPSILON
            index = math.floor(beats)
            phase, left, bar = beats - index, (index + 1 - beats) * FREE_BEAT, index // BAR_BEATS
        else:
            index, phase = clock.beat_index, clock.beat_phase
            left, bar = clock.time_to_next_beat, clock.bar
        if self._rebase and self._index >= 0:
            # Another clock counts from somewhere else. The beat and bar it is in are new.
            self._index, self._bar = max(-1, index - 1), max(-1, bar - 1)
        self._rebase = False
        # The marks only rise: a clock resynced to the track can step back over a line it
        # has crossed, and that line must not count again.
        new_beat, new_bar = index > self._index, bar > self._bar
        if new_beat:
            self._beats += index - self._index
            self._index = index
        self._bar = max(self._bar, bar)
        self._position = self._beats + (phase if index == self._index >= 0 else 0.0)
        if new_bar:
            self._bars += 1
            self._open_daisies(now)
        if new_beat:
            self._engine.companions.hop(now, HOP, left * HOP_OF_BEAT)
            if self._dancing and self._friend is not None:
                self._friend.dip(now)

    def _hold_poses(self, now: float) -> None:
        """Pip's and Lily's part in the dance, around a wave or a slap's happy face."""
        companions = self._engine.companions
        lily = LILY_BARS[(self._bars - 1) % len(LILY_BARS)] if self._bars else "tummy"
        for showing, wanted, show in ((companions.pip_asked, "cheer", companions.pip_pose),
                                      (companions.lily_asked, lily, companions.lily_pose)):
            pose, until = showing
            if now >= until or (until == math.inf and pose != wanted):
                show(wanted, math.inf)

    def _open_daisies(self, now: float) -> None:
        daisies, rng = self._engine.daisies, self._engine.rng
        folded = [key for key in _KEYS if not daisies.is_open(key)]     # the child's are hers
        for key in rng.sample(folded, rng.randint(*DAISIES_A_BAR)):
            daisies.press(key, now)

    def _swing(self, elapsed: float) -> None:
        h = self._engine.layout.h
        target = SWAY * h * math.sin(math.pi * self._position) if self._index >= 0 else 0.0
        step = SWAY_SPEED * h * max(0.0, elapsed)
        self._friend.sway += max(-step, min(step, target - self._friend.sway))

    # -------------------------------------------------------------- whose turn

    def _say_line(self, now: float) -> bool:
        """Announce the party, once whoever is up has said everything, or not at all.

        True on the frame the line is dropped because no party may start any more: the audio
        calls this one off within the frame, so nobody new comes on for it."""
        called_off = self._line_due and self._engine.night.party_blocked
        if called_off or now > self._line_by:
            self._line_due = False
        up = self._friend
        if (not self._line_due or self._engine.counting.active
                or (up is not None and (up.busy(now) or up.ducked))):
            return called_off
        self._line_due, self._line_until = False, now + LINE_SECONDS
        self._engine.say("praise/party_start", now)
        if (up := self._engine.friend_up) is not None:      # on her way down she can come back
            up.speaking_until(self._line_until)
        return False

    def _rotate(self, now: float) -> None:
        up = self._friend
        if self._line_due or (up is not None and up.busy(now)):
            return                              # a new friend would hush what is being said
        if self._engine.night.party_blocked and self._engine.party_opening():
            return                              # the audio calls this one off: nobody new
        if not self._engine.may_replace(now):
            return
        if self._due is None:
            if now < self._first_at - _EPSILON:
                return
        elif self._position < self._due - _EPSILON:
            return
        met = self._engine.friends_met
        if not met:
            return
        opening = self._due is None
        on_time = not opening and self._position - self._due < 1.0
        if self._dancing and (opening or up is not None):
            # The line has the page to itself for a while.
            if up is not None:
                up.leave(now)
            if not opening:
                self.line.move_up()
            self._due = ((self._due if on_time else self._position)
                         + (OPENING_BEATS if opening else SWAP_BEATS))
            return
        if self._dancing and (name := self.line.centre()) is not None:
            self._due = (self._due if on_time else self._position) + SWAP_BEATS
            self._bring(name, KEY_OF[name], now, asked=False)
            return
        turn = self._turn % len(met)
        if len(met) > 1 and up is not None and met[turn] == up.name:
            turn = (turn + 1) % len(met)        # already up: on to the next
        name, self._turn = met[turn], turn + 1
        # Counted from the beat this turn was due on, or a frame's lateness would add up.
        self._due = (self._due if on_time else self._position) + SWAP_BEATS
        if up is None or up.name != name:       # the only friend there is stays on
            self._bring(name, KEY_OF[name], now, asked=False)
