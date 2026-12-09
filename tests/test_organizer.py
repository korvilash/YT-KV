from pathlib import Path

from musicdl import organizer
from musicdl.models import SourceTrack, TrackMetadata

MD = TrackMetadata(title="Hello", artist="Adele", artists=["Adele"], album="25", album_artist="Adele", track_no=1,
                   track_total=11, disc_no=1, disc_total=1, year=2015)
FOLDER, FILE = "{albumartist}/{album} ({year})", "{disc_track} - {title}"


def test_default_structure(tmp_path):
    p = organizer.target_path(tmp_path, FOLDER, FILE, MD, SourceTrack(), ".opus")
    assert p == tmp_path / "Adele" / "25 (2015)" / "01 - Hello.opus"


def test_multi_disc_prefix(tmp_path):
    md = TrackMetadata(**{**MD.to_dict(), "disc_no": 2, "disc_total": 2, "track_no": 5})
    assert organizer.target_path(tmp_path, FOLDER, FILE, md, SourceTrack(), ".opus").name == "2-05 - Hello.opus"


def test_missing_year_and_track_do_not_leave_artifacts(tmp_path):
    md = TrackMetadata(**{**MD.to_dict(), "year": None, "track_no": None})
    p = organizer.target_path(tmp_path, FOLDER, FILE, md, SourceTrack(), ".opus")
    assert p == tmp_path / "Adele" / "25" / "Hello.opus"


def test_no_album_goes_to_singles(tmp_path):
    md = TrackMetadata(title="Hello", artist="Adele", artists=["Adele"])
    p = organizer.target_path(tmp_path, FOLDER, FILE, md, SourceTrack(), ".opus")
    assert p.parent == tmp_path / "Adele" / organizer.SINGLES_DIR


def test_unidentified_goes_to_review_without_using_video_title_as_metadata(tmp_path):
    p = organizer.target_path(tmp_path, FOLDER, FILE, None, SourceTrack(video_title="Artist - Song (Official Video)"), ".opus")
    assert p.parent == tmp_path / organizer.UNKNOWN_DIR


def test_windows_invalid_characters(tmp_path):
    md = TrackMetadata(**{**MD.to_dict(), "title": 'What?: "Why"', "album": "A/B"})
    p = organizer.target_path(tmp_path, FOLDER, FILE, md, SourceTrack(), ".opus")
    assert not any(c in str(p.relative_to(tmp_path)).replace("\\", "") for c in '<>:"|?*')


def test_template_validation():
    assert organizer.validate_template("{artist}/{album}") is None
    assert organizer.validate_template("{nope}") is not None
    assert organizer.validate_template("{artist") is not None
    assert organizer.validate_template("{__class__}") is not None
    assert organizer.validate_template("") is not None


def test_conflict_policies(tmp_path):
    f = tmp_path / "a.opus"
    assert organizer.resolve_conflict(f, "skip") == f
    f.write_bytes(b"x")
    assert organizer.resolve_conflict(f, "skip") is None            # nunca sobrescribe por defecto
    assert organizer.resolve_conflict(f, "rename") == tmp_path / "a (2).opus"
    assert organizer.resolve_conflict(f, "overwrite") == f


def test_path_length_guard(tmp_path):
    md = TrackMetadata(**{**MD.to_dict(), "title": "t" * 400, "album": "a" * 400, "album_artist": "x" * 400})
    p = organizer.target_path(tmp_path, FOLDER, FILE, md, SourceTrack(), ".opus")
    assert len(str(p)) <= 260


def test_slash_in_values_never_creates_subfolders(tmp_path):
    md = TrackMetadata(**{**MD.to_dict(), "album_artist": "AC/DC", "album": "Back In Black", "title": "Hells Bells"})
    p = organizer.target_path(tmp_path, FOLDER, FILE, md, SourceTrack(), ".opus")
    assert p.relative_to(tmp_path).parts[0] == "AC-DC" and len(p.relative_to(tmp_path).parts) == 3
