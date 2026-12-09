"""Pruebas del sistema de identificación con respuestas simuladas de MusicBrainz."""
from musicdl import identify as idf
from musicdl.models import Confidence, SourceTrack


def rec(rid, title="Hello", artist="Adele", length=295000, releases=None, disamb=None):
    r = {"id": rid, "title": title, "artist-credit": [{"name": artist, "artist": {"id": "a1", "name": artist}}],
         "releases": releases if releases is not None else []}
    if length:
        r["length"] = length
    if disamb:
        r["disambiguation"] = disamb
    return r


def rel(rid, title="25", status="Official", date="2015-11-20", sec=None, rg="rg1", primary="Album", tracks=11):
    return {"id": rid, "title": title, "status": status, "date": date, "track-count": tracks,
            "release-group": {"id": rg, "title": title, "primary-type": primary, "secondary-types": sec or []},
            "media": [{"position": 1, "track-count": tracks, "track": [{"id": "t1", "number": "1", "title": title}]}]}


class FakeMB:
    def __init__(self, recs, release_doc=None):
        self.recs, self.release_doc = recs, release_doc

    def search_recordings(self, title, artist="", limit=25):
        return self.recs

    def release(self, mbid):
        return self.release_doc or {"title": "25", "date": "2015-11-20", "status": "Official", "media": [
            {"position": 1, "track-count": 11, "tracks": [{"id": "t1", "position": 1, "title": "Hello",
                                                              "recording": {"id": "r1"}}]}],
            "artist-credit": [{"name": "Adele", "artist": {"id": "a1"}}], "release-group": {"genres": [{"name": "pop", "count": 3}]}}


def src(**kw):
    base = dict(video_id="v", video_title="Hello", duration=295, music_metadata=True, yt_track="Hello",
                yt_artists=["Adele"], yt_album="25")
    base.update(kw)
    return SourceTrack(**base)


def test_high_confidence_requires_album_duration_title_artist():
    mb = FakeMB([rec("r1", releases=[rel("rel1")])])
    ident = idf.identify(src(), 295, mb)
    assert ident.conf == Confidence.HIGH and ident.chosen
    md = ident.chosen["metadata"]
    assert md["album"] == "25" and md["track_total"] == 11 and md["mbid_release"] == "rel1" and "pop" in md["genres"]


def test_title_same_but_duration_far_is_not_accepted():
    mb = FakeMB([rec("r1", length=420000, releases=[rel("rel1")])])
    ident = idf.identify(src(), 295, mb)
    assert ident.conf == Confidence.LOW and ident.chosen is None and ident.candidates


def test_live_recording_is_not_confused_with_studio():
    live = rec("r2", title="Hello (live)", length=295000, releases=[rel("rel2", "Live in Concert", sec=["Live"])])
    ident = idf.identify(src(), 295, FakeMB([live]))
    assert ident.conf == Confidence.LOW and ident.chosen is None


def test_claimed_live_matches_live_recording():
    live = rec("r2", title="Hello (live)", releases=[rel("rel2", "Live in Concert", sec=["Live"])])
    s = src(yt_track="Hello (Live)", video_title="Hello (Live)", yt_album="Live in Concert")
    ident = idf.identify(s, 295, FakeMB([live]))
    assert ident.conf >= Confidence.MEDIUM


def test_remix_vs_original_penalised():
    remix = rec("r3", title="Hello (Remix)", releases=[rel("rel3", "Remixes", sec=["Remix"])])
    ident = idf.identify(src(), 295, FakeMB([remix]))
    assert ident.chosen is None


def test_two_equal_recordings_are_ambiguous_and_not_autocompleted():
    a = rec("r1", releases=[rel("rel1", "Greatest Hits", rg="g1")])
    b = rec("r9", releases=[rel("rel9", "Best Of", rg="g2")])
    s = src(yt_album="", music_metadata=False, video_title="Adele - Hello", yt_track="", yt_artists=[])
    ident = idf.identify(s, 295, FakeMB([a, b]))
    assert ident.conf == Confidence.LOW and ident.chosen is None and len(ident.candidates) >= 2


def test_album_claim_disambiguates_between_duplicates():
    a = rec("r1", releases=[rel("rel1", "25", rg="g1")])
    b = rec("r9", releases=[rel("rel9", "Best Of", rg="g2")])
    ident = idf.identify(src(), 295, FakeMB([a, b]))
    assert ident.conf == Confidence.HIGH and ident.chosen["metadata"]["mbid_recording"] == "r1"


def test_unknown_duration_cannot_be_high():
    ident = idf.identify(src(), 295, FakeMB([rec("r1", length=None, releases=[rel("rel1")])]))
    assert ident.conf <= Confidence.MEDIUM


def test_radio_edit_by_duration_is_flagged_not_high():
    r = rec("r5", title="Hello (Radio edit)", length=249000, releases=[rel("rel5", "25")])
    s = src(video_title="Hello", duration=249)
    ident = idf.identify(s, 249, FakeMB([r]))
    assert ident.conf != Confidence.HIGH


def test_unverifiable_top_vs_duration_matching_alternative_is_ambiguous():
    a = rec("r1", length=None)
    b = rec("r5", title="Hello (Radio edit)", length=249000)
    s = src(music_metadata=False, yt_track="", yt_artists=[], yt_album="", video_title="Adele - Hello", duration=249)
    ident = idf.identify(s, 249, FakeMB([a, b]))
    assert ident.conf == Confidence.LOW


def test_unique_studio_album_is_inferred_only_when_unique():
    one = rec("r1", releases=[rel("rel1", "25", rg="g1"), rel("rel1b", "25 (Deluxe)", rg="g1"),
                              rel("relS", "Hello", rg="g3", primary="Single")])
    s = src(yt_album="")
    assert idf.identify(s, 295, FakeMB([one])).chosen["metadata"]["album"] == "25"
    two = rec("r1", releases=[rel("rel1", "25", rg="g1"), rel("relX", "Other Studio", rg="g2")])
    ident = idf.identify(s, 295, FakeMB([two]))
    assert ident.chosen is None or ident.chosen["metadata"]["album"] == ""


def test_different_artist_is_rejected():
    ident = idf.identify(src(), 295, FakeMB([rec("r1", artist="Lionel Richie", releases=[rel("rel1")])]))
    assert ident.chosen is None


def test_manual_candidate_from_youtube_music_is_offered_unverified():
    ident = idf.identify(src(), 295, FakeMB([]))
    assert ident.chosen is None
    assert any(c["score"] == 0.0 for c in ident.candidates)
