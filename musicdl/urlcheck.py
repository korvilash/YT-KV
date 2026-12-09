"""Validación estricta de URL: solo YouTube / YouTube Music, esquema https."""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

ALLOWED_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be",
}


class InvalidURL(ValueError):
    pass


def validate_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise InvalidURL("Introduce una URL.")
    if " " in raw or "\n" in raw:
        raise InvalidURL("La URL no es válida.")
    if "://" not in raw:
        raw = "https://" + raw
    u = urlparse(raw)
    if u.scheme not in ("http", "https"):
        raise InvalidURL("Solo se admiten URL http(s).")
    host = (u.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise InvalidURL("Solo se admiten URL de YouTube y YouTube Music.")
    q = parse_qs(u.query)
    path = u.path
    ok = (
        (host == "youtu.be" and len(path) > 1)
        or path.startswith(("/watch", "/shorts/", "/playlist", "/browse/", "/channel/", "/embed/"))
    )
    if not ok:
        raise InvalidURL("La URL no apunta a una canción, álbum o playlist.")
    if path.startswith("/watch") and "v" not in q:
        raise InvalidURL("Falta el identificador del vídeo en la URL.")
    if path.startswith("/playlist") and "list" not in q:
        raise InvalidURL("Falta el identificador de la lista en la URL.")
    return u.geturl()


def is_playlist_url(url: str) -> bool:
    u = urlparse(url)
    q = parse_qs(u.query)
    if u.path.startswith(("/playlist", "/browse/")):
        return True
    return "list" in q and "v" not in q


def normalize_for_single(url: str) -> str:
    """Si es un /watch con lista, descarta el parámetro list (se trata como canción)."""
    u = urlparse(url)
    q = parse_qs(u.query)
    if u.path.startswith("/watch") and "v" in q:
        return f"https://{u.hostname}/watch?v={q['v'][0]}"
    return url
