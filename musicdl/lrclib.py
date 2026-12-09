"""Búsqueda y validación estricta de letras en LRCLIB (https://lrclib.net).

Nunca se acepta «el primer resultado»: cada candidato se puntúa por título, artista, duración,
versión y álbum, y las letras sincronizadas se comprueban contra la duración real del audio.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from . import http
from .models import Confidence, LyricsDecision, LyricsResult
from .textutil import (album_similarity, artist_similarity, detect_flags, duration_score, normalize,
                       ratio, split_title, title_similarity)

log = logging.getLogger(__name__)
BASE = "https://lrclib.net/api"
_TS = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")


# ---------------------------------------------------------------- LRC
def parse_lrc(text: str) -> list[tuple[float, str]]:
    out = []
    for line in (text or "").splitlines():
        stamps = list(_TS.finditer(line))
        if not stamps:
            continue
        content = line[stamps[-1].end():].strip()
        for m in stamps:
            frac = m.group(3) or "0"
            sec = int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))
            out.append((sec, content))
    return sorted(out, key=lambda x: x[0])


def lrc_is_sane(text: str, duration: Optional[float]) -> tuple[bool, str]:
    lines = parse_lrc(text)
    if len(lines) < 3:
        return False, "LRC con muy pocas líneas sincronizadas"
    if duration and lines[-1][0] > duration + 4:
        return False, f"la última marca ({lines[-1][0]:.0f} s) excede la duración del audio ({duration:.0f} s)"
    return True, ""


def plain_from_lrc(text: str) -> str:
    return "\n".join(c for _, c in parse_lrc(text))


# ---------------------------------------------------------------- cliente
class LRCLib:
    def search(self, title: str, artist: str, album: str = "") -> list[dict]:
        res: dict[int, dict] = {}
        queries = [{"track_name": title, "artist_name": artist}]
        if album:
            queries.append({"track_name": title, "artist_name": artist, "album_name": album})
        for q in queries:
            try:
                r = http.get(f"{BASE}/search", params=q, min_interval=0.3, key="lrclib")
                if r.status_code == 200:
                    for x in r.json():
                        res[x["id"]] = x
            except Exception as e:
                log.warning("LRCLIB search: %s", e)
        if not res:
            try:
                r = http.get(f"{BASE}/search", params={"q": f"{artist} {title}".strip()}, min_interval=0.3, key="lrclib")
                if r.status_code == 200:
                    for x in r.json():
                        res[x["id"]] = x
            except Exception as e:
                log.warning("LRCLIB q: %s", e)
        return list(res.values())

    def get_exact(self, title: str, artist: str, album: str, duration: Optional[float]) -> Optional[dict]:
        if not duration:
            return None
        p = {"track_name": title, "artist_name": artist, "duration": int(round(duration))}
        if album:
            p["album_name"] = album
        try:
            r = http.get(f"{BASE}/get", params=p, min_interval=0.3, key="lrclib")
            if r.status_code == 200:
                return r.json()
        except Exception as e:
            log.warning("LRCLIB get: %s", e)
        return None


# ---------------------------------------------------------------- puntuación
def _to_result(x: dict) -> LyricsResult:
    return LyricsResult(id=x.get("id", 0), title=x.get("trackName") or x.get("name") or "",
                        artist=x.get("artistName") or "", album=x.get("albumName") or "",
                        duration=x.get("duration"), synced=x.get("syncedLyrics") or "",
                        plain=x.get("plainLyrics") or "", instrumental=bool(x.get("instrumental")))


def score_result(r: LyricsResult, title: str, artists: list[str], album: str, duration: Optional[float],
                 want_flags: set[str]) -> tuple[Confidence, float, list[str]]:
    t = title_similarity(title, r.title)
    a = artist_similarity(artists, r.artist)
    d = duration_score(duration, r.duration)
    flags_r, _ = detect_flags(f"{r.title} {r.album}" if r.title else r.album)
    # Los flags del álbum solo cuentan para 'live' (p. ej. "MTV Unplugged")
    flags_r = {f for f in flags_r if f in detect_flags(r.title)[0] or f == "live"}
    mismatch = flags_r != want_flags
    reasons = [f"título {t:.0%}", f"artista {a:.0%}"]
    reasons.append(f"duración {abs((duration or 0) - (r.duration or 0)):.1f} s de diferencia" if d is not None
                   else "duración desconocida")
    alb = album_similarity(album, r.album) if album and r.album else None
    if alb is not None:
        reasons.append(f"álbum {alb:.0%}")
    if mismatch:
        reasons.append(f"versión distinta ({', '.join(sorted(flags_r)) or 'original'})")
    score = 0.35 * t + 0.30 * a + 0.30 * (d if d is not None else 0.0) + 0.05 * (alb or 0.0)
    if mismatch:
        score *= 0.4

    sane_note = ""
    if r.synced:
        ok, why = lrc_is_sane(r.synced, duration)
        if not ok:
            sane_note = f"LRC descartado: {why}"
            r.synced = ""
            score -= 0.08
            reasons.append(sane_note)
    if not r.synced and not r.plain and not r.instrumental:
        return Confidence.LOW, 0.0, reasons + ["sin letra"]

    if mismatch or d is None:
        conf = Confidence.LOW
    elif t >= 0.92 and a >= 0.9 and d >= 0.9:
        conf = Confidence.HIGH
    elif t >= 0.85 and a >= 0.8 and d >= 0.6:
        conf = Confidence.MEDIUM
    else:
        conf = Confidence.LOW
    return conf, score, reasons


def _text_of(r: LyricsResult) -> str:
    return normalize(r.plain or plain_from_lrc(r.synced))


def lyrics_similarity(a: str, b: str) -> float:
    """Coeficiente de solapamiento de bigramas de palabras.

    Insensible a estribillos repetidos o no; dos canciones distintas con el mismo título puntúan ~0.
    """
    def bigrams(t: str) -> set[str]:
        w = t.split()
        return {f"{w[i]} {w[i + 1]}" for i in range(len(w) - 1)}
    A, B = bigrams(a), bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def decide(results: list[dict], title: str, artists: list[str], album: str, duration: Optional[float],
           min_conf: Confidence = Confidence.HIGH, prefer_synced: bool = True,
           video_title: str = "") -> LyricsDecision:
    dec = LyricsDecision()
    want_flags = detect_flags(title)[0] | detect_flags(video_title)[0]
    scored: list[tuple[Confidence, float, LyricsResult]] = []
    for x in results:
        r = _to_result(x)
        conf, s, reasons = score_result(r, title, artists, album, duration, want_flags)
        r.score, r.reasons = round(s, 3), reasons
        scored.append((conf, s, r))
    scored.sort(key=lambda z: (-int(z[0]), -z[1]))
    dec.candidates = [r.to_dict() for c, s, r in scored if s > 0.5][:10]
    eligible = [z for z in scored if z[0] >= min_conf and (z[2].synced or z[2].plain or z[2].instrumental)]
    if not eligible:
        dec.status = "review" if any(c >= Confidence.MEDIUM for c, _, _ in scored) else "none"
        dec.notes.append("Ninguna coincidencia alcanza la confianza mínima." if scored else "Sin resultados en LRCLIB.")
        return dec

    top_conf, top_s, top = eligible[0]
    top_text = _text_of(top)
    group = [z for z in eligible if z is eligible[0] or not top_text or not _text_of(z[2])
             or lyrics_similarity(top_text, _text_of(z[2])) >= 0.75]
    outsiders = [z for z in eligible if z not in group and top_s - z[1] < 0.03]
    consensus = bool(outsiders)
    if consensus:
        # Varias transcripciones distintas igual de fiables en metadatos: se elige la que mejor coincide
        # con las demás (la más "central"); a igualdad, la de duración más cercana.
        group = list(eligible)
        dec.notes.append("Varias letras distintas con puntuación similar: se eligió la de mayor coincidencia con las demás.")

    texts = {z[2].id: _text_of(z[2]) for z in group}

    def agreement(z) -> float:
        others = [lyrics_similarity(texts[z[2].id], texts[o[2].id]) for o in group if o is not z]
        return sum(others) / len(others) if others else 1.0

    def pick_key(z):
        conf, s, r = z
        d = duration_score(duration, r.duration) or 0
        gap = abs((duration or 0) - (r.duration or 0))
        if consensus:
            return (bool(r.synced) if prefer_synced else 0, int(conf), round(agreement(z), 3), d, -gap, s)
        return (bool(r.synced) if prefer_synced else 0, int(conf), d, -gap, s)
    best = max(group, key=pick_key)
    conf, s, r = best
    dec.confidence, dec.chosen = int(conf), r.to_dict()
    if r.instrumental and not (r.synced or r.plain):
        dec.status = "instrumental"
    elif r.synced and prefer_synced:
        dec.status = "synced"
    elif r.plain or r.synced:
        dec.status = "plain" if r.plain else "synced"
    return dec


def find_lyrics(client: LRCLib, title: str, artists: list[str], album: str, duration: Optional[float],
                min_conf: Confidence, prefer_synced: bool, video_title: str = "") -> LyricsDecision:
    core = split_title(title)[0] or title
    artist = artists[0] if artists else ""
    results = client.search(core, artist, album)
    exact = client.get_exact(core, artist, album, duration)
    if exact and all(x["id"] != exact["id"] for x in results):
        results.append(exact)
    return decide(results, title, artists, album, duration, min_conf, prefer_synced, video_title)
