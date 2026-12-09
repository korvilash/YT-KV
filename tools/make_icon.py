"""Genera assets/icon.ico y icon.png (nota musical sobre degradado) con Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "assets"


def render(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGB", (size, size))
    px = grad.load()
    c1, c2 = (124, 92, 255), (236, 72, 153)
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=int(size * 0.22), fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    w = (255, 255, 255, 255)
    s = size / 1024
    # nota musical (corchea): cabeza, plica y bandera
    d.ellipse((250 * s, 640 * s, 470 * s, 800 * s), fill=w)
    d.ellipse((560 * s, 590 * s, 780 * s, 750 * s), fill=w)
    d.rectangle((420 * s, 270 * s, 470 * s, 720 * s), fill=w)
    d.rectangle((730 * s, 220 * s, 780 * s, 670 * s), fill=w)
    d.polygon([(420 * s, 270 * s), (780 * s, 220 * s), (780 * s, 330 * s), (420 * s, 385 * s)], fill=w)
    # flecha de descarga discreta
    d.polygon([(480 * s, 835 * s), (600 * s, 835 * s), (540 * s, 905 * s)], fill=(255, 255, 255, 200))
    return img


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = render()
    big.resize((512, 512), Image.LANCZOS).save(OUT / "icon.png")
    big.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icono generado en", OUT)
