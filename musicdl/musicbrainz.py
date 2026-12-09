"""Cliente mínimo de la API web de MusicBrainz (límite: 1 petición/segundo)."""
from __future__ import annotations

import logging
import threading
from typing import Optional

from . import http

log = logging.getLogger(__name__)
BASE = "https://musicbrainz.org/ws/2"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


class MusicBrainz:
    def __init__(self):
        self._rel_cache: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _get(self, path: str, params: dict) -> dict:
        params = {**params, "fmt": "json"}
        last: Optional[Exception] = None
        for attempt in range(3):
            r = http.get(f"{BASE}/{path}", params=params, min_interval=1.1, key="musicbrainz", timeout=25)
            if r.status_code in (429, 503):
                import time
                time.sleep(2 * (attempt + 1))
                last = RuntimeError(f"MusicBrainz {r.status_code}")
                continue
            r.raise_for_status()
            return r.json()
        raise last or RuntimeError("MusicBrainz no disponible")

    def search_recordings(self, title: str, artist: str = "", limit: int = 25) -> list[dict]:
        q = f'recording:"{_esc(title)}"'
        if artist:
            q += f' AND artist:"{_esc(artist)}"'
        res = self._get("recording", {"query": q, "limit": limit}).get("recordings", [])
        if not res and artist:
            # consulta laxa: términos sueltos
            toks = " ".join(t for t in title.split() if t.isalnum())
            if toks:
                q = f"recording:({toks}) AND artist:({_esc(artist)})"
                res = self._get("recording", {"query": q, "limit": limit}).get("recordings", [])
        return res

    def recording(self, mbid: str) -> dict:
        return self._get(f"recording/{mbid}", {"inc": "artists+isrcs+genres+releases+release-groups"})

    def release(self, mbid: str) -> dict:
        with self._lock:
            if mbid in self._rel_cache:
                return self._rel_cache[mbid]
        d = self._get(f"release/{mbid}", {"inc": "recordings+artist-credits+release-groups+genres+labels+isrcs"})
        with self._lock:
            self._rel_cache[mbid] = d
        return d


def credit_names(ac: list[dict]) -> list[str]:
    return [(c.get("name") or c.get("artist", {}).get("name") or "") for c in ac or []]


def credit_string(ac: list[dict]) -> str:
    return "".join((c.get("name") or c.get("artist", {}).get("name") or "") + (c.get("joinphrase") or "") for c in ac or [])


def credit_featured(ac: list[dict]) -> tuple[list[str], list[str]]:
    """(artistas, invitados) a partir de las frases de unión del crédito."""
    artists, featured = [], []
    guest = False
    for c in ac or []:
        n = c.get("name") or c.get("artist", {}).get("name") or ""
        (featured if guest else artists).append(n)
        jp = (c.get("joinphrase") or "").lower()
        if "feat" in jp or "ft." in jp:
            guest = True
    return artists, featured
