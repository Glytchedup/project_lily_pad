"""The layout gate for the parent's "Today's play" card (``lilypad.effects.playcard``).

The card records every mark it draws in ``playcard.TRACE``; these tests read those rectangles.

A. Every mark stays in the safe area, clear of the moon and its glow, and off the other marks
   (except the pairs the design allows). The entrance layers stay within their time and pixel budget.
B. The measurable design rules at 1920x1080: air above the border, block gaps, time labels against
   gaps, the ground line, the two letter shelves, the empty state.
C. The layered card matches the same drawing made straight onto the page, outside the soft shadow.
D. The play ribbon: nothing about one sitting is written or drawn over a gap, every bar, tent and
   gold bracket stands on one sitting, party bursts keep within the ribbon, "Start" and "End" sit at
   the ribbon's two ends, the heading line keeps to the margins, and the gaps are equal.

The RIBBON sessions stress the sitting-by-sitting ribbon. They get A at every size in painted mode,
B and C at 1920x1080, and D at every size (the heading line also with no kits, for its wider fallback
fonts). D runs on the thirteen older sessions too.

Thirteen sessions (the six demo sessions and seven stress cases) get A and B at 1920x1080 in painted
mode with the real kits. To stay quick, the rest of the matrix is reduced and leaves out:

* the other sizes (1280x720, 480x270, 800x1000, 1024x768) and the traced, drawn and kit-less routes
  for the sessions first_minute, one_party, one_key, no_animals, party_first, last_minute and dino;
* traced, drawn and kit-less at any size but 1920x1080, and 3840x2160 altogether;
* traced art with a kit-less root;
* rule B outside 1920x1080 painted with kits, and rule C outside that and the six demo sessions (so
  the one-moment card, session one_key, is never compared with a flat drawing);
* bar heights. Bars are not traced; section D records where they are drawn by listening to the
  drawing calls, but the designer's comparison of their heights with the raw key presses is not ported.
"""

import functools
import itertools
import logging
import math

import pygame
import pytest

from lilypad.effects import animal_art, animal_stencil, playcard
from lilypad.effects.animals import ANIMAL_LETTERS
from lilypad.input.mapper import classify
from lilypad.stats import PlayStats
from tools.art import card_preview

# The design grid (1920x1080). These are the design's numbers, written out here on purpose: a test that
# read them from the module under test would move with it.
DESIGN = (1920, 1080)
SAFE = (135, 115, 1650, 850)        # inside the painted border: left, top, width, height
MOON = (575, 148)                   # centre of the painted moon
GLOW = 90                           # radius of the moon and its glow
GROUND_Y = 420                      # the sentence, the last list row and the favourite's ground line
SHELVES = (849, 926)                # where the two rows of letters and figures stand
BORDER_Y = 960                      # first painted border mark (the designer's check.py and NOTES.md)
BORDER_AIR = 28
BLOCK_GAP = 36                      # hero sentence to the ribbon heading
LOWER_GAP = 32                      # longest-stretch label to the letters heading
FIGURE_MIN = (89, 55)               # a painted shelf figure fills its 90x56 box one way or the other

# Pairs of mark kinds that are meant to touch.
TOUCHING = [{"span"}, {"hero"}, {"ground", "tick mark"}, {"shelf", "underline"}, {"footline", "shadow"},
            {"footline", "figure"}, {"shadow", "figure"}, {"tent", "gap"}, {"gap", "ground"},
            {"end", "gap"}]           # "Start" and "End" name the axis ends, so they may run under a gap

DEMO = ("typical", "zero", "first_minute", "full", "one_party", "marathon")
STRESS = ("one_key", "long_names", "many_breaks", "no_animals", "party_first", "last_minute", "dino")
LIKELY = ("typical", "full", "marathon", "zero", "long_names", "many_breaks")
RIBBON = ("short_first", "short_last", "party_outlasts", "party_tail", "twelve", "forty", "forty_one",
          "forty_two", "fifty", "scattered", "single", "one_instant", "two_apart", "eleven_parties", "crowded_heading",
          "gold_first", "gold_last", "keyed_first", "keyed_last", "beside_right", "beside_left", "one_time", "six_digits",
          "party_edges")
NO_TIME = ("zero", "scattered", "single", "one_key", "one_instant")          # no measurable play, so no axis
OTHER_SIZES = ((1280, 720), (480, 270), (800, 1000), (1024, 768))
SIZES = (DESIGN, *OTHER_SIZES)
LEFT, RIGHT = 150, 1770             # the margins the ribbon and its heading keep to
HEAD_BAND = (455, 505)              # middles of the marks on the ribbon's heading line
BAR_FOOT = 650                      # where every bar stands, just above its ground line
LABEL_AIR = 24                      # horizontal air between two labels on the time axis
BRACKET_TOP = 600                   # "span" marks below this are the bracket; above it, the heading key


def _presses(times, parties=(), animals=(("bear", 3), ("cow", 2))):
    """Letter keys at ``times`` and parties at ``(time, seconds)``, fed in time order."""
    stats = PlayStats()
    events = sorted([(t, 0, 0) for t in times] + [(t, 1, seconds) for t, seconds in parties])
    for i, (t, is_party, seconds) in enumerate(events):
        if is_party:
            stats.on_party(t, seconds)
        else:
            stats.on_action(classify("abcdefg"[i % 7]), t)
    for name, n in animals:
        for _ in range(n):
            stats.on_animal(name, times[-1])
    return stats


def _sittings(n, presses=5):
    return [k * 300 + j * 3 for k in range(n) for j in range(presses)]


def _long_sittings(n, parties_each, seconds, presses_each, longest=0):
    """``n`` sittings of 65 minutes, number ``longest`` a minute longer, each with its parties."""
    stats, t = PlayStats(), 0.0
    for k in range(n):
        length = 65 * 60 + (60 if k == longest else 0)
        for i in range(presses_each):
            if i == presses_each // 2:
                for _ in range(parties_each):
                    stats.on_party(t + length * i / presses_each, seconds)
            stats.on_action(classify("a"), t + length * i / (presses_each - 1))
        t += length + 600
    stats.on_animal("owl", t - 600)
    return stats


def _ribbon_sessions():
    long_run = [100 + 2 * i for i in range(90)]
    return {
        "short_first": _presses([0, 2] + long_run),
        "short_last": _presses([2 * i for i in range(90)] + [278, 280]),
        "party_outlasts": _presses([0, 8, 150, 303], parties=[(150, 150)]),
        # a one-second party at the very end of a short first sitting
        "party_tail": _presses([0, 10, 20, 30, 40] + [200 + 2 * i for i in range(70)], parties=[(40, 1)]),
        "twelve": _presses([k * 300 + j * 2 for k in range(12) for j in range(4 + 5 * (k % 3))]),
        "forty": _presses(_sittings(40)),
        "forty_one": _presses(_sittings(41)),       # 40 breaks: the most that get gaps at 1080p
        "forty_two": _presses(_sittings(42)),
        "fifty": _presses(_sittings(50)),
        "scattered": _presses([0, 100, 200]),
        "single": _presses([0], animals=()),
        "one_instant": _presses([5, 5, 5]),
        "two_apart": _presses([0, 5]),
        "eleven_parties": _presses([i * 200 + 150 + j * 3 for i in range(11) for j in range(16)],
                                   parties=[(i * 200, 150) for i in range(11)]),
        "crowded_heading": _long_sittings(12, 1, 150, 130),
        "gold_first": _presses([i * 30 for i in range(400)] + [20000 + t for t in _sittings(5)]),
        "gold_last": _presses(_sittings(5) + [2000 + i * 30 for i in range(400)]),
        # twelve long sittings: the bracket is short, so the heading carries the words
        "keyed_first": _long_sittings(12, 0, 0, 130),
        "keyed_last": _long_sittings(12, 0, 0, 130, longest=11),
        # a crowded heading: the words about the gaps give way to the longest stretch
        "beside_right": _long_sittings(30, 40, 1, 400),
        "beside_left": _long_sittings(30, 40, 1, 400, longest=29),
        "one_time": _presses([0, 3, 6, 200, 203], animals=(("giraffe", 1), ("owl", 1), ("cow", 1))),
        "six_digits": _presses([i * 4 for i in range(60)],
                               animals=(("stegosaurus", 123456), ("owl", 99999))),
        # a party of no length on the very first and the very last press of one long sitting
        "party_edges": _presses([2 * i for i in range(200)], parties=[(0, 0), (398, 0)]),
    }


def _feed(events):
    """A session from ``(kind, letter, animal, time)``; kind "party" is an earned 150 s track."""
    stats = PlayStats()
    for kind, letter, animal, t in events:
        if kind == "party":
            stats.on_party(t, 150)
            continue
        stats.on_action(classify(letter.lower()), t)
        if animal:
            stats.on_animal(animal, t)
    return stats


@functools.cache
def _sessions():
    out = dict(card_preview.sessions())
    out["one_key"] = _feed([("key", "A", "alligator", 0)])
    long_names = ["velociraptor", "brachiosaurus", "triceratops", "pterodactyl", "stegosaurus"]
    out["long_names"] = _feed([("key", "V", name, i * 40 + j)
                               for i, name in enumerate(long_names) for j in range(12 - i)])
    out["many_breaks"] = _feed([("key", "B", "bear", i * 200 + j * 3) for i in range(300) for j in range(5)])
    out["no_animals"] = _feed([("key", "B", None, i * 4.0) for i in range(90)])
    out["party_first"] = _feed([("key", "B", "bear", 0), ("party", "", "", 1), ("key", "C", "cow", 155),
                                ("key", "C", "cow", 400), ("key", "D", "duck", 430)])
    out["last_minute"] = _feed([("key", "B", "bear", i * 3.0) for i in range(200)]
                               + [("key", "C", "cow", 900 + i * 3.0) for i in range(4)])
    out["dino"] = _feed([("key", "T", "stegosaurus", i * 4.0) for i in range(60)]
                        + [("key", "T", "pterodactyl", i * 4.0 + 1) for i in range(20)])
    out.update(_ribbon_sessions())
    assert list(out) == [*DEMO, *STRESS, *RIBBON]
    return out


class _Complaints(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


_art_in_use = None          # the mode this module last configured; other modules' leftovers don't count


@pytest.fixture(scope="module", autouse=True)
def restore_art_mode():
    global _art_in_use
    previous = animal_art._art_mode
    yield
    animal_art.set_art_mode(previous)
    _art_in_use = None


@pytest.fixture(scope="module")
def kitless(tmp_path_factory):
    """An asset root with no backdrop and no fonts in it."""
    return tmp_path_factory.mktemp("kitless")


def _use_art(mode):
    global _art_in_use
    if mode == "traced" and not animal_stencil.available():
        pytest.skip("SDL_image cannot rasterise SVG here, so there is no traced cast")
    if _art_in_use != mode:                   # switching drops the art caches, so only when needed
        animal_art.set_art_mode(mode)
        _art_in_use = mode
    assert animal_art.resolved_mode("giraffe") == mode


def _traced(draw):
    """``draw()`` with TRACE on: its result, the marks, and anything the card complained about."""
    complaints = _Complaints()
    playcard.log.addHandler(complaints)
    playcard.TRACE = []
    try:
        result = draw()
        return result, playcard.TRACE, complaints.messages
    finally:
        playcard.TRACE = None
        playcard.log.removeHandler(complaints)


@functools.cache
def _built(session, size, mode, root):
    _use_art(mode)
    build, marks, complaints = _traced(lambda: playcard.build_card(size, _sessions()[session], root))
    # a section that crashes is only logged and left out, which would pass every rule below
    assert not complaints, complaints
    layers = [(layer.name, layer.start + layer.duration, layer.duration,
               layer.surface.get_width() * layer.surface.get_height()) for layer in build.layers]
    return marks, layers


def _by_tag(marks):
    by = {}
    for tag, rect in marks:
        by.setdefault(tag, []).append(rect)
    return by


def _assert_whole_card(stats, marks):
    """What must be on the page for this session, so the rules have something to judge."""
    count = {tag: len(rects) for tag, rects in _by_tag(marks).items()}
    found = len(set(stats.letters_found))
    expected = {"title": 1, "sentence": 1, "letter": 26, "found": found, "missing": 26 - found}
    if stats.presses or stats.animal_counts:
        expected["shelf"] = 2
        expected["name"] = expected["medallion"] = min(4, len(stats.animal_counts))
        expected["figure"] = expected["footline"] = min(1, len(stats.animal_counts))
    assert {tag: count.get(tag, 0) for tag in expected} == expected
    assert count.get("hero", 0) >= 1
    if stats.time_played > 0:
        assert count.get("ground", 0) >= 1 and count.get("tick mark", 0) >= 2
        # "Start" and "End": even the shortest ribbon (240 units) has room for both
        assert count.get("end", 0) == 2
        if stats.sittings == 1 and stats.time_played >= 120:    # one long sitting names a time between them
            assert count.get("tick", 0) >= 1
        assert bool(count.get("tent")) == bool(stats.parties)
        assert bool(count.get("longest")) == bool(stats.timeline(1).breaks)
    elif stats.presses:
        # no length to draw: one mark on one short line, however many presses, and no axis
        assert (count.get("press", 0), count.get("ground", 0)) == (1, 1)
        assert not count.keys() & {"end", "tick", "tick mark", "gap", "tent", "span", "longest"}


# --------------------------------------------------------------------------
# A. Every mark has its own place
# --------------------------------------------------------------------------

def _misplaced(marks, size):
    k = min(size[0] / DESIGN[0], size[1] / DESIGN[1])
    ox, oy = (size[0] - DESIGN[0] * k) / 2, (size[1] - DESIGN[1] * k) / 2
    safe = pygame.Rect(ox + SAFE[0] * k - 1, oy + SAFE[1] * k - 1, SAFE[2] * k + 2, SAFE[3] * k + 2)
    cx, cy = ox + MOON[0] * k, oy + MOON[1] * k
    problems = []
    for tag, r in marks:
        if r.w and not safe.contains(r):
            problems.append(("outside the safe area", tag, r))
        if math.hypot(max(r.left, min(cx, r.right)) - cx, max(r.top, min(cy, r.bottom)) - cy) < GLOW * k - 1.5:
            problems.append(("in the moon's glow", tag, r))
    for (a, ra), (b, rb) in itertools.combinations(marks, 2):
        if ra.colliderect(rb) and not any({a, b} <= pair for pair in TOUCHING):
            problems.append(("collision", a, ra, b, rb))
    return problems


def _assert_marks_and_layers(session, size, mode, root):
    marks, layers = _built(session, size, mode, root)
    _assert_whole_card(_sessions()[session], marks)
    problems = _misplaced(marks, size)
    assert not problems, problems[:12]
    k = min(size[0] / DESIGN[0], size[1] / DESIGN[1])
    assert len(layers) <= 6
    assert all(duration > 0 and end <= playcard.ENTRANCE_SECONDS for _, end, duration, _ in layers), layers
    assert sum(area for *_, area in layers) <= 2.5e6 * k * k, layers


@pytest.mark.parametrize("session", [*DEMO, *STRESS, *RIBBON])
def test_every_mark_has_its_own_place_on_the_full_size_card(session):
    _assert_marks_and_layers(session, DESIGN, "painted", None)


@pytest.mark.parametrize("size", OTHER_SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", [*LIKELY, *RIBBON])
def test_every_mark_keeps_its_place_at_other_sizes(session, size):
    _assert_marks_and_layers(session, size, "painted", None)


@pytest.mark.parametrize("mode, kit", [("traced", "kits"), ("drawn", "kits"),
                                       ("painted", "kitless"), ("drawn", "kitless")])
@pytest.mark.parametrize("session", LIKELY)
def test_every_mark_keeps_its_place_with_older_art_and_missing_kits(session, mode, kit, kitless):
    _assert_marks_and_layers(session, DESIGN, mode, None if kit == "kits" else kitless)


# --------------------------------------------------------------------------
# B. The design's measurable rules, at 1920x1080
# --------------------------------------------------------------------------

def _rules(session):
    stats = _sessions()[session]
    marks, _ = _built(session, DESIGN, "painted", None)
    _assert_whole_card(stats, marks)
    return stats, _by_tag(marks)


@pytest.mark.parametrize("session", [*DEMO, *STRESS, *RIBBON])
def test_nothing_crowds_the_painted_bottom_border(session):
    _, by = _rules(session)
    low = max(r.bottom for rects in by.values() for r in rects)
    assert low <= BORDER_Y - BORDER_AIR, f"{BORDER_Y - low} px of air above the border"


@pytest.mark.parametrize("session", [s for s in (*DEMO, *STRESS, *RIBBON) if s != "zero"])
def test_the_hero_ribbon_and_alphabet_read_as_separate_blocks(session):
    _, by = _rules(session)
    headings = sorted(by["heading"], key=lambda r: r.y)
    sentence = by["sentence"][0]
    ribbon = min(r.top for r in headings if r.top > sentence.bottom)
    assert ribbon - sentence.bottom >= BLOCK_GAP
    if "longest" in by:
        assert headings[-1].top - max(r.bottom for r in by["longest"]) >= LOWER_GAP


@pytest.mark.parametrize("session", [*DEMO, *STRESS, *RIBBON])
def test_time_labels_never_straddle_a_gap(session):
    _, by = _rules(session)
    straddling = [(t, g) for t in by.get("tick", [])      # "Start" and "End" are tagged "end": see section D
                  for g in by.get("gap", []) if t.left < g.right and t.right > g.left]
    assert not straddling


@pytest.mark.parametrize("session", [s for s in (*DEMO, *STRESS, *RIBBON) if s not in ("zero", "no_animals", "single")])
def test_the_favourite_and_the_last_list_row_share_the_ground_line(session):
    _, by = _rules(session)
    assert by["footline"][0].top == GROUND_Y
    if len(by["name"]) > 1:
        assert by["name"][-1].bottom >= GROUND_Y - 2


@pytest.mark.parametrize("session", [s for s in (*DEMO, *STRESS, *RIBBON) if s != "zero"])
def test_each_shelf_holds_thirteen_evenly_set_letter_and_animal_cells(session):
    stats, by = _rules(session)
    assert [r.top for r in by["shelf"]] == list(SHELVES)
    for row, shelf in enumerate(SHELVES):
        figures = sorted((r for tag in ("found", "missing") for r in by.get(tag, []) if r.bottom == shelf),
                         key=lambda r: r.x)
        letters = sorted((r for r in by["letter"] if shelf - 70 < r.y < shelf), key=lambda r: r.x)
        assert (len(letters), len(figures)) == (13, 13), f"shelf at {shelf}"
        inner = {figure.left - letter.right for letter, figure in zip(letters, figures)}
        outer = [letter.left - figure.right for figure, letter in zip(figures, letters[1:])]
        assert len(inner) == 1, f"letter-to-figure gaps {inner} on the shelf at {shelf}"
        assert min(outer) >= 2 * max(inner), (inner, outer)
        assert max(outer) - min(outer) <= 2, outer
        small = [r for r in figures if r.w < FIGURE_MIN[0] and r.h < FIGURE_MIN[1]]
        assert not small, small
        # found animals stand in colour and the rest in shadow, each in its own letter's cell
        lit = [any(r.colliderect(figure) for r in by.get("found", [])) for figure in figures]
        assert lit == [letter in stats.letters_found for letter in list(ANIMAL_LETTERS)[row * 13:row * 13 + 13]]


def test_the_empty_card_has_one_heading_one_sentence_and_no_rules_or_axes():
    _, by = _rules("zero")
    assert len(by["hero"]) == 1 and len(by["sentence"]) == 1
    assert not by.keys() & {"ground", "shelf", "footline", "tick", "heading"}


# --------------------------------------------------------------------------
# C. The layers look the same as a flat drawing
# --------------------------------------------------------------------------

def _difference(a, b):
    """Per-channel ``|a - b|`` as a surface, worked by SDL's blitter rather than in Python."""
    out, other = a.copy(), b.copy()
    out.blit(b, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    other.blit(a, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    out.blit(other, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return out


@pytest.mark.parametrize("session", [*DEMO, *RIBBON])
def test_the_layered_card_matches_a_flat_drawing(session):
    _use_art("painted")
    stats = _sessions()[session]
    flat, marks, complaints = _traced(lambda: playcard._render_flat(DESIGN, stats))
    build = playcard.build_card(DESIGN, stats)
    assert not complaints, complaints
    laid = build.final()
    if pygame.image.tobytes(flat, "RGB") == pygame.image.tobytes(laid, "RGB"):
        return
    diff = _difference(flat, laid)
    raw = pygame.image.tobytes(diff, "RGB")
    assert sum(raw) / len(raw) < 0.5
    for tag, rect in marks:
        if tag == "shadow":                       # soft edges may differ under the favourite
            diff.fill((0, 0, 0), rect)
    worst = max(pygame.image.tobytes(diff, "RGB"))
    if worst > 24:
        loud = pygame.mask.from_threshold(diff, (0, 0, 0), (25, 25, 25, 255))
        loud.invert()
        assert False, f"channel difference {worst} outside the shadow, in {loud.get_bounding_rects()[:8]}"


# --------------------------------------------------------------------------
# D. The play ribbon
# --------------------------------------------------------------------------

def _scale(size):
    """The design grid on a card: its scale and top-left corner."""
    k = min(size[0] / DESIGN[0], size[1] / DESIGN[1])
    return k, (size[0] - DESIGN[0] * k) / 2, (size[1] - DESIGN[1] * k) / 2


def _ribbon(session, size, mode="painted", root=None):
    marks, _ = _built(session, size, mode, root)
    return _by_tag(marks)


def _design_y(rect, size):
    k, _, oy = _scale(size)
    return (rect.centery - oy) / k


def _bracket(by, size):
    """The gold marks under the bars: its rules, its two posts and the tie to words set beside it."""
    return [r for r in by.get("span", []) if _design_y(r, size) > BRACKET_TOP]


def _on_one_ground(rect, grounds):
    return any(g.left <= rect.left and rect.right <= g.right for g in grounds)


def _over_a_gap(by, size):
    """Marks about one moment or sitting that reach, left to right, into a gap. Heights are ignored:
    "Party" sits above the gap's rect and the longest stretch below it."""
    labels = [(tag, r) for tag in ("tick", "party") for r in by.get(tag, [])]
    labels += [("longest", r) for r in by.get("longest", []) if _design_y(r, size) > BRACKET_TOP]
    labels += [("span", r) for r in _bracket(by, size)]
    return [(tag, r, g) for tag, r in labels for g in by.get("gap", [])
            if r.left < g.right and r.right > g.left]


def _ribbon_cells(sessions, sizes):
    """One case per session and size."""
    return [pytest.param(session, size, id=f"{session}-{size[0]}x{size[1]}")
            for session in sessions for size in sizes]


ALL_SESSIONS = (*DEMO, *STRESS, *RIBBON)
AXIS_SESSIONS = tuple(s for s in ALL_SESSIONS if s not in NO_TIME)

@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_nothing_about_one_sitting_reaches_into_a_gap(session, size):
    by = _ribbon(session, size)
    assert by.get("ground")
    over = _over_a_gap(by, size)
    assert not over, over[:6]


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_time_and_party_labels_never_reach_into_a_gap(session, size):
    """The labels' part of the rule above, so a gold mark that fails there cannot hide a label."""
    over = [o for o in _over_a_gap(_ribbon(session, size), size) if o[0] in ("tick", "party")]
    assert not over, over[:6]


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_every_tent_stands_on_one_sitting(session, size):
    by = _ribbon(session, size)
    assert bool(by.get("tent")) == bool(_sessions()[session].parties)
    # a tent turned inside out (negative width) would pass the containment on both sides
    loose = [t for t in by.get("tent", []) if t.w <= 0 or not _on_one_ground(t, by["ground"])]
    assert not loose, (loose, by["ground"])


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_every_gold_mark_under_the_bars_stands_on_one_sitting(session, size):
    by = _ribbon(session, size)
    loose = [r for r in _bracket(by, size) if not _on_one_ground(r, by["ground"])]
    assert not loose, (loose, by["ground"])


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_the_gold_bracket_is_as_wide_as_one_sitting(session, size):
    """Two posts, and whenever gaps are drawn they stand on the two ends of one ground line."""
    stats = _sessions()[session]
    by = _ribbon(session, size)
    posts = sorted((r for r in _bracket(by, size) if r.h > r.w), key=lambda r: r.x)
    if stats.sittings < 2:
        assert not _bracket(by, size)
        return
    assert len(posts) == 2, posts
    if by.get("gap"):
        assert any(posts[0].left == g.left and posts[1].right == g.right for g in by["ground"]), (
            posts, by["ground"])


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session, which", [("gold_first", 0), ("gold_last", -1), ("short_first", -1),
                                            ("short_last", 0), ("beside_right", 0), ("beside_left", -1),
                                            ("keyed_first", 0), ("keyed_last", -1)])
def test_the_bracket_is_under_the_longest_sitting(session, which, size):
    by = _ribbon(session, size)
    ground = sorted(by["ground"], key=lambda r: r.x)[which]
    posts = sorted((r for r in _bracket(by, size) if r.h > r.w), key=lambda r: r.x)
    assert (posts[0].left, posts[-1].right) == (ground.left, ground.right)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_party_earned_as_a_sitting_ends_stays_on_that_side_of_the_gap(size):
    by = _ribbon("party_tail", size)
    assert len(by["tent"]) == 1 and len(by["gap"]) == 1
    tent = by["tent"][0]
    assert tent.w > 0 and tent.right <= by["gap"][0].left, (tent, by["gap"])


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_party_of_no_length_on_a_break_belongs_to_the_sitting_before_it(size):
    _use_art("painted")
    stats = _presses([0, 10, 20, 30, 40] + [200 + 2 * i for i in range(70)], parties=[(40, 0)])
    _, marks, complaints = _traced(lambda: playcard.build_card(size, stats))
    assert not complaints, complaints
    by = _by_tag(marks)
    assert len(by["tent"]) == 1 and len(by["gap"]) == 1
    assert by["tent"][0].w > 0 and by["tent"][0].right <= by["gap"][0].left, (by["tent"], by["gap"])


# --- the heading line -------------------------------------------------------

@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", ["keyed_first", "keyed_last"])
def test_a_short_bracket_at_either_end_is_keyed_in_the_heading(session, size):
    by = _ribbon(session, size)
    words = by["longest"]
    assert words and all(HEAD_BAND[0] <= _design_y(r, size) <= HEAD_BAND[1] for r in words), words

def _assert_heading_line(by, size):
    line = [(tag, r) for tag in ("heading", "burst", "longest", "span") for r in by.get(tag, [])
            if HEAD_BAND[0] <= _design_y(r, size) <= HEAD_BAND[1]]
    assert any(tag == "heading" for tag, _ in line), line
    k, ox, _ = _scale(size)
    outside = [(tag, r) for tag, r in line
               if r.left < ox + LEFT * k - 1 or r.right > ox + RIGHT * k + 1]
    assert not outside, outside
    hits = [(a, ra, b, rb) for (a, ra), (b, rb) in itertools.combinations(line, 2)
            if ra.colliderect(rb) and not a == b == "span"]           # the key's own three strokes
    assert not hits, hits


@pytest.mark.parametrize("session, size", _ribbon_cells([s for s in ALL_SESSIONS if s != "zero"], SIZES))
def test_the_ribbon_heading_line_keeps_to_the_margins_without_colliding(session, size):
    _assert_heading_line(_ribbon(session, size), size)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", ["twelve", "crowded_heading", "beside_right", "eleven_parties",
                                     "forty_two", "scattered", "single"])
def test_the_heading_line_holds_with_the_wider_fallback_fonts(session, size, kitless):
    _assert_heading_line(_ribbon(session, size, "painted", kitless), size)


# --- the gaps ---------------------------------------------------------------

# How many gaps each session must show at 1920x1080, counted by hand from its presses.
GAPS = {"short_first": 1, "short_last": 1, "party_outlasts": 1, "party_tail": 1, "twelve": 11, "forty": 39,
        "forty_one": 40, "forty_two": 0, "fifty": 0, "two_apart": 0, "eleven_parties": 0,
        "crowded_heading": 11, "party_edges": 0, "gold_first": 5, "gold_last": 5, "keyed_first": 11, "keyed_last": 11, "beside_right": 29, "beside_left": 29,
        "one_time": 1, "six_digits": 0, "typical": None, "many_breaks": 0}


@pytest.mark.parametrize("session", [s for s, n in GAPS.items() if n is not None])
def test_the_full_size_card_draws_a_visible_gap_for_each_break(session):
    by = _ribbon(session, DESIGN)
    gaps = by.get("gap", [])
    assert len(gaps) == GAPS[session]
    assert len(by["ground"]) == GAPS[session] + 1
    assert all(g.w >= 8 for g in gaps), gaps


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_the_gaps_on_one_card_are_equally_wide_and_part_the_ground(session, size):
    by = _ribbon(session, size)
    gaps = sorted(by.get("gap", []), key=lambda r: r.x)
    ground = sorted(by["ground"], key=lambda r: r.x)
    assert len({g.w for g in gaps}) <= 1, gaps
    assert all(g.w > 0 for g in gaps), gaps
    if gaps:
        assert [(a.right, b.left) for a, b in zip(ground, ground[1:])] == [(g.left, g.right) for g in gaps]
    else:
        assert len(ground) == 1 or all(a.right <= b.left for a, b in zip(ground, ground[1:]))


# --- the two ends of the axis -----------------------------------------------

def _assert_axis_ends(by, size):
    """"Start" is flush with the left end of the ribbon and "End" with its right end; both keep the
    air from each other, and from every time between them, that the times keep from one another."""
    ground = sorted(by["ground"], key=lambda r: r.x)
    ends = sorted(by.get("end", []), key=lambda r: r.x)
    assert len(ends) == 2, ends
    assert ends[0].left == ground[0].left, (ends[0], ground[0])
    assert ends[1].right == ground[-1].right, (ends[1], ground[-1])
    air = max(1, round(LABEL_AIR * _scale(size)[0]))
    labels = sorted([*ends, *by.get("tick", [])], key=lambda r: r.x)
    crowded = [(a, b) for a, b in zip(labels, labels[1:]) if b.left - a.right < air]
    assert not crowded, (air, crowded)


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_start_and_end_stand_at_the_two_ends_of_the_ribbon(session, size):
    _assert_axis_ends(_ribbon(session, size), size)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", ["typical", "marathon", "first_minute", "short_first", "short_last",
                                     "twelve", "forty_one", "one_time"])
def test_start_and_end_hold_with_the_wider_fallback_fonts(session, size, kitless):
    by = _ribbon(session, size, "painted", kitless)
    _assert_axis_ends(by, size)
    assert not _over_a_gap(by, size)


@pytest.mark.parametrize("minutes", [29, 59])
def test_a_time_label_that_would_crowd_start_is_left_out(minutes):
    """One long sitting ahead of 33 short ones, on the smallest card: the first time would fit its
    sitting, but stand closer to "Start" than two labels may."""
    _use_art("painted")
    long_s = minutes * 60
    times = [long_s * i / (long_s // 5 + 1) for i in range(long_s // 5 + 2)]
    times += [long_s + 600 + k * 603 + j * 3 for k in range(33) for j in range(2)]
    _, marks, complaints = _traced(lambda: playcard.build_card((480, 270), _presses(times)))
    assert not complaints, complaints
    _assert_axis_ends(_by_tag(marks), (480, 270))


# --- the party bursts -------------------------------------------------------

@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_party_bursts_stay_within_the_ends_of_the_ribbon(session, size):
    by = _ribbon(session, size)
    left = min(g.left for g in by["ground"])
    right = max(g.right for g in by["ground"])
    low, high = HEAD_BAND                    # the burst beside the heading's party total is not on the ribbon
    loose = [b for b in by.get("burst", [])
             if not low <= _design_y(b, size) <= high and (b.left < left or b.right > right)]
    assert not loose, (left, right, loose)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_party_at_either_end_of_the_ribbon_still_gets_its_burst(size):
    by = _ribbon("party_edges", size)
    bursts = sorted((b for b in by["burst"] if _design_y(b, size) > HEAD_BAND[1]), key=lambda r: r.x)
    ground = by["ground"][0]
    assert [bursts[0].left, bursts[-1].right] == [ground.left, ground.right] and len(bursts) == 2, bursts


# --- the bars ---------------------------------------------------------------

@functools.cache
def _bar_rects(session, size):
    """Every bar on the card, and the card's marks. Bars are not traced, so this listens to what
    ``_bars`` draws untagged: a rounded cap (a cut from a larger image) and the body under it."""
    _use_art("painted")
    drawn = []
    original = playcard._bars

    def listening(page, ribbon):
        blit, fill = page.blit, page.fill

        def spy_blit(tag, image, topleft, area=None):
            if tag is None and area is not None:
                drawn.append(pygame.Rect(topleft, area.size))
            blit(tag, image, topleft, area)

        def spy_fill(tag, colour, rect):
            if tag is None:
                drawn.append(pygame.Rect(rect))
            fill(tag, colour, rect)

        page.blit, page.fill = spy_blit, spy_fill
        try:
            original(page, ribbon)
        finally:
            del page.blit, page.fill

    playcard._bars = listening
    try:
        _, marks, complaints = _traced(lambda: playcard.build_card(size, _sessions()[session]))
    finally:
        playcard._bars = original
    assert not complaints, complaints
    columns = {}
    for piece in drawn:
        columns[piece.x] = columns[piece.x].union(piece) if piece.x in columns else piece
    return list(columns.values()), _by_tag(marks)


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_every_bar_stands_on_one_ground_line_and_none_crosses_a_gap(session, size):
    bars, by = _bar_rects(session, size)
    assert bars                                    # the rules below would pass on an empty list
    k, _, oy = _scale(size)
    foot = round(oy + BAR_FOOT * k)
    assert {bar.bottom for bar in bars} == {foot}
    assert all(0 < g.top - foot <= max(1, round(3 * k)) for g in by["ground"]), (foot, by["ground"])
    loose = [bar for bar in bars if sum(_on_one_ground(bar, [g]) for g in by["ground"]) != 1]
    assert not loose, (loose[:6], by["ground"])
    crossing = [(bar, g) for bar in bars for g in by.get("gap", [])
                if bar.left < g.right and bar.right > g.left]
    assert not crossing, crossing[:6]


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", ["twelve", "forty_one", "gold_first", "keyed_last"])
def test_every_sitting_on_a_card_with_gaps_has_bars_of_its_own(session, size):
    bars, by = _bar_rects(session, size)
    bare = [g for g in by["ground"] if not any(_on_one_ground(bar, [g]) for bar in bars)]
    assert not bare, bare
