"""Cliente HTTP compartido: User-Agent genérico, reintentos y límite de ritmo por host."""
from __future__ import annotations

import threading
import time
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__

_lock = threading.Lock()
_last: dict[str, float] = {}
_contact = ""


def set_contact(contact: str) -> None:
    global _contact
    _contact = (contact or "").strip()


def user_agent() -> str:
    ua = f"MusicDownloader/{__version__}"
    return f"{ua} ( {_contact} )" if _contact else ua


def make_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=3, backoff_factor=1.0, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET", "HEAD"), respect_retry_after_header=True)
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    return s


_session = make_session()


def get(url: str, *, min_interval: float = 0.0, key: Optional[str] = None, timeout: float = 20,
        **kw) -> requests.Response:
    """GET con un intervalo mínimo entre peticiones al mismo `key` (host por defecto)."""
    if min_interval:
        k = key or url.split("/")[2]
        with _lock:
            wait = _last.get(k, 0.0) + min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last[k] = time.monotonic()
    headers = {"User-Agent": user_agent(), **kw.pop("headers", {})}
    return _session.get(url, headers=headers, timeout=timeout, **kw)
