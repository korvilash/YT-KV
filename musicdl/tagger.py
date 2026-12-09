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
    if source_url:
        audio["COMMENT"] = [f"Fuente: {source_url}"]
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
