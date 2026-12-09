"""Cola de procesamiento: progreso por pista, fases, velocidad, cancelación y reintentos."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...i18n import tr
from ...jobs import JobManager, TaskState
from ...models import Candidate, Phase
from .. import theme
from ..dialogs import CandidateDialog
from ..widgets import fmt_dur, fmt_size, fmt_speed

COLS = ["Título", "Fase", "Progreso", "Detalle", "Estado"]


class QueuePage(QWidget):
    def __init__(self, jobs: JobManager, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self.rows: dict[int, int] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 24)
        root.setSpacing(14)
        t = QLabel(tr("Cola de procesamiento"))
        t.setObjectName("h1")
        root.addWidget(t)
        top = QHBoxLayout()
        self.summary = QLabel("")
        self.overall = QProgressBar()
        self.overall.setRange(0, 1000)
        self.overall.setFixedHeight(10)
        top.addWidget(self.summary)
        top.addWidget(self.overall, 1)
        root.addLayout(top)

        bar = QHBoxLayout()
        self.b_cancel = QPushButton(theme.icon("cancel", size=16), tr("Cancelar"))
        self.b_retry = QPushButton(theme.icon("retry", size=16), tr("Reintentar"))
        self.b_alt = QPushButton(tr("Formato alt."))
        self.b_alt.setToolTip(tr("Descargar en el mejor formato alternativo original (sin convertir)"))
        self.b_review = QPushButton(theme.icon("edit", size=16), tr("Revisar"))
        self.b_info = QPushButton(theme.icon("info", size=16), tr("Detalles"))
        self.b_remove = QPushButton(tr("Quitar"))
        b_clear = QPushButton(tr("Limpiar"))
        b_all = QPushButton(tr("Cancelar todo"))
        b_all.setObjectName("danger")
        for b in (self.b_cancel, self.b_retry, self.b_alt, self.b_review, self.b_info, self.b_remove):
            bar.addWidget(b)
        bar.addStretch()
        bar.addWidget(b_clear)
        bar.addWidget(b_all)
        root.addLayout(bar)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        h = self.table.horizontalHeader()
        for c, w in ((0, 200), (1, 165), (2, 90), (3, 185)):
            h.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, w)
        h.setStretchLastSection(True)
        h.setMinimumSectionSize(60)
        self.table.setWordWrap(False)
        self.table.itemSelectionChanged.connect(self._buttons)
        self.table.cellDoubleClicked.connect(lambda *_: self._open_file())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        root.addWidget(self.table, 1)

        self.b_cancel.clicked.connect(lambda: self._with_sel(self.jobs.cancel))
        self.b_retry.clicked.connect(lambda: self._with_sel(self.jobs.retry))
        self.b_alt.clicked.connect(lambda: self._with_sel(lambda t: self.jobs.retry(t, allow_alternative=True)))
        self.b_review.clicked.connect(self._review)
        self.b_info.clicked.connect(self._details)
        self.b_remove.clicked.connect(lambda: self._with_sel(self.jobs.remove))
        b_clear.clicked.connect(self.jobs.remove_finished)
        b_all.clicked.connect(self.jobs.cancel_all)

        jobs.added.connect(self._add)
        jobs.changed.connect(self._update)
        jobs.removed.connect(lambda _: self._rebuild())
        for tid in jobs.tasks:
            self._add(tid)
        self._buttons()

    # ------------------------------------------------------------ tabla
    def _rebuild(self):
        self.table.setRowCount(0)
        self.rows.clear()
        for tid in self.jobs.tasks:
            self._add(tid)
        self._buttons()

    def _add(self, tid: int):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.rows[tid] = r
        for c in range(len(COLS)):
            self.table.setItem(r, c, QTableWidgetItem(""))
        pb = QProgressBar()
        pb.setRange(0, 1000)
        pb.setFixedHeight(8)
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(6, 0, 6, 0)
        l.addWidget(pb, 0, Qt.AlignVCenter)
        self.table.setCellWidget(r, 2, w)
        lab = QLabel()
        lab.setTextFormat(Qt.RichText)
        lab.setContentsMargins(6, 0, 6, 0)
        self.table.setCellWidget(r, 4, lab)
        self._update(tid)

    def _update(self, tid: int):
        st = self.jobs.tasks.get(tid)
        r = self.rows.get(tid)
        if st is None or r is None or r >= self.table.rowCount():
            return
        it0 = self.table.item(r, 0)
        it0.setText(st.title)
        it0.setData(Qt.UserRole, tid)
        it0.setToolTip(st.message)
        it1 = self.table.item(r, 1)
        label = st.phase.label
        if st.phase == Phase.DOWNLOADING and st.progress is not None:
            label += f" {st.progress:.0%}"
        it1.setText(label)
        col = {"done": theme.OK, "error": theme.ERR, "review": theme.WARN, "cancelled": theme.MUTED,
               "skipped": theme.MUTED, "interrupted": theme.WARN}.get(st.phase.value, theme.TEXT)
        it1.setForeground(QColor(col))
        it1.setToolTip(st.message)
        pb = self.table.cellWidget(r, 2).findChild(QProgressBar)
        pb.setValue(int((st.progress or 0) * 1000))
        state = {"done": "ok", "error": "err", "review": "warn"}.get(st.phase.value, "")
        if pb.property("state") != state:
            pb.setProperty("state", state)
            pb.style().unpolish(pb)
            pb.style().polish(pb)
        active = st.phase == Phase.DOWNLOADING
        parts = []
        if active:
            parts.append(fmt_speed(st.speed))
        if active or st.downloaded:
            parts.append(f"{fmt_size(st.downloaded)} / {fmt_size(st.total)}" if st.total else fmt_size(st.downloaded))
        if active and st.eta is not None:
            parts.append(f"quedan {fmt_dur(st.eta)}")
        elif st.phase in (Phase.IDENTIFYING, Phase.COVER, Phase.LYRICS, Phase.TAGGING):
            parts.append(tr("procesando…"))
        if st.t_start and not st.phase.finished:
            import time as _t
            it0.setToolTip(f"{st.message}\n{tr('Transcurrido')}: {fmt_dur(_t.time() - st.t_start)}")
        if st.quality and st.phase.finished:
            parts = [st.quality]
        self.table.item(r, 3).setText("  ·  ".join(parts))
        from ..theme import pill_html
        self.table.cellWidget(r, 4).setText(" ".join(pill_html(k, v or "pending") for k, v in (
            ("meta", st.meta_status), ("cover", st.cover_status), ("lyrics", st.lyrics_status))))
        done, total, prog = self.jobs.overall()
        eta = self.jobs.eta_total()
        self.summary.setText((f"{done}/{total} {tr('finalizadas')}" + (f"  ·  {tr('quedan aprox.')} {fmt_dur(eta)}" if eta else ""))
                             if total else tr("Sin tareas"))
        self.overall.setValue(int(prog * 1000))
        self._buttons()

    # ------------------------------------------------------------ acciones
    def _sel_id(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        it = self.table.item(r, 0)
        return it.data(Qt.UserRole) if it else None

    def _with_sel(self, fn):
        t = self._sel_id()
        if t is not None:
            fn(t)

    def _buttons(self):
        tid = self._sel_id()
        st: TaskState | None = self.jobs.tasks.get(tid) if tid is not None else None
        fin = bool(st and st.phase.finished)
        self.b_cancel.setEnabled(bool(st and not fin))
        self.b_retry.setEnabled(bool(st and fin and st.phase != Phase.DONE))
        self.b_alt.setEnabled(bool(st and st.phase == Phase.ERROR and st.alternatives))
        self.b_review.setEnabled(bool(st and st.phase == Phase.REVIEW and st.history_id))
        self.b_info.setEnabled(st is not None)
        self.b_remove.setEnabled(fin)

    def _open_file(self):
        st = self.jobs.tasks.get(self._sel_id())
        if st and st.file:
            from ..widgets import open_location
            open_location(st.file)

    def _menu(self, pos):
        r = self.table.rowAt(pos.y())
        if r < 0:
            return
        self.table.selectRow(r)
        st = self.jobs.tasks.get(self._sel_id())
        if not st:
            return
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        fin = st.phase.finished
        acts = []
        if st.file:
            acts.append((tr("Abrir ubicación"), self._open_file))
        if not fin:
            acts.append((tr("Cancelar"), lambda: self.jobs.cancel(st.id)))
        if fin and st.phase != Phase.DONE:
            acts.append((tr("Reintentar"), lambda: self.jobs.retry(st.id)))
        if st.phase == Phase.REVIEW and st.history_id:
            acts.append((tr("Revisar identificación"), self._review))
        acts.append((tr("Detalles"), self._details))
        if fin:
            acts.append((tr("Quitar de la lista"), lambda: self.jobs.remove(st.id)))
        for label, fn in acts:
            m.addAction(label).triggered.connect(lambda _=False, f=fn: f())
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _details(self):
        st = self.jobs.tasks.get(self._sel_id())
        if st:
            QMessageBox.information(self, st.title, f"{st.phase.label}\n\n{st.message or '—'}\n\n{st.file or ''}")

    def _review(self):
        st = self.jobs.tasks.get(self._sel_id())
        if not st or not st.history_id:
            return
        h = self.jobs.svc.db.get_history(st.history_id)
        cands = json.loads(h["candidates_json"]) if h and h.get("candidates_json") else []
        if not cands:
            QMessageBox.information(self, tr("Sin candidatos"), tr("No hay coincidencias que proponer."))
            return
        dlg = CandidateDialog(h["title"] or st.title, cands, self)
        if dlg.exec():
            c = dlg.selected()
            if c:
                self.jobs.reprocess(st.history_id, c)
