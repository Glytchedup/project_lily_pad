"""Pins for what moves and what shows over time, with the spec's values written here as literals.

Each test drives the real ``StageEngine`` on a clock of its own and looks at where figures stand
and which pictures are drawn. Sizes are pixels at 1920x1080, so that a fraction of the screen is
several pixels and can be told from its neighbour.
"""

import dataclasses
import random

import pygame
import pytest

from lilypad.input.mapper import classify
from lilypad.stage import engine as engine_module
from lilypad.stage import runtime
from lilypad.stage.art import PageGrade

from .conftest import ASSETS, FULL, SMALL, Rig, stage_config

W, H = FULL


@pytest.fixture(scope="module")
def pictures():
    """One set of pictures for the whole module: building them takes far longer than a test."""
    built = {}
    real = engine_module.StageArt

    def build(layout, **kwargs):
        if layout.size not in built:
            built[layout.size] = real(layout, **kwargs)
        # The builder measures the painted lip into the layout it is given: later ones need it too.
        layout.__dict__.update(built[layout.size].layout.__dict__)
        built[layout.size].compose(PageGrade())          # as new: the last test may have dimmed it
        return built[layout.size]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(engine_module, "StageArt", build)
        yield


class Shown:
    """Stands where the screen does and keeps what is drawn on it, and where."""

    def __init__(self):
        self.blits = []

    def blit(self, image, dest, area=None, *args, **kwargs):
        at = dest.topleft if isinstance(dest, pygame.Rect) else dest
        self.blits.append((image, image.get_rect(topleft=(round(at[0]), round(at[1])))))

    def fill(self, *args, **kwargs):
        pass

    def of(self, images):
        """The rectangles at which any of ``images`` was drawn, with the picture."""
        return [(image, rect) for image, rect in self.blits if any(image is i for i in images)]


class Page:
    def __init__(self, **stage):
        cfg = stage_config(**stage)
        self.engine = runtime.build_engine(FULL, cfg, root=ASSETS, rng=random.Random(5))
        self.engine.name_seconds = lambda name: 0.7
        self.engine.voice_seconds = lambda name: 0.0
        self.art = self.engine.art
        self.now = 100.0
        self.cues = []
        self.met = []
        self.engine.on_animal = lambda name, now: self.met.append(name)
        self.to(self.now)

    def to(self, when, step=0.004):
        """Run up to the time ``when``, ending exactly on it."""
        while self.now < when - 1e-9:
            after = min(when, self.now + step)
            dt, self.now = after - self.now, after
            self.engine.update(dt, after)
            self.cues += self.engine.drain_cues()
        self.engine.update(0.0, self.now)
        self.cues += self.engine.drain_cues()

    def run(self, seconds, step=1 / 60):
        self.to(self.now + seconds, step)

    def press(self, key):
        self.engine.spawn(classify(key), self.now)
        self.cues += self.engine.drain_cues()
        return self.now

    def settled(self, key="S"):
        """Bring a friend up and wait until it has said everything."""
        self.press(key)
        self.run(2.0)
        return self.engine.friend_up

    def top(self):
        return self.engine.friend_up.bounds(self.now).y

    def shown(self):
        shown = Shown()
        self.engine.draw(shown)
        return shown

    def companions(self):
        """``(pip's pose, his rectangle, lily's pose)`` as drawn now."""
        shown = Shown()
        self.engine.companions.draw(shown, self.now, lambda image: image)
        (pip, rect), = shown.of([s.image for s in self.art.pip.values()])
        (lily, _), = shown.of([s.image for s in self.art.lily.values()])

        def pose(of, image):
            return next(name for name, sprite in of.items() if sprite.image is image)

        return pose(self.art.pip, pip), rect, pose(self.art.lily, lily)

    def eyes_shut(self):
        """The friend that is up is drawn with its shut-eye patches."""
        hero = self.art.heroes[self.engine.friend_up.name]
        assert hero.shut
        return bool(self.shown().of([patch for _, patch in hero.shut]))

    def goodnight_combo(self):
        held = frozenset(("LEFTSHIFT", "RIGHTSHIFT", "ENTER"))
        for _ in range(132):                                   # 2.2 s of holding
            self.engine.parent_keys(held, self.now)
            self.run(1 / 60)
        self.engine.parent_keys(frozenset(), self.now)

    def until(self, phase, limit=90.0):
        end = self.now + limit
        while self.engine.phase != phase:
            assert self.now < end, f"never reached {phase}"
            self.run(0.1, step=0.1)


# ------------------------------------------------------------------ a palm slap

def test_a_palm_slap_bobs_the_friend_and_brings_nobody_new(pictures):
    page = Page()
    page.settled("S")
    rest = page.top()
    for key in ("COMMA", "D", "F"):           # a hand coming down: D and F would be friends
        slapped = page.press(key)
        page.to(page.now + 0.03)
    assert page.engine.friend == "sheep" and page.met == ["sheep"]
    lowest = []
    for i in range(1, 100):
        page.to(slapped + i * 0.004)
        lowest.append(page.top())
    assert max(lowest) - rest == pytest.approx(0.02 * H, abs=1)
    assert lowest[-1] == rest
    page.run(2.0)
    assert page.engine.friend == "sheep" and page.met == ["sheep"]
    assert [c.name for c in page.cues if c.kind in ("name", "voice")] == ["sheep", "sheep"]


def test_a_palm_slap_shows_pips_happy_face_for_a_second(pictures):
    page = Page()
    assert page.companions()[0] == "idle"
    for key in ("COMMA", "DOT", "SLASH"):     # keys that do nothing else to Pip
        slapped = page.press(key)
        page.to(page.now + 0.03)
    for after, face in ((0.05, "blink"), (0.5, "blink"), (0.95, "blink"), (1.05, "idle")):
        page.to(slapped + after)
        assert page.companions()[0] == face, after


# ------------------------------------------------------------------ arrows and peekaboo

@pytest.mark.parametrize("key, side", [("LEFT", -1), ("RIGHT", 1)])
def test_left_and_right_lean_pip_by_2_percent_of_the_width_and_back(pictures, key, side):
    page = Page()
    friend = page.settled()
    stood, pip = friend.bounds(page.now), page.companions()[1]
    pressed = page.press(key)
    page.to(pressed + 0.2)
    leaning = page.companions()[1]
    assert leaning.x - pip.x == pytest.approx(side * 0.02 * W, abs=1)
    assert leaning.y == pip.y
    assert friend.bounds(page.now) == stood
    page.to(pressed + 0.45)
    assert page.companions()[1].x == pip.x


def test_up_makes_pip_hop_a_little_and_down_makes_him_duck(pictures):
    page = Page()
    friend = page.settled()
    stood = friend.bounds(page.now)
    for key, way, most in (("UP", -1, 0.075 * H), ("DOWN", 1, 0.04 * H)):
        pip = page.companions()[1]
        pressed = page.press(key)
        moved = []
        for i in range(1, 126):
            page.to(pressed + i * 0.004)
            moved.append((page.companions()[1].y - pip.y) * way)
        assert min(moved) >= 0, key
        assert 0.01 * H <= max(moved) <= most, key
        assert moved[-1] == 0, key
        assert friend.bounds(page.now) == stood
        page.run(0.5)


def test_the_friends_own_key_pops_it_back_up_at_once_while_it_is_down(pictures):
    page = Page()
    page.settled()
    rest = page.top()
    ducked = page.press("S")
    page.to(ducked + 0.3)                     # down behind the bank, waiting
    down = page.top()
    assert down - rest > 0.1 * H and page.eyes_shut()
    page.press("S")
    page.to(page.now + 0.03)
    assert page.top() < down - 0.02 * H and not page.eyes_shut()


# ------------------------------------------------------------------ how long it takes

def test_a_friend_rises_from_0_05_h_low_in_0_2_s_easing_out(pictures):
    page = Page()
    came = page.press("S")
    first = page.engine.friend_up.bounds(came)
    page.to(came + 0.1)
    halfway = page.engine.friend_up.bounds(page.now)
    page.to(came + 0.2)
    there = page.engine.friend_up.bounds(page.now)
    page.to(came + 1.0)
    rest = page.engine.friend_up.bounds(page.now)
    assert first.y - rest.y == pytest.approx(0.05 * H, abs=1)
    # A cubic ease-out has an eighth of the way left at half the time.
    assert halfway.y - rest.y == pytest.approx(0.05 * H / 8, abs=2)
    assert there.y == rest.y
    assert (first.x, first.size) == (rest.x, rest.size)


def test_a_friend_blinks_for_0_15_s_three_seconds_after_it_came(pictures):
    page = Page()
    came = page.press("S")
    for after, shut in ((1.0, False), (2.98, False), (3.02, True), (3.13, True), (3.17, False)):
        page.to(came + after)
        assert page.eyes_shut() is shut, after


def test_a_friend_pops_up_in_0_18_s_and_overshoots_by_0_012_h(pictures):
    page = Page()
    page.settled()
    rest = page.top()
    ducked = page.press("S")
    page.to(ducked + 0.3)
    popped = page.press("S")
    path = {}
    for ms in range(2, 241, 2):
        page.to(popped + ms / 1000)
        path[ms] = page.top() - rest
    assert min(path.values()) == pytest.approx(-0.012 * H, abs=1)
    assert path[170] < 0                                  # still coming down from the overshoot
    assert [path[ms] for ms in range(182, 241, 2)] == [0] * 30


# ------------------------------------------------------------------ goodnight

def test_by_day_lily_rests_on_her_tummy_and_at_goodnight_both_shut_their_eyes(pictures):
    page = Page()
    assert page.art.lily
    for _ in range(3):
        assert page.companions()[2] == "tummy"
        page.run(1.0)
    page.goodnight_combo()
    page.until("goodnight")
    for _ in range(10):
        pip, _, lily = page.companions()
        assert (pip, lily) == ("blink", "sit_blink")
        page.run(1.0)


# ------------------------------------------------------------------ the moon

@pytest.mark.parametrize("light, disc", [("moon", (0xF4, 0xF1, 0xDC)), ("day", (0xFF, 0xF0, 0xC4))])
def test_the_disc_of_the_rendered_page(pictures, light, disc):
    page = Page(light=light)
    screen = pygame.Surface(FULL).convert()
    page.engine.draw(screen)
    centre = (W // 2, round(0.36 * H))
    for dx, dy in ((0, 0), (0, -150), (-150, 0), (150, -100)):
        # Within one level: a channel below 255 renders one above the spec's value.
        seen = tuple(screen.get_at((centre[0] + dx, centre[1] + dy)))[:3]
        assert seen == pytest.approx(disc, abs=1)


# ------------------------------------------------------------------ daisies

def _daisy(page):
    """``(colour, rectangle)`` of the one daisy drawn now."""
    of = [bloom.image for steps in page.art.daisies for bloom in steps]
    (image, rect), = page.shown().of(of)
    colour = next(i for i, steps in enumerate(page.art.daisies)
                  if any(bloom.image is image for bloom in steps))
    return colour, rect


def test_a_daisy_opens_in_steps_of_35_70_and_100_percent(pictures):
    page = Page()
    pressed = page.press("Q")
    tall = []
    for after in (0.0, 0.05, 0.09, 0.5):
        page.to(pressed + after)
        tall.append(_daisy(page)[1].height)
    assert 0.07 * H <= tall[-1] <= 0.086 * H
    assert tall[0] / tall[-1] == pytest.approx(0.35, abs=0.03)
    assert tall[1] / tall[-1] == pytest.approx(0.70, abs=0.03)
    assert tall[2] == tall[3]


def test_a_daisys_colour_follows_its_keys_column(pictures):
    colours = {}
    # Columns of the keyboard matrix: Q and A 2, W and S 3, E and D 4, R 5.
    for key in ("Q", "A", "W", "S", "E", "D", "R"):
        page = Page()
        page.press(key)
        page.run(0.2)
        colours[key] = _daisy(page)[0]
    assert colours["Q"] == colours["A"] == colours["R"]
    assert colours["W"] == colours["S"]
    assert colours["E"] == colours["D"]
    assert len({colours["Q"], colours["W"], colours["E"]}) == 3


# ------------------------------------------------------------------ the page's light

def test_the_page_is_repainted_at_most_every_half_second_during_dusk(pictures, monkeypatch):
    page = Page()
    page.goodnight_combo()
    page.until("dusk", 2.0)
    # The shipped light steps once a second, which would hide the limit: ask for a new one
    # every frame.
    monkeypatch.setattr(page.engine.night, "grade",
                        lambda now: PageGrade(sink=(now % 100.0) / 100.0))
    painted, compose = [], page.art.compose

    def painting(grade):
        painted.append(page.now)
        compose(grade)

    monkeypatch.setattr(page.art, "compose", painting)
    page.run(6.0)
    assert page.engine.phase == "dusk"
    gaps = [b - a for a, b in zip(painted, painted[1:])]
    assert len(gaps) >= 9
    assert min(gaps) >= 0.5 - 1e-6


# ------------------------------------------------------------------ ducklings

@pytest.mark.parametrize("key, count, apart", [
    ("2", 2, 0.085 * W), ("5", 5, 0.085 * W), ("7", 7, 0.50 * W / 6), ("0", 10, 0.50 * W / 9)])
def test_ducklings_stand_min_of_0_085_w_and_half_the_width_shared_out_apart(pictures, key, count,
                                                                            apart):
    page = Page()
    page.press(key)
    page.run(0.8 * (count - 1) + 0.6)
    ducks = page.shown().of([sprite.image for sprite in page.art.ducklings])
    centres = sorted(rect.centerx for _, rect in ducks)
    assert len(centres) == count
    assert [b - a for a, b in zip(centres, centres[1:])] == pytest.approx([apart] * (count - 1),
                                                                          abs=2)
    assert (centres[0] + centres[-1]) / 2 == pytest.approx(W / 2, abs=20)


def _words_drawn(word):
    """Every word printed while three ducklings are counted and then a cow comes."""
    page = Page(word=word)
    texts = ("one", "two", "three", "cow")
    images = {text: page.art.word(text).image for text in texts}
    seen = set()
    for key, seconds in (("3", 2.4), ("C", 1.5)):
        page.press(key)
        for _ in range(round(seconds / 0.1)):
            page.run(0.1)
            drawn = page.shown().of(list(images.values()))
            seen |= {text for text in texts if any(image is images[text] for image, _ in drawn)}
    assert page.engine.friend == "cow"
    return seen


@pytest.mark.parametrize("word, printed", [(True, {"one", "two", "three", "cow"}), (False, set())])
def test_the_word_setting_covers_the_number_words_as_well_as_the_names(pictures, word, printed):
    assert _words_drawn(word) == printed


# ------------------------------------------------------------------ softer at dusk

class _Speaker:
    """Stands where the narrator's two channels do and keeps what it was asked to play."""

    def __init__(self):
        self.said = []

    def play(self, sound, volume):
        self.said.append((sound, volume))

    def hush(self):
        pass


def test_a_name_at_dusk_reaches_the_mixer_at_half_the_days_volume(audio, pictures, monkeypatch):
    speaker = _Speaker()
    monkeypatch.setattr(audio, "volume", 0.6)          # nowhere near the ceiling of 1.0
    monkeypatch.setattr(audio, "_speech", speaker)
    rig = Rig(audio, SMALL)
    clip = audio._clip("animals", "sheep")
    assert clip is not None

    def heard():
        speaker.said.clear()
        rig.poke("S")
        rig.run(0.3)
        (volume,) = [v for sound, v in speaker.said if sound is clip]
        return volume

    day = heard()
    assert 0.0 < day < 1.0
    rig.clear_page()
    rig.combo()
    rig.run_until(lambda: rig.engine.phase == "dusk", 5.0)
    assert heard() == pytest.approx(0.5 * day, rel=0.01)
