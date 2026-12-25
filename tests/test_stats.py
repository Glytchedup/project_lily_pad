"""PlayStats: pure, time-injected session counters for the parent's card."""

import builtins
import math
import random
import threading

import pytest

from lilypad.escape import EscapeHatch
from lilypad.input.base import KeyEvent
from lilypad.input.mapper import Action, KeyMapper, classify
from lilypad.stats import GAP_SECONDS, MAX_BREAKS, MAX_BUCKETS, MAX_WAITING, ComboFilter, PlayStats


def letter(ch):
    return classify(ch)


@pytest.fixture(autouse=True)
def no_endless_halving(monkeypatch):
    """A halving loop that spins fails its test instead of hanging the run."""
    real, calls = PlayStats._halve, []

    def halve(self):
        calls.append(1)
        assert len(calls) < 20_000, "halving for ever"
        real(self)

    monkeypatch.setattr(PlayStats, "_halve", halve)


def test_empty_stats_are_all_zero():
    s = PlayStats()
    assert s.time_played == 0 and s.longest_streak == 0 and s.parties == 0
    assert s.letters_found == frozenset() and s.animals_seen == frozenset()
    assert s.animal_counts == {} and s.favourite is None


def test_a_single_press_is_no_time():
    s = PlayStats()
    s.on_action(letter("a"), 5.0)
    assert s.time_played == 0 and s.longest_streak == 0


def test_time_accumulates_inside_the_gap():
    s = PlayStats()
    for t in (0, 10, 30, 90):                 # gaps 10, 20, 60: all count
        s.on_action(letter("a"), t)
    assert s.time_played == 90 and s.longest_streak == 90


def test_gap_over_sixty_seconds_is_not_play_and_splits_the_streak():
    s = PlayStats()
    for t in (0, 20, 40):                      # run of 40 s
        s.on_action(letter("a"), t)
    for t in (500, 510, 530, 560, 590):        # 90 s later: run of 90 s
        s.on_action(letter("b"), t)
    for t in (2000, 2010):                     # run of 10 s
        s.on_action(letter("c"), t)
    assert s.time_played == pytest.approx(40 + 90 + 10)
    assert s.longest_streak == pytest.approx(90)
    assert GAP_SECONDS == 60.0


def test_gap_just_over_sixty_breaks_and_exactly_sixty_does_not():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_action(letter("a"), 60.0)
    s.on_action(letter("a"), 120.1)
    assert s.time_played == pytest.approx(60.0) and s.longest_streak == pytest.approx(60.0)


def test_animals_and_actions_both_tick_activity():
    s = PlayStats()
    s.on_animal("lion", 0)
    s.on_action(letter("l"), 30)
    s.on_animal("zebra", 55)
    assert s.time_played == 55


def test_party_duration_bridges_a_gap_without_double_counting_presses():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(10, 150)
    s.on_action(letter("a"), 90)
    s.on_action(letter("b"), 180)
    s.on_party(300, 75)
    assert s.parties == 2 and s.time_played == 255 and s.longest_streak == 180


def test_streamed_party_counts_only_time_watched_even_when_exiting_mid_track():
    s = PlayStats()
    s.on_action(letter("b"), 5)
    s.on_party(10)
    s.party_playing(120)
    s.on_action(letter("a"), 120)
    s.party_playing(130)
    assert s.parties == 1 and s.time_played == s.longest_streak == 125


def test_only_real_letter_keys_count_as_letters_found():
    s = PlayStats()
    s.on_action(letter("g"), 1)
    s.on_action(letter("G"), 2)
    s.on_action(Action(kind="special", key="F7", letter="T"), 3)   # carries a letter field
    s.on_action(classify("5"), 4)
    s.on_action(classify("SPACE"), 5)
    s.on_action(Action(kind="letter", key="é", letter="é"), 6)
    assert s.letters_found == frozenset({"G"})


def test_release_side_actions_prove_nothing():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_action(Action(kind="mash_end"), 50)
    s.on_action(Action(kind="hold_end", key="a"), 55)
    assert s.time_played == 0


def test_favourite_is_most_counted_with_first_seen_breaking_ties():
    s = PlayStats()
    for name in ("owl", "fox", "fox", "owl", "bear"):
        s.on_animal(name, 1)
    assert s.animal_counts == {"owl": 2, "fox": 2, "bear": 1}
    assert s.favourite == "owl"                # tied with fox, seen first
    s.on_animal("fox", 2)
    assert s.favourite == "fox"
    assert s.animals_seen == frozenset({"owl", "fox", "bear"})


def test_favourite_may_be_a_function_key_dinosaur():
    s = PlayStats()
    s.on_animal("stegosaurus", 1)
    assert s.favourite == "stegosaurus"


def test_time_never_runs_backwards_and_bad_times_are_ignored():
    s = PlayStats()
    s.on_action(letter("a"), 100)
    s.on_action(letter("a"), 90)               # clock hiccup
    s.on_action(letter("a"), math.nan)
    s.on_action(letter("a"), math.inf)
    s.on_action(letter("a"), None)
    s.on_action(letter("a"), 130)
    assert s.time_played == 30 and s.longest_streak == 30


def test_results_are_copies():
    s = PlayStats()
    s.on_animal("owl", 0)
    s.animal_counts["owl"] = 99
    assert s.animal_counts["owl"] == 1


def test_stats_never_touch_the_disk(monkeypatch, tmp_path):
    def forbidden(*a, **k):
        raise AssertionError("PlayStats must not open files")
    monkeypatch.setattr(builtins, "open", forbidden)
    s = PlayStats()
    for t in range(0, 300, 7):
        s.on_action(letter("a"), t)
        s.on_animal("owl", t)
    s.on_party(1)
    assert s.time_played > 0


# ---------------------------------------------------------------- timeline

def test_empty_timeline_is_flat_and_unmarked():
    tl = PlayStats().timeline(12)
    assert tl.total == 0 and tl.presses == (0.0,) * 12 and tl.peak == 0
    assert tl.breaks == () and tl.parties == () and tl.longest is None


def test_a_single_press_has_no_axis_to_draw():
    s = PlayStats()
    s.on_action(letter("a"), 5.0)
    assert s.presses == 1 and s.timeline(8).total == 0 and s.timeline(8).presses == (0.0,) * 8


def test_timeline_lays_play_along_played_time_with_the_silences_squeezed_out():
    s = PlayStats()
    for t in (0, 20, 40):                      # run of 40 s
        s.on_action(letter("a"), t)
    for t in (500, 510, 530, 560, 590):        # run of 90 s
        s.on_action(letter("b"), t)
    for t in (2000, 2010):                     # run of 10 s
        s.on_action(letter("c"), t)
    tl = s.timeline(14)                        # 140 s of play: 10 s per bin
    assert tl.total == pytest.approx(140) and len(tl.presses) == 14
    assert sum(tl.presses) == pytest.approx(s.presses) == 10
    assert tl.breaks == pytest.approx((40 / 140, 130 / 140))
    assert tl.longest == pytest.approx((40 / 140, 130 / 140))      # the 90 s run
    assert tl.presses[0] > 0 and tl.presses[-1] > 0


@pytest.mark.parametrize("bins", [1, 2, 7, 48, 500])
def test_timeline_keeps_every_press_at_any_resolution(bins):
    s = PlayStats()
    for i in range(400):
        s.on_action(letter("a"), i * 3.7 + (900 if i > 200 else 0))
    tl = s.timeline(bins)
    assert len(tl.presses) == bins and sum(tl.presses) == pytest.approx(400)
    assert all(p >= 0 for p in tl.presses) and tl.peak == max(tl.presses)


def test_timeline_bins_is_forgiving():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_action(letter("a"), 10)
    assert len(s.timeline(0).presses) == 1 and len(s.timeline(-3).presses) == 1


def test_parties_are_spans_on_the_same_axis():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(10, 150)                        # credited 10..160
    s.on_action(letter("a"), 90)               # pressed while watching
    s.on_action(letter("b"), 180)
    s.on_party(300, 75)                        # after a break: 180..255 of play
    tl = s.timeline(51)                        # 255 s: 5 s per bin
    assert tl.total == pytest.approx(255)
    (a0, a1), (b0, b1) = tl.parties
    assert (a0, a1, b0, b1) == pytest.approx((10 / 255, 160 / 255, 180 / 255, 1.0))
    assert tl.breaks == pytest.approx((180 / 255,))
    assert tl.presses[90 // 5] == pytest.approx(1)      # where it happened, not at the party's end


def test_a_streamed_party_grows_with_the_time_watched():
    s = PlayStats()
    s.on_action(letter("b"), 5)
    s.on_party(10)
    assert s.timeline(4).parties == ((1.0, 1.0),)
    s.party_playing(120)
    (start, end), = s.timeline(4).parties
    assert start == pytest.approx(5 / 115) and end == pytest.approx(1.0)


def test_lone_presses_between_silences_leave_no_breaks():
    s = PlayStats()
    for t in (0, 1000, 2000, 3000):            # four lone presses: no run ever forms
        s.on_action(letter("a"), t)
    tl = s.timeline(6)
    assert tl.total == 0 and tl.breaks == ()


def test_letter_counts_follow_first_pressed_order_and_are_copies():
    s = PlayStats()
    for ch in "gagga":
        s.on_action(letter(ch), 1)
    s.on_action(classify("5"), 2)
    s.on_action(Action(kind="special", key="F7", letter="T"), 3)
    assert list(s.letter_counts.items()) == [("G", 3), ("A", 2)]
    s.letter_counts["G"] = 99
    assert s.letter_counts["G"] == 3
    assert s.presses == 7                      # every child input, not only letters


def test_release_side_actions_and_animals_are_not_presses():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_animal("alligator", 0)                # the same key already counted
    s.on_action(Action(kind="mash_end"), 5)
    s.on_action(letter("a"), math.nan)
    assert s.presses == 1


def test_memory_stays_bounded_over_a_week_of_play(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BUCKETS", 32)
    monkeypatch.setattr(module, "MAX_BREAKS", 8)
    monkeypatch.setattr(module, "MAX_PARTIES", 4)
    s = PlayStats()
    t = 0.0
    for sitting in range(60):
        for _ in range(50):
            s.on_action(letter("a"), t)
            t += 30.0
        s.on_party(t)
        s.party_playing(t + 20)
        t += 500.0
    assert s._bucket_count == sum(len(run) for run in s._runs) <= 32
    assert len(s._runs) == len(s._breaks) + 1 == len(s._run_at)
    assert len(s._breaks) <= 8 and len(s._party_spans) <= 4
    tl = s.timeline(40)
    assert sum(tl.presses) == pytest.approx(s.presses) == 3000
    assert s.parties == 60 and len(tl.parties) == 4
    assert all(0.0 <= b <= 1.0 for b in tl.breaks)
    assert all(0.0 <= a <= b <= 1.0 for a, b in tl.parties)
    assert tl.longest is not None and 0.0 <= tl.longest[0] < tl.longest[1] <= 1.0
    assert len(s.press_runs()) == len(tl.breaks) + 1
    assert sum(map(sum, s.press_runs())) == 3000


def test_timeline_marks_stay_inside_the_axis_after_a_clock_hiccup():
    s = PlayStats()
    s.on_action(letter("a"), 100)
    s.on_action(letter("a"), 90)               # clock ran backwards
    s.on_action(letter("a"), 130)
    tl = s.timeline(3)
    assert tl.total == pytest.approx(30) and sum(tl.presses) == pytest.approx(3)
    assert tl.longest == pytest.approx((0.0, 1.0))


# ------------------------------------------------------ presses vs. activity

DERIVED = ("chord", "hold_start", "mash_start")


@pytest.mark.parametrize("key", ["a", "5", "SPACE", "LEFT", "ENTER", "LEFTSHIFT", "F7", "NUMLOCK"])
def test_every_base_key_action_is_one_press(key):
    s = PlayStats()
    s.on_action(classify(key), 0)
    assert s.presses == 1


@pytest.mark.parametrize("kind", DERIVED)
def test_derived_actions_are_activity_but_not_presses(kind):
    s = PlayStats()
    s.on_action(letter("a"), 0)
    for t in (50, 100, 150):                   # each inside the gap only if the last one counted
        s.on_action(Action(kind=kind, key="A"), t)
    s.on_action(letter("b"), 200)
    assert s.presses == 2
    assert s.time_played == s.longest_streak == 200 and s.sittings == 1
    tl = s.timeline(4)
    assert tl.presses == (1.0, 0.0, 0.0, 1.0) and tl.breaks == ()


@pytest.mark.parametrize("kind", DERIVED)
def test_derived_actions_alone_make_time_but_no_presses(kind):
    s = PlayStats()
    s.on_action(Action(kind=kind), 0)
    s.on_action(Action(kind=kind), 30)
    assert s.presses == 0 and s.time_played == 30 and sum(s.timeline(3).presses) == 0


@pytest.mark.parametrize("kind", ["mash_end", "hold_end"])
def test_passive_actions_do_nothing_at_all(kind):
    s = PlayStats()
    s.on_action(Action(kind=kind, key="A"), 0)
    s.on_action(letter("a"), 10)
    s.on_action(Action(kind=kind, key="A"), 40)
    s.on_action(letter("a"), 80)               # 70 s after the last real press
    assert s.presses == 2 and s.time_played == 0 and s.sittings == 0


def test_histogram_presses_sum_to_the_press_count_with_derived_actions_mixed_in():
    s = PlayStats()
    mapper = KeyMapper()
    t = 0.0
    for i in range(40):                        # pairs struck together and then held
        for name in ("A", "S"):
            for action in mapper.feed(KeyEvent(name, True, t)):
                s.on_action(action, t)
        for action in mapper.poll_holds(t + 1):
            s.on_action(action, t + 1)
        for name in ("A", "S"):
            for action in mapper.feed(KeyEvent(name, False, t + 2)):
                s.on_action(action, t + 2)
        t += 20 if i % 10 else 200
    assert s.presses == 80
    assert sum(s.timeline(17).presses) == pytest.approx(80)


# ------------------------------------------------------------------ sittings

def _sitting(s, start, length=10):
    s.on_action(letter("a"), start)
    s.on_action(letter("a"), start + length)


def test_sittings_are_zero_without_measurable_play():
    s = PlayStats()
    assert s.sittings == 0
    for t in (0, 1000, 2000, 3000):            # lone presses only
        s.on_action(letter("a"), t)
        assert s.sittings == 0
    s.on_action(letter("a"), 3000)             # same instant: still no length
    assert s.sittings == 0


@pytest.mark.parametrize("n", [1, 2, 3, 7])
def test_sittings_count_each_run_with_some_length(n):
    s = PlayStats()
    for i in range(n):
        _sitting(s, i * 1000)
        assert s.sittings == i + 1
    assert len(s.timeline(1).breaks) == n - 1


def test_lone_presses_add_no_sitting_before_between_or_after():
    s = PlayStats()
    s.on_action(letter("a"), 0)                # lone, before
    _sitting(s, 1000)
    assert s.sittings == 1
    s.on_action(letter("a"), 2000)             # lone, between
    assert s.sittings == 1
    _sitting(s, 3000)
    assert s.sittings == 2
    s.on_action(letter("a"), 4000)             # lone, after
    assert s.sittings == 2
    s.on_action(letter("a"), 5000)             # and another
    assert s.sittings == 2
    s.on_action(letter("a"), 5010)             # which now has length
    assert s.sittings == 3


def test_sittings_are_not_capped_although_the_breaks_are():
    s = PlayStats()
    for i in range(300):
        _sitting(s, i * 1000)
    assert MAX_BREAKS == 256
    assert s.sittings == 300 and len(s.timeline(1).breaks) == MAX_BREAKS
    s.on_action(letter("a"), 400_000)          # a lone press after the cap has been hit
    assert s.sittings == 300


def test_a_party_bridging_a_quiet_stretch_does_not_split_a_sitting():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(10, 200)                        # watched 10..210, nothing pressed
    s.on_action(letter("a"), 250)
    assert s.sittings == 1 and s.time_played == 250


def test_a_streamed_party_does_not_split_a_sitting():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(10)
    for t in range(20, 241, 10):
        s.party_playing(t)
    s.on_action(letter("a"), 280)
    assert s.sittings == 1 and s.time_played == 280


# ------------------------------------------------------------- bucket width

def test_bucket_seconds_starts_at_five_and_doubles_when_the_histogram_fills():
    s = PlayStats()
    assert s.bucket_seconds == 5.0
    s.on_action(letter("a"), 0)
    s.on_party(0, MAX_BUCKETS * 5 - 5)         # one long sitting, cheaply
    s.on_action(letter("a"), MAX_BUCKETS * 5 - 5)
    assert s.bucket_seconds == 5.0             # last bucket, not yet full
    s.on_party(MAX_BUCKETS * 5 - 5, 5)
    s.on_action(letter("a"), MAX_BUCKETS * 5)
    assert s.bucket_seconds == 10.0
    assert s.presses == 3 and sum(s.timeline(64).presses) == pytest.approx(3)


def test_bucket_seconds_keeps_doubling_and_never_changes_the_press_total():
    s = PlayStats()
    for i in range(1000):
        s.on_action(letter("a"), i * 50.0)     # 49 950 s of play
    assert s.bucket_seconds == 80.0 > 5.0
    assert s.presses == 1000 and sum(s.timeline(100).presses) == pytest.approx(1000)


# -------------------------------------------------------------- ComboFilter

COMBO = EscapeHatch().combo                    # LEFTSHIFT, RIGHTSHIFT, BACKSPACE


class Spy:
    """Stands in for PlayStats: records exactly what the filter lets through."""

    def __init__(self):
        self.seen = []

    def on_action(self, action, t):
        self.seen.append((action, t))


class Rig:
    """A real KeyMapper wired to a ComboFilter the way the main loop wires it."""

    def __init__(self, stats=None, combo=COMBO):
        self.stats = PlayStats() if stats is None else stats
        self.play = ComboFilter(self.stats, combo)
        self.mapper = KeyMapper()
        self.held = set()
        self.produced = []

    def _take(self, actions, now):
        for action in actions:
            self.produced.append(action)
            self.play.on_action(action, now)

    def down(self, t, *names):
        for name in names:
            self.held.add(name)
            self._take(self.mapper.feed(KeyEvent(name, True, t)), t)
        self.frame(t)

    def up(self, t, *names):
        for name in names:
            self.held.discard(name)
            self._take(self.mapper.feed(KeyEvent(name, False, t)), t)
        self.frame(t)

    def frame(self, now):
        self._take(self.mapper.poll_holds(now), now)
        self.play.settle(frozenset(self.held))


@pytest.mark.parametrize("apart", [0.05, 1.0])
def test_leaving_an_untouched_keyboard_records_nothing(apart):
    rig = Rig()
    for i, name in enumerate(COMBO):
        rig.down(10 + i * apart, name)
    for tenth in range(1, 61):                 # the 5 s hold, never released
        rig.frame(12 + tenth / 10)
    kinds = [a.kind for a in rig.produced]
    assert kinds.count("hold_start") == 3 and ("chord" in kinds) == (apart < 0.15)
    s = rig.stats
    assert s.presses == 0 and s.time_played == 0 and s.sittings == 0
    assert s.longest_streak == 0 and s.timeline(4).total == 0


def test_a_tapped_shift_is_counted_at_the_time_it_was_pressed():
    spy = Spy()
    rig = Rig(spy)
    rig.down(3.0, "LEFTSHIFT")
    assert spy.seen == []                      # waiting while it is down
    rig.up(3.2, "LEFTSHIFT")
    assert spy.seen == [(classify("LEFTSHIFT"), 3.0)]
    rig.frame(3.3)
    assert len(spy.seen) == 1                  # forwarded once, not again


def test_a_tapped_shift_reaches_the_stats():
    rig = Rig()
    rig.down(3.0, "LEFTSHIFT")
    rig.up(3.2, "LEFTSHIFT")
    rig.down(13.0, "A")
    assert rig.stats.presses == 2 and rig.stats.time_played == 10


def test_another_key_waits_behind_a_combo_key_that_is_still_down():
    spy = Spy()
    rig = Rig(spy)
    rig.down(1.0, "LEFTSHIFT")
    rig.frame(1.5)                             # its hold starts, and waits with it
    rig.down(2.0, "A")                         # not proof of play: a child may join the parent's hold
    rig.up(2.1, "A")
    assert spy.seen == []
    rig.up(3.0, "LEFTSHIFT")
    assert [(a.kind, a.key, t) for a, t in spy.seen if a.kind != "hold_end"] == [
        ("special", "LEFTSHIFT", 1.0), ("hold_start", "LEFTSHIFT", 1.5), ("letter", "A", 2.0)]
    rig.down(4.0, "B")                         # nothing in doubt any more: straight through
    assert spy.seen[-1] == (classify("B"), 4.0)


def test_a_release_never_counts_the_waiting_keys():
    spy = Spy()
    rig = Rig(spy)
    rig.down(0.0, "A")
    rig.frame(0.5)                             # A is held: its comet starts
    rig.down(1.0, "LEFTSHIFT")
    before = list(spy.seen)
    rig.up(2.0, "A")                           # letting go of another key proves nothing
    assert [a.key for a, _ in spy.seen[len(before):] if a.kind not in ("hold_end", "mash_end")] == []
    assert rig.play._waiting                   # Shift is still waiting


def live(seen):
    return [(a.kind, a.key, t) for a, t in seen if a.kind not in ("hold_end", "mash_end")]


def test_the_line_is_counted_up_to_the_first_key_still_down():
    spy = Spy()
    rig = Rig(spy)
    rig.down(1.0, "BACKSPACE")
    rig.down(2.0, "LEFTSHIFT")                 # and Backspace's hold starts in this frame
    rig.down(3.0, "RIGHTSHIFT")                # and Left Shift's in this one
    line = [("special", "BACKSPACE", 1.0), ("special", "LEFTSHIFT", 2.0), ("hold_start", "BACKSPACE", 2.0),
            ("special", "RIGHTSHIFT", 3.0), ("hold_start", "LEFTSHIFT", 3.0)]
    assert live(spy.seen) == []
    rig.up(3.1, "BACKSPACE")
    assert live(spy.seen) == line[:1]          # what is behind Left Shift stays behind it
    rig.up(3.2, "RIGHTSHIFT")
    assert live(spy.seen) == line[:1]          # up, but not at the front yet
    rig.up(3.3, "LEFTSHIFT")
    assert live(spy.seen) == line and not rig.play._waiting


def test_a_combo_key_pressed_again_settles_its_earlier_press():
    # Up and down again between two frames: held at both, yet two presses.
    twin = Twin(COMBO)
    twin.frame(1.0, ("BACKSPACE", True))
    twin.frame(2.0, ("BACKSPACE", False), ("BACKSPACE", True))
    assert twin.filtered.presses == 1          # the first was play; the second is in doubt
    expected = twin.leave()
    assert twin.filtered.presses == 1 and snapshot(twin.filtered) == snapshot(expected)


def test_hold_and_mash_ends_never_wait():
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    play.on_action(classify("BACKSPACE"), 1.0)
    ends = [(Action(kind="hold_end", key="BACKSPACE"), 1.1), (Action(kind="mash_end"), 1.2)]
    for action, t in ends:
        play.on_action(action, t)
    assert spy.seen == ends and len(play._waiting) == 1


def held_shift(filtered):
    """A at 0 and 10, Shift down at 50 and kept down, B at 100 and 105, Shift up at 110."""
    rig = Rig() if filtered else Rig(combo=("F13", "F14"))
    for t, way, name in [(0, "down", "A"), (0.1, "up", "A"), (10, "down", "A"), (10.1, "up", "A"),
                         (50, "down", "LEFTSHIFT"), (100, "down", "B"), (100.1, "up", "B"),
                         (105, "down", "B"), (105.1, "up", "B"), (110, "up", "LEFTSHIFT")]:
        getattr(rig, way)(t, name)
    return rig.stats


def test_a_shift_held_while_other_keys_are_played_loses_no_play_time():
    # Counted late, the Shift at 50 s used to arrive after the B at 100 s, so the
    # 90 s between A and B read as a silence and split the sitting.
    with_filter, without = held_shift(True), held_shift(False)
    assert with_filter.presses == without.presses == 5
    assert with_filter.time_played == without.time_played == pytest.approx(105.0)
    assert with_filter.sittings == without.sittings == 1
    assert with_filter.timeline(1).breaks == without.timeline(1).breaks == ()


def test_a_key_played_under_a_held_shift_starts_the_clock_at_the_shift():
    rig = Rig()
    rig.down(0.0, "LEFTSHIFT")
    rig.down(30.0, "A")
    rig.up(30.1, "A")
    rig.up(40.0, "LEFTSHIFT")
    assert rig.stats.presses == 2 and rig.stats.sittings == 1
    assert rig.stats.time_played == pytest.approx(30.0)


def test_the_stats_always_hear_the_session_in_time_order():
    rng = random.Random(7)
    keys = ["A", "B", "SPACE", "LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE"]
    for _ in range(40):
        spy = Spy()
        rig, t, down = Rig(spy), 0.0, set()
        for _ in range(60):
            t += rng.choice([0.05, 0.3, 2.0, 70.0])
            name = rng.choice(keys)
            if name in down:
                down.discard(name)
                rig.up(t, name)
            else:
                down.add(name)
                rig.down(t, name)
        times = [when for action, when in spy.seen if action.kind not in ("hold_end", "mash_end")]
        assert times == sorted(times)


def test_an_animal_waits_with_the_combo_key_that_summoned_it():
    seen = []

    class Both(Spy):
        def on_animal(self, name, t):
            seen.append((name, t))

    spy = Both()
    play = ComboFilter(spy, ("G", "L"))
    play.on_animal("owl", 0.5)                 # nothing waiting: counted at once
    assert seen == [("owl", 0.5)]
    play.on_action(classify("G"), 1.0)
    play.on_animal("giraffe", 1.0)
    assert seen == [("owl", 0.5)] and spy.seen == []
    play.settle(frozenset({"G"}))
    assert seen == [("owl", 0.5)]              # still down: an exit now would drop both
    play.settle(frozenset())
    assert spy.seen == [(classify("G"), 1.0)] and seen == [("owl", 0.5), ("giraffe", 1.0)]


def test_something_the_mapper_derives_waits_while_a_combo_key_waits():
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    start = Action(kind="mash_start")
    play.on_action(classify("LEFTSHIFT"), 1.0)
    play.on_action(start, 1.2)                 # no key of its own: it stays in line
    assert spy.seen == []
    play.settle(frozenset())
    assert spy.seen == [(classify("LEFTSHIFT"), 1.0), (start, 1.2)]


def test_an_action_without_a_key_passes_straight_through():
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    bare, start = object(), Action(kind="mash_start")
    play.on_action(bare, 1.0)
    play.on_action(start, 2.0)
    assert spy.seen == [(bare, 1.0), (start, 2.0)]


def test_settle_with_nothing_waiting_is_a_no_op():
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    play.settle(frozenset())
    play.settle(frozenset(COMBO))
    assert spy.seen == []


def test_the_line_is_bounded_and_an_overflow_drains_to_the_next_key_in_doubt(monkeypatch):
    from lilypad import stats as module
    assert MAX_WAITING == 2048
    monkeypatch.setattr(module, "MAX_WAITING", 4)
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    for t, name in enumerate(["LEFTSHIFT", "A", "BACKSPACE", "B"]):
        play.on_action(classify(name), t)
    assert spy.seen == []                      # full, but not over
    play.on_action(classify("C"), 4)
    assert live(spy.seen) == [("special", "LEFTSHIFT", 0), ("letter", "A", 1)]
    play.on_action(classify("D"), 5)
    assert len(spy.seen) == 2 and len(play._waiting) == 4
    play.on_action(classify("E"), 6)           # and now Backspace has waited long enough
    assert [t for _, t in spy.seen] == list(range(7)) and not play._waiting
    play.on_action(Action(kind="hold_start", key="LEFTSHIFT"), 7)     # its press was counted
    assert [t for _, t in spy.seen] == list(range(8))
    play.finish(frozenset(COMBO))
    assert [t for _, t in spy.seen] == list(range(8))


def test_an_overflow_gives_up_only_the_oldest_press(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_WAITING", 6)
    rig = Rig()
    rig.down(0.0, "LEFTSHIFT")                 # wedged down for good
    for i in range(1, 5):
        rig.down(i, "AB"[i % 2])
        rig.up(i + 0.1, "AB"[i % 2])
    assert rig.stats.presses == 0 and len(rig.play._waiting) == 6      # Shift, its hold, four letters
    rig.down(5.0, "RIGHTSHIFT")
    assert rig.stats.presses == 5 and len(rig.play._waiting) == 1      # only Right Shift is in doubt
    rig.play.finish(frozenset(rig.held))
    assert rig.stats.presses == 5 and rig.stats.time_played == pytest.approx(4.0)


def test_a_custom_two_key_combo_is_the_one_held_back():
    spy = Spy()
    rig = Rig(spy, combo=("Q", "P"))
    rig.down(1.0, "LEFTSHIFT")                 # not part of this combo
    assert [a.key for a, _ in spy.seen] == ["LEFTSHIFT"]
    rig.up(1.1, "LEFTSHIFT")
    spy.seen.clear()
    rig.down(2.0, "Q")
    rig.down(3.0, "P")
    rig.frame(8.0)
    assert spy.seen == []
    rig.up(9.0, "Q")
    assert live(spy.seen) == [("letter", "Q", 2.0)]     # P is still down, and first in line
    rig.up(9.5, "P")
    assert [e for e in live(spy.seen) if e[0] == "letter"] == [("letter", "Q", 2.0), ("letter", "P", 3.0)]
    assert [t for _, _, t in live(spy.seen)] == [2.0, 3.0, 3.0, 8.0]


# --------------------------------------------- press runs, against a second model
#
# The model below knows only the event list: a sitting is a stretch of covered
# time with no silence over the gap, and a press sits (t - sitting start) into
# it. Times are multiples of a quarter second, so both sides do exact sums.

def random_session(rng, length):
    events, t = [], 100.0
    for _ in range(length):
        t += rng.choice([0.0, 0.25, 2.0, 4.75, 5.0, 12.5, 37.25,
                         59.75, 60.0, 60.25, 75.0, 200.0])
        roll = rng.random()
        if roll < 0.82:
            events.append(("press", t, 0.0))
        elif roll < 0.90:
            events.append(("party", t, rng.choice([0.0, 20.0, 90.5, 180.0])))
        elif roll < 0.95:
            events.append(("stream", t, rng.choice([30.0, 130.0])))
        else:
            events.append(("animal", t, 0.0))
    return events


def feed(s, event):
    kind, t, seconds = event
    if kind == "press":
        s.on_action(letter("a"), t)
    elif kind == "animal":
        s.on_animal("owl", t)
    elif kind == "party":
        s.on_party(t, seconds)
    else:                                      # a streamed party, watched frame by frame
        s.on_party(t)
        for k in range(1, int(seconds / 10) + 1):
            s.party_playing(t + 10 * k)


class Model:
    def __init__(self, events):
        stretches = []                         # [start, end, press times]
        for kind, t, seconds in events:
            if not stretches or t - stretches[-1][1] > GAP_SECONDS:
                stretches.append([t, t, []])
            here = stretches[-1]
            end = t + (seconds if kind == "party" else
                       10.0 * int(seconds / 10) if kind == "stream" else 0.0)
            here[1] = max(here[1], end)
            if kind == "press":
                here[2].append(t)
        # A stretch with no length is no sitting: its presses go on to the next
        # sitting's start, or, after the last one, back to the previous sitting.
        self.sittings, waiting = [], 0         # (length, offsets of its presses)
        self.carried = 0                       # lone presses sent on to a later sitting
        for start, end, presses in stretches:
            if end > start:
                self.sittings.append((end - start,
                                      [0.0] * waiting + [p - start for p in presses]))
                if self.sittings[:-1]:
                    self.carried += waiting
                waiting = 0
            else:
                waiting += len(presses)
        self.tail = waiting if self.sittings else 0     # trailing lone presses
        self.total = sum(length for length, _ in self.sittings)
        self.presses = sum(1 for kind, _, _ in events if kind == "press")

    def sums(self):
        sums = [len(offsets) for _, offsets in self.sittings] or [self.presses]
        sums[-1] += self.tail
        return sums

    def buckets(self, width):
        out = []
        for _, offsets in self.sittings:
            run = [0] * (1 + max((int(o // width) for o in offsets), default=-1))
            for o in offsets:
                run[int(o // width)] += 1
            out.append(run)
        return out

    def edges(self):
        ends, at = [], 0.0
        for length, _ in self.sittings[:-1]:
            at += length
            ends.append(at)
        return ends


def assert_runs_match(s, model):
    runs = s.press_runs()
    breaks = s.timeline(1).breaks
    assert s.presses == model.presses == sum(map(sum, runs))
    assert s.time_played == model.total
    assert s._bucket_count == sum(len(run) for run in s._runs) <= MAX_BUCKETS
    if not model.total:
        return
    assert len(runs) == len(breaks) + 1
    assert [b * model.total for b in breaks] == pytest.approx(model.edges())
    assert [sum(run) for run in runs] == model.sums()
    expected = model.buckets(s.bucket_seconds)
    if model.tail:                             # a trailing lone press: the last sitting's very end
        end = int(model.sittings[-1][0] // s.bucket_seconds)
        expected[-1] += [0] * (end + 1 - len(expected[-1]))
        expected[-1][end] += model.tail
    assert [list(r) for r in runs] == expected


def assert_bins_stay_in_their_sitting(s, model):
    """Choose the bin count that puts every break exactly on a bin edge, and
    check the presses before each one. Returns how many edges were checked."""
    quarters = [int(length * 4) for length, _ in model.sittings]
    step = math.gcd(*quarters)
    bins = sum(quarters) // step
    if bins > 20_000:
        return 0
    shares = s.timeline(bins).presses
    sums, checked, edge = model.sums(), 0, 0
    for k in range(len(quarters) - 1):
        edge += quarters[k] // step
        assert sum(shares[:edge]) == pytest.approx(sum(sums[:k + 1]), abs=1e-6)
        checked += 1
    return checked


def test_press_runs_match_a_second_model_over_many_sessions():
    seen = dict(tail=0, breaks=0, edges=0, lone_middle=0)
    for seed in range(400):
        rng = random.Random(seed)
        events = random_session(rng, rng.randrange(1, 45))
        s, model = PlayStats(), Model(events)
        for event in events:
            feed(s, event)
        assert s.bucket_seconds == 5.0, seed
        assert_runs_match(s, model)
        for n in (1, 3, 8, 97):
            assert sum(s.timeline(n).presses) == pytest.approx(s.presses if model.total else 0), seed
        if model.total:
            seen["edges"] += assert_bins_stay_in_their_sitting(s, model)
        seen["tail"] += bool(model.tail)
        seen["breaks"] += len(model.edges())
        seen["lone_middle"] += bool(model.carried)
    assert min(seen.values()) > 20, seen       # the sessions really hit these shapes


@pytest.mark.parametrize("max_breaks,max_buckets", [(3, 16), (6, 9), (MAX_BREAKS, 8)])
def test_press_runs_stay_aligned_when_breaks_are_dropped_and_buckets_halve(
        monkeypatch, max_breaks, max_buckets):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BREAKS", max_breaks)
    # Halving cannot shrink a one-bucket sitting: keep room for one per sitting.
    monkeypatch.setattr(module, "MAX_BUCKETS", max_buckets)
    dropped = halved = 0
    for seed in range(150):
        rng = random.Random(seed)
        events = random_session(rng, rng.randrange(2, 30 if max_breaks > 6 else 60))
        if max_breaks > 6 and len(Model(events).sittings) + 1 >= max_buckets:
            events = events[:8]
        s, width = PlayStats(), 5.0
        for done, event in enumerate(events, 1):
            feed(s, event)
            assert s._bucket_count == sum(len(run) for run in s._runs) <= max_buckets, seed
            ratio = s.bucket_seconds / width   # it only ever doubles
            assert ratio >= 1 and math.log2(ratio).is_integer(), seed
            width = s.bucket_seconds
        model = Model(events)
        assert s.presses == model.presses == sum(map(sum, s.press_runs())), seed
        halved += width > 5.0
        if not model.total:
            continue
        kept = len(s.timeline(1).breaks)
        assert kept <= max_breaks and len(s.press_runs()) == kept + 1, seed
        lost = len(model.edges()) - kept
        assert lost >= 0 and (lost == 0 or len(s._breaks) == max_breaks), seed
        if not lost:
            assert_runs_match(s, model)        # halving alone keeps every bucket exact
        else:                                  # the oldest sittings are one now
            dropped += 1
            sums = model.sums()
            want = [sum(sums[:lost + 1])] + sums[lost + 1:]
            assert [sum(run) for run in s.press_runs()] == want, seed
            assert ([b * model.total for b in s.timeline(1).breaks]
                    == pytest.approx(model.edges()[lost:])), seed
    assert halved > 20 and (dropped > 20 or max_breaks == MAX_BREAKS)


def test_forgetting_a_break_keeps_each_press_at_its_played_offset(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BREAKS", 1)
    s = PlayStats()
    for t in (0, 10,                           # played 0..10
              100, 105, 110,                   # played 10..20
              300, 305):                       # the second break forgets the first
        s.on_action(letter("a"), t)
    assert s.press_runs() == ((1, 0, 2, 1, 1), (1, 1))
    tl = s.timeline(5)                         # 25 s of play: the joined sitting from 0
    assert tl.presses == (1.0, 0.0, 2.0, 2.0, 2.0)
    assert tl.breaks == pytest.approx((20 / 25,))


def test_a_join_that_exactly_fills_the_histogram_does_not_halve(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BREAKS", 1)
    monkeypatch.setattr(module, "MAX_BUCKETS", 6)
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(0, 20)                          # one bucket, but 20 s long
    s.on_action(letter("a"), 100)
    s.on_action(letter("a"), 105)
    s.on_party(300)                            # forgets a break, adds no press
    assert s.bucket_seconds == 5.0 and s._bucket_count == 6
    assert s.press_runs() == ((1, 0, 0, 0, 1, 1),)


def test_joining_two_sittings_halves_until_the_histogram_fits(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BREAKS", 1)
    monkeypatch.setattr(module, "MAX_BUCKETS", 8)
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(0, 200)                         # 40 empty buckets before the next sitting
    s.on_action(letter("a"), 1000)
    s.on_action(letter("a"), 1001)
    s.on_animal("owl", 2000)                   # forgets a break without adding a press
    assert s._bucket_count == sum(len(run) for run in s._runs) <= 8
    assert s.bucket_seconds == 40.0
    assert s.press_runs() == ((1, 0, 0, 0, 0, 2),)


def test_halving_merges_neighbours_inside_each_sitting_only(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BUCKETS", 6)
    s = PlayStats()
    for t in (0, 5, 10,                        # three buckets
              100, 105, 110):                  # and three more: full
        s.on_action(letter("a"), t)
    assert s.bucket_seconds == 5.0 and s.press_runs() == ((1, 1, 1), (1, 1, 1))
    s.on_action(letter("a"), 115)
    assert s.bucket_seconds == 10.0 and s.press_runs() == ((2, 1), (2, 2))
    assert s._bucket_count == 4


@pytest.mark.parametrize("length,bins", [(40, 14), (42, 2), (42, 4), (7.5, 2), (5, 2)])
def test_a_bin_edge_on_a_break_keeps_the_two_sittings_apart(length, bins):
    s = PlayStats()
    for t in (0, length - 1, length):          # three presses, the last on the very end
        s.on_action(letter("a"), t)
    other = 90 if length == 40 else length
    for t in [1000, 1000, 1000 + other / 2, 1000 + other]:
        s.on_action(letter("a"), t)
    if length == 40:                           # a third sitting, so both edges are on bins
        s.on_action(letter("a"), 2000)
        s.on_action(letter("a"), 2010)
    tl = s.timeline(bins)
    edge = round(tl.breaks[0] * bins)
    assert tl.breaks[0] * bins == pytest.approx(edge)
    assert sum(tl.presses[:edge]) == pytest.approx(3, abs=1e-9)
    assert sum(tl.presses) == pytest.approx(s.presses)


# --------------------------------------------- edges, lone presses, tight limits

def test_a_press_on_a_bucket_edge_is_placed_by_its_own_sittings_clock():
    s = PlayStats()
    for t in (0, 3.04, 100, 105, 110):         # 3.04 + 5 - 3.04 is a hair under 5
        s.on_action(letter("a"), t)
    assert s.press_runs() == ((2,), (1, 1, 1))


def test_presses_five_seconds_apart_fill_one_bucket_each_in_every_sitting():
    rng = random.Random(5)
    for _ in range(200):
        s, t, want = PlayStats(), rng.choice([0.0, 0.1, 12345.678]), []
        for _ in range(rng.randrange(2, 9)):
            n = rng.randrange(2, 12)
            for k in range(n):
                s.on_action(letter("a"), t + 5 * k)
            odd = rng.choice([0.0, 0.07, 1.1, 3.04, 4.9])      # throws the running total off the grid
            s.on_action(letter("a"), t + 5 * (n - 1) + odd)
            want.append((1,) * (n - 1) + (2,))
            t += 5 * n + 100 + rng.random()
        assert s.press_runs() == tuple(want)


def test_a_press_is_placed_right_after_a_lone_press_and_during_a_party():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_action(letter("a"), 10)
    s.on_action(letter("a"), 500)              # alone: it leads the next sitting
    s.on_action(letter("a"), 1000)
    s.on_party(1000, 60)                       # credited to 1060 at once
    s.on_action(letter("a"), 1025)
    assert s.press_runs() == ((1, 0, 1), (2, 0, 0, 0, 0, 1))


def test_a_trailing_lone_press_stands_at_the_very_end_of_the_sitting_before():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(0)
    s.party_playing(30)
    s.on_action(letter("a"), 91)
    assert s.press_runs() == ((1, 0, 0, 0, 0, 0, 1),)
    assert s.timeline(6).presses == (1.0, 0.0, 0.0, 0.0, 0.0, 1.0)


def test_a_trailing_lone_press_goes_by_the_last_sittings_length_not_the_total():
    s = PlayStats()
    for t in (0, 40, 1000, 1012, 2000):
        s.on_action(letter("a"), t)
    assert s.press_runs() == ((1, 0, 0, 0, 0, 0, 0, 0, 1), (1, 0, 2))


@pytest.mark.parametrize("times,bins,want", [
    ([0, 15, 76, 106], 3, (2, 1, 1)),
    ([0, 15, 1000, 1030], 3, (2, 1, 1)),
    ([0, 30, 1000, 1015], 3, (1, 1, 2)),
    ([0, 10], 1, (2,)),
    ([0, 10], 2, (1, 1)),
    ([0, 10, 1000], 2, (1, 2)),                # a lone press after the end
])
def test_a_press_on_a_sittings_last_instant_stays_in_that_sittings_bin(times, bins, want):
    s = PlayStats()
    for t in times:
        s.on_action(letter("a"), t)
    assert s.timeline(bins).presses == want


def promptly(work, seconds=20):
    """Run ``work``, and fail instead of hanging if it never returns."""
    out = []

    def run():
        try:
            out.append((work(), None))
        except BaseException as error:         # handed to the test below
            out.append((None, error))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    assert out, "never returned"
    if out[0][1] is not None:
        raise out[0][1]
    return out[0][0]


@pytest.fixture
def halvings(monkeypatch):
    """Widths halved from; a loop that spins is cut off, and no halving may
    find the histogram already over its limit."""
    from lilypad import stats as module
    real, seen = PlayStats._halve, []

    def halve(self):
        held = sum(len(run) for run in self._runs)
        assert held <= max(module.MAX_BUCKETS, len(self._runs)), "extended before halving"
        seen.append(self._bucket_w)
        assert len(seen) < 200, "halving for ever"
        real(self)

    monkeypatch.setattr(PlayStats, "_halve", halve)
    return seen


@pytest.mark.parametrize("max_breaks", [MAX_BREAKS, 3])
def test_fewer_buckets_than_sittings_never_spins(monkeypatch, halvings, max_breaks):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BUCKETS", 2)
    monkeypatch.setattr(module, "MAX_BREAKS", max_breaks)

    def work():
        s = PlayStats()
        for i in range(5):
            for t in (0, 5, 20):
                s.on_action(letter("a"), i * 1000 + t)
        return s

    s = promptly(work)
    kept = min(5, max_breaks + 1)
    assert s.presses == 15 and s.sittings == 5
    assert [sum(run) for run in s.press_runs()] == [3 * (6 - kept)] + [3] * (kept - 1)
    assert sum(s.timeline(10).presses) == pytest.approx(15)
    assert len(halvings) < 10


def test_a_join_makes_room_before_it_lays_the_second_sitting_down(monkeypatch, halvings):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BREAKS", 1)
    monkeypatch.setattr(module, "MAX_BUCKETS", 8)
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(0, 200)
    s.on_action(letter("a"), 1000)
    s.on_action(letter("a"), 1001)
    s.on_animal("owl", 2000)                   # the join: 41 buckets of 5 s would be needed
    assert halvings == [5.0, 10.0, 20.0]
    assert s._bucket_count == 6 and s.press_runs() == ((1, 0, 0, 0, 0, 2),)


def test_a_forgotten_break_joins_on_the_edge_it_really_has(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BREAKS", 1)
    s = PlayStats()
    for t in (HAIR, HAIR + 15, 2000, 2010, 3000, 3010):
        s.on_action(letter("a"), t)
    assert s.press_runs() == ((1, 0, 0, 2, 0, 1), (1, 0, 1))


def test_a_lone_animal_or_party_after_the_last_break_adds_no_empty_buckets():
    s = PlayStats()
    s.on_action(letter("a"), 0)
    s.on_party(0, 30)
    s.on_animal("owl", 500)                    # a break, and no press behind it
    assert s.press_runs() == ((1,),)


def test_a_press_that_arrives_late_goes_back_to_where_it_happened():
    s = PlayStats()
    s.on_party(0, 60)
    for t in (22, 7):                          # the clock stepped back between them
        s.on_action(letter("a"), t)
    assert s.press_runs() == ((0, 1, 0, 0, 1),)


HAIR = 1.06                                    # HAIR + 15 - HAIR is a hair under 15 s


def test_a_sitting_a_hair_short_of_an_edge_still_reaches_it():
    assert (HAIR + 15) - HAIR < 15
    s = PlayStats()
    s.on_action(letter("a"), HAIR)
    s.on_party(HAIR)
    s.party_playing(HAIR + 15)
    s.on_action(letter("a"), 500)              # alone, at the end: folded back
    assert s.press_runs() == ((1, 0, 0, 1),)


def test_the_last_instant_is_binned_by_the_sittings_end_not_the_buckets_edge():
    start = 17.02
    s = PlayStats()
    for t in (start, start + 15):              # its last bucket starts a hair after its end
        s.on_action(letter("a"), t)
    length = s.time_played
    assert length < 15 and length * 47 / length > 47
    assert sum(s.timeline(47).presses) == pytest.approx(2)    # rounding never runs off the last bin
    for t in (1000, 1015):
        s.on_action(letter("a"), t)
    assert s.timeline(2).presses == pytest.approx((2.0, 2.0))


def test_an_edge_is_still_an_edge_after_the_width_doubles(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_BUCKETS", 4)
    start = next(a / 100 for a in range(1, 5000) if (a / 100 + 40) - a / 100 < 40)
    s = PlayStats()
    for t in (start, start + 40):
        s.on_action(letter("a"), t)
    assert s.bucket_seconds == 20.0 and s.press_runs() == ((1, 0, 1),)


def test_spread_runs_from_the_first_tick_to_the_last_silences_included():
    s = PlayStats()
    assert s.spread == 0.0
    s.on_action(letter("a"), 50)
    s.on_action(letter("b"), 50)
    assert s.spread == 0.0 and s.presses == 2  # all in one moment
    s.on_action(Action(kind="hold_end", key="A"), 60)
    s.on_action(letter("a"), math.nan)
    assert s.spread == 0.0                     # neither is a tick
    s.on_action(letter("a"), 550)
    assert s.spread == 500.0 and s.time_played == 0
    s.on_animal("owl", 551)
    assert s.spread == 501.0
    s.on_party(560)
    s.party_playing(600)
    assert s.spread == 550.0
    s.on_action(letter("a"), 10)               # the clock never runs backwards
    assert s.spread == 550.0


def test_a_trailing_lone_press_is_folded_back_and_one_between_goes_on():
    s = PlayStats()
    for t in (0, 10, 500, 1000, 1010):         # 500 is alone, between two sittings
        s.on_action(letter("a"), t)
    assert s.press_runs() == ((1, 0, 1), (2, 0, 1))
    s.on_action(letter("a"), 2000)             # and one alone at the end
    s.on_action(letter("a"), 2000)
    assert len(s.timeline(1).breaks) == 1
    assert s.press_runs() == ((1, 0, 1), (2, 0, 3))


def test_a_lone_press_after_a_sitting_nobody_pressed_in_still_counts():
    s = PlayStats()
    s.on_party(0, 100)                         # watched, nothing pressed
    s.on_action(letter("a"), 500)
    assert s.press_runs() == ((0,) * 20 + (1,),) and s.timeline(1).breaks == ()


# -------------------------------- filtered and direct feeds must end up the same

DINOS = {"F7": "stegosaurus", "F8": "triceratops"}
ANIMALS = {"G": "giraffe", "L": "lion", **DINOS}
FRAME = 1 / 60


class Twin:
    """One mapper feeding a filtered PlayStats, frame by frame as the main loop
    does it: the party's frame, each key's actions and the animals they summon,
    the holds, ``settle``, then a party that starts. The same calls also go
    straight to a second PlayStats, and into a log that says which press of
    which key each belongs to, worked out here and not by the filter."""

    def __init__(self, combo):
        self.combo = combo
        self.filtered, self.direct = PlayStats(), PlayStats()
        self.play = ComboFilter(self.filtered, combo)
        self.mapper = KeyMapper()
        self.held = set()
        self.log = []                          # (method, args, owner)
        self.press_of = {}                     # key -> its latest press
        self.party_ends = None
        self.now = 0.0
        self.longest_wait = 0.0
        self.longest_line = 0

    def _tell(self, method, *args, owner=None):
        getattr(self.play, method)(*args)
        getattr(self.direct, method)(*args)
        self.log.append((method, args, owner))

    def _take(self, action, owner):
        self._tell("on_action", action, self.now, owner=owner)
        if action.kind == "letter" or (action.kind == "special" and action.key in DINOS):
            name = ANIMALS.get(action.key, "animal-" + action.key)
            self._tell("on_animal", name, self.now, owner=owner)

    def frame(self, now, *keys, party=None):
        self.now = now
        if self.party_ends is not None:
            self._tell("party_playing", now)
        for name, pressed in keys:
            (self.held.add if pressed else self.held.discard)(name)
            if pressed:
                self.press_of[name] = (name, len(self.log))
            for action in self.mapper.feed(KeyEvent(name, pressed, now)):
                self._take(action, self.press_of[name] if pressed else None)
        for action in self.mapper.poll_holds(now):
            self._take(action, self.press_of[action.key] if action.kind == "hold_start" else None)
        self.play.settle(frozenset(self.held))
        waiting = self.play._waiting
        self.longest_line = max(self.longest_line, len(waiting))
        if waiting:                            # the front is always a combo press still in doubt
            action, since = waiting[0][1]
            assert waiting[0][2] in self.play._doubt and action.key in self.held & set(self.combo)
            self.longest_wait = max(self.longest_wait, now - since)
        else:
            assert not self.held & set(self.combo)
        if party is not None:
            self._tell("on_party", now)
            self.party_ends = now + party
        elif self.party_ends is not None and now >= self.party_ends:
            self.party_ends = None

    def wait(self, t):
        """Nothing is pressed until ``t``; a party is watched frame by frame."""
        while self.party_ends is not None and self.now + FRAME < t:
            self.frame(self.now + FRAME)

    def leave(self):
        """The escape hatch fires. Returns the stats the session should give:
        the log without the latest press of each combo key that is down."""
        self.play.finish(frozenset(self.held))
        gesture = {self.press_of[key] for key in self.combo if key in self.held}
        expected = PlayStats()
        for method, args, owner in self.log:
            if owner not in gesture:
                getattr(expected, method)(*args)
        return expected

    def release_all(self, t, rng):
        names = sorted(self.held)
        rng.shuffle(names)
        for name in names:
            t += rng.choice([0.05, 1.0, 90.0])
            self.wait(t)
            self.frame(t, (name, False))
        return t

    def play_randomly(self, rng, keys, steps, t=0.0, parties=0.0):
        for _ in range(steps):
            t += rng.choice([0.02, 0.05, 0.2, 0.5, 2.0, 30.0, 61.0, 200.0])
            self.wait(t)
            batch = []
            for _ in range(rng.choice([0, 1, 1, 1, 1, 1, 1, 2, 3])):
                name = rng.choice(keys)
                down = name in self.held
                for key, pressed in batch:     # an earlier event of this very frame
                    down = pressed if key == name else down
                if not down:
                    batch.append((name, True))
                elif name not in self.combo or rng.random() < 0.15:     # combo keys stay down a while
                    batch.append((name, False))
                    if rng.random() < 0.2:     # up and down again before the next frame
                        batch.append((name, True))
            party = None
            if self.party_ends is None and rng.random() < parties:
                party = rng.choice([0.1, 0.5, 0.5, 2.0, 2.0, 5.0, 5.0, 65.0])
            self.frame(t, *batch, party=party)
        return t


def snapshot(s):
    return dict(presses=s.presses, time_played=s.time_played, sittings=s.sittings,
                longest=s.longest_streak, timeline=s.timeline(8), runs=s.press_runs(),
                animals=list(s.animal_counts.items()), letters=list(s.letter_counts.items()),
                found=s.letters_found, parties=s.parties, spread=s.spread, width=s.bucket_seconds)


COMBOS = [
    (COMBO, ["A", "B", "SPACE", "F7", "5"] + list(COMBO)),
    (("G", "L"), ["G", "L", "A", "B", "F7", "LEFTSHIFT"]),
]


@pytest.mark.parametrize("combo,keys", COMBOS, ids=["shifts", "letters"])
def test_once_every_key_is_up_the_filter_has_changed_nothing(combo, keys):
    long_waits = 0
    for seed in range(250):
        rng = random.Random(seed)
        twin = Twin(combo)
        t = twin.play_randomly(rng, keys, rng.randrange(1, 90))
        twin.release_all(t, rng)
        assert not twin.play._waiting, seed
        assert snapshot(twin.filtered) == snapshot(twin.direct), seed
        long_waits += twin.longest_wait > 60
    assert long_waits > 20                     # combo keys really were held for minutes


@pytest.mark.parametrize("combo,keys,sessions", [
    (COMBO, ["A", "B", "G", "SPACE"] + list(COMBO), 500),
    (("G", "L"), ["A", "G", "L", "SPACE", "LEFTSHIFT"], 150),
], ids=["shifts", "letters"])
def test_the_filter_leaves_out_exactly_the_presses_held_at_the_exit(combo, keys, sessions):
    seen = dict(exits=0, dropped=0, whole=0, kept_combo=0, party_in_line=0, long_waits=0)
    for seed in range(sessions):
        rng = random.Random(seed)
        twin = Twin(combo)
        t = twin.play_randomly(rng, keys, rng.randrange(0, 30), parties=0.1)
        way = rng.choice(["released", "as it is", "gesture", "gesture"])
        if way == "released":
            twin.release_all(t, rng)
            expected = twin.direct
        else:
            if way == "gesture":               # the parent adds the keys the child is not holding
                missing = [key for key in combo if key not in twin.held]
                rng.shuffle(missing)
                for key in missing:
                    t += rng.choice([0.02, 0.1, 0.6])
                    twin.wait(t)
                    twin.frame(t, (key, True), party=1.0 if twin.party_ends is None and rng.random() < 0.1 else None)
                for _ in range(rng.randrange(0, 12)):      # and the child plays on
                    t += rng.choice([0.05, 0.3, 1.0])
                    twin.wait(t)
                    key = rng.choice([k for k in keys if k not in combo])
                    twin.frame(t, (key, key not in twin.held))
            seen["exits"] += 1
            seen["whole"] += set(combo) <= twin.held
            seen["party_in_line"] += any(feed == twin.filtered.on_party for feed, _, _ in twin.play._waiting)
            expected = twin.leave()
            seen["dropped"] += expected.presses < twin.direct.presses
        assert snapshot(twin.filtered) == snapshot(expected), seed
        assert not twin.play._waiting and not twin.play._doubt, seed
        seen["kept_combo"] += any(owner and owner[0] in combo and owner != twin.press_of[owner[0]]
                                  for _, _, owner in twin.log)
        seen["long_waits"] += twin.longest_wait > 60
    assert min(seen.values()) >= 15, seen      # the sessions really hit these shapes


@pytest.mark.parametrize("combo,keys", COMBOS, ids=["shifts", "letters"])
def test_nothing_pressed_on_combo_keys_after_the_last_release_point_is_counted(combo, keys):
    for seed in range(150):
        rng = random.Random(seed)
        twin = Twin(combo)
        t = twin.play_randomly(rng, keys, rng.randrange(0, 40))
        t = twin.release_all(t, rng) + rng.choice([0.5, 30.0, 500.0])
        before = snapshot(twin.filtered)
        anchor = rng.choice(combo)             # this one never comes up again
        twin.frame(t, (anchor, True))
        others = [k for k in combo if k != anchor]
        for _ in range(rng.randrange(1, 20)):
            t += rng.choice([0.05, 0.5, 5.0, 90.0])
            name = rng.choice(others)
            twin.frame(t, (name, name not in twin.held))
        assert snapshot(twin.filtered) == before, seed
        assert snapshot(twin.direct) != before, seed     # there was something to leave out


def tap(twin, t, *names, down=0.1):
    for name in names:
        twin.frame(t, (name, True))
        twin.frame(t + down, (name, False))


def gesture(twin, t, *names, apart=0.05):
    for i, name in enumerate(names or twin.combo):
        twin.frame(t + i * apart, (name, True))


def test_a_shift_held_for_minutes_under_play_is_identical_to_the_direct_feed():
    twin = Twin(COMBO)
    tap(twin, 0, "A")
    tap(twin, 10, "A")
    twin.frame(50, ("LEFTSHIFT", True))
    tap(twin, 100, "B")
    tap(twin, 105, "B")
    assert twin.filtered.time_played == 10     # the rest waits for the Shift
    twin.frame(110, ("LEFTSHIFT", False))
    assert snapshot(twin.filtered) == snapshot(twin.direct)
    assert twin.filtered.time_played == 105 and twin.filtered.sittings == 1 and twin.filtered.presses == 5


def test_a_party_that_starts_under_a_held_backspace_keeps_the_sitting_whole():
    twin = Twin(COMBO)
    tap(twin, 0, "A")
    twin.frame(50, ("BACKSPACE", True))
    twin.frame(100, party=5.0)
    twin.wait(105)
    twin.frame(105)
    assert twin.longest_line == 4              # Backspace, its hold, the party, and one frame of it
    assert twin.filtered.parties == 0
    twin.frame(105.01, ("BACKSPACE", False))
    s = twin.filtered
    assert snapshot(s) == snapshot(twin.direct)
    assert s.time_played == pytest.approx(105) and s.sittings == 1 and s.parties == 1
    assert s.timeline(1).parties == (pytest.approx((100 / 105, 1.0)),)


@pytest.mark.parametrize("apart", [0.05, 1.0])
def test_leaving_an_untouched_keyboard_by_the_hatch_counts_nothing(apart):
    twin = Twin(COMBO)
    gesture(twin, 10, apart=apart)
    for tenth in range(1, 61):
        twin.frame(12 + tenth / 10)
    twin.leave()
    assert twin.direct.presses == 3
    assert snapshot(twin.filtered) == snapshot(PlayStats())


def leave_after(twin, start, seconds=5.0):
    """The parent keeps the combo down until the hatch fires; what was expected."""
    hatch, t = EscapeHatch(combo=twin.combo, hold_seconds=seconds), start
    while not hatch.update(frozenset(twin.held), t):
        t += 0.1
        twin.frame(t)
    expected = twin.leave()
    assert snapshot(twin.filtered) == snapshot(expected)
    return twin.filtered


def test_an_exit_while_the_child_rests_on_space():
    twin = Twin(COMBO)
    twin.frame(0.0, ("SPACE", True))
    gesture(twin, 0.1)
    s = leave_after(twin, 0.2)
    holds = [args[1] for method, args, _ in twin.log
             if method == "on_action" and args[0].kind == "hold_start" and args[0].key == "SPACE"]
    assert len(holds) == 1 and holds[0] >= 0.4         # it did arrive during the parent's hold
    assert s.presses == 1 and s.press_runs() == ((1,),)
    assert s.time_played == holds[0]           # the child's own hold is play, and no more is


def test_an_exit_while_the_child_taps_a_once():
    twin = Twin(COMBO)
    gesture(twin, 10.0)
    tap(twin, 12.0, "A")
    s = leave_after(twin, 12.1)
    assert s.presses == 1 and s.letter_counts == {"A": 1} and s.animal_counts == {"animal-A": 1}
    assert s.time_played == 0 and s.spread == 0


def test_an_exit_while_the_child_mashes():
    twin = Twin(COMBO)
    gesture(twin, 10.0)
    for i in range(300):
        tap(twin, 10.2 + i * 0.016, "ASDFGHJ"[i % 7], down=0.008)
    assert twin.play.stats.presses == 0 and twin.longest_line > 600
    s = leave_after(twin, 15.0, seconds=0.5)
    assert any(args[0].kind == "mash_start" for method, args, _ in twin.log if method == "on_action")
    assert s.presses == 300 == sum(s.letter_counts.values()) == sum(s.animal_counts.values())


def test_a_letter_key_combo_leaves_no_animal_and_no_time():
    twin = Twin(("G", "L"))
    gesture(twin, 1.0)
    leave_after(twin, 1.05)
    assert snapshot(twin.filtered) == snapshot(PlayStats())
    assert twin.direct.animals_seen == {"giraffe", "lion"}


def test_a_letter_key_combo_that_is_let_go_counts_in_full():
    twin = Twin(("G", "L"))
    gesture(twin, 1.0)
    twin.frame(3.0)
    twin.frame(4.0, ("G", False))
    twin.frame(4.5, ("L", False))
    s = twin.filtered
    assert snapshot(s) == snapshot(twin.direct)
    assert s.presses == 2 and s.letters_found == {"G", "L"} and s.animals_seen == {"giraffe", "lion"}


def test_taps_on_a_combo_key_count_and_the_three_held_presses_do_not():
    twin = Twin(COMBO)
    twin.frame(0.0, ("LEFTSHIFT", True))       # the child leans on it
    for i in range(5):
        tap(twin, 1.0 + i, "BACKSPACE")
    gesture(twin, 8.0, "RIGHTSHIFT", "BACKSPACE")
    s = leave_after(twin, 8.05)
    assert twin.direct.presses == 8 and s.presses == 5
    assert s.time_played == pytest.approx(4.0) and s.press_runs() == ((5,),)


def test_finish_without_the_held_keys_leaves_out_every_press_in_doubt():
    given, bare = PlayStats(), PlayStats()
    for stats, held in ((given, frozenset({"BACKSPACE"})), (bare, None)):
        play = ComboFilter(stats, COMBO)
        play.on_action(classify("LEFTSHIFT"), 1.0)     # up by now, but settle has not seen it
        play.on_action(classify("A"), 2.0)
        play.on_action(classify("BACKSPACE"), 3.0)
        play.finish(held)
        play.on_action(classify("B"), 4.0)     # nothing is left in doubt
    assert given.presses == 3 and given.time_played == 3
    assert bare.presses == 2 and bare.time_played == 2


def test_an_animal_after_the_frame_is_settled_is_not_the_combo_keys():
    for close in ("settle", "finish"):
        stats = PlayStats()
        play = ComboFilter(stats, COMBO)
        play.on_action(classify("BACKSPACE"), 1.0)
        play.settle(frozenset(COMBO))
        play.on_animal("owl", 2.0)             # not while Backspace was being handled
        play.finish(frozenset(COMBO))
        play.on_animal("fox", 3.0)
        assert stats.animal_counts == {"owl": 1, "fox": 1} and stats.presses == 0


def test_a_streamed_party_keeps_the_line_short_and_changes_nothing():
    twin = Twin(COMBO)
    tap(twin, 0, "A")
    twin.frame(20, ("LEFTSHIFT", True))
    twin.frame(30, party=90.0)                 # 5400 frames
    twin.wait(80)
    tap(twin, 80, "B")                         # a key in the middle splits the run of frames
    twin.wait(125)
    assert twin.party_ends is None
    assert sum(method == "party_playing" for method, _, _ in twin.log) > 5000
    # Shift, its hold, the party, frames, B and its animal, frames.
    assert twin.longest_line == len(twin.play._waiting) == 7
    twin.frame(130, ("LEFTSHIFT", False))
    assert snapshot(twin.filtered) == snapshot(twin.direct)
    assert twin.filtered.time_played == pytest.approx(120, abs=0.05) and twin.filtered.sittings == 1


def test_a_party_is_never_part_of_the_gesture():
    stats = PlayStats()
    play = ComboFilter(stats, COMBO)
    play.on_action(classify("BACKSPACE"), 1.0)
    play.on_party(1.0)                         # in the very frame of the press
    play.finish(frozenset(COMBO))
    assert stats.parties == 1 and stats.presses == 0


def test_two_parties_in_one_line_stay_two():
    twin = Twin(COMBO)
    twin.frame(0, ("LEFTSHIFT", True))
    twin.frame(10, party=2.0)
    twin.wait(20)
    twin.frame(20, party=3.0)
    twin.wait(30)
    twin.frame(30, ("LEFTSHIFT", False))
    assert snapshot(twin.filtered) == snapshot(twin.direct)
    assert twin.filtered.parties == 2 and len(twin.filtered.timeline(1).parties) == 2


def test_a_party_starting_while_a_combo_key_waits_keeps_the_sitting_whole():
    stats, direct = PlayStats(), PlayStats()
    play = ComboFilter(stats, COMBO)
    for s in (play, direct):
        s.on_action(letter("a"), 0)
        s.on_action(classify("LEFTSHIFT"), 50)
        s.on_party(100, 30)                    # with its length known in advance
    play.settle(frozenset())
    assert direct.time_played == 130           # A, Shift, party: one unbroken sitting
    assert snapshot(stats) == snapshot(direct)


def test_settle_releases_although_a_key_outside_the_combo_is_still_down():
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    shift = classify("LEFTSHIFT")
    play.on_action(shift, 1.0)
    play.settle(frozenset({"A"}))              # only combo keys keep it waiting
    assert spy.seen == [(shift, 1.0)]


# --- float edges in timeline(), found by the round-3 reviews ---------------

@pytest.mark.parametrize("times, bins, want", [
    ([0, 31.2, 100.3, 155.3], 3, (1, 2, 1)),               # the last bucket began 2e-14 s before the end
    ([0, 50, 110.01, 135.01], 3, (1, 1, 2)),               # a break a float's last bit past a bin's edge
    ([0, 2.67, 100, 130, 200, 221.78], 5, (3, 0, 1, 1, 1)),
])
def test_a_float_at_a_bins_edge_neither_moves_nor_loses_a_press(times, bins, want):
    s = PlayStats()
    for t in times:
        s.on_action(classify("A"), t)
    assert s.timeline(bins).presses == pytest.approx(want, abs=1e-9)
    for n in (1, 2, 3, 5, 7, 8, 48, 100):
        assert sum(s.timeline(n).presses) == pytest.approx(len(times), abs=1e-9), n


def test_timeline_keeps_every_press_on_a_centisecond_clock():
    """Times a real clock could give, where sums of floats land a hair off a bucket's edge."""
    rng, checked = random.Random(7), 0
    for _ in range(1500):
        t, times = 0.0, []
        for _ in range(rng.randrange(2, 14)):
            t = round(t + rng.choice([rng.randrange(1, 3000) / 100, 5.0, 15.0, 25.0, 30.0,
                                      61 + rng.randrange(0, 9000) / 100]), 2)
            times.append(t)
        s = PlayStats()
        for at in times:
            s.on_action(classify("A"), at)
        if not s.time_played:                              # lone presses only: no time to lay them on
            continue
        checked += 1
        for bins in (3, 5, 8, 48):
            got = s.timeline(bins).presses
            assert sum(got) == pytest.approx(len(times), abs=1e-6), (times, bins)
            assert min(got) >= 0.0
    assert checked > 1000


def test_the_fold_of_a_lone_last_press_cannot_make_the_list_endless():
    s = PlayStats()
    s.on_action(classify("A"), 0)
    s.on_party(0, 0)
    s.party_playing(7 * 24 * 3600)                         # a party no failsafe ended
    s.on_action(classify("A"), 7 * 24 * 3600 + 61)
    runs = s.press_runs()
    assert sum(map(sum, runs)) == s.presses == 2 and len(runs) == 1
    assert sum(len(run) for run in runs) <= 2 * MAX_BUCKETS
    assert runs[0][0] == 1 and runs[0][-1] == 1            # still first and last of the one sitting


def test_a_combo_key_pressed_again_in_one_poll_counts_its_first_press_at_once():
    stats = PlayStats()
    play = ComboFilter(stats, ("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE"))
    play.on_action(classify("LEFTSHIFT"), 1.0)             # down, up and down again before settle()
    assert stats.presses == 0 and len(play._waiting) == 1
    play.on_action(classify("LEFTSHIFT"), 1.2)
    assert stats.presses == 1                              # the first had come up: it was play
    assert len(play._waiting) == 1 and play._waiting[0][2] in play._doubt
    play.finish({"LEFTSHIFT"})                             # the second is the exit's
    assert stats.presses == 1


def test_a_combo_key_the_line_outgrew_is_play_and_an_exit_does_not_take_it_back(monkeypatch):
    from lilypad import stats as module
    monkeypatch.setattr(module, "MAX_WAITING", 4)
    stats = PlayStats()
    play = ComboFilter(stats, ("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE"))
    play.on_action(classify("LEFTSHIFT"), 0.0)             # leaned on, and never let go
    for i in range(6):
        play.on_action(classify("A"), 1.0 + i)
    assert stats.presses == 7                              # the line overflowed: the Shift was play
    play.on_action(classify("RIGHTSHIFT"), 10.0)
    play.on_action(classify("BACKSPACE"), 10.0)
    play.finish({"LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE"})
    assert stats.presses == 7 and stats.time_played == pytest.approx(6.0)

