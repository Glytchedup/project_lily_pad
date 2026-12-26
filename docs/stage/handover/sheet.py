"""Before/after sheets: python sheet.py OUT.png "Title" LABEL=strip.png [LABEL=strip.png ...]

Stacks film strips under a title, each with its own label, on the page's dark green.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(r"C:\Github_Repos\project_lily_pad\src\lilypad\assets\fonts")
INK, PAPER, RULE = (255, 241, 214), (24, 58, 52), (58, 121, 96)
PAD, GAP, WIDTH = 48, 28, 1920


def font(name, size):
    hits = sorted(FONTS.rglob(name))
    return ImageFont.truetype(str(hits[0]), size) if hits else ImageFont.load_default(size)


def main():
    out, title, rows = sys.argv[1], sys.argv[2], [a.split("=", 1) for a in sys.argv[3:]]
    head, label = font("Fraunces-Black.ttf", 58), font("AtkinsonHyperlegibleNext-SemiBold.ttf", 30)
    strips = []
    for text, path in rows:
        im = Image.open(path).convert("RGB")
        if im.width != WIDTH:
            im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
        strips.append((text, im))
    height = PAD + 80 + sum(GAP + 44 + im.height for _, im in strips) + PAD
    sheet = Image.new("RGB", (WIDTH + 2 * PAD, height), PAPER)
    draw = ImageDraw.Draw(sheet)
    draw.text((PAD, PAD - 8), title, font=head, fill=INK)
    y = PAD + 80
    for text, im in strips:
        y += GAP
        draw.text((PAD, y), text, font=label, fill=INK)
        y += 44
        sheet.paste(im, (PAD, y))
        draw.rectangle((PAD - 1, y - 1, PAD + WIDTH, y + im.height), outline=RULE)
        y += im.height
    sheet.save(out)
    print("saved", out, sheet.size)


if __name__ == "__main__":
    main()
