"""The keyboard under the stage: cream at rest, coral where she pressed, dark at goodnight."""

import random
from itertools import pairwise
from pathlib import Path

import pytest

from lilypad.config import load
from lilypad.input.mapper import Action
from lilypad.lighting.keymap import COLS, KEY_MATRIX, ROWS
from lilypad.lighting.mock import MockLightingBackend
from lilypad.lighting.stage import CREAM, StageLighting
from lilypad.stage import runtime

FPS = 30
STEP = 4                # "a few levels" between two frames sent
PRESSED = (184, 106, 86)             # the calmed coral of the spec


class Stage:
    """What ``follow`` reads of the engine."""

    def __init__(self):
        self.friend_key, self.show_key, self.phase, self.asleep = None, None, "day", False


class Board:
    """The lights run as the loop runs them, one frame at a time."""

    def __init__(self, engine=None):
        self.engine = engine or Stage()
        self.backend = MockLightingBackend()
        self.lights = StageLighting(self.backend, fps=FPS)
        self.now, self.frames = 10.0, []
        self.run(0.1)

    def run(self, seconds):
        for _ in range(max(1, round(seconds * FPS))):
            self.now += 1 / FPS + 1e-6
            self.lights.follow([], self.engine, self.now)
            sent = self.backend.frames_applied
            self.lights.tick(self.now)
            if self.backend.frames_applied > sent:
                self.frames.append(self.backend.last_grid)
        return self

    def press(self, key):
        self.lights.key_pressed(key, self.now)
        return self.run(1 / FPS)

    def key(self, name, grid=None):
        row, col = KEY_MATRIX[name]
        return (grid or self.backend.last_grid)[row][col]


def light(colour):
    return 0.2126 * colour[0] + 0.7152 * colour[1] + 0.0722 * colour[2]


def colours(grid):
    return {colour for row in grid for colour in row}


def biggest_change(before, after):
    return max(abs(a - b) for r in range(ROWS) for c in range(COLS)
               for a, b in zip(before[r][c], after[r][c]))


def assert_gentle(frames, pressed=()):
    """No key moves more than a few levels, except upward where and when it was pressed."""
    cells = {KEY_MATRIX[key] for key in pressed}
    for before, after in pairwise(frames):
        for r in range(ROWS):
            for c in range(COLS):
                for a, b in zip(before[r][c], after[r][c]):
                    assert abs(b - a) <= STEP or ((r, c) in cells and b > a), (r, c, a, b)


def test_at_rest_every_key_is_cream_and_stays_so():
    board = Board().run(20)
    assert all(colours(frame) == {CREAM} for frame in board.frames)


def test_a_press_is_coral_on_the_next_frame_and_gone_after_the_fade():
    board = Board().press("C")
    pressed = board.key("C")
    assert all(abs(a - b) <= 5 for a, b in zip(pressed, PRESSED))
    assert colours(board.backend.last_grid) == {CREAM, pressed}      # one key, no ripple
    board.run(0.6)
    assert light(CREAM) < light(board.key("C")) < light(pressed)
    board.run(0.7)
    assert board.key("C") == CREAM
    assert_gentle(board.frames, pressed=["C"])


def test_the_friends_key_stays_warm_until_the_friend_leaves():
    board = Board()
    board.engine.friend_key = "C"
    board.press("C")
    fresh = board.key("C")
    board.run(5)
    warm = board.key("C")
    assert light(CREAM) + 20 < light(warm) < light(fresh) - 10
    assert colours(board.backend.last_grid) == {CREAM, warm}
    board.engine.friend_key = None
    board.run(1.5)
    assert board.key("C") == CREAM
    assert_gentle(board.frames, pressed=["C"])


def test_the_key_of_a_friend_in_the_idle_show_glows_softly_and_alone():
    board = Board()
    rest = board.key("C")
    board.engine.show_key = "C"
    board.run(2.0)
    soft = board.key("C")
    assert light(rest) < light(soft) and colours(board.backend.last_grid) == {rest, soft}
    board.engine.show_key = "D"
    board.run(2.0)
    assert board.key("C") == rest and board.key("D") == soft
    board.engine.show_key, board.engine.friend_key = None, "D"     # the key is pressed: she is met
    board.run(2.0)
    assert light(board.key("D")) > light(soft)
    assert 0.4 < (light(soft) - light(rest)) / (light(board.key("D")) - light(rest)) < 0.8
    board.engine.show_key, board.engine.friend_key = "D", None
    board.run(2.0)
    assert board.key("D") == soft
    board.engine.show_key = None
    board.run(2.0)
    assert colours(board.backend.last_grid) == {rest}
    assert_gentle(board.frames)


def test_a_friend_no_press_asked_for_comes_and_goes_gently():
    board = Board()
    for key in ("C", "D", None):
        board.engine.friend_key = key
        board.run(1.5)
    assert light(board.key("D", board.frames[-45])) > light(CREAM) + 20
    assert_gentle(board.frames)


def test_dusk_moves_the_rest_to_a_dim_amber_over_a_minute():
    board = Board()
    board.engine.phase = "dusk"
    board.run(30)
    halfway = board.key("A")
    board.run(31)
    amber = board.key("A")
    assert light(amber) < light(halfway) < light(CREAM)
    assert amber[0] > amber[1] > amber[2]
    assert light(halfway) == pytest.approx((light(CREAM) + light(amber)) / 2, abs=2)
    board.run(30)
    assert colours(board.backend.last_grid) == {amber}
    board.engine.phase = "night"
    board.run(5)
    assert colours(board.backend.last_grid) == {amber}
    assert_gentle(board.frames)


@pytest.mark.parametrize("phase", ["dusk", "night"])
def test_a_press_after_the_day_glows_at_half(phase):
    day = Board().press("C")
    full = light(day.key("C")) - light(day.key("A"))
    board = Board()
    board.engine.phase = phase
    board.run(1)
    board.press("C")
    glow = light(board.key("C")) - light(board.key("A"))
    assert glow == pytest.approx(full / 2, abs=3)


def test_a_glow_does_not_jump_when_dusk_falls_on_it():
    board = Board().press("C")
    board.engine.phase = "dusk"
    board.run(0.5)
    assert_gentle(board.frames, pressed=["C"])


@pytest.mark.parametrize("into_dusk", [0.1, 3, 30, 61])
def test_pressing_the_friends_own_key_at_dusk_lifts_it(into_dusk):
    board = Board()
    board.engine.friend_key = "C"
    board.run(2)
    board.engine.phase = "dusk"
    board.run(into_dusk)
    before = board.key("C")
    board.press("C")
    after = board.key("C")
    assert all(b >= a for a, b in zip(before, after))
    assert light(after) > light(before) + 10
    assert light(after) < light(PRESSED) + 5
    board.run(2)
    assert_gentle(board.frames, pressed=["C"])


def test_goodnight_fades_everything_off_over_eighteen_seconds():
    board = Board()
    board.engine.phase = "dusk"
    board.run(61)
    board.engine.phase, board.engine.friend_key = "goodnight", "S"
    board.run(9)
    assert 0 < light(board.key("A")) < light(board.key("S"))
    board.run(8)
    assert any(board.key("A"))
    board.run(1.5)
    assert colours(board.backend.last_grid) == {(0, 0, 0)}
    assert_gentle(board.frames)


def test_a_key_still_glows_on_the_night_page_and_the_friend_shows():
    board = Board()
    board.engine.phase, board.engine.friend_key = "night", "S"
    board.run(3)
    friend, rest = board.key("S"), board.key("A")
    board.press("G")
    assert light(rest) < light(friend) < light(board.key("G")) < light(PRESSED)


def test_a_new_day_comes_back_to_cream_gently():
    board = Board()
    board.engine.phase = "goodnight"
    board.run(20)
    board.engine.phase = "day"
    board.run(2)
    assert colours(board.backend.last_grid) == {CREAM}
    assert_gentle(board.frames)


def test_asleep_is_dark_and_waking_brings_the_board_up_under_the_pressed_key():
    board = Board()
    board.engine.friend_key = "C"
    board.run(2)
    board.lights.set_sleep(True)
    assert colours(board.backend.last_grid) == {(0, 0, 0)}
    sent = board.backend.frames_applied
    board.engine.friend_key = None
    board.run(5)
    assert board.backend.frames_applied == sent

    start = len(board.frames)
    board.lights.key_pressed("C", board.now)         # the loop hears the key, then wakes
    board.lights.set_sleep(False)
    board.run(1 / FPS)
    assert light(board.key("C")) > 100
    board.run(2)
    assert colours(board.backend.last_grid) == {CREAM}
    assert biggest_change(*board.frames[start:start + 2]) <= 6
    for before, after in zip(board.frames[start:], board.frames[start + 1:]):
        assert abs(after[3][2][0] - before[3][2][0]) <= STEP


def test_the_first_press_of_a_new_day_glows_in_full():
    board = Board()
    board.engine.phase = "night"
    board.run(2)
    board.lights.set_sleep(True)
    board.lights.key_pressed("C", board.now)         # heard before the stage says it is day
    board.engine.phase = "day"
    board.lights.set_sleep(False)
    board.run(1 / FPS)
    assert light(board.key("C")) > 100


def test_a_key_with_no_place_and_the_classic_calls_do_nothing():
    board = Board()
    board.engine.friend_key = "PLAYPAUSE"
    for key in ("PLAYPAUSE", "VOLUMEUP", ""):
        board.press(key)
    board.lights.set_mash(True)
    board.lights.track("a", "cow", 0.5, 0.5, 0.2, board.now)
    board.lights.bloom(0.5, 0.5, (255, 0, 0), board.now)
    board.lights.untrack("a")
    board.lights.untrack("never tracked")
    board.run(1)
    assert all(colours(frame) == {CREAM} for frame in board.frames)


def test_the_real_stage_warms_the_friends_key_and_lets_it_go():
    cfg = load(Path("config.toml"))
    engine = runtime.build_engine((640, 360), cfg, root=Path("src/lilypad/assets"),
                                  rng=random.Random(1))
    board = Board(engine)

    def play(seconds):
        for _ in range(round(seconds * FPS)):
            engine.update(1 / FPS, board.now)
            board.run(1 / FPS)

    play(0.2)
    engine.spawn(Action("letter", "C"), board.now)
    board.lights.key_pressed("C", board.now)
    play(3)
    assert engine.friend_key == "C"
    assert light(board.key("C")) > light(CREAM) + 20
    play(cfg.stage.hold_seconds + 3)
    assert engine.friend_key is None
    assert colours(board.backend.last_grid) == {CREAM}
    engine.close()


@pytest.mark.parametrize("apart", [0.1, 0.4, 0.7, 1.0])
def test_the_last_friends_key_cools_gently_when_another_is_called(apart):
    board = Board()
    for key in ("C", "D"):
        board.engine.friend_key = key
        board.press(key)
        board.run(apart)
    board.run(2)
    assert_gentle(board.frames, pressed=["C", "D"])


@pytest.mark.parametrize("phase", ["dusk", "goodnight"])
@pytest.mark.parametrize("apart", [0.05, 0.3, 0.8])
def test_pressing_a_glowing_key_again_as_the_day_ends_never_dims_it(phase, apart):
    board = Board().press("SPACE")
    board.run(apart)
    before = board.key("SPACE")
    board.engine.phase = phase
    board.press("SPACE")
    # The glow may go on fading, but only at its own pace.
    assert all(b >= a - STEP for a, b in zip(before, board.key("SPACE")))
    board.run(1.3)
    assert light(board.key("SPACE")) == pytest.approx(light(board.key("A")), abs=1)


@pytest.mark.parametrize("into_dusk", [1.1, 5, 15, 30, 59, 70])
def test_all_through_dusk_the_friends_key_is_above_rest_and_below_a_press(into_dusk):
    board = Board()
    board.engine.phase, board.engine.friend_key = "dusk", "S"
    board.run(into_dusk)
    board.press("G")
    rest, friend, fresh = (light(board.key(key)) for key in "ASG")
    assert rest + 10 < friend < fresh - 5


@pytest.mark.parametrize("into", [9, 12, 15])
def test_a_press_at_goodnight_glows_no_brighter_than_the_fade_has_left(into):
    board = Board()
    board.engine.phase = "goodnight"
    board.run(into)
    board.press("G")
    lift = max(board.key("G")) - max(board.key("A"))
    assert 0 < lift <= max(PRESSED) / 2 * (1 - into / 18)


@pytest.mark.parametrize("at", [15.0, 16.5, 17.0, 17.5, 17.95])
def test_in_the_last_second_before_the_dark_no_key_is_bright(at):
    """A slap just before the screen sleeps: no flash, and nothing to cut off."""
    board = Board()
    board.engine.phase = "goodnight"
    board.run(at)
    for key in "FGHJ":
        board.lights.key_pressed(key, board.now)
    start = len(board.frames) - 1
    board.run(max(1 / FPS, 17.0 - at))
    last = len(board.frames) - 1
    board.run(18.0 - max(at, 17.0))
    assert max(max(colour) for frame in board.frames[last:] for colour in colours(frame)) <= 12
    board.lights.set_sleep(True)
    assert max(max(colour) for colour in colours(board.frames[-1])) <= 12
    assert_gentle(board.frames[start:], pressed="FGHJ")


@pytest.mark.parametrize("rate", [12, 20, 30, 60])
@pytest.mark.parametrize("since", ["day", "dusk"])
def test_keys_hit_again_and_again_go_dark_with_the_rest(rate, since):
    """Four keys together, from before goodnight until the screen sleeps, at the loop's pace."""
    board, keys = Board(), "FGHJ"
    sent, hit_at = [], float("-inf")

    def hammer(seconds):
        nonlocal hit_at
        for _ in range(round(seconds * 60)):
            board.now += 1 / 60 + 1e-6
            if board.now - hit_at >= 1 / rate - 1e-4:
                hit_at = board.now
                for key in keys:
                    board.lights.key_pressed(key, board.now)
            board.lights.follow([], board.engine, board.now)
            frames = board.backend.frames_applied
            board.lights.tick(board.now)
            if board.backend.frames_applied > frames:
                sent.append(board.backend.last_grid)

    if since == "dusk":
        board.engine.phase = "dusk"
        board.run(57)
    hammer(3)
    board.engine.phase = "goodnight"
    hammer(17)
    assert board.key("F") != board.key("A")              # still answered
    last = len(sent) - 1
    hammer(1)
    assert max(max(colour) for frame in sent[last:] for colour in colours(frame)) <= 12
    assert_gentle(sent, pressed=keys)                    # and nothing was cut on the way


def test_the_friends_key_does_not_jump_when_a_frame_takes_seconds():
    board = Board()
    for friend in ("C", None):
        board.engine.friend_key = friend
        board.run(0.1)
        board.now += 3
        board.run(1.5)
    assert_gentle(board.frames)


def test_nothing_jumps_whatever_is_pressed_whenever_the_phase_turns():
    """The loop's own order and pace: 60 uneven frames a second, lights at 30."""
    for seed in range(12):
        rng, board = random.Random(seed), Board()
        turns = iter(("dusk", "goodnight", "day", "dusk", "day"))
        before, pressed = board.backend.last_grid, set()
        for frame in range(1, 1500):
            board.now += rng.uniform(0.0155, 0.018)
            if rng.random() < 0.06:
                key = rng.choice("ASDGC")
                board.lights.key_pressed(key, board.now)
                pressed.add(KEY_MATRIX[key])
                if rng.random() < 0.5:
                    board.engine.friend_key = key
            elif rng.random() < 0.01:
                board.engine.friend_key = None
            if frame % 250 == 0:
                board.engine.phase = next(turns)
            board.lights.follow([], board.engine, board.now)
            sent = board.backend.frames_applied
            board.lights.tick(board.now)
            if board.backend.frames_applied == sent:
                continue
            after = board.backend.last_grid
            for r in range(ROWS):
                for c in range(COLS):
                    for a, b in zip(before[r][c], after[r][c]):
                        # Three loop frames can pass between two sent: a little over STEP.
                        assert abs(b - a) <= STEP + 2 or ((r, c) in pressed and b > a), (
                            seed, frame, a, b)
            before, pressed = after, set()


def test_the_real_evening_goes_dark_without_a_cut_and_wakes_amber():
    cfg = load(Path("config.toml"))
    engine = runtime.build_engine((640, 360), cfg, root=Path("src/lilypad/assets"),
                                  rng=random.Random(1))
    board = Board(engine)

    def play(seconds, held=()):
        for _ in range(round(seconds * FPS)):
            engine.parent_keys(held, board.now)
            engine.update(1 / FPS, board.now)
            board.lights.follow([], engine, board.now)       # the loop's order
            board.lights.set_sleep(engine.asleep)
            board.run(1 / FPS)
            if engine.asleep:
                return

    play(0.2)
    play(cfg.stage.goodnight_hold + 0.2, held=cfg.stage.goodnight_combo)
    assert engine.phase == "dusk"
    play(90)
    assert engine.asleep and engine.phase == "night"
    assert_gentle(board.frames)
    assert max(max(colour) for colour in colours(board.frames[-1])) <= STEP
    assert colours(board.backend.last_grid) == {(0, 0, 0)}

    start = len(board.frames)
    engine.wake(board.now)
    board.lights.key_pressed("G", board.now)
    engine.spawn(Action("letter", "G"), board.now)
    play(3)
    assert_gentle(board.frames[start:], pressed=["G"])
    sleeper = engine.friend_key
    assert sleeper is not None and sleeper != "G"
    rest = board.key("A")
    assert rest[0] > rest[1] > rest[2] > 0
    assert light(rest) < light(board.key(sleeper)) < light(CREAM)
    engine.close()


def test_the_whole_board_breathes_with_a_party_and_gently():
    import math
    board = Board()
    start = board.now
    for _ in range(round(6 * FPS)):
        board.engine.dance_pulse = 0.5 - 0.5 * math.cos(2 * math.pi * (board.now - start))
        board.run(1 / FPS)
    assert_gentle(board.frames)
    brightest = max(board.frames, key=lambda frame: light(frame[0][0]))
    assert colours(brightest) == {brightest[0][0]}               # every key alike
    assert 1.15 < light(brightest[0][0]) / light(CREAM) < 1.45
    board.engine.dance_pulse = 1.0                               # a beat that jumps, and the end
    board.run(1.0)
    board.engine.dance_pulse = 0.0
    board.run(1.0)
    assert_gentle(board.frames)
    assert colours(board.backend.last_grid) == {CREAM}
