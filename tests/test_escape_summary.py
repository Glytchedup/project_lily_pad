"""Exercise the parent combo, summary poll and cleanup through the app entry point."""

import time

import pygame
import pytest

from lilypad import __main__ as app
from lilypad import summary
from lilypad.effects import animal_art, animals, critter, glow
from lilypad.input import sdl_backend, synthetic
from lilypad.input.base import KeyEvent


@pytest.mark.parametrize("reason,seconds,expected", [
    ("escape", .14, True), ("error", .14, True), ("stop_on_card", 2, True),
    ("smoke", .14, False), ("escape", 0, False), ("quit", .14, False),
    ("sigterm", .14, False),
])
def test_summary_exit_paths(reason, seconds, expected, tmp_path, monkeypatch):
    config = tmp_path / "test.toml"
    config.write_text(f"""
[audio]
mute = true
[escape]
summary_seconds = {seconds}
hold_seconds = 0.001
[display]
dev_window = [224, 128]
[scene]
world = "drawn"
[effects]
album = false
storybook = "off"
animal_art = "drawn"
""")
    # Keep this main() run from altering the session's warmed art, signal
    # handlers and SDL display. The mapper, escape hatch and renderer are real.
    for module, func in ((animal_art, "set_art_mode"), (animals, "prewarm"),
                         (critter, "set_pip_art"), (glow, "set_fx_style")):
        monkeypatch.setattr(module, func, lambda *a, **kw: None)
    monkeypatch.setattr(app, "_install_signal_handlers", lambda: None)
    monkeypatch.setattr(app, "_stop_requested", False)
    monkeypatch.setattr(pygame, "quit", lambda: None)
    monkeypatch.setenv("LILYPAD_ART_DIR", str(tmp_path))

    class Input:
        polls = 0
        stopped = quit_requested = False

        def start(self):
            pass

        def poll(self):
            self.polls += 1
            if self.polls == 2 and reason == "sigterm":
                app._request_stop()
            if self.polls == 2 and reason == "quit":
                self.quit_requested = True
            if card_started and reason == "stop_on_card":
                app._request_stop()
            assert self.polls < 100, "parent escape or summary failed to finish"
            return [KeyEvent("X" if card_started else "G", True, time.monotonic())]

        def held_keys(self):
            return frozenset(("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE"))

        def stop(self):
            self.stopped = True

    device = Input()
    monkeypatch.setattr(sdl_backend, "SdlInputBackend", lambda: device)
    monkeypatch.setattr(synthetic, "SyntheticInputBackend", lambda **kw: device)
    card_started = []
    # Keep setup deterministic. run_summary owns its real deadline and poll loop.
    monkeypatch.setattr(summary, "build_card",
                        lambda size, *args: summary.CardBuild(pygame.Surface(size)))
    observations = []

    def observe(screen, stats, deadline, poll, **kwargs):
        start = time.monotonic()
        card_started.append(start)
        observations.append((stats, deadline - start))
        if reason == "error":
            raise RuntimeError("injected summary failure")
        summary.run_summary(screen, stats, deadline, poll, **kwargs)

    monkeypatch.setattr(app, "run_summary", observe)
    original_size = pygame.display.get_surface().get_size()
    try:
        argv = ["--dev", "--config", str(config)]
        if reason == "smoke":
            argv += ["--smoke", "1"]
        assert app.main(argv) == 0
        end = time.monotonic()
        assert bool(card_started) == expected and device.stopped
        if card_started:
            (stats, budget), = observations
            assert stats.letters_found == {"G"} and stats.favourite == "giraffe"
            assert budget == pytest.approx(seconds, abs=.05)
            elapsed = end - card_started[0]
            assert elapsed <= seconds + .5
            if reason == "escape":
                assert elapsed >= seconds - .025 and device.polls > 3
            if reason == "stop_on_card":
                assert elapsed < .5
    finally:
        pygame.display.set_mode(original_size)


# -------------------------------- the exit gesture stays out of the card (main)

def _log_calls(monkeypatch, name, both):
    """Swap ``app.<name>`` for a subclass that logs what moves the stats' clock."""
    log, base = [], getattr(app, name)

    def note(what, t):
        log.append((what, t))
        both.append((name, what))

    class Logged(base):
        def on_action(self, action, t):
            if action.kind not in ("hold_end", "mash_end"):
                note(action.key or action.kind, t)
            super().on_action(action, t)

        def on_animal(self, animal, t):
            note(animal, t)
            super().on_animal(animal, t)

        def on_party(self, t, seconds=0.0):
            note("party", t)
            super().on_party(t, seconds)

        def party_playing(self, t):
            note("watching", t)
            super().party_playing(t)

    monkeypatch.setattr(app, name, Logged)
    return log


def _run_scripted_exit(tmp_path, monkeypatch, script, combo=None, hold=0.6,
                       party=None, logs=None):
    """Run ``main()`` on a script of ``(seconds after start, key, pressed)`` and
    return what ``run_summary`` was handed, read at the moment of the handoff.

    ``party`` is ``(start, end)`` in seconds: the reward meter pays out then.
    ``logs`` collects ``(call, time)`` as the filter was told and the stats heard,
    and the two together as ``(who, call)``."""
    keys = "" if combo is None else f"combo = {list(combo)!r}"
    config = tmp_path / "scripted.toml"
    config.write_text(f"""
[audio]
mute = true
[escape]
summary_seconds = 1
hold_seconds = {hold}
{keys}
[display]
dev_window = [224, 128]
[scene]
world = "drawn"
[effects]
album = false
storybook = "off"
animal_art = "drawn"
""")
    for module, func in ((animal_art, "set_art_mode"), (animals, "prewarm"),
                         (critter, "set_pip_art"), (glow, "set_fx_style")):
        monkeypatch.setattr(module, func, lambda *a, **kw: None)
    monkeypatch.setattr(app, "_install_signal_handlers", lambda: None)
    monkeypatch.setattr(app, "_stop_requested", False)
    monkeypatch.setattr(pygame, "quit", lambda: None)
    monkeypatch.setenv("LILYPAD_ART_DIR", str(tmp_path))

    emitted = {}                                # first key-down of each key, as main saw it

    class Input:
        quit_requested = False

        def __init__(self):
            self.pending = list(script)
            self.held = set()
            self.began = None

        def start(self):
            pass

        def poll(self):
            now = time.monotonic()
            if self.began is None:
                self.began = now
            assert now - self.began < 20, "the scripted exit never happened"
            events = []
            if self.pending and now - self.began >= self.pending[0][0]:
                due = self.pending[0][0]        # one batch per frame
                while self.pending and self.pending[0][0] == due:
                    _, name, pressed = self.pending.pop(0)
                    (self.held.add if pressed else self.held.discard)(name)
                    events.append(KeyEvent(name, pressed, now))
                    if pressed:
                        emitted.setdefault(name, now)
            return events

        def held_keys(self):
            return frozenset(self.held)

        def stop(self):
            pass

    device = Input()
    monkeypatch.setattr(sdl_backend, "SdlInputBackend", lambda: device)
    fed = []

    class Recording(app.ComboFilter):
        def on_action(self, action, t):
            fed.append(action)
            super().on_action(action, t)

    monkeypatch.setattr(app, "ComboFilter", Recording)
    if party is not None:
        pending = [party]

        def since_start():
            return time.monotonic() - device.began

        def started(audio):
            return bool(pending and since_start() >= party[0] and pending.pop())

        monkeypatch.setattr(app.PlaygroundAudio, "consume_party_started", started)
        monkeypatch.setattr(app.PlaygroundAudio, "party_active",
                            property(lambda audio: not pending and since_start() < party[1]))
    if logs is not None:
        both = logs["both"] = []
        logs.update(told=_log_calls(monkeypatch, "ComboFilter", both),
                    heard=_log_calls(monkeypatch, "PlayStats", both))
    handed = []

    def observe(screen, stats, deadline, poll, **kwargs):
        handed.append(dict(
            presses=stats.presses, time_played=stats.time_played, sittings=stats.sittings,
            letters=stats.letters_found, animals=stats.animals_seen, parties=stats.parties,
            histogram=sum(stats.timeline(8).presses)))

    monkeypatch.setattr(app, "run_summary", observe)
    original_size = pygame.display.get_surface().get_size()
    try:
        assert app.main(["--dev", "--config", str(config)]) == 0
    finally:
        pygame.display.set_mode(original_size)
    assert len(handed) == 1 and not device.pending
    return handed[0], fed, emitted


def _press_combo(at, combo=("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE"), apart=0.05):
    return [(at + i * apart, name, True) for i, name in enumerate(combo)]


@pytest.mark.parametrize("apart", [0.05, 0.2])
def test_exiting_an_untouched_keyboard_hands_over_no_play(tmp_path, monkeypatch, apart):
    got, fed, _ = _run_scripted_exit(tmp_path, monkeypatch, _press_combo(0.05, apart=apart))
    assert "hold_start" in {a.kind for a in fed}          # the gesture did reach the filter
    assert got == dict(presses=0, time_played=0.0, sittings=0, letters=frozenset(),
                       animals=frozenset(), parties=0, histogram=0.0)


def test_exit_after_real_play_reports_exactly_the_real_presses(tmp_path, monkeypatch):
    script = [
        (0.05, "G", True), (0.10, "G", False),
        (0.20, "LEFTSHIFT", True), (0.25, "LEFTSHIFT", False),   # the child taps Shift
        (0.35, "5", True), (0.40, "5", False),
    ] + _press_combo(0.5)
    got, _, at = _run_scripted_exit(tmp_path, monkeypatch, script)
    assert got["presses"] == 3 and got["histogram"] == pytest.approx(3)
    assert got["letters"] == {"G"} and got["sittings"] == 1
    # G to the 5 key and no further (main stamps a frame's actions just before polling).
    assert got["time_played"] == pytest.approx(at["5"] - at["G"], abs=.1)


def test_a_letter_key_combo_leaves_no_animal_behind_in_the_app(tmp_path, monkeypatch):
    # G and L each summon an animal the moment they go down. The app must hand
    # those to the filter too, or the exit gesture puts two animals on the card.
    offered = []
    real = app.ComboFilter.on_animal

    def spy(self, name, t):
        offered.append(name)
        real(self, name, t)

    monkeypatch.setattr(app.ComboFilter, "on_animal", spy)
    got, _, _ = _run_scripted_exit(tmp_path, monkeypatch,
                                   _press_combo(0.05, combo=("G", "L")), combo=("G", "L"))
    assert len(offered) == 2                    # the animals did appear
    assert got == dict(presses=0, time_played=0.0, sittings=0, letters=frozenset(),
                       animals=frozenset(), parties=0, histogram=0.0)


def test_a_shift_tapped_just_before_the_exit_is_still_the_childs(tmp_path, monkeypatch):
    # Nothing else is pressed after the tap: the per-frame settle() counts it, long
    # before the exit decides what is left.
    script = [
        (0.05, "G", True), (0.10, "G", False),
        (0.20, "LEFTSHIFT", True), (0.25, "LEFTSHIFT", False),
    ] + _press_combo(0.4)
    logs = {}
    got, _, _ = _run_scripted_exit(tmp_path, monkeypatch, script, logs=logs)
    assert got["presses"] == 2 and got["histogram"] == pytest.approx(2)
    both = logs["both"]
    assert both.index(("PlayStats", "LEFTSHIFT")) < both.index(("ComboFilter", "RIGHTSHIFT"))


def _folded(log):
    """The log with each run of party frames cut down to its last one."""
    return [entry for entry, after in zip(log, log[1:] + [("", 0)])
            if not entry[0] == after[0] == "watching"]


def test_a_party_under_a_held_combo_key_reaches_the_stats_in_order(tmp_path, monkeypatch):
    script = [
        (0.05, "G", True), (0.10, "G", False),
        (0.20, "BACKSPACE", True), (1.10, "BACKSPACE", False),   # the child leans on it
    ] + _press_combo(1.3)
    logs = {}
    got, _, _ = _run_scripted_exit(tmp_path, monkeypatch, script, party=(0.4, 0.9), logs=logs)
    told, heard = logs["told"], logs["heard"]
    names = [name for name, _ in told]
    assert names.count("party") == 1 and names.count("watching") > 2     # both went to the filter
    assert names.index("G") < names.index("BACKSPACE") < names.index("party")
    assert [t for _, t in heard] == sorted(t for _, t in heard)
    # Everything before the parent's own keys, in the order it happened, and nothing after.
    assert _folded(heard) == _folded(told[:names.index("LEFTSHIFT")])
    assert got["presses"] == 2 and got["parties"] == 1 and got["sittings"] == 1


def test_what_the_child_does_during_the_parents_hold_is_counted_at_the_exit(tmp_path, monkeypatch):
    script = _press_combo(0.05) + [(0.35, "G", True), (0.40, "G", False)]
    logs = {}
    got, _, _ = _run_scripted_exit(tmp_path, monkeypatch, script, party=(0.5, 9.0), hold=1.0, logs=logs)
    childs = [entry for entry in logs["told"] if entry[0] not in ("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE")]
    assert _folded(logs["heard"]) == _folded(childs)
    assert {name for name, _ in childs} == {"G", "giraffe", "party", "watching"}
    assert got["presses"] == 1 and got["histogram"] == pytest.approx(1)
    assert got["letters"] == {"G"} and got["animals"] == {"giraffe"} and got["parties"] == 1
