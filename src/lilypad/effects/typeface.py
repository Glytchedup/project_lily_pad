"""Bundled typefaces for the parent-facing screens (the "today's play" card).

The toddler's giant letters and digits keep pygame's own font on purpose (see
``letters.py``); this module is only for text a grown-up reads. Faces live in
``assets/fonts/`` and are named by *role* in its ``manifest.toml``, so a layout
asks for ``font("display", 96)`` and never for a file.

Like every other kit this one degrades alone: a missing or invalid manifest, a
missing file or a face SDL_ttf cannot open is logged once and the role falls
back to pygame's built-in font. Layouts must therefore measure text rather
than assume a face's metrics.

Nothing here reads a clock, uses randomness or writes to disk.
"""

from __future__ import annotations

import logging
import tomllib
from pathlib import Path

import pygame

from . import assets

log = logging.getLogger(__name__)

#: Every role a layout may ask for. A manifest may map several roles to one file.
ROLES = ("display", "heading", "text", "medium", "strong")

_SUFFIXES = (".ttf", ".otf")
_faces: dict[Path, dict[str, Path]] = {}                 # kit directory -> role -> file
_fonts: dict[tuple[Path | None, int], pygame.font.Font] = {}
_broken: set[Path] = set()


def clear_cache() -> None:
    _faces.clear()
    _fonts.clear()
    _broken.clear()


def faces(root: Path | None = None) -> dict[str, Path]:
    """Return ``{role: path}`` for the faces the manifest names and that exist.

    A missing manifest yields ``{}`` quietly (a checkout without the kit is
    legal); a malformed one is logged once and also yields ``{}``.
    """
    directory = (root if root is not None else assets.asset_root()) / "fonts"
    cached = _faces.get(directory)
    if cached is not None:
        return cached
    found: dict[str, Path] = {}
    try:
        with (directory / "manifest.toml").open("rb") as stream:
            manifest = tomllib.load(stream)
        if type(manifest.get("schema")) is not int or manifest["schema"] != 1:
            raise ValueError("expected schema = 1")
        table = manifest.get("faces")
        if not isinstance(table, dict):
            raise ValueError("expected a [faces] table")
        for role in ROLES:
            filename = table.get(role)
            if filename is None:
                continue
            if not isinstance(filename, str):
                raise ValueError(f"faces.{role} must be a file name")
            relative = Path(filename)
            if (relative.anchor or ".." in relative.parts
                    or relative.suffix.lower() not in _SUFFIXES):
                raise ValueError(f"invalid faces.{role} path {filename!r}")
            path = directory / relative
            if path.is_file():
                found[role] = path
            else:
                log.warning("Font %s for role %r is missing; using the built-in face", path, role)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        log.warning("Ignoring font manifest in %s: %s", directory, exc)
        found = {}
    _faces[directory] = found
    return found


def font(role: str, size: int, root: Path | None = None) -> pygame.font.Font:
    """A cached font for ``role`` at ``size`` pixels. Never raises for a bad kit."""
    if not pygame.font.get_init():
        pygame.font.init()
    size = max(8, int(size))
    path = faces(root).get(role)
    if path is not None and path in _broken:
        path = None
    key = (path, size)
    cached = _fonts.get(key)
    if cached is not None:
        return cached
    loaded = None
    if path is not None:
        try:
            loaded = pygame.font.Font(str(path), size)
            # SDL_ttf accepts a corrupt file here and only fails when the font
            # is first used, which would be in the middle of drawing the card.
            loaded.size("Ag")
        except (OSError, pygame.error, RuntimeError) as exc:
            loaded = None
            log.warning("Font %s unusable (%s); using the built-in face", path, exc)
            _broken.add(path)
            key = (None, size)
            loaded = _fonts.get(key)
    if loaded is None:
        loaded = pygame.font.Font(None, size)            # bundled freesansbold
    _fonts[key] = loaded
    return loaded


def fit(role: str, text: str, max_width: int, size: int, *, floor: int = 12,
        tracking: float = 0.0, root: Path | None = None) -> pygame.font.Font:
    """The largest font at or below ``size`` whose ``text`` fits ``max_width``."""
    size = max(floor, int(size))
    while size > floor:
        candidate = font(role, size, root)
        if text_width(candidate, text, tracking) <= max_width:
            return candidate
        size -= max(1, size // 16)
    return font(role, floor, root)


def text_width(face: pygame.font.Font, text: str, tracking: float = 0.0) -> int:
    """Width of ``text`` as ``render`` would draw it."""
    if not tracking or len(text) < 2:
        return face.size(text)[0]
    return sum(face.size(ch)[0] for ch in text) + round(tracking * (len(text) - 1))


def render(face: pygame.font.Font, text: str, colour, tracking: float = 0.0) -> pygame.Surface:
    """Antialiased text. ``tracking`` adds that many pixels between characters
    (for small capital labels); it switches kerning off, so keep it for labels."""
    if not tracking or len(text) < 2:
        return face.render(text, True, colour)
    glyphs = [face.render(ch, True, colour) for ch in text]
    width = sum(g.get_width() for g in glyphs) + round(tracking * (len(glyphs) - 1))
    surface = pygame.Surface((max(1, width), face.get_height()), pygame.SRCALPHA)
    x = 0.0
    for glyph in glyphs:
        surface.blit(glyph, (round(x), 0))
        x += glyph.get_width() + tracking
    return surface
