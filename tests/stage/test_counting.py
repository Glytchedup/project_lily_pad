"""A digit brings that many ducklings up, one at a time, each counted as it appears."""

import os
import random
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from lilypad.config import load as load_config
from lilypad.input.mapper import classify
from lilypad.stage import cast, runtime

FRAME = 1 / 60
START = 10.0
SIZES = [(1920, 1080), (800, 480)]


@lru_cache(maxsize=None)
def _built(size):
    pygame.init()
    pygame.display.set_mode(size)
    cfg = load_config(Path("config.toml"))
    cfg = replace(cfg, stage=replace(cfg.stage, wind_down_minutes=0.0))     # never dusk here
    return runtime.build_engine(size, cfg, root=Path("src/lilypad/assets"), rng=random.Random(7))


class Stage:
    """The real engine, stepped by hand. Cues are kept with the time they came out."""

    def __init__(self, size=(800, 480)):
        pygame.display.set_mode(size)
        self.engine = _built(size)
        engine = self.engine
        engine.fall_asleep(0.0)
        engine.asleep = False
        engine.last_action_time = None
        engine.drain_cues()
        self.now = START
        self.cues = []
        self.step(0)

    def _collect(self):
        self.cues += [(self.now, cue) for cue in self.engine.drain_cues()]

    def press(self, key):
        self.engine.spawn(classify(key), self.now)
        self._collect()

    def step(self, seconds):
        for _ in range(round(seconds / FRAME)):
            self.now += FRAME
            self.engine.update(FRAME, self.now)
            self._collect()
        self.engine.update(0.0, self.now)
        self._collect()

    def counts(self, since=0.0):
        return [(round(at - START, 2), cue.n, cue.name) for at, cue in self.cues
                if cue.kind == "count" and at >= since]

    def said(self, since=0.0):
        return [(n, name) for _, n, name in self.counts(since)]

    @property
    def counting(self):
        return self.engine.counting

    def ducklings(self):
        return dict(self.engine.subjects()).get("ducklings")

    def word(self):
        word = self.counting.word(self.now)
        if word is None:
            return None
        sprite, alpha = word
        text = next(t for t in cast.NUMBER_WORDS if self.engine.art.word(t) is sprite)
        return text, round(alpha, 2)

    def rects(self):
        return self.counting._rows[-1].rects(self.now)


@pytest.fixture
def stage():
    return Stage()


# ------------------------------------------------------------------ the count

def test_each_duckling_is_counted_as_it_appears_and_the_last_gets_the_ending(stage):
    stage.press("3")
    stage.step(3.0)
    assert [(n, name) for _, n, name in stage.counts()] == [(1, ""), (2, ""), (3, "final")]
    times = [at for at, _, _ in stage.counts()]
    assert times == pytest.approx([0.0, 0.8, 1.6], abs=2 * FRAME)


def test_one_duckling_is_only_the_ending(stage):
    stage.press("1")
    stage.step(1.0)
    assert stage.said() == [(1, "final")]


def test_the_zero_key_counts_ten(stage):
    stage.press("0")
    stage.step(8.0)
    assert stage.said() == [(n, "") for n in range(1, 10)] + [(10, "final")]
    assert len(stage.rects()) == 10


def test_the_count_takes_the_stage_from_a_friend(stage):
    stage.press("C")
    stage.step(1.0)
    stage.press("2")
    stage.step(0.3)
    assert stage.engine.friend is None
    assert "hush" in [cue.kind for _, cue in stage.cues]
    assert [name for name, _ in stage.engine.subjects()] == ["ducklings"]


def test_a_digit_right_after_a_friend_arrives_only_gets_the_acknowledgement(stage):
    stage.press("C")
    stage.step(0.3)
    stage.press("2")
    stage.step(1.0)
    assert stage.counts() == [] and stage.engine.friend == "cow"


def test_that_rule_holds_while_earlier_ducklings_are_still_dropping(stage):
    stage.press("3")
    stage.step(2.0)
    stage.press("C")
    stage.step(0.1)
    assert stage.counting.active                         # the three are on their way down
    # Asked directly: a key this close to "C" never gets past the slap rule.
    assert not stage.counting.press(2, "2", stage.now)
    stage.step(1.0)
    assert stage.engine.friend == "cow" and not stage.counting.active


def test_the_word_is_the_number_being_spoken_and_fades_in(stage):
    stage.press("3")
    stage.step(0.1)
    assert stage.word() is None
    stage.step(0.2)
    text, alpha = stage.word()
    assert text == "one" and 0.3 < alpha < 0.7
    stage.step(0.2)
    assert stage.word() == ("one", 1.0)
    stage.step(0.5)
    assert stage.word() == ("two", 1.0)
    stage.step(0.8)
    assert stage.word() == ("three", 1.0)


def test_they_stay_four_seconds_after_the_last_and_then_drop(stage):
    stage.press("3")
    stage.step(1.6 + 3.9)
    at_rest = stage.ducklings()
    stage.step(0.5)
    assert stage.ducklings().top > at_rest.top and stage.word()[1] < 1.0
    stage.step(0.5)
    assert not stage.counting.active and stage.ducklings() is None and stage.word() is None
    assert len(stage.counts()) == 3


def test_any_press_keeps_them_another_two_and_a_half_seconds(stage):
    stage.press("1")
    stage.step(3.5)
    stage.press("SPACE")
    stage.step(2.4)
    assert stage.word() == ("one", 1.0)
    stage.step(1.0)
    assert not stage.counting.active


def test_at_dusk_they_are_counted_softly(stage, monkeypatch):
    monkeypatch.setattr(type(stage.engine.night), "sleepy", property(lambda self: True))
    stage.press("2")
    stage.step(1.0)
    assert [cue.gain for _, cue in stage.cues if cue.kind == "count"] == [0.5, 0.5]


# ------------------------------------------------------------- the same digit

def test_the_same_digit_hops_them_and_says_the_ending_again(stage):
    stage.press("3")
    stage.step(3.0)
    rest = stage.ducklings()
    stage.press("3")
    stage.step(0.17)
    assert stage.ducklings().top == pytest.approx(rest.top - 0.03 * 480, abs=2)
    assert stage.ducklings().h == rest.h                 # all of them together
    assert stage.said(since=START + 2.9) == [(3, "final")]
    stage.step(0.4)
    assert stage.ducklings() == rest


def test_the_ending_is_not_said_over_a_number_still_being_spoken(stage):
    stage.press("2")
    stage.step(1.0)                                      # "two!" began 0.2 s ago
    stage.press("2")
    stage.step(0.1)
    assert stage.said() == [(1, ""), (2, "final")]
    stage.step(0.7)                                      # 1.0 s since it began
    stage.press("2")
    stage.step(0.1)
    assert stage.said()[2:] == [(2, "final")]


def test_the_same_digit_mid_count_says_nothing_extra(stage):
    stage.press("4")
    stage.step(0.2)
    stage.press("4")
    stage.step(3.0)
    assert stage.said() == [(1, ""), (2, ""), (3, ""), (4, "final")]


def test_the_same_digit_restarts_the_four_seconds(stage):
    stage.press("1")
    stage.step(3.0)
    stage.press("1")
    stage.step(3.8)
    assert stage.word() == ("one", 1.0)


# ------------------------------------------------------------ a different one

def test_a_different_digit_within_half_a_second_is_ignored(stage):
    stage.press("3")
    stage.step(0.4)
    stage.press("5")
    stage.step(4.0)
    assert stage.said() == [(1, ""), (2, ""), (3, "final")]


def test_a_different_digit_after_that_starts_afresh(stage):
    stage.press("3")
    stage.step(1.0)
    stage.press("2")
    stage.step(FRAME)
    assert len(stage.counting._rows) == 2                # the old row is still dropping
    stage.step(2.0)
    assert stage.said() == [(1, ""), (2, ""), (1, ""), (2, "final")]
    assert len(stage.counting._rows) == 1 and len(stage.rects()) == 2


# ------------------------------------------------------- leaving, slaps, sleep

def test_a_friend_sends_them_away_and_nothing_more_is_counted(stage):
    stage.press("5")
    stage.step(0.9)
    stage.press("C")
    stage.step(0.2)
    assert not stage.counting.active
    stage.step(5.0)
    assert stage.said() == [(1, ""), (2, "")]


def test_leaving_drops_behind_the_bank_over_the_seconds_given(stage):
    stage.press("2")
    stage.step(2.0)
    rest = stage.ducklings()
    stage.counting.leave(stage.now, 1.0)
    stage.step(0.5)
    assert stage.ducklings().top > rest.top
    stage.counting.keep(stage.now)
    stage.counting.dip(stage.now)
    stage.step(0.6)
    assert not stage.counting.active


def test_a_palm_slap_bobs_them_once(stage):
    stage.press("2")
    stage.step(2.0)
    rest = stage.ducklings()
    for key in ("TAB", "CAPSLOCK", "ESC"):               # none of these brings anybody
        stage.press(key)
    stage.step(0.125)
    assert stage.ducklings().top == pytest.approx(rest.top + 0.02 * 480, abs=2)
    stage.step(0.3)
    assert stage.ducklings() == rest and stage.engine.friend is None


def test_sleep_takes_them_off_at_once(stage):
    stage.press("4")
    stage.step(1.0)
    stage.engine.fall_asleep(stage.now)
    assert not stage.counting.active and stage.counting.bounds(stage.now) is None


# -------------------------------------------------------------------- the row

def test_a_duckling_pops_up_from_behind_the_lip_and_overshoots_a_little(stage):
    stage.press("1")
    stage.step(0)
    first = stage.rects()[0]
    stage.step(0.125)
    high = stage.rects()[0]
    stage.step(0.2)
    rest = stage.rects()[0]
    assert high.top < rest.top < first.top and rest.top - high.top <= 0.012 * 480 + 1
    assert high.x == first.x == rest.x


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("key", ["1", "5", "7", "0"])
def test_every_ducklings_head_is_over_the_lip_on_its_first_frame(size, key):
    stage = Stage(size)
    empty, frame = pygame.Surface(size), pygame.Surface(size)
    stage.engine.draw(empty)
    stage.press(key)
    stage.step(0)
    stage.engine.daisies.clear()
    stage.engine.draw(frame)
    head = stage.rects()[0]
    head.h = int(stage.engine.layout.crest(head.centerx)) - head.top
    same = pygame.mask.from_threshold(frame.subsurface(head), (0, 0, 0), (10, 10, 10, 255),
                                      empty.subsurface(head))
    assert head.w * head.h - same.count() > 0.2 * head.w * head.h
    for n in range(1, (int(key) or 10) + 1):
        while len(stage.rects()) < n:
            stage.now += FRAME
            stage.engine.update(FRAME, stage.now)
        rect = stage.rects()[-1]
        assert stage.engine.layout.crest(rect.centerx) - rect.top >= 0.30 * rect.h


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("key", ["1", "5", "6", "9", "0"])
def test_the_row_is_centred_stands_on_the_lip_and_is_clear_of_lily_and_pip(size, key):
    stage = Stage(size)
    engine, (w, h) = stage.engine, size
    stage.press(key)
    stage.step((int(key) or 10) * 0.8 + 1.0)             # all up, none leaving
    rects = stage.rects()
    row = stage.ducklings()
    assert abs(row.centerx - w / 2) <= 2
    assert row.left >= 0 and row.right <= w
    height = (0.17 if len(rects) <= 5 else 0.14 if len(rects) <= 8 else 0.115) * h
    lay = engine.layout
    for rect in rects:
        assert rect.h == pytest.approx(height, abs=2)
        hidden = rect.bottom - lay.crest(rect.centerx)
        # A little below, and lower only by as far as the lip falls away under a foot.
        image = stage.counting._rows[-1].sprite.image
        feet = image.subsurface((0, image.get_height() * 9 // 10, image.get_width(),
                                 image.get_height() // 10)).get_bounding_rect(min_alpha=128)
        under = max(lay.crest(rect.x + x) for x in range(feet.left, feet.right))
        fall = min(max(0.0, under - lay.crest(rect.centerx)), 0.02 * h)
        assert 0 < hidden <= 0.03 * h + fall + 1
    art = engine.art
    companions = [art.lily[p].rect_at(*lay.lily_at) for p in art.lily]
    companions += [art.pip[p].rect_at(*lay.pip_at) for p in ("idle", "blink")]
    assert not [(a, b) for a in rects for b in companions if a.colliderect(b)]


def _showing_through_the_bank(stage, rest):
    """Pixels inside a duckling's box, where the bank is solid, that are not as on the empty
    page. (The lip is ragged, so a foot seen between two blades of grass is as it should be.)"""
    size, art = stage.engine.size, stage.engine.art
    frame = pygame.Surface(size)
    stage.engine.daisies.clear()
    stage.engine.draw(frame)
    out, looked = [], 0
    for rect in stage.rects():
        inside = rect.clip((0, art.bank_top, size[0], size[1] - art.bank_top))
        for x in range(inside.left, inside.right, 2):
            for y in range(inside.top, inside.bottom, 2):
                if art.bank.get_at((x, y - art.bank_top)).a < 250:     # scaled art is 253, not 255
                    continue
                looked += 1
                a, b = rest.get_at((x, y)), frame.get_at((x, y))
                if max(abs(a[i] - b[i]) for i in range(3)) > 4:
                    out.append((x, y))
    assert looked                                        # something really is behind the bank
    return out


@pytest.mark.parametrize("size", SIZES)
def test_a_duckling_never_shows_through_the_solid_bank(size, monkeypatch):
    stage = Stage(size)
    monkeypatch.setattr(stage.engine, "show_word", False)
    rest = pygame.Surface(size)
    stage.engine.draw(rest)
    stage.press("0")
    stage.step(0)
    assert not _showing_through_the_bank(stage, rest)       # the first one, only its head out
    stage.step(7.2 + 0.03)
    assert not _showing_through_the_bank(stage, rest)       # the tenth on its way up
    stage.step(4.0 + 0.4)
    assert stage.counting.active
    assert not _showing_through_the_bank(stage, rest)       # all ten on their way down


# -------------------------------------------------------------------- a stall

@pytest.mark.parametrize("stall", [3.0, 12.0])
def test_after_a_stall_the_overdue_ducklings_still_come_one_at_a_time(stage, stall):
    stage.press("4")
    stage.step(0.2)
    stage.now += stall                                   # one very late frame
    stage.engine.update(stall, stage.now)
    stage._collect()
    stage.step(3.0)
    assert stage.said() == [(1, ""), (2, ""), (3, ""), (4, "final")]
    times = [at for at, _, _ in stage.counts()][1:]
    assert [b - a for a, b in zip(times, times[1:])] == pytest.approx([0.8, 0.8], abs=2 * FRAME)
    stage.step(times[-1] + START + 3.9 - stage.now)      # still four seconds after the last
    assert stage.word() == ("four", 1.0)
    stage.step(1.0)
    assert not stage.counting.active


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("key,height", [("5", 0.17), ("6", 0.14), ("8", 0.14), ("9", 0.115),
                                        ("0", 0.115)])
def test_a_long_row_uses_a_smaller_duckling_and_keeps_to_the_mound(size, key, height):
    stage = Stage(size)
    w, h = size
    stage.press(key)
    stage.step((int(key) or 10) * 0.8 + 1.0)
    rects = stage.rects()
    assert [rect.h for rect in rects] == pytest.approx([height * h] * len(rects), abs=2)
    assert rects[-1].centerx - rects[0].centerx <= 0.50 * w + 2


def _feet_showing(stage, rect):
    """How much of a resting duckling's feet the bank leaves in view, 0 to 1."""
    art, image = stage.engine.art, stage.counting._rows[-1].sprite.image
    w, h = image.get_size()
    feet = [(x, y) for x in range(w) for y in range(int(h * 0.9), h) if image.get_at((x, y)).a > 128]
    hidden = sum(art.bank.get_at((rect.x + x, rect.y + y - art.bank_top)).a / 255
                 for x, y in feet if rect.y + y >= art.bank_top)
    return 1.0 - hidden / len(feet)


@pytest.mark.parametrize("size", [*SIZES, (1280, 720)])
@pytest.mark.parametrize("key", ["5", "7", "9", "0"])
def test_the_lip_hides_every_ducklings_feet_where_the_mound_falls_away_too(size, key):
    stage = Stage(size)
    stage.press(key)
    stage.step((int(key) or 10) * 0.8 + 1.0)
    assert max(_feet_showing(stage, rect) for rect in stage.rects()) < 0.2
