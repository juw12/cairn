"""Makes worker/cairn-telegram-art.js: what the Telegram bot draws with and wears.

    python scripts/make_telegram_art.py        (needs Pillow; run again only when a face or the icon changes)

- FACES and COVERAGE: the letters of Geist (the app's own font, docs/fonts/geist-normal.woff2, SIL Open
  Font License) drawn once at the sizes the bot's pictures use. A Worker has no font engine and a few
  milliseconds a request, so the letters arrive drawn: each dot is how much of it the letter covers, in
  32 steps, written as one character (']' is none, '|' is all). Plain characters, because a Worker turns
  such text into bytes in one native call, where base64 costs a loop over every byte on each cold start.
- PHOTO: the bot's profile photo, the app's icon as a 640 px JPEG (Telegram takes a profile photo as JPEG
  and shows it in a circle, so the stones sit well inside it).
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "docs" / "fonts" / "geist-normal.woff2"
OUT = ROOT / "worker" / "cairn-telegram-art.js"

ASCII = [chr(code) for code in range(32, 127)]
EXTRA = ["\u00b7", "\u2026", "\u2013", "\u2014"]  # middle dot, ellipsis, en dash, em dash
FACES = {
    "small": (b"Regular", 20, ASCII + EXTRA),
    "text": (b"Regular", 24, ASCII + EXTRA),
    "bold": (b"SemiBold", 24, ASCII + EXTRA),
    "title": (b"Bold", 34, ASCII + EXTRA),
    "big": (b"Bold", 54, list("0123456789hm%:.,-+/ ")),
}

INK = (27, 26, 23)  # #1b1a17, the icon's ground
STONES = [  # the icon's three stones, in units of a 32 px icon: (cx, cy, rx, ry, colour)
    (16.0, 23.6, 9.2, 3.4, (244, 241, 234)),
    (15.2, 17.2, 6.4, 2.8, (232, 228, 219)),
    (16.4, 11.4, 3.8, 2.3, (217, 72, 31)),
]


LEVELS = 32  # steps of coverage kept; the pictures use 13
FIRST = 93  # ']': from here up no character needs escaping in a JavaScript string


def faces() -> tuple[dict, str]:
    drawn = {}
    blob = bytearray()
    for name, (weight, size, characters) in FACES.items():
        font = ImageFont.truetype(str(FONT), size)
        font.set_variation_by_name(weight)
        ascent, descent = font.getmetrics()
        height = ascent + descent
        glyphs = {}
        for character in characters:
            advance = font.getlength(character)
            cell = Image.new("L", (int(advance) + 12, height), 0)
            ImageDraw.Draw(cell).text((4, 0), character, font=font, fill=255)
            box = cell.getbbox()
            if box is None:
                glyphs[character] = [round(advance, 2), 0, 0, 0, 0, 0]
                continue
            left, top, right, bottom = box
            inked = cell.crop(box)
            glyphs[character] = [round(advance, 2), left - 4, right - left, len(blob), top, bottom - top]
            blob.extend(FIRST + (value * (LEVELS - 1) + 127) // 255 for value in inked.tobytes())
        drawn[name] = {"height": height, "ascent": ascent, "glyphs": glyphs}
    return drawn, blob.decode("ascii")


def photo(size: int = 640, scale: int = 4) -> bytes:
    """The icon's stones on its ground, drawn large and brought down so the edges are smooth. The stones
    take the middle 58% of the width: Telegram's circle cuts the corners of the square."""
    big = size * scale
    picture = Image.new("RGB", (big, big), INK)
    draw = ImageDraw.Draw(picture)
    unit = big * 0.58 / 18.4  # the widest stone is 18.4 units
    shift_x = big / 2 - 16.0 * unit
    shift_y = big / 2 - 18.0 * unit  # the pile runs from 9.1 to 27.0: its middle is 18
    for cx, cy, rx, ry, colour in STONES:
        box = [shift_x + (cx - rx) * unit, shift_y + (cy - ry) * unit, shift_x + (cx + rx) * unit, shift_y + (cy + ry) * unit]
        draw.ellipse(box, fill=colour)
    small = picture.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    small.save(out, "JPEG", quality=90, optimize=True)
    return out.getvalue()


def main() -> None:
    drawn, blob = faces()
    jpeg = photo()
    text = (
        "// Written by scripts/make_telegram_art.py; do not edit by hand.\n"
        "// FACES, COVERAGE: the letters of Geist (docs/fonts/geist-normal.woff2, SIL Open Font License) at the\n"
        "// sizes the bot's pictures use. glyphs: character -> [advance, left offset, width, where its dots start\n"
        "// in COVERAGE, rows down from the face's top, rows]. COVERAGE: one character a dot, ']' (none) to '|' (all).\n"
        "// PHOTO: the bot's profile photo, the app's icon as a 640 px JPEG, in base64.\n"
        "export const FACES = " + json.dumps(drawn, ensure_ascii=True, separators=(",", ":")) + ";\n"
        'export const COVERAGE = "' + blob + '";\n'
        'export const PHOTO = "' + base64.b64encode(jpeg).decode() + '";\n'
    )
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print("faces:", {name: face["height"] for name, face in drawn.items()},
          "coverage bytes:", len(blob), "photo bytes:", len(jpeg), "module bytes:", len(text))


if __name__ == "__main__":
    main()
