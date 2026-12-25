"""Shut the far eye in the stage kit's blink frames of the bear and the lion.

The painted sheets shut only the near eye of these two, which reads as a wink when the stage holds the frame.
``stage_pack.py`` calls ``shut_far_eye`` on the packed blink frame before it is encoded; there is nothing to run here.
Each ``FAR_EYES`` row is in pixels of that packed frame, so it holds for the size it names and no other.

The eye is filled with fur that runs in smoothly from the fur around it, then the face's own dark line is
drawn again where the eye covered it, and last the lid: a tapered arc in the colour of the near lid.
Only pixels inside the outline change, never alpha, and nothing is random: a second coat gives the same picture.
"""

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy import sparse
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
}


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
