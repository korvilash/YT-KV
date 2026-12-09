"""Identificación musical: contrasta YouTube Music con MusicBrainz (y Discogs) y puntúa la confianza.

Principio: la precisión está por encima de la automatización. Si hay discrepancias o varias
canciones candidatas, NO se completan los metadatos y se ofrecen los candidatos al usuario.
"""
from __future__ import annotations

import logging
from typing import Optional

from . import discogs
from .models import Candidate, Confidence, Identification, SourceTrack, TrackMetadata
from .musicbrainz import MusicBrainz, credit_featured, credit_names, credit_string
from .textutil import (album_similarity, artist_similarity, detect_flags, duration_score,
                       guess_from_video_title, split_title, title_similarity)

log = logging.getLogger(__name__)

W_TITLE, W_ARTIST, W_DUR, W_ALBUM = 0.35, 0.30, 0.20, 0.15
MIN_CANDIDATE_SCORE = 0.40
SOFT_VERSION_FLAGS = {"radio edit", "extended"}
EXCLUDED_SECONDARY = {"Live", "Remix", "Demo", "Compilation", "DJ-mix", "Mixtape/Street", "Interview",
                      "Spokenword", "Audiobook", "Audio drama", "Bootleg"}


class Claims:
    """Lo que YouTube afirma de la pista (con su grado de fiabilidad)."""

    def __init__(self, src: SourceTrack):
        self.strong = src.music_metadata
        if self.strong:
            self.title = src.yt_track
            self.artists = list(src.yt_artists)
            self.album = src.yt_album
        else:
            artist, title = guess_from_video_title(src.video_title, src.channel)
            self.title, self.artists, self.album = title, ([artist] if artist else []), ""
        self.year = src.yt_release_year
        self.album_tracks = src.playlist_count if src.playlist_index else None
        h1, _ = detect_flags(self.title)
        h2, _ = detect_flags(src.video_title)
        self.hard_flags = h1 | h2


def _record_flags(rec: dict) -> set[str]:
    hard, _ = detect_flags(f"{rec.get('title', '')} {rec.get('disambiguation', '')}")
    rels = rec.get("releases") or []
    if rels:
        def all_sec(t: str) -> bool:
            return all(t in (r.get("release-group", {}).get("secondary-types") or []) for r in rels)
        for sec, flag in (("Live", "live"), ("Remix", "remix"), ("Demo", "demo")):
            if all_sec(sec):
                hard = hard | {flag}
    return hard


def _rel_year(rel: dict) -> Optional[int]:
    d = rel.get("date") or ""
    return int(d[:4]) if d[:4].isdigit() else None


def _best_release(rec: dict, claims: Claims) -> tuple[Optional[dict], float]:
    """Elige el lanzamiento que mejor encaja con el álbum declarado. (None, 0) si no hay claim."""
    rels = rec.get("releases") or []
    if not claims.album or not rels:
        return None, 0.0
    scored = []
    for r in rels:
        sim = max(album_similarity(claims.album, r.get("title", "")),
                  album_similarity(claims.album, r.get("release-group", {}).get("title", "")))
        sec = r.get("release-group", {}).get("secondary-types") or []
        pen = 0.0 if not ({"Live", "Remix", "Demo"} & set(sec)) else 0.1
        scored.append((sim - pen, r))
    best_sim = max(s for s, _ in scored)
    if best_sim < 0.85:
        return None, max(best_sim, 0.0)
    top = [r for s, r in scored if s >= best_sim - 1e-9]

    def key(r: dict):
        official = 0 if r.get("status") == "Official" else 1
        y = _rel_year(r)
        year_miss = 0 if (claims.year and y == claims.year) else 1
        tc = r.get("track-count") or 0
        tc_miss = 0 if (claims.album_tracks and tc == claims.album_tracks) else 1
        return (official, year_miss, tc_miss, y or 9999, r.get("date") or "9999")
    top.sort(key=key)
    return top[0], best_sim


def _unique_album_release(rec: dict, claims: Claims) -> Optional[dict]:
    """Sin álbum declarado: solo si la grabación pertenece a UN único álbum de estudio oficial."""
    rels = [r for r in rec.get("releases") or []
            if r.get("status") == "Official"
            and r.get("release-group", {}).get("primary-type") == "Album"
            and not (set(r.get("release-group", {}).get("secondary-types") or []) & EXCLUDED_SECONDARY)]
    if len({r["release-group"]["id"] for r in rels}) != 1:
        return None
    rels.sort(key=lambda r: (0 if (claims.year and _rel_year(r) == claims.year) else 1,
                             _rel_year(r) or 9999, r.get("date") or "9999"))
    return rels[0]


def _candidate_metadata(rec: dict, rel: Optional[dict]) -> TrackMetadata:
    ac = rec.get("artist-credit") or []
    artists, featured = credit_featured(ac)
    hard, _ = detect_flags(f"{rec.get('title', '')} {rec.get('disambiguation', '')}")
    md = TrackMetadata(
        title=rec.get("title", ""), artist=credit_string(ac), artists=artists, featured=featured,
        mbid_recording=rec.get("id", ""),
        mbid_artists=[c.get("artist", {}).get("id", "") for c in ac if c.get("artist")],
        isrc=(rec.get("isrcs") or [""])[0],
        version=", ".join(sorted(hard)),
    )
    if rel:
        rg = rel.get("release-group", {})
        md.album = rel.get("title", "")
        md.mbid_release = rel.get("id", "")
        md.mbid_release_group = rg.get("id", "")
        md.release_status = rel.get("status", "")
        md.date = rel.get("date", "") or ""
        md.year = _rel_year(rel)
        if rel.get("artist-credit"):
            md.album_artist = credit_string(rel["artist-credit"])
        media = rel.get("media") or []
        if media:
            m = media[0]
            md.disc_no = m.get("position")
            md.track_total = m.get("track-count")
            tr = (m.get("track") or [{}])[0]
            if tr.get("number", "").isdigit():
                md.track_no = int(tr["number"])
            if tr.get("title"):
                md.title = tr["title"]
    return md


def score_recording(rec: dict, claims: Claims, duration: Optional[float]) -> tuple[float, dict]:
    """Puntúa una grabación candidata frente a lo declarado. Devuelve (score, detalle)."""
    mb_artists = credit_names(rec.get("artist-credit"))
    t = title_similarity(claims.title, rec.get("title", "")) if claims.title else 0.0
    a = artist_similarity(claims.artists, mb_artists) if claims.artists else 0.0
    length = rec.get("length")
    d = duration_score(duration, length / 1000 if length else None)
    rel, alb = _best_release(rec, claims)
    # Una duración desconocida NO puede puntuar más que una verificada: valor neutro-bajo
    comps = [(W_TITLE, t), (W_ARTIST, a), (W_DUR, d if d is not None else 0.4)]
    if claims.album:
        comps.append((W_ALBUM, alb))
    score = sum(w * v for w, v in comps) / sum(w for w, _ in comps)
    rec_flags = _record_flags(rec)
    mismatch = rec_flags != claims.hard_flags
    soft_version = False
    if (mismatch and not claims.hard_flags and d is not None and d >= 0.9
            and rec_flags <= SOFT_VERSION_FLAGS):
        # YouTube no declara versión, pero la duración encaja con una edición del mismo tema (p. ej. «Radio edit»).
        # Live, remix, acústica, instrumental, etc. NUNCA se toleran: son otra grabación.
        mismatch, soft_version = False, True
    reasons = [f"título {t:.0%}", f"artista {a:.0%}"]
    if d is not None:
        reasons.append(f"duración {'coincide' if d >= 0.9 else 'difiere'}"
                       f" ({abs((duration or 0) - length / 1000):.1f} s)")
    else:
        reasons.append("duración no verificable")
    if claims.album:
        reasons.append(f"álbum {alb:.0%}" + (f" → «{rel['title']}»" if rel else " (sin coincidencia)"))
    if soft_version:
        score *= 0.85
        reasons.append(f"versión no declarada por YouTube: {', '.join(sorted(rec_flags))} (la duración coincide)")
    if mismatch:
        score *= 0.45
        reasons.append("versión distinta: "
                       f"{', '.join(sorted(rec_flags)) or 'original'} ≠ {', '.join(sorted(claims.hard_flags)) or 'original'}")
    return score, {"t": t, "a": a, "d": d, "alb": alb, "rel": rel, "mismatch": mismatch, "soft_version": soft_version, "reasons": reasons}


def identify(src: SourceTrack, duration: Optional[float], mb: MusicBrainz,
             discogs_token: str = "") -> Identification:
    claims = Claims(src)
    ident = Identification()
    if not claims.title:
        ident.notes.append("No hay título utilizable para buscar.")
        return ident
    core = split_title(claims.title)[0] or claims.title
    try:
        recs = mb.search_recordings(core, claims.artists[0] if claims.artists else "")
    except Exception as e:
        log.warning("MusicBrainz falló: %s", e)
        ident.notes.append(f"MusicBrainz no disponible: {e}")
        recs = []

    scored = []
    for r in recs:
        s, det = score_recording(r, claims, duration)
        scored.append((s, det, r))
    scored.sort(key=lambda x: -x[0])

    cands: list[Candidate] = []
    for s, det, r in scored[:8]:
        if s < MIN_CANDIDATE_SCORE:
            continue
        cands.append(Candidate(metadata=_candidate_metadata(r, det["rel"]).to_dict(), score=round(s, 3),
                               reasons=det["reasons"]))
    # Candidato manual basado en YouTube Music (sin verificar), solo si hay metadatos musicales
    if src.music_metadata and src.yt_track:
        yt_md = TrackMetadata(title=src.yt_track, artist=", ".join(src.yt_artists), artists=list(src.yt_artists),
                              album=src.yt_album, year=src.yt_release_year)
        cands.append(Candidate(metadata=yt_md.to_dict(), score=0.0,
                               reasons=["Metadatos de YouTube Music SIN verificar en MusicBrainz"]))
    ident.candidates = [c.to_dict() for c in cands]
    if not scored:
        ident.notes.append("Sin coincidencias en MusicBrainz.")
        return ident

    top_s, top, top_rec = scored[0]
    # --- ambigüedad entre grabaciones distintas
    ambiguous = False
    for s2, det2, r2 in scored[1:6]:
        if r2["id"] == top_rec["id"]:
            continue
        # Si la mejor no tiene duración verificable y otra encaja en duración, no se puede decidir
        if (top["d"] is None and det2["d"] is not None and det2["d"] >= 0.9 and det2["t"] >= 0.9
                and det2["a"] >= 0.85 and not det2["mismatch"]):
            ambiguous = True
            continue
        if s2 < 0.75:
            continue
        if top_s - s2 < 0.04:
            # La duración verificada de la mejor candidata la distingue de una sin verificar
            if top["d"] is not None and top["d"] >= 0.9 and (det2["d"] is None or det2["d"] < 0.9):
                continue
            # Si el álbum declarado desempata con claridad, no es ambiguo
            if claims.album and top["alb"] >= 0.85 and det2["alb"] < 0.85:
                continue
            ambiguous = True
    ident.notes.append("; ".join(top["reasons"]))

    dur_known = top["d"] is not None
    dur_ok = dur_known and top["d"] >= 0.9
    dur_bad = dur_known and top["d"] < 0.6
    album_ok = bool(top["rel"]) and top["alb"] >= 0.85
    if (not top["mismatch"] and not top["soft_version"] and claims.strong and top["t"] >= 0.9 and top["a"] >= 0.85 and dur_ok
            and album_ok and not ambiguous):
        conf = Confidence.HIGH
    elif (not top["mismatch"] and top["t"] >= 0.8 and top["a"] >= 0.7 and not dur_bad and not ambiguous):
        conf = Confidence.MEDIUM
    else:
        conf = Confidence.LOW
        if ambiguous:
            ident.notes.append("Varias grabaciones candidatas con puntuación similar.")
    ident.confidence = int(conf)

    if conf >= Confidence.MEDIUM:
        rel = top["rel"]
        if rel is None and not claims.album:
            rel = _unique_album_release(top_rec, claims)
            if rel:
                ident.notes.append(f"Álbum inferido: la grabación solo aparece en un álbum de estudio oficial («{rel['title']}»)")
        md = _candidate_metadata(top_rec, rel)
        md = complete_metadata(md, mb, discogs_token)
        if not md.album and claims.strong and claims.album:
            # MusicBrainz no tiene el lanzamiento: se usa el álbum que declara YouTube Music (datos del sello)
            md.album = claims.album
            md.year = md.year or claims.year
            ident.notes.append("Álbum tomado de YouTube Music (no verificado en MusicBrainz)")
        ident.chosen = Candidate(metadata=md.to_dict(), score=round(top_s, 3), reasons=top["reasons"]).to_dict()
    return ident


def complete_metadata(md: TrackMetadata, mb: MusicBrainz, discogs_token: str = "") -> TrackMetadata:
    """Completa número de pista, disco, géneros, sello... consultando el lanzamiento verificado."""
    if md.mbid_release and md.mbid_recording:
        try:
            rel = mb.release(md.mbid_release)
            found = None
            for m in rel.get("media", []):
                for tr in m.get("tracks", []):
                    if tr.get("recording", {}).get("id") == md.mbid_recording:
                        found = (m, tr)
                        break
                if found:
                    break
            if found:
                m, tr = found
                md.title = tr.get("title") or md.title
                md.track_no = tr.get("position") or md.track_no
                md.track_total = m.get("track-count") or md.track_total
                md.disc_no = m.get("position") or md.disc_no
                md.disc_total = len(rel.get("media", [])) or None
                md.mbid_track = tr.get("id", "")
                if tr.get("artist-credit"):
                    md.artist = credit_string(tr["artist-credit"])
                    md.artists, md.featured = credit_featured(tr["artist-credit"])
                    md.mbid_artists = [c["artist"]["id"] for c in tr["artist-credit"] if c.get("artist")]
                rec = tr.get("recording", {})
                if rec.get("isrcs"):
                    md.isrc = md.isrc or rec["isrcs"][0]
            md.album = rel.get("title", md.album)
            md.date = rel.get("date", md.date) or md.date
            if md.date[:4].isdigit():
                md.year = int(md.date[:4])
            ac = rel.get("artist-credit")
            if ac:
                md.album_artist = credit_string(ac)
                md.mbid_album_artists = [c["artist"]["id"] for c in ac if c.get("artist")]
            li = rel.get("label-info") or []
            if li and li[0].get("label"):
                md.label = li[0]["label"].get("name", "")
            gen = (rel.get("release-group", {}).get("genres") or []) or (rel.get("genres") or [])
            gen = sorted(gen, key=lambda g: -g.get("count", 0))
            md.genres = [g["name"] for g in gen if g.get("count", 1) > 0][:3]
            md.release_status = rel.get("status", md.release_status)
        except Exception as e:
            log.warning("No se pudo completar el lanzamiento %s: %s", md.mbid_release, e)
    if not md.genres and discogs_token and md.album:
        md.genres = discogs.genres_for(discogs_token, md.album_artist or md.artist, md.album, md.year)
    return md
