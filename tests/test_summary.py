"""The exit-path summary card: must always come back, quickly, and never raise."""

import gc
import logging
import time
import weakref

import pygame
import pytest

from lilypad import summary
from lilypad.effects import animal_art, playcard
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
    built = []
    real = playcard._creature
    monkeypatch.setattr(playcard, "_creature", lambda *a, **k: built.append(a[0]) or real(*a, **k))
    call(screen, busy_stats(), clock, poll=lambda: len(built) >= 2)   # quit while the pictures are made
    assert drawn_art == [] and len(built) == 2               # it stopped at once, not after 30 more


def test_each_frame_polls_so_the_input_grab_is_kept_alive(screen, monkeypatch):
    clock = FakeClock()
    events = []
    monkeypatch.setattr(pygame.display, "flip", lambda: events.append("flip"))
    call(screen, busy_stats(), clock, poll=lambda: events.append("poll") or False)
    assert events.count("flip") >= 8 * summary.FPS * 0.9
    between = "".join(e[0] for e in events).split("f")       # polls before each flip
    assert all("p" in gap for gap in between[:-1])            # never two flips without a poll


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

    attempts = []

    def guarded(file, mode="r", *a, **k):
        if any(c in mode for c in "wax+"):
            attempts.append(file)                            # run_summary would swallow a raise
            raise AssertionError(f"summary opened {file!r} for writing")
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", guarded)
    clock = FakeClock()
    flips = []
    monkeypatch.setattr(pygame.display, "flip", lambda: flips.append(1))
    call(screen, busy_stats(), clock, deadline_in=1.0)
    assert attempts == [] and len(flips) > 10                # it ran to the end, and wrote nothing


# --- the exit path's other bounds ---------------------------------------------

@pytest.mark.parametrize("deadline", [float("nan"), float("inf"), float("-inf")])
def test_a_deadline_that_is_not_a_time_shows_nothing(screen, drawn_art, deadline, monkeypatch, caplog):
    built = []
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: built.append(a))
    clock = FakeClock()
    summary.run_summary(screen, busy_stats(), deadline, lambda: False, clock, sleep=clock.sleep)
    assert drawn_art == [] and clock.t == 1000.0
    assert built == [] and "failed" not in caplog.text       # refused up front, not by accident


@pytest.mark.parametrize("fps", [0, -5, float("nan"), 10 ** 9])
def test_a_silly_frame_rate_is_survivable(screen, drawn_art, fps):
    clock = FakeClock()
    summary.run_summary(screen, busy_stats(), clock.t + 1.0, lambda: False, clock,
                        sleep=clock.sleep, fps=fps)
    assert 1001.0 <= clock.t <= 1001.5 and 1 <= len(drawn_art) <= summary.MAX_FPS + 30


def test_a_slow_poll_cannot_buy_another_frame_after_the_deadline(screen, drawn_art, monkeypatch):
    clock = FakeClock()
    calls, draws = [], []
    real = summary._Staging.draw
    monkeypatch.setattr(summary._Staging, "draw", lambda self, *a: draws.append(1) or real(self, *a))

    monkeypatch.setattr(summary, "build_card", lambda *a, **k: staged_build())

    def poll():
        calls.append((len(drawn_art), len(draws)))
        if len(calls) == 12:                                 # well into the frame loop
            clock.t += 30.0                                  # the grab took an age to drain
        return False

    call(screen, busy_stats(), clock, poll=poll)
    assert (len(drawn_art), len(draws)) == calls[11]         # nothing drawn or shown after that poll
    assert len(draws) >= 3


def test_a_slow_draw_does_not_also_flip_past_the_deadline(screen, drawn_art, monkeypatch):
    clock = FakeClock()
    real = summary._Staging.draw
    draws = []

    def draw(self, *args):
        draws.append(1)
        if len(draws) == 3:
            clock.t += 30.0
        return real(self, *args)

    monkeypatch.setattr(summary._Staging, "draw", draw)
    call(screen, busy_stats(), clock)
    assert len(drawn_art) == 2 and len(draws) == 3


def test_a_stalled_clock_costs_at_most_the_budget_and_a_grace_period(screen, drawn_art):
    asked = []
    summary.run_summary(screen, busy_stats(), 1008.0, lambda: False, lambda: 1000.0,
                        sleep=asked.append)
    assert 8.0 <= sum(asked) <= 8.0 + summary.STALL_GRACE + 1 / summary.FPS


def test_a_clock_that_runs_backwards_cannot_hold_the_exit(screen, drawn_art):
    state = {"t": 1000.0}

    def clock():
        state["t"] -= 0.5
        return state["t"]

    asked = []
    summary.run_summary(screen, busy_stats(), 1008.0, lambda: False, clock, sleep=asked.append)
    assert sum(asked) <= 9.0 + summary.STALL_GRACE


# --- the staged entrance ------------------------------------------------------

PAGE = (10, 20, 40)
WHITE, GOLD, CYAN = (250, 250, 250), (250, 200, 0), (0, 200, 250)


def pixels(surface):
    return pygame.image.tobytes(surface, "RGB")


def image(data, size=SIZE):
    return pygame.image.frombytes(data, size, "RGB")


def staged_build(size=SIZE):
    """A base and three layers that mix opaque, translucent and fully transparent
    pixels. The transparent ones carry a loud colour under their zero alpha, so a
    blit that stops blending shows up at once."""
    base = pygame.Surface(size)
    base.fill(PAGE)

    hero = pygame.Surface((100, 40), pygame.SRCALPHA)
    hero.fill((0, 255, 0, 0))
    hero.fill(WHITE + (255,), pygame.Rect(10, 10, 80, 20))
    ribbon = pygame.Surface((400, 40), pygame.SRCALPHA)
    ribbon.fill(GOLD + (255,))
    ribbon.fill(GOLD + (128,), pygame.Rect(0, 30, 400, 10))
    letters = pygame.Surface((400, 40), pygame.SRCALPHA)
    letters.fill((255, 0, 255, 0))
    letters.fill(CYAN + (100,), pygame.Rect(40, 0, 320, 40))
    letters.fill(CYAN + (255,), pygame.Rect(0, 0, 40, 40))
    letters.fill(CYAN + (255,), pygame.Rect(360, 0, 40, 40))
    return summary.CardBuild(base, (
        summary.Layer("hero", hero, (20, 20), 0.1, 0.4, rise=8),
        summary.Layer("ribbon", ribbon, (20, 100), 0.4, 0.5, wipe=True),
        summary.Layer("letters", letters, (20, 200), 0.8, 0.4, slide=12),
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
    return [(t - first, data) for t, data in seen]


def at(frames, seconds):
    return image(min(frames, key=lambda f: abs(f[0] - seconds))[1])


def test_the_entrance_settles_on_exactly_the_static_card(screen, monkeypatch):
    build = staged_build()
    frames = frames_of(build, monkeypatch, screen)
    final = build.final()
    assert final.get_at((22, 22))[:3] == PAGE                # sanity: transparent stays transparent
    assert final.get_at((60, 135))[:3] not in (PAGE, GOLD)   # and translucent stays translucent
    settled = [data for t, data in frames if summary.ENTRANCE_SECONDS + 0.05 <= t <= 7.5]
    assert len(settled) > 100 and all(data == pixels(final) for data in settled)


def test_a_settled_layer_keeps_its_transparency(screen, monkeypatch):
    """Fading a layer must leave it able to blend: restoring alpha with ``None``
    would paint its transparent pixels straight over the page."""
    frames = frames_of(staged_build(), monkeypatch, screen)
    for seconds in (0.55, 0.9, 1.25, 3.0):                   # hero at rest while others still move
        frame = at(frames, seconds)
        assert frame.get_at((22, 22))[:3] == PAGE            # its transparent border
        assert frame.get_at((60, 40))[:3] == WHITE           # its opaque middle
    assert at(frames, 1.3).get_at((24, 204))[:3] == CYAN
    assert at(frames, 1.3).get_at((200, 220))[:3] not in (PAGE, CYAN, (255, 0, 255))


def test_staging_bakes_every_layer_once_and_then_only_blits_the_page(screen):
    build = staged_build()
    staging = summary._Staging.prepare(build, staged=True)
    assert staging.baked == 0 and len(staging.layers) == 3
    staging.open(8.0, 1 / 30)
    for t in (0.0, 0.2, 0.45, 0.7, 0.95):
        staging.draw(screen, t, 8.0 - t)
        for layer in staging.layers[staging.baked:]:
            assert layer.surface.get_alpha() == 255          # blending left switched on
    staging.draw(screen, 1.21, 8.0 - 1.21)
    assert staging.baked == 3
    assert pixels(screen) == pixels(build.final()) == pixels(staging.page)
    # Once a layer is part of the page its own pixels are let go, and so is the
    # surface the moving frames were composed on: a held card keeps one page.
    assert all(layer.surface is None for layer in staging.layers)
    assert staging._scratch is None
    staging.draw(screen, 3.0, 5.0)
    assert pixels(screen) == pixels(build.final())


def test_the_card_comes_up_from_the_dark_and_goes_back_to_it(screen, monkeypatch):
    frames = frames_of(staged_build(), monkeypatch, screen)
    corner = (470, 10)
    first = at(frames, 0.0).get_at(corner)[:3]
    assert (0, 0, 0) < first < (5, 10, 20)                   # first frame: one step up from black
    rising = at(frames, summary.FADE_IN / 2).get_at(corner)[:3]
    assert first < rising < PAGE                             # then the page comes up gradually
    assert at(frames, summary.FADE_IN + 0.1).get_at(corner)[:3] == PAGE
    assert at(frames, 7.5).get_at(corner)[:3] == PAGE        # holds
    fading = at(frames, 8.0 - summary.FADE_OUT / 2).get_at(corner)[:3]
    assert (0, 0, 0) < fading < PAGE
    assert max(image(frames[-1][1]).get_at((300, 120))[:3]) < 60    # nearly out by the deadline


def test_layers_arrive_in_their_own_time(screen, monkeypatch):
    frames = frames_of(staged_build(), monkeypatch, screen)

    def colour(seconds, xy):
        return at(frames, seconds).get_at(xy)[:3]

    assert colour(0.38, (60, 120)) == PAGE                   # ribbon not started
    assert colour(0.6, (25, 120)) == GOLD                    # its left end has been wiped in
    assert colour(0.6, (410, 120)) == PAGE                   # its right end has not
    assert colour(1.0, (410, 120)) == GOLD
    assert colour(0.7, (30, 220)) == PAGE                    # letters wait for the ribbon
    assert colour(1.3, (30, 220)) == CYAN
    # Part-way in, a fading layer is neither absent nor solid. The page is fully
    # up by now, so this is the layer's own fade and nothing else.
    arriving = colour(0.9, (50, 220))
    assert colour(0.9, (470, 10)) == PAGE and arriving not in (PAGE, CYAN)
    assert PAGE[2] < arriving[2] < CYAN[2]


def test_a_moving_layer_travels_to_its_resting_place(screen, monkeypatch):
    frames = frames_of(staged_build(), monkeypatch, screen)
    # The hero's solid block rests at y 30..49 and rises 8 px into place, so early
    # on its bottom edge is still below where it will stop. Compare with the
    # page in the same frame: the fade-in alone must not satisfy this.
    early = at(frames, 0.14)
    assert early.get_at((60, 53))[:3] != early.get_at((470, 10))[:3]
    assert early.get_at((60, 31))[:3] == early.get_at((470, 10))[:3]    # and its top has not arrived
    done = at(frames, 2.0)
    assert done.get_at((60, 53))[:3] == PAGE and done.get_at((60, 49))[:3] == WHITE
    assert done.get_at((60, 31))[:3] == WHITE
    # The letters slide in from the right: their solid left block starts to the right of x 20.
    sliding = at(frames, 0.87)
    assert sliding.get_at((21, 220))[:3] == PAGE and sliding.get_at((62, 220))[:3] != PAGE
    assert done.get_at((21, 220))[:3] == CYAN


@pytest.mark.parametrize("seconds", [0.14, 0.3, 1.0, 2.5])
def test_a_short_card_skips_the_staging_and_is_never_all_dark(screen, monkeypatch, seconds):
    assert seconds < summary.STAGED_MIN
    build = staged_build()
    frames = [image(data) for _, data in frames_of(build, monkeypatch, screen, deadline_in=seconds)]
    for frame in frames:                                     # every layer is there in every lit frame
        page = frame.get_at((470, 10))[:3]
        if page != (0, 0, 0):
            assert all(frame.get_at(xy)[:3] != page for xy in ((60, 40), (410, 120), (410, 220)))
    brightest = max(frames, key=lambda f: sum(f.get_at((410, 220))[:3]))
    assert sum(brightest.get_at((410, 220))[:3]) >= 0.8 * sum(CYAN)     # it was really shown
    if seconds >= 1.0:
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
    assert pixels(at(frames, summary.ENTRANCE_SECONDS + 0.1)) == pixels(build.final())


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
        assert at(frames, seconds).get_at((60, 60))[:3] == (0, 0, 200)     # the overlap shows "over"


def test_an_instant_layer_appears_on_the_frame_it_is_due(screen):
    base = pygame.Surface(SIZE)
    under = pygame.Surface((80, 80), pygame.SRCALPHA)
    under.fill((200, 0, 0, 255))
    instant = pygame.Surface((80, 80), pygame.SRCALPHA)
    instant.fill((0, 0, 200, 255))
    staging = summary._Staging.prepare(summary.CardBuild(base, (
        summary.Layer("under", under, (0, 0), 0.0, 1.2),
        summary.Layer("instant", instant, (40, 40), 0.5, 0.0),
    )), staged=True)
    staging.open(8.0, 0.0)
    staging.draw(screen, 0.49, 7.0)
    assert screen.get_at((100, 100))[:3] == (0, 0, 0)
    staging.draw(screen, 0.5, 7.0)                           # exactly on time, behind a moving layer
    assert screen.get_at((100, 100))[:3] == (0, 0, 200)


def test_the_build_is_not_drawn_on(screen, monkeypatch):
    build = staged_build()
    surfaces = [build.base, *(layer.surface for layer in build.layers)]
    before = [pygame.image.tobytes(s, "RGBA") for s in surfaces], [s.get_alpha() for s in surfaces]
    frames_of(build, monkeypatch, screen, deadline_in=4.0)
    frames_of(build, monkeypatch, screen, deadline_in=1.0)   # the unstaged path as well
    assert ([pygame.image.tobytes(s, "RGBA") for s in surfaces], [s.get_alpha() for s in surfaces]) == before


def test_a_layer_that_cannot_be_drawn_ends_the_card_not_the_exit(screen, monkeypatch, caplog):
    class Broken(pygame.Surface):
        def set_alpha(self, *args):
            raise Boom("layer exploded")

    bad = Broken((40, 40), pygame.SRCALPHA)
    monkeypatch.setattr(summary, "_display_format", lambda surface, *, alpha: surface)
    build = summary.CardBuild(pygame.Surface(SIZE), (summary.Layer("bad", bad, (0, 0), 0.0, 0.5),))
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: build)
    clock = FakeClock()
    call(screen, busy_stats(), clock)                        # must not raise
    assert clock.t - 1000.0 <= 0.5
    assert "layer exploded" in caplog.text                   # and it failed where we meant it to


def test_quit_while_preparing_the_layers_stops_before_the_rest(screen, drawn_art, monkeypatch):
    block = pygame.Surface((8, 8), pygame.SRCALPHA)
    build = summary.CardBuild(pygame.Surface(SIZE), tuple(
        summary.Layer(f"layer{i}", block, (i * 10, 0), 0.0, 0.5) for i in range(8)))
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: build)
    made = []
    real = summary._Arrival

    def arrival(layer):
        made.append(layer.name)
        return real(layer)

    monkeypatch.setattr(summary, "_Arrival", arrival)
    polls = []
    clock = FakeClock()
    call(screen, None, clock, poll=lambda: polls.append(1) or len(polls) >= 5)
    assert drawn_art == [] and 1 <= len(made) <= 3


def test_quit_while_flattening_a_short_card_stops_before_the_rest(screen, drawn_art, monkeypatch):
    blits = []

    class Counting(pygame.Surface):
        def blit(self, *args, **kwargs):
            blits.append(1)
            return super().blit(*args, **kwargs)

    block = pygame.Surface((8, 8), pygame.SRCALPHA)
    build = summary.CardBuild(Counting(SIZE), tuple(
        summary.Layer(f"layer{i}", block, (i * 10, 0), 0.0, 0.5) for i in range(8)))
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: build)
    monkeypatch.setattr(summary, "_display_format", lambda surface, *, alpha: surface)
    polls = []
    clock = FakeClock()
    call(screen, None, clock, deadline_in=1.0, poll=lambda: polls.append(1) or len(polls) >= 5)
    assert drawn_art == [] and 1 <= len(blits) <= 3


@pytest.mark.parametrize("deadline_in", [1.0, 4.0])          # unstaged and staged
def test_a_slow_frame_is_not_padded_with_a_full_sleep(screen, monkeypatch, deadline_in):
    """The frame's own cost comes out of its sleep, so a slow device keeps pace."""
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: staged_build())
    clock = FakeClock()
    slept, flips = [], []

    def flip():
        flips.append(clock.t)
        clock.t += 0.02                                      # composing and flipping cost 20 ms

    def sleep(seconds):
        slept.append(seconds)
        clock.sleep(seconds)

    monkeypatch.setattr(pygame.display, "flip", flip)
    summary.run_summary(screen, None, clock.t + deadline_in, lambda: False, clock, sleep=sleep)
    frame = 1 / summary.FPS
    assert all(pause == pytest.approx(frame - 0.02) for pause in slept[:-1])
    assert len(flips) >= deadline_in * summary.FPS * 0.9     # so the frame rate held
    gaps = [b - a for a, b in zip(flips, flips[1:])]
    assert max(gaps) == pytest.approx(frame)


def test_staging_is_part_of_the_real_card(screen):
    """Whatever the shipped card builds, its layers obey the entrance contract
    and the app's own staging settles on the static card."""
    build = summary.build_card(SIZE, busy_stats())
    assert build.base.get_size() == SIZE
    for layer in build.layers:
        assert layer.duration > 0 and layer.start >= 0
        assert layer.start + layer.duration <= summary.ENTRANCE_SECONDS + 1e-9
        assert layer.surface.get_flags() & pygame.SRCALPHA
        assert pygame.Rect(layer.pos, layer.surface.get_size()).colliderect(pygame.Rect((0, 0), SIZE))
    assert pixels(summary.render_card(SIZE, busy_stats())) == pixels(build.final())
    staging = summary._Staging.prepare(build, staged=True)
    staging.open(8.0, 1 / 30)
    for t in (0.0, 0.3, 0.6, 0.9, summary.ENTRANCE_SECONDS):
        staging.draw(screen, t, 8.0 - t)
    assert staging.baked == len(build.layers)
    assert pixels(screen) == pixels(build.final())


# --- a poll that cannot answer, and the latch ---------------------------------

def errors(caplog):
    return [r for r in caplog.records if r.levelno >= logging.ERROR]


def one_poll_error(caplog):
    records = errors(caplog)
    assert len(records) == 1, [r.getMessage() for r in records]
    assert "poll" in records[0].getMessage() and records[0].exc_info[0] is Boom


def test_a_poll_that_fails_at_once_builds_and_draws_nothing(screen, drawn_art, monkeypatch, caplog):
    built, polls = [], []
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: built.append(1) or staged_build())

    def poll():
        polls.append(1)
        raise Boom("grab died")

    clock = FakeClock()
    assert call(screen, busy_stats(), clock, poll=poll) is None
    assert built == [] and drawn_art == [] and len(polls) == 1 and clock.t == 1000.0
    one_poll_error(caplog)


def test_a_poll_that_fails_during_the_build_stops_the_build(screen, drawn_art, monkeypatch, caplog):
    pictures, late, results = [], [], []
    real_creature, real_build = playcard._creature, summary.build_card
    monkeypatch.setattr(playcard, "_creature",
                        lambda *a, **k: pictures.append(a[0]) or real_creature(*a, **k))
    monkeypatch.setattr(summary, "build_card",
                        lambda *a: results.append(real_build(*a)) or results[-1])

    def poll():
        if pictures:
            late.append(1)
            raise Boom("grab died mid-build")
        return False

    clock = FakeClock()
    call(screen, busy_stats(), clock, poll=poll)
    assert results == [None]                     # the build gave up ...
    assert len(pictures) == 1 and len(late) == 1  # ... at the next check, and never asked again
    assert drawn_art == [] and clock.t == 1000.0
    one_poll_error(caplog)


@pytest.mark.parametrize("deadline_in,nth", [(8.0, 1), (8.0, 7), (8.0, 90), (1.0, 7)])
def test_a_poll_that_fails_on_a_frame_ends_the_card_right_there(screen, drawn_art, monkeypatch,
                                                                caplog, deadline_in, nth):
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: staged_build())
    in_loop, draws, after = [], [], []
    real_draw, real_prepare = summary._Staging.draw, summary._Staging.prepare
    monkeypatch.setattr(summary._Staging, "draw",
                        lambda self, *a: draws.append(1) or real_draw(self, *a))
    monkeypatch.setattr(summary._Staging, "prepare",
                        lambda *a: (real_prepare(*a), in_loop.append(0))[0])
    clock = FakeClock()
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock.sleep(seconds)

    def poll():
        if not in_loop:
            return False
        assert not after, "polled again after it had failed"
        in_loop[0] += 1
        if in_loop[0] == nth:
            after.append((len(draws), len(drawn_art), len(slept), clock.t))
            raise Boom("grab died")
        return False

    summary.run_summary(screen, None, clock.t + deadline_in, poll, clock, sleep=sleep)
    assert after == [(len(draws), len(drawn_art), len(slept), clock.t)]
    assert len(draws) == len(drawn_art) == nth - 1
    one_poll_error(caplog)


@pytest.mark.parametrize("cause", ["truthy", "failed", "deadline"])
def test_once_halt_has_said_stop_poll_is_never_asked_again(screen, drawn_art, monkeypatch, cause):
    """The build here carries on regardless and hands back a card: a stop that was
    said once must still hold, even though poll (or the clock) has changed its mind."""
    clock = FakeClock()
    state = {"stop": False}
    polls, answers = [], []

    def poll():
        polls.append(1)
        if not state.pop("stop", False):
            return False
        if cause == "failed":
            raise Boom("once")
        return True

    def build(size, stats, root, halt):
        start = clock.t
        answers.append(halt())
        if cause == "deadline":
            clock.t = start + 60.0
        else:
            state["stop"] = True
        answers.append(halt())
        asked = len(polls)
        clock.t = start                          # even a clock stepped back cannot reopen it
        answers.extend(halt() for _ in range(4))
        assert len(polls) == asked
        return staged_build()

    monkeypatch.setattr(summary, "build_card", build)
    summary.run_summary(screen, None, clock.t + 8.0, poll, clock, sleep=clock.sleep)
    assert answers == [False] + [True] * 5
    assert drawn_art == [] and len(polls) == (2 if cause == "deadline" else 3)


@pytest.mark.parametrize("late_poll", [False, True])
def test_a_deadline_reached_inside_halt_stops_it(screen, drawn_art, monkeypatch, late_poll):
    """Past the deadline poll is not even called; a poll that itself runs past it
    counts as stop."""
    clock = FakeClock()
    polls, answers = [], []

    def poll():
        polls.append(1)
        if late_poll and len(polls) == 2:
            clock.t += 60.0
        return False

    def build(size, stats, root, halt):
        if not late_poll:
            clock.t += 60.0
        answers.append(halt())
        return staged_build()

    monkeypatch.setattr(summary, "build_card", build)
    call(screen, None, clock, poll=poll)
    assert answers == [True] and len(polls) == (2 if late_poll else 1) and drawn_art == []


# --- what the card holds on to ------------------------------------------------

def stagings(monkeypatch):
    made = []
    real = summary._Staging.prepare

    def prepare(*args):
        made.append(real(*args))
        return made[-1]

    monkeypatch.setattr(summary._Staging, "prepare", prepare)
    return made


def test_after_the_entrance_only_the_page_is_held(screen, monkeypatch):
    reference = staged_build().final()
    monkeypatch.setattr(summary, "build_card", lambda *a, **k: staged_build())
    made = stagings(monkeypatch)
    clock = FakeClock()
    start, checked = clock.t, []

    def sleep(seconds):
        if summary.ENTRANCE_SECONDS + 0.1 <= clock.t - start <= 7.0:
            staging = made[0]
            assert all(layer.surface is None for layer in staging.layers)
            assert staging._scratch is None
            assert pixels(staging.page) == pixels(screen) == pixels(reference)
            checked.append(1)
        clock.sleep(seconds)

    failures = []
    monkeypatch.setattr(summary.log, "exception", lambda *a, **k: failures.append(a))
    summary.run_summary(screen, None, start + 8.0, lambda: False, clock, sleep=sleep)
    assert len(checked) > 100 and failures == []


def test_the_frame_for_composing_is_made_once_and_reused(screen):
    staging = summary._Staging.prepare(staged_build(), staged=True)
    staging.open(8.0, 1 / 30)
    staging.draw(screen, 0.15, 7.8)                          # fading in, hero moving
    first = staging._scratch
    assert first is not None and first is not staging.page
    staging.draw(screen, 0.2, 7.8)
    assert staging._scratch is first


def faded(surface, fade):
    """``surface`` at ``fade`` of full strength over black."""
    out = pygame.Surface(surface.get_size())
    copy = surface.copy()
    copy.set_alpha(round(255 * max(0.0, min(1.0, fade))))
    out.blit(copy, (0, 0))
    return pixels(out)


def test_a_fade_out_that_starts_mid_entrance_ends_on_black(screen):
    build = staged_build()
    staging = summary._Staging.prepare(build, staged=True)
    reference = summary._Staging.prepare(staged_build(), staged=True)
    unfaded = pygame.Surface(SIZE)
    staging.open(8.0, 0.0)
    reference.open(8.0, 0.0)
    ticks = [i / 60 for i in range(100)]                     # 0 .. 1.65 s
    assert any(0.6 < t < 1.0 for t in ticks)
    for t in ticks:
        remaining = 8.0 if t < 0.6 else max(0.0, summary.FADE_OUT - (t - 0.6))
        if t < summary.FADE_IN:
            continue                                         # the fade-in is pinned elsewhere
        reference.draw(unfaded, t, 8.0)
        staging.draw(screen, t, remaining)
        assert pixels(screen) == faded(unfaded, remaining / summary.FADE_OUT), t
    staging.draw(screen, 2.0, 0.0)
    assert pixels(screen) == bytes(len(pixels(screen)))      # black
    assert staging.baked == 3 and all(layer.surface is None for layer in staging.layers)
    assert pixels(staging.page) == pixels(build.final())


def test_an_earlier_time_after_everything_is_baked_still_shows_the_finished_page(screen):
    build = staged_build()
    staging = summary._Staging.prepare(build, staged=True)
    staging.open(8.0, 1 / 30)
    staging.draw(screen, 1.5, 6.5)
    assert staging.baked == 3
    for t in (1.0, 0.5, summary.FADE_IN):                    # the clock stepped back
        screen.fill((9, 9, 9))
        staging.draw(screen, t, 6.5)
        assert pixels(screen) == pixels(build.final())
    for t in (0.1, 0.0, -5.0):                               # back inside the fade: dimmed, whole
        staging.draw(screen, t, 6.5)
        assert pixels(screen) == faded(build.final(), (t + 1 / 30) / summary.FADE_IN)
    assert pixels(staging.page) == pixels(build.final()) and staging.baked == 3


@pytest.mark.parametrize("deadline_in", [0.5, 2.0, summary.STAGED_MIN - 0.05])
def test_an_unstaged_card_is_whole_from_the_first_frame_and_holds_no_layers(screen, monkeypatch,
                                                                           deadline_in):
    made = stagings(monkeypatch)
    build = staged_build()
    frames = frames_of(build, monkeypatch, screen, deadline_in=deadline_in)
    staging = made[0]
    assert staging.layers == () and staging.baked == 0 and staging._scratch is None
    assert pixels(staging.page) == pixels(build.final())
    fade_in = min(summary.FADE_IN, deadline_in / 4)
    assert frames[0][1] == faded(build.final(), (1 / summary.FPS) / fade_in)


def test_a_card_with_just_enough_time_is_staged(screen, monkeypatch):
    made = stagings(monkeypatch)
    frames_of(staged_build(), monkeypatch, screen, deadline_in=summary.STAGED_MIN + 0.05)
    assert len(made[0].layers) == 3


def test_staging_is_decided_by_the_time_left_after_the_build(screen, monkeypatch):
    made = stagings(monkeypatch)
    clock = FakeClock()

    def build(*args):
        clock.t += 8.0 - summary.STAGED_MIN + 0.5            # a slow build ate the time
        return staged_build()

    monkeypatch.setattr(summary, "build_card", build)
    call(screen, None, clock)
    assert made[0].layers == ()


@pytest.mark.parametrize("deadline_in", [2.0, 8.0])          # unstaged and staged
def test_the_build_is_let_go_once_the_card_is_on_screen(screen, monkeypatch, deadline_in):
    refs = []

    def build(*args):
        card = staged_build()
        refs.extend(weakref.ref(o) for o in (card, card.base, *card.layers,
                                             *(layer.surface for layer in card.layers)))
        return card

    monkeypatch.setattr(summary, "build_card", build)
    clock = FakeClock()
    alive = []

    def sleep(seconds):
        if len(alive) < 3:
            gc.collect()
            alive.append(sum(ref() is not None for ref in refs))
        clock.sleep(seconds)

    summary.run_summary(screen, None, clock.t + deadline_in, lambda: False, clock, sleep=sleep)
    assert len(refs) == 8 and alive == [0, 0, 0]


def test_a_stop_raised_as_the_build_finishes_skips_the_conversion(screen, drawn_art, monkeypatch):
    """Converting a full-screen base is work too: a stop by then does not start it."""
    made = stagings(monkeypatch)
    flag = []
    monkeypatch.setattr(summary, "build_card", lambda *a: flag.append(1) or staged_build())
    call(screen, None, FakeClock(), poll=lambda: bool(flag))
    assert flag == [1] and made == [] and drawn_art == []
