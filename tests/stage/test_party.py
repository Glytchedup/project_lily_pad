"""The dance party: who comes on when, what is heard, and Pip, Lily and the daisies on the beat.

``test_danceline.py`` has the dance line. Here most tests are of the party without one; those
marked ``WITH_AND_WITHOUT`` hold for both.
"""

import functools
import random
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest

from lilypad.audio.tracks import BeatClock, BeatMap
from lilypad.config import load as load_config
from lilypad.input.mapper import Action
from lilypad.stage import runtime
from lilypad.stage.party import LINE_SECONDS

FRAME = 1 / 60
SIZE = (640, 360)
NAME_SECONDS, VOICE_SECONDS = 0.9, 1.2


WITH_AND_WITHOUT = pytest.mark.parametrize("dancers", [0, 5], indirect=True)


@functools.cache
def _built(dancers):
    cfg = load_config(Path("config.toml"))
    cfg = replace(cfg, stage=replace(cfg.stage, wind_down_minutes=0.0,      # never dusk
                                     party_dancers=dancers))
    return runtime.build_engine(SIZE, cfg, root=Path("src/lilypad/assets"))


@pytest.fixture
def dancers(request):
    return getattr(request, "param", 0)


@pytest.fixture
def built(dancers):
    return _built(dancers)


class Room:
    """The engine, a clock, and everything it was heard to say and when."""

    def __init__(self, engine) -> None:
        # One engine serves every test, so its time only ever goes forward.
        self.engine, self.now = engine, engine._now + 1000.0
        self.clock = None
        self.heard: list[tuple[float, object]] = []
        self.met: list[str] = []
        engine.on_animal = lambda name, now: self.met.append(name)
        engine.name_seconds = lambda name: NAME_SECONDS
        engine.voice_seconds = lambda name: VOICE_SECONDS
        engine.wake(self.now)               # the jump ahead was not time spent away
        self.run(0.1)

    def run(self, seconds: float) -> None:
        for _ in range(round(seconds / FRAME)):
            self.now += FRAME
            if self.clock is not None:
                self.clock.advance(FRAME)
            self.engine.update(FRAME, self.now)
            self.heard += [(self.now, cue) for cue in self.engine.drain_cues()]

    def press(self, key: str) -> None:
        kind = "number" if key.isdigit() else "letter"
        self.engine.spawn(Action(kind, key, letter=key, count=int(key) if key.isdigit() else 0),
                          self.now)
        self.heard += [(self.now, cue) for cue in self.engine.drain_cues()]

    def meet(self, keys: str) -> None:
        for key in keys:
            self.press(key)
            self.run(0.6)
        self.run(9.0)                       # the page is at rest again
        self.heard.clear()
        self.met.clear()

    def start(self, clock=None) -> float:
        self.engine.start_party(self.now, clock)
        return self.now

    def said(self, kind: str, name: str | None = None) -> list[float]:
        return [t for t, c in self.heard if c.kind == kind and name in (None, c.name)]

    def turns(self, seconds: float) -> list[tuple[float, str]]:
        """``(when, who)`` each time the friend on the page changes."""
        out, last = [], self.engine.friend
        for _ in range(round(seconds / FRAME)):
            self.run(FRAME)
            if (name := self.engine.friend) != last:
                last = name
                if name is not None:
                    out.append((self.now, name))
        return out


@pytest.fixture
def room(built, request):
    engine = built
    engine.fall_asleep(engine._now)         # clears the page
    engine.friends_met.clear()
    engine.last_friend = None
    engine.rng.seed(319)
    yield Room(engine)
    if engine.party:
        engine.end_party(engine._now)
    engine.drain_cues()


def test_friends_take_turns_oldest_first_every_four_seconds_and_round_again(room):
    room.meet("CDB")
    start = room.start()
    turns = room.turns(14.0)
    assert [name for _, name in turns] == ["cow", "duck", "bear", "cow"]
    times = [t - start for t, _ in turns]
    assert times[0] == pytest.approx(1.5, abs=2 * FRAME)
    assert [b - a for a, b in pairwise(times)] == pytest.approx([4.0] * 3, abs=2 * FRAME)


@WITH_AND_WITHOUT
def test_the_party_line_is_said_once_and_the_rotation_says_nothing(room):
    room.meet("CD")
    start = room.start()
    room.run(12.0)
    assert room.said("say") == pytest.approx([start], abs=2 * FRAME)
    assert room.said("say", "praise/party_start")
    assert not room.said("name") and not room.said("voice") and not room.said("count")
    assert room.met == []


def test_the_friend_that_earned_the_party_finishes_before_the_line(room):
    room.meet("DB")
    room.press("C")                         # the press that fires the party, this very frame
    start = room.start()
    turns = room.turns(9.0)
    (name_at,), (voice_at,) = room.said("name"), room.said("voice")
    (line_at,) = room.said("say", "praise/party_start")
    assert name_at < voice_at < line_at
    assert line_at >= voice_at + VOICE_SECONDS - 2 * FRAME
    assert line_at - start < 3.0
    assert turns[0][0] >= line_at + 2.3     # nothing hushes the line while it is being said
    assert turns[0][0] == pytest.approx(line_at + LINE_SECONDS, abs=2 * FRAME)


def test_the_friend_already_up_is_not_brought_again_for_the_first_turn(room):
    room.meet("CD")
    room.press("C")
    room.start()
    assert [name for _, name in room.turns(7.0)] == ["duck"]


def test_a_friend_on_its_turn_is_still_there_and_sways_within_a_hundredth_of_the_height(room):
    room.meet("C")
    room.start()
    room.run(1.6)
    seen, home = [], []
    for _ in range(round(30.0 / FRAME)):    # far past the usual hold
        room.run(FRAME)
        assert room.engine.friend == "cow"
        sway = room.engine.friend_up.sway
        seen.append(sway)
        home.append(dict(room.engine.subjects())["cow"].centerx - sway)
    reach = 0.01 * SIZE[1]
    assert -reach - 1e-6 <= min(seen) < -reach / 2 < reach / 2 < max(seen) <= reach + 1e-6
    # The picture is drawn that far from where it stands, to the whole pixel.
    assert max(home) - min(home) <= 1.0 + 1e-6
    assert max(abs(b - a) for a, b in pairwise(seen)) <= 2


def test_a_key_brings_its_friend_named_and_the_rotation_resumes_where_it_was(room):
    room.meet("CDB")
    room.start()
    room.run(2.6)                           # the cow's turn, and the line is over
    room.press("F")
    pressed = room.now
    assert room.engine.friend == "fox"
    turns = room.turns(9.0)
    assert [name for _, name in turns] == ["duck", "bear"]
    assert turns[0][0] - pressed == pytest.approx(4.0, abs=0.05)
    (name_at,) = room.said("name", "fox")
    assert name_at - pressed == pytest.approx(0.1, abs=2 * FRAME)
    assert not room.said("voice")
    assert room.met == ["fox"] and room.engine.friends_met[-1] == "fox"


def test_the_key_of_the_friend_on_stage_is_the_usual_repeat(room):
    room.meet("CD")
    room.start()
    room.run(4.8)                           # almost the end of the cow's turn
    assert room.engine.party_show.act("cow", "C", room.now) is False
    room.press("C")
    assert room.met == []
    turns = room.turns(6.0)
    assert room.said("name", "cow")         # peekaboo says who it is
    assert [name for _, name in turns] == ["duck"]
    assert turns[0][0] >= room.said("name", "cow")[0] + 2.0


@WITH_AND_WITHOUT
def test_two_pokes_close_together_do_not_cut_the_first_name(room):
    room.meet("CD")
    room.start()
    room.run(2.6)
    room.press("F")
    room.run(0.3)
    room.press("G")
    assert room.engine.friend == "fox" and room.said("name", "fox")
    room.run(0.3)
    room.press("G")
    assert room.engine.friend == "giraffe"


def test_the_rotation_waits_while_ducklings_are_up(room):
    room.meet("CD")
    room.start()
    room.run(2.5)
    room.press("9")
    assert room.engine.counting.active
    while room.engine.counting.active:
        room.run(FRAME)
        assert room.engine.friend is None
    assert [name for _, name in room.turns(0.5)] == ["duck"]


@WITH_AND_WITHOUT
def test_with_nobody_met_pip_and_lily_dance_alone(room):
    room.start()
    room.run(8.0)
    assert room.engine.friend is None and room.engine.subjects() == []
    assert len(room.engine.daisies) >= 1
    assert room.said("say") and not room.said("name")


@WITH_AND_WITHOUT
def test_lily_alternates_by_the_bar_pip_hops_by_the_beat_and_daisies_open(room, monkeypatch):
    companions, daisies = room.engine.companions, room.engine.daisies
    poses, hops, opened = [], [], []
    hop, press, lily = companions.hop, daisies.press, companions.lily_pose
    monkeypatch.setattr(companions, "lily_pose",
                        lambda pose, until: (poses.append((room.now, pose)), lily(pose, until)))
    monkeypatch.setattr(companions, "hop",
                        lambda now, *a: hops.append((now, a[0], hop(now, *a))))
    monkeypatch.setattr(daisies, "press",
                        lambda key, now: (opened.append(now), press(key, now)))
    start = room.start()
    room.run(7.99)
    assert [pose for _, pose in poses] == ["cheer", "sit", "cheer", "sit"]
    assert [t - start for t, _ in poses] == pytest.approx([0, 2, 4, 6], abs=2 * FRAME)
    assert len(hops) == 16 and all(height <= 0.05 and up for _, height, up in hops)
    assert {sum(t == when for t in opened) for when in opened} <= {1, 2}
    assert sorted(set(opened)) == pytest.approx([t for t, _ in poses])


def test_beats_come_from_the_track_once_its_clock_is_known(room, monkeypatch):
    room.meet("CDB")
    hops = []
    monkeypatch.setattr(room.engine.companions, "hop", lambda now, *a: hops.append(now) or True)
    start = room.start()
    room.run(3.0)                           # the fanfare: the cow came at 1.5 s, 3 beats in
    beat = 60 / 90
    beats = tuple(0.4 + beat * i for i in range(64))
    clock = BeatClock(BeatMap(90.0, 0.4, beats, beats[::4], ()))
    room.engine.set_party_clock(clock)
    assert room.engine.beat_clock is clock
    room.clock = clock
    switched = room.now
    hops.clear()
    turns = room.turns(9.0)
    assert hops[0] - switched == pytest.approx(0.4, abs=2 * FRAME)      # quiet in the lead-in
    assert [b - a for a, b in pairwise(hops)] == pytest.approx([beat] * (len(hops) - 1),
                                                                    abs=2 * FRAME)
    # Six beats had gone by at the switch and the duck was due at eleven.
    assert turns[0][1] == "duck"
    assert turns[0][0] - switched == pytest.approx(0.4 + 4 * beat, abs=0.05)
    assert turns[1][0] - turns[0][0] == pytest.approx(8 * beat, abs=2 * FRAME)
    assert start < switched


@WITH_AND_WITHOUT
def test_a_clock_stepping_back_over_a_bar_line_counts_it_once(room, monkeypatch):
    changes, hops = [], []
    lily = room.engine.companions.lily_pose
    monkeypatch.setattr(room.engine.companions, "lily_pose",
                        lambda pose, until: (changes.append(pose), lily(pose, until)))
    monkeypatch.setattr(room.engine.companions, "hop", lambda now, *a: hops.append(now) or True)
    clock = BeatClock()                     # 120 BPM: a bar every two seconds
    room.clock = clock
    room.start(clock)
    room.run(2.05)
    assert changes == ["cheer", "sit"] and len(hops) == 5
    clock.resync(1900)                      # the mixer is a little behind: back into bar one
    room.run(0.3)
    assert changes == ["cheer", "sit"] and len(hops) == 5


def test_the_end_drops_the_friend_says_so_and_sends_pip_and_lily_to_rest(room, monkeypatch):
    room.meet("CD")
    room.start()
    room.run(3.0)
    poses = {}
    for who in ("pip_pose", "lily_pose"):
        monkeypatch.setattr(room.engine.companions, who,
                            lambda pose, until, who=who: poses.__setitem__(who, (pose, until)))
    room.heard.clear()
    room.engine.end_party(room.now)
    assert [c.kind for c in room.engine.drain_cues()] == ["hush", "say"]
    assert not room.engine.party and room.engine.friend is None
    assert room.engine.beat_clock is None
    assert poses == {"pip_pose": ("idle", room.now), "lily_pose": ("tummy", room.now)}
    room.run(6.0)
    assert room.engine.subjects() == [] and not room.said("say")


def test_the_same_seed_gives_the_same_party(room):
    def party():
        room.engine.rng.seed(5)
        opened = []
        press = room.engine.daisies.press
        room.engine.daisies.press = lambda key, now: (opened.append(key), press(key, now))
        room.start()
        room.run(5.5)
        room.engine.end_party(room.now)
        room.engine.daisies.press = press
        return opened

    assert party() == party()


@WITH_AND_WITHOUT
def test_a_party_draws_without_trouble(room):
    import pygame

    room.meet("CDB")
    room.start()
    surface = pygame.Surface(SIZE)
    for _ in range(20):
        room.run(0.25)
        room.engine.draw(surface)


# ------------------------------------------------------------------ the party's line


LINE_CLIP = 2.26                            # how long "party_start" really lasts


def assert_nothing_is_said_over_the_line(room) -> float:
    (line_at,) = room.said("say", "praise/party_start")
    over = [(round(t - line_at, 2), c.kind) for t, c in room.heard
            if c.kind in ("hush", "name", "voice", "count") and 0 <= t - line_at < LINE_CLIP]
    assert over == []
    return line_at


@WITH_AND_WITHOUT
def test_a_nod_before_the_line_does_not_let_the_next_turn_cut_it(room):
    room.meet("DB")
    room.press("C")
    room.start()
    room.run(0.3)
    room.press("C")
    room.run(8.0)
    assert_nothing_is_said_over_the_line(room)


@WITH_AND_WITHOUT
def test_another_letter_before_the_line_does_not_let_the_next_turn_cut_it(room):
    room.meet("DB")
    room.engine.voice_seconds = lambda name: 1.5
    room.press("C")
    room.start()
    room.run(0.6)
    room.press("F")
    pressed = room.now
    room.run(8.0)
    line_at = assert_nothing_is_said_over_the_line(room)
    # The cow was hushed: the line waits for the fox's name, not for her.
    assert line_at - pressed == pytest.approx(0.1 + NAME_SECONDS, abs=3 * FRAME)


@WITH_AND_WITHOUT
def test_a_friend_who_has_said_everything_does_not_hold_the_line_up(room):
    room.meet("DB")
    room.press("C")
    room.run(3.0)                           # a party kept waiting by the gap between parties
    start = room.start()
    room.run(1.0)
    assert room.said("say", "praise/party_start") == pytest.approx([start], abs=2 * FRAME)


@WITH_AND_WITHOUT
def test_the_friend_on_stage_only_nods_while_the_line_is_said(room):
    room.meet("DB")
    room.press("C")
    room.start()
    while not room.said("say"):
        room.run(FRAME)
    room.run(0.3)
    room.press("C")
    room.run(8.0)
    assert_nothing_is_said_over_the_line(room)


@WITH_AND_WITHOUT
def test_a_peek_that_was_under_way_is_over_before_the_line(room):
    room.meet("DB")
    room.press("C")
    room.run(4.5)
    room.press("C")
    room.run(0.3)                           # behind the bank, eyes shut
    room.start()
    room.run(10.0)
    line_at = assert_nothing_is_said_over_the_line(room)
    assert room.said("voice", "cow")[-1] < line_at


# ------------------------------------------------------------------ whose turn, at the edges


def test_the_turns_keep_to_the_beat_through_a_long_party(room):
    room.meet("CDB")
    start, turns, up = room.start(), [], None
    while len(turns) < 60:
        room.now += 0.0171                  # frames that never land on a beat
        room.engine.update(0.0171, room.now)
        if room.engine.friend != up:
            up = room.engine.friend
            turns.append(room.now - start)
    assert turns[-1] == pytest.approx(1.5 + 59 * 4.0, abs=0.04)


@WITH_AND_WITHOUT
def test_a_letter_brings_its_friend_at_once_however_new_the_party(room):
    room.meet("DB")
    room.press("C")
    room.run(3.0)
    room.start()
    room.run(0.2)
    room.press("F")
    assert room.engine.friend == "fox"


@WITH_AND_WITHOUT
def test_a_letter_does_not_cut_a_count_that_has_only_just_begun(room):
    room.meet("CD")
    room.start()
    room.run(2.5)
    room.press("3")
    room.run(0.3)
    room.press("F")
    assert room.engine.friend is None and room.engine.counting.active
    room.run(0.3)
    room.press("F")
    assert room.engine.friend == "fox"


def test_the_only_friend_met_stays_up_when_her_turn_comes(room):
    room.press("C")
    room.start()
    room.heard.clear()
    for _ in range(round(12.0 / FRAME)):
        room.run(FRAME)
        assert [name for name, _ in room.engine.subjects()] == ["cow"]
    assert not room.said("hush")


@WITH_AND_WITHOUT
def test_a_friend_going_down_as_the_party_starts_comes_back_for_her_key(room):
    room.meet("DB")
    room.press("C")
    room.run(6.7)
    assert room.engine.friend is None and room.engine.subjects()
    room.met.clear()
    room.start()
    room.press("C")
    room.run(0.5)
    assert room.engine.friend == "cow" and room.met == []
    assert [name for name, _ in room.engine.subjects()] == ["cow"]


def test_a_press_after_a_long_stall_still_gets_its_whole_turn(room):
    room.meet("CDB")
    room.start()
    room.run(2.0)
    room.now += 5.0                         # the loop stood still, then the press came in
    room.press("F")
    room.engine.update(5.0, room.now)
    assert room.engine.friend == "fox"
    pressed = room.now
    assert room.turns(6.0)[0][0] - pressed == pytest.approx(4.0, abs=0.05)


@pytest.mark.parametrize("dt", [0.0, 5.0])
def test_one_odd_frame_gives_one_hop_one_bar_and_one_swap_at_most(room, monkeypatch, dt):
    room.meet("CDB")
    room.start()
    room.run(2.0)
    companions, seen = room.engine.companions, []
    hop, lily, bring = companions.hop, companions.lily_pose, room.engine.bring
    monkeypatch.setattr(companions, "hop", lambda *a: seen.append("hop") or hop(*a))
    monkeypatch.setattr(companions, "lily_pose", lambda *a: seen.append("bar") or lily(*a))
    monkeypatch.setattr(room.engine, "bring", lambda *a, **k: seen.append("swap") or bring(*a, **k))
    room.now += dt
    room.engine.update(dt, room.now)
    assert sorted(seen) == ([] if dt == 0.0 else ["bar", "hop", "swap"])


# ------------------------------------------------------------------ Pip, Lily, the daisies


@WITH_AND_WITHOUT
def test_a_track_that_opens_on_its_first_beat_gets_a_hop_and_a_bar_for_it(room, monkeypatch):
    hops, bars = [], []
    companions = room.engine.companions
    monkeypatch.setattr(companions, "hop", lambda now, *a: hops.append(now) or True)
    lily = companions.lily_pose
    monkeypatch.setattr(companions, "lily_pose",
                        lambda pose, until: (bars.append(pose), lily(pose, until)))
    room.start()
    room.run(2.8)
    hops.clear()
    bars.clear()
    room.clock = clock = BeatClock()        # beat 0 of bar 0 is now
    room.engine.set_party_clock(clock)
    room.run(0.1)
    assert len(hops) == 1 and len(bars) == 1


@WITH_AND_WITHOUT
def test_a_slap_and_a_wave_give_the_dance_back_when_they_are_over(room):
    companions = room.engine.companions
    room.start()
    room.run(2.2)
    assert companions._lily(room.now) == "sit"
    room.engine.spawn(Action("enter", "ENTER"), room.now)
    companions.happy(room.now)
    room.run(0.5)
    assert companions._lily(room.now) == "wave"
    room.run(0.9)                           # still in the same bar
    assert companions._lily(room.now) == "sit"
    assert companions._pip_pose[0] == "cheer"


@WITH_AND_WITHOUT
def test_a_bar_line_does_not_cut_a_wave_short(room):
    companions = room.engine.companions
    room.start()
    room.run(1.6)
    room.engine.spawn(Action("enter", "ENTER"), room.now)
    room.run(1.1)
    assert companions._lily(room.now) == "wave"
    room.run(0.2)
    assert companions._lily(room.now) == "sit"


@WITH_AND_WITHOUT
def test_the_party_leaves_a_held_keys_daisy_open(room):
    daisies = room.engine.daisies
    room.start()
    room.engine.spawn(Action("letter", "Q", letter="Q"), room.now)
    room.engine.spawn(Action("hold_start", "Q"), room.now)
    for _ in range(round(200.0 / FRAME)):
        room.run(FRAME)
        assert daisies._open["Q"].held


# ------------------------------------------------------------------ the end, and twice over


@WITH_AND_WITHOUT
def test_the_end_comes_once_and_nothing_is_said_after_it(room):
    room.meet("CD")
    room.start()
    room.run(1.55)
    room.press("F")                         # her name is due in a tenth of a second
    room.engine.end_party(room.now)
    room.engine.end_party(room.now)
    cues = room.engine.drain_cues()
    assert [c.name for c in cues if c.kind == "say"] == ["praise/party_end"]
    room.heard.clear()
    room.run(5.0)
    assert room.heard == []


@WITH_AND_WITHOUT
def test_a_party_cut_short_before_its_track_only_goes_quiet(room, monkeypatch):
    room.meet("CD")
    room.start()
    line_at = _until_the_line(room)
    room.run(0.5)
    assert room.now - line_at < LINE_CLIP
    monkeypatch.setattr(room.engine, "party_cut_short", lambda: True)
    room.engine.end_party(room.now)
    assert [c.kind for c in room.engine.drain_cues()] == ["hush"]
    room.heard.clear()
    room.run(5.0)
    assert room.heard == []


@WITH_AND_WITHOUT
def test_the_line_is_not_said_once_the_parent_has_asked_for_goodnight(room, monkeypatch):
    room.meet("DB")
    room.press("C")
    room.start()
    room.run(0.5)
    monkeypatch.setattr(room.engine.night, "_asked", True)
    room.run(6.0)
    assert not room.said("say") and not room.engine.party_line_pending


@WITH_AND_WITHOUT
def test_nobody_new_comes_on_the_frame_the_line_is_dropped_for_goodnight(room, monkeypatch):
    """With ``music.party_show`` off the stage updates before the audio calls the party off, so
    a friend brought on that frame would pop up only to sink with the rest."""
    room.meet("DB")
    night = room.engine.night

    def party(ask_on: int | None) -> int:
        """The frame the line was said on, or the one goodnight was asked on (``ask_on``)."""
        room.heard.clear()
        room.press("C")
        room.start()
        for frame in range(round(8.0 / FRAME)):
            if frame == ask_on:
                monkeypatch.setattr(night, "_asked", True)
            before = [name for name, _ in room.engine.subjects()]
            room.run(FRAME)
            if frame == ask_on or room.said("say", "praise/party_start"):
                break
        else:
            pytest.fail("the line was never said")
        after = [name for name, _ in room.engine.subjects()]
        said = room.said("say", "praise/party_start")
        monkeypatch.setattr(night, "_asked", False)
        room.engine.end_party(room.now)
        room.run(9.0)
        if ask_on is not None:
            assert not said and after == before, f"asked on frame {ask_on}: {before} -> {after}"
        return frame

    said_on = party(None)                   # the frame the friend has said everything
    for early in range(3):
        party(said_on - early)


def test_a_second_party_starts_afresh(room):
    room.meet("CD")
    for _ in range(2):
        room.heard.clear()
        start = room.start()
        assert [name for _, name in room.turns(6.0)] == ["cow", "duck"]
        assert room.said("say", "praise/party_start") == pytest.approx([start], abs=2 * FRAME)
        room.engine.end_party(room.now)
        room.run(1.0)


@pytest.mark.parametrize("size", [(640, 360), (800, 480)])
def test_the_same_script_twice_is_the_same_party_to_the_pixel(size):
    import pygame

    cfg = load_config(Path("config.toml"))

    def party():
        engine = runtime.build_engine(size, cfg, root=Path("src/lilypad/assets"))
        surface, cues, pictures, now = pygame.Surface(size), [], [], 0.0
        for i in range(900):
            now = i * FRAME
            if i in (60, 120, 180, 420):
                key = {60: "C", 120: "D", 180: "B", 420: "F"}[i]
                engine.spawn(Action("letter", key, letter=key), now)
            if i == 181:
                engine.start_party(now, None)
            if i == 840:
                engine.end_party(now)
            engine.update(FRAME, now)
            cues += engine.drain_cues()
            if i % 97 == 0:
                engine.draw(surface)
                pictures.append(pygame.image.tobytes(surface, "RGB"))
        return cues, pictures

    assert party() == party()


# ------------------------------------------------------------------ Space over the beat hops


@WITH_AND_WITHOUT
def test_space_takes_over_a_beat_hop_without_a_jump(room):
    companions, h = room.engine.companions, SIZE[1]

    def height() -> float:
        return companions._airborne(room.now) * h

    room.start()
    room.run(2.0)
    while height() < 0.025 * h:             # near the top of a beat hop
        room.run(FRAME)
    heights = [height()]
    room.heard.clear()
    room.engine.spawn(Action("space", "SPACE"), room.now)
    room.heard += [(room.now, cue) for cue in room.engine.drain_cues()]
    assert room.said("boing") and height() == pytest.approx(heights[0], abs=0.5)
    for _ in range(round(1.0 / FRAME)):
        room.run(FRAME)
        heights.append(height())
    assert max(heights) == pytest.approx(0.15 * h, abs=1.0)
    # A whole Space hop leaves the ground at 0.02 of the screen a frame.
    assert max(abs(b - a) for a, b in pairwise(heights)) <= 0.02 * h + 1


# ------------------------------------------------------------------ nothing over the line


def _until_the_line(room) -> float:
    while not room.said("say", "praise/party_start"):
        room.run(FRAME)
    return room.now


@WITH_AND_WITHOUT
def test_an_overdue_sound_and_the_line_never_start_together(room):
    """The cow earns the party; one frame lasts from 0.23 s to 2.15 s, past the moo's time."""
    room.engine.name_seconds, room.engine.voice_seconds = lambda name: 0.5, lambda name: 1.0
    room.press("C")
    start = room.start()
    room.run(0.23)
    room.now = start + 2.15
    room.run(4.0)
    (voice_at,), (line_at,) = room.said("voice"), room.said("say")
    assert line_at >= voice_at + 1.0 - 1e-6


@WITH_AND_WITHOUT
def test_the_music_is_told_to_wait_until_the_line_is_over(room):
    room.meet("DB")
    assert not room.engine.party_line_pending
    room.press("C")
    room.start()
    assert room.engine.party_line_pending
    line_at = _until_the_line(room)
    while room.engine.party_line_pending:
        room.run(FRAME)
    assert room.now - line_at == pytest.approx(2.4, abs=2 * FRAME)
    room.engine.end_party(room.now)
    room.start()
    assert room.engine.party_line_pending
    room.engine.end_party(room.now)
    assert not room.engine.party_line_pending


@WITH_AND_WITHOUT
def test_a_line_that_cannot_start_within_four_seconds_is_not_said(room):
    room.meet("DB")
    room.press("C")
    start = room.start()
    room.run(1.7)
    room.press("0")                         # ten ducklings: more than eleven seconds
    while room.engine.party_line_pending:
        room.run(FRAME)
    assert room.now - start == pytest.approx(4.0, abs=2 * FRAME)
    room.run(20.0)
    assert not room.said("say") and room.engine.friend is not None


@WITH_AND_WITHOUT
def test_a_letter_during_the_line_brings_its_friend_silently_and_does_not_cut_it(room):
    room.meet("DB")
    room.press("C")
    room.start()
    line_at = _until_the_line(room)
    room.run(0.5)
    room.press("I")
    shown = room.engine.friend_up
    assert shown.name == "iguana" and room.met[-1] == "iguana"
    room.run(0.6)
    assert shown.word(room.now)[1] == 1.0
    room.press("I")                         # the friend on the page only nods
    room.run(0.1)
    assert not shown.ducked
    room.run(line_at + LINE_SECONDS + 0.1 - room.now)
    assert_nothing_is_said_over_the_line(room)
    room.press("I")                         # and says who she is as soon as she may
    room.run(1.0)
    assert room.said("name", "iguana")


@WITH_AND_WITHOUT
def test_a_digit_during_the_line_is_only_acknowledged(room):
    room.meet("DB")
    room.press("C")
    room.start()
    line_at = _until_the_line(room)
    room.run(0.5)
    room.press("2")
    assert room.engine.daisies.is_open("2")
    room.run(1.0)
    assert not room.engine.counting.active and room.engine.friend == "cow"
    room.run(line_at + LINE_SECONDS + 0.1 - room.now)
    assert_nothing_is_said_over_the_line(room)
    room.run(0.6)                           # the next turn has had its moment
    room.press("2")
    assert room.engine.counting.active


@WITH_AND_WITHOUT
def test_a_friend_called_back_from_her_way_down_during_the_line_says_nothing(room):
    room.meet("DB")
    room.press("C")
    room.run(6.7)
    assert room.engine.friend is None and room.engine.subjects()
    room.start()
    room.run(0.1)
    room.press("C")
    room.run(1.0)
    assert room.engine.friend == "cow"
    assert_nothing_is_said_over_the_line(room)


def test_the_first_turn_comes_on_during_the_line_and_only_nods(room):
    room.meet("CD")
    room.start()
    room.run(1.8)
    assert room.engine.friend == "cow"
    room.press("C")
    room.run(0.1)
    assert not room.engine.friend_up.ducked
    room.run(2.0)
    assert_nothing_is_said_over_the_line(room)


@WITH_AND_WITHOUT
def test_a_friend_soon_after_the_party_hushes_its_last_line(room):
    room.meet("CD")
    room.start()
    room.run(3.0)
    room.engine.end_party(room.now)
    room.run(1.0)
    assert room.engine.subjects() == []
    room.heard.clear()
    room.press("F")
    room.run(0.2)
    assert [c.kind for _, c in room.heard] == ["tap", "hush", "name"]
    room.run(9.0)
    room.heard.clear()
    room.press("D")                         # nothing is being said any more
    assert [c.kind for _, c in room.heard] == ["tap"]


# ------------------------------------------------------------------ one coming, one going


def test_a_key_right_after_a_turn_changes_nobody_for_half_a_second(room):
    room.meet("CDB")
    room.start()
    while room.engine.friend != "duck":
        room.run(FRAME)
    turned = room.now
    room.run(FRAME)
    room.press("R")
    assert room.engine.friend == "duck" and room.engine.daisies.is_open("R")
    assert len(room.engine.subjects()) == 2
    room.run(turned + 0.52 - room.now)
    room.press("R")
    assert room.engine.friend == "rabbit"


@WITH_AND_WITHOUT
def test_a_key_after_the_party_brings_its_friend_without_a_wait(room):
    room.meet("CD")
    room.start()
    room.run(3.0)
    room.engine.end_party(room.now)
    room.run(0.1)
    room.press("F")
    assert room.engine.friend == "fox"


def test_a_key_that_would_put_a_third_friend_on_the_page_is_only_acknowledged(room):
    room.meet("CD")
    room.start()
    while room.engine.friend != "duck":
        room.run(FRAME)
    room.run(0.05)
    room.engine.end_party(room.now)         # the cow and the duck are both going down
    room.run(FRAME)
    assert len(room.engine.subjects()) == 2
    room.press("F")
    assert room.engine.friend is None and room.engine.daisies.is_open("F")


@WITH_AND_WITHOUT
def test_there_are_never_more_than_two_friends_on_the_page(room):
    chance, most = random.Random(11), 0
    for _ in range(40):
        room.start()
        for _ in range(chance.randint(1, 60)):
            room.press(chance.choice("CDFGR23"))
            for _ in range(chance.choice((1, 2, 5, 11, 31))):
                room.run(FRAME)
                most = max(most, len(room.engine.subjects()))
        room.engine.end_party(room.now)
        room.run(chance.choice((FRAME, 0.1, 0.4)))
    assert most == 2


def test_a_party_started_again_does_not_jerk_the_dancer_back_to_the_middle(room):
    room.meet("C")
    room.start()
    room.run(1.6)
    while abs(room.engine.friend_up.sway) < 0.008 * SIZE[1]:
        room.run(FRAME)
    seen = [room.engine.friend_up.sway]
    room.start()
    for _ in range(60):
        room.run(FRAME)
        seen.append(room.engine.friend_up.sway)
    assert max(abs(b - a) for a, b in pairwise(seen)) <= 0.0021 * SIZE[1]
