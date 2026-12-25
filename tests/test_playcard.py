"""What the "Today's play" card says, and the contract its build keeps."""

import collections
import dataclasses
import random
import types

import pygame
import pytest

from lilypad import stats as stats_module
from lilypad.effects import album, animal_art, animal_specs, painted, playcard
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


def bar_columns(monkeypatch, r):
    """Draw the bars and return [(x, colour)] for each column."""
    colours, out = {}, []
    real_cap, real_blit = playcard._cap, playcard._Page.blit

    def cap(d, colour, wash=0):
        surface = real_cap(d, colour, wash)
        colours[id(surface)] = (surface, colour)
        return surface

    def blit(page, tag, image, topleft, area=None):
        if id(image) in colours:
            out.append((topleft[0], colours[id(image)][1]))
        return real_blit(page, tag, image, topleft, area)

    monkeypatch.setattr(playcard, "_cap", cap)
    monkeypatch.setattr(playcard._Page, "blit", blit)
    playcard._bars(playcard._Page(pygame.Surface(BIG), None), r)
    return out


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
    stats = play(first, second)
    r = ribbon(stats)
    (edge,) = r.edges
    true = [round(s / step) + 1 for s, step in (first, second)]
    # one 5 s bucket straddles the break and cannot be unmixed
    smear = sum(5.0 / step for _, step in (first, second))
    assert sum(r.values[:edge]) == pytest.approx(true[0], abs=smear)
    assert sum(r.values[edge:]) == pytest.approx(true[1], abs=smear)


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

    names = ("time_played", "presses", "parties", "longest_streak", "sittings", "bucket_seconds")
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
    left, right = r.runs[20]
    assert abs(tent.left - (left + offset / 300 * (right - left))) <= r.pitch + 1


@pytest.mark.parametrize("sitting", [0, 1])
def test_a_party_on_the_last_press_of_a_sitting_keeps_one_column_of_it(marks, sitting):
    stats, lengths, parties = built([every(5, 300)] * 3, [(sitting, 300.0, 1.0)])
    r = ribbon(stats)
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    assert inside(r.runs[sitting], tent.left, tent.right) and tent.w >= int(r.pitch)


@pytest.mark.xfail(strict=True, reason="DEFECT: a party with no watched length, earned on a sitting's "
                                       "last press, is given to the sitting that follows")
def test_a_party_of_no_length_stays_with_the_sitting_that_earned_it(marks):
    r = ribbon(session([0, 50, 100, 600, 650, 700], parties=[(100, 0.0)]))
    (tent,) = rects(drawn(marks, r, playcard._bars), "tent")
    assert inside(r.runs[0], tent.left, tent.right)


# --- time labels --------------------------------------------------------------

def labels(marks, said, r):
    """The time labels the axis writes, as ``[(text, rect)]``."""
    said.clear()
    found = rects(drawn(marks, r, playcard._axis), "tick")
    return list(zip(words(said, "tick"), found))


def assert_labels_inside_runs(written, r):
    for text, rect in written:
        assert sum(inside(run, rect.left, rect.right) for run in r.runs) == 1, (text, rect, r.runs)


def test_no_label_is_written_across_a_gap(marks, said):
    r = ribbon(session([0, 59, 120, 180, 181]))
    written = labels(marks, said, r)
    assert written[0][0] == "Start" and len(r.runs) == 2
    assert_labels_inside_runs(written, r)


@pytest.mark.parametrize("seed", SEEDS)
def test_labels_keep_to_their_runs_in_seeded_sessions(marks, said, seed):
    r = ribbon(seeded(seed)[0])
    assert_labels_inside_runs(labels(marks, said, r), r)
    ground = rects(marks, "ground")
    assert [(g.left, g.right) for g in ground] == r.runs
    for tick in rects(marks, "tick mark"):
        assert any(inside(run, tick.left, tick.right) for run in r.runs)


def test_each_minute_label_sits_over_its_moment_in_the_right_sitting(marks, said):
    r = ribbon(built([every(5, 300), every(5, 300)])[0])
    written = dict(labels(marks, said, r))
    assert list(written) == ["Start", "End", "2 min", "4 min", "6 min", "8 min"]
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


@pytest.mark.parametrize("times,missing,kept", [
    ([0, 1] + [100 + 5 * i for i in range(200)], "Start", "End"),
    ([5 * i for i in range(200)] + [2000, 2001], "End", "Start"),
])
def test_an_end_label_wider_than_its_sitting_is_left_out(marks, said, times, missing, kept):
    r = ribbon(session(times))
    written = labels(marks, said, r)
    assert kept in dict(written) and missing not in dict(written)
    assert_labels_inside_runs(written, r)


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

def check_columns(stats):
    r = ribbon(stats)
    drawn_sittings = len(r.bounds) - 1
    finest = int(stats.time_played / stats.bucket_seconds) + 1
    assert drawn_sittings == len(r.marks) - 1 and r.bins >= drawn_sittings
    assert r.bounds[0] == 0 and r.bounds[-1] == r.bins
    assert all(b > a for a, b in zip(r.bounds, r.bounds[1:]))
    # every sitting's one column comes before the cap on what the stats can tell apart
    assert r.bins <= max(drawn_sittings, finest)
    assert len(r.values) == r.bins and sum(r.values) == pytest.approx(stats.presses)
    return r


@pytest.mark.parametrize("seed", SEEDS)
def test_columns_are_shared_out_and_add_up_in_seeded_sessions(seed):
    stats, lengths, _ = seeded(seed)
    r = check_columns(stats)
    assert len(r.bounds) == len(lengths) + 1


@pytest.mark.parametrize("name", [n for n in DEMOS if n != "zero"])
def test_columns_keep_their_rules_in_every_demo(demo, name):
    check_columns(demo[name])


def test_two_presses_five_seconds_apart_are_two_bars(monkeypatch):
    r = ribbon(session([0, 5.0]))
    assert r.bins == 2 and len(bar_columns(monkeypatch, r)) == 2


def test_more_sittings_than_the_stats_can_tell_apart_still_get_a_column_each():
    stats = session([k * 300 + j for k in range(12) for j in (0, 1)])
    r = check_columns(stats)
    assert r.bins == 12 and int(stats.time_played / stats.bucket_seconds) + 1 == 3


def test_a_long_sitting_has_no_column_thinner_than_a_bar(monkeypatch):
    r = ribbon(session(every(5, 2000)))
    assert r.bins == (playcard.RIGHT - playcard.LEFT) // 12 and r.pitch >= 12
    xs = [x for x, _ in bar_columns(monkeypatch, r)]
    assert all(b - a >= r.thick + 1 for a, b in zip(xs, xs[1:]))


@pytest.mark.parametrize("seed", SEEDS)
def test_no_bar_is_drawn_in_a_gap(monkeypatch, seed):
    r = ribbon(seeded(seed)[0])
    for x, _ in bar_columns(monkeypatch, r):
        assert any(inside(run, x, x + r.thick) for run in r.runs), x


# --- _share -------------------------------------------------------------------

def check_share(lengths, whole):
    out = playcard._share(lengths, whole)
    assert len(out) == len(lengths) and sum(out) == whole and min(out) >= 1
    total = sum(lengths) or 1.0
    ideal = [length * whole / total for length in lengths]
    if min(ideal) >= 1:                                # no floor in the way: within one column
        assert all(abs(got - want) < 1 for got, want in zip(out, ideal)), (out, ideal)
    ordered = [got for _, got in sorted(zip(lengths, out))]
    assert all(b >= a - 1 for a, b in zip(ordered, ordered[1:])), out


@pytest.mark.parametrize("lengths,whole", [
    ([1.0], 1), ([1.0], 135), ([0.0, 0.0, 0.0], 3), ([0.0, 0.0], 9), ([1e9] + [1e-9] * 40, 41),
    ([1e9] + [1e-9] * 40, 135), ([1000.0] + [1.0] * 20, 25), ([1.0] * 7, 100), ([5.0, 3.0, 2.0], 10),
])
def test_share_splits_the_whole_with_at_least_one_each(lengths, whole):
    check_share(lengths, whole)


def test_share_holds_for_many_random_inputs():
    rng = random.Random(7)
    for _ in range(600):
        lengths = [rng.choice([0.001, 1.0, 10.0, 500.0]) * rng.random() for _ in range(rng.randint(1, 30))]
        check_share(lengths, len(lengths) + rng.choice([0, 1, rng.randint(0, 200)]))


def test_share_gives_the_spare_column_to_the_part_most_owed():
    assert playcard._share([5.0, 3.0, 2.0], 10) == [5, 3, 2]
    assert playcard._share([1.0, 2.9], 4) == [1, 3]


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


@pytest.mark.parametrize("span,side", [((150, 190), "after"), ((900, 1000), "after"),
                                       ((1700, 1770), "before")])
def test_with_no_room_in_the_heading_the_words_go_beside_the_bracket(marks, said, span, side):
    r = ribbon(session([0, 1, 100, 120]))
    r.inline, r.key_at, r.span = False, None, span
    said.clear()
    made = drawn(marks, r, playcard._callouts)
    found = rects(made, "longest")
    assert words(said, "longest") == ["Longest stretch ", playcard.format_duration(r.streak)]
    a, b = span
    near, far = found[0].left, found[1].right
    if side == "after":
        assert near >= b and far <= playcard.RIGHT
    else:
        assert far <= a and near >= playcard.LEFT
    tie = (b, near) if side == "after" else (far, a)          # a short rule joins words to bracket
    assert any(tie[0] <= s.left and s.right <= tie[1] and s.w > 1 and s.h <= 2
               for s in rects(made, "span")), (tie, rects(made, "span"))


# --- wording ------------------------------------------------------------------

def test_one_press_is_one_bar_on_a_still_line(marks, said, strict):
    build = playcard.build_card(BIG, session([0]))
    assert words(said, "sentence") == ["of play, a quick hello"]
    assert words(said, "heading")[:2] == ["1 key press", "and then all was still"]
    assert len(rects(marks, "press")) == len(rects(marks, "ground")) == 1
    assert words(said, "tick") == [] and "hello" in [layer.name for layer in build.layers]


def test_scattered_presses_are_only_counted(marks, said, strict):
    stats = session([0, 100, 200])
    assert stats.time_played == 0
    playcard.build_card(BIG, stats)
    assert words(said, "sentence") == ["of play, only a press now and then"]
    assert words(said, "heading")[:2] == ["3 key presses", "each a minute or more from the next"]
    assert not any(rects(marks, tag) for tag in ("press", "ground", "tick", "tick mark", "tent", "span"))
    assert words(said, "tick") == []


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
    for bad in range(2, total + 1):              # the first call is build_card's own: see below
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


@pytest.mark.xfail(strict=True, raises=ZeroDivisionError,
                   reason="DEFECT: build_card's first halt() call is bare, so it raises to the caller")
def test_a_stop_check_that_raises_at_once_also_returns_none(demo):
    assert playcard.build_card(SMALL, demo["typical"], halt=lambda: 1 / 0) is None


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


def test_a_traced_portrait_is_centred_on_the_stencils_eye():
    previous = animal_art._art_mode
    animal_art.set_art_mode("traced")
    checked = 0
    try:
        for name in ANIMAL_LETTERS.values():
            stencil = animal_specs.STENCILS.get(name)
            if stencil is None or animal_art.resolved_mode(name) != "traced":
                continue
            frame = animal_art.animal_sprite(name, 256)
            w, h = frame.get_size()
            ink = frame.get_bounding_rect()
            d, side = 480, min(w, h) * 0.72
            _, head = playcard._head_plan(name, d)
            k = d / side
            for eye, size, start, origin, share in (
                    (stencil.eye_at[0] * w, w, head.x, ink.x, 0.55),
                    (stencil.eye_at[1] * h, h, head.y, ink.y, 0.42)):
                left = min(max(0.0, eye - side * share), size - side)      # held inside the frame
                assert abs(start - (left - origin) * k) <= 1, name
                assert 0 <= (eye - origin) * k - start <= d, name
            checked += 1
    finally:
        animal_art.set_art_mode(previous)
    assert checked >= 20


@pytest.mark.parametrize("name,expected", [
    ("typical", {"story": (0.0, 0.45), "favourite": (0.15, 0.45), "axis": (0.3, 0.35),
                 "bars": (0.45, 0.4), "callouts": (0.8, 0.3), "alphabet": (0.8, 0.38)}),
    ("zero", {"story": (0.0, 0.5), "cast A-M": (0.3, 0.5), "cast N-Z": (0.5, 0.5)}),
])
def test_the_entrance_timings(demo, strict, name, expected):
    layers = playcard.build_card(SIZE, demo[name]).layers
    assert {x.name: (x.start, x.duration) for x in layers} == expected
    assert [x.name for x in layers if x.wipe] == (["bars"] if "bars" in expected else [])
