#!/usr/bin/env python3
"""Put two screenshots side by side, each under a caption.

    python engines/webkit-measure/side_by_side.py OUT.png LEFT.png "caption" RIGHT.png "caption"
"""

import sys

from PIL import Image, ImageDraw, ImageFont


def main():
    out, *pairs = sys.argv[1:]
    shots = [(Image.open(pairs[i]).convert("RGB"), pairs[i + 1]) for i in range(0, len(pairs), 2)]
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
    except OSError:
        font = ImageFont.load_default()
    top, gap = 44, 24
    width = sum(im.width for im, _ in shots) + gap * (len(shots) - 1)
    sheet = Image.new("RGB", (width, top + max(im.height for im, _ in shots)), "white")
    draw = ImageDraw.Draw(sheet)
    x = 0
    for i, (im, caption) in enumerate(shots):
        draw.text((x + 20, 12), caption, fill="black", font=font)
        sheet.paste(im, (x, top))
        x += im.width + gap
        if i < len(shots) - 1:
            draw.line([(x - gap // 2, 0), (x - gap // 2, sheet.height)], fill="#999", width=2)
    sheet.save(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
