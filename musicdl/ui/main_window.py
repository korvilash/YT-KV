"""Ventana principal: barra lateral + páginas."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QDesktopServices, QKeySequence, QPixmap, QShortcut
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QVBoxLayout, QWidget)

from .. import APP_NAME, __version__
from ..i18n import tr
from ..jobs import JobManager
from ..paths import resource_dir
from . import theme
from .pages.download_page import DownloadPage
from .pages.history_page import HistoryPage
from .pages.local_page import LocalPage
from .pages.lyrics_page import LyricsPage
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
        head = QHBoxLayout()
        head.setContentsMargins(2, 0, 0, 0)
        head.setSpacing(10)
        logo = QLabel()
        lp = QPixmap()
        for base in (resource_dir(), resource_dir().parent):
            if (base / "assets" / "logo_ui.png").exists():
                lp = QPixmap(str(base / "assets" / "logo_ui.png"))
                break
        if not lp.isNull():
            logo.setPixmap(lp.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            head.addWidget(logo)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        brand.setWordWrap(True)
        head.addWidget(brand, 1)
        sl.addLayout(head)
        sl.addSpacing(16)

        self.stack = FadeStack()
        self.p_dl = DownloadPage(jobs)
        self.p_q = QueuePage(jobs)
        self.p_h = HistoryPage(jobs)
        self.p_l = LocalPage(jobs)
        self.p_y = LyricsPage(jobs)
        self.p_s = SettingsPage(jobs.svc.cfg)
        self.p_s.saved.connect(self._settings_saved)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        self.btns = []
        for i, (key, label, page) in enumerate((("download", tr("Descargas"), self.p_dl), ("queue", tr("Cola"), self.p_q),
                                                ("history", tr("Historial"), self.p_h),
                                                ("local", tr("Archivos locales"), self.p_l),
                                                ("lyrics", tr("Letras"), self.p_y), ("settings", tr("Configuración"), self.p_s))):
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
        b_lib = QPushButton(theme.icon("folder", theme.MUTED, 18), "  " + tr("Abrir biblioteca"))
        b_lib.setObjectName("nav")
        b_lib.setCursor(Qt.PointingHandCursor)
        b_lib.clicked.connect(self._open_library)
        sl.addWidget(b_lib)
        v = QLabel(f"v{__version__}")
        v.setObjectName("version")
        sl.addWidget(v)
        lay.addWidget(side)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.banner = QLabel("")
        self.banner.setObjectName("banner")
        self.banner.setAlignment(Qt.AlignCenter)
        self.banner.setStyleSheet(f"background:{theme.rgba(theme.OK, 0.18)};color:{theme.OK};padding:9px;font-weight:600;")
        self.banner.hide()
        right.addWidget(self.banner)
        right.addWidget(self.stack, 1)
        lay.addLayout(right, 1)
        self.btns[0][0].setChecked(True)
        jobs.changed.connect(self._on_changed)
        jobs.added.connect(lambda *_: self._badge())
        self.p_dl.queued.connect(lambda n: self.go(1))
        for i in range(6):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self._nav(i))
        self._was_active = False
        QApplication.instance().applicationStateChanged.connect(self._app_state)
        geo = QSettings("MusicDownloader", "App").value("geometry")
        if geo:
            self.restoreGeometry(geo)
        QTimer.singleShot(400, self.p_dl.offer_clipboard)

    def _nav(self, i: int):
        self.btns[i][0].setChecked(True)
        self.go(i)

    def _open_library(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.jobs.svc.cfg.output_dir))

    def _app_state(self, state):
        if state == Qt.ApplicationActive:
            self.p_dl.offer_clipboard()

    def _on_changed(self, *_):
        self._badge()
        active = self.jobs.active_count()
        if active:
            self._was_active = True
        elif self._was_active:
            self._was_active = False
            ts = list(self.jobs.tasks.values())
            ok = sum(1 for t in ts if t.phase.value in ("done", "skipped"))
            rev = sum(1 for t in ts if t.phase.value == "review")
            err = sum(1 for t in ts if t.phase.value == "error")
            parts = [f"{ok} {tr('correctas')}"] + ([f"{rev} {tr('por revisar')}"] if rev else []) + \
                    ([f"{err} {tr('con error')}"] if err else [])
            self.banner.setText("✓  " + tr("Proceso terminado") + ": " + " · ".join(parts))
            self.banner.show()
            QTimer.singleShot(10000, self.banner.hide)
            QApplication.alert(self, 3000)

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
        QSettings("MusicDownloader", "App").setValue("geometry", self.saveGeometry())
        e.accept()
