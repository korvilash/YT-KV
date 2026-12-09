"""Ventana principal: barra lateral + páginas."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QVBoxLayout, QWidget)

from .. import APP_NAME, __version__
from ..i18n import tr
from ..jobs import JobManager
from . import theme
from .pages.download_page import DownloadPage
from .pages.history_page import HistoryPage
from .pages.queue_page import QueuePage
from .pages.settings_page import SettingsPage
from .widgets import FadeStack


class MainWindow(QMainWindow):
    def __init__(self, jobs: JobManager):
        super().__init__()
        self.jobs = jobs
        self.setWindowTitle(APP_NAME)
        self.resize(1240, 800)
        self.setMinimumSize(960, 620)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(224)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.setSpacing(4)
        brand = QLabel("♪  " + APP_NAME)
        brand.setObjectName("brand")
        sl.addWidget(brand)
        sl.addSpacing(14)

        self.stack = FadeStack()
        self.p_dl = DownloadPage(jobs)
        self.p_q = QueuePage(jobs)
        self.p_h = HistoryPage(jobs)
        self.p_s = SettingsPage(jobs.svc.cfg)
        self.p_s.saved.connect(self._settings_saved)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        self.btns = []
        for i, (key, label, page) in enumerate((("download", tr("Descargas"), self.p_dl), ("queue", tr("Cola"), self.p_q),
                                                ("history", tr("Historial"), self.p_h), ("settings", tr("Configuración"), self.p_s))):
            b = QPushButton(theme.icon(key, theme.MUTED, 20), "  " + label)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            self.nav.addButton(b, i)
            sl.addWidget(b)
            self.btns.append((b, key, label))
            self.stack.addWidget(page)
        sl.addStretch()
        v = QLabel(f"v{__version__}")
        v.setObjectName("version")
        sl.addWidget(v)
        lay.addWidget(side)
        lay.addWidget(self.stack, 1)
        self.btns[0][0].setChecked(True)
        jobs.changed.connect(lambda *_: self._badge())
        jobs.added.connect(lambda *_: self._badge())

    def go(self, i: int):
        self.stack.set_index(i)
        b, key, _ = self.btns[i]
        for bb, k, _l in self.btns:
            bb.setIcon(theme.icon(k, theme.TEXT if bb is b else theme.MUTED, 20))

    def _badge(self):
        n = self.jobs.active_count()
        b, _, label = self.btns[1]
        b.setText("  " + label + (f"  ({n})" if n else ""))

    def _settings_saved(self):
        from .. import http
        http.set_contact(self.jobs.svc.cfg.contact)
        theme.apply_theme(QApplication.instance(), self.jobs.svc.cfg.theme_accent)
        self.jobs.apply_settings()
        self.p_dl.refresh_defaults()

    def closeEvent(self, e):
        n = self.jobs.active_count()
        if n:
            r = QMessageBox.question(self, APP_NAME, tr("Hay {n} tarea(s) en curso. Se pausarán y podrás reanudarlas al volver a abrir la aplicación. ¿Salir?", n=n))
            if r != QMessageBox.Yes:
                e.ignore()
                return
            self.jobs.cancel_all()
            self.jobs.pool.waitForDone(8000)
        e.accept()
