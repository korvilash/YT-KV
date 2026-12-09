"""Historial persistente de descargas."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import pipeline
from ...i18n import tr
from ...jobs import JobManager
from ...models import Candidate, LyricsResult
from .. import theme
from ..dialogs import CandidateDialog, LyricsDialog
from ..widgets import CoverLabel, open_location
from ..workers import run_async

COLS = ["", "Canción", "Álbum", "Calidad / fecha", "Estado", "Ubicación"]


class HistoryPage(QWidget):
    def __init__(self, jobs: JobManager, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self.db = jobs.svc.db
        self.data: list[dict] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 24)
        root.setSpacing(14)
        t = QLabel(tr("Historial"))
        t.setObjectName("h1")
        root.addWidget(t)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar por canción, artista o álbum…"))
        self.search.textChanged.connect(self.refresh)
        self.b_open = QPushButton(theme.icon("folder", size=16), tr("Abrir ubicación"))
        self.b_repro = QPushButton(theme.icon("refresh", size=16), tr("Reprocesar"))
        self.b_meta = QPushButton(theme.icon("edit", size=16), tr("Revisar metadatos"))
        self.b_lyr = QPushButton(theme.icon("lyrics", size=16), tr("Revisar letra"))
        self.b_del = QPushButton(theme.icon("delete", size=16), tr("Quitar del historial"))
        bar.addWidget(self.search, 1)
        for b in (self.b_open, self.b_repro, self.b_meta, self.b_lyr, self.b_del):
            bar.addWidget(b)
        root.addLayout(bar)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(60)
        h = self.table.horizontalHeader()
        for c, w in ((0, 64), (1, 220), (2, 140), (3, 235), (4, 330)):
            h.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, w)
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        h.setStretchLastSection(True)
        self.table.setWordWrap(False)
        self.table.itemSelectionChanged.connect(self._buttons)
        self.table.cellDoubleClicked.connect(lambda *_: self._open())
        root.addWidget(self.table, 1)
        self.empty = QLabel(tr("Todavía no hay descargas."))
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setProperty("muted", True)
        root.addWidget(self.empty)

        self.b_open.clicked.connect(self._open)
        self.b_repro.clicked.connect(self._reprocess)
        self.b_meta.clicked.connect(self._review_meta)
        self.b_lyr.clicked.connect(self._review_lyrics)
        self.b_del.clicked.connect(self._delete)
        jobs.history_changed.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        self.data = self.db.list_history(self.search.text().strip(), limit=500)
        self.table.setRowCount(len(self.data))
        from ..theme import pill_html
        for r, h in enumerate(self.data):
            cv = CoverLabel(44, 8)
            if h.get("cover_path") and Path(h["cover_path"]).exists():
                cv.set_source(h["cover_path"])
            w = QWidget()
            l = QHBoxLayout(w)
            l.setContentsMargins(10, 0, 0, 0)
            l.addWidget(cv)
            self.table.setCellWidget(r, 0, w)
            title = QLabel(f"<b>{h['title'] or '—'}</b><br><span style='color:{theme.MUTED}'>{h['artist'] or tr('Sin identificar')}</span>")
            title.setContentsMargins(6, 0, 6, 0)
            self.table.setCellWidget(r, 1, title)
            self.table.setItem(r, 2, QTableWidgetItem(f"{h['album'] or '—'}" + (f" ({h['year']})" if h.get("year") else "")))
            when = datetime.fromtimestamp(h["processed_at"]).strftime("%d/%m/%Y %H:%M")
            qi = QTableWidgetItem(f"{h['quality'] or (h['fmt'] or '').upper()}\n{when}")
            qi.setToolTip(h["quality"] or "")
            self.table.setItem(r, 3, qi)
            pills = QLabel(" ".join(pill_html(k, h.get(key) or "pending") for k, key in (
                ("meta", "meta_status"), ("cover", "cover_status"), ("lyrics", "lyrics_status"))))
            pills.setContentsMargins(6, 0, 6, 0)
            self.table.setCellWidget(r, 4, pills)
            fp = QTableWidgetItem(h.get("file_path") or "")
            fp.setToolTip(h.get("note") or h.get("file_path") or "")
            if h.get("file_path") and not Path(h["file_path"]).exists():
                fp.setForeground(Qt.red)
                fp.setToolTip(tr("El archivo ya no existe en esa ubicación"))
            self.table.setItem(r, 5, fp)
        self.empty.setVisible(not self.data)
        self.table.setVisible(bool(self.data))
        self._buttons()

    def _cur(self):
        r = self.table.currentRow()
        return self.data[r] if 0 <= r < len(self.data) else None

    def _buttons(self):
        h = self._cur()
        ok = h is not None
        exists = ok and bool(h.get("file_path")) and Path(h["file_path"]).exists()
        self.b_open.setEnabled(ok)
        self.b_repro.setEnabled(exists)
        self.b_meta.setEnabled(ok and bool(h.get("candidates_json")) and h.get("meta_status") in ("review", "none", "ytm"))
        self.b_lyr.setEnabled(ok and bool(h.get("lyrics_candidates_json")))
        self.b_del.setEnabled(ok)

    def _open(self):
        h = self._cur()
        if h:
            open_location(h["file_path"])

    def _reprocess(self):
        h = self._cur()
        if h:
            self.jobs.reprocess(h["id"])
            QMessageBox.information(self, tr("Reprocesar"), tr("Se ha añadido a la cola. No se vuelve a descargar el audio."))

    def _review_meta(self):
        h = self._cur()
        if not h:
            return
        cands = json.loads(h["candidates_json"])
        dlg = CandidateDialog(h["title"] or "", cands, self)
        if dlg.exec() and dlg.selected():
            self.jobs.reprocess(h["id"], dlg.selected())

    def _review_lyrics(self):
        h = self._cur()
        if not h:
            return
        cands = json.loads(h["lyrics_candidates_json"])
        audio = json.loads(h["audio_json"] or "{}").get("file", {})
        dlg = LyricsDialog(f"{h['title']} — {h['artist']}", cands, audio.get("duration"), self)
        if dlg.exec() and dlg.selected():
            lyr: LyricsResult = dlg.selected()
            run_async(lambda: pipeline.apply_lyrics_choice(self.jobs.svc, h, lyr),
                      lambda _: self.refresh(),
                      lambda e: QMessageBox.warning(self, tr("Letra"), e))

    def _delete(self):
        h = self._cur()
        if h and QMessageBox.question(self, tr("Quitar"), tr("¿Quitar del historial? El archivo no se borra.")) == QMessageBox.Yes:
            self.db.delete_history(h["id"])
            self.refresh()
