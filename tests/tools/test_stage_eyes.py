"""The bear and the lion sleep with both eyes shut: the far lid is painted by ``stage_eyes``."""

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
FAR_EYE = {"bear": (672, 184, 706, 232), "lion": (654, 203, 690, 258)}    # the open far eye in idle.webp
FRIENDS = sorted(FAR_EYE)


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


@pytest.mark.parametrize("name", FRIENDS)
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
    source = open_eyed(name)
    before = source.tobytes()
    first, second = (stage_eyes.shut_far_eye(name, source) for _ in range(2))
    assert source.tobytes() == before != first.tobytes()
    assert pack._encode(first, False) == pack._encode(second, False)
    assert stage_eyes.shut_far_eye(name, first).tobytes() == first.tobytes()     # nor does a second coat show


@pytest.mark.parametrize("name", FRIENDS)
def test_only_the_far_eye_is_painted(name):
    source = open_eyed(name)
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
    files = ["bear/idle.webp", "bear/blink.webp", "fox/blink.webp", "lion/blink.webp"]
    rows = stage_pack.credit_rows(files).splitlines()[-4:]
    assert ["stage_eyes.py" in row for row in rows] == [False, True, False, True]
    shipped = (STAGE / "CREDITS.md").read_text(encoding="utf-8").splitlines()
    assert all(row in shipped for row in rows)


@pytest.mark.skipif(not MASTERS.is_dir(), reason="the registered masters are not in the repo")
@pytest.mark.parametrize("name", FRIENDS)
def test_the_pack_writes_the_shipped_frame_every_time(name, tmp_path):
    painted = tomllib.loads((stage_pack.PAINTED / "manifest.toml").read_text(encoding="utf-8"))["animals"][name]
    written = []
    for run in ("a", "b"):
        stage_pack.pack_one(name, painted, MASTERS, tmp_path / run)
        written.append([(tmp_path / run / name / f"{pose}.webp").read_bytes() for pose in ("idle", "blink", "step")])
    assert written[0] == written[1]
    with Image.open(tmp_path / "a" / name / "blink.webp") as image:
        packed = np.asarray(image.convert("RGBA")).astype(int)
    # Pixels, not bytes: another libwebp may write other bytes for the same picture.
    assert np.abs(packed - np.asarray(frame(name, "blink"))).max() <= 8
