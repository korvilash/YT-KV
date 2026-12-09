"""Análisis y descarga con yt-dlp.

Notas sobre capacidades reales (comprobadas):
  * YouTube ofrece pistas Opus (itags 249/250/251, contenedor WebM) y AAC (140/139).
  * Existen variantes "-drc" (compresión de rango dinámico): NO son el original, se excluyen.
  * Se descarga el flujo Opus tal cual y se remuxea a .opus (Ogg) con `-c copy`: sin recodificar.
"""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Callable, Optional

from . import tools
from .models import AnalysisResult, AudioFormat, SourceTrack
from .textutil import clean_channel_artist, split_artists
from .urlcheck import is_playlist_url, normalize_for_single, validate_url
from .ytdlp_loader import get_ytdlp

log = logging.getLogger(__name__)


class Cancelled(Exception):
    pass


class NoOpusAvailable(Exception):
    def __init__(self, alternatives: list[AudioFormat]):
        super().__init__("No hay pista OPUS disponible para este contenido.")
        self.alternatives = alternatives


def _base_opts() -> dict:
    o: dict = {"quiet": True, "no_warnings": True, "noprogress": True, "socket_timeout": 30,
               "retries": 5, "extractor_retries": 3, "ignoreerrors": False,
               "check_formats": False}
    rt = None
    if tools.deno():
        rt = {"deno": {"path": tools.deno()}}
    else:
        n = shutil.which("node")
        if n:
            rt = {"node": {"path": n}}
    if rt:
        o["js_runtimes"] = rt
    if tools.ffmpeg():
        o["ffmpeg_location"] = str(Path(tools.ffmpeg()).parent)
    return o


# ---------------------------------------------------------------- conversión de info
def _thumb_album_art(info: dict) -> str:
    for t in sorted(info.get("thumbnails") or [], key=lambda t: (t.get("width") or 0), reverse=True):
        u = t.get("url") or ""
        w, h = t.get("width"), t.get("height")
        if "googleusercontent.com" in u or "ggpht.com" in u:
            if not (w and h) or abs(w - h) <= max(2, 0.03 * max(w, h)):
                return u
    return ""


def source_from_info(info: dict, index: Optional[int] = None, count: Optional[int] = None) -> SourceTrack:
    vid = info.get("id", "")
    track = (info.get("track") or "").strip()
    artists = info.get("artists") or []
    if not artists and info.get("artist"):
        artists = split_artists(info["artist"]) if "," in info["artist"] else [info["artist"]]
    artists = [a.strip() for a in artists if a and a.strip()]
    channel = info.get("channel") or info.get("uploader") or ""
    is_topic = channel.endswith("- Topic") or (info.get("uploader") or "").endswith("- Topic")
    music = bool(track and artists)
    if not music and is_topic:
        # Subida automática de YouTube Music sin bloque «Provided to YouTube»: el canal Topic es el artista
        artists = [clean_channel_artist(channel)]
        t = info.get("title") or ""
        pre = artists[0] + " - "
        track = t[len(pre):] if t.lower().startswith(pre.lower()) else t
        music = bool(artists[0] and track)
    ry = info.get("release_year")
    if not ry and info.get("release_date"):
        try:
            ry = int(str(info["release_date"])[:4])
        except ValueError:
            ry = None
    if not ry and is_topic:
        m = re.search(r"Released on:\s*(\d{4})", info.get("description") or "")
        ry = int(m.group(1)) if m else None
    thumb = info.get("thumbnail") or ""
    if not thumb and info.get("thumbnails"):
        thumb = info["thumbnails"][-1].get("url", "")
    return SourceTrack(
        video_id=vid,
        url=info.get("webpage_url") or info.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else ""),
        video_title=info.get("title") or "",
        duration=info.get("duration"),
        channel=clean_channel_artist(channel),
        thumbnail=thumb,
        yt_track=track,
        yt_artists=artists if music else [],
        yt_album=(info.get("album") or "").strip() if music else "",
        yt_release_year=int(ry) if ry else None,
        yt_track_number=info.get("track_number"),
        music_metadata=music,
        album_art_url=_thumb_album_art(info) if music else "",
        auto_generated=bool(music and (is_topic or "Provided to YouTube" in (info.get("description") or ""))),
        playlist_index=index,
        playlist_count=count,
    )


def formats_from_info(info: dict) -> list[AudioFormat]:
    out = []
    for f in info.get("formats") or []:
        if (f.get("vcodec") not in (None, "none")) or f.get("acodec") in (None, "none"):
            continue
        fid = str(f.get("format_id", ""))
        note = (f.get("format_note") or "")
        out.append(AudioFormat(
            format_id=fid, codec=(f.get("acodec") or "").split(".")[0], abr=f.get("abr") or f.get("tbr"),
            asr=f.get("asr"), channels=f.get("audio_channels"), ext=f.get("ext", ""),
            filesize=f.get("filesize") or f.get("filesize_approx"),
            drc=fid.endswith("-drc") or "drc" in note.lower()))
    return out


def pick_opus(formats: list[AudioFormat]) -> Optional[AudioFormat]:
    c = [f for f in formats if f.codec == "opus" and not f.drc]
    return max(c, key=lambda f: (f.abr or 0, f.filesize or 0)) if c else None


def pick_aac(formats: list[AudioFormat]) -> Optional[AudioFormat]:
    c = [f for f in formats if f.codec.startswith("mp4a") and not f.drc]
    return max(c, key=lambda f: (f.abr or 0, f.filesize or 0)) if c else None


def pick_best_any(formats: list[AudioFormat]) -> Optional[AudioFormat]:
    c = [f for f in formats if not f.drc]
    return max(c, key=lambda f: (f.codec == "opus", f.abr or 0)) if c else None


def alternatives(formats: list[AudioFormat]) -> list[AudioFormat]:
    c = [f for f in formats if not f.drc and f.codec != "opus"]
    return sorted(c, key=lambda f: -(f.abr or 0))


# ---------------------------------------------------------------- análisis
def analyze(url: str) -> AnalysisResult:
    url = validate_url(url)
    yt = get_ytdlp()
    if not is_playlist_url(url):
        url = normalize_for_single(url)
        with yt.YoutubeDL({**_base_opts(), "noplaylist": True, "skip_download": True}) as y:
            info = y.extract_info(url, download=False)
        st = source_from_info(info)
        return AnalysisResult(kind="video", title=st.yt_track or st.video_title,
                              uploader=", ".join(st.yt_artists) or st.channel, thumbnail=st.album_art_url or st.thumbnail,
                              year=st.yt_release_year, url=url, entries=[st.to_dict()],
                              formats=[f.to_dict() for f in formats_from_info(info)])

    with yt.YoutubeDL({**_base_opts(), "extract_flat": "in_playlist", "skip_download": True}) as y:
        info = y.extract_info(url, download=False)
    raw = [e for e in (info.get("entries") or []) if e and e.get("id")]
    count = len(raw)
    entries = []
    for i, e in enumerate(raw, 1):
        vid = e["id"]
        thumbs = e.get("thumbnails") or []
        art = ""
        for t in sorted(thumbs, key=lambda t: (t.get("width") or 0), reverse=True):
            if "googleusercontent" in (t.get("url") or ""):
                art = t["url"]
                break
        entries.append(SourceTrack(
            video_id=vid, url=f"https://www.youtube.com/watch?v={vid}", video_title=e.get("title") or "",
            duration=e.get("duration"), channel=clean_channel_artist(e.get("channel") or e.get("uploader") or ""),
            thumbnail=(thumbs[-1]["url"] if thumbs else ""), album_art_url=art,
            playlist_index=i, playlist_count=count))
    title = info.get("title") or ""
    list_id = info.get("id") or ""
    is_music_host = "music.youtube.com" in url
    kind = "album" if (list_id.startswith("OLAK5uy") or title.startswith("Album - ")
                       or (is_music_host and list_id.startswith("MPRE"))) else "playlist"
    if title.startswith("Album - "):
        title = title[len("Album - "):]
    if kind == "album":
        # La lista oficial de álbum de YouTube Music es una fuente fiable del nombre del álbum
        for e in entries:
            e.yt_album = title
    thumb = ""
    for t in sorted(info.get("thumbnails") or [], key=lambda t: (t.get("width") or 0), reverse=True):
        thumb = t.get("url", "")
        break
    res = AnalysisResult(kind=kind, title=title, uploader=info.get("uploader") or info.get("channel") or "",
                         thumbnail=thumb or (entries[0].album_art_url or entries[0].thumbnail if entries else ""),
                         url=url, entries=[e.to_dict() for e in entries])
    return res


def fetch_track(url: str) -> tuple[SourceTrack, list[AudioFormat]]:
    """Extracción completa (formatos + metadatos de YouTube Music) de una pista."""
    yt = get_ytdlp()
    with yt.YoutubeDL({**_base_opts(), "noplaylist": True, "skip_download": True}) as y:
        info = y.extract_info(normalize_for_single(validate_url(url)), download=False)
    return source_from_info(info), formats_from_info(info)


# ---------------------------------------------------------------- descarga
ProgressCB = Callable[[int, Optional[int], Optional[float], Optional[float]], None]


def download_audio(url: str, fmt: AudioFormat, outdir: Path, progress: Optional[ProgressCB] = None,
                   cancelled: Optional[Callable[[], bool]] = None) -> Path:
    """Descarga EXACTAMENTE el formato elegido (sin postprocesado). Reanuda `.part` si existe."""
    yt = get_ytdlp()
    outdir.mkdir(parents=True, exist_ok=True)

    def hook(d):
        if cancelled and cancelled():
            raise yt.utils.DownloadCancelled("cancelado")
        if d.get("status") == "downloading" and progress:
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            progress(d.get("downloaded_bytes") or 0, total, d.get("speed"), d.get("eta"))

    opts = {**_base_opts(), "format": fmt.format_id, "outtmpl": str(outdir / "%(id)s.%(ext)s"),
            "noplaylist": True, "continuedl": True, "overwrites": True, "progress_hooks": [hook],
            "fragment_retries": 10, "concurrent_fragment_downloads": 1}
    try:
        with yt.YoutubeDL(opts) as y:
            info = y.extract_info(normalize_for_single(validate_url(url)), download=True)
            path = Path(y.prepare_filename(info))
    except yt.utils.DownloadCancelled as e:
        raise Cancelled() from e
    if not path.exists():
        cands = list(outdir.glob(f"{info.get('id')}.*"))
        cands = [c for c in cands if c.suffix not in (".part", ".ytdl")]
        if not cands:
            raise RuntimeError("yt-dlp no produjo ningún archivo.")
        path = cands[0]
    return path


def convert_audio(src: Path, dst: Path, target: str) -> Path:
    """Conversión EXPLÍCITA pedida por el usuario (flac / mp3). Es recodificación: no mejora la fuente."""
    ff = tools.ffmpeg()
    if not ff:
        raise RuntimeError("FFmpeg no está disponible.")
    codec = {"flac": ["-c:a", "flac", "-compression_level", "8"],
             "mp3": ["-c:a", "libmp3lame", "-q:a", "0"]}[target]
    tmp = dst.with_name(dst.stem + ".tmp" + dst.suffix)
    r = tools.run([ff, "-y", "-v", "error", "-i", str(src), "-map", "0:a:0", "-vn", *codec, "-map_metadata", "-1",
                   str(tmp)], timeout=1800)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"La conversión a {target} falló: {r.stderr.strip()}")
    tmp.replace(dst)
    return dst


def remux_to_opus(src: Path, dst: Path) -> Path:
    """WebM/Opus -> Ogg/Opus con `-c copy` (sin recodificar; el audio no se toca)."""
    ff = tools.ffmpeg()
    if not ff:
        raise RuntimeError("FFmpeg no está disponible.")
    tmp = dst.with_name(dst.stem + ".tmp.opus")
    r = tools.run([ff, "-y", "-v", "error", "-i", str(src), "-map", "0:a:0", "-vn", "-c:a", "copy",
                   "-map_metadata", "-1", "-f", "opus", str(tmp)], timeout=600)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"El remuxado a .opus falló: {r.stderr.strip()}")
    tmp.replace(dst)
    return dst
