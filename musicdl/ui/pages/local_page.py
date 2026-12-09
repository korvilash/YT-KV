"""Archivos locales: pon metadatos, carátula y letra a audio que ya tienes, usando un enlace de YouTube Music."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import coverart, localfiles, probe
from ...i18n import tr
from ...jobs import JobManager
from ...urlcheck import InvalidURL, validate_url
from .. import theme
from ..widgets import CoverLabel, card, fmt_dur, muted
from ..workers import run_async

log = logging.getLogger(__name__)

AUDIO_FILTER = "Audio (*.opus *.flac *.m4a *.mp3)"


class ApplyWorker(QThread):
    row_done = Signal(int, bool, str)       # fila, ok, mensaje
    finished_all = Signal(int, int)         # correctos, errores

    def __init__(self, svc, release, cover, jobs_: list, opts):
        super().__init__()
        self.svc, self.release, self.cover, self.jobs_, self.opts = svc, release, cover, jobs_, opts
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        ok = bad = 0
        for row, path, ti in self.jobs_:
            if self._stop:
                break
            try:
                r = localfiles.apply_file(self.svc, path, self.release.tracks[ti], self.cover, self.opts)
            except Exception as e:  # noqa: BLE001
                log.exception("Error al etiquetar %s", path)
                r = localfiles.ApplyResult(False, str(e))
            if r.ok:
                ok += 1
                bits = [tr("Metadatos ✓")]
                bits.append({"ok": tr("Carátula ✓"), "kept": tr("Carátula conservada")}.get(r.cover, tr("Sin carátula")))
                bits.append({"synced": tr("Letra LRC ✓"), "plain": tr("Letra (sin sync)"),
                             "kept": tr("Letra conservada")}.get(r.lyrics, tr("Sin letra")))
                self.row_done.emit(row, True, " · ".join(bits))
            else:
                bad += 1
                self.row_done.emit(row, False, r.message)
        self.finished_all.emit(ok, bad)


class LocalPage(QWidget):
    def __init__(self, jobs: JobManager, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self.release: localfiles.Release | None = None
        self.cover: coverart.Cover | None = None
        self.paths: list[Path] = []
        self.durations: dict[Path, float] = {}
        self.combos: list[QComboBox] = []
        self.worker: ApplyWorker | None = None
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 24)
        root.setSpacing(14)
        t = QLabel(tr("Archivos locales"))
        t.setObjectName("h1")
        root.addWidget(t)
        root.addWidget(muted(tr("Etiqueta audio que ya tienes (sin recodificar): carátula, metadatos y letra. "
                                "Los datos salen del enlace de YouTube Music del álbum, EP o canción.")))

        # ---- paso 1: enlace de YouTube Music
        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setObjectName("url")
        self.url.setPlaceholderText(tr("Enlace de YouTube Music del álbum, EP o canción…"))
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.load_release)
        paste = QPushButton(theme.icon("paste", size=18), tr("Pegar"))
        paste.clicked.connect(self._paste)
        self.btn_load = QPushButton(theme.icon("search", "#15120a", 18), tr("Cargar"))
        self.btn_load.setObjectName("primary")
        self.btn_load.clicked.connect(self.load_release)
        row.addWidget(self.url, 1)
        row.addWidget(paste)
        row.addWidget(self.btn_load)
        root.addLayout(row)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        root.addWidget(self.msg)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedHeight(6)
        self.busy.hide()
        root.addWidget(self.busy)

        # ---- vista previa del lanzamiento
        self.preview = card()
        pl = QHBoxLayout(self.preview)
        pl.setContentsMargins(16, 14, 16, 14)
        pl.setSpacing(16)
        self.cover_lbl = CoverLabel(96, 10)
        pl.addWidget(self.cover_lbl, 0, Qt.AlignTop)
        info = QVBoxLayout()
        self.kind = QLabel("")
        self.kind.setObjectName("pill")
        self.kind.setStyleSheet(f"background:{theme.rgba(self.palette().highlight().color().name(), 0.25)};")
        self.title = QLabel("")
        self.title.setObjectName("h2")
        self.title.setWordWrap(True)
        self.sub = muted("")
        info.addWidget(self.kind, 0, Qt.AlignLeft)
        info.addWidget(self.title)
        info.addWidget(self.sub)
        info.addStretch()
        pl.addLayout(info, 1)
        self.preview.hide()
        root.addWidget(self.preview)

        # ---- paso 2: zona para soltar archivos
        self.drop = QLabel(tr("Suelta aquí tus archivos o carpetas de audio (.opus, .flac, .m4a, .mp3)"))
        self.drop.setObjectName("drop")
        self.drop.setAlignment(Qt.AlignCenter)
        self.drop.setMinimumHeight(86)
        self._drop_style(False)
        root.addWidget(self.drop)
        brow = QHBoxLayout()
        b_files = QPushButton(theme.icon("open", size=16), tr("Añadir archivos…"))
        b_files.clicked.connect(self._pick_files)
        b_dir = QPushButton(theme.icon("folder", size=16), tr("Añadir carpeta…"))
        b_dir.clicked.connect(self._pick_dir)
        self.b_clear = QPushButton(theme.icon("delete", size=16), tr("Vaciar lista"))
        self.b_clear.clicked.connect(self.clear_files)
        brow.addWidget(b_files)
        brow.addWidget(b_dir)
        brow.addStretch()
        brow.addWidget(self.b_clear)
        root.addLayout(brow)

        # ---- tabla de asignación
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("Archivo"), tr("Pista asignada"), tr("Coincidencia"), tr("Estado")])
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

        # ---- barra inferior
        bot = QHBoxLayout()
        self.chk_lyrics = QCheckBox(tr("Buscar e incrustar letra"))
        self.chk_lyrics.setChecked(True)
        self.dest = QComboBox()
        self.dest.addItem(tr("Dejar los archivos donde están"), False)
        self.dest.addItem(tr("Moverlos a mi biblioteca (según mis plantillas)"), True)
        self.count = muted("")
        self.btn_apply = QPushButton(theme.icon("check", "#15120a", 18), tr("Aplicar metadatos"))
        self.btn_apply.setObjectName("primary")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self.apply)
        bot.addWidget(self.chk_lyrics)
        bot.addWidget(self.dest)
        bot.addSpacing(8)
        bot.addWidget(self.count, 1)
        bot.addWidget(self.btn_apply)
        root.addLayout(bot)

    # ------------------------------------------------------------------ utilidades visuales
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

    def _paste(self):
        self.url.setText((QGuiApplication.clipboard().text() or "").strip())
        self.load_release()

    # ------------------------------------------------------------------ arrastrar y soltar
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

    # ------------------------------------------------------------------ archivos
    def add_items(self, items: list[str]):
        new = [p for p in localfiles.expand_paths(items) if p not in self.paths]
        if not new:
            self._say(tr("No se encontró audio compatible (.opus, .flac, .m4a, .mp3)."), "warn")
            return
        self.paths += new
        for p in new:
            try:
                self.durations[p] = probe.probe(p).duration or 0
            except Exception:
                self.durations[p] = 0
        if self.release is None:
            self._say(tr("Ahora pega el enlace de YouTube Music del álbum, EP o canción para reconocer las pistas."), "warn")
            self.url.setFocus()
            self.url.setStyleSheet(f"border-color:{self.palette().highlight().color().name()};")
        self._rebuild()

    def clear_files(self):
        self.paths.clear()
        self.durations.clear()
        self._rebuild()

    # ------------------------------------------------------------------ enlace de YouTube Music
    def load_release(self):
        try:
            url = validate_url(self.url.text())
        except InvalidURL as e:
            self._say(str(e), "err")
            return
        self.url.setStyleSheet("")
        self.btn_load.setEnabled(False)
        self.busy.show()
        self._say(tr("Leyendo el lanzamiento en YouTube Music… (puede tardar unos segundos en álbumes largos)"))
        run_async(lambda: self._fetch(url), self._loaded, self._load_failed)

    @staticmethod
    def _fetch(url: str):
        rel = localfiles.load_release(url)
        cov = localfiles.resolve_cover(rel)
        return rel, cov

    def _load_failed(self, msg: str):
        self.busy.hide()
        self.btn_load.setEnabled(True)
        self._say(msg, "err")

    def _loaded(self, res):
        rel, cov = res
        self.busy.hide()
        self.btn_load.setEnabled(True)
        self.release, self.cover = rel, cov
        kind = {"album": tr("ÁLBUM / EP"), "playlist": tr("LISTA"), "video": tr("CANCIÓN")}.get(rel.kind, rel.kind.upper())
        self.kind.setText(kind)
        self.title.setText(rel.title or "—")
        n = len(rel.tracks)
        bits = [rel.artist] if rel.artist else []
        if rel.year:
            bits.append(str(rel.year))
        bits.append(tr("{n} pista(s)", n=n))
        bits.append(tr("con carátula") if cov else tr("sin carátula de YouTube Music"))
        self.sub.setText(" · ".join(bits))
        if cov is not None:
            self.cover_lbl.set_bytes(cov.data, f"rel:{rel.url}")      # la misma portada que se incrustará
        else:
            self.cover_lbl.set_source(rel.art_url or rel.thumb)
        self.preview.show()
        self._say(tr("Lanzamiento cargado. Revisa las asignaciones y pulsa «Aplicar metadatos»."), "ok")
        self._rebuild()

    # ------------------------------------------------------------------ tabla
    def _track_label(self, i: int) -> str:
        t = self.release.tracks[i]
        no = t.md.track_no
        return f"{no:02d}. {t.md.title}" if no else t.md.title

    def _rebuild(self):
        self.table.setRowCount(0)
        self.combos = []
        if not self.paths:
            self._update_count()
            return
        matches = (localfiles.match_files(self.paths, self.release, self.durations) if self.release
                   else [localfiles.Match(p, None, 0.0) for p in self.paths])
        self.table.setRowCount(len(matches))
        for r, m in enumerate(matches):
            it = QTableWidgetItem(m.path.name)
            it.setToolTip(str(m.path))
            self.table.setItem(r, 0, it)
            cb = QComboBox()
            cb.addItem(tr("— Omitir —"), None)
            if self.release:
                for i in range(len(self.release.tracks)):
                    cb.addItem(self._track_label(i), i)
                cb.setCurrentIndex(0 if m.track is None else m.track + 1)
            cb.setEnabled(self.release is not None)
            cb.currentIndexChanged.connect(lambda *_, r=r: self._combo_changed(r))
            self.combos.append(cb)
            self.table.setCellWidget(r, 1, cb)
            self._set_conf(r, m.score if m.track is not None else None)
            self.table.setItem(r, 3, QTableWidgetItem(tr("Pendiente") if self.release else tr("Falta el enlace")))
            self.table.setRowHeight(r, 44)
        self._update_count()

    def _set_conf(self, r: int, score):
        if score is None:
            txt, col = "—", theme.MUTED
        elif score >= localfiles.MATCH_SURE:
            txt, col = tr("Alta"), theme.OK
        elif score >= 0.7:
            txt, col = tr("Media"), theme.WARN
        else:
            txt, col = tr("Baja · revisa"), theme.WARN
        it = QTableWidgetItem(txt)
        it.setForeground(QColor(col))
        self.table.setItem(r, 2, it)

    def _combo_changed(self, r: int):
        if self.combos[r].currentData() is None:
            self._set_conf(r, None)
        else:
            self._set_conf(r, 1.0)
            self.table.item(r, 2).setText(tr("Manual"))
        self._update_count()

    def _assignments(self) -> list[tuple[int, Path, int]]:
        out = []
        for r, cb in enumerate(self.combos):
            ti = cb.currentData()
            if ti is not None:
                out.append((r, self.paths[r], ti))
        return out

    def _update_count(self):
        a = self._assignments()
        dup = len(a) - len({ti for _, _, ti in a})
        if self.paths:
            txt = tr("{a} de {n} archivo(s) asignados", a=len(a), n=len(self.paths))
            if dup:
                txt += " · " + tr("hay pistas repetidas")
            self.count.setText(txt)
        else:
            self.count.setText("")
        self.btn_apply.setEnabled(bool(a) and self.release is not None and self.worker is None)

    # ------------------------------------------------------------------ aplicar
    def apply(self):
        a = self._assignments()
        if not a or self.release is None:
            return
        for r, *_ in a:
            self.table.item(r, 3).setText(tr("Procesando…"))
        self.btn_apply.setEnabled(False)
        self.busy.show()
        opts = localfiles.ApplyOptions(lyrics=self.chk_lyrics.isChecked(), move_to_library=bool(self.dest.currentData()))
        self.worker = ApplyWorker(self.jobs.svc, self.release, self.cover, a, opts)
        self.worker.row_done.connect(self._row_done)
        self.worker.finished_all.connect(self._all_done)
        self.worker.start()

    def _row_done(self, row: int, ok: bool, msg: str):
        it = self.table.item(row, 3)
        it.setText(("✓ " if ok else "✗ ") + msg)
        it.setForeground(QColor(theme.OK if ok else theme.ERR))
        it.setToolTip(msg)

    def _all_done(self, ok: int, bad: int):
        self.busy.hide()
        self.worker = None
        self._update_count()
        self._say(tr("Terminado: {ok} correctos", ok=ok) + (f" · {bad} " + tr("con error") if bad else ""),
                  "ok" if not bad else "warn")
