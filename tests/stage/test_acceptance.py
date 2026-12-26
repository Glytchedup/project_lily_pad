"""SPEC section 12, A to I, against the stage's public surface and the pixels it draws."""

import pygame
import pytest

from lilypad.effects import typeface
from lilypad.stage import cast, runtime
from lilypad.stage.sound import StageAudio

from .conftest import (ASSETS, DT, FRAME_SLACK, FULL, KEYS, Rig, bbox, changed, companion_zones,
                       make_audio, raw, stage_config, without_companions)

W, H = FULL
ALLIGATOR_FIRST, ALLIGATOR_REST = 0.43, 0.50
AS_ROUNDED = 0.01                        # the spec gives the two to two places
MIN_TALL = 0.45
CREAM = (255, 241, 214)


@pytest.fixture(scope="module")
def room(audio):
    """One full-size stage shared by the tests that look at pixels. Each starts it clear."""
    return Rig(audio, FULL, name_seconds=0.6, voice_seconds=1.0)


@pytest.fixture()
def stage(room):
    room.clear_page()
    return room


def figure(frame, rest):
    """The rectangle of the friend as seen: what differs from the empty page above the word."""
    above_word = pygame.Rect(0, 0, W, round(0.70 * H))
    return bbox(changed(without_companions(frame), without_companions(rest), above_word))


def friend_rect(rig):
    subjects = rig.engine.subjects()
    assert len(subjects) == 1, subjects
    return subjects[0][1]


# ---------------------------------------------------------------- A: one press

def test_every_friend_has_a_key():
    assert set(KEYS) == set(cast.FRIENDS) and len(cast.FRIENDS) == 30


@pytest.mark.parametrize("name", cast.FRIENDS)
def test_a_one_press_brings_one_large_centred_friend(stage, name):
    rest = stage.draw()
    stage.poke(KEYS[name])
    first, first_rect = stage.draw(), friend_rect(stage)
    assert stage.engine.friend == name
    stage.run(1.0)
    settled, rect = stage.draw(), friend_rect(stage)

    for r in (first_rect, rect):
        assert abs(r.centerx - W / 2) <= 0.05 * W, f"centre {r.centerx}"
        assert r.top >= 0.02 * H, f"top {r.top / H:.3f} H"
        assert r.width <= 0.55 * W, f"width {r.width / W:.3f} W"
    seen_first, seen = figure(first, rest), figure(settled, rest)
    low_first, low_rest = ((ALLIGATOR_FIRST - AS_ROUNDED, ALLIGATOR_REST - AS_ROUNDED)
                           if name == "alligator" else (MIN_TALL, MIN_TALL))
    assert seen_first.h >= low_first * H, f"first frame {seen_first.h / H:.3f} H"
    assert seen.h >= low_rest * H, f"at rest {seen.h / H:.3f} H"
    assert seen.top >= 0.02 * H


# ---------------------------------------------- B: held, then the page settles

@pytest.mark.parametrize("name", ["cow", "giraffe", "brachiosaurus", "owl"])
def test_b_one_press_then_nothing_is_the_empty_page_again_and_no_cuts(stage, name):
    rest = raw(without_companions(stage.draw()))
    at = stage.poke(KEYS[name])
    tops, last_frame = [], None
    while stage.engine.subjects():
        assert stage.now - at < 8.0, "still on the page after 8 s"
        tops.append(friend_rect(stage).top)
        last_frame = stage.draw()
        stage.step()
    steps = [abs(b - a) for a, b in zip(tops, tops[1:])]
    # The longest move is the 0.8 s sink, of less than the page: 0.04 H a frame covers it.
    assert max(steps) <= 0.04 * H, f"jumped {max(steps)} px in a frame"
    above_word = pygame.Rect(0, 0, W, round(0.70 * H))
    left = changed(without_companions(last_frame), without_companions(stage.screen), above_word)
    stage.run(at + 8.0 - stage.now)
    assert raw(without_companions(stage.draw())) == rest
    final = changed(without_companions(last_frame), without_companions(stage.screen), above_word)
    assert final.count() <= 0.01 * W * H, f"vanished while still showing {final.count()} px ({left.count()})"


def test_b_the_friend_stays_for_its_hold_before_it_leaves(stage):
    at = stage.poke("C")
    stage.run(at + 6.4 - stage.now)
    assert stage.engine.friend == "cow"
    stage.run(at + 6.6 + FRAME_SLACK - stage.now)
    assert stage.engine.friend is None


# ------------------------------------------------- C: the same key is a peek

@pytest.mark.parametrize("again_after", [3.3, 5.0])
def test_c_the_same_key_again_is_a_peek(stage, again_after):
    at = stage.poke("C")
    stage.run(at + 2.0 - stage.now)
    open_frame, home = stage.draw(), friend_rect(stage)
    stage.run(at + 3.07 - stage.now)                       # the one blink, about 3 s in
    eyes = bbox(changed(stage.draw(), open_frame, home))
    assert eyes is not None, "no blink about 3 s after arrival"
    assert at + again_after > stage.now
    stage.run(at + again_after - stage.now)
    met = len(stage.met)

    pressed = stage.poke("C")
    stage.run(0.4)                                         # down (0.2 s), and waiting
    down_frame, down = stage.draw(), friend_rect(stage)
    assert stage.engine.friend == "cow" and len(stage.met) == met

    # Eye line 0.045 H above the lip: from the painted canvas (the cow's own fit: its height,
    # and its feet at the manifest anchor that far below the crest) the slide is this far.
    row, fit = _manifest()["animals"]["cow"], cast.fit_for("cow")
    canvas = fit.height * H
    eye_at_rest = (0.65 + fit.sink) * H - row["anchor"][1] * canvas + row["eye_at"][1] * canvas
    slide = (0.65 - 0.045) * H - eye_at_rest
    assert down.top - home.top == pytest.approx(slide, abs=0.02 * H)

    patch = down_frame.subsurface(eyes.move(0, down.top - home.top)).copy()
    stage.run(2.0)                                         # up again, and heard out
    up = friend_rect(stage)
    assert abs(up.top - home.top) <= 2, "did not come back"
    back = stage.draw()
    open_eyes = changed(patch, open_frame.subsurface(eyes).copy()).count()
    assert open_eyes > 0.1 * eyes.w * eyes.h * 0.2, "eyes did not shut while down"
    assert changed(back, open_frame, eyes).count() < open_eyes / 2, "eyes not open after the peek"

    said = [c.kind for t, c in stage.heard(pressed) if c.kind != "tap"]
    assert said == (["voice"] if again_after < 4.0 else ["name", "voice"])


def _manifest():
    import tomllib
    with (ASSETS / "stage" / "manifest.toml").open("rb") as stream:
        return tomllib.load(stream)


def test_c_while_its_name_is_being_said_the_same_key_only_nods(stage):
    at = stage.poke("C")
    stage.run(0.4)
    home = friend_rect(stage).top
    pressed = stage.poke("C")
    lowest = []
    stage.run(0.3, every=lambda: lowest.append(friend_rect(stage).top))
    assert 0.01 * H <= max(lowest) - home <= 0.025 * H
    assert abs(lowest[-1] - home) <= 2
    assert stage.kinds(pressed)[:1] == ["tap"] and "name" not in stage.kinds(pressed)
    assert at < pressed


# ----------------------------------------------------------- D: a palm slap

#: Spread along the keyboard, so that no two daisies share a place.
PALM = ("S", "F", "H", "K", "SEMICOLON", "RIGHTBRACE")     # every other keyboard column
#: Led by a key that brings nobody, so no word reaches down among the daisies.
TEN = ("GRAVE",) + PALM + ("DELETE", "PAGEDOWN", "KP8")


def daisy_places(stage, keys):
    """Where each key's daisy opens: press it alone and look along the foot of the page."""
    foot = pygame.Rect(round(0.19 * W), round(0.90 * H), round(0.62 * W), H - round(0.90 * H))
    places = {}
    for key in keys:
        stage.clear_page()
        rest = stage.draw()
        stage.poke(key)
        stage.run(0.12)                                    # open, and no word yet (0.15 s)
        places[key] = bbox(changed(stage.draw(), rest, foot))
        assert places[key] is not None, f"no daisy for {key}"
    return places


def open_daisies(stage, rest, places):
    frame = stage.draw()
    return [key for key, place in places.items() if changed(frame, rest, place).count() > 0.1 * place.w * place.h]


def test_d_a_palm_slap_is_one_soft_answer(stage):
    places = daisy_places(stage, PALM)
    stage.clear_page()
    rest, start, met = stage.draw(), stage.now, len(stage.met)
    stage.tap(*PALM, apart=0.006, held=0.3)
    most, friends = [], set()

    def watch():
        most.append(len(stage.engine.subjects()))
        friends.add(stage.engine.friend)

    stage.run(0.2, every=watch)
    assert sorted(open_daisies(stage, rest, places)) == sorted(PALM)
    stage.run(1.5, every=watch)
    assert max(most) <= 1 and len(friends - {None}) <= 1 and len(stage.met) - met <= 1
    kinds = stage.kinds(start)
    assert kinds.count("thud") == 1 and kinds.count("name") <= 1 and kinds.count("tap") <= 1


def test_d_no_more_than_eight_daisies_and_the_oldest_fold(stage):
    places = daisy_places(stage, TEN)
    stage.clear_page()
    rest = stage.draw()
    for key in TEN:
        stage.poke(key)
        stage.run(0.03)
    stage.run(0.3)
    assert sorted(open_daisies(stage, rest, places)) == sorted(TEN[2:])


def test_d_a_daisy_stays_open_while_the_key_is_held_and_folds_after(stage):
    places = daisy_places(stage, ["Q"])
    stage.clear_page()
    rest = stage.draw()
    stage.tap("Q", held=3.0)
    stage.run(2.5)
    assert open_daisies(stage, rest, places) == ["Q"]
    stage.run(1.2)
    assert open_daisies(stage, rest, places) == []


@pytest.mark.parametrize("there_first", [True, False])
def test_d_three_slaps_a_second_apart_leave_the_friend_who_was_there(audio, there_first):
    # The first key of a slap acts at once when the page is calm (section 4), so a friend who
    # was already there is only promised to stay when that first key brings nobody.
    rig = Rig(audio)
    lead = "D"
    if there_first:
        rig.poke("C")
        rig.run(1.0)
        lead = "LEFTCTRL"
    slaps = ((lead, "F", "G", "H", "J"), ("K", "L", "M", "N", "B"), ("Q", "W", "E", "R", "T"))
    start = rig.now
    for i, keys in enumerate(slaps):
        rig.tap(*keys, apart=0.005, after=float(i))
    seen = []
    rig.run(3.2, every=lambda: seen.append(rig.engine.friend))
    assert set(seen) == {"cow" if there_first else cast.friend_for_key("D")}
    assert rig.kinds(start).count("thud") == 3 and rig.kinds(start).count("name") <= 1


def test_d_c_then_d_most_of_a_second_later_changes_the_friend(audio):
    rig = Rig(audio)
    rig.poke("C")
    rig.run(0.7 - DT)
    rig.poke("D")
    assert rig.engine.friend == cast.friend_for_key("D") == "duck"
    assert [name for name, _ in rig.met] == ["cow", "duck"]


def test_d_a_key_under_half_a_second_later_is_only_acknowledged(audio):
    rig = Rig(audio)
    rig.poke("C")
    rig.run(0.3)
    at = rig.poke("D")
    rig.run(1.0)
    assert rig.engine.friend == "cow"
    assert [c.name for _, c in rig.heard(at) if c.kind == "name"] in ([], ["cow"])


# -------------------------------------------------------------- E: readable

def luminance(colour):
    def linear(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(v) for v in colour[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_e_the_rest_page_is_light_but_not_glaring(stage):
    r, g, b = pygame.transform.average_color(stage.draw())[:3]
    brightness = 0.299 * r + 0.587 * g + 0.114 * b
    assert 140 <= brightness <= 200, brightness


@pytest.mark.parametrize("name", ["cow", "xrayfish", "velociraptor"])
def test_e_the_cream_word_stands_out_from_the_bank(stage, name):
    rest = stage.draw()
    stage.poke(KEYS[name])
    stage.run(2.0)
    frame = stage.draw()
    band = pygame.Rect(round(0.20 * W), round(0.70 * H), round(0.60 * W), round(0.20 * H))
    word = changed(frame, rest, band, threshold=40)
    place = bbox(word)
    assert place is not None, "no word on the bank"
    assert place.w <= 0.50 * W + 2 and abs(place.centerx - W / 2) <= 0.02 * W
    near_cream = pygame.mask.from_threshold(frame, CREAM, (6, 6, 6, 255)).overlap_area(word, (0, 0))
    assert near_cream > 0.3 * word.count(), "the word is not cream"
    behind = pygame.transform.average_color(rest.subsurface(place))
    ratio = (luminance(CREAM) + 0.05) / (luminance(behind) + 0.05)
    assert ratio >= 4.5, f"{ratio:.2f} against {behind}"


# ------------------------------------------------------ F: no HUD, one word

def test_f_over_a_minute_of_rest_only_lily_and_pip_blink(stage):
    first = stage.draw()
    zones = companion_zones(FULL)
    stray, blinks = [], 0

    def look():
        nonlocal blinks
        if stage.frame % 6:
            return
        stage.engine.draw(stage.screen)
        for rect in changed(stage.screen, first, threshold=1).get_bounding_rects():
            blinks += 1
            if not any(zone.contains(rect) for zone in zones) or rect.w * rect.h > 0.04 * W * H:
                stray.append(rect)

    start = stage.now
    stage.run(60.0, every=look)
    assert not stray, stray[:5]
    assert blinks, "nobody blinked in a minute"
    assert stage.heard(start) == []


def test_f_at_most_one_word_is_on_the_page(stage):
    band = pygame.Rect(round(0.20 * W), round(0.70 * H), round(0.60 * W), round(0.20 * H))
    rest = stage.draw()
    words = {}
    for key in ("C", "E"):                                 # cow, elephant
        stage.clear_page()
        stage.poke(key)
        stage.run(1.0)
        words[key] = changed(stage.draw(), rest, band, threshold=40)
    only = {}
    for key, other in (("C", "E"), ("E", "C")):
        only[key] = words[key].copy()
        only[key].erase(words[other], (0, 0))
    stage.clear_page()
    both = []

    def look():
        if stage.frame % 2:
            return
        now = changed(stage.draw(), rest, band, threshold=40)
        shown = [key for key in only if now.overlap_area(only[key], (0, 0)) > 0.5 * only[key].count()]
        if len(shown) > 1:
            both.append(stage.now)

    stage.poke("C")
    stage.run(0.7, every=look)
    stage.poke("E")
    stage.run(1.0, every=look)
    assert not both, both


def test_f_the_scene_has_none_of_the_classic_furniture(audio):
    rig = Rig(audio)
    engine = rig.engine
    assert engine.praise is None and engine.album is None and engine.attract is None
    assert engine.storybook is None and engine.show is None and engine.parade is None
    assert list(engine.blooms) == [] and list(engine.tracked()) == []
    assert engine.lighting_frame() is None and engine.consume_celebration() is False
    for key in "CDEFG":
        rig.poke(key)
        rig.run(0.8)
    own = make_audio()                                     # not closed: that would stop the mixer
    for name in ("cow", "duck", "elephant"):
        own.note_animal(name, rig.now)
    assert own.reward_progress == 0.0                      # the loop draws a meter from this


# ----------------------------------------------- G: name, own sound, silence

def test_g_tap_name_own_sound_then_silence(audio):
    rig = Rig(audio, name_seconds=0.8, voice_seconds=1.0)
    at = rig.poke("C")
    rig.run(20.0)
    heard = rig.heard()
    assert [c.kind for _, c in heard] == ["tap", "name", "voice"]
    (tap, _), (name, said), (voice, call) = heard
    assert tap == at and said.name == call.name == "cow"
    assert name - at == pytest.approx(0.10, abs=FRAME_SLACK)
    assert voice - name == pytest.approx(0.8 + 0.30, abs=FRAME_SLACK)
    assert [name for name, _ in rig.met] == ["cow"]


def test_g_the_voice_waits_for_the_length_of_the_real_clip(audio):
    assert isinstance(audio, StageAudio)
    rig = Rig(audio)                                       # timed by runtime.connect
    rig.poke("E")
    rig.run(8.0)
    times = {c.kind: t for t, c in rig.heard()}
    length = audio.name_seconds("elephant")
    assert times["voice"] - times["name"] == pytest.approx(length + 0.30, abs=FRAME_SLACK)


def test_g_a_new_friend_hushes_the_old_one_first(audio):
    rig = Rig(audio, name_seconds=0.8, voice_seconds=1.0)
    rig.poke("C")
    rig.run(0.7)
    at = rig.poke("D")
    rig.run(5.0)
    spoken = [(c.kind, c.name) for _, c in rig.heard(at) if c.kind != "tap"]
    assert spoken == [("hush", ""), ("name", "duck"), ("voice", "duck")]


def test_g_taps_are_no_closer_than_the_limit(audio):
    rig = Rig(audio)
    rig.tap(*"QWERTYUIOP", apart=0.05)
    rig.run(1.0)
    taps = [t for t, c in rig.heard() if c.kind == "tap"]
    assert min(b - a for a, b in zip(taps, taps[1:])) >= 0.12 - 1e-6


@pytest.mark.parametrize("key", ["SPACE", "ENTER", "LEFT", "UP", "ESC", "BACKSPACE", "F1", "TAB"])
def test_g_other_keys_bring_nobody_and_say_nothing(audio, key):
    rig = Rig(audio)
    rig.poke(key)
    rig.run(3.0)
    assert rig.engine.subjects() == [] and rig.met == []
    assert rig.kinds() == (["tap", "boing"] if key == "SPACE" else ["tap"])


# ------------------------------------------- H: nothing performs, and an end

def test_h_at_rest_nothing_is_said_and_with_nobody_there_the_sun_sets(audio):
    rig = Rig(audio, cfg=stage_config(attract_minutes=0.0, night_minutes=0.5))
    rig.run(30.0)
    assert rig.engine.phase == "day" and rig.cues == [] and rig.engine.subjects() == []
    rig.run_until(lambda: rig.engine.asleep, 85.0)
    assert [(cue.kind, cue.name) for _, cue in rig.heard()] == [
        ("lullaby", ""), ("say", "night/sheep"), ("lullaby", "stop"), ("hush", "")]
    assert rig.engine.subjects() == []
    assert pygame.mask.from_threshold(rig.draw(), (0, 0, 0), (1, 1, 1, 255)).count() == 640 * 360
    rig.poke("LEFTSHIFT")
    assert not rig.engine.asleep and rig.engine.phase == "day"


def test_h_with_both_idle_times_off_the_page_stays_lit(audio):
    """``display.sleep_timeout`` is the pond's: a night is the stage's only darkness."""
    rig = Rig(audio, cfg=stage_config(attract_minutes=0.0, night_minutes=0.0, sleep_timeout=1.0))
    rig.run(20.0)
    assert not rig.engine.asleep and rig.engine.phase == "day" and rig.cues == []
    assert not rig.engine.idle_show.active


def evening(rig):
    """Parent's combo to a black screen; returns when dusk began."""
    at = rig.now
    rig.combo()
    assert rig.engine.phase == "dusk"
    took = rig.run_until(lambda: rig.engine.phase == "goodnight", 65.0)
    assert 55.0 <= took <= 61.0
    rig.run_until(lambda: rig.engine.asleep, 20.0)
    assert rig.engine.phase == "night"
    return at


@pytest.mark.parametrize("met, sleeper", [("C", "cow"), (None, "sheep")])
def test_h_a_whole_evening_ends_asleep_and_a_key_wakes_the_night_page(audio, met, sleeper):
    rig = Rig(audio, name_seconds=0.8, voice_seconds=1.0)
    day = rig.draw()
    if met:
        rig.poke(met)
        rig.clear_page()
    at = evening(rig)
    said = [c.name for _, c in rig.heard(at) if c.kind == "say"]
    assert said == [f"night/{sleeper}"]
    assert not {c.kind for _, c in rig.heard(at)} & {"name", "voice", "count"}

    rig.run(5.0)
    woke = rig.poke("G")
    assert not rig.engine.asleep and rig.engine.phase == "night"
    assert rig.engine.friend == sleeper
    rig.run(3.0)
    night = rig.draw()
    assert rig.engine.friend == sleeper
    assert set(rig.kinds(woke)) <= {"tap", "hush"}
    assert sum(pygame.transform.average_color(night)[:3]) < 0.75 * sum(pygame.transform.average_color(day)[:3])
    assert rig.audio.party_blocked
    took = rig.run_until(lambda: rig.engine.asleep, 25.0)
    assert took == pytest.approx(20.0 - 3.0, abs=1.0)


def test_h_goodnight_keys_only_acknowledge(audio):
    rig = Rig(audio)
    rig.combo()
    rig.run_until(lambda: rig.engine.phase == "goodnight", 65.0)
    rig.run(3.0)
    at = rig.now
    rig.tap("K", "3", "SPACE", apart=0.7)
    rig.run(2.5)
    assert set(rig.kinds(at)) <= {"tap", "say"} and rig.engine.friend == "sheep"
    assert all(c.gain < 1.0 for _, c in rig.heard(at) if c.kind == "tap")


def test_h_in_dusk_a_friend_comes_sleepy_and_soft(audio):
    rig = Rig(audio, name_seconds=0.8, voice_seconds=1.0)
    rig.combo()
    at = rig.poke("C")
    rig.run(1.0)
    again = rig.poke("C")
    rig.run(3.0)
    names = [c for _, c in rig.heard(at) if c.kind == "name"]
    assert [c.name for c in names] == ["cow"] and names[0].gain < 0.6
    assert "voice" not in rig.kinds(at) and rig.engine.friend == "cow"
    rig.run(again + 5.0 + FRAME_SLACK - rig.now)
    assert rig.engine.friend is None, "a sleepy friend holds 5 s"


def test_h_enough_play_brings_the_sun_down_by_itself(audio):
    rig = Rig(audio, cfg=stage_config(wind_down_minutes=0.5))
    start = rig.now
    for i in range(8):
        rig.tap("C", after=9.0 * i)
    took = rig.run_until(lambda: rig.engine.phase == "dusk", 70.0)
    assert took >= 30.0, f"dusk after {took:.1f} s of a 30 s limit"
    assert rig.now - start == took


def test_h_a_long_sleep_starts_a_new_day(audio):
    rig = Rig(audio, cfg=stage_config(rest_minutes=1.0))
    evening(rig)
    rig.run(61.0)
    rig.poke("LEFTSHIFT")
    assert rig.engine.phase == "day" and not rig.engine.asleep and rig.engine.friend is None
    rig.run(1.0)
    at = rig.poke("C")
    rig.run(3.0)
    assert rig.engine.friend == "cow" and "voice" in rig.kinds(at)


def test_h_the_parent_combo_starts_a_new_day_from_the_night(audio):
    rig = Rig(audio)
    evening(rig)
    rig.run(3.0)
    rig.combo()
    assert rig.engine.phase == "day" and not rig.engine.asleep


# ----------------------------------------- I: nothing is built while playing

class Built(BaseException):
    """Not an ``Exception``: nothing in the app may swallow it."""


def forbid_building(monkeypatch):
    def trap(what):
        def raiser(*args, **kwargs):
            raise Built(what)
        return raiser

    for name in dir(pygame.transform):
        if not name.startswith("_") and callable(getattr(pygame.transform, name)):
            monkeypatch.setattr(pygame.transform, name, trap(f"transform.{name}"))
    for module, name in ((pygame.image, "load"), (pygame.font, "Font"), (pygame.font, "SysFont"),
                         (typeface, "render"), (typeface, "fit")):
        monkeypatch.setattr(module, name, trap(name))


def test_i_the_traps_do_catch_a_build(audio, monkeypatch):
    forbid_building(monkeypatch)
    with pytest.raises(Built):
        runtime.build_engine((320, 180), stage_config(), root=ASSETS)


def test_i_a_busy_session_builds_no_picture_after_startup(audio, monkeypatch):
    rig = Rig(audio, FULL)
    most = 0

    def look():
        nonlocal most
        if rig.frame % 6 == 0:
            rig.engine.draw(rig.screen)
            most = max(most, sum(rig.engine.art.held().values()))

    forbid_building(monkeypatch)
    for i, name in enumerate(cast.FRIENDS):                # everybody
        rig.tap(KEYS[name], after=0.8 * i)
    rig.run(0.8 * len(cast.FRIENDS) + 1.0, every=look)
    assert {name for name, _ in rig.met} == set(cast.FRIENDS)
    for after in (0.0, 0.1, 3.5, 8.0):                     # peeks and a nod
        rig.tap("C", after=after)
    rig.run(10.0, every=look)
    rig.tap(*"DFGHJ", apart=0.005)
    rig.tap("0", after=1.0)                                # ten ducklings
    rig.tap("0", after=10.0)
    rig.tap("SPACE", "ENTER", "LEFT", "DOWN", after=11.0, apart=0.6)
    rig.run(20.0, every=look)
    rig.engine.start_party(rig.now, None)
    rig.tap("M", after=6.0)
    rig.run(20.0, every=look)
    assert rig.engine.party
    rig.engine.end_party(rig.now)
    rig.run(2.0, every=look)
    rig.combo()
    for i, name in enumerate(cast.FRIENDS[:12]):           # dimmed, sleepy friends
        rig.tap(KEYS[name], after=1.0 * i)
    rig.run(75.0, every=look)
    rig.run_until(lambda: rig.engine.asleep, 20.0)
    rig.poke("A")
    rig.run(2.0, every=look)
    assert rig.engine.phase == "night"
    assert any(c.kind == "count" and c.n == 10 for _, c in rig.cues), "ten were not counted"
    assert most < 150e6, f"{most / 1e6:.0f} MB held"


# --------------------------------------------------------------- determinism

def session(audio):
    rig = Rig(audio, seed=7)
    pictures = []

    def look():
        if rig.frame % 30 == 0:
            pictures.append((rig.frame, hash(raw(rig.draw()))))

    rig.tap("C")
    rig.tap("C", after=3.0)
    rig.tap(*"DFGHJ", apart=0.005, after=6.0)
    rig.tap("5", after=8.0)
    rig.tap("SPACE", after=9.0)
    rig.run(20.0, every=look)
    rig.engine.start_party(rig.now, None)
    rig.run(14.0, every=look)
    rig.engine.end_party(rig.now)
    rig.run(3.0, every=look)
    rig.combo()
    rig.run(85.0, every=look)
    return rig.cues, pictures


def test_the_same_script_twice_is_the_same_session(audio):
    first, second = session(audio), session(audio)
    assert first[0] == second[0]
    assert [p for p in first[1] if p not in second[1]] == []
    assert len(first[0]) > 20 and len(set(h for _, h in first[1])) > 20
