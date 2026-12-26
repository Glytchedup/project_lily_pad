"""Touch up the stage kit's frames: shut a far eye in a blink, open a gap the background removal missed, mend a
step whose tail is cut.

The painted sheets shut only the near eye of the bear and the lion, which reads as a wink when the stage holds the
frame, and leave the alligator's far lid cramped around a speck of light. They also leave the lion an opaque white
sliver between the front legs. ``stage_pack.py`` calls ``shut_far_eye`` on the packed blink frame and ``clear_gap``
on every packed frame before it is encoded, and ``mend_step`` on the step master before it is packed; there is
nothing to run here.
Each ``FAR_EYES`` and ``GAPS`` row is in pixels of those packed frames, so it holds for the size it names and no other.

The eye is filled with fur that runs in smoothly from the fur around it, then the face's own dark line is
drawn again where the eye covered it, and last the lid: a tapered arc in the colour of the near lid.
For an eye, only pixels inside the outline change, never alpha.

A gap is made see-through. Its soft edge is unmixed from the white: a pixel part way between white and the dark line
becomes the line's colour, that much less opaque, so the line keeps its width. Nothing is random, and a second coat
gives the same picture.

A walker's step master is ``idle`` above a level line and the step panel below it. A tail that the step swings out
starts above that line, so the join cuts it through. ``mend_step`` takes everything behind a column from the step
panel instead: the panel is whole, and at that column the two backs lie on each other. Each ``MEND`` row is in
pixels of the masters.
"""

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage, sparse
from scipy.sparse.linalg import spsolve

SCALE = 8                    # strokes and outlines are drawn this much larger, then averaged down


@dataclass(frozen=True)
class Stroke:
    """A brush line through ``(x, y, width)`` points."""
    points: tuple
    colour: tuple


@dataclass(frozen=True)
class FarEye:
    size: tuple              # the packed frame's size
    outline: tuple           # the open eye with its dark rim: everything inside is painted over
    fur: tuple               # the colour of the fur around it
    reach: int               # how far from ``fur`` a neighbour's channel may be and still be fur
    strokes: tuple           # drawn over the fur, in this order


FAR_EYES = {
    "bear": FarEye(
        size=(844, 700),
        outline=((669, 219), (670, 205), (672, 195), (677, 187), (683, 184), (690, 184), (697, 192),
                 (701, 202), (703.5, 208), (705.5, 213), (706, 219), (704, 226), (701, 233),
                 (692, 231), (684, 227.5), (676, 223)),
        fur=(184, 118, 74), reach=34,
        strokes=(
            Stroke(((668, 218.2, 1.0), (676, 222.7, 2.8), (684, 227.2, 3.8), (692, 231.3, 4.0), (701, 234.2, 4.0)),
                   (86, 44, 50)),
            Stroke(((676.5, 216.5, 2.0), (681.5, 210.9, 5.2), (689, 207.6, 6.2), (696.5, 208.8, 5.4), (702.5, 213.3, 2.0)),
                   (68, 20, 30)),
        )),
    "lion": FarEye(
        size=(786, 700),
        outline=((653, 221), (656.5, 211), (662, 205), (670, 203), (678, 206), (684, 213), (688.5, 224), (690, 235),
                 (689, 243), (686, 250), (681, 257.5), (678, 261), (675, 262), (668, 257), (660, 251), (654.5, 246),
                 (652.9, 232)),
        fur=(222, 160, 94), reach=42,
        strokes=(
            Stroke(((658, 246.3, 0.8), (664, 250.0, 2.6), (670, 254.0, 3.8), (676, 258.6, 4.6), (681, 263.2, 4.8)),
                   (92, 44, 50)),
            Stroke(((658.5, 240, 2.0), (663, 234.4, 5.8), (669.8, 231.2, 7.0), (678.5, 233.8, 6.0), (686.5, 242, 2.0)),
                   (68, 20, 30)),
        )),
    "alligator": FarEye(
        size=(1040, 527),
        outline=((763, 108.5), (762.5, 103), (767, 97), (773, 93), (780, 91.5), (788, 93), (791.5, 101), (793, 107),
                 (793.5, 113), (793.5, 120.5), (787, 121.5), (780, 119.5), (773, 116.5), (768, 112.5)),
        fur=(128, 122, 92), reach=30,
        strokes=(
            # The head's rim and the ridge under the eye, where the old lid lay over them.
            Stroke(((787.5, 94, 2.0), (791.5, 101, 3.0), (794, 109, 3.4), (795, 116, 3.4), (795, 122, 3.0)),
                   (74, 52, 61)),
            Stroke(((768, 112.5, 2.0), (775, 117.5, 4.0), (783, 121, 4.5), (795, 123, 4.0)), (52, 31, 41)),
            Stroke(((764.5, 105.5, 1.8), (770, 99.5, 4.8), (778.5, 96, 6.2), (786, 97.5, 5.8), (792.5, 103, 3.4)),
                   (45, 25, 33)),
        )),
}


@dataclass(frozen=True)
class Gap:
    size: tuple              # the packed frame's size
    box: tuple               # holds the gap and nothing else that is near white
    line: tuple              # the colour of the dark line around it
    poses: tuple             # the frames that have it, for the credits


GAPS = {
    "lion": Gap(size=(786, 700), box=(505, 525, 537, 613), line=(90, 44, 56), poses=("idle", "blink")),
}
WHITE = 225                  # every channel above this is the background showing
EDGE = 2                     # pixels round the gap that hold some of its white


def clear_gap(name, frame):
    """``frame`` with its missed background made see-through; the same image where there is none."""
    gap = GAPS.get(name)
    if gap is None:
        return frame
    if frame.size != gap.size:
        raise ValueError(f"{name}'s gap is placed on a {gap.size} frame, not {frame.size}: measure it again")
    pixels = np.array(frame)
    left, top, right, bottom = gap.box
    part = pixels[top:bottom, left:right]
    white = (part[..., 3] > 200) & (part[..., :3].min(axis=2) > WHITE)
    if not white.any():
        return frame
    line = np.array(gap.line, dtype=float)
    span = np.median(part[white, :3], axis=0) - line
    share = np.clip((part[..., :3] - line) @ span / (span @ span), 0, 1)       # how much of a pixel is white
    edge = ndimage.binary_dilation(white, np.ones((3, 3)), EDGE) & ~white & (share > 0.08)
    part[edge, 3] = np.rint(part[edge, 3] * (1 - share[edge])).astype(np.uint8)
    part[white, 3] = 0
    part[white | edge, :3] = gap.line                                          # no pale fringe when it is scaled
    return Image.fromarray(pixels, "RGBA")


@dataclass(frozen=True)
class Mend:
    size: tuple              # the step master's size
    shift: tuple             # where the cut step panel lies on it
    cut: int                 # everything left of this column comes from the panel


MEND = {
    "brachiosaurus": Mend((1026, 1139), (-2, 0), 560),
    "elephant": Mend((1017, 1011), (-2, 0), 420),
    "horse": Mend((1096, 1107), (-2, 1), 660),
    "lion": Mend((1113, 1005), (-2, 0), 600),
    "stegosaurus": Mend((1011, 754), (-6, -13), 420),
    "triceratops": Mend((1040, 873), (-2, 0), 520),
    "unicorn": Mend((1020, 1178), (-2, -1), 520),
    "yak": Mend((973, 847), (-2, 0), 220),
    "zebra": Mend((1027, 1080), (-2, 0), 400),
}
JOIN = 30                    # columns over which the panel gives way to the master


def mend_step(name, step, panel):
    """``step`` with what lies behind the cut taken from its ``panel``, so that the tail is whole."""
    mend = MEND[name]
    if step.size != mend.size:
        raise ValueError(f"{name}'s step is mended on a {mend.size} master, not {step.size}: measure it again")
    whole = Image.new("RGBA", step.size)
    whole.paste(panel, mend.shift)
    across = np.clip((mend.cut + JOIN / 2 - np.arange(step.width)) / JOIN, 0, 1)
    weight = Image.fromarray(np.tile(np.rint(across * 255).astype(np.uint8), (step.height, 1)))
    # Mixed with alpha multiplied in, so that a clear pixel lends no colour.
    out = Image.composite(whole.convert("RGBa"), step.convert("RGBa"), weight).convert("RGBA")
    # Kept inside the step's own ink: a wider frame would rescale all three of the creature's frames.
    kept = Image.new("RGBA", step.size)
    kept.paste(out.crop(box := step.getchannel("A").getbbox()), box[:2])
    return kept


def _fill(rgb, hole, fur, reach):
    """Paint ``hole`` with the smoothest blend of the fur at its edge; other neighbours lend no colour."""
    index = np.full(hole.shape, -1)
    index[hole] = np.arange(hole.sum())
    donor = ~hole & (np.abs(rgb - np.array(fur)).max(axis=2) <= reach)
    count = int(hole.sum())
    diagonal, known, rows, cols = np.zeros(count), np.zeros((count, 3)), [], []
    for y, x in zip(*np.nonzero(hole)):
        here = index[y, x]
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if hole[ny, nx]:
                rows.append(here)
                cols.append(index[ny, nx])
            elif donor[ny, nx]:
                known[here] += rgb[ny, nx]
            else:
                continue
            diagonal[here] += 1
    matrix = sparse.diags(diagonal) - sparse.coo_matrix((np.ones(len(rows)), (rows, cols)), (count, count))
    rgb[hole] = spsolve(matrix.tocsc(), known)


def _coverage(size, draw_on):
    mask = Image.new("L", (size[0] * SCALE, size[1] * SCALE))
    draw_on(ImageDraw.Draw(mask))
    return np.asarray(mask.resize(size, Image.Resampling.BOX), dtype=float) / 255


def _curve(points, steps=24):
    """A smooth (Catmull-Rom) run of x, y and width through every point."""
    p = np.array([points[0], *points, points[-1]], dtype=float)
    run = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for t in np.linspace(0, 1, steps, endpoint=False):
            run.append(b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a))))
    return [*run, p[-1]]


def _stroke(rgb, stroke, origin):
    def dabs(draw):
        for x, y, width in _curve(stroke.points):
            x, y, r = (x - origin[0]) * SCALE, (y - origin[1]) * SCALE, width / 2 * SCALE
            draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
    cover = _coverage((rgb.shape[1], rgb.shape[0]), dabs)[..., None]
    rgb[:] = rgb * (1 - cover) + np.array(stroke.colour) * cover


def shut_far_eye(name, blink):
    """``blink`` with the far eye painted shut; the same image for a creature that needs nothing."""
    eye = FAR_EYES.get(name)
    if eye is None:
        return blink
    if blink.size != eye.size:
        raise ValueError(f"{name}'s far eye is placed on a {eye.size} frame, not {blink.size}: measure it again")
    points = list(eye.outline) + [p[:2] for s in eye.strokes for p in s.points]
    xs, ys = zip(*points)
    box = int(min(xs)) - 8, int(min(ys)) - 8, int(max(xs)) + 9, int(max(ys)) + 9
    frame = np.array(blink)
    part = frame[box[1]:box[3], box[0]:box[2]]
    rgb = part[..., :3].astype(float)
    outline = [((x - box[0]) * SCALE, (y - box[1]) * SCALE) for x, y in eye.outline]
    hole = _coverage((rgb.shape[1], rgb.shape[0]), lambda draw: draw.polygon(outline, fill=255)) >= 0.5
    _fill(rgb, hole, eye.fur, eye.reach)
    for stroke in eye.strokes:
        _stroke(rgb, stroke, box)
    part[hole, :3] = np.clip(np.rint(rgb[hole]), 0, 255).astype(np.uint8)
    return Image.fromarray(frame, "RGBA")
