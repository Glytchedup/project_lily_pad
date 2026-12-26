"""Every picture the stage shows, built once at startup at the size it is shown.

Nothing here decodes or scales on a key press. A friend is held as its ``idle`` picture,
trimmed to its ink, plus only the small patches around the eyes that ``blink`` changes: the whole
cast then costs about what a third of it would as full frames (the Pi has 1 GB of RAM). The idle
show's small friends are whole ``idle`` and ``step`` pictures at their own size.

Each part degrades alone and says so once: stage kit -> painted kit -> drawn art.
"""

from __future__ import annotations

import logging
import tomllib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import pygame

from ..effects import animal_art, critter, typeface
from ..effects.assets import load_image
from . import cast
from .layout import Layout

log = logging.getLogger(__name__)

_ERRORS = (KeyError, TypeError, OSError, ValueError, pygame.error, NotImplementedError)

SUN = (255, 240, 196)
MOON = (244, 241, 220)
AMBER = (240, 168, 96)
WORD_COLOUR = (255, 241, 214)
_BANK_NIGHT = (128, 144, 200)
_SKY = ((150, 217, 207), (226, 240, 222))
_BANK = ((58, 121, 96), (33, 84, 76))
_NIGHT_MULTIPLY = (74, 88, 142)
_NIGHT_ADD = (5, 6, 13)                  # 12% of #2B3470
_DAISIES = ((240, 138, 112), (250, 246, 236), (250, 206, 90))

PIP_POSES = ("idle", "blink", "cheer")
LILY_POSES = ("tummy", "wave", "sit", "sit_blink", "cheer")
DAISY_STEPS = (0.35, 0.70, 1.0)
BLOSSOM_HEIGHT, PETAL_SIZE = 0.055, 0.044     # of the party's flowers, in screen heights
DUCKLING_HEIGHTS = (0.17, 0.14, 0.115)   # for up to five, six to eight, nine and ten
#: A channel has to differ by this much for a pixel to belong to the blink, not to compression.
_BLINK_DIFFERENCE = 24
#: A blink patch takes ``blink`` this far around what changed, then fades back to ``idle`` over
#: the feather (both in screen heights), so that the patch has no edge of its own.
_BLINK_GROW, _BLINK_FEATHER = 0.0037, 0.0037
_BLINK_EDGE = 8
_BLINK_SMALLEST = 20 / 1080 ** 2          # changed pixels that are a part of an eye by themselves
#: Bytes of dimmed copies kept: about nine friends, or every small picture there is. A count
#: would not do: a row of daisies is nothing, a friend is two megabytes.
_TONES_BYTES = 24_000_000


@dataclass(frozen=True)
class PageGrade:
    """The light on the page. ``Night`` decides it; ``StageArt.compose`` paints it."""

    night: float = 0.0                           # 0 = day plate, 1 = moonlit plate
    disc: tuple[int, int, int] = SUN
    sink: float = 0.0                            # 0 = disc at its day height, 1 = fully sunk
    level: float = 1.0                           # brightness of the whole page
    figures: float = 1.0                         # brightness of friends, words and companions


@dataclass(frozen=True)
class Sprite:
    """A picture and the point in it that is put at a place on the page."""

    image: pygame.Surface
    ax: int
    ay: int

    def rect_at(self, x: float, y: float) -> pygame.Rect:
        return self.image.get_rect(topleft=(round(x) - self.ax, round(y) - self.ay))


@dataclass(frozen=True)
class Hero(Sprite):
    """One friend, eyes open, with the patches that shut them."""

    eye_y: int = 0                               # eye line, from the top of the picture
    shut: tuple[tuple[pygame.Rect, pygame.Surface], ...] = ()    # one patch per eye, or for both
    around: tuple[pygame.Rect, ...] = ()         # the picture outside the patches

    def draw(self, surface: pygame.Surface, x: float, y: float, *, eyes_shut: bool,
             floor: int, tone) -> pygame.Rect:
        """Draw with the anchor at (x, y), leaving out what lies below ``floor`` (hidden by
        the bank). Returns the rectangle drawn. ``tone`` maps a picture to its lit copy."""
        at = self.rect_at(x, y)
        shown = pygame.Rect(0, 0, at.w, min(at.h, floor - at.top))
        if shown.h <= 0:
            return pygame.Rect(at.topleft, (0, 0))
        image = tone(self.image)
        if not eyes_shut or not self.shut:
            surface.blit(image, at.topleft, shown)
            return pygame.Rect(at.topleft, shown.size)
        # Around the patches, then the patches: laid over the open eyes one would double the
        # soft edge wherever it reaches the outline.
        for part in self.around:
            part = part.clip(shown)
            if part.w and part.h:
                surface.blit(image, (at.x + part.x, at.y + part.y), part)
        for eye, patch in self.shut:
            part = eye.clip(shown)
            if part.w and part.h:
                surface.blit(tone(patch), (at.x + part.x, at.y + part.y), part.move(-eye.x, -eye.y))
        return pygame.Rect(at.topleft, shown.size)


# ------------------------------------------------------------------ reading a kit

def _manifest(directory: Path) -> dict:
    try:
        with (directory / "manifest.toml").open("rb") as stream:
            data = tomllib.load(stream)
        if type(data.get("schema")) is not int or data["schema"] != 1:
            raise ValueError("expected schema = 1")
        return data
    except (OSError, ValueError) as exc:
        log.warning("Ignoring the art kit in %s: %s", directory, exc)
        return {}


def _table(data: dict, name: str) -> dict:
    table = data.get(name, {})
    return table if isinstance(table, dict) else {}


def _file(directory: Path, name: object) -> Path:
    relative = Path(str(name))
    if (relative.anchor or ".." in relative.parts
            or relative.suffix.lower() not in (".png", ".webp")):
        raise ValueError(f"invalid frame path {name!r}")
    return directory / relative


def _rgba(image: pygame.Surface) -> pygame.Surface:
    if image.get_bitsize() == 32 and image.get_masks()[3]:
        return image
    out = pygame.Surface(image.get_size(), pygame.SRCALPHA)
    out.blit(image, (0, 0))
    return out


def _load(directory: Path, name: object) -> pygame.Surface:
    return _rgba(load_image(_file(directory, name)))


def _fraction(row: dict, key: str) -> tuple[float, float]:
    point = row[key]
    if (not isinstance(point, list) or len(point) != 2
            or not all(type(v) in (int, float) and 0 <= v <= 1 for v in point)):
        raise ValueError(f"invalid {key} coordinates")
    return float(point[0]), float(point[1])


# ------------------------------------------------------------------ small tools

def _scaled(image: pygame.Surface, size: tuple[int, int]) -> pygame.Surface:
    size = max(1, size[0]), max(1, size[1])
    return image if image.get_size() == size else pygame.transform.smoothscale(image, size)


def _to_height(image: pygame.Surface, height: float) -> pygame.Surface:
    height = max(1, round(height))
    return _scaled(image, (round(image.get_width() * height / image.get_height()), height))


def _cut(image: pygame.Surface, rect: pygame.Rect) -> pygame.Surface:
    """A copy, not a subsurface: a subsurface would keep the whole canvas in memory."""
    return image.subsurface(rect).copy()


def _size(image: pygame.Surface) -> int:
    return image.get_width() * image.get_height() * 4


def _ink(image: pygame.Surface) -> pygame.Rect:
    rect = image.get_bounding_rect()
    return rect if rect.w and rect.h else image.get_rect()


def _trimmed(image: pygame.Surface, ax: float, ay: float) -> Sprite:
    """Cut to the ink, keeping the anchor (given as fractions of the canvas) in place."""
    ink = _ink(image)
    return Sprite(_cut(image, ink), round(ax * image.get_width()) - ink.x,
                  round(ay * image.get_height()) - ink.y)


def _mix(a, b, u: float) -> tuple[int, int, int]:
    return tuple(round(p + (q - p) * u) for p, q in zip(a, b))


def _around(size: tuple[int, int], holes) -> tuple[pygame.Rect, ...]:
    """Rectangles that cover a picture of ``size`` except for ``holes``."""
    parts = [pygame.Rect((0, 0), size)]
    for hole in holes:
        out = []
        for part in parts:
            cut = part.clip(hole)
            if not (cut.w and cut.h):
                out.append(part)
                continue
            out += (pygame.Rect(part.x, part.y, part.w, cut.y - part.y),
                    pygame.Rect(part.x, cut.y, cut.x - part.x, cut.h),
                    pygame.Rect(cut.right, cut.y, part.right - cut.right, cut.h),
                    pygame.Rect(part.x, cut.bottom, part.w, part.bottom - cut.bottom))
        parts = [part for part in out if part.w > 0 and part.h > 0]
    return tuple(parts)


def _grown(mask: pygame.mask.Mask, by: int) -> pygame.mask.Mask:
    """``mask`` widened by ``by`` pixels all round."""
    dot = pygame.Surface((2 * by + 1,) * 2, pygame.SRCALPHA)
    pygame.draw.circle(dot, (255, 255, 255, 255), (by, by), by)
    out = pygame.mask.Mask(mask.get_size())
    out.draw(mask.convolve(pygame.mask.from_surface(dot)), (-by, -by))
    return out


def _surface(mask: pygame.mask.Mask) -> pygame.Surface:
    """255 in all four channels where ``mask`` is set, 0 elsewhere."""
    return mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))


def _blink_weight(idle: pygame.Surface, blink: pygame.Surface, grow: int, feather: int,
                  smallest: int) -> pygame.Surface | None:
    """How much of ``blink`` to take at each pixel, 0 to 255 in all four channels: all of it
    where the blink really changes the picture (compression noise left out) and a little around."""
    flat = []
    for frame in (idle, blink):
        plain = pygame.Surface(idle.get_size(), 0, 32)
        plain.fill((128, 128, 128))
        plain.blit(frame, (0, 0))
        flat.append(plain)
    t = _BLINK_DIFFERENCE
    changed = pygame.mask.from_threshold(flat[0], (0, 0, 0), (t, t, t, 255), flat[1])
    changed.invert()
    parts = changed.connected_components(smallest)
    if not parts:
        return None
    # Widen and soften only the part of the canvas the eyes are in: the rest costs startup time.
    boxes = [part.get_bounding_rects()[0] for part in parts]
    reach = 2 * (grow + feather)
    crop = boxes[0].unionall(boxes[1:]).inflate(2 * reach, 2 * reach).clip(idle.get_rect())
    eyes = pygame.mask.Mask(crop.size)
    for part in parts:
        eyes.draw(part, (-crop.x, -crop.y))
    # Specks too small to count on their own are part of the eye when they lie against it.
    near = _grown(eyes, grow)
    eyes.draw(near.overlap_mask(changed, (-crop.x, -crop.y)), (0, 0))
    # An open eye's white and glint can sit close to the lid's colour, ringed by what does differ:
    # fill what is enclosed, or they stay behind as a ghost.
    holes = eyes.copy()
    holes.invert()
    for hole in holes.connected_components():
        at = hole.get_bounding_rects()[0]
        if at.left > 0 and at.top > 0 and at.right < crop.w and at.bottom < crop.h:
            eyes.draw(hole, (0, 0))
    soft = pygame.transform.gaussian_blur(_surface(_grown(eyes, grow)), feather)
    # The blur thins the weight over lashes and tips: what changed is taken whole, whatever it says.
    soft.blit(_surface(_grown(eyes, max(1, grow // 2))), (0, 0), special_flags=pygame.BLEND_RGBA_MAX)
    weight = pygame.Surface(idle.get_size(), pygame.SRCALPHA)
    weight.blit(soft, crop.topleft, special_flags=pygame.BLEND_RGBA_ADD)
    return weight


def _blink_patches(idle: pygame.Surface, blink: pygame.Surface, grow: int, feather: int,
                   smallest: int) -> tuple[tuple[pygame.Rect, pygame.Surface], ...]:
    """``(rect, picture)`` per eye: ``idle`` with ``blink`` faded in where the two differ. At a
    patch's own edge it is ``idle`` to within a level."""
    weight = _blink_weight(idle, blink, grow, feather, smallest)
    if weight is None:
        return ()
    rects: list[pygame.Rect] = []
    # Cut where the weight is all but nothing: a few in 255 of a small difference is no edge.
    for rect in pygame.mask.from_surface(weight, _BLINK_EDGE).get_bounding_rects():
        while (i := rect.collidelist(rects)) >= 0:
            rect = rect.union(rects.pop(i))
        rects.append(rect)
    out = []
    for rect in rects:
        take = weight.subsurface(rect)
        keep = pygame.Surface(rect.size, pygame.SRCALPHA)
        keep.fill((255, 255, 255, 255))
        keep.blit(take, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)
        patch = _cut(idle, rect)
        patch.blit(keep, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        shut = _cut(blink, rect)
        shut.blit(take, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        patch.blit(shut, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
        out.append((rect, patch))
    return tuple(out)


class StageArt:
    def __init__(self, layout: Layout, *, root: Path, lily: bool = True) -> None:
        self.layout = layout
        self._root = Path(root)
        self._tones: OrderedDict[tuple[int, int], tuple[pygame.Surface, pygame.Surface]] = OrderedDict()
        self._toned = 0
        self._stage_dir = self._root / "stage"
        self._painted_dir = self._root / "painted"
        self._stage = _manifest(self._stage_dir)
        self._painted = _manifest(self._painted_dir)

        self._build_page()
        self.heroes = {name: self._hero(name) for name in cast.FRIENDS}
        self._small = self._build_small()
        self._dancers = self._build_dancers()
        self.pip = self._build_pip()
        self.lily = self._build_lily() if lily else {}
        self.pad = self._build_pad()
        self._sources = self._blooms()
        self.daisies = self._build_daisies()
        self.blossoms, self.petals = self._build_petals()
        del self._sources                        # painted size: not to be held
        self.ducklings = self._build_ducklings()
        texts = (*(cast.word_for(name) for name in cast.FRIENDS), *cast.NUMBER_WORDS,
                 cast.NIGHT_WORD)
        self._words = {text: self._word(text) for text in texts}
        # The daisies open clear of the lowest descender, measured on the words as built.
        layout.lower_daisies(max(w.rect_at(0, layout.word_baseline).bottom for w in self._words.values()),
                             max(steps[-1].ay for steps in self.daisies))

    # -------------------------------------------------------------- the page

    def _build_page(self) -> None:
        size = w, h = self.layout.size
        rows = _table(self._stage, "page")
        self._plate = self._painted_plate(rows, "plate") or self._drawn_sky()
        self._night_plate = self._painted_plate(rows, "night") or self._darkened(self._plate)
        bank = None
        if rows:
            try:
                top = rows["bank_top"]
                if type(top) not in (int, float) or not 0 < top < 1:
                    raise ValueError("invalid bank_top")
                strip = _load(self._stage_dir, rows["bank"])
                strip = _scaled(strip, (w, round(strip.get_height() * w / strip.get_width())))
                self.bank_top = round(top * h)
                bank = pygame.Surface((w, h - self.bank_top), pygame.SRCALPHA)
                bank.blit(strip, (0, 0))
                if strip.get_height() < bank.get_height():      # a screen taller than 16:9
                    under = strip.subsurface((0, strip.get_height() - 1, w, 1))
                    left = bank.get_height() - strip.get_height()
                    bank.blit(pygame.transform.scale(under, (w, left)), (0, strip.get_height()))
                mask = pygame.mask.from_surface(bank, 127)
                self.layout.set_crest(self._measure(mask))
            except _ERRORS as exc:
                log.warning("Ignoring the painted bank, drawing one: %s", exc)
                bank = None
        self._bank = bank if bank is not None else self._drawn_bank()
        self.cover = self._solid_from()
        self._disc, self._rim = self._build_disc()
        self.page = pygame.Surface(size).convert()
        #: The page without its bank, for the rows where the lip is: laid down again under a
        #: subject, so that the bank drawn in front of it is not blended with itself.
        self.behind = pygame.Surface((w, self.cover - self.bank_top)).convert()
        self.bank = self._bank
        self.compose(PageGrade())

    def _painted_plate(self, rows: dict, key: str) -> pygame.Surface | None:
        if not rows:
            return None
        try:
            return _scaled(_load(self._stage_dir, rows[key]), self.layout.size).convert()
        except _ERRORS as exc:
            log.warning("Ignoring the painted page %r, drawing it: %s", key, exc)
            return None

    def _drawn_sky(self) -> pygame.Surface:
        w, h = self.layout.size
        sky = pygame.Surface((w, h)).convert()
        for y in range(h):
            sky.fill(_mix(*_SKY, y / max(1, h - 1)), (0, y, w, 1))
        return sky

    @staticmethod
    def _darkened(day: pygame.Surface) -> pygame.Surface:
        night = day.copy()
        night.fill(_NIGHT_MULTIPLY, special_flags=pygame.BLEND_RGB_MULT)
        night.fill(_NIGHT_ADD, special_flags=pygame.BLEND_RGB_ADD)
        return night

    def _drawn_bank(self) -> pygame.Surface:
        lay = self.layout
        self.bank_top = int(lay.crest(lay.centre_x)) - 1
        tall = lay.h - self.bank_top
        bank = pygame.Surface((lay.w, tall), pygame.SRCALPHA)
        for y in range(tall):
            bank.fill((*_mix(*_BANK, y / max(1, tall - 1)), 255), (0, y, lay.w, 1))
        for x in range(lay.w):
            bank.fill((0, 0, 0, 0), (x, 0, 1, round(lay.crest(x)) - self.bank_top))
        return bank

    def _measure(self, mask: pygame.mask.Mask) -> dict[int, float]:
        w, tall = mask.get_size()
        out = {}
        for x in range(0, w, max(1, w // 480)):
            y = next((y for y in range(tall) if mask.get_at((x, y))), tall)
            out[x] = float(self.bank_top + y)
        return out

    def _solid_from(self) -> int:
        """The screen row below which the bank hides everything a friend could show there."""
        mask = pygame.mask.from_surface(self._bank, 250)
        w, tall = mask.get_size()
        reach = round(cast.MAX_WIDTH / 2 * w)
        deepest = 0
        for x in range(w // 2 - reach, w // 2 + reach, 3):
            y = deepest
            for y in range(tall - 1, deepest - 1, -1):
                if not mask.get_at((x, y)):
                    deepest = y + 1
                    break
        return min(self.layout.h, self.bank_top + deepest + 1)

    def _build_disc(self) -> tuple[Sprite, Sprite]:
        """A white disc with a soft edge and a faint glow, and a paler rim to lay over it."""
        r, edge = self.layout.disc_radius, self.layout.disc_edge
        reach = round(r * 1.16)
        disc = pygame.Surface((2 * reach + 1,) * 2, pygame.SRCALPHA)
        for radius in range(reach, 0, -1):
            out = (radius - r) / (reach - r)
            glow = 70 * max(0.0, 1.0 - max(0.0, out)) ** 2
            solid = min(1.0, max(0.0, 0.5 - (radius - r) / edge))
            pygame.draw.circle(disc, (255, 255, 255, round(glow + (255 - glow) * solid)),
                               (reach, reach), radius)
            if solid >= 1.0:
                break
        rim = pygame.Surface((2 * reach + 1,) * 2, pygame.SRCALPHA)
        band = 0.07 * r
        inner = r - edge / 2
        for radius in range(round(inner), round(inner - band) - 1, -1):
            u = 1.0 - (inner - radius) / band
            pygame.draw.circle(rim, (255, 255, 250, round(110 * max(0.0, u))),
                               (reach, reach), radius)
        return Sprite(disc, reach, reach), Sprite(rim, reach, reach)

    def compose(self, grade: PageGrade) -> None:
        """Paint ``page`` and ``bank`` in this light. About a frame's work: the engine calls it
        only when the light changes, and at most twice a second."""
        lay = self.layout
        night = min(1.0, max(0.0, grade.night))
        if night < 1.0:
            self.page.blit(self._plate, (0, 0))
        if night > 0.0:
            self._night_plate.set_alpha(round(255 * night))
            self.page.blit(self._night_plate, (0, 0))
            self._night_plate.set_alpha(None)
        x, y = lay.disc_centre
        y += grade.sink * lay.disc_sink
        disc = self._disc.image.copy()
        disc.fill(grade.disc, special_flags=pygame.BLEND_RGB_MULT)
        self.page.blit(disc, self._disc.rect_at(x, y))
        self.page.blit(self._rim.image, self._rim.rect_at(x, y))
        level = min(1.0, max(0.0, grade.level))
        if level < 1.0:
            self.page.fill((round(255 * level),) * 3, special_flags=pygame.BLEND_RGB_MULT)
        self.behind.blit(self.page, (0, 0), (0, self.bank_top, *self.behind.get_size()))
        light = _mix((255, 255, 255), _BANK_NIGHT, night)
        light = tuple(round(v * level) for v in light)
        if light == (255, 255, 255):
            self.bank = self._bank
        else:
            self.bank = self._bank.copy()
            self.bank.fill(light, special_flags=pygame.BLEND_RGB_MULT)
        self.page.blit(self.bank, (0, self.bank_top))

    def tone(self, image: pygame.Surface, level: float) -> pygame.Surface:
        """``image`` at ``level`` brightness. Copies are made on first use and only the most
        recently used are kept, so ask for one fixed level, not for a fade."""
        step = round(min(1.0, max(0.0, level)) * 255)
        if step >= 255:
            return image
        key = (id(image), step)
        held = self._tones.get(key)
        if held is None:
            dim = image.copy()
            dim.fill((step,) * 3, special_flags=pygame.BLEND_RGB_MULT)
            held = self._tones[key] = (image, dim)       # holding the original keeps its id its own
            self._toned += _size(dim)
            while self._toned > _TONES_BYTES and len(self._tones) > 1:
                self._toned -= _size(self._tones.popitem(last=False)[1][1])
        else:
            self._tones.move_to_end(key)
        return held[1]

    # ------------------------------------------------------------ the friends

    def _hero(self, name: str) -> Hero:
        for directory, kit in ((self._stage_dir, self._stage), (self._painted_dir, self._painted)):
            row = _table(kit, "animals").get(name)
            if row is None:
                continue
            try:
                return self._painted_hero(name, directory, row)
            except _ERRORS as exc:
                log.warning("Ignoring %s in %s: %s", name, directory.name, exc)
        log.warning("No painted %s; drawing one", name)
        height = max(24, self.layout.px(cast.fit_for(name).height))
        return self._fitted(name, animal_art.animal_sprite(name, height),
                            animal_art.animal_sprite(name, height, "blink"), (0.5, 0.98), (0.5, 0.3))

    def _painted_hero(self, name: str, directory: Path, row: dict) -> Hero:
        files = row["frames"]
        idle, blink = _load(directory, files["idle"]), _load(directory, files["blink"])
        if idle.get_size() != blink.get_size():
            raise ValueError("frames must share one canvas")
        return self._fitted(name, idle, blink, _fraction(row, "anchor"), _fraction(row, "eye_at"))

    def _fitted(self, name: str, idle: pygame.Surface, blink: pygame.Surface,
                anchor: tuple[float, float], eye_at: tuple[float, float]) -> Hero:
        w, h = idle.get_size()
        ink = _ink(idle)
        k = min(cast.fit_for(name).height * self.layout.h / h,
                cast.MAX_WIDTH * self.layout.w / ink.w)
        size = round(w * k), round(h * k)
        idle, blink = _scaled(idle, size), _scaled(blink, size)
        ink = _ink(idle).union(_ink(blink))
        idle, blink = _cut(idle, ink), blink.subsurface(ink)
        shut = _blink_patches(idle, blink, max(1, self.layout.px(_BLINK_GROW)),
                              max(1, self.layout.px(_BLINK_FEATHER)),
                              max(4, round(_BLINK_SMALLEST * self.layout.h ** 2)))
        return Hero(idle, round(anchor[0] * size[0]) - ink.x, round(anchor[1] * size[1]) - ink.y,
                    eye_y=round(eye_at[1] * size[1]) - ink.y,
                    shut=shut, around=_around(idle.get_size(), [rect for rect, _ in shut]))

    # ----------------------------------------------- the small friends of the idle show

    def _build_small(self) -> dict[str, dict[str, pygame.Surface]]:
        """Both small poses of every friend whose stage frames include a ``step`` picture. A friend
        whose pictures cannot be used has none, and the show only lets it peek."""
        out = {}
        for name, row in _table(self._stage, "animals").items():
            try:
                if name in cast.FRIENDS and "step" in row["frames"]:
                    out[name] = self._small_pair(name, row)
            except _ERRORS as exc:
                log.warning("No small %s: %s", name, exc)
        return out

    def _small_pair(self, name: str, row: dict) -> dict[str, pygame.Surface]:
        """``idle`` and ``step`` on one box, trimmed to the ink of the two together: swapping them
        in place moves only what the step moves, and the bottom row is the feet."""
        idle, step = (_load(self._stage_dir, row["frames"][pose]) for pose in ("idle", "step"))
        if idle.get_size() != step.get_size():
            raise ValueError("frames must share one canvas")
        right, down = cast.STEP_SHIFT.get(name, (0.0, 0.0))
        if row.get("faces_left"):
            idle, step = (pygame.transform.flip(image, True, False) for image in (idle, step))
            right = -right
        inks = [image.get_bounding_rect() for image in (idle, step)]
        if not all(ink.w and ink.h for ink in inks):
            raise ValueError("an empty picture")
        shifts = (0, 0), (round(right * idle.get_height()), round(down * idle.get_height()))
        box = inks[0].union(inks[1].move(shifts[1]))
        k = cast.SMALL_HEIGHTS.get(name, cast.SMALL_HEIGHT) * self.layout.h / inks[0].h
        size = max(1, round(box.w * k)), max(1, round(box.h * k))
        frames = []
        for image, (x, y) in zip((idle, step), shifts):
            whole = pygame.Surface(box.size, pygame.SRCALPHA)
            # Added to clear black, not blended with it: the soft edge keeps its colour.
            whole.blit(image, (x - box.x, y - box.y), special_flags=pygame.BLEND_RGBA_ADD)
            frames.append(_scaled(whole, size))
        ink = _ink(frames[0]).union(_ink(frames[1]))
        return {pose: _cut(frame, ink) for pose, frame in zip(("idle", "step"), frames)}

    @property
    def small_names(self) -> frozenset[str]:
        """The friends that have small pictures."""
        return frozenset(self._small)

    def small(self, name: str, pose: str) -> pygame.Surface | None:
        """A friend's small picture, facing right; ``pose`` is ``"idle"`` or ``"step"``."""
        return self._small.get(name, {}).get(pose)

    def _build_dancers(self) -> dict[str, pygame.Surface]:
        """A small picture for the dance line of each friend that has no small pair."""
        out = {}
        for name, hero in self.heroes.items():
            if name not in self._small:
                height = cast.DANCE_HEIGHTS.get(name, cast.SMALL_HEIGHT) * self.layout.h
                out[name] = _to_height(hero.image, height)
        return out

    def dancer(self, name: str) -> tuple[pygame.Surface, pygame.Surface | None] | None:
        """A friend's pictures for the dance line: ``(idle, step)``, the second None if it has
        no step, or None for a name nobody has."""
        if (pair := self._small.get(name)) is not None:
            return pair["idle"], pair["step"]
        return (self._dancers[name], None) if name in self._dancers else None

    def cover_low(self, surface: pygame.Surface, rect: pygame.Rect) -> None:
        """Lay the bank over ``rect`` again below ``cover``. The engine's lip ends there, at its
        lowest point under a friend at the centre; further out the lip is lower."""
        part = rect.clip((0, self.cover, self.layout.w, self.layout.h - self.cover))
        if part.h:
            surface.blit(self.bank, part, part.move(0, -self.bank_top))

    # --------------------------------------------------------- the companions

    def _build_pip(self) -> dict[str, Sprite]:
        """Pip by pose, anchored at the middle of the bottom of his canvas."""
        height = self.layout.pip_height
        row = _table(self._stage, "pip")
        try:
            return {pose: _trimmed(_to_height(_load(self._stage_dir, row["frames"][pose]), height),
                                   0.5, 1.0) for pose in PIP_POSES}
        except _ERRORS as exc:
            log.warning("No stage Pip (%s); using the pond's", exc)
        out = {}
        for pose in PIP_POSES:
            frog = critter.frog_sprite(max(8, round(height * 0.35)), pose)
            frog = _to_height(_cut(frog, _ink(frog)), height * 0.88)
            out[pose] = _trimmed(frog, 0.5, 1.0)
        return out

    def _build_lily(self) -> dict[str, Sprite]:
        """Lily by pose, anchored at her feet; empty when there is no art of her."""
        row = _table(self._painted, "lily")
        if not row:
            return {}
        try:
            anchor, heights = _fraction(row, "anchor"), row.get("heights", {})
            return {pose: _trimmed(_to_height(_load(self._painted_dir, row["frames"][pose]),
                                              self.layout.lily_height * float(heights.get(pose, 1.0))),
                                   *anchor) for pose in LILY_POSES}
        except _ERRORS as exc:
            log.warning("Ignoring painted Lily: %s", exc)
            return {}

    def _build_pad(self) -> Sprite:
        """A lily pad with a soft contact shadow on it, anchored at the middle of its bottom edge."""
        try:
            pad = _load(self._painted_dir, _table(self._painted, "pad")["file"])
        except _ERRORS as exc:
            log.warning("No painted lily pad (%s); drawing it", exc)
            pad = critter.lily_pad_sprite(max(12, round(self.layout.pad_height / 1.4)))
        pad = _to_height(_cut(pad, _ink(pad)), self.layout.pad_height)
        w, h = pad.get_size()
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        shade.fill((255, 255, 255, 255))
        for i in range(8):
            spot = pygame.Rect(0, 0, round(w * (0.86 - 0.07 * i)), round(h * (0.62 - 0.05 * i)))
            spot.center = (w // 2, round(h * 0.42))
            pygame.draw.ellipse(shade, (*(248 - 13 * i,) * 3, 255), spot)
        pad.blit(shade, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return Sprite(pad, w // 2, h)

    # -------------------------------------------------------------- the props

    def _blooms(self) -> list[pygame.Surface]:
        """One whole daisy of each colour, at the size it was painted."""
        blooms = []
        names = _table(self._stage, "props").get("daisies")
        if names:
            try:
                blooms = [_load(self._stage_dir, name) for name in names]
            except _ERRORS as exc:
                log.warning("Ignoring the painted daisies, drawing them: %s", exc)
                blooms = []
        return blooms or [self._drawn_daisy(colour) for colour in _DAISIES]

    def _build_petals(self) -> tuple[list[tuple[pygame.Surface, ...]], list[tuple[pygame.Surface, ...]]]:
        """The party's tossed flowers and falling petals: per colour, one picture for each step of
        a turn."""
        size = self.layout.px(BLOSSOM_HEIGHT)
        blossoms = []
        for bloom in self._sources:
            bloom = _cut(bloom, _ink(bloom))
            head = _cut(bloom, pygame.Rect(0, 0, bloom.get_width(),
                                           min(bloom.get_width(), bloom.get_height())))
            head = _to_height(head, 3 * size)
            # Eight petals: an eighth of a turn looks like the start again.
            blossoms.append(tuple(_to_height(self._turned(head, 45 * i / 4), size) for i in range(4)))
        petals = []
        for colour in _DAISIES:
            whole = pygame.Surface((96, 96), pygame.SRCALPHA)
            pygame.draw.ellipse(whole, _mix(colour, (120, 60, 80), 0.35), (4, 26, 88, 44))
            pygame.draw.ellipse(whole, colour, (9, 31, 78, 34))
            petals.append(tuple(_to_height(self._turned(whole, 45 * i), self.layout.px(PETAL_SIZE))
                                for i in range(8)))
        return blossoms, petals

    @staticmethod
    def _turned(image: pygame.Surface, degrees: float) -> pygame.Surface:
        """Turned about its middle, on a square of the same height."""
        turned, side = pygame.transform.rotozoom(image, degrees, 1.0), image.get_height()
        out = pygame.Surface((side, side), pygame.SRCALPHA)
        out.blit(turned, turned.get_rect(center=(side // 2, side // 2)),
                 special_flags=pygame.BLEND_RGBA_ADD)
        return out

    def _build_daisies(self) -> list[tuple[Sprite, ...]]:
        """Per colour, the bloom at each step of opening, anchored at the foot of its stem."""
        height, blooms = self.layout.daisy_height, self._sources
        return [tuple(_trimmed(_to_height(bloom, height * step), 0.5, 1.0) for step in DAISY_STEPS)
                for bloom in blooms]

    @staticmethod
    def _drawn_daisy(colour: tuple[int, int, int]) -> pygame.Surface:
        art = pygame.Surface((100, 128), pygame.SRCALPHA)
        pygame.draw.line(art, (60, 122, 74), (50, 60), (50, 127), 7)
        pygame.draw.ellipse(art, (60, 122, 74), (52, 96, 30, 14))
        for i in range(8):
            petal = pygame.math.Vector2(0, -30).rotate(45 * i) + (50, 48)
            pygame.draw.circle(art, colour, petal, 16)
        pygame.draw.circle(art, (240, 160, 50), (50, 48), 15)
        return art

    def _build_ducklings(self) -> tuple[Sprite, ...]:
        """The duckling at each counting size, anchored at its feet."""
        art = None
        if name := _table(self._stage, "props").get("duckling"):
            try:
                art = _load(self._stage_dir, name)
            except _ERRORS as exc:
                log.warning("Ignoring the painted duckling: %s", exc)
        if art is None:
            art = animal_art.mini_sprite("duck", max(24, self.layout.px(DUCKLING_HEIGHTS[0])))
        art = _cut(art, _ink(art))
        return tuple(_trimmed(_to_height(art, self.layout.h * height), 0.5, 1.0)
                     for height in DUCKLING_HEIGHTS)

    def _word(self, text: str) -> Sprite:
        lay = self.layout
        face = typeface.fit("display", text, lay.word_width, lay.word_size, root=self._root)
        image = _rgba(typeface.render(face, text, WORD_COLOUR))
        return _trimmed(image, 0.5, face.get_ascent() / image.get_height())

    def word(self, text: str) -> Sprite:
        """A word for the bank, anchored at the middle of its baseline. Friends' names, "one" to
        "ten" and "night night" are ready; anything else is set on first use."""
        if text not in self._words:
            self._words[text] = self._word(text)
        return self._words[text]

    # ------------------------------------------------------------- accounting

    def held(self) -> dict[str, int]:
        """Bytes of picture held, by kind (width x height x 4)."""
        def total(images) -> int:
            unique = {id(s): s for s in images if s is not None}
            return sum(_size(s) for s in unique.values())
        return {
            "page": total((self._plate, self._night_plate, self.page, self.behind, self._bank, self.bank,
                           self._disc.image, self._rim.image)),
            "friends": total(s for hero in self.heroes.values()
                             for s in (hero.image, *(patch for _, patch in hero.shut))),
            "small": total(image for poses in self._small.values() for image in poses.values()),
            "dancers": total(self._dancers.values()),
            "words": total(s.image for s in self._words.values()),
            "companions": total(s.image for s in (*self.pip.values(), *self.lily.values(), self.pad)),
            "props": total(s.image for s in (*(b for steps in self.daisies for b in steps),
                                             *self.ducklings))
            + total(image for turning in (*self.blossoms, *self.petals) for image in turning),
            "tones": total(dim for _, dim in self._tones.values()),
        }
