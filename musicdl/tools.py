"""Localización de binarios externos (FFmpeg, FFprobe, Deno)."""
from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .paths import app_dir, resource_dir

_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW


def _find(name: str) -> Optional[str]:
    exe = name + ".exe"
    for d in (resource_dir() / "bin", app_dir() / "bin", app_dir(), app_dir() / "vendor"):
        p = d / exe
        if p.exists():
            return str(p)
    return shutil.which(name)


@lru_cache(maxsize=None)
def ffmpeg() -> Optional[str]:
    return _find("ffmpeg")


@lru_cache(maxsize=None)
def ffprobe() -> Optional[str]:
    return _find("ffprobe")


@lru_cache(maxsize=None)
def deno() -> Optional[str]:
    return _find("deno")


def run(cmd: list[str], timeout: float = 600) -> subprocess.CompletedProcess:
    """Ejecuta un binario con una lista de argumentos (nunca a través de una shell)."""
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=_NO_WINDOW if _is_windows() else 0, shell=False)


def _is_windows() -> bool:
    import os
    return os.name == "nt"


def version_line(binary: Optional[str]) -> str:
    if not binary:
        return "no encontrado"
    try:
        out = run([binary, "-version"], timeout=15).stdout.splitlines()
        return out[0] if out else "desconocida"
    except Exception:
        return "error"


def deno_version() -> str:
    b = deno()
    if not b:
        return "no encontrado"
    try:
        return run([b, "--version"], timeout=15).stdout.splitlines()[0]
    except Exception:
        return "error"
