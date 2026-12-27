"""Draw app.ico and app_preview.png: capture corners around a screen."""

from PIL import Image, ImageDraw

SIZE = 1024


def draw(simple):
    """Small sizes get fewer, thicker strokes so they stay sharp in the tray."""
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((20, 20, SIZE - 20, SIZE - 20), 220, fill="#000000",
                        outline="#4a4a4a", width=20 if simple else 10)
    edge, arm, width = (190, 230, 100) if simple else (218, 190, 58)
    far = SIZE - edge
    for x, sx in ((edge, 1), (far, -1)):
        for y, sy in ((edge, 1), (far, -1)):
            for dx, dy in ((arm, width), (width, arm)):
                d.rectangle((min(x, x + sx * dx), min(y, y + sy * dy),
                             max(x, x + sx * dx), max(y, y + sy * dy)), fill="#ffffff")
    pad = 400 if simple else 362
    d.rounded_rectangle((pad, pad + 20, SIZE - pad, SIZE - pad - 20), 30, fill="#ffffff")
    return img


def main():
    big, small = draw(False), draw(True)
    frames = [(small if s <= 32 else big).resize((s, s), Image.LANCZOS)
              for s in (256, 128, 64, 48, 32, 24, 16)]
    frames[0].save("app.ico", append_images=frames[1:], sizes=[f.size for f in frames])
    big.resize((256, 256), Image.LANCZOS).save("app_preview.png")


if __name__ == "__main__":
    main()
