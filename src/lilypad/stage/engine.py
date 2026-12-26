"""The stage: decides what a key press did, shows it, and says so in cues.

The main loop drives it through the same calls as the classic ``EffectEngine``. Time and
chance come only from the ``now`` / ``dt`` passed in and from its own seeded random source,
so one run of a script is exactly like the next.
"""

from __future__ import annotations

import logging
import random
import time
from pathlib import Path

import pygame

from . import Cue, cast
from .art import PageGrade, StageArt
from .companions import SMALL_HOP, Companions
from .counting import Counting
from .daisies import Daisies
from .friend import DROP_SECONDS, Friend
from .idleshow import IdleShow
from .layout import Layout
from .night import Night
from .party import PartyShow
from .press import PressClassifier

log = logging.getLogger(__name__)

TAP_EVERY = 0.12             # seconds between quiet taps, however fast the keys come
SUBJECT_EVERY = 0.5          # a new subject is not replaced sooner than this
REGRADE_EVERY = 0.5          # the page is repainted at most this often
DEFAULT_NAME_SECONDS = 0.7
LINE_MAY_SOUND = 2.5         # after a ``say`` cue: as long as the longest of the lines
_SEED = 20
#: Mapper actions that are not a key going down.
_NOT_A_PRESS = frozenset({"chord", "mash_start", "mash_end", "hold_start", "hold_end"})


class StageEngine:
    # What the classic scene has and the page has not; the main loop asks for each.
    praise = album = attract = storybook = show = parade = None
    blooms: tuple = ()

    def __init__(self, size: tuple[int, int], cfg, *, root: Path,
                 rng: random.Random | None = None, lily_seed: int | None = None) -> None:
        started = time.perf_counter()            # for the log line below, nothing else
        self.size = size
        self.rng = rng or random.Random(_SEED if lily_seed is None else lily_seed)
        self.layout = Layout(size)
        self.art = StageArt(self.layout, root=root, lily=cfg.scene.lily)
        self.show_word = cfg.stage.word          # print names and numbers on the bank

        #: Set by the main loop: called with (name, now) when a press brings a friend up.
        self.on_animal = None
        #: Set by ``runtime.connect``: how long the narrator takes to say a name, and how long
        #: the friend's own sound lasts.
        self.name_seconds = lambda name: DEFAULT_NAME_SECONDS
        self.voice_seconds = lambda name: 0.0
        #: Set by ``runtime.connect``: did the party that is ending end before its track began?
        self.party_cut_short = lambda: False
        #: Set by ``runtime.connect``: has the party's track still to begin?
        self.party_opening = lambda: False

        self.asleep = False
        self.last_action_time: float | None = None
        self.friends_met: list[str] = []         # this session, first met first
        self.last_friend: str | None = None
        self._slept_at = 0.0
        self._now = 0.0
        self._cues: list[Cue] = []
        self._presses = PressClassifier()
        self._tap_at = float("-inf")
        self._subject_at = float("-inf")
        self._line_until = float("-inf")         # a narrator line may be sounding until then
        #: A raw key has come down since the last ``update``.
        self.key_came_down = False
        self._friend: Friend | None = None
        self._outgoing: list[Friend] = []

        self.daisies = Daisies(self.art)
        self.companions = Companions(self.art, self.rng)
        self.counting = Counting(self)
        self.party_show = PartyShow(self, dancers=cfg.stage.party_dancers)
        self.night = Night(self, cfg.stage)
        #: What plays while nobody is at the keys. ``attract`` is the pond's, and stays None.
        self.idle_show = IdleShow(self, calls=cfg.stage.attract_calls)
        self._grade = PageGrade()
        self._graded_at = float("-inf")
        held = self.art.held()
        log.info("stage ready at %dx%d in %.1f s: pictures hold %.0f MB", *size,
                 time.perf_counter() - started, sum(held.values()) / 1e6)

    @classmethod
    def from_config(cls, size, cfg, *, root, rng=None, lily_seed=None) -> StageEngine:
        return cls(size, cfg, root=root, rng=rng, lily_seed=lily_seed)

    # ---------------------------------------------------------- what is going on

    @property
    def phase(self) -> str:
        return self.night.phase

    @property
    def party(self) -> bool:
        return self.party_show.active

    @property
    def dance_pulse(self) -> float:
        """How far the dance has the keyboard's lights up, 0 to 1."""
        return self.party_show.pulse

    @property
    def beat_clock(self):
        return self.party_show.clock

    @property
    def party_line_pending(self) -> bool:
        """The party's opening line is still to come, or sounding: the music waits for it."""
        return self.party_show.line_pending

    @property
    def friend_up(self) -> Friend | None:
        """The friend on the page, sinking by itself or not; None once it has made way."""
        return self._friend

    @property
    def subject_at(self) -> float:
        """When the last subject came: the page was cleared for it."""
        return self._subject_at

    @property
    def friend(self) -> str | None:
        """Who is on the page; None once they are on their way down."""
        friend = self._friend
        return friend.name if friend is not None and not friend.leaving else None

    @property
    def friend_key(self) -> str | None:
        return self._friend.key if self.friend is not None else None

    @property
    def show_key(self) -> str | None:
        """The key of the friend the idle show has just brought on, for the keyboard's lights."""
        return self.idle_show.key

    def idle_seconds(self, now: float) -> float:
        """How long nobody has touched a key. The end of a party counts as a touch."""
        return 0.0 if self.last_action_time is None else now - self.last_action_time

    def may_replace(self, now: float) -> bool:
        """A new subject may come: the last one has had its moment, and at most one figure is
        in view to go down behind it."""
        friends = [*self._outgoing, *([self._friend] if self._friend is not None else [])]
        in_view = sum(not f.gone(now) for f in friends) + self.counting.in_view(now)
        return now - self._subject_at >= SUBJECT_EVERY and in_view <= 1

    def subjects(self) -> list[tuple[str, pygame.Rect]]:
        """Every figure standing on the page and the rectangle it fills, for tools and tests.
        Those of the idle show are not among them: they never make a key wait."""
        friends = [*self._outgoing, *([self._friend] if self._friend is not None else [])]
        out = [(f.name, f.bounds(self._now)) for f in friends]
        if (ducklings := self.counting.bounds(self._now)) is not None:
            out.append(("ducklings", ducklings))
        return out

    def emit(self, cue: Cue) -> None:
        self._cues.append(cue)

    def say(self, line: str, now: float) -> None:
        """A narrator line by its id. Whoever comes while it may still be sounding hushes it."""
        self._line_until = now + LINE_MAY_SOUND
        self.emit(Cue("say", line))

    def hush(self) -> None:
        """Whatever is being said fades now."""
        self._line_until = float("-inf")
        self.emit(Cue("hush"))

    def drain_cues(self) -> list[Cue]:
        cues, self._cues = self._cues, []
        return cues

    # ------------------------------------------------------------------ presses

    def spawn(self, action, now: float) -> None:
        self._now = now
        if action.kind in ("hold_start", "hold_end"):
            self.daisies.hold(action.key, action.kind == "hold_start", now)
        if action.kind in _NOT_A_PRESS:
            return
        self.wake(now)
        self._act_on_held_back(now)
        self.daisies.press(action.key, now)
        if now - self._tap_at >= TAP_EVERY:
            self._tap_at = now
            self.emit(Cue("tap", key=action.key, gain=self.night.tap_gain))
        if self._friend is not None and not self._friend.leaving:
            self._friend.keep(now)
        self.counting.keep(now)
        if self.night.press(action.key, now):
            return
        verdict = self._presses.press(action, now)
        if verdict == "slap":
            self._slap(now)
        elif verdict == "act":
            self._act(action, now)

    def _slap(self, now: float) -> None:
        if self._friend is not None:
            self._friend.dip(now)
        self.counting.dip(now)
        self.companions.happy(now)
        self.emit(Cue("thud"))

    def _act_on_held_back(self, now: float) -> None:
        """A key held back after a slap acts once it has proved to be alone."""
        if (action := self._presses.poll(now)) is not None and not self.night.press(action.key, now):
            self._act(action, now)

    def _act(self, action, now: float) -> None:
        kind, key = action.kind, action.key
        if (name := cast.friend_for_key(key)) is not None:
            if self.party and self.party_show.act(name, key, now):
                return
            if self._friend is not None and self._friend.name == name:
                self._friend.repeat(now)
            elif self.may_replace(now):
                self.bring(name, key, now)
            return
        if kind == "number":
            if not self.party_show.announcing(now):
                self.counting.press(action.count, key, now)
            return
        if self.party:
            self.party_show.toss(key, now)
        if kind == "space":
            if self.companions.hop(now):
                self.emit(Cue("boing"))
        elif kind == "enter":
            self.companions.wave(now)
        elif kind == "arrow":
            across, down = action.direction
            if across:
                self.companions.lean(across, now)
            elif down < 0:
                self.companions.hop(now, SMALL_HOP, 0.35)
            else:
                self.companions.duck(now)

    def take_stage(self, now: float) -> None:
        """Clear the page for a new subject, who comes now."""
        self.clear_page(now)
        self._subject_at = now

    def clear_page(self, now: float) -> None:
        """Whoever is there drops, and stops talking. Only the line that opens a party is
        never cut."""
        speaking = self._friend is not None or self.counting.active or now < self._line_until
        if speaking and not self.party_show.announcing(now):
            self.hush()
        if self._friend is not None:
            self._friend.leave(now, DROP_SECONDS)
            self._outgoing.append(self._friend)
            self._friend = None
        self.counting.leave(now, DROP_SECONDS)

    def fresh_page(self, now: float) -> None:
        """A new day: whoever is up drops, and nothing of the evening makes the next press wait."""
        if self._friend is not None:
            self._outgoing.clear()           # two figures at most: the newest, and who comes next
            self.counting.clear()
        elif self.counting.active:
            self._outgoing.clear()
            self.counting.keep_newest()
        self.clear_page(now)
        self._subject_at = float("-inf")
        self._presses.reset()

    def bring(self, name: str, key: str, now: float, *, speaks: bool = True, calls: bool = True,
              sleepy: bool | None = None, met: bool = True, word: bool | None = None) -> Friend:
        """Bring a friend up. ``met=False`` when no press asked for it, so it is not counted."""
        self.take_stage(now)
        looker = self.idle_show.take(name, now) or self._take_outgoing(name)
        self._friend = Friend(
            name, key, self.art, now, hold=self.night.hold_seconds, emit=self.emit,
            name_seconds=lambda n: self.name_seconds(n), voice_seconds=lambda n: self.voice_seconds(n),
            sleepy=self.night.sleepy if sleepy is None else sleepy,
            speaks=speaks, calls=calls, word=self.show_word if word is None else word)
        if looker is not None:
            self._friend.come_again(looker, now)
        if met:
            self.last_friend = name
            if name not in self.friends_met:
                self.friends_met.append(name)
            if self.on_animal is not None:
                self.on_animal(name, now)
        return self._friend

    def _take_outgoing(self, name: str) -> Friend | None:
        """The same friend, dropping because its own key ended the night it slept in."""
        for friend in self._outgoing:
            if friend.name == name:
                self._outgoing.remove(friend)
                return friend
        return None

    # ----------------------------------------------------------------- the loop

    def update(self, dt: float, now: float) -> None:
        self._now = now
        if self.last_action_time is None:
            self.last_action_time = now
        self.night.update(dt, now)
        self.key_came_down = False
        if self.asleep:
            return
        self._act_on_held_back(now)
        if self.party:
            self.party_show.update(now)
        self.party_show.dance(now)
        self.counting.update(now)
        for friend in self._outgoing:
            friend.update(now)
        self._outgoing = [f for f in self._outgoing if not f.gone(now)]
        if self._friend is not None:
            self._friend.update(now)
            if self._friend.gone(now):
                self._friend = None
        self.idle_show.update(now)
        self.companions.update(now)
        self.daisies.update(now)
        grade = self.night.grade(now)
        if grade != self._grade and now - self._graded_at >= REGRADE_EVERY:
            self._grade, self._graded_at = grade, now
            self.art.compose(grade)

    def _tone(self, image: pygame.Surface) -> pygame.Surface:
        return self.art.tone(image, self._grade.figures)

    def draw(self, surface: pygame.Surface) -> None:
        if self.asleep:
            surface.fill((0, 0, 0))
            return
        now, art, tone = self._now, self.art, self._tone
        surface.blit(art.page, (0, 0))
        self.party_show.petals.draw_behind(surface, now, tone)
        self._draw_subjects(surface, now)
        self.daisies.draw(surface, now, tone)
        self.party_show.petals.draw_front(surface, now, tone)
        word = self.night.word(now) or self.counting.word(now)
        if word is None and self._friend is not None:
            word = self._friend.word(now)
        leaving = (self.idle_show.word(now), *(f.word(now) for f in self._outgoing))
        for sprite, alpha in filter(None, (*leaving, word)):
            image = tone(sprite.image)
            image.set_alpha(round(255 * alpha))
            surface.blit(image, sprite.rect_at(self.layout.centre_x, self.layout.word_baseline))
        self.companions.draw(surface, now, tone)
        self.night.draw_over(surface, now)

    def _draw_subjects(self, surface: pygame.Surface, now: float) -> None:
        """The friend or the ducklings, with the bank's lip in front of them; the idle show's
        figures and the dance line go behind both."""
        friends = [*self._outgoing, *([self._friend] if self._friend is not None else [])]
        line = self.party_show.line
        areas = [*self.idle_show.bounds(now), *line.bounds(now), *(f.bounds(now) for f in friends)]
        if (ducklings := self.counting.bounds(now)) is not None:
            areas.append(ducklings)
        if not areas:
            return
        art = self.art
        lip = areas[0].unionall(areas[1:]).clip((0, art.bank_top, self.size[0], art.cover - art.bank_top))
        source = lip.move(0, -art.bank_top)
        if lip.h:
            surface.blit(art.behind, lip, source)
        self.idle_show.draw(surface, now, self._tone)
        line.draw(surface, now, self._tone)
        for friend in friends:
            friend.draw(surface, now, self._tone)
        if ducklings is not None:
            self.counting.draw(surface, now, self._tone)
        if lip.h:
            surface.blit(art.bank, lip, source)

    # ---------------------------------------------------------------- the party

    def start_party(self, now: float, beat_clock=None) -> None:
        self.idle_show.leave(now)
        self.party_show.start(now, beat_clock)

    def set_party_clock(self, clock) -> None:
        self.party_show.set_clock(clock)

    def end_party(self, now: float) -> None:
        self.party_show.end(now)
        self.last_action_time = now              # a party is not time spent away

    # ----------------------------------------------------------- sleep and night

    def parent_keys(self, held, now: float) -> None:
        self.night.parent_keys(held, now)

    def fall_asleep(self, now: float) -> None:
        """Black screen, silence, and an empty page behind it."""
        self.emit(Cue("lullaby", name="stop"))
        self.hush()
        self._go_dark(now)

    def _go_dark(self, now: float) -> None:
        self.asleep, self._slept_at = True, now
        self.idle_show.clear()
        self.party_show.clear()
        self._friend, self._outgoing = None, []
        self._subject_at = float("-inf")
        self.counting.clear()
        self.daisies.clear()
        self.companions.clear()
        self._presses.reset()

    @property
    def day_over(self) -> bool:
        """The screen is dark after a nap: the next key starts a new day. A bedtime's dark is not
        over until it has been slept out."""
        return self.asleep and self.night.nap

    def start_dark(self, now: float) -> None:
        """A stage built behind a dark screen: at the dark end of a nap, without a sound."""
        self.last_action_time = now
        self.night.start_dark(now)
        self._go_dark(now)

    def wake(self, now: float) -> bool:
        """Any raw key-down: the idle show leaves and a nap is over. True if the screen was
        asleep. The loop calls it before the mapper sees the key, and ``spawn`` calls it again."""
        self.last_action_time = now
        self.key_came_down = True
        self.idle_show.leave(now)
        if not self.party:
            self.party_show.line.leave()         # they were taking their bow
        woken, self.asleep = self.asleep, False
        if woken:
            log.info("screen woken by a keypress")
        self.night.wake(now, now - self._slept_at if woken else None)
        return woken

    # ------------------------------------------- asked for by the loop, unused here

    def attract_key(self, name: str) -> None:
        pass

    def consume_celebration(self) -> bool:
        return False

    def tracked(self):
        return iter(())

    def lighting_frame(self):
        return None

    def note_frame_time(self, seconds: float) -> None:
        pass

    def close(self) -> None:
        self._cues.clear()
