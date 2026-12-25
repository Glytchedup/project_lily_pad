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

E. What each card says about itself, pinned session by session: how the longest stretch is written,
   where the parties are named, the time ticks, and the one short line for a session with no length.

The RIBBON sessions stress the sitting-by-sitting ribbon. They get A at every size in painted mode,
B and C at 1920x1080, and D and E at every size (the heading line also with no kits, for its wider fallback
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
          "party_edges", "valued", "bare_middle", "bare_after", "hour42", "hours224", "hours334", "party_last")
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
        # sittings of 1 s and 20 s: the longest takes its figure but not the words
        "valued": _presses([0, 1, 100, 120]),
        # fifty sittings of 15 s, but the ninth is 20 s: its bare bracket stands on the 2 min step
        "bare_middle": _presses([k * 300 + j * 5 for k in range(50) for j in range(5 if k == 8 else 4)]),
        # the ninth sitting starts just after 2 min: that label's centre misses the bare bracket,
        # its right half does not
        "bare_after": _presses([k * 300 + j * 5 for k in range(50)
                                for j in range({7: 5, 8: 6}.get(k, 4))]),
        # one press every 30 s, for the hero figures that reach furthest towards the moon
        "hour42": _presses([30 * i for i in range(205)]),
        "hours224": _presses([30 * i for i in range(289)]),
        "hours334": _presses([30 * i for i in range(429)]),
        # the music starts inside a column, and ends on the session's last press
        "party_last": _presses([5 * i for i in range(21)] + [102], parties=[(73, 29)]),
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
        # one bracket under the bars whenever play stopped: two "longest" marks, wherever they are
        # written (two in the break; one there and one in the heading's key; or two in the key), and
        # its strokes (four with a break; four and the key's three; three and the key's three)
        broke = bool(stats.timeline(1).breaks)
        assert count.get("longest", 0) == (2 if broke else 0)
        assert count.get("span", 0) in ((4, 7, 6) if broke else (0,))
    elif stats.presses:
        # no length to draw: one mark on one short line, however many presses, and no axis
        assert (count.get("press", 0), count.get("ground", 0), count.get("heading", 0) >= 1) == (1, 1, True)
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
        # a pair lets its two kinds touch each other, not two marks of one kind
        if ra.colliderect(rb) and not any({a, b} == pair for pair in TOUCHING):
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
                                            ("keyed_first", 0), ("keyed_last", -1), ("valued", -1)])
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
                                     "forty_two", "scattered", "single", "valued", "bare_middle",
                                     "one_instant", "party_last"])
def test_the_heading_line_holds_with_the_wider_fallback_fonts(session, size, kitless):
    _assert_heading_line(_ribbon(session, size, "painted", kitless), size)


# --- the gaps ---------------------------------------------------------------

# How many gaps each session must show at 1920x1080, counted by hand from its presses.
GAPS = {"short_first": 1, "short_last": 1, "party_outlasts": 1, "party_tail": 1, "twelve": 11, "forty": 39,
        "forty_one": 40, "forty_two": 0, "fifty": 0, "two_apart": 0, "eleven_parties": 0,
        "crowded_heading": 11, "party_edges": 0, "gold_first": 5, "gold_last": 5, "keyed_first": 11, "keyed_last": 11, "beside_right": 29, "beside_left": 29,
        "one_time": 1, "six_digits": 0, "typical": None, "many_breaks": 0,
        "valued": 1, "bare_middle": 0, "hour42": 0, "hours224": 0, "hours334": 0, "party_last": 0, "bare_after": 0}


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
@pytest.mark.parametrize("session", ["twelve", "forty_one", "gold_first", "keyed_last", "valued"])
def test_every_sitting_on_a_card_with_gaps_has_bars_of_its_own(session, size):
    bars, by = _bar_rects(session, size)
    bare = [g for g in by["ground"] if not any(_on_one_ground(bar, [g]) for bar in bars)]
    assert not bare, bare


# --------------------------------------------------------------------------
# E. What each card says about itself
# --------------------------------------------------------------------------

# How the longest stretch is written, session by session: "inline" (words and figure in the break of
# the bracket), "valued" (the figure there, words in a heading key), "bare" (both in the key). A
# session that is not listed never stopped for long, so it has no bracket.
INLINE = ("typical", "full", "one_party", "party_first", "last_minute", "short_first", "short_last",
          "party_outlasts", "party_tail", "gold_first", "gold_last")
VALUED = ("twelve", "one_time", "valued")
BARE = ("marathon", "many_breaks", "forty", "forty_one", "forty_two", "fifty", "crowded_heading",
        "keyed_first", "keyed_last", "beside_right", "beside_left", "bare_middle",
        "bare_after")
FORMS = {**dict.fromkeys(INLINE, "inline"), **dict.fromkeys(VALUED, "valued"),
         **dict.fromkeys(BARE, "bare")}
# form -> ("longest" under the bars, "longest" in the heading, "span" under, "span" in the heading)
FORM_MARKS = {"inline": (2, 0, 4, 0), "valued": (1, 1, 4, 3), "bare": (0, 2, 3, 3), None: (0, 0, 0, 0)}
FORM_ORDER = ["inline", "valued", "bare"]

# Time steps between "Start" and "End", worked out by hand from the minutes played: the first of
# 1, 2, 5, 10, 15, 30, 60, 120, 480 ... that divides them into seven or fewer, and its multiples.
STEPS = {"typical": 6, "first_minute": 0, "full": 5, "one_party": 6, "marathon": 3, "long_names": 2,
         "many_breaks": 5, "no_animals": 5, "party_first": 3, "last_minute": 5, "dino": 3,
         "short_first": 2, "short_last": 2, "party_outlasts": 2, "party_tail": 2, "twelve": 3,
         "forty": 3, "forty_one": 4, "forty_two": 4, "fifty": 4, "two_apart": 0, "eleven_parties": 3,
         "crowded_heading": 6, "gold_first": 6, "gold_last": 6, "keyed_first": 6, "keyed_last": 6,
         "beside_right": 4, "beside_left": 4, "one_time": 0, "six_digits": 3, "party_edges": 6,
         "valued": 0, "bare_middle": 6, "hour42": 6, "hours224": 4, "hours334": 3, "party_last": 1, "bare_after": 6}


# Time steps that fall on the words "Start" or "End", where a tick would pass for that word's own.
UNMARKED = {"last_minute": 1, "forty_one": 1, "beside_right": 1, "beside_left": 1}


def _under(by, size, tag):
    return [r for r in by.get(tag, []) if _design_y(r, size) > BRACKET_TOP]


def _in_head(by, size, tag):
    return [r for r in by.get(tag, []) if HEAD_BAND[0] <= _design_y(r, size) <= HEAD_BAND[1]]


def test_every_session_with_an_axis_has_its_time_steps_listed():
    assert sorted(STEPS) == sorted(AXIS_SESSIONS)


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_the_longest_stretch_is_written_the_way_this_session_calls_for(session, size):
    by = _ribbon(session, size)
    got = (len(_under(by, size, "longest")), len(_in_head(by, size, "longest")),
           len(_under(by, size, "span")), len(_in_head(by, size, "span")))
    want = FORMS.get(session)
    if want is None or min(size) >= 720:
        assert got == FORM_MARKS[want]
    else:
        # Small text stands at its size floor, where one platform's letters are wider than
        # another's: the words may give way to the figure, and the figure to the key, never back.
        plainer = FORM_ORDER[FORM_ORDER.index(want):]
        assert got in [FORM_MARKS[form] for form in plainer], (got, want)


def _assert_bracket(strokes, words, size):
    """A dimension line: two posts standing on the ends of a rule, which is whole or broken round
    ``words``."""
    k = _scale(size)[0]
    posts = sorted((r for r in strokes if r.h > r.w), key=lambda r: r.x)
    rules = sorted((r for r in strokes if r.w >= r.h and r not in posts), key=lambda r: r.x)
    # on the smallest card the shortest bracket's rules can be as tall as they are wide
    assert len(posts) == 2 and len(rules) == (2 if words else 1), strokes
    thin = max(1, round(2 * k))
    assert {p.w for p in posts} == {thin} and {r.h for r in rules} == {thin}, strokes
    y = rules[0].top
    assert {r.top for r in rules} == {y} and {p.bottom for p in posts} == {y}, strokes
    assert (rules[0].left, rules[-1].right) == (posts[0].left, posts[1].right), strokes
    if words:
        left, right = min(w.left for w in words), max(w.right for w in words)
        air = round(14 * k)
        for gap in (left - rules[0].right, rules[1].left - right):
            assert air - 3 <= gap <= air + 6, (gap, air, rules, words)
        assert all(w.top <= y < w.bottom for w in words), (y, words)


@pytest.mark.parametrize("session, size", _ribbon_cells(FORMS, SIZES))
def test_the_bracket_under_the_bars_breaks_round_what_is_written_in_it(session, size):
    by = _ribbon(session, size)
    words = _under(by, size, "longest")
    strokes = _under(by, size, "span")
    _assert_bracket(strokes, words, size)
    # whatever is written there stands within the bracket's own span, and on one sitting
    left, right = min(r.left for r in strokes), max(r.right for r in strokes)
    assert all(left < w.left and w.right < right for w in words), (strokes, words)
    assert all(_on_one_ground(w, by["ground"]) for w in words), (words, by["ground"])


@pytest.mark.parametrize("session, size", _ribbon_cells([*VALUED, *BARE], SIZES))
def test_the_heading_key_is_a_little_bracket_with_its_words_after_it(session, size):
    by = _ribbon(session, size)
    strokes, words = _in_head(by, size, "span"), sorted(_in_head(by, size, "longest"), key=lambda r: r.x)
    _assert_bracket(strokes, [], size)
    right = max(r.right for r in strokes)
    assert max(r.right for r in strokes) - min(r.left for r in strokes) == max(1, round(28 * _scale(size)[0]))
    assert right < words[0].left and all(a.right < b.left for a, b in zip(words, words[1:])), (strokes, words)


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_parties_are_named_on_their_tents_or_totalled_in_the_heading(session, size):
    by = _ribbon(session, size)
    stats = _sessions()[session]
    k = _scale(size)[0]
    tents = sorted(by.get("tent", []), key=lambda r: r.x)
    names = sorted(by.get("party", []), key=lambda r: r.x)
    bursts = sorted((b for b in by.get("burst", []) if _design_y(b, size) > HEAD_BAND[1]), key=lambda r: r.x)
    total = _in_head(by, size, "burst")
    if not stats.parties:
        assert (tents, names, bursts, total) == ([], [], [], [])
    elif names:                                    # "Party", after its burst, inside its own tent
        assert len(names) == len(bursts) == len(tents) == stats.parties and not total
        for burst, name, tent in zip(bursts, names, tents):
            assert tent.left - 1 <= burst.left and burst.right < name.left and name.right <= tent.right + 1, (
                tent, burst, name)
            # the pair sits in the middle of its tent
            assert abs((burst.left - tent.left) - (tent.right - name.right)) <= 3 + 4 * k, (tent, burst, name)
    else:                                          # the heading gives the total
        assert len(total) == 1
        said = [h for h in _in_head(by, size, "heading") if 0 <= h.left - total[0].right <= round(10 * k) + 3]
        assert len(said) == 1, (total, _in_head(by, size, "heading"))       # the number, after its burst
        # these sessions' parties stand far enough apart for a burst on every tent
        assert len(bursts) == len(tents), (tents, bursts)
        low, high = min(g.left for g in by["ground"]), max(g.right for g in by["ground"])
        for burst, tent in zip(bursts, tents):
            want = max(low, min(tent.centerx - burst.w / 2, high - burst.w))
            assert abs(burst.left - want) <= 1.5, (burst, tent)
            assert abs(burst.bottom - tent.top) <= max(1, round(k)), (burst, tent)


# the sessions in which a key was pressed while each party played, known from how they are built
PRESSED_AT_PARTIES = ("party_outlasts", "party_tail", "eleven_parties", "crowded_heading",
                      "beside_right", "beside_left", "party_edges", "party_last")


@pytest.mark.parametrize("session, size", _ribbon_cells(PRESSED_AT_PARTIES, SIZES))
def test_a_tent_has_the_bars_of_the_presses_made_during_its_party(session, size):
    bars, by = _bar_rects(session, size)
    assert by["tent"] and bars
    bare = [t for t in by["tent"] if not any(t.left <= bar.centerx < t.right for bar in bars)]
    assert not bare, (bare, bars[:6])


def test_a_tent_covers_every_column_its_music_touched():
    # one sitting of 102 s: 21 columns of 5 s, 40 px apart from x=150. The music plays from 73 s,
    # inside the fifteenth column, to the last press at 102 s, inside the twenty-first.
    bars, by = _bar_rects("party_last", DESIGN)
    assert [(t.left, t.right) for t in by["tent"]] == [(150 + 14 * 40, 150 + 21 * 40)]
    last = max(bars, key=lambda r: r.x)
    assert by["tent"][0].left < last.centerx < by["tent"][0].right, (by["tent"], last)


@pytest.mark.parametrize("session, size", _ribbon_cells(BARE, SIZES))
def test_no_time_label_is_written_over_a_bare_bracket(session, size):
    by = _ribbon(session, size)
    strokes = _under(by, size, "span")
    assert strokes and not _under(by, size, "longest")
    left, right = min(r.left for r in strokes), max(r.right for r in strokes)
    over = [t for t in by.get("tick", []) if t.left < right and t.right > left]
    assert not over, (strokes, over)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_bare_bracket_session_does_stand_on_a_time_step(size):
    """Without this the rule above could pass because no label ever came near the bracket."""
    by = _ribbon("bare_middle", size)
    strokes = _under(by, size, "span")
    left, right = min(r.left for r in strokes), max(r.right for r in strokes)
    near = max(1, round(6 * _scale(size)[0]))
    assert [m for m in by["tick mark"] if left - near <= m.centerx <= right + near], (strokes, by["tick mark"])


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_every_time_step_has_its_tick_mark_hanging_from_a_ground_line(session, size):
    by = _ribbon(session, size)
    k, _, oy = _scale(size)
    grounds, marks = by["ground"], sorted(by["tick mark"], key=lambda r: r.x)
    # whether or not its label could be written; only a step over "Start" or "End" goes unmarked
    assert len(marks) == 2 + STEPS[session] - UNMARKED.get(session, 0)
    assert len(marks) >= 2 + len(by.get("tick", []))
    words = by["end"]
    assert not [m for m in marks[1:-1] if any(w.left < m.right and m.left < w.right for w in words)]
    assert {m.w for m in marks} == {max(1, round(2 * k))}
    assert {g.h for g in grounds} == {max(1, round(3 * k))}
    loose = [m for m in marks
             if not any(g.top == m.top and g.left <= m.left and m.right <= g.right for g in grounds)]
    assert not loose, (loose, grounds)
    ends, inner = (marks[0], marks[-1]), marks[1:-1]
    assert ends[0].left == min(g.left for g in grounds) and ends[1].right == max(g.right for g in grounds)
    # "Start" and "End" are marked half as tall as a time step
    tall = max(1, round(10 * k))
    if inner:
        tall = inner[0].h
        assert {m.h for m in inner} == {tall} and 1 <= tall <= max(1, round(10 * k)), marks
        assert {m.h for m in ends} == {max(1, tall // 2)}, marks
        if size == DESIGN:
            assert tall == 10
    else:                                          # no step to compare with: still no taller than half
        assert len({m.h for m in ends}) == 1 and 1 <= ends[0].h <= max(1, tall // 2), marks


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_every_time_label_stands_under_its_own_tick_mark(session, size):
    by = _ribbon(session, size)
    inner = sorted(by["tick mark"], key=lambda r: r.x)[1:-1]
    for label in by.get("tick", []):
        above = [m for m in inner if label.left <= m.centerx <= label.right and m.bottom <= label.top]
        assert above, (label, inner)
        # centred on it, unless it had to keep to its own side of a gap
        ground = [g for g in by["ground"] if g.left <= above[0].left < g.right]
        if not any(label.left <= g.left + 2 or label.right >= g.right - 2 for g in ground):
            assert min(abs(label.centerx - m.centerx) for m in above) <= 2, (label, above)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", ["many_breaks", "hour42", "hours224", "hours334"])
def test_the_time_steps_of_an_unbroken_ribbon_are_evenly_spaced(session, size):
    by = _ribbon(session, size)
    marks = sorted(by["tick mark"], key=lambda r: r.x)
    start = by["ground"][0].left
    steps = [m.centerx - start for m in marks[1:-1]]
    assert len(by["ground"]) == 1 and len(steps) >= 2
    assert all(abs(x - steps[0] * (i + 1)) <= 2 + 0.5 * i for i, x in enumerate(steps)), steps


@pytest.mark.parametrize("session, size", _ribbon_cells(AXIS_SESSIONS, SIZES))
def test_a_gap_reaches_from_the_tent_tops_to_the_time_labels(session, size):
    by = _ribbon(session, size)
    k, _, oy = _scale(size)
    assert {(g.top, g.bottom) for g in by.get("gap", [])} <= {(round(oy + 540 * k), round(oy + 682 * k))}


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session, value", [("hour42", "1 h 42 min"), ("hours224", "2 h 24 min"),
                                            ("hours334", "3 h 34 min")])
def test_the_long_hero_figures_clear_the_moon_with_the_fallback_fonts_too(session, value, size, kitless):
    assert playcard.format_duration(_sessions()[session].time_played) == value
    marks, _ = _built(session, size, "painted", kitless)
    hero = [(tag, r) for tag, r in marks if tag == "hero"]
    assert len(hero) == 4
    assert not _misplaced(hero, size), _misplaced(hero, size)


# --- no length to draw ------------------------------------------------------

# one press; several in one moment; several with over a minute between each
HELLOS = ("single", "one_key", "one_instant", "scattered")


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("session", HELLOS)
def test_the_one_mark_stands_inside_a_short_line_with_line_on_both_sides(session, size):
    by = _ribbon(session, size)
    k, ox, oy = _scale(size)
    (ground,), (press,) = by["ground"], by["press"]
    assert abs(ground.left - (ox + LEFT * k)) <= 1 and abs(ground.w - 240 * k) <= 1, ground
    assert abs(press.left - (ox + (LEFT + 76) * k)) <= 1, press          # a third of the way along
    assert press.w == max(1, round(8 * k))
    assert ground.left < press.left and press.right < ground.right, (press, ground)
    foot = round(oy + BAR_FOOT * k)
    assert press.bottom == foot and ground.top == foot + max(1, round(3 * k)), (press, ground)
    assert ground.h == max(1, round(3 * k))
    assert abs(press.h - (96 - 4) * k) <= 1.5, press


@pytest.mark.parametrize("session", HELLOS)
def test_the_one_mark_has_a_rounded_cap(session):
    _use_art("painted")
    build = playcard.build_card(DESIGN, _sessions()[session])
    (layer,) = [layer for layer in build.layers if layer.name == "hello"]
    x, y = LEFT + 76, BAR_FOOT - 96          # the top of the whole 96 px mark
    at = lambda dx, dy: layer.surface.get_at((x + dx - layer.pos[0], y + dy - layer.pos[1]))
    assert at(4, 1).a > 200 and tuple(at(4, 1))[:3] == playcard.BLUE
    assert at(0, 0).a < 100                               # its corner is rounded away


def test_each_kind_of_hello_says_its_own_thing():
    """TRACE holds no wording, so the lengths of the lines tell the three cases apart: the context in
    the heading ("all at once" < "and then all was still" < "in moments a minute or more apart") and the
    sentence under the hero, which is longer only for presses apart."""
    cards = {s: _ribbon(s, DESIGN) for s in ("one_instant", "single", "scattered")}
    lines = {s: sorted(_in_head(by, DESIGN, "heading"), key=lambda r: r.x) for s, by in cards.items()}
    assert all(len(line) == 2 for line in lines.values()), lines        # the presses, then the context
    context = {s: line[1].w for s, line in lines.items()}
    assert context["one_instant"] + 80 < context["single"] < context["scattered"] - 80, context
    sentence = {s: by["sentence"][0].w for s, by in cards.items()}
    assert sentence["single"] == sentence["one_instant"] < sentence["scattered"] - 80, sentence


def test_parties_too_close_for_a_burst_each_get_none():
    """Two short parties half a minute apart in an hour: neighbouring tents, narrower than a burst."""
    _use_art("painted")
    stats = _presses([10 * i for i in range(361)], parties=[(1000, 1), (1030, 1)])
    _, marks, complaints = _traced(lambda: playcard.build_card(DESIGN, stats))
    assert not complaints, complaints
    by = _by_tag(marks)
    tents = sorted(by["tent"], key=lambda r: r.x)
    assert len(tents) == 2 and tents[1].left - tents[0].left < 39, tents
    assert not [b for b in by["burst"] if _design_y(b, DESIGN) > HEAD_BAND[1]], by["burst"]
    assert len(_in_head(by, DESIGN, "burst")) == 1         # the heading still gives the total
    assert not _misplaced(marks, DESIGN)


# The times named along the axis, written out by hand: one press every 30 s for the minutes given.
TIMES = {
    14: ("2 min", "4 min", "6 min", "8 min", "10 min", "12 min"),        # exactly seven steps of two
    102: ("15 min", "30 min", "45 min", "1 h", "1 h 15 min", "1 h 30 min"),
    130: ("20 min", "40 min", "1 h", "1 h 20 min", "1 h 40 min", "2 h"),
    144: ("30 min", "1 h", "1 h 30 min", "2 h"),
    214: ("1 h", "2 h", "3 h"),
}


@pytest.mark.parametrize("minutes", TIMES)
def test_one_long_sitting_names_these_times(minutes):
    _use_art("painted")
    stats = _presses([30 * i for i in range(2 * minutes + 1)])
    _, marks, complaints = _traced(lambda: playcard.build_card(DESIGN, stats))
    assert not complaints, complaints
    labels = sorted(_by_tag(marks)["tick"], key=lambda r: r.x)
    face = playcard.typeface.font("text", 26)
    wanted = [playcard.typeface.render(face, text, playcard.SOFT).get_bounding_rect().w for text in TIMES[minutes]]
    assert [label.w for label in labels] == wanted


@pytest.mark.parametrize("seconds, form", [(50, "valued"), (100, "inline")])
def test_a_bracket_with_its_figure_written_on_it_keeps_the_time_above_it(seconds, form):
    """Only a bare bracket loses the time label over it. Six 20 s sittings put the longest one on
    the 2 min step."""
    _use_art("painted")
    starts = [k * 300 for k in range(9)]
    times = [t + j * 5 for i, t in enumerate(starts) for j in range((seconds if i == 6 else 20) // 5 + 1)]
    _, marks, complaints = _traced(lambda: playcard.build_card(DESIGN, _presses(times)))
    assert not complaints, complaints
    by = _by_tag(marks)
    got = (len(_under(by, DESIGN, "longest")), len(_in_head(by, DESIGN, "longest")))
    assert got == FORM_MARKS[form][:2]
    strokes = _under(by, DESIGN, "span")
    left, right = min(r.left for r in strokes), max(r.right for r in strokes)
    assert [t for t in by["tick"] if t.left < right and t.right > left], (strokes, by["tick"])


def test_a_tent_stops_where_its_party_does():
    """A party is the time up to its last instant. A press made on that instant, when it is also
    a column's edge, opens the column after the tent; every press before it stands under."""
    _use_art("painted")
    stats = _presses([5 * i for i in range(21)], parties=[(70, 30)])      # music and play end at 100 s
    drawn = []
    original = playcard._bars

    def listening(page, ribbon):
        blit = page.blit
        page.blit = lambda tag, image, topleft, area=None: (
            drawn.append(topleft[0]) if tag is None and area is not None else None,
            blit(tag, image, topleft, area))
        try:
            original(page, ribbon)
        finally:
            del page.blit

    playcard._bars = listening
    try:
        _, marks, complaints = _traced(lambda: playcard.build_card(DESIGN, stats))
    finally:
        playcard._bars = original
    assert not complaints and drawn, complaints
    (tent,) = _by_tag(marks)["tent"]
    last, before = sorted(drawn)[-1], sorted(drawn)[-2]
    assert tent.left <= before < tent.right <= last, (tent, before, last)
    assert len([x for x in drawn if tent.left <= x < tent.right]) == 6     # the presses at 70..95 s


def test_a_time_step_just_short_of_the_end_keeps_clear_of_the_end_tick():
    _use_art("painted")
    times = [k * 200 + j * 3 for k in range(300) for j in range(5)]      # an hour of play, never gapped
    stats = _presses(times + [times[-1] + 1])                            # and one second more
    _, marks, complaints = _traced(lambda: playcard.build_card(DESIGN, stats))
    assert not complaints, complaints
    assert not _misplaced(marks, DESIGN), _misplaced(marks, DESIGN)
