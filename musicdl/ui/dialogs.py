"""Diálogos de selección manual de candidatos (metadatos y letras)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from ..i18n import tr
from ..models import Candidate, LyricsResult
from .widgets import fmt_dur


class CandidateDialog(QDialog):
    """El usuario elige la coincidencia correcta cuando la confianza es baja."""

    def __init__(self, title: str, candidates: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Seleccionar coincidencia"))
        self.resize(760, 520)
        self.cands = [Candidate.from_dict(c) for c in candidates]
        lay = QVBoxLayout(self)
        h = QLabel(tr("La identificación automática no es lo bastante fiable para:"))
        h.setProperty("muted", True)
        lay.addWidget(h)
        t = QLabel(f"<b style='font-size:16px'>{title}</b>")
        lay.addWidget(t)
        self.list = QListWidget()
        for c in self.cands:
            m = c.md()
            unverified = c.score == 0.0
            head = f"{m.title} — {m.artist}"
            sub = " · ".join(x for x in (m.album, str(m.year or ""), m.version and f"versión: {m.version}") if x)
            score = tr("sin verificar") if unverified else f"{c.score:.0%}"
            it = QListWidgetItem(f"{head}\n{sub or tr('(sin álbum)')}\n{score} · " + " · ".join(c.reasons))
            it.setData(Qt.UserRole, c)
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        n = QLabel(tr("Es preferible no etiquetar a etiquetar mal: si ninguna es correcta, cancela."))
        n.setProperty("muted", True)
        lay.addWidget(n)
        row = QHBoxLayout()
        row.addStretch()
        b0 = QPushButton(tr("Cancelar"))
        b0.clicked.connect(self.reject)
        self.ok = QPushButton(tr("Usar la seleccionada"))
        self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        self.list.currentRowChanged.connect(lambda r: self.ok.setEnabled(r >= 0))
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        row.addWidget(b0)
        row.addWidget(self.ok)
        lay.addLayout(row)

    def selected(self) -> Optional[Candidate]:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None


class LyricsDialog(QDialog):
    def __init__(self, title: str, results: list[dict], duration: Optional[float], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Seleccionar letra"))
        self.resize(900, 560)
        self.res = [LyricsResult.from_dict(r) for r in results]
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b style='font-size:16px'>{title}</b>  "
                             f"<span style='color:#8c95a8'>{tr('duración del audio')}: {fmt_dur(duration)}</span>"))
        sp = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        for r in self.res:
            kind = tr("sincronizada") if r.synced else tr("sin sincronizar")
            it = QListWidgetItem(f"{r.title} — {r.artist}\n{r.album or '—'} · {fmt_dur(r.duration)} · {kind}\n"
                                 f"{r.score:.0%} · " + " · ".join(r.reasons))
            it.setData(Qt.UserRole, r)
            self.list.addItem(it)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        sp.addWidget(self.list)
        sp.addWidget(self.preview)
        sp.setSizes([480, 400])
        lay.addWidget(sp, 1)
        self.list.currentRowChanged.connect(self._show)
        row = QHBoxLayout()
        row.addStretch()
        b0 = QPushButton(tr("Cancelar"))
        b0.clicked.connect(self.reject)
        self.ok = QPushButton(tr("Usar esta letra"))
        self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        row.addWidget(b0)
        row.addWidget(self.ok)
        lay.addLayout(row)

    def _show(self, i: int):
        self.ok.setEnabled(i >= 0)
        if i >= 0:
            r = self.res[i]
            self.preview.setPlainText(r.synced or r.plain or tr("(instrumental)"))

    def selected(self) -> Optional[LyricsResult]:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None
