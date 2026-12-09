import io

from PIL import Image

from musicdl import coverart


def img(w, h, bars=True, color=(120, 60, 200)):
    im = Image.new("RGB", (w, h), (0, 0, 0))
    if bars:
        im.paste(Image.new("RGB", (h, h), color), ((w - h) // 2, 0))
    else:
        im = Image.new("RGB", (w, h), color)
    b = io.BytesIO(); im.save(b, "JPEG", quality=95); return b.getvalue()


def test_pillarboxed_art_track_is_cropped_to_square():
    out = coverart._square_from_art_track(img(1280, 720))
    assert out and Image.open(io.BytesIO(out)).size == (720, 720)


def test_uniform_colored_bars_are_cropped_too():
    im = Image.new("RGB", (1280, 720), (36, 33, 26))
    im.paste(Image.effect_noise((720, 720), 80).convert("RGB"), (280, 0))
    b = io.BytesIO(); im.save(b, "JPEG", quality=95)
    out = coverart._square_from_art_track(b.getvalue())
    assert out and Image.open(io.BytesIO(out)).size == (720, 720)


def test_real_video_frame_is_rejected():
    b = io.BytesIO(); Image.effect_noise((1280, 720), 90).convert("RGB").save(b, "JPEG")
    assert coverart._square_from_art_track(b.getvalue()) is None                  # fotograma de vídeo, no portada


def test_black_image_rejected_and_square_accepted():
    assert coverart._square_from_art_track(img(1280, 720, color=(0, 0, 0))) is None
    assert coverart._square_from_art_track(img(600, 600, bars=False))
