"""Discogs (opcional, requiere token personal del usuario): solo corrobora y aporta géneros.

Respeta las condiciones de la API: autenticación con token, ~60 peticiones/min.
"""
from __future__ import annotations

import logging

from . import http
from .textutil import album_similarity, artist_similarity

log = logging.getLogger(__name__)


def genres_for(token: str, artist: str, album: str, year: int | None) -> list[str]:
    """Devuelve géneros/estilos solo si Discogs confirma artista, álbum (y año si se conoce)."""
    if not token or not artist or not album:
        return []
    try:
        r = http.get("https://api.discogs.com/database/search",
                     params={"artist": artist, "release_title": album, "type": "release", "per_page": 8},
                     headers={"Authorization": f"Discogs token={token}"}, min_interval=1.1, key="discogs")
        if r.status_code != 200:
            return []
        for it in r.json().get("results", []):
            title = it.get("title", "")      # "Artista - Álbum"
            if " - " not in title:
                continue
            a, b = title.split(" - ", 1)
            if artist_similarity(artist, a) < 0.9 or album_similarity(album, b) < 0.9:
                continue
            if year and it.get("year") and str(it["year"]).isdigit() and abs(int(it["year"]) - year) > 1:
                continue
            g = list(it.get("genre") or [])
            return g[:3]
    except Exception as e:
        log.warning("Discogs: %s", e)
    return []
