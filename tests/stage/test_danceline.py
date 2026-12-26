"""The party's dance line: who stands in it and when, the solos, the bow, petals and flowers."""

import functools
import random
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pygame
import pytest

from lilypad.audio.tracks import BeatClock
from lilypad.config import load as load_config
from lilypad.input.mapper import Action
from lilypad.stage import cast, danceline, petals, runtime
from lilypad.stage.party import FIRST_FRIEND, OPENING_BEATS, SWAP_BEATS

FRAME = 1 / 60
SIZE = (640, 360)
EIGHT = "CDEFGHIJ"
NO_STEP = "CDJNPSWX"                 # cow, duck, jellyfish, narwhal, pig, sheep, whale, x-ray fish


@functools.cache
def _built(dancers):
    cfg = load_config(Path("config.toml"))
    return runtime.build_engine(SIZE, replace(cfg, stage=replace(cfg.stage, party_dancers=dancers)),
                                root=Path("src/lilypad/assets"))


class House:
    def __init__(self, engine):
        self.engine, self.now, self.heard = engine, engine._now + 1000.0, []
        self.show, self.line = engine.party_show, engine.party_show.line
        engine.wake(self.now)
        self.run(0.1)

    def run(self, seconds, each=None):
        for _ in range(round(seconds / FRAME)):
            self.now += FRAME
            self.engine.update(FRAME, self.now)
            self.heard += self.engine.drain_cues()
            if each is not None:
                each()

    def press(self, key):
        kind = ("number" if key.isdigit() else "letter" if len(key) == 1
                else {"SPACE": "space", "ENTER": "enter"}.get(key, "other"))
        self.engine.wake(self.now)
        self.engine.spawn(Action(kind, key, letter=key, count=int(key) if key.isdigit() else 0),
                          self.now)

    def party(self, keys=EIGHT):
        for key in keys:
            self.press(key)
            self.run(0.6)
        self.run(9.0)
        self.heard.clear()
        self.engine.start_party(self.now)

    def in_view(self):
        """Dancers that show, by name."""
        return [d.name for d in (*self.line._off, *self.line._line) if self.shown(d)]

    def shown(self, dancer):
        rect, ground = self.line._at(dancer)
        rect.h = min(rect.bottom, ground) - rect.top
        return rect.h > 0 and rect.colliderect((0, 0, *SIZE))

    def picture(self):
        surface = pygame.Surface(SIZE)
        self.engine.draw(surface)
        return pygame.image.tobytes(surface, "RGB")


@pytest.fixture
def house(request):
    engine = _built(getattr(request, "param", 5))
    engine.fall_asleep(engine._now)
    engine.friends_met.clear()
    engine.rng.seed(7)
    yield House(engine)
    if engine.party:
        engine.end_party(engine._now)
    engine.fall_asleep(engine._now)
    engine.drain_cues()


def test_the_friends_she_met_come_in_from_the_left_one_by_one(house):
    house.party()
    counts, first_seen = [], {}

    def look():
        counts.append(len(house.line.names))
        for dancer in house.line._line:
            first_seen.setdefault(dancer.name, dancer.x)

    house.run(7.0, look)
    assert sorted(set(counts)) == [1, 2, 3, 4, 5] and counts == sorted(counts)
    assert house.line.names == ["giraffe", "fox", "elephant", "duck", "cow"]    # first met, furthest
    assert all(x < 0.0 for name, x in first_seen.items() if name not in cast.CUT)
    places = [d.x for d in house.line._line]
    assert places == sorted(places) and house.in_view() == house.line.names
    assert house.engine.subjects() == []


@pytest.mark.parametrize("house, most", [(3, 3), (1, 1), (5, 5)], indirect=["house"])
def test_there_are_never_more_dancers_than_the_setting_says(house, most):
    house.party()
    seen = set()
    house.run(40.0, lambda: seen.add(len(house.line.names)))
    assert max(seen) == most


@pytest.mark.parametrize("house", [0], indirect=True)
def test_with_the_setting_at_nought_there_is_none_of_it(house):
    house.party()
    drew = house.engine.rng.getstate()

    def nothing():
        assert not (house.line.active or house.show.petals.falling or house.engine.dance_pulse)

    house.press("SPACE")
    house.run(1.0, nothing)
    assert house.show.petals.tossed == 0 and house.engine.rng.getstate() != drew       # the daisies
    house.run(20.0, nothing)
    house.engine.end_party(house.now)
    house.run(1.0, nothing)


def test_the_one_in_the_middle_gets_the_solo_and_then_everybody_moves_up(house):
    house.party()
    solos, last, moments = [], None, []

    def look():
        nonlocal last
        if (name := house.engine.friend) != last:
            last = name
            moments.append((house.now, name))
            if name is not None:
                solos.append(name)

    began = house.now
    house.run(10.0, look)
    assert solos == ["elephant"]
    assert moments[0][0] - began == pytest.approx(FIRST_FRIEND + OPENING_BEATS * 0.5, abs=0.05)
    house.run(24.0, look)
    assert solos[:4] == ["elephant", "fox", "giraffe", "horse"]
    gaps = [b - a for (a, _), (b, _) in pairwise(moments)]
    assert gaps == pytest.approx([SWAP_BEATS * 0.5] * len(gaps), abs=0.05)
    assert not [c for c in house.heard if c.kind in ("name", "voice")]           # nobody asked


def test_nobody_is_on_the_page_twice(house):
    """A dancer sinks as its big self comes up, and comes back once that is gone."""
    house.party()
    chance, both = random.Random(3), {}

    def look():
        up = {name for name, _ in house.engine.subjects()}
        for name in cast.FRIENDS:
            shown = house.in_view().count(name)
            assert shown <= 1
            both[name] = both.get(name, 0) + 1 if shown and name in up else 0
            assert both[name] * FRAME <= danceline.DOWN_SECONDS + 2 * FRAME, name

    for _ in range(40):
        house.press(chance.choice("CDEFGHIJAZ"))
        house.run(chance.uniform(0.05, 2.0), look)


def test_a_key_brings_its_friend_at_once_named_and_it_joins_the_line_later(house):
    house.party()
    house.run(7.5)
    house.press("Z")
    assert house.engine.friend == "zebra"
    house.run(0.3)
    assert [c.name for c in house.heard if c.kind == "name"] == ["zebra"]
    joined = set()
    house.run(70.0, lambda: joined.update(house.line.names))
    assert "zebra" in joined


def test_the_line_makes_no_key_wait_and_is_no_subject(house):
    house.party()
    house.run(6.0)
    assert len(house.in_view()) == 5
    assert house.engine.subjects() == [] and house.engine.may_replace(house.now)


def test_the_line_goes_down_while_she_counts_and_comes_back(house):
    house.party()
    house.run(6.0)
    house.press("3")
    house.run(0.5)
    assert house.engine.counting.active and house.in_view() == []
    while house.engine.counting.active:
        house.run(FRAME)
    house.run(1.5)
    assert house.in_view()


@pytest.mark.parametrize("keys", ["", "C", "CD", "CDE", "CDEF", NO_STEP])
def test_any_company_can_have_a_party(house, keys):
    house.party(keys)
    names = {cast.friend_for_key(key) for key in keys}
    surface, seen = pygame.Surface(SIZE), set()

    def look():
        assert len(house.line.names) == len(set(house.line.names)) <= min(5, len(names))
        seen.update(house.line.names)

    for _ in range(60):
        house.run(1.0, look)
        house.engine.draw(surface)
    assert seen == names
    house.engine.end_party(house.now)
    house.run(4.0)
    assert not house.line.active


@pytest.mark.parametrize("keys", [EIGHT, NO_STEP])
def test_nothing_jerks_even_when_the_track_brings_another_beat(house, keys):
    house.party(keys)
    before = {}

    def look():
        now = {id(d): (d.x, d.lift) for d in house.line._line}
        for who, (x, lift) in now.items():
            if who in before:
                assert abs(x - before[who][0]) <= danceline.FASTEST_X * FRAME + 1e-9
                assert abs(lift - before[who][1]) <= danceline.FASTEST_Y * FRAME + 1e-9
        before.clear()
        before.update(now)

    house.run(5.3, look)
    house.engine.set_party_clock(BeatClock(None, 230.0))
    house.run(20.0, look)


def test_a_picture_that_ends_in_a_cut_never_leaves_the_bank(house):
    house.party("CPDEFGHI")
    lay, way = house.engine.layout, house.engine.idle_show.way

    def look():
        for dancer in (*house.line._off, *house.line._line):
            if dancer.name in cast.CUT:
                assert danceline.CUT_KEEPS <= dancer.x <= 1 - danceline.CUT_KEEPS
                rect, ground = house.line._at(dancer)
                assert rect.bottom >= ground
                assert lay.crest(dancer.x * lay.w) <= way[round(dancer.x * lay.w)]

    house.run(40.0, look)
    house.engine.end_party(house.now)
    house.run(4.0, look)


# ------------------------------------------------------------------ the end


def test_at_the_end_they_jump_together_and_go_without_a_word_more(house):
    house.party()
    house.run(23.0)
    house.engine.end_party(house.now)
    lifts, asked = [], []

    def look():
        lifts.append({round(d.lift, 6) for d in house.line._line})
        asked.append(house.engine.companions.lily_asked[0])

    house.run(danceline.FINALE_SECONDS - 0.1, look)
    after = lifts[round(danceline.JUMP_AFTER / FRAME) + 2:]
    assert all(len(together) == 1 for together in after)
    assert max(max(t) for t in after) == pytest.approx(danceline.JUMP, abs=0.003)
    assert set(asked) == {"wave"} and house.in_view()
    house.run(0.6)
    assert not house.line.active and house.engine.party_show.line.bounds(house.now) == []
    assert [c.name for c in house.heard if c.kind == "say"] == ["praise/party_start", "praise/party_end"]


def test_a_key_during_the_bow_is_answered_and_the_line_goes(house):
    house.party()
    house.run(23.0)
    house.engine.end_party(house.now)
    house.run(1.0)
    house.press("Z")
    assert house.engine.friend == "zebra"
    house.run(danceline.DOWN_SECONDS + 3 * FRAME)
    assert not house.line.active


@pytest.mark.parametrize("why", ["cut short", "goodnight"])
def test_a_party_called_off_has_no_bow(house, why, monkeypatch):
    house.party()
    house.run(3.0)
    if why == "cut short":
        monkeypatch.setattr(house.engine, "party_cut_short", lambda: True)
    else:
        monkeypatch.setattr(house.engine.night, "_asked", True)
    house.engine.end_party(house.now)
    assert not house.line.finale
    monkeypatch.undo()
    house.run(danceline.DOWN_SECONDS + 3 * FRAME)
    assert not house.line.active


def test_a_black_screen_clears_it_all(house):
    house.party()
    house.run(6.0)
    house.press("SPACE")
    house.engine.fall_asleep(house.now)
    assert not house.line.active and house.line.names == []
    assert house.show.petals.falling == house.show.petals.tossed == 0


def test_the_page_is_as_it_was_once_the_last_petal_is_down(house):
    house.run(9.0)
    house.engine.companions._blink_at = float("inf")
    before = house.picture()
    house.party()
    house.run(12.0)
    house.engine.end_party(house.now)
    house.run(petals.PETAL_SECONDS[1] + danceline.FINALE_SECONDS)
    house.engine.companions._blink_at = float("inf")
    assert house.picture() == before


# ------------------------------------------------------------------ petals and flowers


def test_petals_fall_through_the_party_and_only_so_many(house):
    house.party()
    most = []
    house.run(30.0, lambda: most.append(house.show.petals.falling))
    assert 6 <= max(most) <= petals.MOST_PETALS
    house.engine.end_party(house.now)
    house.run(petals.PETAL_SECONDS[1] + 0.1)
    assert house.show.petals.falling == 0


@pytest.mark.parametrize("key", ["SPACE", "ENTER", "F1", "TAB"])
def test_a_key_that_brings_nobody_tosses_flowers(house, key):
    house.party()
    house.run(6.0)
    house.press(key)
    assert house.show.petals.tossed == petals.TOSS
    house.run(petals.TOSS_SECONDS[1] + 0.1)
    assert house.show.petals.tossed == 0


def test_a_letter_and_a_number_toss_none_and_nothing_does_outside_a_party(house):
    house.press("SPACE")
    assert house.show.petals.tossed == 0
    house.party()
    house.run(6.0)
    house.press("Z")
    house.run(1.0)
    house.press("2")
    assert house.show.petals.tossed == 0


def test_a_palm_slap_is_one_thud_and_one_handful(house):
    """Its first key acts like any key; the rest of the hand adds only the thud."""
    house.party()
    house.run(6.0)
    house.heard.clear()
    for key in ("SPACE", "ENTER", "F1", "TAB"):
        house.press(key)
        house.run(0.02)
    house.run(0.5)
    assert [c.kind for c in house.heard].count("thud") == 1
    assert house.show.petals.tossed == petals.TOSS


def test_the_idle_show_never_joins_the_dance(house):
    """A party can outlast ``attract_minutes`` with nobody at the keys."""
    house.party()
    house.engine.last_action_time = house.now - 3600.0
    house.run(5.0)
    assert house.line.names and not house.engine.idle_show.bounds(house.now)


def test_hammering_a_key_fills_the_air_only_so_far(house):
    house.party()
    for _ in range(40):
        house.press("SPACE")
        house.run(0.3)
        assert house.show.petals.tossed <= petals.MOST_TOSSED


def test_the_lights_swell_with_the_beat_and_rest_after_the_party(house):
    house.party()
    seen = []
    house.run(10.0, lambda: seen.append(house.engine.dance_pulse))
    assert min(seen) < 0.01 and max(seen) > 0.99
    assert max(abs(b - a) for a, b in pairwise(seen)) < 0.06
    house.engine.end_party(house.now)
    assert house.engine.dance_pulse == 0.0


def test_the_same_seed_dances_the_same_dance():
    def dance():
        cfg = load_config(Path("config.toml"))
        engine = runtime.build_engine(SIZE, cfg, root=Path("src/lilypad/assets"))
        own = House(engine)
        own.party("CDEF")
        out = []
        for _ in range(12):
            own.run(1.0)
            own.press("SPACE")
            out.append(own.picture())
        return out

    assert dance() == dance()
