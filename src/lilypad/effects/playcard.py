"""The picture on the parent's "Today\u2019s play" card: the last page of the picture book.

The session is the story. A hero duration reads on into one sentence; below it a single annotated
"play ribbon" shows every key press along played time (broken where play stopped, tented where a
party ran, a dimension line under the longest stretch). The animals met most stand beside it, and
the alphabet closes the page as two shelves: found animals in colour, the rest still in shadow.
Everything is laid out on a 1920x1080 grid, scaled uniformly and letterboxed.

Emphasis grammar, the same everywhere: gold is the one to look at, moonlit blue is context, pink is
only ever a party.

``build_card`` draws the card once, as an opaque ``base`` plus a few cropped ``layers`` that the
exit path (``lilypad.summary``) stages in over the first ``ENTRANCE_SECONDS``. The static card is
*defined* as the base with every layer at rest (``CardBuild.final``), so the last frame of the
entrance and the card that then holds are the same pixels by construction. Each section is one
drawing function that works on any target, so ``_render_flat`` can draw the same marks straight
onto the page to prove the layers cost nothing.

Everything here is pure drawing: no clock, no randomness of its own, nothing written to disk. It
runs on the exit path, so ``halt()`` is polled between units of work (before every animal picture
and every section) and a build that is told to stop returns ``None`` at once. A section that fails
is logged and left out; the rest of the card is still shown.
"""

from __future__ import annotations

import bisect
import copy
import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass

import pygame

from . import album, animal_art, painted, typeface
from .animal_specs import SPECS, STENCILS
from .animals import ANIMAL_LETTERS

log = logging.getLogger(__name__)

DESIGN_W, DESIGN_H = 1920, 1080
ENTRANCE_SECONDS = 1.2          # every layer is at rest by this time

# --- ink -------------------------------------------------------------------
MOON = (232, 232, 214)
SOFT = (174, 190, 214)          # secondary text
FAINT = (130, 150, 182)         # letters still to find
GOLD = (242, 196, 107)
BLUE = (112, 141, 184)          # context marks
LOTUS = (219, 112, 147)
RULE = (84, 108, 142)
GROUND = (103, 128, 164)        # the line a sitting stands on: a step quieter than the bars
NIGHT = (10, 15, 30)
DISC = (42, 70, 106)
SHADOW = (66, 90, 126)          # an animal nobody has met yet

# --- type scale (design px) --------------------------------------------------
HERO, UNIT, TITLE, HEAD, BODY, LABEL = 188, 84, 44, 34, 32, 26

# --- grid --------------------------------------------------------------------
LEFT, RIGHT = 150, 1770
MOON_AT, MOON_GLOW = (575, 148), 90     # the painted moon: nothing is written inside its glow
TITLE_Y, HERO_Y, GROUND_Y = 200, 374, 420       # GROUND_Y: sentence, last list row, favourite's feet
FIGURE = pygame.Rect(958, 156, 262, GROUND_Y - 156)
LIST_X, ROW = 1262, 55
RIBBON_HEAD_Y, FLAG_Y = 490, 529                # heading; party flags above their tents
PLOT_TOP, BASE = 540, 650                       # tent top; foot of the bars
BAR_MAX = 96
AXIS_Y, SPAN_Y = 682, 712                       # baselines: time labels; the longest stretch
SHELF_HEAD_Y, SHELVES = 777, (849, 926)
SHELF_BOX = (90, 56)                            # every shelf figure fits this box
WASH, FAINT_WASH = 30, 26                       # alpha of a party's wash; when parties crowd

_HOVER = {"flyer", "swimmer", "floater"}     # drawn off the ground; so is a painted bird, on the wing
# Where each painted head is, for the round list portraits: centre (fractions of the frame's width and
# height) and radius (fraction of its height). Picked by looking; an animal without a row uses its eye.
_FACE = {
    "alligator": (0.72, 0.33, 0.43), "bear": (0.67, 0.31, 0.27), "brachiosaurus": (0.79, 0.16, 0.13),
    "cow": (0.50, 0.36, 0.39), "duck": (0.50, 0.34, 0.29), "elephant": (0.59, 0.37, 0.36),
    "fox": (0.65, 0.29, 0.24), "giraffe": (0.69, 0.16, 0.14), "horse": (0.72, 0.26, 0.21),
    "iguana": (0.75, 0.28, 0.25), "jellyfish": (0.49, 0.31, 0.32), "koala": (0.56, 0.32, 0.33),
    "lion": (0.63, 0.31, 0.30), "monkey": (0.66, 0.31, 0.26), "narwhal": (0.67, 0.45, 0.39),
    "owl": (0.78, 0.63, 0.19), "pig": (0.50, 0.39, 0.46), "pterodactyl": (0.69, 0.48, 0.31),
    "quail": (0.77, 0.40, 0.28), "rabbit": (0.53, 0.31, 0.27), "sheep": (0.50, 0.35, 0.34),
    "stegosaurus": (0.82, 0.41, 0.19), "trex": (0.66, 0.23, 0.24), "triceratops": (0.67, 0.35, 0.33),
    "unicorn": (0.69, 0.27, 0.23), "velociraptor": (0.72, 0.22, 0.17), "whale": (0.72, 0.44, 0.39),
    "xrayfish": (0.71, 0.48, 0.34), "yak": (0.72, 0.30, 0.26), "zebra": (0.69, 0.28, 0.23),
}
_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
          "nineteen", "twenty")

_NAMES = {"trex": "T. rex", "xrayfish": "X-ray fish"}

#: Set to a list by a layout check to record ``(tag, rect)`` for every mark drawn.
TRACE: list | None = None


class _Halted(Exception):
    """``halt()`` said stop; caught only by ``build_card``."""


@dataclass(frozen=True)
class Layer:
    """One piece of the card that arrives on its own."""

    name: str
    surface: pygame.Surface     # per-pixel alpha, cropped to its content's bounding box
    pos: tuple[int, int]        # top-left on the card when at rest
    start: float                # seconds after the card first appears
    duration: float             # > 0; start + duration <= ENTRANCE_SECONDS
    rise: int = 0               # px it travels upwards while fading in
    slide: int = 0              # px it travels leftwards (enters from the right) while fading in
    wipe: bool = False          # True: revealed left to right instead of faded


@dataclass(frozen=True)
class CardBuild:
    base: pygame.Surface        # opaque, full size: the backdrop and its shade, nothing else
    layers: tuple[Layer, ...] = ()      # in draw order

    def final(self) -> pygame.Surface:
        """The static card: base with every layer at rest."""
        card = self.base.copy()
        for layer in self.layers:
            card.blit(layer.surface, layer.pos)
        return card


def animal_title(name: str) -> str:
    return _NAMES.get(name, name.replace("_", " ").title())


def format_duration(seconds: float) -> str:
    """Parent-friendly time: ``0 min``, ``<1 min``, ``42 min``, ``1 h 05 min``."""
    seconds = max(0.0, float(seconds)) if math.isfinite(seconds) else 0.0
    if seconds <= 0:
        return "0 min"
    if seconds < 60:
        return "<1 min"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d} min"


def _count(n: int, one: str, many: str) -> str:
    word = _WORDS[n] if 0 <= n < len(_WORDS) else str(n)
    return f"{word} {one if n == 1 else many}"


def _stopped(halt) -> bool:
    """Ask whether to stop. A check that cannot answer counts as yes: this is the exit path."""
    if halt is None:
        return False
    try:
        return bool(halt())
    except Exception:
        log.exception("Today's play: the stop check failed; giving up the card")
        return True


class _Page:
    """The design-grid transform plus the few drawing verbs used here. All coordinates are card
    pixels; ``on`` retargets the same page to a layer whose top-left sits at ``origin``."""

    def __init__(self, surface: pygame.Surface, root, halt=None) -> None:
        self.size = w, h = surface.get_size()
        self.surface, self.root, self._halt = surface, root, halt
        self.origin = (0, 0)
        self.s = min(w / DESIGN_W, h / DESIGN_H)
        self.ox, self.oy = (w - DESIGN_W * self.s) / 2, (h - DESIGN_H * self.s) / 2

    def on(self, surface: pygame.Surface, origin: tuple[int, int]) -> "_Page":
        page = copy.copy(self)
        page.surface, page.origin = surface, origin
        return page

    def rest(self) -> None:
        if _stopped(self._halt):
            raise _Halted

    def x(self, v: float) -> int:
        return round(self.ox + v * self.s)

    def y(self, v: float) -> int:
        return round(self.oy + v * self.s)

    def n(self, v: float) -> int:
        return max(1, round(v * self.s))

    def rect(self, x: float, y: float, w: float, h: float) -> pygame.Rect:
        left, top = self.x(x), self.y(y)
        return pygame.Rect(left, top, self.x(x + w) - left, self.y(y + h) - top)

    def note(self, tag: str, rect) -> None:
        if TRACE is not None:
            TRACE.append((tag, pygame.Rect(rect)))

    def font(self, role: str, size: float) -> pygame.font.Font:
        return typeface.font(role, self.n(size), self.root)

    def blit(self, tag, image, topleft, area=None):
        self.surface.blit(image, (topleft[0] - self.origin[0], topleft[1] - self.origin[1]), area)
        if tag:
            self.note(tag, (topleft, area.size if area else image.get_size()))

    def fill(self, tag, colour, rect):
        """An opaque rectangle."""
        rect = pygame.Rect(rect)
        self.surface.fill(colour, rect.move(-self.origin[0], -self.origin[1]))
        if tag:
            self.note(tag, rect)

    def text(self, tag, face, text, colour, px: int, base: int, align="left"):
        """Text on a baseline, its ink flush with ``px``. Returns the ink rect."""
        image = typeface.render(face, text, colour)
        ink = image.get_bounding_rect()
        left = px - {"left": ink.left, "right": ink.right, "center": ink.centerx}[align]
        top = base - face.get_ascent()
        self.blit(None, image, (left, top))
        rect = ink.move(left, top)
        self.note(tag, rect)
        return rect

    def heading(self, fact: str, context: str, px: int, base: int, room: int, draw: bool = True) -> int:
        """A section heading in the storybook face: the fact, then its context running on. The
        context is dropped if a fallback font would push it out of ``room``. Returns the right
        edge; with ``draw`` off it only measures."""
        face = self.font("heading", HEAD)
        space = face.size(" ")[0] + self.n(3)
        if not draw:
            right = px + face.size(fact)[0]
            return right + space + face.size(context)[0] if context and right + space + face.size(
                context)[0] <= px + room else right
        right = self.text("heading", face, fact, MOON, px, base).right
        if context and right + space + face.size(context)[0] <= px + room:
            right = self.text("heading", face, context, SOFT, right + space, base).right
        return right

    def creature(self, name: str, box: tuple[int, int], dim: bool = False) -> pygame.Surface:
        self.rest()
        return _creature(name, box, dim=dim, root=self.root)


# --------------------------------------------------------------------------
# Small shapes (built large, smoothed down)
# --------------------------------------------------------------------------

def _disc(d: int, colour) -> pygame.Surface:
    big = d * 4
    image = pygame.Surface((big, big), pygame.SRCALPHA)
    image.fill((*colour, 0))
    pygame.draw.circle(image, (*colour, 255), (big // 2, big // 2), big // 2)
    return pygame.transform.smoothscale(image, (d, d))


def _pill(w: int, h: int, colour) -> pygame.Surface:
    """A bar with a rounded right end and a square left end."""
    image = pygame.Surface((w, h), pygame.SRCALPHA)
    cap = _disc(h, colour)
    if w <= h:
        image.blit(cap, (w - h, 0))
        return image
    image.blit(cap, (w - h, 0))
    image.fill((*colour, 255), (0, 0, w - h // 2, h))
    return image


def _burst(d: int, colour) -> pygame.Surface:
    """A small eight-ray firework."""
    big = d * 4
    image = pygame.Surface((big, big), pygame.SRCALPHA)
    image.fill((*colour, 0))
    c = big / 2
    for i in range(8):
        a = math.pi * i / 4
        near, far = big * 0.17, big * (0.46 if i % 2 == 0 else 0.36)
        dot = big * 0.055
        p, q = ((c + math.cos(a) * r, c + math.sin(a) * r) for r in (near, far))
        nx, ny = -math.sin(a) * dot, math.cos(a) * dot
        pygame.draw.polygon(image, (*colour, 255), [(p[0] + nx, p[1] + ny), (q[0] + nx, q[1] + ny),
                                                    (q[0] - nx, q[1] - ny), (p[0] - nx, p[1] - ny)])
        for point in (p, q):
            pygame.draw.circle(image, (*colour, 255), point, dot)
    return pygame.transform.smoothscale(image, (d, d))


def _cap(d: int, colour, wash: int = 0) -> pygame.Surface:
    """The rounded top of a bar. Under a party the wash is worked into the cap itself (each pixel
    is the exact "cap over wash"), because blending two translucent marks on an empty layer is not
    the same as blending them on the page."""
    cap = _disc(d, colour).subsurface((0, 0, d, max(1, d // 2)))
    if not wash:
        return cap
    image = pygame.Surface(cap.get_size(), pygame.SRCALPHA)
    under = wash / 255
    for y in range(cap.get_height()):                    # a few dozen pixels, once per colour
        for x in range(d):
            over = cap.get_at((x, y)).a / 255
            rest = under * (1 - over)
            alpha = over + rest
            image.set_at((x, y), (*(round((c * over + w * rest) / alpha) for c, w in zip(colour, LOTUS)),
                                  round(alpha * 255)))
    return image


# --------------------------------------------------------------------------
# Ground
# --------------------------------------------------------------------------

def _gradient(size) -> pygame.Surface:
    w, h = size
    surface = pygame.Surface(size)
    top, bottom = (12, 19, 38), (30, 50, 74)
    for y in range(h):
        k = y / max(1, h - 1)
        pygame.draw.line(surface, tuple(round(a + (b - a) * k) for a, b in zip(top, bottom)),
                         (0, y), (w, y))
    return surface


def _shade(page: _Page) -> None:
    """Deepen the page inside the painted border, feathered so it has no edge. The top is left
    clear for the moon."""
    small = pygame.Surface((96, 54), pygame.SRCALPHA)
    small.fill((*NIGHT, 0))
    steps = 9
    for i in range(1, steps + 1):
        k = i / steps
        alpha = round(108 * k * k * (3 - 2 * k))
        small.fill((*NIGHT, alpha), (4 + i // 2, 7 + i * 2, 88 - 2 * (i // 2), 43 - i * 2 - i // 2))
    w, h = page.n(DESIGN_W), page.n(DESIGN_H)
    page.surface.blit(pygame.transform.smoothscale(small, (w, h)), (page.x(0), page.y(0)))


def _hush(page: _Page, x: int, y: int, w: int, h: int) -> None:
    """Paint out the sky's bright specks where text will sit. Each pixel is held to just above a
    blurred copy of the patch, so the stars go and the brushwork stays, with no visible edge."""
    rect = pygame.Rect(page.x(x), page.y(y), page.n(w), page.n(h)).clip(page.surface.get_rect())
    if rect.w < 24 or rect.h < 24:
        return
    tiny = pygame.transform.smoothscale(page.surface.subsurface(rect), (max(2, w // 60), max(2, h // 60)))
    ceiling = pygame.transform.smoothscale(tiny, rect.size)
    ceiling.fill((9, 9, 9), special_flags=pygame.BLEND_RGB_ADD)
    page.surface.blit(ceiling, rect, special_flags=pygame.BLEND_RGB_MIN)


def _lift_star(card: pygame.Surface, at: tuple[int, int], up: int) -> None:
    """Paint one border star out with the sky ``up`` px above it. Positions are the painting's own,
    so this holds at any window shape."""
    kx, ky = card.get_width() / DESIGN_W, card.get_height() / DESIGN_H
    r = 24
    patch = pygame.Rect(round((at[0] - r) * kx), round((at[1] - r) * ky), max(1, round(2 * r * kx)),
                        max(1, round(2 * r * ky)))
    sky = pygame.Surface(patch.size, pygame.SRCALPHA)
    sky.blit(card, (0, 0), patch.move(0, -round(up * ky)))
    mask = pygame.Surface((48, 48), pygame.SRCALPHA)
    mask.fill((255, 255, 255, 0))
    pygame.draw.circle(mask, (255, 255, 255, 255), (24, 24), 19)
    mask = pygame.transform.smoothscale(pygame.transform.gaussian_blur(mask, 2), patch.size)
    sky.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    card.blit(sky, patch)


# --------------------------------------------------------------------------
# Animals
# --------------------------------------------------------------------------

def _painted(name: str) -> bool:
    return animal_art.resolved_mode(name) == "painted"


def _creature(name: str, box: tuple[int, int], *, dim: bool = False, root=None) -> pygame.Surface:
    """The one place an animal picture is made: the whole figure, trimmed to its ink and scaled
    into ``box``; with ``dim``, its silhouette. (Animal art always comes from the app's own kit,
    whatever ``root`` the page's backdrop and fonts use.)"""
    try:
        if _painted(name):
            art = painted.native_frame(name)     # held by the app; read here, never drawn on
        else:
            art = animal_art.animal_sprite(name, 256)
    except Exception as exc:                 # one bad frame costs that picture only
        log.warning("No figure for %s: %s", name, exc)
        art = album.portrait(name, max(8, min(box)))
    ink = art.get_bounding_rect()
    if not ink.w or not ink.h:
        return pygame.Surface((1, 1), pygame.SRCALPHA)
    trimmed = pygame.Surface(ink.size, pygame.SRCALPHA)
    trimmed.blit(art, (0, 0), ink)
    k = min(box[0] / ink.w, box[1] / ink.h)
    figure = pygame.transform.smoothscale(trimmed, (max(1, round(ink.w * k)), max(1, round(ink.h * k))))
    if dim:
        figure.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MULT)
        figure.fill((*SHADOW, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return figure


def _head_plan(name: str, d: int) -> tuple[tuple[int, int], pygame.Rect]:
    """How to get a ``d`` px head square out of ``_creature``: the box to ask for and the square
    within (or overhanging) the figure that comes back."""
    try:
        if _painted(name):
            frame = painted.native_frame(name)
            w, h = frame.get_size()
            cx, cy, radius = _FACE.get(name, (*painted.eye_at(name), album.HEAD_FRACTION / 2))
            side = 2 * radius * h / 0.94                     # a little air round the head
            left, top = cx * w - side / 2, cy * h - side / 2
        else:
            frame = animal_art.animal_sprite(name, 256)
            w, h = frame.get_size()
            side = min(w, h)                 # side-on art faces right: take the front
            left, top = max(0, w - h), 0
            stencil = STENCILS.get(name) if animal_art.resolved_mode(name) == "traced" else None
            if stencil is not None:          # a long, low animal: keep its eye inside the round
                left = max(0.0, min(left, stencil.eye_at[0] * w - side * 0.3))
        ink = frame.get_bounding_rect()
        k = d / side
        box = max(1, round(ink.w * k)), max(1, round(ink.h * k))
        return box, pygame.Rect(round((left - ink.x) * k), round((top - ink.y) * k), d, d)
    except Exception as exc:
        log.warning("No head crop for %s: %s", name, exc)
        return (d, d), pygame.Rect(0, 0, d, d)


def _drop_islands(art: pygame.Surface, mask: pygame.Surface) -> None:
    """Erase what the round crop cut loose from the head (a tail tip, a wing feather)."""
    seen = art.copy()
    seen.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    stray = pygame.mask.from_surface(seen, 40)
    if not stray.count():
        return
    head = stray.connected_component()
    stray.erase(head, (0, 0))
    if stray.count():
        grown = stray.convolve(pygame.mask.Mask((3, 3), fill=True))     # take their soft edges too
        grown.erase(head, (1, 1))
        grown.to_surface(art, setcolor=(0, 0, 0, 0), unsetcolor=None, dest=(-1, -1))


def _medallion(page: _Page, name: str, d: int, mask: pygame.Surface) -> pygame.Surface:
    """A borderless round portrait."""
    page.rest()
    box, head = _head_plan(name, d)
    art = pygame.Surface((d, d), pygame.SRCALPHA)
    art.blit(page.creature(name, box), (-head.x, -head.y))
    _drop_islands(art, mask)
    image = pygame.Surface((d, d), pygame.SRCALPHA)
    image.fill((*DISC, 255))
    image.blit(art, (0, 0))
    image.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return image


def _hovers(name: str) -> bool:
    spec = SPECS.get(name)
    if spec is None:
        return False
    return spec.build in _HOVER or (spec.build == "bird" and _painted(name))


# --------------------------------------------------------------------------
# Title, time and sentence
# --------------------------------------------------------------------------

def _title(page: _Page) -> None:
    page.text("title", page.font("heading", TITLE), "Today\u2019s play", MOON, page.x(LEFT), page.y(TITLE_Y))


def _hero(page: _Page, value: str, sentence: str) -> None:
    """Big figures, small units, one baseline; then the sentence they begin."""
    _title(page)
    tokens = re.findall(r"[<\d]+|[^\s\d<]+", value)
    room, k = page.n(FIGURE.x - LEFT - 40), 1.0
    base = page.y(HERO_Y)
    moon, glow = (page.x(MOON_AT[0]), page.y(MOON_AT[1])), page.n(MOON_GLOW)

    def lay(big, unit) -> list:
        """Each token with its face and the x its ink starts at."""
        px, out = page.x(LEFT), []
        for i, token in enumerate(tokens):
            digits = not token[0].isalpha()
            face = big if digits else unit
            if i:
                px += page.n(34 if digits else 20)
            ink = typeface.render(face, token, MOON).get_bounding_rect()
            out.append((token, face, px, ink.move(px - ink.left, base - face.get_ascent())))
            px += ink.w
        return out

    while True:                              # a long session shrinks to fit, and to clear the moon
        big, unit = page.font("display", HERO * k), page.font("display", UNIT * k)
        width = sum((unit if t[0].isalpha() else big).size(t)[0] + page.n(20) for t in tokens)
        marks = lay(big, unit)
        lit = any(math.hypot(max(r.left, min(moon[0], r.right)) - moon[0],
                             max(r.top, min(moon[1], r.bottom)) - moon[1]) < glow for *_, r in marks)
        if (width <= room and not lit) or k < 0.6:
            break
        k -= 0.05 if width > room else 0.02
    for token, face, px, _ in marks:
        page.text("hero", face, token, MOON, px, base)
    face = typeface.fit("text", sentence, room, page.n(BODY), floor=8, root=page.root)
    page.text("sentence", face, sentence, SOFT, page.x(LEFT), page.y(GROUND_Y))


# --------------------------------------------------------------------------
# The favourite and the ranked list
# --------------------------------------------------------------------------

def _favourites(page: _Page, counts: dict) -> None:
    """The animals met most, on one baseline, with the first one standing beside them. The list
    hangs from its last row, which shares the ground line with the favourite's feet."""
    ranked = sorted(counts.items(), key=lambda item: -item[1])[:4]     # stable: first seen wins ties
    if not ranked:
        return
    first = GROUND_Y - ROW * (len(ranked) - 1)
    page.heading("Met most often", f"of {len(counts)} animals" if len(counts) > 4 else "",
                 page.x(LIST_X), page.y(first - ROW), page.x(RIGHT) - page.x(LIST_X))
    regular, strong = page.font("text", LABEL), page.font("strong", LABEL)
    d, h, gap = page.n(48), page.n(12), page.n(14)
    names_x = page.x(LIST_X + 64)
    widest = max(page.n(96), *(strong.size(animal_title(name))[0] for name, _ in ranked))
    widest = min(widest, page.n(220))
    bars_x = names_x + widest + page.n(20)
    peak = max(1, ranked[0][1])
    unit = " time" if peak == 1 else " times"      # said once, on the first row
    room = page.x(RIGHT) - bars_x - strong.size(f"{peak:,}{unit}")[0] - gap
    if room < h:                                   # a tiny card: the figure alone, kept on the page
        unit = ""
        room = page.x(RIGHT) - bars_x - strong.size(f"{peak:,}")[0] - gap
    mask = _disc(d, (255, 255, 255))
    for i, (name, times) in enumerate(ranked):
        top = i == 0                           # gold is the one standing, even in a tie
        ink = MOON if top else SOFT
        base = page.y(first + i * ROW)
        middle = base - page.n(9)
        page.blit("medallion", _medallion(page, name, d, mask), (page.x(LIST_X), middle - d // 2))
        face = typeface.fit("strong" if top else "text", animal_title(name), widest, page.n(LABEL),
                            floor=8, root=page.root)
        page.text("name", face, animal_title(name), ink, names_x, base)
        bar = _pill(max(h, round(room * times / peak)), h, GOLD if top else BLUE)
        page.blit("bar", bar, (bars_x, middle - h // 2))
        page.text("count", strong if top else regular, f"{times:,}{unit if top else ''}", ink,
                  bars_x + bar.get_width() + gap, base)
    _stand(page, ranked[0][0])


def _stand(page: _Page, name: str) -> None:
    """The favourite on its ground line; flyers and swimmers hover over a smaller, fainter shadow."""
    hover = _hovers(name)
    lift = page.n(26) if hover else 0
    # flyers and swimmers are all wing and body, so they get a smaller box to weigh the same
    box = (page.n(230), page.n(208)) if hover else (page.n(FIGURE.w), page.n(FIGURE.h))
    art = page.creature(name, box)
    cx, ground = page.x(FIGURE.centerx), page.y(GROUND_Y)
    page.fill("footline", RULE, (page.x(FIGURE.x - 14), ground, page.n(FIGURE.w + 28), page.n(2)))
    left, wide = cx - art.get_width() // 2, art.get_width()
    if hover:                                  # below it, small and faint, lying on the ground
        mid, w, h, dark, drop = cx, round(wide * 0.5), page.n(22), 130, page.n(1)
    else:                                      # under the feet, wherever they are in the figure
        sole = max(1, art.get_height() // 10)
        feet = art.subsurface((0, art.get_height() - sole, wide, sole)).get_bounding_rect(min_alpha=128)
        mid, w = left + feet.centerx, feet.w + page.n(56)
        h, dark, drop = page.n(22), 205, page.n(2)
    small = pygame.Surface((64, 24), pygame.SRCALPHA)
    small.fill((*NIGHT, 0))
    pygame.draw.ellipse(small, (*NIGHT, dark), (7, 6, 50, 12))
    small = pygame.transform.gaussian_blur(small, 3)
    w, h = max(8, w), max(4, h)
    page.blit("shadow", pygame.transform.smoothscale(small, (w, h)), (mid - w // 2, ground + drop - h // 2))
    page.blit("figure", art, (left, ground + (0 if hover else page.n(3)) - lift - art.get_height()))


# --------------------------------------------------------------------------
# The play ribbon
# --------------------------------------------------------------------------

class _Ribbon:
    """Where everything on the ribbon goes. Played time is laid out sitting by sitting in columns
    of equal length; each sitting owns the columns it needs, so a bar, a tent, a time label and the
    gold of the longest stretch always agree about which side of a gap they are on."""

    def __init__(self, page: _Page, stats) -> None:
        self.total, self.presses, self.parties = stats.time_played, stats.presses, stats.parties
        self.streak, self.sittings = stats.longest_streak, stats.sittings
        line = stats.timeline(1)
        full = page.x(RIGHT) - page.x(LEFT)
        self.x0 = page.x(LEFT)
        cuts, kept = list(line.breaks), stats.press_runs()
        # A gap has to be seen from across the room. When there are more breaks than gaps that
        # wide can fit (or the stats kept only the newest of them) none is drawn, and the
        # heading says so instead of promising a gap for every stop.
        self.broken = (0 < len(cuts) <= min((RIGHT - LEFT) // 4 // 10, full // 4)   # and a pixel for each
                       and self.sittings == len(cuts) + 1 == len(kept))
        apart = self.broken or (not cuts and len(kept) == 1)
        if not self.broken:
            cuts = []
        gap = min(page.n(40), full // 4 // len(cuts)) if cuts else 0
        room = max(len(cuts) + 1, (full - gap * len(cuts)) // page.n(12))   # columns there is width for
        self.marks = marks = [0.0, *cuts, 1.0]             # where each sitting starts and ends
        if apart:
            # A column is a whole number of the stats' own slices, counted from its sitting's
            # start. So a bar holds whole key presses, none of them borrowed from across a gap,
            # and equal counts draw equal bars.
            fine = stats.bucket_seconds
            need = [max(len(run), int((b - a) * self.total / fine) + 1)
                    for run, a, b in zip(kept, marks, marks[1:])]
            group, most = 1, max(need)         # the fewest slices to a column that still fit
            while group < most:
                middle = (group + most) // 2
                if sum(-(-n // middle) for n in need) <= room:
                    most = middle
                else:
                    group = middle + 1
            columns = [-(-n // group) for n in need]
            self.per = group * fine                        # seconds of play in one column
            values: list[float] = []
            for run, count in zip(kept, columns):
                column = [0.0] * count
                for j, presses in enumerate(run):
                    column[min(count - 1, j // group)] += presses
                values += column
        else:
            # Too many sittings to stand apart: one unbroken ribbon, the presses spread along it.
            columns = [min(room, int(self.total / stats.bucket_seconds) + 1)]
            self.per = self.total / columns[0]
            values = list(stats.timeline(columns[0]).presses)
        self.bounds = bounds = [sum(columns[:i]) for i in range(len(columns) + 1)]
        self.edges = bounds[1:-1]                          # the column each gap comes before
        self.bins = bins = bounds[-1]
        self.gap, self.values, self.peak = gap, values, max(values)
        # a short session keeps its bars together instead of stretching across the page
        width = min(full, max(page.n(240), bins * page.n(40)) + gap * len(cuts))
        self.x1 = self.x0 + width
        self.pitch = (width - gap * len(cuts)) / bins
        self.thick = max(1, min(page.n(8), round(self.pitch * 0.66), int(self.pitch) - 1))
        self.base, self.top = page.y(BASE), page.y(PLOT_TOP)
        self.runs = [(self.at(a, True), self.at(b)) for a, b in zip(bounds, bounds[1:])]

        # The longest stretch is one whole sitting. Without gaps it is only its place in time.
        self.first = self.last = 0
        if line.longest and self.sittings > 1:
            if self.broken:
                i = min(range(len(columns)), key=lambda i: abs(marks[i] - line.longest[0]))
                self.first, self.last = bounds[i], bounds[i + 1]
            else:
                self.first = min(bins - 1, int(self.slot(line.longest[0])))
                self.last = max(self.first + 1, min(bins, math.ceil(self.slot(line.longest[1]))))

        self.tents: list[tuple[int, int]] = []             # each inside the sitting it was earned in
        for start, end in sorted(line.parties, key=lambda p: p[1]):
            i = self._sitting((start + end) / 2)
            if end <= start and i and marks[i] >= start:   # no length, right on a break:
                i -= 1                                     # it was earned before the pause
            # every column the music touched, so a press made during a party stands under its tent
            a = min(bounds[i + 1] - 1, max(bounds[i], math.floor(self.slot(start) + 1e-6)))
            b = min(bounds[i + 1], max(a + 1, math.ceil(self.slot(end) - 1e-6)))
            a, b = self.at(a, True), self.at(b)
            if self.tents and a < self.tents[-1][1]:
                self.tents[-1] = (min(a, self.tents[-1][0]), max(b, self.tents[-1][1]))
            else:
                self.tents.append((a, b))
        # Each party is named on the ribbon if every name fits its own tent; otherwise the marks
        # carry the burst alone and the heading gives the total.
        label, strong, face = page.font("text", LABEL), page.font("strong", LABEL), page.font("heading", HEAD)
        self.icon = page.n(26)
        self.flag = self.icon + page.n(8) + label.size("Party")[0]
        self.named = self.parties == len(self.tents) and all(b - a >= self.flag for a, b in self.tents)

        # The heading line: the presses, then whatever could not be written on its own mark.
        edge, step = page.x(RIGHT), page.n(44)
        self.total_text = f"{self.parties:,} part{'y' if self.parties == 1 else 'ies'}"

        def line_up(note: str) -> int:
            """Set the heading for this context; the x its words (and the party total) reach."""
            count = _presses(self.presses)
            gap = face.size(" ")[0] + page.n(3)
            if self.x0 + face.size(count + ",")[0] + gap + face.size(note)[0] > edge:
                note = ""                      # it would be dropped at the page's edge: no comma either
            self.note, self.total_at = note, None
            self.head = count + ("," if note else "")
            right = page.heading(self.head, note, self.x0, page.y(RIBBON_HEAD_Y), edge - self.x0, draw=False)
            if self.parties and not self.named:
                self.total_at = right + step
                right = self.total_at + self.icon + page.n(10) + face.size(self.total_text)[0]
            return right

        context = ("with a gap wherever play stopped" if self.broken
                   else "with the pauses closed up" if self.sittings > 1 else "")
        right = line_up(context)
        # The longest stretch is written in the break of its own bracket. A bracket too short
        # for the words still takes the figure, and a key in the heading names the mark; one
        # too short even for that leaves both to the key. The heading's words about the gaps
        # give way to the key if they must.
        self.span: tuple[int, int] | None = None
        self.words, self.value = "Longest stretch ", format_duration(self.streak)
        self.inline = self.valued = False
        self.key_at, self.key_wide = None, page.n(28)
        if self.last > self.first:
            self.span = a, b = self.at(self.first, True), self.at(self.last)
            wide = label.size(self.words)[0] + strong.size(self.value)[0]
            # each part rounds on its own when drawn, so the sum is checked both ways
            self.inline = b - a >= wide + 2 * max(page.n(14 + 20), page.n(14) + page.n(20))
            if not self.inline:
                self.valued = b - a >= strong.size(self.value)[0] + 2 * max(page.n(14 + 8), page.n(14) + page.n(8))
                said = self.words.strip() if self.valued else self.words + self.value
                need_px = self.key_wide + page.n(12) + face.size(said)[0] + page.n(6)
                if right + step + need_px > edge and self.note:
                    if line_up("") + step + need_px <= edge:
                        right = line_up("")
                    else:
                        right = line_up(context)
                if right + step + need_px <= edge:
                    self.key_at = right + step
                else:                          # a figure with nothing to name it says nothing
                    self.valued = False

    def _sitting(self, f: float) -> int:
        """Which sitting a moment belongs to; on a break, the one that starts there."""
        return min(len(self.marks) - 2, max(0, bisect.bisect_right(self.marks, f) - 1))

    def slot(self, f: float) -> float:
        """A moment (a fraction of played time) as a position counted in columns: so many
        seconds into its own sitting, at ``per`` seconds a column."""
        i = self._sitting(f)
        into = max(0.0, f - self.marks[i]) * self.total / self.per
        return self.bounds[i] + min(float(self.bounds[i + 1] - self.bounds[i]), into)

    def at(self, slot: float, opening: bool = False) -> int:
        """Card x of a position counted in columns. On a gap, ``opening`` picks its far side."""
        before = sum(1 for e in self.edges if e < slot or (opening and e == slot))
        return self.x0 + round(slot * self.pitch) + before * self.gap      # every gap the same width


def _presses(n: int) -> str:
    return f"{n:,} key press{'es' if n != 1 else ''}"


def _axis(page: _Page, r: _Ribbon) -> None:
    """The ribbon's heading, the ground each sitting stands on and the time under it."""
    head, face = page.y(RIBBON_HEAD_Y), page.font("heading", HEAD)
    page.heading(r.head, r.note, r.x0, head, page.x(RIGHT) - r.x0)
    if r.total_at is not None:                 # the total belongs to the heading, not to a mark
        page.blit("burst", _burst(r.icon, LOTUS), (r.total_at, head - page.n(24)))
        page.text("heading", face, r.total_text, MOON, r.total_at + r.icon + page.n(10), head)
    if r.key_at is not None:                   # a little bracket, then what the gold one means
        thin, up, y = page.n(2), page.n(8), head - page.n(8)
        page.fill("span", GOLD, (r.key_at, y, r.key_wide, thin))
        page.fill("span", GOLD, (r.key_at, y - up, thin, up))
        page.fill("span", GOLD, (r.key_at + r.key_wide - thin, y - up, thin, up))
        px = page.text("longest", face, r.words.strip(), SOFT, r.key_at + r.key_wide + page.n(12), head).right
        if not r.valued:                       # the figure is on the bracket itself otherwise
            page.text("longest", face, r.value, MOON, px + face.size(" ")[0] + page.n(3), head)

    thin, ground = page.n(3), r.base + page.n(3)
    for a, b in r.runs:                        # one unbroken line per sitting: a lull is not a gap
        page.fill("ground", GROUND, (a, ground, b - a, thin))
    for (_, a), (b, _) in zip(r.runs, r.runs[1:]):
        page.note("gap", (a, r.top, b - a, page.y(AXIS_Y) - r.top))

    label, base, mark = page.font("text", LABEL), page.y(AXIS_Y), page.n(2)

    # short enough to stop above the labels, even where small text stands at its size floor
    reach = max(1, min(page.n(10), base - label.render("1", True, SOFT).get_bounding_rect().h - ground - 1))

    def tick(px: int, run: tuple[int, int], tall: int) -> None:
        page.fill("tick mark", RULE, (max(run[0], min(px, run[1] - mark)), ground, mark, tall))

    # Start and End name the two ends of the axis, however short the sittings they stand under.
    # A time in between is never written across a gap: one that does not fit its own sitting
    # is left out, and only its tick is drawn.
    air = page.n(24)
    tick(r.x0, r.runs[0], max(1, reach // 2))  # short: the end of the line already marks the place
    taken = named = page.text("end", label, "Start", SOFT, r.x0, base).right
    limit, ended = r.x1, r.x1 - mark           # ``named``..``ended``: where a step's tick is its own
    tick(r.x1, r.runs[-1], max(1, reach // 2))
    # "End", not the total: the total is floored, so it would read as a wrong place on the axis
    if r.x1 - label.size("End")[0] >= taken + air:
        ended = page.text("end", label, "End", SOFT, r.x1, base, "right").left
        limit = ended - page.n(56)
    # A bracket with no words of its own would lend its gold to any figure written above it.
    bare = r.span if r.span is not None and not (r.inline or r.valued) else None
    step = next((m for m in (1, 2, 5, 10, 15, 20, 30, 60, 120, 240, 480, 1440)
                 if r.total / 60 / m <= 7), 0)
    k = 1
    while step and k * step * 60 < r.total and k <= 8:
        minutes = k * step
        k += 1
        text = f"{minutes // 60} h" if minutes % 60 == 0 else format_duration(minutes * 60)
        moment = minutes * 60 / r.total
        px = r.at(r.slot(moment), True)
        a, b = r.runs[r._sitting(moment)]
        wide = typeface.render(label, text, SOFT).get_bounding_rect().w   # the ink: that is what is placed
        left = max(a, min(b - wide, px - wide // 2))     # beside a gap, it keeps to its own side
        at = max(a, min(px - mark // 2, b - mark))
        if named <= at and at + mark <= ended:  # over Start or End it would pass for that word's mark
            tick(at, (a, b), reach)
        if bare is not None and left < bare[1] and left + wide > bare[0]:
            continue
        if left + wide <= b and left >= taken + air and left + wide <= limit:
            taken = page.text("tick", label, text, SOFT, left, base).right


def _bars(page: _Page, r: _Ribbon) -> None:
    """Every key press along played time, under the tents where the music played."""
    radius = max(1, r.thick // 2)
    shade = WASH if r.named else FAINT_WASH
    caps = {(c, w): _cap(r.thick, c, w) for c in (GOLD, BLUE) for w in (0, shade)}
    peak, columns, inset = r.peak, [], round((r.pitch - r.thick) / 2)
    for i, value in enumerate(r.values):
        if value < 0.15 or peak <= 0:          # a sliver left by resampling, not a press
            continue
        height = max(page.n(3), round(page.n(BAR_MAX) * value / peak))
        columns.append((r.at(i, True) + inset, height, GOLD if r.first <= i < r.last else BLUE))

    top = r.top + page.n(6)
    for a, b in r.tents:
        def wash(x: int, w: int, foot: int) -> None:
            if w > 0 and foot > top:
                strip = pygame.Surface((w, foot - top), pygame.SRCALPHA)
                strip.fill((*LOTUS, shade))
                page.blit(None, strip, (x, top))

        page.fill("tent", LOTUS, (a, r.top, b - a, page.n(6)))
        left = a
        for px, height, _ in columns:          # the wash goes round the bars, never under them
            if a <= px < b:
                wash(left, px - left, r.base)
                wash(px, r.thick, r.base - height)
                left = px + r.thick
        wash(left, b - left, r.base)

    for px, height, colour in columns:
        washed = shade if any(a <= px < b for a, b in r.tents) else 0
        page.blit(None, caps[colour, washed], (px, r.base - height),
                  pygame.Rect(0, 0, r.thick, min(radius, height)))
        if height > radius:
            page.fill(None, colour, (px, r.base - height + radius, r.thick, height - radius))


def _callouts(page: _Page, r: _Ribbon) -> None:
    """What the marks mean, written onto them: the parties and the longest stretch."""
    label, strong = page.font("text", LABEL), page.font("strong", LABEL)
    edge, row = page.x(RIGHT), page.y(FLAG_Y)
    if r.named:
        burst = _burst(r.icon, LOTUS)
        for a, b in r.tents:
            px = (a + b - r.flag) // 2
            page.blit("burst", burst, (px, row - page.n(22)))
            page.text("party", label, "Party", MOON, px + r.icon + page.n(8), row)
    elif r.tents:
        spots = [max(r.x0, min((a + b - r.icon) // 2, r.x1 - r.icon)) for a, b in r.tents]
        if all(q - p >= r.icon * 1.5 for p, q in zip(spots, spots[1:])):
            burst = _burst(r.icon, LOTUS)
            for px in spots:                     # sitting right on its tent's cap
                page.blit("burst", burst, (px, r.top - r.icon))

    if r.span is not None:                     # a dimension line under the gold bars
        a, b = r.span
        thin, up, base = page.n(2), page.n(10), page.y(SPAN_Y)
        y, air = base - page.n(9), page.n(14)
        if r.inline or r.valued:               # the rule breaks round what is written in it
            lead = label.size(r.words)[0] if r.inline else 0
            width = lead + strong.size(r.value)[0]
            px = (a + b - width) // 2
            page.fill("span", GOLD, (a, y, px - air - a, thin))
            page.fill("span", GOLD, (px + width + air, y, b - px - width - air, thin))
            if r.inline:
                page.text("longest", label, r.words, SOFT, px, base)
            page.text("longest", strong, r.value, MOON, px + lead, base)
        else:                                  # too short for a word: the heading's key says it
            page.fill("span", GOLD, (a, y, b - a, thin))
        page.fill("span", GOLD, (a, y - up, thin, up))
        page.fill("span", GOLD, (b - thin, y - up, thin, up))


def _hello(page: _Page, presses: int, apart: bool) -> None:
    """No length to draw: the presses came in one moment, or each stood alone (``apart``).
    They are one mark standing on a short, still line."""
    context = ("and then all was still" if presses == 1
               else "in moments a minute or more apart" if apart else "all at once")
    page.heading(_presses(presses), context, page.x(LEFT), page.y(RIBBON_HEAD_Y), page.x(RIGHT) - page.x(LEFT))
    x0, base, thick, tall = page.x(LEFT), page.y(BASE), page.n(8), page.n(BAR_MAX)
    page.fill("ground", GROUND, (x0, base + page.n(3), page.n(240), page.n(3)))
    px = x0 + page.n(76)                       # a third of the way along: a mark, not an axis
    page.blit(None, _cap(thick, BLUE), (px, base - tall))
    page.fill("press", BLUE, (px, base - tall + max(1, thick // 2), thick, tall - max(1, thick // 2)))


# --------------------------------------------------------------------------
# The alphabet
# --------------------------------------------------------------------------

def _alphabet(page: _Page, letters: frozenset, favourite) -> None:
    """Two shelves of thirteen. Each cell is a letter and its animal; cells are set like words in
    a justified line, so long animals get their length and the space between cells stays even."""
    found = sum(1 for letter in ANIMAL_LETTERS if letter in letters)
    page.heading("All 26 letters found" if found == 26 else f"{found} of 26 letters found", "",
                 page.x(LEFT), page.y(SHELF_HEAD_Y), page.x(RIGHT) - page.x(LEFT))
    x0, x1 = page.x(LEFT), page.x(RIGHT)
    face, inner = page.font("heading", HEAD), page.n(8)
    box = page.n(SHELF_BOX[0]), page.n(SHELF_BOX[1])
    cast = list(ANIMAL_LETTERS.items())
    for row, y in enumerate(SHELVES):
        shelf = page.y(y)
        page.fill("shelf", RULE, (x0, shelf, x1 - x0, page.n(2)))
        names = cast[row * 13:row * 13 + 13]
        figures = [page.creature(animal, box, dim=letter not in letters) for letter, animal in names]
        inks = [face.render(letter, True, MOON).get_bounding_rect().w for letter, _ in names]
        # Painted figures always fit. The older drawn cast is longer: ease it down to keep the spaces.
        room = x1 - x0 - sum(inks) - 13 * inner - 12 * page.n(20)
        k = room / sum(art.get_width() for art in figures)
        if k < 1:
            figures = [pygame.transform.smoothscale(art, (max(1, int(art.get_width() * k)),
                                                          max(1, int(art.get_height() * k)))) for art in figures]
        cells = [(letter, animal, art, wide, wide + inner + art.get_width())
                 for (letter, animal), art, wide in zip(names, figures, inks)]
        space = (x1 - x0 - sum(cell[4] for cell in cells)) / 12
        left = float(x0)
        for letter, animal, art, wide, width in cells:
            px = round(left)
            lit = letter in letters
            page.text("letter", face, letter, MOON if lit else FAINT, px, shelf - page.n(11))
            page.blit("found" if lit else "missing", art, (px + wide + inner, shelf - art.get_height()))
            if lit and animal == favourite:
                bar = _pill(width, page.n(5), GOLD)
                page.blit("underline", bar, (px, shelf + page.n(1)))
            left += width + space


def _waiting(page: _Page, row: int) -> None:
    """Nobody has played: half the cast stands in shadow over its letters."""
    face = page.font("heading", HEAD)
    step, foot = (RIGHT - LEFT) / 13, 650 + row * 200
    box = page.n(100), page.n(92)
    for i, (letter, animal) in enumerate(list(ANIMAL_LETTERS.items())[row * 13:row * 13 + 13]):
        cx = page.x(LEFT + step * (i + 0.5))
        art = page.creature(animal, box, dim=True)
        page.blit("missing", art, (cx - art.get_width() // 2, page.y(foot) - art.get_height()))
        page.text("letter", face, letter, SOFT, cx, page.y(foot + 46), "center")


def _nothing(page: _Page) -> None:
    _title(page)
    page.text("hero", page.font("display", 122), "No play yet", MOON, page.x(LEFT), page.y(346))
    page.text("sentence", page.font("text", BODY), "The pond is quiet, and all 26 letters are still to find.",
              SOFT, page.x(LEFT), page.y(436))


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Section:
    name: str
    area: tuple[int, int, int, int]            # design units, with room to spare round the marks
    draw: Callable[[_Page], None]
    start: float
    duration: float
    rise: int = 0                              # design units
    slide: int = 0
    wipe: bool = False


def _sentence(total: float, sittings: int, parties: int, presses: int, apart: bool = False) -> str:
    """What the hero duration reads on into. ``apart``: the presses were not all in one moment."""
    if total <= 0:
        return "of play, only a press now and then" if apart and presses > 1 else "of play, a quick hello"
    sentence = f"of play in {_count(max(1, sittings), 'sitting', 'sittings')}"
    if parties:
        sentence += f", with {_count(parties, 'party', 'parties')} earned"
    return sentence


def _is_empty(stats) -> bool:
    return (stats.time_played <= 0 and not stats.presses and not stats.letters_found
            and not stats.animal_counts)


def _mend_edges(card: pygame.Surface) -> None:
    """The painting has a strip of black along its top and bottom edge (6 rows of 1080). The
    rows next to each strip are copied over it, mirrored, so the border art runs to the edge."""
    w, h = card.get_size()
    trim = max(1, math.ceil(h * 6 / 1080))
    if h < 4 * trim:
        return
    upper = card.subsurface((0, trim, w, trim)).copy()
    lower = card.subsurface((0, h - 2 * trim, w, trim)).copy()
    for k in range(trim):
        card.blit(upper, (0, k), (0, trim - 1 - k, w, 1))
        card.blit(lower, (0, h - 1 - k), (0, k, w, 1))


def _base(size, stats, root, halt) -> _Page:
    """The backdrop, deepened, with the painted stars hushed where words will sit."""
    backdrop = album.load_backdrop(album.album_assets(root).get("card"), size)
    card = backdrop if backdrop is not None else _gradient(size)
    if card.get_bitsize() < 24:
        card = card.convert(24)
    if card.get_masks()[3]:                    # scaling leaves a few pixels a shade see-through:
        card.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MAX)
        solid = pygame.Surface(card.get_size(), 0, 32)     # the page itself has no alpha at all
        solid.blit(card, (0, 0))
        card = solid
    if backdrop is not None:
        _mend_edges(card)
    page = _Page(card, root, halt)
    page.rest()
    if backdrop is not None:
        _shade(page)
        patches = [(128, 160, 346, 290), (440, 268, 500, 170)]
        if not _is_empty(stats):
            patches.append((940, 132, 840, 310))
        for patch in patches:
            page.rest()
            _hush(page, *patch)
        if not _is_empty(stats):
            page.rest()
            _lift_star(card, (118, 921), 50)   # it would read as a bullet beside the N
            _lift_star(card, (1479, 294), 40)  # its hushed ghost rings the end of a list bar
    return page


def _sections(page: _Page, stats) -> list[_Section]:
    if _is_empty(stats):
        return [_Section("story", (140, 140, 900, 330), _nothing, 0.0, 0.5, rise=16),
                _Section("cast A-M", (140, 540, 1640, 180), lambda p: _waiting(p, 0), 0.3, 0.5, rise=16),
                _Section("cast N-Z", (140, 740, 1640, 180), lambda p: _waiting(p, 1), 0.5, 0.5, rise=16)]
    total, presses, counts = stats.time_played, stats.presses, stats.animal_counts
    letters, favourite = frozenset(stats.letters_found), stats.favourite
    if not (math.isfinite(total) and total > 0):
        total = 0.0
    apart = getattr(stats, "spread", 0.0) > 0      # with no played time: more than one moment
    sentence = _sentence(total, stats.sittings, stats.parties, presses, apart)
    out = [_Section("story", (140, 140, 810, 310), lambda p: _hero(p, format_duration(total), sentence),
                    0.0, 0.45, rise=16),
           _Section("favourite", (930, 140, 850, 310), lambda p: _favourites(p, counts), 0.15, 0.45, slide=24)]
    if total > 0:
        page.rest()
        try:
            ribbon = _Ribbon(page, stats)
        except Exception:                      # the parent still gets the rest of the page
            log.exception("Today's play: the play ribbon could not be laid out")
        else:
            out += [_Section("axis", (140, 452, 1640, 244), lambda p: _axis(p, ribbon), 0.3, 0.35, rise=12),
                    _Section("bars", (140, 530, 1640, 120), lambda p: _bars(p, ribbon), 0.45, 0.4, wipe=True),
                    _Section("callouts", (140, 496, 1640, 232), lambda p: _callouts(p, ribbon), 0.8, 0.3)]
    else:
        out.append(_Section("hello", (140, 452, 1640, 244), lambda p: _hello(p, presses, apart), 0.3, 0.35, rise=12))
    out.append(_Section("alphabet", (140, 730, 1640, 210), lambda p: _alphabet(p, letters, favourite),
                        0.8, 0.38, rise=16))
    return out


def build_card(size, stats, root=None, halt=None) -> CardBuild | None:
    """Build the base and its layers; ``None`` as soon as ``halt()`` reports True.

    ``root`` is the asset root for the backdrop and the fonts; animal pictures always come from the
    art the app has configured. One section that cannot be drawn is logged and left out."""
    try:
        if _stopped(halt):
            return None
        page = _base(size, stats, root, halt)
        layers = []
        for part in _sections(page, stats):
            page.rest()
            area = page.rect(*part.area)
            surface = pygame.Surface(area.size, pygame.SRCALPHA)
            try:
                part.draw(page.on(surface, area.topleft))
            except _Halted:
                raise
            except Exception:                  # the parent still gets the rest of the page
                log.exception("Today's play: the %s section could not be drawn", part.name)
                continue
            ink = surface.get_bounding_rect()
            if not ink.w or not ink.h:
                continue                       # nothing to say (no parties, no animals)
            layers.append(Layer(part.name, surface.subsurface(ink).copy(), (area.x + ink.x, area.y + ink.y),
                                part.start, part.duration, page.n(part.rise) if part.rise else 0,
                                page.n(part.slide) if part.slide else 0, part.wipe))
        return CardBuild(page.surface, tuple(layers))
    except _Halted:
        return None


def render_card(size, stats, root=None, halt=None) -> pygame.Surface | None:
    """The whole card, drawn once; ``None`` as soon as ``halt()`` reports True."""
    build = build_card(size, stats, root, halt)
    return None if build is None else build.final()


def _render_flat(size, stats, root=None) -> pygame.Surface:
    """The same sections drawn straight onto the page: what the layers must be equal to."""
    page = _base(size, stats, root, None)
    for part in _sections(page, stats):
        part.draw(page)
    return page.surface
