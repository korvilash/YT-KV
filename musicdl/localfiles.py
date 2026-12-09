"""Etiquetado de archivos de audio que ya están en el ordenador.

Los metadatos salen SOLO del enlace de YouTube Music que aporta el usuario (álbum, EP o canción). El audio
no se toca: las etiquetas se escriben en una copia temporal, se comprueba que los paquetes de audio son
idénticos (huella MD5) y solo entonces se sustituye el original.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import coverart, lrclib, organizer, probe, tagger, ytdlp_service
from .models import Confidence, LyricsResult, SourceTrack, TrackMetadata
from .textutil import duration_score, ratio, split_title
from .urlcheck import is_playlist_url, validate_url

log = logging.getLogger(__name__)

SUPPORTED = (".opus", ".flac", ".m4a", ".mp3")
MATCH_MIN = 0.55          # por debajo se deja sin asignar (el usuario decide)
MATCH_SURE = 0.85


# ======================================================================= release de YouTube Music
@dataclass
class ReleaseTrack:
    md: TrackMetadata
    duration: Optional[float] = None
    url: str = ""
    video_title: str = ""
    art_url: str = ""
    video_id: str = ""
    art_track: bool = False         # subida autogenerada (la portada va cuadrada dentro del fotograma)


@dataclass
class Release:
    kind: str = "video"                 # video | album | playlist
    title: str = ""
    artist: str = ""
    year: Optional[int] = None
    art_url: str = ""
    url: str = ""
    tracks: list = field(default_factory=list)      # list[ReleaseTrack]
    thumb: str = ""                 # miniatura de reserva para mostrar si no hay portada cuadrada


def _md_from_source(s: SourceTrack, album: str, total: Optional[int], idx: Optional[int],
                    album_artist: str = "") -> TrackMetadata:
    title = s.yt_track or s.video_title
    artists = list(s.yt_artists) or ([s.channel] if s.channel else [])
    tno = int(s.yt_track_number) if s.yt_track_number else idx
    alb = s.yt_album or album
    return TrackMetadata(title=title, artist=", ".join(artists), artists=artists, album=alb,
                         album_artist=album_artist or (artists[0] if alb and artists else ""),
                         year=s.yt_release_year, track_no=tno, track_total=total if tno else None)


def load_release(url: str, progress: Optional[Callable[[int, int], None]] = None,
                 cancelled: Callable[[], bool] = lambda: False) -> Release:
    """Lee un enlace de YouTube Music (álbum, EP, playlist o canción) SIN descargar audio."""
    url = validate_url(url)
    if not is_playlist_url(url):
        full, _ = ytdlp_service.fetch_track(url)
        if not full.music_metadata:
            raise ValueError("Ese enlace no tiene metadatos de YouTube Music. Usa el enlace de la canción o del álbum en YouTube Music.")
        md = _md_from_source(full, "", None, None)
        tr_ = ReleaseTrack(md, full.duration, full.url, full.video_title, full.album_art_url, full.video_id, full.auto_generated)
        return Release("video", md.title, md.artist, md.year, full.album_art_url, url, [tr_],
                       thumb=full.thumbnail)

    res = ytdlp_service.analyze(url)
    entries = [SourceTrack.from_dict(e) for e in res.entries]
    total = len(entries)
    done = 0

    def one(s: SourceTrack) -> SourceTrack:
        nonlocal done
        if cancelled():
            return s
        try:
            full, _ = ytdlp_service.fetch_track(s.url)
            full.playlist_index, full.playlist_count = s.playlist_index, s.playlist_count
            if s.yt_album and not full.yt_album:
                full.yt_album = s.yt_album
            if s.album_art_url and not full.album_art_url:
                full.album_art_url = s.album_art_url
            out = full
        except Exception as e:  # noqa: BLE001
            log.warning("No se pudo leer la pista %s: %s", s.url, e)
            out = s
        done += 1
        if progress:
            progress(done, total)
        return out

    with ThreadPoolExecutor(max_workers=4) as ex:
        fulls = list(ex.map(one, entries))
    if cancelled():
        raise ytdlp_service.Cancelled()

    album = res.title if res.kind == "album" else ""
    # artista del álbum: el más frecuente entre los primeros artistas de las pistas
    firsts = [s.yt_artists[0] for s in fulls if s.yt_artists]
    album_artist = max(set(firsts), key=firsts.count) if firsts else ""
    tracks: list[ReleaseTrack] = []
    for i, s in enumerate(fulls, 1):
        md = _md_from_source(s, album, total, s.playlist_index or i, album_artist if album else "")
        if res.kind != "album":
            md.track_no = md.track_no if s.yt_track_number else None
            md.track_total = None
        tracks.append(ReleaseTrack(md, s.duration, s.url, s.video_title, s.album_art_url, s.video_id, s.auto_generated))
    art = res.thumbnail or next((t.art_url for t in tracks if t.art_url), "")
    year = res.year or next((t.md.year for t in tracks if t.md.year), None)
    return Release(res.kind, res.title or album, album_artist or res.uploader, year, art, url, tracks,
                   thumb=res.thumbnail or next((s.thumbnail for s in fulls if s.thumbnail), ""))


def resolve_cover(rel: Release) -> Optional[coverart.Cover]:
    """Carátula del lanzamiento: portada de álbum de YouTube Music; si no hay, la de las pistas autogeneradas."""
    cands = [rel.art_url] + [t.art_url for t in rel.tracks if t.art_url and t.art_url != rel.art_url][:3]
    for u in cands:
        c = coverart.fetch_ytm_cover(u) if u else None
        if c:
            return c
    for u in [rel.art_url] if rel.art_url else []:           # miniatura de la lista: fotograma con portada centrada
        c = coverart.fetch_art_track_cover(image_url=u)
        if c:
            return c
    for t in rel.tracks[:4]:
        if t.video_id:
            c = coverart.fetch_art_track_cover(t.video_id)
            if c:
                return c
    return None


# ======================================================================= emparejado archivo <-> pista
_LEAD_NUM = re.compile(r"^\s*(?:\(?\d{1,3}\)?\s*[-._)\]]+\s*|\d{1,3}\s+)")
_JUNK = re.compile(r"\b(official|audio|video|lyrics?|letra|oficial|hd|hq|remaster(?:ed)?)\b", re.I)


def clean_stem(name: str, artists: list[str] | None = None) -> str:
    s = Path(name).stem if Path(name).suffix.lower() in SUPPORTED else name
    s = s.replace("_", " ")
    s = _LEAD_NUM.sub("", s)
    s = _JUNK.sub("", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -–—.")
    for a in artists or []:
        if a and s.lower().startswith(a.lower() + " "):
            rest = s[len(a):].lstrip(" -–—:")
            if rest:
                s = rest
                break
    return s


def leading_number(name: str) -> Optional[int]:
    m = re.match(r"^\s*\(?(\d{1,3})\)?\s*(?:[-._)\]]|\s)", Path(name).stem)
    return int(m.group(1)) if m else None


def score_pair(path: Path, file_dur: Optional[float], t: ReleaseTrack) -> float:
    arts = list(t.md.artists)
    stem = clean_stem(path.name, arts)
    best = max(ratio(split_title(stem)[0], split_title(t.md.title)[0]),
               ratio(stem, t.md.title),
               ratio(split_title(clean_stem(path.name))[0], split_title(t.md.title)[0]))
    # Un nombre que contiene el título completo (o al revés) es una pista fuerte
    a, b = stem.lower(), t.md.title.lower()
    if len(b) >= 4 and (b in a or (len(a) >= 4 and a in b)):
        best = max(best, 0.8)
    d = duration_score(file_dur, t.duration)
    if d is not None:
        if d == 0.0:
            best *= 0.6
        elif d >= 0.9:
            best = min(1.0, best + 0.08)
    n = leading_number(path.name)
    if n and t.md.track_no == n and best >= 0.35:
        best = min(1.0, best + 0.1)
    return best


@dataclass
class Match:
    path: Path
    track: Optional[int]        # índice en release.tracks (None = sin asignar)
    score: float = 0.0
    duration: Optional[float] = None


def match_files(paths: list[Path], release: Release, durations: Optional[dict] = None) -> list[Match]:
    """Asignación uno a uno archivo→pista por parecido del nombre (+ duración), de mayor a menor confianza."""
    durations = durations or {}
    pairs = []
    for fi, p in enumerate(paths):
        for ti, t in enumerate(release.tracks):
            pairs.append((score_pair(p, durations.get(p), t), fi, ti))
    pairs.sort(key=lambda x: -x[0])
    used_f: set[int] = set()
    used_t: set[int] = set()
    out: dict[int, Match] = {}
    for s, fi, ti in pairs:
        if s < MATCH_MIN:
            break
        if fi in used_f or ti in used_t:
            continue
        used_f.add(fi)
        used_t.add(ti)
        out[fi] = Match(paths[fi], ti, s, durations.get(paths[fi]))
    # Un solo archivo y una sola pista: se asignan (lo ha indicado el propio usuario)
    if len(paths) == 1 and len(release.tracks) == 1 and 0 not in out:
        out[0] = Match(paths[0], 0, 0.5, durations.get(paths[0]))
    return [out.get(i, Match(p, None, 0.0, durations.get(p))) for i, p in enumerate(paths)]


def expand_paths(items: list[str]) -> list[Path]:
    """Archivos de audio soportados, también dentro de carpetas soltadas. Sin duplicados, orden natural."""
    seen, out = set(), []
    for it in items:
        p = Path(it)
        files = [p] if p.is_file() else sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else []
        for f in files:
            if f.suffix.lower() in SUPPORTED and f.resolve() not in seen:
                seen.add(f.resolve())
                out.append(f)
    out.sort(key=lambda f: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", f.name)])
    return out


# ======================================================================= lectura de extras existentes
def existing_extras(path: Path) -> tuple[Optional[tuple[bytes, int, int]], str, str]:
    """(carátula, letra, letra_plana) incrustadas en el archivo, para no perderlas si no hay nuevas."""
    cover, lyrics, plain = None, "", ""
    try:
        ext = path.suffix.lower()
        if ext in (".opus", ".flac"):
            import base64
            from mutagen.flac import FLAC, Picture
            from mutagen.oggopus import OggOpus
            a = OggOpus(str(path)) if ext == ".opus" else FLAC(str(path))
            t = a.tags or {}
            lyrics = (t.get("LYRICS") or t.get("lyrics") or [""])[0]
            plain = (t.get("UNSYNCEDLYRICS") or t.get("unsyncedlyrics") or [""])[0]
            pics = []
            if ext == ".flac":
                pics = list(a.pictures)
            else:
                for b in t.get("METADATA_BLOCK_PICTURE", []):
                    try:
                        pics.append(Picture(base64.b64decode(b)))
                    except Exception:
                        pass
            if pics:
                front = next((p for p in pics if p.type == 3), pics[0])
                if front.mime == "image/jpeg":
                    cover = (front.data, front.width, front.height)
        elif ext == ".m4a":
            from mutagen.mp4 import MP4, MP4Cover
            t = MP4(str(path)).tags or {}
            lyrics = (t.get("\xa9lyr") or [""])[0]
            c = (t.get("covr") or [None])[0]
            if c is not None and c.imageformat == MP4Cover.FORMAT_JPEG:
                cover = (bytes(c), 0, 0)
        elif ext == ".mp3":
            from mutagen.id3 import ID3
            t = ID3(str(path))
            u = t.getall("USLT")
            lyrics = u[0].text if u else ""
            ap = t.getall("APIC")
            if ap and ap[0].mime in ("image/jpeg", "image/jpg"):
                cover = (ap[0].data, 0, 0)
    except Exception as e:  # noqa: BLE001
        log.debug("No se pudieron leer extras de %s: %s", path, e)
    if cover and (cover[1] == 0 or cover[2] == 0):
        try:
            import io
            from PIL import Image
            with Image.open(io.BytesIO(cover[0])) as im:
                cover = (cover[0], im.size[0], im.size[1])
        except Exception:
            cover = None
    return cover, lyrics, plain


# ======================================================================= aplicación
@dataclass
class ApplyOptions:
    lyrics: bool = True
    move_to_library: bool = False       # False = el archivo se queda donde está (y con su nombre)


@dataclass
class ApplyResult:
    ok: bool
    message: str = ""
    path: Optional[Path] = None
    lyrics: str = "none"
    cover: str = "none"


def apply_file(svc, path: Path, rt: ReleaseTrack, cover: Optional[coverart.Cover], opts: ApplyOptions) -> ApplyResult:
    cfg = svc.cfg
    if path.suffix.lower() not in SUPPORTED:
        return ApplyResult(False, "Formato no soportado (usa .opus, .flac, .m4a o .mp3).")
    try:
        info = probe.probe(path)
        fp_before = probe.audio_fingerprint(path)
    except Exception as e:  # noqa: BLE001
        return ApplyResult(False, f"No se pudo leer el audio: {e}")
    md = rt.md
    old_cover, old_lyr, old_plain = existing_extras(path)

    # carátula: la de YouTube Music; si no hay, se conserva la que ya tuviera el archivo
    cov_t, cov_status = None, "none"
    if cover:
        cov_t, cov_status = (cover.data, cover.width, cover.height), "ok"
    elif old_cover:
        cov_t, cov_status = old_cover, "kept"

    # letra
    synced, plain, lyr_status = "", "", "none"
    if opts.lyrics:
        try:
            dec = lrclib.find_lyrics(svc.lrc, md.title, md.artists or [md.artist], md.album,
                                     info.duration or rt.duration, Confidence.parse(cfg.min_conf_lyrics),
                                     cfg.prefer_synced, rt.video_title)
            if dec.chosen and dec.status in ("synced", "plain"):
                ch = LyricsResult.from_dict(dec.chosen)
                synced = ch.synced if dec.status == "synced" else ""
                plain = ch.plain or lrclib.plain_from_lrc(ch.synced)
                lyr_status = dec.status
        except Exception as e:  # noqa: BLE001
            log.warning("Letra no disponible para %s: %s", md.title, e)
    if lyr_status == "none" and (old_lyr or old_plain):
        synced = old_lyr if old_lyr and "[" in old_lyr else ""
        plain = old_plain or (old_lyr if not synced else "")
        lyr_status = "kept"
    text = synced or plain

    # destino
    final = path
    if opts.move_to_library:
        stub = SourceTrack(video_title=md.title)
        final = organizer.target_path(Path(cfg.output_dir), cfg.folder_template, cfg.file_template, md, stub,
                                      path.suffix.lower())
        if final.resolve() != path.resolve():
            nf = organizer.resolve_conflict(final, cfg.on_conflict)
            if nf is None:
                return ApplyResult(False, f"Ya existe: {final}")
            final = nf
        final.parent.mkdir(parents=True, exist_ok=True)

    tmp = final.with_name(final.name + ".tmp")
    try:
        shutil.copy2(path, tmp)
        tagger.write_tags(tmp, md, cov_t, text or None, plain if (synced and text) else None)
        if probe.audio_fingerprint(tmp) != fp_before:
            raise RuntimeError("El etiquetado habría alterado el audio; no se ha modificado el archivo.")
        os.replace(tmp, final)
    except Exception as e:  # noqa: BLE001
        return ApplyResult(False, str(e))
    finally:
        tmp.unlink(missing_ok=True)
    if final.resolve() != path.resolve():
        path.unlink(missing_ok=True)
    return ApplyResult(True, "", final, lyr_status, cov_status)


# ======================================================================= solo letras
@dataclass
class BasicTags:
    title: str = ""
    artist: str = ""
    album: str = ""
    has_lyrics: bool = False
    guessed: bool = False       # título/artista deducidos del nombre del archivo (las etiquetas estaban vacías)


def read_basic_tags(path: Path) -> BasicTags:
    from mutagen import File
    bt = BasicTags()
    try:
        f = File(str(path), easy=True)
        t = (f.tags or {}) if f is not None else {}
        bt.title = (t.get("title") or [""])[0].strip()
        bt.artist = (t.get("artist") or t.get("albumartist") or [""])[0].strip()
        bt.album = (t.get("album") or [""])[0].strip()
    except Exception as e:  # noqa: BLE001
        log.debug("Etiquetas ilegibles en %s: %s", path, e)
    _c, lyr, plain = existing_extras(path)
    bt.has_lyrics = bool(lyr or plain)
    if not bt.title or not bt.artist:
        from .textutil import guess_from_video_title
        a, ti = guess_from_video_title(clean_stem(path.name))
        if not bt.title:
            bt.title, bt.guessed = ti or Path(path).stem, True
        if not bt.artist and a:
            bt.artist, bt.guessed = a, True
    return bt


@dataclass
class LyricsOutcome:
    ok: bool
    status: str = "none"        # synced | plain | none | review | instrumental | skipped | error
    message: str = ""


def add_lyrics(svc, path: Path, replace: bool = False) -> LyricsOutcome:
    """Busca la letra en LRCLIB y la incrusta. Solo cambia la letra: el resto de etiquetas y el audio quedan intactos."""
    cfg = svc.cfg
    if path.suffix.lower() not in SUPPORTED:
        return LyricsOutcome(False, "error", "Formato no soportado (usa .opus, .flac, .m4a o .mp3).")
    bt = read_basic_tags(path)
    if bt.has_lyrics and not replace:
        return LyricsOutcome(True, "skipped", "Ya tiene letra")
    if not bt.title:
        return LyricsOutcome(False, "error", "No se pudo deducir el título.")
    try:
        info = probe.probe(path)
        fp_before = probe.audio_fingerprint(path)
    except Exception as e:  # noqa: BLE001
        return LyricsOutcome(False, "error", f"No se pudo leer el audio: {e}")
    try:
        dec = lrclib.find_lyrics(svc.lrc, bt.title, [bt.artist] if bt.artist else [], bt.album, info.duration,
                                 Confidence.parse(cfg.min_conf_lyrics), cfg.prefer_synced, path.stem)
    except Exception as e:  # noqa: BLE001
        return LyricsOutcome(False, "error", f"No se pudo consultar LRCLIB: {e}")
    if dec.status == "instrumental":
        return LyricsOutcome(True, "instrumental", "Instrumental (sin letra)")
    if dec.status == "review":
        return LyricsOutcome(False, "review", "Varias letras posibles y ninguna fiable: no se ha añadido")
    if not dec.chosen or dec.status not in ("synced", "plain"):
        return LyricsOutcome(False, "none", "Sin letra en LRCLIB")
    ch = LyricsResult.from_dict(dec.chosen)
    synced = ch.synced if dec.status == "synced" else ""
    plain = ch.plain or lrclib.plain_from_lrc(ch.synced)
    tmp = path.with_name(path.name + ".tmp")
    try:
        shutil.copy2(path, tmp)
        tagger.set_lyrics(tmp, synced, plain)
        if probe.audio_fingerprint(tmp) != fp_before:
            raise RuntimeError("Habría alterado el audio; no se ha modificado el archivo.")
        os.replace(tmp, path)
    except Exception as e:  # noqa: BLE001
        return LyricsOutcome(False, "error", str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return LyricsOutcome(True, dec.status, "Letra sincronizada (LRC)" if synced else "Letra sin sincronizar")
