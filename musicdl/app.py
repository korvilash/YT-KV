"""Arranque de la aplicación de escritorio."""
from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_NAME, http, i18n, tools
from .config import load_settings
from .history import Database
from .jobs import JobManager
from .logging_setup import setup_logging
from .paths import resource_dir
from .pipeline import Services


def selftest(path: str) -> int:
    """Autocomprobación para el ejecutable empaquetado: escribe un JSON con el resultado."""
    import json
    import mutagen
    from PIL import Image  # noqa: F401
    from . import __version__, ytdlp_loader
    res = {"version": __version__, "yt_dlp": ytdlp_loader.ytdlp_version(), "ejs": ytdlp_loader.ejs_version(),
           "ffmpeg": bool(tools.ffmpeg()), "ffprobe": bool(tools.ffprobe()), "deno": bool(tools.deno()),
           "mutagen": mutagen.version_string, "frozen": bool(getattr(sys, "frozen", False))}
    from . import ytdlp_service
    res["opus_pick"] = ytdlp_service.pick_opus.__name__
    app = QApplication(sys.argv[:1])
    from .ui import theme
    theme.apply_theme(app, "#7c5cff")
    from .ui.main_window import MainWindow
    import tempfile, os
    os.environ.setdefault("MUSICDL_DATA_DIR", tempfile.mkdtemp())
    svc = Services(load_settings(), Database())
    win = MainWindow(JobManager(svc))
    win.show()
    app.processEvents()
    res["window"] = win.windowTitle()
    res["ok"] = res["ffmpeg"] and res["ffprobe"] and res["yt_dlp"] != "desconocida"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f)
    return 0 if res["ok"] else 2


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--cli":      # el ejecutable también puede usarse en modo consola
        from .cli import main as cli_main
        return cli_main(sys.argv[2:])
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        return selftest(sys.argv[2])
    setup_logging()
    log = logging.getLogger("musicdl")
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KorviLab.MusicDownloader.2")
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    ico = resource_dir() / "assets" / "icon.ico"
    if not ico.exists():
        ico = resource_dir().parent / "assets" / "icon.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    cfg = load_settings()
    i18n.set_language(cfg.language)
    http.set_contact(cfg.contact)
    from .ui import theme
    theme.apply_theme(app, cfg.theme_accent)

    if not tools.ffmpeg() or not tools.ffprobe():
        QMessageBox.critical(None, APP_NAME, i18n.tr("No se encuentra FFmpeg/FFprobe. Instálalos o colócalos junto a la aplicación (carpeta bin)."))
        return 1

    from .ui.main_window import MainWindow
    svc = Services(cfg, Database())
    jobs = JobManager(svc)
    win = MainWindow(jobs)
    win.show()
    log.info("Aplicación iniciada")
    return app.exec()
