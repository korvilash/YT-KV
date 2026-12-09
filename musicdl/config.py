"""Configuración persistente (JSON local)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .paths import data_dir


FORMATS = {
    "opus": (".opus", "OPUS — original de YouTube, sin recodificar (recomendado)"),
    "m4a": (".m4a", "AAC (M4A) — original de YouTube, sin recodificar"),
    "flac": (".flac", "FLAC — convertido (archivo grande; no mejora la calidad de la fuente)"),
    "mp3": (".mp3", "MP3 (VBR V0) — convertido (con pérdida adicional)"),
}


def default_music_dir() -> str:
    return str(Path.home() / "Music")


@dataclass
class Settings:
    output_dir: str = ""
    audio_format: str = "opus"            # formato predeterminado
    alt_format: str = "ask"               # ask | original | none
    concurrent_downloads: int = 2
    auto_cover: bool = True
    auto_lyrics: bool = True
    prefer_synced: bool = True
    embed_lyrics: bool = True
    external_lrc: bool = False            # guardar además un .lrc externo
    min_conf_metadata: str = "medium"     # medium | high
    min_conf_lyrics: str = "high"         # medium | high
    folder_template: str = "{albumartist}/{album} ({year})"
    file_template: str = "{disc_track} - {title}"
    on_conflict: str = "skip"             # skip | rename | overwrite
    discogs_token: str = ""               # opcional
    contact: str = ""                     # opcional, para el User-Agent de MusicBrainz
    language: str = "es"
    theme_accent: str = "#7c5cff"

    def __post_init__(self):
        if not self.output_dir:
            self.output_dir = default_music_dir()

    def validate(self) -> None:
        self.concurrent_downloads = max(1, min(8, int(self.concurrent_downloads)))
        if self.min_conf_metadata not in ("medium", "high"):
            self.min_conf_metadata = "medium"
        if self.min_conf_lyrics not in ("medium", "high"):
            self.min_conf_lyrics = "high"
        if self.audio_format not in FORMATS:
            self.audio_format = "opus"
        if self.on_conflict not in ("skip", "rename", "overwrite"):
            self.on_conflict = "skip"
        if self.alt_format not in ("ask", "original", "none"):
            self.alt_format = "ask"


def config_path() -> Path:
    return data_dir() / "settings.json"


def load_settings() -> Settings:
    p = config_path()
    s = Settings()
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            names = {f.name for f in fields(Settings)}
            s = Settings(**{k: v for k, v in raw.items() if k in names})
        except (OSError, ValueError, TypeError):
            pass
    s.validate()
    return s


def save_settings(s: Settings) -> None:
    s.validate()
    p = config_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(s), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
