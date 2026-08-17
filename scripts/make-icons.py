#!/usr/bin/env python3
"""Generate every PNG icon Dogear needs, from one vector-ish description.

Run it after changing the artwork:

    python3 scripts/make-icons.py

Produces:
    extension/icons/icon-{16,32,48,96,128}.png        toolbar + AMO listing
    extension/icons/icon-saved-{16,32,48}.png         "already saved" state
    server/static/icon-{192,512}.png                  PWA
    server/static/icon-maskable-512.png               PWA maskable
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent

ACCENT = (180, 83, 10, 255)
ACCENT_DEEP = (138, 60, 6, 255)
SAVED = (46, 107, 79, 255)
PAPER = (253, 240, 227, 255)
FOLD = (232, 187, 140, 255)

SCALE = 8  # supersampling factor, downsampled with LANCZOS at the end


def draw_icon(size, *, background, mark, padding=0.0, check=False):
    """Draw one icon at ``size`` pixels square."""

    canvas = size * SCALE
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    inset = canvas * padding
    box = (inset, inset, canvas - inset, canvas - inset)
    side = box[2] - box[0]

    draw.rounded_rectangle(box, radius=side * 0.22, fill=background)

    # Page, with the top-right corner turned down — the dog ear.
    left = box[0] + side * 0.24
    right = box[0] + side * 0.76
    top = box[1] + side * 0.17
    bottom = box[1] + side * 0.83
    fold = side * 0.21

    draw.polygon(
        [
            (left, top),
            (right - fold, top),
            (right, top + fold),
            (right, bottom),
            (left, bottom),
        ],
        fill=PAPER,
    )

    draw.polygon(
        [(right - fold, top), (right, top + fold), (right - fold, top + fold)],
        fill=FOLD,
    )

    if check:
        # A tick sitting on the page, for the "already saved" variant.
        width = max(2, int(side * 0.085))
        draw.line(
            [
                (left + side * 0.11, top + side * 0.36),
                (left + side * 0.20, top + side * 0.45),
                (left + side * 0.38, top + side * 0.22),
            ],
            fill=mark,
            width=width,
            joint="curve",
        )
    else:
        # Two rules standing in for text. They carry the whole glyph at
        # 16px, so they need real weight.
        width = max(2, int(side * 0.10))
        line_left = left + side * 0.10
        draw.line(
            [(line_left, top + side * 0.32), (right - side * 0.10, top + side * 0.32)],
            fill=mark,
            width=width,
        )
        draw.line(
            [(line_left, top + side * 0.48), (right - side * 0.24, top + side * 0.48)],
            fill=mark,
            width=width,
        )

    return image.resize((size, size), Image.LANCZOS)


def write(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=True)
    print(f"  {path.relative_to(ROOT)}")


def main():
    print("Extension icons:")

    for size in (16, 32, 48, 96, 128):
        write(
            draw_icon(size, background=ACCENT, mark=ACCENT_DEEP),
            ROOT / "extension" / "icons" / f"icon-{size}.png",
        )

    for size in (16, 32, 48):
        write(
            draw_icon(size, background=SAVED, mark=SAVED, check=True),
            ROOT / "extension" / "icons" / f"icon-saved-{size}.png",
        )

    print("Web app icons:")

    for size in (192, 512):
        write(
            draw_icon(size, background=ACCENT, mark=ACCENT_DEEP),
            ROOT / "server" / "static" / f"icon-{size}.png",
        )

    # Maskable icons get cropped to a circle by some launchers, so the
    # artwork sits inside a safe zone with the background bleeding out.
    maskable = Image.new("RGBA", (512, 512), ACCENT)
    maskable.alpha_composite(
        draw_icon(512, background=ACCENT, mark=ACCENT_DEEP, padding=0.14)
    )
    write(maskable, ROOT / "server" / "static" / "icon-maskable-512.png")


if __name__ == "__main__":
    main()
