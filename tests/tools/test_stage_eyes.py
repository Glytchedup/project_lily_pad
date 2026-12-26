"""``stage_eyes``: the far lids of the bear, the lion and the alligator, the gap between the lion's front legs,
and the steps whose swung-out tail the splice had cut."""

import os
import sys
import tomllib
from pathlib import Path

import pytest

pytest.importorskip("PIL")
np = pytest.importorskip("numpy")
ndimage = pytest.importorskip("scipy.ndimage")

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
sys.path.append(str(REPO / "tools/art"))           # the tools import their neighbours as scripts do

import pack  # noqa: E402
import stage_eyes  # noqa: E402
import stage_pack  # noqa: E402

STAGE = Path(os.environ.get("LILYPAD_STAGE_KIT", REPO / "src/lilypad/assets/stage"))
MASTERS = REPO / "work/stage2/spliced"
FAR_EYE = {"alligator": (755, 64, 800, 122), "bear": (672, 184, 706, 232),
           "lion": (654, 203, 690, 258)}                                  # the open far eye in idle.webp
FRIENDS = sorted(FAR_EYE)
ROUND_EYED = ["bear", "lion"]              # their blink master left the far eye wide open; the alligator's did not
GAP = (505, 525, 537, 613)                 # between the lion's front legs
POSES = ("idle", "blink", "step")


def frame(name, pose):
    with Image.open(STAGE / name / f"{pose}.webp") as image:
        return image.convert("RGBA")


def eye_whites(image, box):
    return int((np.asarray(image.crop(box))[..., :3].min(axis=2) > 225).sum())


def open_eyed(name):
    """A blink frame whose far eye is still open, as the masters have it."""
    image = frame(name, "blink")
    image.paste(frame(name, "idle").crop(FAR_EYE[name]), FAR_EYE[name][:2])
    return image


def source_for(name):
    """What a coat of paint is tried on. The alligator's lid is narrower than its open eye, so it takes the blink."""
    return open_eyed(name) if name in ROUND_EYED else frame(name, "blink")


def brightest_grey(image, box):
    return int(np.asarray(image.crop(box))[..., :3].min(axis=2).max())


def dark(image, box):
    return np.asarray(image.crop(box))[..., :3].sum(axis=2) < 140


@pytest.mark.parametrize("name", ROUND_EYED)
def test_the_shipped_blink_shows_no_open_far_eye(name):
    assert eye_whites(frame(name, "idle"), FAR_EYE[name]) > 60          # the box is on the eye
    blink = frame(name, "blink").crop(FAR_EYE[name])
    assert eye_whites(blink, (0, 0, *blink.size)) <= 5                  # the bear's pale muzzle clips a corner
    # What is dark in there is one lid: wide and low, with fur over and under it.
    dark = np.asarray(blink)[..., :3].sum(axis=2) < 200
    labels, count = ndimage.label(dark, np.ones((3, 3)))
    inside = [part for part in ndimage.find_objects(labels)
              if part[0].start > 8 and part[0].stop < dark.shape[0] - 8 and part[1].start < dark.shape[1] - 8]
    assert len(inside) == 1, count                                      # the head's outline clips the right edge
    rows, columns = inside[0]
    assert columns.stop - columns.start >= 20 and rows.stop - rows.start <= 16


def test_the_alligators_far_eye_is_one_wide_lid_with_no_speck_under_it():
    assert eye_whites(frame("alligator", "idle"), FAR_EYE["alligator"]) > 30   # the box is on the eye
    blink = frame("alligator", "blink")
    assert brightest_grey(blink, (772, 106, 794, 121)) < 180             # no speck of light under the lid
    assert not dark(blink, (772, 107, 790, 112)).any()                   # the lid does not hook down to the ridge
    assert dark(blink, (767, 91, 790, 106)).any(axis=0).all()            # and it runs the width of the eye


@pytest.mark.parametrize("name", FRIENDS)
def test_the_blink_differs_from_idle_in_two_separate_eyes(name):
    idle, blink = (np.asarray(frame(name, pose)).astype(int) for pose in ("idle", "blink"))
    change = np.abs(idle - blink)[..., :3].max(axis=2) > 40
    labels, _ = ndimage.label(change, np.ones((3, 3)))
    sizes = np.bincount(labels.ravel())[1:]
    areas = [part for part, size in zip(ndimage.find_objects(labels), sizes) if size > 200]
    eye_at = tomllib.loads((STAGE / "manifest.toml").read_text(encoding="utf-8"))["animals"][name]["eye_at"]
    left, _, right, _ = FAR_EYE[name]
    near, far = sorted(areas, key=lambda part: part[1].start)
    assert near[1].start < eye_at[0] * idle.shape[1] < near[1].stop < left
    assert left - 4 <= far[1].start and far[1].stop <= right + 4


@pytest.mark.parametrize("name", FRIENDS)
def test_painting_twice_gives_the_same_bytes(name):
    source = source_for(name)
    before = source.tobytes()
    first, second = (stage_eyes.shut_far_eye(name, source) for _ in range(2))
    assert source.tobytes() == before != first.tobytes()
    assert pack._encode(first, False) == pack._encode(second, False)
    assert stage_eyes.shut_far_eye(name, first).tobytes() == first.tobytes()     # nor does a second coat show


@pytest.mark.parametrize("name", FRIENDS)
def test_only_the_far_eye_is_painted(name):
    source = source_for(name)
    a, b = np.asarray(source), np.asarray(stage_eyes.shut_far_eye(name, source))
    assert np.array_equal(a[..., 3], b[..., 3])
    rows, columns = np.nonzero((a != b).any(axis=2))
    left, top, right, bottom = FAR_EYE[name]
    assert left - 6 <= columns.min() and columns.max() <= right + 6
    assert top - 6 <= rows.min() and rows.max() <= bottom + 10


def test_fur_is_filled_in_from_fur_and_not_from_a_dark_line():
    rgb = np.full((20, 20, 3), (200.0, 150.0, 90.0))
    rgb[12:] = (80, 40, 50)                                          # a face line touching the eye
    hole = np.zeros((20, 20), bool)
    hole[4:12, 5:15] = True
    rgb[hole] = 255
    stage_eyes._fill(rgb, hole, (200, 150, 90), 30)
    assert np.allclose(rgb[hole], (200, 150, 90))


def test_other_friends_are_left_alone_and_a_new_size_is_refused():
    image = Image.new("RGBA", (10, 10))
    ImageDraw.Draw(image).ellipse((2, 2, 7, 7), fill="white")
    assert stage_eyes.shut_far_eye("fox", image) is image
    with pytest.raises(ValueError, match="measure it again"):
        stage_eyes.shut_far_eye("bear", image)


def test_the_credits_say_who_painted_the_lid_after_a_repack():
    files = ["alligator/blink.webp", "bear/idle.webp", "bear/blink.webp", "fox/blink.webp",
             "lion/idle.webp", "lion/blink.webp", "lion/step.webp"]
    rows = stage_pack.credit_rows(files).splitlines()[-len(files):]
    assert ["far eyelid" in row for row in rows] == [True, False, True, False, False, True, False]
    assert ["gap between the legs" in row for row in rows] == [False, False, False, False, True, True, False]
    shipped = (STAGE / "CREDITS.md").read_text(encoding="utf-8").splitlines()
    assert all(row in shipped for row in rows)


@pytest.mark.parametrize("pose", POSES)
def test_no_white_shows_between_the_lions_front_legs(pose):
    pixels = np.asarray(frame("lion", pose).crop(GAP)).astype(int)
    opaque_white = (pixels[..., 3] > 100) & (pixels[..., :3].min(axis=2) > 190)
    assert not opaque_white.any()


@pytest.mark.parametrize("pose", ("idle", "blink"))
def test_the_gap_is_see_through_and_its_dark_line_is_whole(pose):
    alpha = np.asarray(frame("lion", pose).crop(GAP))[..., 3]
    labels, count = ndimage.label(alpha < 10)
    assert count == 1
    hole = labels == 1
    assert hole.sum() > 600
    assert not (hole[0].any() or hole[-1].any() or hole[:, 0].any() or hole[:, -1].any())   # closed all round
    near = [ndimage.binary_dilation(hole, np.ones((3, 3)), n) for n in (2, 4)]
    ring = near[1] & ~near[0]                                             # past the soft edge: the line itself
    assert alpha[ring].min() > 240


def gapped():
    """A lion-sized frame: a dark block with a white hole in it, one column of the hole's edge half white."""
    size, line = stage_eyes.GAPS["lion"].size, stage_eyes.GAPS["lion"].line
    image = Image.new("RGBA", size)
    draw = ImageDraw.Draw(image)
    draw.rectangle((500, 520, 540, 620), fill=(*line, 255))
    draw.rectangle((515, 540, 525, 590), fill=(255, 255, 255, 255))
    half = tuple((c + 255) // 2 for c in line)
    draw.line((514, 540, 514, 590), fill=(*half, 255))
    return image


def test_a_gap_is_cleared_with_a_soft_edge_the_same_way_every_time():
    source = gapped()
    before = source.tobytes()
    first, second = (stage_eyes.clear_gap("lion", source) for _ in range(2))
    assert source.tobytes() == before
    assert first.tobytes() == second.tobytes() == stage_eyes.clear_gap("lion", first).tobytes()
    assert first.getpixel((520, 560))[3] == 0
    assert 100 < first.getpixel((514, 560))[3] < 155                      # half white: half see-through
    assert first.getpixel((513, 560)) == source.getpixel((513, 560))      # the line itself is untouched
    a, b = np.asarray(source), np.asarray(first)
    rows, columns = np.nonzero((a != b).any(axis=2))
    assert (columns.min(), rows.min(), columns.max(), rows.max()) == (514, 540, 525, 590)


def test_a_frame_without_the_gap_is_left_alone_and_a_new_size_is_refused():
    image = Image.new("RGBA", stage_eyes.GAPS["lion"].size)
    assert stage_eyes.clear_gap("lion", image) is image
    assert stage_eyes.clear_gap("fox", image) is image
    with pytest.raises(ValueError, match="measure it again"):
        stage_eyes.clear_gap("lion", Image.new("RGBA", (10, 10)))


#: The longest run of columns, left of the middle, that may start dead level two rows above the splice:
#: a tail cut through is a long one. A smooth back or belly gives a few.
LEVEL_CUT = {"brachiosaurus": 22, "elephant": 12, "horse": 4, "lion": 20, "triceratops": 15,
             "unicorn": 6, "yak": 10, "zebra": 13}


@pytest.mark.parametrize("name", sorted(LEVEL_CUT))
def test_no_step_ends_a_tail_in_a_level_cut(name):
    ink = np.asarray(frame(name, "idle"))[..., 3] > 127
    rows = np.flatnonzero(ink.any(axis=1))
    seam = rows[0] + round(0.55 * (rows[-1] + 1 - rows[0]))           # where stage_build joined the two
    alpha = np.asarray(frame(name, "step"))[..., 3].astype(int)
    half = alpha.shape[1] // 2
    starts = (alpha[seam + 7, :half] > 200) & (alpha[seam - 11, :half] < 40)
    labels, count = ndimage.label(starts)
    longest = max(np.bincount(labels)[1:], default=0) if count else 0
    assert longest <= LEVEL_CUT[name]


def test_the_stegosauruss_step_has_the_tip_of_its_tail():
    """Its tail swings up across the splice: cut there, the tip and its spikes are all but gone."""
    tip = np.asarray(frame("stegosaurus", "step"))[330:350, 70:110, 3]
    assert (tip > 200).mean() > 0.5


def test_mending_takes_what_is_behind_the_cut_from_the_panel(monkeypatch):
    monkeypatch.setitem(stage_eyes.MEND, "toy", stage_eyes.Mend((200, 100), (-2, 0), 80))
    step = Image.new("RGBA", (200, 100))
    draw = ImageDraw.Draw(step)
    draw.rectangle((10, 50, 180, 90), fill=(200, 0, 0, 255))              # the tail, cut through at row 50
    draw.rectangle((150, 10, 180, 49), fill=(200, 0, 0, 255))             # the head
    panel = Image.new("RGBA", (202, 100))
    draw = ImageDraw.Draw(panel)
    draw.rectangle((12, 30, 182, 90), fill=(0, 0, 200, 255))              # the whole tail, two columns right
    draw.rectangle((0, 5, 5, 9), fill=(0, 0, 200, 255))                   # ink outside the step's own box
    before = step.tobytes()
    first, second = (stage_eyes.mend_step("toy", step, panel) for _ in range(2))
    assert step.tobytes() == before
    assert first.tobytes() == second.tobytes()
    assert first.getpixel((30, 35)) == (0, 0, 200, 255)                   # the tail is whole again
    assert first.getpixel((30, 70)) == (0, 0, 200, 255)
    assert first.getpixel((150, 70)) == (200, 0, 0, 255)
    assert first.getpixel((130, 35))[3] == 0
    assert first.getchannel("A").getbbox() == step.getchannel("A").getbbox()
    with pytest.raises(ValueError, match="measure it again"):
        stage_eyes.mend_step("toy", Image.new("RGBA", (10, 10)), panel)


def test_the_credits_say_whose_tail_was_mended():
    files = ["lion/idle.webp", "lion/step.webp", "fox/step.webp"]
    rows = stage_pack.credit_rows(files).splitlines()[-len(files):]
    assert ["tail made whole" in row for row in rows] == [False, True, False]


@pytest.mark.skipif(not MASTERS.is_dir(), reason="the registered masters are not in the repo")
@pytest.mark.parametrize("name", sorted({*FRIENDS, *stage_eyes.MEND}))
def test_the_pack_writes_the_shipped_frame_every_time(name, tmp_path):
    painted = tomllib.loads((stage_pack.PAINTED / "manifest.toml").read_text(encoding="utf-8"))["animals"][name]
    written = []
    for run in ("a", "b"):
        stage_pack.pack_one(name, painted, MASTERS, tmp_path / run)
        written.append([(tmp_path / run / name / f"{pose}.webp").read_bytes() for pose in POSES])
    assert written[0] == written[1]
    for pose in POSES:
        with Image.open(tmp_path / "a" / name / f"{pose}.webp") as image:
            packed = np.asarray(image.convert("RGBA")).astype(int)
        shipped = np.asarray(frame(name, pose)).astype(int)
        # Pixels, not bytes: another libwebp may write other bytes for the same picture.
        seen = shipped[..., 3] > 0                                       # colour under nothing is not a picture
        assert np.abs(packed - shipped)[seen].max() <= 8
        assert np.abs(packed - shipped)[..., 3].max() <= 8
