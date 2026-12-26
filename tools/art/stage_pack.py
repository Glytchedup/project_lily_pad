"""Pack the whole painted cast again at stage size (about twice the painted kit) into assets/stage.

    python tools/art/stage_pack.py [--masters work/stage2/spliced] [--root src/lilypad/assets/stage]

    add --sheets DIR if the pose sheets are not in work/prod/sheets

Offline. It reads the registered masters the painted kit was packed from, keeps that kit's canvas margins
(``stage_build``) so its ``eye_at`` fractions still land, and copies its credits rows (rows ``stage_page.py`` added are
kept). Each box below bounds
the whole canvas, margins included, and no master is upscaled. Rerunning writes the same bytes.

A creature repainted after the masters were saved (``REPAINTED``) is first rebuilt from its pose sheet with
``stage_build``, in a temporary directory. ``stage_eyes`` shuts the far eye where the painted blink left it open,
opens the gap the background removal missed and mends a step whose tail the splice cut (from the cut panels, in
``cut/`` beside the masters).
"""

import argparse
import hashlib
import tomllib
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

import pack
import splice
import stage_build as sb
import stage_eyes

REPO = Path(__file__).resolve().parents[2]
PAINTED = REPO / "src/lilypad/assets/painted"
WIDTH, HEIGHT = 1040, 700
HEIGHTS = {"giraffe": 900, "brachiosaurus": 800, "pip": 480}
PIP_POSES = ("idle", "blink", "cheer", "eyes_white")
REPAINTED = {"velociraptor"}  # gained its feathers and kitten rider after work/stage2 was built


def margin_canvas(images, height, max_width=None, cap=False):
    """``stage_build``'s margins added at master size, then one scale for the whole canvas."""
    w, h = images[0].size
    top = round(h * sb.MARGIN / (1 - 2 * sb.MARGIN))
    canvas_h = h + 2 * top
    side = max(top, ceil(sb.SQUASH_SIDE * w))
    canvas_w = w + 2 * side
    scale = min(height / canvas_h, (max_width or pack.MAX_WIDTH) / canvas_w)
    if cap:
        scale = min(scale, 1.0)
    size = round(canvas_w * scale), round(canvas_h * scale)
    frames = []
    for image in images:
        canvas = Image.new("RGBA", (canvas_w, canvas_h))
        canvas.paste(image, (side, top))
        frames.append(canvas.resize(size, Image.Resampling.LANCZOS))
    return frames


def pack_one(name, painted, masters, root):
    """Pack one creature with the painted build's registration fallback and its hand-checked eye."""
    gait = "pip" if name == "pip" else sb.GAIT[name]
    poses = PIP_POSES if name == "pip" else ("idle", "blink", "step")[:len(painted["frames"])]
    panels = [masters / name / f"item{i}.png" for i in range(len(poses))]
    saved = pack.scale_canvas, splice.register
    mended, as_cut = TemporaryDirectory(), {}
    if name in stage_eyes.MEND:
        with Image.open(panels[2]) as step, Image.open(masters.parent / "cut" / name / "item2.png") as cut:
            whole = stage_eyes.mend_step(name, step.convert("RGBA"), cut.convert("RGBA"))
            as_cut[whole.tobytes()] = step.convert("RGBA")
        panels[2] = Path(mended.name) / "item2.png"
        whole.save(panels[2])

    def canvas(*args, **kwargs):
        frames = margin_canvas(*args, **kwargs)
        frames[1] = stage_eyes.shut_far_eye(name, frames[1])
        return [stage_eyes.clear_gap(name, frame) for frame in frames]

    def register(master, edit, eye=None):
        # A mended step lies where the joined one did: the swung-out tail must not move the body.
        return sb._register(master, as_cut.get(edit.tobytes(), edit), eye)

    pack.scale_canvas, splice.register = canvas, register
    sb.FALLBACK["offset"] = sb.base_offset if gait in ("walk", "pip") else sb.centroid_offset
    try:
        return pack.pack(name, panels, gait=gait, root=root, eye=painted["eye_at"],
                         height=HEIGHTS.get(name, HEIGHT), max_width=WIDTH)[0]
    finally:
        pack.scale_canvas, splice.register = saved
        mended.cleanup()


def credit_rows(files, current=""):
    """The painted kit's heading and its rows for the same relative paths, then the rows other tools added."""
    lines = (PAINTED / "CREDITS.md").read_text(encoding="utf-8").splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("| `"))
    rows = {line.split("`")[1]: line for line in lines[first:] if line.startswith("| `")}
    notes = [(f"{name}/blink.webp", "far eyelid painted") for name in stage_eyes.FAR_EYES]
    notes += [(f"{name}/step.webp", "tail made whole") for name in stage_eyes.MEND]
    notes += [(f"{name}/{pose}.webp", "gap between the legs cleared")
              for name, gap in stage_eyes.GAPS.items() for pose in gap.poses]
    for file, note in notes:
        if file in rows:
            rows[file] = rows[file].removesuffix(" |") + f"; {note} by `tools/art/stage_eyes.py` |"
    head = ["# Stage art credits", "", *lines[first - 2:first]]
    others = [line for line in current.splitlines() if line.startswith("| `") and line.split("`")[1] not in files]
    return "\n".join(head + [rows[file] for file in files] + others) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--masters", type=Path, default=REPO / "work/stage2/spliced")
    p.add_argument("--root", type=Path, default=REPO / "src/lilypad/assets/stage")
    p.add_argument("--sheets", type=Path, default=REPO / "work/prod/sheets")
    args = p.parse_args(argv)
    doc = tomllib.loads((PAINTED / "manifest.toml").read_text(encoding="utf-8"))
    cast = {**doc["animals"], "pip": doc["pip"]}
    files, total = [], 0
    for name, painted in cast.items():
        with TemporaryDirectory() as tmp:
            masters = args.masters
            if name in REPAINTED:
                sheet = args.sheets / f"{name}.png"
                if "sha256:" + hashlib.sha256(sheet.read_bytes()).hexdigest() != painted["source_hash"]:
                    raise SystemExit(f"{sheet} is not the sheet the painted {name} was packed from")
                sb.build_animal(name, sheet, Path(tmp) / "kit", Path(tmp), credits=False)
                masters = Path(tmp) / "spliced"
            entry = pack_one(name, painted, masters, args.root)
        paths = list(entry["frames"].values())
        files += paths
        size = sum((args.root / path).stat().st_size for path in paths)
        total += size
        with Image.open(args.root / entry["frames"]["idle"]) as image:
            print(f"{name:14} {image.width}x{image.height}  {size} bytes", flush=True)
    credits = args.root / "CREDITS.md"
    current = credits.read_text(encoding="utf-8") if credits.exists() else ""
    credits.write_bytes(credit_rows(files, current).encode())
    print(f"total: {len(cast)} creatures, {len(files)} frames, {total} bytes")


if __name__ == "__main__":
    main()
