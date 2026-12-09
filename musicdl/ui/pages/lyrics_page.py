"""Letras: añade la letra (LRCLIB) a audio local que ya tiene sus metadatos, sin tocar nada más."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import localfiles, probe
from ...i18n import tr
from ...jobs import JobManager
from .. import theme
from ..widgets import muted

log = logging.getLogger(__name__)
AUDIO_FILTER = "Audio (*.opus *.flac *.m4a *.mp3)"

_COLORS = {"synced": theme.OK, "plain": theme.INFO, "skipped": theme.MUTED, "instrumental": theme.INFO,
           "none": theme.WARN, "review": theme.WARN, "error": theme.ERR}
_TEXT = {"synced": "✓ Letra sincronizada (LRC)", "plain": "✓ Letra sin sincronizar", "skipped": "Ya tenía letra",
         "instrumental": "Instrumental (sin letra)", "none": "Sin letra en LRCLIB",
         "review": "Dudosa: no se añadió", "error": "Error"}


class LyricsWorker(QThread):
    row_done = Signal(int, str, str)
    finished_all = Signal(int, int)

    def __init__(self, svc, jobs_: list, replace: bool):
        super().__init__()
        self.svc, self.jobs_, self.replace = svc, jobs_, replace
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        ok = bad = 0
        for row, path in self.jobs_:
            if self._stop:
                break
            try:
                r = localfiles.add_lyrics(self.svc, path, self.replace)
            except Exception as e:  # noqa: BLE001
                log.exception("Error al añadir letra a %s", path)
                r = localfiles.LyricsOutcome(False, "error", str(e))
            if r.status in ("synced", "plain"):
                ok += 1
            elif r.status in ("none", "review", "error"):
                bad += 1
            self.row_done.emit(row, r.status, r.message)
        self.finished_all.emit(ok, bad)


class LyricsPage(QWidget):
    def __init__(self, jobs: JobManager, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self.paths: list[Path] = []
        self.worker: LyricsWorker | None = None
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 24)
        root.setSpacing(14)
        t = QLabel(tr("Letras"))
        t.setObjectName("h1")
        root.addWidget(t)
        root.addWidget(muted(tr("¿Ya tienes los metadatos y solo quieres la letra? Suelta tus archivos: se lee su título y artista, "
                                "se busca la letra en LRCLIB y se incrusta sin tocar el resto de etiquetas ni el audio.")))

        self.drop = QLabel(tr("Suelta aquí tus archivos o carpetas de audio (.opus, .flac, .m4a, .mp3)"))
        self.drop.setObjectName("drop")
        self.drop.setAlignment(Qt.AlignCenter)
        self.drop.setMinimumHeight(96)
        self._drop_style(False)
        root.addWidget(self.drop)
        brow = QHBoxLayout()
        b_files = QPushButton(theme.icon("open", size=16), tr("Añadir archivos…"))
        b_files.clicked.connect(self._pick_files)
        b_dir = QPushButton(theme.icon("folder", size=16), tr("Añadir carpeta…"))
        b_dir.clicked.connect(self._pick_dir)
        b_clear = QPushButton(theme.icon("delete", size=16), tr("Vaciar lista"))
        b_clear.clicked.connect(self.clear_files)
        brow.addWidget(b_files)
        brow.addWidget(b_dir)
        brow.addStretch()
        brow.addWidget(b_clear)
        root.addLayout(brow)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("Archivo"), tr("Título · Artista"), tr("Letra actual"), tr("Estado")])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(2, 110)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        root.addWidget(self.table, 1)

        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedHeight(6)
        self.busy.hide()
        root.addWidget(self.busy)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        root.addWidget(self.msg)

        bot = QHBoxLayout()
        self.chk_replace = QCheckBox(tr("Reemplazar la letra si ya tiene una"))
        self.count = muted("")
        self.btn = QPushButton(theme.icon("lyrics", "#15120a", 18), tr("Buscar e incrustar letras"))
        self.btn.setObjectName("primary")
        self.btn.setEnabled(False)
        self.btn.clicked.connect(self.run_all)
        bot.addWidget(self.chk_replace)
        bot.addWidget(self.count, 1)
        bot.addWidget(self.btn)
        root.addLayout(bot)

    # ------------------------------------------------------------------ visual
    def _drop_style(self, hot: bool):
        c = self.palette().highlight().color().name()
        self.drop.setStyleSheet(
            f"QLabel#drop {{ border: 2px dashed {c if hot else theme.BORDER}; border-radius: 14px; "
            f"background: {theme.rgba(c, 0.10) if hot else theme.SURFACE}; color: {theme.TEXT if hot else theme.MUTED}; "
            f"font-size: 14px; }}")

    def _say(self, text: str, kind: str = "muted"):
        col = {"err": theme.ERR, "ok": theme.OK, "warn": theme.WARN}.get(kind, theme.MUTED)
        self.msg.setStyleSheet(f"color:{col};")
        self.msg.setText(text)

    # ------------------------------------------------------------------ entrada de archivos
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._drop_style(True)

    def dragLeaveEvent(self, e):
        self._drop_style(False)

    def dropEvent(self, e):
        self._drop_style(False)
        self.add_items([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def _pick_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, tr("Añadir archivos…"), "", AUDIO_FILTER)
        self.add_items(fs)

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("Añadir carpeta…"))
        if d:
            self.add_items([d])

    def add_items(self, items: list[str]):
        new = [p for p in localfiles.expand_paths(items) if p not in self.paths]
        if not new:
            self._say(tr("No se encontró audio compatible (.opus, .flac, .m4a, .mp3)."), "warn")
            return
        self._say("")
        for p in new:
            self.paths.append(p)
            r = self.table.rowCount()
            self.table.insertRow(r)
            bt = localfiles.read_basic_tags(p)
            it = QTableWidgetItem(p.name)
            it.setToolTip(str(p))
            self.table.setItem(r, 0, it)
            label = f"{bt.title} · {bt.artist}" if bt.artist else bt.title
            ti = QTableWidgetItem(label + (" ⚠" if bt.guessed else ""))
            if bt.guessed:
                ti.setToolTip(tr("Etiquetas vacías: se ha deducido del nombre del archivo."))
            self.table.setItem(r, 1, ti)
            self.table.setItem(r, 2, QTableWidgetItem(tr("Sí") if bt.has_lyrics else tr("No")))
            self.table.setItem(r, 3, QTableWidgetItem(tr("Pendiente")))
            self.table.setRowHeight(r, 40)
        self._update()

    def clear_files(self):
        if self.worker:
            return
        self.paths.clear()
        self.table.setRowCount(0)
        self._update()

    def _update(self):
        self.count.setText(tr("{n} archivo(s)", n=len(self.paths)) if self.paths else "")
        self.btn.setEnabled(bool(self.paths) and self.worker is None)

    # ------------------------------------------------------------------ proceso
    def run_all(self):
        if not self.paths or self.worker:
            return
        for r in range(len(self.paths)):
            self.table.item(r, 3).setText(tr("Procesando…"))
        self.btn.setEnabled(False)
        self.busy.show()
        self.worker = LyricsWorker(self.jobs.svc, list(enumerate(self.paths)), self.chk_replace.isChecked())
        self.worker.row_done.connect(self._row_done)
        self.worker.finished_all.connect(self._all_done)
        self.worker.start()

    def _row_done(self, row: int, status: str, msg: str):
        it = self.table.item(row, 3)
        text = tr(_TEXT.get(status, status))
        if status == "error" and msg:
            text += f": {msg}"
        it.setText(text)
        it.setToolTip(msg or text)
        it.setForeground(QColor(_COLORS.get(status, theme.MUTED)))
        if status in ("synced", "plain"):
            self.table.item(row, 2).setText(tr("Sí"))

    def _all_done(self, ok: int, bad: int):
        self.busy.hide()
        self.worker = None
        self._update()
        self._say(tr("Terminado: {ok} con letra añadida", ok=ok) + (f" · {bad} " + tr("sin letra o con error") if bad else ""),
                  "ok" if not bad else "warn")
