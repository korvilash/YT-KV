from musicdl.textutil import (album_similarity, artist_similarity, detect_flags, duration_score, guess_from_video_title,
                              sanitize_component, split_artists, split_title, title_similarity)


def test_split_title_removes_decorations():
    core, deco = split_title("Get Lucky (feat. Pharrell Williams) [Radio Edit]")
    assert core == "Get Lucky"
    assert "Radio Edit" in deco


def test_version_flags_are_detected():
    hard, soft = detect_flags("Song - Live at Wembley (2011 Remaster)")
    assert "live" in hard and "remaster" in soft
    assert detect_flags("Song (Acoustic)")[0] == {"acoustic"}
    assert detect_flags("Song (Sped Up)")[0] == {"sped up"}
    assert detect_flags("Plain Song")[0] == set()


def test_title_similarity_ignores_decoration_but_not_content():
    assert title_similarity("Hello (Official Video)", "Hello") == 1.0
    assert title_similarity("Love", "Love Story") < 0.8
    assert title_similarity("Señorita", "Senorita") == 1.0


def test_artist_similarity():
    assert artist_similarity(["Daft Punk"], ["Daft Punk", "Pharrell Williams"]) >= 0.95
    assert artist_similarity("Adele", "Adele Adkins") < 0.7      # estricto a propósito: no se asume que sea la misma persona
    assert artist_similarity(["Queen"], ["Queens of the Stone Age"]) < 0.7
    assert split_artists("A & B feat. C") == ["A", "B", "C"]


def test_duration_score_thresholds():
    assert duration_score(200, 201) == 1.0
    assert duration_score(200, 203) == 0.9
    assert duration_score(200, 204.5) == 0.6
    assert duration_score(200, 230) == 0.0
    assert duration_score(None, 200) is None


def test_album_similarity_ignores_edition_suffix():
    assert album_similarity("25 (Deluxe Edition)", "25") >= 0.95
    assert album_similarity("Random Access Memories", "Discovery") < 0.5


def test_guess_from_video_title():
    assert guess_from_video_title("Queen - Bohemian Rhapsody (Official Video Remastered)")[0] == "Queen"
    assert guess_from_video_title("Solo título", "Artista - Topic") == ("Artista", "Solo título")


def test_sanitize_windows_names():
    assert sanitize_component('AC/DC: Back In Black?') == "AC-DC - Back In Black"
    assert sanitize_component("CON") == "_CON"
    assert sanitize_component("Nombre. ") == "Nombre"
    assert len(sanitize_component("x" * 500)) <= 110
    assert not any(c in sanitize_component('a<b>c"d|e*f') for c in '<>"|*')
