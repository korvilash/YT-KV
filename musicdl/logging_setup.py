"""Registro de errores en archivo rotativo."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .paths import logs_dir


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if any(getattr(h, "_musicdl", False) for h in root.handlers):
        return
    root.setLevel(level)
    fh = RotatingFileHandler(logs_dir() / "musicdl.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh._musicdl = True  # type: ignore[attr-defined]
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(fh)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
