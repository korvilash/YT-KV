"""Pipeline de procesamiento de una pista: descarga, identificación, carátula, letras, etiquetas.

Todo el etiquetado se realiza sobre una copia temporal y se verifica que el audio no ha cambiado
(huella MD5 de los paquetes) antes de colocar el archivo definitivo. Nada se sobrescribe sin autorización.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import coverart, lrclib, organizer, probe, tagger, ytdlp_service
from .config import Settings
from .history import Database
from .identify import complete_metadata, identify
from .models import (AudioFormat, Candidate, Confidence, LyricsDecision, LyricsResult, Phase,
                     SourceTrack, TrackMetadata, TrackOptions)
from .musicbrainz import MusicBrainz
from .paths import work_dir
from .ytdlp_service import Cancelled, NoOpusAvailable

log = logging.getLogger(__name__)


class AudioIntegrityError(RuntimeError):
    pass


@dataclass
class Services:
    cfg: Settings
    db: Database
    mb: MusicBrainz = field(default_factory=MusicBrainz)
    lrc: lrclib.LRCLib = field(default_factory=lrclib.LRCLib)


@dataclass
class TaskContext:
    source: SourceTrack
    options: TrackOptions = field(default_factory=TrackOptions)
    cancelled: Callable[[], bool] = lambda: False
    report: Callable[..., None] = lambda *a, **k: None

    def check(self):
        if self.cancelled():
            raise Cancelled()


@dataclass
class TrackResult:
    phase: Phase
    message: str = ""
    history_id: Optional[int] = None
    file_path: str = ""
    alternatives: list = field(default_factory=list)


# ======================================================================= entrada principal
def process_track(svc: Services, ctx: TaskContext) -> TrackResult:
    cfg, src = svc.cfg, ctx.source
    try:
        if not ctx.options.force:
            h = svc.db.find_by_video(src.video_id)
            if h and h.get("file_path") and Path(h["file_path"]).exists():
                ctx.report(Phase.SKIPPED, "Ya está en la biblioteca: " + h["file_path"])
                return TrackResult(Phase.SKIPPED, "Ya descargada", h["id"], h["file_path"])

        ctx.report(Phase.ANALYZING, "Leyendo formatos de audio…")
        full, formats = ytdlp_service.fetch_track(src.url)
        full.playlist_index, full.playlist_count = src.playlist_index, src.playlist_count
        if src.yt_album and full.music_metadata and not full.yt_album:
            full.yt_album = src.yt_album          # álbum declarado por la lista oficial de YouTube Music
        src = full
        ctx.source = src
        ctx.check()

        target = ctx.options.audio_format or cfg.audio_format
        convert_to = ""
        if target == "m4a":
            fmt = ytdlp_service.pick_aac(formats)
            if not fmt:
                msg = "No existe pista AAC para este contenido."
                ctx.report(Phase.ERROR, msg)
                return TrackResult(Phase.ERROR, msg)
        elif target in ("flac", "mp3"):
            fmt = ytdlp_service.pick_opus(formats) or ytdlp_service.pick_best_any(formats)
            convert_to = target
            if not fmt:
                ctx.report(Phase.ERROR, "No hay audio disponible.")
                return TrackResult(Phase.ERROR, "No hay audio disponible.")
        else:
            fmt = ytdlp_service.pick_opus(formats)
        is_opus = target == "opus" and fmt is not None
        if not fmt:
            alts = ytdlp_service.alternatives(formats)
            if alts and (cfg.alt_format == "original" or ctx.options.allow_alternative):
                fmt = alts[0]
            else:
                msg = "No existe pista OPUS para este contenido."
                if alts:
                    msg += " Formatos alternativos: " + ", ".join(
                        f"{a.codec} {a.abr or 0:.0f} kbps ({a.ext})" for a in alts[:4])
                if cfg.alt_format == "none":
                    alts = []
                ctx.report(Phase.ERROR, msg)
                return TrackResult(Phase.ERROR, msg, alternatives=[a.to_dict() for a in alts])

        wd = work_dir() / (src.video_id or "tmp")
        ctx.report(Phase.DOWNLOADING, f"{fmt.codec} {fmt.abr or 0:.0f} kbps · itag {fmt.format_id}")

        def prog(done, total, speed, eta):
            ctx.report(Phase.DOWNLOADING, downloaded=done, total=total, speed=speed, eta=eta,
                       progress=(done / total) if total else None)

        raw = ytdlp_service.download_audio(src.url, fmt, wd, prog, ctx.cancelled)
        ctx.check()
        if is_opus:
            audio = ytdlp_service.remux_to_opus(raw, wd / f"{src.video_id}.opus")
            raw.unlink(missing_ok=True)
        elif convert_to:
            ctx.report(Phase.DOWNLOADING, f"Convirtiendo a {convert_to.upper()}…", progress=0.97)
            audio = ytdlp_service.convert_audio(raw, wd / f"{src.video_id}.{convert_to}", convert_to)
            raw.unlink(missing_ok=True)
        else:
            audio = raw
        res = finish(svc, ctx, src, audio, fmt, from_work=True)
        shutil.rmtree(wd, ignore_errors=True)
        return res
    except Cancelled:
        ctx.report(Phase.CANCELLED, "Cancelado por el usuario")
        return TrackResult(Phase.CANCELLED, "Cancelado")
    except Exception as e:  # noqa: BLE001
        log.exception("Error procesando %s", src.video_id)
        msg = _friendly(e)
        ctx.report(Phase.ERROR, msg)
        return TrackResult(Phase.ERROR, msg)


def _friendly(e: Exception) -> str:
    s = str(e)
    for junk in ("\x1b[0;31mERROR:\x1b[0m ", "ERROR: "):
        s = s.replace(junk, "")
    return s.strip() or e.__class__.__name__


# ======================================================================= fase común
def finish(svc: Services, ctx: TaskContext, src: SourceTrack, audio: Path, fmt: Optional[AudioFormat],
           from_work: bool, forced: Optional[Candidate] = None, history_id: Optional[int] = None,
           reuse_cover: Optional[tuple[bytes, int, int]] = None, keep_md: Optional[TrackMetadata] = None
           ) -> TrackResult:
    cfg = svc.cfg
    info = probe.probe(audio)
    duration = info.duration or src.duration
    fp_before = probe.audio_fingerprint(audio)

    # ---------------------------------------------------------------- identificación
    ctx.report(Phase.IDENTIFYING, "Contrastando con MusicBrainz…")
    ident = None
    md: Optional[TrackMetadata] = None
    meta_status, confidence = "none", 0
    candidates: list = []
    if forced is not None:
        md = complete_metadata(forced.md(), svc.mb, cfg.discogs_token)
        meta_status, confidence = "ok", int(Confidence.HIGH)
    elif keep_md is not None:
        md, meta_status, confidence = keep_md, "ok", int(Confidence.HIGH)
    else:
        ident = identify(src, duration, svc.mb, cfg.discogs_token)
        candidates = ident.candidates
        confidence = ident.confidence
        need = Confidence.parse(cfg.min_conf_metadata)
        if ident.chosen and ident.conf >= need:
            md = Candidate.from_dict(ident.chosen).md()
            meta_status = "ok" if ident.conf == Confidence.HIGH else "partial"
        elif src.music_metadata and src.yt_track and src.yt_artists:
            # Sin identificación fiable: se usan los datos que YouTube Music declara para esta pista
            # (título, artista, álbum, año). Número de pista: el declarado por YouTube; si el álbum viene de
            # una lista oficial de álbum, la posición en ella; si no, 1 (sencillo).
            if src.yt_track_number:
                tno, ttotal = int(src.yt_track_number), None
            elif src.yt_album and src.playlist_index:
                tno, ttotal = src.playlist_index, src.playlist_count
            else:
                tno, ttotal = 1, 1
            md = TrackMetadata(title=src.yt_track, artist=", ".join(src.yt_artists), artists=list(src.yt_artists),
                               album=src.yt_album, album_artist=src.yt_artists[0] if src.yt_album else "",
                               year=src.yt_release_year, track_no=tno, track_total=ttotal)
            meta_status = "ytm"
        else:
            meta_status = "review" if candidates else "none"
    ctx.check()
    ctx.report(Phase.IDENTIFYING, meta_status=meta_status, confidence=confidence)

    # ---------------------------------------------------------------- carátula
    cover_status, cover = "disabled", None
    if reuse_cover:
        cover = coverart.Cover(*reuse_cover[:1], "existing", reuse_cover[1], reuse_cover[2])
        cover_status = "ok"
    elif cfg.auto_cover:
        ctx.report(Phase.COVER, "Buscando carátula oficial…")
        if md is None:
            cover_status = "missing"
        else:
            out = coverart.find_cover(md, src)
            cover, cover_status = out.cover, out.status
    ctx.check()
    ctx.report(Phase.COVER, cover_status=cover_status)

    # ---------------------------------------------------------------- letras
    lyr_status, lyr_dec = "disabled", LyricsDecision()
    if cfg.auto_lyrics:
        ctx.report(Phase.LYRICS, "Buscando letras en LRCLIB…")
        if md is None:
            lyr_status = "none"
        else:
            lyr_dec = lrclib.find_lyrics(svc.lrc, md.title, md.artists or [md.artist], md.album, duration,
                                         Confidence.parse(cfg.min_conf_lyrics), cfg.prefer_synced, src.video_title)
            lyr_status = lyr_dec.status
    ctx.check()
    ctx.report(Phase.LYRICS, lyrics_status=lyr_status)

    chosen = LyricsResult.from_dict(lyr_dec.chosen) if lyr_dec.chosen else None
    synced = chosen.synced if chosen and lyr_status == "synced" else ""
    plain = (chosen.plain or lrclib.plain_from_lrc(chosen.synced)) if chosen and lyr_status in ("synced", "plain") else ""

    # ---------------------------------------------------------------- destino
    ctx.report(Phase.TAGGING, "Escribiendo etiquetas…")
    root = Path(cfg.output_dir)
    final = organizer.target_path(root, cfg.folder_template, cfg.file_template, md, src, audio.suffix.lower())
    same = final.exists() and final.resolve() == audio.resolve()
    if not same:
        final2 = organizer.resolve_conflict(final, cfg.on_conflict)
        if final2 is None:
            ctx.report(Phase.SKIPPED, f"Ya existe: {final}")
            return TrackResult(Phase.SKIPPED, f"Ya existe: {final}", file_path=str(final))
        final = final2
    final.parent.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- etiquetado verificado
    tmp = final.with_name(final.name + ".tmp")
    shutil.copy2(audio, tmp)
    try:
        cover_t = (cover.data, cover.width, cover.height) if cover else None
        lyr_text = (synced or plain) if cfg.embed_lyrics else ""
        tagger.write_tags(tmp, md, cover_t, lyr_text or None, plain if (synced and cfg.embed_lyrics) else None)
        if probe.audio_fingerprint(tmp) != fp_before:
            raise AudioIntegrityError("El etiquetado alteró el audio; se ha descartado la operación.")
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)

    # sidecars
    if cover:
        cp = final.parent / "cover.jpg"
        if not cp.exists() or cfg.on_conflict == "overwrite":
            _atomic_write(cp, cover.data)
    lrc_path = final.with_suffix(".lrc")
    if synced and (cfg.external_lrc or not cfg.embed_lyrics):
        _atomic_write(lrc_path, synced.encode("utf-8"))
    elif lrc_path.exists() and chosen is not None and history_id is not None:
        lrc_path.unlink()  # reprocesado: la letra sincronizada anterior ya no aplica

    # limpieza del origen si se ha movido
    if audio.resolve() != final.resolve():
        old_dir = audio.parent
        audio.unlink(missing_ok=True)
        if not from_work:
            old_lrc = audio.with_suffix(".lrc")
            if old_lrc.exists() and old_lrc != lrc_path:
                old_lrc.unlink(missing_ok=True)
            _prune_empty(old_dir, root)

    # ---------------------------------------------------------------- historial
    final_info = probe.probe(final)
    row = dict(
        video_id=src.video_id, title=(md.title if md else src.video_title), artist=(md.artist if md else ""),
        album=(md.album if md else ""), year=(md.year if md else None),
        cover_path=str(final.parent / "cover.jpg") if cover else "", file_path=str(final),
        fmt=final.suffix.lstrip("."), quality=final_info.describe(), meta_status=meta_status,
        cover_status=cover_status, lyrics_status=lyr_status, confidence=confidence, source_url=src.url,
        source_json=src.to_json(), meta_json=md.to_json() if md else "",
        candidates_json=json.dumps(candidates) if meta_status in ("review", "none", "ytm") else "",
        lyrics_candidates_json=json.dumps(lyr_dec.candidates) if lyr_status == "review" else "",
        audio_json=json.dumps({"file": final_info.to_dict(), "source": fmt.to_dict() if fmt else None}),
        note="; ".join((ident.notes if ident else []) + (["Metadatos de YouTube Music sin verificar (identificación no fiable)"] if meta_status == "ytm" else []) + lyr_dec.notes + ([cover.note] if cover and cover.note else [])),
    )
    if history_id:
        svc.db.update_history(history_id, **row)
        hid = history_id
    else:
        hid = svc.db.add_history(**row)

    final_phase = Phase.REVIEW if (meta_status in ("review", "none") and md is None) else Phase.DONE
    ctx.report(final_phase, "Finalizado" if final_phase == Phase.DONE else "Identificación dudosa: revisa los candidatos",
               meta_status=meta_status, cover_status=cover_status, lyrics_status=lyr_status,
               quality=final_info.describe(), file=str(final))
    return TrackResult(final_phase, row["note"], hid, str(final))


def _atomic_write(path: Path, data: bytes) -> None:
    t = path.with_name(path.name + ".tmp")
    t.write_bytes(data)
    os.replace(t, path)


def _prune_empty(d: Path, stop: Path) -> None:
    try:
        stop = stop.resolve()
        d = d.resolve()
        while d != stop and stop in d.parents and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    except OSError:
        pass


# ======================================================================= reprocesado (sin descargar)
def read_existing_cover(audio: Path) -> Optional[tuple[bytes, int, int]]:
    cp = audio.parent / "cover.jpg"
    if cp.exists():
        try:
            from PIL import Image
            with Image.open(cp) as im:
                return cp.read_bytes(), im.size[0], im.size[1]
        except Exception:
            return None
    return None


def reprocess(svc: Services, ctx: TaskContext, hist: dict, forced: Optional[Candidate] = None) -> TrackResult:
    """Vuelve a identificar/etiquetar un archivo ya descargado, sin volver a descargarlo."""
    try:
        audio = Path(hist["file_path"])
        if not audio.exists():
            msg = "El archivo ya no existe; hay que descargarlo de nuevo."
            ctx.report(Phase.ERROR, msg)
            return TrackResult(Phase.ERROR, msg)
        src = SourceTrack.from_json(hist["source_json"]) if hist.get("source_json") else ctx.source
        ctx.source = src
        fmt = None
        a = json.loads(hist["audio_json"]) if hist.get("audio_json") else {}
        if a.get("source"):
            fmt = AudioFormat.from_dict(a["source"])
        return finish(svc, ctx, src, audio, fmt, from_work=False, forced=forced, history_id=hist["id"])
    except Cancelled:
        ctx.report(Phase.CANCELLED, "Cancelado")
        return TrackResult(Phase.CANCELLED, "Cancelado")
    except Exception as e:  # noqa: BLE001
        log.exception("Error reprocesando")
        ctx.report(Phase.ERROR, _friendly(e))
        return TrackResult(Phase.ERROR, _friendly(e))


def apply_lyrics_choice(svc: Services, hist: dict, lyr: LyricsResult) -> str:
    """Aplica una letra elegida manualmente a un archivo existente (solo cambia etiquetas LYRICS)."""
    audio = Path(hist["file_path"])
    if not audio.exists():
        raise FileNotFoundError("El archivo ya no existe.")
    cfg = svc.cfg
    synced = lyr.synced if (lyr.synced and cfg.prefer_synced) else ""
    plain = lyr.plain or lrclib.plain_from_lrc(lyr.synced)
    fp = probe.audio_fingerprint(audio)
    tmp = audio.with_name(audio.name + ".tmp")
    shutil.copy2(audio, tmp)
    try:
        if cfg.embed_lyrics:
            tagger.set_lyrics(tmp, synced, plain)
        if probe.audio_fingerprint(tmp) != fp:
            raise AudioIntegrityError("El audio cambió al escribir la letra; operación descartada.")
        os.replace(tmp, audio)
    finally:
        tmp.unlink(missing_ok=True)
    if synced and (cfg.external_lrc or not cfg.embed_lyrics):
        _atomic_write(audio.with_suffix(".lrc"), synced.encode("utf-8"))
    status = "synced" if synced else "plain"
    svc.db.update_history(hist["id"], lyrics_status=status, lyrics_candidates_json="")
    return status
