"""PlayStats: pure, time-injected session counters for the parent's card."""

import builtins
import math
import random

import pytest

from lilypad.escape import EscapeHatch
from lilypad.input.base import KeyEvent
from lilypad.input.mapper import Action, KeyMapper, classify
from lilypad.stats import GAP_SECONDS, MAX_BREAKS, MAX_BUCKETS, MAX_WAITING, ComboFilter, PlayStats


def letter(ch):
    return classify(ch)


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


def test_another_key_releases_what_was_waiting_first_so_the_order_is_kept():
    spy = Spy()
    rig = Rig(spy)
    rig.down(1.0, "LEFTSHIFT")
    rig.frame(1.5)                             # its hold starts, and waits with it
    assert spy.seen == []
    rig.down(2.0, "A")                         # the child is playing: Shift was play too
    assert [(a.kind, a.key, t) for a, t in spy.seen] == [
        ("special", "LEFTSHIFT", 1.0), ("hold_start", "LEFTSHIFT", 1.5), ("letter", "A", 2.0)]
    assert [t for _, t in spy.seen] == sorted(t for _, t in spy.seen)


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


def test_waiting_actions_need_every_combo_key_up_and_keep_order_and_times():
    spy = Spy()
    rig = Rig(spy)
    rig.down(1.0, "BACKSPACE")
    rig.down(2.0, "LEFTSHIFT")
    rig.down(3.0, "RIGHTSHIFT")
    rig.up(3.1, "BACKSPACE")
    rig.up(3.2, "LEFTSHIFT")
    counted = [a for a, _ in spy.seen if a.kind not in ("hold_end", "mash_end")]
    assert counted == []                       # one combo key is still down
    rig.up(3.3, "RIGHTSHIFT")
    bases = [(a.key, t) for a, t in spy.seen if a.kind in ("special",)]
    assert bases == [("BACKSPACE", 1.0), ("LEFTSHIFT", 2.0), ("RIGHTSHIFT", 3.0)]
    # Everything that can count arrived, in the order and with the times it was made.
    live = [(a, t) for a, t in spy.seen if a.kind not in ("hold_end", "mash_end")]
    assert [a for a, _ in live] == [a for a in rig.produced if a.kind not in ("hold_end", "mash_end")]
    assert [t for _, t in live] == sorted(t for _, t in live)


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


def test_the_waiting_list_is_bounded_and_overflows_oldest_first():
    assert MAX_WAITING == 64
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    action = classify("BACKSPACE")
    for t in range(MAX_WAITING):
        play.on_action(action, t)
    assert spy.seen == []
    for t in range(MAX_WAITING, MAX_WAITING + 3):
        play.on_action(action, t)
    assert spy.seen == [(action, 0), (action, 1), (action, 2)]
    play.settle(frozenset())
    assert [t for _, t in spy.seen] == list(range(MAX_WAITING + 3))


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
    assert [a for a, _ in spy.seen if a.kind != "hold_end"] == []     # P is still down
    rig.up(9.5, "P")
    assert [(a.key, t) for a, t in spy.seen if a.kind == "letter"] == [("Q", 2.0), ("P", 3.0)]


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
    last = list(runs[-1])
    if model.tail:
        # The rules do not say which bucket a folded trailing press lands in:
        # only that it is the last sitting's. Take it out of one bucket.
        want = expected[-1]
        extra = [a - (want[i] if i < len(want) else 0) for i, a in enumerate(last)]
        assert len(last) >= len(want) and all(e >= 0 for e in extra)
        assert sum(extra) == model.tail and sum(1 for e in extra if e) == 1
        last = [a - e for a, e in zip(last, extra)]
        while last and not last[-1]:
            last.pop()
    assert [list(r) for r in runs[:-1]] + [last] == expected


def assert_bins_stay_in_their_sitting(s, model):
    """Choose the bin count that puts every break exactly on a bin edge, and
    check the presses before each one. Returns how many edges were checked.

    An edge whose earlier sitting has a press on its very last instant is left
    to ``test_a_press_on_a_sittings_last_instant_...`` (a reported defect).
    """
    quarters = [int(length * 4) for length, _ in model.sittings]
    step = math.gcd(*quarters)
    bins = sum(quarters) // step
    if bins > 20_000:
        return 0
    shares = s.timeline(bins).presses
    sums, checked, edge = model.sums(), 0, 0
    for k, (length, offsets) in enumerate(model.sittings[:-1]):
        edge += quarters[k] // step
        if length not in offsets:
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


@pytest.mark.xfail(strict=True, reason=(
    "timeline(): a press on a sitting's last instant is binned with "
    "nextafter(lo, 0) / total * bins, which rounds back up onto the edge, "
    "so it is counted in the next sitting's bin"))
def test_a_press_on_a_sittings_last_instant_stays_in_that_sittings_bin():
    s = PlayStats()
    for t in (0, 15, 1000, 1030):              # sittings of 15 s and 30 s
        s.on_action(letter("a"), t)
    assert s.timeline(3).breaks == pytest.approx((1 / 3,))
    assert s.timeline(3).presses == (2.0, 1.0, 1.0)     # today (1.0, 2.0, 1.0)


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
    runs = s.press_runs()                      # which bucket, no rule says
    assert len(runs) == 1 and sum(runs[0]) == 1 and s.timeline(1).breaks == ()


# -------------------------------- filtered and direct feeds must end up the same

DINOS = {"F7", "F8"}


class Twin:
    """One mapper feeding a filtered and an unfiltered PlayStats, frame by frame
    as the main loop does: each action, then the animal it summons, then holds,
    then ``settle``."""

    def __init__(self, combo):
        self.filtered, self.direct = PlayStats(), PlayStats()
        self.play = ComboFilter(self.filtered, combo)
        self.mapper = KeyMapper()
        self.held = set()
        self.longest_wait = 0.0

    def _take(self, actions, now):
        for action in actions:
            self.play.on_action(action, now)
            self.direct.on_action(action, now)
            if action.kind == "letter" or (action.kind == "special" and action.key in DINOS):
                self.play.on_animal("animal-" + action.key, now)
                self.direct.on_animal("animal-" + action.key, now)

    def frame(self, now, name=None, pressed=False):
        if name is not None:
            (self.held.add if pressed else self.held.discard)(name)
            self._take(self.mapper.feed(KeyEvent(name, pressed, now)), now)
        self._take(self.mapper.poll_holds(now), now)
        self.play.settle(frozenset(self.held))
        if self.play._waiting:
            self.longest_wait = max(self.longest_wait, now - self.play._waiting[0][2])

    def release_all(self, t, rng):
        names = sorted(self.held)
        rng.shuffle(names)
        for name in names:
            t += rng.choice([0.05, 1.0, 90.0])
            self.frame(t, name, False)
        return t

    def play_randomly(self, rng, keys, sticky, steps, t=0.0):
        for _ in range(steps):
            t += rng.choice([0.02, 0.05, 0.2, 0.5, 2.0, 30.0, 61.0, 200.0])
            name = rng.choice(keys + [None])
            if name is None:
                self.frame(t)
            elif name not in self.held:
                self.frame(t, name, True)
            elif name not in sticky or rng.random() < 0.15:   # combo keys stay down a while
                self.frame(t, name, False)
        return t


def snapshot(s):
    return dict(presses=s.presses, time_played=s.time_played, sittings=s.sittings,
                longest=s.longest_streak, timeline=s.timeline(8), runs=s.press_runs(),
                animals=list(s.animal_counts.items()), letters=list(s.letter_counts.items()),
                width=s.bucket_seconds)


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
        t = twin.play_randomly(rng, keys, set(combo), rng.randrange(1, 90))
        twin.release_all(t, rng)
        assert not twin.play._waiting, seed
        assert snapshot(twin.filtered) == snapshot(twin.direct), seed
        long_waits += twin.longest_wait > 60
    assert long_waits > 20                     # combo keys really were held for minutes


@pytest.mark.parametrize("combo,keys", COMBOS, ids=["shifts", "letters"])
def test_nothing_pressed_on_combo_keys_after_the_last_release_point_is_counted(combo, keys):
    for seed in range(150):
        rng = random.Random(seed)
        twin = Twin(combo)
        t = twin.play_randomly(rng, keys, set(combo), rng.randrange(0, 40))
        t = twin.release_all(t, rng) + rng.choice([0.5, 30.0, 500.0])
        before = snapshot(twin.filtered)
        anchor = rng.choice(combo)             # this one never comes up again
        twin.frame(t, anchor, True)
        others = [k for k in combo if k != anchor]
        for _ in range(rng.randrange(1, 20)):
            t += rng.choice([0.05, 0.5, 5.0, 90.0])
            name = rng.choice(others)
            twin.frame(t, name, name not in twin.held)
        assert snapshot(twin.filtered) == before, seed
        assert snapshot(twin.direct) != before, seed     # there was something to leave out


def test_a_letter_key_combo_leaves_no_animal_and_no_time():
    twin = Twin(("G", "L"))
    twin.frame(1.0, "G", True)
    twin.frame(1.05, "L", True)
    for tenth in range(1, 80):
        twin.frame(1.05 + tenth / 10)
    s = twin.filtered
    assert s.presses == 0 and s.time_played == 0 and s.sittings == 0
    assert s.animals_seen == frozenset() and s.letters_found == frozenset()
    assert twin.direct.animals_seen == {"animal-G", "animal-L"}


@pytest.mark.xfail(strict=True, reason=(
    "stats.on_party / party_playing bypass ComboFilter (__main__), so a party that starts "
    "while a combo key waits reaches the stats before the earlier key: not time order"))
def test_a_party_starting_while_a_combo_key_waits_keeps_the_sitting_whole():
    stats, direct = PlayStats(), PlayStats()
    play = ComboFilter(stats, COMBO)
    play.on_action(letter("a"), 0)
    direct.on_action(letter("a"), 0)
    play.on_action(classify("LEFTSHIFT"), 50)
    direct.on_action(classify("LEFTSHIFT"), 50)
    # A party the meter releases by itself (audio.tick), with no key press.
    # The main loop calls stats.on_party; follow it if parties move to the filter.
    getattr(play, "on_party", stats.on_party)(100)
    direct.on_party(100)
    play.settle(frozenset())
    assert direct.time_played == 100           # A, Shift, party: one unbroken sitting
    assert stats.time_played == direct.time_played


def test_settle_releases_although_a_key_outside_the_combo_is_still_down():
    spy = Spy()
    play = ComboFilter(spy, COMBO)
    shift = classify("LEFTSHIFT")
    play.on_action(shift, 1.0)
    play.settle(frozenset({"A"}))              # only combo keys keep it waiting
    assert spy.seen == [(shift, 1.0)]
