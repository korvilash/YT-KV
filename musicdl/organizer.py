"""Plantillas de carpetas/nombres, saneado para Windows y resolución de conflictos."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from .models import SourceTrack, TrackMetadata
from .textutil import sanitize_component

TEMPLATE_VARS = ("artist", "albumartist", "album", "year", "title", "track", "disc", "disctotal", "disc_track")
_TOKEN = re.compile(r"\{(\w+)(?::0?(\d+)d)?\}")
UNKNOWN_DIR = "_Por revisar"
SINGLES_DIR = "Sencillos"
MAX_PATH = 245


def validate_template(t: str) -> Optional[str]:
    """Devuelve un mensaje de error o None si la plantilla es válida."""
    if not t.strip():
        return "La plantilla no puede estar vacía."
    stripped = _TOKEN.sub("", t)
    if "{" in stripped or "}" in stripped:
        return "Llaves sin cerrar o variable mal formada."
    for m in _TOKEN.finditer(t):
        if m.group(1) not in TEMPLATE_VARS:
            return f"Variable desconocida: {{{m.group(1)}}}. Disponibles: " + ", ".join(TEMPLATE_VARS)
    return None


def _values(md: Optional[TrackMetadata]) -> dict[str, str]:
    if not md:
        return {}
    primary = (md.artists[0] if md.artists else md.artist) or ""
    track = f"{md.track_no:02d}" if md.track_no else ""
    multi = bool(md.disc_total and md.disc_total > 1 and md.disc_no)
    dt = (f"{md.disc_no}-{track}" if multi else track) if track else ""
    return {
        "artist": primary, "albumartist": md.album_artist or primary, "album": md.album,
        "year": str(md.year or ""), "title": md.title, "track": track,
        "disc": str(md.disc_no or ""), "disctotal": str(md.disc_total or ""), "disc_track": dt,
    }


def render(template: str, values: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        v = re.sub(r"[\\/]+", "-", values.get(m.group(1), ""))   # un valor nunca crea subcarpetas
        if m.group(2) and v.isdigit():
            v = v.zfill(int(m.group(2)))
        return v
    out = _TOKEN.sub(sub, template)
    out = re.sub(r"\(\s*\)|\[\s*\]", "", out)           # "Álbum ()" cuando no hay año
    out = re.sub(r"^\s*[-–]\s*", "", out)                # " - Título" cuando no hay número de pista
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out


def target_path(root: Path, folder_tpl: str, file_tpl: str, md: Optional[TrackMetadata],
                src: SourceTrack, ext: str) -> Path:
    """Ruta final de destino (sin resolver conflictos)."""
    if md is None or not md.title:
        parts = [UNKNOWN_DIR]
        stem = sanitize_component(src.video_title or src.video_id or "pista")
    else:
        v = _values(md)
        tpl = folder_tpl
        if not md.album:
            tpl = "{albumartist}/" + SINGLES_DIR
        raw_parts = [p for p in render(tpl, v).replace("\\", "/").split("/") if p.strip()]
        parts = [sanitize_component(p) for p in raw_parts]
        parts = [p for p in parts if p]
        stem = sanitize_component(render(file_tpl, v)) or sanitize_component(md.title)
        # Acorta carpetas largas antes de rendirse (límite de ruta de Windows)
        for limit in (110, 80, 60, 45):
            if len(str(root.joinpath(*[x[:limit].rstrip('. ') for x in parts]))) + len(ext) + 40 <= MAX_PATH:
                parts = [x[:limit].rstrip(". ") for x in parts]
                break
        else:
            parts = [x[:45].rstrip(". ") for x in parts]
    base = root.joinpath(*parts)
    budget = MAX_PATH - len(str(base)) - len(ext) - 2
    if budget < 20:
        raise ValueError("La ruta de destino es demasiado larga; elige una carpeta de destino más corta.")
    return base / (stem[:budget].rstrip(". ") + ext)


def resolve_conflict(p: Path, policy: str) -> Optional[Path]:
    """None => omitir. Nunca sobrescribe salvo política 'overwrite' (autorización explícita)."""
    if not p.exists():
        return p
    if policy == "overwrite":
        return p
    if policy == "rename":
        n = 2
        while True:
            q = p.with_name(f"{p.stem} ({n}){p.suffix}")
            if not q.exists():
                return q
            n += 1
    return None
