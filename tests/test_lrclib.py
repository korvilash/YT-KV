from musicdl import lrclib
from musicdl.models import Confidence

LRC = "\n".join(f"[00:{i * 5:02d}.00] linea numero {i} de la letra" for i in range(1, 11))
PLAIN = "\n".join(f"linea numero {i} de la letra" for i in range(1, 11))


def item(i, title="Hello", artist="Adele", album="25", duration=295, synced=LRC, plain=PLAIN, instrumental=False):
    return {"id": i, "trackName": title, "artistName": artist, "albumName": album, "duration": duration,
            "syncedLyrics": synced, "plainLyrics": plain, "instrumental": instrumental}


def decide(results, duration=295, title="Hello", artists=("Adele",), album="25", min_conf=Confidence.HIGH, prefer=True):
    return lrclib.decide(results, title, list(artists), album, duration, min_conf, prefer)


def test_parse_lrc_preserves_timestamps():
    assert lrclib.parse_lrc("[01:02.50] hola\n[00:01.00]x")[:1] == [(1.0, "x")]
    assert lrclib.parse_lrc("[01:02.50] hola")[0][0] == 62.5


def test_exact_match_selects_synced():
    d = decide([item(1)])
    assert d.status == "synced" and d.chosen["id"] == 1 and d.chosen["synced"] == LRC   # LRC intacto


def test_plain_only_when_no_synced():
    d = decide([item(1, synced="")])
    assert d.status == "plain"


def test_duration_mismatch_rejected():
    assert decide([item(1, duration=330)]).chosen is None


def test_wrong_artist_rejected():
    assert decide([item(1, artist="Lionel Richie")]).chosen is None


def test_live_version_not_used_for_studio():
    assert decide([item(1, title="Hello (Live)")]).chosen is None


def test_studio_version_not_used_for_live():
    d = lrclib.decide([item(1)], "Hello (Live)", ["Adele"], "", 295, Confidence.HIGH, True)
    assert d.chosen is None


def test_remix_acoustic_instrumental_never_cross():
    for t in ("Hello (Remix)", "Hello (Acoustic)", "Hello (Instrumental)", "Hello (Sped Up)"):
        assert decide([item(1, title=t)]).chosen is None


def test_synced_beyond_duration_is_discarded():
    late = "\n".join(f"[{i + 5}:00.00] x{i}" for i in range(6))
    d = decide([item(1, synced=late)])
    assert d.status == "plain"          # el LRC no se usa porque excede la duración


def test_same_lyrics_duplicates_are_not_ambiguous_and_prefer_closest_duration():
    d = decide([item(1, duration=296), item(2, duration=295), item(3, synced="")])
    assert d.status == "synced" and d.chosen["id"] == 2


def test_different_transcriptions_pick_the_one_most_others_agree_with():
    odd = "\n".join(f"[00:{i * 5:02d}.00] otra cancion distinta verso {i} palabras" for i in range(1, 11))
    d = decide([item(1, synced=odd, plain=""), item(2), item(3, duration=296), item(4, synced="", plain=PLAIN)])
    assert d.status == "synced" and d.chosen["id"] in (2, 3) and d.chosen["synced"] == LRC
    assert any("mayor coincidencia" in n for n in d.notes)


def test_consensus_never_applies_below_min_confidence_or_other_versions():
    other = "\n".join(f"[00:{i * 5:02d}.00] otra cancion distinta verso {i} palabras" for i in range(1, 11))
    assert decide([item(1, duration=330), item(2, synced=other, plain="", duration=330)]).chosen is None
    assert decide([item(1, title="Hello (Live)"), item(2, title="Hello (Live)", synced=other, plain="")]).chosen is None


def test_min_confidence_medium_accepts_slightly_off_duration():
    r = [item(1, duration=299)]
    assert decide(r, min_conf=Confidence.HIGH).chosen is None
    assert decide(r, min_conf=Confidence.MEDIUM).chosen is not None


def test_prefer_plain_when_synced_disabled():
    d = decide([item(1)], prefer=False)
    assert d.status == "plain"


def test_instrumental_flagged():
    d = decide([item(1, synced="", plain="", instrumental=True)])
    assert d.status == "instrumental"


def test_no_results():
    assert decide([]).status == "none"
