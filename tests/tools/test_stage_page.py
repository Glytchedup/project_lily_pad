import sys
from pathlib import Path

import pytest

pytest.importorskip("PIL")
np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.append(str(REPO / "tools/art"))           # the tool imports its neighbours as a script does

import stage_page  # noqa: E402

BANK = REPO / "src/lilypad/assets/stage/page/bank.webp"
CREAM = (255, 241, 214)
FACE = (84, 135, 116)          # the painted face where the word stands
LIP_ROW, TOP = 31, 671         # the strip's lip row in the centre column, and its top row on screen


def luminance(rgb):
    v = np.asarray(rgb, dtype=float) / 255
    linear = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    return linear @ [0.2126, 0.7152, 0.0722]


def contrast(behind):
    return (luminance(CREAM) + 0.05) / (luminance(behind) + 0.05)


def under_the_word(rgb):
    """The part of a 1080-row screen's bank that the word can cover: caps to descenders, 0.50 W."""
    word_top, word_foot = 782 - TOP, 998 - TOP
    # The widest word's ink is columns 486 to 1435. Whole patches inside that: the patch at 1432 is
    # mostly beyond the ink and lies on a pale painted grass tuft.
    left, right = 488, 1432
    return rgb[word_top:word_foot, left:right]


def flat_strip():
    rgba = np.zeros((stage_page.H - TOP, stage_page.W, 4), np.uint8)
    rgba[LIP_ROW:, 100:-100] = (*FACE, 255)
    return Image.fromarray(rgba, "RGBA")


def test_the_face_is_deepened_and_the_lip_and_alpha_are_left_alone():
    before = np.asarray(flat_strip())
    after = np.asarray(stage_page.deepen(flat_strip()))
    assert np.array_equal(after[..., 3], before[..., 3])
    lit = LIP_ROW + int(stage_page.SHADE_FROM * stage_page.H)
    assert np.array_equal(after[:lit], before[:lit])
    assert contrast(under_the_word(after[..., :3])).min() >= 4.7


def test_the_shading_darkens_towards_the_foot_with_no_step():
    column = np.asarray(stage_page.deepen(flat_strip()))[LIP_ROW:, stage_page.W // 2, 1].astype(int)
    steps = np.diff(column)
    assert steps.max() <= 0 and steps.min() >= -2
    assert column[-1] < column[len(column) // 3]


def test_the_shading_follows_a_lip_that_falls_away_at_the_sides():
    rgba = np.array(flat_strip())
    rgba[:200, :600] = 0                                   # a shoulder, far below the centre's lip
    after = np.asarray(stage_page.deepen(Image.fromarray(rgba, "RGBA")))
    assert tuple(after[205, 300, :3]) == FACE


def test_the_shipped_bank_carries_the_cream_word():
    with Image.open(BANK) as image:
        rgba = np.asarray(image.convert("RGBA")).astype(float)
    face = under_the_word(rgba)
    assert face[..., 3].min() == 255
    # Stroke-sized patches: single flecks of paint are not what the eye reads against.
    patches = face[..., :3].reshape(face.shape[0] // 8, 8, face.shape[1] // 8, 8, 3).mean(axis=(1, 3))
    assert contrast(patches).min() >= 4.7
