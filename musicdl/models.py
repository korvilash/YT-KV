"""Modelos de datos compartidos entre módulos."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from enum import Enum, IntEnum
from typing import Any, Optional


class Confidence(IntEnum):
    LOW = 0
    MEDIUM = 1
    HIGH = 2

    @property
    def label(self) -> str:
        return {0: "Baja", 1: "Media", 2: "Alta"}[int(self)]

    @classmethod
    def parse(cls, s: str) -> "Confidence":
        return {"low": cls.LOW, "medium": cls.MEDIUM, "high": cls.HIGH}.get(s, cls.MEDIUM)


class Phase(str, Enum):
    QUEUED = "queued"
    ANALYZING = "analyzing"
    DOWNLOADING = "downloading"
    IDENTIFYING = "identifying"
    COVER = "cover"
    LYRICS = "lyrics"
    TAGGING = "tagging"
    DONE = "done"
    REVIEW = "review"
    ERROR = "error"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    INTERRUPTED = "interrupted"

    @property
    def label(self) -> str:
        return {
            "queued": "En cola", "analyzing": "Analizando", "downloading": "Descargando",
            "identifying": "Identificando metadatos", "cover": "Buscando carátula",
            "lyrics": "Buscando letras", "tagging": "Escribiendo etiquetas",
            "done": "Finalizado", "review": "Requiere revisión", "error": "Error",
            "cancelled": "Cancelado", "skipped": "Omitido (ya existe)",
            "interrupted": "Interrumpido",
        }[self.value]

    @property
    def finished(self) -> bool:
        return self in (Phase.DONE, Phase.REVIEW, Phase.ERROR, Phase.CANCELLED, Phase.SKIPPED, Phase.INTERRUPTED)


class _JsonMixin:
    def to_dict(self) -> dict:
        return asdict(self)  # type: ignore[call-overload]

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, d: dict):
        names = {f.name for f in fields(cls)}  # type: ignore[arg-type]
        return cls(**{k: v for k, v in d.items() if k in names})

    @classmethod
    def from_json(cls, s: str):
        return cls.from_dict(json.loads(s))


@dataclass
class SourceTrack(_JsonMixin):
    """Información de una pista tal y como la expone YouTube / YouTube Music."""
    video_id: str = ""
    url: str = ""
    video_title: str = ""               # título del VÍDEO (no es fuente definitiva)
    duration: Optional[float] = None
    channel: str = ""
    thumbnail: str = ""
    # Metadatos musicales declarados por YouTube Music (solo si existen)
    yt_track: str = ""
    yt_artists: list = field(default_factory=list)
    yt_album: str = ""
    yt_release_year: Optional[int] = None
    yt_track_number: Optional[int] = None
    music_metadata: bool = False        # True si yt_track/yt_artists proceden de YT Music
    album_art_url: str = ""             # carátula de álbum (no miniatura de vídeo)
    auto_generated: bool = False        # subida automática de YouTube Music (Topic / «Provided to YouTube»)
    playlist_index: Optional[int] = None
    playlist_count: Optional[int] = None


@dataclass
class AudioFormat(_JsonMixin):
    format_id: str = ""
    codec: str = ""
    abr: Optional[float] = None
    asr: Optional[int] = None
    channels: Optional[int] = None
    ext: str = ""
    filesize: Optional[int] = None
    drc: bool = False


@dataclass
class AnalysisResult(_JsonMixin):
    kind: str = "video"                 # video | album | playlist
    title: str = ""
    uploader: str = ""
    thumbnail: str = ""
    year: Optional[int] = None
    url: str = ""
    entries: list = field(default_factory=list)   # list[SourceTrack]
    formats: list = field(default_factory=list)   # list[AudioFormat] (solo vídeo único)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


@dataclass
class TrackMetadata(_JsonMixin):
    title: str = ""
    artist: str = ""                    # crédito completo ("A feat. B")
    artists: list = field(default_factory=list)
    featured: list = field(default_factory=list)
    album: str = ""
    album_artist: str = ""
    track_no: Optional[int] = None
    track_total: Optional[int] = None
    disc_no: Optional[int] = None
    disc_total: Optional[int] = None
    year: Optional[int] = None
    date: str = ""
    genres: list = field(default_factory=list)
    isrc: str = ""
    version: str = ""
    label: str = ""
    mbid_recording: str = ""
    mbid_track: str = ""
    mbid_release: str = ""
    mbid_release_group: str = ""
    mbid_artists: list = field(default_factory=list)
    mbid_album_artists: list = field(default_factory=list)
    release_status: str = ""


@dataclass
class Candidate(_JsonMixin):
    metadata: dict = field(default_factory=dict)    # TrackMetadata.to_dict()
    score: float = 0.0
    reasons: list = field(default_factory=list)

    def md(self) -> TrackMetadata:
        return TrackMetadata.from_dict(self.metadata)


@dataclass
class Identification(_JsonMixin):
    confidence: int = int(Confidence.LOW)
    chosen: Optional[dict] = None       # Candidate.to_dict()
    candidates: list = field(default_factory=list)   # list[Candidate.to_dict()]
    notes: list = field(default_factory=list)

    @property
    def conf(self) -> Confidence:
        return Confidence(self.confidence)


@dataclass
class LyricsResult(_JsonMixin):
    id: int = 0
    title: str = ""
    artist: str = ""
    album: str = ""
    duration: Optional[float] = None
    synced: str = ""
    plain: str = ""
    instrumental: bool = False
    score: float = 0.0
    reasons: list = field(default_factory=list)


@dataclass
class LyricsDecision(_JsonMixin):
    confidence: int = int(Confidence.LOW)
    chosen: Optional[dict] = None
    candidates: list = field(default_factory=list)
    status: str = "none"    # synced | plain | none | review | instrumental | disabled
    notes: list = field(default_factory=list)


@dataclass
class TrackOptions(_JsonMixin):
    """Opciones por tarea."""
    allow_alternative: bool = False
    force: bool = False
    audio_format: str = ""      # "" = el de Configuración; opus | flac | m4a | mp3


def to_jsonable(x: Any) -> Any:
    if hasattr(x, "to_dict"):
        return x.to_dict()
    return x
