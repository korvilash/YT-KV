"""Escritura de etiquetas sin recodificar el audio.

Opus usa comentarios Vorbis (RFC 7845): cualquier clave es válida. Convenciones usadas:
  * Carátula  -> METADATA_BLOCK_PICTURE (bloque FLAC Picture en base64, tipo 3 = portada frontal)
  * Letras    -> LYRICS (con formato LRC si están sincronizadas) y UNSYNCEDLYRICS (texto plano)
  * MusicBrainz -> MUSICBRAINZ_TRACKID (grabación), MUSICBRAINZ_RELEASETRACKID, MUSICBRAINZ_ALBUMID,
                   MUSICBRAINZ_RELEASEGROUPID, MUSICBRAINZ_ARTISTID, MUSICBRAINZ_ALBUMARTISTID
mutagen solo reescribe la cabecera de comentarios; los paquetes de audio no se modifican.
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Optional

from mutagen.flac import Picture
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus

from .models import TrackMetadata


def _picture_block(jpeg: bytes, w: int, h: int) -> str:
    p = Picture()
    p.type = 3
    p.mime = "image/jpeg"
    p.desc = "Cover"
    p.width, p.height, p.depth = w, h, 24
    p.data = jpeg
    return base64.b64encode(p.write()).decode("ascii")


def vorbis_fields(md: Optional[TrackMetadata]) -> dict[str, list[str]]:
    f: dict[str, list[str]] = {}
    if not md:
        return f

    def put(k: str, v):
        if v is None or v == "" or v == []:
            return
        f[k] = [str(x) for x in v] if isinstance(v, list) else [str(v)]

    put("TITLE", md.title)
    put("ARTIST", md.artist)
    put("ARTISTS", md.artists + md.featured)
    put("ALBUM", md.album)
    put("ALBUMARTIST", md.album_artist)
    put("TRACKNUMBER", md.track_no)
    put("TRACKTOTAL", md.track_total)
    put("TOTALTRACKS", md.track_total)
    put("DISCNUMBER", md.disc_no)
    put("DISCTOTAL", md.disc_total)
    put("TOTALDISCS", md.disc_total)
    put("DATE", md.date or md.year)
    put("GENRE", md.genres)
    put("ISRC", md.isrc)
    put("LABEL", md.label)
    put("VERSION", md.version)
    put("MUSICBRAINZ_TRACKID", md.mbid_recording)
    put("MUSICBRAINZ_RELEASETRACKID", md.mbid_track)
    put("MUSICBRAINZ_ALBUMID", md.mbid_release)
    put("MUSICBRAINZ_RELEASEGROUPID", md.mbid_release_group)
    put("MUSICBRAINZ_ARTISTID", md.mbid_artists)
    put("MUSICBRAINZ_ALBUMARTISTID", md.mbid_album_artists)
    put("RELEASESTATUS", md.release_status.lower() if md.release_status else "")
    return f


def write_opus_tags(path: Path, md: Optional[TrackMetadata], cover: Optional[tuple[bytes, int, int]] = None,
                    lyrics: Optional[str] = None, plain_lyrics: Optional[str] = None,
                    source_url: str = "") -> None:
    audio = OggOpus(str(path))
    audio.tags.clear()
    for k, v in vorbis_fields(md).items():
        audio[k] = v
    if lyrics:
        audio["LYRICS"] = [lyrics]
    if plain_lyrics:
        audio["UNSYNCEDLYRICS"] = [plain_lyrics]
    if cover:
        audio["METADATA_BLOCK_PICTURE"] = [_picture_block(*cover)]
    audio.save()


def read_opus_tags(path: Path) -> dict[str, list[str]]:
    a = OggOpus(str(path))
    return {k.upper(): list(v) for k, v in (a.tags or {}).items()}


def write_m4a_tags(path: Path, md: Optional[TrackMetadata], cover: Optional[bytes] = None,
                   lyrics: Optional[str] = None) -> None:
    a = MP4(str(path))
    if a.tags is None:
        a.add_tags()
    t = a.tags
    t.clear()
    if md:
        if md.title: t["\xa9nam"] = [md.title]
        if md.artist: t["\xa9ART"] = [md.artist]
        if md.album: t["\xa9alb"] = [md.album]
        if md.album_artist: t["aART"] = [md.album_artist]
        if md.track_no: t["trkn"] = [(md.track_no, md.track_total or 0)]
        if md.disc_no: t["disk"] = [(md.disc_no, md.disc_total or 0)]
        if md.date or md.year: t["\xa9day"] = [str(md.date or md.year)]
        if md.genres: t["\xa9gen"] = [", ".join(md.genres)]
        if md.mbid_recording:
            t["----:com.apple.iTunes:MusicBrainz Track Id"] = [md.mbid_recording.encode()]
        if md.isrc:
            t["----:com.apple.iTunes:ISRC"] = [md.isrc.encode()]
    if lyrics:
        t["\xa9lyr"] = [lyrics]
    if cover:
        t["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
    a.save()


# ----------------------------------------------------------------------------- FLAC
def write_flac_tags(path: Path, md: Optional[TrackMetadata], cover: Optional[tuple[bytes, int, int]] = None,
                    lyrics: Optional[str] = None, plain_lyrics: Optional[str] = None) -> None:
    from mutagen.flac import FLAC
    a = FLAC(str(path))
    a.clear_pictures()
    a.delete()
    for k, v in vorbis_fields(md).items():
        a[k] = v
    if lyrics:
        a["LYRICS"] = [lyrics]
    if plain_lyrics:
        a["UNSYNCEDLYRICS"] = [plain_lyrics]
    if cover:
        p = Picture()
        p.type, p.mime, p.desc = 3, "image/jpeg", "Cover"
        p.data, p.width, p.height, p.depth = cover[0], cover[1], cover[2], 24
        a.add_picture(p)
    a.save()


# ----------------------------------------------------------------------------- MP3
def _lrc_to_sylt(lrc: str) -> list[tuple[str, int]]:
    from .lrclib import parse_lrc
    return [(text, int(round(t * 1000))) for t, text in parse_lrc(lrc)]


def write_mp3_tags(path: Path, md: Optional[TrackMetadata], cover: Optional[bytes] = None,
                   lyrics: Optional[str] = None, plain_lyrics: Optional[str] = None) -> None:
    from mutagen.id3 import (APIC, ID3, SYLT, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TPUB, TRCK, TSRC, TXXX,
                             UFID, USLT)
    t = ID3()
    if md:
        if md.title: t.add(TIT2(encoding=3, text=md.title))
        if md.artist: t.add(TPE1(encoding=3, text=md.artists + md.featured or [md.artist]))
        if md.album: t.add(TALB(encoding=3, text=md.album))
        if md.album_artist: t.add(TPE2(encoding=3, text=md.album_artist))
        if md.track_no: t.add(TRCK(encoding=3, text=f"{md.track_no}/{md.track_total}" if md.track_total else str(md.track_no)))
        if md.disc_no: t.add(TPOS(encoding=3, text=f"{md.disc_no}/{md.disc_total}" if md.disc_total else str(md.disc_no)))
        if md.date or md.year: t.add(TDRC(encoding=3, text=str(md.date or md.year)))
        if md.genres: t.add(TCON(encoding=3, text=md.genres))
        if md.isrc: t.add(TSRC(encoding=3, text=md.isrc))
        if md.label: t.add(TPUB(encoding=3, text=md.label))
        if md.mbid_recording: t.add(UFID(owner="http://musicbrainz.org", data=md.mbid_recording.encode()))
        for desc, val in (("MusicBrainz Release Track Id", md.mbid_track), ("MusicBrainz Album Id", md.mbid_release),
                          ("MusicBrainz Release Group Id", md.mbid_release_group),
                          ("MusicBrainz Artist Id", md.mbid_artists), ("MusicBrainz Album Artist Id", md.mbid_album_artists)):
            if val:
                t.add(TXXX(encoding=3, desc=desc, text=val if isinstance(val, list) else [val]))
    if lyrics:
        if "[" in lyrics and _lrc_to_sylt(lyrics):
            t.add(SYLT(encoding=3, lang="eng", format=2, type=1, desc="", text=_lrc_to_sylt(lyrics)))
            t.add(USLT(encoding=3, lang="eng", desc="", text=plain_lyrics or lyrics))
        else:
            t.add(USLT(encoding=3, lang="eng", desc="", text=lyrics))
    if cover:
        t.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
    t.save(str(path), v2_version=3)


# ----------------------------------------------------------------------------- genérico
def write_tags(path: Path, md: Optional[TrackMetadata], cover: Optional[tuple[bytes, int, int]],
               lyrics: Optional[str], plain: Optional[str]) -> None:
    """Etiqueta según la extensión (.opus, .flac, .m4a, .mp3). Nunca toca el audio."""
    ext = path.suffix.lower() if path.suffix.lower() != ".tmp" else Path(path.stem).suffix.lower()
    if ext == ".opus":
        write_opus_tags(path, md, cover, lyrics, plain)
    elif ext == ".flac":
        write_flac_tags(path, md, cover, lyrics, plain)
    elif ext == ".m4a":
        write_m4a_tags(path, md, cover[0] if cover else None, lyrics)
    elif ext == ".mp3":
        write_mp3_tags(path, md, cover[0] if cover else None, lyrics, plain)
    else:
        raise ValueError(f"Formato no soportado para etiquetas: {ext}")


def set_lyrics(path: Path, synced: str, plain: str) -> None:
    """Añade/cambia solo la letra de un archivo ya etiquetado (sin tocar el resto)."""
    ext = Path(path.stem).suffix.lower() if path.suffix.lower() == ".tmp" else path.suffix.lower()
    text = synced or plain
    if ext in (".opus", ".flac"):
        from mutagen.flac import FLAC
        a = OggOpus(str(path)) if ext == ".opus" else FLAC(str(path))
        a["LYRICS"] = [text]
        if synced:
            a["UNSYNCEDLYRICS"] = [plain]
        a.save()
    elif ext == ".m4a":
        m = MP4(str(path))
        m.tags["\xa9lyr"] = [text]
        m.save()
    elif ext == ".mp3":
        from mutagen.id3 import ID3, SYLT, USLT
        t = ID3(str(path))
        t.delall("USLT")
        t.delall("SYLT")
        if synced and _lrc_to_sylt(synced):
            t.add(SYLT(encoding=3, lang="eng", format=2, type=1, desc="", text=_lrc_to_sylt(synced)))
        t.add(USLT(encoding=3, lang="eng", desc="", text=plain or text))
        t.save(str(path), v2_version=3)
