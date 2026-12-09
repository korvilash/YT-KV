"""El remuxado y el etiquetado NO deben alterar ni recomprimir el audio (se compara el MD5 de los paquetes)."""
import io
import shutil

import pytest
from PIL import Image

from musicdl import probe, tagger, ytdlp_service
from musicdl.models import TrackMetadata


def jpeg(w=600, h=600):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 90)).save(b, "JPEG")
    return b.getvalue()


def test_remux_webm_to_opus_keeps_packets_identical(sample_webm, tmp_path):
    out = ytdlp_service.remux_to_opus(sample_webm, tmp_path / "a.opus")
    assert probe.probe(out).codec == "opus"
    assert probe.audio_fingerprint(out) == probe.audio_fingerprint(sample_webm)


def test_tagging_with_cover_and_lyrics_does_not_touch_audio(sample_opus, tmp_path):
    f = tmp_path / "t.opus"
    shutil.copy2(sample_opus, f)
    before = probe.audio_fingerprint(f)
    size_before = probe.probe(f)
    md = TrackMetadata(title="Hello", artist="Adele", artists=["Adele"], album="25", album_artist="Adele", track_no=1,
                       track_total=11, disc_no=1, disc_total=1, year=2015, date="2015-11-20", genres=["pop"],
                       isrc="GBBKS1500214", mbid_recording="0a8e8d55-4b83-4f8a-9732-fbb5ded9f344")
    tagger.write_opus_tags(f, md, (jpeg(), 600, 600), "[00:01.00] hola", "hola", "https://example")
    assert probe.audio_fingerprint(f) == before
    info = probe.probe(f)
    assert info.codec == "opus" and info.sample_rate == size_before.sample_rate and info.channels == 2
    t = tagger.read_opus_tags(f)
    assert t["TITLE"] == ["Hello"] and t["ALBUM"] == ["25"] and t["TRACKNUMBER"] == ["1"] and t["ISRC"] == ["GBBKS1500214"]
    assert t["MUSICBRAINZ_TRACKID"] == ["0a8e8d55-4b83-4f8a-9732-fbb5ded9f344"]
    assert t["LYRICS"] == ["[00:01.00] hola"] and t["UNSYNCEDLYRICS"] == ["hola"]
    assert "METADATA_BLOCK_PICTURE" in t


def test_embedded_picture_is_valid_flac_picture_block(sample_opus, tmp_path):
    import base64
    from mutagen.flac import Picture
    f = tmp_path / "p.opus"
    shutil.copy2(sample_opus, f)
    tagger.write_opus_tags(f, None, (jpeg(500, 500), 500, 500))
    pic = Picture(base64.b64decode(tagger.read_opus_tags(f)["METADATA_BLOCK_PICTURE"][0]))
    assert pic.type == 3 and pic.mime == "image/jpeg" and (pic.width, pic.height) == (500, 500)
    assert Image.open(io.BytesIO(pic.data)).size == (500, 500)


def test_retagging_repeatedly_is_stable(sample_opus, tmp_path):
    f = tmp_path / "r.opus"
    shutil.copy2(sample_opus, f)
    fp = probe.audio_fingerprint(f)
    for i in range(3):
        tagger.write_opus_tags(f, TrackMetadata(title=f"T{i}"), (jpeg(), 600, 600), "x" * 2000)
    assert probe.audio_fingerprint(f) == fp
    assert tagger.read_opus_tags(f)["TITLE"] == ["T2"]


def test_probe_reports_real_technical_info(sample_opus):
    i = probe.probe(sample_opus)
    assert (i.codec, i.sample_rate, i.channels) == ("opus", 48000, 2)
    assert i.duration and 2.5 < i.duration < 3.6 and i.size > 1000
    assert "OPUS" in i.describe() and "48 kHz" in i.describe()
