"""What the stage's modules ask of each other goes through public names."""

import ast
import os
import random
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from lilypad import config
from lilypad.input.mapper import classify
from lilypad.stage import runtime

STAGE = Path("src/lilypad/stage")
SIZE = (640, 360)
FRAME = 1 / 60
NAME_SECONDS, VOICE_SECONDS = 0.7, 1.0


@pytest.fixture
def engine():
    pygame.init()
    pygame.display.set_mode(SIZE)
    cfg = config.load(Path("config.toml"))
    built = runtime.build_engine(SIZE, cfg, root=Path("src/lilypad/assets"), rng=random.Random(3))
    built.voice_seconds = lambda name: VOICE_SECONDS
    return built


def run(engine, start, seconds):
    """Step from ``start``; return the time reached and the cues heard."""
    now, heard = start, engine.drain_cues()
    for _ in range(round(seconds / FRAME)):
        now += FRAME
        engine.update(FRAME, now)
        heard += engine.drain_cues()
    return now, heard


@pytest.mark.parametrize("module", ["counting", "party", "night", "idleshow"])
def test_no_module_reaches_into_another_objects_private_names(module):
    tree = ast.parse((STAGE / f"{module}.py").read_text(encoding="utf-8"))
    reached = [f"line {node.lineno}: .{node.attr}" for node in ast.walk(tree)
               if isinstance(node, ast.Attribute) and node.attr.startswith("_")
               and not (isinstance(node.value, ast.Name) and node.value.id == "self")]
    assert not reached


def test_the_engine_tells_who_is_up_and_since_when(engine):
    assert engine.friend_up is None
    engine.spawn(classify("C"), 10.0)
    friend = engine.friend_up
    assert friend.name == "cow" and engine.subject_at == 10.0
    now, _ = run(engine, 10.0, 6.8)               # past its hold: going down by itself
    assert engine.friend is None and engine.friend_up is friend
    engine.clear_page(now)                        # nobody new is coming
    assert engine.friend_up is None and engine.subject_at == 10.0
    engine.take_stage(now)
    assert engine.subject_at == now


def test_a_friend_can_be_brought_without_its_word(engine):
    shown = engine.bring("cow", "C", 10.0)
    assert shown.word(11.0) is not None
    assert engine.bring("duck", "D", 12.0, word=False).word(13.0) is None
    engine.show_word = False
    assert engine.bring("fox", "F", 14.0).word(15.0) is None


@pytest.mark.parametrize("after", [0.05, 0.5])
def test_a_dozing_friend_keeps_its_name_and_drops_its_sound(engine, after):
    friend = engine.bring("cow", "C", 10.0)
    now, heard = run(engine, 10.0, after)         # before the name, and after it
    friend.doze(5.0)
    assert friend.sleepy and friend.eyes_shut(now)
    assert friend.busy(now) == (now < 10.1 + NAME_SECONDS)
    _, later = run(engine, now, 3.0)
    assert [c.kind for c in heard + later] == ["name"]
    assert [c.gain for c in later] == ([0.5] if after < 0.1 else [])
    assert not friend.busy(now + 3.0)


def test_a_sound_already_sounding_is_left_to_finish(engine):
    friend = engine.bring("cow", "C", 10.0)
    now, heard = run(engine, 10.0, 1.3)
    assert [c.kind for c in heard] == ["name", "voice"]
    friend.doze(5.0)
    assert friend.busy(now)


def test_a_friend_can_be_told_it_is_speaking_and_says_when_it_is_ducked(engine):
    friend = engine.bring("cow", "C", 10.0)
    now, _ = run(engine, 10.0, 3.0)
    assert not friend.busy(now) and not friend.ducked
    friend.speaking_until(now + 1.0)
    friend.repeat(now)
    assert friend.busy(now) and not friend.ducked         # only a nod
    friend.speaking_until(now)
    friend.repeat(now)
    assert friend.ducked


def test_the_companions_tell_what_they_were_asked_and_a_daisy_that_it_is_open(engine):
    companions = engine.companions
    companions.pip_pose("cheer", 20.0)
    companions.lily_pose("sit", 21.0)
    assert companions.pip_asked == ("cheer", 20.0) and companions.lily_asked == ("sit", 21.0)
    assert not engine.daisies.is_open("Q")
    engine.daisies.press("Q", 10.0)
    assert engine.daisies.is_open("Q")


def test_only_a_higher_hop_takes_over_one_in_the_air(engine):
    companions = engine.companions
    assert companions.hop(10.0, 0.05, 0.4)
    assert not companions.hop(10.1, 0.05, 0.4) and not companions.hop(10.1, 0.03, 0.4)
    assert companions.hop(10.1)                           # the whole hop is higher
    assert not companions.hop(10.2) and not companions.hop(10.2, 0.05, 0.35)
    assert companions.hop(11.0, 0.03, 0.4)                # landed: any hop again


# ------------------------------------------------------------------ a sound that comes late

def test_a_friend_is_busy_for_as_long_as_its_sounds_really_last(engine):
    friend = engine.bring("cow", "C", 10.0)
    engine.update(FRAME, 10.0)
    assert friend.busy(10.0) and engine.drain_cues() == []
    engine.update(3.0, 13.0)                      # the name, 2.9 s late
    assert [c.kind for c in engine.drain_cues()] == ["name"]
    now, heard = run(engine, 13.0, 1.1)
    assert [c.kind for c in heard] == ["voice"] and friend.busy(now)
    assert friend.busy(13.0 + NAME_SECONDS + 0.3 + VOICE_SECONDS - 0.02)
    assert not friend.busy(now + VOICE_SECONDS)


def test_a_friend_stays_until_a_late_sound_is_over_and_a_new_one_hushes_it(engine):
    engine.voice_seconds = lambda name: 1.48
    engine.spawn(classify("W"), 10.0)
    now, _ = run(engine, 10.0, 0.2)
    engine.update(6.2, 16.4)                      # one long frame, up to the end of her stay
    assert [c.kind for c in engine.drain_cues()] == ["voice"]
    now, _ = run(engine, 16.4, 0.95)
    assert engine.friend == "whale"
    engine.spawn(classify("D"), now)
    assert [c.kind for c in engine.drain_cues()] == ["tap", "hush"]
    assert engine.friend == "duck"


def test_a_sound_that_falls_due_on_the_way_down_is_skipped(engine):
    friend = engine.bring("cow", "C", 10.0)
    now, _ = run(engine, 10.0, 0.5)
    friend.leave(now, 0.8)
    _, heard = run(engine, now, 3.0)
    assert heard == []


# ------------------------------------------------------------------ no move jumps

STAY = 0.006                                      # of the screen's height, in one frame


def _peek(friend, now):
    friend.repeat(now)


def _bob(friend, now):
    friend.dip(now)


@pytest.mark.parametrize("asked", [_peek, _bob])
@pytest.mark.parametrize("name", ["cow", "brachiosaurus", "owl"])
def test_a_move_that_replaces_another_starts_from_where_the_friend_is(engine, asked, name):
    """At any moment of a nod, a peek, the rise or the way down: a request moves nobody, and
    neither does the frame on which one part of a move gives way to the next."""
    limit = STAY * engine.layout.h

    def height(friend, now):
        return friend._at(now)[1]

    for frames in range(0, 80, 3):
        for first in (_bob, _peek, lambda friend, now: friend.leave(now)):
            friend = engine.bring(name, "C", 10.0)
            now, _ = run(engine, 10.0, 3.5)
            first(friend, now)
            now, _ = run(engine, now, frames * FRAME)
            if friend.gone(now):
                continue
            before = height(friend, now)
            asked(friend, now)
            assert abs(height(friend, now) - before) <= 0.01
            for _ in range(80):
                now += FRAME
                before = height(friend, now)
                engine.update(FRAME, now)
                if friend.gone(now):
                    break
                assert abs(height(friend, now) - before) <= limit, (frames, friend._move)


def test_nods_and_bobs_never_move_a_friend_far_in_one_frame(engine):
    engine.spawn(classify("C"), 10.0)
    now, _ = run(engine, 10.0, 0.4)
    friend, seen = engine.friend_up, []
    for frame in range(200):
        if frame % 7 == 0:
            friend.repeat(now) if friend.busy(now) else friend.dip(now)
        now += FRAME
        engine.update(FRAME, now)
        seen.append(friend._at(now)[1])
    assert max(abs(b - a) for a, b in zip(seen, seen[1:])) <= STAY * engine.layout.h
