from musicdl import ytdlp_service as ys
from musicdl.models import AudioFormat


def F(fid, codec, abr, drc=False, ext="webm"):
    return AudioFormat(format_id=fid, codec=codec, abr=abr, asr=48000, channels=2, ext=ext, drc=drc)


def test_pick_opus_prefers_best_non_drc():
    fm = [F("250", "opus", 64), F("251", "opus", 130), F("251-drc", "opus", 135, drc=True), F("140", "mp4a", 129, ext="m4a")]
    assert ys.pick_opus(fm).format_id == "251"


def test_no_opus_lists_alternatives_and_never_picks_automatically():
    fm = [F("140", "mp4a", 129, ext="m4a"), F("139", "mp4a", 48, ext="m4a"), F("140-drc", "mp4a", 130, drc=True)]
    assert ys.pick_opus(fm) is None
    alts = ys.alternatives(fm)
    assert [a.format_id for a in alts] == ["140", "139"]


def test_formats_from_info_marks_drc_and_skips_video():
    info = {"formats": [
        {"format_id": "251", "acodec": "opus", "vcodec": "none", "abr": 130, "asr": 48000, "audio_channels": 2, "ext": "webm"},
        {"format_id": "251-drc", "acodec": "opus", "vcodec": "none", "abr": 135, "ext": "webm"},
        {"format_id": "137", "acodec": "none", "vcodec": "avc1", "ext": "mp4"},
    ]}
    fm = ys.formats_from_info(info)
    assert [f.format_id for f in fm] == ["251", "251-drc"] and fm[1].drc and not fm[0].drc


def test_source_from_music_metadata():
    s = ys.source_from_info({"id": "x", "title": "Hello (Official Video)", "track": "Hello", "artists": ["Adele"],
                             "album": "25", "release_year": 2015, "channel": "Adele - Topic", "duration": 295})
    assert s.music_metadata and s.yt_track == "Hello" and s.yt_album == "25" and s.channel == "Adele"
    assert s.video_title == "Hello (Official Video)"       # el título del vídeo se conserva aparte


def test_source_from_plain_video_has_no_music_claims():
    s = ys.source_from_info({"id": "x", "title": "Artist - Song (Lyrics)", "channel": "Some Channel"})
    assert not s.music_metadata and not s.yt_track and not s.yt_artists


def test_source_from_topic_channel_without_description_block():
    s = ys.source_from_info({"id": "x", "title": "Adele - Hello", "channel": "Adele - Topic",
                             "description": "℗ 2015 XL\n\nReleased on: 2015-11-20"})
    assert s.music_metadata and s.yt_artists == ["Adele"] and s.yt_track == "Hello" and s.yt_release_year == 2015
