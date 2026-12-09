"""Carga de yt-dlp y actualización autónoma (sin pip) desde PyPI con verificación SHA-256.

yt-dlp se importa siempre mediante `sys.path`, tanto en desarrollo como en el ejecutable
empaquetado, para que una versión actualizada en `ytdlp_override/` tenga prioridad.
"""
from __future__ import annotations

import hashlib
import importlib
import io
import shutil
import sys
import zipfile
from pathlib import Path

from . import http
from .paths import ytdlp_override_dir

_mod = None


def get_ytdlp():
    global _mod
    if _mod is not None:
        return _mod
    ov = ytdlp_override_dir()
    if (ov / "yt_dlp" / "version.py").exists() and str(ov) not in sys.path:
        sys.path.insert(0, str(ov))
    _mod = importlib.import_module("yt_dlp")
    return _mod


def ytdlp_version() -> str:
    try:
        return importlib.import_module(get_ytdlp().__name__ + ".version").__version__
    except Exception:
        return "desconocida"


def ejs_version() -> str:
    try:
        get_ytdlp()
        m = importlib.import_module("yt_dlp_ejs")
        return getattr(m, "__version__", None) or importlib.import_module("yt_dlp_ejs._version").version
    except Exception:
        return "no instalado"


def _latest_wheel(project: str) -> tuple[str, str, str]:
    r = http.get(f"https://pypi.org/pypi/{project}/json", timeout=30)
    r.raise_for_status()
    j = r.json()
    for f in j["urls"]:
        if f["packagetype"] == "bdist_wheel" and f["filename"].endswith("none-any.whl"):
            return j["info"]["version"], f["url"], f["digests"]["sha256"]
    raise RuntimeError(f"No hay wheel puro para {project}")


def update_packages() -> str:
    """Descarga yt-dlp y yt-dlp-ejs más recientes a la carpeta de override. Requiere reinicio."""
    ov = ytdlp_override_dir()
    tmp = ov.parent / "ytdlp_override.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    done = []
    for project, pkg in (("yt-dlp", "yt_dlp"), ("yt-dlp-ejs", "yt_dlp_ejs")):
        ver, url, sha = _latest_wheel(project)
        data = http.get(url, timeout=120).content
        if hashlib.sha256(data).hexdigest() != sha:
            shutil.rmtree(tmp, ignore_errors=True)
            raise RuntimeError(f"El hash de {project} no coincide; actualización cancelada.")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.startswith(pkg + "/") and ".." not in n:
                    z.extract(n, tmp)
        done.append(f"{project} {ver}")
    shutil.rmtree(ov, ignore_errors=True)
    tmp.rename(ov)
    return ", ".join(done)
