"""Pipeline completo con yt-dlp / MusicBrainz / LRCLIB / Cover Art simulados (FFmpeg y Mutagen reales)."""
import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from musicdl import coverart, lrclib, pipeline, tagger, ytdlp_service
from musicdl.config import Settings
from musicdl.history import Database
from musicdl.models import (AudioFormat, Candidate, Confidence, Phase, SourceTrack, TrackMetadata, TrackOptions)
from musicdl.pipeline import Services, TaskContext
from tests.test_identify import FakeMB, rec, rel

LRC = "\n".join(f"[00:{i:02d}.00] linea numero {i} de la letra" for i in range(0, 3))


def cover_bytes():
    b = io.BytesIO()
    Image.new("RGB", (800, 800), (10, 120, 200)).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def env(tmp_path, monkeypatch, sample_webm):
    cfg = Settings(output_dir=str(tmp_path / "Music"))
    svc = Services(cfg, Database(tmp_path / "t.db"), mb=FakeMB([rec("r1", length=3000, releases=[rel("rel1")])]))

    src = SourceTrack(video_id="vid1", url="https://www.youtube.com/watch?v=vid1", video_title="Hello (Official Video)",
                      duration=3, music_metadata=True, yt_track="Hello", yt_artists=["Adele"], yt_album="25")
    fmt = AudioFormat(format_id="251", codec="opus", abr=130, asr=48000, channels=2, ext="webm")
    state = {"downloads": 0, "formats": [fmt], "src": src}

    monkeypatch.setattr(ytdlp_service, "fetch_track", lambda url: (state["src"], state["formats"]))

    def fake_download(url, f, outdir, progress=None, cancelled=None):
        state["downloads"] += 1
        outdir.mkdir(parents=True, exist_ok=True)
        p = outdir / "vid1.webm"
        shutil.copy2(sample_webm, p)
        if progress:
            progress(100, 100, 1e6, 0)
        return p
    monkeypatch.setattr(ytdlp_service, "download_audio", fake_download)
    monkeypatch.setattr(coverart, "_caa_front", lambda kind, mbid: cover_bytes())
    synced = {"id": 7, "trackName": "Hello", "artistName": "Adele", "albumName": "25", "duration": 3,
              "syncedLyrics": LRC, "plainLyrics": "linea", "instrumental": False}
    monkeypatch.setattr(lrclib.LRCLib, "search", lambda self, t, a, al="": [synced])
    monkeypatch.setattr(lrclib.LRCLib, "get_exact", lambda self, *a: None)
    return svc, state, src


def run(svc, src, **opt):
    phases = []
    ctx = TaskContext(src, TrackOptions(**opt), report=lambda ph, msg="", **kw: phases.append((ph, kw)))
    return pipeline.process_track(svc, ctx), phases


def test_full_flow_creates_organized_tagged_library(env):
    svc, state, src = env
    res, phases = run(svc, src)
    assert res.phase == Phase.DONE, res.message
    d = Path(svc.cfg.output_dir) / "Adele" / "25 (2015)"
    assert (d / "01 - Hello.opus").exists() and (d / "cover.jpg").exists()
    assert not (d / "01 - Hello.lrc").exists()                  # por defecto la letra va DENTRO del archivo
    t = tagger.read_opus_tags(d / "01 - Hello.opus")
    assert "COMMENT" not in t and "Fuente" not in str(t)        # sin comentario de fuente
    assert t["TITLE"] == ["Hello"] and t["ALBUM"] == ["25"] and "METADATA_BLOCK_PICTURE" in t and t["LYRICS"] == [LRC]
    seen = [p for p, _ in phases]
    for ph in (Phase.ANALYZING, Phase.DOWNLOADING, Phase.IDENTIFYING, Phase.COVER, Phase.LYRICS, Phase.TAGGING, Phase.DONE):
        assert ph in seen
    h = svc.db.list_history()[0]
    assert (h["meta_status"], h["cover_status"], h["lyrics_status"]) == ("ok", "ok", "synced")
    assert h["fmt"] == "opus" and "OPUS" in h["quality"] and h["file_path"].endswith("01 - Hello.opus")
    assert not list((d).glob("*.tmp")) and not list(Path(svc.cfg.output_dir).rglob("*.part"))


def test_external_lrc_optional_keeps_original_timestamps(env):
    svc, _, src = env
    svc.cfg.external_lrc = True
    res, _ = run(svc, src)
    assert Path(res.file_path).with_suffix(".lrc").read_text(encoding="utf-8") == LRC


def test_lrc_external_when_embedding_disabled(env):
    svc, _, src = env
    svc.cfg.embed_lyrics = False
    res, _ = run(svc, src)
    assert "LYRICS" not in tagger.read_opus_tags(res.file_path)
    assert Path(res.file_path).with_suffix(".lrc").exists()


def test_audio_in_library_is_identical_to_downloaded_stream(env, sample_webm):
    from musicdl import probe
    svc, _, src = env
    res, _ = run(svc, src)
    assert probe.audio_fingerprint(res.file_path) == probe.audio_fingerprint(sample_webm)


def test_duplicate_download_is_skipped_and_not_redownloaded(env):
    svc, state, src = env
    run(svc, src)
    res, _ = run(svc, src)
    assert res.phase == Phase.SKIPPED and state["downloads"] == 1


def test_existing_file_is_never_overwritten(env):
    svc, state, src = env
    run(svc, src)
    target = Path(svc.db.list_history()[0]["file_path"])
    marker = target.read_bytes()
    svc.db.clear_history()                                      # fuerza nueva descarga del mismo vídeo
    res, _ = run(svc, src)
    assert res.phase == Phase.SKIPPED and target.read_bytes() == marker and state["downloads"] == 2


def test_rename_policy_keeps_both(env):
    svc, _, src = env
    svc.cfg.on_conflict = "rename"
    run(svc, src)
    svc.db.clear_history()
    res, _ = run(svc, src)
    assert res.phase == Phase.DONE and res.file_path.endswith("01 - Hello (2).opus")


def plain_video(state):
    """Vídeo normal: YouTube NO aporta metadatos musicales."""
    s = SourceTrack(video_id="vid1", url="https://www.youtube.com/watch?v=vid1", video_title="Hello (Official Video)", duration=3)
    state["src"] = s
    return s


def test_low_confidence_leaves_file_untagged_in_review_folder_without_contamination(env):
    svc, state, _ = env
    src = plain_video(state)
    svc.mb = FakeMB([rec("r1", artist="Someone Else", releases=[rel("rel1")])])
    res, _ = run(svc, src)
    assert res.phase == Phase.REVIEW
    p = Path(res.file_path)
    assert p.parent.name == "_Por revisar"
    t = tagger.read_opus_tags(p)
    assert "TITLE" not in t and "ARTIST" not in t and "ALBUM" not in t and "METADATA_BLOCK_PICTURE" not in t
    h = svc.db.list_history()[0]
    assert h["meta_status"] == "review" and h["cover_status"] == "missing" and h["lyrics_status"] == "none"
    assert json.loads(h["candidates_json"])                    # candidatos disponibles para el usuario


def test_unreliable_identification_falls_back_to_youtube_music_data(env):
    svc, state, src = env                                     # src trae título/artista/álbum de YouTube Music
    svc.mb = FakeMB([rec("r1", artist="Someone Else", releases=[rel("rel1")])])
    src.yt_release_year = 2015
    res, _ = run(svc, src)
    assert res.phase == Phase.DONE
    t = tagger.read_opus_tags(res.file_path)
    assert t["TITLE"] == ["Hello"] and t["ARTIST"] == ["Adele"] and t["ALBUM"] == ["25"] and t["DATE"] == ["2015"]
    assert "MUSICBRAINZ_TRACKID" not in t and "ISRC" not in t   # IDs no inventados
    assert t["TRACKNUMBER"] == ["1"]                          # sin dato de pista: sencillo = pista 1
    h = svc.db.list_history()[0]
    assert h["meta_status"] == "ytm" and json.loads(h["candidates_json"])        # sigue pudiendo revisarse


def test_manual_selection_reprocesses_without_downloading_and_moves_file(env):
    svc, state, src = env
    src = plain_video(state)
    svc.mb = FakeMB([rec("r1", artist="Someone Else", releases=[rel("rel1")])])
    run(svc, src)
    h = svc.db.list_history()[0]
    cands = [Candidate.from_dict(c) for c in json.loads(h["candidates_json"])]
    chosen = next(c for c in cands if c.md().mbid_recording == "r1")
    svc.mb = FakeMB([], release_doc=None)
    ctx = TaskContext(src, TrackOptions(force=True))
    res = pipeline.reprocess(svc, ctx, h, forced=chosen)
    assert res.phase == Phase.DONE and state["downloads"] == 1
    assert "Hello" in Path(res.file_path).name and "_Por revisar" not in res.file_path
    assert not (Path(svc.cfg.output_dir) / "_Por revisar").exists()    # carpeta vacía eliminada
    assert len(svc.db.list_history()) == 1                              # misma fila actualizada


def test_no_opus_requires_authorization(env):
    svc, state, src = env
    state["formats"] = [AudioFormat(format_id="140", codec="mp4a", abr=129, asr=44100, channels=2, ext="m4a")]
    res, _ = run(svc, src)
    assert res.phase == Phase.ERROR and "OPUS" in res.message and res.alternatives
    assert state["downloads"] == 0                              # no se descargó nada sin permiso


def test_cover_disabled_and_lyrics_disabled(env):
    svc, _, src = env
    svc.cfg.auto_cover = False
    svc.cfg.auto_lyrics = False
    res, _ = run(svc, src)
    h = svc.db.list_history()[0]
    assert (h["cover_status"], h["lyrics_status"]) == ("disabled", "disabled")
    assert not (Path(res.file_path).parent / "cover.jpg").exists()


def test_lyrics_differing_candidates_still_get_a_best_match_and_user_can_override(env, monkeypatch):
    svc, _, src = env
    other = "\n".join(f"[00:{i:02d}.00] totalmente otra letra distinta {i} xx" for i in range(0, 3))
    a = {"id": 7, "trackName": "Hello", "artistName": "Adele", "albumName": "25", "duration": 3, "syncedLyrics": LRC, "plainLyrics": ""}
    b = dict(a, id=8, syncedLyrics=other)
    monkeypatch.setattr(lrclib.LRCLib, "search", lambda self, t, a_, al="": [a, b])
    res, _ = run(svc, src)
    h = svc.db.list_history()[0]
    assert res.phase == Phase.DONE and h["lyrics_status"] == "synced"
    assert "LYRICS" in tagger.read_opus_tags(res.file_path)            # ya no queda en "revisar"
    # el usuario aún puede elegir otra manualmente
    from musicdl.models import LyricsResult
    status = pipeline.apply_lyrics_choice(svc, h, LyricsResult(id=8, synced=other, plain="otra"))
    assert status == "synced" and tagger.read_opus_tags(res.file_path)["LYRICS"] == [other]
    assert not Path(res.file_path).with_suffix(".lrc").exists()


def test_cancellation(env):
    svc, _, src = env
    ctx = TaskContext(src, TrackOptions(), cancelled=lambda: True)
    # cancelado tras el análisis: ninguna fase posterior debe escribir en la biblioteca
    res = pipeline.process_track(svc, ctx)
    assert res.phase == Phase.CANCELLED
    assert not Path(svc.cfg.output_dir).exists() or not list(Path(svc.cfg.output_dir).rglob("*.opus"))


def test_error_is_reported_and_logged(env, monkeypatch):
    svc, _, src = env
    monkeypatch.setattr(ytdlp_service, "download_audio", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("red caída")))
    res, phases = run(svc, src)
    assert res.phase == Phase.ERROR and "red caída" in res.message
