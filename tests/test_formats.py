"""Formatos de salida: OPUS por defecto; FLAC/MP3 (conversión explícita) y AAC (original)."""
import io
import shutil
import subprocess

import pytest
from PIL import Image

from musicdl import probe, tagger, ytdlp_service
from musicdl.config import FORMATS, Settings
from musicdl.models import AudioFormat, Phase, TrackMetadata, TrackOptions
from tests.test_pipeline import env, run, LRC  # noqa: F401

MD = TrackMetadata(title="Hello", artist="Adele", artists=["Adele"], album="25", album_artist="Adele", track_no=1,
                   track_total=11, disc_no=1, disc_total=1, year=2015, date="2015", genres=["pop"], isrc="GBBKS1500214",
                   mbid_recording="0a8e8d55-4b83-4f8a-9732-fbb5ded9f344")


def jpeg():
    b = io.BytesIO(); Image.new("RGB", (600, 600), (1, 2, 3)).save(b, "JPEG"); return b.getvalue()


def test_opus_is_default():
    assert Settings().audio_format == "opus" and list(FORMATS)[0] == "opus"
    s = Settings(audio_format="wav"); s.validate(); assert s.audio_format == "opus"


@pytest.fixture
def media(tmp_path, ffmpeg_bin, sample_opus):
    out = {"flac": tmp_path / "a.flac", "mp3": tmp_path / "a.mp3", "m4a": tmp_path / "a.m4a"}
    ytdlp_service.convert_audio(sample_opus, out["flac"], "flac")
    ytdlp_service.convert_audio(sample_opus, out["mp3"], "mp3")
    subprocess.run([ffmpeg_bin, "-y", "-v", "error", "-i", str(sample_opus), "-c:a", "aac", str(out["m4a"])], check=True)
    return out


@pytest.mark.parametrize("ext", ["flac", "mp3", "m4a"])
def test_tagging_each_format_does_not_touch_audio(media, ext):
    f = media[ext]
    before = probe.audio_fingerprint(f)
    tagger.write_tags(f, MD, (jpeg(), 600, 600), LRC, "plain text")
    assert probe.audio_fingerprint(f) == before
    assert probe.probe(f).duration > 2


def test_flac_tags_cover_lyrics(media):
    from mutagen.flac import FLAC
    f = media["flac"]; tagger.write_tags(f, MD, (jpeg(), 600, 600), LRC, "plain")
    a = FLAC(str(f))
    assert a["TITLE"] == ["Hello"] and a["TRACKNUMBER"] == ["1"] and a["LYRICS"] == [LRC] and len(a.pictures) == 1
    assert probe.probe(f).codec == "flac"


def test_mp3_tags_synced_lyrics_cover(media):
    from mutagen.id3 import ID3
    f = media["mp3"]; tagger.write_tags(f, MD, (jpeg(), 600, 600), LRC, "plain")
    t = ID3(str(f))
    assert str(t["TIT2"]) == "Hello" and str(t["TALB"]) == "25" and str(t["TRCK"]) == "1/11" and t.getall("APIC")
    assert t.getall("SYLT")[0].text[0][1] == 0 and t.getall("USLT")[0].text == "plain"
    assert probe.probe(f).codec == "mp3"


def test_set_lyrics_in_every_format(media, sample_opus, tmp_path):
    op = tmp_path / "x.opus"; shutil.copy2(sample_opus, op)
    for f in (op, media["flac"], media["mp3"], media["m4a"]):
        tagger.write_tags(f, MD, None, None, None)
        before = probe.audio_fingerprint(f)
        tagger.set_lyrics(f, LRC, "plain")
        assert probe.audio_fingerprint(f) == before


def test_pipeline_flac_and_mp3_and_aac(env):
    svc, state, src = env
    state["formats"] = [AudioFormat(format_id="251", codec="opus", abr=130, asr=48000, channels=2, ext="webm"),
                        AudioFormat(format_id="140", codec="mp4a", abr=129, asr=44100, channels=2, ext="m4a")]
    res, _ = run(svc, src, audio_format="flac")
    assert res.phase == Phase.DONE and res.file_path.endswith("01 - Hello.flac") and probe.probe(res.file_path).codec == "flac"
    svc.db.clear_history()
    res, _ = run(svc, src, audio_format="mp3")
    assert res.file_path.endswith(".mp3") and probe.probe(res.file_path).codec == "mp3"


def test_aac_unavailable_reports_error(env):
    svc, state, src = env
    res, _ = run(svc, src, audio_format="m4a")           # solo hay OPUS
    assert res.phase == Phase.ERROR and "AAC" in res.message
