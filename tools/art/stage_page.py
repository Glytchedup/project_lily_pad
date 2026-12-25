"""Pack the stage's page art (plates, the grassy bank, daisies, the duckling) into assets/stage.

    python tools/art/stage_page.py [--src work/toddler] [--root src/lilypad/assets/stage]

Offline. It reads the generated masters and their receipts from --src:

    page/sky.png        the day plate: sky without a sun, far shore, water
    page/night.png      the same view by moonlight (an edit of the day plate)
    page/bank.png       the grassy bank painted on flat magenta
    props/daisies.png   three daisies in a row on flat magenta
    props/duckling.png  one duckling on flat green

and writes the files, the manifest's ``[page]`` and ``[props]`` tables and their CREDITS rows.
Strips are stored 1920 px wide for a 1080-row screen. The bank is placed here, once: its lip
sits at ``LIP`` of the screen height in the centre column and its feet leave the bottom corners
to the water. Its face is deepened below the lit lip, so that the cream word stands out on it.
Rerunning writes the same bytes.
"""

import argparse
import json
import tomllib
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

import cutout_sprite
import pack

REPO = Path(__file__).resolve().parents[2]
W, H = 1920, 1080
LIP = 0.65            # the bank's lip in the centre column, as a fraction of the screen height
BANK_WIDTH = 0.88     # the painted bank's width as a fraction of the screen width
BANK_FOOT = 0.66      # this much of the cut-out's height is on screen; the rest is below the bottom edge
SHADE_FROM, SHADE_FULL = 0.024, 0.065   # the face's shading eases in between these depths below the lip
SHADE, SHADE_FOOT = 0.78, 0.74          # what is left of the painting's colour there, and at the bank's foot
DAISY_HEIGHT, DUCKLING_HEIGHT = 128, 260
DAISIES = ("coral", "white", "yellow")
ORIGIN = "AI-generated original; no reference to existing characters"


def webp(image):
    data = BytesIO()
    image.save(data, "WEBP", quality=90, alpha_quality=100, method=6)
    return data.getvalue()


def plate(path):
    with Image.open(path) as image:
        return image.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)


def cut_bank(path):
    """The bank alone: everything green or dark that is joined to the bottom edge."""
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB")).astype(np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    green = (b / np.maximum(g, 1.0) < 0.75) | (rgb.max(axis=2) < 158)
    green &= ~((r > 150) & (b > 150) & (g < 0.72 * np.minimum(r, b)))     # the magenta and its fringe
    green = ndi.binary_opening(green, iterations=2)
    labels, _ = ndi.label(green)
    joined = np.unique(labels[-1])
    solid = ndi.binary_fill_holes(np.isin(labels, joined[joined != 0]))
    # Colour comes from well inside the shape, so no background bleeds into the soft edge.
    core = ndi.binary_erosion(solid, iterations=8)
    nearest = ndi.distance_transform_edt(~core, return_distances=False, return_indices=True)
    colour = rgb[nearest[0], nearest[1]]
    inside = ndi.binary_erosion(solid, iterations=2)
    alpha = np.clip((ndi.gaussian_filter(inside.astype(np.float32), 1.6) - 0.35) / 0.4, 0, 1)
    rows = np.nonzero(alpha.max(axis=1) > 0.02)[0]
    cut = np.dstack([colour, alpha * 255]).astype(np.uint8)[rows[0]:]
    return Image.fromarray(cut, "RGBA")


def place_bank(cut):
    """Scale the cut-out onto a full-width strip; returns the strip and its top row on a 1080-row screen."""
    alpha = np.asarray(cut)[..., 3] > 127
    mid = alpha[:, cut.width // 2 - 40:cut.width // 2 + 40]
    lip = int(np.median(np.argmax(mid, axis=0)))
    shown = round(BANK_FOOT * cut.height)
    scale_y = (1 - LIP) * H / (shown - lip)
    width = round(BANK_WIDTH * W)
    scaled = cut.crop((0, 0, cut.width, shown)).resize((width, round(shown * scale_y)), Image.Resampling.LANCZOS)
    top = H - scaled.height
    strip = Image.new("RGBA", (W, scaled.height))
    strip.paste(scaled, ((W - width) // 2, 0))
    return strip, top


def ease(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def lip_line(alpha):
    """The bank's top row in every column, grass blades smoothed away."""
    solid = alpha > 127
    columns = np.arange(alpha.shape[1])
    has = solid.any(axis=0)
    lip = np.interp(columns, columns[has], np.argmax(solid, axis=0)[has])
    reach = max(1, round(0.02 * W))
    return ndi.uniform_filter1d(ndi.median_filter(lip, 2 * reach + 1, mode="nearest"), reach, mode="nearest")


def deepen(strip):
    """Shade the bank's face below its lit lip, darkening on towards the foot. Alpha is kept."""
    rgba = np.array(strip)
    lip = lip_line(rgba[..., 3])
    depth = np.arange(strip.height)[:, None] - lip[None, :]
    start, full = SHADE_FROM * H, SHADE_FULL * H
    foot = strip.height - lip.min()
    gain = (1 - (1 - SHADE) * ease((depth - start) / (full - start))
            - (SHADE - SHADE_FOOT) * ease((depth - full) / (foot - full)))
    rgba[..., :3] = np.round(rgba[..., :3] * gain[..., None]).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def sprite(image, height):
    box = image.getchannel("A").getbbox()
    image = image.crop(box)
    pad = round(0.04 * image.height)
    canvas = Image.new("RGBA", (image.width + 2 * pad, image.height + 2 * pad))
    canvas.paste(image, (pad, pad))
    return canvas.resize((round(canvas.width * height / canvas.height), height), Image.Resampling.LANCZOS)


def cut_props(src):
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cutout_sprite.main([str(src / "props/duckling.png"), str(tmp / "duckling.png")])
        cutout_sprite.main(["--split", "3", str(src / "props/daisies.png"), str(tmp / "daisies")])
        with Image.open(tmp / "duckling.png") as image:
            props = {"props/duckling.webp": sprite(image.convert("RGBA"), DUCKLING_HEIGHT)}
        for i, colour in enumerate(DAISIES):
            with Image.open(tmp / "daisies" / f"item{i}.png") as image:
                props[f"props/daisy_{colour}.webp"] = sprite(image.convert("RGBA"), DAISY_HEIGHT)
    return props


def credit_row(file, master):
    receipt = Path(str(master) + ".json")
    meta = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else {}
    day = datetime.fromtimestamp(master.stat().st_mtime, timezone.utc).date().isoformat()
    return (f"| `{file}` | {meta.get('model', 'unknown')} | {meta.get('date', day)} | A | "
            f"{meta.get('prompt_sha256', 'unknown')} | {ORIGIN} |")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--src", type=Path, default=REPO / "work/toddler")
    p.add_argument("--root", type=Path, default=REPO / "src/lilypad/assets/stage")
    args = p.parse_args(argv)
    src, root = args.src, args.root

    bank, bank_top = place_bank(cut_bank(src / "page/bank.png"))
    images = {"page/day.webp": plate(src / "page/sky.png"), "page/night.webp": plate(src / "page/night.png"),
              "page/bank.webp": deepen(bank), **cut_props(src)}
    masters = {"page/day.webp": "page/sky.png", "page/night.webp": "page/night.png", "page/bank.webp": "page/bank.png",
               "props/duckling.webp": "props/duckling.png",
               **{f"props/daisy_{c}.webp": "props/daisies.png" for c in DAISIES}}
    for file, image in images.items():
        path = root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(webp(image))
        print(f"{file:26} {image.width}x{image.height}  {path.stat().st_size} bytes")

    manifest = root / "manifest.toml"
    old = manifest.read_text(encoding="utf-8")
    doc = tomllib.loads(old)
    doc["page"] = {"plate": "page/day.webp", "night": "page/night.webp", "bank": "page/bank.webp",
                   "bank_top": round(bank_top / H, 4)}
    doc["props"] = {"daisies": [f"props/daisy_{c}.webp" for c in DAISIES], "duckling": "props/duckling.webp"}
    manifest.write_bytes(pack.manifest_bytes(doc, old, "page"))

    credits = root / "CREDITS.md"
    rows = [line for line in credits.read_text(encoding="utf-8").splitlines()
            if line.split("`")[1:2] not in ([file] for file in images)]
    rows += [credit_row(file, src / masters[file]) for file in images]
    credits.write_bytes(("\n".join(rows) + "\n").encode())
    print(f"bank_top = {bank_top / H:.4f}")


if __name__ == "__main__":
    main()
