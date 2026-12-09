"""Pantalla principal: análisis de URL, vista previa y selección de pistas."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ...i18n import tr
from ...jobs import JobManager
from ...models import AnalysisResult, AudioFormat, SourceTrack, TrackOptions
from ...urlcheck import InvalidURL, validate_url
from .. import theme
from ..widgets import CoverLabel, card, fmt_dur, fmt_size, muted
from ..workers import run_async
from ... import coverart, ytdlp_service


class DownloadPage(QWidget):
    queued = Signal(int)          # nº de pistas enviadas a la cola

    def __init__(self, jobs: JobManager, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self.result: AnalysisResult | None = None
        self.items: dict[str, QTreeWidgetItem] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 24)
        root.setSpacing(16)
        t = QLabel(tr("Descargar música"))
        t.setObjectName("h1")
        root.addWidget(t)
        s = muted(tr("Pega la URL de una canción, álbum o playlist de YouTube o YouTube Music."))
        root.addWidget(s)

        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setObjectName("url")
        self.url.setPlaceholderText("https://music.youtube.com/watch?v=…")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.analyze)
        paste = QPushButton(theme.icon("paste", size=18), tr("Pegar"))
        paste.clicked.connect(self._paste)
        self.btn_an = QPushButton(theme.icon("search", "#15120a", 18), tr("Analizar"))
        self.btn_an.setObjectName("primary")
        self.btn_an.clicked.connect(self.analyze)
        row.addWidget(self.url, 1)
        row.addWidget(paste)
        row.addWidget(self.btn_an)
        root.addLayout(row)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        root.addWidget(self.msg)

        # ---- vista previa
        self.preview = card()
        pl = QHBoxLayout(self.preview)
        pl.setContentsMargins(18, 18, 18, 18)
        pl.setSpacing(18)
        self.cover = CoverLabel(150, 14)
        pl.addWidget(self.cover, 0, Qt.AlignTop)
        info = QVBoxLayout()
        self.kind = QLabel("")
        self.kind.setObjectName("pill")
        self.kind.setStyleSheet(f"background:{theme.rgba(self.palette().highlight().color().name(), 0.25)};")
        self.title = QLabel("")
        self.title.setObjectName("h1")
        self.title.setWordWrap(True)
        self.sub = muted("")
        self.sub.setWordWrap(True)
        self.tech = QLabel("")
        self.tech.setWordWrap(True)
        self.tech.setTextFormat(Qt.RichText)
        info.addWidget(self.kind, 0, Qt.AlignLeft)
        info.addWidget(self.title)
        info.addWidget(self.sub)
        info.addSpacing(6)
        info.addWidget(self.tech)
        info.addStretch()
        pl.addLayout(info, 1)
        self.preview.hide()
        root.addWidget(self.preview)

        # ---- lista de pistas
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["", "#", tr("Título"), tr("Duración"), tr("Estado")])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        self.tree.setColumnWidth(0, 36)
        h.setSectionResizeMode(1, QHeaderView.Fixed)
        self.tree.setColumnWidth(1, 44)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        h.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tree.setColumnWidth(3, 90)
        h.setSectionResizeMode(4, QHeaderView.Fixed)
        self.tree.setColumnWidth(4, 230)
        self.tree.itemChanged.connect(lambda *_: self._update_count())
        root.addWidget(self.tree, 1)

        # ---- barra inferior
        bot = QHBoxLayout()
        b_all = QPushButton(tr("Seleccionar todo"))
        b_all.clicked.connect(lambda: self._set_all(True))
        b_none = QPushButton(tr("Ninguna"))
        b_none.clicked.connect(lambda: self._set_all(False))
        self.count = muted("")
        self.overall = QProgressBar()
        self.overall.setRange(0, 1000)
        self.overall.setFixedWidth(220)
        self.overall.hide()
        from ...config import FORMATS
        self.fmt = QComboBox()
        for k, (ext, desc) in FORMATS.items():
            self.fmt.addItem(ext.lstrip(".").upper() if k != "m4a" else "AAC (M4A)", k)
            self.fmt.setItemData(self.fmt.count() - 1, tr(desc), Qt.ToolTipRole)
        self.fmt.currentIndexChanged.connect(self._fmt_changed)
        self.fmt_note = muted("")
        self.btn_dl = QPushButton(theme.icon("download", "#15120a", 18), tr("Descargar selección"))
        self.btn_dl.setObjectName("primary")
        self.btn_dl.setEnabled(False)
        self.btn_dl.clicked.connect(self.download)
        bot.addWidget(b_all)
        bot.addWidget(b_none)
        bot.addWidget(self.count)
        bot.addStretch()
        bot.addWidget(self.overall)
        bot.addWidget(QLabel(tr("Formato:")))
        bot.addWidget(self.fmt)
        bot.addWidget(self.btn_dl)
        root.addLayout(bot)
        root.addWidget(self.fmt_note)
        self.tree.hide()
        self.refresh_defaults()

        jobs.changed.connect(self._on_job)

    def refresh_defaults(self):
        i = self.fmt.findData(self.jobs.svc.cfg.audio_format)
        self.fmt.setCurrentIndex(max(i, 0))
        self._fmt_changed()

    def _fmt_changed(self, *_):
        k = self.fmt.currentData()
        notes = {
            "opus": "",
            "m4a": tr("AAC: se descarga el flujo AAC original de YouTube (menor calidad que OPUS); no se recodifica."),
            "flac": tr("FLAC: se convierte desde una fuente con pérdida; el archivo será mucho mayor pero NO tendrá más calidad."),
            "mp3": tr("MP3: conversión con pérdida adicional desde la fuente; se recomienda OPUS."),
        }
        self.fmt_note.setText(notes.get(k, ""))
        self.fmt_note.setVisible(bool(notes.get(k)))

    # ------------------------------------------------------------ acciones
    def _paste(self):
        self.url.setText(QGuiApplication.clipboard().text().strip())
        self.url.setFocus()
        self.analyze()                      # pegar y analizar en un solo paso

    def offer_clipboard(self):
        """Si el portapapeles contiene una URL válida y el campo está vacío, la propone y la analiza."""
        if self.url.text().strip() or not self.btn_an.isEnabled():
            return
        txt = QGuiApplication.clipboard().text().strip()
        if txt and len(txt) < 400 and "youtu" in txt:
            try:
                validate_url(txt)
            except InvalidURL:
                return
            if txt != getattr(self, "_last_offered", ""):
                self._last_offered = txt
                self.url.setText(txt)
                self.msg.setStyleSheet(f"color:{theme.MUTED}")
                self.msg.setText(tr("URL detectada en el portapapeles."))
                self.analyze()

    def _error(self, text: str):
        self.msg.setStyleSheet(f"color:{theme.ERR}")
        self.msg.setText(text)

    def analyze(self):
        try:
            url = validate_url(self.url.text())
        except InvalidURL as e:
            self._error(str(e))
            return
        self.msg.setStyleSheet(f"color:{theme.MUTED}")
        self.msg.setText(tr("Analizando…"))
        self.btn_an.setEnabled(False)
        self.btn_dl.setEnabled(False)
        run_async(lambda: ytdlp_service.analyze(url), self._analysis_ok, self._analysis_err)

    def _load_best_cover(self, res: AnalysisResult, entries: list):
        """Sustituye la miniatura provisional por la portada cuadrada real (si se encuentra una fiable)."""
        arts = [res.thumbnail] + [e.album_art_url for e in entries[:4]]
        vids = [e.video_id for e in entries[:4] if e.video_id and (res.kind != "video" or e.auto_generated or e.album_art_url)]

        def done(cov, res=res):
            if cov is not None and self.result is res:
                self.cover.set_bytes(cov.data, f"best:{res.url}")

        run_async(lambda: coverart.preview_cover(arts, vids), done, lambda _msg: None)

    def _analysis_err(self, text: str):
        self.btn_an.setEnabled(True)
        self._error(tr("No se pudo analizar la URL: ") + text)

    def _analysis_ok(self, res: AnalysisResult):
        self.btn_an.setEnabled(True)
        self.msg.setText("")
        self.result = res
        entries = [SourceTrack.from_dict(e) if isinstance(e, dict) else e for e in res.entries]
        if not entries:
            self._error(tr("No se encontraron pistas en esa URL."))
            return
        kinds = {"video": tr("CANCIÓN"), "album": tr("ÁLBUM"), "playlist": tr("PLAYLIST")}
        self.kind.setText(kinds.get(res.kind, res.kind.upper()))
        self.title.setText(res.title)
        total = sum(e.duration or 0 for e in entries)
        who = res.uploader
        if res.kind == "video":
            self.sub.setText(f"{who} · {fmt_dur(entries[0].duration)}")
        else:
            self.sub.setText(f"{who} · {len(entries)} {tr('pistas')} · {fmt_dur(total)}")
        self.cover.set_source(res.thumbnail or entries[0].album_art_url or entries[0].thumbnail)
        self._load_best_cover(res, entries)
        self.tech.setText(self._tech_html(res))
        self.preview.show()

        self.tree.clear()
        self.items.clear()
        self.tree.blockSignals(True)
        for i, e in enumerate(entries, 1):
            it = QTreeWidgetItem(["", str(i), e.video_title, fmt_dur(e.duration), tr("Pendiente")])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked)
            it.setData(0, Qt.UserRole, e)
            it.setForeground(4, Qt.gray)
            self.tree.addTopLevelItem(it)
            self.items[e.video_id] = it
        self.tree.blockSignals(False)
        self.tree.show()
        self._update_count()

    def _tech_html(self, res: AnalysisResult) -> str:
        if res.kind != "video" or not res.formats:
            return (f"<span style='color:{theme.MUTED}'>" +
                    tr("La calidad real de cada pista (códec, bitrate, frecuencia, canales) se muestra al analizarla "
                       "durante la descarga y en el historial. Se descargará el flujo OPUS original, sin recodificar.")
                    + "</span>")
        fm = [AudioFormat.from_dict(f) if isinstance(f, dict) else f for f in res.formats]
        o = ytdlp_service.pick_opus(fm)
        if o:
            ch = {1: tr("mono"), 2: tr("estéreo")}.get(o.channels or 0, f"{o.channels or '?'} ch")
            return (f"<b>{tr('Calidad de la fuente')}:</b> OPUS · {(o.abr or 0):.0f} kbps · "
                    f"{(o.asr or 0) / 1000:g} kHz · {ch} · ~{fmt_size(o.filesize)} "
                    f"<span style='color:{theme.MUTED}'>(itag {o.format_id})</span><br>"
                    f"<span style='color:{theme.MUTED}'>{tr('Se descarga el flujo tal cual (sin recodificar). El archivo final se medirá al terminar.')}</span>")
        alts = ytdlp_service.alternatives(fm)[:3]
        txt = ", ".join(f"{a.codec.upper()} {a.abr or 0:.0f} kbps ({a.ext})" for a in alts) or "—"
        return (f"<span style='color:{theme.WARN}'><b>{tr('No hay pista OPUS disponible.')}</b></span> "
                f"{tr('Formatos alternativos')}: {txt}. {tr('No se convertirá nada sin tu autorización.')}")

    def _set_all(self, on: bool):
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_count()

    def _selected(self) -> list[SourceTrack]:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.checkState(0) == Qt.Checked:
                out.append(it.data(0, Qt.UserRole))
        return out

    def _update_count(self):
        n = len(self._selected())
        tot = self.tree.topLevelItemCount()
        self.count.setText(f"  {n} / {tot} {tr('seleccionadas')}")
        self.btn_dl.setEnabled(n > 0)

    def download(self):
        sel = self._selected()
        if not sel:
            return
        self.jobs.enqueue(sel, TrackOptions(audio_format=self.fmt.currentData()))
        self.overall.show()
        self._on_job(0)
        self.queued.emit(len(sel))

    # ------------------------------------------------------------ progreso
    def _on_job(self, tid: int):
        st = self.jobs.tasks.get(tid)
        if st and st.src.video_id in self.items:
            it = self.items[st.src.video_id]
            txt = st.phase.label
            if st.progress is not None and st.phase.value == "downloading":
                txt += f" {st.progress:.0%}"
            it.setText(4, txt)
            col = {"done": theme.OK, "error": theme.ERR, "review": theme.WARN, "skipped": theme.MUTED}.get(st.phase.value, theme.TEXT)
            from PySide6.QtGui import QColor
            it.setForeground(4, QColor(col))
        done, total, prog = self.jobs.overall()
        if total:
            self.overall.setValue(int(prog * 1000))
            self.overall.setToolTip(f"{done}/{total}")
