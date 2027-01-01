from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path("static/icons")
OUT.mkdir(parents=True, exist_ok=True)

TEAL = (47, 165, 148, 255)   # brighter teal, readable on dark and light backgrounds
GOLD = (233, 185, 73, 255)
SUPERSAMPLE = 4  # draw large, then shrink for smooth edges

# The "S" is built from three stacked time blocks, joined with rounded ends.
# Coordinates are fractions of the icon size.
STROKES = [
    ((0.72, 0.28), (0.30, 0.28)),  # top block
    ((0.30, 0.28), (0.30, 0.50)),  # down the left
    ((0.30, 0.50), (0.70, 0.50)),  # middle block
    ((0.70, 0.50), (0.70, 0.72)),  # down the right
    ((0.70, 0.72), (0.28, 0.72)),  # bottom block
]
STROKE_WIDTH = 0.13
DOT_CENTER = (0.835, 0.235)
DOT_RADIUS = 0.055


def make_icon(size: int, path: Path) -> None:
    big = size * SUPERSAMPLE
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))  # fully transparent background
    draw = ImageDraw.Draw(img)

    width = STROKE_WIDTH * big
    radius = width / 2
    for (x1, y1), (x2, y2) in STROKES:
        p1 = (x1 * big, y1 * big)
        p2 = (x2 * big, y2 * big)
        draw.line([p1, p2], fill=TEAL, width=int(width))
        for x, y in (p1, p2):
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=TEAL)

    cx, cy = DOT_CENTER[0] * big, DOT_CENTER[1] * big
    dr = DOT_RADIUS * big
    draw.ellipse((cx - dr, cy - dr, cx + dr, cy + dr), fill=GOLD)

    img.resize((size, size), Image.LANCZOS).save(path, "PNG")


if __name__ == "__main__":
    make_icon(192, OUT / "icon-192.png")
    make_icon(512, OUT / "icon-512.png")
    print("Icons saved to", OUT.resolve())