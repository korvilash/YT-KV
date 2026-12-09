"""Obtención y verificación de carátulas (Cover Art Archive -> YouTube Music como alternativa)."""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from typing import Optional

from PIL import Image

from . import http
from .models import SourceTrack, TrackMetadata
from .textutil import album_similarity

log = logging.getLogger(__name__)
CAA = "https://coverartarchive.org"
MAX_DIM = 3000
MAX_BYTES = 5 * 1024 * 1024


@dataclass
class Cover:
    data: bytes
    source: str          # caa-release | caa-release-group | ytmusic
    width: int
    height: int
    note: str = ""


@dataclass
class CoverOutcome:
    cover: Optional[Cover]
    status: str          # ok | alt | missing | disabled
    detail: str = ""


def _prepare(raw: bytes) -> tuple[bytes, int, int]:
    """Valida la imagen y la deja en JPEG (si es PNG u otro) con un tamaño razonable."""
    im = Image.open(io.BytesIO(raw))
    im.load()
    w, h = im.size
    if im.format == "JPEG" and max(w, h) <= MAX_DIM and len(raw) <= MAX_BYTES:
        return raw, w, h
    if max(w, h) > MAX_DIM:
        im.thumbnail((MAX_DIM, MAX_DIM), Image.LANCZOS)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95, optimize=True)
    return out.getvalue(), im.size[0], im.size[1]


def _download(url: str) -> Optional[bytes]:
    try:
        r = http.get(url, timeout=40, min_interval=0.2, key=url.split("/")[2])
        if r.status_code == 200 and r.content:
            return r.content
    except Exception as e:
        log.warning("descarga de imagen falló %s: %s", url, e)
    return None


def _caa_front(kind: str, mbid: str) -> Optional[bytes]:
    try:
        r = http.get(f"{CAA}/{kind}/{mbid}", timeout=25, min_interval=0.3, key="caa")
    except Exception as e:
        log.warning("CAA %s: %s", kind, e)
        return None
    if r.status_code != 200:
        return None
    for img in r.json().get("images", []):
        if img.get("front") and img.get("approved", True):
            return _download(img.get("image") or "")
    return None


def _ytm_hires(url: str) -> list[str]:
    big = re.sub(r"=[wsh]\d+.*$", "=w1400-h1400-l100-rj", url)
    return [big, url] if big != url else [url]


def find_cover(md: Optional[TrackMetadata], src: SourceTrack) -> CoverOutcome:
    """Solo devuelve una portada si pertenece con seguridad al lanzamiento identificado."""
    if md is not None:
        for kind, mbid, tag in (("release", md.mbid_release, "caa-release"),
                                ("release-group", md.mbid_release_group, "caa-release-group")):
            if not mbid:
                continue
            raw = _caa_front(kind, mbid)
            if raw:
                try:
                    data, w, h = _prepare(raw)
                except Exception:
                    continue
                if min(w, h) < 200:
                    continue
                note = "" if kind == "release" else "Portada del grupo de lanzamiento (otra edición del mismo álbum)."
                return CoverOutcome(Cover(data, tag, w, h, note), "ok", "Cover Art Archive")

    # Alternativa: carátula de álbum de YouTube Music, solo si el álbum declarado coincide con el identificado
    if src.album_art_url and src.music_metadata:
        album_ok = bool(md is not None and md.album and src.yt_album
                        and album_similarity(md.album, src.yt_album) >= 0.85)
        if album_ok:
            for u in _ytm_hires(src.album_art_url):
                raw = _download(u)
                if not raw:
                    continue
                try:
                    data, w, h = _prepare(raw)
                except Exception:
                    continue
                if min(w, h) >= 500 and abs(w - h) <= 0.03 * max(w, h):
                    return CoverOutcome(Cover(data, "ytmusic", w, h, "Carátula de YouTube Music."), "alt",
                                        "YouTube Music (alternativa)")
    return CoverOutcome(None, "missing", "No se encontró una portada fiable")


def fetch_url_cover(url: str) -> Optional[Cover]:
    raw = _download(url)
    if not raw:
        return None
    data, w, h = _prepare(raw)
    return Cover(data, "manual", w, h)
