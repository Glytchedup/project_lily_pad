"""The dance line: small friends side by side on the bank, dancing for as long as a party lasts.

They come hopping in from the left, two beats apart, and dance on the spot. Whoever is on the
page for a solo (``Friend``) leaves the line for it and comes back afterwards, and between two
solos everybody moves up one place: the last hops off to the right, a new one comes in on the
left. When the music ends they jump together and drop behind the bank.

Like the idle show it is not a subject: no key waits for it. ``PartyShow`` gives it the beat;
places are shares of the screen's width, and heights shares of its height.
"""

from __future__ import annotations

import math

import pygame

from . import cast

MOST = 5
#: Where a line of so many stands: with the page to itself, and either side of a solo.
PLACES = {
    1: ((0.5,), (0.5,)),
    2: ((0.36, 0.64), (0.27, 0.73)),
    3: ((0.30, 0.50, 0.70), (0.25, 0.50, 0.75)),
    4: ((0.23, 0.41, 0.59, 0.77), (0.21, 0.32, 0.68, 0.79)),
    5: ((0.22, 0.36, 0.50, 0.64, 0.78), (0.21, 0.32, 0.50, 0.68, 0.79)),
}
IN_THE_WAY = 0.10             # a place this near the middle is empty during a solo
COME_EVERY = 2.0              # beats between two who come in
PACE = 0.0725                 # of the width a beat, on the way from place to place
SHORTEST = 2                  # beats a move takes, however short
EDGE = 0.15                   # nobody jumps this near the left edge when the music ends
MARGIN = 0.02                 # clear of the screen's edge, off the page

GROUNDED = 0.25               # the share of a beat spent on the ground
BOUNCE, HOP = 0.022, 0.032    # on the spot, and on the way
FASTEST_X, FASTEST_Y = 0.45, 0.6     # a second at most, so a change of clock cannot jerk
DOWN_SECONDS, UP_SECONDS = 0.20, 0.30

#: A picture that ends in a straight cut stands this much deeper in the grass and leaves the
#: ground by this share of what the others do, so that the cut is never seen. Beyond the bank
#: there is no grass to hide it: it keeps this far from the page's edges, and comes and goes
#: behind the bank instead of along the shore.
CUT_SINK, CUT_LIFT, CUT_KEEPS = 0.040, 0.45, 0.255

JUMP, JUMP_SECONDS, JUMPS = 0.075, 0.60, 2
JUMP_AFTER = 0.30             # the end of the music: whoever is behind the bank comes up first
FINALE_SECONDS = 2.6          # and then they go


class _Dancer:
    def __init__(self, name: str, art, x: float) -> None:
        self.name = name
        self.idle, step = art.dancer(name)
        self.step = step or self.idle
        self.cut = name in cast.CUT
        self.x = x
        self.goal = self._from = x
        self._since = self._until = 0.0          # beats
        self.lift = 0.0
        self.down = 0.0                          # 0 = up, 1 = out of sight behind the bank

    def go_to(self, goal: float, position: float) -> None:
        if self.cut:
            goal = max(CUT_KEEPS, min(1.0 - CUT_KEEPS, goal))
        if goal == self.goal:
            return
        self._from, self.goal, self._since = self.x, goal, position
        self._until = position + max(SHORTEST, math.ceil(abs(goal - self.x) / PACE))

    def moving(self, position: float) -> bool:
        return position < self._until

    def wants(self, position: float) -> tuple[float, float]:
        """``(place, lift)`` at this point of the music."""
        if not self.moving(position):
            return self.goal, BOUNCE * _air(position)
        start, end = _stride(self._since), _stride(self._until)
        u = (_stride(position) - start) / (end - start)
        return self._from + (self.goal - self._from) * u, HOP * _air(position)


def _airtime(position: float) -> float:
    return max(0.0, (position % 1.0 - GROUNDED) / (1.0 - GROUNDED))


def _air(position: float) -> float:
    return math.sin(math.pi * _airtime(position))


def _stride(position: float) -> float:
    """Beats gone by, covered in the air only."""
    u = _airtime(position)
    return math.floor(position) + u * u * (3 - 2 * u)


def _towards(value: float, goal: float, most: float) -> float:
    return value + max(-most, min(most, goal - value))


class DanceLine:
    def __init__(self, engine, most: int) -> None:
        self._engine, self._most = engine, min(MOST, most)
        self.clear()

    def clear(self) -> None:
        self.active = False
        self._line: list[_Dancer] = []           # left to right
        self._off: list[_Dancer] = []            # hopping off the page
        self._next = 0                           # in ``friends_met``
        self._come_at = 0.0                      # beats: nobody comes in before
        self._position = 0.0
        self._finale: float | None = None        # since when
        self._leaving = False

    # ------------------------------------------------------ what the party asks

    @property
    def names(self) -> list[str]:
        """Who is in the line, left to right, those out of sight for a solo included."""
        return [dancer.name for dancer in self._line]

    @property
    def finale(self) -> bool:
        return self._finale is not None

    def centre(self) -> str | None:
        """Whose solo is next: the one in the middle."""
        return self._line[len(self._line) // 2].name if self._line else None

    def bounds(self, now: float) -> list[pygame.Rect]:
        """What is above the ground of each picture."""
        out = []
        for dancer in (*self._off, *self._line):
            rect, ground = self._at(dancer)
            rect.h = max(0, min(rect.bottom, ground) - rect.top)
            if rect.h:
                out.append(rect)
        return out

    # ------------------------------------------------------------------ requests

    def start(self) -> None:
        self.clear()
        self.active = True

    def move_up(self) -> None:
        """Everybody one place to the right, unless there is still room in the line."""
        if len(self._line) > 1 and len(self._line) >= self._room():
            self._off.append(self._line.pop())
            self._come_at = self._position

    def end(self, now: float) -> None:
        """The music is over: jump together, then go."""
        if self.active and self._finale is None and not self._leaving:
            self._finale = now

    def leave(self) -> None:
        """Drop behind the bank now."""
        self._leaving, self._finale = True, None

    # ------------------------------------------------------------------ time

    def _room(self) -> int:
        return min(self._most, sum(self._engine.art.dancer(name) is not None
                                   for name in self._engine.friends_met))

    def update(self, now: float, elapsed: float, position: float) -> None:
        """Once a frame while ``active``. ``position``: beats since the party began."""
        if self._finale is not None and now - self._finale >= FINALE_SECONDS:
            self.leave()
        if self._leaving:
            self._hide(elapsed, lambda dancer: True)
            if all(dancer.down >= 1.0 for dancer in (*self._line, *self._off)):
                self.clear()
            return
        if self._finale is not None:
            # Whoever was still on the way in or out does not stop at the page's edge to jump.
            self._hide(elapsed, lambda dancer: dancer in self._off or dancer.x < EDGE)
            for dancer in self._line:
                dancer.lift = self._jump(now)
            return
        self._position = position
        subjects = {name for name, _ in self._engine.subjects()}
        self._come_in(position, subjects)
        room = max(self._room(), len(self._line))
        for i, dancer in enumerate(self._line):
            place = room - len(self._line) + i
            dancer.go_to(PLACES[room][bool(subjects)][place], position)
        for dancer in (*self._line, *self._off):
            x, lift = dancer.wants(position)
            dancer.x = _towards(dancer.x, x, FASTEST_X * elapsed)
            dancer.lift = _towards(dancer.lift, lift, FASTEST_Y * elapsed)
        self._off = [dancer for dancer in self._off
                     if (dancer.down < 1.0 if dancer.cut else dancer.x < dancer.goal)]
        self._hide(elapsed, lambda dancer: "ducklings" in subjects or dancer.name in subjects
                   or (dancer.cut and dancer in self._off)
                   or (bool(subjects) and abs(dancer.goal - 0.5) < IN_THE_WAY))

    def _come_in(self, position: float, subjects: set[str]) -> None:
        """Send those on their way who are to go, and the next one in if there is room."""
        art = self._engine.art
        for dancer in self._off:
            dancer.go_to(1.0 + self._half(dancer), position)
        if position < self._come_at or len(self._line) >= self._room():
            return
        here = {dancer.name for dancer in (*self._line, *self._off)} | subjects
        met = self._engine.friends_met
        for i in range(len(met)):
            name = met[(self._next + i) % len(met)]
            if name not in here and art.dancer(name) is not None:
                self._next = (self._next + i + 1) % len(met)
                dancer = _Dancer(name, art, 0.0)
                if dancer.cut:
                    dancer.x = dancer.goal = CUT_KEEPS
                    dancer.down = 1.0
                else:
                    dancer.x = dancer.goal = -self._half(dancer)
                self._line.insert(0, dancer)
                self._come_at = position + COME_EVERY
                return

    def _half(self, dancer: _Dancer) -> float:
        return dancer.idle.get_width() / 2 / self._engine.layout.w + MARGIN

    def _hide(self, elapsed: float, hidden) -> None:
        for dancer in (*self._line, *self._off):
            if hidden(dancer):
                dancer.down = min(1.0, dancer.down + elapsed / DOWN_SECONDS)
            else:
                dancer.down = max(0.0, dancer.down - elapsed / UP_SECONDS)

    def _jump(self, now: float) -> float:
        n, into = divmod((now - self._finale - JUMP_AFTER) / JUMP_SECONDS, 1.0)
        return JUMP * math.sin(math.pi * into) if 0 <= n < JUMPS else 0.0

    # --------------------------------------------------------------- picture

    def _at(self, dancer: _Dancer) -> tuple[pygame.Rect, int]:
        """Its picture's rectangle and the ground it stands on."""
        lay, way = self._engine.layout, self._engine.idle_show.way
        x = round(dancer.x * lay.w)
        ground = round(way[max(0, min(lay.w - 1, x))])
        rect = dancer.idle.get_rect()
        lift, sink = (dancer.lift * CUT_LIFT, CUT_SINK) if dancer.cut else (dancer.lift, 0.0)
        rect.midbottom = x, ground + round((sink - lift) * lay.h)
        if dancer.down > 0.0:
            rect.y += round((ground - rect.top) * dancer.down * dancer.down)
        return rect, ground

    def draw(self, surface: pygame.Surface, now: float, tone) -> None:
        """Nothing is drawn below the ground a dancer stands on; the engine lays the bank's lip
        over them afterwards."""
        art, stepping = self._engine.art, self._finale is None and int(self._position) % 2 == 1
        for dancer in (*self._off, *self._line):
            rect, ground = self._at(dancer)
            shown = pygame.Rect(0, 0, rect.w, min(rect.h, ground - rect.top))
            if shown.h > 0:
                surface.blit(tone(dancer.step if stepping else dancer.idle), rect, shown)
        for rect in self.bounds(now):
            art.cover_low(surface, rect)
