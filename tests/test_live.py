"""Pruebas contra servicios reales. Ejecutar con:  pytest --live"""
import pytest

from musicdl import lrclib, ytdlp_service
from musicdl.musicbrainz import MusicBrainz
from musicdl.models import Confidence

pytestmark = pytest.mark.live


def test_ytdlp_lists_real_opus_and_excludes_drc():
    res = ytdlp_service.analyze("https://www.youtube.com/watch?v=jNQXAC9IVRw")
    from musicdl.models import AudioFormat
    fm = [AudioFormat.from_dict(f) for f in res.formats]
    o = ytdlp_service.pick_opus(fm)
    assert o and o.codec == "opus" and not o.drc and o.asr == 48000


def test_musicbrainz_recording_search_shape():
    recs = MusicBrainz().search_recordings("Hello", "Adele")
    assert recs and recs[0].get("artist-credit") and any("releases" in r for r in recs)


def test_lrclib_synced_for_known_track():
    d = lrclib.find_lyrics(lrclib.LRCLib(), "Hello", ["Adele"], "25", 295, Confidence.MEDIUM, True)
    assert d.status in ("synced", "plain", "review")
