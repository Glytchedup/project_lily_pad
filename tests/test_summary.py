"""The exit-path summary card: must always come back, quickly, and never raise."""

import time

import pygame
import pytest

from lilypad import summary
from lilypad.effects import album, animal_art
from lilypad.input.mapper import classify
from lilypad.stats import PlayStats

SIZE = (480, 270)


class FakeClock:
    """A clock the test moves: ``sleep`` advances it, ``tick`` optionally per call."""

    def __init__(self, start=1000.0, tick=0.0):
        self.t, self.tick, self.calls = start, tick, 0

    def __call__(self):
        self.calls += 1
        self.t += self.tick
        return self.t

    def sleep(self, seconds):
        self.t += seconds


@pytest.fixture(autouse=True)
def drawn_art(monkeypatch):
    previous = animal_art._art_mode
    animal_art.set_art_mode("drawn")
    flips = []
    monkeypatch.setattr(pygame.display, "flip", lambda: flips.append(1))
    yield flips
    animal_art.set_art_mode(previous)


@pytest.fixture
def screen():
    return pygame.Surface(SIZE)


def busy_stats():
    s = PlayStats()
    for i, ch in enumerate("abcdefghijklmnopq"):
        s.on_action(classify(ch), i * 10.0)
    s.on_animal("lion", 5.0)
    s.on_animal("lion", 6.0)
    s.on_animal("owl", 7.0)
    s.on_party(8.0)
    return s


def call(screen, stats, clock, deadline_in=8.0, poll=lambda: False, **kw):
    return summary.run_summary(screen, stats, clock.t + deadline_in, poll, clock,
                               sleep=clock.sleep, **kw)


def test_returns_at_the_deadline_and_never_later_than_half_a_second_after(screen, drawn_art):
    clock = FakeClock()
    deadline = clock.t + 8.0
    summary.run_summary(screen, busy_stats(), deadline, lambda: False, clock, sleep=clock.sleep)
    assert deadline <= clock.t <= deadline + 0.5
    assert len(drawn_art) >= 8 * summary.FPS * 0.9          # it really showed the card


def test_overshoot_stays_bounded_when_every_clock_read_costs_time(screen):
    clock = FakeClock(tick=0.03)                             # slow machine: each call burns 30 ms
    deadline = clock.t + 3.0
    summary.run_summary(screen, busy_stats(), deadline, lambda: False, clock, sleep=clock.sleep)
    assert deadline <= clock.t <= deadline + 0.5


def test_already_past_deadline_returns_without_drawing(screen, drawn_art):
    clock = FakeClock()
    summary.run_summary(screen, busy_stats(), clock.t - 1, lambda: False, clock, sleep=clock.sleep)
    assert drawn_art == [] and clock.t == 1000.0


def test_quit_flag_returns_within_one_frame(screen, drawn_art):
    clock = FakeClock()
    polls = []

    def poll():
        polls.append(clock.t)
        return clock.t >= 1000.0 + 1.0                      # SIGTERM arrives 1 s in

    call(screen, busy_stats(), clock, poll=poll)
    assert 1001.0 <= clock.t <= 1001.0 + 1 / summary.FPS + 1e-6
    assert polls[-1] >= 1001.0          # it stopped on the first poll that said so


def test_quit_flag_already_set_never_draws(screen, drawn_art):
    clock = FakeClock()
    call(screen, busy_stats(), clock, poll=lambda: True)
    assert drawn_art == [] and clock.t == 1000.0


def test_quit_during_setup_abandons_the_build(screen, drawn_art, monkeypatch):
    clock = FakeClock()
    flag = {"n": 0}

    def poll():
        flag["n"] += 1
        return flag["n"] > 3                                 # flips true while portraits build

    built = []
    real = album.portrait
    monkeypatch.setattr(album, "portrait", lambda *a, **k: built.append(a[0]) or real(*a, **k))
    call(screen, busy_stats(), clock, poll=poll)
    assert drawn_art == [] and len(built) <= 3               # it stopped at once, not after 27


def test_each_frame_polls_so_the_input_grab_is_kept_alive(screen):
    clock = FakeClock()
    polls = []
    call(screen, busy_stats(), clock, poll=lambda: polls.append(1) or False)
    assert len(polls) >= 8 * summary.FPS * 0.9


def test_keys_are_ignored_poll_is_a_quit_flag_not_an_event_list(screen):
    """INT2 must pass a bool wrapper; an empty event list is falsy, a falsy flag keeps going."""
    clock = FakeClock()
    call(screen, busy_stats(), clock, deadline_in=2.0, poll=lambda: [])
    assert clock.t >= 1002.0


class Boom(Exception):
    pass


def test_exception_in_stats_still_returns_promptly(screen):
    class BadStats(PlayStats):
        @property
        def letters_found(self):
            raise Boom("stats exploded")

    clock = FakeClock()
    call(screen, BadStats(), clock)                          # must not raise
    assert clock.t - 1000.0 <= 0.5


def test_exception_from_poll_still_returns(screen):
    clock = FakeClock()

    def poll():
        raise Boom("grab died")

    call(screen, busy_stats(), clock, poll=poll)
    assert clock.t - 1000.0 <= 0.5


def test_exception_from_flip_returns_without_raising(screen, monkeypatch, drawn_art):
    def flip():
        raise pygame.error("display lost")

    monkeypatch.setattr(pygame.display, "flip", flip)
    clock = FakeClock()
    call(screen, busy_stats(), clock)
    assert clock.t - 1000.0 <= 0.5


def test_exception_from_the_screen_returns(monkeypatch):
    class DeadScreen:
        def get_size(self):
            raise pygame.error("no surface")

    clock = FakeClock()
    call(DeadScreen(), busy_stats(), clock)
    assert clock.t - 1000.0 <= 0.5


def test_none_stats_is_survivable(screen):
    clock = FakeClock()
    call(screen, None, clock)
    assert clock.t - 1000.0 <= 0.5


def test_a_stalled_clock_cannot_hold_the_exit_forever(screen, drawn_art):
    frozen = lambda: 1000.0                                  # noqa: E731
    summary.run_summary(screen, busy_stats(), 1008.0, lambda: False, frozen,
                        sleep=lambda s: None)
    assert len(drawn_art) <= 8 * summary.FPS * 2 + 30


def test_real_clock_run_is_bounded(screen):
    t0 = time.monotonic()
    summary.run_summary(screen, busy_stats(), t0 + 0.4, lambda: False)
    assert time.monotonic() - t0 <= 0.4 + 0.5


def test_zero_stats_still_render(screen, drawn_art):
    card = summary.render_card(SIZE, PlayStats())
    assert card.get_size() == SIZE
    clock = FakeClock()
    call(screen, PlayStats(), clock, deadline_in=1.0)
    assert len(drawn_art) > 10


def test_card_has_the_bright_and_dim_grid(screen):
    stats = PlayStats()
    stats.on_action(classify("a"), 0)
    lit = summary.render_card(SIZE, stats)
    empty = summary.render_card(SIZE, PlayStats())
    assert pygame.image.tobytes(lit, "RGB") != pygame.image.tobytes(empty, "RGB")


def test_missing_card_background_is_fine(tmp_path):
    folder = tmp_path / "album"
    folder.mkdir()
    (folder / "manifest.toml").write_text('schema = 1\ncard = "card.jpg"\n', encoding="utf-8")
    card = summary.render_card(SIZE, busy_stats(), root=tmp_path)    # card.jpg does not exist
    assert card.get_size() == SIZE


def test_painted_card_background_is_used_when_present(tmp_path):
    folder = tmp_path / "album"
    folder.mkdir()
    image = pygame.Surface((32, 18))
    image.fill((12, 200, 44))
    pygame.image.save(image, folder / "card.png")
    (folder / "manifest.toml").write_text('schema = 1\ncard = "card.png"\n', encoding="utf-8")
    card = summary.render_card(SIZE, busy_stats(), root=tmp_path)
    assert card.get_at((2, 2))[:3] == (12, 200, 44)


def test_unreadable_card_background_falls_back_to_the_gradient(tmp_path):
    folder = tmp_path / "album"
    folder.mkdir()
    (folder / "card.jpg").write_bytes(b"junk")
    (folder / "manifest.toml").write_text('schema = 1\ncard = "card.jpg"\n', encoding="utf-8")
    card = summary.render_card(SIZE, busy_stats(), root=tmp_path)
    assert card.get_at((2, 2))[:3] != (0, 0, 0)


def test_renders_at_odd_sizes():
    for size in ((320, 240), (1280, 720), (800, 1000)):
        assert summary.render_card(size, busy_stats()).get_size() == size


def test_halting_mid_build_returns_none():
    assert summary.render_card(SIZE, busy_stats(), halt=lambda: True) is None


@pytest.mark.parametrize("seconds,text", [
    (0, "0 min"), (-5, "0 min"), (float("nan"), "0 min"), (30, "<1 min"), (60, "1 min"),
    (2520, "42 min"), (3600, "1 h 00 min"), (3900, "1 h 05 min"),
])
def test_duration_wording(seconds, text):
    assert summary.format_duration(seconds) == text


def test_animal_names_read_well():
    assert summary.animal_title("trex") == "T. rex"
    assert summary.animal_title("xrayfish") == "X-ray fish"
    assert summary.animal_title("giraffe") == "Giraffe"


def test_summary_never_writes_files(screen, monkeypatch, tmp_path):
    import builtins
    real_open = builtins.open

    def guarded(file, mode="r", *a, **k):
        if any(c in mode for c in "wax+"):
            raise AssertionError(f"summary opened {file!r} for writing")
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", guarded)
    clock = FakeClock()
    call(screen, busy_stats(), clock, deadline_in=1.0)


# --- the staged entrance ------------------------------------------------------

def pixels(surface):
    return pygame.image.tobytes(surface, "RGB")


def staged_build(size=SIZE):
    """A base and three layers with known colours, timings and motions."""
    base = pygame.Surface(size)
    base.fill((10, 20, 40))

    def layer(name, colour, rect, start, duration, **kw):
        surface = pygame.Surface(rect[2:], pygame.SRCALPHA)
        surface.fill(colour)
        return summary.Layer(name, surface, rect[:2], start, duration, **kw)

    return summary.CardBuild(base, (
        layer("hero", (250, 250, 250, 255), (20, 20, 100, 40), 0.1, 0.4, rise=8),
        layer("ribbon", (250, 200, 0, 255), (20, 100, 400, 40), 0.4, 0.5, wipe=True),
        layer("letters", (0, 200, 250, 255), (20, 200, 400, 40), 0.8, 0.4, slide=12),
    ))


def frames_of(build, monkeypatch, screen, deadline_in=8.0, fps=summary.FPS):
    """Run the card on a fake clock; return [(seconds since the first frame, pixels)]."""
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: build)
    clock = FakeClock()
    seen = []
    monkeypatch.setattr(pygame.display, "flip", lambda: seen.append((clock.t, pixels(screen))))
    summary.run_summary(screen, None, clock.t + deadline_in, lambda: False, clock,
                        sleep=clock.sleep, fps=fps)
    first = seen[0][0]
    return [(t - first, image) for t, image in seen]


def at(frames, seconds):
    return min(frames, key=lambda f: abs(f[0] - seconds))[1]


def test_the_entrance_settles_on_exactly_the_static_card(screen, monkeypatch):
    build = staged_build()
    frames = frames_of(build, monkeypatch, screen)
    final = pixels(build.final())
    settled = [image for t, image in frames if summary.ENTRANCE_SECONDS + 0.05 <= t <= 7.5]
    assert len(settled) > 100 and all(image == final for image in settled)


def test_the_card_comes_up_from_black_and_goes_back_to_it(screen, monkeypatch):
    frames = frames_of(staged_build(), monkeypatch, screen)
    assert frames[0][1] == bytes(len(frames[0][1]))          # first frame: lights down
    rising = pygame.image.frombytes(at(frames, summary.FADE_IN / 2), SIZE, "RGB").get_at((470, 10))
    assert (0, 0, 0) < rising[:3] < (10, 20, 40)             # then the page comes up gradually
    assert pygame.image.frombytes(at(frames, summary.FADE_IN + 0.1), SIZE, "RGB").get_at((470, 10))[:3] \
        == (10, 20, 40)
    last = pygame.image.frombytes(frames[-1][1], SIZE, "RGB")
    assert max(last.get_at((300, 120))[:3]) < 60             # nearly out by the deadline


def test_layers_arrive_in_their_own_time(screen, monkeypatch):
    frames = frames_of(staged_build(), monkeypatch, screen)

    def colour(seconds, xy):
        return pygame.image.frombytes(at(frames, seconds), SIZE, "RGB").get_at(xy)[:3]

    page = (10, 20, 40)
    assert colour(0.38, (60, 120)) == page                   # ribbon not started
    assert colour(0.6, (25, 120)) == (250, 200, 0)           # its left end has been wiped in
    assert colour(0.6, (410, 120)) == page                   # its right end has not
    assert colour(1.0, (410, 120)) == (250, 200, 0)
    assert colour(0.7, (60, 220)) == page                    # letters wait for the ribbon
    assert colour(1.3, (60, 220)) == (0, 200, 250)
    rising = colour(0.25, (60, 40))                          # hero: part-way in, not yet solid
    assert page < rising < (250, 250, 250)


def test_a_moving_layer_travels_to_its_resting_place(screen, monkeypatch):
    frames = frames_of(staged_build(), monkeypatch, screen)
    early = pygame.image.frombytes(at(frames, 0.14), SIZE, "RGB")
    # The hero rests at y 20..59 and rises 8 px into place, so early on its
    # bottom edge is still below where it will stop.
    assert early.get_at((60, 63))[:3] != (10, 20, 40)
    done = pygame.image.frombytes(at(frames, 2.0), SIZE, "RGB")
    assert done.get_at((60, 63))[:3] == (10, 20, 40) and done.get_at((60, 59))[:3] == (250, 250, 250)


@pytest.mark.parametrize("seconds", [0.3, 1.0, 2.5])
def test_a_short_card_skips_the_staging_and_shows_everything(screen, monkeypatch, seconds):
    assert seconds < summary.STAGED_MIN
    build = staged_build()
    frames = frames_of(build, monkeypatch, screen, deadline_in=seconds)
    lit = [pygame.image.frombytes(image, SIZE, "RGB") for _, image in frames[1:-1]]
    assert lit
    for frame in lit:                                        # every layer is there in every frame
        page = frame.get_at((470, 10))[:3]
        if page != (0, 0, 0):
            assert all(frame.get_at(xy)[:3] != page for xy in ((60, 40), (410, 120), (410, 220)))
    brightest = max(lit, key=lambda f: sum(f.get_at((410, 220))[:3]))
    if seconds >= summary.FADE_IN + summary.FADE_OUT + 0.2:
        assert pixels(brightest) == pixels(build.final())


def test_untrustworthy_layer_timing_cannot_leave_the_card_incomplete(screen, monkeypatch):
    base = pygame.Surface(SIZE)
    block = pygame.Surface((40, 40), pygame.SRCALPHA)
    block.fill((255, 255, 255, 255))
    nan = float("nan")
    build = summary.CardBuild(base, (
        summary.Layer("late", block, (0, 0), 999.0, 5.0),
        summary.Layer("never", block, (50, 0), 0.5, float("inf")),
        summary.Layer("zero", block, (100, 0), 0.2, 0.0),
        summary.Layer("negative", block, (150, 0), -3.0, -1.0),
        summary.Layer("nan", block, (200, 0), nan, nan, wipe=True),
    ))
    frames = frames_of(build, monkeypatch, screen)
    assert at(frames, summary.ENTRANCE_SECONDS + 0.1) == pixels(build.final())


def test_layers_keep_their_draw_order_when_a_later_one_finishes_first(screen, monkeypatch):
    base = pygame.Surface(SIZE)
    under = pygame.Surface((80, 80), pygame.SRCALPHA)
    under.fill((200, 0, 0, 255))
    over = pygame.Surface((80, 80), pygame.SRCALPHA)
    over.fill((0, 0, 200, 255))
    build = summary.CardBuild(base, (
        summary.Layer("under", under, (0, 0), 0.0, 1.2),     # still arriving ...
        summary.Layer("over", over, (40, 40), 0.0, 0.2),     # ... when this one has landed
    ))
    frames = frames_of(build, monkeypatch, screen)
    for seconds in (0.5, 0.9, 1.3, 3.0):
        frame = pygame.image.frombytes(at(frames, seconds), SIZE, "RGB")
        assert frame.get_at((60, 60))[:3] == (0, 0, 200)     # the overlap always shows "over"


def test_the_build_is_not_drawn_on(screen, monkeypatch):
    build = staged_build()
    before = pixels(build.base), [pixels(layer.surface) for layer in build.layers]
    frames_of(build, monkeypatch, screen, deadline_in=3.0)
    assert (pixels(build.base), [pixels(layer.surface) for layer in build.layers]) == before
    assert all(layer.surface.get_alpha() in (None, 255) for layer in build.layers)


def test_a_layer_that_cannot_be_drawn_ends_the_card_not_the_exit(screen, monkeypatch):
    class Broken:
        def convert_alpha(self):
            raise pygame.error("no display")

        def copy(self):
            return self

        def get_width(self):
            raise Boom("layer exploded")

    build = summary.CardBuild(pygame.Surface(SIZE), (summary.Layer("bad", Broken(), (0, 0), 0.0, 0.5),))
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: build)
    clock = FakeClock()
    call(screen, busy_stats(), clock)                        # must not raise
    assert clock.t - 1000.0 <= 0.5


def test_a_slow_frame_is_not_padded_with_a_full_sleep(screen, monkeypatch):
    """The frame's own cost comes out of its sleep, so a slow device keeps pace."""
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: staged_build())
    clock = FakeClock()
    slept = []

    def flip():
        clock.t += 0.02                                      # composing and flipping cost 20 ms

    def sleep(seconds):
        slept.append(seconds)
        clock.sleep(seconds)

    monkeypatch.setattr(pygame.display, "flip", flip)
    summary.run_summary(screen, None, clock.t + 2.0, lambda: False, clock, sleep=sleep)
    assert slept and max(slept) <= 1 / summary.FPS - 0.02 + 1e-9


def test_staging_is_part_of_the_real_card(screen):
    """Whatever the shipped card builds, its layers obey the entrance contract."""
    build = summary.build_card(SIZE, busy_stats())
    assert build.base.get_size() == SIZE
    for layer in build.layers:
        assert layer.duration > 0 and layer.start >= 0
        assert layer.start + layer.duration <= summary.ENTRANCE_SECONDS + 1e-9
        assert layer.surface.get_flags() & pygame.SRCALPHA
        assert pygame.Rect(layer.pos, layer.surface.get_size()).colliderect(pygame.Rect((0, 0), SIZE))
    assert pixels(summary.render_card(SIZE, busy_stats())) == pixels(build.final())
