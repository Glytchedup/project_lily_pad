"""The picture on the parent's "Today's play" card.

``build_card`` draws the card once, as an opaque ``base`` plus a few transparent
``layers`` that the exit path (``lilypad.summary``) stages in over the first
``ENTRANCE_SECONDS``. The static card is *defined* as the base with every layer
at rest (``CardBuild.final``), so the last frame of the entrance and the card
that then holds are the same pixels by construction.

Everything here is pure drawing: no clock, no randomness, nothing written to
disk. It runs on the exit path, so ``halt()`` is polled between units of work
and a build that is told to stop returns ``None`` at once.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from . import album
from .animals import ANIMAL_LETTERS

DESIGN_W, DESIGN_H = 1920, 1080
ENTRANCE_SECONDS = 1.2          # every layer is at rest by this time

TEXT = (240, 245, 255)
MUTED = (150, 170, 205)
GOLD = (255, 214, 102)
PANEL = (10, 20, 42, 190)
PANEL_EDGE = (120, 165, 235, 150)

_NAMES = {"trex": "T. rex", "xrayfish": "X-ray fish"}


@dataclass(frozen=True)
class Layer:
    """One piece of the card that arrives on its own."""

    name: str
    surface: pygame.Surface     # per-pixel alpha, cropped to its content
    pos: tuple[int, int]        # top-left on the card when at rest
    start: float                # seconds after the card first appears
    duration: float
    rise: int = 0               # px it travels upwards while fading in
    slide: int = 0              # px it travels leftwards while fading in
    wipe: bool = False          # revealed left to right instead of faded


@dataclass(frozen=True)
class CardBuild:
    base: pygame.Surface        # opaque, full size
    layers: tuple[Layer, ...] = ()      # in draw order

    def final(self) -> pygame.Surface:
        """The static card: the base with every layer at rest."""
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


def _fit_font(text: str, max_width: int, size: int) -> pygame.font.Font:
    while size > 12:
        font = album._font(size)
        if font.size(text)[0] <= max_width:
            return font
        size -= 4
    return album._font(12)


def _gradient(size: tuple[int, int]) -> pygame.Surface:
    w, h = size
    surface = pygame.Surface(size)
    top, bottom = (9, 15, 32), (22, 44, 78)
    for y in range(h):
        k = y / max(1, h - 1)
        pygame.draw.line(surface, tuple(round(a + (b - a) * k) for a, b in zip(top, bottom)),
                         (0, y), (w, y))
    return surface


def _panel(surface: pygame.Surface, rect: pygame.Rect, radius: int) -> None:
    layer = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(layer, PANEL, layer.get_rect(), border_radius=radius)
    pygame.draw.rect(layer, PANEL_EDGE, layer.get_rect(), width=2, border_radius=radius)
    surface.blit(layer, rect.topleft)


def _text(surface, text, size, colour, *, center=None, midleft=None, max_width=None):
    font = _fit_font(text, max_width, size) if max_width else album._font(size)
    image = font.render(text, True, colour)
    rect = image.get_rect()
    if center is not None:
        rect.center = center
    elif midleft is not None:
        rect.midleft = midleft
    surface.blit(image, rect)
    return rect


def build_card(size: tuple[int, int], stats, root=None, halt=None) -> CardBuild | None:
    """Draw the whole card once. ``halt()`` is polled between portraits; if it
    reports True the build is abandoned and ``None`` is returned."""
    w, h = size
    s = min(w / DESIGN_W, h / DESIGN_H)
    ox, oy = (w - DESIGN_W * s) / 2, (h - DESIGN_H * s) / 2

    def X(v):
        return round(ox + v * s)

    def Y(v):
        return round(oy + v * s)

    def S(v):
        return max(1, round(v * s))

    backdrop = album.load_backdrop(album.album_assets(root).get("card"), size)
    card = backdrop.copy() if backdrop is not None else _gradient(size)
    if card.get_bitsize() < 24:
        card = card.convert()

    _text(card, "Today's play", S(110), TEXT, center=(X(960), Y(88)))

    letters = frozenset(stats.letters_found)
    favourite = stats.favourite

    # --- three stat tiles --------------------------------------------------
    tiles = (
        (format_duration(stats.time_played), "Time played"),
        (str(stats.parties), "Parties earned" if stats.parties != 1 else "Party earned"),
        (format_duration(stats.longest_streak), "Longest streak"),
    )
    tile_w, tile_h, tile_gap = 310, 250, 30
    for i, (value, label) in enumerate(tiles):
        rect = pygame.Rect(X(128 + i * (tile_w + tile_gap)), Y(200), S(tile_w), S(tile_h))
        _panel(card, rect, S(28))
        _text(card, value, S(92), GOLD, center=(rect.centerx, rect.y + S(110)),
              max_width=S(tile_w - 40))
        _text(card, label, S(40), MUTED, center=(rect.centerx, rect.y + S(196)),
              max_width=S(tile_w - 40))

    # --- favourite animal --------------------------------------------------
    fav_rect = pygame.Rect(X(1170), Y(200), S(622), S(tile_h))
    _panel(card, fav_rect, S(28))
    _text(card, "Favourite animal", S(40), MUTED, center=(fav_rect.centerx, fav_rect.y + S(40)))
    if favourite is not None and not (halt and halt()):
        art = album.portrait(favourite, S(160))
        card.blit(art, (fav_rect.x + S(36), fav_rect.y + S(68)))
        times = stats.animal_counts.get(favourite, 0)
        _text(card, animal_title(favourite), S(66), TEXT,
              midleft=(fav_rect.x + S(36 + 160 + 28), fav_rect.y + S(128)),
              max_width=S(622 - 36 - 160 - 28 - 24))
        _text(card, f"{times} time{'s' if times != 1 else ''}", S(40), MUTED,
              midleft=(fav_rect.x + S(36 + 160 + 28), fav_rect.y + S(188)))
    else:
        _text(card, "Not met yet", S(56), MUTED, center=(fav_rect.centerx, fav_rect.y + S(150)))

    # --- A-Z grid ----------------------------------------------------------
    found = sum(1 for letter in ANIMAL_LETTERS if letter in letters)
    _text(card, f"Letters found: {found} of 26", S(54), TEXT, center=(X(960), Y(548)))
    cols, cell_w, cell_h, edge = 13, 128, 184, 108
    x0 = 960 - cols * cell_w / 2
    for index, (letter, animal) in enumerate(ANIMAL_LETTERS.items()):
        if halt and halt():
            return None
        col, row = index % cols, index // cols
        cx = x0 + col * cell_w + cell_w / 2
        top = 604 + row * (cell_h + 16)
        lit = letter in letters
        art = (album.portrait if lit else album.dim_portrait)(animal, S(edge))
        card.blit(art, (round(X(cx) - art.get_width() / 2), Y(top)))
        _text(card, letter, S(40), GOLD if lit else (95, 108, 135),
              center=(X(cx), Y(top + edge + 26)))
    return CardBuild(card)


def render_card(size: tuple[int, int], stats, root=None, halt=None) -> pygame.Surface | None:
    """The static card as one surface, or ``None`` when ``halt()`` stopped the build."""
    build = build_card(size, stats, root, halt)
    return None if build is None else build.final()
