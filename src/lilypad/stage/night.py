"""Goodnight: ``day`` -> ``dusk`` -> ``goodnight`` -> ``night``, and the light that goes with it.

The only way forward is that one, and the only way back is a new day. There are two kinds of
evening. A *nap* begins because nobody has been at the keys, and any raw key-down ends it at once,
whatever the phase. A *bedtime* is asked for by ``goodnight_combo`` or by ``wind_down_minutes`` of
play; it ends when the screen has been black for ``rest_minutes``, or the parent holds the combo.

The engine asks for ``grade`` every frame and repaints the page when it changes, at most twice
a second. ``engine.fall_asleep(now)`` blacks the screen; ``engine.last_friend`` is who sleeps
on the night page; ``engine.bring(..., sleepy=True)`` brings one on with its eyes shut.
"""

from __future__ import annotations

import logging

import pygame

from . import Cue, cast
from .art import AMBER, MOON, PageGrade
from .friend import DROP_SECONDS, WORD_FROM, WORD_TO
from .party import KEY_OF

log = logging.getLogger(__name__)

ENGAGED_SECONDS = 10.0        # play is engaged while the last key was under this long ago
EXIT_WAIT_SECONDS = 60.0      # waiting for an empty page, before the next exit will do
NOTICE_FRAMES = 2             # parties are blocked this long before dusk; see ``_play``
DUSK_SECONDS = 60.0
DUSK_HOLD = 5.0
DUSK_LEVEL = 0.72             # how bright the page is once the sun is down
#: How bright friends, words and companions are, from day to dusk. Never a bigger step than this.
FIGURE_LEVELS = (1.0, 0.95, 0.9, 0.85, 0.8)
FIGURES_AT = (24, 28, 32, 36) # the dusk steps (of GRADE_STEPS) that each take them one level down
GRADE_STEPS = 60              # dusk changes the light in this many steps
DAWN_SECONDS = 3.0            # a new day's light comes up over this long
DAWN_STEPS = 6
COMBO_GAP = 0.25              # keys not looked at for longer than this may have come up unseen
MAX_PLAY_STEP = 0.5           # the most one frame adds to play time: a stall is not play
SLEEPER_AT = 0.6              # into goodnight: the last friend comes up, asleep
SAY_AFTER = 1.0               # after it rose: "night night, cow"
FADE_AT, FADE_SECONDS = 12.0, 6.0
NIGHT_AWAKE_SECONDS = 20.0    # the night page goes black this long after a key
NIGHT_TAP_GAIN = 0.5
DEFAULT_SLEEPER = "sheep"

_ABED = ("goodnight", "night")            # keys only acknowledge


def _between(a: PageGrade, b: PageGrade, u: float, *, figures: float) -> PageGrade:
    """The light ``u`` of the way from ``a`` to ``b``. ``figures`` steps, so it is given."""
    def mix(p: float, q: float) -> float:
        return p + (q - p) * u
    return PageGrade(night=mix(a.night, b.night),
                     disc=tuple(round(mix(p, q)) for p, q in zip(a.disc, b.disc)),
                     sink=mix(a.sink, b.sink), level=mix(a.level, b.level), figures=figures)


class Night:
    def __init__(self, engine, cfg) -> None:
        """``cfg`` is the ``[stage]`` table (``StageConfig``)."""
        self._engine, self._cfg = engine, cfg
        self._day = PageGrade(night=1.0, disc=MOON) if cfg.light == "moon" else PageGrade()
        self._dusk_end = PageGrade(night=1.0, disc=AMBER, sink=1.0, level=DUSK_LEVEL,
                                   figures=FIGURE_LEVELS[-1])
        self._combo_since: float | None = None
        self._looked_at = float("-inf")            # when the held keys were last seen
        self._armed = True            # False until the combo's keys have all come up
        self.new_days = 0             # begun since the app started; the audio compares it
        self._reset()

    def _reset(self) -> None:
        """A day that has not been played in yet."""
        self.phase = "day"
        self.nap = False              # this evening began because nobody was at the keys
        self._since = 0.0             # when this phase began
        self._dusk_from = self._day   # the light that dusk began in
        self._engaged = 0.0
        self._pressed_at: float | None = None
        self._due_at: float | None = None          # when the play time ran out
        self._waits_out: float | None = None       # when the subject it waits for came up
        self._asked = False                        # by the parent's combo
        self._notice = 0                           # frames for which dusk has been on its way
        self._sleeper = None
        self._rose_at = 0.0
        self._said = False
        self._dawn: tuple[float, PageGrade] | None = None  # when, and from what light

    # ------------------------------------------------------ what the stage asks

    @property
    def sleepy(self) -> bool:
        """Friends come with their eyes shut, softly named and without their own sound."""
        return self.phase != "day"

    @property
    def hold_seconds(self) -> float:
        """How long a friend stays after the last press that reached it."""
        return DUSK_HOLD if self.sleepy else self._cfg.hold_seconds

    @property
    def evening(self) -> bool:
        """Dusk has begun, or is certain to: the parent has asked for goodnight."""
        return self._asked or self.phase != "day"

    @property
    def party_blocked(self) -> bool:
        """No party may start: from just before dusk until the new day. Before dusk a key can
        still put it off (``evening`` is False), and then the day goes on."""
        return self.evening or self._notice > 0

    def show_time(self, now: float) -> bool:
        """Nobody has been at the keys for ``attract_minutes``, and the day goes on."""
        after = self._cfg.attract_minutes * 60.0
        return (after > 0 and not self.party_blocked and not self._engine.party
                and self._engine.idle_seconds(now) >= after)

    def _sunset_due(self, now: float) -> bool:
        """Nobody has been at the keys for the show and ``night_minutes`` more."""
        cfg = self._cfg
        return (cfg.night_minutes > 0 and self._engine.idle_seconds(now)
                >= (cfg.attract_minutes + cfg.night_minutes) * 60.0)

    @property
    def tap_gain(self) -> float:
        """How loud a key's tap is: 1.0 by day, less once keys only acknowledge."""
        return NIGHT_TAP_GAIN if self.phase in _ABED else 1.0

    def grade(self, now: float) -> PageGrade:
        if self.phase == "day":
            return self._dawning(now)
        step = GRADE_STEPS
        if self.phase == "dusk":
            through = min(1.0, max(0.0, (now - self._since) / DUSK_SECONDS))
            step = int(through * GRADE_STEPS)
        level = max(FIGURE_LEVELS.index(self._dusk_from.figures), sum(step >= at for at in FIGURES_AT))
        return _between(self._dusk_from, self._dusk_end, step / GRADE_STEPS,
                        figures=FIGURE_LEVELS[level])

    def _dawning(self, now: float) -> PageGrade:
        """The day's light, or on the way up to it just after a new day began."""
        if self._dawn is None:
            return self._day
        began, dark = self._dawn
        step = int((now - began) * DAWN_STEPS / DAWN_SECONDS + 1e-6)   # 1.4999999 is 1.5
        if step >= DAWN_STEPS:
            return self._day
        # The figures come back up the levels they went down, one a step.
        figures = FIGURE_LEVELS[max(0, FIGURE_LEVELS.index(dark.figures) - step)]
        return _between(dark, self._day, step / DAWN_STEPS, figures=figures)

    # ------------------------------------------------------------------- keys

    def press(self, key: str, now: float) -> bool:
        """A key-down, before it is classified, and again if it was held back after a slap.
        True: acknowledge it and do nothing more."""
        self._pressed_at = now
        return self.phase in _ABED

    def parent_keys(self, held, now: float) -> None:
        """The keys held down right now, every frame (``goodnight_combo``)."""
        unseen, self._looked_at = now - self._looked_at > COMBO_GAP, now
        combo = set(self._cfg.goodnight_combo)
        down = combo & set(held)
        if not down:
            self._armed = True
        if down != combo or not self._armed:
            self._combo_since = None
            return
        if self._combo_since is None or unseen:
            self._combo_since = now
        if now - self._combo_since < self._cfg.goodnight_hold:
            return
        self._armed, self._combo_since = False, None
        if self.phase == "day":
            self._asked = True                     # a party makes it wait, in ``update``
        elif self.nap:
            self.nap = False          # every key went down before the nap began: it is a bedtime
        elif self.phase == "night":
            self._new_day(now)
            self._engine.wake(now)    # the hold may have run out on the black screen

    def wake(self, now: float, slept: float | None) -> None:
        """A raw key-down. ``slept``: how long the screen had been black, None if it was not."""
        if self.nap:
            # The combo stays armed: held on, the keys that ended the nap ask for a bedtime.
            self._new_day(now)
        elif slept is None or self.phase != "night":
            return
        elif slept >= self._cfg.rest_minutes * 60.0:
            self._new_day(now)
            self._armed = False       # a combo that woke the screen has had its turn
        else:
            self._bring_sleeper(now)

    def start_dark(self, now: float) -> None:
        """The dark end of a nap, without the evening that leads to it."""
        self._reset()
        self._enter("night", now)
        self.nap = True
        self._armed = False           # keys held down since before this stage was built ask nothing

    # ------------------------------------------------------------------- time

    def update(self, dt: float, now: float) -> None:
        """Once a frame, first of all, asleep or not."""
        if self.phase == "day":
            self._play(dt, now)
        elif self.phase == "dusk":
            if now - self._since >= DUSK_SECONDS:
                self._say_goodnight(now)
        elif self.phase == "goodnight":
            self._goodnight(now)
        elif (not self._engine.asleep
              and now - self._engine.last_action_time >= NIGHT_AWAKE_SECONDS):
            self._engine.fall_asleep(now)
        if self._sleeper is not None:
            self._sleeper.keep(now)

    def _enter(self, phase: str, now: float) -> None:
        self.phase, self._since = phase, now

    def _play(self, dt: float, now: float) -> None:
        if self._pressed_at is not None and now - self._pressed_at < ENGAGED_SECONDS:
            self._engaged += min(dt, MAX_PLAY_STEP)
        limit = self._cfg.wind_down_minutes * 60.0
        if self._due_at is None and limit > 0 and self._engaged >= limit:
            self._due_at = now
        # The audio asks whether a party may start when it needs to know
        # (``StageAudio.party_gate``), but the stage can learn of one a frame late: with
        # ``music.party_show`` off the loop updates the stage before it looks for a party, and a
        # press held back until ``update`` can start one there. Dusk says it is coming for a few
        # frames first, so that no party can run on into the night.
        ready = self._dusk_may_begin(now)
        self._notice = self._notice + 1 if ready or self._asked else 0
        if ready and self._notice > NOTICE_FRAMES:
            self._begin_dusk(now)

    def _begin_dusk(self, now: float) -> None:
        self.nap = not self._bedtime_due
        if self.nap:
            log.info("no keypresses for %.0f s: the sun sets, and any key ends the nap",
                     self._engine.idle_seconds(now))
        self._dusk_from = self.grade(now)          # a day may still be dawning
        self._enter("dusk", now)
        if self._cfg.lullaby:
            self._engine.emit(Cue("lullaby"))
        if (friend := self._engine.friend_up) is not None:
            friend.doze(DUSK_HOLD, now)     # nothing calls out once the sun starts down

    @property
    def _bedtime_due(self) -> bool:
        """The parent has asked, or the play time has run out."""
        return self._asked or self._due_at is not None

    def _dusk_may_begin(self, now: float) -> bool:
        engine = self._engine
        if engine.party or engine.asleep:
            return False
        if self._asked:
            return True
        if self._due_at is None:
            return self._sunset_due(now)
        if not engine.subjects():
            return True
        if now - self._due_at < EXIT_WAIT_SECONDS:
            return False
        came = engine.subject_at
        if self._waits_out is None:
            self._waits_out = came
        return came != self._waits_out and now - came >= DROP_SECONDS

    def _say_goodnight(self, now: float) -> None:
        self._enter("goodnight", now)
        self._engine.clear_page(now)
        self._engine.companions.asleep = True

    def _goodnight(self, now: float) -> None:
        since = now - self._since
        if since >= FADE_AT + FADE_SECONDS:
            self._enter("night", now)
            if not self._engine.key_came_down:
                self._engine.fall_asleep(now)
            elif self._sleeper is None:
                self._bring_sleeper(now)
            return
        if self._sleeper is None:
            if since >= SLEEPER_AT:
                self._bring_sleeper(now)
            return
        if not self._said and now - self._rose_at >= SAY_AFTER:
            self._said = True
            self._engine.say(f"night/{self._sleeper.name}", now)

    def _bring_sleeper(self, now: float) -> None:
        name = self._engine.last_friend or DEFAULT_SLEEPER
        # The bank says "night night" for it; its own name must not show as it leaves.
        self._sleeper = self._engine.bring(name, KEY_OF[name], now, speaks=False, calls=False,
                                           sleepy=True, met=False, word=False)
        self._rose_at = now

    def _new_day(self, now: float) -> None:
        light = self.grade(now)                    # what is on the page: the dawn starts there
        self._engine.emit(Cue("lullaby", name="stop"))
        self._engine.fresh_page(now)
        self._engine.companions.clear()
        self._engine.companions.asleep = False
        self._reset()
        self.new_days += 1
        self._dawn = (now, light)

    # --------------------------------------------------------------- picture

    def word(self, now: float):
        """``(sprite from engine.art.word, alpha 0..1)`` in place of the friend's, or None."""
        if self._sleeper is None or not self._cfg.word:
            return None
        alpha = min(1.0, (now - self._rose_at - WORD_FROM) / (WORD_TO - WORD_FROM))
        return (self._engine.art.word(cast.NIGHT_WORD), alpha) if alpha > 0.0 else None

    def draw_over(self, surface: pygame.Surface, now: float) -> None:
        """Last of all, on top of everything (the fade to black)."""
        if self.phase != "goodnight" or now - self._since <= FADE_AT:
            return
        left = max(0.0, 1.0 - (now - self._since - FADE_AT) / FADE_SECONDS)
        surface.fill((round(255 * left),) * 3, special_flags=pygame.BLEND_RGB_MULT)
