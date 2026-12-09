"""Archivos locales: emparejado por nombre y etiquetado verificado (sin red)."""
import subprocess
from pathlib import Path

import pytest

from musicdl import localfiles, probe, tagger, tools
from musicdl.localfiles import ApplyOptions, Release, ReleaseTrack, apply_file, match_files
from musicdl.models import TrackMetadata


def _release():
    names = ["Intro", "Bailando Solo", "Mi Amor (feat. Ana)", "Última Canción"]
    tr = [ReleaseTrack(TrackMetadata(title=n, artist="Los Tests", artists=["Los Tests"], album="Disco Uno",
                                     album_artist="Los Tests", year=2020, track_no=i, track_total=4),
                       duration=d) for i, (n, d) in enumerate(zip(names, (60, 180, 200, 240)), 1)]
    return Release("album", "Disco Uno", "Los Tests", 2020, "", "", tr)


def test_match_by_filename_even_shuffled_and_messy():
    rel = _release()
    files = [Path(x) for x in ("04 - ultima cancion.mp3", "Los Tests - Bailando Solo.mp3",
                               "01_Intro (Official Audio).mp3", "mi amor feat ana.mp3")]
    m = match_files(files, rel)
    assert [x.track for x in m] == [3, 1, 0, 2]
    assert all(x.score >= 0.7 for x in m)


def test_partial_set_and_unknown_files_left_unassigned():
    rel = _release()
    m = match_files([Path("Bailando Solo.opus"), Path("zzz grabacion qwerty.opus")], rel)
    assert m[0].track == 1 and m[1].track is None


def test_each_track_used_once():
    rel = _release()
    m = match_files([Path("Intro.mp3"), Path("Intro (copia).mp3")], rel)
    assert sorted(x.track for x in m if x.track is not None) == [0]


def test_duration_breaks_ties_and_penalises_mismatch():
    rel = _release()
    f = Path("Bailando Solo.mp3")
    good = match_files([f], rel, {f: 180.2})[0].score
    bad = match_files([f], rel, {f: 30.0})[0]
    assert good > 0.9 and (bad.track is None or bad.score < good)


def test_single_file_single_track():
    rel = Release("video", "X", "A", None, "", "", [ReleaseTrack(TrackMetadata(title="Canción Rara", artist="A", artists=["A"]))])
    assert match_files([Path("loquesea.mp3")], rel)[0].track == 0


def test_expand_paths_folder_and_natural_order(tmp_path):
    for n in ("10 b.mp3", "2 a.mp3", "x.txt", "cover.jpg"):
        (tmp_path / n).write_bytes(b"")
    names = [p.name for p in localfiles.expand_paths([str(tmp_path)])]
    assert names == ["2 a.mp3", "10 b.mp3"]


@pytest.mark.skipif(not tools.ffmpeg() or not tools.ffprobe(), reason="requiere ffmpeg")
@pytest.mark.parametrize("ext,codec", [(".mp3", "libmp3lame"), (".flac", "flac"), (".m4a", "aac"), (".opus", "libopus")])
def test_apply_keeps_audio_identical(tmp_path, ext, codec):
    from types import SimpleNamespace
    src = tmp_path / f"01 - Intro{ext}"
    r = subprocess.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:a", codec, str(src)], capture_output=True)
    assert r.returncode == 0, r.stderr
    before = probe.audio_fingerprint(src)
    svc = SimpleNamespace(cfg=SimpleNamespace(min_conf_lyrics="high", prefer_synced=True, output_dir=str(tmp_path)),
                          lrc=None)
    rt = _release().tracks[0]
    res = apply_file(svc, src, rt, None, ApplyOptions(lyrics=False))
    assert res.ok, res.message
    assert probe.audio_fingerprint(src) == before
    if ext == ".opus":
        t = tagger.read_opus_tags(src)
        assert t["TITLE"] == ["Intro"] and t["ALBUM"] == ["Disco Uno"] and t["TRACKNUMBER"] == ["1"]
    assert not list(tmp_path.glob("*.tmp"))


def test_resolve_cover_falls_back_to_art_track(monkeypatch):
    from musicdl import coverart
    rel = _release()
    rel.art_url = "https://i.ytimg.com/vi/xxx/hqdefault.jpg"          # miniatura no cuadrada: no vale como álbum
    rel.tracks[1].video_id = "VID1"
    monkeypatch.setattr(coverart, "fetch_ytm_cover", lambda u: None)
    seen = []

    def fake(video_id="", image_url=""):
        seen.append((video_id, image_url))
        return coverart.Cover(b"x", "ytmusic", 600, 600) if video_id == "VID1" else None
    monkeypatch.setattr(coverart, "fetch_art_track_cover", fake)
    c = localfiles.resolve_cover(rel)
    assert c and c.width == 600 and seen[0] == ("", rel.art_url) and seen[-1][0] == "VID1"


def test_preview_cover_prefers_square_art_then_art_track(monkeypatch):
    from musicdl import coverart
    calls = []
    monkeypatch.setattr(coverart, "fetch_ytm_cover", lambda u: calls.append(("sq", u)) or None)
    monkeypatch.setattr(coverart, "fetch_art_track_cover",
                        lambda v="", image_url="": calls.append(("art", v)) or coverart.Cover(b"x", "ytmusic", 500, 500))
    c = coverart.preview_cover(["", "https://x/a", "https://x/a"], ["V1", "V1", "V2"])
    assert c and calls == [("sq", "https://x/a"), ("art", "V1")]


@pytest.mark.skipif(not tools.ffmpeg() or not tools.ffprobe(), reason="requiere ffmpeg")
@pytest.mark.parametrize("ext,codec", [(".mp3", "libmp3lame"), (".flac", "flac"), (".m4a", "aac"), (".opus", "libopus")])
def test_add_lyrics_only_changes_lyrics(tmp_path, ext, codec, monkeypatch):
    from types import SimpleNamespace
    from musicdl import lrclib
    from musicdl.models import LyricsDecision, LyricsResult
    src = tmp_path / f"Los Tests - Intro{ext}"
    assert subprocess.run([tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=2",
                           "-c:a", codec, str(src)], capture_output=True).returncode == 0
    md = _release().tracks[0].md
    tagger.write_tags(src, md, None, None, None)
    before = probe.audio_fingerprint(src)
    lrc = "[00:00.50]hola\n[00:01.00]mundo\n[00:01.50]test"
    dec = LyricsDecision(status="synced", chosen=LyricsResult(id=1, title="Intro", artist="Los Tests", synced=lrc,
                                                              plain="hola\nmundo\ntest").to_dict())
    monkeypatch.setattr(lrclib, "find_lyrics", lambda *a, **k: dec)
    svc = SimpleNamespace(cfg=SimpleNamespace(min_conf_lyrics="high", prefer_synced=True), lrc=None)
    assert localfiles.read_basic_tags(src).has_lyrics is False
    r = localfiles.add_lyrics(svc, src)
    assert r.ok and r.status == "synced", r.message
    assert probe.audio_fingerprint(src) == before
    bt = localfiles.read_basic_tags(src)
    assert bt.has_lyrics and bt.title == "Intro" and bt.album == "Disco Uno"
    assert localfiles.add_lyrics(svc, src).status == "skipped"           # no pisa una letra existente
    assert not list(tmp_path.glob("*.tmp"))

