"""PlayStats: pure, time-injected session counters for the parent's card."""

import builtins
import math

import pytest

from lilypad.input.mapper import Action, classify
from lilypad.stats import GAP_SECONDS, PlayStats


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
