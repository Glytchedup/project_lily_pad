"""PlayStats: pure, time-injected session counters for the parent's card."""

import builtins
import math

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
    assert len(s._buckets) <= 32 and len(s._breaks) <= 8 and len(s._party_spans) <= 4
    tl = s.timeline(40)
    assert sum(tl.presses) == pytest.approx(s.presses) == 3000
    assert s.parties == 60 and len(tl.parties) == 4
    assert all(0.0 <= b <= 1.0 for b in tl.breaks)
    assert all(0.0 <= a <= b <= 1.0 for a, b in tl.parties)
    assert tl.longest is not None and 0.0 <= tl.longest[0] < tl.longest[1] <= 1.0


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


def test_other_keys_are_counted_at_once_while_a_combo_key_is_down():
    spy = Spy()
    rig = Rig(spy)
    rig.down(1.0, "LEFTSHIFT")
    rig.down(2.0, "A")
    assert spy.seen == [(classify("A"), 2.0)]
    rig.up(2.1, "A")                           # Shift still down: it keeps waiting
    assert len(spy.seen) == 1
    rig.up(2.5, "LEFTSHIFT")
    released = [(a.kind, a.key, t) for a, t in spy.seen[1:]]
    assert released == [("special", "LEFTSHIFT", 1.0), ("hold_start", "LEFTSHIFT", 2.0),
                        ("hold_end", "LEFTSHIFT", 2.5)]


def test_waiting_actions_need_every_combo_key_up_and_keep_order_and_times():
    spy = Spy()
    rig = Rig(spy)
    rig.down(1.0, "BACKSPACE")
    rig.down(2.0, "LEFTSHIFT")
    rig.down(3.0, "RIGHTSHIFT")
    rig.up(3.1, "BACKSPACE")
    rig.up(3.2, "LEFTSHIFT")
    assert spy.seen == []                      # one combo key is still down
    rig.up(3.3, "RIGHTSHIFT")
    bases = [(a.key, t) for a, t in spy.seen if a.kind in ("special",)]
    assert bases == [("BACKSPACE", 1.0), ("LEFTSHIFT", 2.0), ("RIGHTSHIFT", 3.0)]
    # Everything combo-keyed arrived, in the order and with the times it was made.
    assert [a for a, _ in spy.seen] == rig.produced
    assert [t for _, t in spy.seen] == sorted(t for _, t in spy.seen)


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
    assert spy.seen == []                      # P is still down
    rig.up(9.5, "P")
    assert [(a.key, t) for a, t in spy.seen if a.kind == "letter"] == [("Q", 2.0), ("P", 3.0)]
