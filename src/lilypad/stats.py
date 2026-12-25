"""Session play statistics for the parent's "today's play" card.

Pure and time-injected: nothing here reads a clock, draws, or touches the
disk. The main loop feeds it ``on_action`` / ``on_animal`` / ``on_party`` with
its own monotonic ``now``. "Today" means "since power-on": the SD card has a
corruption history, so these numbers live in memory only and die with the
process.

Activity model. Every child input (``on_action`` / ``on_animal``) is an
*activity tick*. Consecutive ticks no more than ``GAP_SECONDS`` apart belong
to the same run; a longer silence ends the run and the silence itself is not
counted as play. ``time_played`` is the total length of all runs and
``longest_streak`` is the length of the longest single run. A party is earned
play throughout the fanfare and track, including time spent just watching.

Timeline. The card also draws *when* the play happened, so the same ticks feed
a small histogram laid out along **played time** (silences are squeezed out:
no wall clock is trusted, and a kiosk left on for days would otherwise be one
long empty line). The histogram starts afresh at every break, so a key press
is never shared between two sittings. Everything is bounded: there are at most
``MAX_BUCKETS`` buckets, which double their width when they fill, and the
lists of breaks and parties are capped, so a week of uptime costs the same
few kilobytes as an afternoon.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

GAP_SECONDS = 60.0

BUCKET_SECONDS = 5.0      # starting width of one histogram bucket (played time)
MAX_BUCKETS = 1024        # when full, neighbours merge and the width doubles
MAX_BREAKS = 256          # "wandered off" marks kept (the oldest go first)
MAX_PARTIES = 256         # party spans kept (the oldest go first)


@dataclass(frozen=True)
class PlayTimeline:
    """The session laid out along played time, ready to draw.

    Positions are fractions of ``total`` in ``0..1``. ``presses`` has exactly
    the number of bins asked for. A session with no measurable play
    (``total == 0``) has all-zero bins and no marks.
    """

    total: float                                  # seconds on the axis (== time_played)
    presses: tuple[float, ...]                    # child inputs per bin
    breaks: tuple[float, ...]                     # where a silence over the gap was squeezed out
    parties: tuple[tuple[float, float], ...]      # (start, end) of each earned party
    longest: tuple[float, float] | None           # (start, end) of the longest streak

    @property
    def peak(self) -> float:
        return max(self.presses, default=0.0)

# Actions that end something rather than start it. A hold or a mash that is
# *released* (or times out) proves nothing about the child being there.
_PASSIVE_KINDS = frozenset({"mash_end", "hold_end"})
# Actions the mapper derives from keys already counted: two keys together, a key
# kept down, a burst of keys. They show the child is there, but they are not
# another key press.
_DERIVED_KINDS = frozenset({"chord", "hold_start", "mash_start"})
MAX_WAITING = 2048        # what a ComboFilter holds back before it stops waiting for the oldest:
                          # far more than a child can do in the seconds an exit takes


class PlayStats:
    """Accumulates one session's worth of play."""

    def __init__(self, gap: float = GAP_SECONDS) -> None:
        self.gap = gap
        self._letters: set[str] = set()
        self._counts: dict[str, int] = {}     # insertion order = first seen
        self._parties = 0
        self._first: float | None = None      # time of the first tick
        self._last: float | None = None       # time of the latest tick
        self._run_start: float | None = None  # first tick of the current run
        self._into = 0.0                      # the latest tick, in seconds into its own run
        self._played = 0.0                    # closed runs plus the open one
        self._closed = 0.0                    # total of runs already closed
        self._longest = 0.0
        self._longest_at = 0.0                # played offset where that run began
        self._presses = 0
        self._letter_counts: dict[str, int] = {}
        self._bucket_w = BUCKET_SECONDS
        self._runs: list[list[int]] = [[]]    # presses per bucket, sitting by sitting
        self._run_at: list[float] = [0.0]     # played offset where each of those starts
        self._bucket_count = 0                # buckets held, over every sitting
        self._breaks: list[float] = []        # played offsets of squeezed-out silences
        self._break_count = 0                 # every break ever noted, kept or not
        self._party_spans: list[list[float]] = []   # [start, end] in played time

    # ----------------------------------------------------------------- feed

    def _tick(self, t: float, *, continuous: bool = False) -> float | None:
        """Advance the activity model; return this tick's played-time offset
        (``None`` for a time that cannot be used)."""
        if not isinstance(t, (int, float)) or not math.isfinite(t):
            return None
        if self._last is None:
            self._first = self._last = self._run_start = t
            self._into = 0.0
            return 0.0
        raw = t
        if t < self._last:
            t = self._last                     # a clock never runs backwards
        if not continuous and t - self._last > self.gap:
            self._closed += self._last - self._run_start
            self._run_start = raw = t
            self._note_break(self._closed)
        self._last = t
        run = t - self._run_start
        self._played = self._closed + run
        if run > self._longest:
            self._longest = run
            self._longest_at = self._closed
        # A party is credited ahead of time, so a press during it arrives
        # "early": place it where it really happened, not at the party's end.
        self._into = min(run, max(0.0, raw - self._run_start))
        return self._closed + self._into

    def _note_break(self, offset: float) -> None:
        if offset <= 0.0 or (self._breaks and self._breaks[-1] >= offset):
            return                             # a lone press leaves no run to split
        self._breaks.append(offset)
        self._break_count += 1
        self._runs.append([])                  # the next sitting counts from its own start
        self._run_at.append(offset)
        if len(self._breaks) > MAX_BREAKS:
            del self._breaks[0]
            self._join_oldest()

    def _join_oldest(self) -> None:
        """The oldest break is forgotten: its two sittings become one. The
        second keeps its presses to within one bucket of the first."""
        while True:
            first, second = self._runs[0], self._runs[1]
            shift = int(round(self._run_at[1], 6) // self._bucket_w)
            longer = max(0, shift + len(second) - len(first))
            if self._bucket_count - len(second) + longer <= MAX_BUCKETS or (shift == 0 and self._flat()):
                break
            self._halve()
        del self._runs[1], self._run_at[1]     # before the first grows: never over the limit on the way
        first.extend([0] * longer)
        for j, count in enumerate(second):
            first[shift + j] += count
        self._bucket_count = sum(len(run) for run in self._runs)

    def _halve(self) -> None:
        """Full: neighbouring buckets merge, sitting by sitting, and the width doubles."""
        self._runs = [[sum(run[i:i + 2]) for i in range(0, len(run), 2)] for run in self._runs]
        self._bucket_w *= 2.0
        self._bucket_count = sum(len(run) for run in self._runs)

    def _flat(self) -> bool:
        """Every sitting is down to one bucket: halving again would free nothing.
        (``MAX_BUCKETS`` is meant to be far above the number of sittings kept.)"""
        return all(len(run) <= 1 for run in self._runs)

    def _note_press(self, offset: float | None) -> None:
        if offset is None:
            return
        self._presses += 1
        # Seconds into this sitting, taken from the sitting's own first tick: a difference of
        # two running totals would put a press exactly on a bucket's edge on the wrong side.
        local = max(0.0, self._closed - self._run_at[-1]) + self._into
        index = int(round(local, 6) // self._bucket_w)
        while self._bucket_count + max(0, index + 1 - len(self._runs[-1])) > MAX_BUCKETS:
            if index == 0 and self._flat():
                break                          # never spin: this runs on every key press
            self._halve()
            index = int(round(local, 6) // self._bucket_w)
        run = self._runs[-1]
        if index >= len(run):
            self._bucket_count += index + 1 - len(run)
            run.extend([0] * (index + 1 - len(run)))
        run[index] += 1

    def on_action(self, action, t: float) -> None:
        """Feed a mapper ``Action`` (or anything with ``kind`` / ``letter``)."""
        kind = getattr(action, "kind", "")
        if kind in _PASSIVE_KINDS:
            return
        if kind == "letter":
            # `special` actions carry a letter too, but only a real letter key
            # counts towards the A-Z grid.
            letter = str(getattr(action, "letter", "") or "").upper()
            if len(letter) == 1 and "A" <= letter <= "Z":
                self._letters.add(letter)
                self._letter_counts[letter] = self._letter_counts.get(letter, 0) + 1
        offset = self._tick(t)
        if kind not in _DERIVED_KINDS:
            self._note_press(offset)

    def on_animal(self, name: str, t: float) -> None:
        """An animal was summoned (any gait, any key, including F-key dinosaurs)."""
        self._counts[name] = self._counts.get(name, 0) + 1
        self._tick(t)                          # the key that summoned it is the press

    def on_party(self, t: float, seconds: float = 0.0) -> None:
        """Credit the party once and count the full known playback interval."""
        self._parties += 1
        if self._tick(t) is not None:
            self._party_spans.append([self._played, self._played])
            if len(self._party_spans) > MAX_PARTIES:
                del self._party_spans[0]
        if seconds > 0 and math.isfinite(seconds) and isinstance(t, (int, float)):
            self.party_playing(t + seconds)

    def party_playing(self, t: float) -> None:
        """Extend a streamed party through the time actually watched so far."""
        if self._tick(t, continuous=True) is not None and self._party_spans:
            self._party_spans[-1][1] = max(self._party_spans[-1][1], self._played)

    # --------------------------------------------------------------- results

    @property
    def time_played(self) -> float:
        """Seconds of play, ignoring every silence longer than the gap."""
        return self._played

    @property
    def longest_streak(self) -> float:
        """Seconds in the longest run with no silence over the gap."""
        return self._longest

    @property
    def letters_found(self) -> frozenset[str]:
        return frozenset(self._letters)

    @property
    def animals_seen(self) -> frozenset[str]:
        return frozenset(self._counts)

    @property
    def animal_counts(self) -> dict[str, int]:
        return dict(self._counts)

    @property
    def favourite(self) -> str | None:
        """Most-summoned animal; a tie goes to whoever was seen first."""
        best: str | None = None
        best_n = 0
        for name, n in self._counts.items():     # first-seen order
            if n > best_n:
                best, best_n = name, n
        return best

    @property
    def parties(self) -> int:
        return self._parties

    @property
    def presses(self) -> int:
        """Keys pressed. A chord, a hold or a mash is made of presses already counted."""
        return self._presses

    @property
    def sittings(self) -> int:
        """Runs of play with some length to them, over the whole session (the
        list of breaks is capped; this count is not)."""
        if not self._played > 0.0:
            return 0
        trailing = 1 if self._breaks and self._breaks[-1] >= self._played else 0
        return self._break_count - trailing + 1

    @property
    def spread(self) -> float:
        """Seconds from the first thing that happened to the last, silences
        included: zero when everything came in the same moment."""
        if self._first is None or self._last is None:
            return 0.0
        return max(0.0, self._last - self._first)

    @property
    def bucket_seconds(self) -> float:
        """The finest slice of played time the timeline can tell apart."""
        return self._bucket_w

    def press_runs(self) -> tuple[tuple[int, ...], ...]:
        """Key presses sitting by sitting: one tuple for each stretch between
        the breaks ``timeline`` reports, holding the presses in each
        ``bucket_seconds`` of that sitting, counted from its own start. Empty
        buckets at a sitting's end are left off. No press is shared between
        two sittings, so each tuple adds up to that sitting's own presses.

        A press with a silence on both sides has no length and so no sitting
        of its own: it stands at the start of the sitting that follows it, or,
        with none to follow, at the very end of the one before."""
        runs = [list(run) for run in self._runs]
        if len(runs) > 1 and self._run_at[-1] >= self._played:
            tail = sum(runs.pop())
            if tail:
                length = self._run_at[-1] - self._run_at[-2]
                index = int(round(length, 6) // self._bucket_w)
                # A sitting that ended in a long party has time with no buckets yet. It gets
                # them here, within a limit, so that no party can make this list endless.
                index = max(0, min(index, len(runs[-1]) - 1 + MAX_BUCKETS))
                runs[-1].extend([0] * (index + 1 - len(runs[-1])))
                runs[-1][max(index, len(runs[-1]) - 1)] += tail
        return tuple(tuple(run) for run in runs)

    @property
    def letter_counts(self) -> dict[str, int]:
        """How many times each letter key was pressed (first-pressed order)."""
        return dict(self._letter_counts)

    def timeline(self, bins: int = 48) -> PlayTimeline:
        """Resample the session into ``bins`` equal slices of played time."""
        bins = max(1, int(bins))
        total = self._played
        if not total > 0.0:
            return PlayTimeline(0.0, (0.0,) * bins, (), (), None)
        out = [0.0] * bins
        width, last, scale = self._bucket_w, bins - 1, bins / total
        for r, counts in enumerate(self._runs):
            start = min(self._run_at[r], total)
            end = min(self._run_at[r + 1], total) if r + 1 < len(self._runs) else total
            for index, count in enumerate(counts):
                if not count:
                    continue
                lo = min(start + index * width, end)     # a bucket stops where its sitting does
                hi = min(lo + width, end)
                # Measured in bins and rounded: a sitting that ends on a bin's edge must not be
                # moved across it, or shaved to a sliver, by the last bit of a float.
                a, b = round(lo * scale, 9), round(hi * scale, 9)
                if b - a < 1e-6:               # presses on a sitting's very last instant:
                    out[max(0, min(last, math.ceil(a) - 1))] += count       # the bin that ends there
                    continue
                for k in range(min(last, int(a)), min(last, math.ceil(b) - 1) + 1):
                    overlap = min(b, k + 1) - max(a, k)
                    if overlap > 0.0:
                        out[k] += count * overlap / (b - a)

        def frac(offset: float) -> float:
            return min(1.0, max(0.0, offset / total))

        longest = None
        if self._longest > 0.0:
            longest = (frac(self._longest_at), frac(self._longest_at + self._longest))
        return PlayTimeline(
            total=total,
            presses=tuple(out),
            breaks=tuple(frac(b) for b in self._breaks if 0.0 < b < total),
            parties=tuple((frac(a), frac(b)) for a, b in self._party_spans),
            longest=longest,
        )


class ComboFilter:
    """Feeds a ``PlayStats``, but keeps the parent's exit gesture out of it.

    Leaving the app means holding the escape combo, and those keys are key
    presses like any other. Whether a press of a combo key is play or the
    start of an exit cannot be told while the key is down, so that press, and
    what it set off, is in doubt until the key comes up (it was play) or the
    app exits (it was the gesture, and ``finish`` leaves it out).

    ``PlayStats`` must hear the session in the order it happened: something
    counted late reads as a silence and splits a sitting. So while anything
    is in doubt, everything after it waits in the same line, other keys,
    animals and parties included, and the line is replayed in order.

    The line is capped at ``MAX_WAITING``. A combo key that stays down while
    that much play piles up behind it was pressed long before any exit, so
    its press is counted as play and the line moves on; an exit that follows
    cannot take it back. A parent's five seconds cannot fill the line.
    """

    def __init__(self, stats: PlayStats, combo) -> None:
        self.stats = stats
        self.combo = frozenset(combo)
        self._waiting: list[tuple] = []        # (feed, args, press), oldest first
        self._serial = 0
        self._doubt: set[int] = set()          # presses of combo keys that are still down
        self._down: dict[str, int] = {}        # combo key -> its press, while that is in doubt
        self._latest: int | None = None        # the press being handled now, if it is in doubt

    # Everything that moves the stats' clock comes through one of these four.

    def on_action(self, action, t: float) -> None:
        kind = getattr(action, "kind", "")
        if kind in _PASSIVE_KINDS:
            self.stats.on_action(action, t)    # a release: the stats take no time from it
            return
        key = getattr(action, "key", "")
        if kind == "hold_start":
            press = self._down.get(key)        # it belongs to the press of the key held
        elif kind in _DERIVED_KINDS:
            press = self._latest               # a chord or a mash: to the press that made it
        else:
            press = None
            if key in self.combo:
                if key in self._down:          # pressed again: it had come up, so that press was play
                    self._doubt.discard(self._down[key])
                    self._advance()
                self._serial += 1
                press = self._down[key] = self._serial
                self._doubt.add(press)
            self._latest = press
        self._put(self.stats.on_action, (action, t), press)

    def on_animal(self, name: str, t: float) -> None:
        """An animal belongs to the key press being handled when it appears."""
        self._put(self.stats.on_animal, (name, t), self._latest)

    def on_party(self, t: float, seconds: float = 0.0) -> None:
        self._put(self.stats.on_party, (t, seconds), None)

    def party_playing(self, t: float) -> None:
        feed = self.stats.party_playing
        if self._waiting and self._waiting[-1][0] == feed:
            self._waiting[-1] = (feed, (t,), None)     # called every frame: only the latest matters
        else:
            self._put(feed, (t,), None)

    # The two moments something in doubt is decided.

    def settle(self, held) -> None:
        """Call once a frame, after the frame's keys, with the keys now down.
        A combo key that has come up was play: its press, and whatever waited
        behind it, is counted."""
        self._latest = None
        for key in [key for key in self._down if key not in held]:
            self._doubt.discard(self._down.pop(key))
        self._advance()

    def finish(self, held=None) -> None:
        """The app is leaving by the escape combo. Presses of combo keys that
        are still down are the gesture: they, and what they set off, are left
        out, and everything else that waited is counted in order. ``held`` is
        the keys now down; without it every press in doubt is the gesture."""
        self._latest = None
        if held is not None:
            for key in [key for key in self._down if key not in held]:
                self._doubt.discard(self._down.pop(key))
        waiting, self._waiting = self._waiting, []
        gesture, self._doubt, self._down = self._doubt, set(), {}
        for feed, args, press in waiting:
            if press not in gesture:
                feed(*args)

    def _put(self, feed, args, press) -> None:
        if not self._waiting and press not in self._doubt:
            feed(*args)                        # nothing is in doubt: count it now
            return
        self._waiting.append((feed, args, press))
        if len(self._waiting) > MAX_WAITING:   # a key wedged down for good: stop waiting for it
            self._doubt.discard(self._waiting[0][2])
            self._advance()

    def _advance(self) -> None:
        """Count from the front of the line, up to the first thing still in doubt."""
        count = 0
        while count < len(self._waiting) and self._waiting[count][2] not in self._doubt:
            count += 1
        if count:
            ready, self._waiting = self._waiting[:count], self._waiting[count:]
            for feed, args, _ in ready:
                feed(*args)
