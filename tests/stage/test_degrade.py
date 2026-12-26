"""SPEC section 13: every kit degrades alone, logs once, and nothing missing stops the toy."""

import logging
import shutil
import tomllib

import pygame
import pytest

from lilypad.stage import Cue

from .conftest import ASSETS, SMALL, Rig, stage_config

W, H = SMALL
DAY_SKY = ((150, 217, 207), (226, 240, 222))            # #96D9CF to #E2F0DE
BANK = ((58, 121, 96), (33, 84, 76))                    # #3A7960 to #21544C
NIGHT_MULTIPLY = (74, 88, 142)                          # #4A588E
NIGHT_ADD = (5, 6, 13)                                  # 12% of #2B3470


def copy_kits(out, *kits, leave_out=()):
    for kit in kits:
        shutil.copytree(ASSETS / kit, out / kit, ignore=shutil.ignore_patterns(*leave_out))
    return out


@pytest.fixture(scope="module")
def roots(tmp_path_factory):
    def root(name, *kits, **how):
        return copy_kits(tmp_path_factory.mktemp(name), "fonts", *kits, **how)

    some_missing = root("some_missing", "stage", "painted", leave_out=("night.webp",))
    (some_missing / "stage" / "cow" / "blink.webp").unlink()
    shutil.rmtree(some_missing / "stage" / "props")
    return {
        "no_stage": root("no_stage", "painted"),
        "no_page": root("no_page", "stage", "painted", leave_out=("page",)),
        "some_missing": some_missing,
        "bare": root("bare"),
    }


def play(rig):
    """A friend, a peek, a slap and a count, drawn all the way."""
    rig.poke("C")
    cow = rig.engine.subjects()
    assert [name for name, _ in cow] == ["cow"]
    rig.run(3.5, every=lambda: rig.engine.draw(rig.screen))
    rig.tap("C")
    rig.tap(*"DFGHJ", apart=0.005, after=1.0)
    rig.tap("3", after=2.0)
    rig.run(6.0, every=lambda: rig.engine.draw(rig.screen))
    assert [c.n for _, c in rig.cues if c.kind == "count"] == [1, 2, 3]
    return cow[0][1]


def warnings_of(caplog):
    return [r.getMessage() for r in caplog.records
            if r.levelno >= logging.WARNING and r.name.startswith("lilypad")]


@pytest.mark.parametrize("case", ["no_stage", "no_page", "some_missing", "bare"])
def test_it_builds_and_plays_and_says_so_once(audio, roots, case, caplog):
    with caplog.at_level(logging.WARNING):
        rig = Rig(audio, root=roots[case])
        at_build = warnings_of(caplog)
        rect = play(rig)
    assert rect.height >= 0.35 * H and abs(rect.centerx - W / 2) <= 0.08 * W
    assert at_build, "a missing kit was not logged"
    assert len(at_build) == len(set(at_build)), at_build
    assert warnings_of(caplog) == at_build, "logged again while playing"


def test_no_stage_kit_shows_the_painted_frame_scaled_up(audio, roots):
    rig = Rig(audio, root=roots["no_stage"])
    rig.poke("C")
    rect = rig.engine.subjects()[0][1]
    with (ASSETS / "painted" / "manifest.toml").open("rb") as stream:
        frame = tomllib.load(stream)["animals"]["cow"]["frames"]["idle"]
    ink = pygame.image.load(ASSETS / "painted" / frame).get_bounding_rect()
    assert rect.w / rect.h == pytest.approx(ink.w / ink.h, rel=0.04)
    assert rect.h >= 0.45 * H


def bank_colour(rgb):
    return all(min(a, b) - 4 <= v <= max(a, b) + 4 for v, a, b in zip(rgb, *BANK))


def test_no_page_art_draws_its_own_page(audio, roots):
    page = Rig(audio, root=roots["no_page"]).draw()
    for y in (0, H // 4, H // 2):
        expected = [a + (b - a) * y / (H - 1) for a, b in zip(*DAY_SKY)]
        assert page.get_at((8, y))[:3] == pytest.approx(expected, abs=4), f"sky at row {y}"
    for across in (0.25, 0.40, 0.50, 0.60, 0.75):
        x = round(across * W)
        crest = next(y for y in range(H // 2, H) if bank_colour(page.get_at((x, y))[:3]))
        formula = (0.65 + 0.07 * ((x - W / 2) / (W / 2)) ** 2) * H
        assert crest == pytest.approx(formula, abs=2), f"crest at {across} W"


def test_no_night_plate_derives_one_from_the_day(audio, roots):
    moonlit = stage_config(light="moon")
    pages = []
    for root in (roots["some_missing"], ASSETS):
        rig = Rig(audio, root=root, cfg=moonlit)
        rig.step()                                          # as the loop: update, then draw
        pages.append(rig.draw())
    derived, painted = pages
    day = pygame.transform.smoothscale(
        pygame.image.load(ASSETS / "stage" / "page" / "day.webp"), SMALL)
    spots = [(20, 20), (60, 70), (600, 40), (560, 120)]          # sky, well clear of the moon
    for spot in spots:
        expected = [min(255, v * m / 255 + a)
                    for v, m, a in zip(day.get_at(spot)[:3], NIGHT_MULTIPLY, NIGHT_ADD)]
        assert derived.get_at(spot)[:3] == pytest.approx(expected, abs=5), spot
    assert any(derived.get_at(s) != painted.get_at(s) for s in spots), "the painted night is unused"


# ------------------------------------------------------------------- the clips

def narrator_says(audio, name):
    pygame.mixer.stop()
    audio.play_cues([Cue("say", name)], 1.0)
    sound = pygame.mixer.Channel(0).get_sound()
    return None if sound is None else sound.get_raw()


def test_a_missing_clip_is_silence_not_an_error(audio):
    pygame.mixer.stop()
    audio.play_cues([Cue("name", "nobody"), Cue("voice", "nobody"), Cue("count", n=99),
                     Cue("say", "praise/nothing"), Cue("say", "nowhere/nothing")], 1.0)
    assert not pygame.mixer.get_busy()


def test_a_missing_night_line_falls_back_to_night_night(audio):
    night = narrator_says(audio, "night/night")
    assert night is not None, "no narrator on this machine"
    assert narrator_says(audio, "night/nobody") == night
    assert narrator_says(audio, "night/cow") not in (None, night)


def test_an_empty_duckling_picture_does_not_stop_the_count(audio, tmp_path):
    root = copy_kits(tmp_path, "fonts", "stage", "painted")
    name = tomllib.loads((root / "stage" / "manifest.toml").read_text(encoding="utf-8"))["props"]["duckling"]
    pygame.image.save(pygame.Surface((64, 64), pygame.SRCALPHA), str(tmp_path / "empty.png"))
    (tmp_path / "empty.png").replace(root / "stage" / name)      # the loader goes by content
    rig = Rig(audio, root=root)
    rig.tap("3")
    rig.run(1.0, every=lambda: rig.engine.draw(rig.screen))
    assert rig.engine.counting.active
