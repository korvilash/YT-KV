import pytest

from musicdl.urlcheck import InvalidURL, is_playlist_url, normalize_for_single, validate_url


@pytest.mark.parametrize("u", [
    "https://www.youtube.com/watch?v=abc123", "https://music.youtube.com/watch?v=abc&list=RDx",
    "https://youtu.be/abc123", "https://music.youtube.com/playlist?list=OLAK5uy_x", "youtube.com/watch?v=abc",
])
def test_valid(u):
    assert validate_url(u).startswith("http")


@pytest.mark.parametrize("u", [
    "", "ftp://youtube.com/watch?v=a", "https://evil.com/watch?v=a", "https://youtube.com.evil.com/watch?v=a",
    "file:///C:/Windows/win.ini", "https://www.youtube.com/", "https://www.youtube.com/watch", "javascript:alert(1)",
    "https://www.youtube.com/watch?v=a; calc.exe", "https://www.youtube.com/watch?v=a b",
])
def test_invalid(u):
    with pytest.raises(InvalidURL):
        validate_url(u)


def test_playlist_detection():
    assert is_playlist_url("https://music.youtube.com/playlist?list=OLAK5uy_x")
    assert not is_playlist_url("https://www.youtube.com/watch?v=a&list=PL1")
    assert normalize_for_single("https://www.youtube.com/watch?v=a&list=PL1") == "https://www.youtube.com/watch?v=a"
