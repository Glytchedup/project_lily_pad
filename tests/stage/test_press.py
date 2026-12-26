"""A deliberate poke acts; what lands on top of it in a palm slap is only acknowledged."""

import random
from pathlib import Path

import pygame
import pytest

from lilypad import config
from lilypad.input.mapper import classify
from lilypad.stage import runtime
from lilypad.stage.press import PressClassifier

FRAME = 1 / 60


def outcomes(presses, until=None):
    """Feed ``(key, time)`` presses through 60 fps frames: ``[(what, key, time)]``."""
    classifier = PressClassifier()
    end = until if until is not None else max(t for _, t in presses) + 1.0
    queue, out = sorted(presses, key=lambda p: p[1]), []
    for frame in range(round(end / FRAME) + 1):
        now = frame * FRAME
        while queue and queue[0][1] <= now + 1e-9:
            key, at = queue.pop(0)
            verdict = classifier.press(key, at)
            if verdict:
                out.append((verdict, key, at))
        if (key := classifier.poll(now)) is not None:
            out.append(("act", key, now))
    return out


def slap(keys, at, spread=0.006):
    return [(key, at + i * spread) for i, key in enumerate(keys)]


def test_a_single_key_acts_at_once():
    assert outcomes([("C", 0.0)]) == [("act", "C", 0.0)]


def test_the_same_key_again_acts_again():
    presses = [("C", i * 0.7) for i in range(5)]
    assert outcomes(presses) == [("act", key, at) for key, at in presses]


def test_c_then_d_most_of_a_second_later_both_act():
    assert [(what, key) for what, key, _ in outcomes([("C", 0.0), ("D", 0.7)])] == [
        ("act", "C"), ("act", "D")]


def test_two_keys_together_are_one_poke():
    assert outcomes([("C", 0.0), ("V", 0.05)]) == [("act", "C", 0.0)]


def test_a_five_key_slap_acts_once_and_slaps_once():
    out = outcomes(slap("DFGCV", 0.0))
    assert [(what, key) for what, key, _ in out] == [("act", "D"), ("slap", "G")]


def test_three_slaps_a_second_apart_bring_only_the_first_key():
    out = outcomes(slap("DFGCV", 0.0) + slap("JKLMI", 1.0) + slap("BNHGY", 2.0))
    assert [key for what, key, _ in out if what == "act"] == ["D"]
    assert [what for what, _, _ in out].count("slap") == 3


def test_a_lone_key_soon_after_a_slap_acts_once_it_proves_to_be_alone():
    out = outcomes(slap("DFGCV", 0.0) + [("P", 1.0)])
    what, key, at = out[-1]
    assert (what, key) == ("act", "P")
    assert 0.15 < at - 1.0 <= 0.15 + 2 * FRAME


@pytest.mark.parametrize("at,waits", [(1.95, True), (2.05, False)])
def test_a_key_waits_for_two_seconds_after_a_slap_and_no_longer(at, waits):
    what, key, acted = outcomes(slap("DFGCV", 0.0) + [("P", at)])[-1]
    assert (what, key) == ("act", "P")
    assert (acted > at + 0.14) if waits else (acted == at)


def test_a_waiting_key_is_dropped_when_another_joins_it():
    out = outcomes(slap("DFGCV", 0.0) + [("P", 1.0), ("O", 1.1)])
    assert [key for what, key, _ in out if what == "act"] == ["D"]


def test_reset_forgets_the_slap():
    classifier = PressClassifier()
    for key, at in slap("DFG", 0.0):
        classifier.press(key, at)
    classifier.reset()
    assert classifier.press("P", 0.5) == "act"


def test_a_held_back_key_whose_time_is_up_acts_before_the_next_key():
    """C has been alone for 162 ms when D comes down, and no frame has passed since 146 ms."""
    pygame.init()
    pygame.display.set_mode((640, 360))
    engine = runtime.build_engine((640, 360), config.load(Path("config.toml")),
                                  root=Path("src/lilypad/assets"), rng=random.Random(3))
    for key in ("TAB", "ESC", "BACKSPACE"):
        engine.spawn(classify(key), 10.0)
    engine.update(FRAME, 10.0)
    engine.spawn(classify("C"), 10.8)
    engine.update(FRAME, 10.946)
    assert engine.friend is None
    engine.spawn(classify("D"), 10.962)
    assert engine.friend == "cow"
    for frame in range(60):
        engine.update(FRAME, 10.963 + frame * FRAME)
        assert engine.friend == "cow"
