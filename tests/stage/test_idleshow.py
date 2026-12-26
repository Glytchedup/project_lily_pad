"""The idle show (docs/stage/SPEC-16-idle-ladder.md, 16.5): who comes, how it moves, and that it
is never in the way of a key."""

import random

import pygame
import pytest

from lilypad.effects.animals import GAITS
from lilypad.stage import cast, runtime
from lilypad.stage.engine import SUBJECT_EVERY
from lilypad.stage.friend import DROP_SECONDS
from lilypad.stage.idleshow import (BREATH, CALL_EVERY, CALL_FROM, CALL_GAIN, CROSS_SECONDS,
                                    FIRST_BREATH, MOST_CROSSING, NEXT_AT, PEEK_AFTER, PEEK_SECONDS,
                                    STEP_SECONDS, IdleShow)
from lilypad.stage.party import KEY_OF

from .test_ladder import FRAME, SIZE, House

SHOW = dict(attract_minutes=0.001, night_minutes=0.0)      # on at once, and for ever
W, H = SIZE


def watch(house, seconds, step=0.05):
    """``(when it came on, name, "cross" or "peek")`` for everybody who comes in that time."""
    seen, here, end = [], set(house.show.figures), house.now + seconds
    while house.now < end:
        house.frame(step)
        came = set(house.show.figures) - here
        assert len(came) <= 1
        seen += [(house.now, *figure) for figure in came]
        here = set(house.show.figures)
    return seen


def until_peek(house):
    house.until(lambda: any(how == "peek" for _, how in house.show.figures), 200.0, step=0.05)
    return next(name for name, how in house.show.figures if how == "peek")


def cross(house, name):
    """A show in which ``name`` is the first across, on the frame it sets out."""
    house.show.clear()
    house.show._deck[:] = [name]
    house.until(lambda: house.show.figures == [(name, "cross")], 3.0)
    return house.show._crossers[0]


def pictures(house, monkeypatch, names):
    """Leave small pictures to these friends only."""
    monkeypatch.setattr(type(house.engine.art), "small_names", property(lambda art: frozenset(names)))


# ---------------------------------------------------------------- who comes

def test_everybody_comes_before_anybody_comes_again():
    house = House(**SHOW)
    names = [name for _, name, _ in watch(house, 1100.0)]
    rounds = [names[i:i + len(cast.FRIENDS)] for i in range(0, len(names), len(cast.FRIENDS))]
    assert len(rounds) >= 4
    for whole in rounds[:-1]:
        assert sorted(whole) == sorted(cast.FRIENDS)
    assert len(set(rounds[-1])) == len(rounds[-1])
    assert rounds[0] != rounds[1]
    assert all(a != b for a, b in zip(names, names[1:]))


def test_nobody_comes_twice_in_a_row_when_the_deck_is_dealt_again():
    for seed in range(300):
        house_rng = random.Random(seed)
        engine = type("Engine", (), dict(rng=house_rng, friends_met=["cow", "duck"]))()
        engine.art = type("Art", (), dict(small_names=frozenset({"cow", "fox"})))()
        show = IdleShow.__new__(IdleShow)
        show._engine, show._deck, show._last = engine, [], "cow"
        show._deal()
        assert show._deck[0] != "cow" and sorted(show._deck) == sorted(cast.FRIENDS)


def test_the_friends_she_has_met_come_first():
    house = House(attract_minutes=0.05, night_minutes=0.0)
    for key in "CFGH":
        house.tap(key)
        house.run(1.0)
    met = set(house.engine.friends_met)
    assert len(met) == 4
    house.until(lambda: house.show.active, 20.0)
    assert {name for _, name, _ in watch(house, 60.0)[:4]} == met
    # Another day's show, with somebody new: still to come in this round, so she is next.
    waiting = [name for name in house.show._deck if name in house.engine.art.small_names]
    house.tap(next(key for key in "ABDEIJKLMNOPQRSTUVWXYZ"
                   if cast.friend_for_key(key) == waiting[-1]))
    house.until(lambda: house.show.active, 20.0)
    assert watch(house, 5.0)[0][1] == waiting[-1]


def test_the_same_seed_puts_on_the_same_show():
    one, two = (watch(House(**SHOW), 120.0) for _ in range(2))
    assert one == two


def test_those_without_a_small_picture_only_look_in():
    house = House(**SHOW)
    small = house.engine.art.small_names
    assert small and small < set(cast.FRIENDS)
    came = watch(house, 500.0)
    for _, name, how in came:
        assert how == "peek" or name in small
    assert {name for _, name, how in came if how == "peek"} >= set(cast.FRIENDS) - small
    # Never more crossings in a row than this, so somebody big looks in every minute or so.
    run = 0
    for _, _, how in came:
        run = run + 1 if how == "cross" else 0
        assert run <= PEEK_AFTER


def test_with_no_small_pictures_at_all_everybody_looks_in(monkeypatch):
    house = House(**SHOW)
    pictures(house, monkeypatch, ())
    came = watch(house, 60.0)
    assert len(came) >= 6 and {how for *_, how in came} == {"peek"}


def test_with_a_small_picture_of_everybody_they_still_look_in(monkeypatch):
    house = House(**SHOW)
    pictures(house, monkeypatch, cast.FRIENDS)
    monkeypatch.setattr(house.engine.art, "small", lambda name, pose, get=house.engine.art.small: (
        get(name, pose) or get("lion", pose)))
    assert {how for *_, how in watch(house, 120.0)} == {"cross", "peek"}


# ------------------------------------------------------------------ the pace

def test_two_at_most_cross_and_whoever_looks_in_has_the_page_alone():
    house = House(**SHOW)
    empty_since = house.now
    crossings, breaths = 0, []
    for _ in range(int(400 / 0.05)):
        before = house.show.figures
        house.frame(0.05)
        ways = [how for _, how in house.show.figures]
        assert ways.count("cross") <= MOST_CROSSING
        assert ways == ["peek"] or "peek" not in ways
        came = set(house.show.figures) - set(before)
        if came and len(ways) == 2:
            first = house.show._crossers[0]
            assert first.through(house.now) == pytest.approx(NEXT_AT, abs=0.01)
            crossings += 1
        elif came:                                   # onto a page that must have been empty
            breaths.append(house.now - (empty_since or house.now))
        if house.show.bounds(house.now):
            empty_since = None
        elif empty_since is None:
            empty_since = house.now
    assert crossings > 5 and len(breaths) > 5
    assert breaths[0] == pytest.approx(FIRST_BREATH, abs=0.2)      # and the wait for the show
    assert all(wait == pytest.approx(BREATH, abs=0.11) for wait in breaths[1:])


@pytest.mark.parametrize("name", ["lion", "alligator", "giraffe", "rabbit", "owl"])
def test_a_crosser_goes_from_beyond_one_edge_to_beyond_the_other(name):
    house = House(**SHOW)
    crosser = cross(house, name)
    seconds = CROSS_SECONDS[GAITS.get(name, "walk")]
    began, xs = crosser.started, []
    while not crosser.gone(house.now):
        xs.append(crosser.bounds(house.now).x)
        house.frame()
    assert house.now - began == pytest.approx(seconds, abs=2 * FRAME)
    assert xs[0] <= -crosser.bounds(began).w + 1 and xs[-1] >= W - 3
    assert xs == sorted(xs)                                   # it never slides back
    assert max(b - a for a, b in zip(xs, xs[1:])) <= W / 100  # and never darts


def test_a_walker_plants_a_foot_at_every_step_and_slows_as_it_does():
    house = House(**SHOW)
    crosser = cross(house, "lion")
    began, poses = crosser.started, []
    for i in range(400):
        share, lift, stepping = crosser._moving(i / 100)
        poses.append(stepping)
        assert 0 <= lift <= 0.01 * H
    changes = [i / 100 for i in range(1, 400) if poses[i] != poses[i - 1]]
    assert changes == pytest.approx([STEP_SECONDS * n for n in range(1, len(changes) + 1)], abs=0.011)
    plant = 3 * STEP_SECONDS
    speed = [crosser._moving(t + 0.01)[0] - crosser._moving(t)[0]
             for t in (plant - 0.01, plant + STEP_SECONDS / 2)]
    assert 0 < speed[0] < speed[1]
    assert crosser._moving(plant)[1] == pytest.approx(0.0, abs=1e-9)    # on the ground at the plant
    assert began <= house.now


def test_no_walker_skates_on_a_held_pose():
    """What the picture glides while one pose is held, against its own width."""
    house = House((1920, 1080), **SHOW)
    walkers = [name for name in house.engine.art.small_names if GAITS.get(name, "walk") == "walk"]
    assert {"fox", "koala", "giraffe", "elephant"} <= set(walkers)
    assert STEP_SECONDS >= 0.3                                # nor does it scurry
    for name in walkers:
        crosser = cross(house, name)
        x = [crosser._at(crosser.started + n * STEP_SECONDS)[0].centerx for n in range(8)]
        widest = max(b - a for a, b in zip(x, x[1:]))
        assert widest <= 0.33 * crosser.bounds(house.now).w, name


def test_a_hopper_is_still_on_the_ground_and_stretched_in_the_air():
    house = House(**SHOW)
    crosser = cross(house, "rabbit")
    for i in range(1400):
        a, b = crosser._moving(i / 100), crosser._moving((i + 1) / 100)
        if not a[2] and not b[2]:
            assert a[0] == b[0] and a[1] == 0.0
        elif a[2]:
            assert a[1] >= 0.0
    assert max(crosser._moving(i / 100)[1] for i in range(100)) > 0.05 * H


@pytest.mark.parametrize("name", ["lion", "alligator", "giraffe", "rabbit"])
def test_feet_stay_with_the_grass_all_the_way(name):
    """At the lip where the bank is up, on the far shore beside it: never in the air, and never
    so deep that the legs are gone."""
    house = House((1280, 720), **SHOW)
    h, layout = 720, house.engine.layout
    crosser = cross(house, name)
    tall = house.engine.art.small(name, "idle").get_height()
    while not crosser.gone(house.now):
        rect, ground, stepping = crosser._at(house.now)
        if 0 <= rect.centerx < layout.w:
            crest = layout.crest(rect.centerx)
            assert ground <= 0.75 * h                          # never down in the pond
            if crest < 0.70 * h:                               # on the bank
                assert 0 <= ground - crest <= 0.05 * h
            if not stepping or GAITS.get(name) != "hop":
                assert ground - 0.01 * h <= rect.bottom <= ground + 1
        assert crosser.bounds(house.now).h > tall * 0.8
        house.frame()


def test_flyers_keep_to_the_sky_clear_of_the_middle_of_the_sun():
    house = House(**SHOW)
    flyers = [name for name in house.engine.art.small_names if GAITS.get(name) == "fly"]
    assert flyers
    for name in flyers:
        crosser = cross(house, name)
        while not crosser.gone(house.now):
            rect = crosser.bounds(house.now)
            assert 0 < rect.top and rect.bottom < 0.36 * H, name
            house.frame(0.05)


# ------------------------------------------------------- the picture

def frame_of(house):
    surface = pygame.Surface(house.engine.size)
    house.engine.draw(surface)
    return surface


def differs(a, b):
    return pygame.mask.from_threshold(a, (0, 0, 0), (6, 6, 6, 255), b)


@pytest.mark.parametrize("light", ["day", "moon"])
def test_crossers_go_behind_the_bank_and_behind_lily_and_pip(light):
    """Whatever a crosser changes on the page lies in its own rectangle and never on the bank's
    solid part, and Lily and Pip stand in front of it."""
    size = (1920, 1080)
    house = House(size, light=light, **SHOW)
    art, engine = house.engine.art, house.engine
    crosser = cross(house, "alligator")
    solid = pygame.mask.from_surface(art.bank, 254)
    seen = 0
    for _ in range(28):
        house.run(0.5, step=0.1)
        if crosser.gone(house.now):
            break
        with_it = frame_of(house)
        figures, house.show._crossers = house.show._crossers, []
        without = frame_of(house)
        house.show._crossers = figures
        changed = differs(with_it, without)
        changed.invert()
        seen += changed.count()
        outside = pygame.mask.Mask(size, fill=True)
        for rect in house.show.bounds(house.now):
            outside.erase(pygame.mask.Mask(rect.size, fill=True), rect.topleft)
        assert changed.overlap_area(outside, (0, 0)) == 0
        assert changed.overlap_area(solid, (0, art.bank_top)) == 0
    assert seen > 2000
    assert engine.friend is None


def changed(one, other, rect):
    """The share of the pixels in ``rect`` that differ between two frames."""
    a, b = (pygame.image.tobytes(frame.subsurface(rect), "RGB") for frame in (one, other))
    return sum(a[i:i + 3] != b[i:i + 3] for i in range(0, len(a), 3)) / (len(a) // 3)


def test_a_peeker_stands_where_a_friend_stands_with_its_word_on_the_bank(monkeypatch):
    house = House(**SHOW)
    name = until_peek(house)
    house.run(1.5)
    (sprite, alpha) = house.show.word(house.now)
    assert sprite is house.engine.art.word(cast.word_for(name)) and alpha == 1.0
    peeker_box, = house.show.bounds(house.now)
    above = pygame.Rect(peeker_box.topleft, (peeker_box.w, house.engine.art.bank_top - peeker_box.top))
    word_box = sprite.rect_at(house.engine.layout.centre_x, house.engine.layout.word_baseline)
    shown = frame_of(house)
    monkeypatch.setattr(house.show, "_peeker", None)
    empty = frame_of(house)
    monkeypatch.undo()
    assert changed(shown, empty, above) > 0.3 and changed(shown, empty, word_box) > 0.2
    house.tap(next(k for k in cast.DINOSAUR_KEYS.keys() | set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
                   if cast.friend_for_key(k) == name))
    house.run(1.5)
    (_, friend_box), = house.engine.subjects()
    assert peeker_box.centerx == friend_box.centerx
    assert abs(peeker_box.top - friend_box.top) <= 3


def test_the_word_stays_off_when_the_parent_wants_none():
    house = House(word=False, **SHOW)
    until_peek(house)
    house.run(1.5)
    assert house.show.word(house.now) is None


def test_the_figures_are_drawn_in_the_light_they_are_given():
    """Full light by day and by moon, like a friend; dimmed when they drop as the sun goes down."""
    house = House(**SHOW)
    crosser = cross(house, "lion")
    art, given = house.engine.art, []

    def tone(image):
        given.append(image)
        return image

    page = pygame.Surface(SIZE)
    for step, pose in ((2.5, "idle"), (3.5, "step")):
        crosser.draw(page, crosser.started + step * STEP_SECONDS, tone)
        assert given.pop() is art.small("lion", pose) and not given

    until_peek(house)
    house.run(1.5)
    house.show.draw(page, house.now, tone)
    assert given


# ---------------------------------------------------------- not in anyone's way

def test_nobody_in_the_show_is_a_subject_or_is_met():
    house = House(**SHOW)
    engine = house.engine
    kinds, start = set(), house.now
    while house.now - start < 200.0:
        house.frame(0.05)
        kinds |= {how for _, how in house.show.figures}
        assert engine.subjects() == [] and engine.may_replace(house.now)
        assert engine.friend is None and engine.friend_key is None and engine.friend_up is None
        assert not engine.friends_met and engine.last_friend is None and house.met == []
        assert engine.attract is None
    assert kinds == {"cross", "peek"}
    assert set(house.heard()) <= {("voice", name) for name in cast.FRIENDS}


@pytest.mark.parametrize("key, name", [("C", "cow"), ("LEFTSHIFT", None), ("3", "ducklings")])
def test_a_key_at_any_moment_sends_everybody_off_and_acts_as_always(key, name):
    house = House(**SHOW)
    for i in range(24):
        house.run(2.0 + 1.37 * i % 5, step=0.1)
        on_page = bool(house.show.bounds(house.now))
        at = house.now + FRAME
        house.frame(down=[key])
        assert not house.show.active and house.show.figures == [] and house.engine.show_key is None
        subjects = [who for who, _ in house.engine.subjects()]
        assert subjects[-1:] == ([name] if name else []), (i, on_page)
        house.frame(up=[key])
        house.until(lambda: not house.show.bounds(house.now), DROP_SECONDS + 2 * FRAME)
        if key == "C":
            house.run(1.0)
            assert house.heard(at, "name", "voice") == [("name", "cow"), ("voice", "cow")]
        house.until(lambda: house.show.figures, 40.0, step=0.05)


def test_a_figure_that_drops_goes_down_where_it_is_and_not_across_the_water():
    house = House(**SHOW)
    for wait in (1.5, 5.0, 12.5):                         # over the water, the bank, the water
        crosser = cross(house, "lion")
        house.run(wait)
        x = crosser.bounds(house.now).x
        house.frame(down=["LEFTSHIFT"])
        top = crosser.bounds(house.now).top
        tops = [top]
        while not crosser.gone(house.now):
            rect = crosser.bounds(house.now)
            assert rect.x == pytest.approx(x, abs=2)
            assert rect.bottom <= crosser._at(house.now)[1]      # nothing shows below its ground
            tops.append(rect.top)
            house.frame()
        assert tops == sorted(tops) and tops[-1] > top + 0.1 * H
        house.frame(up=["LEFTSHIFT"])


def test_the_show_waits_for_whoever_is_still_up():
    house = House(attract_minutes=0.001, night_minutes=0.0)
    house.tap("C")
    while house.engine.subjects():
        house.frame()
        assert house.show.figures == []
    house.until(lambda: house.show.figures, 1.0)


# ------------------------------------------------- her key on the one looking in

def look_in(house, monkeypatch, name, when):
    """``name`` looking in, caught while it rises, rests or sinks by itself."""
    pictures(house, monkeypatch, ())
    house.show.clear()
    house.show._deck[:] = [name]
    house.until(lambda: house.show.figures == [(name, "peek")], 3.0)
    if when == "resting":
        house.run(1.5)
    elif when == "sinking":
        house.until(lambda: not house.show.figures, PEEK_SECONDS + 1.0)
        house.run(0.3)
    assert len(house.show.bounds(house.now)) == 1


@pytest.mark.parametrize("when", ["rising", "resting", "sinking"])
@pytest.mark.parametrize("name", ["cow", "giraffe", "owl", "brachiosaurus"])
def test_her_key_on_whoever_is_looking_in_sends_that_one_down_and_up_again(monkeypatch, name, when):
    house = House(**SHOW)
    engine = house.engine
    look_in(house, monkeypatch, name, when)
    stood = house.show.bounds(house.now)[0]
    shown = house.show._peeker.word_alpha(house.now)
    at, key = house.now + FRAME, KEY_OF[name]
    house.frame(down=[key])
    friend = engine.friend_up
    tops, words = [friend.bounds(house.now).top], []
    assert abs(tops[0] - stood.top) <= 6                      # the same figure, where it stood
    for i in range(60):
        house.frame(up=[key] if i == 0 else ())
        assert house.show.bounds(house.now) == []             # and no second one
        assert [who for who, _ in engine.subjects()] == [name]
        tops.append(friend.bounds(house.now).top)
        words.append(friend.word_alpha(house.now))
    assert tops[1] > tops[0]                                  # seen to answer on the next frame
    low = tops.index(max(tops))
    assert max(tops) >= engine.art.cover - 1 and low * FRAME <= DROP_SECONDS + FRAME    # out of sight
    assert min(tops[low:int(0.45 / FRAME)]) <= tops[-1] + 1   # and soon up again
    assert min(words) >= shown - 1e-6 and words[-1] == 1.0    # the word never fades out
    house.run(0.5)
    assert house.heard(at, "name", "voice") == [("name", name), ("voice", name)]
    assert engine.friends_met == house.met == [name]


def test_a_friend_that_was_swaying_goes_down_where_it_stood(monkeypatch):
    house = House(**SHOW)
    look_in(house, monkeypatch, "cow", "resting")
    house.show._peeker.sway = 12.0                            # as at the end of a party
    x = house.show.bounds(house.now)[0].centerx
    house.frame(down=["C"])
    friend = house.engine.friend_up
    assert friend.bounds(house.now).centerx == x
    house.run(DROP_SECONDS + 0.05)
    assert friend.bounds(house.now).centerx == x - 12


def test_another_key_never_makes_one_that_is_leaving_stay_longer(monkeypatch):
    house = House(**SHOW)
    look_in(house, monkeypatch, "cow", "resting")
    house.until(lambda: not house.show.figures, PEEK_SECONDS + 1.0)
    house.run(0.76)
    assert house.show.bounds(house.now)
    house.tap("D")
    house.run(0.05)
    assert house.show.bounds(house.now) == []


@pytest.mark.parametrize("into", [0.65, 0.75, 0.85])          # of its 0.8 s sink; then it is gone
def test_her_key_on_one_that_is_all_but_gone_brings_it_straight_up(monkeypatch, into):
    house = House(**SHOW)
    look_in(house, monkeypatch, "cow", "resting")
    house.until(lambda: not house.show.figures, PEEK_SECONDS + 1.0)
    house.run(into)
    house.frame(down=["C"])
    friend = house.engine.friend_up
    tops = [friend.bounds(house.now).top]
    for i in range(12):
        house.frame(up=["C"] if i == 0 else ())
        tops.append(friend.bounds(house.now).top)
    assert tops[1] < tops[0] and tops == sorted(tops, reverse=True)


def test_the_next_friend_straight_after_is_answered_as_by_day(monkeypatch):
    house = House(**SHOW)
    look_in(house, monkeypatch, "cow", "resting")
    house.tap("C")
    for wait in (0.05, SUBJECT_EVERY):                        # too soon, then in good time
        house.run(wait)
        house.tap("D")
        for _ in range(int(DROP_SECONDS / FRAME) + 2):
            assert len(house.engine.subjects()) + len(house.show.bounds(house.now)) <= 2
            house.frame()
    assert [who for who, _ in house.engine.subjects()] == ["duck"]
    assert house.met == ["cow", "duck"]


# ------------------------------------------------------------------ the sounds

def test_calls_are_rare_soft_and_never_in_a_figures_first_second():
    house = House(**SHOW)
    came = watch(house, 600.0)
    calls = [(at, cue) for at, cue in house.cues if cue.kind == "voice"]
    assert 8 <= len(calls) <= 600 / CALL_EVERY + 1
    assert {cue.kind for _, cue in house.cues} == {"voice"}        # the narrator is silent
    for at, cue in calls:
        assert cue.gain == CALL_GAIN == 0.35 and CALL_EVERY == 45.0
        on = max(when for when, name, _ in came if name == cue.name and when <= at)
        assert at - on >= CALL_FROM - 0.06
    assert min(b - a for (a, _), (b, _) in zip(calls, calls[1:])) >= CALL_EVERY - 0.06
    assert {how for at, cue in calls for when, name, how in came
            if name == cue.name and 0 <= at - when < 5} == {"cross", "peek"}


def test_the_calls_can_be_turned_off():
    house = House(attract_calls=False, **SHOW)
    assert len(watch(house, 200.0)) > 10 and house.cues == []


def test_the_wait_between_calls_goes_on_from_one_show_to_the_next():
    house = House(**SHOW)
    house.until(lambda: house.heard(0.0, "voice"), 30.0)
    called = house.now
    for _ in range(12):
        house.tap("LEFTSHIFT")
        house.run(3.0, step=0.05)
    house.until(lambda: len(house.heard(0.0, "voice")) == 2, 60.0)
    assert house.now - called >= CALL_EVERY


@pytest.mark.parametrize("into, hushed", [(0.1, True), (0.7, True), (1.2, False)])
def test_a_key_while_somebody_calls_hushes_the_call_at_once(into, hushed):
    """The calls here last 0.8 s; a call that is over is not hushed."""
    house = House(**SHOW)
    house.until(lambda: house.heard(0.0, "voice"), 30.0)
    house.run(into)
    at = house.now + FRAME
    house.frame(down=["C"])
    kinds = [kind for kind, _ in house.heard(at)]
    assert kinds == ["hush"] * hushed
    house.run(0.3)
    assert [kind for kind, _ in house.heard(at)] == ["hush"] * hushed + ["name"]


# ------------------------------------------------------------------ the lights

def test_the_key_of_whoever_came_last_is_the_shows_key():
    house = House(**SHOW)
    seen = set()
    for _ in range(4000):
        house.frame(0.05)
        figures = house.show.figures
        key = house.engine.show_key
        if figures:
            assert cast.friend_for_key(key) == figures[-1][0]
            seen.add(key)
        else:
            assert key is None
    assert len(seen) > 10
    house.tap("LEFTSHIFT")
    assert house.engine.show_key is None


def test_a_real_board_glows_under_the_show():
    from lilypad.lighting.keymap import KEY_MATRIX
    from lilypad.lighting.mock import MockLightingBackend

    house = House(**SHOW)
    board = MockLightingBackend()
    lights = runtime.build_lighting(board, house.cfg)
    for _ in range(400):
        house.frame()
        lights.follow([], house.engine, house.now)
        lights.tick(house.now)
    row, col = KEY_MATRIX[house.engine.show_key]
    grid = board.last_grid
    assert grid[row][col] != grid[0][-1]
    assert {c for line in grid for c in line} == {grid[row][col], grid[0][-1]}
