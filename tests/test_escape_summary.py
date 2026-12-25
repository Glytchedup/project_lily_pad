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

def _run_scripted_exit(tmp_path, monkeypatch, script, combo=None, hold=0.6):
    """Run ``main()`` on a script of ``(seconds after start, key, pressed)`` and
    return what ``run_summary`` was handed, read at the moment of the handoff."""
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
    handed = []

    def observe(screen, stats, deadline, poll, **kwargs):
        handed.append(dict(
            presses=stats.presses, time_played=stats.time_played, sittings=stats.sittings,
            letters=stats.letters_found, animals=stats.animals_seen,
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
                       animals=frozenset(), histogram=0.0)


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
                       animals=frozenset(), histogram=0.0)


def test_a_shift_tapped_just_before_the_exit_is_still_the_childs(tmp_path, monkeypatch):
    # Nothing else is pressed after the tap, so only the per-frame settle() can
    # count it: without that call the tap leaves with the parent's gesture.
    script = [
        (0.05, "G", True), (0.10, "G", False),
        (0.20, "LEFTSHIFT", True), (0.25, "LEFTSHIFT", False),
    ] + _press_combo(0.4)
    got, _, _ = _run_scripted_exit(tmp_path, monkeypatch, script)
    assert got["presses"] == 2 and got["histogram"] == pytest.approx(2)
