"""Generate the optional Studio-only grayscale atlas and its glyph metrics.

Run python3 -B graphics/build_studio_font.py DIR with Pillow and FreeType.
DIR holds SpaceGrotesk-Variable.ttf and Anton-Regular.ttf. See the two OFLs
beside this script. Neither the font sources nor Pillow are runtime inputs.
"""
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


WIDTH, HEIGHT, PAD = 2048, 1024, 4
FACES = (("SpaceGrotesk-Variable.ttf", 450, 48), ("SpaceGrotesk-Variable.ttf", 600, 48),
         ("Anton-Regular.ttf", None, 96))
CHARS = "".join(map(chr, range(32, 127))) + "".join(map(chr, range(160, 256)))


def generate(folder):
    sheet = Image.new("L", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(sheet)
    entries = bytearray()
    x = y = bottom = PAD
    for filename, weight, size in FACES:
        font = ImageFont.truetype(folder / filename, size, layout_engine=ImageFont.Layout.BASIC)
        # Advances share the original atlas unit, 1/16 of a pixel at 48 px/em.
        metrics = ImageFont.truetype(folder / filename, 48 * 16, layout_engine=ImageFont.Layout.BASIC)
        if weight:
            font.set_variation_by_axes([weight])
            metrics.set_variation_by_axes([weight])
        for c in CHARS:
            left, top, right, base = font.getbbox(c, anchor="ls")
            width, height = right - left, base - top
            if x + width + PAD > WIDTH:
                x, y = PAD, bottom + PAD * 2
            if y + height + PAD > HEIGHT:
                raise ValueError("Studio atlas overflow")
            draw.text((x - left, y - top), c, 255, font=font, anchor="ls")
            entries.extend(struct.pack("<HHBBbbH", x, y, width, height, left, top, int(metrics.getlength(c))))
            x += width + PAD * 2
            bottom = max(bottom, y + height)
    data = entries + sheet.tobytes()
    path = Path(__file__).resolve().parents[1] / "shaders/studio_font.bin"
    path.write_bytes(struct.pack("<4sI", b"PSF1", zlib.crc32(data)) + data)


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
