"""Análisis técnico de archivos de audio con FFprobe y verificación de integridad del audio."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import tools


class ProbeError(RuntimeError):
    pass


@dataclass
class AudioInfo:
    codec: str = ""
    bitrate: Optional[int] = None       # bit/s del flujo (si se conoce)
    sample_rate: Optional[int] = None
    channels: Optional[int] = None
    duration: Optional[float] = None
    size: int = 0
    container: str = ""

    def describe(self) -> str:
        parts = [self.codec.upper() or "?"]
        if self.bitrate:
            parts.append(f"{self.bitrate / 1000:.0f} kbps")
        if self.sample_rate:
            parts.append(f"{self.sample_rate / 1000:g} kHz")
        if self.channels:
            parts.append({1: "mono", 2: "estéreo"}.get(self.channels, f"{self.channels} canales"))
        return " · ".join(parts)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def probe(path: str | Path) -> AudioInfo:
    fp = tools.ffprobe()
    if not fp:
        raise ProbeError("FFprobe no está disponible.")
    r = tools.run([fp, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                   "-select_streams", "a:0", str(path)], timeout=60)
    if r.returncode != 0:
        raise ProbeError(r.stderr.strip() or "ffprobe falló")
    d = json.loads(r.stdout or "{}")
    st = (d.get("streams") or [{}])[0]
    fmt = d.get("format", {})
    if not st:
        raise ProbeError("El archivo no contiene audio.")

    def _i(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None

    dur = fmt.get("duration") or st.get("duration")
    size = _i(fmt.get("size")) or Path(path).stat().st_size
    duration = float(dur) if dur else None
    br = _i(st.get("bit_rate")) or _i(fmt.get("bit_rate"))
    if not br and duration:
        br = int(size * 8 / duration)   # bitrate medio aparente del archivo completo
    return AudioInfo(codec=st.get("codec_name", ""), bitrate=br, sample_rate=_i(st.get("sample_rate")),
                     channels=_i(st.get("channels")), duration=duration, size=size,
                     container=fmt.get("format_name", ""))


def audio_fingerprint(path: str | Path) -> str:
    """Hash MD5 de los paquetes de audio (sin contenedor ni etiquetas).

    Sirve para demostrar que el etiquetado no ha alterado ni recomprimido el audio.
    """
    ff = tools.ffmpeg()
    if not ff:
        raise ProbeError("FFmpeg no está disponible.")
    r = tools.run([ff, "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"], timeout=300)
    if r.returncode != 0:
        raise ProbeError(r.stderr.strip())
    return r.stdout.strip().replace("MD5=", "")
