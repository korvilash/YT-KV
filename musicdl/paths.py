"""Rutas de la aplicación (datos de usuario, recursos, binarios)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Carpeta con recursos empaquetados (locales, iconos)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def app_dir() -> Path:
    """Carpeta donde reside el ejecutable (o la raíz del repo en desarrollo)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    base = os.environ.get("MUSICDL_DATA_DIR")
    if base:
        p = Path(base)
    else:
        p = Path(os.environ.get("APPDATA", Path.home())) / "MusicDownloader"
    p.mkdir(parents=True, exist_ok=True)
    return p


def work_dir() -> Path:
    p = data_dir() / "work"
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = data_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ytdlp_override_dir() -> Path:
    return data_dir() / "ytdlp_override"
