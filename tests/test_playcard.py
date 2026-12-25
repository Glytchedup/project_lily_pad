"""What the "Today's play" card says, and the contract its build keeps."""

import collections
import dataclasses
import inspect
import logging
import math
import random
import time
import types

import pygame
import pytest

from lilypad import stats as stats_module
from lilypad.effects import album, animal_art, animal_specs, painted, playcard, typeface
from lilypad.effects.animals import ANIMAL_LETTERS
from lilypad.input.mapper import classify
from lilypad.stats import PlayStats
from tools.art import card_preview

SIZE = (1280, 720)
BIG = (1920, 1080)
SMALL = (480, 270)
SIZES = (BIG, SIZE, (800, 1000), SMALL, (320, 240))
DEMOS = ("typical", "zero", "first_minute", "full", "one_party", "marathon")
BUSY_LAYERS = ["story", "favourite", "axis", "bars", "callouts", "alphabet"]
LAYERS = {
    "typical": BUSY_LAYERS,
    "zero": ["story", "cast A-M", "cast N-Z"],
    "first_minute": ["story", "favourite", "axis", "bars", "alphabet"],
    "full": BUSY_LAYERS,
    "one_party": BUSY_LAYERS,
    "marathon": BUSY_LAYERS,
}


@pytest.fixture(scope="module", autouse=True)
def painted_art():
    """The shipped art route; put back whatever the run had."""
    previous = animal_art._art_mode
    animal_art.set_art_mode("painted")
    yield
    animal_art.set_art_mode(previous)


@pytest.fixture(scope="module")
def demo():
    return card_preview.sessions()          # a build only reads them: see the determinism test


@pytest.fixture
def marks(monkeypatch):
    trace = []
    monkeypatch.setattr(playcard, "TRACE", trace)
    return trace


@pytest.fixture
def said(monkeypatch):
    """Every string set on the card, as ``(tag, text, colour)``."""
    out = []
    real = playcard._Page.text

    def text(page, tag, face, string, colour, *args):
        out.append((tag, string, colour))
        return real(page, tag, face, string, colour, *args)

    monkeypatch.setattr(playcard._Page, "text", text)
    return out


@pytest.fixture
def strict(monkeypatch):
    """A section that fails is normally only logged; here it fails the test."""
    def boom(message, *args):
        raise AssertionError(message % args)

    monkeypatch.setattr(playcard.log, "exception", boom)


def words(said, tag):
    return [string for t, string, _ in said if t == tag]


def rects(marks, tag):
    return [r for t, r in marks if t == tag]


def play(*sittings, letters="ABC", animals=()):
    """``sittings`` are ``(seconds, step)``: a press every ``step`` seconds, then a long silence."""
    stats, t, i = PlayStats(), 0.0, 0
    for seconds, step in sittings:
        for k in range(round(seconds / step) + 1):
            stats.on_action(classify(letters[i % len(letters)].lower()), t + k * step)
            i += 1
        t += seconds + 500.0
    for name in animals:
        stats.on_animal(name, t - 500.0)
    return stats


def pixels(surface):
    return pygame.image.tobytes(surface, "RGBA")


def snapshot(build):
    return [pixels(build.base)] + [(x.name, x.pos, x.start, x.duration, x.rise, x.slide, x.wipe,
                                    pixels(x.surface)) for x in build.layers]


# --- copy ---------------------------------------------------------------------

@pytest.mark.parametrize("n,text", [
    (0, "no parties"), (1, "one party"), (2, "two parties"), (13, "thirteen parties"),
    (20, "twenty parties"), (21, "21 parties"), (101, "101 parties"),
])
def test_counts_are_words_up_to_twenty(n, text):
    assert playcard._count(n, "party", "parties") == text


@pytest.mark.parametrize("n,text", [
    (0, "0 key presses"), (1, "1 key press"), (2, "2 key presses"), (1213, "1,213 key presses"),
])
def test_key_presses_are_numbered_and_plural(n, text):
    assert playcard._presses(n) == text


@pytest.mark.parametrize("sittings,parties,sentence", [
    (1, 0, "of play in one sitting"),
    (2, 0, "of play in two sittings"),
    (1, 1, "of play in one sitting, with one party earned"),
    (3, 2, "of play in three sittings, with two parties earned"),
])
def test_the_hero_reads_on_into_one_sentence(said, strict, sittings, parties, sentence):
    stats = play(*[(120, 4)] * sittings)
    for _ in range(parties):
        stats.on_party(stats._last)
    playcard.build_card(SMALL, stats)
    assert words(said, "sentence") == [sentence]
    assert "".join(words(said, "hero")) == playcard.format_duration(stats.time_played).replace(" ", "")


def test_presses_with_no_measurable_time_are_a_quick_hello(said, strict):
    stats = PlayStats()
    stats.on_action(classify("a"), 5.0)
    build = playcard.build_card(SMALL, stats)
    assert words(said, "sentence") == ["of play, a quick hello"]
    assert words(said, "hero") == ["0", "min"]
    assert words(said, "heading")[:2] == ["1 key press", "and then all was still"]
    assert [layer.name for layer in build.layers] == ["story", "hello", "alphabet"]
    assert words(said, "tick") == []


@pytest.mark.parametrize("found,heading", [
    ("A", "1 of 26 letters found"),
    ("ABCDEFGHIJKLMNOPQRSTUVWXY", "25 of 26 letters found"),
    ("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "All 26 letters found"),
])
def test_the_alphabet_heading(said, strict, found, heading):
    playcard.build_card(SMALL, play((100, 2), letters=found))
    assert heading in words(said, "heading")
    assert sum("letters found" in h for h in words(said, "heading")) == 1


@pytest.mark.parametrize("sittings,context", [
    ([(100, 2)], []),
    ([(100, 2), (100, 2)], ["with a gap wherever play stopped"]),
])
def test_the_ribbon_heading_mentions_gaps_only_when_there_are_some(said, strict, sittings, context):
    stats = play(*sittings)
    playcard.build_card(BIG, stats)
    head = playcard._presses(stats.presses) + ("," if context else "")
    assert words(said, "heading")[:1 + len(context)] == [head, *context]


# --- what is on the card ------------------------------------------------------

def test_the_empty_card_is_one_line_over_the_whole_shadowed_cast(demo, marks, said, strict):
    playcard.build_card(BIG, demo["zero"])
    tags = collections.Counter(tag for tag, _ in marks)
    assert tags == {"title": 1, "hero": 1, "sentence": 1, "missing": 26, "letter": 26}
    assert words(said, "hero") == ["No play yet"]


@pytest.mark.parametrize("name", [n for n in DEMOS if n != "zero"])
def test_the_most_met_animals_are_ranked_and_the_first_stands(demo, marks, said, strict, monkeypatch, name):
    stood = []
    real = playcard._stand
    monkeypatch.setattr(playcard, "_stand", lambda page, who: stood.append(who) or real(page, who))
    stats = demo[name]
    playcard.build_card(BIG, stats)
    ranked = sorted(stats.animal_counts.items(), key=lambda item: -item[1])[:4]
    assert words(said, "name") == [playcard.animal_title(n) for n, _ in ranked]
    unit = " time" if ranked[0][1] == 1 else " times"          # said once, on the first row
    assert words(said, "count") == [f"{times:,}{unit if row == 0 else ''}" for row, (_, times) in enumerate(ranked)]
    assert stood == [stats.favourite]
    for tag in ("medallion", "bar"):
        assert len(rects(marks, tag)) == len(ranked)
    assert len(rects(marks, "figure")) == len(rects(marks, "footline")) == 1
    widths = [r.w for r in rects(marks, "bar")]
    assert widths == sorted(widths, reverse=True)
    of_all = f"of {len(stats.animal_counts)} animals"
    assert (of_all in words(said, "heading")) == (len(stats.animal_counts) > 4)


@pytest.mark.parametrize("name", DEMOS[:1] + DEMOS[2:])
def test_both_shelves_hold_the_whole_alphabet_lit_where_found(demo, marks, said, strict, monkeypatch, name):
    dimmed = {}
    real = playcard._creature
    stats = demo[name]

    def creature(animal, box, *, dim=False, root=None):
        if box == (90, 56):                                  # the shelf box at 1920x1080
            dimmed[animal] = dim
        return real(animal, box, dim=dim, root=root)

    monkeypatch.setattr(playcard, "_creature", creature)
    playcard.build_card(BIG, stats)
    found = set(stats.letters_found)
    assert len(rects(marks, "shelf")) == 2
    figures = rects(marks, "found") + rects(marks, "missing")
    per_shelf = collections.Counter(r.bottom for r in figures)
    assert sorted(per_shelf.items()) == [(y, 13) for y in playcard.SHELVES]
    assert (len(rects(marks, "found")), len(rects(marks, "missing"))) == (len(found), 26 - len(found))
    letters = [(string, colour) for tag, string, colour in said if tag == "letter"]
    assert [string for string, _ in letters] == list(ANIMAL_LETTERS)
    assert {s for s, colour in letters if colour == playcard.MOON} == found
    assert dimmed == {animal: letter not in found for letter, animal in ANIMAL_LETTERS.items()}


@pytest.mark.parametrize("name", ["typical", "one_party"])
def test_only_the_favourites_letter_is_underlined(demo, marks, said, strict, name):
    playcard.build_card(BIG, demo[name])
    letter = next(k for k, v in ANIMAL_LETTERS.items() if v == demo[name].favourite)
    ink = rects(marks, "letter")[list(ANIMAL_LETTERS).index(letter)]
    (line,) = rects(marks, "underline")
    assert abs(line.x - ink.x) <= 1 and 0 <= line.top - ink.bottom < 30


def party_claims(marks, said):
    """(parties named on the ribbon, totals written in the heading)."""
    return (len(rects(marks, "tent")), words(said, "party"),
            [h for h in words(said, "heading") if h.endswith((" party", " parties"))])


@pytest.mark.parametrize("name,named", [
    ("typical", True), ("one_party", True), ("full", False), ("marathon", False),
])
def test_every_party_is_named_on_the_ribbon_or_totalled_in_the_heading(demo, marks, said, strict, name, named):
    parties = demo[name].parties
    playcard.build_card(BIG, demo[name])
    tents, flags, totals = party_claims(marks, said)
    if named:
        assert flags == ["Party"] * parties and tents == parties and totals == []
    else:
        assert flags == [] and tents > 0
        assert totals == [f"{parties} parties"]


def test_one_unnamed_party_is_totalled_in_the_singular(marks, said, strict):
    """A party so early in a long day that its tent has no room for the word."""
    stats = play((2, 1))
    stats.on_party(3.0)
    for t in range(4, 3600, 3):
        stats.on_action(classify("b"), float(t))
    playcard.build_card(BIG, stats)
    tents, flags, totals = party_claims(marks, said)
    assert (tents, flags, totals) == (1, [], ["1 party"])


def test_parties_that_share_a_tent_are_still_each_counted(marks, said, strict):
    stats = play((300, 3))
    stats.on_party(stats._last)
    stats.on_party(stats._last)
    playcard.build_card(BIG, stats)
    tents, flags, totals = party_claims(marks, said)
    assert (tents, flags, totals) == (1, [], ["2 parties"])


@pytest.mark.parametrize("name", ["zero", "first_minute"])
def test_no_party_claims_without_a_party(demo, marks, said, strict, name):
    playcard.build_card(BIG, demo[name])
    assert party_claims(marks, said) == (0, [], [])
    assert not rects(marks, "burst")


def test_the_longest_stretch_is_marked_only_between_sittings(demo, marks, said, strict):
    playcard.build_card(BIG, demo["first_minute"])
    assert not rects(marks, "span") and not words(said, "longest") and not rects(marks, "gap")
    stats = demo["typical"]
    playcard.build_card(BIG, stats)
    assert words(said, "longest") == ["Longest stretch ", playcard.format_duration(stats.longest_streak)]
    assert rects(marks, "span")


# --- the ribbon's arithmetic --------------------------------------------------

def ribbon(stats):
    return playcard._Ribbon(playcard._Page(pygame.Surface(BIG), None), stats)


def bar_marks(monkeypatch, r):
    """Draw the bars and return [(x, colour, height)] for each column."""
    colours, out = {}, []
    real_cap, real_blit = playcard._cap, playcard._Page.blit

    def cap(d, colour, wash=0):
        surface = real_cap(d, colour, wash)
        colours[id(surface)] = (surface, colour)
        return surface

    def blit(page, tag, image, topleft, area=None):
        if id(image) in colours:
            out.append((topleft[0], colours[id(image)][1], r.base - topleft[1]))
        return real_blit(page, tag, image, topleft, area)

    with monkeypatch.context() as patch:
        patch.setattr(playcard, "_cap", cap)
        patch.setattr(playcard._Page, "blit", blit)
        playcard._bars(playcard._Page(pygame.Surface(BIG), None), r)
    return out


def bar_columns(monkeypatch, r):
    return [(x, colour) for x, colour, _ in bar_marks(monkeypatch, r)]


@pytest.mark.parametrize("name", [n for n in DEMOS if n != "zero"])
def test_the_columns_add_up_to_every_press(demo, name):
    r = ribbon(demo[name])
    assert sum(r.values) == pytest.approx(demo[name].presses)
    assert len(r.values) == r.bins and min(r.values) >= 0


@pytest.mark.parametrize("name", [n for n in DEMOS if n != "zero"])
def test_runs_and_gaps_are_consistent(demo, name):
    r = ribbon(demo[name])
    assert len(r.edges) == len(demo[name].timeline(1).breaks)
    assert len(r.runs) == len(r.edges) + 1
    ends = [x for run in r.runs for x in run]
    assert ends == sorted(ends) and len(set(ends)) == len(ends)     # ordered, apart, never empty
    assert (ends[0], ends[-1]) == (r.x0, r.x1)
    assert all(b - a == r.gap for (_, a), (b, _) in zip(r.runs, r.runs[1:]))


# equal halves of a long day put the break in the middle of a 30 s column
@pytest.mark.parametrize("first,second", [((1995, 1.0), (1995, 15.0)), ((1995, 15.0), (1995, 1.0)),
                                          ((600, 1.0), (640, 20.0))])
def test_no_column_mixes_the_two_sides_of_a_break(first, second):
    r = ribbon(play(first, second))
    (edge,) = r.edges
    true = [round(s / step) + 1 for s, step in (first, second)]
    assert [sum(r.values[:edge]), sum(r.values[edge:])] == true


@pytest.mark.parametrize("lengths", [(200, 500, 300), (600, 200, 100), (100, 200, 700)])
def test_gold_columns_are_exactly_the_longest_stretch(monkeypatch, lengths):
    r = ribbon(play(*[(s, 3) for s in lengths]))
    longest = lengths.index(max(lengths))
    spans = [0, *r.edges, r.bins]
    first, last = spans[longest], spans[longest + 1]
    assert (r.first, r.last) == (first, last)
    columns = bar_columns(monkeypatch, r)
    gold = [x for x, colour in columns if colour == playcard.GOLD]
    assert len(gold) == sum(v >= 0.15 for v in r.values[first:last])
    assert len(columns) == sum(v >= 0.15 for v in r.values)
    left, right = r.at(first, True), r.at(last)
    assert all(left <= x < right for x in gold)
    assert all(not left <= x < right for x, colour in columns if colour != playcard.GOLD)


def test_one_sitting_has_no_gold_column(demo, monkeypatch):
    columns = bar_columns(monkeypatch, ribbon(demo["first_minute"]))
    assert columns and {colour for _, colour in columns} == {playcard.BLUE}


# --- the build contract -------------------------------------------------------

@pytest.mark.parametrize("name", DEMOS)
def test_layers_obey_the_entrance_contract(demo, strict, name):
    build = playcard.build_card(SIZE, demo[name])
    card = pygame.Rect((0, 0), SIZE)
    assert build.base.get_size() == SIZE
    assert 1 <= len(build.layers) <= 6
    for layer in build.layers:
        assert layer.duration > 0 and layer.start >= 0, layer.name
        assert layer.start + layer.duration <= playcard.ENTRANCE_SECONDS + 1e-9, layer.name
        assert layer.surface.get_flags() & pygame.SRCALPHA, layer.name
        assert card.contains(pygame.Rect(layer.pos, layer.surface.get_size())), layer.name


def least_alpha(surface):
    return min(pixels(surface)[3::4])


def test_the_gradient_base_is_opaque(demo, strict, tmp_path):
    base = playcard.build_card(SIZE, demo["typical"], root=tmp_path).base
    assert least_alpha(base) == 255


@pytest.mark.parametrize("size", [SIZE, BIG, (800, 1000)])
def test_the_painted_base_is_opaque(demo, strict, size):
    # The backdrop is painted with per-pixel alpha and, rescaled, comes out a shade see-through.
    base = playcard.build_card(size, demo["typical"]).base
    assert not base.get_flags() & pygame.SRCALPHA and least_alpha(base) == 255


@pytest.mark.parametrize("name", ["typical", "zero", "marathon"])
def test_the_build_is_deterministic_and_render_card_is_its_final_frame(demo, name):
    before = demo[name].timeline(64), demo[name].animal_counts, demo[name].presses
    first, second = (playcard.build_card(SIZE, demo[name]) for _ in range(2))
    assert snapshot(first) == snapshot(second)
    assert pixels(playcard.render_card(SIZE, demo[name])) == pixels(first.final())
    assert (demo[name].timeline(64), demo[name].animal_counts, demo[name].presses) == before


def test_a_build_never_draws_on_the_frames_the_app_holds(demo):
    animal_art.set_art_mode("painted")                 # decode afresh: no earlier build's marks on them
    names = [n for n in ANIMAL_LETTERS.values() if painted.has(n)]
    held = {n: painted.native_frame(n) for n in names}
    before = {n: pixels(s) for n, s in held.items()}
    for stats in demo.values():
        playcard.build_card(SIZE, stats)
    assert [n for n in names if pixels(held[n]) != before[n]] == []
    assert all(painted.native_frame(n) is held[n] for n in names)


# --- halt ---------------------------------------------------------------------

def test_a_build_told_to_stop_before_it_starts_loads_nothing(demo, monkeypatch):
    loaded = []
    monkeypatch.setattr(album, "load_backdrop", lambda *a: loaded.append(a))
    assert playcard.render_card(SMALL, demo["typical"], halt=lambda: True) is None
    assert loaded == []


def test_halt_at_any_point_stops_the_build_for_good(demo):
    def build(stop):
        calls = []

        def halt():
            calls.append(1)
            return len(calls) >= stop

        return playcard.build_card(SMALL, demo["typical"], halt=halt), len(calls)

    built, total = build(10 ** 6)
    assert built is not None and total > 26
    for stop in range(1, total + 1):
        result, calls = build(stop)
        assert result is None and calls == stop, stop


@pytest.mark.parametrize("name", ["typical", "zero"])
def test_halt_is_polled_before_every_picture_and_section(demo, monkeypatch, name):
    events = []

    def spy(function_name):
        real = getattr(playcard, function_name)

        def wrapped(*args, **kwargs):
            events.append(function_name)
            return real(*args, **kwargs)

        monkeypatch.setattr(playcard, function_name, wrapped)

    for function_name in ("_creature", "_hero", "_favourites", "_axis", "_bars", "_callouts",
                          "_alphabet", "_nothing", "_waiting"):
        spy(function_name)
    playcard.build_card(SMALL, demo[name], halt=lambda: events.append("halt") or False)
    work = [i for i, event in enumerate(events) if event != "halt"]
    assert events.count("_creature") >= 26
    assert [events[i] for i in work if events[i - 1] != "halt"] == []


# --- degrading alone ----------------------------------------------------------

def test_a_root_with_no_album_and_no_fonts_still_builds(demo, strict, tmp_path):
    for name in DEMOS:
        build = playcard.build_card(SIZE, demo[name], root=tmp_path)
        assert [layer.name for layer in build.layers] == LAYERS[name], name
        assert build.base.get_at((0, 0))[:3] == (12, 19, 38)       # the gradient's top


@pytest.mark.parametrize("mode", ["painted", "traced", "drawn"])
def test_every_art_mode_builds_every_session(demo, marks, strict, mode):
    previous = animal_art._art_mode
    animal_art.set_art_mode(mode)
    try:
        for name in DEMOS:
            marks.clear()
            build = playcard.build_card(SIZE, demo[name])
            assert [layer.name for layer in build.layers] == LAYERS[name], name
            assert len(rects(marks, "found")) + len(rects(marks, "missing")) == 26
            assert all(r.w > 1 and r.h > 1 for r in rects(marks, "found") + rects(marks, "missing"))
    finally:
        animal_art.set_art_mode(previous)


@pytest.mark.parametrize("mode,source,loader", [
    ("painted", painted, "native_frame"), ("drawn", animal_art, "animal_sprite"),
])
def test_one_unreadable_picture_costs_that_picture_only(demo, marks, strict, monkeypatch, caplog,
                                                        mode, source, loader):
    stats = demo["typical"]
    broken, real = stats.favourite, getattr(source, loader)

    def load(name, *args):
        if name == broken:
            raise OSError("bad frame")
        return real(name, *args)

    previous = animal_art._art_mode
    monkeypatch.setattr(album, "_portraits", {})       # or the fallback sticker outlives this test
    animal_art.set_art_mode(mode)
    try:
        monkeypatch.setattr(source, loader, load)
        build = playcard.build_card(SIZE, stats)
    finally:
        animal_art.set_art_mode(previous)
    assert [layer.name for layer in build.layers] == BUSY_LAYERS
    assert len(rects(marks, "figure")) == 1 and len(rects(marks, "medallion")) == 4
    assert len(rects(marks, "found")) + len(rects(marks, "missing")) == 26
    assert all(r.w > 1 and r.h > 1 for r in rects(marks, "figure") + rects(marks, "found"))
    assert f"No figure for {broken}" in caplog.text


@pytest.mark.parametrize("function,section", [
    ("_hero", "story"), ("_favourites", "favourite"), ("_bars", "bars"), ("_alphabet", "alphabet"),
])
def test_a_section_that_cannot_be_drawn_is_logged_and_left_out(demo, monkeypatch, caplog, function, section):
    def broken(*args):
        raise RuntimeError("no ink")

    monkeypatch.setattr(playcard, function, broken)
    build = playcard.build_card(SIZE, demo["typical"])
    assert [layer.name for layer in build.layers] == [n for n in BUSY_LAYERS if n != section]
    failures = [r for r in caplog.records if r.name == playcard.log.name and r.exc_info]
    assert len(failures) == 1 and f"the {section} section" in failures[0].getMessage()


# --- sizes --------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_every_session_builds_at_every_size_with_its_marks_on_the_card(demo, marks, strict, size):
    card = pygame.Rect((0, 0), size)
    for name in DEMOS:
        marks.clear()
        build = playcard.build_card(size, demo[name])
        assert build.base.get_size() == size
        assert [layer.name for layer in build.layers] == LAYERS[name], name
        assert [(tag, r) for tag, r in marks if not card.contains(r)] == [], name


# --- face crops ---------------------------------------------------------------

def test_every_face_row_is_a_real_animal_with_sane_fractions():
    known = set(animal_specs.SPECS) | set(painted._rows())
    assert set(playcard._FACE) <= known
    for name, row in playcard._FACE.items():
        assert len(row) == 3 and all(0 < v <= 1 for v in row), name


def test_every_painted_letter_animal_has_a_face_row():
    cast = [n for n in ANIMAL_LETTERS.values() if painted.has(n)]
    assert len(cast) == 26
    assert set(cast) - set(playcard._FACE) == set()


# --- sessions built to order --------------------------------------------------

def session(times, parties=(), letters="ABCDEFG"):
    """Presses at ``times``; ``parties`` are ``(when, seconds)``, fed in time order."""
    stats = PlayStats()
    events = sorted([(t, 0, 0.0) for t in times] + [(t, 1, seconds) for t, seconds in parties])
    for i, (t, is_party, seconds) in enumerate(events):
        if is_party:
            stats.on_party(t, seconds)
        else:
            stats.on_action(classify(letters[i % len(letters)].lower()), t)
    return stats


def built(sittings, parties=()):
    """``sittings`` are press times measured from each sitting's own start; ``parties`` are
    ``(sitting, offset, seconds)``. Returns the stats and what was put in: the length of every
    sitting and, per party, ``(sitting, offset / length)``. A silence of 500 s separates them."""
    times, events, starts, lengths, t = [], [], [], [], 0.0
    for i, presses in enumerate(sittings):
        here = [(offset, seconds) for j, offset, seconds in parties if j == i]
        starts.append(t)
        lengths.append(max([presses[-1]] + [offset + seconds for offset, seconds in here]))
        times += [t + p for p in presses]
        events += [(t + offset, seconds) for offset, seconds in here]
        t += lengths[-1] + 500.0
    stats = session(times, events)
    assert stats.time_played == pytest.approx(sum(lengths))
    return stats, lengths, [(i, offset / lengths[i]) for i, offset, _ in parties]


def every(step, seconds):
    return [float(k * step) for k in range(int(seconds // step))] + [float(seconds)]


def crowded(parties=()):
    """Twenty one-second sittings and one of five minutes: the floor of one column each gives the
    short ones far more width than their time, so a place worked out from time alone is wrong."""
    return built([[0.0, 1.0]] * 20 + [every(5, 300)], parties)


def seeded(seed):
    rng = random.Random(seed)
    count = rng.randint(2, 12)
    lengths = rng.sample(range(10, 900, 13), count)                # all different: one is longest
    sittings = [every(rng.randint(2, 8), length) for length in lengths]
    parties = []
    for i in rng.sample(range(count), rng.randint(2, min(5, count))):
        moments = sorted({0.0, sittings[i][len(sittings[i]) // 2], sittings[i][-1]})
        for offset in rng.sample(moments, rng.randint(1, 2)):
            # short: parties never overlap, nor change which sitting is the longest
            parties.append((i, offset, float(rng.randint(1, 2))))
    return built(sittings, parties)


SEEDS = range(40)


def drawn(marks, r, *sections):
    """Draw those sections of an already laid out ribbon and return their marks."""
    marks.clear()
    page = playcard._Page(pygame.Surface(BIG), None)
    for section in sections:
        section(page, r)
    return list(marks)


def inside(run, a, b):
    return run[0] <= a and b <= run[1]


# --- the gold never crosses a gap ---------------------------------------------

@pytest.mark.parametrize("times,longest", [
    ([0, 2] + [100 + 2 * i for i in range(90)], 1),       # a two-second start, then three minutes
    ([0, 1, 100, 120], 1),                                # a sitting far shorter than a column
])
def test_gold_stays_on_its_own_side_of_the_gap(monkeypatch, marks, times, longest):
    r = ribbon(session(times))
    assert len(r.runs) == 2
    assert (r.first, r.last) == (r.bounds[longest], r.bounds[longest + 1])
    assert r.span == r.runs[longest]
    gold = [x for x, colour in bar_columns(monkeypatch, r) if colour == playcard.GOLD]
    assert gold and all(inside(r.runs[longest], x, x + r.thick) for x in gold)


@pytest.mark.parametrize("seed", SEEDS)
def test_gold_is_the_columns_of_the_longest_sitting_and_no_other(seed):
    stats, lengths, _ = seeded(seed)
    r = ribbon(stats)
    longest = lengths.index(max(lengths))
    assert len(r.runs) == len(lengths)
    assert (r.first, r.last) == (r.bounds[longest], r.bounds[longest + 1])
    assert r.span == r.runs[longest]


def test_gold_follows_the_sitting_where_time_and_columns_disagree(monkeypatch):
    r = ribbon(crowded()[0])
    assert (r.first, r.last) == (r.bounds[20], r.bins) and r.span == r.runs[20]
    columns = bar_columns(monkeypatch, r)
    assert all((colour == playcard.GOLD) == inside(r.runs[20], x, x + r.thick) for x, colour in columns)


def test_gold_snaps_to_its_sitting_even_if_the_stretch_is_a_hair_wide():
    stats = built([every(3, 100), every(3, 400), every(3, 100)])[0]

    def timeline(bins=48):
        line = stats.timeline(bins)
        lo, hi = line.longest
        return dataclasses.replace(line, longest=(lo - 1e-9, hi + 1e-9))    # rounding, either way

    names = ("time_played", "presses", "parties", "longest_streak", "sittings", "bucket_seconds", "press_runs")
    hair = types.SimpleNamespace(timeline=timeline, **{n: getattr(stats, n) for n in names})
    r = ribbon(hair)
    assert (r.first, r.last) == (r.bounds[1], r.bounds[2])


def test_without_gaps_the_gold_sits_at_the_longest_stretch_in_time():
    times = [k * 200 + j * 3 for k in range(50) for j in range(6)]
    times += [30 * 200 + 15 + j * 3 for j in range(1, 40)]       # the thirty-first sitting is longest
    stats = session(times)
    r = ribbon(stats)
    start, end = stats.timeline(1).longest
    assert not r.broken
    assert r.first <= start * r.bins < r.first + 1
    assert r.last - 1 < end * r.bins <= r.last


# --- party tents --------------------------------------------------------------

def test_a_party_straddling_nothing_keeps_to_its_sitting(marks):
    stats = session([0, 8, 150, 303], parties=[(150, 150)])
    r = ribbon(stats)
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    assert len(r.runs) == 2 and inside(r.runs[1], tent.left, tent.right)


def check_tents(marks, r, lengths, parties):
    tents = [(t.left, t.right) for t in rects(drawn(marks, r, playcard._bars), "tent")]
    homes = []
    for a, b in tents:
        (home,) = [i for i, run in enumerate(r.runs) if inside(run, a, b)]
        assert b > a
        homes.append(home)
    assert set(homes) == {i for i, _ in parties}
    for i, fraction in parties:                      # and each is where in that sitting it happened
        left, right = r.runs[i]
        at = left + fraction * (right - left)
        assert any(a - r.pitch - 2 <= at <= b + r.pitch + 2 for a, b in tents), (i, fraction)


@pytest.mark.parametrize("seed", SEEDS)
def test_every_tent_stands_in_the_sitting_that_earned_it(marks, seed):
    stats, lengths, parties = seeded(seed)
    check_tents(marks, ribbon(stats), lengths, parties)


@pytest.mark.parametrize("offset", [0.0, 150.0, 298.0])
def test_a_tent_is_placed_within_its_sitting_not_along_total_time(marks, offset):
    stats, lengths, parties = crowded([(20, offset, 2.0)])
    r = ribbon(stats)
    check_tents(marks, r, lengths, parties)
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    a, b = tent_columns(r, 20, offset, 2)
    assert (tent.left, tent.right) == (r.at(a, True), r.at(b))


def tent_columns(r, sitting, offset, seconds):
    """The columns a party touches: from the one it starts in to the one it ends in, at least one,
    never past its sitting."""
    low, high = r.bounds[sitting], r.bounds[sitting + 1]
    a = min(high - 1, low + int(offset // r.per))
    return a, min(high, max(a + 1, low + math.ceil((offset + seconds) / r.per)))


def partied(seed):
    """Several sittings with whole-second presses; in some, one party each, all of one length."""
    rng = random.Random(seed)
    seconds = rng.randint(1, 40)
    sittings, parties = [], []
    for i in range(rng.randint(2, 9)):
        length = rng.randint(100, 900) * (6 if seed % 4 == 0 else 1)
        sittings.append(sorted({0, length, *range(0, length, rng.randint(3, 20))}))
        if i == 0 or rng.random() < 0.6:
            parties.append((i, rng.randint(0, length - seconds - 1), seconds))
    stats = built([[float(t) for t in times] for times in sittings],
                  [(i, float(at), float(n)) for i, at, n in parties])[0]
    return stats, sittings, parties


@pytest.mark.parametrize("seed", SEEDS)
def test_every_press_made_during_a_party_stands_under_its_tent(monkeypatch, marks, seed):
    """Up to, not including, the party's last instant: see the test of that instant below."""
    stats, sittings, parties = partied(seed)
    r = ribbon(stats)
    assert r.broken and len(r.tents) == len(parties)
    tents = [(t.left, t.right) for t in rects(drawn(marks, r, playcard._bars), "tent")]
    assert tents == r.tents
    bars = [x for x, _ in bar_columns(monkeypatch, r)]
    widths = []
    for (i, at, seconds), (a, b) in zip(parties, tents):
        assert inside(r.runs[i], a, b)                          # never out of its sitting
        first, last = tent_columns(r, i, at, seconds)
        assert (a, b) == (r.at(first, True), r.at(last))
        widths.append(last - first)
        assert round((b - a) / r.pitch) == last - first
        during = [t for t in sittings[i] if at <= t < at + seconds]
        for t in during:
            column = r.bounds[i] + int(t // r.per)
            assert r.values[column] > 0
            x = r.at(column, True) + round((r.pitch - r.thick) / 2)
            assert x in bars and a <= x and x + r.thick <= b, (t, at, seconds)
    assert max(widths) - min(widths) <= 1                       # equal parties, near equal tents


def test_the_party_sessions_put_presses_under_tents_in_grouped_columns():
    """Or the test above proves less than it says."""
    seen = [(partied(seed), ribbon(partied(seed)[0])) for seed in SEEDS]
    assert any(r.per > stats.bucket_seconds for (stats, _, _), r in seen)
    assert sum(any(at <= t < at + n for t in sittings[i]) for (_, sittings, parties), _ in seen
               for i, at, n in parties) > 40


def test_a_tent_stops_where_its_party_does():
    """A party is the time up to its last instant: a press made on that instant, when it is also
    a column's edge, opens the column after the tent."""
    r = ribbon(built([every(5, 30)], [(0, 10.0, 10.0)])[0])
    ((a, b),) = r.tents

    def bar(t):
        return r.at(int(t // r.per), True) + round((r.pitch - r.thick) / 2)

    assert a <= bar(10) and bar(15) + r.thick <= b         # every press while the music played
    assert bar(20) >= b                                    # and not the one made as it stopped


def test_a_tent_never_leaves_its_sitting_even_for_a_span_that_would():
    """The stats never report a party past its sitting's end, so only a stand-in can."""
    stats = built([every(5, 100), every(5, 100)])[0]

    def timeline(bins=48):
        line = stats.timeline(bins)
        (edge,) = line.breaks
        return dataclasses.replace(line, parties=((edge - 0.05, edge + 0.02),))

    names = ("time_played", "presses", "longest_streak", "sittings", "bucket_seconds", "press_runs")
    over = types.SimpleNamespace(timeline=timeline, parties=1, **{n: getattr(stats, n) for n in names})
    r = ribbon(over)
    ((a, b),) = r.tents
    assert inside(r.runs[0], a, b) and b == r.runs[0][1]


# a start, then an end, that lands a float's hair off its column's edge
@pytest.mark.parametrize("first,second,offset", [(20, 35, 10), (20, 65, 35)], ids=["start", "end"])
def test_a_tent_on_a_columns_edge_is_not_widened_by_rounding(first, second, offset):
    r = ribbon(built([every(5, first), every(5, second)], [(1, float(offset), 5.0)])[0])
    a, b = tent_columns(r, 1, offset, 5)
    assert b - a == 1 and r.tents == [(r.at(a, True), r.at(b))]


@pytest.mark.parametrize("sitting", [0, 1])
def test_a_party_on_the_last_press_of_a_sitting_keeps_one_column_of_it(marks, sitting):
    stats, lengths, parties = built([every(5, 300)] * 3, [(sitting, 300.0, 1.0)])
    r = ribbon(stats)
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    assert inside(r.runs[sitting], tent.left, tent.right) and tent.w >= int(r.pitch)


def test_a_party_of_no_length_stays_with_the_sitting_that_earned_it(marks):
    r = ribbon(session([0, 50, 100, 600, 650, 700], parties=[(100, 0.0)]))
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    assert inside(r.runs[0], tent.left, tent.right)


@pytest.mark.parametrize("sitting", [0, 1])
def test_a_party_of_no_length_on_any_break_belongs_before_it(marks, sitting):
    """On the last press of a sitting, which is where the next one starts along played time."""
    stats = built([every(5, 300)] * 3, [(sitting, 300.0, 0.0)])[0]
    ((start, end),) = stats.timeline(1).parties
    assert start == end == stats.timeline(1).breaks[sitting]
    r = ribbon(stats)
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    assert inside(r.runs[sitting], tent.left, tent.right) and tent.right == r.runs[sitting][1]


# --- party bursts ---------------------------------------------------------------

def test_party_bursts_stay_inside_the_ribbons_ends(marks):
    """Parties on the first and last instant of a long day: their tents are too short to centre on."""
    r = ribbon(session(every(5, 3000), parties=[(0, 1.0), (3000, 1.0)]))
    assert not r.named and len(r.tents) == 2
    (a, b), (c, d) = r.tents
    assert (a + b - r.icon) // 2 < r.x0 and (c + d - r.icon) // 2 > r.x1 - r.icon     # both need holding
    bursts = rects(drawn(marks, r, playcard._callouts), "burst")
    assert [(x.left, x.right) for x in bursts] == [(r.x0, r.x0 + r.icon), (r.x1 - r.icon, r.x1)]


# --- time labels --------------------------------------------------------------

def labels(marks, said, r):
    """The time labels the axis writes, as ``[(text, rect)]``."""
    said.clear()
    found = rects(drawn(marks, r, playcard._axis), "tick")
    return list(zip(words(said, "tick"), found))


def ends(marks, said, r):
    """The axis-end names, as ``{text: rect}``."""
    said.clear()
    found = rects(drawn(marks, r, playcard._axis), "end")
    return dict(zip(words(said, "end"), found))


def assert_names_the_axis_ends(named, r):
    assert list(named) == ["Start", "End"]
    assert abs(named["Start"].left - r.x0) <= 1 and abs(named["End"].right - r.x1) <= 1
    assert named["End"].left > named["Start"].right


def assert_labels_inside_runs(written, r):
    for text, rect in written:
        assert sum(inside(run, rect.left, rect.right) for run in r.runs) == 1, (text, rect, r.runs)


def test_no_label_is_written_across_a_gap(marks, said):
    r = ribbon(session([0, 59, 120, 180, 181]))
    assert_names_the_axis_ends(ends(marks, said, r), r)
    written = labels(marks, said, r)
    assert len(r.runs) == 2
    assert_labels_inside_runs(written, r)


@pytest.mark.parametrize("seed", SEEDS)
def test_labels_keep_to_their_runs_in_seeded_sessions(marks, said, seed):
    r = ribbon(seeded(seed)[0])
    assert_names_the_axis_ends(ends(marks, said, r), r)
    written = labels(marks, said, r)
    assert_labels_inside_runs(written, r)
    axis = rects(marks, "end")
    assert not any(rect.colliderect(end) for _, rect in written for end in axis)
    ground = rects(marks, "ground")
    assert [(g.left, g.right) for g in ground] == r.runs
    for tick in rects(marks, "tick mark"):
        assert any(inside(run, tick.left, tick.right) for run in r.runs)


def test_each_minute_label_sits_over_its_moment_in_the_right_sitting(marks, said):
    r = ribbon(built([every(5, 300), every(5, 300)])[0])
    assert_names_the_axis_ends(ends(marks, said, r), r)
    written = dict(labels(marks, said, r))
    assert list(written) == ["2 min", "4 min", "6 min", "8 min"]
    for minutes, i in ((2, 0), (4, 0), (6, 1), (8, 1)):
        left, right = r.runs[i]
        at = left + (minutes * 60 - 300 * i) / 300 * (right - left)
        assert abs(written[f"{minutes} min"].centerx - at) <= r.pitch + 1, minutes


def test_a_minute_label_is_placed_within_its_sitting_not_along_total_time(marks, said):
    r = ribbon(crowded()[0])
    written = dict(labels(marks, said, r))
    left, right = r.runs[20]
    at = left + (120 - 20) / 300 * (right - left)
    assert abs(written["2 min"].centerx - at) <= r.pitch + 1


def test_a_moment_on_a_break_is_labelled_where_the_next_sitting_starts(marks, said):
    r = ribbon(built([every(2, 60), every(2, 60)])[0])
    written = dict(labels(marks, said, r))
    assert abs(written["1 min"].left - r.runs[1][0]) <= 3


@pytest.mark.parametrize("times,short", [
    ([0, 1] + [100 + 5 * i for i in range(200)], 0),
    ([5 * i for i in range(200)] + [2000, 2001], 1),
])
def test_the_axis_ends_are_named_even_under_a_tiny_sitting(marks, said, times, short):
    """Start and End name the axis, not a sitting, so they may run on under a gap."""
    r = ribbon(session(times))
    named = ends(marks, said, r)
    assert_names_the_axis_ends(named, r)
    word, run = list(named.values())[short], r.runs[short]
    assert word.w > run[1] - run[0] and not inside(run, word.left, word.right)


def test_end_is_written_only_if_it_clears_start(marks, said):
    seen = set()
    for width in range(120, 420, 2):
        size = (width, width * 9 // 16)
        page = playcard._Page(pygame.Surface(size), None)
        r = playcard._Ribbon(page, session([0, 5.0]))
        face = page.font("text", playcard.LABEL)
        room = r.x1 - r.x0 - face.size("End")[0] - face.size("Start")[0] - page.n(24)
        if -4 <= room < 0:                         # ink is a little narrower than a word's advance
            continue
        written = ["Start", "End"] if room >= 0 else ["Start"]
        marks.clear()
        said.clear()
        playcard._axis(page, r)
        assert words(said, "end") == written, (size, room)
        assert len(rects(marks, "end")) == len(written)
        seen.add(len(written))
    assert seen == {1, 2}


# --- honest gaps --------------------------------------------------------------

def short_sittings(n, presses=2):
    return session([k * 200 + j * 3 for k in range(n) for j in range(presses)])


@pytest.mark.parametrize("size", [BIG, SIZE])
@pytest.mark.parametrize("count", range(2, 13))
def test_a_few_sittings_each_stand_apart(marks, said, strict, size, count):
    stats = short_sittings(count, presses=5)
    page = playcard._Page(pygame.Surface(size), None)
    r = playcard._Ribbon(page, stats)
    assert len(r.runs) == count and r.gap >= page.n(8)
    playcard.build_card(size, stats)
    assert len(rects(marks, "gap")) == count - 1
    assert all(g.w >= page.n(8) for g in rects(marks, "gap"))
    assert "with a gap wherever play stopped" in words(said, "heading")


@pytest.mark.parametrize("count,gapped", [(30, True), (41, True), (42, False), (50, False)])
def test_gaps_are_drawn_only_while_they_can_be_seen(marks, said, strict, count, gapped):
    stats = short_sittings(count, presses=6)
    r = ribbon(stats)
    assert r.broken is gapped and len(r.runs) == (count if gapped else 1)
    playcard.build_card(BIG, stats)
    assert len(rects(marks, "gap")) == (count - 1 if gapped else 0)
    context = "with a gap wherever play stopped" if gapped else "with the pauses closed up"
    assert words(said, "heading")[1] == context
    if gapped:
        assert 10 <= r.gap <= 40 and r.gap * (count - 1) <= (playcard.RIGHT - playcard.LEFT) / 4


def test_dropped_breaks_mean_no_gaps_and_the_true_number_of_sittings(marks, said, strict, monkeypatch):
    monkeypatch.setattr(stats_module, "MAX_BREAKS", 3)
    stats = short_sittings(6, presses=5)
    assert len(stats.timeline(1).breaks) == 3 and stats.sittings == 6
    r = ribbon(stats)
    assert not r.broken and len(r.runs) == 1
    playcard.build_card(BIG, stats)
    assert words(said, "sentence") == ["of play in six sittings"]
    assert words(said, "heading")[1] == "with the pauses closed up"


def test_the_sentence_counts_more_sittings_than_the_breaks_kept(said, strict):
    stats = short_sittings(300)
    assert len(stats.timeline(1).breaks) == stats_module.MAX_BREAKS
    playcard.build_card(BIG, stats)
    assert words(said, "sentence") == ["of play in 300 sittings"]
    assert words(said, "heading")[1] == "with the pauses closed up"


# --- columns ------------------------------------------------------------------

def room_for(sittings):
    """How many 12 px columns a 1920x1080 ribbon holds once its gaps are taken out."""
    full = playcard.RIGHT - playcard.LEFT
    gap = min(40, full // 4 // (sittings - 1)) if sittings > 1 else 0
    return (full - gap * (sittings - 1)) // 12


def check_columns(stats):
    r = ribbon(stats)
    drawn_sittings = len(r.bounds) - 1
    assert drawn_sittings == len(r.marks) - 1 and r.bins >= drawn_sittings
    assert r.bounds[0] == 0 and r.bounds[-1] == r.bins
    assert all(b > a for a, b in zip(r.bounds, r.bounds[1:]))
    assert r.bins <= max(drawn_sittings, room_for(drawn_sittings))
    assert r.thick >= 1 and r.pitch >= r.thick + 1
    assert len(r.values) == r.bins and sum(r.values) == pytest.approx(stats.presses)
    return r


@pytest.mark.parametrize("seed", SEEDS)
def test_columns_keep_their_rules_in_seeded_sessions(seed):
    stats, lengths, _ = seeded(seed)
    r = check_columns(stats)
    assert len(r.bounds) == len(lengths) + 1


@pytest.mark.parametrize("name", [n for n in DEMOS if n != "zero"])
def test_columns_keep_their_rules_in_every_demo(demo, name):
    check_columns(demo[name])


def test_two_presses_five_seconds_apart_are_two_bars(monkeypatch):
    r = ribbon(session([0, 5.0]))
    assert r.bins == 2 and len(bar_columns(monkeypatch, r)) == 2


def test_sittings_shorter_than_one_slice_still_get_a_column_each():
    stats = session([k * 300 + j for k in range(12) for j in (0, 1)])
    r = check_columns(stats)
    assert r.bins == 12 and r.values == [2] * 12


def test_a_long_sitting_has_no_column_thinner_than_a_bar(monkeypatch):
    r = ribbon(session(every(5, 2000)))
    room = room_for(1)
    assert room // 2 < r.bins <= room and r.pitch >= 12
    xs = [x for x, _ in bar_columns(monkeypatch, r)]
    assert all(b - a >= r.thick + 1 for a, b in zip(xs, xs[1:]))


@pytest.mark.parametrize("seed", SEEDS)
def test_no_bar_is_drawn_in_a_gap(monkeypatch, seed):
    r = ribbon(seeded(seed)[0])
    for x, _ in bar_columns(monkeypatch, r):
        assert any(inside(run, x, x + r.thick) for run in r.runs), x


# --- columns: whole presses, sitting by sitting --------------------------------

def uneven(seed):
    """``(stats, presses)``: per sitting, the press times from its own start. Pauses inside a
    sitting are random; a length ends in .5, so it never falls on a slice boundary."""
    rng = random.Random(seed)
    scale = 8 if seed % 3 == 0 else 1                  # long days, where the slices have doubled
    sittings = []
    for _ in range(rng.randint(1, 12)):
        length = rng.randint(3, 900 * scale) + 0.5
        times, t = [0.0], rng.randint(0, 40)
        while t < length:
            times.append(float(t))
            t += rng.randint(0, 40)
        sittings.append(times + [length])
    return built(sittings)[0], sittings


def columns_for(sittings, fine, group):
    return [-(-(int(times[-1] // fine) + 1) // group) for times in sittings]


@pytest.mark.parametrize("seed", SEEDS)
def test_every_column_is_a_whole_number_of_presses_from_its_own_sitting(seed):
    stats, sittings = uneven(seed)
    r = ribbon(stats)
    assert r.broken is (len(sittings) > 1)
    fine, room = stats.bucket_seconds, room_for(len(sittings))
    group = next(g for g in range(1, 10 ** 6) if sum(columns_for(sittings, fine, g)) <= room)
    columns = columns_for(sittings, fine, group)
    assert r.per == group * fine                       # the smallest group that fits
    assert [b - a for a, b in zip(r.bounds, r.bounds[1:])] == columns and min(columns) >= 1
    assert r.bins == sum(columns) <= room
    assert all(value == int(value) for value in r.values)
    for i, (times, run) in enumerate(zip(sittings, stats.press_runs(), strict=True)):
        mine = r.values[r.bounds[i]:r.bounds[i + 1]]
        assert sum(mine) == sum(run) == len(times), i
        hits = collections.Counter(int(t // r.per) for t in times)
        assert mine == [hits[j] for j in range(columns[i])], i


def test_sittings_a_whole_number_of_slices_long_keep_their_last_press():
    """(125 + 145 + 70) s: as floats, one share of the total comes to a hair under its slices."""
    sittings = [every(5, length) for length in (125, 145, 70)]
    stats = built(sittings)[0]
    r = ribbon(stats)
    assert any(int((b - a) * stats.time_played / 5.0) < len(times) - 1         # the case is real
               for a, b, times in zip(r.marks, r.marks[1:], sittings))
    assert [b - a for a, b in zip(r.bounds, r.bounds[1:])] == [26, 30, 15]
    assert r.values == [1] * 71


def test_the_seeded_sessions_reach_grouping_and_doubled_slices():
    """Or the test above proves less than it says."""
    ribbons = [(stats, ribbon(stats)) for stats, _ in map(uneven, SEEDS)]
    groups = {r.per / stats.bucket_seconds for stats, r in ribbons}
    assert 1 in groups and len(groups) > 2
    assert {stats.bucket_seconds for stats, _ in ribbons} > {stats_module.BUCKET_SECONDS}


@pytest.mark.parametrize("seed", SEEDS)
def test_a_moment_sits_so_many_seconds_into_its_own_sitting(seed):
    stats, _ = uneven(seed)
    r = ribbon(stats)
    line = stats.timeline(1)
    starts = [0.0, *line.breaks]
    rng = random.Random(seed)
    moments = sorted([rng.random() for _ in range(200)] + starts + [1.0]
                     + [max(0.0, b - 1e-6) for b in line.breaks])
    places = [r.slot(f) for f in moments]
    for f, place in zip(moments, places):
        i = sum(1 for b in line.breaks if b <= f)
        into = (f - starts[i]) * stats.time_played / r.per
        assert place == pytest.approx(r.bounds[i] + min(r.bounds[i + 1] - r.bounds[i], into), abs=1e-6), f
    assert all(b >= a - 1e-9 for a, b in zip(places, places[1:]))


def test_a_party_watched_after_the_last_press_has_columns_of_its_own():
    """The sitting is as long as the watching, not as the key presses."""
    stats = built([[0.0, 7.0], [0.0, 7.0]], [(0, 7.0, 200.5)])[0]
    r = ribbon(stats)
    assert stats.bucket_seconds == 5.0 and r.per == 5.0
    assert r.bounds == [0, 42, 44]                              # 207.5 s and 7 s of play
    assert r.values == [1, 1] + [0] * 40 + [1, 1]


def test_two_presses_five_seconds_apart_are_two_equal_bars(monkeypatch):
    r = ribbon(session([0, 5.0]))
    assert r.values == [1, 1] and r.bins == 2
    heights = [height for _, _, height in bar_marks(monkeypatch, r)]
    assert len(heights) == 2 and heights[0] == heights[1] == playcard.BAR_MAX


def test_bars_of_two_presses_each_side_of_a_break_are_equal(monkeypatch):
    r = ribbon(session([0, 1.1, 87, 87.02]))
    assert r.broken and r.values == [2, 2] and r.bounds == [0, 1, 2]
    heights = [height for _, _, height in bar_marks(monkeypatch, r)]
    assert len(heights) == 2 and heights[0] == heights[1]


def test_a_short_sitting_keeps_its_own_presses():
    r = ribbon(session([0, 1, 100, 120]))
    assert [sum(r.values[a:b]) for a, b in zip(r.bounds, r.bounds[1:])] == [2, 2]


def test_runs_that_do_not_match_the_breaks_are_not_laid_apart():
    """Defensive: PlayStats keeps the two aligned, so only a stand-in can break it."""
    stats = short_sittings(3, presses=5)
    names = ("time_played", "presses", "parties", "longest_streak", "sittings", "bucket_seconds", "timeline")
    short = types.SimpleNamespace(press_runs=lambda: stats.press_runs()[:-1],
                                  **{n: getattr(stats, n) for n in names})
    r = ribbon(short)
    assert r.broken is False and r.values == list(stats.timeline(r.bins).presses)


def few_slices(monkeypatch):
    monkeypatch.setattr(stats_module, "MAX_BREAKS", 3)
    return session([k * 200 + j * 7 for k in range(9) for j in range(k + 2)])


@pytest.mark.parametrize("make", [
    lambda monkeypatch: short_sittings(50, presses=6),       # more gaps than can be seen
    few_slices,                                              # the stats kept only the newest breaks
], ids=["too many sittings", "breaks dropped"])
def test_without_gaps_the_bars_are_the_timeline(monkeypatch, make):
    stats = make(monkeypatch)
    r = ribbon(stats)
    assert r.broken is False and len(r.runs) == 1 and r.gap == 0
    assert r.bins == min(room_for(1), int(stats.time_played // stats.bucket_seconds) + 1)
    assert r.values == list(stats.timeline(r.bins).presses)
    assert sum(r.values) == pytest.approx(stats.presses)


@pytest.mark.parametrize("make", [
    lambda: uneven(5)[0], lambda: seeded(3)[0], lambda: crowded()[0], lambda: short_sittings(30),
], ids=["uneven", "seeded", "crowded", "thirty"])
@pytest.mark.parametrize("size", [BIG, SIZE, (800, 1000)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_every_gap_on_a_card_is_the_same_width(size, make):
    r = playcard._Ribbon(playcard._Page(pygame.Surface(size), None), make())
    assert r.broken and len(r.runs) > 1
    assert {b - a for (_, a), (b, _) in zip(r.runs, r.runs[1:])} == {r.gap}


# --- longest stretch ----------------------------------------------------------

def longest_marks(marks, said):
    return ([s for s in (string for _, string, _ in said) if "Longest stretch" in s],
            rects(marks, "longest"))


@pytest.mark.parametrize("name", ["typical", "full", "one_party", "marathon"])
def test_the_longest_stretch_is_worded_exactly_once(demo, marks, said, strict, name):
    playcard.build_card(BIG, demo[name])
    worded, found = longest_marks(marks, said)
    assert len(worded) == 1 and len(found) == 2
    assert words(said, "longest")[1] == playcard.format_duration(demo[name].longest_streak)


def test_a_wide_bracket_holds_its_own_words(demo, marks, said, strict):
    r = ribbon(demo["one_party"])
    assert r.inline and r.key_at is None
    playcard.build_card(BIG, demo["one_party"])
    for rect in rects(marks, "longest"):
        assert inside(r.span, rect.left, rect.right) and abs(rect.centery - playcard.SPAN_Y) < 20


def test_a_narrow_bracket_is_keyed_on_the_heading_line(demo, marks, said, strict):
    r = ribbon(demo["marathon"])
    assert not r.inline and r.key_at is not None
    playcard.build_card(BIG, demo["marathon"])
    found = rects(marks, "longest")
    assert len(found) == 2 and all(abs(t.bottom - playcard.RIBBON_HEAD_Y) < 15 for t in found)
    assert words(said, "longest")[0] == "Longest stretch"
    glyph = [s for s in rects(marks, "span") if s.bottom <= playcard.RIBBON_HEAD_Y]
    assert len(glyph) == 3 and all(r.key_at <= s.left and s.right <= found[0].left for s in glyph)
    heading_right = max(h.right for h in rects(marks, "heading")
                        if abs(h.bottom - playcard.RIBBON_HEAD_Y) < 15)
    assert heading_right < r.key_at and found[1].right <= playcard.RIGHT


@pytest.mark.parametrize("span", [(150, 190), (900, 1000), (1700, 1770)])
def test_a_bracket_with_no_room_for_a_word_anywhere_is_drawn_bare(marks, said, span):
    """Nothing is written beside it: the old words next to the bracket are gone."""
    r = ribbon(session([0, 1, 100, 120]))
    r.inline, r.valued, r.key_at, r.span = False, False, None, span
    said.clear()
    made = drawn(marks, r, playcard._callouts)
    assert not rects(made, "longest") and words(said, "longest") == []
    a, b = span
    rule, left, right = rects(made, "span")
    assert (rule.left, rule.right) == (a, b) and (left.left, right.right) == (a, b)
    assert left.h == right.h > rule.h


def long_sittings():
    """Eight sittings of over an hour with twelve parties: a long total, five figures of presses."""
    stats, t = PlayStats(), 0.0
    for i in range(8):
        for k in range(3001):
            stats.on_action(classify("a"), t + k * 4000 / 3000)
        stats.on_party(t + 4000)
        if i < 4:
            stats.on_party(t + 4000)
        t += 4500.0
    return stats


def two_short_sittings():
    return play((10, 5), (10, 5))


GAPS = "with a gap wherever play stopped"


def stretches(*lengths):
    """Two sittings, ``(seconds, step)`` each."""
    return lambda: play(*lengths)


SHORT_FIVE_TWO = stretches((5, 1), (2, 1))

# Each found by searching sessions of two sittings and the card sizes for that outcome.
# ``(session, card size, what the heading says about the gaps)``
OUTCOMES = {
    "inline": [(stretches((600, 3), (100, 3)), BIG, GAPS), (stretches((5, 1), (600, 3)), (160, 90), "")],
    "valued": [(SHORT_FIVE_TWO, BIG, GAPS), (SHORT_FIVE_TWO, SIZE, GAPS), (SHORT_FIVE_TWO, (800, 1000), GAPS),
               (stretches((5, 1), (50, 1)), (160, 90), "")],
    "key": [(stretches((5, 1), (5, 1)), BIG, GAPS), (stretches((5, 1), (5, 1)), SIZE, GAPS),
            (stretches((5, 1), (5, 1)), SMALL, GAPS), (two_short_sittings, BIG, GAPS)],
    "key, note dropped": [(long_sittings, BIG, ""), (long_sittings, SIZE, ""), (SHORT_FIVE_TWO, (320, 240), "")],
    "bare": [(SHORT_FIVE_TWO, (160, 90), ""), (SHORT_FIVE_TWO, (96, 54), ""), (long_sittings, (200, 112), ""),
             (long_sittings, (248, 139), GAPS)],      # no room for the key either way: the note stays
}
# inline, valued, keyed, "longest" on the heading and on the bracket, "span" marks in the key
# and on the bracket
EXPECTED = {
    "inline": (True, False, False, [], ["words", "value"], 0, 4),
    "valued": (False, True, True, ["Longest stretch"], ["value"], 3, 4),
    "key": (False, False, True, ["Longest stretch", "value"], [], 3, 3),
    "key, note dropped": (False, False, True, ["Longest stretch", "value"], [], 3, 3),
    "bare": (False, False, False, [], [], 0, 3),
}


@pytest.mark.parametrize("outcome,make,size,note", [(o, *row) for o, found in OUTCOMES.items() for row in found],
                         ids=[f"{o}-{row[1][0]}x{row[1][1]}-{i}" for o, found in OUTCOMES.items()
                              for i, row in enumerate(found)])
def test_where_the_longest_stretch_is_written(marks, said, strict, outcome, make, size, note):
    stats = make()
    page = playcard._Page(pygame.Surface(size), None)
    r = playcard._Ribbon(page, stats)
    if min(size) < 270:
        # Below the supported sizes text stands at its floor, and how wide that is differs from
        # one platform's font rendering to the next. What is drawn must still match what the
        # ribbon decided; ``test_every_way_of_writing_the_longest_stretch_is_reached`` covers reach.
        outcome, note = outcome_of(r), r.note
    inline, valued, keyed, on_head, on_bracket, key_marks, bracket_marks = EXPECTED[outcome]
    assert (r.broken, r.inline, r.valued, r.key_at is not None) == (True, inline, valued, keyed)
    assert r.note == note
    assert r.head == playcard._presses(stats.presses) + ("," if note else "")
    value = playcard.format_duration(stats.longest_streak)
    named = {"words": "Longest stretch ", "value": value}

    for section, expected, spans in ((playcard._axis, on_head, key_marks),
                                     (playcard._callouts, on_bracket, bracket_marks)):
        said.clear()
        made = drawn_at(marks, page, r, section)
        assert words(said, "longest") == [named.get(word, word) for word in expected]
        found = rects(made, "longest")
        assert len(found) == len(expected)
        assert all(pygame.Rect((0, 0), size).contains(rect) for rect in found)
        assert len(rects(made, "span")) == spans
        if section is playcard._axis:
            assert all(rect.bottom < size[1] / 2 for rect in found + rects(made, "span"))
            if keyed:                                 # the little bracket comes before its words
                assert all(r.key_at <= s.left and s.right <= found[0].left for s in rects(made, "span"))
        else:
            assert all(inside(r.span, s.left, s.right) for s in rects(made, "span"))
            assert all(inside(r.span, rect.left, rect.right) for rect in found)


def outcome_of(r):
    if r.inline or r.valued:
        return "inline" if r.inline else "valued"
    if r.key_at is None:
        return "bare"
    return "key" if r.note else "key, note dropped"


def test_every_way_of_writing_the_longest_stretch_is_reached():
    """On this platform's font metrics, whatever they are."""
    sizes = [BIG, SIZE, (800, 1000), SMALL, (320, 240), (248, 139), (200, 112), (160, 90), (96, 54)]
    makers = {row[0] for found in OUTCOMES.values() for row in found}
    seen = {outcome_of(playcard._Ribbon(playcard._Page(pygame.Surface(size), None), make()))
            for make in makers for size in sizes}
    assert seen == set(EXPECTED)


def drawn_at(marks, page, r, section):
    marks.clear()
    section(page, r)
    return list(marks)


@pytest.mark.parametrize("size", [BIG, SIZE, (800, 1000), SMALL], ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_rule_shows_on_both_sides_of_whatever_is_in_the_bracket(marks, size):
    """Across many bracket widths: what is written in the break leaves a rule at either end."""
    seen = set()
    for short in range(2, 100, 3):
        for stats in (play((5, 1), (short, 1)), play((600, 3), (short * 7, 3))):
            page = playcard._Page(pygame.Surface(size), None)
            r = playcard._Ribbon(page, stats)
            if not (r.inline or r.valued):
                continue
            made = drawn_at(marks, page, r, playcard._callouts)
            found = rects(made, "longest")
            before, after = rects(made, "span")[:2]
            least = page.n(20 if r.inline else 8)
            assert before.w >= least and after.w >= least, (short, r.inline, before, after)
            assert before.right < found[0].left and after.left > found[-1].right
            seen.add((r.inline, r.valued))
    assert len(seen) == 2


def test_a_figure_in_the_bracket_always_has_its_key():
    """With no room in the heading to say what it measures, the figure is left out too."""
    r = playcard._Ribbon(playcard._Page(pygame.Surface((96, 54)), None), play((5, 1), (100, 1)))
    assert r.span is not None and not r.inline and not r.valued and r.key_at is None


def heading_line(said, size, stats):
    """The ribbon's heading as drawn."""
    page = playcard._Page(pygame.Surface(size), None)
    r = playcard._Ribbon(page, stats)
    said.clear()
    page.heading(r.head, r.note, r.x0, page.y(playcard.RIBBON_HEAD_Y), page.x(playcard.RIGHT) - r.x0)
    return words(said, "heading")


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_comma_is_followed_by_its_context_at_every_supported_size(demo, said, size):
    for stats in [demo[n] for n in DEMOS if n != "zero"] + [two_short_sittings()]:
        line = heading_line(said, size, stats)
        assert not line[0].endswith(",") or len(line) == 2, line


CARDS = (*SIZES, (240, 135), (200, 112), (160, 90), (96, 54))


def test_a_heading_without_room_for_its_context_has_no_comma(said):
    (line,) = heading_line(said, (160, 90), two_short_sittings())
    assert not line.endswith(",")


@pytest.mark.parametrize("size", CARDS, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_comma_is_written_exactly_when_the_context_is_drawn(demo, said, size):
    for stats in [demo[n] for n in DEMOS if n != "zero"] + [two_short_sittings(), long_sittings()]:
        line = heading_line(said, size, stats)
        assert line[0].endswith(",") == (len(line) == 2), line
        r = playcard._Ribbon(playcard._Page(pygame.Surface(size), None), stats)
        assert bool(r.note) == (len(line) == 2) and r.head == line[0]


@pytest.mark.parametrize("make", [lambda: short_sittings(50, presses=6), two_short_sittings, long_sittings],
                         ids=["fifty", "two", "long"])
def test_a_context_is_kept_exactly_when_it_ends_on_the_page(make):
    """Width by width, so the pixel where it stops fitting is crossed on any platform's metrics."""
    stats = make()

    def timeline(bins=48):                  # no longest stretch: nothing else competes for the heading
        return dataclasses.replace(stats.timeline(bins), longest=None)

    names = ("time_played", "presses", "longest_streak", "sittings", "bucket_seconds", "press_runs")
    plain = types.SimpleNamespace(timeline=timeline, parties=0, **{n: getattr(stats, n) for n in names})
    slack = {True: [], False: []}
    for width in range(150, 520):
        page = playcard._Page(pygame.Surface((width, width * 9 // 16)), None)
        r = playcard._Ribbon(page, plain)
        face = page.font("heading", playcard.HEAD)
        end = r.x0 + face.size(playcard._presses(stats.presses) + ",")[0] + face.size(" ")[0] + page.n(3)
        note = GAPS if r.broken else "with the pauses closed up"
        over = end + face.size(note)[0] - page.x(playcard.RIGHT)
        assert r.span is None
        assert (r.note == note) is (over <= 0), (width, over)
        assert r.head.endswith(",") is (over <= 0), (width, over)
        slack[over <= 0].append(abs(over))
    assert min(slack[True]) <= 3 and min(slack[False]) <= 3    # the edge itself was met from both sides


@pytest.mark.parametrize("fonts", ["shipped", "fallback"])
def test_the_comma_keeps_to_its_context_at_every_width(said, tmp_path, fonts):
    root = None if fonts == "shipped" else tmp_path
    sessions = [two_short_sittings(), short_sittings(50, presses=6)]
    dropped = kept = 0
    for width in range(64, 1500, 3):
        for stats in sessions:
            page = playcard._Page(pygame.Surface((width, width * 9 // 16)), root)
            r = playcard._Ribbon(page, stats)
            said.clear()
            page.heading(r.head, r.note, r.x0, page.y(playcard.RIBBON_HEAD_Y), page.x(playcard.RIGHT) - r.x0)
            line = words(said, "heading")
            assert line[0].endswith(",") == (len(line) == 2), (width, line)
            dropped += len(line) == 1
            kept += len(line) == 2
    assert dropped and kept


# --- wording ------------------------------------------------------------------

def test_one_press_is_one_bar_on_a_still_line(marks, said, strict):
    build = playcard.build_card(BIG, session([0]))
    assert words(said, "sentence") == ["of play, a quick hello"]
    assert words(said, "heading")[:2] == ["1 key press", "and then all was still"]
    assert len(rects(marks, "press")) == len(rects(marks, "ground")) == 1
    assert words(said, "tick") == [] and "hello" in [layer.name for layer in build.layers]


STILL = ("and then all was still", "of play, a quick hello")
AT_ONCE = ("all at once", "of play, a quick hello")
APART = ("in moments a minute or more apart", "of play, only a press now and then")


def assert_still_line(marks, said, presses, wording):
    context, sentence = wording
    assert words(said, "sentence") == [sentence]
    assert words(said, "heading")[:2] == [playcard._presses(presses), context]
    (ground,), (bar,) = rects(marks, "ground"), rects(marks, "press")
    assert (ground.left, ground.w) == (playcard.LEFT, 240)      # on a 1920x1080 card
    assert bar.left == playcard.LEFT + 76                       # a third of the way, not the end
    assert bar.bottom == playcard.BASE and ground.top == playcard.BASE + 3
    assert not any(rects(marks, tag) for tag in ("tick", "tick mark", "end", "tent", "span", "gap"))


@pytest.mark.parametrize("times,wording", [
    ([0], STILL),
    ([0, 0], AT_ONCE),
    ([0, 100], APART),
    ([0] * 7, AT_ONCE),
    ([100 * i for i in range(7)], APART),
], ids=["one", "two at once", "two apart", "seven at once", "seven apart"])
def test_presses_with_no_played_time_are_one_bar_on_a_still_line(marks, said, strict, times, wording):
    stats = session(times)
    assert stats.time_played == 0 and stats.presses == len(times)
    playcard.build_card(BIG, stats)
    assert_still_line(marks, said, len(times), wording)


def stand_in(presses, **more):
    """Stats with no played time, holding only what a card reads."""
    return types.SimpleNamespace(time_played=0.0, presses=presses, parties=0, sittings=0, longest_streak=0.0,
                                 letters_found=frozenset("A"), animal_counts={}, favourite=None, **more)


@pytest.mark.parametrize("presses,more,wording", [
    (1, {}, STILL),
    (2, {}, AT_ONCE),                        # nothing to tell moments apart by: one moment
    (2, {"spread": 0.0}, AT_ONCE),
    (2, {"spread": 0.5}, APART),
    (1, {"spread": 500.0}, STILL),           # one press is one press, however spread the session
], ids=["one, no spread", "two, no spread", "two, zero", "two, apart", "one, apart"])
def test_the_wording_follows_the_spread(marks, said, strict, presses, more, wording):
    playcard.build_card(BIG, stand_in(presses, **more))
    assert_still_line(marks, said, presses, wording)


@pytest.mark.parametrize("met,counts", [
    ({"owl": 1}, ["1 time"]),
    ({"owl": 1, "fox": 1}, ["1 time", "1"]),
    ({"owl": 175, "fox": 3, "yak": 1}, ["175 times", "3", "1"]),
    ({"owl": 2}, ["2 times"]),
])
def test_only_the_first_row_says_the_unit(said, strict, met, counts):
    stats = session([0, 5, 10])
    for name, times in met.items():
        for _ in range(times):
            stats.on_animal(name, 10.0)
    playcard.build_card(BIG, stats)
    assert words(said, "count") == counts


# --- stopping -----------------------------------------------------------------

def calls_in_a_build(stats):
    calls = []
    assert playcard.build_card(SMALL, stats, halt=lambda: calls.append(1) and False) is not None
    return len(calls)


def test_a_stop_check_that_raises_at_any_rest_point_ends_the_build_and_logs_once(demo, caplog):
    total = calls_in_a_build(demo["typical"])
    for bad in range(1, total + 1):
        calls = []

        def halt():
            calls.append(1)
            if len(calls) == bad:
                raise RuntimeError("poll gone")
            return False

        caplog.clear()
        assert playcard.build_card(SMALL, demo["typical"], halt=halt) is None, bad
        assert len(calls) == bad
        assert len([r for r in caplog.records if r.name == playcard.log.name and r.exc_info]) == 1, bad


@pytest.mark.parametrize("entry", [playcard.build_card, playcard.render_card])
def test_a_stop_check_that_raises_at_once_also_returns_none(demo, monkeypatch, entry):
    loaded = []
    monkeypatch.setattr(album, "load_backdrop", lambda *a: loaded.append(a))
    assert entry(SMALL, demo["typical"], halt=lambda: 1 / 0) is None
    assert loaded == []


@pytest.mark.parametrize("name", ["zero", "marathon", "scattered"])
def test_a_stop_at_every_call_count_ends_any_kind_of_card(demo, strict, name):
    stats = session([0, 100, 200]) if name == "scattered" else demo[name]
    for stop in range(1, calls_in_a_build(stats) + 1):
        calls = []
        halt = lambda: calls.append(1) or len(calls) >= stop
        assert playcard.build_card(SMALL, stats, halt=halt) is None and len(calls) == stop, stop


def test_the_newer_rest_points_each_have_their_own_check(demo, monkeypatch):
    events = []

    def spy(name):
        real = getattr(playcard, name)
        monkeypatch.setattr(playcard, name, lambda *a, **k: events.append(name) or real(*a, **k))

    for name in ("_shade", "_hush", "_lift_star", "_Ribbon", "_head_plan", "_creature"):
        spy(name)
    load = album.load_backdrop
    monkeypatch.setattr(album, "load_backdrop", lambda *a: events.append("backdrop") or load(*a))
    playcard.build_card(SMALL, demo["typical"], halt=lambda: events.append("halt") or False)

    def before(name):
        return [events[i - 1] for i, event in enumerate(events) if event == name]

    assert before("_shade") == ["halt"]
    assert before("_hush") == ["halt"] * 3
    assert before("_lift_star")[0] == "halt"
    assert before("_Ribbon") == ["halt"]
    assert before("_head_plan") == ["halt"] * 4


# --- the base -----------------------------------------------------------------

@pytest.mark.parametrize("kit", ["painted", "gradient"])
@pytest.mark.parametrize("size", [BIG, SIZE, (800, 1000)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_base_carries_no_alpha_at_all(demo, strict, tmp_path, size, kit):
    root = tmp_path if kit == "gradient" else None
    base = playcard.build_card(size, demo["typical"], root=root).base
    assert not base.get_flags() & pygame.SRCALPHA
    assert base.get_alpha() in (None, 255) and least_alpha(base) == 255


def test_a_see_through_backdrop_is_made_solid_without_being_darkened(demo, strict, monkeypatch):
    def see_through(source, size):
        backdrop = pygame.Surface(size, pygame.SRCALPHA)
        backdrop.fill((200, 100, 50, 128))
        return backdrop

    monkeypatch.setattr(album, "load_backdrop", see_through)
    base = playcard.build_card(SIZE, demo["zero"]).base
    assert tuple(base.get_at((0, 0))) == (200, 100, 50, 255)      # the top is not shaded


# --- hovering, portraits, timings ---------------------------------------------

SWIM_AND_FLY = {"jellyfish", "narwhal", "whale", "xrayfish", "pterodactyl"}


@pytest.mark.parametrize("mode,hovering", [
    ("painted", SWIM_AND_FLY | {"owl", "quail"}), ("traced", SWIM_AND_FLY), ("drawn", SWIM_AND_FLY),
])
def test_birds_hover_only_on_the_painted_wing(marks, mode, hovering):
    previous = animal_art._art_mode
    animal_art.set_art_mode(mode)
    try:
        cast = set(animal_specs.SPECS) | set(ANIMAL_LETTERS.values())
        assert {n for n in cast if playcard._hovers(n)} == hovering
        for name in ("owl", "whale", "giraffe"):
            marks.clear()
            playcard._stand(playcard._Page(pygame.Surface(BIG), None), name)
            (figure,), (line,) = rects(marks, "figure"), rects(marks, "footline")
            lift = line.top - figure.bottom
            assert lift == 26 if name in hovering else lift <= 0, (name, lift)
    finally:
        animal_art.set_art_mode(previous)


def crops(mode, d=480):
    """``(name, sprite, head, scale)`` for every side-on animal resolved to ``mode``."""
    previous = animal_art._art_mode
    animal_art.set_art_mode(mode)
    try:
        for name in ANIMAL_LETTERS.values():
            if animal_art.resolved_mode(name) != mode:
                continue
            frame = animal_art.animal_sprite(name, 256)
            yield name, frame, playcard._head_plan(name, d), d / min(frame.get_size())
    finally:
        animal_art.set_art_mode(previous)


def plain_front_square(frame, k, d=480):
    w, h = frame.get_size()
    ink = frame.get_bounding_rect()
    return ((round(ink.w * k), round(ink.h * k)),
            pygame.Rect(round((max(0, w - h) - ink.x) * k), round(-ink.y * k), d, d))


def test_a_drawn_portrait_is_the_front_square_of_the_sprite():
    seen = [(name, plan, plain_front_square(frame, k)) for name, frame, plan, k in crops("drawn")]
    assert len(seen) >= 20
    for name, plan, plain in seen:
        assert plan == plain, name


def test_a_traced_portrait_keeps_its_eye_and_moves_only_as_far_as_that_takes():
    moved, plain = [], []
    for name, frame, (box, head), k in crops("traced"):
        front_box, front = plain_front_square(frame, k)
        assert box == front_box and (head.y, head.size) == (front.y, front.size), name
        eye = animal_specs.STENCILS[name].eye_at[0] * frame.get_width()
        into = (eye - frame.get_bounding_rect().x) * k - head.x         # the eye, from the square's left
        assert into >= 0.3 * head.w - 1 and into <= head.w, name
        if head == front:
            plain.append(name)
        else:
            assert head.x < front.x, name
            assert into == pytest.approx(0.3 * head.w, abs=1), name     # no further than needed
            moved.append(name)
    assert "alligator" in moved and len(plain) >= 20


def test_a_traced_eye_far_to_the_left_stops_at_the_sprites_edge(monkeypatch):
    spec = animal_specs.STENCILS["alligator"]
    monkeypatch.setitem(animal_specs.STENCILS, "alligator", dataclasses.replace(spec, eye_at=(0.02, 0.2)))
    ((frame, head, k),) = [(f, plan[1], k) for name, f, plan, k in crops("traced") if name == "alligator"]
    assert head.x == round(-frame.get_bounding_rect().x * k)


@pytest.mark.parametrize("mode", ["painted", "drawn"])
def test_the_stencils_eye_moves_no_other_portrait(monkeypatch, mode):
    previous = animal_art._art_mode
    animal_art.set_art_mode(mode)
    try:
        names = list(ANIMAL_LETTERS.values())
        before = [playcard._head_plan(n, 480) for n in names]
        for name, spec in list(animal_specs.STENCILS.items()):
            monkeypatch.setitem(animal_specs.STENCILS, name, dataclasses.replace(spec, eye_at=(0.02, 0.2)))
        assert [playcard._head_plan(n, 480) for n in names] == before
    finally:
        animal_art.set_art_mode(previous)


# --- the painting's black edges -------------------------------------------------

def striped(w, h):
    """Every row its own colour."""
    surface = pygame.Surface((w, h), 0, 32)
    for y in range(h):
        surface.fill((y % 256, y // 256, 77), (0, y, w, 1))
    return surface


def rows(surface):
    return [tuple(surface.get_at((surface.get_width() - 1, y)))[:3] for y in range(surface.get_height())]


@pytest.mark.parametrize("h,trim", [(1080, 6), (720, 4), (2160, 12), (270, 2), (4, 1)])
def test_the_black_edge_rows_are_mirrored_over(h, trim):
    card = striped(5, h)
    want = rows(card)
    want[:trim] = want[trim:2 * trim][::-1]
    want[h - trim:] = want[h - 2 * trim:h - trim][::-1]
    playcard._mend_edges(card)
    assert rows(card) == want


@pytest.mark.parametrize("h", [1, 2, 3])
def test_a_surface_too_small_to_mirror_is_left_alone(h):
    card = striped(5, h)
    before = pixels(card)
    playcard._mend_edges(card)
    assert pixels(card) == before


def mended_the_long_way(card):
    """The same edges, mended from a copy of the whole card."""
    w, h = card.get_size()
    trim = max(1, math.ceil(h * 6 / 1080))
    out = card.copy()
    if h >= 4 * trim:
        for k in range(trim):
            out.blit(card, (0, k), (0, 2 * trim - 1 - k, w, 1))
            out.blit(card, (0, h - 1 - k), (0, h - 2 * trim + k, w, 1))
    return out


@pytest.mark.parametrize("flags", [0, pygame.SRCALPHA], ids=["opaque", "alpha"])
@pytest.mark.parametrize("h", [4, 5, 180, 181, 720, 1000, 1080])
def test_mending_from_two_strips_changes_nothing(h, flags):
    rng = random.Random(h)
    card = pygame.Surface((7, h), flags, 32)
    for y in range(h):
        for x in range(7):
            card.set_at((x, y), (rng.randrange(256), rng.randrange(256), rng.randrange(256),
                                 rng.randrange(256)))
    want = pixels(mended_the_long_way(card))
    playcard._mend_edges(card)
    assert pixels(card) == want


def test_a_painted_backdrop_reaches_the_edges_of_the_card(demo, strict, monkeypatch):
    def framed(source, size):
        backdrop = pygame.Surface(size, pygame.SRCALPHA)
        backdrop.fill((0, 0, 0, 255))
        backdrop.fill((200, 100, 50, 255), (0, 4, size[0], size[1] - 8))     # black strips, 6 rows of 1080
        return backdrop

    monkeypatch.setattr(album, "load_backdrop", framed)
    base = playcard.build_card(SIZE, demo["zero"]).base
    for x, y in ((0, 0), (SIZE[0] - 1, 0), (0, SIZE[1] - 1), (SIZE[0] - 1, SIZE[1] - 1)):
        assert tuple(base.get_at((x, y))) == (200, 100, 50, 255), (x, y)


@pytest.mark.parametrize("name,expected", [
    ("typical", {"story": (0.0, 0.45), "favourite": (0.15, 0.45), "axis": (0.3, 0.35),
                 "bars": (0.45, 0.4), "callouts": (0.8, 0.3), "alphabet": (0.8, 0.38)}),
    ("zero", {"story": (0.0, 0.5), "cast A-M": (0.3, 0.5), "cast N-Z": (0.5, 0.5)}),
])
def test_the_entrance_timings(demo, strict, name, expected):
    layers = playcard.build_card(SIZE, demo[name]).layers
    assert {x.name: (x.start, x.duration) for x in layers} == expected
    assert [x.name for x in layers if x.wipe] == (["bars"] if "bars" in expected else [])


# --- the column group ---------------------------------------------------------

@pytest.mark.parametrize("size", [BIG, SIZE, (800, 1000), (320, 240), (160, 90)],
                         ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_column_group_is_the_smallest_that_fits_at_any_size(size):
    groups = set()
    for seed in SEEDS:
        stats, sittings = uneven(seed)
        page = playcard._Page(pygame.Surface(size), None)
        r = playcard._Ribbon(page, stats)
        if not r.broken:
            continue
        full = page.x(playcard.RIGHT) - page.x(playcard.LEFT)
        room = max(len(sittings), (full - r.gap * (len(sittings) - 1)) // page.n(12))
        fine = stats.bucket_seconds
        group = round(r.per / fine)
        assert r.bins == sum(columns_for(sittings, fine, group)) <= room, seed
        assert group == 1 or sum(columns_for(sittings, fine, group - 1)) > room, seed
        groups.add(group)
    assert len(groups) > 1


def one_long_party():
    """One press under a party streamed for 20 hours, then forty one-second sittings."""
    stats = PlayStats()
    stats.on_action(classify("a"), 0.0)
    stats.on_party(0.0)
    for t in range(30, 20 * 3600 + 1, 30):
        stats.party_playing(float(t))
    for k in range(40):
        t = 20 * 3600 + 500.0 * (k + 1)
        stats.on_action(classify("b"), t)
        stats.on_action(classify("c"), t + 1.0)
    return stats


def test_one_huge_sitting_among_small_ones_lays_out_at_once(monkeypatch):
    stats = one_long_party()
    assert stats.sittings == 41 and stats.time_played == 20 * 3600 + 40
    page = playcard._Page(pygame.Surface(BIG), None)
    playcard._Ribbon(page, stats)                       # the fonts, once
    took = []
    for _ in range(5):
        start = time.perf_counter()
        r = playcard._Ribbon(page, stats)
        took.append(time.perf_counter() - start)
    assert min(took) < 0.05
    assert r.broken and r.bounds[1] > 40 and r.per > 100 * stats.bucket_seconds

    # Bisection: the columns are totted up about once per halving, not once per group tried.
    tries = []

    def counting(values, *start):
        if inspect.isgenerator(values) and values.gi_code.co_qualname.startswith("_Ribbon.__init__"):
            tries.append(1)
        return sum(values, *start)

    monkeypatch.setattr(playcard, "sum", counting, raising=False)
    playcard._Ribbon(page, stats)
    slices = int(stats.time_played // stats.bucket_seconds) + 1
    assert 1 <= len(tries) <= slices.bit_length() + 1


# --- time labels beside a bare bracket ----------------------------------------

def axis_of(marks, said, r, span, inline=False, valued=False):
    """The axis of ``r`` with its bracket set as given: ``(labels, tick marks)``."""
    r.span, r.inline, r.valued, r.key_at = span, inline, valued, None
    said.clear()
    made = drawn(marks, r, playcard._axis)
    return list(zip(words(said, "tick"), rects(made, "tick"))), rects(made, "tick mark")


def overlaps(rect, span):
    return rect.left < span[1] and rect.right > span[0]


def test_no_time_label_is_written_over_a_bare_bracket(marks, said):
    dropped = 0
    for seed in SEEDS:
        r = ribbon(seeded(seed)[0])
        span = r.span
        plain, ticks = axis_of(marks, said, r, None)
        bare, bare_ticks = axis_of(marks, said, r, span)
        assert not any(overlaps(rect, span) for _, rect in bare), seed
        assert [t for t in plain if not overlaps(t[1], span)] == [t for t in plain if t in bare], seed
        assert bare_ticks == ticks, seed                # every step keeps its mark
        for how in ({"inline": True}, {"valued": True}):
            assert axis_of(marks, said, r, span, **how) == (plain, ticks), (seed, how)
        dropped += len(plain) - len([t for t in plain if t in bare])
    assert dropped > 10


def test_every_time_step_has_a_mark_and_the_ends_have_short_ones(marks, said):
    r = ribbon(built([every(5, 300), every(5, 300)])[0])
    written, ticks = axis_of(marks, said, r, (r.x0, r.x1))
    assert written == [] and len(ticks) == 2 + 4        # 2, 4, 6 and 8 minutes of ten
    start, end, *steps = ticks
    assert start.left == r.x0 and end.right == r.x1
    tall = steps[0].h
    assert {t.h for t in steps} == {tall} and tall >= 2
    assert start.h == end.h == max(1, tall // 2) < tall
    assert {t.top for t in ticks} == {r.base + 3}


def test_a_label_touching_a_bare_bracket_is_written(marks, said):
    """Overlapping is what drops a label; meeting it edge to edge does not."""
    r = ribbon(built([every(5, 300), every(5, 300)])[0])
    plain, _ = axis_of(marks, said, r, None)
    for text, rect in plain:
        left, right = rect.left, rect.right                         # the label is its ink
        for span, kept in (((left - 40, left), True), ((left - 40, left + 1), False),
                           ((right, right + 40), True), ((right - 1, right + 40), False)):
            written, _ = axis_of(marks, said, r, span)
            assert (text in dict(written)) is kept, (text, span)


# --- a ribbon that cannot be laid out -----------------------------------------

def test_a_ribbon_that_cannot_be_laid_out_costs_only_the_ribbon(demo, monkeypatch, caplog):
    def broken(page, stats):
        raise ValueError("no ribbon today")

    monkeypatch.setattr(playcard, "_Ribbon", broken)
    with caplog.at_level(logging.ERROR, logger=playcard.log.name):
        build = playcard.build_card(SIZE, demo["typical"])
    assert [layer.name for layer in build.layers] == ["story", "favourite", "alphabet"]
    assert build.final().get_size() == SIZE
    (record,) = [r for r in caplog.records if r.name == playcard.log.name]
    assert record.exc_info[0] is ValueError


# --- the hero figures and the moon --------------------------------------------

@pytest.mark.parametrize("size", [BIG, SIZE, (800, 480)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_figures_keep_clear_of_the_moon_and_shrink_no_more_than_that_takes(monkeypatch, size):
    """Every duration from one hour to twenty-five, a minute apart."""
    cache, render = {}, typeface.render

    def cached(face, string, colour):
        key = id(face), string, colour
        if key not in cache:
            cache[key] = render(face, string, colour)
        return cache[key]

    monkeypatch.setattr(typeface, "render", cached)         # thousands of the same few strings
    faces = []
    real = playcard._Page.text

    def text(page, tag, face, *args):
        if tag == "hero":
            faces.append(face)
        return real(page, tag, face, *args)

    monkeypatch.setattr(playcard._Page, "text", text)
    page = playcard._Page(pygame.Surface(size), None)
    moon, glow = (page.x(playcard.MOON_AT[0]), page.y(playcard.MOON_AT[1])), page.n(playcard.MOON_GLOW)
    full = page.font("display", playcard.HERO)
    steps = [page.font("display", playcard.HERO * (1.0 - 0.02 * j)) for j in range(1, 4)]
    room = page.n(playcard.FIGURE.x - playcard.LEFT - 40)

    def hero(value):
        trace = []
        monkeypatch.setattr(playcard, "TRACE", trace)
        faces.clear()
        playcard._hero(page, value, "of play in one sitting")
        return [r for tag, r in trace if tag == "hero"], faces[0]

    def lit(found):
        return any(math.hypot(max(r.left, min(moon[0], r.right)) - moon[0],
                              max(r.top, min(moon[1], r.bottom)) - moon[1]) < glow for r in found)

    shrunk_for_the_moon = []
    for minutes in range(60, 25 * 60 + 1):
        value = playcard.format_duration(minutes * 60)
        found, face = hero(value)
        assert found and not lit(found), value
        with monkeypatch.context() as open_sky:             # as it would be with all the room there is
            open_sky.setattr(playcard, "MOON_GLOW", 0)
            open_sky.setattr(playcard, "FIGURE", pygame.Rect(5000, 156, 262, 264))
            wanted, biggest = hero(value)
        assert biggest is full
        tokens = value.split()
        width = sum((face_.size(t)[0] + page.n(20))
                    for t in tokens for face_ in [page.font("display", playcard.UNIT) if t.isalpha() else full])
        if width > room:
            continue
        if not lit(wanted):
            assert face is full and found == wanted, value
        else:
            assert face is not full, value
            shrunk_for_the_moon.append((value, face))
    assert shrunk_for_the_moon
    # two per cent at a time: the first step or two is enough, never a jump of five
    assert any(face is steps[0] for _, face in shrunk_for_the_moon) or size != BIG
    assert all(face in steps for _, face in shrunk_for_the_moon)


def test_a_card_too_small_for_a_pixel_per_gap_draws_none_and_says_so():
    stats = play(*[(5, 4)] * 38)
    small = playcard._Ribbon(playcard._Page(pygame.Surface((160, 90)), None), stats)
    assert not small.broken and small.gap == 0 and "gap" not in small.note
    big = playcard._Ribbon(playcard._Page(pygame.Surface(BIG), None), stats)
    assert big.broken and big.gap > 0

