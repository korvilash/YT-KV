"""Genera icon.ico/icon.png, el logo de la interfaz y las imágenes del instalador a partir de assets/logo_source.png."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"
SRC = OUT / "logo_source.png"
BLACK = (8, 8, 6)


def render(size: int = 1024) -> Image.Image:
    """Logo recortado al marco y con esquinas redondeadas transparentes."""
    im = Image.open(SRC).convert("RGB")
    m = 18
    im = im.crop((m, m, im.width - m, im.height - m)).resize((size * 2, size * 2), Image.LANCZOS)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=int(im.width * 0.2), fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask)
    return out.resize((size, size), Image.LANCZOS)


def wizard_images(logo: Image.Image) -> None:
    """Imágenes del asistente de instalación (BMP, oscuras, con el logo)."""
    big = Image.new("RGB", (328, 628), BLACK)          # 164x314 a doble resolución
    glow = Image.new("RGB", big.size, BLACK)
    ImageDraw.Draw(glow).ellipse((-120, 60, 450, 630), fill=(70, 52, 0))
    big = Image.blend(big, glow.filter(ImageFilter.GaussianBlur(90)), 0.9)
    lg = logo.resize((268, 268), Image.LANCZOS)
    big.paste(lg, (30, 130), lg)
    big.save(OUT / "wizard_large.bmp")
    big.resize((164, 314), Image.LANCZOS).save(OUT / "wizard_large_100.bmp")
    small = Image.new("RGB", (110, 110), (255, 255, 255))
    sl = logo.resize((100, 100), Image.LANCZOS)
    small.paste(sl, (5, 5), sl)
    small.save(OUT / "wizard_small.bmp")
    small.resize((55, 55), Image.LANCZOS).save(OUT / "wizard_small_100.bmp")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = render()
    big.resize((512, 512), Image.LANCZOS).save(OUT / "icon.png")
    big.resize((96, 96), Image.LANCZOS).save(OUT / "logo_ui.png")
    big.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    wizard_images(big)
    print("icono e imágenes generados en", OUT)
